"""RBAC simulado em ``/v1/admin/*`` e demais rotas só do Administrador (tarefa 10.6).

Req 44.9, 44.11, 37.10; ADR-004 (seção 4); Decisão B para ``/v1/metricas`` e ``/v1/indicadores``.
Sem rede, sem credenciais e sem data atual: a correlação e o relógio do log são injetados.
"""

from __future__ import annotations

import itertools
import json
import re
from datetime import UTC, datetime
from typing import Annotated, Any

import pytest
from fastapi import Depends, FastAPI, Request

from olist.api.app import CONTRATO_OPENAPI, carregar_contrato, criar_app
from olist.api.autorizacao import (
    SOMENTE_ADMINISTRADOR,
    exigir_acesso_seller,
    exigir_papel,
    prefixo_administrativo,
)
from olist.api.erros import CodigoErro, ErroApi
from olist.api.identidade import Papel, Principal
from olist.observabilidade.log_estruturado import (
    EntradaLog,
    LogEstruturado,
    RepositorioLogEmMemoria,
)
from tests.api.cliente_asgi import ClienteAsgi

ADMIN = {"X-Demo-Usuario": "admin-demo"}
SELLER = {"X-Demo-Usuario": "seller:loja_1"}
SEGREDO = "sk-" + "a1B2c3D4e5F6g7H8i9J0k1L2"
PSEUDO = "cp1_" + "9f2c4b7a1d3e5f60a8b9c0d1e2f30415"

CONTRATO = carregar_contrato(CONTRATO_OPENAPI)
# (método, modelo) das operações que o contrato reserva ao Administrador.
OPERACOES_ADMIN: list[tuple[str, str]] = sorted(
    (metodo.upper(), caminho)
    for caminho, operacoes in CONTRATO["paths"].items()
    for metodo, operacao in operacoes.items()
    if isinstance(operacao, dict) and operacao.get("x-papeis") == ["administrador"]
)


def caminho_real(modelo: str) -> str:
    """Troca cada ``{parametro}`` do modelo por um valor (``cliente_pseudo`` válido ou ``x1``)."""
    return re.sub(r"\{cliente_pseudo\}", PSEUDO, re.sub(r"\{(?!cliente_)[^}]+\}", "x1", modelo))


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
    """Cliente com rotas de teste: uma livre, uma administrativa sem dependência e outras com."""

    @app.get("/v1/_t/livre")
    async def _livre() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/v1/admin/_t/sem-dependencia")  # protegida só pelo prefixo
    async def _sem_dependencia() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/v1/_t/so-seller")
    async def _so_seller(
        _p: Annotated[Principal, Depends(exigir_papel(Papel.SELLER))],
    ) -> dict[str, bool]:
        return {"ok": True}

    @app.get("/v1/_t/qualquer-papel")
    async def _qualquer(
        _p: Annotated[Principal, Depends(exigir_papel(Papel.SELLER, Papel.ADMINISTRADOR))],
    ) -> dict[str, bool]:
        return {"ok": True}

    return ClienteAsgi(app)


def negadas(repo: RepositorioLogEmMemoria) -> list[EntradaLog]:
    return [e for e in repo.consultar() if e.evento == "api_erro"]


# ---------------------------------------------------------------- cobertura do contrato


def test_o_contrato_tem_operacoes_exclusivas_do_administrador_incluindo_as_da_decisao_b() -> None:
    caminhos = {c for _, c in OPERACOES_ADMIN}
    assert {"/v1/metricas", "/v1/indicadores", "/v1/analise-humana"} <= caminhos
    assert "/v1/admin/titulares/{cliente_pseudo}/eliminacao" in caminhos
    assert any(c.startswith("/v1/admin/agentes/") for c in caminhos)


def test_os_prefixos_cobrem_exatamente_as_rotas_exclusivas_do_administrador() -> None:
    exclusivas = {c for _, c in OPERACOES_ADMIN}
    cobertas = {c for c in CONTRATO["paths"] if prefixo_administrativo(c) is not None}
    assert cobertas == exclusivas  # nada escapa e nenhuma rota de seller é barrada


@pytest.mark.parametrize(
    ("caminho", "esperado"),
    [
        ("/v1/admin", "/v1/admin"),
        ("/v1/admin/", "/v1/admin"),
        ("/v1/admin/x/y", "/v1/admin"),
        ("/v1/metricas", "/v1/metricas"),
        ("/v1/indicadores", "/v1/indicadores"),
        ("/v1/analise-humana/7/decisao", "/v1/analise-humana"),
        ("/v1/administrador", None),
        ("/v1/metricas-por-agente", None),
        ("/v1/indicadores2", None),
        ("/v1/inicio", None),
        ("/v1/admin_x", None),
        ("/v2/admin/x", None),
        ("/admin", None),
    ],
)
def test_prefixo_administrativo_casa_so_na_fronteira_do_segmento(
    caminho: str, esperado: str | None
) -> None:
    assert prefixo_administrativo(caminho) == esperado


