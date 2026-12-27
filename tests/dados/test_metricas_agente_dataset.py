"""``v_metricas_agente`` sobre o Database_Olist (tarefa 21.1; Req 22.7).

Carga real e Dados_Sinteticos, Estado num arquivo temporário. Os clientes com compra em maio de
2018 são atribuídos em 2018-05-31 a tratamento ou controle por uma regra fixa de teste (não é o
Grupo_Controle da 19.3: aqui só importa ter os dois grupos). A compra em 90 dias da macro é
comparada com uma contagem feita em Python sobre os pedidos lidos da Visão_Agente. Imprime a
medição com ``-s``. Marcado ``dataset``.
"""

from __future__ import annotations

import os
import time
from datetime import date, timedelta
from pathlib import Path

import pytest

from olist.dados.carga_csv import carregar
from olist.dados.estado import conectar
from olist.dados.metricas_agente import metricas_agente
from olist.dados.sinteticos import carregar_sinteticos, ler_config

pytestmark = pytest.mark.dataset

RAIZ = Path(__file__).resolve().parents[2]
CHAVE = b"k" * 32
D0 = date(2018, 5, 31)
REF = date(2018, 10, 17)


@pytest.fixture(scope="module")
def banco_real(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = os.environ.get("OLIST_DATA_DIR")
    origem = Path(pasta) if pasta else RAIZ / "Database_Olist"
    if not (origem / "olist_orders_dataset.csv").is_file():
        pytest.skip(f"Dataset_Olist não encontrado em {origem}")
    destino = tmp_path_factory.mktemp("metricas_agente") / "olist.duckdb"
    carregar(origem, banco=destino)
    carregar_sinteticos(destino, ler_config(RAIZ / "config" / "sinteticos.yaml"), CHAVE)
    return destino


def test_compra_por_grupo_no_dataset(banco_real: Path, tmp_path: Path) -> None:
    estado = tmp_path / "estado" / "olist_estado.duckdb"
    estado.parent.mkdir(parents=True)
    con = conectar(banco_real, estado, "demo")
    try:
        pedidos = con.execute(
            "SELECT cliente_pseudo, CAST(order_purchase_timestamp AS DATE) "
            "FROM v_reativacao_pedido WHERE order_purchase_timestamp IS NOT NULL"
        ).fetchall()
        clientes = sorted({p for p, d in pedidos if date(2018, 5, 1) <= d <= D0})
        grupos = {p: "controle" if int(p[-2:], 16) % 10 == 0 else "tratamento" for p in clientes}
        con.execute(
            "INSERT INTO estado.grupo_reativacao "
            "SELECT unnest(CAST(? AS VARCHAR[])), ?, unnest(CAST(? AS VARCHAR[])), 'gc1', "
            "CAST(0.1 AS DECIMAL(5, 4)), ?, ?",
            [list(grupos), "0123456789ab", list(grupos.values()), "abcdef012345", D0],
        )

        inicio = time.perf_counter()
        linhas = metricas_agente(con, REF)
        duracao_ms = (time.perf_counter() - inicio) * 1000
    finally:
        con.close()

    fim = D0 + timedelta(days=90)
    compradores = {p for p, d in pedidos if p in grupos and D0 < d <= fim}
    esperado = {
        g: (
            sum(1 for p in compradores if grupos[p] == g),
            sum(1 for v in grupos.values() if v == g),
        )
        for g in ("tratamento", "controle")
    }
    compra = {x.grupo: (x.numerador, x.denominador) for x in linhas if x.metrica == "compra"}
    assert compra == esperado
    ganho = next(x for x in linhas if x.metrica == "ganho_incremental")
    t, c = esperado["tratamento"], esperado["controle"]
    assert ganho.valor == pytest.approx(t[0] / t[1] - c[0] / c[1])
    for x in linhas:
        if x.unidade == "taxa" and x.valor is not None:
            assert 0.0 <= x.valor <= 1.0
    print(
        f"\nclientes={len(grupos)} compra tratamento={t[0]}/{t[1]} controle={c[0]}/{c[1]} "
        f"ganho={ganho.valor:.4f} tempo={duracao_ms:.0f} ms"
    )
