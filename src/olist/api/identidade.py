"""Identidade da requisição: autenticação simulada por ``X-Demo-Usuario`` (ADR-004; Req 44.9).

Só a autenticação fica aqui. As regras de papel (``exigir_papel``, ``exigir_administrador``,
``exigir_acesso_seller``) e o bloqueio de ``/v1/admin/*`` ficam em ``autorizacao`` (tarefa 10.6).

- ``AutenticadorSimulado`` aceita ``seller:<seller_id>`` (de uma Persona_Seller conhecida) e
  ``admin-demo``. O papel sai desta tabela do servidor, nunca de um campo enviado pelo cliente.
  Valor ausente ou desconhecido dá 401 ``NAO_AUTENTICADO``.
- O autenticador só existe em ``demo`` e ``sandbox``. Em ``piloto`` e ``expansao`` o modo
  simulado é recusado na subida (falha fechada), e como o ``AutenticadorOIDC`` ainda não existe,
  o modo ``oidc`` também é recusado.
"""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass
from enum import StrEnum
from typing import Final, Protocol

from fastapi import Request

from olist.api.erros import (
    MENSAGEM_NAO_AUTENTICADO,
    SEM_CORRELACAO,
    CodigoErro,
    ErroApi,
    correlacao_da,
)
from olist.observabilidade.log_estruturado import Autoria, RegistroAutoria

CABECALHO_DEMO: Final = "X-Demo-Usuario"
ADMIN_DEMO: Final = "admin-demo"
PREFIXO_SELLER: Final = "seller:"
AMBIENTES_COM_SIMULADO: Final = frozenset({"demo", "sandbox"})
AMBIENTES: Final = frozenset({"demo", "sandbox", "piloto", "expansao"})
_PADRAO_SELLER_ID: Final = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")


class Papel(StrEnum):
    SELLER = "seller"
    ADMINISTRADOR = "administrador"


@dataclass(frozen=True)
class Principal:
    """Identidade resolvida pelo servidor."""

    usuario_id: str
    papel: Papel
    seller_id: str | None = None


class Autenticador(Protocol):
    """Porta de autenticação. O ``AutenticadorOIDC`` futuro entra como outro adaptador."""

    def autenticar(self, request: Request) -> Principal:
        """Devolve o ``Principal`` ou levanta ``ErroApi`` 401 ``NAO_AUTENTICADO``."""
        ...


class ErroConfiguracaoApp(RuntimeError):
    """Combinação de ambiente e modo de autenticação que o processo recusa na subida."""


class AutenticadorSimulado:
    """``X-Demo-Usuario`` para ``demo`` e ``sandbox`` (ADR-004, opção A)."""

    def __init__(self, sellers: Collection[str] = ()) -> None:
        self._sellers = frozenset(sellers)

    def autenticar(self, request: Request) -> Principal:
        valor = request.headers.get(CABECALHO_DEMO)
        if valor == ADMIN_DEMO:
            return Principal(ADMIN_DEMO, Papel.ADMINISTRADOR)
        if valor and valor.startswith(PREFIXO_SELLER):
            seller_id = valor[len(PREFIXO_SELLER) :]
            if _PADRAO_SELLER_ID.fullmatch(seller_id) and seller_id in self._sellers:
                return Principal(valor, Papel.SELLER, seller_id)
        raise ErroApi(CodigoErro.NAO_AUTENTICADO, MENSAGEM_NAO_AUTENTICADO)


def criar_autenticador(
    ambiente: str, auth_modo: str, sellers: Collection[str] = ()
) -> Autenticador:
    """Trava de subida do ADR-004 (seção 5). Qualquer combinação não prevista recusa subir."""
    if ambiente not in AMBIENTES:
        raise ErroConfiguracaoApp(f"OLIST_AMBIENTE inválido: {ambiente!r}")
    if auth_modo == "simulado":
        if ambiente not in AMBIENTES_COM_SIMULADO:
            raise ErroConfiguracaoApp(
                f"OLIST_AUTH_MODO=simulado só é aceito em demo e sandbox, não em {ambiente!r}"
            )
        return AutenticadorSimulado(sellers)
    if auth_modo == "oidc":
        raise ErroConfiguracaoApp("OLIST_AUTH_MODO=oidc ainda não tem autenticador implementado")
    raise ErroConfiguracaoApp(f"OLIST_AUTH_MODO inválido: {auth_modo!r}")


def obter_principal(request: Request) -> Principal:
    """Dependência do FastAPI: autentica e guarda a identidade para o log de erros.

    Com o ``RegistroAutoria`` da aplicação, vincula a correlação da requisição ao papel e ao
    ``seller_id`` autenticados: as entradas de log dela passam a ser desse autor (tarefa 21.5).
    """
    autenticador: Autenticador = request.app.state.autenticador
    principal = autenticador.autenticar(request)
    request.scope.setdefault("state", {})["principal"] = principal
    autoria: RegistroAutoria | None = getattr(request.app.state, "autoria", None)
    correlacao = correlacao_da(request)
    if autoria is not None and correlacao != SEM_CORRELACAO:
        autoria.vincular(correlacao, Autoria(principal.papel.value, principal.seller_id))
    return principal
