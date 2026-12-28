"""Reviews: abertura de caso (R-06), ``caso_review``, tempo até a primeira resposta e ``caso.novo``.

Requisitos: 10.8, 15.1, 15.2, 15.5 e 15.7. Este módulo é REGRA: não chama LLM, não abre DuckDB
(usa o ``ArmazemCasoReview`` do Estado, ADR-007) e não lê o relógio do sistema. A hora vem do
relógio injetado e o "há quantos dias" vem da Data_Referencia.

**Abertura.** Há dois modos (R-06):

- *Proativo* (Req 10.8): cada pedido ``atrasado`` ou ``iminente`` marcado pelo S1 abre um caso
  ``tipo = atraso`` ou ``iminente``, com a severidade provisória do S1, antes de o cliente avaliar.
- *Reativo* (Req 15.1): a avaliação classificada abre um caso ``tipo = avaliacao``. A regra de
  abertura (F-D1, provisória) é nota 1 ou 2, ou qualquer nota com comentário. A severidade vem da
  classificação, que o chamador já fez (Req 15.5 manda emitir o evento depois de classificar).

**Idempotência.** O ``caso_id`` é composto por ``tipo`` e ``order_id`` (``caso-<tipo>-<order_id>``,
ADR-007). Abrir de novo o mesmo par
devolve o caso existente (``criado = False``) e não emite um segundo ``caso.novo``.

**Evento ``caso.novo`` (Req 15.5).** Depois de gravar, o módulo pede o Card ao
``ConstrutorCard`` injetado (o Montador valida contra o Esquema_Card 1.1) e publica um
``EventoCasoNovo`` (a composição o converte em ``EventoSse``) com ``dados = {"card": ...}`` e o
``seller_id`` do caso. Se o Card ou a publicação falhar, o caso continua gravado (a caixa de
entrada lê o Estado), nada é relançado e o Log_Estruturado recebe só o ``caso_id`` e o tipo de
falha.

**Tempo até a primeira resposta (Req 15.2, 15.7).** ``registrar_acao`` grava
``primeira_resposta_em`` uma única vez, com a hora do relógio injetado, na primeira ação que
conta. Premissa a confirmar com o product-owner: o Req 15.7 diz "primeira ação do seller", e o
Esquema_Card 1.1 (``corpo_review_caso.json``, ``tempos.primeira_resposta_em``) diz "primeira
ação ``aprovar``". O Esquema_Card prevalece (R-01 a R-22): ``ACOES_PRIMEIRA_RESPOSTA`` é
``{"aprovar"}``, e o construtor aceita outro conjunto se a decisão mudar.

**Estado do caso (#405; Req 18.5, 20.14; design, "Ciclos de vida dos Cards").** ``caso_review``
acompanha a máquina de estados do Card ``review_caso``: o caso nasce ``aberto``, ou ``escalado``
quando o S5 escala na abertura (``escalado``/``escalados``), e ``mudar_estado`` grava cada
transição que o Serviço de Ações aceita (``aberto -> em_tratamento -> resolvido`` ou
``escalado``). ``estado_desde`` guarda a Data_Referencia da última mudança, nunca a data atual:
``v_politica_contato`` a expõe e o bloqueio de contato do caso vence pela validade do Req 20.14.
Quem não informa a Data_Referencia grava ``estado_desde`` nulo, e o bloqueio não vence (falha
fechada). Decisão provisória em ``docs/decisoes/ciclo-do-caso-review.md``.

**Privacidade.** O cliente só aparece como ``cliente_pseudo``. Nenhuma mensagem de erro nem
registro de log repete o pseudônimo, o ``order_id`` ou texto do cliente.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from typing import Any, Final, Literal, NamedTuple, Protocol

from olist.agentes.comum.pseudonimo import eh_pseudonimo
from olist.agentes.reviews.s1_detector_atraso import PedidoMarcado
from olist.observabilidade.log_estruturado import LogEstruturado

AGENTE: Final = "reviews_alertas"
TIPO_EVENTO_NOVO_CASO: Final = "caso.novo"
# Campos de identificador que o Log_Estruturado nao omite (ADR-007 7): `caso_id` e
# `caso-<tipo>-<order_id>`. A isencao e por nome de chave, e texto livre segue omitido.
CHAVES_ISENTAS_DO_LOG: Final = frozenset({"caso_id", "order_id"})
EVENTO_CASO_ABERTO: Final = "caso_aberto"
EVENTO_CASO_NAO_ABERTO: Final = "caso_nao_aberto"
EVENTO_CASO_NOVO_NAO_PUBLICADO: Final = "caso_novo_nao_publicado"
EVENTO_PRIMEIRA_RESPOSTA: Final = "caso_primeira_resposta"
EVENTO_ESTADO_ALTERADO: Final = "caso_estado_alterado"

#: Esquema_Card 1.1 prevalece sobre o texto do Req 15.7 (ver o docstring do módulo).
ACOES_PRIMEIRA_RESPOSTA: Final = frozenset({"aprovar"})
#: F-D1 (provisório): avaliação com nota até este valor abre caso, com ou sem comentário.
NOTA_MAXIMA_QUE_ABRE: Final = 2
NOTA_MINIMA: Final = 1
NOTA_MAXIMA: Final = 5

Modo = Literal["proativo", "reativo"]
TipoCaso = Literal["atraso", "iminente", "avaliacao", "mensagem"]
Severidade = Literal["baixa", "media", "alta"]

_TIPO_POR_ESTADO_S1: Final[Mapping[str, TipoCaso]] = {"atrasado": "atraso", "iminente": "iminente"}
_ESTADO_INICIAL: Final = "aberto"
_ESTADO_ESCALADO: Final = "escalado"
#: Estados do caso (CHECK de ``caso_review``, ``corpo_review_caso.json#/status``).
ESTADOS_CASO: Final = frozenset({"aberto", "em_tratamento", "escalado", "resolvido"})


class ErroAberturaCaso(ValueError):
    """Entrada inválida para abrir ou atualizar um caso. A mensagem nunca traz valor de dado."""


@dataclass(frozen=True)
class CasoAberto:
    """Caso em primitivos, como o Card ``review_caso`` o enxerga. Sem texto do cliente."""

    caso_id: str
    order_id: str | None
    cliente_pseudo: str
    seller_id: str
    modo: Modo
    tipo: TipoCaso
    status: str
    severidade: Severidade
    aberto_em: datetime
    primeira_resposta_em: datetime | None = None

    def tempo_ate_primeira_resposta(self) -> timedelta | None:
        """Req 15.2: ``primeira_resposta_em - aberto_em``, ou ``None`` antes da primeira ação."""
        if self.primeira_resposta_em is None:
            return None
        return self.primeira_resposta_em - self.aberto_em

    def aberto_ha_dias(self, data_referencia: date) -> int:
        """Dias de calendário entre a abertura e a Data_Referencia (nunca negativo)."""
        return max((data_referencia - self.aberto_em.date()).days, 0)


@dataclass(frozen=True)
class ResultadoAbertura:
    """``criado = False`` quando o par ``(tipo, order_id)`` já tinha caso."""

    caso: CasoAberto
    criado: bool
    evento_publicado: bool


class LinhaCaso(NamedTuple):
    """Linha de ``caso_review``, com os mesmos campos e a mesma ordem de ``LinhaCasoReview``.

    A matriz do ADR-003 impede ``agentes`` de importar ``dados.estado``: a raiz de composição liga o
    ``ArmazemCasoReview`` a este contrato por tipagem estrutural.
    """

    id: str
    order_id: str | None
    cliente_pseudo: str
    chave_id: str
    estado: str
    severidade: str
    status: str
    aberto_em: datetime
    primeira_resposta_em: datetime | None
    modo: str
    tipo: str
    rascunho_versao: int | None
    estado_desde: date | None = None


class ArmazemCasos(Protocol):
    """O que o módulo usa do ``ArmazemCasoReview`` (``olist.dados.estado``, ADR-007)."""

    def gravar(self, linha: LinhaCaso) -> None: ...

    def obter(self, id_: str) -> LinhaCaso | None: ...

    def registrar_primeira_resposta(self, id_: str, ts: datetime) -> bool: ...

    def mudar_estado(self, id_: str, estado: str, desde: date) -> bool: ...


ConstrutorCard = Callable[[CasoAberto], Mapping[str, Any]]
"""Monta o Card ``review_caso`` validado (``MontadorCard``). Quem chama o injeta."""


@dataclass(frozen=True)
class EventoCasoNovo:
    """Mesmos campos de ``EventoSse``. A composição converte (``agentes`` não importa ``api``)."""

    id: str
    tipo: str
    dados: Mapping[str, Any]
    seller_id: str


PublicarEvento = Callable[[EventoCasoNovo], None]
"""Publica o evento no ``PublicadorEventos`` do SSE (``olist.api.rotas.stream``)."""


def deve_abrir_por_avaliacao(nota: int, *, tem_comentario: bool) -> bool:
    """F-D1 (provisório, Req 15.1): nota 1 ou 2, ou qualquer nota com comentário."""
    if (
        isinstance(nota, bool)
        or not isinstance(nota, int)
        or not NOTA_MINIMA <= nota <= NOTA_MAXIMA
    ):
        raise ErroAberturaCaso("A nota da avaliação deve ser um inteiro de 1 a 5.")
    return nota <= NOTA_MAXIMA_QUE_ABRE or tem_comentario


def id_do_caso(tipo: str, order_id: str) -> str:
    """Identificador estável do caso: ``caso-<tipo>-<order_id>``.

    O ``order_id`` circula em claro (ADR-007, D5), então compor o id com ele não é derivar um
    identificador. O mesmo ``(tipo, order_id)`` gera sempre o mesmo id (Req 15.1).
    """
    return f"caso-{tipo}-{order_id}"


def _so_data(valor: date | None) -> date | None:
    """Data_Referencia como ``date`` (um ``datetime`` perde a hora). ``None`` continua ``None``."""
    if isinstance(valor, datetime):
        return valor.date()
    return valor


def _aware(ts: datetime) -> datetime:
    """O Estado guarda UTC sem fuso; a leitura volta ingênua, então devolve em UTC."""
    return ts.replace(tzinfo=UTC) if ts.tzinfo is None else ts.astimezone(UTC)


class AbridorDeCasos:
    """Abre casos, grava ``caso_review``, registra a primeira resposta e emite ``caso.novo``."""

    def __init__(
        self,
        *,
        armazem: ArmazemCasos,
        relogio: Callable[[], datetime],
        chave_id: Callable[[], str],
        construtor_card: ConstrutorCard,
        publicar: PublicarEvento,
        log: LogEstruturado,
        acoes_primeira_resposta: Collection[str] = ACOES_PRIMEIRA_RESPOSTA,
    ) -> None:
        self._armazem = armazem
        self._relogio = relogio
        self._chave_id = chave_id
        self._construtor_card = construtor_card
        self._publicar = publicar
        self._log = log
        self._acoes = frozenset(acoes_primeira_resposta)

    # ------------------------------------------------------------------------------ abertura
    def abrir_proativo(
        self,
        marcado: PedidoMarcado,
        *,
        cliente_pseudo: str,
        seller_id: str,
        correlacao: str,
        data_referencia: date | None = None,
        escalado: bool = False,
    ) -> ResultadoAbertura:
        """Req 10.8: caso ``proativo`` do pedido que o S1 marcou ``atrasado`` ou ``iminente``.

        ``escalado``: o S5 decidiu escalar, e o caso já nasce ``escalado`` (design, ciclo do caso).
        ``data_referencia`` vira ``estado_desde`` (#405)."""
        tipo = _TIPO_POR_ESTADO_S1.get(marcado.estado)
        if tipo is None:
            raise ErroAberturaCaso("O estado do pedido não abre caso proativo.")
        return self._abrir(
            modo="proativo",
            tipo=tipo,
            order_id=marcado.order_id,
            cliente_pseudo=cliente_pseudo,
            seller_id=seller_id,
            severidade=marcado.severidade_provisoria,
            correlacao=correlacao,
            estado=_ESTADO_ESCALADO if escalado else _ESTADO_INICIAL,
            data_referencia=data_referencia,
        )

    def abrir_proativos(
        self,
        marcados: Iterable[PedidoMarcado],
        *,
        cliente_do_pedido: Mapping[str, str],
        seller_id: str,
        correlacao: str,
        data_referencia: date | None = None,
        escalados: Collection[str] = (),
    ) -> tuple[ResultadoAbertura, ...]:
        """Abre um caso por pedido marcado, na ordem recebida.

        Pedido sem ``cliente_pseudo`` em ``cliente_do_pedido`` não abre caso: o Log_Estruturado
        recebe ``caso_nao_aberto`` com o motivo, e o lote segue.
        """
        resultados: list[ResultadoAbertura] = []
        for marcado in marcados:
            cliente = cliente_do_pedido.get(marcado.order_id)
            if cliente is None:
                self._log.registrar(
                    correlacao=correlacao,
                    evento=EVENTO_CASO_NAO_ABERTO,
                    agente=AGENTE,
                    detalhes={"motivo": "cliente_nao_resolvido", "tipo": marcado.estado},
                )
                continue
            resultados.append(
                self.abrir_proativo(
                    marcado,
                    cliente_pseudo=cliente,
                    seller_id=seller_id,
                    correlacao=correlacao,
                    data_referencia=data_referencia,
                    escalado=marcado.order_id in escalados,
                )
            )
        return tuple(resultados)

    def abrir_por_avaliacao(
        self,
        *,
        order_id: str,
        nota: int,
        tem_comentario: bool,
        severidade: Severidade,
        cliente_pseudo: str,
        seller_id: str,
        correlacao: str,
        data_referencia: date | None = None,
        escalado: bool = False,
    ) -> ResultadoAbertura | None:
        """Req 15.1: caso ``reativo`` de ``tipo = avaliacao``. ``None`` se a regra F-D1 não abre."""
        if not deve_abrir_por_avaliacao(nota, tem_comentario=tem_comentario):
            return None
        return self._abrir(
            modo="reativo",
            tipo="avaliacao",
            order_id=order_id,
            cliente_pseudo=cliente_pseudo,
            seller_id=seller_id,
            severidade=severidade,
            correlacao=correlacao,
            estado=_ESTADO_ESCALADO if escalado else _ESTADO_INICIAL,
            data_referencia=data_referencia,
        )

    def _abrir(
        self,
        *,
        modo: Modo,
        tipo: TipoCaso,
        order_id: str,
        cliente_pseudo: str,
        seller_id: str,
        severidade: Severidade,
        correlacao: str,
        estado: str,
        data_referencia: date | None,
    ) -> ResultadoAbertura:
        if not eh_pseudonimo(cliente_pseudo):
            raise ErroAberturaCaso("O cliente deve ser identificado só por cliente_pseudo.")
        if not seller_id:
            raise ErroAberturaCaso("O seller_id é obrigatório.")
        caso_id = id_do_caso(tipo, order_id)
        existente = self._armazem.obter(caso_id)
        if existente is not None:
            return ResultadoAbertura(self._de_linha(existente, seller_id), False, False)
        caso = CasoAberto(
            caso_id=caso_id,
            order_id=order_id,
            cliente_pseudo=cliente_pseudo,
            seller_id=seller_id,
            modo=modo,
            tipo=tipo,
            status=estado,
            severidade=severidade,
            aberto_em=_aware(self._relogio()),
        )
        self._armazem.gravar(
            LinhaCaso(
                id=caso.caso_id,
                order_id=order_id,
                cliente_pseudo=cliente_pseudo,
                chave_id=self._chave_id(),
                estado=caso.status,
                severidade=severidade,
                status=caso.status,
                aberto_em=caso.aberto_em,
                primeira_resposta_em=None,
                modo=modo,
                tipo=tipo,
                rascunho_versao=None,
                estado_desde=_so_data(data_referencia),
            )
        )
        self._log.registrar(
            correlacao=correlacao,
            evento=EVENTO_CASO_ABERTO,
            agente=AGENTE,
            chaves_isentas=CHAVES_ISENTAS_DO_LOG,
            detalhes={
                "caso_id": caso_id,
                "modo": modo,
                "tipo": tipo,
                "severidade": severidade,
                "estado": estado,
            },
        )
        publicado = self._emitir_caso_novo(caso, correlacao)
        return ResultadoAbertura(caso, True, publicado)

    def _emitir_caso_novo(self, caso: CasoAberto, correlacao: str) -> bool:
        """Req 15.5: publica ``caso.novo`` com o Card. Falha não desfaz a gravação do caso."""
        try:
            card = self._construtor_card(caso)
            self._publicar(
                EventoCasoNovo(
                    id=f"caso-novo.{caso.caso_id}",
                    tipo=TIPO_EVENTO_NOVO_CASO,
                    dados={"card": card},
                    seller_id=caso.seller_id,
                )
            )
        except Exception as falha:  # o caso já está gravado; o log leva só o tipo da falha
            self._log.registrar(
                correlacao=correlacao,
                evento=EVENTO_CASO_NOVO_NAO_PUBLICADO,
                agente=AGENTE,
                chaves_isentas=CHAVES_ISENTAS_DO_LOG,
                detalhes={"caso_id": caso.caso_id, "falha": type(falha).__name__},
            )
            return False
        return True

    # --------------------------------------------------------------- primeira resposta (15.2, 15.7)
    def registrar_acao(
        self, caso_id: str, acao: str, *, seller_id: str, correlacao: str
    ) -> CasoAberto | None:
        """Req 15.7: grava ``primeira_resposta_em`` na primeira ação que conta.

        Devolve o caso com o tempo preenchido, ou ``None`` se o caso não existe. Ação que não
        conta, ou segunda ação que conta, não muda nada. O tempo é medido no relógio injetado.
        """
        linha = self._armazem.obter(caso_id)
        if linha is None:
            return None
        caso = self._de_linha(linha, seller_id)
        if acao not in self._acoes or caso.primeira_resposta_em is not None:
            return caso
        agora = _aware(self._relogio())
        if not self._armazem.registrar_primeira_resposta(caso_id, agora):
            return caso
        caso = replace(caso, primeira_resposta_em=agora)
        espera = caso.tempo_ate_primeira_resposta()
        self._log.registrar(
            correlacao=correlacao,
            evento=EVENTO_PRIMEIRA_RESPOSTA,
            agente=AGENTE,
            chaves_isentas=CHAVES_ISENTAS_DO_LOG,
            detalhes={
                "caso_id": caso_id,
                "acao": acao,
                "segundos_ate_primeira_resposta": None
                if espera is None
                else espera.total_seconds(),
            },
        )
        return caso

    # ------------------------------------------------------------------- estado do caso (#405)

    def mudar_estado(
        self, caso_id: str, estado: str, *, data_referencia: date, correlacao: str
    ) -> bool:
        """Grava em ``caso_review`` o estado que o Card ``review_caso`` passou a ter (#405).

        ``estado_desde`` recebe a Data_Referencia da ação. Repetir o estado atual não muda nada
        (a validade do bloqueio conta da última **mudança**). Devolve ``True`` se gravou.
        """
        if estado not in ESTADOS_CASO:
            raise ErroAberturaCaso("O estado pedido não existe no ciclo de vida do caso.")
        dia = _so_data(data_referencia)
        if dia is None:
            raise ErroAberturaCaso("A mudança de estado exige a Data_Referencia.")
        if not self._armazem.mudar_estado(caso_id, estado, dia):
            return False
        self._log.registrar(
            correlacao=correlacao,
            evento=EVENTO_ESTADO_ALTERADO,
            agente=AGENTE,
            chaves_isentas=CHAVES_ISENTAS_DO_LOG,
            detalhes={"caso_id": caso_id, "estado": estado},
        )
        return True

    def obter(self, caso_id: str, *, seller_id: str) -> CasoAberto | None:
        linha = self._armazem.obter(caso_id)
        return None if linha is None else self._de_linha(linha, seller_id)

    @staticmethod
    def _de_linha(linha: LinhaCaso, seller_id: str) -> CasoAberto:
        # ``caso_review`` não guarda ``seller_id``: o chamador o informa.
        return CasoAberto(
            caso_id=linha.id,
            order_id=linha.order_id,
            cliente_pseudo=linha.cliente_pseudo,
            seller_id=seller_id,
            modo=linha.modo,  # type: ignore[arg-type]
            tipo=linha.tipo,  # type: ignore[arg-type]
            status=linha.status,
            severidade=linha.severidade,  # type: ignore[arg-type]
            aberto_em=_aware(linha.aberto_em),
            primeira_resposta_em=(
                None if linha.primeira_resposta_em is None else _aware(linha.primeira_resposta_em)
            ),
        )
