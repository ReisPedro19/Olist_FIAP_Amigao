"""Montagem do Serviço de Ações e dos efeitos do Amigão (ADR-008; Req 2.5, 9.2, 9.4, 9.8).

Sem regra de negócio: liga os efeitos do agente à porta ``EfeitoAcao`` do Serviço de Ações. O
agente (``agentes.amigao.acoes``) não importa ``nucleo`` (ADR-003), então o adaptador que troca o
resultado do agente pelo ``ResultadoEfeito`` do Serviço mora aqui.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from datetime import datetime, timedelta
from typing import Any

from olist.agentes.amigao.acoes import EFEITOS as EFEITOS_DO_AMIGAO
from olist.agentes.amigao.acoes import EfeitoAmigao
from olist.agentes.mercado.acoes import EfeitoMercado, EfeitoReversaoMercado
from olist.agentes.reativacao.acoes import EfeitoReativacao
from olist.agentes.reativacao.s6_validador import ConfigValidadorMensagem
from olist.agentes.reativacao.s6_validador import (
    revalidar_texto_editado as revalidar_mensagem_editada,
)
from olist.agentes.reviews.acoes import EfeitoReview
from olist.agentes.reviews.pipeline import termos_por_tipo
from olist.agentes.reviews.s7_validador import ConfigValidadorReview, revalidar_texto_editado
from olist.api.montador_card import violacoes_do_card
from olist.api.publicador_descartado import PublicadorEventosDescartado
from olist.api.rotas.acoes import PublicadorCardSse
from olist.api.rotas.stream import PublicadorEventos
from olist.dados.categoria_canonica import ler_nomes
from olist.nucleo.acoes import (
    ContextoEfeito,
    ContextoReversao,
    EfeitoAcao,
    EfeitoReversao,
    RepositorioAcoesEmMemoria,
    RepositorioCards,
    RepositorioFeedbackEmMemoria,
    ResultadoEfeito,
    ResultadoReversao,
    ResultadoValidacaoTexto,
    ServicoAcoes,
    ValidadorTexto,
    efeitos_por_tipo_de_card,
)
from olist.nucleo.estados_card import TIPO_AMIGAO, TIPO_MERCADO, TIPO_REATIVACAO, TIPO_REVIEW
from olist.observabilidade.log_estruturado import LogEstruturado, agora_utc


def montar_efeito_acao(efeito: EfeitoAmigao) -> EfeitoAcao:
    """Adapta o efeito do Amigão à porta ``EfeitoAcao``. O Amigão não recusa por efeito: só os
    campos do log seguem ao Serviço."""
    return lambda contexto: _resultado(efeito, contexto)


def _resultado(efeito: EfeitoAmigao, contexto: ContextoEfeito) -> ResultadoEfeito:
    return ResultadoEfeito(detalhes_log=efeito(contexto).detalhes_log)


def montar_efeito_reviews(efeito: EfeitoReview) -> EfeitoAcao:
    """Adapta o efeito do Reviews à porta ``EfeitoAcao``. Copia ``recusa`` (contato bloqueado,
    #324): com ela o Serviço responde 422 ``ACAO_NAO_PERMITIDA`` sem aplicar a ação."""
    return lambda contexto: _resultado_reviews(efeito, contexto)


def _resultado_reviews(efeito: EfeitoReview, contexto: ContextoEfeito) -> ResultadoEfeito:
    resultado = efeito(contexto)
    return ResultadoEfeito(detalhes_log=resultado.detalhes_log, recusa=resultado.recusa)


def montar_efeitos_reviews(efeitos: Mapping[str, EfeitoReview]) -> Mapping[str, EfeitoAcao]:
    """Efeitos do Reviews (16.5: opt-out e tratamento) na porta do Serviço de Ações."""
    return dict(zip(efeitos, map(montar_efeito_reviews, efeitos.values()), strict=True))


def montar_efeito_mercado(efeito: EfeitoMercado) -> EfeitoAcao:
    """Adapta o efeito do Mercado à porta ``EfeitoAcao``: leva o log e, em ``seguir``, o
    ``rascunho_cadastro`` (Req 20.11)."""
    return lambda contexto: _resultado_mercado(efeito, contexto)


def _resultado_mercado(efeito: EfeitoMercado, contexto: ContextoEfeito) -> ResultadoEfeito:
    resultado = efeito(contexto)
    return ResultadoEfeito(
        detalhes_log=resultado.detalhes_log, rascunho_cadastro=resultado.rascunho_cadastro
    )


def montar_efeitos_mercado(efeitos: Mapping[str, EfeitoMercado]) -> Mapping[str, EfeitoAcao]:
    """Efeitos do Mercado (17.6: seguir, ignorar e registrar interesse) na porta do Serviço."""
    return dict(zip(efeitos, map(montar_efeito_mercado, efeitos.values()), strict=True))


def montar_efeito_reativacao(efeito: EfeitoReativacao) -> EfeitoAcao:
    """Adapta o efeito da Reativação à porta ``EfeitoAcao`` (20.3): leva o log, a recusa
    (``contato_bloqueado``) e os checks do S6 quando a mensagem do Card reprova no ``aprovar``."""
    return lambda contexto: _resultado_reativacao(efeito, contexto)


def _resultado_reativacao(efeito: EfeitoReativacao, contexto: ContextoEfeito) -> ResultadoEfeito:
    resultado = efeito(contexto)
    return ResultadoEfeito(
        detalhes_log=resultado.detalhes_log,
        recusa=resultado.recusa,
        texto_reprovado=resultado.texto_reprovado,
    )


def montar_efeitos_reativacao(
    efeitos: Mapping[str, EfeitoReativacao],
) -> Mapping[str, EfeitoAcao]:
    """Efeitos da Reativação (20.3: aprovar, editar, rejeitar, confirmar e opt-out) na porta."""
    return dict(zip(efeitos, map(montar_efeito_reativacao, efeitos.values()), strict=True))


def montar_efeito_reversao_mercado(efeito: EfeitoReversaoMercado) -> EfeitoReversao:
    """Adapta o efeito de reversão do Mercado à porta ``EfeitoReversao`` (18.15)."""
    return lambda contexto: _resultado_reversao_mercado(efeito, contexto)


def _resultado_reversao_mercado(
    efeito: EfeitoReversaoMercado, contexto: ContextoReversao
) -> ResultadoReversao:
    return ResultadoReversao(detalhes_log=efeito(contexto).detalhes_log)


def montar_efeitos_reversao_mercado(
    efeitos: Mapping[str, EfeitoReversaoMercado],
) -> Mapping[str, EfeitoReversao]:
    """Efeitos de reversão do Mercado (18.15: desfazer ``ignorar``) na porta do Serviço."""
    return dict(zip(efeitos, map(montar_efeito_reversao_mercado, efeitos.values()), strict=True))


def _order_id_do_caso(card: Mapping[str, Any]) -> str | None:
    """``corpo.order_id`` do caso, ou ``None`` (falha fechada: qualquer id no texto vaza)."""
    corpo = card.get("corpo")
    valor = corpo.get("order_id") if isinstance(corpo, Mapping) else None
    return valor if isinstance(valor, str) and valor else None


def montar_config_validador_mensagem(
    termos: Iterable[tuple[str, str]], nomes_categoria: Mapping[str, str] | None = None
) -> ConfigValidadorMensagem:
    """Configuração do S6 da Reativação: os termos ``proibido`` de ``sinteticos_termos``
    (``config/sinteticos.yaml``), os mesmos do S7 do Reviews (Req 13.6, 19.12), e os nomes de
    ``config/categorias_nome.yaml`` (``ler_nomes`` quando não vêm), para o S6 não contar o
    algarismo de "Casa e conforto (linha 2)" como número da oferta (Req 19.8)."""
    nomes = nomes_categoria if nomes_categoria is not None else ler_nomes()
    return ConfigValidadorMensagem.de_listas(
        termos_proibidos=termos_por_tipo(termos, "proibido"), nomes_categoria=nomes.values()
    )


def _corpo(card: Mapping[str, Any]) -> Mapping[str, Any] | None:
    corpo = card.get("corpo")
    return corpo if isinstance(corpo, Mapping) else None


def montar_validador_texto(
    config: ConfigValidadorReview,
    config_reativacao: ConfigValidadorMensagem | None = None,
) -> ValidadorTexto:
    """Validador do texto editado por ``tipo_card`` (R-13, Req 41.13, 43.10). O S7 atende o
    Reviews e o S6 atende a Reativação, com o cupom da oferta gravada no corpo do Card. Tipo sem
    validador ligado (inclusive a Reativação sem ``config_reativacao``) levanta ``LookupError``: o
    Serviço responde ``ERRO_INTERNO``, e o texto não passa sem validação."""

    def validar(*, tipo_card: str, texto: str, card: Mapping[str, Any]) -> ResultadoValidacaoTexto:
        if tipo_card == TIPO_REVIEW:
            resultado = revalidar_texto_editado(texto, config, order_id=_order_id_do_caso(card))
            return ResultadoValidacaoTexto(valida=resultado.aprovado, checks=resultado.checks)
        if tipo_card == TIPO_REATIVACAO and config_reativacao is not None:
            mensagem = revalidar_mensagem_editada(texto, _corpo(card), config_reativacao)
            return ResultadoValidacaoTexto(valida=mensagem.valida, checks=mensagem.checks)
        raise LookupError("sem validador de texto para este tipo de Card")

    return validar


def montar_efeitos_amigao() -> Mapping[str, EfeitoAcao]:
    """Efeitos das ações do Amigão, por tipo de ação, prontos para ``ServicoAcoes(efeitos=...)``."""
    return dict(
        zip(EFEITOS_DO_AMIGAO, map(montar_efeito_acao, EFEITOS_DO_AMIGAO.values()), strict=True)
    )


def montar_servico_acoes(
    *,
    log: LogEstruturado,
    repositorio_cards: RepositorioCards,
    correlacao: Callable[[], str],
    instante: Callable[[], datetime] = agora_utc,
    janela_reversao: Callable[[], timedelta] | None = None,
    efeitos_reviews: Mapping[str, EfeitoAcao] | None = None,
    efeitos_mercado: Mapping[str, EfeitoAcao] | None = None,
    efeitos_reversao_mercado: Mapping[str, EfeitoReversao] | None = None,
    validador_texto: ValidadorTexto | None = None,
    efeitos_reativacao: Mapping[str, EfeitoAcao] | None = None,
    acoes: RepositorioAcoesEmMemoria | None = None,
    feedback: RepositorioFeedbackEmMemoria | None = None,
    eventos: PublicadorEventos | None = None,
) -> ServicoAcoes:
    """Serviço de ``POST /v1/acoes`` com os efeitos do Amigão (13.4), do Reviews (17.4), do
    Mercado (18.7) e da Reativação (20.3). Os efeitos são escolhidos pelo tipo do Card
    (``efeitos_por_tipo_de_card``), porque ``aprovar``, ``editar``, ``rejeitar`` e
    ``registrar_pedido_opt_out`` existem no Reviews e na Reativação. ``validador_texto`` atende o
    ``editar`` do Reviews e da Reativação.

    ``eventos`` é o lado de escrita do SSE (``CanalEventosEmMemoria`` na app, FUM-3): o
    ``card.atualizado`` da ação chega a ``GET /v1/stream/eventos``. Sem ele, o publicador registra
    o evento no Log_Estruturado, sem o Card, e o descarta. Sem validador de texto, o ``editar``
    com texto falha com ``ERRO_INTERNO``.
    ``efeitos_reversao_mercado`` (18.15) apagam o interesse que o ``ignorar`` gravou quando o seller
    o desfaz: quem liga ``efeitos_mercado`` liga os dois, ou a linha de ``interesse_mercado`` fica.
    ``janela_reversao`` é a janela do "desfazer", lida da Configuracao_Global vigente. Sem ela vale
    o padrão do contrato. ``acoes`` e ``feedback`` são os repositórios que ``GET /v1/metricas``
    também lê (adoção e precisão, tarefa 21.2). Sem eles, o serviço cria os seus.
    """
    return ServicoAcoes(
        cards=repositorio_cards,
        acoes=acoes if acoes is not None else RepositorioAcoesEmMemoria(),
        feedback=feedback if feedback is not None else RepositorioFeedbackEmMemoria(),
        validar_card=violacoes_do_card,
        publicador=PublicadorCardSse(
            eventos if eventos is not None else PublicadorEventosDescartado(log, correlacao)
        ),
        log=log,
        instante=instante,
        efeitos=efeitos_por_tipo_de_card(
            {
                TIPO_AMIGAO: montar_efeitos_amigao(),
                TIPO_REVIEW: efeitos_reviews or {},
                TIPO_MERCADO: efeitos_mercado or {},
                TIPO_REATIVACAO: efeitos_reativacao or {},
            }
        ),
        validador_texto=validador_texto,
        janela_reversao=janela_reversao,
        efeitos_reversao=efeitos_reversao_mercado,
    )
