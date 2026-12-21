"""Reviews S1 Detector_Atraso: Subagente_SQL/REGRA que marca pedidos ``atrasado`` ou ``iminente``.

Contrato de saída: ``contratos/subagentes/reviews_alertas_s1_detector_atraso.json``. Requisitos:
10.1 a 10.7, 10.9 e 48.2, com D-R3 e D-R4 (``categorias_criticas`` vazia por padrão e severidade
de três valores). A entrada é o ``order_ids[]`` do evento ``prazo_vencido`` de um seller.

**Onde está o cálculo.** As datas brutas, as categorias do seller no pedido e o p95 da rota saem do
SQL ``olist/dados/sql/reviews_detector_atraso.sql``, que lê só as visões do Reviews. Este módulo
não abre DuckDB: recebe uma ``FonteConsulta``. O dia de atraso, o estado e a severidade são REGRA,
em inteiros e ``Fraction`` sem arredondar antes de comparar. Nenhum número vem de LLM.

**Atraso (Req 10.1, 10.2).** ``dias_diff`` é a diferença em dias de calendário entre datas sem hora:
Data_Referencia menos a estimativa, ou a entrega menos a estimativa quando o pedido já foi
entregue. ``dias_diff >= 1`` é ``atrasado`` (Atraso_Operacional, não o Atraso_KPI).

**Severidade (Req 10.3, D-R3, D-R4).** Atraso de 1 a ``limite_baixa_dias`` é ``baixa``, até
``limite_media_dias`` é ``media`` e acima é ``alta``. Categoria em ``categorias_criticas`` eleva
a ``alta`` o atraso e o iminente. O iminente é ``baixa`` nas demais categorias. Os limites e a lista
vêm da Configuracao_Agente (``severidade``), sem literal aqui.

**Iminente (Req 10.4).** Pedido não entregue com ``-1 <= dias_diff < 1`` e p95 da rota maior que
``prazo_previsto_dias``. Com ``n_rota`` abaixo de ``limites.amostra_minima`` o p95 é nulo, o pedido
não é marcado e a saída traz o aviso ``p95_amostra_baixa`` (Req 26.4: nunca uma estimativa).

**Descartes (Req 10.5, 10.6, 10.9).** Pedido no prazo, sem estimativa (aviso ``sem_estimativa``),
sem entrega registrada e fora do p95 não gera saída: entra em ``descartados`` com o motivo.
Premissas, a confirmar com o product-owner:

- Req 10.5 e 10.9 divergem para ``canceled`` e ``unavailable`` sem entrega: vale o 10.5, que é o
  específico. Sem data de entrega e com status ``delivered``, ``canceled`` ou ``unavailable``, o
  pedido é descartado (``sem_entrega_registrada``). Os demais status sem entrega são não
  entregues e usam a Data_Referencia (10.9).
- Pedido já entregue com ``dias_diff >= 1`` é marcado ``atrasado``, como manda o 10.1 (entrega
  menos estimativa). Entregue no prazo é descartado. Entregue nunca é ``iminente``.
- Compra nula, estimativa anterior à compra ou entrega anterior à compra fazem o pedido
  ``dados_inconsistentes`` e ele fica fora (Req 27.8), pois o contrato exige ``prazo_previsto_dias``
  maior ou igual a zero.

**Data_Referencia (Req 10.7).** Sem argumento, o SQL usa o máximo de ``order_purchase_timestamp``.
Nenhuma consulta usa a data atual, e este módulo não lê relógio.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Final, Literal

from olist.dados.repositorio import FonteConsulta

CONSULTA: Final = "reviews_detector_atraso"

#: Req 10.5: sem data de entrega, estes status não são "não entregues": são descartados.
STATUS_SEM_ENTREGA_DESCARTADOS: Final = frozenset({"delivered", "canceled", "unavailable"})

#: Req 10.4: o iminente cobre ``-1 <= dias_diff < 1``. Não é parâmetro calibrável.
DIAS_DIFF_IMINENTE_MIN: Final = -1

Estado = Literal["atrasado", "iminente"]
Severidade = Literal["baixa", "media", "alta"]
Aviso = Literal["p95_amostra_baixa", "sem_estimativa"]
MotivoDescarte = Literal[
    "no_prazo",
    "sem_estimativa",
    "sem_entrega_registrada",
    "dados_inconsistentes",
    "nao_encontrado",
]

_CENTESIMO: Final = Decimal("0.01")


class ErroDetectorAtraso(RuntimeError):
    """Resultado do SQL inconsistente."""


@dataclass(frozen=True)
class ParametrosDetector:
    """Parametros_Calibraveis do Detector_Atraso (Req 10.3, 48.2, D-R3).

    ``limite_baixa_dias`` e ``limite_media_dias`` são ``severidade.limite_baixa_dias`` (3) e
    ``severidade.limite_media_dias`` (7). ``categorias_criticas`` é a lista
    ``severidade.categorias_criticas`` (vazia por padrão). ``amostra_minima`` é
    ``limites.amostra_minima`` (30), herdado da Global.
    """

    limite_baixa_dias: int
    limite_media_dias: int
    categorias_criticas: frozenset[str]
    amostra_minima: int

    def __post_init__(self) -> None:
        if not 1 <= self.limite_baixa_dias < self.limite_media_dias:
            raise ValueError("limites de severidade devem cumprir 1 <= baixa < media")
        if self.amostra_minima < 1:
            raise ValueError("amostra_minima deve ser maior que zero")

    @classmethod
    def de_configuracao(
        cls,
        *,
        limite_baixa_dias: int,
        limite_media_dias: int,
        categorias_criticas: Sequence[str],
        amostra_minima: int,
    ) -> ParametrosDetector:
        return cls(
            int(limite_baixa_dias),
            int(limite_media_dias),
            frozenset(categorias_criticas),
            int(amostra_minima),
        )

    @classmethod
    def de_valores(cls, valores: Mapping[str, Any]) -> ParametrosDetector:
        """Valores efetivos do Reviews (``ConfiguracaoEfetiva.valores``)."""
        try:
            severidade = valores["severidade"]
            return cls.de_configuracao(
                limite_baixa_dias=severidade["limite_baixa_dias"],
                limite_media_dias=severidade["limite_media_dias"],
                categorias_criticas=severidade.get("categorias_criticas") or (),
                amostra_minima=valores["limites"]["amostra_minima"],
            )
        except (KeyError, TypeError, AttributeError) as erro:
            raise ErroDetectorAtraso("A configuração efetiva do Reviews está incompleta.") from erro

    def severidade_do_atraso(self, dias_diff: int, categorias: Sequence[str]) -> Severidade:
        """Req 10.3: 1 a 3 dias baixa, 4 a 7 média, acima de 7 ou categoria crítica alta."""
        if self.categoria_critica(categorias) or dias_diff > self.limite_media_dias:
            return "alta"
        return "baixa" if dias_diff <= self.limite_baixa_dias else "media"

    def severidade_do_iminente(self, categorias: Sequence[str]) -> Severidade:
        """Req 10.3: iminente é baixa, ou alta em categoria crítica."""
        return "alta" if self.categoria_critica(categorias) else "baixa"

    def categoria_critica(self, categorias: Sequence[str]) -> bool:
        return any(c in self.categorias_criticas for c in categorias)


@dataclass(frozen=True)
class LinhaPedido:
    """Uma linha do SQL: é tudo o que a REGRA precisa. Sem identificador de cliente."""

    order_id: str
    order_status: str
    compra: datetime | None
    estimada: datetime | None
    entregue_em: datetime | None
    categorias: tuple[str, ...]
    n_rota: int
    p95_prazo_rota_dias: float | None


@dataclass(frozen=True)
class PedidoMarcado:
    """Saída do S1 para um pedido, no formato do contrato."""

    order_id: str
    estado: Estado
    dias_diff: int
    severidade_provisoria: Severidade
    prazo_previsto_dias: float
    p95_prazo_rota_dias: float | None
    n_rota: int
    aviso: Aviso | None
    data_referencia: date

    def como_dict(self) -> dict[str, Any]:
        return {
            "order_id": self.order_id,
            "estado": self.estado,
            "dias_diff": self.dias_diff,
            "severidade_provisoria": self.severidade_provisoria,
            "prazo_previsto_dias": self.prazo_previsto_dias,
            "p95_prazo_rota_dias": self.p95_prazo_rota_dias,
            "n_rota": self.n_rota,
            "aviso": self.aviso,
            "data_referencia": self.data_referencia.isoformat(),
        }


@dataclass(frozen=True)
class PedidoDescartado:
    """Pedido que não gera saída (Req 10.5, 10.6). ``aviso`` é o do cálculo, quando há."""

    order_id: str
    motivo: MotivoDescarte
    aviso: Aviso | None = None


@dataclass(frozen=True)
class ResultadoDeteccao:
    """Saída do S1 sobre um lote de pedidos de um seller, em ordem crescente de ``order_id``."""

    marcados: tuple[PedidoMarcado, ...]
    descartados: tuple[PedidoDescartado, ...]
    data_referencia: date

    @property
    def avisos(self) -> tuple[tuple[str, Aviso], ...]:
        """``(order_id, aviso)`` de marcados e descartados, em ordem de ``order_id``."""
        achados = [(p.order_id, p.aviso) for p in self.marcados if p.aviso]
        achados += [(d.order_id, d.aviso) for d in self.descartados if d.aviso]
        return tuple(sorted(achados))

    def como_dict(self) -> dict[str, Any]:
        return {
            "marcados": [p.como_dict() for p in self.marcados],
            "descartados": [
                {"order_id": d.order_id, "motivo": d.motivo, "aviso": d.aviso}
                for d in self.descartados
            ],
            "data_referencia": self.data_referencia.isoformat(),
        }


def _dias(inicio: datetime, fim: datetime) -> float:
    return (fim - inicio).total_seconds() / 86400


def _arredondar(valor: float) -> float:
    return float(Decimal(str(valor)).quantize(_CENTESIMO, rounding=ROUND_HALF_UP))


def dias_diff(
    estimada: datetime, *, data_referencia: date, entregue_em: datetime | None = None
) -> int:
    """Req 10.1: dias de calendário, entre as datas sem hora, entre a estimativa e a entrega (ou a
    Data_Referencia, se o pedido não foi entregue)."""
    fim = entregue_em.date() if entregue_em is not None else data_referencia
    return (fim - estimada.date()).days


def avaliar_pedido(
    linha: LinhaPedido, *, data_referencia: date, parametros: ParametrosDetector
) -> PedidoMarcado | PedidoDescartado:
    """Parte REGRA do S1 sobre um pedido (Req 10.1 a 10.6, 10.9)."""
    if linha.estimada is None:
        return PedidoDescartado(linha.order_id, "sem_estimativa", "sem_estimativa")  # Req 10.6
    entregue = linha.entregue_em is not None
    if not entregue and linha.order_status in STATUS_SEM_ENTREGA_DESCARTADOS:
        return PedidoDescartado(linha.order_id, "sem_entrega_registrada")  # Req 10.5
    compra = linha.compra
    if (
        compra is None
        or linha.estimada < compra
        or (linha.entregue_em is not None and linha.entregue_em < compra)
    ):
        return PedidoDescartado(linha.order_id, "dados_inconsistentes")  # Req 27.8
    prazo_previsto = _dias(compra, linha.estimada)
    diferenca = dias_diff(
        linha.estimada, data_referencia=data_referencia, entregue_em=linha.entregue_em
    )
    p95 = linha.p95_prazo_rota_dias
    aviso_p95: Aviso | None = "p95_amostra_baixa" if p95 is None else None

    def marcar(estado: Estado, severidade: Severidade) -> PedidoMarcado:
        return PedidoMarcado(
            order_id=linha.order_id,
            estado=estado,
            dias_diff=diferenca,
            severidade_provisoria=severidade,
            prazo_previsto_dias=_arredondar(prazo_previsto),
            p95_prazo_rota_dias=None if p95 is None else _arredondar(p95),
            n_rota=linha.n_rota,
            aviso=aviso_p95,
            data_referencia=data_referencia,
        )

    if diferenca >= 1:  # Req 10.2
        return marcar("atrasado", parametros.severidade_do_atraso(diferenca, linha.categorias))
    if not entregue and DIAS_DIFF_IMINENTE_MIN <= diferenca < 1:  # Req 10.4
        if p95 is not None and p95 > prazo_previsto:
            return marcar("iminente", parametros.severidade_do_iminente(linha.categorias))
        return PedidoDescartado(linha.order_id, "no_prazo", aviso_p95)
    return PedidoDescartado(linha.order_id, "no_prazo")


def _linhas(registros: Sequence[Mapping[str, Any]]) -> tuple[LinhaPedido, ...]:
    saida: list[LinhaPedido] = []
    for r in registros:
        n_rota = int(r["n_rota"])
        p95 = r["p95_prazo_rota_dias"]
        if n_rota < 0 or (p95 is not None and float(p95) < 0):
            raise ErroDetectorAtraso("o SQL devolveu p95 ou n_rota negativo")
        saida.append(
            LinhaPedido(
                order_id=str(r["order_id"]),
                order_status=str(r["order_status"]),
                compra=r["order_purchase_timestamp"],
                estimada=r["order_estimated_delivery_date"],
                entregue_em=r["order_delivered_customer_date"],
                categorias=tuple(str(c) for c in (r["categorias"] or ())),
                n_rota=n_rota,
                p95_prazo_rota_dias=None if p95 is None else float(p95),
            )
        )
    return tuple(saida)


def detectar(
    linhas: Sequence[LinhaPedido],
    order_ids: Sequence[str],
    *,
    data_referencia: date,
    parametros: ParametrosDetector,
) -> ResultadoDeteccao:
    """REGRA do S1 sobre as linhas do SQL. Pedido ausente do SQL é ``nao_encontrado``."""
    por_id = {linha.order_id: linha for linha in linhas}
    marcados: list[PedidoMarcado] = []
    descartados: list[PedidoDescartado] = []
    for order_id in sorted(set(order_ids)):
        linha = por_id.get(order_id)
        if linha is None:
            descartados.append(PedidoDescartado(order_id, "nao_encontrado"))
            continue
        r = avaliar_pedido(linha, data_referencia=data_referencia, parametros=parametros)
        (marcados if isinstance(r, PedidoMarcado) else descartados).append(r)  # type: ignore[arg-type]
    return ResultadoDeteccao(tuple(marcados), tuple(descartados), data_referencia)


def executar(
    fonte: FonteConsulta,
    *,
    seller_id: str,
    order_ids: Sequence[str],
    parametros: ParametrosDetector,
    data_referencia: date | None = None,
) -> ResultadoDeteccao:
    """S1 sobre o ``order_ids[]`` do ``prazo_vencido`` de ``seller_id``.

    Sem ``data_referencia``, vale o máximo de ``order_purchase_timestamp`` (Req 10.7), resolvido
    no SQL. Os valores vão como parâmetros da consulta, nunca no texto do SQL.
    """
    ids = sorted(set(order_ids))
    registros = fonte.consultar(
        CONSULTA,
        {
            "seller_id": seller_id,
            "order_ids": ids,
            "data_referencia": data_referencia,
            "amostra_minima": parametros.amostra_minima,
        },
    )
    if not registros:
        referencia = data_referencia
        if referencia is None:
            raise ErroDetectorAtraso("sem pedidos e sem Data_Referencia: não há data a usar")
        return detectar((), ids, data_referencia=referencia, parametros=parametros)
    referencia = registros[0]["data_referencia"]
    if data_referencia is not None and referencia != data_referencia:
        raise ErroDetectorAtraso("o SQL devolveu outra Data_Referencia")
    return detectar(_linhas(registros), ids, data_referencia=referencia, parametros=parametros)
