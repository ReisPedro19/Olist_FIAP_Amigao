"""Montagem do Mercado: pipeline S1 a S4, relatório semanal, agente, ações e API (tarefas 18.6,
18.7 e 18.8; ADR-008).

Sem regra de negócio: só constrói e liga por construtor, com os padrões de produção e argumentos
nomeados para o teste trocar qualquer peça. Limiares, pesos, termos proibidos e prompt vêm da
configuração por ``versao_config`` e do prompt versionado do S4. O nome legível das categorias vem
de ``config/categorias_nome.yaml`` (``ler_nomes``) e entra no S4 como argumento.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import astuple
from datetime import date, datetime
from functools import partial
from typing import Any

from olist.agentes.mercado.acoes import (
    ACAO_IGNORAR,
    ACOES_DO_MERCADO,
    EfeitoDoMercado,
    ReversaoDoMercado,
    criar_efeitos,
    criar_efeitos_reversao,
)
from olist.agentes.mercado.agente import AgenteMercado
from olist.agentes.mercado.cards import campos_dos_cards, explicacoes_do_s4, ranking_guardado
from olist.agentes.mercado.chat import FonteMercadoDoPipeline
from olist.agentes.mercado.pipeline import FabricaFonte, ParametrosMercado, PipelineMercado
from olist.agentes.mercado.relatorio_semanal import (
    GravarRelatorio,
    LinhaRelatorio,
    ServicoRelatorioSemanal,
)
from olist.api.app import correlacao_aleatoria
from olist.api.montador_card import MontadorCard
from olist.api.rotas.mercado import ServicoMercado
from olist.composicao.acoes import montar_efeitos_mercado, montar_efeitos_reversao_mercado
from olist.composicao.amigao import Conexao
from olist.dados.categoria_canonica import ler_nomes
from olist.dados.estado import (
    ArmazemInteresseMercado,
    ArmazemRascunhoCadastro,
    ArmazemRelatorioSemanal,
    LinhaRelatorioSemanal,
    carga_id_da_carga,
    data_referencia_da_carga,
)
from olist.dados.repositorio import RepositorioDuckDB
from olist.dados.transacao import em_transacao
from olist.llm.adaptadores.simulado import AdaptadorSimulado
from olist.llm.gateway import GatewayLLM
from olist.nucleo.acoes import EfeitoAcao, EfeitoReversao, RepositorioCards
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.orquestrador import Orquestrador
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
    relogio_monotonico: Callable[[], float] = time.monotonic,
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
        relogio_monotonico=relogio_monotonico,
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


def _efeito_no_cursor(
    acao: str,
    instante: Callable[[], datetime],
    contexto: Any,
    cursor: Any,
) -> EfeitoDoMercado:
    """Efeito da ação sobre um cursor só: ``interesse_mercado`` e ``rascunho_cadastro`` entram na
    mesma transação (18.7 e 18.8)."""
    efeitos = criar_efeitos(
        gravador=ArmazemInteresseMercado(cursor),
        gravador_rascunho=ArmazemRascunhoCadastro(cursor),
        fonte=RepositorioDuckDB(AGENTE_MERCADO, cursor),
        instante=instante,
    )
    return efeitos[acao](contexto)


def _efeito_em_transacao(
    con: Conexao, acao: str, instante: Callable[[], datetime], contexto: Any
) -> EfeitoDoMercado:
    return em_transacao(con, partial(_efeito_no_cursor, acao, instante, contexto))


def _efeito_da_acao(
    con: Conexao, instante: Callable[[], datetime], acao: str
) -> Callable[[Any], EfeitoDoMercado]:
    return partial(_efeito_em_transacao, con, acao, instante)


def montar_efeitos_mercado_da_app(
    *, con: Conexao, relogio: Callable[[], datetime] = agora_utc
) -> Mapping[str, EfeitoAcao]:
    """Efeitos de ``seguir``, ``ignorar`` e ``registrar_interesse`` na porta do Serviço de Ações,
    cada um numa transação única sobre a conexão do processo (cursor novo por ação)."""
    por_acao = dict(
        zip(
            ACOES_DO_MERCADO,
            map(partial(_efeito_da_acao, con, relogio), ACOES_DO_MERCADO),
            strict=True,
        )
    )
    return montar_efeitos_mercado(por_acao)


#: Ações do Mercado que o "desfazer" reverte (18.15). Vem do agente, sem literal na raiz.
ACOES_REVERSIVEIS_DO_MERCADO: tuple[str, ...] = (ACAO_IGNORAR,)


def _reversao_no_cursor(acao: str, contexto: Any, cursor: Any) -> ReversaoDoMercado:
    """Reversão sobre um cursor só, para o ``DELETE`` de ``interesse_mercado`` entrar na
    transação da ação (18.15)."""
    efeitos = criar_efeitos_reversao(removedor=ArmazemInteresseMercado(cursor))
    return efeitos[acao](contexto)


def _reversao_em_transacao(con: Conexao, acao: str, contexto: Any) -> ReversaoDoMercado:
    return em_transacao(con, partial(_reversao_no_cursor, acao, contexto))


def _reversao_da_acao(con: Conexao, acao: str) -> Callable[[Any], ReversaoDoMercado]:
    return partial(_reversao_em_transacao, con, acao)


def montar_efeitos_reversao_mercado_da_app(*, con: Conexao) -> Mapping[str, EfeitoReversao]:
    """Efeito de desfazer ``ignorar`` na porta do Serviço de Ações (18.15): apaga a linha de
    ``interesse_mercado`` numa transação sobre a conexão do processo (cursor novo por reversão).
    Quem liga ``montar_efeitos_mercado_da_app`` liga este também, ou a linha fica."""
    por_acao = dict(
        zip(
            ACOES_REVERSIVEIS_DO_MERCADO,
            map(partial(_reversao_da_acao, con), ACOES_REVERSIVEIS_DO_MERCADO),
            strict=True,
        )
    )
    return montar_efeitos_reversao_mercado(por_acao)


def montar_orquestrador_mercado(
    *,
    configuracao: ConfiguracaoViva,
    log: LogEstruturado,
    agente: AgenteMercado,
    relogio: Callable[[], datetime] = agora_utc,
    modo_simulado: Callable[[], bool] = lambda: True,
) -> Orquestrador:
    """Orquestrador com o ``AgenteMercado`` registrado sob ``mercado``: o evento
    ``relatorio_semanal`` chega ao agente pela tabela de eventos (Req 1.5)."""
    return Orquestrador(
        configuracao, log, {AGENTE_MERCADO: agente}, relogio=relogio, modo_simulado=modo_simulado
    )


def _data_da_carga(con: Conexao) -> date | None:
    """Data_Referencia da carga, ou ``None`` sem carga: o S1 responde ``sem_data_referencia``."""
    return data_referencia_da_carga(con.cursor())


def _interesses(con: Conexao, seller_id: str) -> list[dict[str, object]]:
    return ArmazemInteresseMercado(con.cursor()).listar(seller_id)


def _ultimo_relatorio(con: Conexao, seller_id: str) -> LinhaRelatorioSemanal | None:
    return ArmazemRelatorioSemanal(con.cursor()).mais_recente(seller_id)


def montar_servico_mercado(
    *,
    configuracao: ConfiguracaoViva,
    log: LogEstruturado,
    repositorio_cards: RepositorioCards,
    pipeline: PipelineMercado,
    con: Conexao,
    nomes_categoria: Mapping[str, str] | None = None,
    orquestrador: Orquestrador | None = None,
    modo_simulado: Callable[[], bool] = lambda: True,
    data_referencia: Callable[[], date | None] | None = None,
) -> ServicoMercado:
    """``ServicoMercado`` das rotas ``/v1/mercado/*``: pipeline, Montador de Card, Cards no
    ``RepositorioCards`` e leitura de ``interesse_mercado`` e ``relatorio_semanal`` do Estado."""
    return ServicoMercado(
        analisador=pipeline,
        montador=MontadorCard(log),
        log=log,
        repositorio_cards=repositorio_cards,
        ranking_da_analise=ranking_guardado,
        explicacoes_da_analise=explicacoes_do_s4,
        campos_dos_cards=campos_dos_cards,
        nomes_categoria=nomes_categoria if nomes_categoria is not None else ler_nomes(),
        ler_interesses=partial(_interesses, con),
        ler_relatorio=partial(_ultimo_relatorio, con),
        data_referencia=data_referencia
        if data_referencia is not None
        else partial(_data_da_carga, con),
        versao_config=lambda: configuracao.vigente().versao,
        agente_habilitado=lambda: configuracao.vigente().esta_habilitado(AGENTE_MERCADO),
        modo_simulado=modo_simulado,
        encaminhar=None if orquestrador is None else orquestrador.encaminhar,
    )


def _ler_visao_do_chat(servico: ServicoMercado, seller_id: str) -> Any:
    return servico.visao_do_chat(seller_id, correlacao=correlacao_aleatoria())


def montar_fonte_mercado(
    servico: ServicoMercado, nomes_categoria: Mapping[str, str] | None = None
) -> FonteMercadoDoPipeline:
    """Fábrica real da porta ``FonteMercado`` do chat (18.16): o ranking que a API do Mercado
    guarda por ``(Data_Referencia, versao_config)``."""
    return FonteMercadoDoPipeline(
        partial(_ler_visao_do_chat, servico),
        nomes_categoria if nomes_categoria is not None else ler_nomes(),
    )
