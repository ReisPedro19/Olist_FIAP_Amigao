"""Gerador de datas: todos os dias da semana e viradas de ano."""

from __future__ import annotations

from datetime import date, timedelta

from hypothesis import strategies as st

# Intervalo do dataset Olist (2016 a 2018), com folga para viradas de ano.
DATA_MIN = date(2016, 1, 1)
DATA_MAX = date(2019, 12, 31)

datas = st.dates(min_value=DATA_MIN, max_value=DATA_MAX)


def datas_no_dia_da_semana(dia: int) -> st.SearchStrategy[date]:
    """Datas em um dia da semana fixo (0 = segunda, 6 = domingo)."""
    return datas.map(lambda d: d + timedelta(days=(dia - d.weekday()) % 7)).filter(
        lambda d: d <= DATA_MAX
    )


dias_da_semana = st.integers(min_value=0, max_value=6).flatmap(datas_no_dia_da_semana)

# 31/12 e 01/01 dos anos do intervalo, para pegar viradas de ano.
viradas_de_ano = st.integers(min_value=DATA_MIN.year, max_value=DATA_MAX.year - 1).flatmap(
    lambda ano: st.sampled_from([date(ano, 12, 31), date(ano + 1, 1, 1)])
)

# Mistura usada como Data_Referencia nos testes de propriedade.
datas_referencia = st.one_of(datas, dias_da_semana, viradas_de_ano)
