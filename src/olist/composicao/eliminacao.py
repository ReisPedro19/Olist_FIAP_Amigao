"""Montagem do serviço de eliminação de titular (ADR-006, ADR-008; Req 47.4)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Any

from olist.dados.estado import ErroEstado, data_referencia_da_carga
from olist.dados.retencao import (
    RegistroLog,
    ResultadoEliminacao,
    TabelaLog,
    eliminar_titular,
    tabelas_duckdb,
)
from olist.observabilidade.log_estruturado import RepositorioLogEmMemoria

Conexao = Any


def montar_servico_eliminacao(
    con: Conexao,
    *,
    registro: RegistroLog,
    repositorio_log: RepositorioLogEmMemoria,
    data_referencia: Callable[[], date | None] | None = None,
) -> Callable[..., ResultadoEliminacao]:
    """Serviço de ``POST /v1/admin/titulares/{p}/eliminacao`` sobre o Estado (ADR-006; Req 47.4).

    Liga ``dados.retencao`` à conexão única do processo. As tabelas são lidas a cada pedido, então
    só entram as que têm DDL no Estado. O pseudônimo nunca vai ao log nem à resposta. Sem
    Data_Referencia (nem injetada, nem em ``carga_meta`` ou ``qualidade_carga``) o pedido falha,
    sem usar a data atual.
    """
    fonte = data_referencia or (lambda: data_referencia_da_carga(con))

    def servico(*, cliente_pseudo: str, ator: str, correlacao: str) -> ResultadoEliminacao:
        dia = fonte()
        if dia is None:
            raise ErroEstado("sem Data_Referencia: rode a Carga_CSV ou informe a data")
        return eliminar_titular(
            cliente_pseudo=cliente_pseudo,
            tabelas=[*tabelas_duckdb(con), TabelaLog.em_memoria(repositorio_log)],
            data_referencia=dia,
            registro=registro,
            correlacao=correlacao,
            ator=ator,
        )

    return servico
