"""``GET /v1/log`` e a Fila de Análise Humana na app montada pela raiz de composição (tarefa 21.5;
Req 22.8, 22.14, 20.7).

``app_do_ambiente`` em ``demo``, sobre uma Base_Carga pequena em ``tmp_path``, sem rede e sem
data atual. O seller faz uma análise do Amigão e o log dela aparece só para ele e para o
Administrador, sem ``prompt`` e sem segredo. A Fila de Análise Humana está ligada.
"""

from __future__ import annotations

import pytest

from olist.api.app import CONTRATO_OPENAPI, carregar_contrato
from olist.composicao import app_do_ambiente
from tests.api.apoio_amigao import formulario
from tests.api.cliente_asgi import ClienteAsgi
from tests.api.contratos import erros_de_componente
from tests.api.test_app_do_ambiente import (  # noqa: F401 (fixtures)
    ANALISE,
    SELLER_DEMO,
    ambiente,
    ambiente_amigao,
)

pytestmark = pytest.mark.integracao

CONTRATO = carregar_contrato(CONTRATO_OPENAPI)
OUTRO = "seller_002"
CAB = {"X-Demo-Usuario": f"seller:{SELLER_DEMO}"}
CAB_OUTRO = {"X-Demo-Usuario": f"seller:{OUTRO}"}
ADMIN = {"X-Demo-Usuario": "admin-demo"}


@pytest.mark.usefixtures("ambiente_amigao")
def test_o_log_da_analise_e_do_seller_que_a_pediu() -> None:
    app = app_do_ambiente([SELLER_DEMO, OUTRO])
    cliente = ClienteAsgi(app)
    analise = cliente.post(ANALISE, json_corpo=formulario(), cabecalhos=CAB)
    assert analise.status == 200, analise.corpo
    correlacao = analise.cabecalhos["x-correlacao"]

    do_seller = cliente.get("/v1/log?limite=100", cabecalhos=CAB)
    assert do_seller.status == 200
    itens = do_seller.json()["itens"]
    assert itens, "a análise do seller grava entradas no log"
    assert {i["correlacao"] for i in itens} == {correlacao}
    assert "amigao_analise" in {i["tipo_evento"] for i in itens}
    for item in itens:
        assert erros_de_componente(CONTRATO, "EntradaLog", item) == []
        assert "prompt" not in item and "resposta" not in item

    assert cliente.get("/v1/log", cabecalhos=CAB_OUTRO).json()["itens"] == []

    reconstituida = cliente.get(f"/v1/log?limite=100&correlacao={correlacao}", cabecalhos=ADMIN)
    assert reconstituida.json()["itens"] == itens
    todas = cliente.get("/v1/log?limite=100", cabecalhos=ADMIN).json()
    assert "api_subida" in {i["tipo_evento"] for i in todas["itens"]}
    assert todas["total"] > len(itens)
    assert app.state.autoria.de(correlacao) is None  # a requisição acabou


@pytest.mark.usefixtures("ambiente")
def test_a_fila_de_analise_humana_esta_ligada() -> None:
    app = app_do_ambiente([SELLER_DEMO])
    cliente = ClienteAsgi(app)
    lista = cliente.get("/v1/analise-humana", cabecalhos=ADMIN)
    assert lista.status == 200
    assert lista.json() == {"itens": []}
    inexistente = cliente.post(
        "/v1/analise-humana/ah-0001/decisao", json_corpo={"decisao": "sem_acao"}, cabecalhos=ADMIN
    )
    assert inexistente.status == 404
    assert app.state.fila_analise_humana is app.state.servico_reviews.fila
    assert cliente.get("/v1/analise-humana", cabecalhos=CAB).status == 403
