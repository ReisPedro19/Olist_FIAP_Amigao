"""S4 Risco_Logistico sobre o Database_Olist completo (tarefa 12.4; Req 6.1 a 6.9, 9.x).

Marker ``dataset``. O esperado vem de outra via: Python puro sobre os CSVs (módulo ``csv``,
``Fraction`` e datas), sem DuckDB, com a regra do Req 6 escrita de novo: pedido com entrega e
estimativa preenchidas, sem entrega antes da compra, compra nos 12 meses até o fim do dia da
Data_Referencia, rota por ``seller_state`` distinto do pedido e ``customer_state``, atraso com
``dias_diff >= 1`` (Atraso_Operacional) e peso por pedidos distintos da categoria por UF de
destino. Só o mapeamento nome bruto para Categoria_Canonica vem da tabela ``categoria_canonica``
da carga, que tem testes próprios.
"""

from __future__ import annotations

import csv
import os
import time
from collections import defaultdict
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from fractions import Fraction
from pathlib import Path

import duckdb
import pytest

from olist.agentes.amigao.s4_risco_logistico import (
    JANELA_MESES,
    TTL_CACHE_HORAS,
    UFS_DESTINO,
    LimiaresRisco,
    avaliar_risco,
)
from olist.dados.cache import CacheTTL
from olist.dados.carga_csv import ARQUIVOS, carregar
from olist.dados.repositorio import RepositorioDuckDB
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from tests.relogio import RelogioInjetado

pytestmark = pytest.mark.dataset

RAIZ = Path(__file__).resolve().parents[2]
REFERENCIA = date(2018, 10, 17)  # Data_Referencia padrão (D19)
ORIGENS = ("SP", "MG", "RJ", "AC")
LIMIARES = LimiaresRisco.de_configuracao(
    prob_atraso_media=0.05, prob_atraso_alta=0.15, rota_alta=200, rota_media=30
)
#: orçamento do S4 sozinho: a soma de S2 a S4 cabe em 900 ms (design, tabela de latência).
ORCAMENTO_S4_MS = 300

Rotas = dict[tuple[str, str], tuple[int, int, float]]  # (origem, destino) -> n, atrasados, prazo


def _linhas(origem: Path, tabela: str) -> Iterator[dict[str, str]]:
    with (origem / ARQUIVOS[tabela]).open(encoding="utf-8", newline="") as f:
        yield from csv.DictReader(f)


@pytest.fixture(scope="module")
def ambiente(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[Path, Path]]:
    pasta = os.environ.get("OLIST_DATA_DIR")
    origem = Path(pasta) if pasta else RAIZ / "Database_Olist"
    if not (origem / ARQUIVOS["orders"]).is_file():
        pytest.skip(f"Dataset_Olist não encontrado em {origem}")
    banco = tmp_path_factory.mktemp("s4_dataset") / "olist.duckdb"
    carregar(origem, banco=banco)
    carregar_sinteticos(banco, ler_config(RAIZ / "config" / "sinteticos.yaml"), b"k" * 32)
    yield origem, banco


def _data(valor: str) -> datetime | None:
    return datetime.fromisoformat(valor) if valor else None


def _esperado(
    origem: Path, banco: Path
) -> tuple[Rotas, dict[str, dict[str, int]], list[int], list[str]]:
    """Rotas (n, atrasados, soma do prazo), pesos por categoria e UF, e totais só dos CSVs."""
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
    inicio = datetime.combine(REFERENCIA, datetime.min.time()).replace(
        year=REFERENCIA.year - JANELA_MESES // 12
    )
    fim = datetime.combine(REFERENCIA + timedelta(days=1), datetime.min.time())
    uf_cliente = {r["customer_id"]: r["customer_state"] for r in _linhas(origem, "customers")}
    uf_seller = {r["seller_id"]: r["seller_state"] for r in _linhas(origem, "sellers")}
    categoria_produto = {
        r["product_id"]: canonica.get(r["product_category_name"])
        for r in _linhas(origem, "products")
    }
    elegiveis: dict[str, tuple[str, datetime, datetime, datetime]] = {}
    for r in _linhas(origem, "orders"):
        compra = _data(r["order_purchase_timestamp"])
        entrega = _data(r["order_delivered_customer_date"])
        estimada = _data(r["order_estimated_delivery_date"])
        if compra is None or entrega is None or estimada is None or entrega < compra:
            continue
        destino = uf_cliente.get(r["customer_id"])
        if destino and inicio <= compra < fim:
            elegiveis[r["order_id"]] = (destino, compra, entrega, estimada)
    origens: dict[str, set[str]] = defaultdict(set)
    categorias: dict[str, set[str]] = defaultdict(set)
    for r in _linhas(origem, "order_items"):
        if r["order_id"] not in elegiveis:
            continue
        uf = uf_seller.get(r["seller_id"])
        if uf:
            origens[r["order_id"]].add(uf)
        categoria = categoria_produto.get(r["product_id"])
        if categoria:
            categorias[r["order_id"]].add(categoria)
    rotas: dict[tuple[str, str], list[float]] = defaultdict(lambda: [0, 0, 0.0])
    pesos: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for pedido, (destino, compra, entrega, estimada) in elegiveis.items():
        atrasado = (entrega.date() - estimada.date()).days >= 1
        prazo = (entrega - compra).total_seconds() / 86400
        for uf in origens.get(pedido, ()):
            acumulado = rotas[(uf, destino)]
            acumulado[0] += 1
            acumulado[1] += atrasado
            acumulado[2] += prazo
        for categoria in categorias.get(pedido, ()):
            pesos[categoria][destino] += 1
    saida = {k: (int(v[0]), int(v[1]), v[2]) for k, v in rotas.items()}
    return saida, pesos, [len(elegiveis)], sorted(pesos)


