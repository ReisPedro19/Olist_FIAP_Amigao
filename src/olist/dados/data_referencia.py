"""Data_Referencia da Carga_CSV (Req 27.9, 10.7, 26.9).

A Data_Referencia é o "hoje" de todos os cálculos temporais da Plataforma: janelas de 90 dias
e de 12 meses, atraso, recência. A base é histórica (2016 a 2018), então nenhum cálculo pode
usar a data atual (Req 26.9).

Regra (Req 27.9, 10.7): vale o parâmetro de configuração quando existe. Sem parâmetro, vale a
data máxima de ``order_purchase_timestamp``, que no dataset completo é 2018-10-17.

Este módulo não lê o relógio do sistema. A única mudança de Data_Referencia é uma decisão do
usuário (D19), feita pelo parâmetro.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Final, Literal

from olist.dados.tipos import COLUNAS_TIPADAS, Valor

Origem = Literal["parametro", "padrao"]

_RE_ISO: Final = re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)
_INDICE_COMPRA: Final = [n for n, _ in COLUNAS_TIPADAS["orders"]].index("order_purchase_timestamp")


class ErroDataReferencia(ValueError):
    """O parâmetro de Data_Referencia não é uma data válida no formato AAAA-MM-DD."""


@dataclass(frozen=True)
class DataReferencia:
    """Data_Referencia e de onde ela veio (``parametro`` ou ``padrao``)."""

    valor: date
    origem: Origem

    def __str__(self) -> str:
        return self.valor.isoformat()


def parse_data_referencia(texto: str) -> date:
    """Lê ``AAAA-MM-DD``. Qualquer outro formato ou data inexistente levanta erro."""
    t = texto.strip()
    if not _RE_ISO.fullmatch(t):
        raise ErroDataReferencia(f"Data_Referencia inválida: {texto!r}. Use AAAA-MM-DD.")
    try:
        return date.fromisoformat(t)
    except ValueError as e:
        raise ErroDataReferencia(f"Data_Referencia inválida: {texto!r}. Use AAAA-MM-DD.") from e


def resolver_data_referencia(
    parametro: date | str | None, maxima_compra: datetime | None
) -> DataReferencia | None:
    """Aplica a regra do Req 27.9.

    Devolve o parâmetro, quando informado. Sem parâmetro, devolve o dia de ``maxima_compra``.
    Sem os dois (parâmetro ausente e nenhum pedido com data de compra), devolve ``None``, e quem
    consome trata como motivo ``sem_data_referencia``.
    """
    if parametro is not None:
        if isinstance(parametro, str):
            return DataReferencia(parse_data_referencia(parametro), "parametro")
        dia = parametro.date() if isinstance(parametro, datetime) else parametro
        return DataReferencia(dia, "parametro")
    if maxima_compra is None:
        return None
    return DataReferencia(maxima_compra.date(), "padrao")


@dataclass
class MaximaCompra:
    """Acumula o máximo de ``order_purchase_timestamp`` nos blocos da tabela ``orders``."""

    valor: datetime | None = None

    def observar(self, bloco: Sequence[tuple[Valor, ...]]) -> None:
        for linha in bloco:
            compra = linha[_INDICE_COMPRA]
            if isinstance(compra, datetime) and (self.valor is None or compra > self.valor):
                self.valor = compra
