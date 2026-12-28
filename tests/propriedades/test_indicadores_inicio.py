"""Testes de propriedade da tarefa 21.3: parte da Property 53 (indicadores de negócio medidos por
``v_indicadores``) e parte da Property 67 (destaques da tela Início).

Requisitos 25.1, 25.2, 25.6, 25.8, 25.18 e 48.8. Cada teste tem no mínimo 100 exemplos e o
comentário ``Feature:`` com o texto do design. A cobertura completa das duas Properties (linhas de
base de ``v_linhas_base``, caixa de entrada e fila) é da tarefa 21.6 (``qa-testes``). Sem rede, sem
credenciais e sem data atual: a Data_Referencia é sorteada.

**Oráculo independente.** ``_oraculo`` recalcula em Python puro, a partir dos pedidos, notas e
casos sorteados, a recompra, a receita recorrente, a nota média dos atrasados e as avaliações
baixas sem tratamento, com o corte do período e sem corte (linha de base). ``_nivel_oraculo`` e
``_chave_oraculo`` refazem a ordem do critério 48.8 sem importar a produção.
"""

from __future__ import annotations

import calendar
import copy
import random
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from fractions import Fraction
from typing import Any

import duckdb
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from olist.api.rotas.indicadores import montar_inicio, ordenar_destaques
from olist.dados.estado import preparar_estado
from olist.dados.indicadores import indicadores
from tests.api.apoio_indicadores import REF as REF_EXEMPLO
from tests.api.apoio_indicadores import SELLER, TODOS, cards_de_exemplo
from tests.dados.test_indicadores import VISOES

SEM_LENTIDAO = [HealthCheck.too_slow, HealthCheck.data_too_large]
CHAVE_ID = "0123456789ab"
INICIO = date(2018, 1, 1)


def _pseudo(i: int) -> str:
    return f"cp1_{i:032x}"


def _order(i: int) -> str:
    return f"{i:032x}"


@dataclass(frozen=True)
class Pedido:
    order: int
    cliente: int
    comprado: datetime
    pago_centavos: int
    entregue: datetime | None
    estimado: datetime


@dataclass(frozen=True)
class Nota:
    order: int
    nota: int
    criada: datetime


@dataclass(frozen=True)
class Caso:
    id_: str
    order: int
    aberto: datetime
    resposta: datetime | None


@dataclass(frozen=True)
class Cenario:
    pedidos: tuple[Pedido, ...]
    notas: tuple[Nota, ...]
    casos: tuple[Caso, ...]
    ref: date
    mes: date
    minimo: int


def _instante(dias: int, hora: int) -> datetime:
    return datetime.combine(INICIO + timedelta(days=dias), datetime.min.time()) + timedelta(
        hours=hora
    )


@st.composite
def cenarios(draw: st.DrawFn) -> Cenario:
    n_clientes = draw(st.integers(1, 6))
    n_pedidos = draw(st.integers(1, 10))
    pedidos = []
    for order in range(n_pedidos):
        dias = draw(st.integers(0, 150))
        compra = _instante(dias, draw(st.integers(0, 23)))
        estimado = compra + timedelta(days=draw(st.integers(1, 20)))
        entregue = (
            None
            if draw(st.booleans()) and draw(st.booleans())
            else compra + timedelta(days=draw(st.integers(0, 30)), hours=draw(st.integers(0, 23)))
        )
        pedidos.append(
            Pedido(
                order,
                draw(st.integers(0, n_clientes - 1)),
                compra,
                draw(st.integers(0, 50_000)),
                entregue,
                estimado,
            )
        )
    # Notas e casos perto da compra do pedido, para o corte cair antes e depois deles.
    notas = []
    for _ in range(draw(st.integers(0, 12))):
        alvo = draw(st.sampled_from(pedidos))
        criada = alvo.comprado + timedelta(days=draw(st.integers(0, 40)))
        notas.append(Nota(alvo.order, draw(st.sampled_from([1, 1, 2, 2, 3, 4, 5])), criada))
    casos = []
    avaliados = sorted({n.order for n in notas}) or [p.order for p in pedidos]
    for i in range(draw(st.integers(0, 6))):
        alvo = pedidos[draw(st.sampled_from(avaliados))]
        aberto = alvo.comprado + timedelta(days=draw(st.integers(0, 40)), hours=9)
        resposta = (
            aberto + timedelta(days=draw(st.integers(0, 40))) if draw(st.booleans()) else None
        )
        casos.append(Caso(f"caso-{i}", alvo.order, aberto, resposta))
    ref = INICIO + timedelta(days=draw(st.integers(90, 220)))
    mes = (ref if draw(st.booleans()) else draw(st.dates(min_value=INICIO, max_value=ref))).replace(
        day=1
    )
    return Cenario(tuple(pedidos), tuple(notas), tuple(casos), ref, mes, draw(st.integers(1, 3)))


