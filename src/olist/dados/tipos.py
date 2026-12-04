"""Tipos das colunas e conversão de valores da Carga_CSV (Req 27.3, 27.4, 27.5, 3.13).

Regras:
- valor vazio (ou só espaços) vira ``None`` em qualquer tipo (Req 27.3);
- data vira ``datetime`` e valor monetário vira ``Decimal`` com 2 casas (DECIMAL(12,2));
- valor que não pode ser convertido levanta ``ErroConversao``. Quem chama grava ``None`` e
  registra a falha no Relatorio_Qualidade (Req 27.5);
- os nomes de coluna são os originais do Dataset_Olist, inclusive ``lenght`` (Req 3.13).

Nenhuma função aqui usa o relógio do sistema.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import Enum
from typing import Final

Valor = str | int | float | Decimal | datetime | None


class Tipo(Enum):
    """Tipo lógico de uma coluna. O tipo SQL correspondente fica na coluna ``sql``."""

    TEXTO = "VARCHAR"
    INTEIRO = "INTEGER"
    DOUBLE = "DOUBLE"
    DECIMAL = "DECIMAL(12,2)"
    TIMESTAMP = "TIMESTAMP"

    @property
    def sql(self) -> str:
        return str(self.value)


class ErroConversao(ValueError):
    """O texto não representa um valor válido do tipo pedido."""


_T = Tipo.TEXTO
_I = Tipo.INTEIRO
_D = Tipo.DOUBLE
_M = Tipo.DECIMAL
_TS = Tipo.TIMESTAMP

#: tabela -> (coluna, tipo), na ordem do arquivo. Fonte única das colunas esperadas.
#: CEPs e identificadores ficam como texto para preservar zeros à esquerda.
COLUNAS_TIPADAS: Final[Mapping[str, tuple[tuple[str, Tipo], ...]]] = {
    "customers": (
        ("customer_id", _T),
        ("customer_unique_id", _T),
        ("customer_zip_code_prefix", _T),
        ("customer_city", _T),
        ("customer_state", _T),
    ),
    "geolocation": (
        ("geolocation_zip_code_prefix", _T),
        ("geolocation_lat", _D),
        ("geolocation_lng", _D),
        ("geolocation_city", _T),
        ("geolocation_state", _T),
    ),
    "order_items": (
        ("order_id", _T),
        ("order_item_id", _I),
        ("product_id", _T),
        ("seller_id", _T),
        ("shipping_limit_date", _TS),
        ("price", _M),
        ("freight_value", _M),
    ),
    "order_payments": (
        ("order_id", _T),
        ("payment_sequential", _I),
        ("payment_type", _T),
        ("payment_installments", _I),
        ("payment_value", _M),
    ),
    "order_reviews": (
        ("review_id", _T),
        ("order_id", _T),
        ("review_score", _I),
        ("review_comment_title", _T),
        ("review_comment_message", _T),
        ("review_creation_date", _TS),
        ("review_answer_timestamp", _TS),
    ),
    "orders": (
        ("order_id", _T),
        ("customer_id", _T),
        ("order_status", _T),
        ("order_purchase_timestamp", _TS),
        ("order_approved_at", _TS),
        ("order_delivered_carrier_date", _TS),
        ("order_delivered_customer_date", _TS),
        ("order_estimated_delivery_date", _TS),
    ),
    "products": (
        ("product_id", _T),
        ("product_category_name", _T),
        ("product_name_lenght", _I),  # grafia original (Req 3.13)
        ("product_description_lenght", _I),  # grafia original (Req 3.13)
        ("product_photos_qty", _I),
        ("product_weight_g", _I),
        ("product_length_cm", _I),
        ("product_height_cm", _I),
        ("product_width_cm", _I),
    ),
    "sellers": (
        ("seller_id", _T),
        ("seller_zip_code_prefix", _T),
        ("seller_city", _T),
        ("seller_state", _T),
    ),
}

FORMATO_TIMESTAMP: Final = "%Y-%m-%d %H:%M:%S"
_CASAS = Decimal("0.01")
_LIMITE_DECIMAL = Decimal(10) ** 10  # DECIMAL(12,2): até 10 dígitos antes da vírgula
_INT32_MIN: Final = -(2**31)
_INT32_MAX: Final = 2**31 - 1  # INTEGER do DuckDB tem 32 bits
_RE_INTEIRO: Final = re.compile(r"[+-]?\d+", re.ASCII)
_RE_NUMERO: Final = re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)", re.ASCII)
_RE_DOUBLE: Final = re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?", re.ASCII)


def converter(texto: str, tipo: Tipo) -> Valor:
    """Converte ``texto`` para ``tipo``. Vazio devolve ``None``; inválido levanta erro."""
    t = texto.strip()
    if not t:
        return None
    if tipo is Tipo.TEXTO:
        return texto
    if tipo is Tipo.TIMESTAMP:
        return _timestamp(t)
    if tipo is Tipo.DECIMAL:
        return _decimal(t)
    if tipo is Tipo.INTEIRO:
        if not _RE_INTEIRO.fullmatch(t):
            raise ErroConversao(f"inteiro inválido: {texto!r}")
        inteiro = int(t)
        if not _INT32_MIN <= inteiro <= _INT32_MAX:
            raise ErroConversao(f"inteiro fora de INTEGER (32 bits): {texto!r}")
        return inteiro
    if not _RE_DOUBLE.fullmatch(t):
        raise ErroConversao(f"número inválido: {texto!r}")
    try:
        numero = float(t)
    except ValueError as e:  # pragma: no cover - a regex já garante a forma
        raise ErroConversao(f"número inválido: {texto!r}") from e
    if numero in (float("inf"), float("-inf")):
        raise ErroConversao(f"número fora do intervalo: {texto!r}")
    return numero


def _timestamp(t: str) -> datetime:
    try:
        return datetime.strptime(t, FORMATO_TIMESTAMP)
    except ValueError as e:
        raise ErroConversao(f"data e hora inválidas: {t!r}") from e


def _decimal(t: str) -> Decimal:
    if not _RE_NUMERO.fullmatch(t):
        raise ErroConversao(f"valor decimal inválido: {t!r}")
    try:
        valor = Decimal(t)
        arredondado = valor.quantize(_CASAS, rounding=ROUND_HALF_UP)
        if abs(arredondado) >= _LIMITE_DECIMAL:  # confere depois de arredondar
            raise ErroConversao(f"valor fora de DECIMAL(12,2): {t!r}")
        return arredondado
    except InvalidOperation as e:
        raise ErroConversao(f"valor decimal inválido: {t!r}") from e
