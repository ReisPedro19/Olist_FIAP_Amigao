"""Ambiente de ``POST /v1/acoes`` para os testes de propriedade (tarefa 10.7).

Reúne o que as Properties 56 e F2 a F5 repetem: uma instalação isolada por exemplo do Hypothesis
(Serviço, repositórios, log, SSE e validador de texto), a aplicação ASGI **compartilhada** (montar
a aplicação custa cerca de 100 ms, e as propriedades rodam 100 exemplos), o espião de envio ao
cliente e os oráculos do ciclo de vida, escritos a partir do contrato e do design e não da
produção.

Sem rede, sem credenciais e sem data atual: o instante do Serviço é injetado.
"""

from __future__ import annotations

import http.client
import smtplib
import socket
import sys
import urllib.request
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from functools import cache
from typing import Any, Final
from unittest import mock

from olist.api.app import criar_app
from olist.api.erros import CodigoErro
from olist.api.montador_card import violacoes_do_card
from olist.api.rotas.acoes import PublicadorCardSse
from olist.nucleo.acoes import (
    EfeitoAcao,
    EfeitoReversao,
    RepositorioAcoesEmMemoria,
    RepositorioCardsEmMemoria,
    RepositorioFeedbackEmMemoria,
    ResultadoValidacaoTexto,
    ServicoAcoes,
    ValidadorTexto,
)
from olist.nucleo.estados_card import FEEDBACK, TIPOS_DE_ACAO
from olist.observabilidade.log_estruturado import (
    EntradaLog,
    FiltroLog,
    LogEstruturado,
    RepositorioLogEmMemoria,
)
from tests.api.cliente_asgi import ClienteAsgi, Resposta
from tests.api.contratos import erros_de_esquema, validador_de_esquema
from tests.api.fonte_eventos_falsa import FonteEventosFalsa
from tests.nucleo.apoio_acoes import validador_guardrails

SELLER: Final = "seller_001"
OUTRO_SELLER: Final = "seller_002"
CABECALHOS_SELLER: Final = {"X-Demo-Usuario": f"seller:{SELLER}"}
CABECALHOS_OUTRO: Final = {"X-Demo-Usuario": f"seller:{OUTRO_SELLER}"}
ATOR_SELLER: Final = {"usuario_id": f"seller:{SELLER}", "papel": "seller"}
ATOR_OUTRO: Final = {"usuario_id": f"seller:{OUTRO_SELLER}", "papel": "seller"}
CAMINHO: Final = "/v1/acoes"
EVENTO_ACAO: Final = "acao_registrada"
EVENTO_REVERSAO: Final = "reversao_registrada"
#: Janela do "desfazer" do ambiente, a padrão do contrato (``openapi.yaml`` 1.3.0, 15 minutos).
JANELA_REVERSAO: Final = timedelta(minutes=15)
#: Ações que o "desfazer" reverte, por tipo de Card, como o contrato publica (``openapi.yaml``
#: 1.3.0, gate 6.6 A-02). Oráculo da reversão, escrito do contrato e não de ``REVERSIVEIS``: as três
#: do Amigão e o ``ignorar`` do Mercado (18.15). ``seguir`` e ``registrar_interesse`` não revertem.
REVERSIVEIS_DO_DESIGN: Final[Mapping[str, frozenset[str]]] = {
    "amigao": frozenset({"aplicar_preco_sugerido", "ajustar_preco", "ignorar_recomendacao"}),
    "mercado_oportunidade": frozenset({"ignorar"}),
}
CAMINHO_REVERSAO: Final = "/v1/acoes/{}/reversao"


