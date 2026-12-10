"""``GET /v1/stream/eventos``: eventos do Painel em SSE (tarefa 10.4; Req 46.3, 1.7).

- **Formato.** Cada evento sai com ``id:``, ``event:`` e ``data:`` (JSON em uma linha), e uma linha
  em branco no fim. O stream abre com ``retry: 3000`` e repete ``: keepalive`` quando passa o
  intervalo sem escrever nada (``contratos/openapi.yaml``, A22). Os dois valores são provisórios
  e o intervalo é injetado em ``criar_app``.
- **Fonte por porta.** A rota não produz eventos. Ela lê de uma ``FonteEventos`` injetada em
  ``criar_app``, e quem publica (o Serviço de Ações, tarefa 10.5) usa o ``PublicadorEventos`` da
  mesma fonte. Quem espera o próximo evento é a fonte (``Assinatura.proximo``), então a rota não
  dorme: o relógio monotônico só mede há quanto tempo nada foi escrito, e eventos de outro
  seller (que a rota descarta) não adiam o ``: keepalive``.
- **Quem vê o quê.** O filtro é da rota e não da fonte, por falha fechada. O seller recebe só
  ``caso.novo``, ``card.atualizado`` e ``fallback.ocorrido`` do próprio ``seller_id``. Os eventos
  ``config.versao_mudou`` e ``analise_humana.nova`` só chegam ao Administrador, que sem
  ``seller_id`` recebe só esses globais e, com ele, também os eventos daquele seller.
- **Payload.** Os eventos de Card levam ``{"card": <Card>}``, como em ``EventoCardAtualizado`` do
  contrato. O Card só sai se passar pelo Esquema_Card 1.1 e pela checagem de PII do Montador, e
  se o ``seller_id`` dele for o do evento. Todo payload passa por ``omitir_segredos``. O que não
  passa é descartado e registrado no Log_Estruturado só com o tipo e o motivo.
- **Reconexão.** O ``Last-Event-ID`` válido vai à fonte em ``assinar(ultimo_id=...)``. A rota não
  guarda eventos. Se a fonte repete os eventos perdidos ou não, é decisão dela (ver pendência
  sobre A22 na entrega da tarefa).
- **Desconexão.** ``RespostaSse`` observa ``http.disconnect`` por conta própria (o
  ``StreamingResponse`` só o faz em servidores ASGI anteriores à spec 2.4), cancela a espera e
  fecha o gerador, que fecha a assinatura. ``Assinatura.fechar`` é síncrono de propósito: roda
  dentro de um escopo já cancelado.
- **Falha no meio do stream.** Vira o evento ``erro`` (``ERRO_INTERNO``, sem a mensagem da exceção)
  e o fim do stream.
"""

from __future__ import annotations

import json
import re
from collections.abc import AsyncGenerator, Callable, Mapping
from dataclasses import dataclass
from typing import Annotated, Any, Final, Protocol

import anyio
from fastapi import APIRouter, Depends, Header, Query, Request
from starlette.responses import StreamingResponse
from starlette.types import Receive, Scope

from olist.api.autorizacao import exigir_acesso_seller
from olist.api.erros import (
    MENSAGEM_ERRO_INTERNO,
    CanalSaida,
    CodigoErro,
    ErroApi,
    corpo_erro,
    correlacao_da,
)
from olist.api.identidade import Papel, Principal, obter_principal
from olist.api.montador_card import violacoes_do_card
from olist.observabilidade.log_estruturado import LogEstruturado, omitir_segredos

INTERVALO_KEEPALIVE_PADRAO_S: Final = 15.0  # provisório (A22), a calibrar
RETRY_MS: Final = 3000  # provisório (A22)
EVENTO_DESCARTADO: Final = "sse_evento_descartado"
EVENTO_FALHA: Final = "sse_falha"

TIPOS_DO_SELLER: Final = frozenset({"caso.novo", "card.atualizado", "fallback.ocorrido"})
TIPOS_GLOBAIS: Final = frozenset({"config.versao_mudou", "analise_humana.nova"})
TIPOS_COM_CARD: Final = frozenset({"caso.novo", "card.atualizado"})
# Identificadores que o Card leva por desenho e que têm 32 hexadecimais no dataset real. Não são
# dado de cliente: ``seller_id`` é o do próprio seller que recebe o Card. O ``cliente_pseudo``
# (``cp1_`` + 32 hex) já é preservado pela própria omissão.
CHAVES_ISENTAS_DO_CARD: Final = frozenset({"order_id", "card_id", "seller_id"})

