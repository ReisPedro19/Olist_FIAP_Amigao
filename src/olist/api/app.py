"""Aplicação FastAPI da API_Painel, base ``/v1`` (tarefa 10.1; Req 46.8, 46.9, 46.10, 32.5).

- **Contrato publicado.** ``GET /v1/openapi.json`` entrega ``contratos/openapi.yaml`` como está
  (YAML lido com ``safe_load`` e devolvido em JSON). O FastAPI não gera outro documento: a
  geração própria fica desligada (``openapi_url=None``), então o contrato do ``arquiteto-python``
  é o único publicado. O documento mantém os ``$ref`` de arquivo (``erro.json``,
  ``esquema_card/*.json``), como no arquivo versionado.
- **Correlação.** O middleware gera um identificador por requisição, devolve-o em ``X-Correlacao``
  e o grava no Log_Estruturado junto de cada erro. O cliente não escolhe a correlação.
- **Erros.** Todo erro sai no formato de ``contratos/erro.json``, inclusive 404, 405, erro de
  validação (400) e exceção não prevista (500 ``ERRO_INTERNO``, sem pilha e sem a mensagem da
  exceção, que pode trazer dado sensível).
- **Autenticação.** Simulada por ``X-Demo-Usuario``, só em ``demo`` e ``sandbox`` (ADR-004). A
  subida falha fechada nas demais combinações.
- **Autorização.** ``autorizacao.py``: o seller não acessa ``/v1/admin/*`` nem as demais rotas só
  do Administrador (403 ``ACESSO_NEGADO``, antes do roteamento, tarefa 10.6).
- **Limite de taxa.** ``limite_taxa.py``: 429 ``LIMITE_EXCEDIDO`` por ``usuario_id``, antes da
  autorização por papel (tarefa 10.9). O limite vem da Configuracao_Global vigente, e limite nulo
  falha fechado fora de ``demo`` e ``sandbox``.
- **Log de erros.** Registra método, rota (o modelo ``/v1/x/{id}``, nunca o caminho real, que pode
  ter ``cliente_pseudo``), status, código e identidade. Nunca o corpo nem os cabeçalhos.

Nenhum cálculo usa a data atual. O relógio do log é injetado em ``LogEstruturado``.
"""

from __future__ import annotations

import os
import secrets
import time
from collections.abc import Callable, Collection, MutableMapping
from pathlib import Path
from typing import Any, Final

import yaml
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope

from olist.api.autorizacao import AutorizacaoAdminMiddleware
from olist.api.erros import (
    MENSAGEM_ERRO_INTERNO,
    CanalSaida,
    CodigoErro,
    ErroApi,
    resposta_de_erro,
    tratar_erro_api,
    tratar_http,
    tratar_validacao,
)
from olist.api.identidade import Principal, criar_autenticador
from olist.api.limite_taxa import (
    FonteLimite,
    LimitadorTaxa,
    LimiteTaxaMiddleware,
    exigir_limite_definido,
)
from olist.api.rotas import acoes, admin, amigao, contexto, stream, titulares
from olist.api.rotas.amigao import ServicoAmigao
from olist.api.rotas.contexto import FontesDeContexto
from olist.api.rotas.stream import INTERVALO_KEEPALIVE_PADRAO_S, FonteEventos
from olist.api.rotas.titulares import ServicoEliminacao
from olist.dados.estado import (
    arquivo_do_estado,
    conectar,
    criar_politica_contato,
    montar_servico_eliminacao,
    pasta_do_ambiente,
)
from olist.dados.repositorio import conferir_banco_do_ambiente
from olist.nucleo.acoes import ServicoAcoes
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.observabilidade.log_estruturado import (
    LogEstruturado,
    RepositorioLogEmMemoria,
)

CONTRATO_OPENAPI: Final = Path(__file__).resolve().parents[3] / "contratos" / "openapi.yaml"
CABECALHO_CORRELACAO: Final = "X-Correlacao"
EVENTO_ERRO: Final = "api_erro"
EVENTO_SUBIDA: Final = "api_subida"
EVENTO_AVISO_ESTADO: Final = "estado_aviso"

