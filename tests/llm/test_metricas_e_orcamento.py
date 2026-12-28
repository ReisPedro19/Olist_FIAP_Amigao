"""Gateway_LLM como fonte de ``v_metricas_llm`` e de ``GET /v1/admin/orcamento-llm`` (tarefa 21.2).

Req 34.1, 34.4, 34.7 e 34.8. O Gateway grava a Data_Referencia da requisição no evento
``llm_chamada``, o ``RegistroNoLog`` leva os eventos ao ``LogEstruturado`` e ``estados_por_agente``
lê o consumo de cada agente. Adaptadores falsos, relógios injetados, sem rede e sem credenciais.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime
from typing import Any

import duckdb
import pytest

from olist.dados.metricas_llm import linhas_de_chamada, metricas_llm, precos_dos_perfis
from olist.llm.adaptador import PerfilLLM
from olist.llm.fallback import EventoLLM, ExecutorCadeia
from olist.llm.gateway import EVENTO_CHAMADA, GatewayLLM
from olist.llm.orcamento import (
    EVENTO_ALERTA_ORCAMENTO,
    ConfigOrcamento,
    OrcamentoLLM,
    estados_por_agente,
)
from olist.llm.registro_log import CORRELACAO_AUSENTE, RegistroNoLog
from olist.observabilidade.log_estruturado import (
    VALOR_OMITIDO,
    FiltroLog,
    LogEstruturado,
    RepositorioLogEmMemoria,
)
from tests.llm.test_gateway_log import PERFIS, RelogioFalso, Roteiro, _config, _req
from tests.relogio import DATA_REFERENCIA_PADRAO

TS_LOG = datetime(2026, 3, 1, 9, tzinfo=UTC)
ORCAMENTO = {"orcamento_llm": {"unidade": "tokens", "limite": 100, "periodo": "mensal"}}
ORCAMENTO_75 = {"orcamento_llm": {"unidade": "tokens", "limite": 75, "periodo": "mensal"}}


def _log() -> tuple[LogEstruturado, RepositorioLogEmMemoria]:
    repo = RepositorioLogEmMemoria()
    return LogEstruturado(repo, relogio=lambda: TS_LOG), repo


def _gateway(log: LogEstruturado, roteiro: Roteiro, relogio: RelogioFalso) -> GatewayLLM:
    registro = RegistroNoLog(log)
    return GatewayLLM(
        {"prov1": roteiro, "prov2": roteiro},
        executor=ExecutorCadeia(registro, relogio=relogio, esperar=lambda _s: None),
        registro=registro,
        orcamento=OrcamentoLLM(registro=registro),
    )


# --------------------------------------------------------------------------- Gateway
def test_llm_chamada_traz_a_data_referencia_da_requisicao_e_nao_a_do_relogio() -> None:
    log, _repo = _log()
    relogio = RelogioFalso()
    gateway = _gateway(log, Roteiro(relogio, ("Resumo pronto.", 40)), relogio)
    gateway.completar(replace(_req(), data_referencia=date(2018, 8, 29)), _config())
    (chamada,) = log.consultar(FiltroLog(evento=EVENTO_CHAMADA))
    assert chamada.detalhes["data_referencia"] == "2018-08-29"
    assert chamada.ts == TS_LOG


# --------------------------------------------------------------------------- RegistroNoLog
def test_registro_no_log_usa_a_sequencia_e_o_relogio_do_log_e_omite_segredos() -> None:
    log, _repo = _log()
    log.registrar(correlacao="c-0", evento="outro")
    RegistroNoLog(log).anexar(
        EventoLLM(
            "llm_teste",
            "amigao",
            "explicador_amigao",
            None,
            {"perfil": "p1", "api_key": "sk-" + "a1B2c3D4e5F6g7H8i9J0k1L2"},
            modelo="modelo-um",
            prompt_ref={"id": "explicador_amigao", "versao": 2},
        )
    )
    primeira, segunda = log.consultar()
    assert (primeira.id, segunda.id) == (1, 2)
    assert segunda.ts == TS_LOG
    assert segunda.correlacao == CORRELACAO_AUSENTE
    assert (segunda.evento, segunda.agente, segunda.subagente) == (
        "llm_teste",
        "amigao",
        "explicador_amigao",
    )
    assert segunda.modelo == "modelo-um"
    assert segunda.prompt == {"id": "explicador_amigao", "versao": 2}
    assert segunda.detalhes == {"perfil": "p1", "api_key": VALOR_OMITIDO}
    assert segunda.resposta is None


# --------------------------------------------------------------------------- orçamento
def test_estados_por_agente_pula_quem_nao_tem_orcamento_e_le_o_consumo_do_mes() -> None:
    orcamento = OrcamentoLLM()
    config = ConfigOrcamento.de_valores(ORCAMENTO)
    perfil = PerfilLLM.de_documento(PERFIS["p1"])
    orcamento.registrar_consumo(
        "amigao", config, date(2018, 10, 3), perfil=perfil, tokens_entrada=60, tokens_saida=25
    )
    orcamento.registrar_consumo(
        "amigao", config, date(2018, 9, 30), perfil=perfil, tokens_entrada=99, tokens_saida=0
    )
    valores: dict[str, dict[str, Any]] = {"amigao": ORCAMENTO, "mercado": {}}
    (estado,) = estados_por_agente(
        orcamento, ("amigao", "mercado"), valores.__getitem__, date(2018, 10, 17)
    )
    assert (estado.agente, estado.periodo_chave, estado.consumo) == ("amigao", "2018-10", 85.0)
    assert (estado.consumo_pct, estado.alerta, estado.atingido) == (85.0, True, False)


def test_estados_por_agente_sem_data_referencia_tem_consumo_zero() -> None:
    (estado,) = estados_por_agente(OrcamentoLLM(), ("amigao",), lambda _a: ORCAMENTO, None)
    assert (estado.consumo, estado.periodo_chave, estado.alerta) == (0.0, "", False)
    assert estado.limite == 100


# --------------------------------------------------------------------------- ponta a ponta
def test_chamadas_do_gateway_viram_linhas_de_v_metricas_llm_e_consumo_do_orcamento() -> None:
    log, _repo = _log()
    relogio = RelogioFalso()
    roteiro = Roteiro(relogio, ("Primeira.", 30), ("Segunda.", 50), tokens=(20, 10))
    registro = RegistroNoLog(log)
    orcamento = OrcamentoLLM(registro=registro)
    gateway = GatewayLLM(
        {"prov1": roteiro, "prov2": roteiro},
        executor=ExecutorCadeia(registro, relogio=relogio, esperar=lambda _s: None),
        registro=registro,
        orcamento=orcamento,
    )
    config = _config(**ORCAMENTO_75)
    gateway.completar(_req(), config)
    gateway.completar(_req(), config)

    chamadas = linhas_de_chamada(log.consultar(FiltroLog(evento=EVENTO_CHAMADA)))
    con = duckdb.connect(":memory:")
    try:
        (linha,) = metricas_llm(
            con,
            DATA_REFERENCIA_PADRAO,
            chamadas=chamadas,
            precos=precos_dos_perfis(PERFIS.values()),
        )
    finally:
        con.close()
    assert (linha.agente, linha.perfil, linha.chamadas, linha.tokens) == ("amigao", "p1", 2, 60)
    assert (linha.taxa_fallback, linha.latencia_media_ms) == (0.0, 40.0)
    (estado,) = estados_por_agente(
        orcamento, ("amigao",), lambda _a: ORCAMENTO_75, DATA_REFERENCIA_PADRAO
    )
    assert estado.consumo == linha.tokens == 60
    # 60 de 75 tokens = 80%: o alerta vai ao Log_Estruturado pelo mesmo registro (Req 34.4).
    (alerta,) = log.consultar(FiltroLog(evento=EVENTO_ALERTA_ORCAMENTO))
    assert alerta.detalhes["consumo_pct"] == 80.0
    for entrada in log.consultar():
        assert entrada.resposta is None
        assert "Primeira." not in str(entrada.detalhes)


@pytest.mark.parametrize("dia", [date(2018, 10, 17), date(2018, 10, 1)])
def test_estado_do_orcamento_e_o_do_mes_da_data_referencia(dia: date) -> None:
    orcamento = OrcamentoLLM()
    config = ConfigOrcamento.de_valores(ORCAMENTO)
    perfil = PerfilLLM.de_documento(PERFIS["p1"])
    orcamento.registrar_consumo(
        "amigao", config, date(2018, 10, 9), perfil=perfil, tokens_entrada=10, tokens_saida=0
    )
    (estado,) = estados_por_agente(orcamento, ("amigao",), lambda _a: ORCAMENTO, dia)
    assert estado.consumo == 10.0
