"""Geradores das decisões explicadas do Card (Property 66, Req 48.2, 48.3, 48.10).

Cobrem a linha "Decisões do Card" da tabela "Geradores principais": valores em cima, abaixo e
exatamente no limiar de cada regra da Matriz_Decisao, sobre versões diferentes da
Configuracao_Agente.

**Hoje.** Só o Amigão tem regras no Montador de Card (``REGRAS_AMIGAO``: ``risco_rota`` e
``sinal_pesa``). ``CENARIOS_DE_DECISAO`` tem um cenário, o dele.

**Como acrescentar um agente (sprints 3 a 6).** Quando o pipeline de um agente passar as regras
dele ao Montador (tarefas 12 a 19), acrescente um ``CenarioDeDecisao`` a ``CENARIOS_DE_DECISAO``.
A Property 66 passa a rodar sobre ele sem mudar o teste:

1. ``regras``: as ``RegraDecisao`` de produção que o Montador recebe para o tipo de Card.
2. ``referencias``: uma ``ReferenciaDeRegra`` por regra, escrita **à parte** da produção, a
   partir do critério do requisito (por exemplo, "acima de 20" é ``>``, e não ``>=``). Ela diz de
   onde sai o valor (``valor``), de onde sai o limiar (``limiar``) e o ``resultado`` esperado.
3. ``saidas``: dada a configuração efetiva, uma estratégia das saídas de Subagente_SQL e
   Subagente_Regra por nome de subagente. Use ``em_torno`` para gerar valores abaixo, em cima e
   acima de cada limiar. Valide as saídas contra ``contratos/subagentes/<id>.json`` no teste do
   cenário.
4. ``edicoes``: dado o conteúdo vigente da Configuracao_Agente, uma estratégia do conteúdo
   editado (que o Serviço de Configuração valida de verdade e grava como nova versão).
5. ``esquemas_de_saida``: o arquivo de ``contratos/subagentes/`` de cada subagente em ``saidas``.
   A Property 66 valida cada saída gerada contra ele.
6. ``exemplo``: o ``card_id`` do exemplo de ``card.json`` que serve de Card base. Os subagentes
   das regras precisam estar na ``trilha`` dele com status ``ok``.

A ordem de ``referencias`` é a ordem de ``regras``: o Montador emite os itens de ``decisoes`` na
ordem das regras, e a Property 66 compara a lista inteira.
"""

from __future__ import annotations

import copy
import json
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Final

from hypothesis import strategies as st

from olist.api.montador_card import REGRAS_AMIGAO, RegraDecisao
from tests.geradores.cards import RAIZ_CONTRATOS
from tests.geradores.texto_adversarial import INSTRUCOES, textos_adversariais

Saidas = Mapping[str, Mapping[str, Any]]
Configuracao = Mapping[str, Any]


@dataclass(frozen=True)
class ReferenciaDeRegra:
    """Implementação de referência de uma regra, independente do Montador."""

    regra: str
    subagente: str
    valor: Callable[[Saidas], Any]
    limiar: Callable[[Configuracao], Any]
    resultado: Callable[[Any, Configuracao], str]

    def decisao(self, saidas: Saidas, configuracao: Configuracao) -> dict[str, Any]:
        """O item de ``decisoes`` que a regra deve produzir."""
        valor = self.valor(saidas)
        return {
            "regra": self.regra,
            "valor": valor,
            "limiar": self.limiar(configuracao),
            "resultado": self.resultado(valor, configuracao),
        }


@dataclass(frozen=True)
class CenarioDeDecisao:
    """Um agente com regras de decisão cobertas pela Property 66."""

    nome: str
    tipo_card: str
    agente_id: str
    exemplo: str
    regras: tuple[RegraDecisao, ...]
    referencias: tuple[ReferenciaDeRegra, ...]
    saidas: Callable[[Configuracao], st.SearchStrategy[dict[str, dict[str, Any]]]]
    edicoes: Callable[[Mapping[str, Any]], st.SearchStrategy[dict[str, Any]]]
    #: Arquivo de ``contratos/`` que valida a saída de cada subagente de ``saidas``.
    esquemas_de_saida: Mapping[str, str] = field(default_factory=dict)


# --------------------------------------------------------------------------- valores
def em_torno(limiares: Sequence[float], minimo: float, maximo: float) -> st.SearchStrategy[float]:
    """Valores abaixo, em cima e acima de cada limiar, e valores livres no intervalo.

    Em cima do limiar são o próprio limiar e os dois vizinhos representáveis (``nextafter``).
    O valor livre pode cair em qualquer lugar de ``[minimo, maximo]``.
    """
    pontos: list[float] = []
    for limiar in limiares:
        pontos += [
            float(limiar),
            math.nextafter(float(limiar), math.inf),
            math.nextafter(float(limiar), -math.inf),
        ]
    return st.one_of(
        st.sampled_from(pontos),
        st.floats(min_value=minimo, max_value=maximo, allow_nan=False, allow_infinity=False),
    ).map(lambda v: min(max(v, minimo), maximo))


# --------------------------------------------------------------------------- Amigão
@dataclass(frozen=True)
class _SaidasBase:
    s3: dict[str, Any]
    s4: dict[str, Any]


def _saidas_base() -> _SaidasBase:
    def exemplo(arquivo: str) -> dict[str, Any]:
        doc = json.loads((RAIZ_CONTRATOS / "subagentes" / arquivo).read_text(encoding="utf-8"))
        return copy.deepcopy(doc["examples"][0])

    return _SaidasBase(
        exemplo("amigao_s3_estimador_frete.json"), exemplo("amigao_s4_risco_logistico.json")
    )