# --------------------------------------------------------------------------- oráculos
def acoes_do_contrato(card: Mapping[str, Any]) -> list[str]:
    """Ações que ``contratos/esquema_card/ciclo_de_vida.json`` admite para o estado do Card.

    O contrato diz quais itens ``acoes_permitidas`` pode ter, por estado e por regra do corpo
    (``items.enum``). O oráculo testa cada ação sozinha na lista e guarda as que o ``enum`` aceita.
    Assim a Property não depende de ``estados_card.acoes_permitidas``, que é a produção.
    """
    permitidas: list[str] = []
    for acao in TIPOS_DE_ACAO:
        candidato = {**card, "acoes_permitidas": [acao, *FEEDBACK]}
        erros = list(validador_de_esquema("esquema_card/ciclo_de_vida.json").iter_errors(candidato))
        if any(list(e.absolute_path)[:1] == ["estado"] for e in erros):
            raise AssertionError(f"estado fora do ciclo de vida: {card.get('estado')!r}")
        if not any(e.validator == "enum" and "acoes_permitidas" in e.absolute_path for e in erros):
            permitidas.append(acao)
    return permitidas


#: Destino de cada ação por ``(tipo de Card, estado)``, lido dos diagramas de estado do design de
#: front-end (ciclo do caso, da oportunidade e da mensagem). O feedback não muda o estado e fica
#: fora da tabela. Premissas que os diagramas não cobrem, as mesmas da entrega 10.5:
#: ``gerar_rascunho`` em ``aberto`` leva a ``em_tratamento``; ``rejeitar`` em ``em_tratamento``
#: fica em ``em_tratamento``; ``registrar_pedido_opt_out`` no caso não muda o estado e na mensagem
#: leva a ``rejeitada``.
DESTINO_DO_DESIGN: Final[Mapping[tuple[str, str], Mapping[str, str]]] = {
    ("amigao", "analisado"): {
        "aplicar_preco_sugerido": "decidido",
        "ajustar_preco": "decidido",
        "ignorar_recomendacao": "decidido",
    },
    ("review_caso", "aberto"): {
        "editar": "em_tratamento",
        "rejeitar": "em_tratamento",
        "gerar_rascunho": "em_tratamento",
        "aprovar": "resolvido",
        "escalar": "escalado",
        "registrar_pedido_opt_out": "aberto",
    },
    ("review_caso", "em_tratamento"): {
        "editar": "em_tratamento",
        "rejeitar": "em_tratamento",
        "gerar_rascunho": "em_tratamento",
        "aprovar": "resolvido",
        "escalar": "escalado",
        "registrar_pedido_opt_out": "em_tratamento",
    },
    ("mercado_oportunidade", "nova"): {
        "seguir": "seguida",
        "ignorar": "ignorada",
        "registrar_interesse": "interesse",
    },
    ("mercado_oportunidade", "interesse"): {"seguir": "seguida", "ignorar": "ignorada"},
    ("reativacao_mensagem", "sugerida"): {
        "aprovar": "aprovada",
        "editar": "sugerida",
        "rejeitar": "rejeitada",
        "registrar_pedido_opt_out": "rejeitada",
    },
    ("reativacao_mensagem", "aprovada"): {
        "confirmar_reativacao": "contato_confirmado",
        "registrar_pedido_opt_out": "rejeitada",
    },
}


def destino_do_design(card: Mapping[str, Any], acao: str) -> str | None:
    """Estado do Card depois de ``acao`` segundo o design, ou ``None`` se o design não a prevê."""
    if acao in FEEDBACK:
        return str(card["estado"])
    return DESTINO_DO_DESIGN.get((str(card["tipo"]), str(card["estado"])), {}).get(acao)


def terminal(card: Mapping[str, Any]) -> bool:
    """Estado terminal: o contrato só admite feedback."""
    return set(acoes_do_contrato(card)) <= set(FEEDBACK)


# --------------------------------------------------------------------------- comparação e erros


#: Palavras de mensagem de erro em inglês. A mensagem do contrato é em pt-BR e não tem nenhuma.
PALAVRAS_EM_INGLES = frozenset(
    {"the", "error", "invalid", "denied", "forbidden", "unauthorized", "missing", "internal"}
    | {"failed", "server", "request", "access", "not", "is", "was", "you", "please", "found"}
)