_PADRAO_ID: Final = r"^[A-Za-z0-9_.:-]{1,128}$"
_ID: Final = re.compile(_PADRAO_ID)


@dataclass(frozen=True)
class EventoSse:
    """Evento de domínio. ``seller_id`` roteia o evento e não vai ao Painel.

    ``seller_id`` é ``None`` nos eventos globais (``TIPOS_GLOBAIS``). ``id`` é o identificador
    que o Painel devolve em ``Last-Event-ID`` e só aceita o padrão ``[A-Za-z0-9_.:-]{1,128}``.
    """

    id: str
    tipo: str
    dados: Mapping[str, Any]
    seller_id: str | None = None


class Assinatura(Protocol):
    """Uma conexão aberta na fonte."""

    async def proximo(self, espera_max_s: float) -> EventoSse | None:
        """Próximo evento, ou ``None`` se ``espera_max_s`` passou sem evento."""
        ...

    def fechar(self) -> None:
        """Libera a assinatura. Síncrono, idempotente e sem ``await``."""
        ...


class FonteEventos(Protocol):
    """Lado de leitura da porta."""

    def assinar(self, *, ultimo_id: str | None) -> Assinatura:
        """Abre uma assinatura. ``ultimo_id`` é o ``Last-Event-ID`` recebido, se houve."""
        ...


class PublicadorEventos(Protocol):
    """Lado de escrita da porta, para o Serviço de Ações (tarefa 10.5)."""

    def publicar(self, evento: EventoSse) -> None: ...


@dataclass(frozen=True)
class Visibilidade:
    """O que a conexão pode receber, derivado da identidade e de ``seller_id``."""

    administrador: bool
    seller_id: str | None

    def aceita(self, evento: EventoSse) -> bool:
        if evento.tipo in TIPOS_GLOBAIS:
            return self.administrador and evento.seller_id is None
        if evento.tipo in TIPOS_DO_SELLER:
            return evento.seller_id is not None and evento.seller_id == self.seller_id
        return False


def _quadro_evento(evento: EventoSse, descartar: Callable[[str, str], None]) -> bytes | None:
    """Quadro SSE do evento, ou ``None`` (e registro) se ele não pode sair."""
    if not _ID.fullmatch(evento.id):
        descartar(evento.tipo, "id_invalido")
        return None
    dados: Any = evento.dados
    if evento.tipo in TIPOS_COM_CARD:
        card = dados.get("card") if isinstance(dados, Mapping) and len(dados) == 1 else None
        if card is None or violacoes_do_card(card):
            descartar(evento.tipo, "card_invalido")
            return None
        if card.get("seller_id") != evento.seller_id:
            descartar(evento.tipo, "seller_divergente")
            return None
    # O Card já passou pelo esquema e pela checagem de PII (e-mail, telefone, CPF), que não cobre
    # chave de API nem identificador de 32 hexadecimais (achado 36). Por isso a omissão por padrão
    # de texto continua ligada no Card inteiro, e só os campos de identificador do dataset são
    # isentos por nome de chave: ``order_id`` tem 32 hexadecimais e deve sair inteiro (decisão do
    # usuário), e ``card_id`` é identificador do Card. ``cliente_pseudo`` (``cp1_``) já é preservado
    # pela própria omissão. Os demais eventos não têm isenção.
    eh_card = evento.tipo in TIPOS_COM_CARD
    try:
        texto = json.dumps(
            omitir_segredos(
                dados, chaves_isentas=CHAVES_ISENTAS_DO_CARD if eh_card else frozenset()
            ),
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError):
        descartar(evento.tipo, "nao_serializavel")
        return None
    return f"id: {evento.id}\nevent: {evento.tipo}\ndata: {texto}\n\n".encode()


