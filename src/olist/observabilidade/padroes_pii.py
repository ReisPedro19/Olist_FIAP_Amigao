"""Padrões de PII compartilhados entre o Mascarador_PII (``agentes``) e os guardrails (``llm``).

Motivo da extração (ADR-003): ``agentes`` só importa ``llm.gateway`` e ``llm`` não importa
``agentes``, então nenhuma das duas camadas alcança a outra. ``observabilidade`` é a única
camada que as duas podem importar, e este módulo não tem estado nem dependência. Assim os
padrões de e-mail, CPF, CNPJ, telefone, CEP, endereço, identificador de 32 hexadecimais e
número longo ficam numa fonte única: o que o Mascarador remove é o que o guardrail reprova.

Nomes de pessoa não entram aqui, porque não há padrão para eles. O Mascarador os trata com
listas e regras próprias (``agentes.comum.mascarador_pii``).

Os padrões não sabem de ``cliente_pseudo`` nem de ``order_id``: o identificador de 32
hexadecimais é PII para o guardrail de saída. Quem precisa preservar esses dois valores
(o Mascarador) protege os trechos antes de aplicar os padrões.
"""

from __future__ import annotations

import re
from typing import Final

PADROES_PII: Final[tuple[tuple[str, re.Pattern[str]], ...]] = (
    ("email", re.compile(r"[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63}){1,8}")),
    ("cnpj", re.compile(r"(?<!\d)\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}(?!\d)")),
    ("cpf", re.compile(r"(?<!\d)\d{3}\.?\d{3}\.?\d{3}-?\d{2}(?!\d)")),
    ("telefone", re.compile(r"\+55[\s-]?\(?\d{2}\)?[\s-]?9?\d{4}[\s-]?\d{4}(?!\d)")),
    ("telefone", re.compile(r"\(\d{2}\)\s?9?\d{4}[\s-]?\d{4}(?!\d)")),
    ("telefone", re.compile(r"(?<!\d)\d{2}[\s-]?9\d{4}[\s-]?\d{4}(?!\d)")),
    ("cep", re.compile(r"(?<!\d)\d{5}-\d{3}(?!\d)")),
    ("identificador", re.compile(r"(?<![0-9a-fA-F])[0-9a-f]{32}(?![0-9a-fA-F])")),
    ("numero_longo", re.compile(r"(?<!\d)\d{10,}")),
    (
        "endereco",
        re.compile(
            r"\b(?:rua|avenida|av\.?|alameda|travessa|rodovia|estrada|pra[cç]a)\s{1,8}"
            r"[^\n,.;]{2,60},?\s{0,8}(?:n[º°o.]?\s{0,8})?\d+",
            re.IGNORECASE,
        ),
    ),
)


def categorias_de_pii(texto: str) -> list[str]:
    """Categorias de PII encontradas no texto (sem repetir o valor encontrado)."""
    achadas: list[str] = []
    for categoria, padrao in PADROES_PII:
        if padrao.search(texto) and categoria not in achadas:
            achadas.append(categoria)
    return achadas
