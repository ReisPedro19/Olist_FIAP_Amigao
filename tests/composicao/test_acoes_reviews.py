"""Adaptadores do Reviews na raiz de composição (tarefa 17.4; #324; ADR-008).

O efeito do Reviews é copiado para a porta ``EfeitoAcao`` por um adaptador tipado, sem
``getattr``: ``recusa`` é campo explícito de ``EfeitoDoReview``. O validador do texto editado liga o
S7 ao ``ValidadorTexto`` do Serviço de Ações. Sem rede e sem data atual.
"""

from __future__ import annotations

from typing import Any

import pytest

from olist.agentes.amigao.acoes import EfeitoDoAmigao
from olist.agentes.reviews.acoes import MOTIVO_CONTATO_BLOQUEADO, EfeitoDoReview
from olist.agentes.reviews.s7_validador import ConfigValidadorReview
from olist.composicao.acoes import (
    montar_efeito_acao,
    montar_efeito_reviews,
    montar_efeitos_reviews,
    montar_validador_texto,
)
from olist.nucleo.acoes import ContextoEfeito
from olist.nucleo.estados_card import PayloadAcao

CONTEXTO = ContextoEfeito(
    card={"tipo": "review_caso", "corpo": {}},
    acao="aprovar",
    payload=PayloadAcao(),
    usuario_id="seller:s1",
    seller_id="s1",
    correlacao="c-1",
)


def test_o_adaptador_do_reviews_copia_a_recusa_e_o_detalhe_do_log() -> None:
    efeito = montar_efeito_reviews(
        lambda _c: EfeitoDoReview(
            detalhes_log={"contato_bloqueio": "opt_out"}, recusa=MOTIVO_CONTATO_BLOQUEADO
        )
    )
    resultado = efeito(CONTEXTO)
    assert resultado.recusa == MOTIVO_CONTATO_BLOQUEADO
    assert resultado.detalhes_log == {"contato_bloqueio": "opt_out"}


def test_o_adaptador_do_reviews_sem_recusa_deixa_a_recusa_nula() -> None:
    efeito = montar_efeito_reviews(lambda _c: EfeitoDoReview(detalhes_log={"tratamento": "ok"}))
    assert efeito(CONTEXTO).recusa is None


def test_o_adaptador_do_amigao_so_leva_o_detalhe_do_log() -> None:
    efeito = montar_efeito_acao(lambda _c: EfeitoDoAmigao(detalhes_log={"preco_final": "10.00"}))
    resultado = efeito(CONTEXTO)
    assert resultado.detalhes_log == {"preco_final": "10.00"}
    assert resultado.recusa is None


def test_os_efeitos_do_reviews_mantem_os_tipos_de_acao() -> None:
    efeitos = montar_efeitos_reviews(
        {
            "aprovar": lambda _c: EfeitoDoReview(detalhes_log={}),
            "editar": lambda _c: EfeitoDoReview({}),
        }
    )
    assert set(efeitos) == {"aprovar", "editar"}


CONFIG = ConfigValidadorReview.de_listas(
    termos_proibidos=["garantia de recompra"], termos_agressivos=["absurdo"]
)


@pytest.mark.parametrize(
    ("texto", "valida", "checks"),
    [
        ("Olá, estamos acompanhando o seu pedido com atenção.", True, ()),
        ("Isso é um absurdo, mas vamos resolver o seu pedido.", False, ("tom_agressivo",)),
        ("Temos garantia de recompra para o seu pedido.", False, ("termo_proibido",)),
    ],
)
def test_o_validador_do_texto_editado_usa_o_s7_do_reviews(
    texto: str, valida: bool, checks: tuple[str, ...]
) -> None:
    resultado = montar_validador_texto(CONFIG)(
        tipo_card="review_caso", texto=texto, card=CARD_DO_CASO
    )
    assert (resultado.valida, resultado.checks) == (valida, checks)


def test_tipo_de_card_sem_validador_falha_fechado() -> None:
    validar: Any = montar_validador_texto(CONFIG)
    with pytest.raises(LookupError):
        validar(
            tipo_card="reativacao_mensagem",
            texto="Olá, tudo bem com você hoje.",
            card={"tipo": "reativacao_mensagem", "corpo": {}},
        )


# ----------------------------------------------------- order_id do caso no texto editado (R-13)
ORDER_ID_DO_CASO = "9f8e7d6c5b4a39281706f5e4d3c2b1a0"
OUTRO_ORDER_ID = "aaaaaaaabbbbbbbbccccccccdddddddd"
CARD_DO_CASO: dict[str, Any] = {"tipo": "review_caso", "corpo": {"order_id": ORDER_ID_DO_CASO}}


def _texto_com_pedido(order_id: str) -> str:
    # Texto longo o bastante para os 32 hexadecimais não passarem do limite de não alfabéticos.
    return (
        "Olá, sentimos muito pelo atraso na entrega. Estamos acompanhando de perto o seu pedido "
        f"{order_id} junto com a transportadora e vamos avisar assim que houver novidade."
    )


def test_editar_mantendo_o_order_id_do_caso_e_aprovado() -> None:
    resultado = montar_validador_texto(CONFIG)(
        tipo_card="review_caso", texto=_texto_com_pedido(ORDER_ID_DO_CASO), card=CARD_DO_CASO
    )
    assert (resultado.valida, resultado.checks) == (True, ())


def test_editar_com_outro_order_id_e_reprovado_por_vazamento_pii() -> None:
    resultado = montar_validador_texto(CONFIG)(
        tipo_card="review_caso", texto=_texto_com_pedido(OUTRO_ORDER_ID), card=CARD_DO_CASO
    )
    assert resultado.valida is False
    assert "vazamento_pii" in resultado.checks


@pytest.mark.parametrize(
    "card",
    [
        {"tipo": "review_caso", "corpo": {}},
        {"tipo": "review_caso"},
        {"tipo": "review_caso", "corpo": {"order_id": ""}},
        {"tipo": "review_caso", "corpo": {"order_id": 123}},
    ],
)
def test_card_sem_order_id_falha_fechado_e_reprova_qualquer_id(card: dict[str, Any]) -> None:
    resultado = montar_validador_texto(CONFIG)(
        tipo_card="review_caso", texto=_texto_com_pedido(ORDER_ID_DO_CASO), card=card
    )
    assert resultado.valida is False
    assert "vazamento_pii" in resultado.checks
