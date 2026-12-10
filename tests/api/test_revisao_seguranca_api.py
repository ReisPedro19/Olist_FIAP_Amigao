"""Revisão de segurança da Sprint 2, parte 3b: achados da API (10.4, 10.5, 10.6, 10.9).

Cada teste descreve o comportamento correto e está marcado ``xfail(strict=True)``: hoje ele
falha, e quando o dono corrigir o código o ``strict`` derruba a suíte até a marca ser removida.
Achados em ``docs/revisoes/seguranca-sprint-2.md``, seção "Parte 3b: API". Sem rede, sem credenciais
e sem data atual.
"""

from __future__ import annotations

import asyncio
import copy
import json
from datetime import UTC, datetime
from typing import Any

import pytest

from olist.api.app import criar_app
from olist.api.rotas.stream import EventoSse
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.api.cliente_asgi import ClienteAsgi
from tests.api.contratos import RAIZ_CONTRATOS
from tests.api.fonte_eventos_falsa import FonteEventosFalsa
from tests.api.test_acoes import Ambiente
from tests.nucleo.apoio_acoes import REVIEW

SELLER_1 = {"X-Demo-Usuario": "seller:seller_001"}
CAMINHO_SSE = "/v1/stream/eventos"
SEGREDO = "sk-" + "a1B2c3D4e5F6g7H8i9J0k1L2"
CUSTOMER_ID_BRUTO = "0123456789abcdef0123456789abcdef"
CARD_BASE: dict[str, Any] = json.loads(
    (RAIZ_CONTRATOS / "esquema_card" / "card.json").read_text(encoding="utf-8")
)["examples"][0]


@pytest.mark.xfail(
    strict=True,
    reason="Achado 36 (média): a omissão por padrão de texto foi desligada no Card do SSE, e o "
    "Esquema_Card e a checagem de PII do Montador não cobrem chave de API nem 32 hexadecimais.",
)
@pytest.mark.parametrize("intruso", [SEGREDO, CUSTOMER_ID_BRUTO], ids=["chave_de_api", "id_bruto"])
def test_card_do_sse_nao_leva_segredo_nem_id_bruto_em_texto_livre(intruso: str) -> None:
    fonte = FonteEventosFalsa()
    log = LogEstruturado(
        RepositorioLogEmMemoria(), relogio=lambda: datetime(2018, 8, 20, tzinfo=UTC)
    )
    app = criar_app(
        ambiente="demo",
        auth_modo="simulado",
        log=log,
        sellers_demo=["seller_001"],
        fonte_eventos=fonte,
        relogio_monotonico=lambda: 0.0,
    )
    cliente = ClienteAsgi(app)
    card = copy.deepcopy(CARD_BASE)
    card["seller_id"] = "seller_001"
    card["corpo"]["texto"]["frases"][0] += f" {intruso}"

    async def caso() -> str:
        async with cliente.transmitir(CAMINHO_SSE, cabecalhos=SELLER_1) as fluxo:
            await fluxo.ler_bloco()
            fonte.publicar(EventoSse("e-1", "card.atualizado", {"card": card}, "seller_001"))
            return (await fluxo.ler_bloco()).decode()

    quadro = asyncio.run(caso())
    assert intruso not in quadro


@pytest.mark.xfail(
    strict=True,
    reason="Achado 35 (alta): POST /v1/acoes não limita o tamanho do texto e o S7 é quadrático. "
    "32 mil caracteres seguram o laço de eventos por cerca de 10 s.",
)
def test_texto_editado_gigante_e_recusado_antes_de_validar() -> None:
    amb = Ambiente()
    r = amb.agir("editar", REVIEW, n=1, payload={"texto_editado": "a." * 5_000})
    assert r.status in (400, 413, 422)
