"""``GET /v1/metricas`` e ``GET /v1/admin/orcamento-llm`` na aplicação real (tarefa 21.2).

``app_do_ambiente`` em ``demo`` sobre uma Base_Carga pequena (a do Amigão de
``test_app_do_ambiente``) e o Estado em ``tmp_path``. O seller pede uma análise e marca o Card
como útil. O Administrador lê as métricas: o Card, o feedback e a chamada ao LLM em Modo_Simulado
aparecem, e a resposta não traz identificador de seller, Card ou cliente. Sem rede, sem
credenciais e com a Data_Referencia de ``qualidade_carga`` (2018-08-29).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml

from olist.api.app import CONTRATO_OPENAPI
from olist.composicao import app_do_ambiente
from olist.dados.metricas_llm import EVENTO_CHAMADA_LLM
from tests.api.apoio_amigao import formulario
from tests.api.cliente_asgi import ClienteAsgi
from tests.api.contratos import erros_de_componente
from tests.api.test_app_do_ambiente import ambiente, ambiente_amigao  # noqa: F401  (fixtures)

SELLER = "seller_001"
CAB_SELLER = {"X-Demo-Usuario": f"seller:{SELLER}"}
CAB_ADMIN = {"X-Demo-Usuario": "admin-demo"}
ATOR = {"usuario_id": f"seller:{SELLER}", "papel": "seller"}
CONTRATO = yaml.safe_load(CONTRATO_OPENAPI.read_text(encoding="utf-8"))


@pytest.fixture
def ambiente_metricas(ambiente_amigao: Path) -> Path:  # noqa: F811
    """Acrescenta as duas Visões_Agente que ``v_metricas_agente`` lê, vazias."""
    con = duckdb.connect(str(ambiente_amigao / "carga.duckdb"))
    con.execute(
        "CREATE TABLE v_reviews_avaliacao (review_id VARCHAR, order_id VARCHAR, "
        "review_score INTEGER, review_creation_date TIMESTAMP)"
    )
    con.execute(
        "CREATE TABLE v_reativacao_pedido (order_id VARCHAR, cliente_pseudo VARCHAR, "
        "order_status VARCHAR, order_purchase_timestamp TIMESTAMP)"
    )
    con.close()
    return ambiente_amigao


def _analisar_e_marcar_util(cliente: ClienteAsgi) -> dict[str, Any]:
    r = cliente.post("/v1/agentes/amigao/analises", json_corpo=formulario(), cabecalhos=CAB_SELLER)
    assert r.status == 200, r.corpo
    card: dict[str, Any] = r.json()
    corpo = {
        "id_acao": "3f1c2d54-8a7e-4b0e-9d6a-1c2b3a4d5e00",
        "tipo": "feedback_util",
        "card_id": card["card_id"],
        "versao_card": card["versao_card"],
        "payload": {},
        "ator": ATOR,
    }
    assert cliente.post("/v1/acoes", json_corpo=corpo, cabecalhos=CAB_SELLER).status == 200
    return card


def test_metricas_da_app_real_trazem_o_card_o_feedback_e_a_chamada_ao_llm(
    ambiente_metricas: Path,
) -> None:
    app = app_do_ambiente([SELLER])
    cliente = ClienteAsgi(app)
    card = _analisar_e_marcar_util(cliente)

    # O Gateway de produção grava a chamada no Log_Estruturado, com a Data_Referencia.
    chamadas = [e for e in app.state.log.consultar() if e.evento == EVENTO_CHAMADA_LLM]
    assert chamadas, "o Gateway_LLM da raiz precisa gravar llm_chamada no log"
    assert {e.detalhes["data_referencia"] for e in chamadas} == {"2018-08-29"}

    r = cliente.get("/v1/metricas?agente=amigao", cabecalhos=CAB_ADMIN)
    assert r.status == 200, r.corpo
    corpo = r.json()
    assert erros_de_componente(CONTRATO, "Metricas", corpo) == []
    assert corpo["periodo"] == "2018-08"
    (amigao,) = corpo["agentes"]
    confianca = amigao["confianca"]
    assert confianca["alta"] + confianca["media"] + confianca["baixa"] == 1
    assert amigao["precisao"] == {"valor": 1.0, "motivo": None}
    (llm,) = amigao["llm"]
    assert llm["perfil"] == "simulado-padrao"
    tokens = sum(
        int(e.detalhes["tokens_entrada"]) + int(e.detalhes["tokens_saida"]) for e in chamadas
    )
    assert llm["tokens"] == tokens > 0
    assert llm["custo_estimado"] == 0.0

    texto = r.corpo.decode("utf-8")
    for proibido in (SELLER, card["card_id"], "cp1_", "prompt"):
        assert proibido not in texto

    # O mesmo OrcamentoLLM do Gateway responde o consumo do Amigão no mês da Data_Referencia.
    o = cliente.get("/v1/admin/orcamento-llm?agente=amigao", cabecalhos=CAB_ADMIN)
    assert o.status == 200, o.corpo
    orcamento = o.json()
    assert erros_de_componente(CONTRATO, "OrcamentoLlm", orcamento) == []
    assert (orcamento["agente"], orcamento["consumo"]) == ("amigao", tokens)
    assert orcamento["alerta"] is False


def test_sem_atividade_as_rotas_respondem_vazio_e_consumo_zero(ambiente_metricas: Path) -> None:
    cliente = ClienteAsgi(app_do_ambiente([SELLER]))
    r = cliente.get("/v1/metricas", cabecalhos=CAB_ADMIN)
    assert r.status == 200, r.corpo
    assert erros_de_componente(CONTRATO, "Metricas", r.json()) == []
    assert all(a["llm"] == [] for a in r.json()["agentes"])
    o = cliente.get("/v1/admin/orcamento-llm", cabecalhos=CAB_ADMIN)
    assert o.status == 200, o.corpo
    # Todos com o orçamento da Configuracao_Global e consumo zero: empate pelo id do agente.
    assert (o.json()["agente"], o.json()["consumo"], o.json()["alerta"]) == ("amigao", 0.0, False)


def test_seller_nao_le_as_metricas_da_app_real(ambiente_metricas: Path) -> None:
    cliente = ClienteAsgi(app_do_ambiente([SELLER]))
    for caminho in ("/v1/metricas", "/v1/admin/orcamento-llm"):
        r = cliente.get(caminho, cabecalhos=CAB_SELLER)
        assert (r.status, r.json()["codigo"]) == (403, "ACESSO_NEGADO")
