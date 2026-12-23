"""Efeito de ``gerar_rascunho`` na raiz de composição (tarefa 16.4; ADR-008; R-19).

Sem regra de negócio: liga o ``GeradorRascunhos`` (S6 e S7, camada ``agentes``) à porta
``EfeitoAcao`` do Serviço de Ações (camada ``nucleo``), porque ``agentes`` não importa ``nucleo``
(ADR-003). A montagem do ``GeradorRascunhos`` com o pipeline do Reviews e a entrada do efeito em
``ServicoAcoes(efeitos=...)`` são da tarefa 17.4.
"""

from __future__ import annotations

from olist.agentes.reviews.rascunhos import GeradorRascunhos
from olist.nucleo.acoes import ContextoEfeito, EfeitoAcao, ResultadoEfeito


def montar_efeito_gerar_rascunho(gerador: GeradorRascunhos) -> EfeitoAcao:
    """Efeito de ``gerar_rascunho``: S6 e S7 sobre o Card, e o ``rascunho`` novo para o Serviço."""
    return lambda contexto: _resultado(gerador, contexto)


def _resultado(gerador: GeradorRascunhos, contexto: ContextoEfeito) -> ResultadoEfeito:
    gerado = gerador.gerar_do_card(contexto.card, correlacao=contexto.correlacao)
    return ResultadoEfeito(
        rascunho=gerado.rascunho, detalhes_log=gerado.detalhes_log, recusa=gerado.recusa
    )
