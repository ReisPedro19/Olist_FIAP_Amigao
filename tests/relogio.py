"""Relógio injetado para os testes (Req 26.9: nada usa a data atual)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

DATA_REFERENCIA_PADRAO = date(2018, 8, 29)


@dataclass
class RelogioInjetado:
    """Relógio controlado: o tempo só muda quando o teste manda."""

    _agora: datetime = datetime(2018, 8, 29, 12, 0, 0)

    def agora(self) -> datetime:
        return self._agora

    def hoje(self) -> date:
        return self._agora.date()

    def avancar(self, **delta: float) -> datetime:
        self._agora += timedelta(**delta)
        return self._agora
