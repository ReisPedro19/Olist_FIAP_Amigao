"""``GET /v1/cards`` e ``GET /v1/cards/{card_id}`` (FUM-1; Req 46.1, 46.4, 46.6; R-15).

As regras de ordem, cursor, validação e escopo ficam no ``ServicoCards`` (``nucleo.cards``). Aqui
ficam só as regras de borda:

- **Papel.** Os dois papéis leem (``x-papeis: [seller, administrador]``). Na lista, o seller só
  consulta o próprio ``seller_id`` (403 ``ACESSO_NEGADO``), e o ``seller_id`` fora da carga dá 404
  ``RECURSO_NAO_ENCONTRADO``. No detalhe, Card de outro seller dá 404, igual a Card inexistente
  (ADR-004: a resposta não revela quais Cards existem).
- **Parâmetros.** ``agente`` fora do enum, ``limite`` fora de 1 a 100 e ``cursor`` que o servidor
  não emitiu dão 400 ``REQUISICAO_INVALIDA``.
- **Card inválido.** Fica fora da lista. No detalhe, 500 ``CARD_INVALIDO`` (Req 46.6).

Sem o Serviço instalado (``criar_app(servico_cards=...)``), as duas rotas respondem 500
``ERRO_INTERNO``. Nenhum cálculo usa a data atual.
"""

from __future__ import annotations

from typing import Annotated, Final

from fastapi import APIRouter, Depends, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from olist.api.autorizacao import exigir_acesso_seller
from olist.api.erros import CodigoErro, ErroApi
from olist.api.identidade import Papel, Principal, obter_principal
from olist.api.montador_card import MENSAGEM_CARD_INVALIDO
from olist.api.rotas.contexto import Agente
from olist.nucleo.cards import CardInvalido, CardNaoEncontrado, ServicoCards
from olist.nucleo.casos import LIMITE_MAXIMO, LIMITE_PADRAO, CursorInvalido

_MENSAGEM_CARD: Final = "Card não encontrado."
_MENSAGEM_SELLER: Final = "Seller não encontrado."
_MENSAGEM_CURSOR: Final = "O cursor não é válido."

router = APIRouter(prefix="/v1", tags=["Cards"])


def _servico(request: Request) -> ServicoCards:
    servico: ServicoCards | None = getattr(request.app.state, "servico_cards", None)
    if servico is None:
        raise ErroApi(
            CodigoErro.ERRO_INTERNO,
            "Cards indisponíveis nesta instalação. Informe o código de correlação ao suporte.",
        )
    return servico


@router.get(
    "/cards",
    operation_id="listar_cards",
    response_model=None,
    summary="Lista Cards",
)
async def listar_cards(
    request: Request,
    principal: Annotated[Principal, Depends(obter_principal)],
    seller_id: Annotated[str, Query(min_length=1, max_length=128)],
    agente: Agente | None = None,
    limite: Annotated[int, Query(ge=1, le=LIMITE_MAXIMO)] = LIMITE_PADRAO,
    cursor: Annotated[str | None, Query(min_length=1, max_length=512)] = None,
) -> JSONResponse:
    exigir_acesso_seller(principal, seller_id)  # antes de qualquer consulta: não revela existência
    servico = _servico(request)
    try:
        pagina = await run_in_threadpool(
            servico.listar, seller_id=seller_id, agente=agente, limite=limite, cursor=cursor
        )
    except CardNaoEncontrado:
        raise ErroApi(CodigoErro.RECURSO_NAO_ENCONTRADO, _MENSAGEM_SELLER) from None
    except CursorInvalido:
        raise ErroApi(
            CodigoErro.REQUISICAO_INVALIDA,
            _MENSAGEM_CURSOR,
            detalhes=[{"campo": "cursor", "motivo": "nao_reconhecido"}],
        ) from None
    return JSONResponse(pagina.como_dict())


@router.get(
    "/cards/{card_id}",
    operation_id="obter_card",
    response_model=None,
    summary="Card atual",
)
async def obter_card(
    card_id: str,
    request: Request,
    principal: Annotated[Principal, Depends(obter_principal)],
) -> JSONResponse:
    servico = _servico(request)
    dono = None if principal.papel is Papel.ADMINISTRADOR else principal.seller_id
    assert principal.papel is Papel.ADMINISTRADOR or dono is not None  # seller tem seller_id
    try:
        card = await run_in_threadpool(servico.obter, card_id=card_id, seller_id=dono)
    except CardNaoEncontrado:
        raise ErroApi(CodigoErro.RECURSO_NAO_ENCONTRADO, _MENSAGEM_CARD) from None
    except CardInvalido:
        raise ErroApi(CodigoErro.CARD_INVALIDO, MENSAGEM_CARD_INVALIDO) from None
    return JSONResponse(card)