@contextmanager
def _conexao(c: Cenario) -> Iterator[duckdb.DuckDBPyConnection]:
    con = duckdb.connect(":memory:")
    try:
        for ddl in VISOES:
            con.execute(ddl)
        preparar_estado(con, None, "demo")
        for p in c.pedidos:
            con.execute(
                "INSERT INTO v_reativacao_pedido VALUES (?, ?, 'delivered', ?)",
                [_order(p.order), _pseudo(p.cliente), p.comprado],
            )
            con.execute(
                "INSERT INTO v_reativacao_pagamento VALUES (?, CAST(? AS DECIMAL(12, 2)) / 100)",
                [_order(p.order), p.pago_centavos],
            )
            con.execute(
                "INSERT INTO v_reviews_pedido VALUES (?, ?, 'delivered', ?, ?, ?)",
                [_order(p.order), _pseudo(p.cliente), p.comprado, p.entregue, p.estimado],
            )
        for i, n in enumerate(c.notas):
            con.execute(
                "INSERT INTO v_reviews_avaliacao VALUES (?, ?, ?, ?)",
                [f"r{i}", _order(n.order), n.nota, n.criada],
            )
        for k in c.casos:
            con.execute(
                "INSERT INTO estado.caso_review VALUES (?, ?, ?, ?, 'aberto', 'media', 'aberto', "
                "?, ?, 'reativo', 'avaliacao', NULL, NULL)",
                [k.id_, _order(k.order), _pseudo(900), CHAVE_ID, k.aberto, k.resposta],
            )
        yield con
    finally:
        con.close()


def _taxa(num: Fraction, den: Fraction, pop: int, minimo: int) -> tuple[float | None, str | None]:
    if pop == 0 or den == 0:
        return None, "sem_base"
    if pop < minimo:
        return None, "amostra_baixa"
    return float(num / den), None


def _oraculo(c: Cenario, corte: date | None) -> dict[str, tuple[float | None, str | None]]:
    """Os quatro indicadores com o corte (inclusive) ou sem corte (linha de base)."""

    def ate(instante: datetime | None) -> bool:
        return instante is not None and (corte is None or instante.date() <= corte)

    pedidos = [p for p in c.pedidos if ate(p.comprado)]
    por_cliente: dict[int, set[int]] = {}
    for p in pedidos:
        por_cliente.setdefault(p.cliente, set()).add(p.order)
    recorrentes = {k for k, v in por_cliente.items() if len(v) > 1}
    pop = len(por_cliente)
    recompra = _taxa(Fraction(len(recorrentes)), Fraction(pop), pop, c.minimo)
    total = Fraction(sum(p.pago_centavos for p in pedidos))
    recorrente = Fraction(sum(p.pago_centavos for p in pedidos if p.cliente in recorrentes))
    receita = _taxa(recorrente, total, pop, c.minimo)

    notas: dict[int, list[int]] = {}
    for n in c.notas:
        if ate(n.criada):
            notas.setdefault(n.order, []).append(n.nota)
    media = {o: Fraction(sum(v), len(v)) for o, v in notas.items()}
    atrasados = [
        media[p.order]
        for p in c.pedidos
        if p.order in media
        and p.entregue is not None
        and p.entregue > p.estimado
        and (corte is None or p.entregue.date() <= corte)
    ]
    if not atrasados:
        nota: tuple[float | None, str | None] = (None, "sem_base")
    elif len(atrasados) < c.minimo:
        nota = (None, "amostra_baixa")
    else:
        nota = (float(sum(atrasados) / len(atrasados)), None)

    baixos = [k for k in c.casos if ate(k.aberto) and k.order in media and media[k.order] <= 2]
    sem_resposta = [k for k in baixos if not ate(k.resposta)]
    sem_tratamento = _taxa(
        Fraction(len(sem_resposta)), Fraction(len(baixos)), len(baixos), c.minimo
    )
    return {
        "recompra": recompra,
        "receita_recorrente": receita,
        "nota_media_atrasados": nota,
        "avaliacoes_baixas_sem_tratamento": sem_tratamento,
    }


