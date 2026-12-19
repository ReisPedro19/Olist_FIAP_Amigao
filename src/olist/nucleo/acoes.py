"""Serviço de Ações: ``POST /v1/acoes`` sem HTTP (tarefa 10.5; R-15, R-18;
Req 2.5, 2.6, 2.9, 22.2, 22.13, 23.5, 38.7; Properties F2 a F5).
O Serviço recebe uma ação humana sobre um Card e responde com o Card novo. Ele garante, nesta
ordem e sob a trava do ``card_id``:
1. **Idempotência** (F3, A23). A chave é ``(usuario_id, id_acao)``. O mesmo ``id_acao`` com o
   mesmo ``tipo``, ``card_id`` e ``payload`` devolve a resposta guardada, sem repetir efeito e sem
   nova entrada no log. Com conteúdo diferente, ``ACAO_NAO_PERMITIDA`` com o motivo
   ``id_acao_reutilizado``. Só as respostas aceitas ficam guardadas: um erro não consome o
   ``id_acao``.
2. **Dono do Card.** O seller só age em Card do próprio ``seller_id``. Card inexistente e Card de
   outro seller dão ``ACESSO_NEGADO``, para a resposta não revelar se o Card existe (ADR-004).
3. **Versão** (F4). ``versao_card`` diferente da atual dá ``CONFLITO_VERSAO`` com o Card atual, e
   nada muda.
4. **Ciclo de vida** (F2). A ação precisa estar em ``acoes_permitidas`` do estado atual, que o
   Serviço recalcula pela tabela de ``estados_card`` e não lê do Card. Se não está, o resultado é
   ``ACAO_NAO_PERMITIDA`` e o Card não muda.
5. **Texto editado** (F5, R-13). ``editar`` e ``aprovar`` com ``texto_editado`` passam pelo
   validador injetado (S7 nos casos do Reviews, S6 nas mensagens da Reativação). Reprovado, o
   resultado é ``VALIDACAO_TEXTO`` com um detalhe por check, e o texto nunca chega ao Card. Sem
   validador instalado, a ação com texto falha fechada (``ERRO_INTERNO``).
6. **Efeito, log, gravação e evento.** A ação aceita sobe ``versao_card`` em 1 (A2: o feedback
   não sobe), grava no Log_Estruturado **antes** de gravar o Card (Req 2.9), grava o Card, guarda
   a resposta para a idempotência e publica ``card.atualizado``.
Nenhuma ação envia nada ao cliente, aplica preço no cadastro ou aprova em lote (Req 2.5, 23.5,
48.9): o Serviço só registra a decisão do seller. Os efeitos de cada agente (gerar o rascunho do
caso, gravar ``opt_out``, montar o ``rascunho_cadastro`` do Mercado) entram por ``EfeitoAcao``,
um por tipo de ação, e rodam depois de todas as validações e antes de gravar.
**Concorrência.** Duas ações no mesmo Card com a mesma versão são serializadas pela trava do
``card_id`` (e pela trava do ``id_acao``, que fecha a corrida de um mesmo ``id_acao`` em Cards
diferentes). Só a primeira vence, e a outra recebe ``CONFLITO_VERSAO``.
**Log.** A entrada ``acao_registrada`` leva ator, ação, ``card_id``, versões e estados, o preço
(``ajustar_preco``) e se houve texto editado. Nunca o texto do seller nem o Card inteiro.
**Camadas (ADR-003).** O ``nucleo`` não importa ``api`` nem ``llm``: o validador de texto, o
validador do Card, o publicador de eventos e os repositórios chegam por porta (``Protocol``).
Persistência em memória até o ADR-006 ser aceito (``card_estado``, ``acao_registrada``,
``feedback``). O relógio é injetado e o instante é o da Data_Referencia, nunca a data atual.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import threading
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any, Final, Protocol

from olist.nucleo.estados_card import (
    ACOES_COM_TEXTO,
    ACOES_QUE_MUDAM_O_CARD,
    FEEDBACK,
    PayloadAcao,
    TransicaoInvalida,
    acoes_permitidas,
    aplicar_acao,
    problemas_do_payload,
    proximo_estado,
)
from olist.observabilidade.log_estruturado import LogEstruturado

EVENTO_ACAO: Final = "acao_registrada"
EVENTO_CARD_NAO_PUBLICADO: Final = "card_atualizado_nao_publicado"
EVENTO_ACAO_CARD_INVALIDO: Final = "acao_card_invalido"
PAPEL_SELLER: Final = "seller"
MENSAGEM_ERRO_INTERNO: Final = "Erro interno. Informe o código de correlação ao suporte."
MOTIVO_ID_REUTILIZADO: Final = "id_acao_reutilizado"
MOTIVO_FORA_DAS_ACOES: Final = "fora_de_acoes_permitidas"
MOTIVO_VERSAO: Final = "versao_desatualizada"
MOTIVO_TEXTO_PADRAO: Final = "texto_invalido"
LIMITE_DETALHES: Final = 20
_PADRAO_CHECK: Final = re.compile(r"^[a-z][a-z0-9_]{0,63}$")

Detalhe = dict[str, Any]
Card = dict[str, Any]


# --------------------------------------------------------------------------- erros
class CodigoErroAcao(StrEnum):
    """Subconjunto de ``contratos/erro.json`` que o Serviço produz. O mapeamento para HTTP é da
    camada ``api``."""

    ACESSO_NEGADO = "ACESSO_NEGADO"
    REQUISICAO_INVALIDA = "REQUISICAO_INVALIDA"
    CONFLITO_VERSAO = "CONFLITO_VERSAO"
    ACAO_NAO_PERMITIDA = "ACAO_NAO_PERMITIDA"
    VALIDACAO_TEXTO = "VALIDACAO_TEXTO"
    CARD_INVALIDO = "CARD_INVALIDO"
    ERRO_INTERNO = "ERRO_INTERNO"


class ErroAcao(Exception):
    """Ação recusada. ``detalhes`` leva só campo e motivo (e ``card_atual`` no conflito)."""

    def __init__(
        self, codigo: CodigoErroAcao, mensagem: str, detalhes: Sequence[Detalhe] = ()
    ) -> None:
        super().__init__(mensagem)
        self.codigo = codigo
        self.mensagem = mensagem
        self.detalhes = tuple(detalhes)


# --------------------------------------------------------------------------- tipos
@dataclass(frozen=True)
class PedidoAcao:
    """Ação já autenticada: ``usuario_id`` e ``seller_id`` vêm da identidade, não do corpo."""

    id_acao: str
    tipo: str
    card_id: str
    versao_card: int
    payload: PayloadAcao
    usuario_id: str
    seller_id: str
    correlacao: str

    def impressao(self) -> str:
        """Resumo do conteúdo que o ``id_acao`` representa: ``tipo``, ``card_id`` e ``payload``.
        A ``versao_card`` fica de fora, como no contrato: um reenvio pode chegar depois de o Card
        ter avançado. O texto do seller entra só no resumo, que não é reversível.
        """
        canonico = json.dumps(
            {
                "tipo": self.tipo,
                "card_id": self.card_id,
                "texto_editado": self.payload.texto_editado,
                "preco": self.payload.preco,
            },
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonico.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ResultadoValidacaoTexto:
    """Resultado do S7 ou do S6 sobre o texto editado. ``checks`` são códigos, nunca o texto."""

    valida: bool
    checks: tuple[str, ...] = ()


class ValidadorTexto(Protocol):
    """Porta dos validadores do texto editado (S7 no Reviews, S6 na Reativação)."""

    def __call__(self, *, tipo_card: str, texto: str) -> ResultadoValidacaoTexto: ...


class ValidadorCard(Protocol):
    """Porta da validação do Esquema_Card 1.1. Devolve ``{campo, motivo}`` por violação."""

    def __call__(self, card: Mapping[str, Any]) -> Sequence[Mapping[str, str]]: ...


class PublicadorCard(Protocol):
    """Porta de saída do evento ``card.atualizado``. O adaptador da API a liga ao SSE."""

    def card_atualizado(self, card: Mapping[str, Any]) -> None: ...


@dataclass(frozen=True)
class ContextoEfeito:
    """O que o efeito de um agente enxerga: o Card atual e quem pediu."""

    card: Mapping[str, Any]
    acao: str
    payload: PayloadAcao
    usuario_id: str
    seller_id: str
    correlacao: str


@dataclass(frozen=True)
class ResultadoEfeito:
    """``rascunho`` é o rascunho novo de ``gerar_rascunho``. ``rascunho_cadastro`` é o cadastro
    guiado de ``seguir`` (``RascunhoCadastro`` do OpenAPI). ``detalhes_log`` são campos que o agente
    quer na entrada ``acao_registrada`` (por exemplo, o preço final do Amigão). Só valores sem texto
    livre do seller: o Serviço não filtra o conteúdo, e nenhum campo sobrescreve os do Serviço."""

    rascunho: Mapping[str, Any] | None = None
    rascunho_cadastro: Mapping[str, Any] | None = None
    detalhes_log: Mapping[str, Any] | None = None


class EfeitoAcao(Protocol):
    """Efeito de um tipo de ação, dono do agente (S6 e S7 do Reviews, tabela ``opt_out``,
    ``interesse_mercado``, cadastro guiado). Roda depois das validações e antes de gravar o Card.
    Se levantar ``ErroAcao`` ou qualquer erro, o Card não muda."""

    def __call__(self, contexto: ContextoEfeito) -> ResultadoEfeito: ...


@dataclass(frozen=True)
class AcaoRegistrada:
    """Linha de ``acao_registrada``: a resposta aceita, guardada para o reenvio do ``id_acao``."""

    usuario_id: str
    id_acao: str
    impressao: str
    card_id: str
    versao_card: int
    tipo: str
    resposta: Mapping[str, Any]


@dataclass(frozen=True)
class FeedbackRegistrado:
    """Linha de ``feedback`` (``util`` ou ``nao_util``). Liga ao Card só por ``card_id``."""

    id_acao: str
    card_id: str
    tipo: str
    usuario_id: str
    seller_id: str


class RepositorioCards(Protocol):
    """Porta de ``card_estado``. ``salvar`` troca o Card inteiro pela versão nova."""

    def obter(self, card_id: str) -> Card | None: ...
    def salvar(self, card: Mapping[str, Any]) -> None: ...


class RepositorioAcoes(Protocol):
    """Porta de ``acao_registrada``, chaveada por ``(usuario_id, id_acao)`` (A23)."""

    def obter(self, usuario_id: str, id_acao: str) -> AcaoRegistrada | None: ...
    def guardar(self, acao: AcaoRegistrada) -> None: ...


class RepositorioFeedback(Protocol):
    """Porta de ``feedback`` (Req 22.2, 22.13)."""

    def registrar(self, feedback: FeedbackRegistrado) -> None: ...


# --------------------------------------------------------------------------- memória
class RepositorioCardsEmMemoria:
    """Cards em memória. Guarda e devolve cópias, então ninguém altera o Card por fora."""

    def __init__(self, cards: Sequence[Mapping[str, Any]] = ()) -> None:
        self._cards: dict[str, Card] = {}
        self._trava = threading.Lock()
        for card in cards:
            self.salvar(card)

    def obter(self, card_id: str) -> Card | None:
        with self._trava:
            card = self._cards.get(card_id)
            return copy.deepcopy(card) if card is not None else None

    def salvar(self, card: Mapping[str, Any]) -> None:
        with self._trava:
            self._cards[str(card["card_id"])] = copy.deepcopy(dict(card))


class RepositorioAcoesEmMemoria:
    def __init__(self) -> None:
        self._acoes: dict[tuple[str, str], AcaoRegistrada] = {}
        self._trava = threading.Lock()

    def obter(self, usuario_id: str, id_acao: str) -> AcaoRegistrada | None:
        with self._trava:
            acao = self._acoes.get((usuario_id, id_acao))
            return _copiar_acao(acao) if acao is not None else None

    def guardar(self, acao: AcaoRegistrada) -> None:
        with self._trava:
            self._acoes[(acao.usuario_id, acao.id_acao)] = _copiar_acao(acao)

    def __len__(self) -> int:
        with self._trava:
            return len(self._acoes)


def _copiar_acao(acao: AcaoRegistrada) -> AcaoRegistrada:
    return AcaoRegistrada(
        usuario_id=acao.usuario_id,
        id_acao=acao.id_acao,
        impressao=acao.impressao,
        card_id=acao.card_id,
        versao_card=acao.versao_card,
        tipo=acao.tipo,
        resposta=copy.deepcopy(dict(acao.resposta)),
    )


class RepositorioFeedbackEmMemoria:
    def __init__(self) -> None:
        self.itens: list[FeedbackRegistrado] = []
        self._trava = threading.Lock()

    def registrar(self, feedback: FeedbackRegistrado) -> None:
        with self._trava:
            self.itens.append(feedback)


# --------------------------------------------------------------------------- travas
class _TravasPorChave:
    """Uma trava por chave, criada ao usar e descartada quando ninguém mais a usa."""

    def __init__(self) -> None:
        self._guarda = threading.Lock()
        self._travas: dict[tuple[str, ...], list[Any]] = {}

    @contextmanager
    def travar(self, *chave: str) -> Iterator[None]:
        with self._guarda:
            entrada = self._travas.setdefault(chave, [threading.Lock(), 0])
            entrada[1] += 1
        try:
            with entrada[0]:
                yield
        finally:
            with self._guarda:
                entrada[1] -= 1
                if entrada[1] == 0:
                    del self._travas[chave]


# --------------------------------------------------------------------------- Serviço
def _checks_seguros(checks: Sequence[str]) -> list[str]:
    """Códigos de check aceitos como ``detalhes[].motivo``. Qualquer outra coisa (como um trecho
    do texto) vira ``texto_invalido``. Sempre devolve ao menos um."""
    achados = list(
        dict.fromkeys(c if _PADRAO_CHECK.fullmatch(c) else MOTIVO_TEXTO_PADRAO for c in checks)
    )
    return achados[:LIMITE_DETALHES] or [MOTIVO_TEXTO_PADRAO]


def _indisponivel(o_que: str) -> ErroAcao:
    return ErroAcao(
        CodigoErroAcao.ERRO_INTERNO,
        f"{o_que} indisponível nesta instalação. Informe o código de correlação ao suporte.",
    )


class ServicoAcoes:
    """Registra ações humanas sobre Cards. Uma instância por processo."""

    def __init__(
        self,
        *,
        cards: RepositorioCards,
        acoes: RepositorioAcoes,
        feedback: RepositorioFeedback,
        validar_card: ValidadorCard,
        publicador: PublicadorCard,
        log: LogEstruturado,
        instante: Callable[[], datetime],
        validador_texto: ValidadorTexto | None = None,
        efeitos: Mapping[str, EfeitoAcao] | None = None,
    ) -> None:
        self._cards = cards
        self._acoes = acoes
        self._feedback = feedback
        self._validar_card = validar_card
        self._publicador = publicador
        self._log = log
        self._instante = instante
        self._validador_texto = validador_texto
        self._efeitos = dict(efeitos or {})
        self._travas = _TravasPorChave()

    # ------------------------------------------------------------------ entrada
    def registrar(self, pedido: PedidoAcao) -> dict[str, Any]:
        """Registra a ação e devolve o corpo de ``AcaoResposta``. Levanta ``ErroAcao``."""
        with ExitStack() as pilha:  # ordem fixa das travas: id_acao e depois card_id
            pilha.enter_context(self._travas.travar("id_acao", pedido.usuario_id, pedido.id_acao))
            pilha.enter_context(self._travas.travar("card", pedido.card_id))
            guardada = self._reenvio(pedido)
            if guardada is not None:
                return guardada
            return self._aceitar(pedido)

    # ------------------------------------------------------------------ passos
    def _reenvio(self, pedido: PedidoAcao) -> dict[str, Any] | None:
        previa = self._acoes.obter(pedido.usuario_id, pedido.id_acao)
        if previa is None:
            return None
        if previa.impressao != pedido.impressao():
            raise ErroAcao(
                CodigoErroAcao.ACAO_NAO_PERMITIDA,
                "Este identificador de ação já foi usado com outro conteúdo.",
                [{"campo": "id_acao", "motivo": MOTIVO_ID_REUTILIZADO}],
            )
        return copy.deepcopy(dict(previa.resposta))

    def _card_do_seller(self, pedido: PedidoAcao) -> Card:
        card = self._cards.obter(pedido.card_id)
        if card is None or card.get("seller_id") != pedido.seller_id:
            raise ErroAcao(CodigoErroAcao.ACESSO_NEGADO, "Acesso negado.")
        return card

    def _aceitar(self, pedido: PedidoAcao) -> dict[str, Any]:
        card = self._card_do_seller(pedido)
        versao_atual = card.get("versao_card")
        if pedido.versao_card != versao_atual:
            raise ErroAcao(
                CodigoErroAcao.CONFLITO_VERSAO,
                "O Card foi atualizado. Recarregamos a versão atual.",
                [{"campo": "versao_card", "motivo": MOTIVO_VERSAO, "card_atual": card}],
            )
        tipo_card = str(card.get("tipo"))
        estado = card.get("estado")
        permitidas = acoes_permitidas(
            tipo_card,
            estado if isinstance(estado, str) else None,
            card.get("corpo") or {},
            dados_insuficientes=bool(card.get("dados_insuficientes")),
        )
        if pedido.tipo not in permitidas or (
            isinstance(estado, str) and proximo_estado(tipo_card, estado, pedido.tipo) is None
        ):
            raise ErroAcao(
                CodigoErroAcao.ACAO_NAO_PERMITIDA,
                "Esta ação não está disponível para o Card no estado atual.",
                [{"campo": "tipo", "motivo": MOTIVO_FORA_DAS_ACOES}],
            )
        problemas = problemas_do_payload(pedido.tipo, pedido.payload)
        if problemas:
            raise ErroAcao(
                CodigoErroAcao.REQUISICAO_INVALIDA, "A requisição é inválida.", problemas
            )
        self._validar_texto(tipo_card, pedido)
        rascunho_cadastro, rascunho_novo, detalhes_log = self._efeito(card, pedido)
        try:
            novo = aplicar_acao(
                card,
                pedido.tipo,
                pedido.payload,
                instante=self._instante(),
                rascunho_novo=rascunho_novo,
            )
        except TransicaoInvalida:
            # A ação já passou por ``acoes_permitidas`` e pela tabela de transições: o que sobra é
            # Card incoerente ou efeito que devolveu dado a mais. É defeito, não erro do seller.
            raise ErroAcao(CodigoErroAcao.ERRO_INTERNO, MENSAGEM_ERRO_INTERNO) from None
        muda = pedido.tipo in ACOES_QUE_MUDAM_O_CARD
        if muda:
            self._conferir_esquema(pedido, novo)
        resposta: dict[str, Any] = {
            "aceita": True,
            "id_acao": pedido.id_acao,
            "card": novo,
            "validacao": {"valida": True, "checks": []},
        }
        if pedido.tipo == "seguir":
            resposta["rascunho_cadastro"] = (
                copy.deepcopy(dict(rascunho_cadastro)) if rascunho_cadastro is not None else None
            )
        self._gravar(pedido, card, novo, resposta, muda=muda, detalhes_log=detalhes_log)
        return copy.deepcopy(resposta)

    def _validar_texto(self, tipo_card: str, pedido: PedidoAcao) -> None:
        texto = pedido.payload.texto_editado
        if pedido.tipo not in ACOES_COM_TEXTO or texto is None:
            return
        if self._validador_texto is None:
            raise _indisponivel("Validação do texto editado")
        resultado = self._validador_texto(tipo_card=tipo_card, texto=texto.strip())
        if resultado.valida:
            return
        raise ErroAcao(
            CodigoErroAcao.VALIDACAO_TEXTO,
            "O texto editado não passou na validação.",
            [
                {"campo": "texto_editado", "motivo": motivo}
                for motivo in _checks_seguros(resultado.checks)
            ],
        )

    def _efeito(
        self, card: Card, pedido: PedidoAcao
    ) -> tuple[Mapping[str, Any] | None, Mapping[str, Any] | None, Mapping[str, Any]]:
        efeito = self._efeitos.get(pedido.tipo)
        if efeito is None:
            if pedido.tipo == "gerar_rascunho":
                raise _indisponivel("Geração de rascunho")
            return None, None, {}
        resultado = efeito(
            ContextoEfeito(
                card=copy.deepcopy(card),
                acao=pedido.tipo,
                payload=pedido.payload,
                usuario_id=pedido.usuario_id,
                seller_id=pedido.seller_id,
                correlacao=pedido.correlacao,
            )
        )
        if pedido.tipo == "gerar_rascunho" and resultado.rascunho is None:
            raise _indisponivel("Geração de rascunho")
        return resultado.rascunho_cadastro, resultado.rascunho, resultado.detalhes_log or {}

    def _conferir_esquema(self, pedido: PedidoAcao, novo: Card) -> None:
        """Rede de segurança: o Card novo tem de continuar válido, ou a ação não vale."""
        violacoes = list(self._validar_card(novo))
        if not violacoes:
            return
        detalhes = [
            {"campo": str(v.get("campo")), "motivo": str(v.get("motivo"))}
            for v in violacoes[:LIMITE_DETALHES]
        ]
        self._log.registrar(
            correlacao=pedido.correlacao,
            evento=EVENTO_ACAO_CARD_INVALIDO,
            agente=novo.get("agente"),
            versao_config=novo.get("versao_config"),
            acao={"tipo": pedido.tipo, "id_acao": pedido.id_acao, "card_id": pedido.card_id},
            resultado={"codigo": "CARD_INVALIDO", "campos": detalhes},
        )
        raise ErroAcao(
            CodigoErroAcao.CARD_INVALIDO,
            "O Card resultante não atende ao Esquema_Card e a ação não foi aplicada. "
            "Informe o código de correlação ao suporte.",
            detalhes,
        )

    def _gravar(
        self,
        pedido: PedidoAcao,
        antes: Card,
        depois: Card,
        resposta: dict[str, Any],
        *,
        muda: bool,
        detalhes_log: Mapping[str, Any],
    ) -> None:
        """Log primeiro (Req 2.9), depois o Card, a resposta guardada e o evento."""
        eh_feedback = pedido.tipo in FEEDBACK
        acao: dict[str, Any] = {
            **copy.deepcopy(dict(detalhes_log)),
            "tipo": pedido.tipo,
            "id_acao": pedido.id_acao,
            "card_id": pedido.card_id,
            "versao_card_anterior": antes.get("versao_card"),
            "versao_card_nova": depois.get("versao_card"),
            "estado_anterior": antes.get("estado"),
            "estado_novo": depois.get("estado"),
        }
        if pedido.tipo == "ajustar_preco":
            acao["preco"] = pedido.payload.preco
        if pedido.tipo in ACOES_COM_TEXTO:
            acao["texto_editado"] = pedido.payload.texto_editado is not None
        if eh_feedback:
            acao["feedback"] = "util" if pedido.tipo == "feedback_util" else "nao_util"
        self._log.registrar(
            correlacao=pedido.correlacao,
            evento=EVENTO_ACAO,
            agente=antes.get("agente"),
            versao_config=antes.get("versao_config"),
            decisao_humana={"usuario_id": pedido.usuario_id, "papel": PAPEL_SELLER},
            acao=acao,
            resultado={"aceita": True, "validacao": {"valida": True, "checks": []}},
            detalhes={"seller_id": pedido.seller_id, "tipo_card": antes.get("tipo")},
        )
        if eh_feedback:
            self._feedback.registrar(
                FeedbackRegistrado(
                    id_acao=pedido.id_acao,
                    card_id=pedido.card_id,
                    tipo=str(acao["feedback"]),
                    usuario_id=pedido.usuario_id,
                    seller_id=pedido.seller_id,
                )
            )
        else:
            self._cards.salvar(depois)
        self._acoes.guardar(
            AcaoRegistrada(
                usuario_id=pedido.usuario_id,
                id_acao=pedido.id_acao,
                impressao=pedido.impressao(),
                card_id=pedido.card_id,
                versao_card=int(depois["versao_card"]),
                tipo=pedido.tipo,
                resposta=resposta,
            )
        )
        if muda:
            self._publicar(pedido, depois)

    def _publicar(self, pedido: PedidoAcao, card: Card) -> None:
        """Falha do evento não desfaz a ação: o Painel reconcilia por ``versao_card`` (A22)."""
        try:
            self._publicador.card_atualizado(copy.deepcopy(card))
        except Exception as excecao:
            self._log.registrar(
                correlacao=pedido.correlacao,
                evento=EVENTO_CARD_NAO_PUBLICADO,
                agente=card.get("agente"),
                detalhes={"card_id": pedido.card_id, "excecao": type(excecao).__name__},
            )


__all__ = [
    "AcaoRegistrada",
    "CodigoErroAcao",
    "ContextoEfeito",
    "EfeitoAcao",
    "ErroAcao",
    "FeedbackRegistrado",
    "PedidoAcao",
    "PublicadorCard",
    "RepositorioAcoes",
    "RepositorioAcoesEmMemoria",
    "RepositorioCards",
    "RepositorioCardsEmMemoria",
    "RepositorioFeedback",
    "RepositorioFeedbackEmMemoria",
    "ResultadoEfeito",
    "ResultadoValidacaoTexto",
    "ServicoAcoes",
    "ValidadorCard",
    "ValidadorTexto",
]