def equivalentes(a: Any, b: Any) -> bool:
    """Igualdade estrita de JSON: mesmo tipo e valor (``True`` não é ``1``, ``1`` não é ``1.0``)."""
    if isinstance(a, Mapping):
        return (
            isinstance(b, Mapping) and set(a) == set(b) and all(equivalentes(a[k], b[k]) for k in a)
        )
    if isinstance(a, list):
        return (
            isinstance(b, list)
            and len(a) == len(b)
            and all(equivalentes(x, y) for x, y in zip(a, b, strict=True))
        )
    return type(a) is type(b) and bool(a == b)


def conferir_erro_padronizado(
    resposta: Resposta, codigo: CodigoErro, status: int
) -> dict[str, Any]:
    """Corpo de erro do contrato: código, mensagem em português e correlação do cabeçalho."""
    assert resposta.status == status, resposta.corpo
    corpo = resposta.json()
    assert erros_de_esquema("erro.json", corpo) == []
    assert corpo["codigo"] == codigo.value
    assert set(corpo) == {"codigo", "mensagem", "correlacao", "detalhes"}
    assert corpo["correlacao"] and corpo["correlacao"] == resposta.cabecalhos["x-correlacao"]
    palavras = {p.strip(".,").lower() for p in str(corpo["mensagem"]).split()}
    assert corpo["mensagem"].strip() and not palavras & PALAVRAS_EM_INGLES, corpo["mensagem"]
    return corpo  # type: ignore[no-any-return]


# --------------------------------------------------------------------------- espião de envio
class EnvioAoClienteDetectado(RuntimeError):
    """Algo tentou abrir conexão ou enviar mensagem para fora do processo."""


def _chamado_por_socketpair() -> bool:
    """Verdadeiro se o chamador direto do connect é o próprio ``socket.socketpair``."""
    codigo = getattr(socket.socketpair, "__code__", None)
    if codigo is None:  # implementação nativa (Linux): não usa connect em Python
        return False
    # frame 0: este helper; 1: o espião; 2: o chamador do connect
    return sys._getframe(2).f_code is codigo


class EspiaoDeEnvio:
    """Registra qualquer tentativa de conexão, de e-mail ou de requisição HTTP de saída.

    O Serviço de Ações não tem porta de envio ao cliente (Req 2.5, 23.5, 48.9). O espião cobre os
    caminhos que um envio escondido usaria: soquete, ``smtplib``, ``http.client`` e ``urllib``.
    Cada tentativa fica em ``chamadas`` e levanta ``EnvioAoClienteDetectado``.
    """

    ALVOS: Final = (
        (socket, "create_connection"),
        (socket, "getaddrinfo"),
        (smtplib.SMTP, "connect"),
        (smtplib.SMTP, "sendmail"),
        (smtplib.SMTP, "send_message"),
        (http.client.HTTPConnection, "connect"),
        (http.client.HTTPConnection, "request"),
        (urllib.request, "urlopen"),
    )

    def __init__(self) -> None:
        self.chamadas: list[str] = []

    @contextmanager
    def ativo(self) -> Iterator[EspiaoDeEnvio]:
        with ExitStack() as pilha:
            for alvo, nome in self.ALVOS:
                pilha.enter_context(
                    mock.patch.object(alvo, nome, side_effect=self._registrar(nome))
                )
            for nome in ("connect", "connect_ex"):
                pilha.enter_context(
                    mock.patch.object(
                        socket.socket, nome, self._soquete(nome, getattr(socket.socket, nome))
                    )
                )
            yield self

    def _soquete(self, nome: str, original: Callable[..., Any]) -> Callable[..., Any]:
        """Espião de ``socket.connect`` que só deixa passar o par interno de ``socket.socketpair``.

        No Windows, o ``ProactorEventLoop`` cria o self-pipe com ``socket.socketpair()``, que o
        Python implementa com listen/connect em loopback. Qualquer outro connect é registrado.
        """

        def espiao(self_soquete: socket.socket, *args: Any, **kwargs: Any) -> Any:
            if _chamado_por_socketpair():
                return original(self_soquete, *args, **kwargs)
            self.chamadas.append(nome)
            raise EnvioAoClienteDetectado(nome)

        return espiao

    def _registrar(self, nome: str) -> Callable[..., Any]:
        def espiao(*_args: Any, **_kwargs: Any) -> Any:
            self.chamadas.append(nome)
            raise EnvioAoClienteDetectado(nome)

        return espiao


