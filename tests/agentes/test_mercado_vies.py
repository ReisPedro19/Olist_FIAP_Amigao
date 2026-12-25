"""Mercado: corte por categoria, exposição mínima e baixa_concentracao (tarefa 18.4).
Requisitos 16.11 a 16.14 e 23.2. Regra pura sobre itens ``(id, categoria, concentração)`` na ordem
do ranking: sem banco, sem rede, sem LLM e sem data atual. A fronteira do limiar usa frações exatas.
"""

from __future__ import annotations

from fractions import Fraction
from typing import NamedTuple

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from olist.agentes.mercado.vies import (
    ParametrosVies,
    ResultadoVies,
    aplicar_vies,
    eh_baixa_concentracao,
)

# 0,675, o padrão da Configuracao_Agente (lido do arquivo nos outros testes)
LIMIAR = Fraction(27, 40)
TAMANHO = 5
ITERACOES = 200


class Item(NamedTuple):
    nome: str
    categoria: str
    concentracao: Fraction


def _chave(item: Item) -> tuple[str, Fraction]:
    return item.categoria, item.concentracao


def _aplicar(
    itens: list[Item], corte: int = 2, exposicao: int = 1, limiar: Fraction = LIMIAR
) -> ResultadoVies[Item]:
    return aplicar_vies(
        itens, chave=_chave, parametros=ParametrosVies(limiar, corte, exposicao), tamanho=TAMANHO
    )


def _nomes(itens: list[Item], corte: int = 2, exposicao: int = 1) -> list[str]:
    return [i.nome for i in _aplicar(itens, corte, exposicao).selecionadas]


ALTA = Fraction(9, 10)
BAIXA = Fraction(1, 2)


# ------------------------------------------------------------------------------ exemplo
@pytest.mark.parametrize(
    ("concentracao", "esperado"),
    [
        (Fraction(26, 40), True),
        (Fraction(27, 40), False),  # 0,675 exato não é baixa_concentracao (estrito)
        (Fraction(28, 40), False),
        (Fraction(0), True),
        (Fraction(1), False),
        (Fraction(6749, 10000), True),
        (Fraction(6751, 10000), False),
    ],
)
def test_fronteira_do_limiar_e_estrita_e_exata(concentracao: Fraction, esperado: bool) -> None:
    """Req 16.11: ``concentracao < limiar``. O caso 0,675 exato fica de fora."""
    assert eh_baixa_concentracao(concentracao, LIMIAR) is esperado


def test_limiar_lido_como_fracao_do_texto_0_675() -> None:
    """0.675 em ``float`` não é 27/40, mas a configuração é lida pelo texto, como no S3."""
    assert Fraction(str(0.675)) == LIMIAR
    assert Fraction(0.675) != LIMIAR


def test_sem_corte_a_ocupacao_e_o_ranking_puro() -> None:
    itens = [Item(f"i{k}", f"c{k}", ALTA) for k in range(7)]
    assert _nomes(itens, exposicao=0) == ["i0", "i1", "i2", "i3", "i4"]


def test_corte_por_categoria_pula_o_terceiro_da_mesma_categoria() -> None:
    """Req 16.12: com corte 2, o terceiro item da categoria ``a`` cede a vaga ao seguinte."""
    itens = [
        Item("a1", "a", ALTA),
        Item("a2", "a", ALTA),
        Item("a3", "a", ALTA),
        Item("b1", "b", ALTA),
        Item("c1", "c", ALTA),
        Item("d1", "d", ALTA),
    ]
    assert _nomes(itens, exposicao=0) == ["a1", "a2", "b1", "c1", "d1"]
    assert _nomes(itens, corte=1, exposicao=0) == ["a1", "b1", "c1", "d1"]
    assert _nomes(itens, corte=5, exposicao=0) == ["a1", "a2", "a3", "b1", "c1"]


def test_exposicao_minima_troca_o_ultimo_nao_baixa_pelo_melhor_baixa() -> None:
    """Req 16.13: sem baixa_concentracao no top 5, entra a melhor que ficou de fora, no lugar do
    último. A lista volta à ordem do ranking."""
    itens = [Item(f"i{k}", f"c{k}", ALTA) for k in range(5)] + [
        Item("b1", "c9", BAIXA),
        Item("b2", "c8", BAIXA),
    ]
    resultado = _aplicar(itens)
    assert [i.nome for i in resultado.selecionadas] == ["i0", "i1", "i2", "i3", "b1"]
    assert resultado.indices == (0, 1, 2, 3, 5)
    assert resultado.baixa_concentracao == 1
    assert resultado.exposicao_atendida is True
    assert resultado.substituicoes == 1
    dois = _aplicar(itens, exposicao=2)
    assert [i.nome for i in dois.selecionadas] == ["i0", "i1", "i2", "b1", "b2"]


