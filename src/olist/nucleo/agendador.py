"""Agendador: reproduz os eventos de negócio pela Data_Referencia (tarefa 9.3; R-04).

Requisitos: 1.3, 1.4, 1.5 e 18.1. A base é histórica, então os eventos não vêm do relógio: a
mesma Data_Referencia gera sempre os mesmos eventos, na mesma ordem. Este módulo não usa
data nem hora atuais (ADR-003, regra 8). A Data_Referencia entra como argumento.

O núcleo não importa ``dados`` (ADR-003). Os fatos do dia chegam pela porta ``FonteDeFatos``,
que a API liga a um adaptador sobre ``dados.repositorio`` e a ``sinteticos_mensagem``.
Sete eventos nascem aqui, com o payload do design ("Fontes de eventos e Agendador"):

| evento | emitido |
|---|---|
| ``prazo_vencido`` | um por seller com pedidos de prazo vencido: ``{order_ids, data_referencia}`` |
| ``avaliacao_registrada`` | um por avaliação do dia: ``{review_id, order_id}`` |
| ``mensagem_recebida`` | um por mensagem do dia: ``{mensagem_id, order_id}`` |
| ``pedido_entregue`` | um por pedido entregue no dia: ``{order_id, cliente_pseudo}`` |
| ``agendador_diario`` | uma vez por Data_Referencia: ``{data_referencia}`` |
| ``relatorio_semanal`` | quando a Data_Referencia cai em dia ISO 4 (quinta-feira) |
| ``base_atualizada`` | quando há Carga_CSV concluída: ``{carga_id, data_referencia}`` |

Premissa: eventos que valem para a Plataforma toda (``agendador_diario``, ``relatorio_semanal``
e ``base_atualizada``) usam ``seller_id`` igual a ``SELLER_DA_PLATAFORMA``, porque o envelope
exige um seller. A ordem do critério 48.6 vem de ``ordem_eventos.ordenar_eventos``, ponto único
e substituível.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Final, Protocol

from olist.nucleo.ordem_eventos import ordenar_eventos
from olist.nucleo.orquestrador import Evento, Orquestrador, ResultadoEncaminhamento

SELLER_DA_PLATAFORMA: Final = "plataforma"
DIA_ISO_DO_RELATORIO_SEMANAL: Final = 4


@dataclass(frozen=True)
class Fato:
    """Um registro da base no dia. ``dados`` leva só identificadores e ``cliente_pseudo``."""

    identificador: str
    seller_id: str
    dados: Mapping[str, Any]


class FonteDeFatos(Protocol):
    """Porta de leitura dos fatos de uma Data_Referencia. A ordem devolvida não importa."""

    def prazos_vencidos(self, data: date) -> Iterable[Fato]:
        """Pedidos não cancelados, sem caso aberto, com entrega estimada até a data mais 1 dia.

        ``dados`` traz ``order_id``.
        """
        ...

    def avaliacoes_do_dia(self, data: date) -> Iterable[Fato]:
        """``dados`` traz ``review_id`` e ``order_id``."""
        ...

    def mensagens_do_dia(self, data: date) -> Iterable[Fato]:
        """``dados`` traz ``mensagem_id`` e ``order_id``."""
        ...

    def pedidos_entregues_no_dia(self, data: date) -> Iterable[Fato]:
        """``dados`` traz ``order_id`` e ``cliente_pseudo``."""
        ...

    def carga_concluida(self, data: date) -> str | None:
        """Identificador da Carga_CSV concluída para a data, ou ``None``."""
        ...


class Agendador:
    """Gera os eventos de uma Data_Referencia de forma determinística."""

    def __init__(
        self,
        fonte: FonteDeFatos,
        *,
        ordenar: Callable[[Iterable[Evento]], list[Evento]] = ordenar_eventos,
    ) -> None:
        self._fonte = fonte
        self._ordenar = ordenar

    def eventos_do_dia(self, data_referencia: date) -> list[Evento]:
        """Eventos do dia na ordem fixa do critério 48.6, iguais a cada chamada."""
        iso = data_referencia.isoformat()
        eventos: list[Evento] = [
            *self._prazos_vencidos(data_referencia, iso),
            *self._por_fato("avaliacao_registrada", self._fonte.avaliacoes_do_dia(data_referencia)),
            *self._por_fato("mensagem_recebida", self._fonte.mensagens_do_dia(data_referencia)),
            *self._por_fato(
                "pedido_entregue", self._fonte.pedidos_entregues_no_dia(data_referencia)
            ),
            _da_plataforma("agendador_diario", iso, {"data_referencia": iso}),
        ]
        if data_referencia.isoweekday() == DIA_ISO_DO_RELATORIO_SEMANAL:
            eventos.append(_da_plataforma("relatorio_semanal", iso, {"data_referencia": iso}))
        carga_id = self._fonte.carga_concluida(data_referencia)
        if carga_id is not None:
            eventos.append(
                _da_plataforma(
                    "base_atualizada", carga_id, {"carga_id": carga_id, "data_referencia": iso}
                )
            )
        return self._ordenar(eventos)

    def executar_dia(
        self, orquestrador: Orquestrador, data_referencia: date
    ) -> Sequence[ResultadoEncaminhamento]:
        """Gera os eventos do dia e os entrega ao Orquestrador (Req 1.3, 1.4, 1.5, 18.1)."""
        return orquestrador.processar_dia(self.eventos_do_dia(data_referencia), data_referencia)

    def _prazos_vencidos(self, data: date, iso: str) -> list[Evento]:
        por_seller: dict[str, set[str]] = defaultdict(set)
        for fato in self._fonte.prazos_vencidos(data):
            por_seller[fato.seller_id].add(str(fato.dados["order_id"]))
        return [
            Evento(
                tipo="prazo_vencido",
                identificador=seller,
                seller_id=seller,
                payload={"order_ids": sorted(pedidos), "data_referencia": iso},
            )
            for seller, pedidos in por_seller.items()
        ]

    @staticmethod
    def _por_fato(tipo: str, fatos: Iterable[Fato]) -> list[Evento]:
        return [
            Evento(
                tipo=tipo,
                identificador=f.identificador,
                seller_id=f.seller_id,
                payload=dict(f.dados),
            )
            for f in fatos
        ]


def _da_plataforma(tipo: str, identificador: str, payload: Mapping[str, Any]) -> Evento:
    return Evento(
        tipo=tipo,
        identificador=identificador,
        seller_id=SELLER_DA_PLATAFORMA,
        payload=dict(payload),
    )