async def _fluxo(
    *,
    fonte: FonteEventos,
    visibilidade: Visibilidade,
    ultimo_id: str | None,
    intervalo_s: float,
    relogio: Callable[[], float],
    log: LogEstruturado,
    correlacao: str,
) -> AsyncGenerator[bytes, None]:
    """Bytes do stream. A assinatura nasce e morre aqui, então não há assinatura sem ``finally``."""

    def descartar(tipo: str, motivo: str) -> None:
        log.registrar(
            correlacao=correlacao,
            evento=EVENTO_DESCARTADO,
            detalhes={"tipo": tipo, "motivo": motivo},
        )

    assinatura: Assinatura | None = None
    try:
        yield f"retry: {RETRY_MS}\n\n".encode()
        assinatura = fonte.assinar(ultimo_id=ultimo_id)
        ultima_escrita = relogio()
        while True:
            restante = intervalo_s - (relogio() - ultima_escrita)
            evento = await assinatura.proximo(restante) if restante > 0 else None
            if evento is None:
                yield b": keepalive\n\n"
                ultima_escrita = relogio()
                continue
            if not visibilidade.aceita(evento):
                continue
            quadro = _quadro_evento(evento, descartar)
            if quadro is not None:
                yield quadro
                ultima_escrita = relogio()
    except Exception as excecao:
        log.registrar(
            correlacao=correlacao,
            evento=EVENTO_FALHA,
            detalhes={"excecao": type(excecao).__name__},
        )
        corpo = corpo_erro(CodigoErro.ERRO_INTERNO, MENSAGEM_ERRO_INTERNO, correlacao)
        texto = json.dumps(corpo, ensure_ascii=False, separators=(",", ":"))
        yield f"event: erro\ndata: {texto}\n\n".encode()
    finally:
        if assinatura is not None:
            assinatura.fechar()


class RespostaSse(StreamingResponse):
    """Resposta em stream que encerra o gerador quando o cliente desconecta."""

    def __init__(self, fluxo: AsyncGenerator[bytes, None]) -> None:
        super().__init__(
            fluxo,
            media_type="text/event-stream; charset=utf-8",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
        self._fluxo = fluxo

    async def __call__(self, scope: Scope, receive: Receive, canal: CanalSaida) -> None:
        async with anyio.create_task_group() as grupo:

            async def vigiar_desconexao() -> None:
                while (await receive())["type"] != "http.disconnect":
                    pass
                grupo.cancel_scope.cancel()

            grupo.start_soon(vigiar_desconexao)
            try:
                await self.stream_response(canal)
            except OSError:  # o servidor avisa a queda de quem escreve
                pass
            finally:
                with anyio.CancelScope(shield=True):
                    await self._fluxo.aclose()
                grupo.cancel_scope.cancel()


router = APIRouter(prefix="/v1", tags=["Chat e eventos"])


@router.get(
    "/stream/eventos",
    operation_id="assinar_eventos",
    response_model=None,
    summary="Eventos do Painel em SSE",
)
async def assinar_eventos(
    request: Request,
    principal: Annotated[Principal, Depends(obter_principal)],
    seller_id: Annotated[str | None, Query(min_length=1, max_length=128)] = None,
    ultimo_id: Annotated[str | None, Header(alias="Last-Event-ID", pattern=_PADRAO_ID)] = None,
) -> RespostaSse:
    fonte: FonteEventos | None = getattr(request.app.state, "fonte_eventos", None)
    if fonte is None:
        raise ErroApi(
            CodigoErro.ERRO_INTERNO,
            "Eventos indisponíveis nesta instalação. Informe o código de correlação ao suporte.",
        )
    if principal.papel is Papel.SELLER:
        alvo = seller_id or principal.seller_id
        assert alvo is not None  # o seller autenticado sempre tem seller_id
        exigir_acesso_seller(principal, alvo)  # outro seller dá 403, sem dizer se existe
    else:
        alvo = seller_id
    fluxo = _fluxo(
        fonte=fonte,
        visibilidade=Visibilidade(principal.papel is Papel.ADMINISTRADOR, alvo),
        ultimo_id=ultimo_id,
        intervalo_s=request.app.state.intervalo_keepalive_s,
        relogio=request.app.state.relogio_monotonico,
        log=request.app.state.log,
        correlacao=correlacao_da(request),
    )
    return RespostaSse(fluxo)
