"""Fila de Análise Humana na API: ``GET /v1/analise-humana`` e ``POST .../{id}/decisao``
(tarefa 21.5; R-10, Req 20.7).

- **Papel.** Só o Administrador. O ``AutorizacaoAdminMiddleware`` já barra o seller pelo prefixo
  ``/v1/analise-humana`` (403 antes do roteamento), e a dependência ``exigir_administrador`` repete
  a regra na rota.
- **Lista.** Os itens em ordem de ``id`` (a ordem de entrada na fila), com filtro opcional por
  ``status``. ``sinal`` é o ``payload`` do ``padrao_recorrente`` (``SinalPadraoRecorrente`` do
  contrato), que o Barramento já validou contra ``contratos/sinais/padrao_recorrente.json``: sem
  PII, só ids de caso ou de formulário. A saída passa por ``omitir_segredos`` pelo nome das chaves.
- **Decisão.** ``piloto_mercado``, ``revisao_pdca`` ou ``sem_acao``. O responsável é a identidade
  autenticada, nunca um campo do corpo. A ``FilaAnaliseHumana`` grava ``analise_humana_decidida``
  no Log_Estruturado. Nada aqui aciona agente (Req 20.7). Item inexistente dá 404
  ``RECURSO_NAO_ENCONTRADO`` e item já decidido dá 422 ``ACAO_NAO_PERMITIDA``. Decisão fora das
  três e campo extra dão 400 ``REQUISICAO_INVALIDA``.

Sem a fila instalada (``criar_app(fila_analise_humana=...)``), as rotas respondem 500
``ERRO_INTERNO``. O ``ts`` do item é o do relógio injetado na fila (auditoria). Nenhuma regra desta
rota lê a data atual.
"""

from __future__ import annotations

from typing import Annotated, Any, Final, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from olist.api.autorizacao import exigir_administrador
from olist.api.erros import CodigoErro, ErroApi
from olist.api.identidade import Principal
from olist.nucleo.analise_humana import (
    DecisaoInvalida,
    FilaAnaliseHumana,
    ItemAnaliseHumana,
    ItemInexistente,
    ItemJaDecidido,
)
from olist.observabilidade.log_estruturado import omitir_segredos

_MENSAGEM_ITEM: Final = "Item de análise humana não encontrado."
_MENSAGEM_JA_DECIDIDO: Final = "Este item já tem decisão registrada."
_MENSAGEM_DECISAO: Final = "A decisão não é válida."

router = APIRouter(prefix="/v1", tags=["Análise humana"])


class CorpoDecisao(BaseModel):
    """Corpo de ``POST /v1/analise-humana/{id}/decisao``: só ``decisao``."""

    model_config = ConfigDict(extra="forbid", strict=True)

    decisao: Literal["piloto_mercado", "revisao_pdca", "sem_acao"]


def _fila(request: Request) -> FilaAnaliseHumana:
    fila: FilaAnaliseHumana | None = getattr(request.app.state, "fila_analise_humana", None)
    if fila is None:
        raise ErroApi(
            CodigoErro.ERRO_INTERNO,
            "Fila de análise humana indisponível nesta instalação. "
            "Informe o código de correlação ao suporte.",
        )
    return fila


def serializar_item(item: ItemAnaliseHumana) -> dict[str, Any]:
    """``ItemAnaliseHumana`` do contrato. ``sinal`` é o payload do ``padrao_recorrente``."""
    return {
        "id": item.id,
        "sinal": omitir_segredos(dict(item.sinal["payload"]), padroes_em_texto=False),
        "status": item.status,
        "decisao": item.decisao,
        "responsavel": item.responsavel,
        "ts": item.ts.isoformat(),
    }


@router.get(
    "/analise-humana",
    operation_id="listar_analise_humana",
    response_model=None,
    summary="Fila de Análise Humana",
)
async def listar_analise_humana(
    request: Request,
    principal: Annotated[Principal, Depends(exigir_administrador)],
    status: Literal["pendente", "decidido"] | None = None,
) -> JSONResponse:
    fila = _fila(request)
    itens = await run_in_threadpool(fila.listar, status)
    return JSONResponse({"itens": [serializar_item(i) for i in itens]})


@router.post(
    "/analise-humana/{id}/decisao",
    operation_id="decidir_analise_humana",
    response_model=None,
    summary="Registra a decisão humana",
)
async def decidir_analise_humana(
    id: str,
    corpo: CorpoDecisao,
    request: Request,
    principal: Annotated[Principal, Depends(exigir_administrador)],
) -> JSONResponse:
    fila = _fila(request)
    try:
        item = await run_in_threadpool(fila.decidir, id, corpo.decisao, principal.usuario_id)
    except ItemInexistente:
        raise ErroApi(CodigoErro.RECURSO_NAO_ENCONTRADO, _MENSAGEM_ITEM) from None
    except ItemJaDecidido:
        raise ErroApi(
            CodigoErro.ACAO_NAO_PERMITIDA,
            _MENSAGEM_JA_DECIDIDO,
            detalhes=[{"campo": "id", "motivo": "ja_decidido"}],
        ) from None
    except DecisaoInvalida:  # o corpo já valida; a fila repete a regra
        raise ErroApi(
            CodigoErro.REQUISICAO_INVALIDA,
            _MENSAGEM_DECISAO,
            detalhes=[{"campo": "decisao", "motivo": "fora_das_saidas"}],
        ) from None
    return JSONResponse(serializar_item(item))
