"""Abertura do Painel na app montada pela raiz de composição (FUM-1 a FUM-3; Req 37.3, 37.11,
46.1, 46.3; FE Req 10.5; ADR-004).

Roteiro da fumaça da 23.3: ``app_do_ambiente`` em ``demo`` sobre uma Base_Carga pequena gerada
pela Carga_CSV em ``tmp_path``, sem ``sellers_demo``, sem rede e sem data atual. O Painel abre
com sessão, contexto, categorias, Cards e stream de eventos. Antes desta correção, as quatro
primeiras rotas davam 404, todo ``seller:<id>`` dava 401 e sellers, contexto e stream davam 500.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from olist.api.app import CONTRATO_OPENAPI, carregar_contrato
from olist.composicao import app_do_ambiente
from tests.api.cliente_asgi import ClienteAsgi, Resposta
from tests.api.contratos import erros_de_componente, erros_de_esquema
from tests.api.test_app_do_ambiente import ambiente_mercado  # noqa: F401 (fixture)

pytestmark = pytest.mark.integracao

CONTRATO = carregar_contrato(CONTRATO_OPENAPI)
ASSINANTE = "s2"
CAB = {"X-Demo-Usuario": f"seller:{ASSINANTE}"}
ADMIN = {"X-Demo-Usuario": "admin-demo"}


def _ok(resposta: Resposta) -> Any:
    assert resposta.status == 200, resposta.corpo[:300]
    return resposta.json()


@pytest.mark.usefixtures("ambiente_mercado")
def test_o_painel_abre_de_ponta_a_ponta_com_os_sellers_da_carga() -> None:
    app = app_do_ambiente()  # sem sellers_demo: as personas vêm da carga (FUM-2)
    cliente = ClienteAsgi(app)

    sessao = _ok(cliente.get("/v1/sessao", cabecalhos=CAB))
    assert erros_de_componente(CONTRATO, "Sessao", sessao) == []
    assert sessao == {
        "usuario_id": f"seller:{ASSINANTE}",
        "papel": "seller",
        "seller_id": ASSINANTE,
        "modo_autenticacao": "simulado",
    }
    admin = _ok(cliente.get("/v1/sessao", cabecalhos=ADMIN))
    assert admin["papel"] == "administrador" and admin["seller_id"] is None

    personas = _ok(cliente.get("/v1/sellers", cabecalhos=CAB))["itens"]
    for persona in personas:
        assert erros_de_componente(CONTRATO, "Persona", persona) == []
    # s3 tem mais pedidos que s2, e os demais seguem por volume e, no empate, por seller_id.
    assert [p["seller_id"] for p in personas] == ["s3", "s2", "s4", "s1", "s5"]
    assert {p["seller_id"]: p["assinante_olist_plus"] for p in personas}[ASSINANTE] is True

    contexto = _ok(cliente.get(f"/v1/contexto?seller_id={ASSINANTE}", cabecalhos=CAB))
    assert erros_de_componente(CONTRATO, "Contexto", contexto) == []
    assert contexto["data_referencia"] == "2018-08-21"  # da carga, nunca a data atual

    categorias = _ok(cliente.get("/v1/categorias", cabecalhos=CAB))
    assert erros_de_componente(CONTRATO, "Categorias", categorias) == []
    valores = [c["valor"] for c in categorias["itens"]]
    assert {"beleza_saude", "cama_mesa_banho", "esporte_lazer"} <= set(valores)

    assert _ok(cliente.get("/v1/mercado/oportunidades", cabecalhos=CAB))["itens"]
    cards = _ok(cliente.get(f"/v1/cards?seller_id={ASSINANTE}", cabecalhos=CAB))
    assert erros_de_componente(CONTRATO, "ListaCards", cards) == []
    assert cards["itens"] and {c["seller_id"] for c in cards["itens"]} == {ASSINANTE}
    primeiro = cards["itens"][0]
    detalhe = _ok(cliente.get(f"/v1/cards/{primeiro['card_id']}", cabecalhos=CAB))
    assert erros_de_esquema("esquema_card/card.json", detalhe) == []
    assert detalhe == primeiro
    alheio = cliente.get(
        f"/v1/cards/{primeiro['card_id']}", cabecalhos={"X-Demo-Usuario": "seller:s3"}
    )
    assert alheio.status == 404

    async def abrir_stream() -> tuple[int, dict[str, str], bytes]:
        async with cliente.transmitir("/v1/stream/eventos", cabecalhos=CAB) as fluxo:
            return fluxo.status, dict(fluxo.cabecalhos), await fluxo.ler_bloco()

    status, cabecalhos, inicio = asyncio.run(abrir_stream())
    assert status == 200
    assert cabecalhos["content-type"].startswith("text/event-stream")
    assert inicio == b"retry: 3000\n\n"
    assert app.state.fonte_eventos.abertas == 0  # a assinatura fecha com a desconexão


@pytest.mark.usefixtures("ambiente_mercado")
def test_seller_fora_das_personas_continua_sem_entrar() -> None:
    cliente = ClienteAsgi(app_do_ambiente())
    r = cliente.get("/v1/sessao", cabecalhos={"X-Demo-Usuario": "seller:seller_999"})
    assert r.status == 401


@pytest.mark.usefixtures("ambiente_mercado")
def test_olist_sellers_demo_escolhe_as_personas_na_ordem_pedida(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OLIST_SELLERS_DEMO", "s5, s2,s5")
    cliente = ClienteAsgi(app_do_ambiente())
    personas = _ok(cliente.get("/v1/sellers", cabecalhos=ADMIN))["itens"]
    assert [p["seller_id"] for p in personas] == ["s5", "s2"]
    assert cliente.get("/v1/sessao", cabecalhos={"X-Demo-Usuario": "seller:s3"}).status == 401
