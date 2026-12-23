"""Medição das classes de sazonalidade do S2 sobre o Database_Olist (tarefa 18.18; Req 16.17).
Roda o S2 real (``s2_perfil_assinante.perfil``) para todo seller com pedido ``delivered`` até a
Data_Referencia 2018-10-17, com os limiares padrão 0,2 e 0,4 e a janela ancorada (D-M4, DA).
Marcado ``dataset``: lento e fora da suíte rápida. Imprime a distribuição com ``-s`` e confere só
invariantes (soma das classes, ``n_pedidos_janela <= n_pedidos``, contrato). Não fixa a
distribuição: ela é insumo da decisão do product-owner, e os limiares não são ajustados para
"bater". Sem rede e sem data atual.
"""

from __future__ import annotations

import os
import time
from collections import Counter
from datetime import date
from fractions import Fraction
from pathlib import Path

import duckdb
import pytest

from olist.agentes.mercado import s2_perfil_assinante as s2
from olist.dados.carga_csv import carregar
from olist.dados.repositorio import RepositorioDuckDB
from olist.dados.sinteticos import carregar_sinteticos, ler_config

pytestmark = pytest.mark.dataset

RAIZ = Path(__file__).resolve().parents[2]
REF = date(2018, 10, 17)
PARAMETROS = s2.ParametrosPerfil(Fraction(1, 5), Fraction(2, 5))
PISOS = (1, 5, 12, 24, 50, 100)


@pytest.fixture(scope="module")
def banco_real(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = os.environ.get("OLIST_DATA_DIR")
    origem = Path(pasta) if pasta else RAIZ / "Database_Olist"
    if not (origem / "olist_orders_dataset.csv").is_file():
        pytest.skip(f"Dataset_Olist não encontrado em {origem}")
    destino = tmp_path_factory.mktemp("medicao_s2") / "olist.duckdb"
    carregar(origem, banco=destino)
    carregar_sinteticos(destino, ler_config(RAIZ / "config" / "sinteticos.yaml"), b"k" * 32, REF)
    return destino


def test_distribuicao_das_classes_do_s2_real(banco_real: Path) -> None:
    """Req 16.17, 16.19: distribuição baixa, media, alta e perfil_insuficiente por assinante."""
    con = duckdb.connect(str(banco_real), read_only=True)
    try:
        sellers = [
            r[0]
            for r in con.execute(
                "SELECT DISTINCT seller_id FROM v_mercado_demanda WHERE order_status = 'delivered' "
                "AND order_purchase_timestamp < CAST(? AS DATE) + INTERVAL 1 DAY ORDER BY 1",
                [REF],
            ).fetchall()
        ]
    finally:
        con.close()
    classes: Counter[str] = Counter()
    amplitudes: list[float] = []
    por_piso: dict[int, Counter[str]] = {piso: Counter() for piso in PISOS}
    pares: list[tuple[int, float]] = []
    inicio = time.perf_counter()
    with RepositorioDuckDB("mercado", banco_real) as fonte:
        ancora = fonte.consultar(
            s2.CONSULTA_SAZONALIDADE,
            {"seller_id": sellers[0], "data_referencia": REF, "meses": s2.MESES_SAZONALIDADE},
        )[0]["mes_ancora"]
        for seller in sellers:
            r = s2.perfil(fonte, seller_id=seller, data_referencia=REF, parametros=PARAMETROS)
            assert r.n_pedidos_janela <= r.n_pedidos
            if r.dados_insuficientes:
                classes["perfil_insuficiente"] += 1
                continue
            assert r.sazonalidade is not None and r.amplitude_relativa is not None
            classes[r.sazonalidade] += 1
            amplitudes.append(r.amplitude_relativa)
            pares.append((r.n_pedidos_janela, r.amplitude_relativa))
            for piso, contagem in por_piso.items():
                if r.n_pedidos_janela >= piso:
                    contagem[r.sazonalidade] += 1
    tempo = time.perf_counter() - inicio
    amplitudes.sort()
    quantis = {q: amplitudes[int(q * (len(amplitudes) - 1))] for q in (0, 0.05, 0.25, 0.5, 0.75, 1)}
    menor = sorted(pares, key=lambda par: par[1])[:5]
    print(
        f"\nMEDICAO_S2 ref={REF} ancora={ancora} sellers={len(sellers)} tempo_s={tempo:.1f} "
        f"classes={dict(classes)} quantis_amplitude={quantis} "
        f"por_piso_de_pedidos_na_janela={ {p: dict(c) for p, c in por_piso.items()} } "
        f"menores_amplitudes_(n_janela, amplitude)={menor}"
    )
    assert sum(classes.values()) == len(sellers)
