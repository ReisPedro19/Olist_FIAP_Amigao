"""``POST /v1/acoes``: ação do seller sobre um Card (tarefa 10.5; R-15; Req 2.5, 2.6, 2.9, 22.2,
22.13, 23.5, 38.7; ADR-004, seção 4).
A rota autentica, confere o ator humano e entrega o pedido ao ``ServicoAcoes`` (``nucleo.acoes``),
que tem todas as regras: idempotência por ``(usuario_id, id_acao)``, ``versao_card``, ciclo de
vida, revalidação do texto editado, log e evento. Aqui ficam só as regras de borda:
- **Papel.** Só o seller age. O Administrador recebe 403 ``ACESSO_NEGADO`` (ADR-004, seção 4), e a
  checagem vem antes de a rota ler o corpo, então quem não tem acesso não aprende nada sobre a
  forma do pedido.
- **Ator humano (Req 23.5).** ``ator`` é opcional no esquema de propósito: a ausência dá 403
  ``ACESSO_NEGADO`` e não o 400 de forma. ``ator`` diferente da identidade autenticada
  (``X-Demo-Usuario``) também dá 403. O servidor usa o ``usuario_id`` da identidade, nunca o do
  corpo.
- **Forma do corpo.** Erro de forma é 400 ``REQUISICAO_INVALIDA`` com campo e motivo, nunca o valor
  recebido (pode ser texto do seller). ``cancelar_preco_sugerido`` não é tipo público (ADR-005) e
  ``opt_out`` saiu do contrato, então os dois dão 400.
- **Evento.** ``PublicadorCardSse`` liga a porta do Serviço (``PublicadorCard``) à porta do SSE
  (``PublicadorEventos``, ``rotas/stream.py``) e monta o evento ``card.atualizado``.
Sem o Serviço instalado (``criar_app(servico_acoes=...)``), a rota responde 500 ``ERRO_INTERNO``,
como as demais rotas com dependência injetada.
O corpo e o ``texto_editado`` têm tamanho máximo, lido da Configuracao_Global
(``limites_requisicao``). Acima dele a resposta é 422 ``REQUISICAO_INVALIDA`` antes de qualquer
validação do texto (achado 35). O Serviço é síncrono e roda em thread (``run_in_threadpool``),
para a revalidação do texto não parar o laço de eventos. As travas por ``id_acao`` e por
``card_id`` do Serviço garantem a exclusão entre threads.
``POST /v1/acoes/{id_acao_revertida}/reversao`` ("desfazer", tarefa 13.8) segue as mesmas regras de
borda (papel, ator humano, forma e tamanho do corpo) e entrega ao ``ServicoAcoes.reverter``. O
``id_acao_revertida`` vem do caminho e precisa ser UUID.
Nenhuma rota de envio, de lote ou de preço existe: o Serviço só registra a decisão (Req 48.9).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from typing import Annotated, Any, Final
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    ValidationError,
    field_validator,
)

from olist.api.autorizacao import exigir_papel
from olist.api.erros import (
    MENSAGEM_ACESSO_NEGADO,
    CodigoErro,
    ErroApi,
    correlacao_da,
)
from olist.api.identidade import Papel, Principal
from olist.api.rotas.stream import EventoSse, PublicadorEventos
from olist.nucleo.acoes import ErroAcao, PedidoAcao, PedidoReversao, ServicoAcoes
from olist.nucleo.configuracao.recarga import limites_requisicao_padrao
from olist.nucleo.estados_card import TIPOS_DE_ACAO, PayloadAcao

PADRAO_DECIMAL_BRL: Final = r"^\d+\.\d{2}$"
EVENTO_CARD_ATUALIZADO: Final = "card.atualizado"
_MENSAGEM_REQUISICAO: Final = "A requisição é inválida."
_MENSAGEM_ATOR: Final = "A ação exige um responsável humano identificado."


class AtorEntrada(BaseModel):
    """Esquema ``Ator`` do OpenAPI."""

    model_config = ConfigDict(extra="forbid")

    usuario_id: str = Field(min_length=1)
    papel: Annotated[str, Field(pattern=r"^(seller|administrador)$")]


class ReversaoEntrada(BaseModel):
    """``reversao_requisicao.json``: o ``id_acao_revertida`` vai no caminho, não no corpo."""

    model_config = ConfigDict(extra="forbid")
    id_acao: UUID
    versao_card: Annotated[StrictInt, Field(ge=1)]
    ator: AtorEntrada | None = None


class PayloadEntrada(BaseModel):
    """``payload`` de ``AcaoRequisicao``. Não traz ``oportunidade_id`` (#196-P12)."""

    model_config = ConfigDict(extra="forbid")

    texto_editado: str | None = None
    preco: Annotated[str | None, Field(pattern=PADRAO_DECIMAL_BRL)] = None


class AcaoEntrada(BaseModel):
    """Esquema ``AcaoRequisicao`` do OpenAPI."""

    model_config = ConfigDict(extra="forbid")

    id_acao: UUID
    tipo: str
    card_id: str = Field(min_length=1)
    versao_card: Annotated[StrictInt, Field(ge=1)]
    payload: PayloadEntrada = Field(default_factory=PayloadEntrada)
    ator: AtorEntrada | None = None

    @field_validator("tipo")
    @classmethod
    def _tipo_publico(cls, valor: str) -> str:
        if valor not in TIPOS_DE_ACAO:
            raise ValueError("tipo de ação desconhecido")
        return valor


def _limites_de_tamanho(request: Request) -> tuple[int, int]:
    """``(max_texto_editado, max_corpo_bytes)`` da configuração vigente (achado 35).
    Sem Configuração viva instalada valem os padrões seguros do contrato."""
    configuracao = getattr(request.app.state, "configuracao", None)
    if configuracao is None:
        return limites_requisicao_padrao()
    return configuracao.vigente().limites_requisicao()


def _erro_tamanho(campo: str, motivo: str) -> ErroApi:
    """422 ``REQUISICAO_INVALIDA`` com campo e motivo, sem repetir o que foi recebido."""
    return ErroApi(
        CodigoErro.REQUISICAO_INVALIDA,
        _MENSAGEM_REQUISICAO,
        status=422,
        detalhes=[{"campo": campo, "motivo": motivo}],
    )


async def _ler_corpo(request: Request, limite: int) -> bytes:
    """Lê o corpo até ``limite`` bytes. Acima disso para de ler e recusa (achado 35)."""
    declarado = request.headers.get("content-length")
    if declarado is not None and declarado.isdecimal() and int(declarado) > limite:
        raise _erro_tamanho("corpo", "corpo_grande_demais")
    partes: list[bytes] = []
    total = 0
    async for pedaco in request.stream():
        total += len(pedaco)
        if total > limite:
            raise _erro_tamanho("corpo", "corpo_grande_demais")
        partes.append(pedaco)
    return b"".join(partes)


def _campo(localizacao: Sequence[Any]) -> str:
    return ".".join(str(p) for p in localizacao) or "corpo"


def _erro_de_forma(excecao: ValidationError) -> ErroApi:
    """400 com campo e tipo do erro. O valor recebido nunca entra na resposta."""
    detalhes = [
        {"campo": _campo(e.get("loc", ())), "motivo": str(e.get("type", "invalido"))}
        for e in excecao.errors(include_input=False, include_url=False)
    ]
    return ErroApi(CodigoErro.REQUISICAO_INVALIDA, _MENSAGEM_REQUISICAO, detalhes=detalhes)


def _exigir_ator_humano(ator: AtorEntrada | None, principal: Principal) -> None:
    """Req 23.5: sem ator, ou com ator que não é a identidade autenticada, é 403."""
    if (
        ator is None
        or ator.usuario_id != principal.usuario_id
        or ator.papel != principal.papel.value
    ):
        raise ErroApi(
            CodigoErro.ACESSO_NEGADO,
            _MENSAGEM_ATOR,
            detalhes=[{"campo": "ator", "motivo": "ator_ausente_ou_divergente"}],
        )


def _erro_api(erro: ErroAcao) -> ErroApi:
    return ErroApi(CodigoErro(erro.codigo.value), erro.mensagem, detalhes=erro.detalhes)


class PublicadorCardSse:
    """Publica ``card.atualizado`` na porta do SSE. O ``id`` do evento é único por Card e versão,
    em formato aceito pelo ``Last-Event-ID``, e não repete o ``card_id`` (que é livre)."""

    def __init__(self, publicador: PublicadorEventos) -> None:
        self._publicador = publicador

    def card_atualizado(self, card: Mapping[str, Any]) -> None:
        resumo = hashlib.sha256(str(card["card_id"]).encode("utf-8")).hexdigest()[:16]
        self._publicador.publicar(
            EventoSse(
                id=f"card-{resumo}-v{card['versao_card']}",
                tipo=EVENTO_CARD_ATUALIZADO,
                dados={"card": dict(card)},
                seller_id=str(card["seller_id"]),
            )
        )


def _servico(request: Request) -> ServicoAcoes:
    servico: ServicoAcoes | None = getattr(request.app.state, "servico_acoes", None)
    if servico is None:
        raise ErroApi(
            CodigoErro.ERRO_INTERNO,
            "Ações indisponíveis nesta instalação. Informe o código de correlação ao suporte.",
        )
    return servico


async def _corpo_json(request: Request, limite: int) -> Any:
    corpo = await _ler_corpo(request, limite)
    try:
        return json.loads(corpo)
    except ValueError:
        raise ErroApi(
            CodigoErro.REQUISICAO_INVALIDA,
            _MENSAGEM_REQUISICAO,
            detalhes=[{"campo": "corpo", "motivo": "json_invalido"}],
        ) from None


router = APIRouter(prefix="/v1", tags=["Ações"])


@router.post(
    "/acoes",
    operation_id="registrar_acao",
    response_model=None,
    summary="Registra a ação do seller",
)
async def registrar_acao(
    request: Request,
    principal: Annotated[Principal, Depends(exigir_papel(Papel.SELLER))],
) -> JSONResponse:
    servico = _servico(request)
    max_texto, max_corpo = _limites_de_tamanho(request)
    bruto = await _corpo_json(request, max_corpo)
    try:
        entrada = AcaoEntrada.model_validate(bruto)
    except ValidationError as excecao:
        raise _erro_de_forma(excecao) from None
    _exigir_ator_humano(entrada.ator, principal)
    texto = entrada.payload.texto_editado
    if texto is not None and len(texto) > max_texto:
        raise _erro_tamanho("payload.texto_editado", "texto_grande_demais")
    if principal.seller_id is None:  # o seller autenticado sempre tem seller_id
        raise ErroApi(CodigoErro.ACESSO_NEGADO, MENSAGEM_ACESSO_NEGADO)
    pedido = PedidoAcao(
        id_acao=str(entrada.id_acao),
        tipo=entrada.tipo,
        card_id=entrada.card_id,
        versao_card=entrada.versao_card,
        payload=PayloadAcao(
            texto_editado=entrada.payload.texto_editado, preco=entrada.payload.preco
        ),
        usuario_id=principal.usuario_id,
        seller_id=principal.seller_id,
        correlacao=correlacao_da(request),
    )
    try:
        resposta = await run_in_threadpool(servico.registrar, pedido)
    except ErroAcao as erro:
        raise _erro_api(erro) from None
    return JSONResponse(resposta)


@router.post(
    "/acoes/{id_acao_revertida}/reversao",
    operation_id="reverter_acao",
    response_model=None,
    summary="Desfaz uma ação reversível do seller",
)
async def reverter_acao(
    id_acao_revertida: str,
    request: Request,
    principal: Annotated[Principal, Depends(exigir_papel(Papel.SELLER))],
) -> JSONResponse:
    """Reversão ("desfazer", gate 6.6, A-02; Req 46.15). As regras são do ``ServicoAcoes``."""
    servico = _servico(request)
    _, max_corpo = _limites_de_tamanho(request)
    bruto = await _corpo_json(request, max_corpo)
    try:
        entrada = ReversaoEntrada.model_validate(bruto)
        revertida = UUID(id_acao_revertida)
    except ValidationError as excecao:
        raise _erro_de_forma(excecao) from None
    except ValueError:
        raise ErroApi(
            CodigoErro.REQUISICAO_INVALIDA,
            _MENSAGEM_REQUISICAO,
            detalhes=[{"campo": "id_acao_revertida", "motivo": "uuid_parsing"}],
        ) from None
    _exigir_ator_humano(entrada.ator, principal)
    if principal.seller_id is None:  # o seller autenticado sempre tem seller_id
        raise ErroApi(CodigoErro.ACESSO_NEGADO, MENSAGEM_ACESSO_NEGADO)
    pedido = PedidoReversao(
        id_acao=str(entrada.id_acao),
        id_acao_revertida=str(revertida),
        versao_card=entrada.versao_card,
        usuario_id=principal.usuario_id,
        seller_id=principal.seller_id,
        correlacao=correlacao_da(request),
    )
    try:
        resposta = await run_in_threadpool(servico.reverter, pedido)
    except ErroAcao as erro:
        raise _erro_api(erro) from None
    return JSONResponse(resposta)
