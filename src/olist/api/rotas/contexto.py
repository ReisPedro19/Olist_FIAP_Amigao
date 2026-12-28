"""``GET /v1/sellers``, ``GET /v1/sessao`` e ``GET /v1/contexto`` (tarefa 10.3, FUM-1; Req 37.11,
37.3, 29.9, 36.7; ADR-004).

- ``/v1/sellers`` lista as Personas_Seller do seletor do cabeçalho. Qualquer identidade válida
  (seller ou Administrador) a lê (ADR-004, seção 4). Sem identidade, 401 ``NAO_AUTENTICADO``,
  como em toda rota do contrato (``contratos/openapi.yaml``).
- ``/v1/contexto?seller_id=`` devolve a Data_Referencia vigente, o Perfil_LLM ativo, o estado do
  Modo_Simulado, o modo de autenticação e o estado ``habilitado`` de cada agente. O seller só
  consulta o próprio ``seller_id`` (403 ``ACESSO_NEGADO`` nos demais casos). O Administrador
  consulta qualquer persona da lista, e um ``seller_id`` fora dela dá 404.
- ``/v1/sessao`` devolve a identidade que o servidor resolveu (``usuario_id``, papel,
  ``seller_id`` só do seller) e o modo de autenticação da subida. Não depende de serviço
  injetado: sem identidade, 401 como nas demais.
- A rota lê a configuração uma única vez por requisição (``vigente()``, Req 30.7), então o perfil
  e o estado dos agentes saem da mesma versão. O Perfil_LLM ativo é ``llm.perfil`` da
  Configuracao_Global. Um agente sem configuração conta como desabilitado.

A rota não lê dados nem relógio. Tudo chega por ``FontesDeContexto``, montada em ``criar_app``:
a lista de personas vem de uma porta (``FontePersonas``), porque a API só importa
``dados.repositorio`` (ADR-003) e a leitura de ``v_*`` é do ``engenheiro-dados``. A resposta não
tem nome de seller nem outro dado pessoal, e nenhum cálculo usa a data atual.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass
from datetime import date
from typing import Annotated, Final, Literal, Protocol

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from olist.api.autorizacao import exigir_acesso_seller
from olist.api.erros import CodigoErro, ErroApi
from olist.api.identidade import Papel, Principal, obter_principal
from olist.nucleo.configuracao.recarga import ConfiguracaoViva

AGENTES: Final = ("amigao", "reviews_alertas", "mercado", "reativacao")
Agente = Literal["amigao", "reviews_alertas", "mercado", "reativacao"]
# As 27 UFs de ``esquema_card/comum.json`` (AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI
# RJ RN RS RO RR SC SP SE TO). Um teste confere a lista contra o contrato.
Uf = Annotated[
    str,
    StringConstraints(pattern=r"^(A[CLPM]|BA|CE|DF|ES|GO|M[ATSG]|P[ARBEI]|R[JNSOR]|S[CPE]|TO)$"),
]


@dataclass(frozen=True)
class PersonaSeller:
    """Persona_Seller do seletor. Sem PII: o Dataset_Olist não tem nome de seller."""

    seller_id: str
    nome_exibicao: str
    uf: str
    assinante_olist_plus: bool


class FontePersonas(Protocol):
    """Lista curada de Personas_Seller, em ordem estável."""

    def listar(self) -> Sequence[PersonaSeller]: ...


class PersonasDaCarga:
    """``FontePersonas`` de produção: ``(seller_id, uf)`` da carga e o portão do Olist Plus, lidos
    uma vez na montagem. A carga não muda com o processo no ar (ADR-001). O ``nome_exibicao`` sai
    do próprio ``seller_id`` (o Dataset_Olist não tem nome de seller, então não há PII)."""

    def __init__(self, linhas: Iterable[tuple[str, str]], assinante: Callable[[str], bool]) -> None:
        self._personas = tuple(
            PersonaSeller(seller_id, f"Seller {seller_id[:8]} · {uf}", uf, assinante(seller_id))
            for seller_id, uf in linhas
        )

    def listar(self) -> Sequence[PersonaSeller]:
        return self._personas


@dataclass(frozen=True)
class FontesDeContexto:
    """O que as rotas de contexto consultam, sem acesso direto a dados ou ao relógio."""

    personas: FontePersonas
    configuracao: ConfiguracaoViva
    data_referencia: Callable[[], date]
    modo_simulado: Callable[[], bool]


class Persona(BaseModel):
    """Esquema ``Persona`` do OpenAPI."""

    model_config = ConfigDict(extra="forbid")

    seller_id: str = Field(min_length=1)
    nome_exibicao: str = Field(min_length=1)
    uf: Uf
    assinante_olist_plus: bool


class ListaPersonas(BaseModel):
    model_config = ConfigDict(extra="forbid")

    itens: list[Persona]


class Sessao(BaseModel):
    """Esquema ``Sessao`` do OpenAPI."""

    model_config = ConfigDict(extra="forbid")
    usuario_id: str = Field(min_length=1)
    papel: Papel
    seller_id: str | None
    modo_autenticacao: Literal["simulado", "oidc"]


class EstadoAgente(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agente: Agente
    habilitado: bool


class Contexto(BaseModel):
    """Esquema ``Contexto`` do OpenAPI."""

    model_config = ConfigDict(extra="forbid")

    seller_id: str = Field(min_length=1)
    data_referencia: date
    perfil_ativo: str = Field(min_length=1)
    modo_simulado: bool
    modo_autenticacao: Literal["simulado", "oidc"]
    agentes: list[EstadoAgente]


router = APIRouter(prefix="/v1", tags=["Contexto e sessão"])

_MENSAGEM_INDISPONIVEL: Final = (
    "Contexto indisponível nesta instalação. Informe o código de correlação ao suporte."
)
_MENSAGEM_PERSONA: Final = "Persona não encontrada."


def _fontes(request: Request) -> FontesDeContexto:
    fontes: FontesDeContexto | None = getattr(request.app.state, "contexto", None)
    if fontes is None:
        raise ErroApi(CodigoErro.ERRO_INTERNO, _MENSAGEM_INDISPONIVEL)
    return fontes


@router.get(
    "/sellers",
    operation_id="listar_sellers",
    response_model=ListaPersonas,
    summary="Lista as Personas_Seller",
)
async def listar_sellers(
    request: Request,
    _principal: Annotated[Principal, Depends(obter_principal)],
) -> ListaPersonas:
    personas = _fontes(request).personas.listar()
    return ListaPersonas(itens=[Persona(**asdict(p)) for p in personas])


@router.get(
    "/sessao",
    operation_id="obter_sessao",
    response_model=Sessao,
    summary="Identidade resolvida pelo servidor",
)
async def obter_sessao(
    request: Request,
    principal: Annotated[Principal, Depends(obter_principal)],
) -> Sessao:
    return Sessao(
        usuario_id=principal.usuario_id,
        papel=principal.papel,
        seller_id=principal.seller_id if principal.papel is Papel.SELLER else None,
        modo_autenticacao=request.app.state.auth_modo,
    )


@router.get(
    "/contexto",
    operation_id="obter_contexto",
    response_model=Contexto,
    summary="Contexto da persona",
)
async def obter_contexto(
    request: Request,
    principal: Annotated[Principal, Depends(obter_principal)],
    seller_id: Annotated[str, Query(min_length=1, max_length=128)],
) -> Contexto:
    exigir_acesso_seller(principal, seller_id)  # antes de qualquer consulta: não revela existência
    fontes = _fontes(request)
    if seller_id not in {p.seller_id for p in fontes.personas.listar()}:
        raise ErroApi(CodigoErro.RECURSO_NAO_ENCONTRADO, _MENSAGEM_PERSONA)
    vigente = fontes.configuracao.vigente()  # uma leitura só: perfil e agentes da mesma versão
    perfil = vigente.efetiva("global").valores.get("llm", {}).get("perfil")
    if not isinstance(perfil, str) or not perfil:
        raise ErroApi(CodigoErro.ERRO_INTERNO, _MENSAGEM_INDISPONIVEL)
    return Contexto(
        seller_id=seller_id,
        data_referencia=fontes.data_referencia(),
        perfil_ativo=perfil,
        modo_simulado=fontes.modo_simulado(),
        modo_autenticacao=request.app.state.auth_modo,
        agentes=[EstadoAgente(agente=a, habilitado=vigente.esta_habilitado(a)) for a in AGENTES],
    )
