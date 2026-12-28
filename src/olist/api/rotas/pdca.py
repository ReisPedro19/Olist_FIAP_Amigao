"""``GET`` e ``POST /v1/admin/pdca``: checkpoint PDCA mensal (tarefa 21.4; Req 22.4, 22.12, 7.8,
20.8, com 22.5, 23.2 e 25.7). Decisões em ``docs/decisoes/pdca-checkpoint.md``.

- **Só o Administrador.** O ``AutorizacaoAdminMiddleware`` nega o seller antes do roteamento no
  prefixo ``/v1/admin``, e ``exigir_administrador`` repete a regra em cada rota.
- **Abertura na leitura.** ``GET`` abre, antes de listar, o checkpoint devido na Data_Referencia
  vigente se ele ainda não existe (``ServicoPdca.garantir``, idempotente). Sem Data_Referencia, só
  lista. A lista vem do mês mais recente ao mais antigo.
- **Registro.** ``POST`` grava as decisões Plan, Do, Check e Act e a revisão dos
  Parametros_Calibraveis, e fecha com ``fechar``. A rota não muda configuração: ``alterado`` é a
  proposta aprovada, aplicada pelo Administrador em ``PUT /v1/admin/agentes/{id}/config``, e o
  fechamento confere que a configuração vigente já tem o novo valor. Checkpoint inexistente é 404.
  Pedido recusado pelo serviço é 422 ``CONFIG_INVALIDA`` com um detalhe por campo e motivo, sem o
  valor recebido, e nada é gravado.
- **Retrato.** ``montar_retrato`` é a ``FonteRetrato`` que a raiz de composição entrega ao serviço:
  grava o snapshot dos indicadores do mês (``registrar_snapshot``, IN-P13) e junta as métricas por
  agente, o resumo do viés de concentração do Mercado e os caminhos de sinais autorizados. Só
  agregados.

Nada lê a data atual. A Data_Referencia vem de ``ServicoPdcaApi.data_referencia``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Any, Final, Literal

from fastapi import APIRouter, Body, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
    field_validator,
)
from starlette.concurrency import run_in_threadpool

from olist.api.autorizacao import exigir_administrador
from olist.api.erros import CodigoErro, ErroApi, correlacao_da
from olist.api.identidade import Principal
from olist.api.rotas.contexto import AGENTES
from olist.api.rotas.indicadores import LinhaIndicadorLida, montar_indicadores
from olist.api.rotas.metricas import ServicoMetricas, montar_metricas
from olist.observabilidade.log_estruturado import EntradaLog
from olist.observabilidade.pdca import (
    CheckpointInexistente,
    ErroPdca,
    PedidoRevisao,
    ServicoPdca,
    periodo,
    resumo_vies_concentracao,
)

MENSAGEM_INDISPONIVEL: Final = (
    "Checkpoint PDCA indisponível nesta instalação. Informe o código de correlação ao suporte."
)
MENSAGEM_NAO_ENCONTRADO: Final = "Checkpoint PDCA não encontrado."
MENSAGEM_RECUSADO: Final = "Registro do checkpoint recusado. Nada foi gravado."
#: ``maxLength`` de cada fase em ``PdcaRegistro.decisoes`` no OpenAPI.
MAXIMO_FASE: Final = 2000
PADRAO_NOME: Final = r"^(global|amigao|reviews_alertas|mercado|reativacao)(\.[a-z][a-z0-9_]*)+$"

#: Valor de um Parametro_Calibravel (``ValorParametroCalibravel``): nunca objeto.
ValorParametro = (
    StrictInt
    | StrictFloat
    | StrictBool
    | StrictStr
    | list[StrictStr | StrictInt | StrictFloat]
    | None
)


@dataclass(frozen=True)
class ServicoPdcaApi:
    """O serviço do checkpoint e a Data_Referencia vigente (lida a cada pedido)."""

    data_referencia: Callable[[], date | None]
    pdca: ServicoPdca


class DecisoesPdca(BaseModel):
    """Fase ausente não muda o registro anterior. ``null`` explícito é erro de forma: no contrato
    cada fase é texto."""

    model_config = ConfigDict(extra="forbid")

    plan: StrictStr | None = Field(default=None, max_length=MAXIMO_FASE)
    do: StrictStr | None = Field(default=None, max_length=MAXIMO_FASE)
    check: StrictStr | None = Field(default=None, max_length=MAXIMO_FASE)
    act: StrictStr | None = Field(default=None, max_length=MAXIMO_FASE)

    @field_validator("plan", "do", "check", "act", mode="before")
    @classmethod
    def _sem_nulo(cls, valor: Any) -> Any:
        if valor is None:
            raise ValueError("a fase é texto")
        return valor


class RevisaoPedida(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nome: StrictStr = Field(pattern=PADRAO_NOME)
    decisao: Literal["mantido", "alterado"]
    novo_valor: ValorParametro = None


class PdcaRegistro(BaseModel):
    """Esquema ``PdcaRegistro`` do OpenAPI. ``StrictBool``: ``"true"`` em ``fechar`` é erro de
    forma (400)."""

    model_config = ConfigDict(extra="forbid")

    checkpoint_id: StrictStr = Field(min_length=1)
    decisoes: DecisoesPdca | None = None
    parametros_calibraveis: list[RevisaoPedida] = Field(default_factory=list)
    fechar: StrictBool = False


router = APIRouter(prefix="/v1/admin", tags=["Console_Admin"])
Administrador = Annotated[Principal, Depends(exigir_administrador)]


def _servico(request: Request) -> ServicoPdcaApi:
    servico: ServicoPdcaApi | None = getattr(request.app.state, "servico_pdca", None)
    if servico is None:
        raise ErroApi(CodigoErro.ERRO_INTERNO, MENSAGEM_INDISPONIVEL)
    return servico


# --------------------------------------------------------------------------- retrato


def montar_retrato(
    mes: date,
    corte: date,
    *,
    indicadores: Callable[[date, date], Sequence[LinhaIndicadorLida]],
    metricas: ServicoMetricas,
    entradas_log: Callable[[], Iterable[EntradaLog]],
    caminhos_sinais: Sequence[str],
) -> dict[str, Any]:
    """Retrato do mês fechado (22.4, 23.2, 25.7, 20.8). ``indicadores(corte, mes)`` grava e
    devolve o snapshot do mês. As métricas são as de ``GET /v1/metricas`` do mesmo mês."""
    linhas = indicadores(corte, mes)
    corpo_metricas = montar_metricas(
        mes, AGENTES, metricas.metricas_agente(corte), metricas.metricas_llm(corte)
    )
    return {
        "indicadores": montar_indicadores(periodo(mes), linhas)["itens"],
        "metricas": corpo_metricas["agentes"],
        "vies_concentracao": resumo_vies_concentracao(entradas_log(), mes),
        "caminhos_sinais": list(caminhos_sinais),
    }


# --------------------------------------------------------------------------- rotas


@router.get(
    "/pdca",
    operation_id="listar_pdca",
    response_model=None,
    summary="Checkpoints PDCA",
)
async def listar_pdca(request: Request, _principal: Administrador) -> JSONResponse:
    servico = _servico(request)
    correlacao = correlacao_da(request)

    def ler() -> list[dict[str, Any]]:
        dia = servico.data_referencia()
        if dia is not None:
            servico.pdca.garantir(dia, correlacao=correlacao)
        return [c.como_contrato() for c in servico.pdca.listar()]

    return JSONResponse({"itens": await run_in_threadpool(ler)})


@router.post(
    "/pdca",
    operation_id="registrar_pdca",
    response_model=None,
    summary="Registra decisões do checkpoint",
)
async def registrar_pdca(
    request: Request,
    principal: Administrador,
    corpo: Annotated[PdcaRegistro, Body()],
) -> JSONResponse:
    servico = _servico(request)
    correlacao = correlacao_da(request)
    decisoes = {} if corpo.decisoes is None else corpo.decisoes.model_dump(exclude_none=True)
    revisoes = [
        PedidoRevisao(r.nome, r.decisao, r.novo_valor) for r in corpo.parametros_calibraveis
    ]

    def gravar() -> dict[str, Any]:
        return servico.pdca.registrar(
            corpo.checkpoint_id,
            responsavel=principal.usuario_id,
            data_referencia=servico.data_referencia(),
            correlacao=correlacao,
            decisoes=decisoes,
            revisoes=revisoes,
            fechar=corpo.fechar,
        ).como_contrato()

    try:
        resposta = await run_in_threadpool(gravar)
    except CheckpointInexistente:
        raise ErroApi(CodigoErro.RECURSO_NAO_ENCONTRADO, MENSAGEM_NAO_ENCONTRADO) from None
    except ErroPdca as erro:
        detalhes = [{"campo": c, "motivo": m} for c, m in erro.violacoes]
        raise ErroApi(CodigoErro.CONFIG_INVALIDA, MENSAGEM_RECUSADO, detalhes=detalhes) from None
    return JSONResponse(resposta)


__all__ = ["PdcaRegistro", "ServicoPdcaApi", "montar_retrato", "router"]