# --------------------------------------------------------------------------- validador
@dataclass
class ValidadorGravador:
    """Validador de texto que anota cada chamada e o veredito.

    ``validar`` é o validador de verdade. O padrão são os guardrails reais
    (``validador_guardrails``). A tarefa fe 4.5 passa o de produção
    (``composicao.acoes.montar_validador_texto``: S7 do Reviews e S6 da Reativação).
    """

    chamadas: list[tuple[str, str, bool]] = field(default_factory=list)
    validar: ValidadorTexto | None = None

    def __call__(
        self, *, tipo_card: str, texto: str, card: Mapping[str, Any]
    ) -> ResultadoValidacaoTexto:
        if self.validar is None:
            resultado = validador_guardrails(tipo_card=tipo_card, texto=texto)
        else:
            resultado = self.validar(tipo_card=tipo_card, texto=texto, card=card)
        self.chamadas.append((tipo_card, texto, resultado.valida))
        return resultado


# --------------------------------------------------------------------------- aplicação
class _LogDoExemplo:
    """Porta do log que aponta para o repositório do exemplo em andamento."""

    def __init__(self) -> None:
        self.alvo = RepositorioLogEmMemoria()

    def anexar(self, entrada: EntradaLog) -> None:
        self.alvo.anexar(entrada)

    def consultar(self, filtro: FiltroLog | None = None) -> list[EntradaLog]:
        return self.alvo.consultar(filtro)


@dataclass
class _AppCompartilhado:
    cliente: ClienteAsgi
    app: Any
    log: _LogDoExemplo


@cache
def _app_compartilhado() -> _AppCompartilhado:
    """Aplicação única. A troca de ``app.state.servico_acoes`` por exemplo dá o isolamento."""
    log = _LogDoExemplo()
    app = criar_app(
        ambiente="demo",
        auth_modo="simulado",
        log=LogEstruturado(log, relogio=lambda: datetime(2018, 8, 20, tzinfo=UTC)),
        sellers_demo=[SELLER, OUTRO_SELLER],
    )
    return _AppCompartilhado(ClienteAsgi(app), app, log)


def aplicacao_de_teste() -> Any:
    """A aplicação FastAPI compartilhada (para acrescentar a rota de teste da Property 45)."""
    return _app_compartilhado().app


# --------------------------------------------------------------------------- ambiente
@dataclass(frozen=True)
class PassoDeAcao:
    """Uma chamada a ``POST /v1/acoes``. ``ator`` ``None`` omite o campo (sem ator humano)."""

    tipo: str
    card_id: str
    id_acao: str
    versao_card: int
    payload: Mapping[str, str] = field(default_factory=dict)
    ator: Mapping[str, str] | None = field(default_factory=lambda: dict(ATOR_SELLER))
    cabecalhos: Mapping[str, str] = field(default_factory=lambda: dict(CABECALHOS_SELLER))

    def corpo(self) -> dict[str, Any]:
        corpo: dict[str, Any] = {
            "id_acao": self.id_acao,
            "tipo": self.tipo,
            "card_id": self.card_id,
            "versao_card": self.versao_card,
            "payload": dict(self.payload),
        }
        if self.ator is not None:
            corpo["ator"] = dict(self.ator)
        return corpo


