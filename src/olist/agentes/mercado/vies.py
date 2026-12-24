"""Mercado: controle do viés de concentração do ranking (tarefa 18.4).
Requisitos: 16.11 a 16.14 e 23.2. Regra pura (REGRA): não abre banco, não usa LLM e não lê a data.
**baixa_concentracao (Req 16.11).** Um par é ``baixa_concentracao`` quando
``concentracao_top10pct < limiar_concentracao``, em frações exatas e com comparação estrita. O par
com concentração exatamente igual ao limiar (0,675 = 27/40) não é ``baixa_concentracao``. O teste
usa a fração do SQL (receita do topo ÷ receita total), e não o valor publicado com 4 casas.
**Corte por categoria (Req 16.12).** Percorre o ``ranking_completo`` (já ordenado pelo S3) e aceita
cada oportunidade enquanto a categoria tem menos de ``corte_por_categoria`` e a lista tem menos de
``tamanho`` itens. ``omitidas_por_corte`` conta os itens que esse percurso pulou por causa do corte
(Req 16.12). Com a lista menor que ``tamanho``, o percurso leu o ranking inteiro, e a lista fica
menor, sem completar com par que viole o corte.
**Exposição mínima (Req 16.13).** Se o top com corte tem menos de ``min(exposicao_minima, tamanho)``
pares ``baixa_concentracao``, entra o melhor ``baixa_concentracao`` que ficou de fora (na ordem do
ranking) no lugar do pior par que não é ``baixa_concentracao``, desde que o corte da categoria
continue valendo. Com lista ainda sem lotação, o par entra sem tirar ninguém. Quando nenhum par
elegível cabe no corte (ou não há par ``baixa_concentracao``), a exposição fica abaixo do mínimo
e ``exposicao_atendida`` vale falso: o ranking não inventa pares.
``por_exposicao`` guarda os índices que entraram por esta etapa (``motivo_inclusao`` igual a
``exposicao``). Depois da troca, a lista volta à ordem do ranking (score, volume, concentração,
categoria e UF).
Os três valores vêm da Configuracao_Agente (Req 16.14, 48.2). Este módulo não tem valor padrão.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import Generic, TypeVar

T = TypeVar("T")


@dataclass(frozen=True)
class ParametrosVies:
    """``ranking.limiar_concentracao``, ``corte_por_categoria`` e ``exposicao_minima``."""

    limiar_concentracao: Fraction
    corte_por_categoria: int
    exposicao_minima: int

    def __post_init__(self) -> None:
        if not 0 <= self.limiar_concentracao <= 1:
            raise ValueError("limiar_concentracao deve ficar de 0 a 1")
        if isinstance(self.corte_por_categoria, bool) or self.corte_por_categoria < 1:
            raise ValueError("corte_por_categoria deve ser inteiro maior ou igual a 1")
        if isinstance(self.exposicao_minima, bool) or self.exposicao_minima < 0:
            raise ValueError("exposicao_minima deve ser inteiro maior ou igual a 0")


@dataclass(frozen=True)
class ResultadoVies(Generic[T]):
    """Lista final na ordem do ranking, os índices (no ``ranking_completo``) dela e o resumo."""

    selecionadas: tuple[T, ...]
    indices: tuple[int, ...]
    baixa_concentracao: int
    exposicao_atendida: bool
    substituicoes: int
    #: Índices (no ``ranking_completo``) que entraram pela exposição mínima e continuam na lista.
    por_exposicao: tuple[int, ...] = ()
    #: Itens que o percurso do corte por categoria pulou (Req 16.12).
    omitidas_por_corte: int = 0


def eh_baixa_concentracao(concentracao: Fraction, limiar: Fraction) -> bool:
    """Req 16.11: ``concentracao < limiar``, estrito e exato."""
    return concentracao < limiar


def aplicar_vies(
    ranking_completo: Sequence[T],
    *,
    chave: Callable[[T], tuple[str, Fraction]],
    parametros: ParametrosVies,
    tamanho: int,
) -> ResultadoVies[T]:
    """Escolhe até ``tamanho`` oportunidades do ``ranking_completo`` (Req 16.12, 16.13, 23.2).
    ``chave`` devolve (categoria, concentração exata) de cada item. Função pura e determinística."""
    if tamanho < 1:
        raise ValueError("tamanho deve ser maior ou igual a 1")
    categorias = [chave(item)[0] for item in ranking_completo]
    baixa = [
        eh_baixa_concentracao(chave(item)[1], parametros.limiar_concentracao)
        for item in ranking_completo
    ]
    corte = parametros.corte_por_categoria
    escolhidos: list[int] = []
    contagem: dict[str, int] = {}
    omitidas = 0
    for i, categoria in enumerate(categorias):
        if len(escolhidos) == tamanho:
            break
        if contagem.get(categoria, 0) < corte:
            escolhidos.append(i)
            contagem[categoria] = contagem.get(categoria, 0) + 1
        else:
            omitidas += 1
    por_corte = frozenset(escolhidos)
    meta = min(parametros.exposicao_minima, tamanho)
    substituicoes = 0
    for candidato in (i for i in range(len(categorias)) if baixa[i]):
        if sum(baixa[i] for i in escolhidos) >= meta:
            break
        if candidato in escolhidos:
            continue
        cat = categorias[candidato]
        if len(escolhidos) < tamanho and contagem.get(cat, 0) < corte:
            escolhidos.append(candidato)
            contagem[cat] = contagem.get(cat, 0) + 1
            continue
        for vitima in sorted((i for i in escolhidos if not baixa[i]), reverse=True):
            livre = contagem.get(cat, 0) - (1 if categorias[vitima] == cat else 0)
            if livre < corte:
                escolhidos.remove(vitima)
                contagem[categorias[vitima]] -= 1
                escolhidos.append(candidato)
                contagem[cat] = contagem.get(cat, 0) + 1
                substituicoes += 1
                break
    escolhidos.sort()
    total_baixa = sum(baixa[i] for i in escolhidos)
    return ResultadoVies(
        selecionadas=tuple(ranking_completo[i] for i in escolhidos),
        indices=tuple(escolhidos),
        baixa_concentracao=total_baixa,
        exposicao_atendida=total_baixa >= meta,
        substituicoes=substituicoes,
        por_exposicao=tuple(i for i in escolhidos if i not in por_corte),
        omitidas_por_corte=omitidas,
    )
