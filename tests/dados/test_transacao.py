"""``em_transacao``: uma operação que grava em duas tabelas deixa as duas linhas ou nenhuma
(tarefa 18.8; ADR-007). Sem rede e sem data atual."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, date, datetime
from typing import Any

import duckdb
import pytest

from olist.dados.estado import (
    ALIAS_ESTADO,
    ArmazemInteresseMercado,
    ArmazemRascunhoCadastro,
    preparar_estado,
)
from olist.dados.transacao import em_transacao

TS = datetime(2018, 8, 20, 12, tzinfo=UTC)


@pytest.fixture
def estado() -> Iterator[duckdb.DuckDBPyConnection]:
    con = duckdb.connect(":memory:")
    preparar_estado(con, None, "demo")
    yield con
    con.close()


def _contar(con: Any, tabela: str) -> int:
    linha = con.execute(f"SELECT count(*) FROM {ALIAS_ESTADO}.{tabela}").fetchone()
    return int(linha[0])


def _gravar_os_dois(cursor: Any) -> None:
    ArmazemInteresseMercado(cursor).registrar(
        id_="card-1|seguir",
        seller_id="s1",
        categoria="cama_mesa_banho",
        uf="SP",
        acao="seguir",
        data_referencia=date(2018, 8, 20),
        ts=TS,
    )
    ArmazemRascunhoCadastro(cursor).gravar(
        id_="rc-card-1", seller_id="s1", oportunidade_id="op_1", campos="{}", criado_em=TS
    )


def test_confirma_as_duas_gravacoes_ao_fim(estado: duckdb.DuckDBPyConnection) -> None:
    assert em_transacao(estado, lambda cursor: (_gravar_os_dois(cursor), "ok")[1]) == "ok"
    assert (_contar(estado, "interesse_mercado"), _contar(estado, "rascunho_cadastro")) == (1, 1)


def test_desfaz_tudo_se_a_segunda_gravacao_falha(estado: duckdb.DuckDBPyConnection) -> None:
    def falha_no_meio(cursor: Any) -> None:
        _gravar_os_dois(cursor)
        raise RuntimeError("falha depois das duas gravações")

    with pytest.raises(RuntimeError, match="falha depois"):
        em_transacao(estado, falha_no_meio)
    assert (_contar(estado, "interesse_mercado"), _contar(estado, "rascunho_cadastro")) == (0, 0)


def test_a_transacao_nao_aparece_para_outro_cursor_antes_de_confirmar(
    estado: duckdb.DuckDBPyConnection,
) -> None:
    visto: list[int] = []

    def gravar_e_olhar(cursor: Any) -> None:
        _gravar_os_dois(cursor)
        visto.append(_contar(estado.cursor(), "interesse_mercado"))

    em_transacao(estado, gravar_e_olhar)
    assert visto == [0] and _contar(estado, "interesse_mercado") == 1
