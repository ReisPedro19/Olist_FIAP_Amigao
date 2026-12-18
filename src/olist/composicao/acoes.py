"""Montagem do Serviço de Ações e dos efeitos do Amigão (ADR-008; Req 2.5, 9.2, 9.4, 9.8).

Sem regra de negócio: liga os efeitos do agente à porta ``EfeitoAcao`` do Serviço de Ações. O
agente (``agentes.amigao.acoes``) não importa ``nucleo`` (ADR-003), então o adaptador que troca o
resultado do agente pelo ``ResultadoEfeito`` do Serviço mora aqui.
"""

from __future__ import annotations

from collections.abc import Mapping

from olist.agentes.amigao.acoes import EFEITOS as EFEITOS_DO_AMIGAO
from olist.agentes.amigao.acoes import EfeitoAmigao
from olist.nucleo.acoes import ContextoEfeito, EfeitoAcao, ResultadoEfeito


def montar_efeito_acao(efeito: EfeitoAmigao) -> EfeitoAcao:
    """Adapta o efeito de um agente à porta ``EfeitoAcao``. Os campos do log seguem ao Serviço."""
    return lambda contexto: _resultado(efeito, contexto)


def _resultado(efeito: EfeitoAmigao, contexto: ContextoEfeito) -> ResultadoEfeito:
    return ResultadoEfeito(detalhes_log=efeito(contexto).detalhes_log)


def montar_efeitos_amigao() -> Mapping[str, EfeitoAcao]:
    """Efeitos das ações do Amigão, por tipo de ação, prontos para ``ServicoAcoes(efeitos=...)``."""
    return dict(
        zip(EFEITOS_DO_AMIGAO, map(montar_efeito_acao, EFEITOS_DO_AMIGAO.values()), strict=True)
    )
