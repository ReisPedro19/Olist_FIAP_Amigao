"""Fila de Análise Humana na API (tarefa 21.5; R-10, Req 20.6, 20.7, 44.9).

Exemplos na aplicação real em Modo_Simulado: só o Administrador lista e decide; a decisão vai ao
Log_Estruturado com o responsável da identidade e não aciona agente; o mesmo padrão volta a valer
depois da decisão.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI

from olist.api.app import CONTRATO_OPENAPI, carregar_contrato
from olist.api.erros import ErroApi, tratar_erro_api
from olist.api.identidade import AutenticadorSimulado
from olist.api.rotas import analise_humana
from tests.api.apoio_log import (
    CAB_ADMIN,
    CAB_S1,
    S1,
    SEGREDO,
    MontagemLog,
    sinal_padrao_seller,
    sinal_padrao_uf,
)
from tests.api.cliente_asgi import ClienteAsgi
from tests.api.contratos import erros_de_componente

CONTRATO = carregar_contrato(CONTRATO_OPENAPI)
LISTA = "/v1/analise-humana"
DECIDIR_1 = "/v1/analise-humana/ah-0001/decisao"


def _conferir(item: dict[str, Any]) -> None:
    assert erros_de_componente(CONTRATO, "ItemAnaliseHumana", item) == []


def test_administrador_lista_a_fila_em_ordem_de_id_com_o_payload_do_sinal() -> None:
    m = MontagemLog()
    resposta = m.get(LISTA, CAB_ADMIN)
    assert resposta.status == 200
    itens = resposta.json()["itens"]
    assert [(i["id"], i["status"], i["decisao"]) for i in itens] == [
        ("ah-0001", "pendente", None),
        ("ah-0002", "decidido", "sem_acao"),
    ]
    assert itens[0]["sinal"] == sinal_padrao_uf()["payload"]
    # o seller_id de 32 hexadecimais do padrão por seller sai inteiro (não é segredo)
    assert itens[1]["sinal"] == sinal_padrao_seller()["payload"]
    for item in itens:
        _conferir(item)


@pytest.mark.parametrize(("status", "ids"), [("pendente", ["ah-0001"]), ("decidido", ["ah-0002"])])
def test_filtro_por_status(status: str, ids: list[str]) -> None:
    itens = MontagemLog().get(f"{LISTA}?status={status}", CAB_ADMIN).json()["itens"]
    assert [i["id"] for i in itens] == ids


def test_status_fora_do_enum_da_400() -> None:
    resposta = MontagemLog().get(f"{LISTA}?status=aberto", CAB_ADMIN)
    assert resposta.status == 400
    assert resposta.json()["detalhes"][0]["campo"] == "status"


def test_decisao_registra_o_responsavel_da_identidade_e_vai_ao_log() -> None:
    m = MontagemLog()
    resposta = m.post(DECIDIR_1, {"decisao": "piloto_mercado"})
    assert resposta.status == 200
    item = resposta.json()
    _conferir(item)
    assert (item["status"], item["decisao"], item["responsavel"]) == (
        "decidido",
        "piloto_mercado",
        "admin-demo",
    )
    decisoes = [e for e in m.log.consultar() if e.evento == "analise_humana_decidida"]
    assert [(e.detalhes["item_id"], e.decisao_humana) for e in decisoes][-1] == (
        "ah-0001",
        {"decisao": "piloto_mercado", "responsavel": "admin-demo"},
    )
    assert m.fila.padrao_pendente("reviews_alertas", "uf", "AM") is False


def test_decisao_nao_aciona_agente_e_so_grava_a_decisao() -> None:
    """Req 20.7: depois da decisão, o log só ganhou ``analise_humana_decidida``."""
    m = MontagemLog()
    antes = {e.id for e in m.log.consultar()}
    m.post(DECIDIR_1, {"decisao": "revisao_pdca"})
    novas = [e.evento for e in m.log.consultar() if e.id not in antes]
    assert novas == ["analise_humana_decidida"]


@pytest.mark.parametrize("decisao", ["piloto_mercado", "revisao_pdca", "sem_acao"])
def test_as_tres_saidas_sao_aceitas(decisao: str) -> None:
    assert MontagemLog().post(DECIDIR_1, {"decisao": decisao}).json()["decisao"] == decisao


def test_item_ja_decidido_da_422_e_nao_muda() -> None:
    m = MontagemLog()
    resposta = m.post("/v1/analise-humana/ah-0002/decisao", {"decisao": "piloto_mercado"})
    assert resposta.status == 422
    corpo = resposta.json()
    assert corpo["codigo"] == "ACAO_NAO_PERMITIDA"
    assert corpo["detalhes"] == [{"campo": "id", "motivo": "ja_decidido"}]
    assert m.fila.listar("decidido")[0].decisao == "sem_acao"


def test_decidir_duas_vezes_da_422_na_segunda() -> None:
    m = MontagemLog()
    assert m.post(DECIDIR_1, {"decisao": "sem_acao"}).status == 200
    assert m.post(DECIDIR_1, {"decisao": "sem_acao"}).status == 422


def test_item_inexistente_da_404() -> None:
    resposta = MontagemLog().post("/v1/analise-humana/ah-9999/decisao", {"decisao": "sem_acao"})
    assert resposta.status == 404
    assert resposta.json()["codigo"] == "RECURSO_NAO_ENCONTRADO"


@pytest.mark.parametrize(
    "corpo",
    [
        {"decisao": "aprovar"},
        {"decisao": "SEM_ACAO"},
        {"decisao": None},
        {},
        {"decisao": "sem_acao", "responsavel": "outra-pessoa"},
        {"decisao": ["sem_acao"]},
        b"{nao-e-json",
    ],
)
def test_corpo_fora_da_forma_da_400_e_nada_muda(corpo: Any) -> None:
    m = MontagemLog()
    resposta = m.post(DECIDIR_1, corpo)
    assert resposta.status == 400
    assert resposta.json()["codigo"] == "REQUISICAO_INVALIDA"
    assert m.fila.listar("pendente")[0].id == "ah-0001"


def test_responsavel_nao_vem_do_corpo() -> None:
    m = MontagemLog()
    m.post(DECIDIR_1, {"decisao": "sem_acao", "responsavel": "outra"})
    assert m.fila.listar("pendente")[0].responsavel is None


@pytest.mark.parametrize(
    ("metodo", "caminho"), [("GET", LISTA), ("POST", DECIDIR_1), ("POST", "/v1/analise-humana/x")]
)
def test_seller_recebe_403_e_nada_muda(metodo: str, caminho: str) -> None:
    m = MontagemLog()
    if metodo == "GET":
        resposta = m.get(caminho, CAB_S1)
    else:
        resposta = m.post(caminho, {"decisao": "sem_acao"}, CAB_S1)
    assert resposta.status == 403
    assert resposta.json()["codigo"] == "ACESSO_NEGADO"
    assert m.fila.listar("pendente")[0].id == "ah-0001"


def test_a_rota_repete_a_regra_de_papel_sem_o_middleware() -> None:
    """Defesa em profundidade: sem o ``AutorizacaoAdminMiddleware``, a dependência da rota ainda
    nega o seller (403) nas duas operações."""
    app = FastAPI()
    app.include_router(analise_humana.router)
    app.add_exception_handler(ErroApi, tratar_erro_api)
    app.state.autenticador = AutenticadorSimulado([S1])
    app.state.fila_analise_humana = MontagemLog().fila
    cliente = ClienteAsgi(app)
    assert cliente.get(LISTA, cabecalhos=CAB_S1).status == 403
    negado = cliente.post(DECIDIR_1, json_corpo={"decisao": "sem_acao"}, cabecalhos=CAB_S1)
    assert negado.status == 403
    assert cliente.get(LISTA, cabecalhos=CAB_ADMIN).status == 200


def test_sem_identidade_da_401() -> None:
    m = MontagemLog()
    assert m.get(LISTA, {}).status == 401
    assert m.post(DECIDIR_1, {"decisao": "sem_acao"}, {}).status == 401


def test_sem_fila_instalada_as_rotas_dao_500() -> None:
    m = MontagemLog(sem_fila=True)
    assert m.get(LISTA, CAB_ADMIN).json()["codigo"] == "ERRO_INTERNO"
    assert m.post(DECIDIR_1, {"decisao": "sem_acao"}).status == 500


def test_segredo_sob_chave_de_segredo_no_sinal_nao_sai() -> None:
    """Segunda barreira: o Barramento já recusa campo extra, mas a saída omite pelo nome."""
    m = MontagemLog()
    item = m.fila.listar("pendente")[0]
    item.sinal["payload"]["api_key"] = SEGREDO
    assert SEGREDO not in m.get(LISTA, CAB_ADMIN).corpo.decode()


def test_decisao_do_administrador_nao_aparece_no_log_do_seller() -> None:
    m = MontagemLog()
    m.post(DECIDIR_1, {"decisao": "sem_acao"})
    tipos = {i["tipo_evento"] for i in m.get("/v1/log", CAB_S1).json()["itens"]}
    assert "analise_humana_decidida" not in tipos
    admin = m.get("/v1/log?tipo_evento=analise_humana_decidida", CAB_ADMIN).json()
    assert admin["total"] == 2  # a decisão do exemplo (ah-0002) e a desta requisição
