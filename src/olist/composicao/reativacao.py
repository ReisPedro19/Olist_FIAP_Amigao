"""Montagem da Reativação: pipeline S1 a S6, caixa de sinais, sal do Grupo_Controle e API
(tarefa 20.4; ADR-008). Os efeitos das ações ficam em ``composicao.reativacao_app``.

Sem regra de negócio: só constrói e liga por construtor, com os padrões de produção e argumentos
nomeados para o teste trocar qualquer peça. Limiares, proporção do controle, termos proibidos,
templates e prompt vêm da configuração por ``versao_config``, de ``config/sinteticos.yaml`` e do
prompt versionado do S5. O canal da mensagem é o de maior peso em ``canal.distribuicao``, como no
Reviews (``sinteticos_canal`` não tem visão para a Reativação). O sal vem do Cofre_Segredos pelo
NOME da configuração, e a subida recusa o sal igual à ``PSEUDONIMO_CHAVE`` (B4 do Grupo_Controle),
pelo valor do Cofre e pela versão contra o ``chave_id`` da carga (RAPI-P15).
"""

from __future__ import annotations

import time
from collections.abc import Callable, Hashable, Mapping, Sequence
from datetime import date
from functools import partial
from operator import itemgetter
from pathlib import Path
from typing import Any

from olist.agentes.mercado.s1_atualidade import verificar_assinatura
from olist.agentes.reativacao.grupo_controle import (
    GrupoControleReativacao,
    ParametrosGrupoControle,
)
from olist.agentes.reativacao.pipeline import (
    AGENTE_ID,
    DESTINO_SINAIS,
    CaixaDeSinais,
    CofreComPresenca,
    CofreDoSal,
    FabricaFonte,
    LeitorChaveId,
    ParametrosReativacao,
    PipelineReativacao,
    conferir_sal_distinto,
)
from olist.agentes.reativacao.s3_agendador import ContadorMensagensDoMes
from olist.agentes.reativacao.s5_redator import SUBAGENTE_ID as SUBAGENTE_S5
from olist.agentes.reativacao.s6_validador import ConfigValidadorMensagem
from olist.agentes.reviews.pipeline import termos_por_tipo
from olist.api.montador_card import MontadorCard
from olist.api.rotas.reativacao import ServicoReativacao
from olist.composicao.amigao import Conexao, montar_data_da_carga
from olist.composicao.reativacao_app import montar_contador_mensagens_reativacao
from olist.dados.categoria_canonica import ler_nomes
from olist.dados.estado import (
    ArmazemGrupoReativacao,
    ArmazemReativacaoMensagem,
    ErroEstado,
    criar_politica_contato,
    marca_da_reativacao,
)
from olist.dados.repositorio import RepositorioDuckDB
from olist.dados.retencao import chave_atual_da_carga
from olist.dados.sinteticos import ConfigSinteticos
from olist.dados.transacao import com_cursor
from olist.llm.adaptadores.simulado import AdaptadorSimulado
from olist.llm.cofre import CofreAmbiente
from olist.llm.gateway import GatewayLLM
from olist.nucleo.acoes import RepositorioCardsComVersao
from olist.nucleo.barramento import Barramento
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.observabilidade.log_estruturado import LogEstruturado

AGENTE_AMIGAO = "amigao"
AGENTE_MERCADO = "mercado"


def montar_parametros_da_reativacao(
    configuracao: ConfiguracaoViva, termos_proibidos: tuple[str, ...] = ()
) -> Callable[[int], ParametrosReativacao]:
    """``versao -> ParametrosReativacao``: a versão fixada no início da leitura (Req 30.7)."""
    return partial(_parametros_da_versao, configuracao, termos_proibidos)


def _parametros_da_versao(
    configuracao: ConfiguracaoViva, termos_proibidos: tuple[str, ...], versao: int
) -> ParametrosReativacao:
    fotografia = configuracao.na_versao(versao)
    return ParametrosReativacao.de_configuracao(
        fotografia.valores_llm(AGENTE_ID),
        fotografia.efetiva(AGENTE_AMIGAO).valores,
        fotografia.perfis(),
        termos_proibidos,
        valores_subagentes={SUBAGENTE_S5: fotografia.valores_llm(SUBAGENTE_S5)},
    )