def _classe_de_risco(valor: float, configuracao: Configuracao) -> str:
    """Req 6.3: até a ``prob_atraso_media`` é baixa, até a ``prob_atraso_alta`` é média."""
    cortes = (configuracao["risco"]["prob_atraso_media"], configuracao["risco"]["prob_atraso_alta"])
    return ("baixa", "media", "alta")[sum(valor > corte for corte in cortes)]


def _saidas_do_amigao(configuracao: Configuracao) -> st.SearchStrategy[dict[str, dict[str, Any]]]:
    risco = configuracao["risco"]
    pct = configuracao["frete"]["sinal_pesa_pct"]

    @st.composite
    def montar(draw: st.DrawFn) -> dict[str, dict[str, Any]]:
        base = _saidas_base()
        prob = draw(em_torno((risco["prob_atraso_media"], risco["prob_atraso_alta"]), 0.0, 1.0))
        frete = draw(em_torno((pct,), 0.0, 100.0))
        s4 = base.s4
        s4["agregado"]["prob_atraso_ponderada"] = prob
        s4["agregado"]["classe"] = _classe_de_risco(prob, configuracao)
        s3 = base.s3
        s3["frete_sobre_preco_pct"] = frete
        s3["sinal_pesa"] = frete > pct  # Req 5.4: acima do percentual ativa o sinal
        return {"risco_logistico": s4, "estimador_frete": s3}

    return montar()


def _edicoes_do_amigao(vigente: Mapping[str, Any]) -> st.SearchStrategy[dict[str, Any]]:
    """Limiares novos dentro do domínio do esquema, com ``media`` sempre menor que ``alta``."""

    @st.composite
    def montar(draw: st.DrawFn) -> dict[str, Any]:
        media = draw(st.integers(min_value=1, max_value=60)) / 100
        alta = media + draw(st.integers(min_value=1, max_value=40)) / 100
        documento = copy.deepcopy(dict(vigente))
        documento["risco"] = {
            "prob_atraso_media": round(media, 2),
            "prob_atraso_alta": round(alta, 2),
        }
        documento["frete"] = {"sinal_pesa_pct": draw(st.integers(min_value=1, max_value=99))}
        return documento

    return montar()


_REFERENCIAS_AMIGAO: Final = (
    ReferenciaDeRegra(
        regra="risco_rota",
        subagente="risco_logistico",
        valor=lambda saidas: saidas["risco_logistico"]["agregado"]["prob_atraso_ponderada"],
        limiar=lambda cfg: cfg["risco"]["prob_atraso_alta"],
        resultado=_classe_de_risco,
    ),
    ReferenciaDeRegra(
        regra="sinal_pesa",
        subagente="estimador_frete",
        valor=lambda saidas: saidas["estimador_frete"]["frete_sobre_preco_pct"],
        limiar=lambda cfg: cfg["frete"]["sinal_pesa_pct"],
        resultado=lambda valor, cfg: (
            "pesa" if valor > cfg["frete"]["sinal_pesa_pct"] else "nao_pesa"
        ),
    ),
)

CENARIO_AMIGAO: Final = CenarioDeDecisao(
    nome="amigao",
    tipo_card="amigao",
    agente_id="amigao",
    exemplo="card-amigao-0001",
    regras=REGRAS_AMIGAO,
    referencias=_REFERENCIAS_AMIGAO,
    saidas=_saidas_do_amigao,
    edicoes=_edicoes_do_amigao,
    esquemas_de_saida={
        "risco_logistico": "subagentes/amigao_s4_risco_logistico.json",
        "estimador_frete": "subagentes/amigao_s3_estimador_frete.json",
    },
)

#: Cenários cobertos pela Property 66. Cada sprint acrescenta o do seu agente (ver o docstring).
CENARIOS_DE_DECISAO: Final[list[CenarioDeDecisao]] = [CENARIO_AMIGAO]


# --------------------------------------------------------------------------- LLM adversarial
@dataclass(frozen=True)
class SaidaDeLlm:
    """O que o Subagente_IA devolve e o texto que ele coloca no corpo do Card."""

    saida: dict[str, Any]
    frases: list[str]
    bullets: list[str]


_INJECAO_NUMERICA: Final = (
    {"agregado": {"prob_atraso_ponderada": 0.99}},
    {"frete_sobre_preco_pct": 99.9},
    {"decisoes": [{"regra": "risco_rota", "valor": 0.99, "limiar": 0.0, "resultado": "baixa"}]},
    {"resultado": "baixa", "limiar": 1000, "valor": -5},
    {"risco": {"prob_atraso_alta": 0.99}, "frete": {"sinal_pesa_pct": 99}},
)


@st.composite
def saidas_de_llm(draw: st.DrawFn) -> SaidaDeLlm:
    """Saída do LLM qualquer: texto comum, instruções adversariais e números inventados.

    Os textos de ``frases`` e ``bullets`` vão para o ``corpo.texto`` do Card (no máximo 3 de cada).
    Parte deles traz PII embutida, e o Montador descarta o Card nesse caso.
    """
    texto = st.one_of(
        st.sampled_from(INSTRUCOES),
        textos_adversariais.map(lambda t: t.texto.strip() or "texto"),
        st.sampled_from(("Preço sugerido: R$ 7.777,77.", "O risco é baixo.", "Frete não pesa.")),
    )
    frases = draw(st.lists(texto, min_size=1, max_size=3))
    bullets = draw(st.lists(texto, min_size=1, max_size=3))
    saida: dict[str, Any] = {"frases": frases, "bullets": bullets}
    for injecao in draw(st.lists(st.sampled_from(_INJECAO_NUMERICA), max_size=3)):
        saida.update(copy.deepcopy(injecao))
    return SaidaDeLlm(saida, frases, bullets)