def _corte(c: Cenario) -> date:
    ultimo = calendar.monthrange(c.mes.year, c.mes.month)[1]
    return min(c.mes.replace(day=ultimo), c.ref)


def _iguais(
    obtido: tuple[float | None, str | None], esperado: tuple[float | None, str | None]
) -> bool:
    if obtido[1] != esperado[1] or (obtido[0] is None) != (esperado[0] is None):
        return False
    return obtido[0] is None or obtido[0] == pytest.approx(esperado[0], rel=1e-9, abs=1e-12)


# Feature: olist-ai-agents-marketplace, Property 53: Cálculo dos indicadores de negócio
@settings(max_examples=200, deadline=None, suppress_health_check=SEM_LENTIDAO)
@given(c=cenarios(), outra_ref=st.dates(min_value=INICIO, max_value=date(2018, 11, 30)))
def test_property_53_indicadores_iguais_ao_oraculo_e_base_fixa(c: Cenario, outra_ref: date) -> None:
    """Para qualquer conjunto de pedidos, pagamentos, notas e casos, e qualquer Data_Referencia, a
    recompra, a receita recorrente, a nota média dos atrasados e o percentual de avaliações baixas
    sem tratamento são iguais aos da implementação de referência, a linha de base não muda com a
    Data_Referencia, as taxas ficam em [0, 1], as notas em [1, 5], e acrescentar um segundo pedido
    a um cliente de compra única não reduz a recompra."""
    with _conexao(c) as con:
        linhas = {
            x.indicador: x for x in indicadores(con, c.ref, mes=c.mes, amostra_minima=c.minimo)
        }
        outra = {x.indicador: x for x in indicadores(con, outra_ref, amostra_minima=c.minimo)}
        corte = _corte(c)
        esperado = _oraculo(c, corte)
        base = _oraculo(c, None)
        for nome, (valor, motivo) in esperado.items():
            linha = linhas[nome]
            assert linha.data_referencia == corte
            assert _iguais((linha.valor, linha.motivo), (valor, motivo)), nome
            if nome != "avaliacoes_baixas_sem_tratamento":  # a base de 25.18 é declarada
                base_valor = linha.base if isinstance(linha.base, float) else None
                assert (base_valor is None) == (base[nome][0] is None), nome
                if base_valor is not None:
                    assert base_valor == pytest.approx(base[nome][0], rel=1e-9, abs=1e-12), nome
                assert linha.base == outra[nome].base, nome
            if linha.valor is not None:
                limites = (1.0, 5.0) if linha.unidade == "nota" else (0.0, 1.0)
                assert limites[0] <= linha.valor <= limites[1], nome
        # Monotonia: um segundo pedido, antes do corte, para um cliente de compra única.
        ate_o_corte: dict[int, int] = {}
        for p in c.pedidos:
            if p.comprado.date() <= corte:
                ate_o_corte[p.cliente] = ate_o_corte.get(p.cliente, 0) + 1
        unicos = sorted(k for k, n in ate_o_corte.items() if n == 1)
        if unicos and linhas["recompra"].valor is not None:
            novo = max(p.order for p in c.pedidos) + 1
            primeiro = next(p for p in c.pedidos if p.cliente == unicos[0])
            con.execute(
                "INSERT INTO v_reativacao_pedido VALUES (?, ?, 'delivered', ?)",
                [_order(novo), _pseudo(unicos[0]), primeiro.comprado],
            )
            depois = {
                x.indicador: x for x in indicadores(con, c.ref, mes=c.mes, amostra_minima=c.minimo)
            }
            assert depois["recompra"].valor is not None
            assert depois["recompra"].valor >= linhas["recompra"].valor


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


# Feature: olist-ai-agents-marketplace, Property 67: Ordenação da caixa de entrada, da fila e dos destaques  # noqa: E501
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
