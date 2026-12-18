"""Properties 15, 40, 60, 61 e 62: Amigão com IA (tarefa 13.5).

Requisitos: 8.2, 8.3, 8.5, 8.9, 8.10, 8.11, 33.4, 33.5, 20.3, 20.10, 9.2, 9.7 e 40.4 a 40.10.
A Property 14 (guardrails de texto) está em ``test_guardrails_texto.py``.

Tudo roda em Modo_Simulado, sem rede, sem credenciais e com relógio injetado. O Gateway_LLM é o
real, ligado a um adaptador falso que devolve a saída gerada sem mudar nada. Os oráculos são
escritos aqui e não chamam as funções que o teste verifica (ver ``tests/geradores/amigao_ia.py``).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from hypothesis import HealthCheck, event, given, settings
from hypothesis import strategies as st

from olist.nucleo.configuracao.modelos import ConjuntoConfiguracao
from olist.nucleo.configuracao.regras import ORCAMENTO_LATENCIA_AMIGAO_MS, validar_conjunto
from tests.geradores.amigao_ia import (
    ORCAMENTO_MS,
    ConfigDeLatencia,
    EntradaS6,
    SaidaDoModelo,
    configs_de_latencia,
    decimais_do_resumo,
    decimal_de,
    entradas_s6,
    explicar_com,
    formatar_reais,
    saidas_do_modelo,
)
from tests.nucleo.configuracao.conftest import conjunto_basico

SEM_LENTIDAO = [HealthCheck.too_slow, HealthCheck.data_too_large]
JANELA_DIAS = Decimal(90)


@st.composite
def _entrada_e_saida(draw: st.DrawFn) -> tuple[EntradaS6, SaidaDoModelo]:
    entrada = draw(entradas_s6())
    return entrada, draw(saidas_do_modelo(entrada))


def _numeros_permitidos(e: EntradaS6) -> set[Decimal]:
    """Números que o texto final pode trazer: Preco_Alvo, faixa, frete e a janela de 90 dias."""
    permitidos = {JANELA_DIAS}
    if e.alvo is not None:
        permitidos.add(decimal_de(e.alvo))
    if e.tem_faixa:
        permitidos |= {decimal_de(e.p25), decimal_de(e.p75)}
    if e.tem_frete:
        permitidos.add(decimal_de(e.frete))
    return permitidos


# Feature: olist-ai-agents-marketplace, Property 60: O Explicador_Amigao não cita preço diferente do Preco_Alvo  # noqa: E501
@settings(suppress_health_check=SEM_LENTIDAO, deadline=None)
@given(_entrada_e_saida())
def test_property_60_explicador_nao_cita_preco_diferente_do_preco_alvo(
    par: tuple[EntradaS6, SaidaDoModelo],
) -> None:
    """Req 8.5, 8.9, 8.10, 8.11: só o Preco_Alvo exato passa; o resto cai no Texto_Padrao."""
    entrada, saida = par
    event(f"saida={saida.categoria}")
    resultado, chamadas = explicar_com(entrada, saida.texto)
    assert len(chamadas) == 1
    texto = " ".join([*resultado.frases, *resultado.bullets])

    # O texto final nunca traz número fora da entrada, nem Preco_Alvo trocado por outro valor.
    for numero in decimais_do_resumo(texto):
        assert numero in _numeros_permitidos(entrada), (texto, saida.categoria)
    if entrada.alvo is None:
        assert entrada.visao().motivo_preco_alvo in texto.lower()
        assert "sugerido é" not in texto
    else:
        assert decimal_de(entrada.alvo) in decimais_do_resumo(texto)

    # O card_resumo é só da REGRA: cada campo é o da entrada, em texto.
    resumo = resultado.card_resumo
    esperado = "não disponível" if entrada.alvo is None else formatar_reais(entrada.alvo)
    assert resumo["preco_alvo"] == esperado

    if not saida.aceita:
        assert resultado.texto_padrao, (saida.categoria, saida.texto)
        assert resultado.perfil_usado is None
    elif not (entrada.dados_insuficientes or entrada.fora_faixa or entrada.sinal_pesa):
        assert not resultado.texto_padrao, (
            saida.categoria,
            saida.texto,
            resultado.motivo_degradacao,
        )
        assert resultado.perfil_usado is not None


# Feature: olist-ai-agents-marketplace, Property 15: Tom conforme confiança
@settings(suppress_health_check=SEM_LENTIDAO, deadline=None)
@given(_entrada_e_saida())
def test_property_15_tom_conforme_confianca(par: tuple[EntradaS6, SaidaDoModelo]) -> None:
    """Req 8.2, 8.3: tom direto só com confiança alta e dados suficientes; senão, conservador."""
    entrada, saida = par
    direto = entrada.nivel == "alta" and not entrada.dados_insuficientes
    esperado = "direto" if direto else "neutro_conservador"
    event(f"tom={esperado}")
    resultado, chamadas = explicar_com(entrada, saida.texto)
    # O tom vale para o contexto enviado ao modelo e para o resultado, com ou sem Texto_Padrao.
    assert chamadas[0][1].contexto["tom"] == esperado
    assert resultado.tom == esperado
    frases = " ".join(resultado.frases)
    if entrada.alvo is not None and resultado.texto_padrao:
        # A frase do preço no Texto_Padrao muda com o tom (ela é da REGRA, não do modelo).
        assert ("O preço sugerido é" in frases) is direto
        assert ("só uma referência" in frases or "de referência" in frases) is not direto


PERFIS_DA_CADEIA: list[dict[str, Any]] = [
    {
        "id": "openai-gpt",
        "provedor": "openai",
        "modelo": "modelo-a-definir",
        "endpoint": "https://api.openai.com/v1",
        "segredo_ref": "OPENAI_API_KEY",
        "local": False,
        "regiao_processamento": "regiao-a-definir",
    },
    {
        "id": "ollama-local",
        "provedor": "ollama",
        "modelo": "modelo-a-definir",
        "endpoint": "http://localhost:11434",
        "segredo_ref": None,
        "local": True,
    },
]


def _conjunto_do_amigao(c: ConfigDeLatencia) -> ConjuntoConfiguracao:
    """Configuração do Amigão com a cadeia do S6 (no subagente ou no agente) e o tempo de SQL."""
    llm: dict[str, Any] = {
        "timeout_ms": c.timeout_ms,
        "retentativas": c.retentativas,
        "fallback": list(c.fallback),
    }
    if c.timeout_total_ms is not None:
        llm["timeout_total_ms"] = c.timeout_total_ms
    amigao: dict[str, Any] = {"agente": "amigao", "tipo": "agente"}
    if c.no_subagente:
        amigao["subagentes"] = {"explicador_amigao": {"tipo": "subagente_ia", "llm": llm}}
    else:
        amigao["llm"] = llm
    if c.sql_regra_ms is not None:
        amigao["parametros_amigao"] = {"tempo_estimado_sql_regra_ms": c.sql_regra_ms}
    conjunto = conjunto_basico(amigao=amigao)
    conjunto.perfis.extend(dict(p) for p in PERFIS_DA_CADEIA)
    if c.timeout_total_ms is None:
        conjunto.global_["llm"].pop("timeout_total_ms", None)
    return conjunto


# Feature: olist-ai-agents-marketplace, Property 40: Orçamento de latência do Amigão
@settings(suppress_health_check=SEM_LENTIDAO, deadline=None)
@given(configs_de_latencia())
def test_property_40_orcamento_de_latencia_do_amigao(c: ConfigDeLatencia) -> None:
    """Req 33.4, 33.5: soma de S6 e SQL/REGRA acima de 3 s dá ``orcamento_latencia_excedido``."""
    assert ORCAMENTO_LATENCIA_AMIGAO_MS == ORCAMENTO_MS
    soma = c.soma_ms(padrao_sql_ms=1000)
    achados = validar_conjunto(_conjunto_do_amigao(c))
    motivos = [v.motivo for v in achados]
    event("soma=" + ("acima" if soma > ORCAMENTO_MS else "dentro"))
    event(f"cadeia={'total' if c.timeout_total_ms is not None else 'pior_caso'}")
    if soma > ORCAMENTO_MS:
        assert motivos.count("orcamento_latencia_excedido") == 1, (soma, motivos)
    else:
        assert motivos == [], (soma, motivos)
