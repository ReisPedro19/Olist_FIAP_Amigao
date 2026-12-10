"""Achados de severidade alta da revisão de segurança da Sprint 2, parte 2 (Gateway_LLM).

Os testes dos achados 12, 13 e 42 são regressão (corrigidos). Todos os textos são sintéticos.
passa, o ``strict`` o reprova e quem corrigiu remove a marca. Todos os textos são sintéticos.
"""

from __future__ import annotations

from typing import Any

import pytest

from olist.llm.guardrails import ConfigGuardrails, validar_texto
from olist.nucleo.configuracao.regras import validar_conjunto
from tests.nucleo.configuracao.test_regras import _agente, _com_perfis, conjunto_basico

ZWSP = "\u200b"
SHY = "\u00ad"
CIRILICO_A = "\u0430"


def test_achado_12_caractere_invisivel_nao_derrota_os_guardrails_de_saida() -> None:
    config = ConfigGuardrails(termos_proibidos=("garantido", "reembolso total"))
    variantes = [
        f"gar{ZWSP}antido",
        f"ga{SHY}rantido",
        f"g{CIRILICO_A}rantido".replace("a", CIRILICO_A),
        f"reembolso{ZWSP} total",
        f"joao@gma{ZWSP}il.com",
        "joao\uff20gmail.com",
    ]
    aprovadas = [v for v in variantes if validar_texto(v, None, config).aprovado]
    assert aprovadas == [], f"{len(aprovadas)} variante(s) passaram pelos guardrails"


@pytest.mark.parametrize(
    ("texto", "regra"),
    [
        (f"gar{ZWSP}antido", "termo_proibido"),
        (f"ga{SHY}rantido", "termo_proibido"),
        (f"g{CIRILICO_A}rantido", "termo_proibido"),
        (f"reembolso{ZWSP} total", "termo_proibido"),
        (f"joao@gma{ZWSP}il.com", "pii"),
        ("joao\uff20gmail.com", "pii"),
        (f"ola{ZWSP}", "caractere_invisivel"),
    ],
)
def test_achado_12_regra_correta_por_variante(texto: str, regra: str) -> None:
    config = ConfigGuardrails(termos_proibidos=("garantido", "reembolso total"))
    assert regra in validar_texto(texto, None, config).regras


def test_achado_12_zwj_so_vale_com_emoji_permitido() -> None:
    texto = "casal \U0001f469\u200d\U0001f467"
    assert "caractere_invisivel" in validar_texto(texto, None, ConfigGuardrails()).regras
    permitido = ConfigGuardrails(emojis_permitidos=True)
    assert "caractere_invisivel" not in validar_texto(texto, None, permitido).regras


def test_achado_12_texto_normal_com_acento_continua_aprovado() -> None:
    assert validar_texto("Sua avaliação é ótima.", None, ConfigGuardrails()).aprovado


def test_achado_13_subagente_do_reviews_nao_rebaixa_dado_sensivel() -> None:
    conjunto: Any = _com_perfis(
        conjunto_basico(
            reviews_alertas=_agente(
                "reviews_alertas",
                llm={"classificacao_dado": "dado_sensivel", "perfil": "ollama-local"},
                subagentes={
                    "classificador": {
                        "tipo": "subagente_ia",
                        "llm": {"classificacao_dado": "normal", "perfil": "openai-gpt"},
                    },
                },
            )
        )
    )
    assert validar_conjunto(conjunto), "o rebaixamento de classificacao_dado não foi rejeitado"


# Achado 42 (reteste, corrigido): invisíveis fora da categoria Cf e letras latinas parecidas
# (U+2800, U+3164, U+115F, U+034F e o i sem ponto) derrotavam termos proibidos e e-mail. Regressão.
@pytest.mark.parametrize(
    "texto",
    [
        "gar\u2800antido",
        "gar\u3164antido",
        "gar\u115fantido",
        "reembolso\u2800 total",
        "joao@gma\u034fil.com",
        "joao@gmail\u2800.com",
        "garant\u0131do",
    ],
)
def test_achado_42_invisivel_fora_de_cf_nao_derrota_os_guardrails(texto: str) -> None:
    config = ConfigGuardrails(termos_proibidos=("garantido", "reembolso total"))
    assert not validar_texto(texto, None, config).aprovado
