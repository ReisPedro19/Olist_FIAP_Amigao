"""Canal de eventos SSE em memória: a ``FonteEventos`` e o ``PublicadorEventos`` de produção da
demonstração (FUM-3; Req 46.3; tarefa 10.4).

- **Um processo.** Os eventos vivem só na memória do processo da API (ADR-001, uma instância).
  Quem publica (o Serviço de Ações, via ``PublicadorCardSse``) entrega o evento a cada assinatura
  aberta. Nada é guardado: o contrato diz que o servidor não reenvia eventos perdidos, e o
  ``Last-Event-ID`` é ignorado. O Painel reconcilia com o ``GET`` da tela ativa.
- **Threads.** O Serviço de Ações roda fora do laço de eventos (``run_in_threadpool``). Cada
  assinatura guarda o laço em que nasceu e recebe o evento por ``call_soon_threadsafe``.
- **Fila limitada.** Cada assinatura tem uma fila de ``capacidade`` eventos. Com a fila cheia (o
  Painel não está lendo), o evento novo é descartado para aquela conexão, sem afetar as demais.
- **Filtro.** O canal não filtra por seller nem por papel: isso é da rota (falha fechada).
"""

from __future__ import annotations

import asyncio
import contextlib
import threading
from typing import Final

from olist.api.rotas.stream import EventoSse

CAPACIDADE_PADRAO: Final = 256


class _AssinaturaMemoria:
    def __init__(self, canal: CanalEventosEmMemoria, capacidade: int) -> None:
        self._canal = canal
        self._laco = asyncio.get_running_loop()
        self._fila: asyncio.Queue[EventoSse] = asyncio.Queue(maxsize=capacidade)

    async def proximo(self, espera_max_s: float) -> EventoSse | None:
        try:
            return await asyncio.wait_for(self._fila.get(), timeout=espera_max_s)
        except TimeoutError:
            return None

    def fechar(self) -> None:
        self._canal.remover(self)

    def entregar(self, evento: EventoSse) -> None:
        """Chamado de qualquer thread. Laço já fechado: a conexão acabou e o evento é descartado."""
        try:
            self._laco.call_soon_threadsafe(self._colocar, evento)
        except RuntimeError:
            self.fechar()

    def _colocar(self, evento: EventoSse) -> None:
        # Fila cheia: o Painel reconcilia pelo GET da tela ativa (contrato, "Reconexão do SSE").
        with contextlib.suppress(asyncio.QueueFull):
            self._fila.put_nowait(evento)


class CanalEventosEmMemoria:
    """Implementa ``FonteEventos`` e ``PublicadorEventos`` de ``olist.api.rotas.stream``."""

    def __init__(self, capacidade: int = CAPACIDADE_PADRAO) -> None:
        if capacidade < 1:
            raise ValueError("capacidade deve ser positiva")
        self._capacidade = capacidade
        self._abertas: set[_AssinaturaMemoria] = set()
        self._trava = threading.Lock()

    @property
    def abertas(self) -> int:
        with self._trava:
            return len(self._abertas)

    def assinar(self, *, ultimo_id: str | None) -> _AssinaturaMemoria:
        del ultimo_id  # sem histórico: o servidor não reenvia eventos perdidos
        assinatura = _AssinaturaMemoria(self, self._capacidade)
        with self._trava:
            self._abertas.add(assinatura)
        return assinatura

    def remover(self, assinatura: _AssinaturaMemoria) -> None:
        with self._trava:
            self._abertas.discard(assinatura)

    def publicar(self, evento: EventoSse) -> None:
        with self._trava:
            destinos = list(self._abertas)
        for assinatura in destinos:
            assinatura.entregar(evento)


__all__ = ["CAPACIDADE_PADRAO", "CanalEventosEmMemoria"]
