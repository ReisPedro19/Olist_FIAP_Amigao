"""S3 Estimador_Frete sobre o Database_Olist completo (tarefa 12.3; Req 5.1, 5.3, 5.7, 9.x).
Marker ``dataset``. O esperado vem de outra via: Python puro sobre os CSVs (módulo ``csv``,
``Fraction`` e a interpolação tipo 7), sem DuckDB. A faixa de cubagem usa
``normalizar_produto_dataset`` do S1 (peso ou dimensão nula fica fora, Req 3.14). Só o mapeamento
nome bruto para Categoria_Canonica vem da tabela ``categoria_canonica`` da carga, que tem testes
próprios.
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

from olist.agentes.amigao.s1_normalizador import normalizar_produto_dataset
from olist.agentes.amigao.s3_estimador_frete import (
    JANELA_DIAS,
    TTL_CACHE_HORAS,
    estimar_frete,
    faixa_cubagem,
)
from olist.dados.cache import CacheTTL
from olist.dados.carga_csv import ARQUIVOS, carregar
from olist.dados.repositorio import RepositorioDuckDB
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from tests.agentes.test_amigao_s2_benchmark_preco import referencia_python
from tests.relogio import RelogioInjetado

pytestmark = pytest.mark.dataset
RAIZ = Path(__file__).resolve().parents[2]
AMOSTRA_MINIMA = 30
FATOR = 6000.0
LIMITES = (1.0, 3.0)  # faixas de volume: [0, 1), [1, 3), [3, ∞)
UFS = ("SP", "MG")
REFERENCIA = date(2018, 10, 17)  # Data_Referencia padrão (D19)
#: orçamento do S3 sozinho: a soma de S2 a S4 cabe em 900 ms (design, tabela de latência).
ORCAMENTO_S3_MS = 300


def _linhas(origem: Path, tabela: str) -> Iterator[dict[str, str]]:
    with (origem / ARQUIVOS[tabela]).open(encoding="utf-8", newline="") as f:
        yield from csv.DictReader(f)


@pytest.fixture(scope="module")
def ambiente(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[Path, Path]]:
    pasta = os.environ.get("OLIST_DATA_DIR")
    origem = Path(pasta) if pasta else RAIZ / "Database_Olist"
    if not (origem / ARQUIVOS["orders"]).is_file():
        pytest.skip(f"Dataset_Olist não encontrado em {origem}")
    banco = tmp_path_factory.mktemp("s3_dataset") / "olist.duckdb"
    carregar(origem, banco=banco)
    carregar_sinteticos(banco, ler_config(RAIZ / "config" / "sinteticos.yaml"), b"k" * 32)
    yield origem, banco


def _int(valor: str) -> int | None:
    return int(valor) if valor else None


def _esperado(
    origem: Path, banco: Path
) -> tuple[dict[tuple[str, str, int], list[Decimal]], dict[str, list[Decimal]]]:
    """Fretes por (categoria, UF, faixa) e fretes da categoria inteira, só com os CSVs."""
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
    inicio = datetime.combine(REFERENCIA - timedelta(days=JANELA_DIAS), datetime.min.time())
    fim = datetime.combine(REFERENCIA + timedelta(days=1), datetime.min.time())
    pedidos = {
        r["order_id"]
        for r in _linhas(origem, "orders")
        if r["order_status"] == "delivered"
        and r["order_purchase_timestamp"]
        and inicio <= datetime.fromisoformat(r["order_purchase_timestamp"]) < fim
    }
    uf_do_seller = {r["seller_id"]: r["seller_state"] for r in _linhas(origem, "sellers")}
    produto: dict[str, tuple[str | None, int | None]] = {}  # categoria, faixa (None = sem faixa)
    for r in _linhas(origem, "products"):
        dims = normalizar_produto_dataset(
            {
                "product_weight_g": _int(r["product_weight_g"]),
                "product_length_cm": _int(r["product_length_cm"]),
                "product_height_cm": _int(r["product_height_cm"]),
                "product_width_cm": _int(r["product_width_cm"]),
            },
            FATOR,
        )
        faixa = (
            faixa_cubagem(dims.volume_cm3, LIMITES)
            if dims.na_faixa_cubagem and dims.volume_cm3 is not None
            else None
        )
        produto[r["product_id"]] = (canonica.get(r["product_category_name"]), faixa)
    por_grupo: dict[tuple[str, str, int], list[Decimal]] = defaultdict(list)
    por_categoria: dict[str, list[Decimal]] = defaultdict(list)
    for r in _linhas(origem, "order_items"):
        if r["order_id"] not in pedidos or not r["freight_value"]:
            continue
        categoria, faixa = produto[r["product_id"]]
        if categoria is None:
            continue
        frete = Decimal(r["freight_value"])
        por_categoria[categoria].append(frete)
        if faixa is not None:
            por_grupo[(categoria, uf_do_seller[r["seller_id"]], faixa)].append(frete)
    return por_grupo, por_categoria


def _decimal(f: Fraction) -> Decimal:
    return Decimal(f.numerator) / Decimal(f.denominator)


def test_s3_confere_com_python_puro_em_todas_as_categorias(ambiente: tuple[Path, Path]) -> None:
    origem, banco = ambiente
    por_grupo, por_categoria = _esperado(origem, banco)
    preco = Decimal("100.00")
    suficientes = insuficientes = 0
    centavo = Decimal("0.01")
    with RepositorioDuckDB("amigao", banco) as repo:
        categorias = [
            r[0]
            for r in repo._con.execute(  # só para listar as categorias da carga
                "SELECT DISTINCT categoria_canonica FROM v_amigao_produto "
                "WHERE categoria_canonica IS NOT NULL ORDER BY 1"
            ).fetchall()
        ]
        for categoria in categorias:
            for uf in UFS:
                for faixa in range(len(LIMITES) + 1):
                    fretes = por_grupo.get((categoria, uf, faixa), [])
                    volume = (0.0, *LIMITES)[faixa]  # um volume dentro de cada faixa
                    r = estimar_frete(
                        repo,
                        categoria=categoria,
                        uf_origem=uf,
                        volume_cm3=volume,
                        preco=preco,
                        data_referencia=REFERENCIA,
                        amostra_minima=AMOSTRA_MINIMA,
                        sinal_pesa_pct=Decimal(20),
                        fator_cubagem=FATOR,
                        limites_faixa_cubagem=LIMITES,
                    )
                    rotulo = f"{categoria}/{uf}/faixa {faixa}"
                    if len(fretes) < AMOSTRA_MINIMA:
                        insuficientes += 1
                        assert r.amostra_baixa and r.frete_medio == 0, rotulo
                        assert r.n == len(fretes), rotulo
                        continue
                    suficientes += 1
                    medio = (sum(fretes) / len(fretes)).quantize(centavo, ROUND_HALF_UP)
                    mediana = _decimal(referencia_python(por_categoria[categoria], Fraction(1, 2)))
                    assert r.n == len(fretes), rotulo
                    assert r.frete_medio == medio, rotulo
                    assert r.frete_p75 == _decimal(
                        referencia_python(fretes, Fraction(3, 4))
                    ).quantize(centavo, ROUND_HALF_UP), rotulo
                    assert r.desvio_mediana_categoria == medio - mediana.quantize(
                        centavo, ROUND_HALF_UP
                    ), rotulo
                    exato = medio / preco * 100
                    assert r.frete_sobre_preco_pct == exato.quantize(centavo, ROUND_HALF_UP), rotulo
                    assert r.sinal_pesa is (exato > 20), rotulo
    assert suficientes > 0 and insuficientes > 0  # os dois ramos aparecem no dataset real


def test_s3_cache_e_orcamento_de_tempo(ambiente: tuple[Path, Path]) -> None:
    """Categoria grande: o 2º cálculo vem do cache e o 1º cabe no orçamento do S3."""
    _, banco = ambiente
    relogio = RelogioInjetado()
    cache = CacheTTL(ttl=timedelta(hours=TTL_CACHE_HORAS), relogio=relogio.agora)
    kw = {
        "categoria": "cama_mesa_banho",
        "uf_origem": "SP",
        "volume_cm3": 2.0,
        "preco": Decimal("89.90"),
        "data_referencia": REFERENCIA,
        "amostra_minima": AMOSTRA_MINIMA,
        "sinal_pesa_pct": Decimal(20),
        "fator_cubagem": FATOR,
        "limites_faixa_cubagem": LIMITES,
    }
    with RepositorioDuckDB("amigao", banco) as repo:
        estimar_frete(repo, **kw)  # type: ignore[arg-type]  # aquece o catálogo
        t0 = time.perf_counter()
        a = estimar_frete(repo, cache=cache, **kw)  # type: ignore[arg-type]
        frio_ms = (time.perf_counter() - t0) * 1000
        t0 = time.perf_counter()
        b = estimar_frete(repo, cache=cache, **kw)  # type: ignore[arg-type]
        quente_ms = (time.perf_counter() - t0) * 1000
    assert not a.amostra_baixa and a == b
    assert (cache.acertos, cache.falhas) == (1, 1)
    assert frio_ms < ORCAMENTO_S3_MS, f"S3 levou {frio_ms:.0f} ms"
    assert quente_ms < frio_ms
