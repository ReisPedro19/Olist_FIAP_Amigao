"""Property 14: guardrails de texto gerado (tarefa 13.5).

Requisitos: 2.4, 8.1, 8.7, 8.9, 14.1, 14.4, 14.9, 14.10, 17.2, 17.7, 19.12 e 35.3.

Um único teste cobre todo Subagente_IA que escreve texto. O que muda de um subagente para outro
(limites, termos, conteúdos proibidos, entrada) está em ``FAMILIAS`` de
``tests/geradores/guardrails_texto.py``. As tarefas 16.6 (Reviews), 18.10 (Mercado) e 20.6
(Reativação) acrescentam a família do seu subagente ali e não alteram este arquivo. Hoje há
duas famílias: o S6 do Amigão (com ``CONTEUDOS_PROIBIDOS_S6``) e um subagente genérico com os
limites do Validador de Reativação (duas frases, 300 caracteres).

O validador é o real (``olist.llm.guardrails.validar_texto``). O rótulo de cada texto vem da
montagem, e não do validador. Sem rede, sem credenciais e sem data atual.
"""

from __future__ import annotations

from hypothesis import HealthCheck, event, given, settings

from olist.llm.guardrails import CONTEUDO_PROIBIDO, validar_texto
from tests.geradores.guardrails_texto import TextoDePropriedade, textos_de_propriedade

SEM_LENTIDAO = [HealthCheck.too_slow, HealthCheck.data_too_large]


# Feature: olist-ai-agents-marketplace, Property 14: Guardrails de texto gerado
@settings(suppress_health_check=SEM_LENTIDAO, deadline=None)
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
