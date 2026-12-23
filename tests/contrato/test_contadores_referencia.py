"""Fixture de referência do contador de frases (Property 57, tarefa 17.3).

A fixture `tests/frontend/contadores.referencia.json` guarda `texto -> frases` calculado por
`contar_frases` do back-end. O teste de propriedade em JS (`contadores.property.test.js`) confere
`contarFrases` da tela contra ela, sem rodar Python no `npm test`. Este teste detecta divergência
futura: se `contar_frases` mudar, a fixture deixa de bater e precisa ser regenerada.

Regenerar: `$env:OLIST_REGENERAR_FIXTURE='1'; pytest tests/contrato/test_contadores_referencia.py`.
"""

from __future__ import annotations

import itertools
import json
import os
from pathlib import Path

from olist.llm.guardrails import contar_frases

FIXTURE = Path(__file__).resolve().parents[1] / "frontend" / "contadores.referencia.json"

_FRAGMENTOS = (
    "Olá",
    "Dr. Silva chegou",
    "Aguardo… e confirmo",
    "Custa R$ 1.234,50 hoje",
    "v1.2.3",
    "www.olist.com",
    "ok",
    "😀 ótimo",
    "Ele disse?!",
    "Fim...",
)
_SEPARADORES = (" ", ". ", "! ", "? ", "… ", "...", "\n", ".\n", ". \n\n", ".", "  ", "\t", ", ")
_ESPACOS_EXOTICOS = (
    "\u00a0",
    "\u2003",
    "\u2028",
    "\u3000",
    "\ufeff",
    "\x85",
    "\x1c",
    "\x0b",
    "\x0c",
    "\r",
)

_MANUAIS = (
    "",
    " ",
    "\n",
    "...",
    "…",
    ".",
    "Olá.",
    "Olá. Tudo bem? Sim! Claro… Certo.",
    "Dr. Silva chegou. Ele sentou.",
    "Dr.Silva chegou.Ele sentou.",
    "Preço de R$ 1.234,50 e frete de 12.5.",
    "a.b.c.d",
    "Linha um\nLinha dois\n\nLinha três",
    "Linha um.\nLinha dois.",
    "Aguardando... Resposta... Final...",
    "Aguardando...Resposta",
    "Fim… Começo",
    "Fim…Começo",
    "  Espaços  no  início.  E  fim.  ",
    "Sem pontuação final",
    "😀 Ótimo produto! 👍 Recomendo.",
    "Texto. \u00a0Com nbsp.",
    "Um.\r\nDois.\r\nTrês.",
)


def casos() -> list[str]:
    """Textos de referência determinísticos: manuais, combinações e espaços exóticos."""
    combinados = [
        a + sep + b for a, sep, b in itertools.product(_FRAGMENTOS, _SEPARADORES, _FRAGMENTOS)
    ]
    exoticos = [f"Um.{e}Dois" for e in _ESPACOS_EXOTICOS] + [
        f"Um{e}Dois." for e in _ESPACOS_EXOTICOS
    ]
    return list(dict.fromkeys([*_MANUAIS, *combinados, *exoticos]))


def tabela() -> list[dict[str, object]]:
    return [{"texto": t, "frases": contar_frases(t)} for t in casos()]


def test_fixture_de_contagem_de_frases_igual_ao_backend() -> None:
    """Req 41.6, 43.3, 43.4; Property 57: a fixture usada pelo front-end é igual ao back-end."""
    if os.environ.get("OLIST_REGENERAR_FIXTURE") == "1":
        FIXTURE.write_text(
            json.dumps(tabela(), ensure_ascii=False, indent=0) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    gravada = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert gravada == tabela()
    assert len(gravada) >= 1000
