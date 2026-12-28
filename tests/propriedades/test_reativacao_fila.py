"""Propriedades da API da Reativação (tarefa 20.4; Req 43.9, 43.11, 48.5, 19.16, 22.11, 48.3; R-16,
D-A3).

- Apoio à Property 67 (parte da Reativação; teste consolidado em test_ordenacao.py): a fila de
  elegíveis sai ordenada pela abertura da janela da mais próxima à mais distante e, em empate, por
  ``score_propensao`` decrescente, sem clientes do Grupo_Controle, de forma estável e
  determinística. A referência é independente: recalcula a elegibilidade, a janela vigente, a
  abertura e o score em Python, sem usar o pipeline.
- Card da Reativação: toda mensagem que a API entrega é um Card do Esquema_Card 1.1 com a trilha
  S1 a S6 e as decisões de S1 a S4, e nenhum cliente do controle ganha Card. (A Property 23 é a
  origem do Card do Mercado e não se aplica ao Card da Reativação, que não tem ``origem``.)

Pipeline real (S1 a S6, Grupo_Controle real com o sal de teste) sobre a fonte falsa de
``tests/api/apoio_reativacao.py``. Sem rede, sem credenciais e com a Data_Referencia injetada.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from tests.api.apoio_reativacao import (
    REF,
    SELLER,
    Categoria,
    Cliente,
    FonteFalsa,
    configuracao_viva,
    controle,
    grupo_de,
    montar,
    tratamento,
)
from tests.api.contratos import erros_de_esquema

NOMES = ("cama_mesa_banho", "beleza_saude", "esporte_lazer")
AMOSTRA_MINIMA = 30  # limites.amostra_minima de config/global.yaml, conferido abaixo


@lru_cache(maxsize=1)
def _viva() -> ConfiguracaoViva:
    viva = configuracao_viva()
    assert viva.vigente().efetiva("reativacao").valores["limites"]["amostra_minima"] == 30
    return viva


@st.composite
def categorias(draw: st.DrawFn) -> tuple[Categoria, ...]:
    saida = []
    for nome in NOMES:
        inicio = draw(st.integers(0, 40))
        fim = draw(st.integers(inicio, inicio + 40))
        coorte = draw(st.sampled_from([0, 10, 29, 30, 50, 100, 100]))
        recompra = draw(st.integers(0, coorte))
        saida.append(Categoria(nome, inicio, fim, coorte, recompra))
    return tuple(saida)


#: Pseudônimos dos dois grupos: o sorteio é o do sal de teste, então o controle é conhecido.
POOL = tuple(tratamento(n) for n in range(20)) + tuple(controle(n) for n in range(6))


@st.composite
def carteiras(draw: st.DrawFn) -> list[Cliente]:
    pseudos = draw(st.lists(st.sampled_from(POOL), min_size=1, max_size=18, unique=True))
    return [
        Cliente(
            p,
            draw(st.sampled_from(NOMES)),
            recencia=draw(st.integers(0, 150)),
            n_pedidos=draw(st.sampled_from([1, 1, 1, 2])),
            opt_in=draw(st.booleans() | st.just(True)),
        )
        for p in pseudos
    ]


def _score(c: Categoria) -> float:
    if c.n_coorte < AMOSTRA_MINIMA or c.n_coorte == 0:
        return 0.0
    return float(
        (Decimal(c.n_recompra) / Decimal(c.n_coorte)).quantize(Decimal("0.0001"), ROUND_HALF_UP)
    )


def _abertura(cliente: Cliente, c: Categoria, referencia: date) -> date:
    """Janela k do Req 18.14, refeita aqui: [inicio + (k-1)·D, fim + (k-1)·D]."""
    ultima = referencia - timedelta(days=cliente.recencia)
    duracao = c.fim_dias - c.inicio_dias + 1
    if cliente.recencia < c.inicio_dias:
        return ultima + timedelta(days=c.inicio_dias)
    k = (cliente.recencia - c.inicio_dias) // duracao + 1
    return ultima + timedelta(days=c.inicio_dias + (k - 1) * duracao)


def _referencia(clientes: list[Cliente], cats: tuple[Categoria, ...]) -> list[str]:
    por_nome = {c.nome: c for c in cats}
    elegiveis = [
        c for c in clientes if c.n_pedidos == 1 and c.opt_in and grupo_de(c.pseudo) == "tratamento"
    ]
    return [
        c.pseudo
        for c in sorted(
            elegiveis,
            key=lambda c: (
                _abertura(c, por_nome[c.categoria], REF),
                -_score(por_nome[c.categoria]),
                c.pseudo,
            ),
        )
    ]


def _paginas(servico: Any, status: str, limite: int) -> list[dict[str, Any]]:
    itens: list[dict[str, Any]] = []
    cursor = None
    while True:
        pagina = servico.fila(
            SELLER, status=status, limite=limite, cursor=cursor, correlacao="c-p67"
        )
        itens += pagina["itens"]
        cursor = pagina["proximo_cursor"]
        if cursor is None:
            return itens


# Apoio à Property 67 (teste em propriedades/test_ordenacao.py): Ordenação da caixa de entrada, da
# fila e dos destaques
@settings(max_examples=150, deadline=None)
@given(clientes=carteiras(), cats=categorias(), limite=st.integers(1, 7))
def test_property_67_fila_da_reativacao_ordenada_sem_controle(
    clientes: list[Cliente], cats: tuple[Categoria, ...], limite: int
) -> None:
    """Apoio à Property 67 (teste em propriedades/test_ordenacao.py): Ordenação da caixa de entrada,
    da fila e dos destaques (parte da Reativação: abertura da janela crescente, ``score_propensao``
    decrescente, sem Grupo_Controle, estável e determinística; Req 43.11, 48.5)."""
    servico = montar(FonteFalsa(clientes, cats), configuracao=_viva()).servico
    elegiveis = _paginas(servico, "elegivel", limite)
    assert [i["cliente_pseudo"] for i in elegiveis] == _referencia(clientes, cats)
    chaves = [(i["abertura_janela"], -i["score_propensao"]) for i in elegiveis]
    assert chaves == sorted(chaves)
    excluidos = _paginas(servico, "excluido", limite)
    assert [i["cliente_pseudo"] for i in excluidos] == sorted(
        i["cliente_pseudo"] for i in excluidos
    )
    no_controle = {c.pseudo for c in clientes if grupo_de(c.pseudo) == "controle"}
    elegiveis_do_controle = {
        c.pseudo for c in clientes if c.pseudo in no_controle and c.n_pedidos == 1 and c.opt_in
    }
    assert elegiveis_do_controle.isdisjoint(i["cliente_pseudo"] for i in elegiveis + excluidos)
    resumo = servico.resumo(SELLER, correlacao="c-p67")
    assert resumo["controle"] == len(elegiveis_do_controle)
    assert resumo["elegiveis"] + resumo["excluidos"] + resumo["controle"] == len(clientes)
    # Determinismo: outra ordem de chegada das linhas dá a mesma fila.
    invertida = montar(FonteFalsa(clientes[::-1], cats[::-1]), configuracao=_viva()).servico
    assert _paginas(invertida, "elegivel", limite) == elegiveis


@settings(max_examples=100, deadline=None)
@given(
    clientes=carteiras(),
    cats=categorias(),
    alcada=st.sampled_from(
        [("10.00", "50.00", 5), ("10.00", "50.00", 0), ("60.00", "50.00", 5), ("7.50", "7.50", 1)]
    ),
    cross_sell=st.booleans(),
)
def test_toda_mensagem_entregue_e_card_valido_e_nunca_do_controle(
    clientes: list[Cliente],
    cats: tuple[Categoria, ...],
    alcada: tuple[str, str, int],
    cross_sell: bool,
) -> None:
    """Req 43.3, 43.8, 19.16, 48.3, F1, R-16: para cada cliente da carteira, a mensagem é um Card
    válido (sugerida com S6 válido, ou indisponível sem mensagem) ou 404, e o controle é 404."""
    from olist.api.erros import CodigoErro, ErroApi

    coocorrencias = (
        [
            {
                "categoria_origem": origem,
                "categoria_destino": "utilidades_domesticas",
                "n": 40,
                "gasto_total": Decimal("400.00"),
                "n_pedidos": 10,
            }
            for origem in NOMES
        ]
        if cross_sell
        else []
    )
    m = montar(
        FonteFalsa(clientes, cats, coocorrencias=coocorrencias, alcada=alcada),
        configuracao=_viva(),
    )
    fila = {i["cliente_pseudo"]: i for i in _paginas(m.servico, "elegivel", 100)}
    for cliente in clientes:
        try:
            card = m.servico.mensagem(SELLER, cliente.pseudo, correlacao="c-card")
        except ErroApi as erro:
            assert erro.codigo is CodigoErro.RECURSO_NAO_ENCONTRADO
            assert cliente.pseudo not in fila or fila[cliente.pseudo]["motivo_agendamento"]
            continue
        assert grupo_de(cliente.pseudo) == "tratamento"
        assert cliente.pseudo in fila and fila[cliente.pseudo]["motivo_agendamento"] is None
        assert erros_de_esquema("esquema_card/card.json", card) == []
        assert [e["etapa"] for e in card["trilha"]] == ["S1", "S2", "S3", "S4", "S5", "S6"]
        assert [d["regra"] for d in card["decisoes"]][:4] == [
            "elegibilidade",
            "cohort_minima",
            "janela_reativacao",
            "limite_mensal",
        ]
        corpo = card["corpo"]
        assert corpo["cliente_pseudo"] == cliente.pseudo
        assert corpo["segmento"]["score_propensao"] == fila[cliente.pseudo]["score_propensao"]
        if card["estado"] == "sugerida":
            assert corpo["validacao"] == {"valida": True, "motivo": None}
            assert corpo["oferta"]["tipo"] in ("cross_sell", "cupom")
        else:
            assert card["estado"] == "indisponivel" and "mensagem" not in corpo
    assert all(
        c["corpo"]["cliente_pseudo"] in fila for c in m.cards.listar(tipo="reativacao_mensagem")
    )
