"""Consulta ``reviews_prazos_vencidos`` (17.4): entrada do evento ``prazo_vencido`` do Agendador.

Req 1.3 e 10.1. Pedidos com prazo previsto em ``(ref - janela, ref + 1 dia]``, de qualquer status
menos ``canceled``, com o seller de cada item. Base pequena de ``tests/api/apoio_reviews.py``.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import duckdb
import pytest

from olist.dados.repositorio import ErroAcessoVisao, RepositorioDuckDB, prazos_vencidos
from tests.api.apoio_reviews import (
    DATA_REFERENCIA,
    OUTRO_SELLER,
    SELLER,
    criar_base_do_reviews,
    order_id,
    pseudo,
)

ATRASADOS = {(SELLER, order_id(n)) for n in range(6)}
NO_PRAZO = {(SELLER, order_id(n)) for n in range(6, 12)}


@pytest.fixture
def banco(tmp_path: Path) -> Path:
    destino = tmp_path / "carga.duckdb"
    criar_base_do_reviews(destino)
    return destino


def test_a_janela_de_30_dias_traz_os_atrasados_e_os_entregues_no_prazo(banco: Path) -> None:
    with RepositorioDuckDB("reviews_alertas", banco) as repo:
        pares = repo.prazos_vencidos(DATA_REFERENCIA, 30)
    assert set(pares) == ATRASADOS | NO_PRAZO
    assert pares == sorted(pares)  # ordem fixa: o mesmo dia gera sempre os mesmos eventos


def test_a_borda_inferior_e_aberta(banco: Path) -> None:
    """Prazo em 08-20 fica fora de ``(08-20, 08-29]``, que tem 9 dias."""
    with RepositorioDuckDB("reviews_alertas", banco) as repo:
        assert set(repo.prazos_vencidos(DATA_REFERENCIA, 9)) == ATRASADOS
        assert set(repo.prazos_vencidos(DATA_REFERENCIA, 10)) == ATRASADOS | NO_PRAZO


def test_a_borda_superior_e_a_data_mais_um_dia(banco: Path) -> None:
    """Prazo em 08-27 entra com ref 08-26 (ref + 1 dia) e sai com ref 08-25."""
    with RepositorioDuckDB("reviews_alertas", banco) as repo:
        assert set(repo.prazos_vencidos(date(2018, 8, 26), 30)) == ATRASADOS | NO_PRAZO
        assert set(repo.prazos_vencidos(date(2018, 8, 25), 30)) == NO_PRAZO


def test_sem_data_vale_a_data_do_dataset(banco: Path) -> None:
    """Sem Data_Referencia vale a maior compra da base (08-01): nenhum prazo está na janela."""
    with RepositorioDuckDB("reviews_alertas", banco) as repo:
        assert repo.prazos_vencidos(None, 30) == []


@pytest.mark.parametrize("janela", [0, -1, True])
def test_janela_invalida_e_recusada(banco: Path, janela: int) -> None:
    with RepositorioDuckDB("reviews_alertas", banco) as repo, pytest.raises(ValueError):
        prazos_vencidos(repo, DATA_REFERENCIA, janela)


PRAZO_NA_JANELA = datetime(2018, 8, 27, 12)


def _inserir_pedido(
    banco: Path, n: int, *, status: str, prazo: datetime | None, sellers: list[str]
) -> str:
    """Acrescenta à base o pedido ``order_id(n)``, com um item por elemento de ``sellers``."""
    con = duckdb.connect(str(banco))
    con.execute(
        "INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?)",
        [order_id(n), f"c{n}", status, datetime(2018, 8, 1, 10), None, prazo],
    )
    con.execute("INSERT INTO customers VALUES (?, ?, 'SP')", [f"c{n}", f"u{n}"])
    con.execute("INSERT INTO cliente_pseudonimo VALUES (?, ?)", [f"u{n}", pseudo(n)])
    con.executemany(
        "INSERT INTO order_items VALUES (?, ?, 'p1', ?)",
        [[order_id(n), item, seller] for item, seller in enumerate(sellers, start=1)],
    )
    con.close()
    return order_id(n)


def test_pedido_cancelado_fica_fora(banco: Path) -> None:
    cancelado = _inserir_pedido(
        banco, 20, status="canceled", prazo=PRAZO_NA_JANELA, sellers=[SELLER]
    )
    with RepositorioDuckDB("reviews_alertas", banco) as repo:
        pares = repo.prazos_vencidos(DATA_REFERENCIA, 30)
    assert cancelado not in {o for _, o in pares}
    assert set(pares) == ATRASADOS | NO_PRAZO


def test_pedido_sem_prazo_previsto_fica_fora(banco: Path) -> None:
    sem_prazo = _inserir_pedido(banco, 21, status="shipped", prazo=None, sellers=[SELLER])
    with RepositorioDuckDB("reviews_alertas", banco) as repo:
        pares = repo.prazos_vencidos(DATA_REFERENCIA, 30)
    assert sem_prazo not in {o for _, o in pares}
    assert set(pares) == ATRASADOS | NO_PRAZO


def test_pedido_com_dois_sellers_gera_um_par_por_seller_sem_repetir(banco: Path) -> None:
    """Dois itens do mesmo seller viram um par só (``DISTINCT``); o outro seller ganha o seu."""
    con = duckdb.connect(str(banco))
    con.execute("INSERT INTO sellers VALUES (?, 'RJ')", [OUTRO_SELLER])
    con.close()
    pedido = _inserir_pedido(
        banco, 22, status="shipped", prazo=PRAZO_NA_JANELA, sellers=[SELLER, SELLER, OUTRO_SELLER]
    )
    with RepositorioDuckDB("reviews_alertas", banco) as repo:
        pares = repo.prazos_vencidos(DATA_REFERENCIA, 30)
    assert [par for par in pares if par[1] == pedido] == sorted(
        [(OUTRO_SELLER, pedido), (SELLER, pedido)]
    )
    assert len(pares) == len(set(pares))
    assert pares == sorted(pares)


def test_so_o_reviews_pode_pedir_a_consulta(banco: Path) -> None:
    with RepositorioDuckDB("amigao", banco) as repo, pytest.raises(ErroAcessoVisao):
        repo.consultar("reviews_prazos_vencidos", {"data_referencia": None, "janela_dias": 30})
