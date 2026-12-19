"""p95 do Amigão abaixo de 3 s sobre o Database_Olist completo (tarefa 13.3; Req 9.1, 26.1).
Marker ``dataset`` e ``integracao``. Pipeline S1 a S6 e rota inteira em Modo_Simulado (Gateway_LLM
com o adaptador simulado), com SQL real sobre o DuckDB da carga. Sem rede e sem credenciais. A
Data_Referencia é a padrão (D19). A duração é de relógio de parede (``time.perf_counter``), porque
a medida é justamente a latência real. A tarefa 13.6 amplia a cobertura de integração do Amigão.
"""

from __future__ import annotations

import math
import os
import time
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest

from olist.api.rotas.amigao import ORCAMENTO_MS
from olist.composicao import montar_pipeline_amigao
from olist.dados.carga_csv import ARQUIVOS, carregar
from olist.dados.repositorio import RepositorioDuckDB
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from tests.api.apoio_amigao import formulario, montar_amigao

pytestmark = [pytest.mark.dataset, pytest.mark.integracao]

RAIZ = Path(__file__).resolve().parents[2]
REFERENCIA = date(2018, 10, 17)
CATEGORIAS = 12
REPETICOES = 5  # cada categoria é pedida uma vez a frio e o resto com cache, como no uso real


@pytest.fixture(scope="module")
def banco(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    pasta = os.environ.get("OLIST_DATA_DIR")
    origem = Path(pasta) if pasta else RAIZ / "Database_Olist"
    if not (origem / ARQUIVOS["orders"]).is_file():
        pytest.skip(f"Dataset_Olist não encontrado em {origem}")
    arquivo = tmp_path_factory.mktemp("amigao_p95") / "olist.duckdb"
    carregar(origem, banco=arquivo)
    carregar_sinteticos(arquivo, ler_config(RAIZ / "config" / "sinteticos.yaml"), b"k" * 32)
    yield arquivo


def _categorias(banco: Path) -> dict[str, str]:
    """Categoria_Canonica -> ela mesma, as mais vendidas primeiro (têm amostra de sobra)."""
    con = duckdb.connect(str(banco), read_only=True)
    try:
        linhas = con.execute(
            "SELECT c.categoria_canonica, count(*) n FROM order_items i "
            "JOIN products p USING (product_id) "
            "JOIN categoria_canonica c ON c.product_category_name = p.product_category_name "
            "GROUP BY 1 ORDER BY n DESC, 1 LIMIT ?",
            [CATEGORIAS],
        ).fetchall()
    finally:
        con.close()
    return {str(r[0]): str(r[0]) for r in linhas}


class FonteReal:
    """Uma conexão somente leitura por consulta: o DuckDB não divide a conexão entre threads."""

    def __init__(self, banco: Path) -> None:
        self._banco = banco

    def _repo(self) -> RepositorioDuckDB:
        return RepositorioDuckDB("amigao", self._banco)

    def consultar(self, nome: str, parametros: Any) -> Any:
        with self._repo() as repo:
            return repo.consultar(nome, parametros)

    def ler(self, visao: str, colunas: Any = None, filtros: Any = None) -> Any:
        with self._repo() as repo:
            return repo.ler(visao, colunas, filtros)


def p95(duracoes: list[float]) -> float:
    ordenadas = sorted(duracoes)
    return ordenadas[math.ceil(0.95 * len(ordenadas)) - 1]


def test_p95_do_amigao_fica_abaixo_de_3_s_sobre_o_dataset_real(
    banco: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    categorias = _categorias(banco)
    assert len(categorias) == CATEGORIAS
    pipeline = montar_pipeline_amigao(
        fabrica_fonte=lambda: FonteReal(banco), mapeador=categorias.get
    )
    m = montar_amigao(data_referencia=REFERENCIA, pipeline=pipeline)
    duracoes: list[float] = []
    cards: list[dict[str, Any]] = []
    for repeticao in range(REPETICOES):
        for n, categoria in enumerate(categorias):
            campos = formulario(categoria=categoria, preco=40 + 10 * n + repeticao)
            inicio = time.perf_counter()
            cards.append(m.servico.analisar(campos, correlacao=f"c-{repeticao}-{n}"))
            duracoes.append((time.perf_counter() - inicio) * 1000)
    assert all(c["estado"] != "invalido" for c in cards)
    assert all(c["modo_simulado"] is True for c in cards)
    medido = p95(duracoes)
    with capsys.disabled():
        print(
            f"\n[p95 Amigão] n={len(duracoes)} p95={medido:.0f} ms "
            f"max={max(duracoes):.0f} ms frio_max={max(duracoes[:CATEGORIAS]):.0f} ms"
        )
    assert medido < ORCAMENTO_MS, f"p95 de {medido:.0f} ms estoura {ORCAMENTO_MS} ms"