def _fonte_do_cursor(con: Conexao, ambiente: str, lgpd_md: Path | None) -> RepositorioDuckDB:
    """Cada uso ganha o seu cursor, com ``v_politica_contato`` (temporária, por conexão)."""
    cursor = con.cursor()
    criar_politica_contato(cursor, ambiente, lgpd_md=lgpd_md)
    return RepositorioDuckDB(AGENTE_ID, cursor)


def montar_fabrica_fonte_reativacao(
    con: Conexao, *, ambiente: str, lgpd_md: Path | None = None
) -> FabricaFonte:
    """Fonte do agente ``reativacao`` sobre a conexão única do processo (ADR-007)."""
    return partial(_fonte_do_cursor, con, ambiente, lgpd_md)


def montar_caixa_de_sinais_reativacao(barramento: Barramento | None = None) -> CaixaDeSinais:
    """Caixa dos sinais do destino ``reativacao``, registrada como consumidor do Barramento."""
    caixa = CaixaDeSinais()
    if barramento is not None:
        barramento.registrar_consumidor(DESTINO_SINAIS, caixa.receber)
    return caixa


def montar_cofre_do_sal(
    configuracao: ConfiguracaoViva,
    cofre: CofreComPresenca | None = None,
    chave_id: LeitorChaveId | None = None,
) -> CofreDoSal:
    """Cofre do sal do Grupo_Controle. Recusa na subida o sal igual à ``PSEUDONIMO_CHAVE`` (B4),
    pelo valor do Cofre e pela versão contra o ``chave_id`` da carga (RAPI-P15): falhar ao subir
    é melhor que sortear o controle com uma chave conhecida."""
    base: CofreComPresenca = cofre if cofre is not None else CofreAmbiente()
    valores = configuracao.vigente().efetiva(AGENTE_ID).valores
    conferir_sal_distinto(
        base,
        ParametrosGrupoControle.de_valores(valores).segredo_ref,
        None if chave_id is None else chave_id(),
    )
    return CofreDoSal(base, chave_id)


def _chave_id_da_carga(con: Conexao) -> str | None:
    """``chave_id`` da carga, ou ``None`` sem carga (nada a conferir no sal)."""
    return com_cursor(con, chave_atual_da_carga)


def _chave_id(con: Conexao) -> str:
    chave = _chave_id_da_carga(con)
    if chave is None:
        raise ErroEstado("sem chave_id da carga: não há como gravar o Grupo_Controle")
    return chave


def _assinante(con: Conexao, seller_id: str, data_referencia: date) -> bool:
    """Portão do Olist Plus (F-D2), lido de ``v_mercado_assinatura`` pela fonte do Mercado."""
    fonte = RepositorioDuckDB(AGENTE_MERCADO, con.cursor())
    return verificar_assinatura(fonte, seller_id, data_referencia).assinante


def montar_pipeline_reativacao(
    *,
    configuracao: ConfiguracaoViva,
    log: LogEstruturado,
    sinteticos: ConfigSinteticos,
    config_validador: ConfigValidadorMensagem,
    ambiente: str,
    con: Conexao,
    lgpd_md: Path | None = None,
    fabrica_fonte: FabricaFonte | None = None,
    gateway: GatewayLLM | None = None,
    cofre: CofreComPresenca | None = None,
    caixa: CaixaDeSinais | None = None,
    contador: ContadorMensagensDoMes | None = None,
    assinante: Callable[[str, date], bool] | None = None,
    nomes_categoria: Mapping[str, str] | None = None,
    relogio_monotonico: Callable[[], float] = time.monotonic,
) -> PipelineReativacao:
    """Pipeline S1 a S6 da Reativação. Fonte: ``v_reativacao_*`` sobre ``con``. Grupo_Controle:
    ``grupo_reativacao`` do Estado, com o sal do Cofre. Limite mensal: ``reativacao_mensagem``.
    Gateway: só o ``AdaptadorSimulado`` até haver provedor real."""
    return PipelineReativacao(
        fabrica_fonte=fabrica_fonte
        if fabrica_fonte is not None
        else montar_fabrica_fonte_reativacao(con, ambiente=ambiente, lgpd_md=lgpd_md),
        gateway=gateway if gateway is not None else GatewayLLM({"simulado": AdaptadorSimulado()}),
        parametros_da_versao=montar_parametros_da_reativacao(
            configuracao, termos_por_tipo(sinteticos.termos, "proibido")
        ),
        grupo=GrupoControleReativacao(
            armazem=ArmazemGrupoReativacao(con),
            log=log,
            cofre=montar_cofre_do_sal(configuracao, cofre, partial(_chave_id_da_carga, con)),
            chave_id=partial(_chave_id, con),
        ),
        contador=contador if contador is not None else montar_contador_mensagens_reativacao(con),
        tem_controle=ArmazemGrupoReativacao(con).tem_controle,
        assinante=assinante if assinante is not None else partial(_assinante, con),
        sinais=(caixa if caixa is not None else CaixaDeSinais()).sinais,
        templates=sinteticos.templates,
        canal=itemgetter(0)(max(sinteticos.canais, key=itemgetter(1))),
        config_validador=config_validador,
        nomes_categoria=nomes_categoria if nomes_categoria is not None else ler_nomes(),
        relogio_monotonico=relogio_monotonico,
    )


