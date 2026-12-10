"""Revisão de segurança da Sprint 2, parte 3: achados de severidade alta da retenção (9.7).

Regressão dos achados 26 e 27 em ``docs/revisoes/seguranca-sprint-2.md``.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import duckdb

from olist.dados.retencao import eliminar_titular, tabelas_duckdb

SQL = (
    Path(__file__).resolve().parents[2] / "src" / "olist" / "dados" / "sql" / "politica_contato.sql"
)
SO_CASO = "cp1_" + "b" * 32


class _Log:
    def registrar(self, **_: Any) -> None:
        return None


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


def test_expurgo_nao_grava_bloqueio_de_pseudonimo_descartavel() -> None:
    from olist.dados.retencao import executar_expurgo

    con = duckdb.connect()
    con.execute(
        "CREATE TABLE sinteticos_optin (cliente_pseudo VARCHAR, opt_in BOOLEAN, validade DATE)"
    )
    con.execute(SQL.read_text(encoding="utf-8"))
    con.execute(
        "INSERT INTO opt_out (cliente_pseudo, ts, origem, responsavel) VALUES "
        "('anon_" + "0" * 32 + "', TIMESTAMP '2017-01-01 00:00:00', 'cliente', 'x'), "
        "(?, TIMESTAMP '2017-01-01 00:00:00', 'cliente', 'x')",
        [SO_CASO],
    )
    executar_expurgo(
        tabelas=tabelas_duckdb(con),
        prazos={"caso_review": 30, "opt_out": 30},
        data_referencia=date(2018, 8, 20),
        registro=_Log(),
        correlacao="c-3",
    )
    total = con.execute("SELECT count(*) FROM bloqueio_contato").fetchone()
    assert total is not None and total[0] == 1
