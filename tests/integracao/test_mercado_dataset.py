"""API do Mercado sobre o Database_Olist (tarefa 18.8; Req 42.8, 42.11, 42.12, 17.5, 16.19).
Roda a rota real (portão, S1 a S4 em Modo_Simulado, Montador de Card, Estado em memória) para dois
sellers reais, um não assinante e o relatório semanal, e mede o tempo de cada resposta. Marcado
``dataset``: lento e fora da suíte rápida. Confere só invariantes, sem fixar valores. A
Data_Referencia da carga é 2018-10-17 e o relatório sai na quinta-feira seguinte (2018-10-18). Sem
rede e sem data atual.
"""

from __future__ import annotations

import os
import time
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb
import pytest

from olist.agentes.mercado.pipeline import AGENTE_ID
from olist.api.app import CONTRATO_OPENAPI, carregar_contrato, criar_app
from olist.api.montador_card import violacoes_do_card
from olist.composicao.mercado import (
    montar_agente_mercado,
    montar_orquestrador_mercado,
    montar_pipeline_mercado,
    montar_servico_mercado,
    montar_servico_relatorio_semanal,
)
from olist.dados.carga_csv import carregar
from olist.dados.estado import preparar_estado
from olist.dados.repositorio import RepositorioDuckDB
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from olist.nucleo.acoes import RepositorioCardsEmMemoria
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.api.cliente_asgi import ClienteAsgi
from tests.api.contratos import erros_de_schema_openapi

pytestmark = pytest.mark.dataset

RAIZ = Path(__file__).resolve().parents[2]
REF = date(2018, 10, 17)
QUINTA = date(2018, 10, 18)
TS = datetime(2018, 10, 18, 12, 0, tzinfo=UTC)
CONTRATO = carregar_contrato(CONTRATO_OPENAPI)
#: Teto folgado de cada resposta no Modo_Simulado. O p95 de 3 s é do Amigão (Req 9.1): o Mercado
#: não tem orçamento próprio na spec, então o teste só impede uma regressão grosseira.
TETO_S = 30.0


@pytest.fixture(scope="module")
def banco_real(tmp_path_factory: pytest.TempPathFactory) -> Path:
    pasta = os.environ.get("OLIST_DATA_DIR")
    origem = Path(pasta) if pasta else RAIZ / "Database_Olist"
    if not (origem / "olist_orders_dataset.csv").is_file():
        pytest.skip(f"Dataset_Olist não encontrado em {origem}")
    destino = tmp_path_factory.mktemp("mercado_api") / "olist.duckdb"
    carregar(origem, banco=destino)
    carregar_sinteticos(destino, ler_config(RAIZ / "config" / "sinteticos.yaml"), b"k" * 32, REF)
    return destino


def _validar(nome: str, corpo: Any) -> None:
    esquema = CONTRATO["components"]["schemas"][nome]
    assert erros_de_schema_openapi(CONTRATO, esquema, corpo) == []


def test_api_do_mercado_com_dois_sellers_reais_e_tempo(
    banco_real: Path, capsys: pytest.CaptureFixture[str]
) -> None:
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
        outro = con.execute(
            "SELECT seller_id FROM v_mercado_seller WHERE seller_id NOT IN (?, ?) "
            "ORDER BY seller_id LIMIT 1",
            [cheio[0], sem_janela[0]] if cheio and sem_janela else ["", ""],
        ).fetchone()
        assert cheio is not None and sem_janela is not None and outro is not None
        con.execute("DELETE FROM sinteticos_assinatura")
        for seller in (cheio[0], sem_janela[0]):
            con.execute(
                "INSERT INTO sinteticos_assinatura "
                "VALUES (?, 'plus', '2017-01-01', NULL, 'sintetico')",
                [seller],
            )
    finally:
        con.close()
    sellers = (str(cheio[0]), str(sem_janela[0]), str(outro[0]))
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
    agente = montar_agente_mercado(
        relatorio=montar_servico_relatorio_semanal(
            pipeline=pipeline, log=log, con=estado, relogio=lambda: TS
        ),
        log=log,
    )
    servico = montar_servico_mercado(
        configuracao=viva,
        log=log,
        repositorio_cards=RepositorioCardsEmMemoria(),
        pipeline=pipeline,
        con=estado,
        orquestrador=montar_orquestrador_mercado(
            configuracao=viva, log=log, agente=agente, relogio=lambda: TS
        ),
        data_referencia=lambda: REF,
    )
    app = criar_app(
        ambiente="demo",
        auth_modo="simulado",
        log=log,
        sellers_demo=list(sellers),
        servico_mercado=servico,
        configuracao=viva,
    )
    cliente = ClienteAsgi(app)
    tempos: dict[str, float] = {}
    corpos: dict[str, dict[str, Any]] = {}
    for seller in sellers:
        inicio = time.perf_counter()
        resposta = cliente.get(
            "/v1/mercado/oportunidades", cabecalhos={"X-Demo-Usuario": f"seller:{seller}"}
        )
        tempos[seller] = time.perf_counter() - inicio
        assert resposta.status == 200, resposta.corpo
        corpos[seller] = resposta.json()
        _validar("Oportunidades", corpos[seller])
    inicio = time.perf_counter()
    gerado = servico.gerar_relatorio_semanal(QUINTA, correlacao="c-dataset")
    t_relatorio = time.perf_counter() - inicio
    cabecalhos = {"X-Demo-Usuario": f"seller:{sellers[1]}"}
    inicio = time.perf_counter()
    relatorio = cliente.get("/v1/mercado/relatorio-semanal", cabecalhos=cabecalhos)
    t_leitura = time.perf_counter() - inicio
    with capsys.disabled():
        print(
            "\nmercado_api dataset: "
            + ", ".join(f"oportunidades {k[:8]} {v:.2f}s" for k, v in tempos.items())
            + f", gerar relatório {t_relatorio:.2f}s, ler relatório {t_leitura:.2f}s"
        )
    assert all(t < TETO_S for t in tempos.values()) and t_relatorio < TETO_S
    cheio_corpo, incompleto, fora = (corpos[s] for s in sellers)
    assert cheio_corpo["assinante"] and cheio_corpo["perfil_insuficiente"] is False
    assert len(cheio_corpo["itens"]) <= 5 and cheio_corpo["data_referencia"] == REF.isoformat()
    assert all(violacoes_do_card(c) == [] for c in cheio_corpo["itens"])
    assert incompleto["assinante"] and incompleto["perfil_insuficiente"] is True
    assert fora["assinante"] is False and fora["itens"] == []
    assert gerado.saida.gerado is True and gerado.saida.relatorios_gravados == 2
    assert relatorio.status == 200, relatorio.corpo
    corpo = relatorio.json()
    _validar("RelatorioSemanal", corpo)
    assert corpo["data_referencia"] == QUINTA.isoformat()
    assert corpo["conteudo"]["perfil_insuficiente"] is True
    assert len(corpo["conteudo"]["oportunidades"]) <= 5
    carga.close()
    estado.close()
