"""``rota_pedido`` e ``v_rota_p95`` (Req 6.1, 6.2, 6.8, 10.4, 25.13; Property 63 em 5.5)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import duckdb
import pytest

from olist.dados.carga_csv import carregar
from olist.dados.visoes import criar_derivadas, rota_p95
from tests.dados.csv_util import escrever_csv, origem_vazia

COMPRA = "2018-01-10 12:00:00"
ESTIMADA = "2018-01-20 00:00:00"


def _pedido(i: str, entrega: str, compra: str = COMPRA, estimada: str = ESTIMADA) -> str:
    return f"{i},c1,delivered,{compra},,,{entrega},{estimada}"


@pytest.fixture
def banco(tmp_path: Path) -> Path:
    o = origem_vazia(tmp_path)
    escrever_csv(o, "customers", "c1,u1,01000,sp,RJ")
    escrever_csv(o, "sellers", "s1,01000,sp,SP", "s2,30000,bh,MG")
    escrever_csv(
        o,
        "orders",
        _pedido("o_cedo", "2018-01-15 10:00:00"),  # no prazo
        _pedido("o_mesmo_dia", "2018-01-20 15:00:00"),  # KPI sim, operacional não
        _pedido("o_um_dia", "2018-01-21 00:30:00"),  # os dois
        _pedido("o_inconsistente", "2018-01-09 00:00:00"),  # entrega antes da compra
        "o_aberto,c1,shipped,2018-01-10 12:00:00,,,,2018-01-20 00:00:00",
        "o_dois_sellers,c1,delivered,2018-01-10 12:00:00,,,2018-01-12 12:00:00,2018-01-20 00:00:00",
    )
    escrever_csv(
        o,
        "order_items",
        *(
            f"{p},1,p1,s1,2018-01-12 00:00:00,10.00,1.00"
            for p in ("o_cedo", "o_mesmo_dia", "o_um_dia", "o_inconsistente", "o_aberto")
        ),
        "o_dois_sellers,1,p1,s1,2018-01-12 00:00:00,10.00,1.00",
        "o_dois_sellers,2,p1,s2,2018-01-12 00:00:00,10.00,1.00",
        "o_dois_sellers,3,p1,s2,2018-01-12 00:00:00,10.00,1.00",
    )
    destino = tmp_path / "o.duckdb"
    carregar(o, banco=destino)
    return destino


def _linhas(banco: Path) -> dict[tuple[str, str], tuple[object, ...]]:
    con = duckdb.connect(str(banco), read_only=True)
    try:
        linhas = con.execute(
            "SELECT order_id, seller_state, customer_state, atraso_kpi, atraso_operacional, "
            "atrasado, valido, dias_diff, prazo_dias FROM rota_pedido"
        ).fetchall()
    finally:
        con.close()
    return {(r[0], r[1]): r[2:] for r in linhas}


def test_carga_cria_rota_pedido_com_uf_de_origem_e_destino(banco: Path) -> None:
    """Req 6.1: uma linha por pedido e UF do seller; destino vem de customer_state."""
    linhas = _linhas(banco)
    assert set(linhas) == {
        ("o_cedo", "SP"),
        ("o_mesmo_dia", "SP"),
        ("o_um_dia", "SP"),
        ("o_inconsistente", "SP"),
        ("o_aberto", "SP"),
        ("o_dois_sellers", "SP"),
        ("o_dois_sellers", "MG"),
    }
    assert {v[0] for v in linhas.values()} == {"RJ"}


def test_duas_definicoes_de_atraso(banco: Path) -> None:
    """Req 6.2, 25.13: entrega no próprio dia previsto é Atraso_KPI e não Atraso_Operacional."""
    linhas = _linhas(banco)
    #                              kpi    operacional atrasado dias_diff
    assert linhas[("o_cedo", "SP")][1:4] == (False, False, False)
    assert linhas[("o_mesmo_dia", "SP")][1:4] == (True, False, False)
    assert linhas[("o_um_dia", "SP")][1:4] == (True, True, True)
    assert linhas[("o_mesmo_dia", "SP")][5] == 0
    assert linhas[("o_um_dia", "SP")][5] == 1
    assert linhas[("o_aberto", "SP")][1:4] == (False, False, False)
    assert linhas[("o_aberto", "SP")][5] is None


def test_prazo_e_validade(banco: Path) -> None:
    """Req 6.8, 27.8: prazo é entrega menos compra; pedido inconsistente fica inválido."""
    linhas = _linhas(banco)
    assert linhas[("o_cedo", "SP")][6] == pytest.approx(4 + 22 / 24)
    assert linhas[("o_aberto", "SP")][6] is None
    assert linhas[("o_inconsistente", "SP")][4] is False
    assert linhas[("o_cedo", "SP")][4] is True


def test_v_rota_p95_respeita_amostra_minima_e_janela(banco: Path) -> None:
    """Req 10.4: p95 por Rota só com pedidos válidos e entregues nos 12 meses anteriores."""
    con = duckdb.connect(str(banco), read_only=True)
    try:
        com_piso = rota_p95(con, date(2018, 6, 1), amostra_minima=30)
        sem_piso = rota_p95(con, date(2018, 6, 1), amostra_minima=1)
        depois = rota_p95(con, date(2019, 6, 1), amostra_minima=1)
        antes = rota_p95(con, date(2018, 1, 9), amostra_minima=1)
    finally:
        con.close()
    # SP->RJ: o_cedo, o_mesmo_dia, o_um_dia e o_dois_sellers (inconsistente e aberto ficam fora)
    assert com_piso == [
        ("MG", "RJ", 1, None, "p95_amostra_baixa"),
        ("SP", "RJ", 4, None, "p95_amostra_baixa"),
    ]
    sp = {(a, b): (n, p, av) for a, b, n, p, av in sem_piso}[("SP", "RJ")]
    prazos = sorted([2.0, 4 + 22 / 24, 10 + 3 / 24, 10 + 12.5 / 24])
    esperado = prazos[2] + 0.85 * (prazos[3] - prazos[2])  # posição 0,95 * (4 - 1) = 2,85
    assert sp[0] == 4
    assert sp[1] == pytest.approx(esperado)
    assert sp[2] is None
    assert depois == []  # compras de 2018-01 estão fora dos 12 meses antes de 2019-06-01
    assert antes == []  # compra depois da Data_Referencia não entra


def test_criar_derivadas_e_idempotente(banco: Path) -> None:
    """Req 27.12: recriar não muda o conteúdo."""
    con = duckdb.connect(str(banco))
    try:
        antes = con.execute("SELECT * FROM rota_pedido ORDER BY ALL").fetchall()
        criar_derivadas(con)
        depois = con.execute("SELECT * FROM rota_pedido ORDER BY ALL").fetchall()
    finally:
        con.close()
    assert antes == depois


def test_amostra_minima_invalida(banco: Path) -> None:
    con = duckdb.connect(str(banco), read_only=True)
    try:
        with pytest.raises(ValueError, match="amostra_minima"):
            rota_p95(con, date(2018, 6, 1), amostra_minima=0)
    finally:
        con.close()
