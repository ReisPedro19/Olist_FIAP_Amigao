"""Checkpoint PDCA ligado na aplicação, sobre a Carga e o Estado DuckDB reais (tarefa 21.4;
ADR-008; Req 22.4, 22.12, 25.7, IN-P13).

A Carga é a mínima de ``test_indicadores_app.py`` (Data_Referencia 2018-08-20, então o checkpoint
devido é o de 2018-07). Confere ``app_do_ambiente`` de ponta a ponta: a leitura abre o checkpoint,
grava o snapshot dos indicadores de julho em ``indicador_snapshot`` e a linha em
``pdca_checkpoint``; a segunda leitura não regrava; o fechamento persiste e a configuração não
muda. Sem rede e sem data atual.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import duckdb
import pytest

from olist import composicao
from olist.api.app import Aplicacao, carregar_contrato
from olist.composicao import app_do_ambiente
from olist.nucleo.barramento import TIPOS_AUTORIZADOS
from olist.nucleo.configuracao.parametros import PARAMETROS_CALIBRAVEIS
from tests.api.cliente_asgi import ClienteAsgi
from tests.api.contratos import erros_de_componente
from tests.composicao.test_indicadores_app import (  # noqa: F401 (fixture)
    CAB_ADMIN,
    CAB_SELLER,
    EX_ASSINANTE,
    SELLER,
    banco,
)

ROTA = "/v1/admin/pdca"
ID = "pdca-2018-07"


@pytest.fixture
def montagem(
    banco: Path,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[Aplicacao, duckdb.DuckDBPyConnection]]:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OLIST_BANCO", str(banco))
    monkeypatch.setenv("OLIST_ESTADO_DIR", str(tmp_path / "estado"))
    monkeypatch.setenv("OLIST_AMBIENTE", "demo")
    monkeypatch.setenv("OLIST_AUTH_MODO", "simulado")
    monkeypatch.setenv("REATIVACAO_SALT", "s" * 40)
    monkeypatch.setenv("PSEUDONIMO_CHAVE", "p" * 40)
    conexoes: list[duckdb.DuckDBPyConnection] = []
    conectar_real = composicao.conectar

    def conectar_espiando(*args: Any, **kwargs: Any) -> duckdb.DuckDBPyConnection:
        conexoes.append(conectar_real(*args, **kwargs))
        return conexoes[-1]

    monkeypatch.setattr(composicao, "conectar", conectar_espiando)
    app = app_do_ambiente([SELLER, EX_ASSINANTE])
    (con,) = conexoes
    try:
        yield app, con
    finally:
        con.close()


def _contar(con: duckdb.DuckDBPyConnection, sql: str) -> int:
    linha = con.execute(sql).fetchone()
    assert linha is not None
    return int(linha[0])


def test_leitura_abre_o_checkpoint_e_grava_o_snapshot_dos_indicadores(
    montagem: tuple[Aplicacao, duckdb.DuckDBPyConnection],
) -> None:
    app, con = montagem
    cliente = ClienteAsgi(app)
    contrato = carregar_contrato()
    assert cliente.get(ROTA, cabecalhos=CAB_SELLER).status == 403
    assert _contar(con, "SELECT count(*) FROM estado.pdca_checkpoint") == 0

    resposta = cliente.get(ROTA, cabecalhos=CAB_ADMIN)
    assert resposta.status == 200, resposta.corpo
    (item,) = resposta.json()["itens"]
    assert erros_de_componente(contrato, "CheckpointPdca", item) == []
    assert (item["id"], item["mes"]) == (ID, "2018-07")
    retrato = item["retrato_metricas"]
    assert retrato["corte"] == "2018-07-31" and retrato["data_referencia"] == "2018-08-20"
    recompra = next(i for i in retrato["indicadores"] if i["indicador"] == "recompra")
    # Em julho, r tem um pedido e u_fim ainda não comprou (o mesmo de test_indicadores_app).
    assert recompra["data_referencia"] == "2018-07-31" and recompra["valor"] == 0.0
    assert [p["nome"] for p in item["parametros_calibraveis"]] == [
        p.nome for p in PARAMETROS_CALIBRAVEIS
    ]
    assert "cp1_" not in json.dumps(item)
    assert retrato["caminhos_sinais"] == list(TIPOS_AUTORIZADOS)  # 20.8

    snapshot = _contar(
        con, "SELECT count(*) FROM estado.indicador_snapshot WHERE periodo = '2018-07'"
    )
    assert snapshot == len(retrato["indicadores"]) > 0
    assert _contar(con, "SELECT count(*) FROM estado.indicador_snapshot") == snapshot

    # Segunda leitura: o checkpoint gravado volta igual e nada é regravado.
    assert cliente.get(ROTA, cabecalhos=CAB_ADMIN).json()["itens"] == [item]
    assert _contar(con, "SELECT count(*) FROM estado.pdca_checkpoint") == 1


def test_fechamento_persiste_no_estado_sem_mudar_a_configuracao(
    montagem: tuple[Aplicacao, duckdb.DuckDBPyConnection],
) -> None:
    app, con = montagem
    cliente = ClienteAsgi(app)
    versao_antes = app.state.configuracao.vigente().versao
    (item,) = cliente.get(ROTA, cabecalhos=CAB_ADMIN).json()["itens"]
    corpo = {
        "checkpoint_id": ID,
        "decisoes": {"act": "Manter os limiares provisórios."},
        "parametros_calibraveis": [
            {"nome": p["nome"], "decisao": "mantido"} for p in item["parametros_calibraveis"]
        ],
        "fechar": True,
    }
    resposta = cliente.post(ROTA, json_corpo=corpo, cabecalhos=CAB_ADMIN)
    assert resposta.status == 200, resposta.corpo
    linha = con.execute(
        "SELECT fechado, responsavel, fechado_em FROM estado.pdca_checkpoint WHERE id = ?", [ID]
    ).fetchone()
    assert linha is not None
    assert (linha[0], linha[1], str(linha[2])) == (True, "admin-demo", "2018-08-20")
    assert app.state.configuracao.vigente().versao == versao_antes
    eventos = {e.evento for e in app.state.log.consultar()}
    assert {"pdca_checkpoint_aberto", "pdca_revisao_registrada", "pdca_checkpoint_fechado"} <= (
        eventos
    )
