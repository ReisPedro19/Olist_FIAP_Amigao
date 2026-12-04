"""Geradores da Carga_CSV: linhas dos oito arquivos do Dataset_Olist.

Dois estilos:

- ``linhas_validas``: cada célula traz o texto do CSV e o valor Python esperado após a carga.
  Serve ao round-trip (Property 31) e à conversão (Property 30).
- ``linhas_brutas``: só texto, misturando valores válidos, vazios e inválidos, com chaves de
  um conjunto pequeno para gerar duplicidades, órfãos e pedidos inconsistentes. Serve à
  idempotência (Property 32).

Nenhum gerador usa a data atual.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from hypothesis import strategies as st

from olist.dados.carga_csv import ARQUIVOS
from olist.dados.tipos import COLUNAS_TIPADAS, FORMATO_TIMESTAMP, Tipo, Valor

#: (texto no CSV, valor esperado depois da carga)
Celula = tuple[str, Valor]

INT_MAX = 2_147_483_647  # limite do INTEGER do DuckDB
#: DECIMAL(12,2): até 10 dígitos antes da vírgula
CENTAVOS_MAX = 10**12 - 1

# Sem surrogates (não existem em UTF-8) e sem NUL.
_alfabeto = st.characters(blacklist_categories=("Cs",), blacklist_characters="\x00")
_alfabeto_sem_quebra = st.characters(
    blacklist_categories=("Cs",),
    blacklist_characters="\x00\r\n\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029",
)

#: nomes de categoria no estilo do dataset, com acento e variações de caixa e separador.
nomes_categoria = st.one_of(
    st.sampled_from(
        [
            "cama_mesa_banho",
            "Cama Mesa Banho",
            "CAMA-MESA-BANHO",
            "beleza_saude",
            "Beleza & Saúde",
            "informática_acessórios",
            "informatica acessorios",
            "pcs",
            "PCs",
            "  pcs  ",
            "___",
            "",
        ]
    ),
    st.text(alphabet=_alfabeto, max_size=30),
)


def textos(*, sem_quebra_de_linha: bool = False) -> st.SearchStrategy[str]:
    """Texto não vazio (nem só espaços), que a carga preserva como está."""
    alfabeto = _alfabeto_sem_quebra if sem_quebra_de_linha else _alfabeto
    return st.text(alphabet=alfabeto, min_size=1, max_size=30).filter(lambda t: t.strip() != "")


def _inteiros() -> st.SearchStrategy[Celula]:
    return st.integers(min_value=-INT_MAX, max_value=INT_MAX).map(lambda i: (str(i), i))


def _doubles() -> st.SearchStrategy[Celula]:
    return st.floats(allow_nan=False, allow_infinity=False).map(lambda f: (repr(f), f))


def _decimais() -> st.SearchStrategy[Celula]:
    return st.integers(min_value=-CENTAVOS_MAX, max_value=CENTAVOS_MAX).map(
        lambda c: (format(Decimal(c).scaleb(-2), "f"), Decimal(c).scaleb(-2))
    )


def _timestamps(minimo: datetime, maximo: datetime) -> st.SearchStrategy[Celula]:
    return st.datetimes(min_value=minimo, max_value=maximo).map(
        lambda d: (d.strftime(FORMATO_TIMESTAMP), d.replace(microsecond=0))
    )


def celula_valida(
    tipo: Tipo,
    *,
    sem_quebra_de_linha: bool = False,
    minimo: datetime = datetime(1900, 1, 1),
    maximo: datetime = datetime(2100, 1, 1),
) -> st.SearchStrategy[Celula]:
    """Célula de um valor válido (ou vazio, que vira nulo) para o ``tipo``."""
    if tipo is Tipo.TEXTO:
        valido = textos(sem_quebra_de_linha=sem_quebra_de_linha).map(lambda t: (t, t))
    elif tipo is Tipo.INTEIRO:
        valido = _inteiros()
    elif tipo is Tipo.DOUBLE:
        valido = _doubles()
    elif tipo is Tipo.DECIMAL:
        valido = _decimais()
    else:
        valido = _timestamps(minimo, maximo)
    return st.one_of(valido, st.just(("", None)))


def linhas_validas(
    tabela: str, *, max_linhas: int = 4, sem_quebra_de_linha: bool = False
) -> st.SearchStrategy[list[tuple[Celula, ...]]]:
    """Linhas válidas de ``tabela``, na ordem das colunas de ``COLUNAS_TIPADAS``."""
    linha = st.tuples(
        *(
            celula_valida(tipo, sem_quebra_de_linha=sem_quebra_de_linha)
            for _, tipo in COLUNAS_TIPADAS[tabela]
        )
    )
    return st.lists(linha, max_size=max_linhas)


# --- linhas brutas (válidas, vazias e inválidas) --------------------------------------------

_CHAVES = ("a", "b", "c", "d")
# Fora do conjunto: inteiro acima de INT32 e decimal que estoura ao arredondar. Hoje derrubam a
# gravação (bug aberto, coberto pelos xfail da Property 30). Voltam ao conjunto quando corrigido.
_LIXO = ("abc", "1,5", "2017-13-45 00:00:00", "NaN", "1e999", " ", "-")
_dia = datetime(2018, 1, 1), datetime(2018, 1, 4)  # intervalo curto: dá entregas antes da compra


def celula_bruta(nome: str, tipo: Tipo) -> st.SearchStrategy[str]:
    """Texto de uma célula: valor válido, vazio ou lixo. Texto vem de um conjunto pequeno."""
    if tipo is Tipo.TEXTO:
        if nome == "product_category_name":
            return nomes_categoria
        return st.one_of(st.sampled_from(_CHAVES), textos(sem_quebra_de_linha=True))
    texto = celula_valida(tipo, minimo=_dia[0], maximo=_dia[1]).map(lambda c: c[0])
    return st.one_of(texto, texto, st.sampled_from(_LIXO))


def linhas_brutas(tabela: str, *, max_linhas: int = 4) -> st.SearchStrategy[list[tuple[str, ...]]]:
    linha = st.tuples(*(celula_bruta(n, t) for n, t in COLUNAS_TIPADAS[tabela]))
    return st.lists(linha, max_size=max_linhas)


# --- escrita ---------------------------------------------------------------------------------


def renderizar_csv(colunas: tuple[str, ...], linhas: list[tuple[str, ...]]) -> str:
    """Texto CSV com cabeçalho. Campos com vírgula, aspas e quebra de linha vão entre aspas."""
    saida = io.StringIO(newline="")
    escritor = csv.writer(
        saida, lineterminator="\r\n"
    )  # RFC 4180: \r e \n isolados vão entre aspas
    escritor.writerow(colunas)
    escritor.writerows(linhas)
    return saida.getvalue()


def escrever_origem(origem: Path, linhas_por_tabela: dict[str, list[tuple[str, ...]]]) -> Path:
    """Escreve os 8 arquivos em ``origem``. Tabela ausente do dicionário fica só com cabeçalho."""
    for tabela, nome in ARQUIVOS.items():
        colunas = tuple(n for n, _ in COLUNAS_TIPADAS[tabela])
        texto = renderizar_csv(colunas, linhas_por_tabela.get(tabela, []))
        with (origem / nome).open("w", encoding="utf-8", newline="") as f:
            f.write(texto)
    return origem
