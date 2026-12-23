"""``POST /v1/reviews/casos/{id}/rascunhos``: nova versão do rascunho do caso (tarefa 16.4; R-19,
R-15; Req 2.7, 41.5).

A rota autentica o seller e entrega o pedido ao ``ServicoRascunhos`` (``nucleo.rascunhos``), que
usa o ``ServicoAcoes`` com ``tipo = gerar_rascunho``. As regras de ciclo de vida, versão,
idempotência e log são do Serviço de Ações, e o S6 e o S7 são o efeito dele. Aqui ficam só as
regras de borda:

- **Papel.** Só o seller age (``x-papeis: [seller]``). O Administrador recebe 403
  ``ACESSO_NEGADO``.
- **Ator humano (Req 23.5).** A rota não tem corpo. O ator é a identidade autenticada
  (``X-Demo-Usuario``), nunca um valor enviado pelo cliente.
- **Caso.** Caso inexistente e caso de outro seller dão 404 ``RECURSO_NAO_ENCONTRADO``.
- **Resposta.** 201 com o Card do caso. Se o S7 reprovar, o Card traz o rascunho com
  ``status = descartado`` e os checks, sem os textos (R-19).

Sem o Serviço instalado (``criar_app(servico_rascunhos=...)``), a rota responde 500
``ERRO_INTERNO``. Nenhuma rota de envio existe: o rascunho vai só ao Painel (Req 14.6).
"""

from __future__ import annotations

from typing import Annotated, Final, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from olist.api.autorizacao import exigir_acesso_seller, exigir_papel
from olist.api.erros import MENSAGEM_ACESSO_NEGADO, CodigoErro, ErroApi, correlacao_da
from olist.api.identidade import Papel, Principal, obter_principal
from olist.api.montador_card import MENSAGEM_CARD_INVALIDO
from olist.nucleo.acoes import ErroAcao
from olist.nucleo.casos import (
    LIMITE_MAXIMO,
    LIMITE_PADRAO,
    CardDoCasoInvalido,
    CursorInvalido,
    FiltrosCasos,
    ServicoCasos,
)
from olist.nucleo.casos import CasoNaoEncontrado as CasoDaCaixaNaoEncontrado
from olist.nucleo.rascunhos import CasoNaoEncontrado, ServicoRascunhos

_MENSAGEM_CASO: Final = "Caso não encontrado."

router = APIRouter(prefix="/v1", tags=["Reviews + Alertas"])


def _servico(request: Request) -> ServicoRascunhos:
    servico: ServicoRascunhos | None = getattr(request.app.state, "servico_rascunhos", None)
    if servico is None:
        raise ErroApi(
            CodigoErro.ERRO_INTERNO,
            "Rascunhos indisponíveis nesta instalação. Informe o código de correlação ao suporte.",
        )
    return servico


@router.post(
    "/reviews/casos/{id}/rascunhos",
    operation_id="gerar_rascunho_caso",
    response_model=None,
    status_code=201,
    summary="Gera nova versão do rascunho",
)
async def gerar_rascunho_caso(
    id: str,
    request: Request,
    principal: Annotated[Principal, Depends(exigir_papel(Papel.SELLER))],
) -> JSONResponse:
    servico = _servico(request)
    if principal.seller_id is None:  # o seller autenticado sempre tem seller_id
        raise ErroApi(CodigoErro.ACESSO_NEGADO, MENSAGEM_ACESSO_NEGADO)
    try:
        card = await run_in_threadpool(
            servico.gerar,
            caso_id=id,
            usuario_id=principal.usuario_id,
            seller_id=principal.seller_id,
            correlacao=correlacao_da(request),
        )
    except CasoNaoEncontrado:
        raise ErroApi(CodigoErro.RECURSO_NAO_ENCONTRADO, _MENSAGEM_CASO) from None
    except ErroAcao as erro:
        raise ErroApi(
            CodigoErro(erro.codigo.value), erro.mensagem, detalhes=erro.detalhes
        ) from None
    return JSONResponse(card, status_code=201)


