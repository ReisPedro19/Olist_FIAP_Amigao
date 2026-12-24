"""S3 Concorrencia_Ranking sobre o Database_Olist (tarefa 18.3; Req 16.4 a 16.10).

Roda S2 e S3 reais para dois sellers reais com a Data_Referencia 2018-10-17 e mede o tempo. Marcado
``dataset``: lento e fora da suíte rápida. Imprime com ``-s`` e confere só invariantes (contrato,
piso, exclusão "já vende", ordem). Não fixa valores: eles dependem do dataset. Sem rede e sem data
atual.
"""

from __future__ import annotations

import json
import os
import time
from datetime import date
from fractions import Fraction
from pathlib import Path
from typing import Any

import duckdb
import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from olist.agentes.mercado import s2_perfil_assinante as s2
from olist.agentes.mercado import s3_concorrencia_ranking as s3
from olist.dados.carga_csv import carregar
from olist.dados.repositorio import RepositorioDuckDB
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.heranca import resolver

pytestmark = pytest.mark.dataset

RAIZ = Path(__file__).resolve().parents[2]
REF = date(2018, 10, 17)
COMUM = json.loads((RAIZ / "contratos/comum.json").read_text("utf-8"))
ESQUEMA = json.loads(
    (RAIZ / "contratos/subagentes/mercado_s3_concorrencia_ranking.json").read_text("utf-8")
)
REGISTRO: Registry[Any] = Registry().with_resource(COMUM["$id"], Resource.from_contents(COMUM))
VALIDADOR = Draft202012Validator(ESQUEMA, registry=REGISTRO)
PARAMETROS_S2 = s2.ParametrosPerfil(Fraction(1, 5), Fraction(2, 5))


@pytest.fixture(scope="module")
def banco_real(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = os.environ.get("OLIST_DATA_DIR")
    origem = Path(pasta) if pasta else RAIZ / "Database_Olist"
    if not (origem / "olist_orders_dataset.csv").is_file():
        pytest.skip(f"Dataset_Olist não encontrado em {origem}")
    destino = tmp_path_factory.mktemp("medicao_s3") / "olist.duckdb"
    carregar(origem, banco=destino)
    carregar_sinteticos(destino, ler_config(RAIZ / "config" / "sinteticos.yaml"), b"k" * 32, REF)
    return destino


def test_s3_real_com_dois_sellers(banco_real: Path) -> None:
    """Req 16.4 a 16.10, 16.19: ranking real para o seller com mais pedidos e para um seller de
    perfil insuficiente, com o tempo de cada chamada (S2 e S3)."""
    con = duckdb.connect(str(banco_real), read_only=True)
    try:
        cheio = con.execute(
            "SELECT seller_id FROM v_mercado_demanda WHERE order_status = 'delivered' "
            "AND order_purchase_timestamp < CAST(? AS DATE) + INTERVAL 1 DAY "
            "GROUP BY seller_id ORDER BY count(DISTINCT order_id) DESC, seller_id LIMIT 1",
            [REF],
        ).fetchone()
        sem_janela = con.execute(
            "SELECT seller_id FROM v_mercado_demanda WHERE order_status = 'delivered' "
            "GROUP BY seller_id HAVING max(order_purchase_timestamp) < TIMESTAMP '2017-09-01' "
            "ORDER BY seller_id LIMIT 1"
        ).fetchone()
    finally:
        con.close()
    assert cheio is not None and sem_janela is not None
    efetiva = resolver(carregar_conjunto(RAIZ / "config", RAIZ / "contratos"), "mercado")
    parametros = s3.ParametrosRanking.de_valores(efetiva.valores)
    with RepositorioDuckDB("mercado", banco_real) as fonte:
        for seller, insuficiente in ((cheio[0], False), (sem_janela[0], True)):
            t0 = time.perf_counter()
            perfil = s2.perfil(
                fonte, seller_id=seller, data_referencia=REF, parametros=PARAMETROS_S2
            )
            t1 = time.perf_counter()
            r = s3.ranking(fonte, perfil=perfil, data_referencia=REF, parametros=parametros)
            t2 = time.perf_counter()
            saida = r.como_dict()
            erros = sorted(VALIDADOR.iter_errors(saida), key=str)
            assert not erros, [e.message for e in erros]
            assert r.perfil_insuficiente is insuficiente
            vendidos = {(c, u) for c, u, _ in perfil.mix}
            assert all(
                (o.pontuado.candidato.categoria, o.pontuado.candidato.uf) not in vendidos
                for o in r.ranking_completo
            )
            assert all(
                o.pontuado.candidato.n_amostra >= parametros.amostra_minima
                for o in r.ranking_completo
            )
            assert r.atingiram_piso >= len(r.ranking_completo)
            ordem = [
                (-o.pontuado.score_publicado, -o.pontuado.candidato.n_amostra)
                for o in r.ranking_completo
            ]
            assert ordem == sorted(ordem)
            # tarefa 18.4: corte, exposição e baixa_concentracao sobre o ranking real
            final = list(r.oportunidades)
            assert len(final) <= s3.TAMANHO_RANKING
            assert set(final) <= set(r.ranking_completo)
            posicoes = [r.ranking_completo.index(o) for o in final]
            assert posicoes == sorted(posicoes)
            por_categoria: dict[str, int] = {}
            for o in final:
                c = o.pontuado.candidato.categoria
                por_categoria[c] = por_categoria.get(c, 0) + 1
            assert all(v <= parametros.corte_por_categoria for v in por_categoria.values())
            assert all(
                o.baixa_concentracao == (o.pontuado.candidato.concentracao < Fraction(27, 40))
                for o in r.ranking_completo
            )
            baixas_elegiveis = [o for o in r.ranking_completo if o.baixa_concentracao]
            if baixas_elegiveis and len(por_categoria) > 0:
                assert any(o.baixa_concentracao for o in final) or not r.exposicao_atendida
            print(
                f"\nMEDICAO_S3 ref={REF} seller={seller} perfil_insuficiente={insuficiente} "
                f"mix={len(perfil.mix)} avaliados={r.candidatos_avaliados} "
                f"piso={r.atingiram_piso} universo={len(r.ranking_completo)} "
                f"descartados={r.descartados_incompletos} baixas={len(baixas_elegiveis)} "
                f"final={len(final)} vies_trocas={r.substituicoes_vies} "
                f"exposicao_ok={r.exposicao_atendida} motivo_vazio={r.motivo_vazio} "
                f"s2_ms={(t1 - t0) * 1000:.0f} s3_ms={(t2 - t1) * 1000:.0f} "
                f"top={[(o['categoria'], o['uf'], o['score']) for o in saida['oportunidades']]}"
            )
