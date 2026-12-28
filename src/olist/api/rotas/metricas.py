"""``GET /v1/metricas`` e ``GET /v1/admin/orcamento-llm`` (tarefa 21.2; Req 34.7, 34.8, 22.3).

Decisões em ``docs/decisoes/metricas-llm.md``.

- **Só o Administrador (Decisão B).** O ``AutorizacaoAdminMiddleware`` nega o seller antes do
  roteamento nos prefixos ``/v1/metricas`` e ``/v1/admin``, e ``exigir_administrador`` repete a
  regra em cada rota. Sem identidade, 401 ``NAO_AUTENTICADO``.
- **Só agregados.** A resposta tem contagens, taxas, tokens, custo e latência por agente e por
  Perfil_LLM. Nenhum ``cliente_pseudo``, ``seller_id``, ``card_id``, prompt ou texto de resposta.
- **Números do SQL.** As linhas vêm de ``v_metricas_agente`` (21.1) e ``v_metricas_llm`` (21.2),
  e o orçamento do ``OrcamentoLLM``. Esta rota só escolhe as linhas do mês e as põe na forma do
  contrato. A única conta aqui é o arredondamento de ``consumo_pct`` a uma casa.
- **Data_Referencia.** ``periodo`` (``AAAA-MM``) escolhe o mês. Sem ele vale o mês da
  Data_Referencia. Nada lê a data atual. Sem Data_Referencia a resposta de métricas tem
  ``periodo`` nulo e lista vazia, e o orçamento tem consumo zero.

As fontes chegam por ``ServicoMetricas``, montado na raiz de composição. A rota não importa
``dados.metricas_*`` nem ``llm`` (ADR-003): as linhas são lidas pela forma (``Protocol``).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Any, Final, Protocol

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from olist.api.autorizacao import exigir_administrador
from olist.api.erros import CodigoErro, ErroApi
from olist.api.identidade import Principal
from olist.api.rotas.contexto import AGENTES, Agente

MENSAGEM_INDISPONIVEL: Final = (
    "Métricas indisponíveis nesta instalação. Informe o código de correlação ao suporte."
)
MENSAGEM_SEM_ORCAMENTO: Final = "Nenhum Orcamento_LLM configurado para o agente."
MOTIVO_SEM_BASE: Final = "sem_base"
GRUPOS_REATIVACAO: Final = ("tratamento", "controle")
DESFECHOS_REATIVACAO: Final = ("entrega", "clique", "compra", "opt_out")
PADRAO_PERIODO: Final = r"^\d{4}-(0[1-9]|1[0-2])$"


class LinhaMetricaAgente(Protocol):
    """Forma de uma linha de ``v_metricas_agente`` (``dados.metricas_agente.LinhaMetrica``)."""

    @property
    def agente(self) -> str: ...
    @property
    def mes(self) -> date: ...
    @property
    def periodo(self) -> str | None: ...
    @property
    def grupo(self) -> str | None: ...
    @property
    def metrica(self) -> str: ...
    @property
    def numerador(self) -> int | None: ...
    @property
    def valor(self) -> float | None: ...
    @property
    def motivo(self) -> str | None: ...


class LinhaMetricaLlm(Protocol):
    """Forma de uma linha de ``v_metricas_llm`` (``dados.metricas_llm.LinhaMetricaLLM``)."""

    @property
    def agente(self) -> str: ...
    @property
    def mes(self) -> date: ...
    @property
    def perfil(self) -> str: ...
    @property
    def tokens(self) -> int: ...
    @property
    def custo_estimado(self) -> float: ...
    @property
    def taxa_fallback(self) -> float: ...
    @property
    def latencia_media_ms(self) -> float: ...


class EstadoOrcamentoLido(Protocol):
    """Forma de ``llm.orcamento.EstadoOrcamento``."""

    @property
    def agente(self) -> str: ...
    @property
    def unidade(self) -> str: ...
    @property
    def limite(self) -> float: ...
    @property
    def periodo(self) -> str: ...
    @property
    def consumo(self) -> float: ...
    @property
    def consumo_pct(self) -> float: ...
    @property
    def alerta_pct(self) -> int: ...
    @property
    def alerta(self) -> bool: ...


@dataclass(frozen=True)
class ServicoMetricas:
    """Fontes das duas rotas. Cada função roda numa thread do servidor (pode ler o DuckDB)."""

    data_referencia: Callable[[], date | None]
    metricas_agente: Callable[[date], Sequence[LinhaMetricaAgente]]
    metricas_llm: Callable[[date], Sequence[LinhaMetricaLlm]]
    orcamentos: Callable[[date | None], Sequence[EstadoOrcamentoLido]]


router = APIRouter(prefix="/v1")


def _servico(request: Request) -> ServicoMetricas:
    servico: ServicoMetricas | None = getattr(request.app.state, "servico_metricas", None)
    if servico is None:
        raise ErroApi(CodigoErro.ERRO_INTERNO, MENSAGEM_INDISPONIVEL)
    return servico


# --------------------------------------------------------------------------- montagem
def _taxa(linha: LinhaMetricaAgente | None) -> dict[str, Any]:
    if linha is None:
        return {"valor": None, "motivo": MOTIVO_SEM_BASE}
    return {"valor": linha.valor, "motivo": linha.motivo}


def _contagem(linha: LinhaMetricaAgente | None) -> int:
    return 0 if linha is None or linha.numerador is None else int(linha.numerador)


def _periodo_da_reativacao(linhas: Iterable[LinhaMetricaAgente]) -> str | None:
    """Período de medição do mês com mais clientes atribuídos (MA-P14). Empate: o menor texto."""
    clientes: dict[str, int] = {}
    for linha in linhas:
        if linha.metrica == "clientes" and linha.periodo is not None:
            clientes[linha.periodo] = clientes.get(linha.periodo, 0) + _contagem(linha)
    if not clientes:
        return None
    return min(clientes, key=lambda p: (-clientes[p], p))


def _reativacao(linhas: Sequence[LinhaMetricaAgente]) -> dict[str, Any]:
    periodo = _periodo_da_reativacao(linhas)
    do_periodo = {(m.grupo, m.metrica): m for m in linhas if m.periodo == periodo}
    resultado: dict[str, Any] = {
        grupo: {d: _taxa(do_periodo.get((grupo, d))) for d in DESFECHOS_REATIVACAO}
        for grupo in GRUPOS_REATIVACAO
    }
    ganho = do_periodo.get((None, "ganho_incremental"))
    resultado["ganho_incremental"] = None if ganho is None else ganho.valor
    return resultado


def _llm(linhas: Iterable[LinhaMetricaLlm]) -> list[dict[str, Any]]:
    return [
        {
            "perfil": linha.perfil,
            "tokens": int(linha.tokens),
            "custo_estimado": float(linha.custo_estimado),
            "taxa_fallback": {"valor": float(linha.taxa_fallback), "motivo": None},
            "latencia_media_ms": float(linha.latencia_media_ms),
        }
        for linha in sorted(linhas, key=lambda m: m.perfil)
    ]


def metricas_do_agente(
    agente: str,
    linhas: Sequence[LinhaMetricaAgente],
    linhas_llm: Sequence[LinhaMetricaLlm],
) -> dict[str, Any]:
    """``MetricasAgente`` do contrato a partir das linhas do agente num mês."""
    gerais = {m.metrica: m for m in linhas if m.periodo is None and m.grupo is None}
    return {
        "agente": agente,
        "confianca": {
            "alta": _contagem(gerais.get("confianca_alta")),
            "media": _contagem(gerais.get("confianca_media")),
            "baixa": _contagem(gerais.get("confianca_baixa")),
            "dados_insuficientes": _taxa(gerais.get("dados_insuficientes")),
        },
        "precisao": _taxa(gerais.get("precisao")),
        "adocao": _taxa(gerais.get("adocao")),
        "escalonamento": (
            _taxa(gerais.get("escalonamento")) if agente == "reviews_alertas" else None
        ),
        "reativacao": _reativacao(linhas) if agente == "reativacao" else None,
        "llm": _llm(linhas_llm),
    }


def montar_metricas(
    mes: date,
    agentes: Sequence[str],
    linhas: Iterable[LinhaMetricaAgente],
    linhas_llm: Iterable[LinhaMetricaLlm],
) -> dict[str, Any]:
    """Corpo de ``Metricas``: um item por agente de ``agentes``, na ordem dada, só do ``mes``."""
    do_mes = [m for m in linhas if m.mes == mes]
    llm_do_mes = [m for m in linhas_llm if m.mes == mes]
    return {
        "periodo": f"{mes.year:04d}-{mes.month:02d}",
        "agentes": [
            metricas_do_agente(
                agente,
                [m for m in do_mes if m.agente == agente],
                [m for m in llm_do_mes if m.agente == agente],
            )
            for agente in agentes
        ],
    }


def montar_orcamento(estados: Sequence[EstadoOrcamentoLido]) -> dict[str, Any]:
    """Corpo de ``OrcamentoLlm``: o agente em alerta com maior consumo relativo; sem alerta, o de
    maior consumo relativo. Empate pelo id do agente."""
    escolhido = min(estados, key=lambda e: (not e.alerta, -e.consumo / e.limite, e.agente))
    return {
        "agente": escolhido.agente,
        "unidade": escolhido.unidade,
        "limite": escolhido.limite,
        "periodo": escolhido.periodo,
        "consumo": escolhido.consumo,
        "consumo_pct": round(escolhido.consumo_pct, 1),
        "alerta_pct": escolhido.alerta_pct,
        "alerta": escolhido.alerta,
    }


def _mes(periodo: str | None, dia: date) -> date:
    if periodo is None:
        return dia.replace(day=1)
    ano, mes = periodo.split("-")
    return date(int(ano), int(mes), 1)


# --------------------------------------------------------------------------- rotas
PeriodoConsulta = Annotated[str | None, Query(pattern=PADRAO_PERIODO)]


@router.get(
    "/metricas",
    operation_id="consultar_metricas",
    response_model=None,
    summary="Métricas por agente",
    tags=["Log, métricas e indicadores"],
)
async def consultar_metricas(
    request: Request,
    _principal: Annotated[Principal, Depends(exigir_administrador)],
    agente: Agente | None = None,
    periodo: PeriodoConsulta = None,
) -> JSONResponse:
    servico = _servico(request)
    dia = await run_in_threadpool(servico.data_referencia)
    if dia is None:
        return JSONResponse({"periodo": None, "agentes": []})
    linhas = await run_in_threadpool(servico.metricas_agente, dia)
    linhas_llm = await run_in_threadpool(servico.metricas_llm, dia)
    agentes = AGENTES if agente is None else (agente,)
    return JSONResponse(montar_metricas(_mes(periodo, dia), agentes, linhas, linhas_llm))


@router.get(
    "/admin/orcamento-llm",
    operation_id="consultar_orcamento_llm",
    response_model=None,
    summary="Consumo do Orcamento_LLM",
    tags=["Console_Admin"],
)
async def consultar_orcamento_llm(
    request: Request,
    _principal: Annotated[Principal, Depends(exigir_administrador)],
    agente: Agente | None = None,
) -> JSONResponse:
    servico = _servico(request)
    dia = await run_in_threadpool(servico.data_referencia)
    estados = [
        e
        for e in await run_in_threadpool(servico.orcamentos, dia)
        if agente is None or e.agente == agente
    ]
    if not estados:
        raise ErroApi(CodigoErro.RECURSO_NAO_ENCONTRADO, MENSAGEM_SEM_ORCAMENTO)
    return JSONResponse(montar_orcamento(estados))


__all__ = [
    "EstadoOrcamentoLido",
    "LinhaMetricaAgente",
    "LinhaMetricaLlm",
    "ServicoMetricas",
    "montar_metricas",
    "montar_orcamento",
    "router",
]