def _por_card_no_cursor(card_ids: Sequence[str], cursor: Any) -> dict[str, dict[str, object]]:
    return ArmazemReativacaoMensagem(cursor).por_card(card_ids)


def _mensagens(con: Conexao, card_ids: Sequence[str]) -> dict[str, dict[str, object]]:
    return com_cursor(con, partial(_por_card_no_cursor, card_ids))


def _marca(con: Conexao, caixa: CaixaDeSinais | None) -> Hashable:
    """Marca do Estado e dos sinais recebidos: muda, a análise guardada vale de novo."""
    return (com_cursor(con, marca_da_reativacao), 0 if caixa is None else caixa.versao)


def montar_servico_reativacao(
    *,
    configuracao: ConfiguracaoViva,
    log: LogEstruturado,
    repositorio_cards: RepositorioCardsComVersao,
    pipeline: PipelineReativacao,
    con: Conexao,
    caixa: CaixaDeSinais | None = None,
    modo_simulado: Callable[[], bool] = lambda: True,
    data_referencia: Callable[[], date] | None = None,
) -> ServicoReativacao:
    """``ServicoReativacao`` das rotas ``/v1/reativacao/*``: pipeline, Montador de Card, Cards no
    ``RepositorioCards`` e leitura de ``reativacao_mensagem`` do Estado."""
    return ServicoReativacao(
        analisador=pipeline,
        montador=MontadorCard(log),
        log=log,
        repositorio_cards=repositorio_cards,
        ler_mensagens=partial(_mensagens, con),
        data_referencia=data_referencia
        if data_referencia is not None
        else partial(montar_data_da_carga, con),
        versao_config=lambda: configuracao.vigente().versao,
        agente_habilitado=lambda: configuracao.vigente().esta_habilitado(AGENTE_ID),
        modo_simulado=modo_simulado,
        marca_do_estado=partial(_marca, con, caixa),
    )


def montar_reativacao_da_app(
    *,
    configuracao: ConfiguracaoViva,
    log: LogEstruturado,
    repositorio_cards: RepositorioCardsComVersao,
    con: Conexao,
    barramento: Barramento,
    sinteticos: ConfigSinteticos,
    config_validador: ConfigValidadorMensagem,
    ambiente: str,
    lgpd_md: Path | None,
    gateway: GatewayLLM,
    assinante: Callable[[str, date], bool],
    nomes_categoria: Mapping[str, str],
    modo_simulado: Callable[[], bool] = lambda: True,
) -> ServicoReativacao:
    """O que ``app_do_ambiente`` liga: a caixa de sinais no Barramento, o pipeline e o serviço,
    com o mesmo Gateway (Orcamento_LLM) e o portão de assinatura do Mercado (F-D2)."""
    caixa = montar_caixa_de_sinais_reativacao(barramento)
    pipeline = montar_pipeline_reativacao(
        configuracao=configuracao,
        log=log,
        sinteticos=sinteticos,
        config_validador=config_validador,
        ambiente=ambiente,
        con=con,
        lgpd_md=lgpd_md,
        gateway=gateway,
        caixa=caixa,
        assinante=assinante,
        nomes_categoria=nomes_categoria,
    )
    return montar_servico_reativacao(
        configuracao=configuracao,
        log=log,
        repositorio_cards=repositorio_cards,
        pipeline=pipeline,
        con=con,
        caixa=caixa,
        modo_simulado=modo_simulado,
    )
