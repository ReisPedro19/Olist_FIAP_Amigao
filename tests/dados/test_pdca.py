"""``pdca_checkpoint`` no Estado da Plataforma (tarefa 21.4; migração 011; Req 22.4, 22.12).

O Estado é anexado em memória e migrado. Confere a ida e volta pelo ``ArmazemPdcaCheckpoint``,
os CHECKs da tabela (um checkpoint por mês, fechamento com responsável e data), a falha sem a
migração e a ausência de colunas de pessoa (retenção e eliminação em
``docs/governanca/lgpd.md``).
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from pathlib import Path

import duckdb
import pytest

from olist.dados.estado import ErroEstado, migracoes_disponiveis, preparar_estado
from olist.dados.pdca import TABELA_PDCA, ArmazemPdcaCheckpoint
from olist.observabilidade.pdca import (
    Checkpoint,
    RepositorioPdcaSql,
    RevisaoParametro,
    para_linha,
)

RAIZ = Path(__file__).resolve().parents[2]
REF = date(2018, 10, 17)


@pytest.fixture
def con() -> Iterator[duckdb.DuckDBPyConnection]:
    c = duckdb.connect(":memory:")
    preparar_estado(c, None, "demo")
    yield c
    c.close()


def _checkpoint(**campos: object) -> Checkpoint:
    base = Checkpoint(
        id="pdca-2018-09",
        mes="2018-09",
        data_referencia=REF,
        versao_config=1,
        retrato={"periodo": "2018-09", "indicadores": [{"indicador": "recompra", "valor": 0.03}]},
        parametros=(
            RevisaoParametro("mercado.ranking.limiar_concentracao", 0.675),
            RevisaoParametro("global.ia_habilitada", True, "mantido", None, "admin-demo", REF),
            RevisaoParametro("global.retencao_dias.opt_out", None),
        ),
    )
    return replace(base, **campos)  # type: ignore[arg-type]


def test_migracao_011_e_a_seguinte_a_010() -> None:
    versoes = [v for v, _, _ in migracoes_disponiveis()]
    assert versoes.index(11) == versoes.index(10) + 1


def test_armazem_ida_e_volta_e_troca_a_linha_do_mesmo_mes(con: duckdb.DuckDBPyConnection) -> None:
    repo = RepositorioPdcaSql(ArmazemPdcaCheckpoint(con))
    aberto = _checkpoint()
    repo.gravar(aberto)
    assert repo.obter("pdca-2018-09") == aberto
    fechado = replace(
        aberto,
        decisoes={"plan": "p", "do": "d", "check": "c", "act": "a"},
        versoes_aprovadas=(2,),
        fechado=True,
        responsavel="admin-demo",
        fechado_em=date(2018, 10, 20),
    )
    repo.gravar(fechado)
    repo.gravar(_checkpoint(id="pdca-2018-08", mes="2018-08"))
    assert repo.obter("pdca-2018-09") == fechado
    assert [c.id for c in repo.listar()] == ["pdca-2018-08", "pdca-2018-09"]
    total = con.execute(f"SELECT count(*) FROM estado.{TABELA_PDCA}").fetchone()
    assert total == (2,)


@pytest.mark.parametrize(
    "campos",
    [
        {"id": "pdca-2018-08"},  # id de outro mês
        {"id": "pdca-2018-13", "mes": "2018-13"},
        {"fechado": True},  # fechado sem data nem responsável
        {"fechado": True, "fechado_em": date(2018, 10, 20)},  # sem responsável
        {"fechado_em": date(2018, 10, 20)},  # data sem fechar
        {"responsavel": "  "},
        {"versao_config": -1},
    ],
)
def test_checks_da_tabela_recusam_linha_incoerente(
    con: duckdb.DuckDBPyConnection, campos: dict[str, object]
) -> None:
    armazem = ArmazemPdcaCheckpoint(con)
    with pytest.raises(duckdb.ConstraintException):
        armazem.gravar(para_linha(_checkpoint(**campos)))
    assert armazem.listar() == []


def test_sem_a_migracao_o_armazem_falha_com_erro_de_estado() -> None:
    c = duckdb.connect(":memory:")
    c.execute("ATTACH ':memory:' AS estado")
    armazem = ArmazemPdcaCheckpoint(c)
    with pytest.raises(ErroEstado, match="011"):
        armazem.listar()
    with pytest.raises(ErroEstado, match="011"):
        armazem.gravar(para_linha(_checkpoint()))


def test_tabela_nao_tem_coluna_de_pessoa_e_consta_da_politica_de_retencao(
    con: duckdb.DuckDBPyConnection,
) -> None:
    colunas = {
        linha[0]
        for linha in con.execute(
            "SELECT column_name FROM duckdb_columns() "
            "WHERE database_name = 'estado' AND table_name = ?",
            [TABELA_PDCA],
        ).fetchall()
    }
    assert colunas.isdisjoint({"cliente_pseudo", "order_id", "seller_id", "customer_unique_id"})
    lgpd = (RAIZ / "docs" / "governanca" / "lgpd.md").read_text(encoding="utf-8")
    linha = next(li for li in lgpd.splitlines() if li.startswith("| `pdca_checkpoint` |"))
    assert "migração 011" in linha and "eliminação do Titular" in linha
