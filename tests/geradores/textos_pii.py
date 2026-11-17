"""Textos com PII 100% sintéticos, com emojis, para testar o Mascarador_PII.

Nenhum valor vem de dados reais: CPFs usam o prefixo 000, e-mails usam o domínio
reservado ``example.com`` e telefones usam o número fictício 99999-xxxx.
"""

from __future__ import annotations

from dataclasses import dataclass

from hypothesis import strategies as st

NOMES = ("Ana Exemplo", "Bruno Teste", "Carla Ficticia", "Diego Sintetico")
EMOJIS = ("😀", "👍", "😡", "📦", "🚚", "❤️", "⭐")
FRASES = (
    "O produto chegou",
    "Entrega atrasou muito",
    "Gostei da embalagem",
    "Não recebi o pedido",
    "Vendedor atencioso",
    "",
)

_digitos = st.integers(min_value=0, max_value=999)

cpfs = _digitos.flatmap(lambda a: _digitos.map(lambda b: f"000.{a:03d}.{b:03d}-00"))
emails = st.from_regex(r"[a-z]{3,8}\.[a-z]{2,6}", fullmatch=True).map(lambda s: f"{s}@example.com")
telefones = st.integers(min_value=0, max_value=9999).map(lambda n: f"(11) 99999-{n:04d}")
nomes = st.sampled_from(NOMES)

_pii = st.one_of(cpfs, emails, telefones, nomes)


@dataclass(frozen=True)
class TextoComPII:
    """Texto e os trechos de PII sintética que ele contém."""

    texto: str
    pii: tuple[str, ...]


@st.composite
def textos_com_pii(draw: st.DrawFn) -> TextoComPII:
    """Texto de review com 1 a 3 PII sintéticas intercaladas com frases e emojis."""
    itens = draw(st.lists(_pii, min_size=1, max_size=3, unique=True))
    partes: list[str] = []
    for item in itens:
        partes.append(draw(st.sampled_from(FRASES)))
        partes.append(item)
        partes.append(draw(st.sampled_from(EMOJIS)))
    return TextoComPII(texto=" ".join(p for p in partes if p), pii=tuple(itens))
