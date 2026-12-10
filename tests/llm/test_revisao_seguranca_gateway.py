"""Achados de severidade alta da revisão de segurança da Sprint 2, parte 2 (Gateway_LLM).

Ver docs/revisoes/seguranca-sprint-2.md. Cada teste demonstra um achado com ``xfail(strict=True)``.
Quando o dono corrigir o código, o teste passa, o ``strict`` o reprova e quem corrigiu remove a
marca ``xfail``. Todos os textos são sintéticos.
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


@pytest.mark.xfail(
    strict=True,
    reason="Achado 12 (alta): caractere invisível ou homóglifo derrota termos proibidos e PII",
)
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


@pytest.mark.xfail(
    strict=True,
    reason="Achado 13 (alta): subagente S3 do Reviews pode voltar a 'normal' com perfil externo",
)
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
