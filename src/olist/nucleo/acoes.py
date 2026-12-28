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

**Reversão** (``reverter``, gate 6.6, A-02; Req 46.15, 2.5, 22.2). ``POST
/v1/acoes/{id_acao_revertida}/reversao`` desfaz uma ação reversível (``REVERSIVEIS``: as três do
Amigão e o ``ignorar`` do Mercado)
dentro da janela, lida da Configuracao_Global e medida no relógio injetado. Verifica, nesta
ordem: idempotência (o mesmo espaço ``(usuario_id, id_acao)``), dono, versão e reversibilidade
(``acao_nao_reversivel``, ``acao_ja_revertida``, ``card_mudou_depois``, ``janela_vencida``).
Restaura o estado que ``acao_registrada`` guardou, sobe a ``versao_card`` em 1, grava
``reversao_registrada`` antes do Card (Req 2.9) e publica ``card.atualizado``. A reversão não se
desfaz e não tem efeito fora do Card, salvo o ``EfeitoReversao`` do agente para a ação desfeita
(18.15: o ``ignorar`` do Mercado remove a linha de ``interesse_mercado``). Esse efeito roda depois
de todas as validações e do esquema do Card novo, e antes do log e da gravação.

Nenhuma ação envia nada ao cliente, aplica preço no cadastro ou aprova em lote (Req 2.5, 23.5,
48.9): o Serviço só registra a decisão do seller. Os efeitos de cada agente (gerar o rascunho do
caso, gravar ``opt_out``, montar o ``rascunho_cadastro`` do Mercado) entram por ``EfeitoAcao``,
um por tipo de ação, e rodam depois de todas as validações e antes de gravar. Quando dois agentes
têm a mesma ação (``aprovar`` no Reviews e na Reativação), ``efeitos_por_tipo_de_card`` escolhe o
efeito pelo ``tipo`` do Card (20.3). O efeito pode recusar (``recusa``, 422 ``ACAO_NAO_PERMITIDA``)
ou reprovar um texto que revalidou (``texto_reprovado``, 422 ``VALIDACAO_TEXTO``).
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
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any, Final, Protocol

from olist.nucleo.configuracao.recarga import janela_reversao_padrao_minutos
from olist.nucleo.estados_card import (
    ACOES_COM_TEXTO,
    ACOES_QUE_MUDAM_O_CARD,
    ACOES_REVERSIVEIS,
    FEEDBACK,
    REVERSIVEIS,
    PayloadAcao,
    TransicaoInvalida,
    acoes_permitidas,
    aplicar_acao,
    problemas_do_payload,
    proximo_estado,
    restaurar_estado,
)
from olist.observabilidade.identificadores import IDS_DA_PLATAFORMA
from olist.observabilidade.log_estruturado import LogEstruturado

