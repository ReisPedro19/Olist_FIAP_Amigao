"""S2 Segmentacao sobre o Database_Olist (tarefa 19.2; Req 18.9, 18.10, 18.11).

Roda o S1 real e, sobre os clientes que ele libera (elegíveis e bloqueados por reclamação), o S2
real, com a Data_Referencia padrão da carga (Req 27.9), e mede o tempo. Marcado ``dataset``: lento
e fora da suíte rápida. Imprime com ``-s`` a distribuição dos clusters RFM e a Janela_Tipica das
categorias com mais clientes, e confere só invariantes (contrato, toda categoria liberada pelo S1
tem janela no S2, ``n_recompra <= n_coorte``). Não fixa a distribuição: ela é insumo do
product-owner. Sem rede, sem data atual.
"""

from __future__ import annotations

import json
import os
import time
from collections import Counter
from pathlib import Path

import duckdb
import pytest
from jsonschema import Draft202012Validator

from olist.agentes.reativacao import s1_elegibilidade as s1
from olist.agentes.reativacao import s2_segmentacao as s2
from olist.dados.carga_csv import carregar
from olist.dados.repositorio import RepositorioDuckDB
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.heranca import resolver

pytestmark = pytest.mark.dataset

RAIZ = Path(__file__).resolve().parents[2]
VALIDADOR = Draft202012Validator(
    json.loads((RAIZ / "contratos/subagentes/reativacao_s2_segmentacao.json").read_text("utf-8"))
)


@pytest.fixture(scope="module")
def banco_real(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = os.environ.get("OLIST_DATA_DIR")
    origem = Path(pasta) if pasta else RAIZ / "Database_Olist"
    if not (origem / "olist_orders_dataset.csv").is_file():
        pytest.skip(f"Dataset_Olist não encontrado em {origem}")
    destino = tmp_path_factory.mktemp("medicao_reativacao_s2") / "olist.duckdb"
    carregar(origem, banco=destino)
    carregar_sinteticos(destino, ler_config(RAIZ / "config" / "sinteticos.yaml"), b"k" * 32)
    return destino


def test_s2_real_distribuicao_e_janelas(banco_real: Path) -> None:
    con = duckdb.connect(str(banco_real), read_only=True)
    try:
        linha = con.execute("SELECT data_referencia FROM qualidade_carga").fetchone()
    finally:
        con.close()
    assert linha is not None
    ref = linha[0]
    conjunto = carregar_conjunto(RAIZ / "config", RAIZ / "contratos")
    p1 = s1.ParametrosElegibilidade.de_valores(resolver(conjunto, "amigao").valores)
    p2 = s2.ParametrosSegmentacao.de_valores(resolver(conjunto, "reativacao").valores)
    with RepositorioDuckDB("reativacao", banco_real) as fonte:
        liberados = [
            r
            for r in s1.avaliar(fonte, data_referencia=ref, parametros=p1, sinais=())
            if s2.segmentavel(r)
        ]
        t0 = time.perf_counter()
        resultados = s2.segmentar(fonte, data_referencia=ref, parametros=p2, clientes=liberados)
        duracao_lote = time.perf_counter() - t0
        t0 = time.perf_counter()
        unico = s2.segmentar(fonte, data_referencia=ref, parametros=p2, clientes=liberados[:1])
        duracao_unico = time.perf_counter() - t0
        categorias = s2.estatisticas_por_categoria(fonte, ref)
        um = fonte.consultar(
            s2.CONSULTA_CLIENTE,
            {"data_referencia": ref, "cliente_pseudo": liberados[0].cliente_pseudo},
        )
    assert unico == tuple(r for r in resultados if r.cliente_pseudo == liberados[0].cliente_pseudo)
    contagem = s2.contagem_por_cluster(resultados)
    por_categoria = Counter(r.categoria_principal for r in resultados)
    insuficientes = sum(r.cohort_insuficiente for r in resultados)
    com_janela = sum(e.n_janela > 0 for e in categorias.values())
    print(
        f"\nData_Referencia={ref} segmentados={len(resultados)} "
        f"lote={duracao_lote:.2f}s um_cliente={duracao_unico:.2f}s "
        f"categorias={len(categorias)} com_janela={com_janela}"
    )
    print(f"  mediana_valor={um[0]['mediana_valor']}")
    for cluster, n in contagem.items():
        print(f"  {cluster}: {n} ({n / len(resultados):.2%})")
    print(f"  cohort_insuficiente: {insuficientes} ({insuficientes / len(resultados):.2%})")
    for cat, n in por_categoria.most_common(8):
        e = categorias[cat]
        print(
            f"  {cat}: clientes={n} janela=[{e.inicio_dias}, {e.fim_dias}] n_janela={e.n_janela} "
            f"coorte={e.n_coorte} recompra={e.n_recompra}"
        )
    assert len(resultados) == len(liberados)
    assert sum(contagem.values()) == len(resultados)
    assert all(r.frequencia == 1 for r in resultados)
    for e in categorias.values():
        assert e.n_recompra <= e.n_coorte
    for r in resultados[:2000]:
        erros = list(VALIDADOR.iter_errors(r.como_dict()))
        assert not erros, [e.message for e in erros]