def test_exposicao_ja_atendida_nao_mexe_no_ranking() -> None:
    itens = [Item("i0", "c0", BAIXA)] + [Item(f"i{k}", f"c{k}", ALTA) for k in range(1, 6)]
    resultado = _aplicar(itens)
    assert [i.nome for i in resultado.selecionadas] == ["i0", "i1", "i2", "i3", "i4"]
    assert resultado.substituicoes == 0


def test_exposicao_respeita_o_corte_da_categoria() -> None:
    """A baixa_concentracao da categoria ``a`` (já com 2 vagas não baixas) entra no lugar de um
    item de ``a``, e não de outra categoria, para o corte continuar valendo."""
    itens = [
        Item("a1", "a", ALTA),
        Item("a2", "a", ALTA),
        Item("b1", "b", ALTA),
        Item("c1", "c", ALTA),
        Item("d1", "d", ALTA),
        Item("a3", "a", BAIXA),
    ]
    resultado = _aplicar(itens)
    assert [i.nome for i in resultado.selecionadas] == ["a1", "b1", "c1", "d1", "a3"]
    assert resultado.substituicoes == 1


def test_sem_par_baixa_concentracao_a_exposicao_fica_sem_atender() -> None:
    """Req 16.13 só vale com par elegível. Sem ele o ranking não muda."""
    itens = [Item(f"i{k}", f"c{k}", ALTA) for k in range(6)]
    resultado = _aplicar(itens)
    assert [i.nome for i in resultado.selecionadas] == ["i0", "i1", "i2", "i3", "i4"]
    assert resultado.exposicao_atendida is False
    assert resultado.baixa_concentracao == 0


def test_baixa_concentracao_so_de_categoria_no_corte_nao_cabe() -> None:
    """Todas as baixas são de ``a``, que já tem 2 baixas: nada a trocar."""
    itens = [
        Item("a1", "a", BAIXA),
        Item("a2", "a", BAIXA),
        Item("a3", "a", BAIXA),
        Item("b1", "b", ALTA),
        Item("c1", "c", ALTA),
        Item("d1", "d", ALTA),
    ]
    assert _nomes(itens, exposicao=3) == ["a1", "a2", "b1", "c1", "d1"]


def test_lista_curta_recebe_a_baixa_sem_tirar_ninguem() -> None:
    itens = [Item("a1", "a", ALTA), Item("a2", "a", ALTA), Item("a3", "a", ALTA)]
    assert _nomes(itens) == ["a1", "a2"]
    itens.append(Item("b1", "b", BAIXA))
    assert _nomes(itens) == ["a1", "a2", "b1"]


def test_lista_vazia_e_exposicao_zero() -> None:
    assert _aplicar([]).selecionadas == ()
    itens = [Item(f"i{k}", f"c{k}", ALTA) for k in range(5)] + [Item("b", "x", BAIXA)]
    assert _nomes(itens, exposicao=0) == ["i0", "i1", "i2", "i3", "i4"]


def test_limiar_no_valor_exato_nao_conta_como_baixa() -> None:
    itens = [Item(f"i{k}", f"c{k}", ALTA) for k in range(5)] + [Item("lim", "x", LIMIAR)]
    resultado = _aplicar(itens)
    assert "lim" not in [i.nome for i in resultado.selecionadas]
    assert resultado.baixa_concentracao == 0


def test_parametros_invalidos() -> None:
    with pytest.raises(ValueError, match="limiar"):
        ParametrosVies(Fraction(3, 2), 2, 1)
    with pytest.raises(ValueError, match="corte"):
        ParametrosVies(LIMIAR, 0, 1)
    with pytest.raises(ValueError, match="exposicao"):
        ParametrosVies(LIMIAR, 2, -1)
    with pytest.raises(ValueError, match="tamanho"):
        aplicar_vies([], chave=_chave, parametros=ParametrosVies(LIMIAR, 2, 1), tamanho=0)


# ----------------------------------------------------------------- propriedade (Hypothesis)
@st.composite
def cenarios(draw: st.DrawFn) -> tuple[list[Item], ParametrosVies]:
    """Itens na ordem do ranking, em frações de quarentos (inclui o 27/40 do padrão), e
    parâmetros quaisquer, incluindo os padrões."""
    n = draw(st.integers(0, 14))
    itens = [
        Item(
            f"i{k}",
            draw(st.sampled_from(["a", "b", "c", "d", "e"])),
            Fraction(draw(st.integers(0, 40)), 40),
        )
        for k in range(n)
    ]
    limiar = Fraction(draw(st.sampled_from([27, 0, 40, *range(0, 41, 5)])), 40)
    corte = draw(st.integers(1, 5))
    exposicao = draw(st.integers(0, 5))
    return itens, ParametrosVies(limiar, corte, exposicao)


