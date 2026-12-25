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
from olist.dados.transacao import com_cursor, em_transacao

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


class _CursorEspiao:
    """Cursor falso que registra as chamadas. ``rollback_falha`` simula o ``rollback`` quebrado."""

    def __init__(self, *, rollback_falha: bool = False) -> None:
        self.chamadas: list[str] = []
        self._rollback_falha = rollback_falha

    def begin(self) -> None:
        self.chamadas.append("begin")

    def commit(self) -> None:
        self.chamadas.append("commit")

    def rollback(self) -> None:
        self.chamadas.append("rollback")
        if self._rollback_falha:
            raise OSError("conexão perdida")

    def close(self) -> None:
        self.chamadas.append("close")


class _ConexaoEspia:
    def __init__(self, cursor: _CursorEspiao) -> None:
        self._cursor = cursor

    def cursor(self) -> _CursorEspiao:
        return self._cursor


def test_fecha_o_cursor_ao_confirmar() -> None:
    cursor = _CursorEspiao()
    assert em_transacao(_ConexaoEspia(cursor), lambda _c: 7) == 7
    assert cursor.chamadas == ["begin", "commit", "close"]


def test_fecha_o_cursor_ao_desfazer() -> None:
    cursor = _CursorEspiao()

    def falha(_c: Any) -> None:
        raise RuntimeError("trabalho falhou")

    with pytest.raises(RuntimeError, match="trabalho falhou"):
        em_transacao(_ConexaoEspia(cursor), falha)
    assert cursor.chamadas == ["begin", "rollback", "close"]


def test_rollback_quebrado_nao_mascara_a_excecao_do_trabalho() -> None:
    cursor = _CursorEspiao(rollback_falha=True)

    def falha(_c: Any) -> None:
        raise RuntimeError("trabalho falhou")

    with pytest.raises(RuntimeError, match="trabalho falhou") as info:
        em_transacao(_ConexaoEspia(cursor), falha)
    assert info.value.__notes__ == ["rollback falhou: OSError"]
    assert cursor.chamadas == ["begin", "rollback", "close"]


def test_com_cursor_fecha_o_cursor_com_e_sem_erro() -> None:
    cursor = _CursorEspiao()
    assert com_cursor(_ConexaoEspia(cursor), lambda _c: "lido") == "lido"
    assert cursor.chamadas == ["close"]

    def falha(_c: Any) -> None:
        raise ValueError("leitura falhou")

    with pytest.raises(ValueError, match="leitura falhou"):
        com_cursor(_ConexaoEspia(cursor), falha)
    assert cursor.chamadas == ["close", "close"]


def test_com_cursor_le_o_estado_real(estado: duckdb.DuckDBPyConnection) -> None:
    em_transacao(estado, _gravar_os_dois)
    assert com_cursor(estado, lambda c: _contar(c, "interesse_mercado")) == 1
