"""Plugin do pytest que registra os profiles do Hypothesis (Req 36.6).

Carregado por ``addopts = "-p olist.perfis_hypothesis"`` no ``pyproject.toml``.
Assim o profile ``ci`` existe sem ``tests/conftest.py`` (tarefa 3.5, qa-testes).

Seleção do profile, em ordem:
1. variável ``HYPOTHESIS_PROFILE``;
2. ``ci`` quando ``CI`` está definida (GitHub Actions);
3. ``padrao`` nos demais casos.

Todos os profiles mantêm ``max_examples`` >= 100 e sem prazo (``deadline=None``),
para a suíte não oscilar por tempo de máquina. O relógio é injetado nos testes.
"""

from __future__ import annotations

import os

from hypothesis import HealthCheck, settings

MAX_EXAMPLES_MINIMO = 100

settings.register_profile(
    "ci",
    max_examples=MAX_EXAMPLES_MINIMO,
    deadline=None,
    derandomize=True,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.register_profile("padrao", max_examples=MAX_EXAMPLES_MINIMO, deadline=None)
settings.register_profile("exaustivo", max_examples=1000, deadline=None)


def _nome_do_profile() -> str:
    explicito = os.environ.get("HYPOTHESIS_PROFILE")
    if explicito:
        return explicito
    return "ci" if os.environ.get("CI") else "padrao"


settings.load_profile(_nome_do_profile())
