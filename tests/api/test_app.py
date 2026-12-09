"""Aplicação FastAPI, erros padronizados, correlação e OpenAPI publicado (tarefa 10.1).

Req 46.8, 46.9, 46.10, 32.5. Sem rede, sem credenciais e sem data atual: a correlação e o
relógio do log são injetados.
"""

from __future__ import annotations

import itertools
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

import pytest
import yaml
from fastapi import Depends, FastAPI
from pydantic import BaseModel

from olist.api.app import CONTRATO_OPENAPI, criar_app
from olist.api.autorizacao import exigir_administrador
from olist.api.erros import STATUS_POR_CODIGO, CodigoErro, ErroApi
from olist.api.identidade import ErroConfiguracaoApp, Principal, obter_principal
from olist.observabilidade.log_estruturado import (
    EntradaLog,
    LogEstruturado,
    RepositorioLogEmMemoria,
)
from tests.api.cliente_asgi import ClienteAsgi
from tests.api.contratos import RAIZ_CONTRATOS, erros_de_esquema

ADMIN = {"X-Demo-Usuario": "admin-demo"}
SELLER = {"X-Demo-Usuario": "seller:loja_1"}
SEGREDO = "sk-" + "a1B2c3D4e5F6g7H8i9J0k1L2"


class Corpo(BaseModel):
    n: int


@pytest.fixture
def repo() -> RepositorioLogEmMemoria:
    return RepositorioLogEmMemoria()


@pytest.fixture
def app(repo: RepositorioLogEmMemoria) -> FastAPI:
    contador = itertools.count(1)
    log = LogEstruturado(repo, relogio=lambda: datetime(2018, 8, 29, 12, 0, tzinfo=UTC))
    return criar_app(
        ambiente="demo",
        auth_modo="simulado",
        log=log,
        sellers_demo=["loja_1"],
        gerar_correlacao=lambda: f"c-{next(contador):04d}",
    )


@pytest.fixture
def cliente(app: FastAPI) -> ClienteAsgi:
    """Cliente com rotas de teste que exercitam erro, validação e identidade."""

    @app.get("/v1/_t/erro/{codigo}")
    async def _erro(codigo: str) -> None:
        raise ErroApi(
            CodigoErro(codigo),
            "Mensagem de teste.",
            detalhes=[{"campo": "campo_x", "motivo": "motivo_x"}],
        )

    @app.get("/v1/_t/explode")
    async def _explode() -> None:
        raise RuntimeError(f"falha com {SEGREDO} e cp1_" + "a" * 32)

    @app.post("/v1/_t/corpo")
    async def _corpo(corpo: Corpo) -> dict[str, int]:
        return {"n": corpo.n}

    @app.get("/v1/_t/quem")
    async def _quem(principal: Annotated[Principal, Depends(obter_principal)]) -> dict[str, Any]:
        return {"usuario_id": principal.usuario_id, "papel": principal.papel.value}

    @app.get("/v1/_t/admin")
    async def _admin(
        principal: Annotated[Principal, Depends(exigir_administrador)],
    ) -> dict[str, str]:
        return {"usuario_id": principal.usuario_id}

    return ClienteAsgi(app)


def _entradas(repo: RepositorioLogEmMemoria, evento: str) -> list[EntradaLog]:
    return [e for e in repo.consultar() if e.evento == evento]


# ---------------------------------------------------------------- OpenAPI publicado (46.10)


def test_openapi_publicado_e_o_arquivo_versionado(app: FastAPI) -> None:
    """Req 46.10: o documento servido é o ``contratos/openapi.yaml``, sem geração do FastAPI."""
    r = ClienteAsgi(app).get("/v1/openapi.json")
    assert r.status == 200
    assert r.cabecalhos["content-type"].startswith("application/json")
    versionado = yaml.safe_load(CONTRATO_OPENAPI.read_text(encoding="utf-8"))
    assert r.json() == json.loads(json.dumps(versionado))
    assert r.json()["info"]["version"] == app.version


def test_openapi_nao_exige_identidade_e_o_fastapi_nao_gera_outro(app: FastAPI) -> None:
    c = ClienteAsgi(app)
    assert c.get("/v1/openapi.json").status == 200  # sem X-Demo-Usuario
    for caminho in ("/openapi.json", "/docs", "/redoc"):
        r = c.get(caminho)
        assert r.status == 404
        assert r.json()["codigo"] == "RECURSO_NAO_ENCONTRADO"


def test_rotas_implementadas_existem_no_contrato(app: FastAPI) -> None:
    """Req 46.9: nenhuma rota `/v1` nasce fora do contrato aprovado."""
    contrato = yaml.safe_load(CONTRATO_OPENAPI.read_text(encoding="utf-8"))
    for rota in app.routes:
        caminho = getattr(rota, "path", "")
        if not caminho.startswith("/v1"):
            continue
        for metodo in getattr(rota, "methods", None) or ():
            if metodo in {"HEAD", "OPTIONS"}:
                continue
            assert metodo.lower() in contrato["paths"].get(caminho, {}), (metodo, caminho)


