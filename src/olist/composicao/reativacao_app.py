"""Efeitos das ações da Reativação na aplicação e a porta do limite mensal do S3 (tarefa 20.3;
ADR-008).

Sem regra de negócio: cada efeito do agente (``agentes.reativacao.acoes``) roda numa transação única
sobre a conexão do processo (``dados.transacao.em_transacao``, cursor novo por ação), como o
Mercado. ``reativacao_mensagem`` e ``opt_out`` entram na mesma transação: o opt-out deixa as duas
linhas ou nenhuma. ``v_politica_contato`` (temporária, por conexão) é criada no cursor da ação, e o
log do Reviews (20.12) e o evento ``grupo_controle_contaminado`` (R-16) vão ao Log_Estruturado do
processo. A configuração do S6 é a mesma do
``validador_texto`` do Serviço de Ações.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime
from functools import partial
from pathlib import Path
from typing import Any

from olist.agentes.reativacao.acoes import (
    ACOES_DA_REATIVACAO,
    DependenciasDasAcoes,
    EfeitoDaReativacao,
    GravadorMensagemComChave,
    RegistroContaminacaoNoLog,
    RegistroNoLogDoReviews,
    criar_efeitos,
)
from olist.agentes.reativacao.s1_elegibilidade import ParametrosElegibilidade
from olist.agentes.reativacao.s3_agendador import ContadorMensagensPorFuncao
from olist.agentes.reativacao.s6_validador import ConfigValidadorMensagem
from olist.agentes.reviews.adaptadores import GravadorOptOutPorFuncao
from olist.composicao.acoes import montar_efeitos_reativacao
from olist.composicao.amigao import Conexao, montar_data_da_carga
from olist.dados.estado import (
    ArmazemGrupoReativacao,
    ArmazemReativacaoMensagem,
    ErroEstado,
    criar_politica_contato,
)
from olist.dados.politica_contato import registrar_opt_out
from olist.dados.repositorio import RepositorioDuckDB
from olist.dados.retencao import chave_atual_da_carga
from olist.dados.transacao import com_cursor, em_transacao
from olist.nucleo.acoes import EfeitoAcao
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.observabilidade.log_estruturado import LogEstruturado, agora_utc

AGENTE_REATIVACAO = "reativacao"
AGENTE_AMIGAO = "amigao"


def _chave_id(cursor: Any) -> str:
    chave = chave_atual_da_carga(cursor)
    if chave is None:
        raise ErroEstado("sem chave_id da carga: não há como gravar a mensagem nem o opt-out")
    return chave


#: ``DependenciasDasAcoes`` com as portas que não dependem do cursor já preenchidas.
FabricaDependencias = Callable[..., DependenciasDasAcoes]


def _efeito_no_cursor(
    acao: str,
    fabrica: FabricaDependencias,
    ambiente: str,
    lgpd_md: Path | None,
    contexto: Any,
    cursor: Any,
) -> EfeitoDaReativacao:
    """Efeito da ação sobre um cursor só: ``reativacao_mensagem``, ``opt_out`` e a leitura de
    ``v_politica_contato`` entram na mesma transação."""
    criar_politica_contato(cursor, ambiente, lgpd_md=lgpd_md)
    chave = partial(_chave_id, cursor)
    efeitos = criar_efeitos(
        fabrica(
            mensagens=GravadorMensagemComChave(ArmazemReativacaoMensagem(cursor), chave),
            opt_out=GravadorOptOutPorFuncao(partial(registrar_opt_out, cursor), chave),
            grupo=ArmazemGrupoReativacao(cursor),
            fonte=RepositorioDuckDB(AGENTE_REATIVACAO, cursor),
        )
    )
    return efeitos[acao](contexto)


def _efeito_em_transacao(
    con: Conexao,
    acao: str,
    fabrica: FabricaDependencias,
    ambiente: str,
    lgpd_md: Path | None,
    contexto: Any,
) -> EfeitoDaReativacao:
    return em_transacao(con, partial(_efeito_no_cursor, acao, fabrica, ambiente, lgpd_md, contexto))


def _efeito_da_acao(
    con: Conexao, fabrica: FabricaDependencias, ambiente: str, lgpd_md: Path | None, acao: str
) -> Callable[[Any], EfeitoDaReativacao]:
    return partial(_efeito_em_transacao, con, acao, fabrica, ambiente, lgpd_md)


def _validade_vigente(configuracao: ConfiguracaoViva) -> int:
    valores = configuracao.vigente().efetiva(AGENTE_AMIGAO).valores
    return ParametrosElegibilidade.de_valores(valores).validade_atendimento_dias


def montar_validade_reclamacao(configuracao: ConfiguracaoViva) -> Callable[[], int]:
    """Prazo da reclamação em aberto na versão vigente (#405, Req 20.14): o mesmo
    Parametro_Calibravel do sinal ``atendimento_recentemente_aberto`` (D-O2), lido a cada ação."""
    return partial(_validade_vigente, configuracao)


def montar_efeitos_reativacao_da_app(
    *,
    con: Conexao,
    log: LogEstruturado,
    config_validador: ConfigValidadorMensagem,
    validade_reclamacao_dias: Callable[[], int],
    ambiente: str,
    lgpd_md: Path | None = None,
    data_referencia: Callable[[], date] | None = None,
    relogio: Callable[[], datetime] = agora_utc,
) -> Mapping[str, EfeitoAcao]:
    """Efeitos de ``aprovar``, ``editar``, ``rejeitar``, ``confirmar_reativacao`` e
    ``registrar_pedido_opt_out`` na porta do Serviço de Ações, cada um numa transação única sobre a
    conexão do processo. A Data_Referencia é a da carga, e ``relogio`` só data o ``opt_out``.
    As portas que dependem do cursor (armazéns, fonte) nascem no cursor de cada ação."""
    fabrica = partial(
        DependenciasDasAcoes,
        reviews=RegistroNoLogDoReviews(log),
        contaminacao=RegistroContaminacaoNoLog(log),
        config_validador=config_validador,
        instante=relogio,
        data_referencia=data_referencia
        if data_referencia is not None
        else partial(montar_data_da_carga, con),
        validade_reclamacao_dias=validade_reclamacao_dias,
    )
    por_acao = dict(
        zip(
            ACOES_DA_REATIVACAO,
            map(partial(_efeito_da_acao, con, fabrica, ambiente, lgpd_md), ACOES_DA_REATIVACAO),
            strict=True,
        )
    )
    return montar_efeitos_reativacao(por_acao)


def _aprovadas_no_cursor(
    clientes: Sequence[str], inicio: date, fim: date, cursor: Any
) -> list[tuple[str, str, date | None]]:
    return ArmazemReativacaoMensagem(cursor).aprovadas_entre(clientes, inicio=inicio, fim=fim)


def _aprovadas_entre(
    con: Conexao, clientes: Sequence[str], *, inicio: date, fim: date
) -> list[tuple[str, str, date | None]]:
    return com_cursor(con, partial(_aprovadas_no_cursor, clientes, inicio, fim))


def montar_contador_mensagens_reativacao(con: Conexao) -> ContadorMensagensPorFuncao:
    """Porta ``ContadorMensagensDoMes`` do S3 sobre ``reativacao_mensagem`` (R-17): as mensagens
    ``aprovada`` e ``contato_confirmado`` pelo mês civil de ``aprovada_em``, lidas num cursor
    próprio a cada chamada. O pipeline da Reativação (20.4) a recebe por argumento nomeado."""
    return ContadorMensagensPorFuncao(partial(_aprovadas_entre, con))
