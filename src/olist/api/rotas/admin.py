"""``PUT /v1/admin/agentes/{id}/config`` e o interruptor global da IA (tarefa 10.9; Req 47.7).

O contrato não tem rota própria para o interruptor: ``ia_habilitada`` é um campo da
Configuracao_Global (``id = global``) e muda por esta rota (``ConfiguracaoAgente.ia_habilitada``,
``AgenteConfigId`` em ``contratos/openapi.yaml``). Por isso a rota segue o contrato e a tarefa 10.9
acrescenta a ela o registro da mudança do interruptor. As demais rotas administrativas são da
tarefa 22.1.

- **Só o Administrador.** O ``AutorizacaoAdminMiddleware`` (10.6) nega o seller antes do
  roteamento, e a dependência ``exigir_administrador`` repete a regra na rota.
- **Passa pelo Serviço de Versões.** A alteração valida o conteúdo contra os esquemas e as regras
  cruzadas, grava uma versão nova em ``config_versao`` e troca a configuração vigente de forma
  atômica (``ConfiguracaoViva.aplicar``, Req 30.1 a 30.4). Conteúdo inválido dá 422
  ``CONFIG_INVALIDA`` (ou ``LLM_NAO_PERMITIDO``) e a versão ativa continua a mesma. O corpo do
  erro traz campo e motivo, nunca o valor recebido, que pode ser um segredo.
- **Registro da mudança.** Quando a versão criada troca o valor efetivo de ``ia_habilitada``, o
  Log_Estruturado recebe o evento ``ia_habilitada_alterada`` com o ator, o valor anterior, o novo
  e a versão de configuração criada. São só booleanos e números: nenhum segredo entra. Conteúdo
  igual ao ativo não cria versão e não gera registro. Todo caminho que cria versão da Global
  (o rollback da 22.1, por exemplo) deve chamar ``registrar_mudanca_do_interruptor``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Final

from fastapi import APIRouter, Body, Depends, Path, Request
from pydantic import BaseModel, ConfigDict, Field

from olist.api.autorizacao import exigir_administrador
from olist.api.erros import CodigoErro, ErroApi, correlacao_da
from olist.api.identidade import Principal
from olist.nucleo.configuracao.heranca import ID_GLOBAL
from olist.nucleo.configuracao.modelos import ErroConfiguracao, ia_habilitada_do_global
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import ID_PERFIS, VersaoConfiguracao
from olist.observabilidade.log_estruturado import LogEstruturado, omitir_segredos

EVENTO_INTERRUPTOR: Final = "ia_habilitada_alterada"
ACAO_INTERRUPTOR: Final = "alterar_ia_habilitada"
MOTIVO_LLM_NAO_PERMITIDO: Final = "llm_nao_permitido"

_MENSAGEM_INDISPONIVEL: Final = (
    "Configuração indisponível nesta instalação. Informe o código de correlação ao suporte."
)
_MENSAGEM_NAO_ENCONTRADO: Final = "Configuração não encontrada."
_MENSAGEM_REJEITADA: Final = "Configuração rejeitada. A versão ativa foi mantida."


class ConfigVersao(BaseModel):
    """Esquema ``ConfigVersao`` do OpenAPI."""

    model_config = ConfigDict(extra="forbid")

    agente_id: str = Field(min_length=1)
    versao: int = Field(ge=1)
    ts: datetime
    responsavel: str = Field(min_length=1)
    conteudo: dict[str, Any]


router = APIRouter(prefix="/v1/admin/agentes", tags=["Console_Admin"])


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


@router.put(
    "/{id}/config",
    operation_id="atualizar_config_agente",
    response_model=ConfigVersao,
    summary="Atualiza a configuração",
)
async def atualizar_config_agente(
    agente_id: Annotated[str, Path(alias="id", min_length=1)],
    conteudo: Annotated[dict[str, Any], Body()],
    request: Request,
    principal: Annotated[Principal, Depends(exigir_administrador)],
) -> ConfigVersao:
    configuracao: ConfiguracaoViva | None = getattr(request.app.state, "configuracao", None)
    if configuracao is None:
        raise ErroApi(CodigoErro.ERRO_INTERNO, _MENSAGEM_INDISPONIVEL)
    if agente_id == ID_PERFIS:  # item interno do repositório, sem rota em ``AgenteConfigId``
        raise ErroApi(CodigoErro.RECURSO_NAO_ENCONTRADO, _MENSAGEM_NAO_ENCONTRADO)
    versao_antes = configuracao.vigente().versao
    try:
        versao = configuracao.aplicar(agente_id, conteudo, principal.usuario_id)
    except ErroConfiguracao as erro:
        raise _erro_de_configuracao(erro) from None
    except KeyError:
        raise ErroApi(CodigoErro.RECURSO_NAO_ENCONTRADO, _MENSAGEM_NAO_ENCONTRADO) from None
    # Conteúdo igual ao ativo devolve a versão ativa sem criar outra: nada mudou, nada a registrar.
    if versao.versao > versao_antes and versao.responsavel == principal.usuario_id:
        log: LogEstruturado = request.app.state.log
        registrar_mudanca_do_interruptor(
            log=log,
            configuracao=configuracao,
            versao=versao,
            ator=principal.usuario_id,
            correlacao=correlacao_da(request),
        )
    return ConfigVersao(
        agente_id=versao.agente_id,
        versao=versao.versao,
        ts=versao.ts,
        responsavel=versao.responsavel,
        conteudo=omitir_segredos(versao.conteudo),
    )
