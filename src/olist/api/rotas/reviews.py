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

from typing import Annotated, Final

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from olist.api.autorizacao import exigir_papel
from olist.api.erros import MENSAGEM_ACESSO_NEGADO, CodigoErro, ErroApi, correlacao_da
from olist.api.identidade import Papel, Principal
from olist.nucleo.acoes import ErroAcao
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
