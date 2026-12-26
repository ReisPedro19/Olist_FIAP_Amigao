"""``POST /v1/admin/titulares/{cliente_pseudo}/eliminacao`` (tarefa 9.7; Req 47.4, 47.5, 47.11).

Só o Administrador chama. A rota não toca em dados: ela chama o ``ServicoEliminacao`` injetado
em ``criar_app``, e quem o implementa é ``dados.retencao.eliminar_titular``. A API não importa
``dados.retencao``: ``olist.composicao.montar_servico_eliminacao`` compõe o serviço real sobre o
Estado (ADR-006, ADR-007, ADR-008) e ``olist.composicao.app_do_ambiente`` o injeta.

O pseudônimo chega no caminho e não é repetido em lugar nenhum: nem na resposta, nem no
Log_Estruturado (que registra a rota como modelo ``{cliente_pseudo}``), nem nas mensagens de erro.
A resposta cita só as tabelas que existem na instalação. Repetir o pedido é seguro e devolve
200 com contagens zero. Não existe 404 para pseudônimo sem
registros, para não separar "nunca existiu" de "já eliminado".
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Annotated, Final, Protocol

from fastapi import APIRouter, Depends, Path, Request
from pydantic import BaseModel, ConfigDict, Field

from olist.api.autorizacao import exigir_administrador
from olist.api.erros import CodigoErro, ErroApi, correlacao_da
from olist.api.identidade import Principal

PADRAO_CLIENTE_PSEUDO: Final = r"^cp1_[0-9a-f]{32}$"
# Tabelas que a resposta pode citar. A resposta traz só as que o serviço anonimizou de fato:
# tabela sem DDL (hoje ``feedback``) não aparece, nem com zero.
TABELAS_ELIMINACAO: Final = (
    "caso_review",
    "grupo_reativacao",
    "reativacao_mensagem",
    "opt_out",
    "feedback",
    "log_estruturado",
)


class ResultadoEliminacaoTitular(Protocol):
    """O que o serviço devolve. ``dados.retencao.ResultadoEliminacao`` o satisfaz."""

    @property
    def data_referencia(self) -> date: ...

    @property
    def anonimizados(self) -> Mapping[str, int]: ...

    @property
    def total(self) -> int: ...


class ServicoEliminacao(Protocol):
    def __call__(
        self, *, cliente_pseudo: str, ator: str, correlacao: str
    ) -> ResultadoEliminacaoTitular: ...


class Anonimizados(BaseModel):
    model_config = ConfigDict(extra="forbid")

    caso_review: int | None = Field(default=None, ge=0)
    grupo_reativacao: int | None = Field(default=None, ge=0)
    reativacao_mensagem: int | None = Field(default=None, ge=0)
    opt_out: int | None = Field(default=None, ge=0)
    feedback: int | None = Field(default=None, ge=0)
    log_estruturado: int | None = Field(default=None, ge=0)


class EliminacaoTitular(BaseModel):
    """Esquema ``EliminacaoTitular`` do OpenAPI. Não repete o ``cliente_pseudo``."""

    model_config = ConfigDict(extra="forbid")

    data_referencia: date
    anonimizados: Anonimizados
    total: int = Field(ge=0)


router = APIRouter(prefix="/v1/admin/titulares", tags=["Console_Admin"])


@router.post(
    "/{cliente_pseudo}/eliminacao",
    operation_id="eliminar_titular",
    response_model=EliminacaoTitular,
    response_model_exclude_none=True,
    summary="Elimina os dados de um Titular",
)
async def eliminar_titular(
    cliente_pseudo: Annotated[str, Path(pattern=PADRAO_CLIENTE_PSEUDO)],
    request: Request,
    principal: Annotated[Principal, Depends(exigir_administrador)],
) -> EliminacaoTitular:
    servico: ServicoEliminacao | None = getattr(request.app.state, "servico_eliminacao", None)
    if servico is None:
        raise ErroApi(
            CodigoErro.ERRO_INTERNO,
            "Eliminação de Titular indisponível nesta instalação. "
            "Informe o código de correlação ao suporte.",
        )
    # Síncrono de propósito: roda no laço de eventos, então o armazém DuckDB, que tem um único
    # escritor (ADR-001), nunca é usado por duas threads. É operação rara e curta.
    resultado = servico(
        cliente_pseudo=cliente_pseudo,
        ator=principal.usuario_id,
        correlacao=correlacao_da(request),
    )
    contagens = {
        t: int(resultado.anonimizados[t]) for t in TABELAS_ELIMINACAO if t in resultado.anonimizados
    }
    return EliminacaoTitular(
        data_referencia=resultado.data_referencia,
        anonimizados=Anonimizados(**contagens),
        total=sum(contagens.values()),
    )
