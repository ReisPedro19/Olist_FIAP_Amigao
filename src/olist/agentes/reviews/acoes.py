"""Reviews: Opt_In do contato, ação ``registrar_pedido_opt_out`` e registro do tratamento (16.5).

Requisitos: 15.3, 15.4, 21.3, 21.4, 21.8 e 23.1. Este módulo é REGRA: não chama LLM, não abre
DuckDB e não lê o relógio do sistema. A Data_Referencia e o instante chegam por argumento.

**Opt_In antes da sugestão e da aprovação (15.3, 21.3).** ``verificar_contato`` lê
``v_politica_contato`` para o ``cliente_pseudo`` e devolve o ``corpo.contato`` do Card
(``opt_in`` e ``bloqueio``). Quem monta o Card usa o resultado antes de preparar a sugestão (S6) e
antes de montar ``acoes_permitidas``: com ``bloqueio`` preenchido, ``estados_card`` tira ``aprovar``
e ``registrar_pedido_opt_out`` da lista. O contato só é liberado com as três condições juntas:
``opt_in`` verdadeiro, sem ``opt_out`` e ``opt_in_validade`` igual ou posterior à Data_Referencia.
Falha fechada: sem linha na visão, sem validade, validade vencida ou pseudônimo fora do formato dão
``sem_opt_in``. ``reclamacao_em_aberto`` não bloqueia aqui, porque o próprio caso do Reviews é a
reclamação em aberto (Req 15.3 pede só o Opt_In explícito).

**Pedido de opt-out (15.4, 21.4, 21.8).** ``registrar_pedido_opt_out`` é o efeito que o Serviço de
Ações chama depois de validar versão, dono e ``acoes_permitidas``. Ele grava em ``opt_out`` pela
porta ``GravadorOptOut`` com ``origem = cliente`` (o Opt_Out preventivo do 23.1 usa
``tom_agressivo`` e é interno) e ``responsavel`` igual ao ``seller_id``. A tabela ``opt_out`` não
tem coluna de ``id_acao`` nem de ``versao_card``: o elo com a ação fica na entrada
``acao_registrada`` do Log_Estruturado, que o Serviço grava com o ator humano
(``decisao_humana``), o ``id_acao`` e as versões do Card. Depois do efeito,
``estados_card.aplicar_acao`` põe ``contato.bloqueio = opt_out`` no Card.

**Tratamento do caso (15.2, 15.7).** ``registrar_tratamento`` liga ``aprovar``, ``editar``,
``rejeitar`` e ``escalar`` ao ``AbridorDeCasos.registrar_acao``, que grava ``primeira_resposta_em``
na primeira ação que conta. Em Card que não é ``review_caso`` o efeito não faz nada. Desde a 20.3 o
Serviço de Ações escolhe o efeito pelo tipo do Card (``efeitos_por_tipo_de_card``), então o Card
da Reativação vai aos efeitos de ``agentes.reativacao.acoes``.

**Estado do caso (#405).** ``criar_sincronizador_do_caso`` leva a ``caso_review`` o estado de
destino da ação aceita (``aberto -> em_tratamento -> resolvido`` ou ``escalado``), com a
Data_Referencia da ação em ``estado_desde``. O destino vem da máquina de estados do Card
(``nucleo.estados_card.proximo_estado``), que a raiz de composição injeta, porque ``agentes`` não
importa ``nucleo``. O tratamento chama o sincronizador depois de registrar a ação, e a raiz o liga
também ao ``gerar_rascunho`` (``aberto -> em_tratamento``). Ação recusada não chega a ele.

**Privacidade.** Os efeitos só devolvem ao log valores fixos (``opt_out_origem``, ``tratamento``).
Nenhum texto do cliente, texto editado do seller ou pseudônimo entra no log por aqui, e nenhuma
mensagem de erro traz esses valores.

**Camadas (ADR-003).** ``agentes`` não importa ``nucleo``: o contexto do efeito é descrito por
``Protocol`` (o ``ContextoEfeito`` do Serviço o satisfaz) e a raiz de composição liga estes efeitos
à porta ``EfeitoAcao``. O ``chave_id`` do ``opt_out`` é do adaptador de ``GravadorOptOut``, que o lê
de ``carga_meta`` e chama ``olist.dados.politica_contato.registrar_opt_out``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Final, Literal, Protocol

from olist.agentes.comum.pseudonimo import eh_pseudonimo
from olist.agentes.reviews.casos import CasoAberto
from olist.dados.repositorio import FonteLeitura

TIPO_CARD: Final = "review_caso"
VISAO_POLITICA: Final = "v_politica_contato"
COLUNAS_POLITICA: Final = ("cliente_pseudo", "opt_in", "opt_in_validade", "opt_out")
BLOQUEIO_SEM_OPT_IN: Final = "sem_opt_in"
BLOQUEIO_OPT_OUT: Final = "opt_out"
ORIGEM_PEDIDO_CLIENTE: Final = "cliente"
ACAO_OPT_OUT: Final = "registrar_pedido_opt_out"
ACOES_DE_TRATAMENTO: Final = ("aprovar", "editar", "rejeitar", "escalar")
ACOES_COM_CONTATO: Final = ("aprovar", "editar")
MOTIVO_CONTATO_BLOQUEADO: Final = "contato_bloqueado"

Bloqueio = Literal["sem_opt_in", "opt_out"]


class ErroAcaoReview(Exception):
    """Defeito de quem chamou: o Serviço de Ações já valida estado, dono e payload antes do efeito,
    então Card incoerente ou caso inexistente aqui é erro de programa, não do seller. Sobe como erro
    interno e o Card não muda. A mensagem nunca traz valor de dado."""


@dataclass(frozen=True)
class ContatoReview:
    """``corpo.contato`` do Card ``review_caso``. ``bloqueio`` nulo significa contato liberado."""

    opt_in: bool
    bloqueio: Bloqueio | None

    @property
    def liberado(self) -> bool:
        """``True`` quando a sugestão pode ser preparada e ``aprovar`` pode ser liberado."""
        return self.bloqueio is None

    def como_corpo(self) -> dict[str, Any]:
        return {"opt_in": self.opt_in, "bloqueio": self.bloqueio}


LIBERADO: Final = ContatoReview(opt_in=True, bloqueio=None)
SEM_OPT_IN: Final = ContatoReview(opt_in=False, bloqueio=BLOQUEIO_SEM_OPT_IN)
COM_OPT_OUT: Final = ContatoReview(opt_in=False, bloqueio=BLOQUEIO_OPT_OUT)


def _como_data(valor: object) -> date | None:
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    if isinstance(valor, str):
        try:
            return date.fromisoformat(valor[:10])
        except ValueError:
            return None
    return None


def avaliar_contato(linhas: Sequence[Mapping[str, Any]], data_referencia: date) -> ContatoReview:
    """Decide o contato com as linhas de ``v_politica_contato`` de um cliente (Req 15.3, 21.3).

    ``opt_out`` vence tudo. Sem linha, sem Opt_In, sem validade ou com validade anterior à
    Data_Referencia, o resultado é ``sem_opt_in``. A validade vale até o próprio dia (``>=``).
    """
    if any(bool(linha.get("opt_out")) for linha in linhas):
        return COM_OPT_OUT
    for linha in linhas:
        validade = _como_data(linha.get("opt_in_validade"))
        if linha.get("opt_in") is True and validade is not None and validade >= data_referencia:
            return LIBERADO
    return SEM_OPT_IN


def verificar_contato(
    fonte: FonteLeitura, cliente_pseudo: str, data_referencia: date
) -> ContatoReview:
    """Lê ``v_politica_contato`` e avalia o contato do cliente na Data_Referencia."""
    if not eh_pseudonimo(cliente_pseudo):
        return SEM_OPT_IN
    linhas = fonte.ler(VISAO_POLITICA, COLUNAS_POLITICA, {"cliente_pseudo": cliente_pseudo})
    return avaliar_contato(linhas, data_referencia)


# ---------------------------------------------------------------------------------------- efeitos
class ContextoDoEfeito(Protocol):
    """O que o efeito enxerga. O ``ContextoEfeito`` do Serviço de Ações satisfaz este formato."""

    @property
    def card(self) -> Mapping[str, Any]: ...

    @property
    def acao(self) -> str: ...

    @property
    def seller_id(self) -> str: ...

    @property
    def correlacao(self) -> str: ...


@dataclass(frozen=True)
class EfeitoDoReview:
    """``detalhes_log``: campos que entram em ``acao_registrada``, só valores fixos, sem texto."""

    detalhes_log: Mapping[str, Any]
    #: Motivo de recusa (código). O Serviço de Ações responde 422 ``ACAO_NAO_PERMITIDA``.
    recusa: str | None = None


EfeitoReview = Callable[[ContextoDoEfeito], EfeitoDoReview]


class GravadorOptOut(Protocol):
    """Grava uma linha em ``opt_out``. O adaptador da raiz de composição acrescenta o ``chave_id``
    e chama ``olist.dados.politica_contato.registrar_opt_out``. Repetir não duplica a linha."""

    def registrar(
        self, *, cliente_pseudo: str, ts: datetime, origem: str, responsavel: str
    ) -> None: ...


class RegistroDeTratamento(Protocol):
    """``AbridorDeCasos.registrar_acao`` (Req 15.7). ``None`` quando o caso não existe."""

    def registrar_acao(
        self, caso_id: str, acao: str, *, seller_id: str, correlacao: str
    ) -> CasoAberto | None: ...


class MudancaDeEstado(Protocol):
    """``AbridorDeCasos.mudar_estado`` (#405). ``False`` quando o estado já era o pedido."""

    def mudar_estado(
        self, caso_id: str, estado: str, *, data_referencia: date, correlacao: str
    ) -> bool: ...


DestinoDoCaso = Callable[[str, str], str | None]
"""``(estado atual do Card, ação) -> estado de destino`` (``proximo_estado`` do ``review_caso``)."""

SincronizarCaso = Callable[[ContextoDoEfeito], None]
"""Leva a ``caso_review`` o estado de destino da ação aceita sobre o Card (#405)."""


def criar_sincronizador_do_caso(
    *,
    casos: MudancaDeEstado,
    destino_do_caso: DestinoDoCaso,
    data_referencia: Callable[[], date],
) -> SincronizarCaso:
    """Sincroniza ``caso_review.estado`` com o Card depois de uma ação aceita (#405, Req 20.14).

    Card que não é ``review_caso`` não muda nada. Ação que não muda o estado (``editar`` em
    ``em_tratamento``, ``registrar_pedido_opt_out``) não grava, para a validade do bloqueio contar
    da última mudança. Card sem ``estado`` ou sem ``caso_id`` é defeito e falha fechada.
    """

    def sincronizar(contexto: ContextoDoEfeito) -> None:
        corpo = _corpo_do_review(contexto.card)
        if corpo is None:
            return
        estado = contexto.card.get("estado")
        caso_id = corpo.get("caso_id")
        if not isinstance(estado, str) or not isinstance(caso_id, str):
            raise ErroAcaoReview("o Card review_caso não traz estado ou caso_id")
        destino = destino_do_caso(estado, contexto.acao)
        if destino is None or destino == estado:
            return
        casos.mudar_estado(
            caso_id, destino, data_referencia=data_referencia(), correlacao=contexto.correlacao
        )

    return sincronizar


def _corpo_do_review(card: Mapping[str, Any]) -> Mapping[str, Any] | None:
    corpo = card.get("corpo")
    if card.get("tipo") != TIPO_CARD or not isinstance(corpo, Mapping):
        return None
    return corpo


def criar_efeito_pedido_opt_out(
    *, gravador: GravadorOptOut, instante: Callable[[], datetime]
) -> EfeitoReview:
    """Efeito de ``registrar_pedido_opt_out`` no Reviews (Req 21.4, 21.8).

    Só vale para ``review_caso``. Card de outro tipo é defeito de composição (o da Reativação tem o
    seu efeito em ``agentes.reativacao.acoes`` desde a 20.3) e falha fechada, para o Card nunca
    mostrar o bloqueio sem o ``opt_out`` gravado.
    """

    def registrar_pedido_opt_out(contexto: ContextoDoEfeito) -> EfeitoDoReview:
        corpo = _corpo_do_review(contexto.card)
        if corpo is None:
            raise ErroAcaoReview("o pedido de opt-out do Reviews pede um Card review_caso")
        cliente_pseudo = corpo.get("cliente_pseudo")
        if not isinstance(cliente_pseudo, str) or not eh_pseudonimo(cliente_pseudo):
            raise ErroAcaoReview("o Card não traz cliente_pseudo no formato do contrato")
        gravador.registrar(
            cliente_pseudo=cliente_pseudo,
            ts=instante(),
            origem=ORIGEM_PEDIDO_CLIENTE,
            responsavel=contexto.seller_id,
        )
        return EfeitoDoReview(detalhes_log={"opt_out_origem": ORIGEM_PEDIDO_CLIENTE})

    return registrar_pedido_opt_out


def criar_efeito_tratamento(
    *,
    casos: RegistroDeTratamento,
    fonte: FonteLeitura,
    data_referencia: Callable[[], date],
    sincronizar: SincronizarCaso | None = None,
) -> EfeitoReview:
    """Efeito de ``aprovar``, ``editar``, ``rejeitar`` e ``escalar`` no Reviews (Req 15.2, 15.7).

    Registra a ação no caso: a primeira que conta grava ``primeira_resposta_em``. Em Card que não
    é ``review_caso`` não faz nada. Caso inexistente é defeito e falha fechada.

    ``aprovar`` e ``editar`` conferem o contato na Data_Referencia **antes** de registrar a ação:
    o Card pode estar velho (opt-out gravado depois dele), então o bloqueio vem de
    ``v_politica_contato`` e não do Card. Bloqueado, o efeito recusa e nada é registrado.
    """

    def registrar_tratamento(contexto: ContextoDoEfeito) -> EfeitoDoReview:
        corpo = _corpo_do_review(contexto.card)
        if corpo is None:
            return EfeitoDoReview(detalhes_log={})
        if contexto.acao in ACOES_COM_CONTATO:
            pseudo = corpo.get("cliente_pseudo")
            contato = verificar_contato(
                fonte, pseudo if isinstance(pseudo, str) else "", data_referencia()
            )
            if not contato.liberado:
                return EfeitoDoReview(
                    detalhes_log={"contato_bloqueio": contato.bloqueio},
                    recusa=MOTIVO_CONTATO_BLOQUEADO,
                )
        caso_id = corpo.get("caso_id")
        if not isinstance(caso_id, str):
            raise ErroAcaoReview("o Card review_caso não traz caso_id")
        caso = casos.registrar_acao(
            caso_id,
            contexto.acao,
            seller_id=contexto.seller_id,
            correlacao=contexto.correlacao,
        )
        if caso is None:
            raise ErroAcaoReview("o caso do Card não existe no Estado")
        if sincronizar is not None:
            sincronizar(contexto)
        return EfeitoDoReview(detalhes_log={"tratamento": "registrado"})

    return registrar_tratamento


def criar_efeitos(
    *,
    gravador: GravadorOptOut,
    casos: RegistroDeTratamento,
    instante: Callable[[], datetime],
    fonte: FonteLeitura,
    data_referencia: Callable[[], date],
    sincronizar: SincronizarCaso | None = None,
) -> dict[str, EfeitoReview]:
    """Efeitos do Reviews por tipo de ação, para a raiz de composição ligar ao Serviço de Ações.

    ``sincronizar`` (#405) grava o estado de destino em ``caso_review``. A aplicação sempre o
    passa; sem ele, ``caso_review.estado`` não acompanha o Card."""
    tratamento = criar_efeito_tratamento(
        casos=casos, fonte=fonte, data_referencia=data_referencia, sincronizar=sincronizar
    )
    return {
        ACAO_OPT_OUT: criar_efeito_pedido_opt_out(gravador=gravador, instante=instante),
        **dict.fromkeys(ACOES_DE_TRATAMENTO, tratamento),
    }


__all__ = [
    "ACAO_OPT_OUT",
    "ACOES_COM_CONTATO",
    "ACOES_DE_TRATAMENTO",
    "BLOQUEIO_OPT_OUT",
    "BLOQUEIO_SEM_OPT_IN",
    "COM_OPT_OUT",
    "LIBERADO",
    "MOTIVO_CONTATO_BLOQUEADO",
    "ORIGEM_PEDIDO_CLIENTE",
    "SEM_OPT_IN",
    "ContatoReview",
    "ContextoDoEfeito",
    "DestinoDoCaso",
    "EfeitoDoReview",
    "EfeitoReview",
    "ErroAcaoReview",
    "GravadorOptOut",
    "MudancaDeEstado",
    "RegistroDeTratamento",
    "SincronizarCaso",
    "avaliar_contato",
    "criar_efeito_pedido_opt_out",
    "criar_efeito_tratamento",
    "criar_efeitos",
    "criar_sincronizador_do_caso",
    "verificar_contato",
]