_MENSAGEM_CURSOR: Final = "O cursor não é válido."


def _servico_casos(request: Request) -> ServicoCasos:
    servico: ServicoCasos | None = getattr(request.app.state, "servico_casos", None)
    if servico is None:
        raise ErroApi(
            CodigoErro.ERRO_INTERNO,
            "Caixa de entrada indisponível nesta instalação. "
            "Informe o código de correlação ao suporte.",
        )
    return servico


def _seller_da_consulta(principal: Principal, seller_id: str | None) -> str:
    """Seller da lista. Seller usa o da identidade. Administrador precisa informar um (A13)."""
    if principal.papel is Papel.ADMINISTRADOR:
        if seller_id is None:
            raise ErroApi(
                CodigoErro.REQUISICAO_INVALIDA,
                "Informe o seller_id da consulta.",
                detalhes=[{"campo": "seller_id", "motivo": "obrigatorio_para_administrador"}],
            )
        return seller_id
    alvo = seller_id if seller_id is not None else principal.seller_id
    if alvo is None:  # o seller autenticado sempre tem seller_id
        raise ErroApi(CodigoErro.ACESSO_NEGADO, MENSAGEM_ACESSO_NEGADO)
    exigir_acesso_seller(principal, alvo)
    return alvo


@router.get(
    "/reviews/casos",
    operation_id="listar_casos_reviews",
    response_model=None,
    summary="Caixa de entrada de casos",
)
async def listar_casos_reviews(
    request: Request,
    principal: Annotated[Principal, Depends(obter_principal)],
    tipo: Literal["atraso", "iminente", "avaliacao", "mensagem"] | None = None,
    severidade: Literal["baixa", "media", "alta"] | None = None,
    status: Literal["aberto", "em_tratamento", "escalado", "resolvido"] | None = None,
    seller_id: Annotated[str | None, Query(min_length=1, max_length=128)] = None,
    limite: Annotated[int, Query(ge=1, le=LIMITE_MAXIMO)] = LIMITE_PADRAO,
    cursor: Annotated[str | None, Query(min_length=1, max_length=512)] = None,
) -> JSONResponse:
    """Casos do seller em ordem fixa (Req 41.14). Só dados mascarados (Req 41.9)."""
    servico = _servico_casos(request)
    alvo = _seller_da_consulta(principal, seller_id)
    try:
        pagina = await run_in_threadpool(
            servico.listar,
            seller_id=alvo,
            filtros=FiltrosCasos(tipo=tipo, severidade=severidade, status=status),
            limite=limite,
            cursor=cursor,
        )
    except CursorInvalido:
        raise ErroApi(
            CodigoErro.REQUISICAO_INVALIDA,
            _MENSAGEM_CURSOR,
            detalhes=[{"campo": "cursor", "motivo": "nao_reconhecido"}],
        ) from None
    return JSONResponse(pagina.como_dict())


@router.get(
    "/reviews/casos/{id}",
    operation_id="obter_caso_review",
    response_model=None,
    summary="Detalhe do caso",
)
async def obter_caso_review(
    id: str,
    request: Request,
    principal: Annotated[Principal, Depends(obter_principal)],
) -> JSONResponse:
    """Card do caso. Caso de outro seller dá 404, igual a caso inexistente (ADR-004)."""
    servico = _servico_casos(request)
    dono = None if principal.papel is Papel.ADMINISTRADOR else principal.seller_id
    if principal.papel is not Papel.ADMINISTRADOR and dono is None:
        raise ErroApi(CodigoErro.ACESSO_NEGADO, MENSAGEM_ACESSO_NEGADO)
    try:
        card = await run_in_threadpool(servico.obter, caso_id=id, seller_id=dono)
    except CasoDaCaixaNaoEncontrado:
        raise ErroApi(CodigoErro.RECURSO_NAO_ENCONTRADO, _MENSAGEM_CASO) from None
    except CardDoCasoInvalido:
        raise ErroApi(CodigoErro.CARD_INVALIDO, MENSAGEM_CARD_INVALIDO) from None
    return JSONResponse(card)
