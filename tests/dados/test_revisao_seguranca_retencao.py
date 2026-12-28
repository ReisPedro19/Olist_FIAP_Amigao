"""Revisão de segurança da Sprint 2, parte 3: achados de severidade alta da retenção (9.7).

Regressão dos achados 26 e 27 em ``docs/revisoes/seguranca-sprint-2.md``.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any

from olist.dados.retencao import eliminar_titular, tabelas_duckdb
from tests.dados.estado_util import CHAVE_ID, abrir, inserir_caso, inserir_opt_out

SO_CASO = "cp1_" + "b" * 32


class _Log:
    def registrar(self, **_: Any) -> None:
        return None


def test_titular_eliminado_sem_opt_out_previo_nao_volta_a_ser_contatavel() -> None:
    con = abrir([SO_CASO])
    inserir_caso(con, "c1", SO_CASO, datetime(2018, 8, 1), estado="resolvido")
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


def test_titular_so_com_opt_in_sintetico_tambem_fica_bloqueado_com_a_chave_da_carga() -> None:
    """Sem linha no Estado, o bloqueio leva o chave_id atual da carga (``pseudonimo_meta``)."""
    con = abrir([SO_CASO])
    eliminar_titular(
        cliente_pseudo=SO_CASO,
        tabelas=tabelas_duckdb(con),
        data_referencia=date(2018, 8, 20),
        registro=_Log(),
        correlacao="c-1b",
        ator="admin-demo",
    )
    linha = con.execute("SELECT chave_id FROM estado.bloqueio_contato").fetchall()
    assert linha == [(CHAVE_ID,)]
    politica = con.execute(
        "SELECT opt_in, opt_out FROM v_politica_contato WHERE cliente_pseudo = ?", [SO_CASO]
    ).fetchone()
    assert politica == (False, True)


ORDER_A = "a" * 32


def test_eliminacao_nao_deixa_order_id_no_caso_review() -> None:
    con = abrir()
    inserir_caso(con, "c1", SO_CASO, datetime(2018, 8, 1), estado="resolvido", order_id="a" * 32)
    eliminar_titular(
        cliente_pseudo=SO_CASO,
        tabelas=tabelas_duckdb(con),
        data_referencia=date(2018, 8, 20),
        registro=_Log(),
        correlacao="c-2",
        ator="admin-demo",
    )
    linha = con.execute("SELECT order_id FROM estado.caso_review").fetchone()
    assert linha is not None and linha[0] is None


def test_eliminacao_reescreve_o_id_e_nenhuma_coluna_guarda_o_order_id() -> None:
    """PEND-4, ADR-007 7: ``caso-<tipo>-<order_id>`` vira ``caso-<tipo>-eliminado-<n>``."""
    outro_order = "b" * 32
    outro_titular = "cp1_" + "c" * 32
    con = abrir()
    for tipo, order_id in (("atraso", ORDER_A), ("avaliacao", ORDER_A), ("atraso", outro_order)):
        con.execute(
            "INSERT INTO estado.caso_review VALUES (?, ?, ?, ?, 'aberto', 'media', 'aberto', ?, "
            "NULL, 'reativo', ?, NULL, NULL)",
            [
                f"caso-{tipo}-{order_id}",
                order_id,
                SO_CASO if order_id == ORDER_A else outro_titular,
                CHAVE_ID,
                datetime(2018, 8, 1),
                tipo,
            ],
        )
    eliminar_titular(
        cliente_pseudo=SO_CASO,
        tabelas=tabelas_duckdb(con),
        data_referencia=date(2018, 8, 20),
        registro=_Log(),
        correlacao="c-3",
        ator="admin-demo",
    )
    linhas = con.execute("SELECT * FROM estado.caso_review ORDER BY id").fetchall()
    eliminados = [x for x in linhas if x[2].startswith("anon_")]
    assert sorted(x[0] for x in eliminados) == [
        "caso-atraso-eliminado-1",
        "caso-avaliacao-eliminado-1",
    ]
    assert ORDER_A not in json.dumps(linhas, default=str)
    # O caso de outro Titular nao muda, nem o id nem o order_id.
    assert (f"caso-atraso-{outro_order}", outro_order) == tuple(
        next(x for x in linhas if x[2] == outro_titular)[:2]
    )


def test_expurgo_nao_grava_bloqueio_de_pseudonimo_descartavel() -> None:
    from olist.dados.retencao import executar_expurgo

    con = abrir()
    inserir_opt_out(con, "anon_" + "0" * 32, datetime(2017, 1, 1), responsavel="x")
    inserir_opt_out(con, SO_CASO, datetime(2017, 1, 1), responsavel="x")
    executar_expurgo(
        tabelas=tabelas_duckdb(con),
        prazos={"caso_review": 30, "opt_out": 30},
        data_referencia=date(2018, 8, 20),
        registro=_Log(),
        correlacao="c-3",
    )
    total = con.execute("SELECT count(*) FROM estado.bloqueio_contato").fetchone()
    assert total is not None and total[0] == 1
