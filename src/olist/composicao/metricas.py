"""Montagem de ``GET /v1/metricas`` e ``GET /v1/admin/orcamento-llm`` (tarefa 21.2; ADR-008).

Liga as fontes do ``ServicoMetricas`` à conexão única, ao Log_Estruturado, aos repositórios do
Serviço de Ações e ao ``OrcamentoLLM`` do Gateway_LLM de produção. Sem regra de negócio: cada
função só lê as entradas e chama a camada que calcula (``dados.metricas_agente``,
``dados.metricas_llm`` e ``llm.orcamento``).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import date
from typing import Any

from olist.api.rotas.contexto import AGENTES
from olist.api.rotas.metricas import ServicoMetricas
from olist.dados.estado import data_referencia_da_carga
from olist.dados.metricas_agente import (
    LinhaMetrica,
    linhas_de_acao,
    linhas_de_cards,
    linhas_de_feedback,
    metricas_agente,
)
from olist.dados.metricas_llm import (
    EVENTO_CHAMADA_LLM,
    LinhaMetricaLLM,
    linhas_de_chamada,
    metricas_llm,
    precos_dos_perfis,
)
from olist.dados.transacao import com_cursor
from olist.llm.orcamento import EstadoOrcamento, OrcamentoLLM, estados_por_agente
from olist.nucleo.acoes import (
    RepositorioAcoesEmMemoria,
    RepositorioCardsEmMemoria,
    RepositorioFeedbackEmMemoria,
)
from olist.nucleo.configuracao.heranca import ID_GLOBAL
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.observabilidade.log_estruturado import FiltroLog, LogEstruturado

Conexao = Any


def montar_servico_metricas(
    *,
    con: Conexao,
    configuracao: ConfiguracaoViva,
    log: LogEstruturado,
    repositorio_cards: RepositorioCardsEmMemoria,
    acoes: RepositorioAcoesEmMemoria,
    feedback: RepositorioFeedbackEmMemoria,
    orcamento: OrcamentoLLM,
    data_referencia: Callable[[], date | None] | None = None,
) -> ServicoMetricas:
    """Fontes das duas rotas. A Data_Referencia é a da carga (``carga_meta`` ou
    ``qualidade_carga``), salvo ``data_referencia`` injetada. ``amostra_minima`` é a da
    Configuracao_Global vigente, lida a cada pedido."""
    fonte = data_referencia or (lambda: com_cursor(con, data_referencia_da_carga))

    def ler_metricas_agente(dia: date) -> Sequence[LinhaMetrica]:
        limites = configuracao.vigente().efetiva(ID_GLOBAL).valores["limites"]
        return metricas_agente(
            con,
            dia,
            cards=linhas_de_cards(repositorio_cards.listar),
            feedbacks=linhas_de_feedback(feedback.listar()),
            acoes=linhas_de_acao(acoes.listar()),
            amostra_minima=int(limites["amostra_minima"]),
        )

    def ler_metricas_llm(dia: date) -> Sequence[LinhaMetricaLLM]:
        return metricas_llm(
            con,
            dia,
            chamadas=linhas_de_chamada(log.consultar(FiltroLog(evento=EVENTO_CHAMADA_LLM))),
            precos=precos_dos_perfis(configuracao.vigente().perfis()),
        )

    def ler_orcamentos(dia: date | None) -> Sequence[EstadoOrcamento]:
        vigente = configuracao.vigente()
        return estados_por_agente(
            orcamento, AGENTES, lambda agente: vigente.efetiva(agente).valores, dia
        )

    return ServicoMetricas(
        data_referencia=fonte,
        metricas_agente=ler_metricas_agente,
        metricas_llm=ler_metricas_llm,
        orcamentos=ler_orcamentos,
    )