# ---------------------------------------------------------------- erro padronizado (46.8)


def test_codigos_e_status_batem_com_o_contrato() -> None:
    esquema = json.loads((RAIZ_CONTRATOS / "erro.json").read_text(encoding="utf-8"))
    assert {c.value for c in CodigoErro} == set(esquema["properties"]["codigo"]["enum"])
    assert set(STATUS_POR_CODIGO) == set(CodigoErro)
    contrato = yaml.safe_load(CONTRATO_OPENAPI.read_text(encoding="utf-8"))
    por_resposta = {
        "Erro400": ("REQUISICAO_INVALIDA", 400),
        "Erro401": ("NAO_AUTENTICADO", 401),
        "Erro403": ("ACESSO_NEGADO", 403),
        "Erro429": ("LIMITE_EXCEDIDO", 429),
        "Erro500": ("ERRO_INTERNO", 500),
    }
    for nome, (codigo, status) in por_resposta.items():
        assert nome in contrato["components"]["responses"]
        assert STATUS_POR_CODIGO[CodigoErro(codigo)] == status


@pytest.mark.parametrize("codigo", list(CodigoErro))
def test_todo_codigo_sai_no_formato_do_contrato_com_o_status_fixado(
    cliente: ClienteAsgi, codigo: CodigoErro
) -> None:
    r = cliente.get(f"/v1/_t/erro/{codigo.value}")
    assert r.status == STATUS_POR_CODIGO[codigo]
    corpo = r.json()
    assert erros_de_esquema("erro.json", corpo) == []
    assert set(corpo) == {"codigo", "mensagem", "correlacao", "detalhes"}
    assert corpo["codigo"] == codigo.value
    assert corpo["detalhes"] == [{"campo": "campo_x", "motivo": "motivo_x"}]


def test_erro_traz_a_correlacao_do_cabecalho_e_a_mesma_vai_ao_log(
    cliente: ClienteAsgi, repo: RepositorioLogEmMemoria
) -> None:
    r = cliente.get("/v1/_t/erro/ACESSO_NEGADO")
    corpo = r.json()
    assert r.cabecalhos["x-correlacao"] == corpo["correlacao"] == "c-0002"  # c-0001 é a subida
    (entrada,) = _entradas(repo, "api_erro")
    assert entrada.correlacao == corpo["correlacao"]
    assert entrada.resultado == {"status": 403, "codigo": "ACESSO_NEGADO"}
    assert entrada.detalhes["rota"] == "/v1/_t/erro/{codigo}"
    assert entrada.detalhes["metodo"] == "GET"


def test_correlacao_e_nova_a_cada_requisicao_e_o_cliente_nao_a_escolhe(
    cliente: ClienteAsgi,
) -> None:
    a = cliente.get("/v1/openapi.json", cabecalhos={"X-Correlacao": "forjada"})
    b = cliente.get("/v1/openapi.json")
    assert a.cabecalhos["x-correlacao"] != "forjada"
    assert a.cabecalhos["x-correlacao"] != b.cabecalhos["x-correlacao"]


def test_rota_inexistente_e_metodo_errado_seguem_o_formato(cliente: ClienteAsgi) -> None:
    nao_achou = cliente.get("/v1/nao-existe")
    assert (nao_achou.status, nao_achou.json()["codigo"]) == (404, "RECURSO_NAO_ENCONTRADO")
    metodo = cliente.post("/v1/openapi.json", json_corpo={})
    assert (metodo.status, metodo.json()["codigo"]) == (405, "REQUISICAO_INVALIDA")
    assert "GET" in metodo.cabecalhos["allow"]
    for r in (nao_achou, metodo):
        assert erros_de_esquema("erro.json", r.json()) == []


def test_validacao_vira_400_sem_ecoar_o_valor_recebido(
    cliente: ClienteAsgi, repo: RepositorioLogEmMemoria
) -> None:
    r = cliente.post("/v1/_t/corpo", json_corpo={"n": "cp1_" + "b" * 32})
    corpo = r.json()
    assert r.status == 400
    assert corpo["codigo"] == "REQUISICAO_INVALIDA"
    assert erros_de_esquema("erro.json", corpo) == []
    assert corpo["detalhes"][0]["campo"] == "n"
    assert "cp1_" not in r.corpo.decode()
    malformado = cliente.post(
        "/v1/_t/corpo", corpo=b"{nao e json", cabecalhos={"Content-Type": "application/json"}
    )
    assert (malformado.status, malformado.json()["codigo"]) == (400, "REQUISICAO_INVALIDA")
    assert "cp1_" not in json.dumps([e.detalhes for e in repo.consultar()])


