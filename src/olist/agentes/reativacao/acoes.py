"""Reativação: ações ``aprovar``, ``editar``, ``rejeitar``, ``confirmar_reativacao`` e
``registrar_pedido_opt_out`` sobre o Card ``reativacao_mensagem`` (tarefa 20.3).

Requisitos: 19.10, 19.11, 19.16, 19.17, 20.12, 21.3, 21.4, 21.8, 22.11, 43.6, 43.7 e 43.10 (R-13,
R-16, R-17). Decisões e premissas: ``docs/decisoes/reativacao-acoes.md``. Este módulo é REGRA: não
chama LLM, não abre DuckDB e não lê o relógio. O instante e a Data_Referencia chegam por argumento.

O Serviço de Ações (``nucleo.acoes``) garante antes ator humano, dono do Card, idempotência por
``id_acao``, ``versao_card`` (409 ``CONFLITO_VERSAO``), ``acoes_permitidas`` do estado (422
``ACAO_NAO_PERMITIDA``) e o S6 sobre o ``texto_editado`` (422 ``VALIDACAO_TEXTO``). Depois dos
efeitos daqui ele grava ``acao_registrada`` no Log_Estruturado (Req 19.17, 43.6, 43.7) e o Card.

**O que cada efeito faz, na ordem: primeiro decide, depois grava.**
- Grupo_Controle (R-16, 22.11, RA-P6): a resposta ao seller nunca revela o grupo. Para o
  controle, cada ação responde como responderia no tratamento sem Opt_In: ``aprovar`` e
  ``editar`` são recusados com ``contato_bloqueado`` (o mesmo corpo de quem não tem Opt_In), e
  ``rejeitar`` e ``confirmar_reativacao`` são aceitos com os mesmos ``detalhes_log``, porque no
  tratamento eles não conferem contato. Nada é gravado para o controle: nem linha em
  ``reativacao_mensagem`` nem log do Reviews. O efeito só grava o evento interno
  ``grupo_controle_contaminado`` no Log_Estruturado (porta ``RegistroContaminacao``), para a
  análise do experimento saber que um Card do controle chegou ao seller.
- Contato (21.3, B5 do S5): ``aprovar`` e ``editar`` leem ``v_politica_contato`` na
  Data_Referencia. Opt-out, Opt_In ausente ou vencido e reclamação vigente recusam
  (``contato_bloqueado``): o Card pode ser mais velho que o opt-out gravado no Reviews. A
  reclamação vence ``validade_reclamacao_dias`` depois da última mudança de estado do caso, com a
  mesma regra do S1 (``s1_elegibilidade.reclamacao_vigente``, #405, Req 20.14).
  ``confirmar_reativacao`` também lê, mas não recusa: com opt-out gravado, marca
  ``contato_apos_opt_out`` no ``detalhes_log`` (RA-P4).
- ``aprovar`` sem ``texto_editado`` revalida a mensagem do Card no S6. Reprovada, o Serviço responde
  ``VALIDACAO_TEXTO`` (Req 19.16, 43.10). Com ``texto_editado``, o Serviço já rodou o S6.
- Toda ação aceita, fora do controle, grava a linha do Card em ``reativacao_mensagem`` com o
  estado de destino. ``aprovar`` grava ``texto_aprovado`` e ``aprovada_em`` (a Data_Referencia da
  ação), que o S3 conta no limite mensal (R-17, S3-P6). A linha que vai a ``rejeitada`` perde o
  ``texto_aprovado`` (minimização; o armazém anula).
- ``confirmar_reativacao`` (20.12) também registra no log do Reviews + Alertas a entrada
  ``reativacao_confirmada`` com ``cliente_pseudo`` e ``mensagem_id`` (design, "Reativação
  confirmada"), pela porta ``RegistroNoReviews``.
- ``registrar_pedido_opt_out`` (21.4, 21.8) grava ``opt_out`` com ``origem = cliente`` e
  ``responsavel`` igual ao ``seller_id``, pela mesma porta do Reviews (``GravadorOptOut`` e
  ``olist.dados.politica_contato.registrar_opt_out``). Isso revoga o Opt_In em
  ``v_politica_contato`` e o S1 passa a excluir o cliente (``sem_opt_in`` com detalhe
  ``opt_out``): nenhuma sugestão nova sai para ele. O opt-out vale também para o controle.

**Sem envio (Req 19.11, 48.9).** Nenhum efeito tem porta de saída para o cliente. O seller contata o
cliente fora da Plataforma e só confirma o contato.

**Privacidade.** ``detalhes_log`` leva só ``mensagem_id``, estados e códigos fixos. O texto do
seller vai para ``texto_aprovado`` (já validado pelo S6, sem PII) e nunca para o log.

**Camadas (ADR-003).** ``agentes`` não importa ``nucleo``: o contexto do efeito é um ``Protocol`` (o
``ContextoEfeito`` do Serviço o satisfaz), e a raiz de composição liga os efeitos à porta
``EfeitoAcao`` e cada um a uma transação (``em_transacao``).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Final, Literal, Protocol

from olist.agentes.comum.pseudonimo import eh_pseudonimo
from olist.agentes.reativacao.s1_elegibilidade import reclamacao_vigente
from olist.agentes.reativacao.s6_validador import (
    ConfigValidadorMensagem,
    revalidar_texto_editado,
)
from olist.dados.repositorio import FonteLeitura
from olist.observabilidade.log_estruturado import LogEstruturado

TIPO_CARD: Final = "reativacao_mensagem"
ACAO_APROVAR: Final = "aprovar"
ACAO_EDITAR: Final = "editar"
ACAO_REJEITAR: Final = "rejeitar"
ACAO_CONFIRMAR: Final = "confirmar_reativacao"
ACAO_OPT_OUT: Final = "registrar_pedido_opt_out"
ACOES_DA_REATIVACAO: Final = (
    ACAO_APROVAR,
    ACAO_EDITAR,
    ACAO_REJEITAR,
    ACAO_CONFIRMAR,
    ACAO_OPT_OUT,
)
#: Estado da mensagem depois de cada ação, no diagrama "Mensagem (reativacao_mensagem)" do design.
#: Um teste cruza com ``nucleo.estados_card.TRANSICOES``.
ESTADO_DEPOIS: Final[Mapping[str, str]] = {
    ACAO_APROVAR: "aprovada",
    ACAO_EDITAR: "sugerida",
    ACAO_REJEITAR: "rejeitada",
    ACAO_CONFIRMAR: "contato_confirmado",
    ACAO_OPT_OUT: "rejeitada",
}
#: Ações que preparam contato e por isso conferem ``v_politica_contato`` (Req 21.3).
ACOES_COM_CONTATO: Final = frozenset({ACAO_APROVAR, ACAO_EDITAR})
VISAO_POLITICA: Final = "v_politica_contato"
COLUNAS_POLITICA: Final = (
    "cliente_pseudo",
    "opt_in",
    "opt_in_validade",
    "opt_out",
    "reclamacao_em_aberto",
    "reclamacao_desde",
)
ORIGEM_PEDIDO_CLIENTE: Final = "cliente"
MOTIVO_CONTATO_BLOQUEADO: Final = "contato_bloqueado"
AGENTE_REVIEWS: Final = "reviews_alertas"
EVENTO_REATIVACAO_CONFIRMADA: Final = "reativacao_confirmada"
AGENTE_REATIVACAO: Final = "reativacao"
#: Evento interno: uma ação do seller chegou a um Card de cliente do Grupo_Controle (R-16).
EVENTO_CONTROLE_CONTAMINADO: Final = "grupo_controle_contaminado"
_CHAVES_ISENTAS_REVIEWS: Final = frozenset({"mensagem_id", "card_id"})

Bloqueio = Literal["grupo_controle", "opt_out", "sem_opt_in", "reclamacao_em_aberto"]


class ErroAcaoReativacao(Exception):
    """Defeito de quem chamou: o Serviço já validou estado, dono e payload, então Card incoerente
    aqui é erro de programa, não do seller. Sobe como ``ERRO_INTERNO`` e o Card não muda. A
    mensagem nunca traz valor de dado."""


# --------------------------------------------------------------------------------------- Card
@dataclass(frozen=True)
class MensagemDoCard:
    """O que as ações usam do Card ``reativacao_mensagem``."""

    card_id: str
    mensagem_id: str
    cliente_pseudo: str
    data_referencia: date
    texto: str | None
    corpo: Mapping[str, Any]


def _texto_obrigatorio(valor: object, campo: str) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise ErroAcaoReativacao(f"o Card da Reativação não traz {campo}")
    return valor


def mensagem_do_card(card: Mapping[str, Any]) -> MensagemDoCard:
    """Lê a mensagem do Card. Card de outro tipo ou sem os campos do contrato é defeito."""
    corpo = card.get("corpo")
    if card.get("tipo") != TIPO_CARD or not isinstance(corpo, Mapping):
        raise ErroAcaoReativacao("a ação da Reativação pede um Card reativacao_mensagem")
    pseudo = _texto_obrigatorio(corpo.get("cliente_pseudo"), "cliente_pseudo")
    if not eh_pseudonimo(pseudo):
        raise ErroAcaoReativacao("o Card não traz cliente_pseudo no formato do contrato")
    try:
        data = date.fromisoformat(_texto_obrigatorio(card.get("data_referencia"), "a data"))
    except ValueError:
        raise ErroAcaoReativacao("o Card da Reativação traz Data_Referencia inválida") from None
    mensagem = corpo.get("mensagem")
    texto = mensagem.get("texto") if isinstance(mensagem, Mapping) else None
    return MensagemDoCard(
        card_id=_texto_obrigatorio(card.get("card_id"), "card_id"),
        mensagem_id=_texto_obrigatorio(corpo.get("mensagem_id"), "mensagem_id"),
        cliente_pseudo=pseudo,
        data_referencia=data,
        texto=texto if isinstance(texto, str) else None,
        corpo=corpo,
    )


# ------------------------------------------------------------------------------------ contato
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


def _reclamacao_da_linha(
    linha: Mapping[str, Any], data_referencia: date, validade_reclamacao_dias: int | None
) -> bool:
    """Reclamação vigente na linha (#405). Data ilegível conta como sem data: não vence."""
    return reclamacao_vigente(
        bool(linha.get("reclamacao_em_aberto")),
        _como_data(linha.get("reclamacao_desde")),
        data_referencia=data_referencia,
        validade_dias=validade_reclamacao_dias,
    )


def bloqueio_de_contato(
    linhas: Sequence[Mapping[str, Any]],
    data_referencia: date,
    validade_reclamacao_dias: int | None = None,
) -> Bloqueio | None:
    """Bloqueio do contato com as linhas de ``v_politica_contato`` de um cliente (Req 21.3, 18.5).

    ``opt_out`` vence tudo, depois a reclamação vigente (23.3, #405). Sem linha, sem Opt_In, sem
    validade ou com validade anterior à Data_Referencia, o resultado é ``sem_opt_in`` (falha
    fechada). A validade vale até o próprio dia (``>=``). ``None``: contato liberado.
    ``validade_reclamacao_dias`` nulo: a reclamação em aberto não vence.
    """
    if any(bool(linha.get("opt_out")) for linha in linhas):
        return "opt_out"
    if any(
        _reclamacao_da_linha(linha, data_referencia, validade_reclamacao_dias) for linha in linhas
    ):
        return "reclamacao_em_aberto"
    for linha in linhas:
        validade = _como_data(linha.get("opt_in_validade"))
        if linha.get("opt_in") is True and validade is not None and validade >= data_referencia:
            return None
    return "sem_opt_in"


def verificar_contato(
    fonte: FonteLeitura,
    cliente_pseudo: str,
    data_referencia: date,
    validade_reclamacao_dias: int | None = None,
) -> Bloqueio | None:
    """Lê ``v_politica_contato`` e avalia o contato do cliente na Data_Referencia."""
    if not eh_pseudonimo(cliente_pseudo):
        return "sem_opt_in"
    linhas = fonte.ler(VISAO_POLITICA, COLUNAS_POLITICA, {"cliente_pseudo": cliente_pseudo})
    return bloqueio_de_contato(linhas, data_referencia, validade_reclamacao_dias)


# -------------------------------------------------------------------------------------- portas
class PayloadDoEfeito(Protocol):
    @property
    def texto_editado(self) -> str | None: ...


class ContextoDoEfeito(Protocol):
    """O que o efeito enxerga. O ``ContextoEfeito`` do Serviço de Ações satisfaz este formato."""

    @property
    def card(self) -> Mapping[str, Any]: ...
    @property
    def acao(self) -> str: ...
    @property
    def payload(self) -> PayloadDoEfeito: ...
    @property
    def seller_id(self) -> str: ...
    @property
    def correlacao(self) -> str: ...


@dataclass(frozen=True)
class EfeitoDaReativacao:
    """``detalhes_log``: campos de ``acao_registrada``, só ids, estados e códigos.
    ``recusa``: código da recusa (o Serviço responde 422 ``ACAO_NAO_PERMITIDA``).
    ``texto_reprovado``: checks do S6 quando a mensagem do Card reprova (422
    ``VALIDACAO_TEXTO``)."""

    detalhes_log: Mapping[str, Any]
    recusa: str | None = None
    texto_reprovado: tuple[str, ...] = ()


EfeitoReativacao = Callable[[ContextoDoEfeito], EfeitoDaReativacao]


class GravadorMensagem(Protocol):
    """Grava a linha do Card em ``reativacao_mensagem``. Em ``texto_aprovado`` e ``aprovada_em``
    vale o primeiro valor gravado. Recusa (levanta) cliente do Grupo_Controle."""

    def registrar(
        self,
        *,
        card_id: str,
        mensagem_id: str,
        seller_id: str,
        cliente_pseudo: str,
        estado: str,
        texto_aprovado: str | None,
        aprovada_em: date | None,
        data_referencia: date,
    ) -> None: ...


class ArmazemMensagem(Protocol):
    """``dados.estado.ArmazemReativacaoMensagem``: o ``GravadorMensagem`` com o ``chave_id``."""

    def registrar(
        self,
        *,
        card_id: str,
        mensagem_id: str,
        seller_id: str,
        cliente_pseudo: str,
        chave_id: str,
        estado: str,
        texto_aprovado: str | None,
        aprovada_em: date | None,
        data_referencia: date,
    ) -> None: ...


class GravadorOptOut(Protocol):
    """Grava uma linha em ``opt_out`` (o mesmo formato da porta do Reviews). O adaptador da raiz
    acrescenta o ``chave_id`` e chama ``olist.dados.politica_contato.registrar_opt_out``."""

    def registrar(
        self, *, cliente_pseudo: str, ts: datetime, origem: str, responsavel: str
    ) -> None: ...


class GrupoControle(Protocol):
    """``dados.estado.ArmazemGrupoReativacao.tem_controle``: o cliente está no controle?"""

    def tem_controle(self, cliente_pseudo: str) -> bool: ...


class RegistroContaminacao(Protocol):
    """Registro interno de uma ação do seller sobre um Card do Grupo_Controle (R-16, 22.11)."""

    def grupo_controle_contaminado(
        self,
        *,
        cliente_pseudo: str,
        mensagem_id: str,
        card_id: str,
        seller_id: str,
        acao: str,
        recusada: bool,
        correlacao: str,
    ) -> None: ...


class RegistroNoReviews(Protocol):
    """Log do Reviews + Alertas para a reativação confirmada (Req 20.12)."""

    def reativacao_confirmada(
        self,
        *,
        cliente_pseudo: str,
        mensagem_id: str,
        card_id: str,
        seller_id: str,
        correlacao: str,
    ) -> None: ...


# ---------------------------------------------------------------------------------- adaptadores
class GravadorMensagemComChave:
    """``GravadorMensagem`` sobre o armazém, com o ``chave_id`` da carga (ADR-007). A raiz de
    composição não declara classe, então o adaptador mora aqui."""

    def __init__(self, armazem: ArmazemMensagem, chave_id: Callable[[], str]) -> None:
        self._armazem = armazem
        self._chave_id = chave_id

    def registrar(
        self,
        *,
        card_id: str,
        mensagem_id: str,
        seller_id: str,
        cliente_pseudo: str,
        estado: str,
        texto_aprovado: str | None,
        aprovada_em: date | None,
        data_referencia: date,
    ) -> None:
        self._armazem.registrar(
            card_id=card_id,
            mensagem_id=mensagem_id,
            seller_id=seller_id,
            cliente_pseudo=cliente_pseudo,
            chave_id=self._chave_id(),
            estado=estado,
            texto_aprovado=texto_aprovado,
            aprovada_em=aprovada_em,
            data_referencia=data_referencia,
        )


class RegistroNoLogDoReviews:
    """``RegistroNoReviews`` sobre o Log_Estruturado: ``agente = reviews_alertas``, ``evento =
    reativacao_confirmada``, com ``cliente_pseudo`` e ``mensagem_id`` (design, 20.12). A entrada
    vai para o histórico do cliente na área Reviews + Alertas. Sem texto da mensagem."""

    def __init__(self, log: LogEstruturado) -> None:
        self._log = log

    def reativacao_confirmada(
        self,
        *,
        cliente_pseudo: str,
        mensagem_id: str,
        card_id: str,
        seller_id: str,
        correlacao: str,
    ) -> None:
        self._log.registrar(
            correlacao=correlacao,
            evento=EVENTO_REATIVACAO_CONFIRMADA,
            agente=AGENTE_REVIEWS,
            detalhes={
                "cliente_pseudo": cliente_pseudo,
                "mensagem_id": mensagem_id,
                "card_id": card_id,
                "seller_id": seller_id,
                "origem": TIPO_CARD,
            },
            chaves_isentas=_CHAVES_ISENTAS_REVIEWS,
        )


class RegistroContaminacaoNoLog:
    """``RegistroContaminacao`` sobre o Log_Estruturado: ``agente = reativacao``, ``evento =
    grupo_controle_contaminado``. Só identificadores (``cliente_pseudo`` já pseudonimizado, coberto
    pela anonimização do log, Req 47.5), a ação e se ela foi recusada. Sem texto da mensagem.
    Nunca chega à resposta nem ao Painel."""

    def __init__(self, log: LogEstruturado) -> None:
        self._log = log

    def grupo_controle_contaminado(
        self,
        *,
        cliente_pseudo: str,
        mensagem_id: str,
        card_id: str,
        seller_id: str,
        acao: str,
        recusada: bool,
        correlacao: str,
    ) -> None:
        self._log.registrar(
            correlacao=correlacao,
            evento=EVENTO_CONTROLE_CONTAMINADO,
            agente=AGENTE_REATIVACAO,
            detalhes={
                "cliente_pseudo": cliente_pseudo,
                "mensagem_id": mensagem_id,
                "card_id": card_id,
                "seller_id": seller_id,
                "acao": acao,
                "recusada": recusada,
            },
            chaves_isentas=_CHAVES_ISENTAS_REVIEWS,
        )


# --------------------------------------------------------------------------------------- efeitos
@dataclass(frozen=True)
class DependenciasDasAcoes:
    """Portas e parâmetros dos efeitos. ``instante`` vai no ``opt_out`` e ``data_referencia`` é a
    da carga (Data_Referencia da ação), nunca a data atual. ``validade_reclamacao_dias`` é o prazo
    da reclamação em aberto na versão vigente da configuração (#405, Req 20.14)."""

    mensagens: GravadorMensagem
    opt_out: GravadorOptOut
    grupo: GrupoControle
    fonte: FonteLeitura
    reviews: RegistroNoReviews
    contaminacao: RegistroContaminacao
    config_validador: ConfigValidadorMensagem
    instante: Callable[[], datetime]
    data_referencia: Callable[[], date]
    validade_reclamacao_dias: Callable[[], int]


def _recusa(mensagem: MensagemDoCard, bloqueio: Bloqueio) -> EfeitoDaReativacao:
    return EfeitoDaReativacao(
        detalhes_log={"mensagem_id": mensagem.mensagem_id, "contato_bloqueio": bloqueio},
        recusa=MOTIVO_CONTATO_BLOQUEADO,
    )


def _registrar_pedido_opt_out(
    d: DependenciasDasAcoes, contexto: ContextoDoEfeito, mensagem: MensagemDoCard
) -> EfeitoDaReativacao:
    """Opt-out do cliente (Req 21.4, 21.8): grava ``opt_out`` e, fora do controle, a mensagem
    rejeitada. Vale também para o Grupo_Controle, que só não ganha linha de mensagem."""
    controle = d.grupo.tem_controle(mensagem.cliente_pseudo)
    d.opt_out.registrar(
        cliente_pseudo=mensagem.cliente_pseudo,
        ts=d.instante(),
        origem=ORIGEM_PEDIDO_CLIENTE,
        responsavel=contexto.seller_id,
    )
    if not controle:
        _gravar(d, contexto, mensagem, texto_aprovado=None, aprovada_em=None)
    return EfeitoDaReativacao(
        detalhes_log={
            "mensagem_id": mensagem.mensagem_id,
            "opt_out_origem": ORIGEM_PEDIDO_CLIENTE,
        }
    )


def _gravar(
    d: DependenciasDasAcoes,
    contexto: ContextoDoEfeito,
    mensagem: MensagemDoCard,
    *,
    texto_aprovado: str | None,
    aprovada_em: date | None,
) -> None:
    d.mensagens.registrar(
        card_id=mensagem.card_id,
        mensagem_id=mensagem.mensagem_id,
        seller_id=contexto.seller_id,
        cliente_pseudo=mensagem.cliente_pseudo,
        estado=ESTADO_DEPOIS[contexto.acao],
        texto_aprovado=texto_aprovado,
        aprovada_em=aprovada_em,
        data_referencia=mensagem.data_referencia,
    )


def _texto_da_aprovacao(contexto: ContextoDoEfeito, mensagem: MensagemDoCard) -> str:
    editado = contexto.payload.texto_editado
    if editado is not None:
        return editado.strip()
    if mensagem.texto is None:
        raise ErroAcaoReativacao("o Card da Reativação não traz a mensagem")
    return mensagem.texto


def _detalhes_aceita(
    d: DependenciasDasAcoes, contexto: ContextoDoEfeito, mensagem: MensagemDoCard, hoje: date
) -> dict[str, Any]:
    """``detalhes_log`` da ação aceita. São os mesmos para o tratamento e para o controle (R-16)."""
    detalhes: dict[str, Any] = {
        "mensagem_id": mensagem.mensagem_id,
        "estado_mensagem": ESTADO_DEPOIS[contexto.acao],
    }
    if contexto.acao == ACAO_CONFIRMAR:
        # RA-P4: a confirmação não recusa, mas o log mostra o contato depois do opt-out (X4).
        bloqueio = verificar_contato(
            d.fonte, mensagem.cliente_pseudo, hoje, d.validade_reclamacao_dias()
        )
        detalhes["contato_apos_opt_out"] = bloqueio == "opt_out"
    return detalhes


def _no_controle(
    d: DependenciasDasAcoes, contexto: ContextoDoEfeito, mensagem: MensagemDoCard, hoje: date
) -> EfeitoDaReativacao:
    """Ação sobre Card do Grupo_Controle (R-16, 22.11, RA-P6). A resposta é a que o tratamento sem
    Opt_In teria: ``aprovar`` e ``editar`` recusados com ``contato_bloqueado``, ``rejeitar`` e
    ``confirmar_reativacao`` aceitos com os mesmos ``detalhes_log``. Nada é gravado em
    ``reativacao_mensagem`` nem no log do Reviews. Só o evento interno de contaminação."""
    recusada = contexto.acao in ACOES_COM_CONTATO
    d.contaminacao.grupo_controle_contaminado(
        cliente_pseudo=mensagem.cliente_pseudo,
        mensagem_id=mensagem.mensagem_id,
        card_id=mensagem.card_id,
        seller_id=contexto.seller_id,
        acao=contexto.acao,
        recusada=recusada,
        correlacao=contexto.correlacao,
    )
    if recusada:
        return _recusa(mensagem, "grupo_controle")
    return EfeitoDaReativacao(detalhes_log=_detalhes_aceita(d, contexto, mensagem, hoje))


def executar_acao(d: DependenciasDasAcoes, contexto: ContextoDoEfeito) -> EfeitoDaReativacao:
    """Efeito de uma ação da Reativação (ver o docstring do módulo). Decide tudo antes de gravar:
    uma recusa ou um texto reprovado não deixa linha nenhuma."""
    acao = contexto.acao
    if acao not in ESTADO_DEPOIS:
        raise ErroAcaoReativacao("ação sem efeito na Reativação")
    mensagem = mensagem_do_card(contexto.card)
    if acao == ACAO_OPT_OUT:
        return _registrar_pedido_opt_out(d, contexto, mensagem)
    hoje = d.data_referencia()
    if d.grupo.tem_controle(mensagem.cliente_pseudo):
        return _no_controle(d, contexto, mensagem, hoje)
    if acao in ACOES_COM_CONTATO:
        bloqueio = verificar_contato(
            d.fonte, mensagem.cliente_pseudo, hoje, d.validade_reclamacao_dias()
        )
        if bloqueio is not None:
            return _recusa(mensagem, bloqueio)
    texto_aprovado: str | None = None
    aprovada_em: date | None = None
    if acao == ACAO_APROVAR:
        texto_aprovado = _texto_da_aprovacao(contexto, mensagem)
        if contexto.payload.texto_editado is None:
            revalidada = revalidar_texto_editado(texto_aprovado, mensagem.corpo, d.config_validador)
            if not revalidada.valida:
                return EfeitoDaReativacao(
                    detalhes_log={"mensagem_id": mensagem.mensagem_id},
                    texto_reprovado=revalidada.checks,
                )
        aprovada_em = hoje
    elif acao == ACAO_CONFIRMAR:
        # Sem linha anterior (Card aprovado antes da tabela), a confirmação conta no mês da
        # Data_Referencia da ação: o limite mensal erra para o lado de não preparar outra mensagem.
        aprovada_em = hoje
    detalhes = _detalhes_aceita(d, contexto, mensagem, hoje)
    _gravar(d, contexto, mensagem, texto_aprovado=texto_aprovado, aprovada_em=aprovada_em)
    if acao == ACAO_CONFIRMAR:
        d.reviews.reativacao_confirmada(
            cliente_pseudo=mensagem.cliente_pseudo,
            mensagem_id=mensagem.mensagem_id,
            card_id=mensagem.card_id,
            seller_id=contexto.seller_id,
            correlacao=contexto.correlacao,
        )
    return EfeitoDaReativacao(detalhes_log=detalhes)


def criar_efeitos(dependencias: DependenciasDasAcoes) -> dict[str, EfeitoReativacao]:
    """Efeitos da Reativação por tipo de ação, para a raiz de composição ligar ao Serviço."""

    def efeito(contexto: ContextoDoEfeito) -> EfeitoDaReativacao:
        return executar_acao(dependencias, contexto)

    return dict.fromkeys(ACOES_DA_REATIVACAO, efeito)


__all__ = [
    "ACAO_APROVAR",
    "ACAO_CONFIRMAR",
    "ACAO_EDITAR",
    "ACAO_OPT_OUT",
    "ACAO_REJEITAR",
    "ACOES_COM_CONTATO",
    "ACOES_DA_REATIVACAO",
    "AGENTE_REATIVACAO",
    "AGENTE_REVIEWS",
    "ESTADO_DEPOIS",
    "EVENTO_CONTROLE_CONTAMINADO",
    "EVENTO_REATIVACAO_CONFIRMADA",
    "MOTIVO_CONTATO_BLOQUEADO",
    "ORIGEM_PEDIDO_CLIENTE",
    "TIPO_CARD",
    "ArmazemMensagem",
    "Bloqueio",
    "ContextoDoEfeito",
    "DependenciasDasAcoes",
    "EfeitoDaReativacao",
    "EfeitoReativacao",
    "ErroAcaoReativacao",
    "GravadorMensagem",
    "GravadorMensagemComChave",
    "GravadorOptOut",
    "GrupoControle",
    "MensagemDoCard",
    "PayloadDoEfeito",
    "RegistroContaminacao",
    "RegistroContaminacaoNoLog",
    "RegistroNoLogDoReviews",
    "RegistroNoReviews",
    "bloqueio_de_contato",
    "criar_efeitos",
    "executar_acao",
    "mensagem_do_card",
    "verificar_contato",
]
