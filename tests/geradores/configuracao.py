"""Geradores de configuração (design, tabela "Geradores principais": configuração).

A base de todos é a configuração real de ``config/`` (que o teste de fumaça garante válida), então
cada gerador só descreve a mudança. Os geradores devolvem dados, e o teste monta o conjunto com
``copiar_conjunto`` para que um exemplo nunca altere outro.
"""

from __future__ import annotations

import copy
from typing import Any

from hypothesis import strategies as st

from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.modelos import ConjuntoConfiguracao

PROVEDORES_SUPORTADOS = frozenset(
    {"openai", "anthropic", "gemini", "azure_openai", "bedrock", "ollama", "openai_compativel",
     "simulado"}
)  # fmt: skip

_BASE = carregar_conjunto()


def copiar_conjunto() -> ConjuntoConfiguracao:
    """Cópia profunda da configuração real (4 agentes, subagentes e o perfil simulado)."""
    return copy.deepcopy(_BASE)


def conjunto_pequeno() -> ConjuntoConfiguracao:
    """Global e perfis reais mais Amigão e Reviews_Alertas só com o essencial (versionamento)."""
    base = copiar_conjunto()
    return ConjuntoConfiguracao(
        global_=base.global_,
        agentes={
            "amigao": {"agente": "amigao", "tipo": "agente", "limites": {"max_frases": 3}},
            # classificacao_dado_obrigatoria (Req 11.12, achado 13): o Reviews lê texto de cliente
            # e nunca pode sair de dado_sensivel, nem por herança.
            "reviews_alertas": {
                "agente": "reviews_alertas",
                "tipo": "agente",
                "llm": {"classificacao_dado": "dado_sensivel"},
                "subagentes": {"classificador": {"tipo": "subagente_ia"}},
            },
        },
        perfis=base.perfis,
    )


def subagentes_sem_llm() -> list[tuple[str, str]]:
    """Pares (agente, subagente) de tipo SQL ou REGRA da configuração real."""
    return sorted(
        (a, n)
        for a, doc in _BASE.agentes.items()
        for n, sub in doc.get("subagentes", {}).items()
        if sub["tipo"] in {"subagente_sql", "subagente_regra"}
    )


def subagentes_ia() -> list[tuple[str, str]]:
    return sorted(
        (a, n)
        for a, doc in _BASE.agentes.items()
        for n, sub in doc.get("subagentes", {}).items()
        if sub["tipo"] == "subagente_ia"
    )


IDS_DE_AGENTE = sorted(_BASE.agentes)

# ------------------------------------------------------------------ valores inválidos


@st.composite
def chaves_de_api(draw: st.DrawFn) -> str:
    """Texto que casa com um padrão de chave de API do esquema ``sem_chave_em_claro``."""
    padrao = draw(
        st.sampled_from(
            [
                r"sk-[A-Za-z0-9_-]{20,40}",
                r"AKIA[0-9A-Z]{16}",
                r"gh[pousr]_[A-Za-z0-9]{36,50}",
                r"xox[abprs]-[A-Za-z0-9-]{10,30}",
                r"Bearer [A-Za-z0-9._~+/=-]{16,40}",
                r"eyJ[A-Za-z0-9_-]{8,20}\.[A-Za-z0-9_-]{8,20}\.[A-Za-z0-9_-]{8,20}",
                r"[0-9a-f]{32}",
            ]
        )
    )
    return draw(st.from_regex(padrao, fullmatch=True))


provedores_nao_suportados = st.from_regex(r"[a-z][a-z0-9_-]{0,15}", fullmatch=True).filter(
    lambda p: p not in PROVEDORES_SUPORTADOS
)

amostras_minimas_invalidas = st.integers(min_value=-1000, max_value=0)
# Até 200: acima disso o Mercado rejeitaria ranking.confianca_n_alta (padrão 200) com
# limiar_invalido (Req 16.20), e este gerador é de configuração válida.
amostras_minimas_validas = st.integers(min_value=1, max_value=200)

temperaturas_invalidas = st.one_of(
    st.floats(min_value=2.0001, max_value=1e6),
    st.floats(min_value=-1e6, max_value=-0.0001),
)
temperaturas_validas = st.floats(min_value=0, max_value=2)

chaves_desconhecidas = st.from_regex(r"x_[a-z]{3,12}", fullmatch=True)

# Campos obrigatórios da Configuracao_Global que, removidos, geram ``campo_obrigatorio``.
CAMPOS_OBRIGATORIOS_GLOBAIS = ("habilitado", "idioma", "llm", "prompt", "limites", "guardrails")


# ------------------------------------------------------------------ herança (Property 35)


def _bloco(**campos: st.SearchStrategy[Any]) -> st.SearchStrategy[dict[str, Any]]:
    """Dicionário com um subconjunto dos campos (cada um presente ou ausente)."""
    return st.fixed_dictionaries({}, optional=campos)


_llm_parcial = _bloco(
    temperatura=st.floats(min_value=0, max_value=2),
    max_tokens=st.integers(min_value=1, max_value=4000),
    timeout_ms=st.integers(min_value=1, max_value=1500),
    retentativas=st.integers(min_value=0, max_value=3),
    classificacao_dado=st.sampled_from(["normal", "dado_sensivel"]),
)
_limites_parciais = _bloco(
    amostra_minima=st.integers(min_value=1, max_value=500),
    max_frases=st.integers(min_value=1, max_value=10),
)


def _nivel_parcial() -> st.SearchStrategy[dict[str, Any]]:
    """Um nível da herança com campos opcionais; bloco vazio e bloco ausente são distintos."""
    return st.fixed_dictionaries(
        {},
        optional={
            "habilitado": st.booleans(),
            "llm": _llm_parcial,
            "limites": _limites_parciais,
            "idioma": st.sampled_from(["pt-BR", "en-US"]),
        },
    )


#: Caminhos folha comparados contra o oráculo da herança.
CAMINHOS_DA_HERANCA = (
    "habilitado",
    "idioma",
    "llm.temperatura",
    "llm.max_tokens",
    "llm.timeout_ms",
    "llm.retentativas",
    "llm.classificacao_dado",
    "limites.amostra_minima",
    "limites.max_frases",
)

#: Trio (global, agente, subagente). O global parte da Global real, que define todos os caminhos.
trios_de_niveis = st.tuples(_nivel_parcial(), _nivel_parcial(), _nivel_parcial())
