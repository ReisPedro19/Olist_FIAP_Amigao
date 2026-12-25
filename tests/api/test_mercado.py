"""``GET /v1/mercado/oportunidades`` e ``GET /v1/mercado/relatorio-semanal`` (tarefa 18.8; Req 42.8,
42.11, 42.12, 16.12, 16.13, 16.17 a 16.19, 16.21, 16.22, 17.4, 17.5).
Exemplos sobre o pipeline real (S1 a S4 sobre um banco da Carga_CSV com CSVs mínimos, o Estado em
memória migrado de verdade e o Gateway_LLM em Modo_Simulado). Os status e os esquemas de cada
resposta também estão em ``tests/contrato/test_openapi.py``. A Data_Referencia, a versão e os
relógios são injetados: sem rede, sem credenciais e sem data atual.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime
from typing import Any, Final

import duckdb
import pytest

from olist.agentes.mercado.pipeline import AnaliseMercado
from olist.api.app import CONTRATO_OPENAPI, carregar_contrato, criar_app
from olist.api.erros import CodigoErro
from olist.api.montador_card import violacoes_do_card
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.api.ambiente_acoes import conferir_erro_padronizado
from tests.api.apoio_mercado import (
    ASSINANTE,
    ASSINANTE_SEM_PEDIDO,
    NAO_ASSINANTE,
    QUINTA,
    REF,
    AnalisadorFixo,
    Montagem,
    analise_de_exemplo,
    configuracao_viva,
    estado_em_memoria,
    montar,
)
from tests.api.cliente_asgi import ClienteAsgi
from tests.api.contratos import erros_de_schema_openapi

CONTRATO: Final = carregar_contrato(CONTRATO_OPENAPI)
OPORTUNIDADES: Final = "/v1/mercado/oportunidades"
RELATORIO: Final = "/v1/mercado/relatorio-semanal"
DE: Final = {nome: {"X-Demo-Usuario": f"seller:{nome}"} for nome in ("s1", "s2", "s3", "s4", "s5")}
ADMIN: Final = {"X-Demo-Usuario": "admin-demo"}


@pytest.fixture
def estado() -> Iterator[duckdb.DuckDBPyConnection]:
    con = estado_em_memoria()
    yield con
    con.close()


def _cliente(m: Montagem | None, servico: Any = None) -> ClienteAsgi:
    app = criar_app(
        ambiente="demo",
        auth_modo="simulado",
        log=LogEstruturado(
            RepositorioLogEmMemoria(), relogio=lambda: datetime(2018, 8, 20, tzinfo=UTC)
        ),
        sellers_demo=list(DE),
        servico_mercado=servico if servico is not None else (m.servico if m else None),
        configuracao=m.configuracao if m else None,
    )
    return ClienteAsgi(app)


def _valida(nome: str, corpo: Any) -> None:
    schema = CONTRATO["components"]["schemas"][nome]
    assert erros_de_schema_openapi(CONTRATO, schema, corpo) == []


def _oportunidades(c: ClienteAsgi, seller: str = ASSINANTE) -> dict[str, Any]:
    resposta = c.get(OPORTUNIDADES, cabecalhos=DE[seller])
    assert resposta.status == 200, resposta.corpo
    corpo: dict[str, Any] = resposta.json()
    _valida("Oportunidades", corpo)
    return corpo


# ------------------------------------------------------------------------------- assinante
def test_assinante_recebe_cards_validos_com_trilha_e_decisoes(
    estado: duckdb.DuckDBPyConnection,
) -> None:
    """Req 42.1, 48.3, F1: Card do Esquema_Card 1.1, com trilha S1 a S4 sem ``saida`` e as decisões
    dos três fatores do score."""
    m = montar(estado)
    corpo = _oportunidades(_cliente(m))
    assert corpo["assinante"] is True and corpo["data_referencia"] == REF.isoformat()
    assert 1 <= len(corpo["itens"]) <= 5
    for card in corpo["itens"]:
        assert violacoes_do_card(card) == []
        assert card["tipo"] == "mercado_oportunidade" and card["agente"] == "mercado"
        assert [e["etapa"] for e in card["trilha"]] == ["S1", "S2", "S3", "S4"]
        assert all("saida" not in e for e in card["trilha"])
        assert [d["regra"] for d in card["decisoes"]] == [
            "score_demanda",
            "score_espaco",
            "score_concorrencia",
        ]
        assert card["estado"] == card["corpo"]["status"] == "nova"
        assert card["acoes_permitidas"]
        assert card["corpo"]["origem"] == {
            "data_referencia": REF.isoformat(),
            "n_amostra": card["n"],
        }


def test_o_limiar_das_decisoes_e_o_peso_efetivo_da_versao_do_card(
    estado: duckdb.DuckDBPyConnection,
) -> None:
    """Property 66 (exemplo): ``limiar`` é o peso da Configuracao_Agente da ``versao_config``."""
    m = montar(estado)
    card = _oportunidades(_cliente(m))["itens"][0]
    pesos = m.configuracao.na_versao(card["versao_config"]).valores_llm("mercado")["ranking"][
        "pesos"
    ]
    assert {d["regra"]: d["limiar"] for d in card["decisoes"]} == {
        "score_demanda": pesos["demanda"],
        "score_espaco": pesos["espaco"],
        "score_concorrencia": pesos["concorrencia"],
    }


def test_o_card_nao_expoe_campos_internos_do_log(estado: duckdb.DuckDBPyConnection) -> None:
    """Req 16.22: ``motivo_inclusao`` e ``omitidas_por_corte`` ficam só no Log_Estruturado."""
    texto = json.dumps(_oportunidades(_cliente(montar(estado))))
    assert "motivo_inclusao" not in texto and "omitidas_por_corte" not in texto


def test_lista_curta_informa_quantos_pares_atingiram_o_piso(
    estado: duckdb.DuckDBPyConnection,
) -> None:
    """Req 17.4, 42.4: com menos de 5 itens a resposta e o Card dizem quantos atingiram o piso."""
    corpo = _oportunidades(_cliente(montar(estado)))
    assert len(corpo["itens"]) < 5
    assert corpo["atingiram_piso"] == 4
    assert {c["corpo"]["ranking"]["atingiram_piso"] for c in corpo["itens"]} == {4}
    assert corpo["motivo_lista_vazia"] is None


def test_o_card_fica_no_repositorio_para_o_servico_de_acoes(
    estado: duckdb.DuckDBPyConnection,
) -> None:
    m = montar(estado)
    card = _oportunidades(_cliente(m))["itens"][0]
    assert m.cards.obter(card["card_id"]) == card


def test_a_segunda_leitura_devolve_o_mesmo_card_sem_recalcular(
    estado: duckdb.DuckDBPyConnection,
) -> None:
    """O ranking é calculado uma vez por (Data_Referencia, versao_config) e guardado."""
    analisador = AnalisadorFixo({ASSINANTE: analise_de_exemplo()})
    m = montar(estado)
    servico = replace(m.servico, analisador=analisador)
    c = _cliente(m, servico)
    primeira, segunda = _oportunidades(c), _oportunidades(c)
    assert analisador.chamadas == 1
    assert [x["card_id"] for x in primeira["itens"]] == [x["card_id"] for x in segunda["itens"]]
    assert [x["versao_card"] for x in segunda["itens"]] == [1]


def test_nova_versao_de_configuracao_recalcula_e_mantem_o_estado_do_card(
    estado: duckdb.DuckDBPyConnection,
) -> None:
    """Card guardado em outra ``versao_config`` nasce de novo com ``versao_card + 1`` e herda o
    estado que o Serviço de Ações tinha gravado."""
    m = montar(estado)
    c = _cliente(m)
    card = _oportunidades(c)["itens"][0]
    guardado = {**card, "estado": "interesse", "versao_config": card["versao_config"] - 1}
    guardado["corpo"] = {**card["corpo"], "status": "interesse"}
    m.cards.salvar(guardado)
    novo = _oportunidades(c)["itens"][0]
    assert novo["versao_card"] == card["versao_card"] + 1
    assert novo["estado"] == novo["corpo"]["status"] == "interesse"
    assert violacoes_do_card(novo) == []


# ----------------------------------------------------------------- ignorar e registrar interesse
def _par_do_topo(m: Montagem) -> tuple[str, str]:
    topo = _oportunidades(_cliente(m))["itens"][0]["corpo"]
    return str(topo["categoria"]), str(topo["uf"])


def test_oportunidade_ignorada_fica_oculta_na_data_referencia(
    estado: duckdb.DuckDBPyConnection,
) -> None:
    """Req 17.10: ``ignorar`` oculta a oportunidade, lida de ``interesse_mercado``. O piso e o
    motivo não mudam: a lista não fica vazia por falta de amostra."""
    m = montar(estado)
    categoria, uf = _par_do_topo(m)
    m2 = montar(estado)
    m2.registrar_interesse(ASSINANTE, categoria, uf, "ignorar")
    corpo = _oportunidades(_cliente(m2))
    assert corpo["itens"] == []
    assert corpo["atingiram_piso"] == 4 and corpo["motivo_lista_vazia"] is None


def test_ignorada_em_outra_data_referencia_nao_oculta(estado: duckdb.DuckDBPyConnection) -> None:
    """A oportunidade ignorada volta na próxima Data_Referencia (a linha é de outra data)."""
    m = montar(estado)
    categoria, uf = _par_do_topo(m)
    m2 = montar(estado)
    m2.registrar_interesse(ASSINANTE, categoria, uf, "ignorar", ref=date(2018, 8, 19))
    assert len(_oportunidades(_cliente(m2))["itens"]) == 1


def test_ignorar_de_outro_seller_nao_oculta(estado: duckdb.DuckDBPyConnection) -> None:
    m = montar(estado)
    categoria, uf = _par_do_topo(m)
    m2 = montar(estado)
    m2.registrar_interesse("s1", categoria, uf, "ignorar")
    assert len(_oportunidades(_cliente(m2))["itens"]) == 1


@pytest.mark.parametrize(
    ("acao", "estado_esperado"), [("seguir", "seguida"), ("registrar_interesse", "interesse")]
)
def test_o_estado_do_card_vem_de_interesse_mercado(
    estado: duckdb.DuckDBPyConnection, acao: str, estado_esperado: str
) -> None:
    m = montar(estado)
    categoria, uf = _par_do_topo(m)
    m2 = montar(estado)
    m2.registrar_interesse(ASSINANTE, categoria, uf, acao)
    card = _oportunidades(_cliente(m2))["itens"][0]
    assert card["estado"] == card["corpo"]["status"] == estado_esperado
    assert violacoes_do_card(card) == []


# ------------------------------------------------------------------------- não assinante
@pytest.mark.parametrize("seller", [NAO_ASSINANTE, "s4"], ids=["sem-assinatura", "vencida"])
def test_nao_assinante_recebe_o_estado_disponivel_para_assinantes(
    estado: duckdb.DuckDBPyConnection, seller: str
) -> None:
    """Req 42.11 e 42.12: 200 com ``assinante = false``, sem itens e sem motivo. O pipeline para
    no portão: nenhuma execução do S3 vai ao log (R-12)."""
    m = montar(estado)
    corpo = _oportunidades(_cliente(m), seller)
    assert corpo == {
        "seller_id": seller,
        "data_referencia": REF.isoformat(),
        "assinante": False,
        "motivo_lista_vazia": None,
        "perfil_insuficiente": False,
        "atingiram_piso": None,
        "itens": [],
    }
    assert m.eventos("mercado_s3_ranking") == []


# ----------------------------------------------------------------------- lista vazia e origem
def test_sem_carga_o_motivo_vem_do_s1(estado: duckdb.DuckDBPyConnection) -> None:
    """Req 42.5: ``sem_carga`` é do S1. O S3 não roda, então ``atingiram_piso`` é nulo."""
    m = montar(estado, carga_id=None)
    corpo = _oportunidades(_cliente(m))
    assert corpo["motivo_lista_vazia"] == "sem_carga" and corpo["itens"] == []
    assert corpo["atingiram_piso"] is None and corpo["assinante"] is True
    assert m.eventos("mercado_s3_ranking") == []


def test_sem_data_referencia_o_motivo_vem_do_s1_e_a_data_e_nula(
    estado: duckdb.DuckDBPyConnection,
) -> None:
    """Req 42.5, 42.8: ``sem_data_referencia`` com ``data_referencia`` nula (OpenAPI 1.8.0)."""
    corpo = _oportunidades(_cliente(montar(estado, data=None)))
    assert corpo["data_referencia"] is None
    assert corpo["motivo_lista_vazia"] == "sem_data_referencia" and corpo["itens"] == []
    assert corpo["atingiram_piso"] is None and corpo["perfil_insuficiente"] is False


def test_s1_sem_amostra_no_piso_informa_amostra_insuficiente_do_s1(
    estado: duckdb.DuckDBPyConnection,
) -> None:
    """Nenhum par atinge a Amostra_Minima (16.9): o S1 não está apto e a origem é o S1."""
    corpo = _oportunidades(_cliente(montar(estado, minima=1000)))
    assert corpo["motivo_lista_vazia"] == "amostra_insuficiente" and corpo["itens"] == []


def test_s3_vazio_com_s1_apto_informa_amostra_insuficiente_do_s3(
    estado: duckdb.DuckDBPyConnection,
) -> None:
    """Req 42.5: com o S1 apto, só o S3 emite o motivo. ``atingiram_piso`` vem do S3 (zero)."""
    real = analise_de_exemplo()
    assert real.atualidade is not None and real.atualidade.apto and real.ranking is not None
    vazio = replace(
        real,
        ranking=replace(real.ranking, oportunidades=(), ranking_completo=(), atingiram_piso=0),
        explicacao=None,
    )
    assert vazio.atualidade.apto
    m = montar(estado)
    servico = replace(m.servico, analisador=AnalisadorFixo({ASSINANTE: vazio}))
    corpo = _oportunidades(_cliente(m, servico))
    assert corpo["motivo_lista_vazia"] == "amostra_insuficiente" and corpo["itens"] == []
    assert corpo["atingiram_piso"] == 0


def test_perfil_insuficiente_e_aviso_da_lista_e_nao_motivo(
    estado: duckdb.DuckDBPyConnection,
) -> None:
    """Req 16.19, D-M4: assinante sem pedido tem perfil incompleto, e a lista segue com itens."""
    corpo = _oportunidades(_cliente(montar(estado)), ASSINANTE_SEM_PEDIDO)
    assert corpo["perfil_insuficiente"] is True
    assert corpo["itens"] and corpo["motivo_lista_vazia"] is None


def test_perfil_insuficiente_com_s1_sem_apto_nao_vira_motivo(
    estado: duckdb.DuckDBPyConnection,
) -> None:
    corpo = _oportunidades(_cliente(montar(estado, carga_id=None)), ASSINANTE_SEM_PEDIDO)
    assert corpo["perfil_insuficiente"] is True
    assert corpo["motivo_lista_vazia"] == "sem_carga"


# ----------------------------------------------------------------------------- Log_Estruturado
def test_cada_execucao_do_s3_grava_o_para_log_e_os_descartados(
    estado: duckdb.DuckDBPyConnection,
) -> None:
    """Req 16.21 e 16.22: um evento por execução (a segunda leitura usa o ranking guardado)."""
    m = montar(estado)
    c = _cliente(m)
    _oportunidades(c)
    _oportunidades(c)
    [evento] = m.eventos("mercado_s3_ranking")
    assert evento.agente == "mercado" and evento.subagente == "concorrencia_ranking"
    assert set(evento.resultado) == {
        "limiar_concentracao",
        "corte_por_categoria",
        "exposicao_minima",
        "total_baixas_universo",
        "total_baixas_top5",
        "substituicoes",
        "omitidas_por_corte",
        "exposicao_atendida",
        "itens",
    }
    assert {i["motivo_inclusao"] for i in evento.resultado["itens"]} <= {"ranking", "exposicao"}
    assert evento.detalhes["descartados_incompletos"] == 0
    assert evento.detalhes["seller_id"] == ASSINANTE
    assert evento.versao_config == m.configuracao.vigente().versao


# --------------------------------------------------------------------------------------- erros
def test_seller_so_le_o_proprio_seller_id(estado: duckdb.DuckDBPyConnection) -> None:
    c = _cliente(montar(estado))
    for caminho in (OPORTUNIDADES, RELATORIO):
        resposta = c.get(f"{caminho}?seller_id={ASSINANTE}", cabecalhos=DE["s1"])
        conferir_erro_padronizado(resposta, CodigoErro.ACESSO_NEGADO, 403)


def test_administrador_precisa_informar_o_seller(estado: duckdb.DuckDBPyConnection) -> None:
    c = _cliente(montar(estado))
    for caminho in (OPORTUNIDADES, RELATORIO):
        conferir_erro_padronizado(
            c.get(caminho, cabecalhos=ADMIN), CodigoErro.REQUISICAO_INVALIDA, 400
        )
    resposta = c.get(f"{OPORTUNIDADES}?seller_id={ASSINANTE}", cabecalhos=ADMIN)
    assert resposta.status == 200 and resposta.json()["seller_id"] == ASSINANTE


def test_sem_identidade_responde_401(estado: duckdb.DuckDBPyConnection) -> None:
    c = _cliente(montar(estado))
    for caminho in (OPORTUNIDADES, RELATORIO):
        conferir_erro_padronizado(c.get(caminho, cabecalhos={}), CodigoErro.NAO_AUTENTICADO, 401)


def test_agente_desabilitado_responde_409(estado: duckdb.DuckDBPyConnection) -> None:
    m = montar(estado, configuracao=configuracao_viva(habilitado=False))
    resposta = _cliente(m).get(OPORTUNIDADES, cabecalhos=DE[ASSINANTE])
    conferir_erro_padronizado(resposta, CodigoErro.AGENTE_DESABILITADO, 409)


def test_falha_de_etapa_responde_500_sem_estimativa_e_sem_card(
    estado: duckdb.DuckDBPyConnection,
) -> None:
    """R-21: erro de SQL ou REGRA vira ``ERRO_INTERNO``. O log guarda só o tipo da exceção."""
    m = montar(estado)
    servico = replace(
        m.servico, analisador=AnalisadorFixo({}, falha=lambda: RuntimeError("segredo-do-banco"))
    )
    resposta = _cliente(m, servico).get(OPORTUNIDADES, cabecalhos=DE[ASSINANTE])
    corpo = conferir_erro_padronizado(resposta, CodigoErro.ERRO_INTERNO, 500)
    assert "segredo-do-banco" not in json.dumps(corpo)
    [evento] = m.eventos("mercado_etapa_falhou")
    assert evento.resultado == {"excecao": "RuntimeError"}
    assert m.cards.ultimo_do_seller(ASSINANTE, "mercado_oportunidade") is None


def test_card_fora_do_esquema_e_descartado_com_card_invalido(
    estado: duckdb.DuckDBPyConnection,
) -> None:
    """Req 46.6: o Montador descarta o Card inválido. Aqui o S4 devolve um título vazio."""
    real = analise_de_exemplo()
    assert real.explicacao is not None
    ruim = replace(
        real,
        explicacao=replace(
            real.explicacao, itens=tuple(replace(i, titulo="") for i in real.explicacao.itens)
        ),
    )
    m = montar(estado)
    servico = replace(m.servico, analisador=AnalisadorFixo({ASSINANTE: ruim}))
    resposta = _cliente(m, servico).get(OPORTUNIDADES, cabecalhos=DE[ASSINANTE])
    conferir_erro_padronizado(resposta, CodigoErro.CARD_INVALIDO, 500)
    assert m.cards.ultimo_do_seller(ASSINANTE, "mercado_oportunidade") is None


def test_sem_o_servico_a_rota_responde_500() -> None:
    c = _cliente(None)
    for caminho in (OPORTUNIDADES, RELATORIO):
        conferir_erro_padronizado(c.get(caminho, cabecalhos=DE["s1"]), CodigoErro.ERRO_INTERNO, 500)


# ----------------------------------------------------------------------------------- relatório
def _gerar(m: Montagem, dia: date = QUINTA) -> Any:
    return m.servico.gerar_relatorio_semanal(dia, correlacao="c-teste")


def test_sem_relatorio_responde_404(estado: duckdb.DuckDBPyConnection) -> None:
    resposta = _cliente(montar(estado)).get(RELATORIO, cabecalhos=DE[ASSINANTE])
    conferir_erro_padronizado(resposta, CodigoErro.RECURSO_NAO_ENCONTRADO, 404)


def test_relatorio_traz_cards_no_lugar_das_oportunidades_do_s3(
    estado: duckdb.DuckDBPyConnection,
) -> None:
    """R8 de ``mercado-relatorio-semanal``: ``conteudo.oportunidades`` vira Cards na leitura."""
    m = montar(estado)
    resultado = _gerar(m)
    assert resultado.saida.gerado
    resposta = _cliente(m).get(RELATORIO, cabecalhos=DE[ASSINANTE])
    assert resposta.status == 200, resposta.corpo
    corpo = resposta.json()
    _valida("RelatorioSemanal", corpo)
    assert corpo["data_referencia"] == QUINTA.isoformat() and corpo["seller_id"] == ASSINANTE
    cards = corpo["conteudo"]["oportunidades"]
    assert cards and all(violacoes_do_card(c) == [] for c in cards)
    assert all(c["tipo"] == "mercado_oportunidade" for c in cards)
    assert corpo["conteudo"]["perfil_insuficiente"] is False
    assert corpo["conteudo"]["atingiram_piso"] >= len(cards)
    assert corpo["conteudo"]["janela"]["fim"] == QUINTA.isoformat()


def test_relatorio_repete_a_flag_perfil_insuficiente(estado: duckdb.DuckDBPyConnection) -> None:
    """Req 17.5, 16.19: a flag guardada com o ranking volta em ``conteudo``."""
    m = montar(estado)
    _gerar(m)
    corpo = _cliente(m).get(RELATORIO, cabecalhos=DE[ASSINANTE_SEM_PEDIDO]).json()
    _valida("RelatorioSemanal", corpo)
    assert corpo["conteudo"]["perfil_insuficiente"] is True


def test_relatorio_de_outro_dia_da_semana_nao_existe(estado: duckdb.DuckDBPyConnection) -> None:
    m = montar(estado)
    _gerar(m, date(2018, 8, 22))
    resposta = _cliente(m).get(RELATORIO, cabecalhos=DE[ASSINANTE])
    conferir_erro_padronizado(resposta, CodigoErro.RECURSO_NAO_ENCONTRADO, 404)


def test_relatorio_sem_assinatura_vigente_responde_404(estado: duckdb.DuckDBPyConnection) -> None:
    """O assinante que deixou de assinar não lê o relatório antigo: 404, sem dizer por quê."""
    m = montar(estado)
    _gerar(m)
    m.data[0] = date(2019, 1, 5)  # s2 assinou até 2018-12-31
    resposta = _cliente(m).get(RELATORIO, cabecalhos=DE[ASSINANTE])
    conferir_erro_padronizado(resposta, CodigoErro.RECURSO_NAO_ENCONTRADO, 404)


def test_o_relatorio_so_traz_o_conteudo_do_proprio_seller(
    estado: duckdb.DuckDBPyConnection,
) -> None:
    m = montar(estado)
    _gerar(m)
    corpo = _cliente(m).get(RELATORIO, cabecalhos=DE["s1"]).json()
    assert corpo["seller_id"] == "s1"
    assert {c["seller_id"] for c in corpo["conteudo"]["oportunidades"]} <= {"s1"}


def test_o_orquestrador_roteia_o_evento_semanal_ao_agente_do_mercado(
    estado: duckdb.DuckDBPyConnection,
) -> None:
    """Req 1.5: o evento chega ao ``AgenteMercado`` pela tabela. Fora da quinta, nada é gravado."""
    m = montar(estado)
    resultado = _gerar(m, date(2018, 8, 22))
    assert resultado.status == "encaminhado" and resultado.saida.gerado is False
    assert estado.execute("SELECT count(*) FROM estado.relatorio_semanal").fetchone() == (0,)
    resultado = _gerar(m)
    assert resultado.agente == "mercado" and resultado.saida.gerado is True
    assert resultado.saida.relatorios_gravados == 3


def test_analise_de_exemplo_e_do_pipeline_real() -> None:
    assert isinstance(analise_de_exemplo(), AnaliseMercado)
