"""Montagem do Serviço de Ações e dos efeitos do Amigão (ADR-008; Req 2.5, 9.2, 9.4, 9.8).

Sem regra de negócio: liga os efeitos do agente à porta ``EfeitoAcao`` do Serviço de Ações. O
agente (``agentes.amigao.acoes``) não importa ``nucleo`` (ADR-003), então o adaptador que troca o
resultado do agente pelo ``ResultadoEfeito`` do Serviço mora aqui.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime, timedelta

from olist.agentes.amigao.acoes import EFEITOS as EFEITOS_DO_AMIGAO
from olist.agentes.amigao.acoes import EfeitoAmigao
from olist.api.montador_card import violacoes_do_card
from olist.api.publicador_descartado import PublicadorEventosDescartado
from olist.api.rotas.acoes import PublicadorCardSse
from olist.nucleo.acoes import (
    ContextoEfeito,
    EfeitoAcao,
    RepositorioAcoesEmMemoria,
    RepositorioCards,
    RepositorioFeedbackEmMemoria,
    ResultadoEfeito,
    ServicoAcoes,
)
from olist.observabilidade.log_estruturado import LogEstruturado, agora_utc


def montar_efeito_acao(efeito: EfeitoAmigao) -> EfeitoAcao:
    """Adapta o efeito de um agente à porta ``EfeitoAcao``. Os campos do log seguem ao Serviço."""
    return lambda contexto: _resultado(efeito, contexto)


def _resultado(efeito: EfeitoAmigao, contexto: ContextoEfeito) -> ResultadoEfeito:
    resultado = efeito(contexto)
    return ResultadoEfeito(
        detalhes_log=resultado.detalhes_log, recusa=getattr(resultado, "recusa", None)
    )


def montar_efeitos_amigao() -> Mapping[str, EfeitoAcao]:
    """Efeitos das ações do Amigão, por tipo de ação, prontos para ``ServicoAcoes(efeitos=...)``."""
    return dict(
        zip(EFEITOS_DO_AMIGAO, map(montar_efeito_acao, EFEITOS_DO_AMIGAO.values()), strict=True)
    )


def montar_servico_acoes(
    *,
    log: LogEstruturado,
    repositorio_cards: RepositorioCards,
    correlacao: Callable[[], str],
    instante: Callable[[], datetime] = agora_utc,
    janela_reversao: Callable[[], timedelta] | None = None,
) -> ServicoAcoes:
    """Serviço de ``POST /v1/acoes`` com os efeitos do Amigão (tarefa 13.4).

    Sem porta SSE de produção: o publicador registra o evento no Log_Estruturado, sem o Card, e o
    descarta. Sem validador de texto, porque o Amigão não tem ação com texto editado.
    ``janela_reversao`` é a janela do "desfazer", lida da Configuracao_Global vigente. Sem ela vale
    o padrão do contrato.
    """
    return ServicoAcoes(
        cards=repositorio_cards,
        acoes=RepositorioAcoesEmMemoria(),
        feedback=RepositorioFeedbackEmMemoria(),
        validar_card=violacoes_do_card,
        publicador=PublicadorCardSse(PublicadorEventosDescartado(log, correlacao)),
        log=log,
        instante=instante,
        efeitos=montar_efeitos_amigao(),
        janela_reversao=janela_reversao,
    )
