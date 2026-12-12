"""Linhas de base sobre o Database_Olist completo (Req 25.9 a 25.17, 25.19).

Marker ``dataset``: lê os CSVs só pela Carga_CSV, sem Data_Referencia nos cálculos. Tolerância
de ±0,1 p.p. nas taxas e ±0,01 nas notas. Se um valor sair da tolerância, o teste falha e a
diferença vai ao product-owner; a consulta não é ajustada para "bater".
"""

from __future__ import annotations

import os
from pathlib import Path

import duckdb
import pytest

from olist.dados.carga_csv import ARQUIVOS, carregar
from olist.dados.linhas_base import DECLARADA_SEM_TRATAMENTO, REFERENCIAS, LinhaBase

pytestmark = pytest.mark.dataset

RAIZ = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def carga(tmp_path_factory: pytest.TempPathFactory) -> tuple[dict[str, LinhaBase], Path]:
    pasta = os.environ.get("OLIST_DATA_DIR")
    origem = Path(pasta) if pasta else RAIZ / "Database_Olist"
    if not (origem / ARQUIVOS["orders"]).is_file():
        pytest.skip(f"Dataset_Olist não encontrado em {origem}")
    banco = tmp_path_factory.mktemp("linhas_base") / "olist.duckdb"
    relatorio = carregar(origem, banco=banco)
    return {x.linha_base: x for x in relatorio.linhas_base}, banco


@pytest.mark.parametrize(
    ("nome", "valor", "tolerancia"),
    [
        ("recompra", 3.12, 0.1),  # 25.9
        ("compra_unica", 96.88, 0.1),  # 25.10
        ("receita_recorrente", 5.90, 0.1),  # 25.11
        ("pedidos_entregues", 97.0, 0.1),  # 25.12
        ("nota_atrasados", 2.57, 0.01),  # 25.13
        ("nota_no_prazo", 4.29, 0.01),  # 25.14
        ("avaliacoes_baixas_atrasados", 54.0, 0.1),  # 25.15
        ("concentracao_top10_sellers", 67.6, 0.1),  # 25.16
    ],
)
def test_linha_base_dentro_da_tolerancia(
    carga: tuple[dict[str, LinhaBase], Path], nome: str, valor: float, tolerancia: float
) -> None:
    linha = carga[0][nome]
    assert linha.valor_calculado is not None
    assert linha.valor_calculado == pytest.approx(valor, abs=tolerancia)
    assert linha.dentro_tolerancia


def test_contagens_exatas(carga: tuple[dict[str, LinhaBase], Path]) -> None:
    """25.9, 25.10, 25.16: 2.997 de 96.096 clientes; 93.099 de compra única; 310 de 3.095."""
    lb = carga[0]
    assert (lb["recompra"].numerador, lb["recompra"].n) == (2_997, 96_096)
    assert (lb["compra_unica"].numerador, lb["compra_unica"].n) == (93_099, 96_096)
    assert (
        lb["concentracao_top10_sellers"].numerador,
        lb["concentracao_top10_sellers"].n,
    ) == (310, 3_095)


def test_amostra_dos_atrasados(carga: tuple[dict[str, LinhaBase], Path]) -> None:
    """25.13: o valor de referência é n = 7.661 pedidos (cada order_id uma vez, com a média
    das notas), por decisão do usuário no gate 5.6, opção (a). O dataset tem 7.700 linhas
    de avaliação desses pedidos porque 39 pedidos têm duas avaliações, e a segunda
    asserção documenta essa diferença. A nota é 2,57 nos dois casos."""
    _, banco = carga
    assert carga[0]["nota_atrasados"].n == 7_661
    con = duckdb.connect(str(banco), read_only=True)
    try:
        linha = con.execute(
            "SELECT count(*), avg(r.review_score) FROM orders AS o "
            "JOIN order_reviews AS r ON r.order_id = o.order_id "
            "WHERE o.order_status = 'delivered' "
            "AND o.order_delivered_customer_date > o.order_estimated_delivery_date"
        ).fetchone()
    finally:
        con.close()
    assert linha is not None
    assert linha[0] == 7_700
    assert linha[1] == pytest.approx(2.57, abs=0.01)


def test_recompra_e_compra_unica_somam_100(carga: tuple[dict[str, LinhaBase], Path]) -> None:
    lb = carga[0]
    soma = (lb["recompra"].valor_calculado or 0) + (lb["compra_unica"].valor_calculado or 0)
    assert soma == pytest.approx(100.0)


def test_qualidade_linha_base_registra_todas_dentro(
    carga: tuple[dict[str, LinhaBase], Path],
) -> None:
    """25.19: a carga grava calculado, referência e diferença, todas dentro da tolerância."""
    _, banco = carga
    con = duckdb.connect(str(banco), read_only=True)
    try:
        linhas = con.execute(
            "SELECT linha_base, diferenca, dentro_tolerancia FROM qualidade_linha_base"
        ).fetchall()
    finally:
        con.close()
    assert {r[0] for r in linhas} == set(REFERENCIAS)
    assert all(r[2] for r in linhas), linhas


def test_sem_tratamento_fica_como_declarada() -> None:
    """25.17: ~14% é linha de base declarada, sem cálculo sobre o dataset."""
    assert DECLARADA_SEM_TRATAMENTO == 14.0
    assert "sem_tratamento" not in REFERENCIAS
