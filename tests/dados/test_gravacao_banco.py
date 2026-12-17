"""Gravação idempotente no DuckDB e Relatorio_Qualidade (Req 27.7, 27.12, 27.1, 24.1, 3.13).

Property 32 (idempotência) e Property 31 (round-trip) em forma de propriedade ficam com a
tarefa 4.8. Aqui estão os exemplos que mostram o comportamento.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import duckdb
import pytest

import olist.dados.carga_csv as carga
from olist.dados.carga_csv import (
    ARQUIVOS,
    TABELAS_GRAVADAS,
    ErroValidacaoCarga,
    carregar,
    impressao_digital,
    impressao_digital_arquivo,
    main,
)
from olist.dados.data_referencia import ErroDataReferencia
from tests.dados.csv_util import escrever_csv, origem_vazia

COMPRA = "2018-01-10 12:00:00"
ANTES = "2018-01-09 12:00:00"


@pytest.fixture
def origem(tmp_path: Path) -> Path:
    """Dataset pequeno com um caso de cada problema do relatório."""
    pasta = tmp_path / "csv"
    pasta.mkdir()
    o = origem_vazia(pasta)
    escrever_csv(o, "customers", "c1,u1,01000,sp,SP", "c1,u1,01000,sp,SP")  # chave repetida
    escrever_csv(o, "geolocation", "01000,-23.5,-46.6,sao paulo,SP", "01000,-23.5,-46.6,sp,SP")
    escrever_csv(
        o,
        "orders",
        f"o1,c1,delivered,{COMPRA},,,{ANTES},{COMPRA}",  # entrega antes da compra
        f"o2,cX,shipped,{COMPRA},,,,{COMPRA}",  # cliente órfão e sem entrega
        "o3,c1,delivered,data ruim,,,,",  # falha de conversão
    )
    escrever_csv(
        o,
        "order_items",
        f"o1,1,p1,s1,{COMPRA},10.505,2.00",
        f"o1,2,p1,s1,{COMPRA},5.00,",
    )
    escrever_csv(o, "order_payments", "o1,1,credit_card,3,12.50")
    escrever_csv(o, "order_reviews", "r1,o1,5,,Ótimo,2018-01-11 00:00:00,2018-01-12 10:00:00")
    escrever_csv(o, "products", "p1,cama_mesa_banho,10,20,1,100,10,10,10", "p2,,,,,,,,")
    escrever_csv(o, "sellers", "s1,01000,sao paulo,SP")
    return o


def _consultar(banco: Path, sql: str) -> list[tuple[object, ...]]:
    con = duckdb.connect(str(banco), read_only=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


# --- tabelas originais --------------------------------------------------------------------


def test_grava_as_tabelas_com_os_nomes_originais(origem: Path, tmp_path: Path) -> None:
    banco = tmp_path / "saida" / "olist.duckdb"  # a pasta é criada
    carregar(origem, banco=banco)
    sql = "SELECT table_name FROM information_schema.tables"
    tabelas = {t for (t,) in _consultar(banco, sql)}
    assert set(TABELAS_GRAVADAS) <= tabelas
    assert set(ARQUIVOS) <= tabelas
    sql = "SELECT column_name FROM duckdb_columns() WHERE table_name = 'products'"
    colunas = {c for (c,) in _consultar(banco, sql)}
    assert {"product_name_lenght", "product_description_lenght"} <= colunas  # Req 3.13


def test_tipos_e_valores_gravados(origem: Path, tmp_path: Path) -> None:
    banco = tmp_path / "o.duckdb"
    carregar(origem, banco=banco)
    sql = "SELECT column_name, data_type FROM duckdb_columns() WHERE table_name = 'order_items'"
    tipos = dict(_consultar(banco, sql))
    assert tipos["price"] == "DECIMAL(12,2)"
    assert tipos["shipping_limit_date"] == "TIMESTAMP"
    assert tipos["order_item_id"] == "INTEGER"
    itens = _consultar(banco, "SELECT price, freight_value, shipping_limit_date FROM order_items")
    assert itens == [
        (Decimal("10.51"), Decimal("2.00"), datetime(2018, 1, 10, 12)),
        (Decimal("5.00"), None, datetime(2018, 1, 10, 12)),
    ]
    assert _consultar(banco, "SELECT geolocation_lat FROM geolocation LIMIT 1") == [(-23.5,)]
    sql = "SELECT order_purchase_timestamp FROM orders WHERE order_id = 'o3'"
    assert _consultar(banco, sql) == [(None,)]  # falha de conversão vira NULL
    assert _consultar(banco, "SELECT review_comment_message FROM order_reviews") == [("Ótimo",)]


def test_arquivo_so_com_cabecalho_cria_tabela_vazia(tmp_path: Path) -> None:
    pasta = tmp_path / "csv_vazio"
    pasta.mkdir()
    banco = tmp_path / "o.duckdb"
    carregar(origem_vazia(pasta), banco=banco)
    assert _consultar(banco, "SELECT count(*) FROM orders") == [(0,)]


# --- idempotência (Req 27.12) -------------------------------------------------------------

_CONTAGENS = "SELECT (SELECT count(*) FROM orders), (SELECT count(*) FROM order_items)"


def test_rodar_duas_vezes_da_o_mesmo_conteudo(origem: Path, tmp_path: Path) -> None:
    banco = tmp_path / "o.duckdb"
    carregar(origem, banco=banco, tamanho_bloco=2)
    antes = impressao_digital_arquivo(banco)
    contagens = _consultar(banco, _CONTAGENS)
    carregar(origem, banco=banco, tamanho_bloco=1)  # outro tamanho de bloco, mesmo resultado
    assert impressao_digital_arquivo(banco) == antes
    assert _consultar(banco, _CONTAGENS) == contagens == [(3, 2)]


def test_dois_bancos_novos_tem_a_mesma_impressao_digital(origem: Path, tmp_path: Path) -> None:
    carregar(origem, banco=tmp_path / "a.duckdb")
    carregar(origem, banco=tmp_path / "b.duckdb")
    a = impressao_digital_arquivo(tmp_path / "a.duckdb")
    assert a == impressao_digital_arquivo(tmp_path / "b.duckdb")


def test_a_impressao_digital_muda_quando_o_conteudo_muda(origem: Path, tmp_path: Path) -> None:
    banco = tmp_path / "o.duckdb"
    carregar(origem, banco=banco)
    antes = impressao_digital_arquivo(banco)
    escrever_csv(origem, "sellers", "s1,01000,sao paulo,SP", "s2,02000,rio,RJ")
    carregar(origem, banco=banco)
    assert impressao_digital_arquivo(banco) != antes
    assert _consultar(banco, "SELECT count(*) FROM sellers") == [
        (2,)
    ]  # sem sobra da carga anterior


def test_data_referencia_gravada_com_a_origem(origem: Path, tmp_path: Path) -> None:
    banco = tmp_path / "o.duckdb"
    sql = "SELECT data_referencia, origem_data_referencia FROM qualidade_carga"
    carregar(origem, banco=banco)
    assert _consultar(banco, sql) == [(date(2018, 1, 10), "padrao")]
    carregar(origem, banco=banco, data_referencia="2018-08-29")
    assert _consultar(banco, sql) == [(date(2018, 8, 29), "parametro")]


def test_falha_no_meio_da_carga_mantem_o_banco_anterior(
    origem: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    banco = tmp_path / "o.duckdb"
    carregar(origem, banco=banco)
    antes = impressao_digital_arquivo(banco)
    escrever_csv(origem, "sellers", "s1,01000,sao paulo,SP", "s2,02000,rio,RJ")

    def quebra(*_: object) -> None:
        raise RuntimeError("falha simulada")

    monkeypatch.setattr(carga, "_gravar_relatorio", quebra)
    with pytest.raises(RuntimeError, match="falha simulada"):
        carregar(origem, banco=banco)
    assert impressao_digital_arquivo(banco) == antes


def test_arquivo_ausente_nao_toca_no_banco(origem: Path, tmp_path: Path) -> None:
    banco = tmp_path / "o.duckdb"
    carregar(origem, banco=banco)
    antes = impressao_digital_arquivo(banco)
    (origem / ARQUIVOS["sellers"]).unlink()
    with pytest.raises(ErroValidacaoCarga):
        carregar(origem, banco=banco)
    assert impressao_digital_arquivo(banco) == antes


def test_parametro_invalido_nao_cria_o_banco(origem: Path, tmp_path: Path) -> None:
    banco = tmp_path / "o.duckdb"
    with pytest.raises(ErroDataReferencia):
        carregar(origem, banco=banco, data_referencia="ontem")
    assert not banco.exists()


# --- Relatorio_Qualidade gravado (Req 27.7) -----------------------------------------------


def test_qualidade_relatorio_por_arquivo(origem: Path, tmp_path: Path) -> None:
    banco = tmp_path / "o.duckdb"
    carregar(origem, banco=banco)
    sql = (
        "SELECT arquivo, linhas_lidas, aceitas, rejeitadas, duplicidades, orfaos, inconsistentes "
        "FROM qualidade_relatorio"
    )
    linhas = {a: list(r) for a, *r in _consultar(banco, sql)}
    assert linhas[ARQUIVOS["customers"]] == [2, 2, 0, 1, 0, 0]
    assert linhas[ARQUIVOS["geolocation"]] == [2, 2, 0, None, 0, 0]
    assert linhas[ARQUIVOS["orders"]] == [3, 3, 0, 0, 1, 1]  # 1 órfão (cX), 1 inconsistente (o1)
    assert linhas[ARQUIVOS["order_items"]] == [2, 2, 0, 0, 0, 0]
    assert len(linhas) == 8


def test_nulos_por_campo_em_json(origem: Path, tmp_path: Path) -> None:
    banco = tmp_path / "o.duckdb"
    carregar(origem, banco=banco)
    sql = f"SELECT nulos_por_campo FROM qualidade_relatorio WHERE arquivo = '{ARQUIVOS['orders']}'"
    ((texto,),) = _consultar(banco, sql)
    nulos = json.loads(str(texto))
    assert nulos["order_delivered_customer_date"] == 2
    assert nulos["order_purchase_timestamp"] == 1  # a data inválida
    assert nulos["order_id"] == 0


def test_falhas_de_conversao_gravadas_com_a_linha(origem: Path, tmp_path: Path) -> None:
    banco = tmp_path / "o.duckdb"
    carregar(origem, banco=banco)
    sql = "SELECT arquivo, linha_arquivo, coluna, valor, tipo FROM qualidade_falha_conversao"
    assert _consultar(banco, sql) == [
        (ARQUIVOS["orders"], 4, "order_purchase_timestamp", "data ruim", "TIMESTAMP")
    ]


def test_orfaos_inconsistentes_e_carga(origem: Path, tmp_path: Path) -> None:
    banco = tmp_path / "o.duckdb"
    carregar(origem, banco=banco)
    sql = "SELECT relacao, linhas, exemplos FROM qualidade_orfao WHERE linhas > 0"
    assert _consultar(banco, sql) == [("orders.customer_id -> customers.customer_id", 1, '["cX"]')]
    sql = "SELECT order_id FROM qualidade_pedido_inconsistente"
    assert _consultar(banco, sql) == [("o1",)]
    sql = (
        "SELECT produtos_categoria_nula, pedidos_sem_entrega, pedidos_sem_estimativa, "
        "pedidos_excluidos_do_risco, traducao_fornecida FROM qualidade_carga"
    )
    assert _consultar(banco, sql) == [
        (1, 2, 1, 2, False)
    ]  # o2 e o3 sem entrega; só o3 sem estimativa
    sql = "SELECT * FROM categoria_canonica"
    assert _consultar(banco, sql) == [
        ("cama_mesa_banho", "cama_mesa_banho", None, "dataset_olist", "Cama, mesa e banho")
    ]


def test_sem_pedidos_grava_data_referencia_nula(tmp_path: Path) -> None:
    banco = tmp_path / "o.duckdb"
    carregar(origem_vazia(tmp_path), banco=banco)
    sql = "SELECT data_referencia, origem_data_referencia FROM qualidade_carga"
    assert _consultar(banco, sql) == [(None, None)]


# --- round-trip de exemplo (a Property 31 fica na 4.8) ------------------------------------


def test_ler_gravar_e_reler_da_valores_equivalentes(origem: Path, tmp_path: Path) -> None:
    banco = tmp_path / "o.duckdb"
    carregar(origem, banco=banco)
    relido = _consultar(banco, "SELECT * FROM order_payments")
    assert relido == [("o1", 1, "credit_card", 3, Decimal("12.50"))]


# --- impressão digital e CLI --------------------------------------------------------------


def test_impressao_digital_nao_depende_da_ordem_das_linhas(origem: Path, tmp_path: Path) -> None:
    banco = tmp_path / "o.duckdb"
    escrever_csv(origem, "sellers", "s1,01000,sao paulo,SP", "s2,02000,rio,RJ")
    carregar(origem, banco=banco)
    con = duckdb.connect(str(banco))
    try:
        antes = impressao_digital(con)
        con.execute("CREATE TEMP TABLE inv AS SELECT * FROM sellers ORDER BY seller_id DESC")
        con.execute("DELETE FROM sellers")
        con.execute("INSERT INTO sellers SELECT * FROM inv")
        assert impressao_digital(con) == antes
    finally:
        con.close()


def test_cli_grava_e_imprime_a_impressao_digital(
    origem: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    banco = tmp_path / "cli.duckdb"
    assert main(["--origem", str(origem), "--banco", str(banco)]) == 0
    primeira = capsys.readouterr().out
    assert main(["--origem", str(origem), "--banco", str(banco)]) == 0
    segunda = capsys.readouterr().out
    assert f"Banco gravado: {banco}" in primeira
    assert "Duplicidades de chave" in primeira
    assert "Nulos por campo" in primeira
    assert "orders.order_delivered_customer_date: 2" in primeira
    assert "Impressão digital do conteúdo: " in segunda
    assert primeira == segunda  # mesma saída, inclusive a impressão digital
