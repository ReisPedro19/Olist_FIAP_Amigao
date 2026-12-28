"""``v_metricas_llm``: uso de LLM por agente e por Perfil_LLM (tarefa 21.2; Req 34.7, 34.8).

Exemplos com resultado calculado à mão e um teste de propriedade que compara o SQL com a soma
feita em Python sobre as mesmas chamadas. A conexão é DuckDB em memória, sem Estado e sem carga:
a macro só lê as tabelas TEMP de entrada. Sem rede, sem credenciais e com a Data_Referencia fixa.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

import duckdb
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from olist.dados.metricas_llm import (
    EVENTO_CHAMADA_LLM,
    LinhaChamadaLLM,
    _copiar,
    linhas_de_chamada,
    metricas_llm,
    precos_dos_perfis,
)
from olist.dados.visoes import PASTA_SQL, SQL_METRICAS_LLM
from olist.observabilidade.log_estruturado import EntradaLog

REF = date(2018, 10, 17)
OUT = date(2018, 10, 1)
SET = date(2018, 9, 1)


@pytest.fixture
def con() -> Iterator[duckdb.DuckDBPyConnection]:
    c = duckdb.connect(":memory:")
    yield c
    c.close()


def _chamada(
    agente: str = "amigao",
    perfil: str = "externo",
    dia: date = REF,
    entrada: int = 100,
    saida: int = 50,
    latencia: float = 200.0,
    fallback: bool = False,
) -> LinhaChamadaLLM:
    return LinhaChamadaLLM(agente, perfil, dia, entrada, saida, latencia, fallback)


# --------------------------------------------------------------------------- exemplos
def test_agrega_tokens_custo_fallback_e_latencia_por_agente_mes_e_perfil(
    con: duckdb.DuckDBPyConnection,
) -> None:
    chamadas = [
        _chamada(entrada=1000, saida=500, latencia=100.0),
        _chamada(entrada=300, saida=200, latencia=301.0, fallback=True),
        _chamada(perfil="simulado", entrada=10, saida=5, latencia=3.0),
        _chamada(agente="reviews_alertas", perfil="local", entrada=40, saida=20, latencia=50.0),
    ]
    linhas = metricas_llm(
        con, REF, chamadas=chamadas, precos={"externo": 0.5, "simulado": None, "local": 0.0}
    )
    por_chave = {(m.agente, m.perfil): m for m in linhas}
    externo = por_chave[("amigao", "externo")]
    assert externo.mes == OUT
    assert (externo.chamadas, externo.tokens_entrada, externo.tokens_saida) == (2, 1300, 700)
    assert externo.tokens == 2000
    # 2000 tokens / 1000 * 0,5 por mil tokens.
    assert externo.custo_estimado == pytest.approx(1.0)
    assert (externo.chamadas_fallback, externo.taxa_fallback) == (1, 0.5)
    # (100 + 301) / 2 = 200,5 ms.
    assert externo.latencia_media_ms == pytest.approx(200.5)
    simulado = por_chave[("amigao", "simulado")]
    assert (simulado.tokens, simulado.custo_estimado, simulado.taxa_fallback) == (15, 0.0, 0.0)
    local = por_chave[("reviews_alertas", "local")]
    assert (local.tokens, local.custo_estimado, local.latencia_media_ms) == (60, 0.0, 50.0)
    assert [(m.agente, m.perfil) for m in linhas] == [
        ("amigao", "externo"),
        ("amigao", "simulado"),
        ("reviews_alertas", "local"),
    ]


def test_separa_os_meses_pela_data_referencia_da_chamada(con: duckdb.DuckDBPyConnection) -> None:
    chamadas = [_chamada(dia=date(2018, 9, 30)), _chamada(dia=date(2018, 10, 1), saida=0)]
    linhas = metricas_llm(con, REF, chamadas=chamadas)
    assert [(m.mes, m.tokens) for m in linhas] == [(SET, 150), (OUT, 100)]


def test_chamada_depois_da_data_referencia_nao_entra(con: duckdb.DuckDBPyConnection) -> None:
    chamadas = [_chamada(dia=REF), _chamada(dia=REF + timedelta(days=1), entrada=999)]
    (linha,) = metricas_llm(con, REF, chamadas=chamadas)
    assert (linha.chamadas, linha.tokens) == (1, 150)
    assert metricas_llm(con, REF - timedelta(days=1), chamadas=chamadas) == []


def test_perfil_sem_preco_ou_fora_da_configuracao_custa_zero(
    con: duckdb.DuckDBPyConnection,
) -> None:
    chamadas = [_chamada(perfil="sem_preco"), _chamada(perfil="removido")]
    linhas = metricas_llm(con, REF, chamadas=chamadas, precos={"sem_preco": None})
    assert [m.custo_estimado for m in linhas] == [0.0, 0.0]


def test_custo_tem_seis_casas_e_latencia_uma(con: duckdb.DuckDBPyConnection) -> None:
    chamadas = [
        _chamada(entrada=1, saida=0, latencia=1.0),
        _chamada(entrada=0, saida=0, latencia=2.0),
        _chamada(entrada=0, saida=0, latencia=2.0),
    ]
    (linha,) = metricas_llm(con, REF, chamadas=chamadas, precos={"externo": 0.0012345})
    assert linha.custo_estimado == 0.000001
    assert linha.latencia_media_ms == 1.7


def test_sem_chamadas_nao_ha_linhas(con: duckdb.DuckDBPyConnection) -> None:
    assert metricas_llm(con, REF) == []


def test_copiar_recusa_tabela_fora_da_lista(con: duckdb.DuckDBPyConnection) -> None:
    with pytest.raises(ValueError, match="tabela de entrada desconhecida"):
        _copiar(con, "metricas_llm_chamada; DROP TABLE x", [("a",)])


def test_tokens_negativos_sao_recusados_pelo_sql(con: duckdb.DuckDBPyConnection) -> None:
    with pytest.raises(duckdb.ConstraintException):
        metricas_llm(con, REF, chamadas=[_chamada(entrada=-1)])


def test_o_sql_nao_le_a_data_atual() -> None:
    texto = (PASTA_SQL / SQL_METRICAS_LLM).read_text(encoding="utf-8").lower()
    assert not re.search(r"\b(now|current_date|current_timestamp|today)\b", texto)


# --------------------------------------------------------------------------- entradas
def _entrada(
    evento: str = EVENTO_CHAMADA_LLM, agente: str | None = "amigao", **detalhes: Any
) -> EntradaLog:
    base: dict[str, Any] = {
        "perfil": "simulado",
        "provedor": "simulado",
        "latencia_ms": 12,
        "tokens_entrada": 30,
        "tokens_saida": 10,
        "fallback": False,
        "data_referencia": "2018-10-17",
    }
    base.update(detalhes)
    return EntradaLog(
        id=1,
        ts=datetime(2026, 1, 1, tzinfo=UTC),
        correlacao="c-1",
        evento=evento,
        agente=agente,
        detalhes={k: v for k, v in base.items() if v is not None},
    )  # fmt: skip


def test_linhas_de_chamada_le_so_o_evento_llm_chamada_com_data_referencia() -> None:
    entradas = [
        _entrada(),
        _entrada(evento="llm_fallback"),
        _entrada(agente=None),
        _entrada(data_referencia=None),
        _entrada(perfil="externo", fallback=True, latencia_ms=80),
    ]
    assert linhas_de_chamada(entradas) == [
        LinhaChamadaLLM("amigao", "simulado", REF, 30, 10, 12.0, False),
        LinhaChamadaLLM("amigao", "externo", REF, 30, 10, 80.0, True),
    ]


def test_linhas_de_chamada_usam_a_data_referencia_e_nao_o_ts_do_log() -> None:
    (linha,) = linhas_de_chamada([_entrada(data_referencia="2018-08-29")])
    assert linha.data_referencia == date(2018, 8, 29)


@pytest.mark.parametrize(
    "troca",
    [{"tokens_entrada": "30"}, {"tokens_saida": True}, {"fallback": "nao"}],
    ids=["tokens-texto", "tokens-booleano", "fallback-texto"],
)
def test_linhas_de_chamada_recusam_tipo_errado(troca: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        linhas_de_chamada([_entrada(**troca)])


def test_precos_dos_perfis_por_id() -> None:
    perfis = [
        {"id": "simulado", "provedor": "simulado"},
        {"id": "externo", "provedor": "openai", "preco_mil_tokens": 2},
    ]
    assert precos_dos_perfis(perfis) == {"simulado": None, "externo": 2.0}


# --------------------------------------------------------------------------- propriedade
AGENTES = ("amigao", "reviews_alertas", "mercado", "reativacao")
PERFIS = ("simulado", "local", "externo")
PRECOS = {"simulado": None, "local": 0.0, "externo": 0.75}

chamadas_st = st.lists(
    st.builds(
        LinhaChamadaLLM,
        agente=st.sampled_from(AGENTES),
        perfil=st.sampled_from(PERFIS),
        data_referencia=st.dates(min_value=date(2018, 7, 1), max_value=date(2018, 11, 30)),
        tokens_entrada=st.integers(min_value=0, max_value=5000),
        tokens_saida=st.integers(min_value=0, max_value=2000),
        latencia_ms=st.integers(min_value=0, max_value=5000).map(float),
        fallback=st.booleans(),
    ),
    max_size=30,
)


@settings(max_examples=120, deadline=None)
@given(chamadas=chamadas_st)
def test_propriedade_sql_bate_com_a_soma_das_chamadas_ate_a_data_referencia(
    chamadas: list[LinhaChamadaLLM],
) -> None:
    """Feature: olist-ai-agents-marketplace, invariante de v_metricas_llm (Req 34.7; a tarefa 21.2
    não cita Property numerada). Para qualquer lista de chamadas: só as de Data_Referencia até
    ``REF`` entram; tokens, chamadas e fallbacks de cada (agente, mês, perfil) são as somas das
    chamadas; a taxa de fallback fica em [0, 1]; o custo é tokens / 1000 * preço."""
    con = duckdb.connect(":memory:")
    try:
        linhas = metricas_llm(con, REF, chamadas=chamadas, precos=PRECOS)
    finally:
        con.close()
    esperado: dict[tuple[str, date, str], list[LinhaChamadaLLM]] = {}
    for c in chamadas:
        if c.data_referencia <= REF:
            chave = (c.agente, c.data_referencia.replace(day=1), c.perfil)
            esperado.setdefault(chave, []).append(c)
    assert [(m.agente, m.mes, m.perfil) for m in linhas] == sorted(esperado)
    for m in linhas:
        grupo = esperado[(m.agente, m.mes, m.perfil)]
        tokens = sum(c.tokens_entrada + c.tokens_saida for c in grupo)
        fallbacks = sum(c.fallback for c in grupo)
        assert (m.chamadas, m.tokens, m.chamadas_fallback) == (len(grupo), tokens, fallbacks)
        assert m.tokens == m.tokens_entrada + m.tokens_saida
        assert 0.0 <= m.taxa_fallback <= 1.0
        assert m.taxa_fallback == pytest.approx(fallbacks / len(grupo))
        assert m.custo_estimado == pytest.approx(
            round(tokens / 1000 * (PRECOS[m.perfil] or 0.0), 6), abs=1e-9
        )
        media = sum(c.latencia_ms for c in grupo) / len(grupo)
        assert m.latencia_media_ms == pytest.approx(media, abs=0.05)
