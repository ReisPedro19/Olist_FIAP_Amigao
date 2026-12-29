"""Pseudônimo do cliente (R-09; contratos/comum.json, ``cliente_pseudo``).

``cliente_pseudo = "cp1_" + hex(HMAC-SHA256(chave, customer_unique_id))[:32]``. A chave é a
``PSEUDONIMO_CHAVE`` (mínimo de 32 bytes, nunca em código, log ou configuração). Esta função fica
em ``dados`` porque as visões e os Dados_Sinteticos precisam do pseudônimo e ``dados`` não importa
nenhuma outra camada (ADR-003). A tarefa 11.2 deve reutilizá-la, para haver uma única fórmula.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from typing import Final

from olist.observabilidade.variaveis_ambiente import ler_variavel

PREFIXO: Final = "cp1_"
TAMANHO_MINIMO_CHAVE: Final = 32
VARIAVEL_CHAVE: Final = "PSEUDONIMO_CHAVE"
PADRAO: Final = re.compile(r"^cp1_[0-9a-f]{32}\Z")


class ErroChavePseudonimo(ValueError):
    """Chave ausente ou curta demais. A mensagem nunca traz o valor da chave."""


def chave_do_ambiente() -> bytes:
    """Lê ``PSEUDONIMO_CHAVE`` do ambiente. Levanta ``ErroChavePseudonimo`` se faltar."""
    valor = ler_variavel(VARIAVEL_CHAVE, padrao="")
    if not valor:
        raise ErroChavePseudonimo(
            f"{VARIAVEL_CHAVE} não definida: gere uma chave de 32 bytes aleatórios (.env.example)"
        )
    return valor.encode("utf-8")


def pseudonimo(customer_unique_id: str, chave: bytes) -> str:
    """Pseudônimo ``cp1_<32 hex>`` do ``customer_unique_id``."""
    if len(chave) < TAMANHO_MINIMO_CHAVE:
        raise ErroChavePseudonimo(
            f"a chave de pseudonimização deve ter ao menos {TAMANHO_MINIMO_CHAVE} bytes"
        )
    resumo = hmac.new(chave, customer_unique_id.encode("utf-8"), hashlib.sha256).hexdigest()
    return PREFIXO + resumo[:32]


MENSAGEM_CHAVE_ID: Final = b"olist.chave_id.v1"
PADRAO_CHAVE_ID: Final = re.compile(r"^[0-9a-f]{12}$")


def chave_id(chave: bytes) -> str:
    """Versão da chave: ``hex(HMAC-SHA256(chave, "olist.chave_id.v1"))[:12]`` (ADR-007, D2).
    Muda sozinha quando a chave muda, então o Estado reconhece pseudônimos gravados com outra
    chave. Doze hexadecimais de um HMAC com mensagem fixa não ajudam a achar a chave.
    """
    if len(chave) < TAMANHO_MINIMO_CHAVE:
        raise ErroChavePseudonimo(
            f"a chave de pseudonimização deve ter ao menos {TAMANHO_MINIMO_CHAVE} bytes"
        )
    return hmac.new(chave, MENSAGEM_CHAVE_ID, hashlib.sha256).hexdigest()[:12]
