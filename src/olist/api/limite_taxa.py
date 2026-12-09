"""Limite de taxa da API_Painel por ``usuario_id`` (tarefa 10.9; Req 47.6; ameaça T-03).
- **Janela deslizante.** Cada ``usuario_id`` tem o registro dos instantes das requisições aceitas
  nos últimos 60 segundos. A requisição que passaria de ``rate_limit.requisicoes_por_minuto`` da
  Configuracao_Global recebe 429 ``LIMITE_EXCEDIDO`` no formato de ``contratos/erro.json``, com
  ``Retry-After`` em segundos inteiros (mínimo 1), contados até a requisição aceita mais antiga
  sair da janela. A recusada não entra no registro.
- **Relógio injetado.** O limitador recebe um relógio monotônico (segundos) e só mede intervalos.
  Nada aqui usa a data atual nem espera de verdade.
- **Por usuário, sem vazamento.** A chave é só o ``usuario_id`` que o servidor resolveu. Um usuário
  não consome o limite de outro, e a resposta e o log da recusa trazem só a identidade de quem
  foi recusado.
- **Quem entra na conta.** Toda rota autenticada, inclusive as que o RBAC negará depois (sondar
  ``/v1/admin`` também gasta o limite). ``GET /v1/openapi.json`` não exige identidade e fica de
  fora. Requisição sem identidade válida segue para a rota, que responde 401, e não entra na
  conta: o contrato fala em limite por ``usuario_id``, e a defesa por IP ou conexão do risco
  residual de T-03 não tem decisão do time.
- **Limite nulo (``<definir>``, PR-6 de ``docs/governanca/lgpd.md``).** O contrato não inventa o
  número. Em ``demo`` e ``sandbox``, nulo significa sem limite. Em ``piloto``, ``expansao`` ou
  ambiente desconhecido a Plataforma falha fechada, como ``verificar_prazos`` da retenção
  (tarefa 9.7): ``exigir_limite_definido`` recusa a subida, e se o limite virar nulo depois, por
  Recarga_Quente, cada requisição recebe 500 ``ERRO_INTERNO`` em vez de passar sem freio.
O limite é lido da configuração vigente a cada requisição, então uma Recarga_Quente vale já na
requisição seguinte. A memória cresce com o número de usuários autenticados, que é limitado, e
cada usuário guarda no máximo o limite em instantes.
"""

from __future__ import annotations

import math
import threading
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Final

from fastapi import Request
from starlette.types import ASGIApp, Receive, Scope

from olist.api.autorizacao import compilar_modelos
from olist.api.erros import CanalSaida, CodigoErro, ErroApi, resposta_de_erro
from olist.api.identidade import ErroConfiguracaoApp, obter_principal

JANELA_S: Final = 60.0
CABECALHO_RETRY_AFTER: Final = "Retry-After"
CAMINHO_OPENAPI: Final = "/v1/openapi.json"
# Ambientes em que limite nulo significa sem limite. Qualquer outro falha fechado (LGPD 4.3).
AMBIENTES_SEM_LIMITE_OBRIGATORIO: Final = frozenset({"demo", "sandbox"})
MENSAGEM_LIMITE_EXCEDIDO: Final = (
    "Limite de requisições por minuto excedido. Tente novamente em {segundos} s."
)
MENSAGEM_LIMITE_AUSENTE: Final = (
    "Limite de requisições não configurado para este ambiente. "
    "Informe o código de correlação ao suporte."
)
FonteLimite = Callable[[], int | None]
Relogio = Callable[[], float]


@dataclass(frozen=True)
class Decisao:
    """Resultado de ``LimitadorTaxa.tentar``. ``retry_apos_s`` só vale quando recusada."""

    permitida: bool
    retry_apos_s: int = 0