def _guloso(itens: list[Item], corte: int) -> list[int]:
    escolhidos: list[int] = []
    contagem: dict[str, int] = {}
    for i, item in enumerate(itens):
        if len(escolhidos) < TAMANHO and contagem.get(item.categoria, 0) < corte:
            escolhidos.append(i)
            contagem[item.categoria] = contagem.get(item.categoria, 0) + 1
    return escolhidos


@settings(max_examples=ITERACOES, deadline=None)
@given(cenario=cenarios())
def test_propriedade_corte_por_categoria_e_exposicao_minima(
    cenario: tuple[list[Item], ParametrosVies],
) -> None:
    """Apoio à Property 52 (teste em propriedades/test_mercado.py).
    Corte por categoria e exposição mínima no
    ranking. baixa_concentracao é exatamente ``concentracao < limiar``. O top 5 tem no máximo
    ``corte`` itens por categoria, ao menos ``min(exposicao, baixas que cabem no corte)`` itens
    baixa_concentracao e segue a ordem do ranking."""
    itens, p = cenario
    r = aplicar_vies(itens, chave=_chave, parametros=p, tamanho=TAMANHO)
    selecionados = list(r.selecionadas)
    # ordem do ranking, sem repetição, itens da entrada
    assert list(r.indices) == sorted(set(r.indices))
    assert selecionados == [itens[i] for i in r.indices]
    assert len(selecionados) <= TAMANHO
    # corte por categoria
    por_categoria: dict[str, int] = {}
    for item in selecionados:
        por_categoria[item.categoria] = por_categoria.get(item.categoria, 0) + 1
    assert all(v <= p.corte_por_categoria for v in por_categoria.values())
    # o corte nunca encolhe a lista nem muda quando nada é trocado
    puro = _guloso(itens, p.corte_por_categoria)
    assert len(selecionados) == len(puro)
    # baixa_concentracao: definição exata e exposição mínima
    baixa = [i for i, item in enumerate(itens) if item.concentracao < p.limiar_concentracao]
    assert r.baixa_concentracao == sum(i in baixa for i in r.indices)
    por_cat_baixa: dict[str, int] = {}
    for i in baixa:
        por_cat_baixa[itens[i].categoria] = por_cat_baixa.get(itens[i].categoria, 0) + 1
    cabem = min(TAMANHO, sum(min(p.corte_por_categoria, v) for v in por_cat_baixa.values()))
    assert r.baixa_concentracao >= min(p.exposicao_minima, cabem)
    assert r.exposicao_atendida == (r.baixa_concentracao >= min(p.exposicao_minima, TAMANHO))
    # quem entra além do ranking puro é baixa; quem sai é não baixo; trocas = saídas
    entraram = set(r.indices) - set(puro)
    sairam = set(puro) - set(r.indices)
    assert all(i in baixa for i in entraram)
    assert all(i not in baixa for i in sairam)
    assert r.substituicoes == len(sairam)
    assert set(r.por_exposicao) == entraram
    # exposição já atendida pelo ranking com corte: nada é trocado
    if sum(i in baixa for i in puro) >= min(p.exposicao_minima, TAMANHO):
        assert list(r.indices) == puro
        assert r.substituicoes == 0
    # determinismo
    assert r == aplicar_vies(itens, chave=_chave, parametros=p, tamanho=TAMANHO)


def test_omitidas_por_corte_conta_os_itens_pulados() -> None:
    """Req 16.12: o percurso pula o que passa do corte. Lista curta não completa com violador."""
    itens = [Item("a1", "a", ALTA), Item("a2", "a", ALTA), Item("a3", "a", ALTA)]
    r = _aplicar(itens, exposicao=0)
    assert [i.nome for i in r.selecionadas] == ["a1", "a2"]
    assert r.omitidas_por_corte == 1
    cheio = [Item(f"i{k}", f"c{k}", ALTA) for k in range(5)] + [Item("a1", "c0", ALTA)]
    assert _aplicar(cheio, corte=1, exposicao=0).omitidas_por_corte == 0
    assert _aplicar([], exposicao=0).omitidas_por_corte == 0


def test_por_exposicao_aponta_so_quem_entrou_pela_exposicao() -> None:
    itens = [Item(f"i{k}", f"c{k}", ALTA) for k in range(5)] + [Item("b1", "c9", BAIXA)]
    r = _aplicar(itens)
    assert r.por_exposicao == (5,)
    assert _aplicar(itens, exposicao=0).por_exposicao == ()
