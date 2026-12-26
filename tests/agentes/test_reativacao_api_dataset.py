"""API da Reativação sobre o Database_Olist (tarefa 20.4; Req 43.9, 43.11, 48.5).

Monta a Carga_CSV e os Dados_Sinteticos de ``config/sinteticos.yaml`` num banco temporário, abre
a conexão da aplicação (Estado em memória, demo) e liga o pipeline e o serviço da Reativação pela
raiz de composição. Escolhe o seller assinante do Olist Plus com a maior carteira na
Data_Referencia padrão e mede o pipeline (S1, S2, Grupo_Controle e S3), a fila guardada, o resumo e
o preparo de uma mensagem (S4, S5 e S6, Modo_Simulado). Imprime com ``-s`` os números e confere só
invariantes: ordem D-A3, controle fora da fila, resumo fechando com a carteira e Card válido.
Marcado ``dataset``: lento e fora da suíte rápida. Sem rede; o sal é de teste.
"""

from __future__ import annotations

import os
import time
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pytest

from olist.composicao import montar_configuracao_viva, montar_sinteticos
from olist.composicao.acoes import montar_config_validador_mensagem
from olist.composicao.reativacao import montar_pipeline_reativacao, montar_servico_reativacao
from olist.dados.carga_csv import carregar
from olist.dados.estado import conectar, criar_politica_contato
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from olist.llm.cofre import CofreAmbiente
from olist.nucleo.acoes import RepositorioCardsEmMemoria
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.api.contratos import erros_de_esquema

pytestmark = pytest.mark.dataset

RAIZ = Path(__file__).resolve().parents[2]
SAL = "s" * 40

SQL_SELLER = """
WITH gasto AS (
    SELECT p.cliente_pseudo, i.seller_id, sum(i.price) AS total
    FROM v_reativacao_pedido AS p JOIN v_reativacao_item AS i ON i.order_id = p.order_id
    WHERE p.order_purchase_timestamp < CAST(? AS DATE) + INTERVAL 1 DAY AND i.price IS NOT NULL
    GROUP BY 1, 2
), dono AS (
    SELECT cliente_pseudo, arg_min(seller_id, (-total, seller_id)) AS seller_id
    FROM gasto GROUP BY 1
)
SELECT d.seller_id, count(*) AS n FROM dono AS d
JOIN v_mercado_assinatura AS a ON a.seller_id = d.seller_id
WHERE a.ativo_desde <= CAST(? AS DATE) AND (a.ativo_ate IS NULL OR a.ativo_ate >= CAST(? AS DATE))
GROUP BY 1 ORDER BY n DESC, d.seller_id LIMIT 1
"""


@pytest.fixture(scope="module")
def banco_real(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = os.environ.get("OLIST_DATA_DIR")
    origem = Path(pasta) if pasta else RAIZ / "Database_Olist"
    if not (origem / "olist_orders_dataset.csv").is_file():
        pytest.skip(f"Dataset_Olist não encontrado em {origem}")
    destino = tmp_path_factory.mktemp("medicao_reativacao_api") / "olist.duckdb"
    carregar(origem, banco=destino)
    carregar_sinteticos(destino, ler_config(RAIZ / "config" / "sinteticos.yaml"), b"k" * 32)
    return destino


def test_api_da_reativacao_sobre_o_dataset(banco_real: Path) -> None:
    leitura = duckdb.connect(str(banco_real), read_only=True)
    try:
        linha = leitura.execute("SELECT data_referencia FROM qualidade_carga").fetchone()
        assert linha is not None
        ref = linha[0]
        escolhido = leitura.execute(SQL_SELLER, [ref, ref, ref]).fetchone()
    finally:
        leitura.close()
    assert escolhido is not None
    seller, carteira = str(escolhido[0]), int(escolhido[1])
    con = conectar(banco_real, None, "demo")
    criar_politica_contato(con, "demo")
    viva = montar_configuracao_viva(con, lambda: datetime(2018, 10, 17, tzinfo=UTC))
    repositorio_log = RepositorioLogEmMemoria()
    log = LogEstruturado(repositorio_log)
    dados = montar_sinteticos()
    pipeline = montar_pipeline_reativacao(
        configuracao=viva,
        log=log,
        sinteticos=dados,
        config_validador=montar_config_validador_mensagem(dados.termos),
        ambiente="demo",
        con=con,
        cofre=CofreAmbiente({"REATIVACAO_SALT": SAL, "PSEUDONIMO_CHAVE": "p" * 40}),
    )
    servico = montar_servico_reativacao(
        configuracao=viva,
        log=log,
        repositorio_cards=RepositorioCardsEmMemoria(),
        pipeline=pipeline,
        con=con,
    )
    t0 = time.perf_counter()
    analise = pipeline.analisar(seller, ref, viva.vigente().versao, correlacao="c-medicao")
    t_pipeline = time.perf_counter() - t0
    t0 = time.perf_counter()
    fila = servico.fila(seller, status="elegivel", limite=100, cursor=None, correlacao="c-1")
    t_fila = time.perf_counter() - t0
    t0 = time.perf_counter()
    servico.fila(seller, status="elegivel", limite=100, cursor=None, correlacao="c-2")
    t_guardada = time.perf_counter() - t0
    t0 = time.perf_counter()
    resumo = servico.resumo(seller, correlacao="c-3")
    t_resumo = time.perf_counter() - t0
    tempos_msg = []
    estados = []
    for item in fila["itens"][:20]:
        if item["motivo_agendamento"] is not None:
            continue
        t0 = time.perf_counter()
        card = servico.mensagem(seller, item["cliente_pseudo"], correlacao="c-4")
        tempos_msg.append(time.perf_counter() - t0)
        assert erros_de_esquema("esquema_card/card.json", card) == []
        estados.append(card["estado"])
    con.close()

    chaves = [
        (i["abertura_janela"], -i["score_propensao"], i["cliente_pseudo"]) for i in fila["itens"]
    ]
    assert chaves == sorted(chaves)
    assert resumo["elegiveis"] + resumo["excluidos"] + resumo["controle"] == carteira
    assert analise.controle == resumo["controle"] and len(analise.elegiveis) == fila["total"]
    controle = {
        e.detalhes["cliente_pseudo"]
        for e in repositorio_log.consultar()
        if e.evento == "grupo_controle"
    }
    assert controle.isdisjoint(i.cliente_pseudo for i in analise.elegiveis)
    assert tempos_msg
    base_controle = max(1, resumo["elegiveis"] + resumo["controle"])
    tempos = f"pipeline={t_pipeline:.3f}s fila(1a)={t_fila:.3f}s fila(guardada)={t_guardada:.4f}s"
    print(
        f"\nseller={seller} carteira={carteira} data_referencia={ref}"
        f"\nelegiveis={resumo['elegiveis']} excluidos={resumo['excluidos']}"
        f" controle={resumo['controle']} ({resumo['controle'] / base_controle:.2%})"
        f"\npor_motivo_exclusao={resumo['por_motivo_exclusao']}"
        f"\npor_agendamento={resumo['por_agendamento']}"
        f"\ntempos: {tempos}"
        f" resumo={t_resumo:.4f}s mensagem: n={len(tempos_msg)} max={max(tempos_msg):.3f}s"
        f" media={sum(tempos_msg) / len(tempos_msg):.3f}s estados={sorted(set(estados))}"
    )
