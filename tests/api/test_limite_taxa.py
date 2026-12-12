"""Limite de taxa por ``usuario_id`` (tarefa 10.9; Req 47.6; ameaça T-03).

Sem rede, sem espera real e sem data atual: o relógio de intervalos é injetado.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

import pytest
from fastapi import Depends, FastAPI

from olist.api.app import criar_app
from olist.api.erros import CodigoErro
from olist.api.identidade import ErroConfiguracaoApp, Principal, obter_principal
from olist.api.limite_taxa import (
    LimitadorTaxa,
    LimiteTaxaMiddleware,
    exigir_limite_definido,
)
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.observabilidade.log_estruturado import (
    EntradaLog,
    LogEstruturado,
    RepositorioLogEmMemoria,
)
from tests.api.apoio_configuracao import RelogioMonotonico, configuracao_viva, global_com
from tests.api.cliente_asgi import ClienteAsgi
from tests.api.contratos import erros_de_esquema

ADMIN = {"X-Demo-Usuario": "admin-demo"}
LOJA_1 = {"X-Demo-Usuario": "seller:loja_1"}
LOJA_2 = {"X-Demo-Usuario": "seller:loja_2"}
PSEUDO = "cp1_" + "9f2c4b7a1d3e5f60a8b9c0d1e2f30415"


# ---------------------------------------------------------------- limitador (janela deslizante)
def test_janela_deslizante_recusa_o_excedente_e_libera_quando_o_mais_antigo_sai() -> None:
    relogio = RelogioMonotonico()
    limitador = LimitadorTaxa(relogio)
    assert limitador.tentar("u", 2).permitida  # t = 0
    relogio.avancar(30)
    assert limitador.tentar("u", 2).permitida  # t = 30
    relogio.avancar(29)
    recusada = limitador.tentar("u", 2)  # t = 59: a de t = 0 sai em 1 s
    assert (recusada.permitida, recusada.retry_apos_s) == (False, 1)
    relogio.avancar(1)
    assert limitador.tentar("u", 2).permitida  # t = 60: janela deslizante, não fixa
    relogio.avancar(1)
    recusada = limitador.tentar("u", 2)  # t = 61: a de t = 30 sai em 29 s
    assert (recusada.permitida, recusada.retry_apos_s) == (False, 29)


def test_requisicao_recusada_nao_consome_o_limite() -> None:
    relogio = RelogioMonotonico()
    limitador = LimitadorTaxa(relogio)
    assert limitador.tentar("u", 1).permitida
    for _ in range(5):
        relogio.avancar(10)
        assert not limitador.tentar("u", 1).permitida
    relogio.avancar(10)  # t = 60: só a aceita conta, então a janela já liberou
    assert limitador.tentar("u", 1).permitida


def test_cada_usuario_tem_o_proprio_limite() -> None:
    limitador = LimitadorTaxa(RelogioMonotonico())
    assert limitador.tentar("a", 1).permitida
    assert not limitador.tentar("a", 1).permitida
    assert limitador.tentar("b", 1).permitida


def test_limite_reduzido_por_recarga_espera_sobrar_menos_que_o_limite() -> None:
    relogio = RelogioMonotonico()
    limitador = LimitadorTaxa(relogio)
    for _ in range(3):  # t = 0, 10, 20
        assert limitador.tentar("u", 3).permitida
        relogio.avancar(10)
    # t = 30 com o limite agora em 1: só libera quando as três saírem, a última em t = 80.
    recusada = limitador.tentar("u", 1)
    assert (recusada.permitida, recusada.retry_apos_s) == (False, 50)


def test_limite_e_janela_invalidos_sao_recusados() -> None:
    with pytest.raises(ValueError, match="limite"):
        LimitadorTaxa(RelogioMonotonico()).tentar("u", 0)
    with pytest.raises(ValueError, match="janela_s"):
        LimitadorTaxa(RelogioMonotonico(), janela_s=0)


# ---------------------------------------------------------------- limite nulo (<definir>)
@pytest.mark.parametrize("ambiente", ["demo", "sandbox"])
def test_limite_nulo_so_passa_em_demo_e_sandbox(ambiente: str) -> None:
    exigir_limite_definido(ambiente, None)


@pytest.mark.parametrize("ambiente", ["piloto", "expansao", "producao"])
def test_limite_nulo_falha_fechado_nos_demais_ambientes(ambiente: str) -> None:
    with pytest.raises(ErroConfiguracaoApp, match="rate_limit"):
        exigir_limite_definido(ambiente, None)
    exigir_limite_definido(ambiente, 120)


def test_limite_que_vira_nulo_depois_da_subida_nega_a_requisicao_fora_de_demo() -> None:
    def middleware(ambiente: str) -> LimiteTaxaMiddleware:
        return LimiteTaxaMiddleware(
            lambda *_: None,  # type: ignore[arg-type,return-value]
            limitador=LimitadorTaxa(RelogioMonotonico()),
            fonte_limite=lambda: None,
            ambiente=ambiente,
        )

    assert middleware("demo").avaliar("u") is None
    erro = middleware("piloto").avaliar("u")
    assert erro is not None
    assert erro.codigo is CodigoErro.ERRO_INTERNO


# ---------------------------------------------------------------- na API
class Montagem:
    def __init__(self, limite: int | None) -> None:
        self.relogio = RelogioMonotonico()
        self.repo = RepositorioLogEmMemoria()
        self.viva: ConfiguracaoViva = configuracao_viva(limite=limite)
        log = LogEstruturado(self.repo, relogio=lambda: datetime(2018, 8, 29, 12, tzinfo=UTC))
        self.app: FastAPI = criar_app(
            ambiente="demo",
            auth_modo="simulado",
            log=log,
            sellers_demo=["loja_1", "loja_2"],
            configuracao=self.viva,
            relogio_monotonico=self.relogio,
        )

        @self.app.get("/v1/_t/ok")
        async def _ok(_p: Annotated[Principal, Depends(obter_principal)]) -> dict[str, bool]:
            return {"ok": True}

        self.cliente = ClienteAsgi(self.app)

    def negativas_429(self) -> list[EntradaLog]:
        return [
            e
            for e in self.repo.consultar()
            if e.evento == "api_erro" and (e.resultado or {}).get("status") == 429
        ]


def test_excesso_responde_429_padronizado_com_retry_after_e_registra_no_log() -> None:
    m = Montagem(limite=2)
    for _ in range(2):
        assert m.cliente.get("/v1/_t/ok", cabecalhos=LOJA_1).status == 200
    m.relogio.avancar(20)
    r = m.cliente.get("/v1/_t/ok", cabecalhos=LOJA_1)
    corpo = r.json()
    assert r.status == 429
    assert corpo["codigo"] == "LIMITE_EXCEDIDO"
    assert erros_de_esquema("erro.json", corpo) == []
    assert r.cabecalhos["retry-after"] == "40"
    assert r.cabecalhos["x-correlacao"] == corpo["correlacao"]
    (entrada,) = m.negativas_429()
    assert entrada.correlacao == corpo["correlacao"]
    assert entrada.detalhes["usuario_id"] == "seller:loja_1"
    assert entrada.resultado == {"status": 429, "codigo": "LIMITE_EXCEDIDO"}
    m.relogio.avancar(40)  # a primeira aceita saiu da janela
    assert m.cliente.get("/v1/_t/ok", cabecalhos=LOJA_1).status == 200


def test_limite_e_por_usuario_e_a_recusa_nao_cita_outro_usuario() -> None:
    m = Montagem(limite=1)
    assert m.cliente.get("/v1/_t/ok", cabecalhos=LOJA_1).status == 200
    recusada = m.cliente.get("/v1/_t/ok", cabecalhos=LOJA_1)
    assert recusada.status == 429
    assert m.cliente.get("/v1/_t/ok", cabecalhos=LOJA_2).status == 200
    assert m.cliente.get("/v1/_t/ok", cabecalhos=ADMIN).status == 200
    for texto in (recusada.corpo.decode(), str(recusada.cabecalhos)):
        assert "loja_2" not in texto
        assert "admin-demo" not in texto


def test_log_da_recusa_traz_o_modelo_da_rota_e_nunca_o_pseudonimo() -> None:
    m = Montagem(limite=1)
    caminho = f"/v1/admin/titulares/{PSEUDO}/eliminacao"
    assert m.cliente.post(caminho, cabecalhos=ADMIN).status == 500  # sem serviço, passou do limite
    assert m.cliente.post(caminho, cabecalhos=ADMIN).status == 429
    (entrada,) = m.negativas_429()
    assert entrada.detalhes["rota"] == "/v1/admin/titulares/{cliente_pseudo}/eliminacao"
    assert PSEUDO not in str(entrada)


def test_seller_que_sonda_rota_administrativa_gasta_o_proprio_limite() -> None:
    m = Montagem(limite=2)
    assert m.cliente.get("/v1/admin/agentes/global/config", cabecalhos=LOJA_1).status == 403
    assert m.cliente.get("/v1/admin/agentes/global/config", cabecalhos=LOJA_1).status == 403
    assert m.cliente.get("/v1/admin/agentes/global/config", cabecalhos=LOJA_1).status == 429


def test_sem_identidade_responde_401_e_o_contrato_publico_nao_conta() -> None:
    m = Montagem(limite=1)
    for _ in range(3):
        assert m.cliente.get("/v1/_t/ok").status == 401
        assert m.cliente.get("/v1/openapi.json").status == 200
    assert m.cliente.get("/v1/_t/ok", cabecalhos=LOJA_1).status == 200
    assert m.negativas_429() == []


def test_limite_nulo_em_demo_nao_limita() -> None:
    m = Montagem(limite=None)
    for _ in range(50):
        assert m.cliente.get("/v1/_t/ok", cabecalhos=LOJA_1).status == 200


def test_recarga_quente_do_limite_vale_na_requisicao_seguinte() -> None:
    m = Montagem(limite=1)
    assert m.cliente.get("/v1/_t/ok", cabecalhos=LOJA_1).status == 200
    assert m.cliente.get("/v1/_t/ok", cabecalhos=LOJA_1).status == 429
    m.viva.aplicar(
        "global", global_com(m.viva, rate_limit={"requisicoes_por_minuto": 3}), "admin-demo"
    )
    assert m.cliente.get("/v1/_t/ok", cabecalhos=LOJA_1).status == 200
    assert m.cliente.get("/v1/_t/ok", cabecalhos=LOJA_1).status == 200
    assert m.cliente.get("/v1/_t/ok", cabecalhos=LOJA_1).status == 429
