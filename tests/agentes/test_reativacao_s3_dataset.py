"""S3 Agendador sobre o Database_Olist (tarefa 19.4; Req 18.12, 18.14, 19.13).

Roda o S1, o S2 e o Grupo_Controle reais e, sobre o tratamento, o S3 real, com a Data_Referencia
padrão da carga (Req 27.9), e mede o tempo. Marcado ``dataset``: lento e fora da suíte rápida.
Imprime com ``-s`` a contagem de janelas futuras, abertas e vencidas e a distribuição de ``k``, e
confere só invariantes (contrato, nenhum cliente de controle agendado, ``k`` coerente com a
janela). Não fixa a distribuição: ela é insumo do product-owner. As mensagens do mês vêm da porta
vazia (a tabela ``reativacao_mensagem`` é da 20.3). Sem rede, sem data atual. O sal do
Grupo_Controle é fixo de teste, nunca o do Cofre_Segredos.
"""

from __future__ import annotations

import json
import os
import statistics
import time
from pathlib import Path
from typing import Any

import duckdb
import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from olist.agentes.reativacao import grupo_controle as gc
from olist.agentes.reativacao import s1_elegibilidade as s1
from olist.agentes.reativacao import s2_segmentacao as s2
from olist.agentes.reativacao import s3_agendador as s3
from olist.dados.carga_csv import carregar
from olist.dados.repositorio import RepositorioDuckDB
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.heranca import resolver

pytestmark = pytest.mark.dataset

RAIZ = Path(__file__).resolve().parents[2]
COMUM = json.loads((RAIZ / "contratos/comum.json").read_text("utf-8"))
REGISTRO: Registry[Any] = Registry().with_resource(COMUM["$id"], Resource.from_contents(COMUM))
VALIDADOR = Draft202012Validator(
    json.loads((RAIZ / "contratos/subagentes/reativacao_s3_agendador.json").read_text("utf-8")),
    registry=REGISTRO,
)
SAL_TESTE = b"s" * 32


@pytest.fixture(scope="module")
def banco_real(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = os.environ.get("OLIST_DATA_DIR")
    origem = Path(pasta) if pasta else RAIZ / "Database_Olist"
    if not (origem / "olist_orders_dataset.csv").is_file():
        pytest.skip(f"Dataset_Olist não encontrado em {origem}")
    destino = tmp_path_factory.mktemp("medicao_reativacao_s3") / "olist.duckdb"
    carregar(origem, banco=destino)
    carregar_sinteticos(destino, ler_config(RAIZ / "config" / "sinteticos.yaml"), b"k" * 32)
    return destino


def test_s3_real_estados_das_janelas(banco_real: Path) -> None:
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
    p2 = s2.ParametrosSegmentacao.de_valores(valores)
    pgc = gc.ParametrosGrupoControle.de_valores(valores)
    p3 = s3.ParametrosAgendador.de_valores(valores)
    with RepositorioDuckDB("reativacao", banco_real) as fonte:
        liberados = [
            r
            for r in s1.avaliar(fonte, data_referencia=ref, parametros=p1, sinais=())
            if s2.segmentavel(r)
        ]
        segmentados = s2.segmentar(fonte, data_referencia=ref, parametros=p2, clientes=liberados)
    atribuicoes = gc.atribuir(
        (r.cliente_pseudo for r in segmentados), parametros=pgc, sal=SAL_TESTE
    )
    grupo = gc.ResultadoGrupoControle(
        data_referencia=ref,
        proporcao_controle=pgc.proporcao_controle,
        segredo_id=gc.segredo_id(SAL_TESTE),
        tratamento=tuple(a.cliente_pseudo for a in atribuicoes if a.grupo == "tratamento"),
        controle=tuple(a.cliente_pseudo for a in atribuicoes if a.grupo == "controle"),
    )
    s1_por = {r.cliente_pseudo: r for r in liberados}
    tratamento = set(grupo.tratamento)
    entradas = [
        s3.EntradaAgendador.de_etapas(s1_por[r.cliente_pseudo], r)
        for r in segmentados
        if r.cliente_pseudo in tratamento
    ]
    t0 = time.perf_counter()
    resultados = s3.agendar(
        entradas,
        data_referencia=ref,
        parametros=p3,
        contador=s3.ContadorMensagensVazio(),
        grupo=grupo,
    )
    duracao = time.perf_counter() - t0

    estados = s3.contagem_por_estado(resultados)
    motivos = s3.contagem_por_motivo(resultados)
    ks = [r.k for r in resultados if r.estado != "futura"]
    k2, k3 = sum(k == 2 for k in ks), sum(k >= 3 for k in ks)
    print(
        f"\nData_Referencia={ref} segmentados={len(segmentados)} "
        f"tratamento={len(grupo.tratamento)} controle={len(grupo.controle)} "
        f"agendados={len(resultados)} tempo={duracao:.2f}s"
    )
    for estado, n in estados.items():
        print(f"  {estado}: {n} ({n / len(resultados):.2%})")
    for motivo, n in motivos.items():
        print(f"  motivo {motivo}: {n}")
    print(
        f"  k (janela vigente): min={min(ks)} mediana={statistics.median(ks)} max={max(ks)} "
        f"k=1:{sum(k == 1 for k in ks)} k=2:{k2} k>=3:{k3}"
    )

    assert len(resultados) == len(grupo.tratamento)
    assert not {r.cliente_pseudo for r in resultados} & set(grupo.controle)
    assert sum(estados.values()) == len(resultados)
    for r, e in zip(resultados, sorted(entradas, key=lambda e: e.cliente_pseudo), strict=True):
        if r.estado != "futura":
            a, b = s3.janela(r.k, e.inicio_dias, e.fim_dias)
            assert a <= e.recencia_dias <= b
    for r in resultados[:2000]:
        erros = list(VALIDADOR.iter_errors(r.como_dict()))
        assert not erros, [x.message for x in erros]
