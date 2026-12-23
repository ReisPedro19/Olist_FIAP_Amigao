"""Apoio dos testes da caixa de entrada (tarefa 17.1): Cards ``review_caso`` variados, a partir dos
exemplos de ``contratos/esquema_card/card.json``, e um repositório em memória.

Sem rede, sem credenciais e sem data atual.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any, Final

from olist.api.montador_card import violacoes_do_card
from olist.nucleo.casos import ServicoCasos
from tests.nucleo.apoio_acoes import REVIEW, REVIEW_ESCALADO, exemplo

BASE: Final = datetime(2018, 8, 20, 9, 0, tzinfo=UTC)
TIPOS_DO_MODO: Final = {"proativo": ("atraso", "iminente"), "reativo": ("avaliacao", "mensagem")}
RASCUNHO: Final = {
    "rascunho_id": "rasc-9999",
    "versao": 1,
    "resumo": "Resumo do caso.",
    "resposta": "Olá. Estamos acompanhando o seu pedido.",
    "tom": "neutro",
    "checks": [],
    "status": "proposto",
}


def card_do_caso(
    n: int,
    *,
    seller_id: str = "seller_001",
    tipo: str = "atraso",
    severidade: str = "media",
    status: str = "aberto",
    aberto_ha_dias: int = 0,
    minutos: int = 0,
    com_rascunho_indevido: bool = False,
) -> dict[str, Any]:
    """Card ``review_caso`` válido no Esquema_Card 1.1, com os campos que a caixa de entrada usa."""
    escalado = status == "escalado"
    card = exemplo(REVIEW_ESCALADO if escalado else REVIEW)
    modo = "proativo" if tipo in TIPOS_DO_MODO["proativo"] else "reativo"
    corpo = card["corpo"]
    card.update(card_id=f"card-caso-{n:04d}", seller_id=seller_id, estado=status)
    corpo.update(caso_id=f"caso-{n:04d}", modo=modo, tipo=tipo, status=status)
    corpo["classificacao"]["severidade"] = severidade
    corpo["tempos"]["aberto_ha_dias"] = aberto_ha_dias
    corpo["tempos"]["aberto_em"] = (BASE + timedelta(minutes=minutos)).isoformat()
    if status == "resolvido":
        card["acoes_permitidas"] = ["feedback_util", "feedback_nao_util"]
    if modo == "proativo":
        corpo["mensagem_cliente"] = ""
    if com_rascunho_indevido:
        corpo["rascunho"] = copy.deepcopy(RASCUNHO)
    return card


def card_ok(card: Mapping[str, Any]) -> bool:
    """Validador de Card dos testes: o mesmo do Montador (esquema e PII)."""
    return not violacoes_do_card(card)


class RepositorioDeCasos:
    """``RepositorioCardsCaso`` em memória."""

    def __init__(self, cards: Sequence[Mapping[str, Any]] = ()) -> None:
        self.cards = [dict(c) for c in cards]

    def listar_por_seller(self, seller_id: str) -> Sequence[Mapping[str, Any]]:
        return [c for c in self.cards if c["seller_id"] == seller_id]

    def obter_por_caso(self, caso_id: str) -> Mapping[str, Any] | None:
        return next((c for c in self.cards if c["corpo"]["caso_id"] == caso_id), None)


def servico(cards: Sequence[Mapping[str, Any]]) -> ServicoCasos:
    return ServicoCasos(repositorio=RepositorioDeCasos(cards), card_valido=card_ok)


def servico_casos_de_exemplo() -> ServicoCasos:
    """Serviço com três casos: um aberto e um escalado do ``seller_001``, e um do ``seller_002``."""
    return servico(
        [
            card_do_caso(1, tipo="atraso", severidade="media"),
            card_do_caso(2, tipo="mensagem", severidade="alta", status="escalado"),
            card_do_caso(3, seller_id="seller_002", tipo="avaliacao", severidade="baixa"),
        ]
    )
