"""Linhas de base e registro em ``qualidade_linha_base`` (Req 25.8 a 25.17, 25.19).

``v_linhas_base`` (``sql/linhas_base.sql``) calcula as linhas de base de 25.9 a 25.16 sobre o
Dataset_Olist completo, sem Data_Referencia. Ao fim de cada Carga_CSV, ``registrar_linhas_base``
grava, por linha de base, o valor calculado, o de referência e a diferença (em p.p. ou em pontos
de nota), e se a diferença está dentro da tolerância. Fora da tolerância nada é ajustado: a
diferença fica registrada para o PDCA (design, "Tratamento de erros").

Referências: valores verificados do design ("Linhas de base sobre o Dataset_Olist"). A linha de
base declarada de 25.17 (~14% de avaliações baixas sem tratamento) não é reproduzível pelo
dataset e fica só como constante ``DECLARADA_SEM_TRATAMENTO``.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

import duckdb

#: linha_base -> (valor de referência, unidade). Ordem de 25.9 a 25.16.
REFERENCIAS: Final[dict[str, tuple[float, str]]] = {
    "recompra": (3.12, "pp"),  # 25.9 (2.997 de 96.096)
    "compra_unica": (96.88, "pp"),  # 25.10
    "receita_recorrente": (5.90, "pp"),  # 25.11
    "pedidos_entregues": (97.0, "pp"),  # 25.12
    "nota_atrasados": (2.57, "nota"),  # 25.13
    "nota_no_prazo": (4.29, "nota"),  # 25.14
    "avaliacoes_baixas_atrasados": (54.0, "pp"),  # 25.15
    "concentracao_top10_sellers": (67.6, "pp"),  # 25.16 (310 de 3.095 sellers)
}

#: tolerância por unidade: ±0,1 p.p. nas taxas e ±0,01 nas notas.
TOLERANCIA: Final[dict[str, float]] = {"pp": 0.1, "nota": 0.01}

#: 25.17: linha de base declarada pelo relatório, sem cálculo sobre o dataset.
DECLARADA_SEM_TRATAMENTO: Final = 14.0

DDL: Final = (
    "carga_id VARCHAR, linha_base VARCHAR, valor_calculado DOUBLE, valor_referencia DOUBLE, "
    "diferenca DOUBLE, unidade VARCHAR, numerador BIGINT, n BIGINT, dentro_tolerancia BOOLEAN"
)


@dataclass(frozen=True)
class LinhaBase:
    linha_base: str
    valor_calculado: float | None
    valor_referencia: float
    diferenca: float | None
    unidade: str
    numerador: int | None
    n: int

    @property
    def dentro_tolerancia(self) -> bool:
        return self.diferenca is not None and abs(self.diferenca) <= TOLERANCIA[self.unidade] + 1e-9


def calcular_linhas_base(con: duckdb.DuckDBPyConnection) -> tuple[LinhaBase, ...]:
    """Lê ``v_linhas_base`` e compara com ``REFERENCIAS``. Diferença = calculado - referência."""
    linhas = {
        str(r[0]): r
        for r in con.execute(
            "SELECT linha_base, valor_calculado, numerador, n, unidade FROM v_linhas_base"
        ).fetchall()
    }
    resultado = []
    for nome, (referencia, unidade) in REFERENCIAS.items():
        _, valor, numerador, n, unidade_sql = linhas[nome]
        assert unidade_sql == unidade, nome
        calculado = None if valor is None else float(valor)
        diferenca = None if calculado is None else round(calculado - referencia, 6)
        resultado.append(
            LinhaBase(
                nome,
                calculado,
                referencia,
                diferenca,
                unidade,
                None if numerador is None else int(numerador),
                int(n),
            )
        )
    return tuple(resultado)


def carga_id(con: duckdb.DuckDBPyConnection) -> str:
    """Identificador determinístico da carga: hash do Relatorio_Qualidade gravado.

    A mesma entrada gera o mesmo id, então a gravação continua idempotente (Req 27.12).
    """
    h = hashlib.sha256()
    for tabela in ("qualidade_carga", "qualidade_relatorio"):
        for linha in con.execute(f"SELECT * FROM {tabela} ORDER BY ALL").fetchall():  # nosec B608
            h.update(repr(tuple(_normalizar(v) for v in linha)).encode("utf-8"))
    return "carga_" + h.hexdigest()[:16]


def _normalizar(valor: object) -> object:
    return str(valor) if isinstance(valor, Decimal) else valor


def registrar_linhas_base(con: duckdb.DuckDBPyConnection) -> tuple[LinhaBase, ...]:
    """Recalcula as linhas de base e recria ``qualidade_linha_base`` (Req 25.19)."""
    linhas = calcular_linhas_base(con)
    ident = carga_id(con)
    con.execute("DROP TABLE IF EXISTS qualidade_linha_base")
    con.execute(f"CREATE TABLE qualidade_linha_base ({DDL})")
    con.executemany(
        "INSERT INTO qualidade_linha_base VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                ident,
                x.linha_base,
                x.valor_calculado,
                x.valor_referencia,
                x.diferenca,
                x.unidade,
                x.numerador,
                x.n,
                x.dentro_tolerancia,
            )
            for x in linhas
        ],
    )
    return linhas


def formatar_linhas_base(linhas: tuple[LinhaBase, ...]) -> list[str]:
    """Texto pt-BR para o relatório da carga."""
    saida = ["Linhas de base (dataset completo, sem Data_Referencia):"]
    for x in linhas:
        sufixo = " p.p." if x.unidade == "pp" else ""
        if x.valor_calculado is None or x.diferenca is None:
            saida.append(f"  {x.linha_base}: dados insuficientes (n = {x.n})")
            continue
        situacao = "ok" if x.dentro_tolerancia else "FORA DA TOLERÂNCIA"
        saida.append(
            f"  {x.linha_base}: {x.valor_calculado:.2f} (referência {x.valor_referencia:.2f}, "
            f"diferença {x.diferenca:+.2f}{sufixo}, n = {x.n}) {situacao}"
        )
    return saida
