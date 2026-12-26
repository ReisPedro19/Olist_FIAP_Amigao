"""S1 Elegibilidade sobre o Database_Olist (tarefa 19.1; Req 18.1 a 18.8, 21.3).

Roda o S1 real para todos os Clientes Únicos com a Data_Referencia padrão da carga (data máxima
de compra, Req 27.9) e mede o tempo. Marcado ``dataset``: lento e fora da suíte rápida. Imprime a
contagem por motivo com ``-s`` e confere só invariantes (contrato, um motivo por cliente, opt-out
sem elegível). Sem rede, sem data atual.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import duckdb
import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from olist.agentes.reativacao import s1_elegibilidade as s1
from olist.dados.carga_csv import carregar
from olist.dados.repositorio import RepositorioDuckDB
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.heranca import resolver

pytestmark = pytest.mark.dataset

RAIZ = Path(__file__).resolve().parents[2]
COMUM = json.loads((RAIZ / "contratos/comum.json").read_text("utf-8"))
ESQUEMA = json.loads(
    (RAIZ / "contratos/subagentes/reativacao_s1_elegibilidade.json").read_text("utf-8")
)
REGISTRO: Registry[Any] = Registry().with_resource(COMUM["$id"], Resource.from_contents(COMUM))
VALIDADOR = Draft202012Validator(ESQUEMA, registry=REGISTRO)


@pytest.fixture(scope="module")
def banco_real(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = os.environ.get("OLIST_DATA_DIR")
    origem = Path(pasta) if pasta else RAIZ / "Database_Olist"
    if not (origem / "olist_orders_dataset.csv").is_file():
        pytest.skip(f"Dataset_Olist não encontrado em {origem}")
    destino = tmp_path_factory.mktemp("medicao_reativacao_s1") / "olist.duckdb"
    carregar(origem, banco=destino)
    carregar_sinteticos(destino, ler_config(RAIZ / "config" / "sinteticos.yaml"), b"k" * 32)
    return destino


def test_s1_real_contagem_por_motivo(banco_real: Path) -> None:
    con = duckdb.connect(str(banco_real), read_only=True)
    try:
        linha = con.execute("SELECT data_referencia FROM qualidade_carga").fetchone()
        unicos = con.execute(
            "SELECT count(DISTINCT c.customer_unique_id) FROM orders AS o "
            "JOIN customers AS c USING (customer_id)"
        ).fetchone()
    finally:
        con.close()
    assert linha is not None and unicos is not None
    ref = linha[0]
    efetiva = resolver(carregar_conjunto(RAIZ / "config", RAIZ / "contratos"), "amigao")
    parametros = s1.ParametrosElegibilidade.de_valores(efetiva.valores)
    with RepositorioDuckDB("reativacao", banco_real) as fonte:
        t0 = time.perf_counter()
        resultados = s1.avaliar(fonte, data_referencia=ref, parametros=parametros, sinais=())
        duracao = time.perf_counter() - t0
    contagem = s1.contagem_por_motivo(resultados)
    print(f"\nData_Referencia={ref} clientes={len(resultados)} tempo={duracao:.2f}s")
    for motivo, n in contagem.items():
        print(f"  {motivo}: {n}")
    assert len(resultados) == unicos[0]
    assert sum(contagem.values()) == len(resultados)
    assert len({r.cliente_pseudo for r in resultados}) == len(resultados)
    for r in resultados[:2000]:
        erros = list(VALIDADOR.iter_errors(r.como_dict()))
        assert not erros, [e.message for e in erros]
