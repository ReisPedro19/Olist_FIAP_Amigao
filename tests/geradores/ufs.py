"""Gerador das 27 UFs brasileiras."""

from __future__ import annotations

from hypothesis import strategies as st

UFS = (
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA",
    "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO",
)  # fmt: skip

ufs = st.sampled_from(UFS)
rotas_uf = st.tuples(ufs, ufs)
