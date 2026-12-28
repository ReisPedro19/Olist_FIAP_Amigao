"""API administrativa do Console_Admin (tarefas 10.9 e 22.1; Req 44.10 a 44.12, 30.9, 29.11, 36.4).

Rotas (``contratos/openapi.yaml``, tag ``Console_Admin``):

- ``GET`` e ``PUT /v1/admin/agentes/{id}/config``: Configuracao_Agente ativa e alteração, que
  também liga e desliga o agente (``habilitado``, Req 44.4) e o interruptor ``ia_habilitada``
  da Global (Req 47.7, tarefa 10.9);
- ``GET /v1/admin/agentes/{id}/config/efetiva``: cada campo resolvido com a origem (Req 29.11);
- ``GET /v1/admin/agentes/{id}/versoes`` e ``POST .../rollback``: histórico com diff e rollback
  como versão nova (Req 30.9);
- ``GET`` e ``POST /v1/admin/perfis-llm``, ``PUT /v1/admin/perfis-llm/{id}`` e
  ``POST .../testar``: Perfis_LLM com nome e presença do segredo e teste de conexão (Req 44.3);
- ``PUT /v1/admin/modo-simulado``: Modo_Simulado por Recarga_Quente (Req 36.4, 44.5).

Regras comuns:

- **Só o Administrador (Req 44.9, 44.11).** O ``AutorizacaoAdminMiddleware`` (10.6) nega o seller
  antes do roteamento e grava a tentativa. A dependência ``exigir_administrador`` repete a regra
  em cada rota.
- **Validação (Req 44.12).** Erro de forma do corpo é 400 ``REQUISICAO_INVALIDA``. Conteúdo
  reprovado pelo Serviço de Configuração é 422 ``CONFIG_INVALIDA`` (ou ``LLM_NAO_PERMITIDO``) com
  campo e motivo, nunca o valor recebido, e a versão ativa continua a mesma (Req 30.4).
- **Nenhum segredo (Req 32.5, 32.7, 44.10).** Respostas e log trazem só o nome do segredo
  (``segredo_ref``), a presença e o ``hash`` da versão. Conteúdo, diff e valores do log passam
  por ``omitir_segredos``.
- **Registro (Req 44.10).** Toda versão nova grava ``config_alterada`` com o responsável e o
  campo, o valor anterior e o novo de cada mudança. A Global também grava
  ``ia_habilitada_alterada`` quando o interruptor muda. A ativação de perfil grava
  ``perfil_llm_ativacao_alterada`` e o teste grava ``perfil_llm_testado``, com o Modo_Simulado
  vigente nos detalhes.
- **Rede fora do laço de eventos.** Cadastrar, editar e testar perfil podem abrir conexão com o
  Provedor_LLM (até o timeout do transporte). O Serviço do Console é síncrono e roda em thread
  (``run_in_threadpool``), como nas rotas de ações e do Amigão.
- **Idempotência.** Conteúdo igual ao ativo não cria versão nem registro. Rollback para uma versão
  de conteúdo igual ao ativo devolve a versão ativa. Cadastrar de novo o mesmo perfil devolve o
  existente.

Nenhum cálculo usa a data atual. O ``ts`` das versões e do teste vem do relógio injetado.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Final

from fastapi import APIRouter, Body, Depends, Path, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt

from olist.api.autorizacao import exigir_administrador
from olist.api.erros import CodigoErro, ErroApi, correlacao_da
from olist.api.identidade import Principal
from olist.nucleo.configuracao.auditoria import (
    diff_sem_segredos,
    registrar_alteracao,
    valor_sem_segredo,
)
from olist.nucleo.configuracao.console_admin import (
    AlteracaoPerfil,
    PerfilIndisponivel,
    ResultadoTeste,
    ServicoConsoleAdmin,
    VisaoPerfil,
)
from olist.nucleo.configuracao.heranca import ID_GLOBAL
from olist.nucleo.configuracao.modelos import (
    ErroConfiguracao,
    ia_habilitada_do_global,
    modo_simulado_do_global,
)
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import ID_PERFIS, VersaoConfiguracao
from olist.observabilidade.log_estruturado import LogEstruturado, omitir_segredos

EVENTO_INTERRUPTOR: Final = "ia_habilitada_alterada"
ACAO_INTERRUPTOR: Final = "alterar_ia_habilitada"
EVENTO_ATIVACAO_PERFIL: Final = "perfil_llm_ativacao_alterada"
EVENTO_TESTE_PERFIL: Final = "perfil_llm_testado"
MOTIVO_LLM_NAO_PERMITIDO: Final = "llm_nao_permitido"
_MENSAGEM_INDISPONIVEL: Final = (
    "Configuração indisponível nesta instalação. Informe o código de correlação ao suporte."
)
_MENSAGEM_NAO_ENCONTRADO: Final = "Configuração não encontrada."
_MENSAGEM_VERSAO_NAO_ENCONTRADA: Final = "Versão de configuração não encontrada."
_MENSAGEM_PERFIL_NAO_ENCONTRADO: Final = "Perfil de LLM não encontrado."
_MENSAGEM_REJEITADA: Final = "Configuração rejeitada. A versão ativa foi mantida."


# --------------------------------------------------------------------------- modelos


class ConfigVersao(BaseModel):
    """Esquema ``ConfigVersao`` do OpenAPI."""

    model_config = ConfigDict(extra="forbid")

    agente_id: str = Field(min_length=1)
    versao: int = Field(ge=1)
    ts: datetime
    responsavel: str = Field(min_length=1)
    conteudo: dict[str, Any]


class CampoEfetivoModelo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    caminho: str = Field(min_length=1)
    valor: Any
    origem: str


class ConfigEfetiva(BaseModel):
    """Esquema ``ConfigEfetiva`` do OpenAPI (Req 29.11)."""

    model_config = ConfigDict(extra="forbid")

    agente_id: str = Field(min_length=1)
    versao: int = Field(ge=1)
    campos: list[CampoEfetivoModelo]


class DiferencaModelo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    caminho: str = Field(min_length=1)
    anterior: Any
    novo: Any


class VersaoConfig(BaseModel):
    """Esquema ``VersaoConfig`` do OpenAPI: uma versão do item com o diff da anterior."""

    model_config = ConfigDict(extra="forbid")

    versao: int = Field(ge=1)
    ts: datetime
    responsavel: str = Field(min_length=1)
    hash: str = Field(min_length=1)
    diff: list[DiferencaModelo]


class HistoricoVersoes(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agente_id: str = Field(min_length=1)
    versoes: list[VersaoConfig]


class PedidoRollback(BaseModel):
    """Corpo de ``POST .../rollback``. ``StrictInt``: ``"10"`` e ``10.0`` são erro de forma."""

    model_config = ConfigDict(extra="forbid")

    versao: StrictInt = Field(ge=1)


class ModoSimulado(BaseModel):
    """Corpo e resposta de ``PUT /v1/admin/modo-simulado``."""

    model_config = ConfigDict(extra="forbid")

    modo_simulado: StrictBool


class PerfilLlmEntrada(BaseModel):
    """Esquema ``PerfilLlmEntrada``. Só a forma: provedor, região, formato do segredo e chave de
    API no valor são do Serviço de Configuração (422 com campo e motivo, Req 31.7, 32.3, 47.8)."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    provedor: str = Field(min_length=1)
    modelo: str | None = None
    endpoint: str | None = None
    segredo_ref: str | None = None
    local: StrictBool
    regiao_processamento: str | None = None
    parametros: dict[str, Any] | None = None
    ativo: StrictBool = False