RegistrarErro = Callable[[Request, ErroApi, str], None]


def correlacao_aleatoria() -> str:
    """Identificador de correlação no formato dos exemplos do contrato (``c-<hex>``)."""
    return f"c-{secrets.token_hex(8)}"


def carregar_contrato(caminho: Path = CONTRATO_OPENAPI) -> dict[str, Any]:
    """Lê o OpenAPI versionado. Falha na subida se faltar ou não for um mapa."""
    documento = yaml.safe_load(caminho.read_text(encoding="utf-8"))
    if not isinstance(documento, dict) or "openapi" not in documento:
        raise ValueError(f"{caminho} não é um documento OpenAPI")
    return documento


class CorrelacaoMiddleware:
    """ASGI puro: gera a correlação, devolve ``X-Correlacao`` e fecha o 500 sem pilha.

    Fica por fora do tratamento de exceções do Starlette. Assim a exceção não prevista vira
    resposta padronizada aqui e não chega ao servidor, que a imprimiria com pilha no log dele.
    """

    def __init__(self, app: ASGIApp, gerar_correlacao: Callable[[], str]) -> None:
        self.app = app
        self._gerar = gerar_correlacao

    async def __call__(self, scope: Scope, receive: Receive, saida: CanalSaida) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, saida)
            return
        correlacao = self._gerar()
        estado: MutableMapping[str, Any] = scope.setdefault("state", {})
        estado["correlacao"] = correlacao
        iniciou = False

        async def emitir(mensagem: Message) -> None:
            nonlocal iniciou
            if mensagem["type"] == "http.response.start":
                iniciou = True
                MutableHeaders(scope=mensagem)[CABECALHO_CORRELACAO] = correlacao
            await saida(mensagem)

        try:
            await self.app(scope, receive, emitir)
        except Exception as excecao:
            erro = ErroApi(CodigoErro.ERRO_INTERNO, MENSAGEM_ERRO_INTERNO)
            erro.__cause__ = excecao
            resposta = resposta_de_erro(Request(scope, receive), erro)
            if iniciou:  # a resposta já começou, só resta fechar o corpo
                await emitir({"type": "http.response.body", "body": b"", "more_body": False})
                return
            await resposta(scope, receive, emitir)


def _registrador_de_erros(log: LogEstruturado) -> RegistrarErro:
    def registrar(request: Request, erro: ErroApi, correlacao: str) -> None:
        estado = request.scope.get("state", {})
        principal: Principal | None = estado.get("principal")
        rota = (
            getattr(request.scope.get("route"), "path", None)
            or estado.get("rota_modelo")  # negado pela autorização, antes do roteamento
            or "(sem rota)"
        )
        detalhes: dict[str, Any] = {
            "metodo": request.method,
            "rota": rota,
            "usuario_id": principal.usuario_id if principal else "desconhecido",
            "papel": principal.papel.value if principal else None,
            "motivos": [
                {"campo": d.get("campo"), "motivo": d.get("motivo")} for d in erro.detalhes
            ],
        }
        if erro.__cause__ is not None:
            detalhes["excecao"] = type(erro.__cause__).__name__
        log.registrar(
            correlacao=correlacao,
            evento=EVENTO_ERRO,
            resultado={"status": erro.status, "codigo": erro.codigo.value},
            detalhes=detalhes,
        )

    return registrar


