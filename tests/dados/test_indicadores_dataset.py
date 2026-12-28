"""``v_indicadores`` sobre o Database_Olist (tarefa 21.3; Req 25.1, 25.2, 25.6, 25.8 a 25.13).

Carga real e Dados_Sinteticos, Estado num arquivo temporário. Na Data_Referencia padrão
(2018-10-17, o maior ``order_purchase_timestamp``), o corte de outubro inclui todo o dataset: o
valor de recompra, receita recorrente e nota dos atrasados é igual à linha de base, e a base é a
de ``v_linhas_base`` e a do relatório, com a tolerância de ±0,1 p.p. e ±0,01 na nota. Imprime a
medição com ``-s``. Marcado ``dataset``.
"""

from __future__ import annotations

import os
import time
from datetime import date
from pathlib import Path

import pytest

from olist.dados.carga_csv import carregar
from olist.dados.estado import conectar
from olist.dados.indicadores import indicadores
from olist.dados.sinteticos import carregar_sinteticos, ler_config

pytestmark = pytest.mark.dataset

RAIZ = Path(__file__).resolve().parents[2]
CHAVE = b"k" * 32
REF = date(2018, 10, 17)


@pytest.fixture(scope="module")
def banco_real(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = os.environ.get("OLIST_DATA_DIR")
    origem = Path(pasta) if pasta else RAIZ / "Database_Olist"
    if not (origem / "olist_orders_dataset.csv").is_file():
        pytest.skip(f"Dataset_Olist não encontrado em {origem}")
    destino = tmp_path_factory.mktemp("indicadores") / "olist.duckdb"
    carregar(origem, banco=destino)
    carregar_sinteticos(destino, ler_config(RAIZ / "config" / "sinteticos.yaml"), CHAVE)
    return destino


def test_indicadores_no_dataset_batem_com_as_linhas_de_base(
    banco_real: Path, tmp_path: Path
) -> None:
    estado = tmp_path / "estado" / "olist_estado.duckdb"
    estado.parent.mkdir(parents=True)
    con = conectar(banco_real, estado, "demo")
    try:
        inicio = time.perf_counter()
        linhas = {x.indicador: x for x in indicadores(con, REF)}
        duracao_ms = (time.perf_counter() - inicio) * 1000
        anterior = {x.indicador: x for x in indicadores(con, REF, mes=date(2018, 6, 1))}
        base = dict(con.execute("SELECT linha_base, valor_calculado FROM v_linhas_base").fetchall())
    finally:
        con.close()
    recompra = linhas["recompra"]
    assert recompra.n == 96096
    assert recompra.valor == pytest.approx(2997 / 96096)
    assert recompra.base == pytest.approx(recompra.valor)
    assert abs(100 * recompra.base - 3.12) <= 0.1
    assert abs(100 * recompra.base - base["recompra"]) <= 1e-9
    receita = linhas["receita_recorrente"]
    assert abs(100 * receita.valor - 5.90) <= 0.1
    assert abs(100 * receita.base - base["receita_recorrente"]) <= 1e-9
    nota = linhas["nota_media_atrasados"]
    assert nota.n == 7661
    assert abs(nota.valor - 2.57) <= 0.01
    assert abs(nota.base - base["nota_atrasados"]) <= 1e-9
    # Sem caso no Estado, 25.18 não tem base de medição; a declarada (14%) acompanha.
    sem_tratamento = linhas["avaliacoes_baixas_sem_tratamento"]
    assert (sem_tratamento.motivo, sem_tratamento.base) == ("sem_base", 0.14)
    # A base não muda com o período (25.8); o valor de junho é menor, com menos clientes.
    assert anterior["recompra"].base == recompra.base
    assert anterior["recompra"].n < recompra.n
    assert anterior["recompra"].data_referencia == date(2018, 6, 30)
    for x in linhas.values():
        if x.unidade == "taxa" and x.valor is not None:
            assert 0.0 <= x.valor <= 1.0, x
    assert 0.0 < linhas["herfindahl_sellers"].valor <= 1.0
    assert linhas["assinantes_ativos"].valor > 0
    print(
        f"\nindicadores em {REF}: {duracao_ms:.0f} ms; "
        + "; ".join(f"{k}={v.valor} (n={v.n}, motivo={v.motivo})" for k, v in linhas.items())
    )
