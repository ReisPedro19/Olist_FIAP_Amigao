"""Apoio dos testes do Reviews ligado à aplicação (tarefa 17.4): Base_Carga pequena em DuckDB.

Pedidos atrasados de um seller, todos para a mesma UF e a mesma categoria, mais pedidos entregues
no prazo (que entram no denominador do padrão e que o S1 descarta). Dados fictícios, sem rede e sem
data atual: a Data_Referencia é a de ``qualidade_carga``.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Final

import duckdb

from olist.dados.visoes import ler_sql

DATA_REFERENCIA: Final = date(2018, 8, 29)
SELLER: Final = "a1" * 16
CATEGORIA: Final = "cama_mesa_banho"
UF: Final = "SP"
CHAVE_ID: Final = "0123456789ab"
CABECALHO_SELLER: Final = {"X-Demo-Usuario": f"seller:{SELLER}"}
OUTRO_SELLER: Final = "b2" * 16


def order_id(n: int) -> str:
    return f"{0xAB0000 + n:032x}"


def pseudo(n: int) -> str:
    return "cp1_" + f"{0x1000 + n:032x}"


def criar_base_do_reviews(
    banco: Path, *, atrasados: int = 6, no_prazo: int = 6, com_optin: bool = True
) -> None:
    """Base com ``atrasados`` pedidos do seller em atraso de 2 dias (severidade baixa, sem
    escalonamento) e ``no_prazo`` entregues no prazo, todos com prazo previsto na janela."""
    con = duckdb.connect(str(banco))
    con.execute("CREATE TABLE qualidade_carga (data_referencia DATE)")
    con.execute("INSERT INTO qualidade_carga VALUES (?)", [DATA_REFERENCIA])
    con.execute("CREATE TABLE pseudonimo_meta (chave_id VARCHAR NOT NULL)")
    con.execute("INSERT INTO pseudonimo_meta VALUES (?)", [CHAVE_ID])
    con.execute(
        "CREATE TABLE sinteticos_optin (cliente_pseudo VARCHAR, opt_in BOOLEAN, validade DATE)"
    )
    con.execute(
        "CREATE TABLE orders (order_id VARCHAR, customer_id VARCHAR, order_status VARCHAR, "
        "order_purchase_timestamp TIMESTAMP, order_delivered_customer_date TIMESTAMP, "
        "order_estimated_delivery_date TIMESTAMP)"
    )
    con.execute(
        "CREATE TABLE customers (customer_id VARCHAR, customer_unique_id VARCHAR, "
        "customer_state VARCHAR)"
    )
    con.execute(
        "CREATE TABLE cliente_pseudonimo (customer_unique_id VARCHAR, cliente_pseudo VARCHAR)"
    )
    con.execute(
        "CREATE TABLE order_items (order_id VARCHAR, order_item_id INTEGER, product_id VARCHAR, "
        "seller_id VARCHAR)"
    )
    con.execute("CREATE TABLE sellers (seller_id VARCHAR, seller_state VARCHAR)")
    con.execute("CREATE TABLE products (product_id VARCHAR, product_category_name VARCHAR)")
    con.execute(
        "CREATE TABLE categoria_canonica (product_category_name VARCHAR, "
        "categoria_canonica VARCHAR)"
    )
    con.execute(
        "CREATE TABLE order_reviews (review_id VARCHAR, order_id VARCHAR, review_score INTEGER, "
        "review_comment_title VARCHAR, review_comment_message VARCHAR, "
        "review_creation_date TIMESTAMP, review_answer_timestamp TIMESTAMP)"
    )
    con.execute("INSERT INTO sellers VALUES (?, 'MG')", [SELLER])
    con.execute("INSERT INTO products VALUES ('p1', ?)", [CATEGORIA])
    con.execute("INSERT INTO categoria_canonica VALUES (?, ?)", [CATEGORIA, CATEGORIA])
    compra = datetime(2018, 8, 1, 10)
    for n in range(atrasados + no_prazo):
        atrasado = n < atrasados
        prazo = datetime(2018, 8, 27, 12) if atrasado else datetime(2018, 8, 20, 12)
        entrega = None if atrasado else prazo - timedelta(days=1)
        con.execute(
            "INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?)",
            [order_id(n), f"c{n}", "shipped" if atrasado else "delivered", compra, entrega, prazo],
        )
        con.execute("INSERT INTO customers VALUES (?, ?, ?)", [f"c{n}", f"u{n}", UF])
        con.execute("INSERT INTO cliente_pseudonimo VALUES (?, ?)", [f"u{n}", pseudo(n)])
        con.execute("INSERT INTO order_items VALUES (?, 1, 'p1', ?)", [order_id(n), SELLER])
        if com_optin:
            con.execute(
                "INSERT INTO sinteticos_optin VALUES (?, true, ?)", [pseudo(n), date(2019, 12, 31)]
            )
    con.execute(ler_sql("visoes_reviews.sql"))
    con.close()
