"""Montagem do Amigão: fonte, pipeline, Orquestrador e ``ServicoAmigao`` (ADR-008).

Sem regra de negócio: só constrói e liga por construtor, com os padrões de produção e argumentos
nomeados para o teste trocar qualquer peça.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable, Mapping
from datetime import date, datetime, timedelta
from operator import itemgetter
from typing import Any

from olist.agentes.amigao import s3_estimador_frete as s3
from olist.agentes.amigao import s4_risco_logistico as s4
from olist.agentes.amigao.historico import ArmazemHistorico, HistoricoPadraoAmigao, PadraoPendente
from olist.agentes.amigao.pipeline import AGENTE_ID as AGENTE_AMIGAO
from olist.agentes.amigao.pipeline import AgenteAmigao, FabricaFonte, PipelineAmigao
from olist.agentes.amigao.s1_normalizador import Mapeador
from olist.api.montador_card import MontadorCard
from olist.api.rotas.amigao import ServicoAmigao
from olist.dados.cache import CacheTTL
from olist.dados.categoria_canonica import mapeador_preguicoso
from olist.dados.estado import ArmazemAnaliseRiscoAmigao, ErroEstado, data_referencia_da_carga
from olist.dados.repositorio import RepositorioDuckDB
from olist.llm.adaptadores.simulado import AdaptadorSimulado
from olist.llm.gateway import GatewayLLM
from olist.nucleo.acoes import RepositorioCards
from olist.nucleo.composicao_amigao import limiares_padrao_da_versao, parametros_da_versao
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.orquestrador import EmitirSinal, Envelope, Orquestrador
from olist.observabilidade.log_estruturado import LogEstruturado, agora_utc

EVENTO_SINAL_DESCARTADO = "sinal_descartado"
VISAO_CATEGORIAS = "v_amigao_produto"

# ``con`` é a conexão única do processo (ADR-007). O tipo do DuckDB não entra aqui (regra 5).
Conexao = Any
FabricaEmissor = Callable[[Envelope], EmitirSinal]


def montar_data_da_carga(con: Conexao) -> date:
    """Data_Referencia da carga aberta na conexão. Sem ela, o pedido falha, sem a data atual."""
    dia = data_referencia_da_carga(con.cursor())
    if dia is None:
        raise ErroEstado("sem Data_Referencia: rode a Carga_CSV ou informe a data")
    return dia


def _fabrica_fonte(con: Conexao | None) -> FabricaFonte:
    """Fonte do Amigão sobre a conexão única. Cada uso ganha o seu cursor: o DuckDB não divide
    uma conexão entre as threads de S2, S3 e S4. Só ``v_amigao_*`` e as consultas do Amigão."""
    if con is None:
        raise ValueError("sem conexão nem fabrica_fonte: não há de onde ler os dados")
    return lambda: RepositorioDuckDB("amigao", con.cursor())


def montar_fabrica_emissor_descartado(log: LogEstruturado) -> FabricaEmissor:
    """Emissor de sinais para quando o Barramento não está montado na aplicação.

    Registra no Log_Estruturado só o tipo e o motivo (nunca o payload, que traz o
    ``cliente_pseudo``) e descarta o sinal. Quando a aplicação ganhar o Barramento, a raiz o liga
    aqui, e este emissor deixa de ser o padrão.
    """

    def fabrica(envelope: Envelope) -> EmitirSinal:
        def emitir(sinal: Mapping[str, Any]) -> None:
            log.registrar(
                correlacao=envelope.correlacao,
                evento=EVENTO_SINAL_DESCARTADO,
                agente=envelope.agente,
                versao_config=envelope.versao_config,
                detalhes={"tipo": sinal.get("tipo"), "motivo": "barramento_nao_montado"},
            )

        return emitir

    return fabrica


def montar_armazem_historico_amigao(con: Conexao) -> ArmazemHistorico:
    """``analise_risco_amigao`` do Estado (migração 006) sobre a conexão única (tarefa 13.10)."""
    return ArmazemAnaliseRiscoAmigao(con)


def _sem_fila(_origem: str, _dimensao: str, _valor: str) -> bool:
    """Sem a Fila montada, ninguém sabe de item pendente. A Fila mantém a própria proteção."""
    return False


def montar_historico_amigao(
    *,
    configuracao: ConfiguracaoViva,
    log: LogEstruturado,
    armazem: ArmazemHistorico,
    fabrica_emissor: FabricaEmissor,
    padrao_pendente: PadraoPendente = _sem_fila,
) -> HistoricoPadraoAmigao:
    """Histórico das análises e limiar de ``padrao_recorrente`` (13.10, F-D3). Os limiares vêm
    do bloco ``padrao_recorrente`` da ``versao_config`` do envelope, nunca daqui."""
    return HistoricoPadraoAmigao(
        armazem=armazem,
        log=log,
        padrao_pendente=padrao_pendente,
        limiares_da_versao=limiares_padrao_da_versao(configuracao),
        fabrica_emissor=fabrica_emissor,
    )


def montar_pipeline_amigao(
    *,
    con: Conexao | None = None,
    fabrica_fonte: FabricaFonte | None = None,
    mapeador: Mapeador | None = None,
    gateway: GatewayLLM | None = None,
    cache_frete: CacheTTL | None = None,
    cache_risco: CacheTTL | None = None,
    relogio: Callable[[], datetime] = agora_utc,
    relogio_monotonico: Callable[[], float] = time.monotonic,
) -> PipelineAmigao:
    """Pipeline S1 a S6 do Amigão com os padrões de produção (ADR-008).

    Fonte: ``dados.repositorio`` sobre ``con``. Mapeador: as Categorias_Canonicas de
    ``v_amigao_produto``, lidas na primeira análise. Gateway: só o ``AdaptadorSimulado`` até
    haver provedor real. Caches: ``CacheTTL`` com 24 h no S3 e 12 h no S4. Tudo troca por nome.
    """
    fonte = fabrica_fonte if fabrica_fonte is not None else _fabrica_fonte(con)
    return PipelineAmigao(
        mapear=mapeador
        if mapeador is not None
        else mapeador_preguicoso(
            lambda: map(
                itemgetter("categoria_canonica"),
                fonte().ler(VISAO_CATEGORIAS, ["categoria_canonica"]),
            )
        ),
        fabrica_fonte=fonte,
        gateway=gateway if gateway is not None else GatewayLLM({"simulado": AdaptadorSimulado()}),
        cache_frete=cache_frete
        if cache_frete is not None
        else CacheTTL(ttl=timedelta(hours=s3.TTL_CACHE_HORAS), relogio=relogio),
        cache_risco=cache_risco
        if cache_risco is not None
        else CacheTTL(ttl=timedelta(hours=s4.TTL_CACHE_HORAS), relogio=relogio),
        relogio_monotonico=relogio_monotonico,
    )


def montar_servico_amigao(
    *,
    configuracao: ConfiguracaoViva,
    log: LogEstruturado,
    repositorio_cards: RepositorioCards,
    con: Conexao | None = None,
    pipeline: PipelineAmigao | None = None,
    data_referencia: Callable[[], date] | None = None,
    relogio: Callable[[], datetime] = agora_utc,
    relogio_monotonico: Callable[[], float] = time.monotonic,
    gerar_card_id: Callable[[], str] | None = None,
    modo_simulado: Callable[[], bool] = lambda: True,
    fabrica_emissor: FabricaEmissor | None = None,
    armazem_historico: ArmazemHistorico | None = None,
    padrao_pendente: PadraoPendente = _sem_fila,
) -> ServicoAmigao:
    """Serviço de ``POST /v1/agentes/amigao/analises``: Orquestrador, agente e Montador de Card.

    ``modo_simulado`` é ``True`` por padrão (pergunta 6 do ADR-008): a resposta sai com
    ``modo_simulado: true`` até a Cadeia_Fallback real entrar. Sem ``data_referencia``, vale a
    da carga em ``con``. Sem ``fabrica_emissor``, os sinais vão ao emissor que descarta. Com
    ``armazem_historico``, o Card emitido entra no histórico do ``padrao_recorrente`` (13.10),
    que emite pelo mesmo ``fabrica_emissor`` e consulta a Fila por ``padrao_pendente``.
    """
    emissor = (
        fabrica_emissor if fabrica_emissor is not None else montar_fabrica_emissor_descartado(log)
    )
    agente = AgenteAmigao(
        pipeline
        if pipeline is not None
        else montar_pipeline_amigao(
            con=con, relogio=relogio, relogio_monotonico=relogio_monotonico
        ),
        parametros_da_versao(configuracao),
    )
    orquestrador = Orquestrador(
        configuracao,
        log,
        {AGENTE_AMIGAO: agente},
        relogio=relogio,
        fabrica_emissor=emissor,
        modo_simulado=modo_simulado,
    )
    return ServicoAmigao(
        orquestrador=orquestrador,
        montador=MontadorCard(log),
        log=log,
        data_referencia=data_referencia
        if data_referencia is not None
        else lambda: montar_data_da_carga(con),
        relogio_monotonico=relogio_monotonico,
        gerar_card_id=gerar_card_id
        if gerar_card_id is not None
        else lambda: f"card-amigao-{uuid.uuid4().hex[:16]}",
        repositorio_cards=repositorio_cards,
        historico=None
        if armazem_historico is None
        else montar_historico_amigao(
            configuracao=configuracao,
            log=log,
            armazem=armazem_historico,
            fabrica_emissor=emissor,
            padrao_pendente=padrao_pendente,
        ),
    )
