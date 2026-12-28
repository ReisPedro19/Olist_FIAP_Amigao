"""Serviço de Cards de ``GET /v1/cards`` e ``GET /v1/cards/{card_id}`` (FUM-1; Req 46.1, 46.4,
46.6, 41.12; R-15). Sem rede, sem relógio e sem dados reais."""

from __future__ import annotations

import copy
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from olist.api.montador_card import violacoes_do_card
from olist.nucleo.acoes import RepositorioCardsEmMemoria
from olist.nucleo.cards import CardInvalido, CardNaoEncontrado, ServicoCards
from olist.nucleo.casos import CursorInvalido
from tests.nucleo.apoio_acoes import AMIGAO, MERCADO, REVIEW_ESCALADO, exemplo

SELLER = "seller_001"
OUTRO = "seller_002"


def _card(n: int, *, seller_id: str = SELLER, base: str = AMIGAO) -> dict[str, Any]:
    card = exemplo(base)
    card.update(card_id=f"card-{n:04d}", seller_id=seller_id)
    return card


def _servico(cards: list[dict[str, Any]], invalidos: frozenset[str] = frozenset()) -> ServicoCards:
    return ServicoCards(
        repositorio=RepositorioCardsEmMemoria(cards),
        card_valido=lambda c: c["card_id"] not in invalidos and not violacoes_do_card(c),
        seller_existe=lambda s: s in {SELLER, OUTRO},
    )


def _todas_as_paginas(servico: ServicoCards, limite: int, **filtros: Any) -> list[dict[str, Any]]:
    itens: list[dict[str, Any]] = []
    cursor = None
    while True:
        pagina = servico.listar(seller_id=SELLER, limite=limite, cursor=cursor, **filtros)
        itens += pagina.itens
        if pagina.proximo_cursor is None:
            return itens
        cursor = pagina.proximo_cursor


def test_lista_do_mais_novo_ao_mais_antigo_e_versao_nova_nao_volta_ao_topo() -> None:
    repo = RepositorioCardsEmMemoria([_card(1), _card(2), _card(3)])
    servico = ServicoCards(repositorio=repo, card_valido=lambda _c: True, seller_existe=bool)
    nova_versao = {**_card(1), "versao_card": 9}
    repo.salvar(nova_versao)
    pagina = servico.listar(seller_id=SELLER)
    assert [c["card_id"] for c in pagina.itens] == ["card-0003", "card-0002", "card-0001"]
    assert pagina.itens[2]["versao_card"] == 9
    assert pagina.total == 3 and pagina.proximo_cursor is None


def test_filtra_por_agente_e_so_lista_o_seller_pedido() -> None:
    servico = _servico([_card(1), _card(2, base=MERCADO), _card(3, seller_id=OUTRO)])
    assert [c["card_id"] for c in servico.listar(seller_id=SELLER, agente="mercado").itens] == [
        "card-0002"
    ]
    assert [c["card_id"] for c in servico.listar(seller_id=OUTRO).itens] == ["card-0003"]


def test_seller_fora_da_carga_e_cursor_estranho_sao_recusados() -> None:
    servico = _servico([_card(1)])
    with pytest.raises(CardNaoEncontrado):
        servico.listar(seller_id="seller_999")
    for cursor in ("lixo", "W10", "WyJhIiwiYiJd"):  # base64 inválido, lista vazia, tipos errados
        with pytest.raises(CursorInvalido):
            servico.listar(seller_id=SELLER, cursor=cursor)


def test_detalhe_de_outro_seller_e_inexistente_dao_o_mesmo_erro_e_o_admin_le_qualquer() -> None:
    servico = _servico([_card(1, seller_id=OUTRO)])
    for card_id in ("card-0001", "card-9999"):
        with pytest.raises(CardNaoEncontrado):
            servico.obter(card_id=card_id, seller_id=SELLER)
    assert servico.obter(card_id="card-0001", seller_id=None)["seller_id"] == OUTRO


def test_caso_escalado_sai_sem_rascunho_e_o_repositorio_nao_muda() -> None:
    escalado = exemplo(REVIEW_ESCALADO)
    escalado["corpo"]["rascunho"] = {"resposta": "não deveria sair"}
    repo = RepositorioCardsEmMemoria([escalado])
    servico = ServicoCards(repositorio=repo, card_valido=lambda _c: True, seller_existe=bool)
    assert "rascunho" not in servico.obter(card_id=REVIEW_ESCALADO, seller_id=SELLER)["corpo"]
    assert "rascunho" not in servico.listar(seller_id=SELLER).itens[0]["corpo"]
    guardado = repo.obter(REVIEW_ESCALADO)
    assert guardado is not None and "rascunho" in guardado["corpo"]


def test_a_saida_e_copia() -> None:
    repo = RepositorioCardsEmMemoria([_card(1)])
    servico = ServicoCards(repositorio=repo, card_valido=lambda _c: True, seller_existe=bool)
    servico.obter(card_id="card-0001", seller_id=SELLER)["corpo"]["mexido"] = True
    servico.listar(seller_id=SELLER).itens[0]["corpo"]["mexido"] = True
    guardado = repo.obter("card-0001")
    assert guardado is not None and "mexido" not in guardado["corpo"]


@settings(max_examples=100, deadline=None)
@given(
    quantos=st.integers(min_value=0, max_value=25),
    limite=st.integers(min_value=1, max_value=7),
    invalidos=st.sets(st.integers(min_value=1, max_value=25), max_size=6),
    regravados=st.lists(st.integers(min_value=1, max_value=25), max_size=6),
)
def test_property_45_so_sai_card_valido_e_a_paginacao_cobre_a_ordem_inteira(
    quantos: int, limite: int, invalidos: set[int], regravados: list[int]
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 45: Esquema_Card e erros padronizados.

    Para qualquer conjunto de Cards, a lista só entrega os que passam na validação e o detalhe do
    recusado levanta ``CardInvalido``. As páginas, lidas em sequência, dão a ordem do contrato
    (mais novo primeiro), sem repetir nem pular, mesmo com versões novas gravadas depois."""
    cards = [_card(n) for n in range(1, quantos + 1)]
    recusados = frozenset(f"card-{n:04d}" for n in invalidos)
    repo = RepositorioCardsEmMemoria(cards)
    for n in regravados:
        if n <= quantos:
            repo.salvar({**copy.deepcopy(cards[n - 1]), "versao_card": 7})
    servico = ServicoCards(
        repositorio=repo,
        card_valido=lambda c: c["card_id"] not in recusados and not violacoes_do_card(c),
        seller_existe=lambda s: s == SELLER,
    )
    lidos = [c["card_id"] for c in _todas_as_paginas(servico, limite)]
    esperados = [f"card-{n:04d}" for n in range(quantos, 0, -1)]
    assert lidos == [c for c in esperados if c not in recusados]
    assert servico.listar(seller_id=SELLER, limite=limite).total == quantos
    for card_id in recusados & set(esperados):
        with pytest.raises(CardInvalido):
            servico.obter(card_id=card_id, seller_id=SELLER)
