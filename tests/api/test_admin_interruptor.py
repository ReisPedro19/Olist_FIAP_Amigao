"""``PUT /v1/admin/agentes/{id}/config`` e o interruptor ``ia_habilitada`` (tarefa 10.9; Req 47.7).

A Plataforma roda em Modo_Simulado, sem rede e sem credenciais. O relógio do log é injetado.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import pytest
import yaml

from olist.api.app import CONTRATO_OPENAPI, criar_app
from olist.llm.gateway import ConfigLLM
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.observabilidade.log_estruturado import (
    EntradaLog,
    LogEstruturado,
    RepositorioLogEmMemoria,
)
from tests.api.apoio_configuracao import configuracao_viva, global_com
from tests.api.cliente_asgi import ClienteAsgi, Resposta
from tests.api.contratos import erros_de_componente, erros_de_esquema

ADMIN = {"X-Demo-Usuario": "admin-demo"}
SELLER = {"X-Demo-Usuario": "seller:loja_1"}
CAMINHO = "/v1/admin/agentes/global/config"
SEGREDO = "sk-" + "a1B2c3D4e5F6g7H8i9J0k1L2"


class Montagem:
    def __init__(self, *, com_configuracao: bool = True) -> None:
        self.repo = RepositorioLogEmMemoria()
        self.viva: ConfiguracaoViva = configuracao_viva(limite=None)
        log = LogEstruturado(self.repo, relogio=lambda: datetime(2018, 8, 29, 12, tzinfo=UTC))
        app = criar_app(
            ambiente="demo",
            auth_modo="simulado",
            log=log,
            sellers_demo=["loja_1"],
            configuracao=self.viva if com_configuracao else None,
        )
        self.cliente = ClienteAsgi(app)

    def alterar(
        self, corpo: bytes | Any, caminho: str = CAMINHO, cabecalhos: dict[str, str] = ADMIN
    ) -> Resposta:
        dados = corpo if isinstance(corpo, bytes) else json.dumps(corpo).encode()
        return self.cliente.requisitar(
            "PUT",
            caminho,
            cabecalhos={**cabecalhos, "Content-Type": "application/json"},
            corpo=dados,
        )

    def definir_ia(self, valor: bool, cabecalhos: dict[str, str] = ADMIN) -> Resposta:
        return self.alterar(global_com(self.viva, ia_habilitada=valor), cabecalhos=cabecalhos)

    def mudancas(self) -> list[EntradaLog]:
        return [e for e in self.repo.consultar() if e.evento == "ia_habilitada_alterada"]


def test_desligar_a_ia_cria_versao_vira_vigente_e_grava_ator_anterior_novo_e_versao() -> None:
    m = Montagem()
    antes = m.viva.vigente().versao
    r = m.definir_ia(False)
    corpo = r.json()
    assert r.status == 200
    contrato = yaml.safe_load(CONTRATO_OPENAPI.read_text(encoding="utf-8"))
    assert erros_de_componente(contrato, "ConfigVersao", corpo) == []
    assert (corpo["agente_id"], corpo["versao"]) == ("global", antes + 1)
    assert corpo["responsavel"] == "admin-demo"
    assert m.viva.vigente().versao == antes + 1
    assert m.viva.vigente().ia_habilitada() is False
    (entrada,) = m.mudancas()
    assert entrada.versao_config == antes + 1
    assert entrada.correlacao == r.cabecalhos["x-correlacao"]
    assert dict(entrada.detalhes) == {
        "ator": "admin-demo",
        "valor_anterior": True,
        "valor_novo": False,
        "versao_criada": antes + 1,
    }


def test_cada_mudanca_gera_um_registro_e_repetir_o_valor_nao_gera() -> None:
    m = Montagem()
    versao_inicial = m.viva.vigente().versao
    assert m.definir_ia(False).status == 200
    repetida = m.definir_ia(False)  # mesmo conteúdo: sem versão nova, sem registro
    assert repetida.status == 200
    assert repetida.json()["versao"] == versao_inicial + 1
    assert m.definir_ia(True).status == 200
    registros = [(e.detalhes["valor_anterior"], e.detalhes["valor_novo"]) for e in m.mudancas()]
    assert registros == [(True, False), (False, True)]
    assert m.viva.vigente().versao == versao_inicial + 2


def test_mudanca_de_outro_campo_da_global_nao_registra_o_interruptor() -> None:
    m = Montagem()
    conteudo = global_com(m.viva, max_contexto_tokens=1200)
    r = m.alterar(conteudo)
    assert r.status == 200
    assert m.mudancas() == []


def test_interruptor_chega_aos_agentes_pelo_valores_llm() -> None:
    """A herança não leva ``ia_habilitada`` ao agente: ``valores_llm`` o junta para o Gateway."""
    m = Montagem()
    perfis = {p["id"]: p for p in m.viva.vigente().perfis()}
    assert "ia_habilitada" not in m.viva.vigente().efetiva("amigao").valores
    ligada = ConfigLLM.de_valores(m.viva.vigente().valores_llm("amigao"), perfis)
    assert ligada.ia_habilitada is True
    assert m.definir_ia(False).status == 200
    desligada = ConfigLLM.de_valores(m.viva.vigente().valores_llm("amigao"), perfis)
    assert desligada.ia_habilitada is False


def test_seller_nao_muda_o_interruptor_e_nada_e_registrado() -> None:
    m = Montagem()
    antes = m.viva.vigente().versao
    r = m.definir_ia(False, SELLER)
    assert (r.status, r.json()["codigo"]) == (403, "ACESSO_NEGADO")
    assert m.viva.vigente().versao == antes
    assert m.viva.vigente().ia_habilitada() is True
    assert m.mudancas() == []


def test_sem_identidade_responde_401() -> None:
    m = Montagem()
    assert m.definir_ia(False, {}).status == 401
    assert m.mudancas() == []


def test_conteudo_invalido_da_422_sem_eco_do_valor_e_mantem_a_versao_ativa() -> None:
    m = Montagem()
    antes = m.viva.vigente().versao
    conteudo = global_com(m.viva, ia_habilitada=False, api_key=SEGREDO)
    r = m.alterar(conteudo)
    corpo = r.json()
    assert r.status == 422
    assert corpo["codigo"] == "CONFIG_INVALIDA"
    assert erros_de_esquema("erro.json", corpo) == []
    assert m.viva.vigente().versao == antes
    assert m.viva.vigente().ia_habilitada() is True
    assert m.mudancas() == []
    visivel = r.corpo.decode() + json.dumps([str(e) for e in m.repo.consultar()])
    assert SEGREDO not in visivel


def test_valor_que_nao_e_booleano_e_rejeitado() -> None:
    m = Montagem()
    r = m.alterar(global_com(m.viva, ia_habilitada="nao"))
    assert (r.status, r.json()["codigo"]) == (422, "CONFIG_INVALIDA")
    assert m.viva.vigente().ia_habilitada() is True


@pytest.mark.parametrize("agente_id", ["agente_que_nao_existe", "perfis"])
def test_configuracao_inexistente_ou_interna_da_404(agente_id: str) -> None:
    m = Montagem()
    r = m.alterar({"agente": agente_id}, f"/v1/admin/agentes/{agente_id}/config")
    assert (r.status, r.json()["codigo"]) == (404, "RECURSO_NAO_ENCONTRADO")


def test_corpo_que_nao_e_objeto_da_400() -> None:
    m = Montagem()
    r = m.alterar(b"[1, 2]")
    assert (r.status, r.json()["codigo"]) == (400, "REQUISICAO_INVALIDA")


def test_sem_configuracao_instalada_a_rota_responde_erro_interno() -> None:
    m = Montagem(com_configuracao=False)
    r = m.alterar(b"{}")
    assert (r.status, r.json()["codigo"]) == (500, "ERRO_INTERNO")