def test_a_lista_de_prefixos_nao_repete_nem_se_sobrepoe() -> None:
    for a, b in itertools.permutations(SOMENTE_ADMINISTRADOR, 2):
        assert not b.startswith(a + "/")


# ---------------------------------------------------------------- 403, 401 e administrador


@pytest.mark.parametrize(("metodo", "modelo"), OPERACOES_ADMIN)
def test_seller_recebe_403_em_toda_rota_exclusiva_do_administrador(
    cliente: ClienteAsgi, metodo: str, modelo: str
) -> None:
    resposta = cliente.requisitar(metodo, caminho_real(modelo), cabecalhos=SELLER)
    assert resposta.status == 403
    assert resposta.json()["codigo"] == "ACESSO_NEGADO"
    assert resposta.json()["correlacao"] == resposta.cabecalhos["x-correlacao"]


@pytest.mark.parametrize(("metodo", "modelo"), OPERACOES_ADMIN)
def test_sem_identidade_recebe_401_em_toda_rota_exclusiva_do_administrador(
    cliente: ClienteAsgi, metodo: str, modelo: str
) -> None:
    resposta = cliente.requisitar(metodo, caminho_real(modelo))
    assert resposta.status == 401
    assert resposta.json()["codigo"] == "NAO_AUTENTICADO"


@pytest.mark.parametrize("caminho", ["/v1/metricas", "/v1/indicadores"])
def test_metricas_e_indicadores_sao_so_do_administrador_mesmo_sem_a_rota_pronta(
    cliente: ClienteAsgi, caminho: str
) -> None:
    assert cliente.get(caminho, cabecalhos=SELLER).status == 403
    assert cliente.get(caminho).status == 401
    # O Administrador passa pela autorização. O que vem depois é da rota (ainda inexistente: 404).
    assert cliente.get(caminho, cabecalhos=ADMIN).status not in {401, 403}


def test_a_resposta_do_seller_nao_revela_se_o_recurso_existe(cliente: ClienteAsgi) -> None:
    def corpo(caminho: str) -> dict[str, Any]:
        r = cliente.post(caminho, cabecalhos=SELLER)
        assert r.status == 403
        return {k: v for k, v in r.json().items() if k != "correlacao"}

    existente = corpo(f"/v1/admin/titulares/{PSEUDO}/eliminacao")
    assert corpo("/v1/admin/titulares/invalido/eliminacao") == existente
    assert corpo("/v1/admin/nao-existe") == existente
    assert corpo("/v1/analise-humana/nao-existe/nada") == existente
    assert existente["detalhes"] == []


def test_administrador_passa_e_o_roteador_decide_o_resto(cliente: ClienteAsgi) -> None:
    assert cliente.get("/v1/admin/_t/sem-dependencia", cabecalhos=ADMIN).json() == {"ok": True}
    inexistente = cliente.get("/v1/admin/nao-existe", cabecalhos=ADMIN)
    assert (inexistente.status, inexistente.json()["codigo"]) == (404, "RECURSO_NAO_ENCONTRADO")


def test_rota_administrativa_sem_dependencia_continua_fechada_para_o_seller(
    cliente: ClienteAsgi,
) -> None:
    assert cliente.get("/v1/admin/_t/sem-dependencia", cabecalhos=SELLER).status == 403


def test_a_barreira_nao_atinge_as_demais_rotas(cliente: ClienteAsgi) -> None:
    assert cliente.get("/v1/_t/livre", cabecalhos=SELLER).status == 200
    assert cliente.get("/v1/_t/livre", cabecalhos=ADMIN).status == 200
    assert cliente.get("/v1/openapi.json").status == 200  # única rota sem identidade


def test_papel_nao_vem_do_cliente_nas_rotas_administrativas(cliente: ClienteAsgi) -> None:
    cabecalhos = {**SELLER, "X-Papel": "administrador", "X-Demo-Papel": "administrador"}
    assert cliente.get("/v1/metricas", cabecalhos=cabecalhos).status == 403


# ---------------------------------------------------------------- log das tentativas negadas


def test_negativa_vai_ao_log_com_ator_papel_rota_modelo_e_correlacao(
    cliente: ClienteAsgi, repo: RepositorioLogEmMemoria
) -> None:
    resposta = cliente.post(f"/v1/admin/titulares/{PSEUDO}/eliminacao", cabecalhos=SELLER)
    (entrada,) = negadas(repo)
    assert entrada.correlacao == resposta.cabecalhos["x-correlacao"]
    assert entrada.resultado == {"status": 403, "codigo": "ACESSO_NEGADO"}
    assert entrada.detalhes["usuario_id"] == "seller:loja_1"
    assert entrada.detalhes["papel"] == "seller"
    assert entrada.detalhes["metodo"] == "POST"
    assert entrada.detalhes["rota"] == "/v1/admin/titulares/{cliente_pseudo}/eliminacao"
    assert PSEUDO not in json.dumps([e.detalhes for e in repo.consultar()])