class ResultadoTesteModelo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: bool
    latencia_ms: int | None = Field(ge=0)
    motivo: str | None
    ts: datetime


class PerfilLlm(BaseModel):
    """Esquema ``PerfilLlm``: nome e presença do segredo, nunca o valor (Req 32.7)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    provedor: str
    modelo: str | None
    endpoint: str | None
    segredo_ref: str | None
    segredo_presente: bool
    local: bool
    regiao_processamento: str | None
    transferencia_internacional: bool
    parametros: dict[str, Any]
    ativo: bool
    disponibilidade: str
    ultimo_teste: ResultadoTesteModelo | None


class ListaPerfis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    itens: list[PerfilLlm]


router = APIRouter(prefix="/v1/admin", tags=["Console_Admin"])
IdConfig = Annotated[str, Path(alias="id", min_length=1)]
IdPerfil = Annotated[str, Path(alias="id", min_length=1)]
Administrador = Annotated[Principal, Depends(exigir_administrador)]


# --------------------------------------------------------------------------- apoio


def registrar_mudanca_do_interruptor(
    *,
    log: LogEstruturado,
    configuracao: ConfiguracaoViva,
    versao: VersaoConfiguracao,
    ator: str,
    correlacao: str,
) -> bool:
    """Registra no log a mudança de ``ia_habilitada`` trazida pela ``versao`` da Global.

    Compara o valor efetivo da versão com o da versão imediatamente anterior da configuração, que
    é a que ela substituiu. Devolve verdadeiro se o interruptor mudou e o registro foi gravado.
    """
    if versao.agente_id != ID_GLOBAL:
        return False
    anterior_conjunto = configuracao.versoes.conjunto_em(versao.versao - 1)
    anterior = (
        True if anterior_conjunto is None else ia_habilitada_do_global(anterior_conjunto.global_)
    )
    novo = ia_habilitada_do_global(versao.conteudo)
    if anterior == novo:
        return False
    log.registrar(
        correlacao=correlacao,
        evento=EVENTO_INTERRUPTOR,
        versao_config=versao.versao,
        acao=ACAO_INTERRUPTOR,
        resultado={"ia_habilitada": novo},
        detalhes={
            "ator": ator,
            "valor_anterior": anterior,
            "valor_novo": novo,
            "versao_criada": versao.versao,
        },
    )
    return True


def _erro_de_configuracao(erro: ErroConfiguracao) -> ErroApi:
    detalhes = [{"campo": v.campo, "motivo": v.motivo} for v in erro.violacoes]
    llm = any(v.motivo == MOTIVO_LLM_NAO_PERMITIDO for v in erro.violacoes)
    codigo = CodigoErro.LLM_NAO_PERMITIDO if llm else CodigoErro.CONFIG_INVALIDA
    return ErroApi(codigo, _MENSAGEM_REJEITADA, detalhes=detalhes)


def _erro_perfil_indisponivel(erro: PerfilIndisponivel) -> ErroApi:
    # O nome do segredo não é segredo (Req 32.6, 32.7) e já passou pelo formato do contrato.
    return ErroApi(
        CodigoErro.PERFIL_INDISPONIVEL,
        f"O perfil está indisponível porque o segredo {erro.segredo_ref} não foi encontrado.",
        detalhes=[{"campo": "segredo_ref", "motivo": "segredo_ausente"}],
    )


def _configuracao(request: Request) -> ConfiguracaoViva:
    configuracao: ConfiguracaoViva | None = getattr(request.app.state, "configuracao", None)
    if configuracao is None:
        raise ErroApi(CodigoErro.ERRO_INTERNO, _MENSAGEM_INDISPONIVEL)
    return configuracao


def _console(request: Request) -> ServicoConsoleAdmin:
    servico: ServicoConsoleAdmin | None = getattr(request.app.state, "console_admin", None)
    if servico is None:
        raise ErroApi(CodigoErro.ERRO_INTERNO, _MENSAGEM_INDISPONIVEL)
    return servico


def _log(request: Request) -> LogEstruturado:
    log: LogEstruturado = request.app.state.log
    return log


def _linha_ativa(configuracao: ConfiguracaoViva, agente_id: str) -> VersaoConfiguracao:
    """Linha vigente de ``global`` ou de um agente. ``perfis`` e subagente dão 404: os perfis têm
    rotas próprias e o subagente é editado dentro do documento do agente (``subagentes``)."""
    if agente_id == ID_PERFIS:
        raise ErroApi(CodigoErro.RECURSO_NAO_ENCONTRADO, _MENSAGEM_NAO_ENCONTRADO)
    try:
        return configuracao.versoes.linha_ativa(agente_id, configuracao.vigente().versao)
    except KeyError:
        raise ErroApi(CodigoErro.RECURSO_NAO_ENCONTRADO, _MENSAGEM_NAO_ENCONTRADO) from None


def _config_versao(versao: VersaoConfiguracao) -> ConfigVersao:
    return ConfigVersao(
        agente_id=versao.agente_id,
        versao=versao.versao,
        ts=versao.ts,
        responsavel=versao.responsavel,
        conteudo=omitir_segredos(versao.conteudo),
    )


def _registrar_versao_nova(
    request: Request,
    *,
    configuracao: ConfiguracaoViva,
    versao: VersaoConfiguracao,
    ator: str,
    origem: str,
    rollback_de: int | None = None,
) -> None:
    """``config_alterada`` (Req 44.10) e, na Global, ``ia_habilitada_alterada`` (Req 47.7).

    O valor anterior é o do mesmo item na versão que a nova substituiu, lido depois da gravação:
    assim uma escrita concorrente entre a leitura e a gravação não distorce o diff.
    """
    log, correlacao = _log(request), correlacao_da(request)
    try:
        anterior = configuracao.versoes.linha_ativa(versao.agente_id, versao.versao - 1).conteudo
    except KeyError:  # item sem versão anterior: todo campo é novo
        anterior = {}
    registrar_alteracao(
        log,
        correlacao=correlacao,
        ator=ator,
        versao=versao,
        anterior=anterior,
        origem=origem,
        rollback_de=rollback_de,
    )
    registrar_mudanca_do_interruptor(
        log=log, configuracao=configuracao, versao=versao, ator=ator, correlacao=correlacao
    )


def _teste(resultado: ResultadoTeste | None) -> ResultadoTesteModelo | None:
    if resultado is None:
        return None
    return ResultadoTesteModelo(
        ok=resultado.ok, latencia_ms=resultado.latencia_ms, motivo=resultado.motivo, ts=resultado.ts
    )


def _perfil(visao: VisaoPerfil) -> PerfilLlm:
    return PerfilLlm(
        id=visao.id,
        provedor=visao.provedor,
        modelo=visao.modelo,
        endpoint=visao.endpoint,
        segredo_ref=visao.segredo_ref,
        segredo_presente=visao.segredo_presente,
        local=visao.local,
        regiao_processamento=visao.regiao_processamento,
        transferencia_internacional=visao.transferencia_internacional,
        parametros=omitir_segredos(visao.parametros),
        ativo=visao.ativo,
        disponibilidade=visao.disponibilidade,
        ultimo_teste=_teste(visao.ultimo_teste),
    )


def _registrar_alteracao_perfil(
    request: Request, configuracao: ConfiguracaoViva, alteracao: AlteracaoPerfil, ator: str
) -> None:
    if alteracao.versao is not None:
        _registrar_versao_nova(
            request,
            configuracao=configuracao,
            versao=alteracao.versao,
            ator=ator,
            origem="perfis_llm",
        )
    if alteracao.perfil.ativo != alteracao.ativo_anterior:
        _log(request).registrar(
            correlacao=correlacao_da(request),
            evento=EVENTO_ATIVACAO_PERFIL,
            versao_config=configuracao.vigente().versao,
            acao="alterar_ativo_perfil_llm",
            resultado={"ativo": alteracao.perfil.ativo},
            detalhes={
                "responsavel": ator,
                "perfil_id": alteracao.perfil.id,
                "valor_anterior": alteracao.ativo_anterior,
                "valor_novo": alteracao.perfil.ativo,
            },
        )


# --------------------------------------------------------------------------- configuração


@router.get(
    "/agentes/{id}/config",
    operation_id="obter_config_agente",
    response_model=ConfigVersao,
    summary="Configuração do agente",
)
async def obter_config_agente(
    agente_id: IdConfig, request: Request, principal: Administrador
) -> ConfigVersao:
    return _config_versao(_linha_ativa(_configuracao(request), agente_id))


@router.put(
    "/agentes/{id}/config",
    operation_id="atualizar_config_agente",
    response_model=ConfigVersao,
    summary="Atualiza a configuração",
)
async def atualizar_config_agente(
    agente_id: IdConfig,
    conteudo: Annotated[dict[str, Any], Body()],
    request: Request,
    principal: Administrador,
) -> ConfigVersao:
    configuracao = _configuracao(request)
    ativa = _linha_ativa(configuracao, agente_id)
    try:
        versao = configuracao.aplicar(agente_id, conteudo, principal.usuario_id)
    except ErroConfiguracao as erro:
        raise _erro_de_configuracao(erro) from None
    except KeyError:
        raise ErroApi(CodigoErro.RECURSO_NAO_ENCONTRADO, _MENSAGEM_NAO_ENCONTRADO) from None
    # Conteúdo igual ao ativo devolve a versão ativa sem criar outra: nada mudou, nada a registrar.
    if versao.versao != ativa.versao:
        _registrar_versao_nova(
            request,
            configuracao=configuracao,
            versao=versao,
            ator=principal.usuario_id,
            origem="edicao",
        )
    return _config_versao(versao)


@router.get(
    "/agentes/{id}/config/efetiva",
    operation_id="obter_config_efetiva",
    response_model=ConfigEfetiva,
    summary="Configuração efetiva com origem",
)
async def obter_config_efetiva(
    agente_id: IdConfig, request: Request, principal: Administrador
) -> ConfigEfetiva:
    vigente = _configuracao(request).vigente()
    try:
        efetiva = vigente.efetiva(agente_id)
    except KeyError:
        raise ErroApi(CodigoErro.RECURSO_NAO_ENCONTRADO, _MENSAGEM_NAO_ENCONTRADO) from None
    return ConfigEfetiva(
        agente_id=efetiva.agente_id,
        versao=vigente.versao,
        campos=[
            CampoEfetivoModelo(
                caminho=c.caminho, valor=valor_sem_segredo(c.caminho, c.valor), origem=c.origem
            )
            for c in efetiva.campos
        ],
    )


@router.get(
    "/agentes/{id}/versoes",
    operation_id="listar_versoes_config",
    response_model=HistoricoVersoes,
    summary="Histórico de versões com diff",
)
async def listar_versoes_config(
    agente_id: IdConfig, request: Request, principal: Administrador
) -> HistoricoVersoes:
    configuracao = _configuracao(request)
    _linha_ativa(configuracao, agente_id)
    registros = configuracao.versoes.historico(agente_id)
    return HistoricoVersoes(
        agente_id=agente_id,
        versoes=[
            VersaoConfig(
                versao=r.versao.versao,
                ts=r.versao.ts,
                responsavel=r.versao.responsavel,
                hash=r.versao.hash,
                diff=[DiferencaModelo(**d) for d in diff_sem_segredos(r.diff)],
            )
            for r in registros
        ],
    )


@router.post(
    "/agentes/{id}/rollback",
    operation_id="reverter_config_agente",
    response_model=ConfigVersao,
    summary="Rollback de configuração",
)
async def reverter_config_agente(
    agente_id: IdConfig,
    pedido: PedidoRollback,
    request: Request,
    principal: Administrador,
) -> ConfigVersao:
    configuracao = _configuracao(request)
    ativa = _linha_ativa(configuracao, agente_id)
    try:
        alvo = configuracao.versoes.versao_do_item(agente_id, pedido.versao)
    except KeyError:
        raise ErroApi(CodigoErro.RECURSO_NAO_ENCONTRADO, _MENSAGEM_VERSAO_NAO_ENCONTRADA) from None
    if alvo.hash == ativa.hash:  # idempotente: o conteúdo pedido já é o ativo
        return _config_versao(ativa)
    try:
        versao = configuracao.reverter(agente_id, pedido.versao, principal.usuario_id)
    except ErroConfiguracao as erro:
        raise _erro_de_configuracao(erro) from None
    _registrar_versao_nova(
        request,
        configuracao=configuracao,
        versao=versao,
        ator=principal.usuario_id,
        origem="rollback",
        rollback_de=pedido.versao,
    )
    return _config_versao(versao)


# --------------------------------------------------------------------------- Perfis_LLM


@router.get(
    "/perfis-llm",
    operation_id="listar_perfis_llm",
    response_model=ListaPerfis,
    summary="Lista os Perfis_LLM",
)
async def listar_perfis_llm(request: Request, principal: Administrador) -> ListaPerfis:
    return ListaPerfis(itens=[_perfil(v) for v in _console(request).listar()])


@router.post(
    "/perfis-llm",
    operation_id="criar_perfil_llm",
    response_model=PerfilLlm,
    status_code=201,
    summary="Cadastra um Perfil_LLM",
)
async def criar_perfil_llm(
    entrada: PerfilLlmEntrada, request: Request, principal: Administrador
) -> PerfilLlm:
    console = _console(request)
    try:
        alteracao = await run_in_threadpool(
            console.criar, entrada.model_dump(), principal.usuario_id
        )
    except ErroConfiguracao as erro:
        raise _erro_de_configuracao(erro) from None
    except PerfilIndisponivel as erro:
        raise _erro_perfil_indisponivel(erro) from None
    _registrar_alteracao_perfil(request, console.configuracao, alteracao, principal.usuario_id)
    return _perfil(alteracao.perfil)


@router.put(
    "/perfis-llm/{id}",
    operation_id="atualizar_perfil_llm",
    response_model=PerfilLlm,
    summary="Edita ou ativa um Perfil_LLM",
)
async def atualizar_perfil_llm(
    perfil_id: IdPerfil, entrada: PerfilLlmEntrada, request: Request, principal: Administrador
) -> PerfilLlm:
    console = _console(request)
    try:
        alteracao = await run_in_threadpool(
            console.atualizar, perfil_id, entrada.model_dump(), principal.usuario_id
        )
    except KeyError:
        raise ErroApi(CodigoErro.RECURSO_NAO_ENCONTRADO, _MENSAGEM_PERFIL_NAO_ENCONTRADO) from None
    except ErroConfiguracao as erro:
        raise _erro_de_configuracao(erro) from None
    except PerfilIndisponivel as erro:
        raise _erro_perfil_indisponivel(erro) from None
    _registrar_alteracao_perfil(request, console.configuracao, alteracao, principal.usuario_id)
    return _perfil(alteracao.perfil)


@router.post(
    "/perfis-llm/{id}/testar",
    operation_id="testar_perfil_llm",
    response_model=ResultadoTesteModelo,
    summary="Testa a conexão do perfil",
)
async def testar_perfil_llm(
    perfil_id: IdPerfil, request: Request, principal: Administrador
) -> ResultadoTesteModelo:
    console = _console(request)
    try:
        resultado = await run_in_threadpool(console.testar, perfil_id)
    except KeyError:
        raise ErroApi(CodigoErro.RECURSO_NAO_ENCONTRADO, _MENSAGEM_PERFIL_NAO_ENCONTRADO) from None
    vigente = console.configuracao.vigente()
    _log(request).registrar(
        correlacao=correlacao_da(request),
        evento=EVENTO_TESTE_PERFIL,
        versao_config=vigente.versao,
        acao="testar_perfil_llm",
        resultado={"ok": resultado.ok, "motivo": resultado.motivo},
        detalhes={
            "responsavel": principal.usuario_id,
            "perfil_id": perfil_id,
            "latencia_ms": resultado.latencia_ms,
            "modo_simulado": modo_simulado_do_global(vigente.conjunto().global_),
        },
    )
    return ResultadoTesteModelo(
        ok=resultado.ok, latencia_ms=resultado.latencia_ms, motivo=resultado.motivo, ts=resultado.ts
    )


# --------------------------------------------------------------------------- Modo_Simulado


@router.put(
    "/modo-simulado",
    operation_id="alternar_modo_simulado",
    response_model=ModoSimulado,
    summary="Alterna o Modo_Simulado",
)
async def alternar_modo_simulado(
    pedido: ModoSimulado, request: Request, principal: Administrador
) -> ModoSimulado:
    console = _console(request)
    try:
        alteracao = console.alternar_modo_simulado(pedido.modo_simulado, principal.usuario_id)
    except ErroConfiguracao as erro:
        raise _erro_de_configuracao(erro) from None
    if alteracao.versao is not None:
        _registrar_versao_nova(
            request,
            configuracao=console.configuracao,
            versao=alteracao.versao,
            ator=principal.usuario_id,
            origem="modo_simulado",
        )
    return ModoSimulado(modo_simulado=alteracao.modo_simulado)
