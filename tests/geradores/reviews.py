"""Geradores do Reviews: classificação do S3, listas de termos e textos sem PII real.

Tudo sintético: os termos são palavras comuns de teste e os identificadores são hexadecimais
gerados, sem ``order_id`` nem cliente do dataset.
"""

from __future__ import annotations

from typing import Any

from hypothesis import strategies as st

MOTIVOS = ("atraso", "embalagem", "produto", "frete", "atendimento", "outros")
SENTIMENTOS = ("positivo", "neutro", "negativo")
SEVERIDADES = ("baixa", "media", "alta")

#: Termos fictícios das duas listas fechadas (``termos.critico`` e ``termos.agressivo``).
TERMOS_CRITICOS = ("golpe", "processo judicial", "procon")
TERMOS_AGRESSIVOS = ("idiota", "lixo", "palhacada")
PALAVRAS_NEUTRAS = ("pedido", "chegou", "caixa", "demorou", "obrigado", "produto", "ok")

#: Confianças com os pontos de corte 0,4 e 0,6 e os vizinhos de duas casas.
_BORDAS = (0.0, 0.39, 0.4, 0.41, 0.59, 0.6, 0.61, 1.0)
confiancas = st.one_of(
    st.sampled_from(_BORDAS), st.integers(min_value=0, max_value=100).map(lambda n: n / 100)
)


@st.composite
def classificacoes(draw: st.DrawFn) -> dict[str, Any]:
    """Objeto ``$defs/classificacao`` de ``contratos/comum.json``."""
    return {
        "motivo": draw(st.sampled_from(MOTIVOS)),
        "sentimento": draw(st.sampled_from(SENTIMENTOS)),
        "severidade": draw(st.sampled_from(SEVERIDADES)),
        "confianca_clf": draw(confiancas),
        "contraditorio": draw(st.booleans()),
        "tom_agressivo": draw(st.booleans()),
        "observacao_curta": "Observação sintética.",
        "origem": draw(st.sampled_from(("ia", "regra_proativa"))),
    }


#: ``None`` é a classificação ausente (Req 13.4).
classificacoes_ou_ausente = st.one_of(st.none(), classificacoes())


@st.composite
def textos_de_review(draw: st.DrawFn) -> tuple[str, int, int]:
    """Texto mascarado e as contagens esperadas ``(texto, n_criticos, n_agressivos)``.

    Os termos entram com caixa e espaços variados e sempre como palavra inteira.
    """
    criticos = draw(st.lists(st.sampled_from(TERMOS_CRITICOS), max_size=2))
    agressivos = draw(st.lists(st.sampled_from(TERMOS_AGRESSIVOS), max_size=2))
    neutras = draw(st.lists(st.sampled_from(PALAVRAS_NEUTRAS), max_size=4))
    pecas = [*neutras, *(t.upper() if len(t) % 2 else t for t in criticos), *agressivos]
    pecas = draw(st.permutations(pecas)) if pecas else []
    return " ".join(pecas), len(criticos), len(agressivos)


#: Pseudônimo e caso no formato dos testes: hexadecimal sintético.
pseudonimos = st.binary(min_size=16, max_size=16).map(lambda b: "cp1_" + b.hex())
ids_de_pedido = st.binary(min_size=4, max_size=4).map(lambda b: "ped" + b.hex())
