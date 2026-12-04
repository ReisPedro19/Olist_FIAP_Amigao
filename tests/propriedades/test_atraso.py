"""Property 63: relação entre Atraso_KPI e Atraso_Operacional (Req 6.2, 10.2, 25.13)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

import duckdb
from hypothesis import example, given, settings
from hypothesis import strategies as st

from olist.dados.visoes import ler_sql
from tests.geradores.datas import datas

_DDL = (
    "CREATE TABLE customers (customer_id VARCHAR, customer_unique_id VARCHAR, "
    "customer_state VARCHAR);"
    "CREATE TABLE sellers (seller_id VARCHAR, seller_state VARCHAR);"
    "CREATE TABLE order_items (order_id VARCHAR, seller_id VARCHAR);"
    "CREATE TABLE orders (order_id VARCHAR, customer_id VARCHAR, order_status VARCHAR, "
    "order_purchase_timestamp TIMESTAMP, order_delivered_customer_date TIMESTAMP, "
    "order_estimated_delivery_date TIMESTAMP);"
    "INSERT INTO customers VALUES ('c1', 'u1', 'RJ');"
    "INSERT INTO sellers VALUES ('s1', 'SP');"
)

#: entrega relativa à estimativa: de 3 dias antes a 3 dias depois, com precisão de segundo.
_deslocamentos = st.integers(min_value=-3 * 86_400, max_value=3 * 86_400).map(
    lambda s: timedelta(seconds=s)
)
_pedidos = st.lists(st.tuples(datas, _deslocamentos), min_size=1, max_size=20)


def _rota_pedido(pedidos: list[tuple[date, timedelta]]) -> dict[str, tuple[bool, bool, int]]:
    con = duckdb.connect(":memory:")
    try:
        con.execute(_DDL)
        for i, (estimada, desloc) in enumerate(pedidos):
            meia_noite = datetime.combine(estimada, time())
            con.execute(
                "INSERT INTO orders VALUES (?, 'c1', 'delivered', ?, ?, ?)",
                [f"o{i}", meia_noite - timedelta(days=10), meia_noite + desloc, meia_noite],
            )
            con.execute("INSERT INTO order_items VALUES (?, 's1')", [f"o{i}"])
        con.execute(ler_sql("rota_pedido.sql"))
        linhas = con.execute(
            "SELECT order_id, atraso_kpi, atraso_operacional, dias_diff FROM rota_pedido"
        ).fetchall()
    finally:
        con.close()
    return {r[0]: (r[1], r[2], r[3]) for r in linhas}


@settings(max_examples=100)
@given(pedidos=_pedidos)
@example(pedidos=[(date(2018, 1, 20), timedelta(hours=15))])  # mesmo dia, depois de 00:00
@example(pedidos=[(date(2018, 1, 20), timedelta(0))])  # exatamente na estimativa
@example(pedidos=[(date(2018, 12, 31), timedelta(days=1))])  # virada de ano
def test_property_63_atraso_operacional_implica_atraso_kpi(
    pedidos: list[tuple[date, timedelta]],
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 63: Relação entre Atraso_KPI e
    Atraso_Operacional. Para pedido entregue com estimativa à meia-noite, Atraso_Operacional
    implica Atraso_KPI, e a entrega no próprio dia previsto depois de 00:00:00 tem Atraso_KPI
    e não tem Atraso_Operacional."""
    resultado = _rota_pedido(pedidos)
    for i, (estimada, desloc) in enumerate(pedidos):
        kpi, operacional, dias_diff = resultado[f"o{i}"]
        entrega = datetime.combine(estimada, time()) + desloc
        # referência simples
        assert kpi == (desloc > timedelta(0))
        assert dias_diff == (entrega.date() - estimada).days
        assert operacional == (dias_diff >= 1)
        # a relação da Property 63
        if operacional:
            assert kpi
        if entrega.date() == estimada and entrega.time() > time():
            assert kpi and not operacional
