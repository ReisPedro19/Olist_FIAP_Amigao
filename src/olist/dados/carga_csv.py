"""Carga_CSV: validação dos 8 arquivos do Dataset_Olist (Req 27.1, 27.2, 24.1).

A carga só começa se os oito arquivos existem e têm todas as colunas esperadas.
Se algo faltar, ``validar_arquivos`` levanta ``ErroValidacaoCarga`` com todos os
problemas encontrados (arquivo e colunas), e nada é lido ou gravado.

Os nomes de coluna são os originais do Dataset_Olist, inclusive a grafia
``lenght`` de ``product_name_lenght`` e ``product_description_lenght`` (Req 3.13).
"""

from __future__ import annotations

import csv
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

ENCODING: Final = "utf-8-sig"

#: tabela -> nome do arquivo em ``Database_Olist/``.
ARQUIVOS: Final[Mapping[str, str]] = {
    "customers": "olist_customers_dataset.csv",
    "geolocation": "olist_geolocation_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "order_payments": "olist_order_payments_dataset.csv",
    "order_reviews": "olist_order_reviews_dataset.csv",
    "orders": "olist_orders_dataset.csv",
    "products": "olist_products_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
}

#: tabela -> colunas esperadas, com os nomes originais (Req 24.1, 27.1).
COLUNAS_ESPERADAS: Final[Mapping[str, tuple[str, ...]]] = {
    "customers": (
        "customer_id",
        "customer_unique_id",
        "customer_zip_code_prefix",
        "customer_city",
        "customer_state",
    ),
    "geolocation": (
        "geolocation_zip_code_prefix",
        "geolocation_lat",
        "geolocation_lng",
        "geolocation_city",
        "geolocation_state",
    ),
    "order_items": (
        "order_id",
        "order_item_id",
        "product_id",
        "seller_id",
        "shipping_limit_date",
        "price",
        "freight_value",
    ),
    "order_payments": (
        "order_id",
        "payment_sequential",
        "payment_type",
        "payment_installments",
        "payment_value",
    ),
    "order_reviews": (
        "review_id",
        "order_id",
        "review_score",
        "review_comment_title",
        "review_comment_message",
        "review_creation_date",
        "review_answer_timestamp",
    ),
    "orders": (
        "order_id",
        "customer_id",
        "order_status",
        "order_purchase_timestamp",
        "order_approved_at",
        "order_delivered_carrier_date",
        "order_delivered_customer_date",
        "order_estimated_delivery_date",
    ),
    "products": (
        "product_id",
        "product_category_name",
        "product_name_lenght",  # grafia original do Dataset_Olist (Req 3.13)
        "product_description_lenght",  # grafia original do Dataset_Olist (Req 3.13)
        "product_photos_qty",
        "product_weight_g",
        "product_length_cm",
        "product_height_cm",
        "product_width_cm",
    ),
    "sellers": (
        "seller_id",
        "seller_zip_code_prefix",
        "seller_city",
        "seller_state",
    ),
}


@dataclass(frozen=True)
class ProblemaArquivo:
    """Um arquivo ausente (``ausente=True``) ou com colunas faltando."""

    tabela: str
    arquivo: str
    ausente: bool = False
    colunas_faltantes: tuple[str, ...] = ()

    def descricao(self) -> str:
        if self.ausente:
            return f"{self.arquivo}: arquivo ausente"
        return f"{self.arquivo}: colunas faltantes: {', '.join(self.colunas_faltantes)}"


class ErroValidacaoCarga(Exception):
    """A carga foi interrompida porque falta arquivo ou coluna (Req 27.2)."""

    def __init__(self, problemas: tuple[ProblemaArquivo, ...]) -> None:
        self.problemas = problemas
        linhas = "\n".join(f"- {p.descricao()}" for p in problemas)
        super().__init__(f"Carga interrompida. Verifique os arquivos de entrada:\n{linhas}")


def ler_cabecalho(caminho: Path) -> tuple[str, ...]:
    """Primeira linha do CSV. Arquivo vazio devolve tupla vazia."""
    with caminho.open("r", encoding=ENCODING, newline="") as f:
        return tuple(next(csv.reader(f), ()))


def validar_arquivos(origem: Path) -> dict[str, Path]:
    """Confere os 8 arquivos e as colunas em ``origem`` (Req 27.2).

    Devolve ``tabela -> caminho`` quando tudo está presente. Caso contrário,
    levanta ``ErroValidacaoCarga`` listando cada arquivo ausente e cada coluna
    faltante. Colunas extras são toleradas; a carga usa só as esperadas.
    """
    caminhos: dict[str, Path] = {}
    problemas: list[ProblemaArquivo] = []
    for tabela, nome in ARQUIVOS.items():
        caminho = origem / nome
        if not caminho.is_file():
            problemas.append(ProblemaArquivo(tabela, nome, ausente=True))
            continue
        presentes = set(ler_cabecalho(caminho))
        faltantes = tuple(c for c in COLUNAS_ESPERADAS[tabela] if c not in presentes)
        if faltantes:
            problemas.append(ProblemaArquivo(tabela, nome, colunas_faltantes=faltantes))
            continue
        caminhos[tabela] = caminho
    if problemas:
        raise ErroValidacaoCarga(tuple(problemas))
    return caminhos