def test_excecao_nao_prevista_vira_500_sem_pilha_nem_segredo(
    cliente: ClienteAsgi, repo: RepositorioLogEmMemoria
) -> None:
    """Req 46.8, 32.5, R-21: ERRO_INTERNO sem rastro de pilha e sem a mensagem da exceção."""
    r = cliente.get("/v1/_t/explode")
    texto = r.corpo.decode()
    assert r.status == 500
    assert r.json()["codigo"] == "ERRO_INTERNO"
    assert erros_de_esquema("erro.json", r.json()) == []
    for proibido in ("Traceback", "RuntimeError", SEGREDO, "cp1_", ".py"):
        assert proibido not in texto
    (entrada,) = _entradas(repo, "api_erro")
    assert entrada.detalhes["excecao"] == "RuntimeError"
    assert SEGREDO not in json.dumps(entrada.__dict__, default=str)
    assert "cp1_" not in json.dumps(entrada.__dict__, default=str)


# ---------------------------------------------------------------- autenticação simulada (ADR-004)


def test_sem_identidade_ou_com_identidade_desconhecida_da_401(
    cliente: ClienteAsgi, repo: RepositorioLogEmMemoria
) -> None:
    for cabecalhos in (
        {},
        {"X-Demo-Usuario": "seller:desconhecido"},
        {"X-Demo-Usuario": "root"},
        {"X-Demo-Usuario": "admin-demo "},
        {"X-Demo-Usuario": "seller:"},
    ):
        r = cliente.get("/v1/_t/quem", cabecalhos=cabecalhos)
        assert (r.status, r.json()["codigo"]) == (401, "NAO_AUTENTICADO")
        assert erros_de_esquema("erro.json", r.json()) == []
    assert {e.detalhes["usuario_id"] for e in _entradas(repo, "api_erro")} == {"desconhecido"}


def test_o_papel_sai_da_tabela_do_servidor_e_nao_do_cliente(cliente: ClienteAsgi) -> None:
    seller = cliente.get("/v1/_t/quem", cabecalhos={**SELLER, "X-Papel": "administrador"})
    admin = cliente.get("/v1/_t/quem", cabecalhos=ADMIN)
    assert seller.json() == {"usuario_id": "seller:loja_1", "papel": "seller"}
    assert admin.json() == {"usuario_id": "admin-demo", "papel": "administrador"}


def test_rota_administrativa_nega_seller_com_403_e_deixa_o_administrador(
    cliente: ClienteAsgi, repo: RepositorioLogEmMemoria
) -> None:
    negado = cliente.get("/v1/_t/admin", cabecalhos=SELLER)
    assert (negado.status, negado.json()["codigo"]) == (403, "ACESSO_NEGADO")
    assert cliente.get("/v1/_t/admin", cabecalhos=ADMIN).status == 200
    (entrada,) = _entradas(repo, "api_erro")
    assert (entrada.detalhes["usuario_id"], entrada.detalhes["papel"]) == (
        "seller:loja_1",
        "seller",
    )


def test_log_de_erro_nao_grava_cabecalhos_nem_corpo(
    cliente: ClienteAsgi, repo: RepositorioLogEmMemoria
) -> None:
    cliente.post(
        "/v1/_t/corpo",
        json_corpo={"n": SEGREDO},
        cabecalhos={"Authorization": f"Bearer {SEGREDO}", **SELLER},
    )
    assert SEGREDO not in json.dumps([e.__dict__ for e in repo.consultar()], default=str)


@pytest.mark.parametrize("ambiente", ["demo", "sandbox"])
def test_modo_simulado_sobe_em_demo_e_sandbox_e_registra_a_subida(
    repo: RepositorioLogEmMemoria, ambiente: str
) -> None:
    criar_app(ambiente=ambiente, auth_modo="simulado", log=LogEstruturado(repo))
    (subida,) = _entradas(repo, "api_subida")
    assert subida.detalhes == {"ambiente": ambiente, "auth_modo": "simulado"}


@pytest.mark.parametrize(
    ("ambiente", "auth_modo"),
    [
        ("piloto", "simulado"),
        ("expansao", "simulado"),
        ("piloto", "oidc"),  # sem AutenticadorOIDC a subida é recusada
        ("demo", "oidc"),
        ("producao", "simulado"),
        ("demo", "qualquer"),
        ("", ""),
    ],
)
def test_trava_de_subida_falha_fechada(
    repo: RepositorioLogEmMemoria, ambiente: str, auth_modo: str
) -> None:
    with pytest.raises(ErroConfiguracaoApp):
        criar_app(ambiente=ambiente, auth_modo=auth_modo, log=LogEstruturado(repo))
    assert repo.consultar() == []


def test_contrato_ausente_impede_a_subida(repo: RepositorioLogEmMemoria, tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        criar_app(
            ambiente="demo",
            auth_modo="simulado",
            log=LogEstruturado(repo),
            contrato=tmp_path / "nao_existe.yaml",
        )
