"""Montagem de ``GET`` e ``POST /v1/admin/pdca`` (tarefa 21.4; ADR-008).

Liga o ``ServicoPdca`` à conexão única (``pdca_checkpoint`` e ``indicador_snapshot`` no Estado),
à configuração viva, ao ``ServicoMetricas`` da aplicação e ao Log_Estruturado. Sem regra de
negócio: cada função só lê as entradas e chama a camada que calcula. A Data_Referencia é a da
carga, salvo ``data_referencia`` injetada. Nada lê a data atual.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date
from typing import Any

from olist.api.rotas.metricas import ServicoMetricas
from olist.api.rotas.pdca import ServicoPdcaApi, montar_retrato
from olist.dados.estado import data_referencia_da_carga
from olist.dados.indicadores import LinhaIndicador, registrar_snapshot
from olist.dados.pdca import ArmazemPdcaCheckpoint
from olist.dados.transacao import com_cursor
from olist.nucleo.barramento import TIPOS_AUTORIZADOS
from olist.nucleo.configuracao.heranca import ID_GLOBAL
from olist.nucleo.configuracao.parametros import parametros_da_versao
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.observabilidade.log_estruturado import EntradaLog, FiltroLog, LogEstruturado
from olist.observabilidade.pdca import (
    EVENTO_RANKING_S3,
    RepositorioPdca,
    RepositorioPdcaSql,
    ServicoPdca,
)

Conexao = Any


def montar_servico_pdca(
    *,
    con: Conexao,
    configuracao: ConfiguracaoViva,
    log: LogEstruturado,
    metricas: ServicoMetricas,
    data_referencia: Callable[[], date | None] | None = None,
    repositorio: RepositorioPdca | None = None,
) -> ServicoPdcaApi:
    """Fontes do checkpoint. O retrato grava o snapshot dos indicadores do mês
    (``registrar_snapshot``, IN-P13) com a ``amostra_minima`` da Configuracao_Global vigente.
    ``repositorio`` troca a tabela do Estado (testes)."""
    fonte = data_referencia or (lambda: com_cursor(con, data_referencia_da_carga))

    def gravar_indicadores(corte: date, mes: date) -> Sequence[LinhaIndicador]:
        limites = configuracao.vigente().efetiva(ID_GLOBAL).valores["limites"]
        return registrar_snapshot(
            con, corte, mes=mes, amostra_minima=int(limites["amostra_minima"])
        )

    def entradas_s3() -> Iterable[EntradaLog]:
        return log.consultar(FiltroLog(evento=EVENTO_RANKING_S3))

    def retrato(mes: date, corte: date) -> Mapping[str, Any]:
        return montar_retrato(
            mes,
            corte,
            indicadores=gravar_indicadores,
            metricas=metricas,
            entradas_log=entradas_s3,
            caminhos_sinais=TIPOS_AUTORIZADOS,
        )

    def parametros(versao: int | None) -> tuple[int, Mapping[str, Any]]:
        return parametros_da_versao(configuracao, versao)

    return ServicoPdcaApi(
        data_referencia=fonte,
        pdca=ServicoPdca(
            repositorio=repositorio or RepositorioPdcaSql(ArmazemPdcaCheckpoint(con)),
            parametros=parametros,
            retrato=retrato,
            log=log,
        ),
    )


__all__ = ["montar_servico_pdca"]
