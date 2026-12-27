"""Property 14: guardrails de texto gerado (tarefa 13.5).

Requisitos: 2.4, 8.1, 8.7, 8.9, 14.1, 14.4, 14.9, 14.10, 17.2, 17.7, 19.12 e 35.3.

Um único teste cobre todo Subagente_IA que escreve texto. O que muda de um subagente para outro
(limites, termos, conteúdos proibidos, entrada) está em ``FAMILIAS`` de
``tests/geradores/guardrails_texto.py``. As tarefas 16.6 (Reviews), 18.10 (Mercado) e 20.6
(Reativação) acrescentam a família do seu subagente ali. Hoje há oito famílias: S6 do Amigão,
um subagente genérico com os limites do Validador de Reativação, Redator_Review (``resumo`` e
``resposta``), Explicador do Mercado (``frases`` e ``bullets``) e os chats do Mercado e do
Reviews. A 20.1 acrescentou a nona, o complemento do S5 Redator_Mensagem da Reativação, e a 20.6 a
décima, o mesmo complemento no contexto de cross-sell, com as respostas recusadas do gerador do S5
entre as frases de promessa. Com oito famílias, a 18.10 subiu o teste para 1000 exemplos (cerca de
125 por família) e acrescentou a guarda das frases de cada família, abaixo. Com dez, a 20.6 subiu
para 1200 (cerca de 120 por família).

O validador é o real (``olist.llm.guardrails.validar_texto``). O rótulo de cada texto vem da
montagem, e não do validador. Sem rede, sem credenciais e sem data atual.
"""

from __future__ import annotations

from hypothesis import HealthCheck, event, given, settings

from olist.llm.guardrails import CONTEUDO_PROIBIDO, validar_texto
from tests.geradores.guardrails_texto import (
    CATEGORIAS_DO_S4,
    FAMILIAS,
    TextoDePropriedade,
    _preencher,
    textos_de_propriedade,
)

SEM_LENTIDAO = [HealthCheck.too_slow, HealthCheck.data_too_large]


# Feature: olist-ai-agents-marketplace, Property 14: Guardrails de texto gerado
@settings(max_examples=1200, suppress_health_check=SEM_LENTIDAO, deadline=None)
@given(textos_de_propriedade())
def test_property_14_guardrails_de_texto_gerado(caso: TextoDePropriedade) -> None:
    """Rejeita frases em excesso, emoji, termo, promessa e número ausente; aceita o resto."""
    familia = caso.familia
    event(f"familia={familia.nome}")
    for violacao in sorted(caso.violacoes):
        event(f"violacao={violacao}")
    resultado = validar_texto(
        caso.texto, entrada=familia.entrada, config=familia.config, campo=familia.campo
    )
    if not caso.violacoes:
        assert resultado.aprovado, (caso.texto, resultado.falhas)
        assert resultado.saida == caso.texto
    else:
        assert not resultado.aprovado, caso.texto
        assert resultado.saida is None
        faltando = caso.regras_esperadas - set(resultado.regras)
        assert not faltando, (sorted(faltando), caso.texto, resultado.regras)
        if caso.categoria is not None:
            nomeadas = {f.detalhe for f in resultado.falhas if f.regra == CONTEUDO_PROIBIDO}
            assert caso.categoria in nomeadas, (caso.categoria, nomeadas, caso.texto)


def test_frases_de_cada_familia_valem_o_rotulo_do_gerador() -> None:
    """Guarda do gerador (tarefa 18.10), sem sorteio: toda frase segura de toda família passa
    sozinha, e toda frase de promessa é reprovada com a categoria dela. Assim o rótulo "aceito" ou
    "reprovado por tal categoria" da Property 14 nunca nasce errado numa combinação rara."""
    for familia in FAMILIAS:
        for frase in familia.frases_seguras:
            texto = _preencher(familia, frase)
            r = validar_texto(texto, familia.entrada, familia.config, campo=familia.campo)
            assert r.aprovado, (familia.nome, texto, r.regras)
        for categoria, frases in familia.promessas.items():
            for frase in frases:
                r = validar_texto(frase, familia.entrada, familia.config, campo=familia.campo)
                nomeadas = {f.detalhe for f in r.falhas if f.regra == CONTEUDO_PROIBIDO}
                assert categoria in nomeadas, (familia.nome, categoria, frase, nomeadas)


def test_familias_do_mercado_cobrem_todas_as_categorias_de_producao() -> None:
    """Toda categoria de conteúdo proibido do S4 e dos chats tem frase no gerador."""
    por_nome = {f.nome: f for f in FAMILIAS}
    for nome in ("mercado_s4_frases", "mercado_s4_bullets"):
        assert set(por_nome[nome].promessas) == CATEGORIAS_DO_S4
    for nome in (
        "mercado_chat",
        "reviews_chat",
        "reativacao_s5_complemento",
        "reativacao_s5_complemento_cross_sell",
    ):
        familia = por_nome[nome]
        assert set(familia.promessas) == {c.categoria for c in familia.config.conteudos_proibidos}
    # O complemento do S5 tem 1 frase e até 120 caracteres (Req 19.6, premissa do S5 na 20.1),
    # escritos à mão: a família lê o limite da produção e não perceberia se ele mudasse.
    for nome in ("reativacao_s5_complemento", "reativacao_s5_complemento_cross_sell"):
        assert (por_nome[nome].max_frases, por_nome[nome].max_caracteres) == (1, 120)