def criar_app(
    *,
    ambiente: str,
    auth_modo: str,
    log: LogEstruturado,
    sellers_demo: Collection[str] = (),
    gerar_correlacao: Callable[[], str] = correlacao_aleatoria,
    contrato: Path = CONTRATO_OPENAPI,
    servico_eliminacao: ServicoEliminacao | None = None,
    fontes_contexto: FontesDeContexto | None = None,
    fonte_eventos: FonteEventos | None = None,
    servico_acoes: ServicoAcoes | None = None,
    servico_amigao: ServicoAmigao | None = None,
    configuracao: ConfiguracaoViva | None = None,
    intervalo_keepalive_s: float = INTERVALO_KEEPALIVE_PADRAO_S,
    relogio_monotonico: Callable[[], float] = time.monotonic,
) -> FastAPI:
    """Monta a aplicação. Levanta ``ErroConfiguracaoApp`` se o ambiente e o modo não combinam.

    ``sellers_demo`` são as Personas_Seller aceitas em ``X-Demo-Usuario``. As personas de
    ``fontes_contexto`` (lista de ``GET /v1/sellers``, tarefa 10.3) entram no mesmo conjunto,
    lidas uma vez na subida. Sem nenhuma das duas, só o Administrador simulado entra.
    ``fontes_contexto`` atende ``GET /v1/sellers`` e ``GET /v1/contexto``. Sem ele, as duas rotas
    respondem 500 ``ERRO_INTERNO``.
    ``servico_eliminacao`` atende ``POST /v1/admin/titulares/{cliente_pseudo}/eliminacao``
    (tarefa 9.7). Sem ele, a rota responde 500 ``ERRO_INTERNO``.

    ``servico_amigao`` atende ``POST /v1/agentes/amigao/analises`` (tarefa 13.3): encaminha o evento
    ao Orquestrador e monta o Card. Sem ele, a rota responde 500 ``ERRO_INTERNO``.
    ``configuracao`` é a Configuração viva: dela saem o limite de taxa (``rate_limit``, Req 47.6) e
    a rota ``PUT /v1/admin/agentes/{id}/config`` (interruptor ``ia_habilitada``, Req 47.7). Sem ela
    não há limite, o que a subida só aceita em ``demo`` e ``sandbox``: nos demais ambientes o
    limite nulo recusa a subida com ``ErroConfiguracaoApp``. A rota responde 500 ``ERRO_INTERNO``.
    ``fonte_eventos`` atende ``GET /v1/stream/eventos`` (tarefa 10.4). Sem ela, a rota responde 500
    ``ERRO_INTERNO``. ``servico_acoes`` atende ``POST /v1/acoes`` (tarefa 10.5), e sem ele a rota
    responde 500 ``ERRO_INTERNO``. Quem monta o Serviço liga o publicador dele à ``fonte_eventos``
    com ``PublicadorCardSse``. ``intervalo_keepalive_s`` e ``relogio_monotonico`` (que só mede
    intervalos, nunca data) são injetados para o teste não depender de espera real.
    """
    if intervalo_keepalive_s <= 0:
        raise ValueError("intervalo_keepalive_s deve ser positivo")
    aceitos = set(sellers_demo)
    if fontes_contexto is not None:
        aceitos |= {p.seller_id for p in fontes_contexto.personas.listar()}
    autenticador = criar_autenticador(ambiente, auth_modo, aceitos)
    fonte_limite: FonteLimite = (
        (lambda: configuracao.vigente().limite_requisicoes_por_minuto())
        if configuracao is not None
        else (lambda: None)
    )
    exigir_limite_definido(ambiente, fonte_limite())
    documento = carregar_contrato(contrato)
    corpo_contrato = JSONResponse(documento).body

    app = FastAPI(
        title=str(documento["info"]["title"]),
        version=str(documento["info"]["version"]),
        openapi_url=None,
        docs_url=None,
        redoc_url=None,
    )
    app.state.autenticador = autenticador
    app.state.log = log
    app.state.registrar_erro = _registrador_de_erros(log)
    app.state.ambiente = ambiente
    app.state.auth_modo = auth_modo
    app.state.servico_eliminacao = servico_eliminacao
    app.state.contexto = fontes_contexto
    app.state.fonte_eventos = fonte_eventos
    app.state.servico_acoes = servico_acoes
    app.state.servico_amigao = servico_amigao
    app.state.configuracao = configuracao
    app.state.intervalo_keepalive_s = intervalo_keepalive_s
    app.state.relogio_monotonico = relogio_monotonico

    app.add_exception_handler(ErroApi, tratar_erro_api)
    app.add_exception_handler(RequestValidationError, tratar_validacao)
    app.add_exception_handler(StarletteHTTPException, tratar_http)
    # A última adicionada fica por fora: a correlação nasce antes do limite de taxa, que conta
    # também as requisições que a autorização por prefixo negará depois.
    app.add_middleware(AutorizacaoAdminMiddleware, modelos=list(documento["paths"]))
    app.add_middleware(
        LimiteTaxaMiddleware,
        limitador=LimitadorTaxa(relogio_monotonico),
        fonte_limite=fonte_limite,
        ambiente=ambiente,
        modelos=list(documento["paths"]),
    )
    app.add_middleware(CorrelacaoMiddleware, gerar_correlacao=gerar_correlacao)

    app.include_router(contexto.router)
    app.include_router(titulares.router)
    app.include_router(stream.router)
    app.include_router(acoes.router)
    app.include_router(amigao.router)
    app.include_router(admin.router)

    @app.get("/v1/openapi.json", include_in_schema=False)
    async def obter_openapi() -> Response:
        return Response(corpo_contrato, media_type="application/json")

    # ADR-004 (seção 5, item 5): cada subida registra o ambiente e o modo de autenticação.
    log.registrar(
        correlacao=gerar_correlacao(),
        evento=EVENTO_SUBIDA,
        detalhes={"ambiente": ambiente, "auth_modo": auth_modo},
    )
    return app


