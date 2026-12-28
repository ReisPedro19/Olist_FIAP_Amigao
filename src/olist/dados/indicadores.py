"""Indicadores de negócio e registro mensal em ``indicador_snapshot`` (tarefa 21.3).

Requisitos 25.1, 25.2, 25.5, 25.6, 25.7, 25.17 e 25.18. Decisões em
``docs/decisoes/indicadores.md``.

Todo número vem de ``sql/indicadores.sql`` (macro ``v_indicadores(ref, mes, minimo)``). Este
módulo só abre um cursor, cria nele as macros TEMP do script e lê o resultado. As fontes são as
Visões_Agente da Vitrine e ``caso_review`` do Estado: nenhuma tabela bruta de cliente, e a saída
só tem agregados. A Data_Referencia vem do chamador; nenhuma consulta lê a data atual.

``registrar_snapshot`` grava o período em ``indicador_snapshot`` numa transação: apaga as linhas
do mesmo (período, Data_Referencia) e insere as novas. Rodar de novo dá o mesmo resultado.
"""

from __future__ import annotations

from datetime import date
from typing import Final, NamedTuple

import duckdb

from olist.dados.estado import ALIAS_ESTADO, ErroEstado, tem_catalogo_estado, tem_tabela
from olist.dados.transacao import em_transacao
from olist.dados.visoes import AMOSTRA_MINIMA_PADRAO, SQL_INDICADORES, ler_sql

#: Tabela do Estado lida pela macro e tabela do Estado gravada pelo registro mensal.
TABELA_CASOS: Final = "caso_review"
TABELA_SNAPSHOT: Final = "indicador_snapshot"


class LinhaIndicador(NamedTuple):
    """Uma linha de ``v_indicadores``.

    ``unidade`` é ``taxa`` (em [0, 1]), ``nota`` (em [1, 5]), ``contagem`` ou ``indice``
    (Herfindahl, em (0, 1]). ``n`` é a população medida (clientes, pedidos, casos ou sellers).
    ``valor`` nulo vem com ``motivo``: ``sem_base`` ou ``amostra_baixa``. ``base`` e ``meta`` são
    número ou texto (``a calcular``, ``a definir``), ou nulos quando a base calculada foi suprimida.
    ``data_referencia`` é o corte do período: o menor entre o fim do mês e a Data_Referencia.
    """

    periodo: str
    indicador: str
    agente: str | None
    unidade: str
    n: int
    valor: float | None
    motivo: str | None
    base: float | str | None
    meta: float | str | None
    data_referencia: date


def _numero_ou_texto(numero: float | None, texto: str | None) -> float | str | None:
    return float(numero) if numero is not None else texto


def indicadores(
    con: duckdb.DuckDBPyConnection,
    data_referencia: date,
    *,
    mes: date | None = None,
    amostra_minima: int = AMOSTRA_MINIMA_PADRAO,
) -> list[LinhaIndicador]:
    """Linhas de ``v_indicadores`` do mês ``mes`` (padrão: o mês da Data_Referencia), na ordem do
    catálogo. Mês posterior ao da Data_Referencia não tem medição e devolve lista vazia. Exige o
    Estado anexado e migrado (``ErroEstado`` se faltar)."""
    if amostra_minima < 1:
        raise ValueError("amostra_minima deve ser maior que zero")
    inicio = (mes or data_referencia).replace(day=1)
    if inicio > data_referencia:
        return []
    if not tem_catalogo_estado(con) or not tem_tabela(con, TABELA_CASOS, ALIAS_ESTADO):
        raise ErroEstado("os indicadores exigem o Estado anexado e migrado")
    with con.cursor() as cursor:
        cursor.execute(ler_sql(SQL_INDICADORES))
        linhas = cursor.execute(
            "SELECT * FROM v_indicadores(?, ?, ?)", [data_referencia, inicio, amostra_minima]
        ).fetchall()
    return [
        LinhaIndicador(
            periodo=str(p),
            indicador=str(i),
            agente=a,
            unidade=str(u),
            n=int(n),
            valor=None if v is None else float(v),
            motivo=mo,
            base=_numero_ou_texto(bv, bt),
            meta=_numero_ou_texto(mv, mt),
            data_referencia=d,
        )
        for p, i, a, u, n, v, mo, bv, bt, mv, mt, d in linhas
    ]


def registrar_snapshot(
    con: duckdb.DuckDBPyConnection,
    data_referencia: date,
    *,
    mes: date | None = None,
    amostra_minima: int = AMOSTRA_MINIMA_PADRAO,
) -> list[LinhaIndicador]:
    """Calcula o período e grava em ``indicador_snapshot`` (Req 25.7). Idempotente: as linhas do
    mesmo (período, Data_Referencia de corte) são trocadas numa só transação. Devolve as linhas."""
    linhas = indicadores(con, data_referencia, mes=mes, amostra_minima=amostra_minima)
    if not tem_tabela(con, TABELA_SNAPSHOT, ALIAS_ESTADO):
        raise ErroEstado("o Estado não tem indicador_snapshot (migração 010)")

    # Nos dois comandos, alias e tabela são constantes do módulo; os valores vão como parâmetro.
    def gravar(cursor: duckdb.DuckDBPyConnection) -> None:
        for periodo, corte in sorted({(x.periodo, x.data_referencia) for x in linhas}):
            cursor.execute(
                f"DELETE FROM {ALIAS_ESTADO}.{TABELA_SNAPSHOT} "  # nosec B608
                "WHERE periodo = ? AND data_referencia = ?",
                [periodo, corte],
            )
        if linhas:
            cursor.executemany(
                f"INSERT INTO {ALIAS_ESTADO}.{TABELA_SNAPSHOT} "  # nosec B608
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        x.periodo,
                        x.indicador,
                        x.agente,
                        x.unidade,
                        x.n,
                        x.valor,
                        x.motivo,
                        x.base if isinstance(x.base, float) else None,
                        x.base if isinstance(x.base, str) else None,
                        x.meta if isinstance(x.meta, float) else None,
                        x.meta if isinstance(x.meta, str) else None,
                        x.data_referencia,
                    )
                    for x in linhas
                ],
            )

    em_transacao(con, gravar)
    return linhas


def seller_na_carga(con: duckdb.DuckDBPyConnection, seller_id: str) -> bool:
    """O seller existe na carga (``v_mercado_seller``, presente na Base_Carga e na Vitrine)?"""
    linha = con.execute(
        "SELECT 1 FROM v_mercado_seller WHERE seller_id = ? LIMIT 1", [seller_id]
    ).fetchone()
    return linha is not None


__all__ = ["LinhaIndicador", "indicadores", "registrar_snapshot", "seller_na_carga"]
