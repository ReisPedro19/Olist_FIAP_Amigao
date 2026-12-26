"""Templates sintéticos de ``config/sinteticos.yaml`` (issue #306, Req 14.4, 14.5; D6).

Os templates seguem o tom de voz: sem ponto de exclamação, sem promessa e sem compromisso de
prazo. Os textos são provisórios até o usuário decidir (D6). O teste falha se um template voltar
a ter "!" ou uma expressão de promessa, e passa cada um pelos conteúdos proibidos do S6 e pelo S7.

Os templates da Reativação (prefixo ``tpl_reativacao_``, tarefa 20.1) também não têm "!" nem
promessa, mas não são resposta do Reviews: oferecem cupom e usam ``{categoria}`` e ``{cupom}``.
Eles ficam fora das checagens do S6 e do S7 e têm as suas em
``tests/agentes/test_reativacao_s5_redator.py``.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from olist.agentes.comum.templates import eh_de_reativacao
from olist.agentes.reviews import s7_validador as s7
from olist.agentes.reviews.s6_redator import CONTEUDOS_PROIBIDOS_S6
from olist.dados.sinteticos import Template, ler_config
from olist.llm.guardrails import categorias_proibidas, limpar_texto

RAIZ = Path(__file__).resolve().parents[2]
ORDER_ID = "9f8e7d6c5b4a39281706f5e4d3c2b1a0"
VALORES = {"numero_pedido": ORDER_ID, "data_prevista": "20/08/2018"}
TODOS = ler_config(RAIZ / "config" / "sinteticos.yaml").templates
#: Templates de resposta do Reviews (os únicos que passam pelo S6 e pelo S7).
TEMPLATES = tuple(t for t in TODOS if not eh_de_reativacao(t))

#: Expressões de promessa e de compromisso de prazo. Texto em minúsculas.
PROMESSAS = (
    r"avisaremos",
    r"retornamos",
    r"assim que",
    r"tratando o caso",
    r"\b\w+remos\b",  # futuro da 1ª pessoa do plural: faremos, resolveremos, retornaremos
    r"\b(?:vamos|iremos)\s+\w+",
    r"\bem breve\b",
    r"\bgarant\w+",
    r"\bprometemos\b|\bcompromet\w+",
    r"\bem ate\b|\bdentro de\b|\bnos proximos dias\b|\bprazo\b",
)


def _preenchido(texto: str) -> str:
    for nome, valor in VALORES.items():
        texto = texto.replace("{" + nome + "}", valor)
    return texto


def _promessas(texto: str) -> list[str]:
    """Padrões de promessa que o texto casa (acentos removidos pelo ``limpar_texto``)."""
    minusculo = limpar_texto(texto).lower()
    return [p for p in PROMESSAS if re.search(p, minusculo)]


def test_ha_templates_para_conferir() -> None:
    assert len(TEMPLATES) >= 5


@pytest.mark.parametrize("template", TODOS, ids=lambda t: t.id)
def test_template_sem_exclamacao(template: Template) -> None:
    assert "!" not in template.texto


@pytest.mark.parametrize("template", TODOS, ids=lambda t: t.id)
def test_template_sem_promessa_nem_prazo(template: Template) -> None:
    assert _promessas(template.texto) == [], template.id


@pytest.mark.parametrize("template", TEMPLATES, ids=lambda t: t.id)
def test_template_mantem_as_variaveis_declaradas(template: Template) -> None:
    usadas = set(re.findall(r"\{(\w+)\}", template.texto))
    assert usadas == set(template.variaveis)
    assert usadas <= set(VALORES)


@pytest.mark.parametrize("template", TEMPLATES, ids=lambda t: t.id)
def test_template_passa_pelos_conteudos_proibidos_do_s6(template: Template) -> None:
    texto = limpar_texto(_preenchido(template.texto))
    assert categorias_proibidas(texto, CONTEUDOS_PROIBIDOS_S6) == [], template.id


@pytest.mark.parametrize("template", TEMPLATES, ids=lambda t: t.id)
def test_template_passa_pelo_s7_sem_reprovacao(template: Template) -> None:
    r = s7.revalidar_texto_editado(_preenchido(template.texto), order_id=ORDER_ID)
    assert r.aprovado is True, (template.id, r.checks)
    assert r.checks == ()


@pytest.mark.parametrize(
    "antigo",
    [
        "Olá! Seu pedido {numero_pedido} está com a entrega prevista para {data_prevista}. "
        "Estamos acompanhando e avisaremos sobre qualquer mudança.",
        "Olá! Sobre o pedido {numero_pedido}: estamos acompanhando a entrega e retornamos "
        "assim que houver novidade.",
        "Obrigado pelo retorno! Lamentamos o ocorrido no pedido {numero_pedido} e já estamos "
        "tratando o caso.",
    ],
)
def test_as_checagens_pegam_os_textos_antigos_da_issue_306(antigo: str) -> None:
    """Sanidade: os textos antigos reprovam no padrão de promessa e no S7."""
    assert _promessas(antigo)
    assert s7.revalidar_texto_editado(_preenchido(antigo), order_id=ORDER_ID).aprovado is False
