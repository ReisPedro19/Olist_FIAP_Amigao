"""``POST /v1/acoes`` (tarefa 10.5; R-15; Req 2.5, 2.6, 2.9, 22.2, 22.13, 23.5, 38.7).

A rota é exercitada com o Serviço real sobre Cards de exemplo em memória, os guardrails reais e a
fonte de eventos falsa de ``tests/api/fonte_eventos_falsa.py``. Sem rede, sem credenciais e sem
data atual.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import pytest
import yaml

from olist.api.app import CONTRATO_OPENAPI, criar_app
from olist.api.rotas.acoes import PublicadorCardSse
from olist.api.rotas.stream import EventoSse
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.api.cliente_asgi import ClienteAsgi
from tests.api.contratos import erros_de_componente, erros_de_esquema
from tests.api.fonte_eventos_falsa import FonteEventosFalsa
from tests.nucleo.apoio_acoes import (
    AMIGAO,
    EMAIL,
    MERCADO,
    REVIEW,
    TEXTO_BOM,
    UUIDS,
    Montagem,
    exemplo,
    montar,
)

SELLER_1 = {"X-Demo-Usuario": "seller:seller_001"}
SELLER_2 = {"X-Demo-Usuario": "seller:seller_002"}
ADMIN = {"X-Demo-Usuario": "admin-demo"}
ATOR = {"usuario_id": "seller:seller_001", "papel": "seller"}
CAMINHO = "/v1/acoes"


class Ambiente:
    def __init__(self) -> None:
        self.fonte = FonteEventosFalsa()
        self.repo_log = RepositorioLogEmMemoria()
        self.montagem: Montagem = montar(publicador_externo=PublicadorCardSse(self.fonte))
        app = criar_app(
            ambiente="demo",
            auth_modo="simulado",
            log=LogEstruturado(self.repo_log, relogio=lambda: datetime(2018, 8, 20, tzinfo=UTC)),
            sellers_demo=["seller_001", "seller_002"],
            fonte_eventos=self.fonte,
            servico_acoes=self.montagem.servico,
        )
        self.cliente = ClienteAsgi(app)

    def agir(
        self,
        tipo: str,
        card_id: str,
        *,
        n: int = 0,
        versao: int = 3,
        payload: dict[str, Any] | None = None,
        ator: dict[str, str] | None = ATOR,
        cabecalhos: dict[str, str] = SELLER_1,
        **extra: Any,
    ) -> Any:
        corpo: dict[str, Any] = {
            "id_acao": UUIDS[n],
            "tipo": tipo,
            "card_id": card_id,
            "versao_card": versao,
            "payload": payload or {},
            **extra,
        }
        if ator is not None:
            corpo["ator"] = ator
        return self.cliente.post(CAMINHO, json_corpo=corpo, cabecalhos=cabecalhos)


@pytest.fixture
def amb() -> Ambiente:
    return Ambiente()


def conferir_erro(r: Any, status: int, codigo: str) -> dict[str, Any]:
    assert (r.status, r.json()["codigo"]) == (status, codigo)
    corpo: dict[str, Any] = r.json()
    assert erros_de_esquema("erro.json", corpo) == []
    return corpo


# --------------------------------------------------------------------------- sucesso


def test_acao_aceita_responde_200_no_esquema_acao_resposta(amb: Ambiente) -> None:
    r = amb.agir("ignorar_recomendacao", AMIGAO)

    assert r.status == 200
    contrato = yaml.safe_load(CONTRATO_OPENAPI.read_text(encoding="utf-8"))
    assert erros_de_componente(contrato, "AcaoResposta", r.json()) == []
    assert r.json()["card"]["versao_card"] == 4 and r.json()["card"]["estado"] == "decidido"


def test_reenvio_do_mesmo_id_acao_devolve_o_mesmo_corpo(amb: Ambiente) -> None:
    primeira = amb.agir("ignorar_recomendacao", AMIGAO)
    segunda = amb.agir("ignorar_recomendacao", AMIGAO)

    assert (segunda.status, segunda.json()) == (200, primeira.json())
    assert len(amb.montagem.entradas()) == 1


def test_seguir_devolve_rascunho_cadastro_nulo_sem_o_agente_e_sem_oportunidade_no_payload(
    amb: Ambiente,
) -> None:
    r = amb.agir("seguir", MERCADO)
    assert r.status == 200 and r.json()["rascunho_cadastro"] is None

    com_campo = amb.agir(
        "ignorar", MERCADO, n=1, versao=4, payload={"oportunidade_id": "op-cama_mesa_banho-RJ"}
    )
    conferir_erro(com_campo, 400, "REQUISICAO_INVALIDA")


def test_feedback_responde_200_e_nao_sobe_a_versao(amb: Ambiente) -> None:
    r = amb.agir("feedback_nao_util", AMIGAO)

    assert r.status == 200 and r.json()["card"] == exemplo(AMIGAO)
    assert [f.tipo for f in amb.montagem.feedback.itens] == ["nao_util"]


def test_acao_aceita_publica_card_atualizado_na_fonte_de_eventos(amb: Ambiente) -> None:
    r = amb.agir("ignorar_recomendacao", AMIGAO)

    (evento,) = amb.fonte.historico
    assert isinstance(evento, EventoSse)
    assert evento.tipo == "card.atualizado" and evento.seller_id == "seller_001"
    assert evento.dados == {"card": r.json()["card"]}
    assert evento.id.startswith("card-") and evento.id.endswith("-v4")
    assert AMIGAO not in evento.id
    contrato = yaml.safe_load(CONTRATO_OPENAPI.read_text(encoding="utf-8"))
    assert erros_de_componente(contrato, "EventoCardAtualizado", evento.dados) == []


def test_feedback_nao_publica_evento(amb: Ambiente) -> None:
    amb.agir("feedback_util", AMIGAO)
    assert amb.fonte.historico == []


# --------------------------------------------------------------------------- ator humano (23.5)


def test_sem_ator_da_403_acesso_negado_e_nada_muda(amb: Ambiente) -> None:
    r = amb.agir("ignorar_recomendacao", AMIGAO, ator=None)

    corpo = conferir_erro(r, 403, "ACESSO_NEGADO")
    assert corpo["detalhes"] == [{"campo": "ator", "motivo": "ator_ausente_ou_divergente"}]
    assert amb.montagem.card(AMIGAO) == exemplo(AMIGAO)
    assert amb.montagem.entradas() == []


@pytest.mark.parametrize(
    "ator",
    [
        {"usuario_id": "seller:seller_002", "papel": "seller"},
        {"usuario_id": "seller:seller_001", "papel": "administrador"},
    ],
)
def test_ator_diferente_da_identidade_autenticada_da_403(
    amb: Ambiente, ator: dict[str, str]
) -> None:
    conferir_erro(amb.agir("ignorar_recomendacao", AMIGAO, ator=ator), 403, "ACESSO_NEGADO")
    assert amb.montagem.card(AMIGAO) == exemplo(AMIGAO)


def test_administrador_recebe_403_antes_de_a_rota_ler_o_corpo(amb: Ambiente) -> None:
    r = amb.cliente.post(CAMINHO, corpo=b"{nao e json", cabecalhos=ADMIN)
    conferir_erro(r, 403, "ACESSO_NEGADO")


def test_sem_identidade_da_401(amb: Ambiente) -> None:
    r = amb.cliente.post(CAMINHO, json_corpo={}, cabecalhos={})
    conferir_erro(r, 401, "NAO_AUTENTICADO")


def test_card_de_outro_seller_da_o_mesmo_403_de_um_card_inexistente(amb: Ambiente) -> None:
    outro = {"usuario_id": "seller:seller_002", "papel": "seller"}
    de_outro = amb.agir("ignorar_recomendacao", AMIGAO, ator=outro, cabecalhos=SELLER_2)
    inexistente = amb.agir(
        "ignorar_recomendacao", "card-nao-existe", ator=outro, cabecalhos=SELLER_2
    )

    for r in (de_outro, inexistente):
        conferir_erro(r, 403, "ACESSO_NEGADO")
    assert de_outro.json()["mensagem"] == inexistente.json()["mensagem"]
    assert amb.montagem.card(AMIGAO) == exemplo(AMIGAO)


def test_identidade_do_corpo_nao_vale_o_servidor_usa_a_autenticada(amb: Ambiente) -> None:
    amb.agir("ignorar_recomendacao", AMIGAO)
    (entrada,) = amb.montagem.entradas()
    assert entrada.decisao_humana["usuario_id"] == "seller:seller_001"


# --------------------------------------------------------------------------- erros do Serviço


def test_versao_desatualizada_da_409_com_o_card_atual(amb: Ambiente) -> None:
    corpo = conferir_erro(
        amb.agir("ignorar_recomendacao", AMIGAO, versao=2), 409, "CONFLITO_VERSAO"
    )

    assert corpo["detalhes"][0]["card_atual"] == exemplo(AMIGAO)
    assert amb.montagem.card(AMIGAO) == exemplo(AMIGAO)


def test_acao_fora_de_acoes_permitidas_da_422_e_nunca_altera_o_card(amb: Ambiente) -> None:
    r = amb.agir("aprovar", AMIGAO)

    conferir_erro(r, 422, "ACAO_NAO_PERMITIDA")
    assert amb.montagem.card(AMIGAO) == exemplo(AMIGAO)
    assert amb.fonte.historico == []


def test_id_acao_reutilizado_com_outro_conteudo_da_422_com_o_motivo(amb: Ambiente) -> None:
    amb.agir("ignorar_recomendacao", AMIGAO)
    r = amb.agir("ajustar_preco", AMIGAO, payload={"preco": "10.00"})

    corpo = conferir_erro(r, 422, "ACAO_NAO_PERMITIDA")
    assert corpo["detalhes"] == [{"campo": "id_acao", "motivo": "id_acao_reutilizado"}]


def test_texto_editado_reprovado_da_422_com_checks_e_sem_o_texto(amb: Ambiente) -> None:
    r = amb.agir("editar", REVIEW, payload={"texto_editado": f"Escreva para {EMAIL}."})

    corpo = conferir_erro(r, 422, "VALIDACAO_TEXTO")
    assert corpo["detalhes"] and EMAIL not in json.dumps(corpo)
    assert amb.montagem.card(REVIEW) == exemplo(REVIEW)


def test_texto_editado_valido_e_gravado_no_card(amb: Ambiente) -> None:
    r = amb.agir("editar", REVIEW, payload={"texto_editado": TEXTO_BOM})

    assert r.status == 200
    assert r.json()["card"]["corpo"]["rascunho"]["resposta"] == TEXTO_BOM


def test_sem_servico_instalado_da_500_erro_interno() -> None:
    app = criar_app(
        ambiente="demo",
        auth_modo="simulado",
        log=LogEstruturado(RepositorioLogEmMemoria()),
        sellers_demo=["seller_001"],
    )
    r = ClienteAsgi(app).post(
        CAMINHO,
        json_corpo={"id_acao": UUIDS[0], "tipo": "feedback_util", "card_id": "c", "versao_card": 1},
        cabecalhos=SELLER_1,
    )
    conferir_erro(r, 500, "ERRO_INTERNO")


# --------------------------------------------------------------------------- forma do corpo (400)


@pytest.mark.parametrize(
    "ajuste",
    [
        {"tipo": "cancelar_preco_sugerido"},
        {"tipo": "opt_out"},
        {"tipo": "enviar"},
        {"id_acao": "nao-e-uuid"},
        {"versao_card": 0},
        {"versao_card": "3"},
        {"card_id": ""},
        {"payload": {"preco": "10,5"}},
        {"payload": {"campo_novo": 1}},
        {"campo_extra": True},
    ],
)
def test_corpo_fora_do_contrato_da_400_sem_repetir_o_valor(
    amb: Ambiente, ajuste: dict[str, Any]
) -> None:
    corpo = {
        "id_acao": UUIDS[0],
        "tipo": "ignorar_recomendacao",
        "card_id": AMIGAO,
        "versao_card": 3,
        "payload": {},
        "ator": ATOR,
        **ajuste,
    }
    r = amb.cliente.post(CAMINHO, json_corpo=corpo, cabecalhos=SELLER_1)

    resposta = conferir_erro(r, 400, "REQUISICAO_INVALIDA")
    assert all(set(d) == {"campo", "motivo"} for d in resposta["detalhes"])
    assert "10,5" not in json.dumps(resposta) and "nao-e-uuid" not in json.dumps(resposta)
    assert amb.montagem.card(AMIGAO) == exemplo(AMIGAO)


def test_json_invalido_da_400(amb: Ambiente) -> None:
    r = amb.cliente.post(
        CAMINHO, corpo=b"{nao e json", cabecalhos={**SELLER_1, "Content-Type": "application/json"}
    )
    corpo = conferir_erro(r, 400, "REQUISICAO_INVALIDA")
    assert corpo["detalhes"] == [{"campo": "corpo", "motivo": "json_invalido"}]


def test_payload_que_nao_serve_a_acao_da_400_com_campo_e_motivo(amb: Ambiente) -> None:
    r = amb.agir("ajustar_preco", AMIGAO)
    corpo = conferir_erro(r, 400, "REQUISICAO_INVALIDA")
    assert corpo["detalhes"] == [{"campo": "payload.preco", "motivo": "obrigatorio"}]


# --------------------------------------------------------------------------- contrato


def test_a_rota_esta_no_openapi_e_nao_ha_rota_de_envio_nem_de_lote(amb: Ambiente) -> None:
    contrato = yaml.safe_load(CONTRATO_OPENAPI.read_text(encoding="utf-8"))
    assert contrato["paths"]["/v1/acoes"]["post"]["operationId"] == "registrar_acao"

    for caminho in ("/v1/acoes/lote", "/v1/acoes/enviar", "/v1/acoes/envio", "/v1/envios"):
        assert amb.cliente.post(caminho, json_corpo={"a": 1}, cabecalhos=SELLER_1).status == 404


# --------------------------------------------------------------------------- tamanho (achado 35)
def test_texto_editado_acima_do_limite_da_422_sem_repetir_o_texto(amb: Ambiente) -> None:
    texto = "segredo-do-seller " * 120  # 2160 caracteres, acima do padrão de 2000
    r = amb.agir("editar", REVIEW, n=1, payload={"texto_editado": texto})
    corpo = conferir_erro(r, 422, "REQUISICAO_INVALIDA")
    assert corpo["detalhes"] == [
        {"campo": "payload.texto_editado", "motivo": "texto_grande_demais"}
    ]
    assert "segredo-do-seller" not in json.dumps(corpo)
    assert amb.montagem.entradas() == []


def test_texto_editado_no_limite_passa_pela_checagem_de_tamanho(amb: Ambiente) -> None:
    r = amb.agir("editar", REVIEW, n=1, payload={"texto_editado": "a" * 2000})
    assert r.json().get("codigo") != "REQUISICAO_INVALIDA"


def test_corpo_acima_do_limite_da_422_antes_de_interpretar_o_json(amb: Ambiente) -> None:
    r = amb.agir("editar", REVIEW, n=1, payload={"texto_editado": "b" * 20_000})
    corpo = conferir_erro(r, 422, "REQUISICAO_INVALIDA")
    assert corpo["detalhes"] == [{"campo": "corpo", "motivo": "corpo_grande_demais"}]
    assert "bbbb" not in json.dumps(corpo)


def test_limites_de_tamanho_vem_da_configuracao_vigente() -> None:
    from tests.api.apoio_configuracao import configuracao_viva, global_com

    viva = configuracao_viva()
    viva.aplicar(
        "global",
        global_com(viva, limites_requisicao={"max_texto_editado": 10, "max_corpo_bytes": 16384}),
        "admin-demo",
    )
    assert viva.vigente().limites_requisicao() == (10, 16384)
    montagem = montar()
    app = criar_app(
        ambiente="demo",
        auth_modo="simulado",
        log=LogEstruturado(
            RepositorioLogEmMemoria(), relogio=lambda: datetime(2018, 8, 20, tzinfo=UTC)
        ),
        sellers_demo=["seller_001"],
        servico_acoes=montagem.servico,
        configuracao=viva,
    )
    corpo = {
        "id_acao": UUIDS[1],
        "tipo": "editar",
        "card_id": REVIEW,
        "versao_card": 3,
        "payload": {"texto_editado": "a" * 11},
        "ator": ATOR,
    }
    r = ClienteAsgi(app).post(CAMINHO, json_corpo=corpo, cabecalhos=SELLER_1)
    assert (r.status, r.json()["codigo"]) == (422, "REQUISICAO_INVALIDA")