class LimitadorTaxa:
    """Janela deslizante por ``usuario_id``, segura para uso concorrente."""

    def __init__(self, relogio: Relogio, janela_s: float = JANELA_S) -> None:
        if janela_s <= 0:
            raise ValueError("janela_s deve ser positiva")
        self._relogio = relogio
        self._janela_s = janela_s
        self._aceitas: dict[str, deque[float]] = {}
        self._trava = threading.Lock()

    def tentar(self, usuario_id: str, limite: int) -> Decisao:
        """Aceita e registra a requisição, ou recusa com o tempo de espera."""
        if limite < 1:
            raise ValueError("limite deve ser maior que zero")
        agora = self._relogio()
        with self._trava:
            instantes = self._aceitas.setdefault(usuario_id, deque())
            while instantes and instantes[0] <= agora - self._janela_s:
                instantes.popleft()
            if len(instantes) >= limite:
                # Com o limite reduzido por Recarga_Quente, a fila pode passar do novo limite:
                # a espera vai até sobrar menos de ``limite`` instantes na janela.
                libera = instantes[len(instantes) - limite]
                espera = math.ceil(libera + self._janela_s - agora)
                return Decisao(False, max(1, espera))
            instantes.append(agora)
            return Decisao(True)


def exigir_limite_definido(ambiente: str, limite: int | None) -> None:
    """Falha fechada na subida: limite nulo só passa em ``demo`` e ``sandbox``."""
    if limite is None and ambiente not in AMBIENTES_SEM_LIMITE_OBRIGATORIO:
        raise ErroConfiguracaoApp(
            f"ambiente {ambiente!r} exige rate_limit.requisicoes_por_minuto na Configuracao_Global"
        )


class LimiteTaxaMiddleware:
    """ASGI puro: recusa com 429 antes do roteamento e da autorização por papel.
    Fica por dentro do ``CorrelacaoMiddleware`` (que cria a correlação do erro e do log) e por
    fora do ``AutorizacaoAdminMiddleware``.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        limitador: LimitadorTaxa,
        fonte_limite: FonteLimite,
        ambiente: str,
        modelos: Iterable[str] = (),
    ) -> None:
        self.app = app
        self._limitador = limitador
        self._fonte_limite = fonte_limite
        self._ambiente = ambiente
        self._modelos = compilar_modelos(modelos, so_administrativos=False)

    async def __call__(self, scope: Scope, receive: Receive, canal: CanalSaida) -> None:
        if scope["type"] != "http" or scope["path"] == CAMINHO_OPENAPI:
            await self.app(scope, receive, canal)
            return
        request = Request(scope, receive)
        try:
            principal = obter_principal(request)
        except ErroApi:  # sem identidade válida: a rota responde 401
            await self.app(scope, receive, canal)
            return
        erro = self.avaliar(principal.usuario_id)
        if erro is None:
            await self.app(scope, receive, canal)
            return
        modelo = self._modelo_da_rota(scope["path"])
        if modelo is not None:  # o log registra o modelo da rota, nunca o caminho real
            scope.setdefault("state", {})["rota_modelo"] = modelo
        await resposta_de_erro(request, erro)(scope, receive, canal)

    def avaliar(self, usuario_id: str) -> ErroApi | None:
        """``None`` se a requisição passa, ou o erro (429, ou 500 com limite nulo fechado)."""
        limite = self._fonte_limite()
        if limite is None:
            if self._ambiente in AMBIENTES_SEM_LIMITE_OBRIGATORIO:
                return None
            return ErroApi(CodigoErro.ERRO_INTERNO, MENSAGEM_LIMITE_AUSENTE)
        decisao = self._limitador.tentar(usuario_id, limite)
        if decisao.permitida:
            return None
        return ErroApi(
            CodigoErro.LIMITE_EXCEDIDO,
            MENSAGEM_LIMITE_EXCEDIDO.format(segundos=decisao.retry_apos_s),
            cabecalhos={CABECALHO_RETRY_AFTER: str(decisao.retry_apos_s)},
        )

    def _modelo_da_rota(self, caminho: str) -> str | None:
        for modelo, padrao in self._modelos:
            if padrao.fullmatch(caminho):
                return modelo
        return None


__all__ = [
    "AMBIENTES_SEM_LIMITE_OBRIGATORIO",
    "JANELA_S",
    "Decisao",
    "LimitadorTaxa",
    "LimiteTaxaMiddleware",
    "exigir_limite_definido",
]
