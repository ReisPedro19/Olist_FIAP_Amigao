"""Autorização por papel (tarefa 10.6; Req 44.9, 44.11, 37.10; ADR-004, seção 4).

A autenticação (``Principal``, ``X-Demo-Usuario``) fica em ``identidade``. Aqui ficam as regras
que decidem o que cada papel acessa, as mesmas com qualquer autenticador:

- ``exigir_papel`` e ``exigir_administrador``: dependências de rota. ``exigir_acesso_seller``:
  escopo por ``seller_id`` dentro da rota. Todas respondem 403 ``ACESSO_NEGADO``.
- ``AutorizacaoAdminMiddleware``: barra o seller **antes do roteamento** nos prefixos de
  ``SOMENTE_ADMINISTRADOR``. Assim, seller em ``/v1/admin/qualquer-coisa`` recebe 403, exista a
  rota ou não, e a resposta não separa "existe" de "não existe" (ADR-004: a mensagem não revela
  o recurso). Também fecha a porta para rota administrativa futura sem a dependência. Sem
  identidade a resposta é 401 ``NAO_AUTENTICADO``, como em toda rota. O Administrador passa, e o
  roteador responde 404 se a rota não existe.

Os prefixos seguem o contrato (``x-papeis: [administrador]`` em ``contratos/openapi.yaml``): o
Console_Admin e a eliminação de Titular (``/v1/admin``), a Fila de Análise Humana
(``/v1/analise-humana``) e, pela Decisão B, ``/v1/metricas`` e ``/v1/indicadores``. Um teste
confere que nenhuma rota exclusiva do Administrador no contrato fica fora da lista.

**Código do erro.** O contrato e o ``erro.json`` só têm ``ACESSO_NEGADO`` para papel sem
permissão. Não existe ``PROIBIDO``.

**Log das negativas (Req 44.9).** Toda negativa, 401 ou 403, vai ao Log_Estruturado pelo mesmo
registrador dos demais erros (evento ``api_erro``, ``app.py``): ``usuario_id`` (``desconhecido``
sem identidade), ``papel``, ``metodo``, ``rota`` e a correlação da requisição, mais o status e o
código. A rota é o modelo (``/v1/admin/titulares/{cliente_pseudo}/eliminacao``), nunca o caminho
real, que pode ter ``cliente_pseudo``. O modelo vem das rotas do contrato. Caminho que não casa
com nenhuma entra como ``<prefixo>/*``. Nunca o corpo, os cabeçalhos ou o valor do cabeçalho de
identidade.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from typing import Final

from fastapi import Request
from starlette.types import ASGIApp, Receive, Scope

from olist.api.erros import (
    MENSAGEM_ACESSO_NEGADO,
    CanalSaida,
    CodigoErro,
    ErroApi,
    resposta_de_erro,
)
from olist.api.identidade import Papel, Principal, obter_principal

SOMENTE_ADMINISTRADOR: Final = (
    "/v1/admin",
    "/v1/analise-humana",
    "/v1/metricas",  # Decisão B
    "/v1/indicadores",  # Decisão B
)


def prefixo_administrativo(caminho: str) -> str | None:
    """Prefixo de ``SOMENTE_ADMINISTRADOR`` que cobre ``caminho``, ou ``None``."""
    for prefixo in SOMENTE_ADMINISTRADOR:
        if caminho == prefixo or caminho.startswith(prefixo + "/"):
            return prefixo
    return None


def exigir_papel(*permitidos: Papel) -> Callable[[Request], Principal]:
    """Dependência de rota: só os papéis de ``permitidos`` passam (403 ``ACESSO_NEGADO``)."""
    if not permitidos:
        raise ValueError("exigir_papel precisa de ao menos um papel")

    def dependencia(request: Request) -> Principal:
        principal = obter_principal(request)
        if principal.papel not in permitidos:
            raise ErroApi(CodigoErro.ACESSO_NEGADO, MENSAGEM_ACESSO_NEGADO)
        return principal

    return dependencia


exigir_administrador: Final = exigir_papel(Papel.ADMINISTRADOR)
"""Dependência de rota administrativa: só o papel ``administrador`` passa (Req 44.9, 44.11)."""


def exigir_acesso_seller(principal: Principal, seller_id: str) -> None:
    """Escopo por seller (ADR-004, seção 4): o seller só consulta o próprio ``seller_id``.

    O Administrador lê qualquer um. Outro ``seller_id`` dá 403 ``ACESSO_NEGADO``, sem dizer se o
    seller existe.
    """
    if principal.papel is Papel.ADMINISTRADOR:
        return
    if principal.seller_id != seller_id:
        raise ErroApi(CodigoErro.ACESSO_NEGADO, MENSAGEM_ACESSO_NEGADO)


def compilar_modelos(
    modelos: Iterable[str], *, so_administrativos: bool = True
) -> list[tuple[str, re.Pattern[str]]]:
    """Modelos de caminho do contrato (``/v1/x/{id}``) com a expressão que casa o caminho real.

    Por padrão só entram os modelos que o prefixo administrativo cobre. O limite de taxa
    (``limite_taxa``) pede todos. O modelo vem do contrato publicado e não dos internos do
    FastAPI, que mudam entre versões.
    """
    saida: list[tuple[str, re.Pattern[str]]] = []
    for modelo in modelos:
        if so_administrativos and prefixo_administrativo(modelo) is None:
            continue
        partes = re.split(r"\{[^/{}]+\}", modelo)
        saida.append((modelo, re.compile("[^/]+".join(re.escape(p) for p in partes))))
    return saida


def modelo_da_rota(
    caminho: str, prefixo: str, modelos: Sequence[tuple[str, re.Pattern[str]]]
) -> str:
    """Modelo que casa com ``caminho`` (nunca o caminho real), ou ``<prefixo>/*``."""
    for modelo, padrao in modelos:
        if padrao.fullmatch(caminho):
            return modelo
    return f"{prefixo}/*"


class AutorizacaoAdminMiddleware:
    """ASGI puro: nega o seller nos prefixos de ``SOMENTE_ADMINISTRADOR`` antes do roteamento.

    Deve ficar por dentro do ``CorrelacaoMiddleware``, que cria a correlação usada no erro e no
    log.
    """

    def __init__(self, app: ASGIApp, modelos: Iterable[str] = ()) -> None:
        self.app = app
        self._modelos = compilar_modelos(modelos)

    async def __call__(self, scope: Scope, receive: Receive, canal: CanalSaida) -> None:
        prefixo = prefixo_administrativo(scope["path"]) if scope["type"] == "http" else None
        if prefixo is None:
            await self.app(scope, receive, canal)
            return
        request = Request(scope, receive)
        try:
            principal = obter_principal(request)  # 401 sem identidade; guarda o ``Principal``
            if principal.papel is not Papel.ADMINISTRADOR:
                raise ErroApi(CodigoErro.ACESSO_NEGADO, MENSAGEM_ACESSO_NEGADO)
        except ErroApi as erro:
            estado = scope.setdefault("state", {})
            estado["rota_modelo"] = modelo_da_rota(scope["path"], prefixo, self._modelos)
            await resposta_de_erro(request, erro)(scope, receive, canal)
            return
        await self.app(scope, receive, canal)
