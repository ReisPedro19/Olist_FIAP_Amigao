"""Efeito de ``gerar_rascunho`` na raiz de composição (tarefa 16.4; ADR-008; R-19).

Sem regra de negócio: liga o ``GeradorRascunhos`` (S6 e S7, camada ``agentes``) à porta
``EfeitoAcao`` do Serviço de Ações (camada ``nucleo``), porque ``agentes`` não importa ``nucleo``
(ADR-003). A montagem do ``GeradorRascunhos`` com o pipeline do Reviews e a entrada do efeito em
``ServicoAcoes(efeitos=...)`` são da tarefa 17.4.
"""

from __future__ import annotations

from olist.agentes.reviews.acoes import SincronizarCaso
from olist.agentes.reviews.rascunhos import GeradorRascunhos
from olist.nucleo.acoes import ContextoEfeito, EfeitoAcao, ResultadoEfeito


def montar_efeito_gerar_rascunho(
    gerador: GeradorRascunhos, sincronizar: SincronizarCaso | None = None
) -> EfeitoAcao:
    """Efeito de ``gerar_rascunho``: S6 e S7 sobre o Card, e o ``rascunho`` novo para o Serviço.

    Com rascunho gerado, ``sincronizar`` leva ``caso_review`` ao estado de destino (#405)."""
    return lambda contexto: _resultado(gerador, sincronizar, contexto)


def _resultado(
    gerador: GeradorRascunhos, sincronizar: SincronizarCaso | None, contexto: ContextoEfeito
) -> ResultadoEfeito:
    gerado = gerador.gerar_do_card(contexto.card, correlacao=contexto.correlacao)
    if sincronizar is not None and gerado.rascunho is not None and gerado.recusa is None:
        sincronizar(contexto)
    return ResultadoEfeito(
        rascunho=gerado.rascunho, detalhes_log=gerado.detalhes_log, recusa=gerado.recusa
    )
