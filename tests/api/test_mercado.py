"""``GET /v1/mercado/oportunidades`` e ``GET /v1/mercado/relatorio-semanal`` (tarefa 18.8; Req 42.8,
42.11, 42.12, 16.12, 16.13, 16.17 a 16.19, 16.21, 16.22, 17.4, 17.5).
Exemplos sobre o pipeline real (S1 a S4 sobre um banco da Carga_CSV com CSVs mínimos, o Estado em
memória migrado de verdade e o Gateway_LLM em Modo_Simulado). Os status e os esquemas de cada
resposta também estão em ``tests/contrato/test_openapi.py``. A Data_Referencia, a versão e os
relógios são injetados: sem rede, sem credenciais e sem data atual.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import replace
from datetime import UTC, date, datetime
from typing import Any, Final

import duckdb
import pytest

from olist.agentes.mercado.pipeline import AnaliseMercado
from olist.agentes.mercado.s4_explicador import aviso_da_lista
from olist.api.app import CONTRATO_OPENAPI, carregar_contrato, criar_app
from olist.api.erros import CodigoErro
from olist.api.montador_card import violacoes_do_card
from olist.composicao.acoes import montar_servico_acoes
from olist.composicao.mercado_app import montar_efeitos_mercado_da_app
from olist.nucleo.acoes import Card, PedidoAcao, RepositorioCardsEmMemoria
from olist.nucleo.estados_card import PayloadAcao
from olist.observabilidade.log_estruturado import (
    VALOR_OMITIDO,
    LogEstruturado,
    RepositorioLogEmMemoria,
)
from tests.api.ambiente_acoes import conferir_erro_padronizado
from tests.api.apoio_mercado import (
    ASSINANTE,
    ASSINANTE_SEM_PEDIDO,
    INSTANTE,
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
    assert corpo["ocultas_por_ignorar"] == 0
    # O cenário não tem omitidas pelo corte: os 4 do piso incluem um par que o seller já vende.
    assert corpo["aviso_lista"] == aviso_da_lista(len(corpo["itens"]), 4, omitidas_por_corte=0)
    assert "variar as categorias" not in corpo["aviso_lista"]
    assert corpo["aviso_lista"].startswith(f"Mostramos {len(corpo['itens'])} de 5 oportunidades.")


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


def test_todas_ignoradas_informa_quantas_estao_ocultas_e_o_aviso_da_lista(
    estado: duckdb.DuckDBPyConnection,
) -> None:
    """OpenAPI 1.8.0: com todas ignoradas, ``itens`` vazio e motivo nulo, e
    ``ocultas_por_ignorar > 0`` diz à tela que o seller ignorou todas. O ``aviso_lista`` é o do S4
    sobre a lista do ranking, antes de ocultar as ignoradas."""
    m = montar(estado)
    antes = _oportunidades(_cliente(m))
    categoria, uf = (antes["itens"][0]["corpo"][k] for k in ("categoria", "uf"))
    m2 = montar(estado)
    m2.registrar_interesse(ASSINANTE, categoria, uf, "ignorar")
    corpo = _oportunidades(_cliente(m2))
    assert corpo["itens"] == [] and corpo["motivo_lista_vazia"] is None
    assert corpo["ocultas_por_ignorar"] == len(antes["itens"]) == 1
    assert corpo["aviso_lista"] == antes["aviso_lista"] is not None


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
        "ocultas_por_ignorar": None,
        "aviso_lista": None,
        "itens": [],
    }
    assert m.eventos("mercado_s3_ranking") == []


def test_nao_assinante_sem_data_referencia_tem_data_nula(
    estado: duckdb.DuckDBPyConnection,
) -> None:
    """OpenAPI 1.8.0: ``data_referencia`` nula também para o não assinante sem Data_Referencia."""
    corpo = _oportunidades(_cliente(montar(estado, data=None)), NAO_ASSINANTE)
    assert corpo["assinante"] is False and corpo["data_referencia"] is None
    assert corpo["motivo_lista_vazia"] is None and corpo["ocultas_por_ignorar"] is None


# ----------------------------------------------------------------------- lista vazia e origem
def test_sem_carga_o_motivo_vem_do_s1(estado: duckdb.DuckDBPyConnection) -> None:
    """Req 42.5: ``sem_carga`` é do S1. O S3 não roda, então ``atingiram_piso`` é nulo."""
    m = montar(estado, carga_id=None)
    corpo = _oportunidades(_cliente(m))
    assert corpo["motivo_lista_vazia"] == "sem_carga" and corpo["itens"] == []
    assert corpo["atingiram_piso"] is None and corpo["assinante"] is True
    assert corpo["ocultas_por_ignorar"] == 0 and corpo["aviso_lista"] is None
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


# ------------------------------------------------------------------------------- concorrência
class AnalisadorLento(AnalisadorFixo):
    """Segura a primeira análise até o teste liberar, para a segunda leitura chegar no meio."""

    def __init__(self, analises: Mapping[str, AnaliseMercado]) -> None:
        super().__init__(analises)
        self.dentro = threading.Event()
        self.liberar = threading.Event()

    def analisar(
        self,
        seller_id: str,
        data_referencia: date | None,
        versao_config: int,
        *,
        correlacao: str | None = None,
    ) -> AnaliseMercado:
        self.dentro.set()
        self.liberar.wait(timeout=5)
        return super().analisar(seller_id, data_referencia, versao_config, correlacao=correlacao)


def test_duas_leituras_simultaneas_rodam_o_pipeline_uma_vez(
    estado: duckdb.DuckDBPyConnection,
) -> None:
    """Trava por seller: a segunda leitura espera a primeira e usa a análise guardada. O S3 vai ao
    Log_Estruturado uma vez só (16.21) e os dois recebem os mesmos Cards."""
    m = montar(estado)
    analisador = AnalisadorLento({ASSINANTE: analise_de_exemplo()})
    servico = replace(m.servico, analisador=analisador)
    respostas: list[dict[str, Any]] = []

    def ler() -> None:
        respostas.append(servico.oportunidades(ASSINANTE, correlacao="c-concorrente"))

    primeira = threading.Thread(target=ler)
    primeira.start()
    assert analisador.dentro.wait(timeout=5)
    segunda = threading.Thread(target=ler)
    segunda.start()
    time.sleep(0.1)  # sem a trava, a segunda já estaria dentro do pipeline
    analisador.liberar.set()
    primeira.join(timeout=5)
    segunda.join(timeout=5)
    assert analisador.chamadas == 1
    assert len(m.eventos("mercado_s3_ranking")) == 1
    assert len(respostas) == 2 and respostas[0] == respostas[1]
    assert [c["versao_card"] for c in respostas[0]["itens"]] == [1]


class CardsComAcaoNoMeio:
    """``RepositorioCardsComVersao`` que, na primeira leitura armada, devolve o Card lido e logo
    depois deixa o Serviço de Ações gravar a ação: a remontagem do Mercado chega atrasada."""

    def __init__(self, cards: RepositorioCardsEmMemoria, acao: Callable[[], Any]) -> None:
        self._cards = cards
        self._acao: Callable[[], Any] | None = acao

    def obter(self, card_id: str) -> Card | None:
        lido = self._cards.obter(card_id)
        if self._acao is not None:
            acao, self._acao = self._acao, None
            acao()
        return lido

    def salvar(self, card: Mapping[str, Any]) -> None:
        self._cards.salvar(card)

    def salvar_se_versao(self, card: Mapping[str, Any], versao_lida: int | None) -> bool:
        return self._cards.salvar_se_versao(card, versao_lida)

    def ultimo_do_seller(self, seller_id: str, tipo: str) -> Card | None:
        return self._cards.ultimo_do_seller(seller_id, tipo)


def test_ignorar_durante_a_remontagem_nao_e_perdido(estado: duckdb.DuckDBPyConnection) -> None:
    """Req 17.10, F4: com outra ``versao_config`` o Mercado remonta o Card. Se o Serviço de Ações
    grava ``ignorar`` entre a leitura e a gravação da remontagem, a gravação condicionada falha, a
    remontagem lê de novo e herda ``ignorada``: o Card some da lista e não volta a ``nova``."""
    m = montar(estado)
    analisador = AnalisadorFixo({ASSINANTE: analise_de_exemplo()})
    servico = replace(m.servico, analisador=analisador)
    card = servico.oportunidades(ASSINANTE, correlacao="c-1")["itens"][0]
    acoes = montar_servico_acoes(
        log=m.log,
        repositorio_cards=m.cards,
        correlacao=lambda: "c-acao",
        instante=lambda: INSTANTE,
        efeitos_mercado=montar_efeitos_mercado_da_app(con=m.estado, relogio=lambda: INSTANTE),
    )
    pedido = PedidoAcao(
        id_acao="acao-ignorar-1",
        tipo="ignorar",
        card_id=card["card_id"],
        versao_card=card["versao_card"],
        payload=PayloadAcao(),
        usuario_id=f"seller:{ASSINANTE}",
        seller_id=ASSINANTE,
        correlacao="c-acao",
    )
    remontagem = replace(
        servico,
        repositorio_cards=CardsComAcaoNoMeio(m.cards, lambda: acoes.registrar(pedido)),
        versao_config=lambda: card["versao_config"] + 1,
    )
    corpo = remontagem.oportunidades(ASSINANTE, correlacao="c-2")
    guardado = m.cards.obter(card["card_id"])
    assert guardado is not None
    assert guardado["estado"] == guardado["corpo"]["status"] == "ignorada"
    assert guardado["versao_config"] == card["versao_config"] + 1
    assert guardado["versao_card"] == card["versao_card"] + 2
    assert violacoes_do_card(guardado) == []
    assert corpo["itens"] == [] and corpo["ocultas_por_ignorar"] == 1


# ----------------------------------------------------------------- isenção no Log_Estruturado
SELLER_OLIST: Final = "3442f8959a84dea7ee197c632cb2df15"


def _evento_s3(estado: duckdb.DuckDBPyConnection, seller: str) -> Any:
    m = montar(estado)
    analise = replace(analise_de_exemplo(), seller_id=seller)
    servico = replace(m.servico, analisador=AnalisadorFixo({seller: analise}))
    servico.oportunidades(seller, correlacao="c-log")
    [evento] = m.eventos("mercado_s3_ranking")
    return evento


def test_seller_id_do_olist_e_oportunidade_id_ficam_legiveis_no_log(
    estado: duckdb.DuckDBPyConnection,
) -> None:
    """``seller_id`` com o formato do Olist (32 hexadecimais) fica isento da omissão de chave, e
    o ``oportunidade_id`` de ``resultado.itens[]`` (``op_`` e 16 hexadecimais) também."""
    evento = _evento_s3(estado, SELLER_OLIST)
    assert evento.detalhes["seller_id"] == SELLER_OLIST
    ids = [i["oportunidade_id"] for i in evento.resultado["itens"]]
    assert ids and all(i.startswith("op_") and len(i) == 19 for i in ids)


def test_seller_id_fora_do_formato_nao_fica_isento(estado: duckdb.DuckDBPyConnection) -> None:
    """32 hexadecimais em maiúsculas não são ``seller_id`` do Olist: passam pela omissão."""
    evento = _evento_s3(estado, SELLER_OLIST.upper())
    assert evento.detalhes["seller_id"] == VALOR_OMITIDO
