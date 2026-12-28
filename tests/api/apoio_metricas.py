"""``ServicoMetricas`` de teste com linhas fixas, nas formas de ``dados`` e ``llm`` (tarefa 21.2).

As linhas usam os tipos reais (``LinhaMetrica``, ``LinhaMetricaLLM`` e ``EstadoOrcamento``) e
cobrem os motivos que o contrato 1.14.0 aceita em ``Taxa``: ``sem_base``, ``sem_fonte`` e
``amostra_baixa``. Sem banco, sem rede e com a Data_Referencia fixa.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Final

from olist.api.rotas.metricas import ServicoMetricas
from olist.dados.metricas_agente import LinhaMetrica
from olist.dados.metricas_llm import LinhaMetricaLLM
from olist.llm.orcamento import EstadoOrcamento

DATA_REFERENCIA: Final = date(2018, 10, 17)
MES: Final = date(2018, 10, 1)
MES_ANTERIOR: Final = date(2018, 9, 1)
PERIODO_GC: Final = "gc1|0.1000|abcdef012345"
PERIODO_GC_PEQUENO: Final = "gc1|0.2000|abcdef012345"


def _taxa(agente: str, metrica: str, num: int | None, den: int, *, mes: date = MES) -> LinhaMetrica:
    valor = None if num is None or den == 0 else num / den
    motivo = "sem_base" if den == 0 else None
    return LinhaMetrica(agente, mes, None, None, metrica, "taxa", num, den, valor, motivo)


def _grupo(
    periodo: str,
    grupo: str,
    metrica: str,
    num: int | None,
    den: int,
    motivo: str | None = None,
) -> LinhaMetrica:
    valor = None if num is None or motivo else num / den
    return LinhaMetrica("reativacao", MES, periodo, grupo, metrica, "taxa", num, den, valor, motivo)


def _clientes(periodo: str, grupo: str, n: int) -> LinhaMetrica:
    return LinhaMetrica("reativacao", MES, periodo, grupo, "clientes", "contagem", n, None, n, None)


LINHAS_AGENTE: Final[tuple[LinhaMetrica, ...]] = (
    _taxa("amigao", "confianca_alta", 3, 5),
    _taxa("amigao", "confianca_media", 1, 5),
    _taxa("amigao", "confianca_baixa", 1, 5),
    _taxa("amigao", "dados_insuficientes", 1, 5),
    _taxa("amigao", "precisao", 2, 4),
    _taxa("amigao", "adocao", 1, 5),
    # Mês anterior: não entra na consulta do mês da Data_Referencia.
    _taxa("amigao", "confianca_alta", 9, 9, mes=MES_ANTERIOR),
    _taxa("reviews_alertas", "escalonamento", 1, 4),
    _taxa("reviews_alertas", "precisao", 0, 0),
    # Dois períodos de medição no mês: vale o de mais clientes (PERIODO_GC, 60 + 40).
    _clientes(PERIODO_GC, "tratamento", 60),
    _clientes(PERIODO_GC, "controle", 40),
    _grupo(PERIODO_GC, "tratamento", "compra", 6, 60),
    _grupo(PERIODO_GC, "controle", "compra", 2, 40),
    _grupo(PERIODO_GC, "tratamento", "entrega", 30, 60),
    _grupo(PERIODO_GC, "controle", "entrega", 0, 40),
    _grupo(PERIODO_GC, "tratamento", "opt_out", 1, 60),
    _grupo(PERIODO_GC, "controle", "opt_out", 0, 40),
    _grupo(PERIODO_GC, "tratamento", "clique", None, 60, "sem_fonte"),
    _grupo(PERIODO_GC, "controle", "clique", None, 40, "sem_fonte"),
    LinhaMetrica(
        "reativacao", MES, PERIODO_GC, None, "ganho_incremental", "diferenca",
        None, None, 0.05, None,
    ),
    _clientes(PERIODO_GC_PEQUENO, "tratamento", 8),
    _clientes(PERIODO_GC_PEQUENO, "controle", 2),
    _grupo(PERIODO_GC_PEQUENO, "controle", "compra", None, 2, "amostra_baixa"),
)  # fmt: skip

LINHAS_LLM: Final[tuple[LinhaMetricaLLM, ...]] = (
    LinhaMetricaLLM("amigao", MES, "simulado", 4, 300, 100, 400, 0.0, 1, 0.25, 120.5),
    LinhaMetricaLLM("amigao", MES, "externo", 2, 900, 100, 1000, 2.0, 0, 0.0, 800.0),
    LinhaMetricaLLM("amigao", MES_ANTERIOR, "simulado", 9, 9, 9, 18, 0.0, 0, 0.0, 1.0),
    LinhaMetricaLLM("reviews_alertas", MES, "local", 1, 50, 10, 60, 0.0, 1, 1.0, 40.0),
)

ORCAMENTOS: Final[tuple[EstadoOrcamento, ...]] = (
    EstadoOrcamento("amigao", "2018-10", "tokens", 200_000, "mensal", 165_000, 80),
    EstadoOrcamento("reviews_alertas", "2018-10", "tokens", 1_000, "mensal", 990, 99),
    EstadoOrcamento("reativacao", "2018-10", "custo", 10.0, "mensal", 1.0, 80),
)


def servico_de_contrato(
    *,
    data_referencia: date | None = DATA_REFERENCIA,
    linhas_agente: Sequence[LinhaMetrica] = LINHAS_AGENTE,
    linhas_llm: Sequence[LinhaMetricaLLM] = LINHAS_LLM,
    orcamentos: Sequence[EstadoOrcamento] = ORCAMENTOS,
) -> ServicoMetricas:
    """Serviço com as linhas dadas. Cada fonte confere que recebeu a Data_Referencia."""

    def ler_agente(dia: date) -> Sequence[LinhaMetrica]:
        assert dia == data_referencia
        return linhas_agente

    def ler_llm(dia: date) -> Sequence[LinhaMetricaLLM]:
        assert dia == data_referencia
        return linhas_llm

    def ler_orcamentos(dia: date | None) -> Sequence[EstadoOrcamento]:
        assert dia == data_referencia
        return orcamentos

    return ServicoMetricas(
        data_referencia=lambda: data_referencia,
        metricas_agente=ler_agente,
        metricas_llm=ler_llm,
        orcamentos=ler_orcamentos,
    )
