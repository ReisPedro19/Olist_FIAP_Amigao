"""Formatos dos identificadores da Plataforma que o log mostra inteiros (Req 22.8, 22.14).

O Log_Estruturado omite todo texto com formato de chave de API (32 hexadecimais isolados), e a
rota ``GET /v1/log`` ainda troca por ``<mascarado>`` as sequências de dígitos que casam com CPF ou
telefone. Os identificadores que a Plataforma gera ou recebe do dataset caem nos dois filtros por
acaso: o ``seller_id`` do Olist tem 32 hexadecimais, e o ``card_id`` e o ``id_acao`` (``uuid4``)
podem ter dígitos seguidos. Sem eles a decisão não se reconstitui pelo log (Req 22.8) e o seller
não vê a própria ação (Req 22.14).

A isenção é por nome de chave **e** por formato, valor a valor: o texto sob ``card_id`` só sai
inteiro se for um ``card_id`` da Plataforma. Qualquer outro valor sob a mesma chave continua com a
omissão e o mascaramento. Nenhum destes formatos é dado de cliente: o ``seller_id`` é o do próprio
seller, o ``card_id`` do Reviews leva o ``order_id``, que circula em claro (ADR-007, D5), e o
cliente só aparece como ``cliente_pseudo``, que tem regra própria. Os mesmos formatos já valem nas
rotas do Mercado e da Reativação (RAPI-P17) e nas migrações do Estado.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, Final

SELLER_ID_OLIST: Final = re.compile(r"[0-9a-f]{32}")
#: ``usuario_id`` do seller (``api.identidade.PREFIXO_SELLER`` mais o ``seller_id`` do Olist).
USUARIO_SELLER: Final = re.compile(r"seller:[0-9a-f]{32}")
#: ``card_id`` de cada agente: Amigão e Reativação (16 hexadecimais), Mercado (``op_`` do S3) e
#: Reviews (``card-`` mais o ``caso_id``, ``caso-<tipo>-<order_id>``, ou o caso eliminado).
CARD_ID: Final = re.compile(
    r"card-(?:amigao-[0-9a-f]{16}|reativacao-[0-9a-f]{16}|mercado-op_[0-9a-f]{16}"
    r"|caso-(?:atraso|iminente|avaliacao|mensagem)-(?:[0-9a-f]{32}|eliminado-[1-9][0-9]*))"
)
#: ``id_acao`` do contrato de ações (``format: uuid``), em minúsculas.
ID_ACAO: Final = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")

IDS_DA_PLATAFORMA: Final[Mapping[str, re.Pattern[str]]] = {
    "seller_id": SELLER_ID_OLIST,
    "usuario_id": USUARIO_SELLER,
    "card_id": CARD_ID,
    "id_acao": ID_ACAO,
}


def eh_id_da_plataforma(
    chave: str, valor: Any, formatos: Mapping[str, re.Pattern[str]] = IDS_DA_PLATAFORMA
) -> bool:
    """O ``valor`` sob ``chave`` é um identificador da Plataforma no formato esperado?"""
    formato = formatos.get(chave)
    return formato is not None and isinstance(valor, str) and formato.fullmatch(valor) is not None


__all__ = [
    "CARD_ID",
    "IDS_DA_PLATAFORMA",
    "ID_ACAO",
    "SELLER_ID_OLIST",
    "USUARIO_SELLER",
    "eh_id_da_plataforma",
]
