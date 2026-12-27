"""Property 14: número com leitura de milhar não passa pela leitura de três casas (issue #400).

Requisito: 2.4. Antes da correção, ``valores_do_token`` dava a "1.000", "1,000" e "2,500" duas
leituras (milhar e três casas decimais), e ``numeros_ausentes`` aceitava o número se qualquer uma
estivesse na entrada. Com 1 e 2,5 na entrada, "vendeu 1.000 unidades" passava. Do outro lado,
"1.000" num texto da entrada liberava "1" na saída.

O validador é o real. Sem rede, sem credenciais e sem data atual.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from olist.llm.guardrails import numeros_ausentes, numeros_da_entrada, valores_do_token

_GRUPO = st.integers(0, 999).map(lambda n: f"{n:03d}")


def _formatar(valor: Decimal, separador: str) -> str:
    return format(valor.normalize(), "f").replace(".", separador)


# Feature: olist-ai-agents-marketplace, Property 14: Guardrails de texto gerado
@settings(max_examples=300, deadline=None)
@given(
    inteiro=st.integers(1, 999),
    separador=st.sampled_from([".", ","]),
    grupos=st.lists(_GRUPO, min_size=1, max_size=3),
)
@example(inteiro=1, separador=".", grupos=["000"])
@example(inteiro=1, separador=",", grupos=["000"])
@example(inteiro=2, separador=",", grupos=["500"])
def test_property_14_milhar_nao_usa_leitura_de_tres_casas(
    inteiro: int, separador: str, grupos: list[str]
) -> None:
    """Token de milhar vale só o milhar, na saída e na entrada (Req 2.4)."""
    token = separador.join([str(inteiro), *grupos])
    milhar = Decimal(str(inteiro) + "".join(grupos))
    tres_casas = Decimal(f"{inteiro}.{grupos[0]}")
    texto = f"Você vendeu {token} unidades."

    assert valores_do_token(token) == {milhar}
    # Saída: a leitura de três casas na entrada não libera o milhar.
    assert numeros_ausentes(texto, numeros_da_entrada([tres_casas])) == 1
    assert numeros_ausentes(texto, numeros_da_entrada({"n": milhar})) == 0
    # Entrada: o milhar escrito num texto da entrada não libera a leitura de três casas.
    permitidos = numeros_da_entrada({"t": f"São {token} pedidos."})
    assert tres_casas.normalize() not in permitidos
    assert milhar.normalize() in permitidos


# Feature: olist-ai-agents-marketplace, Property 14: Guardrails de texto gerado
@settings(max_examples=200, deadline=None)
@given(
    separador=st.sampled_from([".", ","]),
    # Última casa diferente de zero: o texto escrito tem exatamente ``n`` casas.
    casas=st.integers(1, 6).flatmap(
        lambda n: st.integers(1, 10**n - 1).filter(lambda v: v % 10).map(lambda v: (v, n))
    ),
    inteiro=st.integers(0, 99_999),
)
@example(separador=",", casas=(125, 3), inteiro=0)
@example(separador=".", casas=(2345, 4), inteiro=1)
def test_property_14_tres_casas_sem_milhar_continuam_valendo(
    separador: str, casas: tuple[int, int], inteiro: int
) -> None:
    """Texto não monetário com casas decimais legítimas ("0,125 kg") segue aceito (Req 2.4)."""
    valor_casas, n = casas
    if n == 3 and 1 <= inteiro <= 999:
        inteiro = 0  # "d{1,3}[.,]ddd" é leitura de milhar, coberta no teste acima.
    valor = Decimal(f"{inteiro}.{valor_casas:0{n}d}")
    saida = f"O peso médio é {_formatar(valor, separador)} kg."
    assert numeros_ausentes(saida, numeros_da_entrada([valor])) == 0
    assert numeros_ausentes(saida, numeros_da_entrada({"t": saida})) == 0


@pytest.mark.parametrize("saida", ["Você vendeu 1.000 unidades.", "1,000 itens", "2,500 itens"])
def test_issue_400_milhar_nao_passa_com_1_e_2_5_na_entrada(saida: str) -> None:
    """Casos da issue #400: com 1 e 2,5 na entrada, os três textos têm um número ausente."""
    assert numeros_ausentes(saida, numeros_da_entrada({"a": 1, "b": 2.5})) == 1
    assert numeros_ausentes(saida, numeros_da_entrada({"t": "Faixa de 1 a 2,5."})) == 1


@pytest.mark.parametrize(("entrada", "saida"), [("1.000", "1"), ("1,000", "1"), ("2,500", "2,5")])
def test_issue_400_milhar_na_entrada_nao_libera_tres_casas(entrada: str, saida: str) -> None:
    """Caso da issue #400: "1.000" num texto da entrada não libera "1" na saída."""
    permitidos = numeros_da_entrada({"t": f"Foram {entrada} pedidos."})
    assert numeros_ausentes(f"Você tem {saida} pedido.", permitidos) == 1
