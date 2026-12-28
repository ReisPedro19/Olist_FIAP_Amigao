"""Montagem do Reviews + Alertas: pipeline, efeitos e ``ServicoReviews`` (tarefa 17.4; ADR-008).

Sem regra de negócio: só constrói e liga por construtor, com os padrões de produção e argumentos
nomeados para o teste trocar qualquer peça. Três funções, na ordem em que a aplicação as chama:

1. ``montar_pipeline_reviews``: S1 a S7, sobre a fonte do agente ``reviews_alertas``.
2. ``montar_efeitos_reviews``: efeitos de ``gerar_rascunho`` (16.4), de ``registrar_pedido_opt_out``
   e do tratamento do caso (16.5), com o contato conferido na hora (#324). Entram em
   ``montar_servico_acoes``.
3. ``montar_servico_reviews``: abertura de caso (15.4), detector de padrão (15.5), Agendador,
   Orquestrador e as rotas de leitura (17.1). A Fila e o Barramento vêm de ``montar_barramento``.

Os limiares, os termos e o tom vêm da configuração e de ``config/sinteticos.yaml``: nenhum literal
mora aqui (Req 48.2). O canal padrão do S2 é o de maior peso em ``canal.distribuicao``.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from datetime import date, datetime
from functools import partial
from operator import itemgetter
from pathlib import Path
from typing import Any, cast

from olist.agentes.reviews.acoes import EfeitoReview, criar_efeitos, criar_sincronizador_do_caso
from olist.agentes.reviews.adaptadores import (
    ArmazemSobDemanda,
    CanalPadrao,
    FilaJuridicoNoLog,
    FonteSobDemanda,
    GravadorOptOutPorFuncao,
    OptOutPreventivo,
)
from olist.agentes.reviews.casos import AbridorDeCasos, ArmazemCasos, CasoAberto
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
from olist.api.rotas.stream import EventoSse
from olist.composicao.acoes import montar_efeitos_reviews
from olist.composicao.amigao import Conexao, montar_data_da_carga
from olist.composicao.rascunhos import montar_efeito_gerar_rascunho
from olist.dados.estado import ArmazemCasoReview, ErroEstado, criar_politica_contato
from olist.dados.politica_contato import registrar_opt_out
from olist.dados.repositorio import RepositorioDuckDB, prazos_vencidos
from olist.dados.retencao import chave_atual_da_carga
from olist.dados.sinteticos import ConfigSinteticos, ler_config
from olist.llm.adaptadores.simulado import AdaptadorSimulado
from olist.llm.gateway import GatewayLLM
from olist.nucleo.acoes import EfeitoAcao, RepositorioCardsEmMemoria, ServicoAcoes
from olist.nucleo.agendador import Agendador
from olist.nucleo.analise_humana import FilaAnaliseHumana
from olist.nucleo.barramento import Barramento
from olist.nucleo.casos import ServicoCasos
from olist.nucleo.composicao_reviews import parametros_da_versao, parametros_vigentes
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.estados_card import TIPO_REVIEW, proximo_estado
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


def _armazem_do_cursor(con: Conexao) -> ArmazemCasos:
    """``caso_review`` num cursor novo: o cursor do DuckDB não se divide entre threads."""
    return cast(ArmazemCasos, ArmazemCasoReview(con.cursor()))


def _armazem_por_operacao(con: Conexao) -> ArmazemSobDemanda:
    return ArmazemSobDemanda(partial(_armazem_do_cursor, con))


def _chave_id(con: Conexao) -> str:
    chave = chave_atual_da_carga(con.cursor())
    if chave is None:
        raise ErroEstado("sem chave_id da carga: não há como gravar o opt-out")
    return chave


def _opt_out_no_estado(con: Conexao) -> partial[None]:
    return partial(_gravar_opt_out, con)


def _gravar_opt_out(con: Conexao, *argumentos: Any) -> None:
    registrar_opt_out(con.cursor(), *argumentos)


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
        opt_out=OptOutPreventivo(_opt_out_no_estado(con), partial(_chave_id, con), relogio),
        log=log,
        parametros_vigentes=parametros_vigentes(configuracao, proibidos),
        data_referencia=data_referencia
        if data_referencia is not None
        else partial(montar_data_da_carga, con),
        relogio_monotonico=relogio_monotonico,
    )


def _sem_card(caso: CasoAberto) -> Mapping[str, Any]:
    raise LookupError("este Abridor só registra ação: o Card do caso nasce na varredura")


def montar_efeitos_reviews_da_app(
    *,
    con: Conexao,
    pipeline: PipelineReviews,
    fabrica_fonte: FabricaFonte,
    log: LogEstruturado,
    data_referencia: Callable[[], date] | None = None,
    relogio: Callable[[], datetime] = agora_utc,
) -> Mapping[str, EfeitoAcao]:
    """Efeitos do Reviews por tipo de ação, na porta ``EfeitoAcao`` do Serviço de Ações.

    ``gerar_rascunho`` roda S6 e S7 (R-19). ``aprovar`` e ``editar`` conferem o contato antes de
    registrar a ação (#324). ``registrar_pedido_opt_out`` grava em ``opt_out`` (Req 21.4). O
    estado de destino vai a ``caso_review`` (#405). ``caso_review`` usa um cursor por operação."""
    hoje = data_referencia if data_referencia is not None else partial(montar_data_da_carga, con)
    abridor = AbridorDeCasos(
        armazem=_armazem_por_operacao(con),
        relogio=relogio,
        chave_id=partial(_chave_id, con),
        construtor_card=_sem_card,
        publicar=lambda evento: None,
        log=log,
    )
    sincronizar = criar_sincronizador_do_caso(
        casos=abridor, destino_do_caso=partial(proximo_estado, TIPO_REVIEW), data_referencia=hoje
    )
    efeitos: Mapping[str, EfeitoReview] = criar_efeitos(
        gravador=GravadorOptOutPorFuncao(_opt_out_no_estado(con), partial(_chave_id, con)),
        casos=abridor,
        instante=relogio,
        fonte=FonteSobDemanda(fabrica_fonte),
        data_referencia=hoje,
        sincronizar=sincronizar,
    )
    return {
        **montar_efeitos_reviews(efeitos),
        "gerar_rascunho": montar_efeito_gerar_rascunho(
            pipeline.gerador_de_rascunhos(), sincronizar
        ),
    }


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
) -> ServicoReviews:
    """``ServicoReviews``: caixa de entrada (17.1), rascunhos (16.4), Fila e varredura diária.
    ``fila`` e ``barramento`` vêm de ``montar_barramento``, os mesmos do Amigão (13.10)."""
    dados = sinteticos if sinteticos is not None else montar_sinteticos()
    fonte = (
        fabrica_fonte
        if fabrica_fonte is not None
        else montar_fabrica_fonte_reviews(con, ambiente=ambiente, lgpd_md=lgpd_md)
    )
    parametros = parametros_da_versao(configuracao, termos_por_tipo(dados.termos, "proibido"))
    cards = CardsDeCasos(repositorio_cards)
    publicador = PublicadorEventosDescartado(log, correlacao_aleatoria)
    agente = AgenteReviews(
        pipeline=pipeline,
        parametros=parametros,
        fabrica_fonte=fonte,
        fabrica_abridor=partial(
            AbridorDeCasos,
            armazem=_armazem_por_operacao(con),
            relogio=relogio,
            chave_id=partial(_chave_id, con),
            publicar=lambda e: publicador.publicar(EventoSse(e.id, e.tipo, e.dados, e.seller_id)),
            log=log,
        ),
        construtor_do_card=partial(
            montar_card_review,
            montador=MontadorCard(log, REGRAS_COM_REVIEWS),
            repositorio=repositorio_cards,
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
                )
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
