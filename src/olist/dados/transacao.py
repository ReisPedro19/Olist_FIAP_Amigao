"""Transação única por operação sobre o Estado (tarefa 18.8; ADR-007).

``em_transacao`` abre um cursor próprio da conexão do processo, inicia a transação e entrega o
cursor ao trabalho. Se o trabalho termina, a transação é confirmada. Se levanta, é desfeita e a
exceção sobe como está. Assim uma ação que grava em duas tabelas (``seguir`` grava em
``interesse_mercado`` e em ``rascunho_cadastro``) deixa as duas linhas ou nenhuma. O cursor é novo
a cada chamada porque o DuckDB não divide uma conexão entre threads.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

T = TypeVar("T")


def em_transacao(con: Any, trabalho: Callable[[Any], T]) -> T:
    """Roda ``trabalho(cursor)`` numa transação. Confirma ao fim e desfaz se o trabalho levanta."""
    cursor = con.cursor()
    cursor.begin()
    try:
        resultado = trabalho(cursor)
    except BaseException:
        cursor.rollback()
        raise
    cursor.commit()
    return resultado
