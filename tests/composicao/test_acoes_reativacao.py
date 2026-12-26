"""S6 da Reativação ligado ao ``editar`` de ``POST /v1/acoes`` (tarefa 20.2; Req 43.10, 19.8,
19.9; R-13; ADR-008).

O Card ``reativacao_mensagem`` ainda não é montado em ``main`` (20.3 e 20.4), então os testes usam
o Card de exemplo ``card-reativacao-0001`` do Esquema_Card 1.1 (``contratos/esquema_card/
card.json``). O validador vem de ``montar_validador_texto`` e o Serviço, de
``montar_servico_acoes``, os dois da raiz de composição. O 422 ``VALIDACAO_TEXTO`` é conferido
pela aplicação ASGI, com o erro padronizado. Sem rede, sem credenciais e sem data atual.
"""

from __future__ import annotations

import copy
from datetime import UTC, datetime
from typing import Any

import pytest

from olist.agentes.reviews.s7_validador import ConfigValidadorReview
from olist.api.app import criar_app
from olist.composicao.acoes import (
    montar_config_validador_mensagem,
    montar_servico_acoes,
    montar_validador_texto,
)
from olist.composicao.reviews import montar_sinteticos
from olist.nucleo.acoes import ErroAcao, PedidoAcao, RepositorioCardsEmMemoria
from olist.nucleo.estados_card import PayloadAcao
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.api.ambiente_acoes import ATOR_SELLER, CABECALHOS_SELLER, CAMINHO, SELLER
from tests.api.cliente_asgi import ClienteAsgi
from tests.api.contratos import erros_de_esquema
from tests.nucleo.apoio_acoes import REATIVACAO, UUIDS, exemplo

INSTANTE = datetime(2018, 8, 20, 15, 30, tzinfo=UTC)
CONFIG_REVIEW = ConfigValidadorReview()
CONFIG_S6 = montar_config_validador_mensagem(montar_sinteticos().termos)
VALIDAR: Any = montar_validador_texto(CONFIG_REVIEW, CONFIG_S6)
LIMPO = "Olá, você tem um cupom de desconto para usar na sua próxima compra de cama, mesa e banho."
COM_PII = LIMPO + " Fale comigo em ana@exemplo.com."


def _card(piso: float | None = None) -> dict[str, Any]:
    """Card de exemplo. ``piso`` acerta a Alçada do exemplo à D-A2 (valor igual ao piso)."""
    card = exemplo(REATIVACAO)
    if piso is not None:
        card["corpo"]["oferta"]["cupom"].update({"valor_pct": piso, "piso": piso})
    return card


# ----------------------------------------------------------------------------- por tipo_card
def test_texto_limpo_editado_e_aprovado() -> None:
    resultado = VALIDAR(tipo_card="reativacao_mensagem", texto=LIMPO, card=_card())
    assert (resultado.valida, resultado.checks) == (True, ())


@pytest.mark.parametrize(
    ("texto", "checks"),
    [
        (COM_PII, ("pii", "url_nao_autorizada")),
        (LIMPO.replace("cupom de", "cupom de 10% de"), ("cupom_divergente",)),
        (LIMPO.replace("cupom de", "cupom de 20% de"), ("acima_do_teto",)),
        (LIMPO + " Garantimos que você vai voltar a comprar.", ("promessa_proibida",)),
        (LIMPO.replace("cama, mesa e banho", "<falta_categoria>"), ("variavel_ausente",)),
        ("a" * 301, ("excede_300",)),
    ],
)
def test_texto_editado_reprovado_pelo_s6(texto: str, checks: tuple[str, ...]) -> None:
    resultado = VALIDAR(tipo_card="reativacao_mensagem", texto=texto, card=_card())
    assert (resultado.valida, resultado.checks) == (False, checks)


def test_o_exemplo_do_esquema_card_diverge_da_d_a2() -> None:
    """O exemplo tem cupom de 10% com piso 5: pela D-A2 o texto do exemplo não passaria no S6.
    Com a Alçada acertada (piso igual ao valor), o mesmo texto passa."""
    texto = _card()["corpo"]["mensagem"]["texto"]
    reprovado = VALIDAR(tipo_card="reativacao_mensagem", texto=texto, card=_card())
    aprovado = VALIDAR(tipo_card="reativacao_mensagem", texto=texto, card=_card(piso=10))
    assert reprovado.checks == ("cupom_divergente",)
    assert aprovado.checks == ()


