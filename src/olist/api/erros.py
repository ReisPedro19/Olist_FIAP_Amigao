"""Erros padronizados da API_Painel (tarefa 10.1; Req 46.8, 32.5; contratos/erro.json).

Toda resposta de erro tem o corpo ``{codigo, mensagem, correlacao, detalhes}``. A mensagem é em
português, sem segredo, sem PII e sem rastro de pilha. Os status HTTP seguem o mapa do
``contratos/openapi.yaml``. Erro de forma da requisição é 400 ``REQUISICAO_INVALIDA`` (e não os
422 do FastAPI), e o 422 fica para erro semântico de domínio.

``detalhes`` de ``REQUISICAO_INVALIDA`` nomeia o campo e o motivo, nunca o valor recebido,
porque o valor pode ser um ``cliente_pseudo`` ou um texto do usuário.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping, Sequence
from enum import StrEnum
from typing import Any, Final

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import Message


class CodigoErro(StrEnum):
    """Códigos de ``contratos/erro.json``."""

    CONFIG_INVALIDA = "CONFIG_INVALIDA"
    LLM_NAO_PERMITIDO = "LLM_NAO_PERMITIDO"
    ACESSO_NEGADO = "ACESSO_NEGADO"
    NAO_AUTENTICADO = "NAO_AUTENTICADO"
    CARD_INVALIDO = "CARD_INVALIDO"
    AGENTE_DESABILITADO = "AGENTE_DESABILITADO"
    DADOS_INSUFICIENTES = "DADOS_INSUFICIENTES"
    PERFIL_INDISPONIVEL = "PERFIL_INDISPONIVEL"
    ERRO_INTERNO = "ERRO_INTERNO"
    CONFLITO_VERSAO = "CONFLITO_VERSAO"
    ACAO_NAO_PERMITIDA = "ACAO_NAO_PERMITIDA"
    VALIDACAO_TEXTO = "VALIDACAO_TEXTO"
    REQUISICAO_INVALIDA = "REQUISICAO_INVALIDA"
    RECURSO_NAO_ENCONTRADO = "RECURSO_NAO_ENCONTRADO"
    LIMITE_EXCEDIDO = "LIMITE_EXCEDIDO"


STATUS_POR_CODIGO: Final[Mapping[CodigoErro, int]] = {
    CodigoErro.REQUISICAO_INVALIDA: 400,
    CodigoErro.NAO_AUTENTICADO: 401,
    CodigoErro.ACESSO_NEGADO: 403,
    CodigoErro.RECURSO_NAO_ENCONTRADO: 404,
    CodigoErro.CONFLITO_VERSAO: 409,
    CodigoErro.AGENTE_DESABILITADO: 409,
    CodigoErro.ACAO_NAO_PERMITIDA: 422,
    CodigoErro.VALIDACAO_TEXTO: 422,
    CodigoErro.CONFIG_INVALIDA: 422,
    CodigoErro.LLM_NAO_PERMITIDO: 422,
    CodigoErro.PERFIL_INDISPONIVEL: 422,
    CodigoErro.DADOS_INSUFICIENTES: 422,
    CodigoErro.LIMITE_EXCEDIDO: 429,
    CodigoErro.ERRO_INTERNO: 500,
    CodigoErro.CARD_INVALIDO: 500,
}

MENSAGEM_ERRO_INTERNO: Final = "Erro interno. Informe o código de correlação ao suporte."
MENSAGEM_NAO_AUTENTICADO: Final = "Identidade ausente ou inválida."
MENSAGEM_ACESSO_NEGADO: Final = "Acesso negado."
_MENSAGEM_REQUISICAO: Final = "A requisição é inválida."
_MENSAGEM_NAO_ENCONTRADO: Final = "Recurso não encontrado."
_MENSAGEM_METODO: Final = "Método não permitido para esta rota."

Detalhe = Mapping[str, Any]
# Canal de saída do ASGI. Alias próprio porque o verificador N3 (ADR-003) barra o identificador
# ``Send`` do Starlette, que aqui só escreve a resposta HTTP e não envia nada ao cliente final.
CanalSaida = Callable[[Message], Awaitable[None]]


class ErroApi(Exception):
    """Erro de domínio da API. O manipulador o converte no corpo padronizado do contrato."""

    def __init__(
        self,
        codigo: CodigoErro,
        mensagem: str,
        *,
        detalhes: Sequence[Detalhe] = (),
        cabecalhos: Mapping[str, str] | None = None,
        status: int | None = None,
    ) -> None:
        if not mensagem.strip():
            raise ValueError("mensagem de erro obrigatória")
        super().__init__(mensagem)
        self.codigo = codigo
        self.mensagem = mensagem
        self.detalhes = tuple(detalhes)
        self.cabecalhos = dict(cabecalhos or {})
        self.status = status if status is not None else STATUS_POR_CODIGO[codigo]


def corpo_erro(
    codigo: CodigoErro, mensagem: str, correlacao: str, detalhes: Sequence[Detalhe] = ()
) -> dict[str, Any]:
    """Corpo de ``contratos/erro.json``."""
    return {
        "codigo": codigo.value,
        "mensagem": mensagem,
        "correlacao": correlacao,
        "detalhes": [dict(d) for d in detalhes],
    }


SEM_CORRELACAO: Final = "sem-correlacao"


def correlacao_da(request: Request) -> str:
    """Correlação gerada para a requisição pelo middleware. ``sem-correlacao`` só em teste."""
    valor = request.scope.get("state", {}).get("correlacao")
    return valor if isinstance(valor, str) and valor else SEM_CORRELACAO


def resposta_de_erro(request: Request, erro: ErroApi) -> JSONResponse:
    """Resposta padronizada. Também grava a tentativa no Log_Estruturado (Req 22.8, 44.9)."""
    correlacao = correlacao_da(request)
    registrar = getattr(request.app.state, "registrar_erro", None)
    if registrar is not None:
        registrar(request, erro, correlacao)
    return JSONResponse(
        corpo_erro(erro.codigo, erro.mensagem, correlacao, erro.detalhes),
        status_code=erro.status,
        headers=erro.cabecalhos or None,
    )


async def tratar_erro_api(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ErroApi)
    return resposta_de_erro(request, exc)


def _campo(localizacao: Sequence[Any]) -> str:
    partes = [str(p) for p in localizacao]
    if len(partes) > 1 and partes[0] in {"body", "query", "path", "header", "cookie"}:
        partes = partes[1:]
    return ".".join(partes) or "requisicao"


async def tratar_validacao(request: Request, exc: Exception) -> JSONResponse:
    """``RequestValidationError`` vira 400 ``REQUISICAO_INVALIDA``, sem eco do valor recebido."""
    assert isinstance(exc, RequestValidationError)
    detalhes = [
        {"campo": _campo(e.get("loc", ())), "motivo": str(e.get("type", "invalido"))}
        for e in exc.errors()
    ]
    return resposta_de_erro(
        request,
        ErroApi(CodigoErro.REQUISICAO_INVALIDA, _MENSAGEM_REQUISICAO, detalhes=detalhes),
    )


async def tratar_http(request: Request, exc: Exception) -> JSONResponse:
    """Rota inexistente e método errado, que o Starlette levanta como ``HTTPException``."""
    assert isinstance(exc, StarletteHTTPException)
    if exc.status_code == 404:
        erro = ErroApi(CodigoErro.RECURSO_NAO_ENCONTRADO, _MENSAGEM_NAO_ENCONTRADO)
    elif exc.status_code == 405:
        erro = ErroApi(
            CodigoErro.REQUISICAO_INVALIDA,
            _MENSAGEM_METODO,
            status=405,
            cabecalhos={k: v for k, v in (exc.headers or {}).items() if k.lower() == "allow"},
        )
    elif exc.status_code < 500:
        erro = ErroApi(CodigoErro.REQUISICAO_INVALIDA, _MENSAGEM_REQUISICAO, status=exc.status_code)
    else:
        erro = ErroApi(CodigoErro.ERRO_INTERNO, MENSAGEM_ERRO_INTERNO)
    return resposta_de_erro(request, erro)
