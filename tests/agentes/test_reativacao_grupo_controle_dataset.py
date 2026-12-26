"""Grupo_Controle sobre o Database_Olist (tarefa 19.3; Req 22.6, 22.9, 22.10, 22.11).

Roda o S1 e o S2 reais com a Data_Referencia padrão da carga e atribui os segmentados a
tratamento ou controle, gravando no Estado migrado (migração 007) num arquivo temporário. Mede o
tempo, imprime a proporção observada com ``-s`` e confere: proporção a até 2 p.p. da configurada
(Property 49), segunda execução idêntica e sem linha nova, e uma entrada ``grupo_controle`` no
Log_Estruturado por cliente de controle. Marcado ``dataset``. Sal fixo de teste, sem rede.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import duckdb
import pytest

from olist.agentes.reativacao import grupo_controle as gc
from olist.agentes.reativacao import s1_elegibilidade as s1
from olist.agentes.reativacao import s2_segmentacao as s2
from olist.dados.carga_csv import carregar
from olist.dados.estado import ArmazemGrupoReativacao, anexar_estado, migrar
from olist.dados.repositorio import RepositorioDuckDB
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from olist.llm.cofre import CofreAmbiente
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.heranca import resolver
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria

pytestmark = pytest.mark.dataset

RAIZ = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def banco_real(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = os.environ.get("OLIST_DATA_DIR")
    origem = Path(pasta) if pasta else RAIZ / "Database_Olist"
    if not (origem / "olist_orders_dataset.csv").is_file():
        pytest.skip(f"Dataset_Olist não encontrado em {origem}")
    destino = tmp_path_factory.mktemp("medicao_reativacao_gc") / "olist.duckdb"
    carregar(origem, banco=destino)
    carregar_sinteticos(destino, ler_config(RAIZ / "config" / "sinteticos.yaml"), b"k" * 32)
    return destino


def test_grupo_controle_real(banco_real: Path, tmp_path: Path) -> None:
    con = duckdb.connect(str(banco_real), read_only=True)
    try:
        linha = con.execute("SELECT data_referencia FROM qualidade_carga").fetchone()
    finally:
        con.close()
    assert linha is not None
    ref = linha[0]
    conjunto = carregar_conjunto(RAIZ / "config", RAIZ / "contratos")
    valores = resolver(conjunto, "reativacao").valores
    p1 = s1.ParametrosElegibilidade.de_valores(resolver(conjunto, "amigao").valores)
    with RepositorioDuckDB("reativacao", banco_real) as fonte:
        liberados = [
            r
            for r in s1.avaliar(fonte, data_referencia=ref, parametros=p1, sinais=())
            if s2.segmentavel(r)
        ]
        segmentados = s2.segmentar(
            fonte,
            data_referencia=ref,
            parametros=s2.ParametrosSegmentacao.de_valores(valores),
            clientes=liberados,
        )
    parametros = gc.ParametrosGrupoControle.de_valores(valores)
    estado = duckdb.connect(":memory:")
    try:
        anexar_estado(estado, tmp_path / "olist_estado.duckdb", criar=True)
        migrar(estado)
        repo = RepositorioLogEmMemoria()
        servico = gc.GrupoControleReativacao(
            armazem=ArmazemGrupoReativacao(estado),
            log=LogEstruturado(repo),
            cofre=CofreAmbiente({"REATIVACAO_SALT": "sal-de-teste-" + "x" * 32}),
            chave_id=lambda: "a1b2c3d4e5f6",
        )
        pseudos = [r.cliente_pseudo for r in segmentados]
        t0 = time.perf_counter()
        a = servico(pseudos, data_referencia=ref, parametros=parametros, correlacao="c1")
        primeira = time.perf_counter() - t0
        t0 = time.perf_counter()
        b = servico(pseudos[::-1], data_referencia=ref, parametros=parametros, correlacao="c2")
        segunda = time.perf_counter() - t0
        linhas = estado.execute("SELECT count(*) FROM estado.grupo_reativacao").fetchone()
    finally:
        estado.close()
    fracao = len(a.controle) / len(pseudos)
    print(
        f"\nData_Referencia={ref} segmentados={len(pseudos)} tratamento={len(a.tratamento)} "
        f"controle={len(a.controle)} fracao={fracao:.4%} "
        f"configurada={parametros.proporcao_controle} "
        f"primeira={primeira:.2f}s segunda={segunda:.2f}s"
    )
    assert abs(fracao - float(parametros.proporcao_controle)) <= 0.02
    assert (a.tratamento, a.controle) == (b.tratamento, b.controle)
    assert linhas == (len(pseudos),)
    assert len(repo.consultar()) == 2 * len(a.controle)
    assert {e.evento for e in repo.consultar()} == {"grupo_controle"}