@dataclass(frozen=True)
class PassoDeReversao:
    """Uma chamada a ``POST /v1/acoes/{id_acao_revertida}/reversao``.
    ``avanco`` é quanto o relógio injetado anda antes do envio (o "tempo passou" do seller).
    """

    id_acao: str
    id_acao_revertida: str
    versao_card: int
    ator: Mapping[str, str] | None = field(default_factory=lambda: dict(ATOR_SELLER))
    cabecalhos: Mapping[str, str] = field(default_factory=lambda: dict(CABECALHOS_SELLER))
    avanco: timedelta = timedelta(0)

    def corpo(self) -> dict[str, Any]:
        corpo: dict[str, Any] = {"id_acao": self.id_acao, "versao_card": self.versao_card}
        if self.ator is not None:
            corpo["ator"] = dict(self.ator)
        return corpo


class AmbienteDeAcoes:
    """Instalação isolada: Cards em memória, Serviço real, log, SSE falso e validador gravador.
    O relógio é injetado e só anda por ``avancar``: ``agora`` é o instante do Serviço e do log.
    """

    def __init__(
        self,
        cards: Sequence[Mapping[str, Any]],
        *,
        instante: datetime,
        efeitos: Mapping[str, EfeitoAcao] | None = None,
        efeitos_reversao: Mapping[str, EfeitoReversao] | None = None,
        validar_card: Callable[[Mapping[str, Any]], Sequence[Mapping[str, str]]] | None = None,
        validador_texto: ValidadorTexto | None = None,
    ) -> None:
        compartilhado = _app_compartilhado()
        self.instante = instante
        self.agora = instante
        self.repo_log = RepositorioLogEmMemoria()
        compartilhado.log.alvo = self.repo_log
        self.fonte = FonteEventosFalsa()
        self.cards = RepositorioCardsEmMemoria(cards)
        self.acoes = RepositorioAcoesEmMemoria()
        self.feedback = RepositorioFeedbackEmMemoria()
        self.validador = ValidadorGravador(validar=validador_texto)
        self.servico = ServicoAcoes(
            cards=self.cards,
            acoes=self.acoes,
            feedback=self.feedback,
            validar_card=validar_card or violacoes_do_card,
            publicador=PublicadorCardSse(self.fonte),
            log=LogEstruturado(self.repo_log, relogio=lambda: self.agora),
            instante=lambda: self.agora,
            validador_texto=self.validador,
            efeitos=dict(efeitos or {}),
            janela_reversao=lambda: JANELA_REVERSAO,
            efeitos_reversao=dict(efeitos_reversao or {}),
        )
        compartilhado.app.state.servico_acoes = self.servico
        self._cliente = compartilhado.cliente

    # ------------------------------------------------------------------ chamadas
    def agir(self, passo: PassoDeAcao) -> Resposta:
        return self._cliente.post(CAMINHO, json_corpo=passo.corpo(), cabecalhos=passo.cabecalhos)

    def avancar(self, quanto: timedelta) -> None:
        self.agora += quanto

    def reverter(self, passo: PassoDeReversao) -> Resposta:
        self.avancar(passo.avanco)
        return self._cliente.post(
            CAMINHO_REVERSAO.format(passo.id_acao_revertida),
            json_corpo=passo.corpo(),
            cabecalhos=passo.cabecalhos,
        )

    def card(self, card_id: str) -> dict[str, Any]:
        atual = self.cards.obter(card_id)
        assert atual is not None, card_id
        return atual

    def entradas(self, evento: str = EVENTO_ACAO) -> list[EntradaLog]:
        return [e for e in self.repo_log.consultar() if e.evento == evento]

    def entradas_de_reversao(self) -> list[EntradaLog]:
        return self.entradas(EVENTO_REVERSAO)

    def eventos_de_card(self) -> list[Any]:
        return list(self.fonte.historico)

    @property
    def data_do_instante(self) -> date:
        return self.instante.date()