def test_s4_confere_com_python_puro_em_todas_as_categorias(ambiente: tuple[Path, Path]) -> None:
    origem, banco = ambiente
    rotas, pesos, (elegiveis,), categorias = _esperado(origem, banco)
    assert elegiveis > 50_000 and len(categorias) > 50
    com_dados = insuficientes = 0
    with RepositorioDuckDB("amigao", banco) as repo:
        for uf_origem in ORIGENS:
            for categoria in categorias:
                r = avaliar_risco(
                    repo,
                    categoria=categoria,
                    uf_origem=uf_origem,
                    data_referencia=REFERENCIA,
                    limiares=LIMIARES,
                )
                rotulo = f"{uf_origem}/{categoria}"
                assert [x.uf_destino for x in r.rotas] == list(UFS_DESTINO), rotulo
                participantes: list[tuple[int, Fraction, int]] = []
                for rota in r.rotas:
                    n, atrasados, soma_prazo = rotas.get((uf_origem, rota.uf_destino), (0, 0, 0.0))
                    assert rota.n == n, f"{rotulo}/{rota.uf_destino}"
                    if n == 0:
                        assert rota.aviso == "rota_sem_dados" and rota.prob_atraso == 0, rotulo
                        continue
                    assert rota.prob_atraso == Fraction(atrasados, n), f"{rotulo}/{rota.uf_destino}"
                    assert rota.prazo_medio_dias == pytest.approx(soma_prazo / n, abs=0.051)
                    assert rota.classe == LIMIARES.classe(Fraction(atrasados, n))
                    assert rota.confianca_rota == LIMIARES.confianca(n)
                    peso = pesos[categoria].get(rota.uf_destino, 0)
                    if peso:
                        participantes.append((peso, Fraction(atrasados, n), n))
                total = sum(p for p, _, _ in participantes)
                if not total:
                    assert r.agregado.n == 0 and r.dados_insuficientes, rotulo
                    assert not r.publica_sinal, rotulo
                    insuficientes += 1
                    continue
                esperado = sum((p * prob for p, prob, _ in participantes), Fraction(0)) / total
                assert r.agregado.prob_atraso_ponderada == esperado, rotulo
                assert r.agregado.n == sum(n for _, _, n in participantes), rotulo
                assert r.agregado.classe == LIMIARES.classe(esperado), rotulo
                com_dados += 1
                insuficientes += r.dados_insuficientes
                assert r.publica_sinal == (
                    r.agregado.classe == "alta" and r.agregado.confianca_rota != "baixa"
                ), rotulo
    # os dois ramos aparecem no dataset real
    assert com_dados > 0 and insuficientes > 0


def test_s4_cache_e_orcamento_de_tempo(ambiente: tuple[Path, Path]) -> None:
    """Categoria grande: o 2º cálculo vem do cache e o 1º cabe no orçamento do S4."""
    _, banco = ambiente
    relogio = RelogioInjetado()
    cache = CacheTTL(ttl=timedelta(hours=TTL_CACHE_HORAS), relogio=relogio.agora)
    with RepositorioDuckDB("amigao", banco) as repo:
        avaliar_risco(  # aquece o catálogo
            repo,
            categoria="cama_mesa_banho",
            uf_origem="SP",
            data_referencia=REFERENCIA,
            limiares=LIMIARES,
        )
        kw = {
            "categoria": "cama_mesa_banho",
            "uf_origem": "SP",
            "data_referencia": REFERENCIA,
            "limiares": LIMIARES,
            "cache": cache,
        }
        t0 = time.perf_counter()
        a = avaliar_risco(repo, **kw)  # type: ignore[arg-type]
        frio_ms = (time.perf_counter() - t0) * 1000
        t0 = time.perf_counter()
        b = avaliar_risco(repo, **kw)  # type: ignore[arg-type]
        quente_ms = (time.perf_counter() - t0) * 1000
    assert not a.dados_insuficientes and a == b
    assert (cache.acertos, cache.falhas) == (1, 1)
    assert frio_ms < ORCAMENTO_S4_MS, f"S4 levou {frio_ms:.0f} ms"
    assert quente_ms < frio_ms
