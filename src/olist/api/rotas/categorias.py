"""``GET /v1/categorias``: Categorias_Canonicas do formulário do Amigão (FUM-1; FE Req 10.5;
Req 40.1, 27.10).

A lista é a das Categorias_Canonicas que o S1 do Amigão aceita, lidas da carga pela mesma visão
do mapeador (``v_amigao_produto``), cada uma com o ``rotulo`` em pt-BR de
``config/categorias_nome.yaml`` (ou o fallback determinístico do A-07). As duas fontes chegam
por porta, montadas pela raiz de composição. O Painel nunca monta rótulo por regra de texto.

- Sem paginação, em ordem alfabética do ``rotulo``, sem diferenciar acento nem caixa (``Áudio``
  vem antes de ``Automotivo``) e, em empate, pelo ``valor``.
- Valor fora de ``^[a-z0-9_]+$`` ou nulo fica fora: o formulário não o aceitaria.
- A carga não muda com o processo no ar (a publicação da Vitrine pede a API parada, ADR-001),
  então a lista é lida na primeira chamada e guardada. Falha de leitura não é guardada e sai
  como 500 ``ERRO_INTERNO``.

Os dois papéis leem. Sem catálogo instalado (``criar_app(catalogo_categorias=...)``), a rota
responde 500 ``ERRO_INTERNO``.
"""

from __future__ import annotations

import re
import threading
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from olist.api.erros import CodigoErro, ErroApi
from olist.api.identidade import Principal, obter_principal

_VALOR: Final = re.compile(r"^[a-z0-9_]+$")


@dataclass(frozen=True)
class Categoria:
    valor: str
    rotulo: str


def _chave_alfabetica(categoria: Categoria) -> tuple[str, str]:
    sem_acento = unicodedata.normalize("NFKD", categoria.rotulo).encode("ascii", "ignore")
    return (sem_acento.decode("ascii").casefold(), categoria.valor)


class CatalogoCategorias:
    """Lista das categorias, lida uma vez de ``valores`` e rotulada por ``rotulo``."""

    def __init__(
        self, valores: Callable[[], Iterable[str | None]], rotulo: Callable[[str], str]
    ) -> None:
        self._valores = valores
        self._rotulo = rotulo
        self._lista: tuple[Categoria, ...] | None = None
        self._trava = threading.Lock()

    def listar(self) -> tuple[Categoria, ...]:
        with self._trava:
            if self._lista is None:
                unicos = {v for v in self._valores() if isinstance(v, str) and _VALOR.fullmatch(v)}
                self._lista = tuple(
                    sorted((Categoria(v, self._rotulo(v)) for v in unicos), key=_chave_alfabetica)
                )
            return self._lista


router = APIRouter(prefix="/v1", tags=["Amigão"])


@router.get(
    "/categorias",
    operation_id="listar_categorias",
    response_model=None,
    summary="Categorias para o formulário de cadastro",
)
async def listar_categorias(
    request: Request,
    _principal: Annotated[Principal, Depends(obter_principal)],
) -> JSONResponse:
    catalogo: CatalogoCategorias | None = getattr(request.app.state, "catalogo_categorias", None)
    if catalogo is None:
        raise ErroApi(
            CodigoErro.ERRO_INTERNO,
            "Categorias indisponíveis nesta instalação. Informe o código de correlação ao suporte.",
        )
    lista = await run_in_threadpool(catalogo.listar)
    return JSONResponse({"itens": [{"valor": c.valor, "rotulo": c.rotulo} for c in lista]})
