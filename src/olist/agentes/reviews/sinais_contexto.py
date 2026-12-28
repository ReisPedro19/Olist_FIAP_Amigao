"""Sinais de contexto do Card do caso: o ``risco_logistico_alto`` do Amigão (FE Req 24.1, #406).

Req 20.2: o Amigão envia ``risco_logistico_alto`` ao Detector_Atraso. O design de front-end
(tabela "Interações entre agentes") diz o efeito no destino: o sinal é guardado como contexto, e
os casos de pedidos do seller na categoria, com destino em ``destinos_alto_risco``, recebem a nota
"Amigão indicou risco logístico alto nesta rota". A regra de marcação do S1 não muda: a nota só
entra em ``sinais_contexto`` do Card (Esquema_Card 1.1) e não muda corpo, estado nem severidade.

Duas peças:

1. ``CaixaDeSinaisDetector``: consumidor do destino ``detector_atraso`` no Barramento, no molde da
   ``CaixaDeSinais`` da Reativação. Em memória, some no reinício como a Fila de Análise Humana.
2. ``notas_do_caso``: REGRA pura sobre a rota do pedido (seller, UF de origem, UF de destino e
   categorias do seller no pedido, lidas de ``v_reviews_pedido`` e ``v_reviews_item``) e a
   Data_Referencia do Card. Um sinal vale para o caso quando a chave (seller, categoria, UF de
   origem) bate, a UF de destino está em ``destinos_alto_risco`` e a Data_Referencia do Card está
   entre a do sinal e ``valido_ate``, nos dois extremos. Nenhuma leitura usa a data atual.

O resumo é uma frase fixa: não leva payload, seller, UF nem cliente (Property F6, Req 21.1).
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any, Final

from olist.dados.repositorio import FonteLeitura

DESTINO_SINAIS: Final = "detector_atraso"
TIPO_RISCO: Final = "risco_logistico_alto"
ORIGEM_RISCO: Final = "amigao"
#: Texto do design de front-end (nota de sinal), com ponto final como no Esquema_Card 1.1.
RESUMO_RISCO: Final = "Amigão indicou risco logístico alto nesta rota."


class CaixaDeSinaisDetector:
    """Sinais entregues pelo Barramento ao destino ``detector_atraso``. Guarda só os
    ``risco_logistico_alto`` desse destino, em cópia, na ordem de chegada."""

    def __init__(self) -> None:
        self._sinais: list[dict[str, Any]] = []
        self._trava = threading.Lock()

    def receber(self, sinal: Mapping[str, Any]) -> None:
        if sinal.get("destino") != DESTINO_SINAIS or sinal.get("tipo") != TIPO_RISCO:
            return
        with self._trava:
            self._sinais.append(dict(sinal))

    def sinais(self) -> tuple[dict[str, Any], ...]:
        with self._trava:
            return tuple(self._sinais)


@dataclass(frozen=True)
class RotaDoPedido:
    """Rota de um pedido do seller. Sem identificador de cliente."""

    seller_id: str
    ufs_origem: frozenset[str]
    uf_destino: str
    categorias: frozenset[str]


def rota_do_pedido(fonte: FonteLeitura, seller_id: str, order_id: str) -> RotaDoPedido | None:
    """Rota pelas visões do Reviews, só com as colunas necessárias (sem ``cliente_pseudo``).
    ``None`` quando o pedido não tem UF de destino ou item do seller."""
    pedidos = fonte.ler("v_reviews_pedido", ["uf_destino"], {"order_id": order_id})
    itens = fonte.ler(
        "v_reviews_item",
        ["uf_origem", "categoria_canonica"],
        {"order_id": order_id, "seller_id": seller_id},
    )
    ufs_destino = {str(p["uf_destino"]) for p in pedidos if p["uf_destino"]}
    if len(ufs_destino) != 1 or not itens:
        return None
    return RotaDoPedido(
        seller_id=seller_id,
        ufs_origem=frozenset(str(i["uf_origem"]) for i in itens if i["uf_origem"]),
        uf_destino=ufs_destino.pop(),
        categorias=frozenset(
            str(i["categoria_canonica"]) for i in itens if i["categoria_canonica"]
        ),
    )


def _data(valor: Any) -> date | None:
    if not isinstance(valor, str):
        return None
    try:
        return date.fromisoformat(valor)
    except ValueError:
        return None


def sinal_vale_para(sinal: Mapping[str, Any], rota: RotaDoPedido, data_referencia: date) -> bool:
    """REGRA da tabela "Interações entre agentes": chave, destino de risco e validade."""
    payload = sinal.get("payload")
    if (
        sinal.get("tipo") != TIPO_RISCO
        or sinal.get("destino") != DESTINO_SINAIS
        or not isinstance(payload, Mapping)
    ):
        return False
    emitido, valido_ate = _data(sinal.get("data_referencia")), _data(payload.get("valido_ate"))
    destinos = payload.get("destinos_alto_risco")
    return (
        emitido is not None
        and valido_ate is not None
        and emitido <= data_referencia <= valido_ate
        and payload.get("seller_id") == rota.seller_id
        and payload.get("categoria_canonica") in rota.categorias
        and payload.get("uf_origem") in rota.ufs_origem
        and isinstance(destinos, list)
        and rota.uf_destino in destinos
    )


def notas_de_contexto(
    sinais: Iterable[Mapping[str, Any]], rota: RotaDoPedido, data_referencia: date
) -> list[dict[str, str]]:
    """No máximo uma nota de risco: vários sinais da mesma rota dizem a mesma coisa."""
    if any(sinal_vale_para(s, rota, data_referencia) for s in sinais):
        return [{"tipo": TIPO_RISCO, "origem": ORIGEM_RISCO, "resumo": RESUMO_RISCO}]
    return []


def notas_do_caso(
    sinais: Callable[[], Iterable[Mapping[str, Any]]],
    fabrica_fonte: Callable[[], FonteLeitura],
    seller_id: str,
    order_id: str | None,
    data_referencia: date,
) -> list[dict[str, str]]:
    """``sinais_contexto`` do Card do caso. Sem sinal guardado, não lê a fonte. Caso sem pedido
    (reativo, sem ``order_id``) não tem rota e fica sem nota."""
    guardados = tuple(sinais())
    if order_id is None or not guardados:
        return []
    rota = rota_do_pedido(fabrica_fonte(), seller_id, order_id)
    return [] if rota is None else notas_de_contexto(guardados, rota, data_referencia)
