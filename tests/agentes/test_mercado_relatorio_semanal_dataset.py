"""Relatório semanal do Mercado sobre o Database_Olist (tarefa 18.6; Req 17.5, 16.19).

Roda o pipeline real (portão, S1 a S4 em Modo_Simulado) para dois sellers reais e mede o tempo.
Marcado ``dataset``: lento e fora da suíte rápida. Confere só invariantes, sem fixar valores.
A Data_Referencia da carga é 2018-10-17, uma quarta-feira: o relatório é gerado em 2018-10-18, a
quinta-feira seguinte, e a quarta confirma que nada é gerado fora da quinta. Sem rede e sem data
atual.
"""

from __future__ import annotations

import json
import os
import time
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pytest

from olist.agentes.mercado.pipeline import AGENTE_ID
from olist.agentes.mercado.relatorio_semanal import TEXTO_PERFIL_INCOMPLETO
from olist.composicao.mercado import montar_pipeline_mercado, montar_servico_relatorio_semanal
from olist.dados.carga_csv import carregar
from olist.dados.estado import ArmazemRelatorioSemanal, preparar_estado
from olist.dados.repositorio import RepositorioDuckDB
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria

pytestmark = pytest.mark.dataset

RAIZ = Path(__file__).resolve().parents[2]
REF = date(2018, 10, 17)
QUINTA = date(2018, 10, 18)
TS = datetime(2018, 10, 18, 12, 0, tzinfo=UTC)


@pytest.fixture(scope="module")
def banco_real(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = os.environ.get("OLIST_DATA_DIR")
    origem = Path(pasta) if pasta else RAIZ / "Database_Olist"
    if not (origem / "olist_orders_dataset.csv").is_file():
        pytest.skip(f"Dataset_Olist não encontrado em {origem}")
    destino = tmp_path_factory.mktemp("relatorio_semanal") / "olist.duckdb"
    carregar(origem, banco=destino)
    carregar_sinteticos(destino, ler_config(RAIZ / "config" / "sinteticos.yaml"), b"k" * 32, REF)
    return destino


def test_relatorio_real_para_dois_sellers_com_tempo(
    banco_real: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Um seller com histórico e um com perfil incompleto, ambos assinantes vigentes."""
    con = duckdb.connect(str(banco_real))
    try:
        cheio = con.execute(
            "SELECT seller_id FROM v_mercado_demanda WHERE order_status = 'delivered' "
            "GROUP BY seller_id ORDER BY count(DISTINCT order_id) DESC, seller_id LIMIT 1"
        ).fetchone()
        sem_janela = con.execute(
            "SELECT seller_id FROM v_mercado_demanda WHERE order_status = 'delivered' "
            "GROUP BY seller_id HAVING max(order_purchase_timestamp) < TIMESTAMP '2017-09-01' "
            "ORDER BY seller_id LIMIT 1"
        ).fetchone()
        assert cheio is not None and sem_janela is not None
        con.execute("DELETE FROM sinteticos_assinatura")
        for seller in (cheio[0], sem_janela[0]):
            con.execute(
                "INSERT INTO sinteticos_assinatura "
                "VALUES (?, 'plus', '2017-01-01', NULL, 'sintetico')",
                [seller],
            )
    finally:
        con.close()

    viva = ConfiguracaoViva(ServicoVersoes(RepositorioVersoesEmMemoria(), lambda: TS))
    viva.iniciar(carregar_conjunto(RAIZ / "config", RAIZ / "contratos"), "carga-inicial")
    estado = duckdb.connect(":memory:")
    preparar_estado(estado, None, "demo")
    carga = duckdb.connect(str(banco_real), read_only=True)
    log = LogEstruturado(RepositorioLogEmMemoria(), lambda: TS)
    pipeline = montar_pipeline_mercado(
        configuracao=viva,
        fabrica_fonte=lambda: RepositorioDuckDB(AGENTE_ID, carga.cursor()),
        carga_id=lambda: "carga-real",
    )
    servico = montar_servico_relatorio_semanal(
        pipeline=pipeline, log=log, con=estado, relogio=lambda: TS
    )
    versao = viva.vigente().versao

    t0 = time.perf_counter()
    quarta = servico.gerar(REF, versao, correlacao="c-quarta")
    t1 = time.perf_counter()
    quinta = servico.gerar(QUINTA, versao, correlacao="c-quinta")
    t2 = time.perf_counter()
    repetida = servico.gerar(QUINTA, versao, correlacao="c-quinta-2")
    t3 = time.perf_counter()
    with capsys.disabled():
        print(
            f"\nrelatorio_semanal dataset: quarta (ignorada) {t1 - t0:.3f}s, "
            f"quinta (2 sellers) {t2 - t1:.2f}s, repetida {t3 - t2:.2f}s"
        )

    assert not quarta.gerado and quarta.sellers_gravados == ()
    assert quinta.gerado and sorted(quinta.sellers_gravados) == sorted([cheio[0], sem_janela[0]])
    assert repetida == quinta
    armazem = ArmazemRelatorioSemanal(estado)
    total = estado.execute("SELECT count(*) FROM estado.relatorio_semanal").fetchone()
    assert total == (2,)
    completo = armazem.obter(cheio[0], QUINTA, versao)
    incompleto = armazem.obter(sem_janela[0], QUINTA, versao)
    assert completo is not None and incompleto is not None
    assert completo.perfil_insuficiente is False and incompleto.perfil_insuficiente is True
    conteudo = json.loads(incompleto.conteudo)
    assert conteudo["perfil_insuficiente"] is True
    assert "oportunidades" not in conteudo
    assert len(json.loads(incompleto.ranking)["oportunidades"]) <= 5
    # 18.13 (Req 17.12): resumo em até 3 frases, com o aviso de perfil incompleto por último.
    assert 1 <= len(conteudo["resumo"]) <= 3
    assert conteudo["resumo"][-1] == TEXTO_PERFIL_INCOMPLETO
    cheio_conteudo = json.loads(completo.conteudo)
    assert 1 <= len(cheio_conteudo["resumo"]) <= 3
    assert cheio_conteudo["origem"]["data_referencia"] == QUINTA.isoformat()
    with capsys.disabled():
        print("conteudo (seller com histórico):")
        print(json.dumps(cheio_conteudo, ensure_ascii=False, indent=2))
    carga.close()
    estado.close()