def test_o_reviews_continua_no_s7() -> None:
    resultado = VALIDAR(
        tipo_card="review_caso",
        texto="Olá, estamos acompanhando o seu pedido com atenção.",
        card={"tipo": "review_caso", "corpo": {}},
    )
    assert (resultado.valida, resultado.checks) == (True, ())


@pytest.mark.parametrize("tipo_card", ["amigao", "mercado_oportunidade"])
def test_tipo_sem_validador_falha_fechado(tipo_card: str) -> None:
    with pytest.raises(LookupError):
        VALIDAR(tipo_card=tipo_card, texto=LIMPO, card={"tipo": tipo_card, "corpo": {}})


def test_reativacao_sem_configuracao_do_s6_falha_fechado() -> None:
    validar: Any = montar_validador_texto(CONFIG_REVIEW)
    with pytest.raises(LookupError):
        validar(tipo_card="reativacao_mensagem", texto=LIMPO, card=_card())


# ----------------------------------------------------------------------------- Serviço de Ações
def _servico(card: dict[str, Any]) -> tuple[Any, RepositorioCardsEmMemoria]:
    cards = RepositorioCardsEmMemoria([card])
    servico = montar_servico_acoes(
        log=LogEstruturado(RepositorioLogEmMemoria(), relogio=lambda: INSTANTE),
        repositorio_cards=cards,
        correlacao=lambda: "c-20-2",
        instante=lambda: INSTANTE,
        validador_texto=VALIDAR,
    )
    return servico, cards


def _editar(texto: str, versao: int = 3, n: int = 0) -> PedidoAcao:
    return PedidoAcao(
        id_acao=UUIDS[n],
        tipo="editar",
        card_id=REATIVACAO,
        versao_card=versao,
        payload=PayloadAcao(texto_editado=texto),
        usuario_id=f"seller:{SELLER}",
        seller_id=SELLER,
        correlacao="c-20-2",
    )


def test_editar_com_pii_e_recusado_e_o_card_fica_na_versao_anterior() -> None:
    card = _card()
    servico, cards = _servico(copy.deepcopy(card))
    with pytest.raises(ErroAcao) as erro:
        servico.registrar(_editar(COM_PII))
    assert erro.value.codigo.value == "VALIDACAO_TEXTO"
    assert [d["motivo"] for d in erro.value.detalhes] == ["pii", "url_nao_autorizada"]
    assert "ana@" not in repr(erro.value.detalhes) + erro.value.mensagem
    assert cards.obter(REATIVACAO) == card


def test_editar_com_texto_limpo_grava_a_nova_versao() -> None:
    servico, cards = _servico(_card())
    servico.registrar(_editar(LIMPO))
    novo = cards.obter(REATIVACAO)
    assert novo is not None
    assert novo["versao_card"] == 4
    assert novo["corpo"]["mensagem"]["texto"] == LIMPO
    assert novo["corpo"]["mensagem"]["versao"] == 2
    assert novo["corpo"]["validacao"] == {"valida": True, "motivo": None}


# ----------------------------------------------------------------------------- HTTP 422
def test_post_acoes_editar_com_pii_responde_422_validacao_texto() -> None:
    app = criar_app(
        ambiente="demo",
        auth_modo="simulado",
        log=LogEstruturado(RepositorioLogEmMemoria(), relogio=lambda: INSTANTE),
        sellers_demo=[SELLER],
    )
    card = _card()
    servico, cards = _servico(copy.deepcopy(card))
    app.state.servico_acoes = servico
    resposta = ClienteAsgi(app).post(
        CAMINHO,
        json_corpo={
            "id_acao": UUIDS[1],
            "tipo": "editar",
            "card_id": REATIVACAO,
            "versao_card": 3,
            "payload": {"texto_editado": COM_PII},
            "ator": dict(ATOR_SELLER),
        },
        cabecalhos=CABECALHOS_SELLER,
    )
    assert resposta.status == 422
    corpo = resposta.json()
    assert erros_de_esquema("erro.json", corpo) == []
    assert corpo["codigo"] == "VALIDACAO_TEXTO"
    assert [d["motivo"] for d in corpo["detalhes"]] == ["pii", "url_nao_autorizada"]
    assert "ana@" not in resposta.corpo.decode("utf-8")
    assert cards.obter(REATIVACAO) == card
