"""Estado: tabela ``relatorio_semanal`` e ``ArmazemRelatorioSemanal`` (tarefa 18.6; ADR-007).

A migração 003 cria a tabela no catálogo ``estado`` (nunca pela Carga_CSV), a gravação substitui a
mesma chave e o relatório mais recente é o da maior Data_Referencia. Sem rede e sem data atual.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, date, datetime

import duckdb
import pytest

from olist.dados.estado import (
    ALIAS_ESTADO,
    ArmazemRelatorioSemanal,
    LinhaRelatorioSemanal,
    carga_id_da_carga,
    migracoes_aplicadas,
    preparar_estado,
)

TS = datetime(2018, 8, 23, 12, 0, tzinfo=UTC)


def _linha(
    seller: str = "s1",
    dia: date = date(2018, 8, 23),
    versao: int = 1,
    conteudo: str = '{"a":1}',
    gerado_em: datetime = TS,
) -> LinhaRelatorioSemanal:
    return LinhaRelatorioSemanal(seller, dia, versao, False, "{}", "null", conteudo, gerado_em)


@pytest.fixture
def con() -> Iterator[duckdb.DuckDBPyConnection]:
    conexao = duckdb.connect(":memory:")
    preparar_estado(conexao, None, "demo")
    yield conexao
    conexao.close()


def test_a_migracao_003_cria_a_tabela_no_estado(con: duckdb.DuckDBPyConnection) -> None:
    assert (3, "relatorio_semanal") in migracoes_aplicadas(con)
    colunas = [
        c[0]
        for c in con.execute(
            "SELECT column_name FROM information_schema.columns "
            f"WHERE table_catalog = '{ALIAS_ESTADO}' AND table_name = 'relatorio_semanal' "
            "ORDER BY ordinal_position"
        ).fetchall()
    ]
    assert colunas == [
        "seller_id",
        "data_referencia",
        "versao_config",
        "perfil_insuficiente",
        "ranking",
        "dados_log",
        "conteudo",
        "gerado_em",
    ]


def test_gravar_e_obter_devolvem_a_linha_em_primitivos(con: duckdb.DuckDBPyConnection) -> None:
    armazem = ArmazemRelatorioSemanal(con)
    armazem.gravar(_linha())
    obtida = armazem.obter("s1", date(2018, 8, 23), 1)
    assert obtida == _linha(gerado_em=TS.replace(tzinfo=None))  # o Estado guarda UTC sem fuso
    assert armazem.obter("s1", date(2018, 8, 23), 2) is None


def test_gravar_a_mesma_chave_substitui_a_linha(con: duckdb.DuckDBPyConnection) -> None:
    """Property 48: reexecutar a quinta deixa uma só linha por chave."""
    armazem = ArmazemRelatorioSemanal(con)
    armazem.gravar(_linha(conteudo='{"v":1}'))
    armazem.gravar(_linha(conteudo='{"v":2}'))
    armazem.gravar(_linha(versao=2))
    total = con.execute(f"SELECT count(*) FROM {ALIAS_ESTADO}.relatorio_semanal").fetchone()
    assert total == (2,)
    linha = armazem.obter("s1", date(2018, 8, 23), 1)
    assert linha is not None and linha.conteudo == '{"v":2}'


def test_mais_recente_usa_a_maior_data_e_depois_a_maior_versao(
    con: duckdb.DuckDBPyConnection,
) -> None:
    armazem = ArmazemRelatorioSemanal(con)
    armazem.gravar(_linha(dia=date(2018, 8, 16), versao=9))
    armazem.gravar(_linha(dia=date(2018, 8, 23), versao=1))
    armazem.gravar(_linha(dia=date(2018, 8, 23), versao=2))
    armazem.gravar(_linha(seller="s2", dia=date(2018, 8, 30)))
    recente = armazem.mais_recente("s1")
    assert recente is not None and (recente.data_referencia, recente.versao_config) == (
        date(2018, 8, 23),
        2,
    )
    assert armazem.mais_recente("sem-relatorio") is None


@pytest.mark.parametrize("campo,valor", [("seller_id", "  "), ("versao_config", 0)])
def test_a_tabela_recusa_chave_invalida(
    con: duckdb.DuckDBPyConnection, campo: str, valor: object
) -> None:
    linha = _linha()._replace(**{campo: valor})
    with pytest.raises(duckdb.ConstraintException):
        ArmazemRelatorioSemanal(con).gravar(linha)


def test_carga_id_da_carga_le_a_vitrine_ou_devolve_none() -> None:
    con = duckdb.connect(":memory:")
    assert carga_id_da_carga(con) is None
    con.execute(
        "CREATE TABLE carga_meta (carga_id VARCHAR, data_referencia DATE, chave_id VARCHAR)"
    )
    assert carga_id_da_carga(con) is None
    con.execute(
        "INSERT INTO carga_meta VALUES ('c-1', '2018-08-01', 'k'), ('c-2', '2018-08-23', 'k')"
    )
    assert carga_id_da_carga(con) == "c-2"
    con.close()
