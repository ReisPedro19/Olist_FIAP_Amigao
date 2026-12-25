"""Transação única por operação sobre o Estado e leitura com cursor próprio (tarefa 18.8; ADR-007).

``em_transacao`` abre um cursor próprio da conexão do processo, inicia a transação e entrega o
cursor ao trabalho. Se o trabalho termina, a transação é confirmada. Se levanta, é desfeita e a
exceção sobe como está. Assim uma ação que grava em duas tabelas (``seguir`` grava em
``interesse_mercado`` e em ``rascunho_cadastro``) deixa as duas linhas ou nenhuma. Se o próprio
``rollback`` falhar, a exceção original continua sendo a que sobe, com uma nota que nomeia a
falha do ``rollback``.

``com_cursor`` roda uma leitura num cursor próprio. Os dois fecham o cursor ao fim, com ou sem
erro. O cursor é novo a cada chamada porque o DuckDB não divide uma conexão entre threads. A raiz
de composição usa estas funções e não precisa de ``try`` (ADR-008, regra 10).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

T = TypeVar("T")


def em_transacao(con: Any, trabalho: Callable[[Any], T]) -> T:
    """Roda ``trabalho(cursor)`` numa transação. Confirma ao fim e desfaz se o trabalho levanta."""
    cursor = con.cursor()
    try:
        cursor.begin()
        try:
            resultado = trabalho(cursor)
        except BaseException as erro:
            _desfazer_sem_mascarar(cursor, erro)
            raise
        cursor.commit()
        return resultado
    finally:
        cursor.close()


def _desfazer_sem_mascarar(cursor: Any, erro: BaseException) -> None:
    """``rollback`` que não troca a exceção do trabalho pela dele."""
    try:
        cursor.rollback()
    except Exception as falha:
        erro.add_note(f"rollback falhou: {type(falha).__name__}")


def com_cursor(con: Any, leitura: Callable[[Any], T]) -> T:
    """Roda ``leitura(cursor)`` num cursor próprio da conexão e fecha o cursor ao fim."""
    cursor = con.cursor()
    try:
        return leitura(cursor)
    finally:
        cursor.close()
