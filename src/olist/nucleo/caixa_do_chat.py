"""Caixa de entrada do Reviews para o Chat_Agente (tarefa 18.16; Req 39.4, 41.14, 21.7).
Liga a porta ``CaixaDeEntrada`` do chat (``agentes.reviews.chat``, tipagem estrutural: o ``nucleo``
não importa ``agentes``) ao ``ServicoCasos``. É a mesma fonte, a mesma ordem fixa e os mesmos Cards
válidos (sem rascunho nos escalados) que a tela de casos lista. Só consulta.
"""

from __future__ import annotations

from typing import Any

from olist.nucleo.casos import FiltrosCasos, ServicoCasos


class CaixaDoServicoCasos:
    """``CaixaDeEntrada`` sobre o ``ServicoCasos``."""

    def __init__(self, servico: ServicoCasos) -> None:
        self._servico = servico

    def casos(self, seller_id: str, limite: int) -> list[dict[str, Any]]:
        """Até ``limite`` Cards do seller, na ordem da caixa."""
        return self._servico.listar(seller_id=seller_id, limite=limite).itens

    def total(
        self, seller_id: str, *, severidade: str | None = None, status: str | None = None
    ) -> int:
        """Quantos casos do seller passam no filtro."""
        filtros = FiltrosCasos(severidade=severidade, status=status)
        return self._servico.listar(seller_id=seller_id, filtros=filtros, limite=1).total
