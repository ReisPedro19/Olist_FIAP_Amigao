"""Efeitos das ações do Mercado na aplicação: ``seguir``, ``ignorar``, ``registrar_interesse`` e o
"desfazer" de ``ignorar`` (tarefas 18.7, 18.8 e 18.15; ADR-008).

Sem regra de negócio: cada efeito do agente (``agentes.mercado.acoes``) roda numa transação única
sobre a conexão do processo (``dados.transacao.em_transacao``, cursor novo por ação) e é ligado à
porta do Serviço de Ações. A lista das ações reversíveis vem do agente.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime
from functools import partial
from typing import Any

from olist.agentes.mercado.acoes import (
    ACOES_DO_MERCADO,
    ACOES_REVERSIVEIS_DO_MERCADO,
    EfeitoDoMercado,
    ReversaoDoMercado,
    criar_efeitos,
    criar_efeitos_reversao,
)
from olist.composicao.acoes import montar_efeitos_mercado, montar_efeitos_reversao_mercado
from olist.composicao.amigao import Conexao
from olist.dados.estado import ArmazemInteresseMercado, ArmazemRascunhoCadastro
from olist.dados.repositorio import RepositorioDuckDB
from olist.dados.transacao import em_transacao
from olist.nucleo.acoes import EfeitoAcao, EfeitoReversao
from olist.observabilidade.log_estruturado import agora_utc

AGENTE_MERCADO = "mercado"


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