EVENTO_ACAO: Final = "acao_registrada"
EVENTO_CARD_NAO_PUBLICADO: Final = "card_atualizado_nao_publicado"
EVENTO_ACAO_CARD_INVALIDO: Final = "acao_card_invalido"
EVENTO_REVERSAO: Final = "reversao_registrada"
TIPO_REVERSAO: Final = "reversao"
PAPEL_SELLER: Final = "seller"
MENSAGEM_ERRO_INTERNO: Final = "Erro interno. Informe o código de correlação ao suporte."
MOTIVO_ID_REUTILIZADO: Final = "id_acao_reutilizado"
MOTIVO_FORA_DAS_ACOES: Final = "fora_de_acoes_permitidas"
MOTIVO_VERSAO: Final = "versao_desatualizada"
MOTIVO_TEXTO_PADRAO: Final = "texto_invalido"
MOTIVO_NAO_REVERSIVEL: Final = "acao_nao_reversivel"
MOTIVO_JA_REVERTIDA: Final = "acao_ja_revertida"
MOTIVO_JANELA_VENCIDA: Final = "janela_vencida"
MOTIVO_CARD_MUDOU: Final = "card_mudou_depois"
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
class PedidoReversao:
    """Reversão já autenticada. ``id_acao`` é o da reversão, e ``id_acao_revertida`` o da ação
    desfeita. Não leva ``card_id`` nem ``tipo``: o Serviço lê da ação revertida."""

    id_acao: str
    id_acao_revertida: str
    versao_card: int
    usuario_id: str
    seller_id: str
    correlacao: str

    def impressao(self) -> str:
        """Resumo do que o ``id_acao`` da reversão representa. A ``versao_card`` fica de fora, como
        em ``PedidoAcao``: o reenvio pode chegar depois de o Card ter avançado."""
        canonico = json.dumps(
            {"tipo": TIPO_REVERSAO, "id_acao_revertida": self.id_acao_revertida},
            sort_keys=True,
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

    def __call__(
        self, *, tipo_card: str, texto: str, card: Mapping[str, Any]
    ) -> ResultadoValidacaoTexto: ...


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
    #: Motivo de recusa do efeito (código, sem texto livre). Com ele o Serviço responde 422
    #: ``ACAO_NAO_PERMITIDA`` com esse motivo, sem aplicar a ação e sem guardar o ``id_acao``.
    recusa: str | None = None
    #: Checks reprovados quando o efeito revalidou um texto que não veio no ``payload`` (o
    #: ``aprovar`` da Reativação sem ``texto_editado`` revalida a mensagem do Card no S6, 20.3).
    #: Com eles o Serviço responde 422 ``VALIDACAO_TEXTO``, como no texto editado (F5, R-13).
    texto_reprovado: tuple[str, ...] = ()


class EfeitoAcao(Protocol):
    """Efeito de um tipo de ação, dono do agente (S6 e S7 do Reviews, tabela ``opt_out``,
    ``interesse_mercado``, cadastro guiado). Roda depois das validações e antes de gravar o Card.
    Se levantar ``ErroAcao`` ou qualquer erro, o Card não muda."""

    def __call__(self, contexto: ContextoEfeito) -> ResultadoEfeito: ...


@dataclass(frozen=True)
class ContextoReversao:
    """O que o efeito da reversão enxerga: o Card como está (antes de voltar) e a ação desfeita."""

    card: Mapping[str, Any]
    acao_desfeita: str
    id_acao_revertida: str
    usuario_id: str
    seller_id: str
    correlacao: str


@dataclass(frozen=True)
class ResultadoReversao:
    """``detalhes_log``: campos de ``reversao_registrada``, só valores sem texto livre. Nenhum
    campo sobrescreve os do Serviço."""

    detalhes_log: Mapping[str, Any] | None = None


class EfeitoReversao(Protocol):
    """Efeito de desfazer um tipo de ação (dono do agente). Se levantar erro, a reversão não vale:
    o Card não muda e nada é guardado."""

    def __call__(self, contexto: ContextoReversao) -> ResultadoReversao: ...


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
    #: Para a reversão (13.8): o estado de antes da ação, o instante dela e o fim da janela do
    #: "desfazer" (``None`` quando a ação não é reversível). ``id_acao_revertida`` só nas linhas de
    #: reversão (``tipo == "reversao"``).
    estado_anterior: str | None = None
    instante: datetime | None = None
    reversivel_ate: datetime | None = None
    id_acao_revertida: str | None = None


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

    def ultimo_do_seller(self, seller_id: str, tipo: str) -> Card | None:
        """Card de ``tipo`` do seller salvo por último, ou ``None`` (leitura do Chat_Agente)."""
        ...


class RepositorioCardsComVersao(RepositorioCards, Protocol):
    """``RepositorioCards`` com gravação condicionada à ``versao_card`` (leitura e gravação de
    quem remonta um Card fora do Serviço de Ações, como o Mercado)."""

    def salvar_se_versao(self, card: Mapping[str, Any], versao_lida: int | None) -> bool:
        """Grava ``card`` só se o Card guardado ainda tem a ``versao_card`` lida (``None``: só se
        não há Card guardado). Devolve se gravou. A conferência e a gravação são atômicas."""
        ...


class RepositorioAcoes(Protocol):
    """Porta de ``acao_registrada``, chaveada por ``(usuario_id, id_acao)`` (A23)."""

    def obter(self, usuario_id: str, id_acao: str) -> AcaoRegistrada | None: ...
    def guardar(self, acao: AcaoRegistrada) -> None: ...

    def reversao_de(self, usuario_id: str, id_acao_revertida: str) -> AcaoRegistrada | None:
        """Linha da reversão que desfez ``id_acao_revertida``, se houver."""
        ...


class RepositorioFeedback(Protocol):
    """Porta de ``feedback`` (Req 22.2, 22.13)."""

    def registrar(self, feedback: FeedbackRegistrado) -> None: ...


# --------------------------------------------------------------------------- memória
class RepositorioCardsEmMemoria:
    """Cards em memória. Guarda e devolve cópias, então ninguém altera o Card por fora."""

    def __init__(self, cards: Sequence[Mapping[str, Any]] = ()) -> None:
        self._cards: dict[str, Card] = {}
        self._criacao: dict[str, int] = {}  # card_id -> ordem do primeiro salvamento
        self._trava = threading.Lock()
        for card in cards:
            self.salvar(card)

    def _guardar(self, card_id: str, card: Mapping[str, Any]) -> None:
        """Grava sob a trava. Sai e volta ao fim do dicionário: a ordem de inserção é a do último
        salvamento. A ordem de criação fica com o primeiro."""
        self._cards.pop(card_id, None)
        self._cards[card_id] = copy.deepcopy(dict(card))
        self._criacao.setdefault(card_id, len(self._criacao))

    def obter(self, card_id: str) -> Card | None:
        with self._trava:
            card = self._cards.get(card_id)
            return copy.deepcopy(card) if card is not None else None

    def salvar(self, card: Mapping[str, Any]) -> None:
        with self._trava:
            self._guardar(str(card["card_id"]), card)

    def salvar_se_versao(self, card: Mapping[str, Any], versao_lida: int | None) -> bool:
        with self._trava:
            card_id = str(card["card_id"])
            atual = self._cards.get(card_id)
            if (None if atual is None else atual.get("versao_card")) != versao_lida:
                return False
            self._guardar(card_id, card)
            return True

    def listar_do_seller(self, seller_id: str) -> list[tuple[int, Card]]:
        """``(ordem_de_criacao, cópia do Card)`` de todos os Cards do seller, de qualquer tipo.
        A ordem de criação é a do primeiro salvamento do ``card_id`` e não muda com as versões
        novas (leitura de ``GET /v1/cards``)."""
        with self._trava:
            return [
                (self._criacao[card_id], copy.deepcopy(card))
                for card_id, card in self._cards.items()
                if card.get("seller_id") == seller_id
            ]

    def listar(self, *, tipo: str, seller_id: str | None = None) -> list[Card]:
        """Cópias dos Cards do ``tipo`` (e do seller, se informado), na ordem do último salvamento.
        Leitura da caixa de entrada do Reviews (tarefa 17.4)."""
        with self._trava:
            return [
                copy.deepcopy(card)
                for card in self._cards.values()
                if card.get("tipo") == tipo and seller_id in (None, card.get("seller_id"))
            ]

    def ultimo_do_seller(self, seller_id: str, tipo: str) -> Card | None:
        with self._trava:
            for card in reversed(self._cards.values()):
                if card.get("seller_id") == seller_id and card.get("tipo") == tipo:
                    return copy.deepcopy(card)
            return None


class RepositorioAcoesEmMemoria:
    def __init__(self) -> None:
        self._acoes: dict[tuple[str, str], AcaoRegistrada] = {}
        self._reversoes: dict[tuple[str, str], str] = {}
        self._trava = threading.Lock()

    def obter(self, usuario_id: str, id_acao: str) -> AcaoRegistrada | None:
        with self._trava:
            acao = self._acoes.get((usuario_id, id_acao))
            return _copiar_acao(acao) if acao is not None else None

    def guardar(self, acao: AcaoRegistrada) -> None:
        with self._trava:
            self._acoes[(acao.usuario_id, acao.id_acao)] = _copiar_acao(acao)
            if acao.id_acao_revertida is not None:
                self._reversoes[(acao.usuario_id, acao.id_acao_revertida)] = acao.id_acao

    def reversao_de(self, usuario_id: str, id_acao_revertida: str) -> AcaoRegistrada | None:
        with self._trava:
            id_reversao = self._reversoes.get((usuario_id, id_acao_revertida))
            acao = self._acoes.get((usuario_id, id_reversao)) if id_reversao else None
            return _copiar_acao(acao) if acao is not None else None

    def __len__(self) -> int:
        with self._trava:
            return len(self._acoes)

    def listar(self) -> list[AcaoRegistrada]:
        """Cópias de todas as ações e reversões guardadas. Leitura de ``v_metricas_agente``
        (adoção, tarefa 21.2): a ação desfeita é a que tem uma reversão apontando para ela."""
        with self._trava:
            return [_copiar_acao(acao) for acao in self._acoes.values()]


def _copiar_acao(acao: AcaoRegistrada) -> AcaoRegistrada:
    return AcaoRegistrada(
        usuario_id=acao.usuario_id,
        id_acao=acao.id_acao,
        impressao=acao.impressao,
        card_id=acao.card_id,
        versao_card=acao.versao_card,
        tipo=acao.tipo,
        resposta=copy.deepcopy(dict(acao.resposta)),
        estado_anterior=acao.estado_anterior,
        instante=acao.instante,
        reversivel_ate=acao.reversivel_ate,
        id_acao_revertida=acao.id_acao_revertida,
    )


class RepositorioFeedbackEmMemoria:
    def __init__(self) -> None:
        self.itens: list[FeedbackRegistrado] = []
        self._trava = threading.Lock()

    def registrar(self, feedback: FeedbackRegistrado) -> None:
        with self._trava:
            self.itens.append(feedback)

    def listar(self) -> list[FeedbackRegistrado]:
        """Cópia da lista de feedbacks, para ``v_metricas_agente`` (precisão, tarefa 21.2)."""
        with self._trava:
            return list(self.itens)


# --------------------------------------------------------------------------- travas
class TravasPorChave:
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


def _texto_reprovado(checks: Sequence[str]) -> ErroAcao:
    """``VALIDACAO_TEXTO`` com um detalhe por check seguro. Nunca repete o texto."""
    return ErroAcao(
        CodigoErroAcao.VALIDACAO_TEXTO,
        "O texto editado não passou na validação.",
        [{"campo": "texto_editado", "motivo": motivo} for motivo in _checks_seguros(checks)],
    )


class _EfeitoDoTipoDeCard:
    """Efeito de uma ação que escolhe o agente pelo ``tipo`` do Card (ver
    ``efeitos_por_tipo_de_card``). Tipo sem efeito para a ação falha fechado."""

    def __init__(self, acao: str, por_tipo: Mapping[str, EfeitoAcao]) -> None:
        self._acao = acao
        self._por_tipo = dict(por_tipo)

    def __call__(self, contexto: ContextoEfeito) -> ResultadoEfeito:
        efeito = self._por_tipo.get(str(contexto.card.get("tipo")))
        if efeito is None:
            raise _indisponivel(f"Efeito da ação {self._acao} para este tipo de Card")
        return efeito(contexto)


def efeitos_por_tipo_de_card(
    por_tipo: Mapping[str, Mapping[str, EfeitoAcao]],
) -> dict[str, EfeitoAcao]:
    """Junta os efeitos de cada agente (``tipo de Card -> ação -> efeito``) num efeito por ação
    que escolhe o agente pelo ``tipo`` do Card (tarefa 20.3).

    ``aprovar``, ``editar``, ``rejeitar`` e ``registrar_pedido_opt_out`` existem no Reviews e na
    Reativação, com efeitos diferentes. Se a ação tem efeito para algum tipo e o Card é de outro, a
    ação falha fechada (``ERRO_INTERNO``): um opt-out nunca é aceito sem gravar ``opt_out``. Ação
    sem efeito em nenhum tipo fica fora do resultado, e o Serviço a aplica sem efeito.
    """
    acoes: dict[str, dict[str, EfeitoAcao]] = {}
    for tipo, efeitos in por_tipo.items():
        for acao, efeito in efeitos.items():
            acoes.setdefault(acao, {})[tipo] = efeito
    return {acao: _EfeitoDoTipoDeCard(acao, tipos) for acao, tipos in acoes.items()}


def _indisponivel(o_que: str) -> ErroAcao:
    return ErroAcao(
        CodigoErroAcao.ERRO_INTERNO,
        f"{o_que} indisponível nesta instalação. Informe o código de correlação ao suporte.",
    )


def _janela_padrao() -> timedelta:
    return timedelta(minutes=janela_reversao_padrao_minutos())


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
        janela_reversao: Callable[[], timedelta] | None = None,
        efeitos_reversao: Mapping[str, EfeitoReversao] | None = None,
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
        self._efeitos_reversao = dict(efeitos_reversao or {})
        self._janela_reversao = janela_reversao or _janela_padrao
        self._travas = TravasPorChave()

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

    def reverter(self, pedido: PedidoReversao) -> dict[str, Any]:
        """Desfaz uma ação reversível e devolve ``{aceita, id_acao, id_acao_revertida, card}``.
        Levanta ``ErroAcao``."""
        with self._travas.travar("id_acao", pedido.usuario_id, pedido.id_acao):
            guardada = self._reenvio(pedido)
            if guardada is not None:
                return guardada
            desfeita = self._acoes.obter(pedido.usuario_id, pedido.id_acao_revertida)
            if desfeita is None:  # inexistente ou de outro usuário: a resposta não distingue
                raise ErroAcao(CodigoErroAcao.ACESSO_NEGADO, "Acesso negado.")
            with self._travas.travar("card", desfeita.card_id):
                return self._reverter(pedido, desfeita)

    # ------------------------------------------------------------------ passos
    def _reenvio(self, pedido: PedidoAcao | PedidoReversao) -> dict[str, Any] | None:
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
        self._validar_texto(tipo_card, pedido, card)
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
        reversivel_ate = self._reversivel_ate(tipo_card, pedido.tipo)
        if reversivel_ate is not None:
            resposta["reversao"] = {"reversivel_ate": reversivel_ate.isoformat()}
        self._gravar(
            pedido,
            card,
            novo,
            resposta,
            muda=muda,
            detalhes_log=detalhes_log,
            reversivel_ate=reversivel_ate,
        )
        return copy.deepcopy(resposta)

    def _reversivel_ate(self, tipo_card: str, tipo_acao: str) -> datetime | None:
        """Fim da janela do "desfazer" da ação, ou ``None`` se a ação não é reversível."""
        if tipo_acao not in REVERSIVEIS.get(tipo_card, frozenset()):
            return None
        return self._instante() + self._janela_reversao()

    def _reverter(self, pedido: PedidoReversao, desfeita: AcaoRegistrada) -> dict[str, Any]:
        card = self._cards.obter(desfeita.card_id)
        if card is None or card.get("seller_id") != pedido.seller_id:
            raise ErroAcao(CodigoErroAcao.ACESSO_NEGADO, "Acesso negado.")
        if pedido.versao_card != card.get("versao_card"):
            raise ErroAcao(
                CodigoErroAcao.CONFLITO_VERSAO,
                "O Card foi atualizado. Recarregamos a versão atual.",
                [{"campo": "versao_card", "motivo": MOTIVO_VERSAO, "card_atual": card}],
            )
        self._conferir_reversibilidade(pedido, desfeita, card)
        try:
            novo = restaurar_estado(
                card, acao_desfeita=desfeita.tipo, estado_anterior=str(desfeita.estado_anterior)
            )
        except TransicaoInvalida:
            raise ErroAcao(CodigoErroAcao.ERRO_INTERNO, MENSAGEM_ERRO_INTERNO) from None
        self._conferir_esquema(pedido, novo)
        detalhes_efeito = self._efeito_reversao(card, pedido, desfeita)
        resposta: dict[str, Any] = {
            "aceita": True,
            "id_acao": pedido.id_acao,
            "id_acao_revertida": pedido.id_acao_revertida,
            "card": novo,
        }
        self._log.registrar(
            correlacao=pedido.correlacao,
            evento=EVENTO_REVERSAO,
            agente=card.get("agente"),
            versao_config=card.get("versao_config"),
            decisao_humana={"usuario_id": pedido.usuario_id, "papel": PAPEL_SELLER},
            acao={
                **copy.deepcopy(dict(detalhes_efeito)),
                "tipo": TIPO_REVERSAO,
                "id_acao": pedido.id_acao,
                "id_acao_revertida": pedido.id_acao_revertida,
                "tipo_desfeito": desfeita.tipo,
                "card_id": desfeita.card_id,
                "versao_card_anterior": card.get("versao_card"),
                "versao_card_nova": novo.get("versao_card"),
                "estado_anterior": card.get("estado"),
                "estado_novo": novo.get("estado"),
            },
            resultado={"aceita": True},
            detalhes={"seller_id": pedido.seller_id, "tipo_card": card.get("tipo")},
            formatos_isentos=IDS_DA_PLATAFORMA,  # Req 22.14, como em acao_registrada
        )
        self._cards.salvar(novo)
        self._acoes.guardar(
            AcaoRegistrada(
                usuario_id=pedido.usuario_id,
                id_acao=pedido.id_acao,
                impressao=pedido.impressao(),
                card_id=desfeita.card_id,
                versao_card=int(novo["versao_card"]),
                tipo=TIPO_REVERSAO,
                resposta=resposta,
                instante=self._instante(),
                id_acao_revertida=pedido.id_acao_revertida,
            )
        )
        self._publicar(pedido, novo)
        return copy.deepcopy(resposta)

    def _efeito_reversao(
        self, card: Card, pedido: PedidoReversao, desfeita: AcaoRegistrada
    ) -> Mapping[str, Any]:
        """Efeito do agente para a ação desfeita, se houver. Devolve os campos extras do log."""
        efeito = self._efeitos_reversao.get(desfeita.tipo)
        if efeito is None:
            return {}
        resultado = efeito(
            ContextoReversao(
                card=copy.deepcopy(card),
                acao_desfeita=desfeita.tipo,
                id_acao_revertida=pedido.id_acao_revertida,
                usuario_id=pedido.usuario_id,
                seller_id=pedido.seller_id,
                correlacao=pedido.correlacao,
            )
        )
        return resultado.detalhes_log or {}

    def _conferir_reversibilidade(
        self, pedido: PedidoReversao, desfeita: AcaoRegistrada, card: Card
    ) -> None:
        """Ordem: não reversível, já revertida, Card mudou depois, janela vencida."""
        motivo: str | None = None
        if desfeita.tipo not in ACOES_REVERSIVEIS or desfeita.estado_anterior is None:
            motivo = MOTIVO_NAO_REVERSIVEL
        elif self._acoes.reversao_de(pedido.usuario_id, pedido.id_acao_revertida) is not None:
            motivo = MOTIVO_JA_REVERTIDA
        elif card.get("versao_card") != desfeita.versao_card:
            motivo = MOTIVO_CARD_MUDOU
        elif desfeita.reversivel_ate is None or self._instante() > desfeita.reversivel_ate:
            motivo = MOTIVO_JANELA_VENCIDA
        if motivo is not None:
            raise ErroAcao(
                CodigoErroAcao.ACAO_NAO_PERMITIDA,
                "Esta ação não pode ser desfeita.",
                [{"campo": "id_acao_revertida", "motivo": motivo}],
            )

    def _validar_texto(self, tipo_card: str, pedido: PedidoAcao, card: Mapping[str, Any]) -> None:
        texto = pedido.payload.texto_editado
        if pedido.tipo not in ACOES_COM_TEXTO or texto is None:
            return
        if self._validador_texto is None:
            raise _indisponivel("Validação do texto editado")
        resultado = self._validador_texto(tipo_card=tipo_card, texto=texto.strip(), card=card)
        if resultado.valida:
            return
        raise _texto_reprovado(resultado.checks)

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
        if resultado.recusa is not None:
            raise ErroAcao(
                CodigoErroAcao.ACAO_NAO_PERMITIDA,
                "Esta ação não está disponível: o contato com o cliente está bloqueado.",
                [{"campo": "tipo", "motivo": resultado.recusa}],
            )
        if resultado.texto_reprovado:
            raise _texto_reprovado(resultado.texto_reprovado)
        if pedido.tipo == "gerar_rascunho" and resultado.rascunho is None:
            raise _indisponivel("Geração de rascunho")
        return resultado.rascunho_cadastro, resultado.rascunho, resultado.detalhes_log or {}

    def _conferir_esquema(self, pedido: PedidoAcao | PedidoReversao, novo: Card) -> None:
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
            acao={
                "tipo": pedido.tipo if isinstance(pedido, PedidoAcao) else TIPO_REVERSAO,
                "id_acao": pedido.id_acao,
                "card_id": novo.get("card_id"),
            },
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
        reversivel_ate: datetime | None,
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
            # Req 22.14 e 22.8: o seller_id do Olist (32 hexadecimais), o usuario_id do seller, o
            # card_id e o id_acao ficam inteiros, se tiverem o formato da Plataforma.
            formatos_isentos=IDS_DA_PLATAFORMA,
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
                estado_anterior=antes.get("estado"),
                instante=self._instante(),
                reversivel_ate=reversivel_ate,
            )
        )
        if muda:
            self._publicar(pedido, depois)

    def _publicar(self, pedido: PedidoAcao | PedidoReversao, card: Card) -> None:
        """Falha do evento não desfaz a ação: o Painel reconcilia por ``versao_card`` (A22)."""
        try:
            self._publicador.card_atualizado(copy.deepcopy(card))
        except Exception as excecao:
            self._log.registrar(
                correlacao=pedido.correlacao,
                evento=EVENTO_CARD_NAO_PUBLICADO,
                agente=card.get("agente"),
                detalhes={"card_id": card.get("card_id"), "excecao": type(excecao).__name__},
            )


__all__ = [
    "AcaoRegistrada",
    "CodigoErroAcao",
    "ContextoEfeito",
    "ContextoReversao",
    "EfeitoAcao",
    "EfeitoReversao",
    "ErroAcao",
    "FeedbackRegistrado",
    "PedidoAcao",
    "PedidoReversao",
    "PublicadorCard",
    "RepositorioAcoes",
    "RepositorioAcoesEmMemoria",
    "RepositorioCards",
    "RepositorioCardsComVersao",
    "RepositorioCardsEmMemoria",
    "RepositorioFeedback",
    "RepositorioFeedbackEmMemoria",
    "ResultadoEfeito",
    "ResultadoReversao",
    "ResultadoValidacaoTexto",
    "ServicoAcoes",
    "TravasPorChave",
    "ValidadorCard",
    "ValidadorTexto",
    "efeitos_por_tipo_de_card",
]
