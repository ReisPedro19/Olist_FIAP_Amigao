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
- **Autoria.** Com ``autoria`` (``RegistroAutoria``, o mesmo do ``LogEstruturado``), a
  identidade autenticada fica ligada à correlação enquanto a requisição dura, e cada entrada de
  log dela leva o papel e o ``seller_id`` do autor. ``GET /v1/log`` filtra por isso (tarefa 21.5).
- **Log de erros.** Registra método, rota (o modelo ``/v1/x/{id}``, nunca o caminho real, que pode
  ter ``cliente_pseudo``), status, código e identidade. Nunca o corpo nem os cabeçalhos.

Nenhum cálculo usa a data atual. O relógio do log é injetado em ``LogEstruturado``.
"""

from __future__ import annotations

import secrets
import time
from collections.abc import Callable, Collection, Mapping, MutableMapping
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
from olist.api.rotas import (
    acoes,
    admin,
    amigao,
    analise_humana,
    cards,
    categorias,
    chat,
    contexto,
    indicadores,
    mercado,
    metricas,
    pdca,
    reativacao,
    reviews,
    stream,
    titulares,
)
from olist.api.rotas import log as log_rotas
from olist.api.rotas.amigao import ServicoAmigao
from olist.api.rotas.categorias import CatalogoCategorias
from olist.api.rotas.chat import ChatDoAgente
from olist.api.rotas.contexto import FontesDeContexto
from olist.api.rotas.indicadores import ServicoIndicadores
from olist.api.rotas.mercado import ServicoMercado
from olist.api.rotas.metricas import ServicoMetricas
from olist.api.rotas.pdca import ServicoPdcaApi
from olist.api.rotas.reativacao import ServicoReativacao
from olist.api.rotas.stream import INTERVALO_KEEPALIVE_PADRAO_S, FonteEventos
from olist.api.rotas.titulares import ServicoEliminacao
from olist.nucleo.acoes import ServicoAcoes
from olist.nucleo.analise_humana import FilaAnaliseHumana
from olist.nucleo.cards import ServicoCards
from olist.nucleo.casos import ServicoCasos
from olist.nucleo.configuracao.console_admin import ServicoConsoleAdmin
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.rascunhos import ServicoRascunhos
from olist.nucleo.servico_reviews import ServicoReviews
from olist.observabilidade.log_estruturado import LogEstruturado, RegistroAutoria

CONTRATO_OPENAPI: Final = Path(__file__).resolve().parents[3] / "contratos" / "openapi.yaml"
CABECALHO_CORRELACAO: Final = "X-Correlacao"
EVENTO_ERRO: Final = "api_erro"
EVENTO_SUBIDA: Final = "api_subida"
Aplicacao = FastAPI  # a raiz de composição anota ``app_do_ambiente`` sem importar o FastAPI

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

    def __init__(
        self,
        app: ASGIApp,
        gerar_correlacao: Callable[[], str],
        autoria: RegistroAutoria | None = None,
    ) -> None:
        self.app = app
        self._gerar = gerar_correlacao
        self._autoria = autoria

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
        finally:
            # A correlação morre com a requisição: entrada gravada depois fica sem autoria.
            if self._autoria is not None:
                self._autoria.desvincular(correlacao)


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
    servico_mercado: ServicoMercado | None = None,
    servico_reativacao: ServicoReativacao | None = None,
    servico_chat: Mapping[str, ChatDoAgente] | None = None,
    servico_rascunhos: ServicoRascunhos | None = None,
    servico_casos: ServicoCasos | None = None,
    servico_reviews: ServicoReviews | None = None,
    servico_metricas: ServicoMetricas | None = None,
    servico_indicadores: ServicoIndicadores | None = None,
    servico_cards: ServicoCards | None = None,
    catalogo_categorias: CatalogoCategorias | None = None,
    servico_pdca: ServicoPdcaApi | None = None,
    configuracao: ConfiguracaoViva | None = None,
    console_admin: ServicoConsoleAdmin | None = None,
    fila_analise_humana: FilaAnaliseHumana | None = None,
    autoria: RegistroAutoria | None = None,
    intervalo_keepalive_s: float = INTERVALO_KEEPALIVE_PADRAO_S,
    relogio_monotonico: Callable[[], float] = time.monotonic,
) -> FastAPI:
    """Monta a aplicação. Levanta ``ErroConfiguracaoApp`` se o ambiente e o modo não combinam.

    ``sellers_demo`` são as Personas_Seller aceitas em ``X-Demo-Usuario``. As personas de
    ``fontes_contexto`` (lista de ``GET /v1/sellers``, tarefa 10.3) entram no mesmo conjunto,
    lidas uma vez na subida. Sem nenhuma das duas, só o Administrador simulado entra.
    ``fontes_contexto`` atende ``GET /v1/sellers`` e ``GET /v1/contexto``. Sem ele, as duas rotas
    respondem 500 ``ERRO_INTERNO``. ``GET /v1/sessao`` só lê a identidade e não depende de serviço.
    ``servico_cards`` atende ``GET /v1/cards`` e ``GET /v1/cards/{card_id}``, e
    ``catalogo_categorias`` atende ``GET /v1/categorias`` (FUM-1). Sem eles, as rotas respondem
    500 ``ERRO_INTERNO``.
    ``servico_eliminacao`` atende ``POST /v1/admin/titulares/{cliente_pseudo}/eliminacao``
    (tarefa 9.7). Sem ele, a rota responde 500 ``ERRO_INTERNO``.

    ``servico_amigao`` atende ``POST /v1/agentes/amigao/analises`` (tarefa 13.3): encaminha o evento
    ao Orquestrador e monta o Card. Sem ele, a rota responde 500 ``ERRO_INTERNO``.
    ``servico_mercado`` atende ``GET /v1/mercado/oportunidades`` e
    ``GET /v1/mercado/relatorio-semanal`` (tarefa 18.8). Sem ele, as duas rotas respondem 500
    ``ERRO_INTERNO``. ``servico_reativacao`` atende as três rotas ``/v1/reativacao/*`` (tarefa
    20.4), e sem ele elas respondem 500 ``ERRO_INTERNO``.
    ``servico_chat`` atende ``POST /v1/agentes/{agente}/chat`` (tarefa 14.3): o ``ChatAgente`` de
    cada agente que tem chat, por id. Agente sem entrada responde 404, e sem o mapa a rota responde
    500 ``ERRO_INTERNO``.
    ``servico_rascunhos`` atende ``POST /v1/reviews/casos/{id}/rascunhos`` (tarefa 16.4). Sem ele,
    a rota responde 500 ``ERRO_INTERNO``. A tarefa 17.4 o monta em ``app_do_ambiente``.
    ``servico_casos`` atende ``GET /v1/reviews/casos`` e ``GET /v1/reviews/casos/{id}`` (tarefa
    17.1). Sem ele, as duas rotas respondem 500 ``ERRO_INTERNO``. ``app_do_ambiente`` o monta na
    tarefa 17.4, junto com ``servico_rascunhos`` e ``servico_reviews``.
    ``servico_reviews`` é o conjunto do Reviews (casos, rascunhos, Fila de Análise Humana e a
    varredura diária por Data_Referencia, tarefa 17.4). Nenhuma rota o chama: o Agendador e o teste
    de integração usam ``app.state.servico_reviews.varrer_dia``.
    ``servico_metricas`` atende ``GET /v1/metricas`` e ``GET /v1/admin/orcamento-llm`` (tarefa
    21.2), só do Administrador. Sem ele, as duas rotas respondem 500 ``ERRO_INTERNO``.
    ``servico_indicadores`` atende ``GET /v1/indicadores`` (só Administrador) e ``GET /v1/inicio``
    (tarefa 21.3). Sem ele, as duas rotas respondem 500 ``ERRO_INTERNO``.
    ``configuracao`` é a Configuração viva: dela saem o limite de taxa (``rate_limit``, Req 47.6) e
    a rota ``PUT /v1/admin/agentes/{id}/config`` (interruptor ``ia_habilitada``, Req 47.7). Sem ela
    não há limite, o que a subida só aceita em ``demo`` e ``sandbox``: nos demais ambientes o
    limite nulo recusa a subida com ``ErroConfiguracaoApp``. A rota responde 500 ``ERRO_INTERNO``.
    ``configuracao`` também atende as rotas de configuração, configuração efetiva, versões e
    rollback de ``/v1/admin/agentes/{id}`` (tarefa 22.1). ``console_admin`` atende
    ``/v1/admin/perfis-llm`` e ``/v1/admin/modo-simulado`` (tarefa 22.1). Sem eles, as rotas
    respondem 500 ``ERRO_INTERNO``.
    ``fila_analise_humana`` atende ``GET /v1/analise-humana`` e
    ``POST /v1/analise-humana/{id}/decisao`` (tarefa 21.5). Sem ela, as duas rotas respondem 500
    ``ERRO_INTERNO``. ``autoria`` é o ``RegistroAutoria`` dado ao ``log``: sem ele nenhuma entrada
    tem autor, e ``GET /v1/log`` não mostra nada ao seller (falha fechada).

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
    app.state.servico_mercado = servico_mercado
    app.state.servico_reativacao = servico_reativacao
    app.state.servico_chat = servico_chat
    app.state.servico_rascunhos = servico_rascunhos
    app.state.servico_casos = servico_casos
    app.state.servico_reviews = servico_reviews
    app.state.servico_metricas = servico_metricas
    app.state.servico_indicadores = servico_indicadores
    app.state.servico_cards = servico_cards
    app.state.catalogo_categorias = catalogo_categorias
    app.state.servico_pdca = servico_pdca
    app.state.configuracao = configuracao
    app.state.console_admin = console_admin
    app.state.fila_analise_humana = fila_analise_humana
    app.state.autoria = autoria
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
    app.add_middleware(CorrelacaoMiddleware, gerar_correlacao=gerar_correlacao, autoria=autoria)

    app.include_router(contexto.router)
    app.include_router(titulares.router)
    app.include_router(stream.router)
    app.include_router(acoes.router)
    app.include_router(amigao.router)
    app.include_router(chat.router)
    app.include_router(reviews.router)
    app.include_router(mercado.router)
    app.include_router(reativacao.router)
    app.include_router(admin.router)
    app.include_router(log_rotas.router)
    app.include_router(analise_humana.router)
    app.include_router(metricas.router)
    app.include_router(indicadores.router)
    app.include_router(cards.router)
    app.include_router(categorias.router)
    app.include_router(pdca.router)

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


__all__ = [
    "CONTRATO_OPENAPI",
    "Aplicacao",
    "CorrelacaoMiddleware",
    "carregar_contrato",
    "correlacao_aleatoria",
    "criar_app",
]
