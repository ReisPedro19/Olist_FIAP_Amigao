"""Checkpoint PDCA mensal entre duas subidas da aplicação (tarefa 21.4; Req 22.4, 22.12, 7.8).

``app_do_ambiente`` em ``demo`` sobre a Carga mínima de ``tests/composicao/test_indicadores_app.py``
e um Estado em arquivo. A primeira subida abre o checkpoint de 2018-07 e registra a proposta de
alterar o limiar de concentração (D-M5). O Administrador aplica a nova versão pela rota de
configuração, e a segunda subida, sobre o mesmo Estado, encontra o checkpoint gravado, sem
reabrir, e o fecha com a versão aprovada. Sem rede e sem data atual.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import duckdb
import pytest

from olist import composicao
from olist.api.app import Aplicacao
from olist.composicao import app_do_ambiente
from tests.api.cliente_asgi import ClienteAsgi
from tests.composicao.test_indicadores_app import (  # noqa: F401 (fixture)
    CAB_ADMIN,
    EX_ASSINANTE,
    SELLER,
    banco,
)

pytestmark = pytest.mark.integracao

ROTA = "/v1/admin/pdca"
ID = "pdca-2018-07"
LIMIAR = "mercado.ranking.limiar_concentracao"


@pytest.fixture
def subir(
    banco: Path,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[Any]:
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

    def nova() -> Aplicacao:
        for con in conexoes:
            con.close()
        return app_do_ambiente([SELLER, EX_ASSINANTE])

    try:
        yield nova
    finally:
        for con in conexoes:
            con.close()


def test_checkpoint_sobrevive_a_nova_subida_e_fecha_com_a_versao_aprovada(subir: Any) -> None:
    cliente = ClienteAsgi(subir())
    (item,) = cliente.get(ROTA, cabecalhos=CAB_ADMIN).json()["itens"]
    revisoes = [
        {"nome": LIMIAR, "decisao": "alterado", "novo_valor": 0.7}
        if p["nome"] == LIMIAR
        else {"nome": p["nome"], "decisao": "mantido"}
        for p in item["parametros_calibraveis"]
    ]
    proposta = cliente.post(
        ROTA,
        json_corpo={"checkpoint_id": ID, "parametros_calibraveis": revisoes},
        cabecalhos=CAB_ADMIN,
    )
    assert proposta.status == 200, proposta.corpo

    # O Administrador aplica a proposta pela rota de configuração (Req 22.5, 30.1).
    caminho = "/v1/admin/agentes/mercado/config"
    config = cliente.get(caminho, cabecalhos=CAB_ADMIN).json()["conteudo"]
    config["ranking"]["limiar_concentracao"] = 0.7
    aplicada = cliente.requisitar(
        "PUT",
        caminho,
        cabecalhos={**CAB_ADMIN, "Content-Type": "application/json"},
        corpo=json.dumps(config).encode("utf-8"),
    )
    assert aplicada.status == 200, aplicada.corpo

    app = subir()
    cliente = ClienteAsgi(app)
    (gravado,) = cliente.get(ROTA, cabecalhos=CAB_ADMIN).json()["itens"]
    assert gravado["retrato_metricas"] == item["retrato_metricas"]
    assert next(p for p in gravado["parametros_calibraveis"] if p["nome"] == LIMIAR) == {
        "nome": LIMIAR,
        "valor_efetivo": 0.675,
        "decisao": "alterado",
        "novo_valor": 0.7,
    }
    fechado = cliente.post(
        ROTA, json_corpo={"checkpoint_id": ID, "fechar": True}, cabecalhos=CAB_ADMIN
    )
    assert fechado.status == 200, fechado.corpo
    versao = app.state.configuracao.vigente().versao
    assert fechado.json()["versoes_aprovadas"] == [versao]
    assert fechado.json()["fechado"] is True
