"""Indicadores e tela Início ligados na aplicação, sobre a Carga e o Estado DuckDB reais (tarefa
21.3; ADR-008; Req 25.1, 25.7, 48.8; R-18).

O banco vem da Carga_CSV com CSVs mínimos e dos Dados_Sinteticos (100% de assinantes). Confere
``app_do_ambiente`` de ponta a ponta: ``/v1/indicadores`` sai do SQL real com a Data_Referencia da
carga, e ``/v1/inicio`` lê o mesmo repositório de Cards dos agentes. Sem rede e sem data atual.
"""

from __future__ import annotations

import dataclasses
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from olist.api.app import Aplicacao, carregar_contrato
from olist.composicao import app_do_ambiente
from olist.dados.carga_csv import carregar
from olist.dados.sinteticos import Assinatura, carregar_sinteticos, ler_config
from tests.api.apoio_indicadores import cards_de_exemplo
from tests.api.cliente_asgi import ClienteAsgi
from tests.api.contratos import erros_de_componente
from tests.dados.csv_util import escrever_csv, origem_vazia

RAIZ = Path(__file__).resolve().parents[2]
REF = date(2018, 8, 20)
CHAVE = b"k" * 32
SELLER = "a" * 32
#: Seller da carga cuja assinatura terminou antes da Data_Referencia: não é assinante (R-12).
EX_ASSINANTE = "b" * 32
CAB_SELLER = {"X-Demo-Usuario": f"seller:{SELLER}"}
CAB_ADMIN = {"X-Demo-Usuario": "admin-demo"}
#: 40 clientes de uma compra e um cliente (``r``) de duas: recompra 1/41, acima da amostra mínima.
PEDIDOS: tuple[tuple[str, str, str], ...] = (
    ("r", "o_r1", "2018-07-01 10:00:00"),
    ("r", "o_r2", "2018-08-01 10:00:00"),
    *((f"u{n}", f"o_u{n}", "2018-07-20 10:00:00") for n in range(40)),
    ("u_fim", "o_fim", "2018-08-20 10:00:00"),
)


