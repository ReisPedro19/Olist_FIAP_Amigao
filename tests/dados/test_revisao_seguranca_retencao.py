"""Revisão de segurança da Sprint 2, parte 3: achado de severidade alta da retenção (9.7).

Marcado ``xfail(strict=True)``: hoje falha. Achado 28 em ``docs/revisoes/seguranca-sprint-2.md``.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest

from olist.dados.retencao import eliminar_titular, tabelas_duckdb

SQL = (
    Path(__file__).resolve().parents[2] / "src" / "olist" / "dados" / "sql" / "politica_contato.sql"
)
SO_CASO = "cp1_" + "b" * 32


class _Log:
    def registrar(self, **_: Any) -> None:
        return None


@pytest.mark.xfail(
    strict=True,
    reason="Achado 27: eliminar_titular só grava o bloqueio se o Titular tinha linha em opt_out. "
    "Quem só tinha caso_review continua com opt_in verdadeiro em v_politica_contato.",
)
def test_titular_eliminado_sem_opt_out_previo_nao_volta_a_ser_contatavel() -> None:
    con = duckdb.connect()
    con.execute(
        "CREATE TABLE sinteticos_optin (cliente_pseudo VARCHAR, opt_in BOOLEAN, validade DATE)"
    )
    con.execute("INSERT INTO sinteticos_optin VALUES (?, true, DATE '2019-01-01')", [SO_CASO])
    con.execute(SQL.read_text(encoding="utf-8"))
    con.execute(
        "INSERT INTO caso_review (id, cliente_pseudo, estado, aberto_em) "
        "VALUES ('c1', ?, 'resolvido', TIMESTAMP '2018-08-01 00:00:00')",
        [SO_CASO],
    )
    eliminar_titular(
        cliente_pseudo=SO_CASO,
        tabelas=tabelas_duckdb(con),
        data_referencia=date(2018, 8, 20),
        registro=_Log(),
        correlacao="c-1",
        ator="admin-demo",
    )
    linha = con.execute(
        "SELECT opt_in, opt_out FROM v_politica_contato WHERE cliente_pseudo = ?", [SO_CASO]
    ).fetchone()
    assert linha is not None and linha[0] is False and linha[1] is True


@pytest.mark.xfail(
    strict=True,
    reason="Achado 26: eliminar_titular troca só cliente_pseudo. order_id é público no dataset e "
    "religa o caso ao cliente.",
)
def test_eliminacao_nao_deixa_order_id_no_caso_review() -> None:
    con = duckdb.connect()
    con.execute(
        "CREATE TABLE sinteticos_optin (cliente_pseudo VARCHAR, opt_in BOOLEAN, validade DATE)"
    )
    con.execute(SQL.read_text(encoding="utf-8"))
    con.execute(
        "INSERT INTO caso_review (id, order_id, cliente_pseudo, estado, aberto_em) "
        "VALUES ('c1', 'ORDER-PUBLICO-1', ?, 'resolvido', TIMESTAMP '2018-08-01 00:00:00')",
        [SO_CASO],
    )
    eliminar_titular(
        cliente_pseudo=SO_CASO,
        tabelas=tabelas_duckdb(con),
        data_referencia=date(2018, 8, 20),
        registro=_Log(),
        correlacao="c-2",
        ator="admin-demo",
    )
    linha = con.execute("SELECT order_id FROM caso_review WHERE id = 'c1'").fetchone()
    assert linha is not None and linha[0] is None
