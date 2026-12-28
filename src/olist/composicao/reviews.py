"""Montagem do Reviews + Alertas: pipeline, efeitos e ``ServicoReviews`` (tarefa 17.4; ADR-008).

Sem regra de negócio: só constrói e liga por construtor, com os padrões de produção e argumentos
nomeados para o teste trocar qualquer peça. Três funções, na ordem em que a aplicação as chama:

1. ``montar_pipeline_reviews``: S1 a S7, sobre a fonte do agente ``reviews_alertas``.
2. ``montar_efeitos_reviews_da_app`` (em ``composicao/reviews_app.py``): efeitos de
   ``gerar_rascunho`` (16.4), de ``registrar_pedido_opt_out`` e do tratamento do caso (16.5). Entram
   em ``montar_servico_acoes``.
3. ``montar_servico_reviews``: abertura de caso (15.4), detector de padrão (15.5), Agendador,
   Orquestrador e as rotas de leitura (17.1). A Fila e o Barramento vêm de ``montar_barramento``;
   o consumidor de ``detector_atraso`` é ligado aqui (FE Req 24.1).

Os limiares, os termos e o tom vêm da configuração e de ``config/sinteticos.yaml``: nenhum literal
mora aqui (Req 48.2). O canal padrão do S2 é o de maior peso em ``canal.distribuicao``.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import date, datetime
from functools import partial
from operator import itemgetter
from pathlib import Path

from olist.agentes.reviews.adaptadores import CanalPadrao, FilaJuridicoNoLog, OptOutPreventivo
from olist.agentes.reviews.casos import AbridorDeCasos
from olist.agentes.reviews.pipeline import (
    AGENTE_ID,
    AgenteReviews,
    FabricaFonte,
    PipelineReviews,
    VarreduraDePadroes,
    termos_por_tipo,
)
from olist.agentes.reviews.s5_decisor_escalonamento import TermosReviews
from olist.agentes.reviews.s7_validador import ConfigValidadorReview
from olist.api.app import correlacao_aleatoria
from olist.api.card_review import REGRAS_COM_REVIEWS, montar_card_review
from olist.api.montador_card import MontadorCard, violacoes_do_card
from olist.api.publicador_descartado import PublicadorEventosDescartado
from olist.api.rotas.stream import EventoSse, PublicadorEventos
from olist.composicao.amigao import Conexao, montar_data_da_carga
from olist.composicao.reviews_app import (
    montar_armazem_casos_por_operacao,
    montar_caixa_de_sinais_detector,
    montar_chave_id_da_carga,
    montar_notas_do_caso,
    montar_opt_out_no_estado,
)
from olist.dados.estado import criar_politica_contato
from olist.dados.repositorio import RepositorioDuckDB, avaliacoes_do_dia, prazos_vencidos
from olist.dados.sinteticos import ConfigSinteticos, ler_config
from olist.llm.adaptadores.simulado import AdaptadorSimulado
from olist.llm.gateway import GatewayLLM
from olist.nucleo.acoes import RepositorioCardsEmMemoria, ServicoAcoes
from olist.nucleo.agendador import Agendador
from olist.nucleo.analise_humana import FilaAnaliseHumana
from olist.nucleo.barramento import Barramento
from olist.nucleo.casos import ServicoCasos
from olist.nucleo.composicao_reviews import parametros_da_versao, parametros_vigentes
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.orquestrador import Orquestrador
from olist.nucleo.rascunhos import ServicoRascunhos
from olist.nucleo.servico_reviews import CardsDeCasos, FatosDoReviews, ServicoReviews
from olist.observabilidade.log_estruturado import LogEstruturado, agora_utc

SINTETICOS_PADRAO = Path(__file__).resolve().parents[3] / "config" / "sinteticos.yaml"


def montar_sinteticos(caminho: Path = SINTETICOS_PADRAO) -> ConfigSinteticos:
    """``config/sinteticos.yaml``: termos (``critico``, ``proibido``, ``agressivo``), templates e
    canais. Arquivo ausente ou inválido derruba a subida."""
    return ler_config(caminho)


def montar_fabrica_fonte_reviews(
    con: Conexao, *, ambiente: str, lgpd_md: Path | None = None
) -> FabricaFonte:
    """Fonte do agente ``reviews_alertas`` sobre a conexão única do processo (ADR-007).

    Cada uso ganha o seu cursor, porque o DuckDB não divide uma conexão entre threads, e
    ``v_politica_contato`` (temporária, por conexão) é criada nele. ``ambiente`` é obrigatório:
    a política de contato depende dele e não há padrão seguro."""
    return lambda: _fonte_do_cursor(con, ambiente, lgpd_md)


def _fonte_do_cursor(con: Conexao, ambiente: str, lgpd_md: Path | None) -> RepositorioDuckDB:
    cursor = con.cursor()
    criar_politica_contato(cursor, ambiente, lgpd_md=lgpd_md)
    return RepositorioDuckDB(AGENTE_ID, cursor)


def montar_pipeline_reviews(
    *,
    configuracao: ConfiguracaoViva,
    log: LogEstruturado,
    ambiente: str,
    con: Conexao | None = None,
    fabrica_fonte: FabricaFonte | None = None,
    sinteticos: ConfigSinteticos | None = None,
    gateway: GatewayLLM | None = None,
    data_referencia: Callable[[], date] | None = None,
    relogio: Callable[[], datetime] = agora_utc,
    relogio_monotonico: Callable[[], float] = time.monotonic,
    lgpd_md: Path | None = None,
) -> PipelineReviews:
    """Pipeline S1 a S7 do Reviews com os padrões de produção.

    Fonte: ``dados.repositorio`` sobre ``con``. Gateway: só o ``AdaptadorSimulado`` até haver
    provedor real. Termos, templates e canal vêm de ``config/sinteticos.yaml``; limiares, tom por
    canal e parâmetros do LLM, da configuração vigente. Tudo troca por nome."""
    dados = sinteticos if sinteticos is not None else montar_sinteticos()
    fonte = (
        fabrica_fonte
        if fabrica_fonte is not None
        else montar_fabrica_fonte_reviews(con, ambiente=ambiente, lgpd_md=lgpd_md)
    )
    proibidos = termos_por_tipo(dados.termos, "proibido")
    return PipelineReviews(
        fabrica_fonte=fonte,
        canais=CanalPadrao(),
        gateway=gateway if gateway is not None else GatewayLLM({"simulado": AdaptadorSimulado()}),
        templates=dados.templates,
        termos=TermosReviews.de_listas(
            critico=termos_por_tipo(dados.termos, "critico"),
            agressivo=termos_por_tipo(dados.termos, "agressivo"),
        ),
        config_validador=ConfigValidadorReview.de_listas(
            termos_proibidos=proibidos,
            termos_agressivos=termos_por_tipo(dados.termos, "agressivo"),
        ),
        canal_padrao=itemgetter(0)(max(dados.canais, key=itemgetter(1))),
        fila_juridico=FilaJuridicoNoLog(log, correlacao_aleatoria),
        opt_out=OptOutPreventivo(
            montar_opt_out_no_estado(con), partial(montar_chave_id_da_carga, con), relogio
        ),
        log=log,
        parametros_vigentes=parametros_vigentes(configuracao, proibidos),
        data_referencia=data_referencia
        if data_referencia is not None
        else partial(montar_data_da_carga, con),
        relogio_monotonico=relogio_monotonico,
    )


def montar_servico_reviews(
    *,
    configuracao: ConfiguracaoViva,
    log: LogEstruturado,
    repositorio_cards: RepositorioCardsEmMemoria,
    pipeline: PipelineReviews,
    servico_acoes: ServicoAcoes,
    con: Conexao,
    ambiente: str,
    fila: FilaAnaliseHumana,
    barramento: Barramento,
    fabrica_fonte: FabricaFonte | None = None,
    sinteticos: ConfigSinteticos | None = None,
    relogio: Callable[[], datetime] = agora_utc,
    modo_simulado: Callable[[], bool] = lambda: True,
    lgpd_md: Path | None = None,
    publicador: PublicadorEventos | None = None,
) -> ServicoReviews:
    """``ServicoReviews``: caixa de entrada (17.1), rascunhos (16.4), Fila e varredura diária.
    ``fila`` e ``barramento`` vêm de ``montar_barramento``, os mesmos do Amigão (13.10). O
    ``risco_logistico_alto`` do Amigão vira nota no Card do caso (FE Req 24.1). ``publicador`` é
    o canal SSE da app, que leva o ``caso.novo`` ao Painel (Req 15.5, 46.3); sem ele, o evento é
    registrado e descartado."""
    dados = sinteticos if sinteticos is not None else montar_sinteticos()
    fonte = (
        fabrica_fonte
        if fabrica_fonte is not None
        else montar_fabrica_fonte_reviews(con, ambiente=ambiente, lgpd_md=lgpd_md)
    )
    parametros = parametros_da_versao(configuracao, termos_por_tipo(dados.termos, "proibido"))
    cards = CardsDeCasos(repositorio_cards)
    canal: PublicadorEventos = (
        publicador
        if publicador is not None
        else PublicadorEventosDescartado(log, correlacao_aleatoria)
    )
    caixa = montar_caixa_de_sinais_detector(barramento)
    agente = AgenteReviews(
        pipeline=pipeline,
        parametros=parametros,
        fabrica_fonte=fonte,
        fabrica_abridor=partial(
            AbridorDeCasos,
            armazem=montar_armazem_casos_por_operacao(con),
            relogio=relogio,
            chave_id=partial(montar_chave_id_da_carga, con),
            publicar=lambda e: canal.publicar(EventoSse(e.id, e.tipo, e.dados, e.seller_id)),
            log=log,
        ),
        construtor_do_card=partial(
            montar_card_review,
            montador=MontadorCard(log, REGRAS_COM_REVIEWS),
            repositorio=repositorio_cards,
            notas=montar_notas_do_caso(caixa, fonte),
        ),
        log=log,
    )
    return ServicoReviews(
        casos=ServicoCasos(repositorio=cards, card_valido=lambda card: not violacoes_do_card(card)),
        rascunhos=ServicoRascunhos(acoes=servico_acoes, localizar_card=cards.localizar),
        fila=fila,
        agendador=Agendador(
            FatosDoReviews(
                lambda data: prazos_vencidos(
                    fonte(), data, parametros(configuracao.vigente().versao).padrao.janela_dias
                ),
                lambda data: avaliacoes_do_dia(fonte(), data),  # Req 15.1
            )
        ),
        orquestrador=Orquestrador(
            configuracao,
            log,
            {AGENTE_ID: agente},
            relogio=relogio,
            fabrica_emissor=barramento.emissor_para,
            modo_simulado=modo_simulado,
        ),
        barramento=barramento,
        configuracao=configuracao,
        varrer_padroes=VarreduraDePadroes(
            log=log,
            fabrica_fonte=fonte,
            cards_de_atraso=cards.de_atraso,
            limiares=lambda versao: parametros(versao).padrao,
            padrao_pendente=fila.padrao_pendente,
        ),
        relogio=relogio,
        correlacao=correlacao_aleatoria,
        modo_simulado=modo_simulado,
    )
