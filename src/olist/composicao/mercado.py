"""Montagem do Mercado: pipeline S1 a S4, relatório semanal e agente (tarefa 18.6; ADR-008).

Sem regra de negócio: só constrói e liga por construtor, com os padrões de produção e argumentos
nomeados para o teste trocar qualquer peça. Limiares, pesos, termos proibidos e prompt vêm da
configuração por ``versao_config`` e do prompt versionado do S4. O nome legível das categorias vem
de ``config/categorias_nome.yaml`` (``ler_nomes``) e entra no S4 como argumento.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import astuple
from datetime import datetime
from functools import partial

from olist.agentes.mercado.agente import AgenteMercado
from olist.agentes.mercado.pipeline import FabricaFonte, ParametrosMercado, PipelineMercado
from olist.agentes.mercado.relatorio_semanal import (
    GravarRelatorio,
    LinhaRelatorio,
    ServicoRelatorioSemanal,
)
from olist.composicao.amigao import Conexao
from olist.dados.categoria_canonica import ler_nomes
from olist.dados.estado import ArmazemRelatorioSemanal, LinhaRelatorioSemanal, carga_id_da_carga
from olist.dados.repositorio import RepositorioDuckDB
from olist.llm.adaptadores.simulado import AdaptadorSimulado
from olist.llm.gateway import GatewayLLM
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.observabilidade.log_estruturado import LogEstruturado, agora_utc

AGENTE_MERCADO = "mercado"


def montar_parametros_do_mercado(
    configuracao: ConfiguracaoViva, termos_proibidos: tuple[str, ...] = ()
) -> Callable[[int], ParametrosMercado]:
    """``versao -> ParametrosMercado``: a versão que o Orquestrador fixou no envelope (Req 30.7),
    e não a vigente agora, para uma Recarga_Quente não misturar duas configurações num relatório."""
    return partial(_parametros_da_versao, configuracao, termos_proibidos)


def _parametros_da_versao(
    configuracao: ConfiguracaoViva, termos_proibidos: tuple[str, ...], versao: int
) -> ParametrosMercado:
    fotografia = configuracao.na_versao(versao)
    return ParametrosMercado.de_configuracao(
        fotografia.valores_llm(AGENTE_MERCADO), fotografia.perfis(), termos_proibidos
    )


def _fonte_do_cursor(con: Conexao) -> RepositorioDuckDB:
    """Cada uso ganha o seu cursor: o DuckDB não divide uma conexão entre threads."""
    return RepositorioDuckDB(AGENTE_MERCADO, con.cursor())


def _carga_id(con: Conexao) -> str | None:
    return carga_id_da_carga(con.cursor())


def montar_pipeline_mercado(
    *,
    configuracao: ConfiguracaoViva,
    con: Conexao | None = None,
    fabrica_fonte: FabricaFonte | None = None,
    carga_id: Callable[[], str | None] | None = None,
    gateway: GatewayLLM | None = None,
    nomes_categoria: Mapping[str, str] | None = None,
    parametros_da_versao: Callable[[int], ParametrosMercado] | None = None,
    termos_proibidos: tuple[str, ...] = (),
) -> PipelineMercado:
    """Pipeline S1 a S4 do Mercado. Fonte: ``v_mercado_*`` sobre ``con``. Gateway: só o
    ``AdaptadorSimulado`` até haver provedor real."""
    return PipelineMercado(
        fabrica_fonte=fabrica_fonte
        if fabrica_fonte is not None
        else partial(_fonte_do_cursor, con),
        gateway=gateway if gateway is not None else GatewayLLM({"simulado": AdaptadorSimulado()}),
        parametros_da_versao=parametros_da_versao
        if parametros_da_versao is not None
        else montar_parametros_do_mercado(configuracao, termos_proibidos),
        carga_id=carga_id if carga_id is not None else partial(_carga_id, con),
        nomes_categoria=nomes_categoria if nomes_categoria is not None else ler_nomes(),
    )


def _gravar_no_estado(con: Conexao, linha: LinhaRelatorio) -> None:
    ArmazemRelatorioSemanal(con.cursor()).gravar(LinhaRelatorioSemanal(*astuple(linha)))


def montar_servico_relatorio_semanal(
    *,
    pipeline: PipelineMercado,
    log: LogEstruturado,
    con: Conexao | None = None,
    gravar: GravarRelatorio | None = None,
    relogio: Callable[[], datetime] = agora_utc,
) -> ServicoRelatorioSemanal:
    """Serviço do relatório semanal gravando em ``relatorio_semanal`` do Estado (ADR-007)."""
    return ServicoRelatorioSemanal(
        pipeline=pipeline,
        gravar=gravar if gravar is not None else partial(_gravar_no_estado, con),
        log=log,
        relogio=relogio,
    )


def montar_agente_mercado(
    *, relatorio: ServicoRelatorioSemanal, log: LogEstruturado
) -> AgenteMercado:
    """Agente a registrar no Orquestrador sob ``AGENTE_ID`` (``mercado``)."""
    return AgenteMercado(relatorio=relatorio, log=log)
