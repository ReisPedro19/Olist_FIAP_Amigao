"""Apoio à Property 67 (tarefa 21.3): destaques da tela Início (Req 48.8).

O teste consolidado da Property 67 é ``tests/propriedades/test_ordenacao.py`` (tarefa 21.6), que
cobre também a caixa de entrada e a fila da Reativação. O teste da Property 53 que estava aqui foi
levado, inteiro, para ``tests/propriedades/test_indicadores.py`` (tarefa 21.6), com geradores e
oráculo em ``tests/geradores/indicadores.py``. Sem rede, sem credenciais e sem data atual.

**Oráculo independente.** ``_nivel_oraculo`` e ``_chave_oraculo`` refazem a ordem do critério 48.8
sem importar a produção.
"""

from __future__ import annotations

import copy
import random
from collections.abc import Sequence
from typing import Any

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from olist.api.rotas.indicadores import montar_inicio, ordenar_destaques
from tests.api.apoio_indicadores import REF as REF_EXEMPLO
from tests.api.apoio_indicadores import SELLER, TODOS, cards_de_exemplo

SEM_LENTIDAO = [HealthCheck.too_slow, HealthCheck.data_too_large]


# --------------------------------------------------------------------------- Property 67


PESO_SEVERIDADE = {"alta": 0, "media": 1, "baixa": 2}


def _escalado_oraculo(card: dict[str, Any]) -> bool:
    return card["corpo"]["status"] == "escalado" or card["corpo"]["escalonamento"]["escalado"]


def _nivel_oraculo(card: dict[str, Any]) -> int | None:
    if card["tipo"] == "review_caso":
        if _escalado_oraculo(card):
            return 0
        aberto = card["corpo"]["status"] in ("aberto", "em_tratamento")
        alta = card["corpo"]["classificacao"]["severidade"] == "alta"
        return 1 if aberto and alta else None
    if card["tipo"] == "reativacao_mensagem":
        return 2 if card["estado"] == "sugerida" else None
    if card["tipo"] == "mercado_oportunidade":
        return 3 if card["estado"] == "nova" else None
    return None


def _chave_oraculo(card: dict[str, Any]) -> tuple[Any, ...]:
    corpo = card["corpo"]
    if card["tipo"] == "review_caso":
        origem: tuple[Any, ...] = (
            PESO_SEVERIDADE[corpo["classificacao"]["severidade"]],
            -corpo["tempos"]["aberto_ha_dias"],
            corpo["tempos"]["aberto_em"],
            corpo["caso_id"],
        )
    elif card["tipo"] == "reativacao_mensagem":
        origem = (-corpo["segmento"]["score_propensao"], corpo["cliente_pseudo"])
    else:
        origem = (corpo["posicao_ranking"],)
    return (_nivel_oraculo(card), origem, card["card_id"])


BASES = {c["card_id"]: c for c in cards_de_exemplo()}


@st.composite
def cards_inicio(draw: st.DrawFn) -> list[dict[str, Any]]:
    """Variantes válidas dos Cards do exemplo: severidade, idade, escalonamento, score e posição."""
    cards = []
    for i in range(draw(st.integers(0, 12))):
        base = draw(
            st.sampled_from(
                [
                    "card-amigao-0001",
                    "card-review-0001",
                    "card-review-0002",
                    "card-mercado-0001",
                    "card-reativacao-0001",
                ]
            )
        )
        card = copy.deepcopy(BASES[base])
        card["card_id"] = f"card-{i:02d}"
        corpo = card["corpo"]
        if card["tipo"] == "review_caso":
            corpo["caso_id"] = f"caso-{draw(st.integers(0, 3))}"
            corpo["classificacao"]["severidade"] = draw(st.sampled_from(["alta", "media", "baixa"]))
            corpo["tempos"]["aberto_ha_dias"] = draw(st.integers(0, 3))
            if base == "card-review-0001" and draw(st.booleans()):
                corpo["escalonamento"] = {
                    "escalado": True,
                    "motivo": "tom_severo",
                    "juridico": False,
                }
        elif card["tipo"] == "reativacao_mensagem":
            corpo["segmento"]["score_propensao"] = draw(st.sampled_from([0.0, 0.25, 0.5, 1.0]))
        elif card["tipo"] == "mercado_oportunidade":
            corpo["posicao_ranking"] = draw(st.integers(1, 5))
        cards.append(card)
    return cards


# Apoio à Property 67 (teste em propriedades/test_ordenacao.py): Ordenação da caixa de entrada, da
# fila e dos destaques
@settings(max_examples=200, deadline=None, suppress_health_check=SEM_LENTIDAO)
@given(cards=cards_inicio(), semente=st.randoms(use_true_random=False))
def test_property_67_destaques_do_inicio_na_ordem_de_niveis(
    cards: list[dict[str, Any]], semente: random.Random
) -> None:
    """Para qualquer conjunto de itens, os destaques do Início seguem a ordem de níveis do critério
    48.8 (caso escalado, caso de severidade alta, mensagem a aprovar, oportunidade nova) e, dentro
    do nível, a ordem da lista de origem. A ordenação é estável e determinística para a mesma
    entrada, em qualquer ordem de chegada, e a tela Início entrega os três primeiros."""
    destaques = ordenar_destaques(cards)
    esperados = sorted((c for c in cards if _nivel_oraculo(c) is not None), key=_chave_oraculo)
    assert [c["card_id"] for _, c in destaques] == [c["card_id"] for c in esperados]
    assert [n for n, _ in destaques] == [_nivel_oraculo(c) for c in esperados]
    embaralhados = list(cards)
    semente.shuffle(embaralhados)
    assert [c["card_id"] for _, c in ordenar_destaques(embaralhados)] == [
        c["card_id"] for _, c in destaques
    ]
    por_agente: dict[str, list[dict[str, Any]]] = {a: [] for a in TODOS}
    for card in embaralhados:
        por_agente[card["agente"]].append(card)
    inicio = montar_inicio(SELLER, REF_EXEMPLO, por_agente, dict.fromkeys(TODOS, True), True)
    assert [p["card_id"] for p in inicio["prioridades"]] == [c["card_id"] for c in esperados[:3]]
    severidades = [p["severidade"] for p in inicio["prioridades"]]
    assert severidades == [
        ("alta", "alta", "media", "baixa")[_nivel_oraculo(c) or 0] for c in esperados[:3]
    ]


def test_oraculo_de_niveis_cobre_o_exemplo() -> None:
    """Âncora do oráculo: o exemplo tem um caso escalado, uma mensagem e cinco oportunidades novas;
    os dois casos abertos são de severidade média e não são destaque."""
    cards: Sequence[dict[str, Any]] = cards_de_exemplo()
    niveis = sorted(n for c in cards if (n := _nivel_oraculo(c)) is not None)
    assert niveis == [0, 2, 3, 3, 3, 3, 3]
