"""S4 Oferta sobre o Database_Olist (tarefa 19.5; Req 19.1, 19.2, 19.3, 19.5, 19.15).

Roda o S1, o S2, o Grupo_Controle e o S3 reais e, sobre os clientes que o S3 libera, o S4 real,
com a Data_Referencia padrão da carga (Req 27.9), e mede o tempo. Marcado ``dataset``: lento e fora
da suíte rápida. Imprime com ``-s`` a distribuição cross-sell, cupom e indisponível, o critério do
cross-sell e as categorias sugeridas mais frequentes, e confere só invariantes (contrato, nenhum
``ja_enviado_no_mes``, cross-sell com n no piso). Não fixa a distribuição: ela é insumo do
product-owner. O seller dono do Card é o seller de maior valor no pedido do cliente (só para a
medição; quem escolhe o seller é o pipeline da 20.x). Sem rede, sem data atual. O sal do
Grupo_Controle é fixo de teste.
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

from olist.agentes.reativacao import grupo_controle as gc
from olist.agentes.reativacao import s1_elegibilidade as s1
from olist.agentes.reativacao import s2_segmentacao as s2
from olist.agentes.reativacao import s3_agendador as s3
from olist.agentes.reativacao import s4_oferta as s4
from olist.dados.carga_csv import carregar
from olist.dados.repositorio import RepositorioDuckDB
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.heranca import resolver

pytestmark = pytest.mark.dataset

RAIZ = Path(__file__).resolve().parents[2]
VALIDADOR = Draft202012Validator(
    json.loads((RAIZ / "contratos/subagentes/reativacao_s4_oferta.json").read_text("utf-8"))
)
SAL_TESTE = b"s" * 32

#: Só para a medição: o seller de maior soma de price no pedido do cliente, desempate por id.
SQL_SELLER = """
SELECT cliente_pseudo, arg_min(seller_id, ordem) AS seller_id
FROM (
    SELECT p.cliente_pseudo, i.seller_id, (-sum(i.price), i.seller_id) AS ordem
    FROM v_reativacao_pedido AS p
    JOIN v_reativacao_item AS i ON i.order_id = p.order_id
    WHERE p.order_purchase_timestamp < CAST(? AS DATE) + INTERVAL 1 DAY
    GROUP BY p.cliente_pseudo, i.seller_id
)
GROUP BY cliente_pseudo
"""


@pytest.fixture(scope="module")
def banco_real(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = os.environ.get("OLIST_DATA_DIR")
    origem = Path(pasta) if pasta else RAIZ / "Database_Olist"
    if not (origem / "olist_orders_dataset.csv").is_file():
        pytest.skip(f"Dataset_Olist não encontrado em {origem}")
    destino = tmp_path_factory.mktemp("medicao_reativacao_s4") / "olist.duckdb"
    carregar(origem, banco=destino)
    carregar_sinteticos(destino, ler_config(RAIZ / "config" / "sinteticos.yaml"), b"k" * 32)
    return destino


def test_s4_real_distribuicao_das_ofertas(banco_real: Path) -> None:
    con = duckdb.connect(str(banco_real), read_only=True)
    try:
        linha = con.execute("SELECT data_referencia FROM qualidade_carga").fetchone()
        assert linha is not None
        ref = linha[0]
        seller_de = dict(con.execute(SQL_SELLER, [ref]).fetchall())
    finally:
        con.close()
    conjunto = carregar_conjunto(RAIZ / "config", RAIZ / "contratos")
    valores = resolver(conjunto, "reativacao").valores
    p1 = s1.ParametrosElegibilidade.de_valores(resolver(conjunto, "amigao").valores)
    p2 = s2.ParametrosSegmentacao.de_valores(valores)
    pgc = gc.ParametrosGrupoControle.de_valores(valores)
    p3 = s3.ParametrosAgendador.de_valores(valores)
    p4 = s4.ParametrosOferta.de_valores(valores)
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
        agendados = s3.agendar(
            [
                s3.EntradaAgendador.de_etapas(s1_por[r.cliente_pseudo], r)
                for r in segmentados
                if r.cliente_pseudo in tratamento
            ],
            data_referencia=ref,
            parametros=p3,
            contador=s3.ContadorMensagensVazio(),
            grupo=grupo,
        )
        entradas = [
            s4.EntradaOferta.de_etapas(
                s1_por[a.cliente_pseudo], a, seller_id=seller_de[a.cliente_pseudo]
            )
            for a in agendados
            if a.prepara_mensagem
        ]
        t0 = time.perf_counter()
        resultados = s4.ofertar(fonte, data_referencia=ref, parametros=p4, entradas=entradas)
        duracao = time.perf_counter() - t0
        t0 = time.perf_counter()
        um = s4.ofertar(fonte, data_referencia=ref, parametros=p4, entradas=entradas[:1])
        duracao_um = time.perf_counter() - t0
        n_pares = sum(len(v) for v in s4.coocorrencias(fonte, ref).values())
    contagem = s4.contagem_por_tipo(resultados)
    criterios = Counter(r.criterio for r in resultados if r.tipo == "cross_sell")
    sugeridas = Counter(r.categoria_sugerida for r in resultados if r.tipo == "cross_sell")
    categorias = Counter(e.categoria_principal for e in entradas)
    por_cliente = {r.cliente_pseudo: r for r in resultados}
    com_cross = {
        e.categoria_principal
        for e in entradas
        if por_cliente[e.cliente_pseudo].tipo == "cross_sell"
    }
    print(
        f"\nData_Referencia={ref} liberados_pelo_S3={len(entradas)} pares_coocorrencia={n_pares} "
        f"categorias_principais={len(categorias)} com_cross_sell={len(com_cross)} "
        f"tempo_lote={duracao:.2f}s tempo_um_cliente={duracao_um:.3f}s"
    )
    for chave, n in contagem.items():
        print(f"  {chave}: {n} ({n / len(resultados):.2%})")
    print(f"  criterio: {dict(criterios)}")
    print(f"  sugeridas (top 5): {sugeridas.most_common(5)}")
    assert len(resultados) == len(entradas)
    assert um == (por_cliente[entradas[0].cliente_pseudo],)
    assert sum(contagem[t] for t in s4.TIPOS) == len(resultados)
    for r in resultados:
        assert r.motivo != "ja_enviado_no_mes"
        if r.tipo == "cross_sell":
            assert r.coocorrencia_n >= p4.coocorrencia_minima
    for r in resultados[:2000]:
        erros = list(VALIDADOR.iter_errors(r.como_dict()))
        assert not erros, [x.message for x in erros]
