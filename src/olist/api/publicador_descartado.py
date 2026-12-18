"""Publicador de eventos SSE que descarta, para a aplicação sem porta SSE de produção (ADR-008).

Registra no Log_Estruturado só o tipo e o ``id`` do evento, sem o Card e sem ``seller_id``, e não
entrega nada ao Painel. Sai quando a ``FonteEventos`` de produção existir.
"""

from __future__ import annotations

from collections.abc import Callable

from olist.api.rotas.stream import EventoSse
from olist.observabilidade.log_estruturado import LogEstruturado

EVENTO_SSE_DESCARTADO = "sse_descartado"
MOTIVO_SEM_PORTA_SSE = "sse_nao_montado"


class PublicadorEventosDescartado:
    """Implementa ``PublicadorEventos`` registrando e descartando."""

    def __init__(self, log: LogEstruturado, correlacao: Callable[[], str]) -> None:
        self._log = log
        self._correlacao = correlacao

    def publicar(self, evento: EventoSse) -> None:
        self._log.registrar(
            correlacao=self._correlacao(),
            evento=EVENTO_SSE_DESCARTADO,
            detalhes={"tipo": evento.tipo, "evento_id": evento.id, "motivo": MOTIVO_SEM_PORTA_SSE},
        )
