"""``POST /v1/agentes/{agente}/chat``: Chat_Agente em SSE (tarefa 14.3; Req 39.2, 39.3, 39.6, 39.8,
39.9, 46.2, 47.12; R-14).

A rota autentica, confere o papel e o escopo do seller, valida a forma da requisição e entrega a
mensagem ao ``ChatAgente`` do agente da URL (Req 39.2: só ao agente correspondente). Ela não chama
modelo nem ferramenta: o motor (``agentes.comum.chat``, ligado pela raiz de composição) mascara a
PII, roteia a intenção, lê o Card e valida cada frase (R-14). A rota só transforma a resposta em
eventos.

- **Antes do stream**, erro usa a resposta JSON padrão: 400 (forma, mensagem vazia ou acima do
  limite), 401, 403 (outro seller, ou Administrador), 404 (agente sem chat nesta instalação), 409
  (agente desabilitado), 429 e 500.
- **O stream** abre com ``retry: 3000`` e repete ``: keepalive`` enquanto a resposta é calculada
  (o cálculo roda em thread). Depois vêm os ``fallback.ocorrido`` (se a Cadeia_Fallback agiu), um
  ``chat.delta`` por frase já aprovada e o ``chat.fim`` com ``texto_final``, ``substituido``,
  ``cards``, ``perfil`` e ``fallback``. Um Card só sai se passar pelo Esquema_Card 1.1 e pela
  checagem de PII e se for do seller da requisição. Todo payload passa por ``omitir_segredos``.
- **Falha depois de iniciado o stream** vira o evento ``erro`` (``ERRO_INTERNO``, sem a mensagem da
  exceção) e o fim do stream. A mensagem do seller não aparece em log, em erro nem na resposta.
- **Desconexão.** ``RespostaSse`` (a mesma de ``GET /v1/stream/eventos``) encerra o gerador, que
  cancela o cálculo ainda em andamento.

Sem o mapa de serviços (``criar_app(servico_chat=...)``), a rota responde 500 ``ERRO_INTERNO``.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator, Callable, Mapping, Sequence
from functools import partial
from typing import Annotated, Any, Final, Protocol

import anyio.to_thread
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from olist.api.autorizacao import exigir_acesso_seller, exigir_papel
from olist.api.erros import (
    MENSAGEM_ERRO_INTERNO,
    CodigoErro,
    ErroApi,
    corpo_erro,
    correlacao_da,
)
from olist.api.identidade import Papel, Principal
from olist.api.montador_card import violacoes_do_card
from olist.api.rotas.acoes import _erro_de_forma, _ler_corpo, _limites_de_tamanho
from olist.api.rotas.stream import CHAVES_ISENTAS_DO_CARD, RETRY_MS, RespostaSse
from olist.observabilidade.log_estruturado import LogEstruturado, omitir_segredos

EVENTO_FALHA: Final = "chat_falha"
EVENTO_CARD_DESCARTADO: Final = "chat_card_descartado"
MENSAGEM_INDISPONIVEL: Final = (
    "Chat indisponível nesta instalação. Informe o código de correlação ao suporte."
)
MENSAGEM_SEM_CHAT: Final = "Este agente ainda não tem chat nesta instalação."
MENSAGEM_AGENTE_DESABILITADO: Final = "O agente está desabilitado nesta instalação."
MENSAGEM_REQUISICAO: Final = "A requisição é inválida."
_MAX_TEXTO: Final = 128


class FallbackDaResposta(Protocol):
    @property
    def origem(self) -> str: ...
    @property
    def destino(self) -> str | None: ...
    @property
    def motivo(self) -> str: ...


class RespostaDoChat(Protocol):
    """O que a rota lê de ``agentes.comum.chat.RespostaChat``."""

    @property
    def frases(self) -> Sequence[str]: ...
    @property
    def texto_final(self) -> str: ...
    @property
    def substituido(self) -> bool: ...
    @property
    def cards(self) -> Sequence[Mapping[str, Any]]: ...
    @property
    def perfil(self) -> str | None: ...
    @property
    def fallback(self) -> bool: ...
    @property
    def fallbacks(self) -> Sequence[FallbackDaResposta]: ...


class ChatDoAgente(Protocol):
    """O que a rota usa do ``ChatAgente`` de um agente."""

    max_mensagem: int

    def responder(self, *, seller_id: str, mensagem: str, correlacao: str) -> RespostaDoChat: ...


class ChatEntrada(BaseModel):
    """Esquema ``ChatRequisicao`` do OpenAPI. A forma é conferida aqui, o assunto no motor."""

    model_config = ConfigDict(extra="forbid")

    seller_id: Annotated[str, Field(min_length=1, max_length=_MAX_TEXTO)]
    mensagem: Annotated[str, Field(min_length=1)]


def _quadro(evento: str, dados: Any) -> bytes:
    texto = json.dumps(dados, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return f"event: {evento}\ndata: {texto}\n\n".encode()


def _erro_corpo(motivo: str, campo: str = "corpo") -> ErroApi:
    return ErroApi(
        CodigoErro.REQUISICAO_INVALIDA,
        MENSAGEM_REQUISICAO,
        detalhes=[{"campo": campo, "motivo": motivo}],
    )


async def _ler_json(request: Request) -> Any:
    """Corpo da requisição como JSON. Corpo grande ou JSON inválido é 400, nunca com o conteúdo."""
    _, max_corpo = _limites_de_tamanho(request)
    try:
        corpo = await _ler_corpo(request, max_corpo)
    except ErroApi:
        raise _erro_corpo("corpo_grande_demais") from None
    try:
        return json.loads(corpo)
    except ValueError:
        raise _erro_corpo("json_invalido") from None


def _cards_validos(
    cards: Sequence[Mapping[str, Any]], seller_id: str, descartar: Callable[[str], None]
) -> list[Mapping[str, Any]]:
    aceitos: list[Mapping[str, Any]] = []
    for card in cards:
        if violacoes_do_card(card):
            descartar("card_invalido")
        elif card.get("seller_id") != seller_id:
            descartar("seller_divergente")
        else:
            aceitos.append(card)
    return aceitos


def _eventos_da_resposta(
    resposta: RespostaDoChat,
    *,
    agente: str,
    seller_id: str,
    correlacao: str,
    log: LogEstruturado,
) -> list[bytes]:
    """Quadros SSE da resposta, na ordem: fallbacks, deltas e fim."""

    def descartar(motivo: str) -> None:
        log.registrar(
            correlacao=correlacao, evento=EVENTO_CARD_DESCARTADO, detalhes={"motivo": motivo}
        )

    quadros: list[bytes] = [
        _quadro(
            "fallback.ocorrido",
            omitir_segredos(
                {
                    "correlacao": correlacao,
                    "agente": agente,
                    "perfil_origem": passo.origem,
                    "perfil_destino": passo.destino,
                    "motivo": passo.motivo,
                }
            ),
        )
        for passo in resposta.fallbacks
    ]
    quadros.extend(
        _quadro("chat.delta", omitir_segredos({"correlacao": correlacao, "texto": frase}))
        for frase in resposta.frases
    )
    fim = {
        "correlacao": correlacao,
        "texto_final": resposta.texto_final,
        "substituido": resposta.substituido,
        "cards": _cards_validos(resposta.cards, seller_id, descartar),
        "perfil": resposta.perfil,
        "fallback": resposta.fallback,
    }
    quadros.append(_quadro("chat.fim", omitir_segredos(fim, chaves_isentas=CHAVES_ISENTAS_DO_CARD)))
    return quadros


async def _fluxo(
    *,
    chat: ChatDoAgente,
    agente: str,
    seller_id: str,
    mensagem: str,
    correlacao: str,
    intervalo_s: float,
    log: LogEstruturado,
) -> AsyncGenerator[bytes, None]:
    """Bytes do stream. O cálculo roda em thread e é cancelado se o cliente desconectar."""
    calculo: asyncio.Future[RespostaDoChat] | None = None
    try:
        yield f"retry: {RETRY_MS}\n\n".encode()
        calculo = asyncio.ensure_future(
            anyio.to_thread.run_sync(
                partial(
                    chat.responder, seller_id=seller_id, mensagem=mensagem, correlacao=correlacao
                ),
                abandon_on_cancel=True,
            )
        )
        while not calculo.done():
            await asyncio.wait({calculo}, timeout=intervalo_s)
            if not calculo.done():
                yield b": keepalive\n\n"
        for quadro in _eventos_da_resposta(
            calculo.result(), agente=agente, seller_id=seller_id, correlacao=correlacao, log=log
        ):
            yield quadro
    except Exception as excecao:
        log.registrar(
            correlacao=correlacao,
            evento=EVENTO_FALHA,
            agente=agente,
            detalhes={"excecao": type(excecao).__name__},
        )
        yield _quadro(
            "erro", corpo_erro(CodigoErro.ERRO_INTERNO, MENSAGEM_ERRO_INTERNO, correlacao)
        )
    finally:
        if calculo is not None and not calculo.done():
            calculo.cancel()
            await asyncio.gather(calculo, return_exceptions=True)


router = APIRouter(prefix="/v1", tags=["Chat e eventos"])


@router.post(
    "/agentes/{agente}/chat",
    operation_id="conversar_com_agente",
    response_model=None,
    summary="Chat_Agente com resposta em SSE",
)
async def conversar_com_agente(
    agente: str,
    request: Request,
    principal: Annotated[Principal, Depends(exigir_papel(Papel.SELLER))],
) -> RespostaSse:
    servicos: Mapping[str, ChatDoAgente] | None = getattr(request.app.state, "servico_chat", None)
    if servicos is None:
        raise ErroApi(CodigoErro.ERRO_INTERNO, MENSAGEM_INDISPONIVEL)
    bruto = await _ler_json(request)
    try:
        entrada = ChatEntrada.model_validate(bruto)
    except ValidationError as excecao:
        raise _erro_de_forma(excecao) from None
    exigir_acesso_seller(principal, entrada.seller_id)
    chat = servicos.get(agente)
    if chat is None:
        raise ErroApi(CodigoErro.RECURSO_NAO_ENCONTRADO, MENSAGEM_SEM_CHAT)
    configuracao = getattr(request.app.state, "configuracao", None)
    if configuracao is not None and not configuracao.vigente().esta_habilitado(agente):
        raise ErroApi(CodigoErro.AGENTE_DESABILITADO, MENSAGEM_AGENTE_DESABILITADO)
    if not entrada.mensagem.strip():
        raise _erro_corpo("mensagem_vazia", "mensagem")
    if len(entrada.mensagem) > chat.max_mensagem:
        raise _erro_corpo("mensagem_longa_demais", "mensagem")
    return RespostaSse(
        _fluxo(
            chat=chat,
            agente=agente,
            seller_id=entrada.seller_id,
            mensagem=entrada.mensagem,
            correlacao=correlacao_da(request),
            intervalo_s=request.app.state.intervalo_keepalive_s,
            log=request.app.state.log,
        )
    )