@pytest.mark.parametrize(("metodo", "modelo"), OPERACOES_ADMIN)
def test_o_log_traz_sempre_o_modelo_da_rota_do_contrato(
    cliente: ClienteAsgi, repo: RepositorioLogEmMemoria, metodo: str, modelo: str
) -> None:
    cliente.requisitar(metodo, caminho_real(modelo), cabecalhos=SELLER)
    (entrada,) = negadas(repo)
    assert entrada.detalhes["rota"] == modelo


def test_caminho_desconhecido_entra_no_log_como_prefixo_e_nao_como_caminho_real(
    cliente: ClienteAsgi, repo: RepositorioLogEmMemoria
) -> None:
    cliente.get(f"/v1/admin/segredo-{PSEUDO}", cabecalhos=SELLER)
    (entrada,) = negadas(repo)
    assert entrada.detalhes["rota"] == "/v1/admin/*"
    assert PSEUDO not in json.dumps([e.detalhes for e in repo.consultar()])


def test_tentativa_sem_identidade_tambem_vai_ao_log(
    cliente: ClienteAsgi, repo: RepositorioLogEmMemoria
) -> None:
    cliente.get("/v1/metricas", cabecalhos={"X-Demo-Usuario": "seller:inexistente"})
    (entrada,) = negadas(repo)
    assert entrada.resultado == {"status": 401, "codigo": "NAO_AUTENTICADO"}
    assert entrada.detalhes["usuario_id"] == "desconhecido"
    assert entrada.detalhes["papel"] is None
    assert entrada.detalhes["rota"] == "/v1/metricas"


def test_cada_tentativa_gera_uma_entrada_e_o_acesso_permitido_nao_gera(
    cliente: ClienteAsgi, repo: RepositorioLogEmMemoria
) -> None:
    cliente.get("/v1/metricas", cabecalhos=SELLER)
    cliente.get("/v1/metricas", cabecalhos=SELLER)
    cliente.get("/v1/admin/_t/sem-dependencia", cabecalhos=ADMIN)
    assert [e.correlacao for e in negadas(repo)] == ["c-0002", "c-0003"]  # c-0001 é a subida


def test_log_da_negativa_nao_grava_corpo_nem_cabecalhos(
    cliente: ClienteAsgi, repo: RepositorioLogEmMemoria
) -> None:
    cliente.post(
        "/v1/admin/pdca",
        json_corpo={"api_key": SEGREDO, "nota": SEGREDO},
        cabecalhos={**SELLER, "Authorization": f"Bearer {SEGREDO}"},
    )
    assert negadas(repo)
    assert SEGREDO not in json.dumps([e.__dict__ for e in repo.consultar()], default=str)


def test_negativa_dentro_da_rota_tambem_vai_ao_log(
    cliente: ClienteAsgi, repo: RepositorioLogEmMemoria
) -> None:
    assert cliente.get("/v1/_t/so-seller", cabecalhos=ADMIN).status == 403
    (entrada,) = negadas(repo)
    assert entrada.detalhes["papel"] == "administrador"
    assert entrada.detalhes["rota"] == "/v1/_t/so-seller"


# ---------------------------------------------------------------- dependências


def test_exigir_papel_aceita_os_papeis_listados_e_nega_os_demais(cliente: ClienteAsgi) -> None:
    assert cliente.get("/v1/_t/so-seller", cabecalhos=SELLER).status == 200
    assert cliente.get("/v1/_t/so-seller", cabecalhos=ADMIN).status == 403
    assert cliente.get("/v1/_t/qualquer-papel", cabecalhos=SELLER).status == 200
    assert cliente.get("/v1/_t/qualquer-papel", cabecalhos=ADMIN).status == 200
    assert cliente.get("/v1/_t/qualquer-papel").status == 401


def test_exigir_papel_sem_papel_e_erro_de_programacao() -> None:
    with pytest.raises(ValueError, match="ao menos um papel"):
        exigir_papel()


def test_escopo_por_seller() -> None:
    seller = Principal("seller:loja_1", Papel.SELLER, "loja_1")
    admin = Principal("admin-demo", Papel.ADMINISTRADOR)
    exigir_acesso_seller(seller, "loja_1")
    exigir_acesso_seller(admin, "qualquer")
    with pytest.raises(ErroApi) as excecao:
        exigir_acesso_seller(seller, "loja_2")
    assert excecao.value.codigo is CodigoErro.ACESSO_NEGADO
    assert "loja_2" not in excecao.value.mensagem


def test_dependencia_le_o_principal_do_servidor(cliente: ClienteAsgi, app: FastAPI) -> None:
    @app.get("/v1/_t/quem")
    async def _quem(
        request: Request, p: Annotated[Principal, Depends(exigir_papel(Papel.ADMINISTRADOR))]
    ) -> dict[str, str]:
        return {"usuario": p.usuario_id, "no_estado": request.scope["state"]["principal"].papel}

    assert cliente.get("/v1/_t/quem", cabecalhos=ADMIN).json() == {
        "usuario": "admin-demo",
        "no_estado": "administrador",
    }
