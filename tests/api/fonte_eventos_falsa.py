"""Fonte de eventos em memória para os testes do SSE (tarefa 10.4).

Implementa a porta de ``olist.api.rotas.stream`` (``FonteEventos`` e ``PublicadorEventos``) sem
relógio e sem espera real: ``Assinatura.proximo`` aguarda uma fila, e o teste decide quando um
intervalo "estoura" (``estourar_intervalo``). A tarefa 10.5 publica pela mesma porta.
"""

from __future__ import annotations

import asyncio

from olist.api.rotas.stream import Assinatura, EventoSse


class AssinaturaFalsa:
    def __init__(self, fonte: FonteEventosFalsa) -> None:
        self._fonte = fonte
        self.fila: asyncio.Queue[EventoSse | None] = asyncio.Queue()
        self.esperas: list[float] = []
        self.fechada = False
        self.falhar = False

    async def proximo(self, espera_max_s: float) -> EventoSse | None:
        self.esperas.append(espera_max_s)
        item = await self.fila.get()
        if self.falhar:
            raise RuntimeError("falha na fonte com dado sensível cp1_" + "b" * 32)
        return item

    def fechar(self) -> None:
        self.fechada = True


class FonteEventosFalsa:
    def __init__(self, *, falha_ao_assinar: bool = False) -> None:
        self.historico: list[EventoSse] = []
        self.assinaturas: list[AssinaturaFalsa] = []
        self.ultimos_ids: list[str | None] = []
        self._falha_ao_assinar = falha_ao_assinar

    @property
    def abertas(self) -> int:
        return sum(1 for a in self.assinaturas if not a.fechada)

    def assinar(self, *, ultimo_id: str | None) -> Assinatura:
        if self._falha_ao_assinar:
            raise RuntimeError("falha ao assinar com dado sensível cp1_" + "a" * 32)
        self.ultimos_ids.append(ultimo_id)
        assinatura = AssinaturaFalsa(self)
        ids = [e.id for e in self.historico]
        if ultimo_id in ids:  # repete o que veio depois do último id, como uma fonte com memória
            for evento in self.historico[ids.index(ultimo_id) + 1 :]:
                assinatura.fila.put_nowait(evento)
        self.assinaturas.append(assinatura)
        return assinatura

    def publicar(self, evento: EventoSse) -> None:
        self.historico.append(evento)
        for assinatura in self.assinaturas:
            if not assinatura.fechada:
                assinatura.fila.put_nowait(evento)

    def estourar_intervalo(self) -> None:
        """O intervalo de espera passou sem evento: ``proximo`` devolve ``None``."""
        for assinatura in self.assinaturas:
            if not assinatura.fechada:
                assinatura.fila.put_nowait(None)

    def falhar_proximo(self) -> None:
        """Faz a espera de cada assinatura aberta falhar quando ela for acordada."""
        for assinatura in self.assinaturas:
            assinatura.falhar = True