@pytest.fixture(scope="module")
def banco(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = tmp_path_factory.mktemp("indicadores_app")
    (pasta / "csv").mkdir()
    o = origem_vazia(pasta / "csv")
    escrever_csv(o, "customers", *(f"c_{p[1]},{p[0]},01000,cidade,SP" for p in PEDIDOS))
    escrever_csv(o, "sellers", f"{SELLER},01000,sp,SP", f"{EX_ASSINANTE},01000,sp,SP")
    escrever_csv(o, "products", "p1,cama_mesa_banho,10,20,1,100,10,10,10")
    escrever_csv(o, "orders", *(f"{p[1]},c_{p[1]},delivered,{p[2]},,,," for p in PEDIDOS))
    escrever_csv(
        o, "order_items", *(f"{p[1]},1,p1,{SELLER},2018-08-05 00:00:00,20.00,1.00" for p in PEDIDOS)
    )
    escrever_csv(o, "order_payments", *(f"{p[1]},1,credit_card,1,10.00" for p in PEDIDOS))
    destino = pasta / "carga.duckdb"
    carregar(o, banco=destino)
    base = ler_config(RAIZ / "config" / "sinteticos.yaml")
    encerrada = Assinatura(base.assinatura_padrao.plano, date(2018, 1, 1), date(2018, 2, 1))
    config = dataclasses.replace(
        base, percentual_assinantes=100, assinatura_por_seller=((EX_ASSINANTE, encerrada),)
    )
    carregar_sinteticos(destino, config, CHAVE, REF)
    return destino


@pytest.fixture
def app(banco: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Aplicacao:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OLIST_BANCO", str(banco))
    monkeypatch.setenv("OLIST_ESTADO_DIR", str(tmp_path / "estado"))
    monkeypatch.setenv("OLIST_AMBIENTE", "demo")
    monkeypatch.setenv("OLIST_AUTH_MODO", "simulado")
    monkeypatch.setenv("REATIVACAO_SALT", "s" * 40)
    monkeypatch.setenv("PSEUDONIMO_CHAVE", "p" * 40)
    return app_do_ambiente([SELLER, EX_ASSINANTE])


@pytest.fixture
def cliente(app: Aplicacao) -> ClienteAsgi:
    return ClienteAsgi(app)


def _get(cliente: ClienteAsgi, caminho: str, cab: dict[str, str]) -> Any:
    resposta = cliente.get(caminho, cabecalhos=cab)
    assert resposta.status == 200, resposta.corpo
    return resposta.json()


def test_indicadores_da_app_real_saem_do_sql_com_a_data_referencia_da_carga(
    cliente: ClienteAsgi,
) -> None:
    contrato = carregar_contrato()
    corpo = _get(cliente, "/v1/indicadores", CAB_ADMIN)
    assert erros_de_componente(contrato, "Indicadores", corpo) == []
    assert corpo["periodo"] == "2018-08"
    por_id = {i["indicador"]: i for i in corpo["itens"]}
    assert por_id["recompra"]["data_referencia"] == "2018-08-20"
    assert por_id["recompra"]["valor"] == pytest.approx(1 / 42)
    assert por_id["recompra"]["base"] == pytest.approx(1 / 42)
    assert por_id["receita_recorrente"]["valor"] == pytest.approx(20 / 430)
    assert por_id["assinantes_ativos"]["valor"] == 1
    julho = _get(cliente, "/v1/indicadores?periodo=2018-07", CAB_ADMIN)
    recompra_julho = next(i for i in julho["itens"] if i["indicador"] == "recompra")
    # Em julho, r tem um pedido e u_fim ainda não comprou: 41 clientes e recompra zero.
    assert recompra_julho["data_referencia"] == "2018-07-31"
    assert recompra_julho["valor"] == 0.0
    assert "cp1_" not in repr(corpo)


def test_inicio_da_app_real_le_o_repositorio_de_cards_dos_agentes(
    app: Aplicacao, cliente: ClienteAsgi
) -> None:
    contrato = carregar_contrato()
    vazio = _get(cliente, f"/v1/inicio?seller_id={SELLER}", CAB_SELLER)
    assert erros_de_componente(contrato, "Inicio", vazio) == []
    assert vazio["data_referencia"] == "2018-08-20" and vazio["prioridades"] == []
    repositorio = app.state.servico_indicadores.repositorio_cards
    assert repositorio is app.state.servico_mercado.repositorio_cards
    for card in cards_de_exemplo():
        if card["seller_id"] == "seller_001":
            repositorio.salvar(card | {"seller_id": SELLER, "data_referencia": "2018-08-20"})
    cheio = _get(cliente, f"/v1/inicio?seller_id={SELLER}", CAB_SELLER)
    assert erros_de_componente(contrato, "Inicio", cheio) == []
    assert [p["card_id"] for p in cheio["prioridades"]] == [
        "card-review-0002",
        "card-reativacao-0001",
        "card-mercado-0001",
    ]
    fora = cliente.get("/v1/inicio?seller_id=" + "f" * 32, cabecalhos=CAB_ADMIN)
    assert fora.status == 404
    # O portão do Olist Plus vem do Mercado: o ex-assinante só vê o Reviews.
    for card in cards_de_exemplo():
        if card["seller_id"] == "seller_001":
            copia = card | {"seller_id": EX_ASSINANTE, "data_referencia": "2018-08-20"}
            repositorio.salvar(copia | {"card_id": "ex-" + card["card_id"]})
    ex = _get(cliente, f"/v1/inicio?seller_id={EX_ASSINANTE}", CAB_ADMIN)
    assert {p["agente"] for p in ex["prioridades"]} == {"reviews_alertas"}
    assert [i["id"] for i in ex["indicadores"]] == ["casos_em_aberto", "pedidos_atrasados"]
