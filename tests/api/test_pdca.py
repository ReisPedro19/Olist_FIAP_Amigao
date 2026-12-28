"""``GET`` e ``POST /v1/admin/pdca`` (tarefa 21.4; Req 22.4, 22.12, 7.8, 20.8, 23.2, 25.7).

Aplicação real com o ``ServicoPdcaApi`` de ``tests/api/apoio_pdca.py``: configuração real,
retrato real sobre linhas fixas e repositório em memória. Sem rede e sem data atual.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

import pytest

from olist.api.app import carregar_contrato, criar_app
from olist.api.autorizacao import exigir_administrador
from olist.api.rotas import pdca as rota
from olist.api.rotas.pdca import ServicoPdcaApi
from olist.nucleo.barramento import TIPOS_AUTORIZADOS
from olist.nucleo.configuracao.parametros import PARAMETROS_CALIBRAVEIS
from olist.observabilidade.log_estruturado import (
    EntradaLog,
    LogEstruturado,
    RepositorioLogEmMemoria,
)
from olist.observabilidade.pdca import EVENTO_RANKING_S3
from tests.api.apoio_pdca import MontagemApi, montar_api
from tests.api.cliente_asgi import ClienteAsgi, Resposta
from tests.api.contratos import erros_de_componente
from tests.observabilidade.apoio_pdca import CORTE, LIMIAR, MES, aplicar_valor

CAB_SELLER = {"X-Demo-Usuario": "seller:seller_001"}
CAB_ADMIN = {"X-Demo-Usuario": "admin-demo"}
CONTRATO = carregar_contrato()
ROTA = "/v1/admin/pdca"
ID = "pdca-2018-09"


def _cliente(servico: ServicoPdcaApi | None) -> ClienteAsgi:
    log = LogEstruturado(
        RepositorioLogEmMemoria(), relogio=lambda: datetime(2018, 10, 17, 12, tzinfo=UTC)
    )
    app = criar_app(
        ambiente="demo",
        auth_modo="simulado",
        log=log,
        sellers_demo=["seller_001"],
        servico_pdca=servico,
    )
    return ClienteAsgi(app)


def _listar(cliente: ClienteAsgi) -> list[dict[str, Any]]:
    resposta = cliente.get(ROTA, cabecalhos=CAB_ADMIN)
    assert resposta.status == 200, resposta.corpo
    corpo = resposta.json()
    assert erros_de_componente(CONTRATO, "CheckpointPdca", corpo["itens"][0]) == []
    itens: list[dict[str, Any]] = corpo["itens"]
    return itens


def _registrar(cliente: ClienteAsgi, corpo: dict[str, Any]) -> Resposta:
    return cliente.post(ROTA, json_corpo=corpo, cabecalhos=CAB_ADMIN)


def _todos_mantidos(item: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"nome": p["nome"], "decisao": "mantido"} for p in item["parametros_calibraveis"]]


@pytest.fixture
def m() -> MontagemApi:
    return montar_api()


@pytest.fixture
def cliente(m: MontagemApi) -> ClienteAsgi:
    return _cliente(m.servico)


# --------------------------------------------------------------------------- GET


def test_get_abre_o_checkpoint_do_mes_anterior_com_o_retrato_e_os_parametros(
    m: MontagemApi, cliente: ClienteAsgi
) -> None:
    (item,) = _listar(cliente)
    assert (item["id"], item["mes"], item["fechado"], item["responsavel"]) == (
        ID,
        "2018-09",
        False,
        None,
    )
    assert [p["nome"] for p in item["parametros_calibraveis"]] == [
        p.nome for p in PARAMETROS_CALIBRAVEIS
    ]
    retrato = item["retrato_metricas"]
    assert retrato["periodo"] == "2018-09" and retrato["corte"] == "2018-09-30"
    assert {i["indicador"] for i in retrato["indicadores"]} >= {"recompra"}
    assert [a["agente"] for a in retrato["metricas"]] == [
        "amigao",
        "reviews_alertas",
        "mercado",
        "reativacao",
    ]
    assert retrato["caminhos_sinais"] == list(TIPOS_AUTORIZADOS)  # 20.8
    assert retrato["vies_concentracao"]["execucoes_s3"] == 0  # 23.2
    assert "D-M5" in {t["id"] for t in retrato["temas_em_aberto"]}
    # IN-P13: a abertura grava o snapshot dos indicadores do mês, com o corte no fim dele.
    assert m.snapshots.gravados == [(CORTE, MES)]


def test_get_repetido_nao_reabre_nem_regrava_o_snapshot(
    m: MontagemApi, cliente: ClienteAsgi
) -> None:
    primeiro = _listar(cliente)
    aplicar_valor(m.viva, LIMIAR, 0.7)
    assert _listar(cliente) == primeiro
    assert len(m.snapshots.gravados) == 1


def test_get_sem_data_referencia_so_lista() -> None:
    m = montar_api(data_referencia=None)
    resposta = _cliente(m.servico).get(ROTA, cabecalhos=CAB_ADMIN)
    assert resposta.status == 200 and resposta.json() == {"itens": []}
    assert m.snapshots.gravados == []


def test_retrato_resume_o_vies_do_mercado_sem_seller() -> None:
    entrada = EntradaLog(
        id=1,
        ts=datetime(2018, 9, 12, tzinfo=UTC),
        correlacao="c",
        evento=EVENTO_RANKING_S3,
        agente="mercado",
        detalhes={"seller_id": "a" * 32, "data_referencia": "2018-09-12"},
        resultado={"substituicoes": 2, "exposicao_atendida": True, "limiar_concentracao": 0.675},
    )
    m = montar_api(entradas_log=[entrada])
    (item,) = _listar(_cliente(m.servico))
    vies = item["retrato_metricas"]["vies_concentracao"]
    assert (vies["execucoes_s3"], vies["substituicoes"]) == (1, 2)
    assert "a" * 32 not in repr(item)


# --------------------------------------------------------------------------- POST


def test_post_registra_decisoes_e_fecha_sem_mudar_a_configuracao(
    m: MontagemApi, cliente: ClienteAsgi
) -> None:
    (item,) = _listar(cliente)
    corpo = {
        "checkpoint_id": ID,
        "decisoes": {"plan": "Revisar D-M5.", "do": "Medir.", "check": "Ok.", "act": "Manter."},
        "parametros_calibraveis": _todos_mantidos(item),
        "fechar": True,
    }
    resposta = _registrar(cliente, corpo)
    assert resposta.status == 200, resposta.corpo
    fechado = resposta.json()
    assert erros_de_componente(CONTRATO, "CheckpointPdca", fechado) == []
    assert fechado["fechado"] is True and fechado["responsavel"] == "admin-demo"
    assert fechado["decisoes"]["act"] == "Manter."
    assert all(p["decisao"] == "mantido" for p in fechado["parametros_calibraveis"])
    assert fechado["retrato_metricas"] == item["retrato_metricas"]
    assert m.viva.vigente().versao == 1
    assert _listar(cliente)[0] == fechado


def test_alterado_so_fecha_depois_que_o_administrador_aplica_a_versao(
    m: MontagemApi, cliente: ClienteAsgi
) -> None:
    (item,) = _listar(cliente)
    revisoes = [
        {"nome": LIMIAR, "decisao": "alterado", "novo_valor": 0.7} if r["nome"] == LIMIAR else r
        for r in _todos_mantidos(item)
    ]
    registro = _registrar(cliente, {"checkpoint_id": ID, "parametros_calibraveis": revisoes})
    assert registro.status == 200
    proposto = next(p for p in registro.json()["parametros_calibraveis"] if p["nome"] == LIMIAR)
    assert proposto == {
        "nome": LIMIAR,
        "valor_efetivo": 0.675,
        "decisao": "alterado",
        "novo_valor": 0.7,
    }

    cedo = _registrar(cliente, {"checkpoint_id": ID, "fechar": True})
    assert cedo.status == 422
    assert cedo.json()["codigo"] == "CONFIG_INVALIDA"
    assert cedo.json()["detalhes"] == [{"campo": LIMIAR, "motivo": "alteracao_nao_aplicada"}]

    versao = aplicar_valor(m.viva, LIMIAR, 0.7)
    fechado = _registrar(cliente, {"checkpoint_id": ID, "fechar": True})
    assert fechado.status == 200, fechado.corpo
    assert fechado.json()["versoes_aprovadas"] == [versao]


def test_fechamento_incompleto_da_422_com_um_detalhe_por_parametro(
    cliente: ClienteAsgi,
) -> None:
    (item,) = _listar(cliente)
    faltando = _todos_mantidos(item)[3:]
    resposta = _registrar(
        cliente, {"checkpoint_id": ID, "parametros_calibraveis": faltando, "fechar": True}
    )
    assert resposta.status == 422
    corpo = resposta.json()
    assert corpo["codigo"] == "CONFIG_INVALIDA"
    assert corpo["detalhes"] == [
        {"campo": p["nome"], "motivo": "parametro_sem_revisao"}
        for p in item["parametros_calibraveis"][:3]
    ]
    assert _listar(cliente)[0] == item  # nada gravado


def test_registro_com_pii_e_recusado_sem_ecoar_o_valor(cliente: ClienteAsgi) -> None:
    _listar(cliente)
    resposta = _registrar(
        cliente, {"checkpoint_id": ID, "decisoes": {"plan": "Ligar para fulano@exemplo.com"}}
    )
    assert resposta.status == 422
    assert resposta.json()["detalhes"] == [{"campo": "decisoes.plan", "motivo": "pii_no_texto"}]
    assert "fulano" not in resposta.corpo.decode()


def test_checkpoint_inexistente_da_404(cliente: ClienteAsgi) -> None:
    resposta = _registrar(cliente, {"checkpoint_id": "pdca-2017-01"})
    assert resposta.status == 404
    assert resposta.json()["codigo"] == "RECURSO_NAO_ENCONTRADO"


@pytest.mark.parametrize(
    "corpo",
    [
        {},
        {"checkpoint_id": ID, "fechar": "true"},
        {"checkpoint_id": ID, "decisoes": {"plan": None}},
        {"checkpoint_id": ID, "decisoes": {"outra": "x"}},
        {"checkpoint_id": ID, "parametros_calibraveis": [{"nome": LIMIAR, "decisao": "talvez"}]},
        {"checkpoint_id": ID, "parametros_calibraveis": [{"nome": "x.y", "decisao": "mantido"}]},
        {
            "checkpoint_id": ID,
            "parametros_calibraveis": [
                {"nome": LIMIAR, "decisao": "alterado", "novo_valor": {"a": 1}}
            ],
        },
        {"checkpoint_id": ID, "extra": 1},
    ],
)
def test_corpo_fora_da_forma_da_400(cliente: ClienteAsgi, corpo: dict[str, Any]) -> None:
    _listar(cliente)
    resposta = _registrar(cliente, corpo)
    assert resposta.status == 400, resposta.corpo
    assert resposta.json()["codigo"] == "REQUISICAO_INVALIDA"


@pytest.mark.parametrize("fase", ["plan", "do", "check", "act"])
def test_fase_no_limite_de_2000_caracteres_e_aceita(cliente: ClienteAsgi, fase: str) -> None:
    _listar(cliente)
    resposta = _registrar(cliente, {"checkpoint_id": ID, "decisoes": {fase: "x" * 2000}})
    assert resposta.status == 200, resposta.corpo
    assert resposta.json()["decisoes"][fase] == "x" * 2000


@pytest.mark.parametrize("fase", ["plan", "do", "check", "act"])
def test_fase_acima_de_2000_caracteres_da_400_sem_eco(cliente: ClienteAsgi, fase: str) -> None:
    _listar(cliente)
    resposta = _registrar(cliente, {"checkpoint_id": ID, "decisoes": {fase: "y" * 2001}})
    assert resposta.status == 400, resposta.corpo
    assert resposta.json()["codigo"] == "REQUISICAO_INVALIDA"
    assert resposta.json()["detalhes"] == [
        {"campo": f"decisoes.{fase}", "motivo": "string_too_long"}
    ]
    assert b"y" * 50 not in resposta.corpo


# --------------------------------------------------------------------------- acesso e falha


@pytest.mark.parametrize("metodo", ["GET", "POST"])
def test_seller_recebe_403_e_nada_e_aberto(m: MontagemApi, metodo: str) -> None:
    cliente = _cliente(m.servico)
    if metodo == "GET":
        resposta = cliente.get(ROTA, cabecalhos=CAB_SELLER)
    else:
        resposta = cliente.post(ROTA, json_corpo={"checkpoint_id": ID}, cabecalhos=CAB_SELLER)
    assert resposta.status == 403
    assert resposta.json()["codigo"] == "ACESSO_NEGADO"
    assert m.servico.pdca.listar() == [] and m.snapshots.gravados == []


def test_as_duas_rotas_exigem_o_administrador_tambem_na_propria_rota() -> None:
    rotas = [r for r in rota.router.routes if getattr(r, "path", "") == ROTA]
    assert len(rotas) == 2
    for r in rotas:
        dependencias = [d.call for d in r.dependant.dependencies]  # type: ignore[attr-defined]
        assert exigir_administrador in dependencias


@pytest.mark.parametrize("metodo", ["GET", "POST"])
def test_sem_servico_responde_500(metodo: str) -> None:
    cliente = _cliente(None)
    if metodo == "GET":
        resposta = cliente.get(ROTA, cabecalhos=CAB_ADMIN)
    else:
        resposta = cliente.post(ROTA, json_corpo={"checkpoint_id": ID}, cabecalhos=CAB_ADMIN)
    assert resposta.status == 500
    assert resposta.json()["codigo"] == "ERRO_INTERNO"


def test_data_referencia_do_registro_e_a_vigente_no_pedido() -> None:
    dias = iter([date(2018, 10, 17), date(2018, 10, 25)])
    m = montar_api()
    servico = ServicoPdcaApi(data_referencia=lambda: next(dias), pdca=m.servico.pdca)
    cliente = _cliente(servico)
    _listar(cliente)
    _registrar(
        cliente,
        {"checkpoint_id": ID, "parametros_calibraveis": [{"nome": LIMIAR, "decisao": "mantido"}]},
    )
    revisado = next(p for p in m.servico.pdca.obter(ID).parametros if p.nome == LIMIAR)
    assert revisado.data_referencia == date(2018, 10, 25)
