"""Armazém de ``pdca_checkpoint`` no Estado da Plataforma (tarefa 21.4; migração 011).

Fala em primitivos (``observabilidade.pdca.LinhaPdca``) e satisfaz o ``Protocol``
``ArmazemPdca`` por estrutura (ADR-006). Abre um cursor por operação, porque o DuckDB não divide
uma conexão entre threads. ``gravar`` insere ou troca a linha do ``id`` num só comando. Os nomes
de tabela e coluna nas f-strings são constantes deste módulo; todo valor vai como parâmetro.
Sem PII: a tabela não tem ``cliente_pseudo``, ``order_id`` nem ``seller_id``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

import duckdb

from olist.dados.estado import ALIAS_ESTADO, ErroEstado, tem_tabela
from olist.observabilidade.pdca import LinhaPdca

TABELA_PDCA: Final = "pdca_checkpoint"
_COLUNAS: Final = (
    "id, mes, data_referencia, versao_config, retrato, parametros, decisoes, versoes_aprovadas, "
    "fechado, responsavel, fechado_em"
)


class ArmazemPdcaCheckpoint:
    """``pdca_checkpoint``. Exige o Estado anexado e migrado até a 011."""

    def __init__(self, con: duckdb.DuckDBPyConnection) -> None:
        self._con = con

    def _conferir(self, cursor: duckdb.DuckDBPyConnection) -> None:
        if not tem_tabela(cursor, TABELA_PDCA, ALIAS_ESTADO):
            raise ErroEstado("o Estado não tem pdca_checkpoint (migração 011)")

    def listar(self) -> list[LinhaPdca]:
        with self._con.cursor() as cursor:
            self._conferir(cursor)
            linhas = cursor.execute(
                f"SELECT {_COLUNAS} FROM {ALIAS_ESTADO}.{TABELA_PDCA} ORDER BY mes"  # nosec B608
            ).fetchall()
        return [
            (
                str(i),
                str(m),
                d,
                int(v),
                str(r),
                str(p),
                str(de),
                str(va),
                bool(f),
                None if resp is None else str(resp),
                fe,
            )
            for i, m, d, v, r, p, de, va, f, resp, fe in linhas
        ]

    def gravar(self, linha: LinhaPdca | Sequence[object]) -> None:
        with self._con.cursor() as cursor:
            self._conferir(cursor)
            cursor.execute(
                f"INSERT OR REPLACE INTO {ALIAS_ESTADO}.{TABELA_PDCA} ({_COLUNAS}) "  # nosec B608
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                list(linha),
            )


__all__ = ["TABELA_PDCA", "ArmazemPdcaCheckpoint"]
