"""S2 Benchmark_Preco sobre o Database_Olist completo (tarefa 12.2; Req 4.1, 4.5, 4.7, 9.x).

Marker ``dataset``. O esperado vem de outra via: Python puro sobre os CSVs (módulo ``csv``,
``Fraction`` e a regra de interpolação tipo 7), sem DuckDB. Só o mapeamento nome bruto para
Categoria_Canonica vem da tabela ``categoria_canonica`` da carga, que tem testes próprios.
"""

from __future__ import annotations

import csv
import os
import time
from collections import defaultdict
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from pathlib import Path

import duckdb
import pytest

from olist.agentes.amigao.s2_benchmark_preco import JANELA_DIAS, benchmark_preco
from olist.dados.carga_csv import ARQUIVOS, carregar
from olist.dados.repositorio import RepositorioDuckDB
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from tests.agentes.test_amigao_s2_benchmark_preco import referencia_python

pytestmark = pytest.mark.dataset

RAIZ = Path(__file__).resolve().parents[2]
AMOSTRA_MINIMA = 30
#: Data_Referencia padrão (D19) e uma data anterior, para a janela não coincidir com o fim.
REFERENCIAS = (date(2018, 10, 17), date(2018, 6, 30))
#: orçamento do S2 sozinho: a soma de S2 a S4 cabe em 900 ms (design, tabela de latência).
ORCAMENTO_S2_MS = 300


def _linhas(origem: Path, tabela: str) -> Iterator[dict[str, str]]:
    with (origem / ARQUIVOS[tabela]).open(encoding="utf-8", newline="") as f:
        yield from csv.DictReader(f)


@pytest.fixture(scope="module")
def ambiente(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[Path, Path]]:
    pasta = os.environ.get("OLIST_DATA_DIR")
    origem = Path(pasta) if pasta else RAIZ / "Database_Olist"
    if not (origem / ARQUIVOS["orders"]).is_file():
        pytest.skip(f"Dataset_Olist não encontrado em {origem}")
    banco = tmp_path_factory.mktemp("s2_dataset") / "olist.duckdb"
    carregar(origem, banco=banco)
    carregar_sinteticos(banco, ler_config(RAIZ / "config" / "sinteticos.yaml"), b"k" * 32)
    yield origem, banco


def _precos_por_categoria(origem: Path, banco: Path, referencia: date) -> dict[str, list[Decimal]]:
    """Preços de pedidos `delivered` na janela, por Categoria_Canonica, só com os CSVs."""
    con = duckdb.connect(str(banco), read_only=True)
    try:
        canonica = dict(
            con.execute(
                "SELECT product_category_name, categoria_canonica FROM categoria_canonica "
                "WHERE product_category_name IS NOT NULL"
            ).fetchall()
        )
    finally:
        con.close()
    inicio = datetime.combine(referencia - timedelta(days=JANELA_DIAS), datetime.min.time())
    fim = datetime.combine(referencia + timedelta(days=1), datetime.min.time())
    pedidos = {
        r["order_id"]
        for r in _linhas(origem, "orders")
        if r["order_status"] == "delivered"
        and r["order_purchase_timestamp"]
        and inicio <= datetime.fromisoformat(r["order_purchase_timestamp"]) < fim
    }
    produto_categoria = {
        r["product_id"]: canonica.get(r["product_category_name"])
        for r in _linhas(origem, "products")
    }
    por_categoria: dict[str, list[Decimal]] = defaultdict(list)
    for r in _linhas(origem, "order_items"):
        if r["order_id"] not in pedidos:
            continue
        categoria = produto_categoria.get(r["product_id"])
        if categoria is not None:
            por_categoria[categoria].append(Decimal(r["price"]))
    return por_categoria


@pytest.mark.parametrize("referencia", REFERENCIAS)
def test_s2_confere_com_python_puro_em_todas_as_categorias(
    ambiente: tuple[Path, Path], referencia: date
) -> None:
    origem, banco = ambiente
    esperado = _precos_por_categoria(origem, banco, referencia)
    assert max(len(v) for v in esperado.values()) >= AMOSTRA_MINIMA
    suficientes = insuficientes = 0
    preco = Decimal("100.00")
    with RepositorioDuckDB("amigao", banco) as repo:
        con = repo._con  # só para listar as categorias da carga
        categorias = [
            r[0]
            for r in con.execute(
                "SELECT DISTINCT categoria_canonica FROM v_amigao_produto "
                "WHERE categoria_canonica IS NOT NULL ORDER BY 1"
            ).fetchall()
        ]
        for categoria in categorias:
            r = benchmark_preco(
                repo,
                categoria=categoria,
                preco=preco,
                data_referencia=referencia,
                amostra_minima=AMOSTRA_MINIMA,
            )
            precos = esperado.get(categoria, [])
            assert r.n == len(precos), categoria
            if len(precos) < AMOSTRA_MINIMA:
                insuficientes += 1
                assert r.dados_insuficientes and r.preco_alvo is None, categoria
                continue
            suficientes += 1
            q = {c: referencia_python(precos, Fraction(c, 100)) for c in (25, 50, 75)}
            assert Fraction(r.p25) == q[25], categoria
            assert Fraction(r.p50) == q[50], categoria
            assert Fraction(r.p75) == q[75], categoria
            alvo = (Decimal(q[50].numerator) / Decimal(q[50].denominator)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            # quantize sobre Decimal de divisão de 28 dígitos: a meia exata (x,xx5) é exata
            assert r.preco_alvo == alvo, categoria
            assert min(precos) <= r.preco_alvo <= max(precos)
            ate = sum(1 for p in precos if p <= preco)
            assert r.percentil_preco == (Decimal(100 * ate) / len(precos)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            ), categoria
    assert suficientes > 0 and insuficientes > 0  # os dois ramos aparecem no dataset real


def test_s2_na_data_referencia_padrao_e_dentro_do_orcamento(
    ambiente: tuple[Path, Path],
) -> None:
    """Categoria grande na Data_Referencia padrão: resultado coerente e abaixo do orçamento."""
    _, banco = ambiente
    with RepositorioDuckDB("amigao", banco) as repo:
        kw = {
            "categoria": "cama_mesa_banho",
            "preco": Decimal("89.90"),
            "data_referencia": REFERENCIAS[0],
            "amostra_minima": AMOSTRA_MINIMA,
        }
        benchmark_preco(repo, **kw)  # type: ignore[arg-type]  # aquece o catálogo
        t0 = time.perf_counter()
        r = benchmark_preco(repo, **kw)  # type: ignore[arg-type]
        ms = (time.perf_counter() - t0) * 1000
    assert not r.dados_insuficientes
    assert r.p25 <= r.p50 <= r.p75
    assert r.data_referencia == REFERENCIAS[0]
    assert ms < ORCAMENTO_S2_MS, f"S2 levou {ms:.0f} ms"