def app_do_ambiente(sellers_demo: Collection[str] = ()) -> FastAPI:
    """Fábrica para o servidor (``uvicorn olist.api.app:app_do_ambiente --factory``).

    Os padrões são os restritivos do ADR-004: sem ``OLIST_AMBIENTE`` e ``OLIST_AUTH_MODO``
    explícitos (``demo`` e ``simulado``, como no ``.env.example``), a subida é recusada.

    O processo abre uma única conexão (ADR-007): a Carga em ``OLIST_BANCO`` (opcional; sem ela a
    conexão é em memória) mais o Estado em ``OLIST_ESTADO_DIR``. ``demo`` e ``sandbox`` criam o
    Estado na primeira subida e registram o aviso no log. ``piloto`` e ``expansao`` falham sem o
    Estado e sem o registro da D9. O log é em memória até o armazém de log existir: o registro se
    perde quando o processo termina.
    """
    ambiente = os.environ.get("OLIST_AMBIENTE", "piloto")
    repositorio_log = RepositorioLogEmMemoria()
    log = LogEstruturado(repositorio_log)

    def avisar(mensagem: str) -> None:
        log.registrar(
            correlacao=correlacao_aleatoria(),
            evento=EVENTO_AVISO_ESTADO,
            detalhes={"mensagem": mensagem},
        )

    raiz = Path.cwd()
    banco = os.environ.get("OLIST_BANCO")
    lgpd_md = raiz / "docs" / "governanca" / "lgpd.md"
    con = conectar(
        Path(banco) if banco else None,
        arquivo_do_estado(pasta_do_ambiente(raiz)),
        ambiente,
        lgpd_md=lgpd_md,
        avisar=avisar,
    )
    try:
        conferir_banco_do_ambiente(con, ambiente, com_banco=bool(banco))
    except Exception:
        con.close()
        raise
    criar_politica_contato(con, ambiente, lgpd_md=lgpd_md, avisar=avisar)
    return criar_app(
        ambiente=ambiente,
        auth_modo=os.environ.get("OLIST_AUTH_MODO", "oidc"),
        log=log,
        sellers_demo=sellers_demo,
        servico_eliminacao=montar_servico_eliminacao(
            con, registro=log, repositorio_log=repositorio_log
        ),
    )


__all__ = [
    "CONTRATO_OPENAPI",
    "CorrelacaoMiddleware",
    "app_do_ambiente",
    "carregar_contrato",
    "correlacao_aleatoria",
    "criar_app",
]
