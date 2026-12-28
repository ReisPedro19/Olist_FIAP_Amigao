"""``v_linhas_base`` e ``qualidade_linha_base`` em dados pequenos (Req 25.8 a 25.16, 25.19).

Os valores sobre o dataset completo ficam em ``tests/exemplos/test_linhas_base.py`` (tarefa 5.5).
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from olist.dados.carga_csv import carregar, formatar_relatorio
from olist.dados.linhas_base import REFERENCIAS, LinhaBase
from tests.dados.csv_util import escrever_csv, origem_vazia

C = "2018-01-10 12:00:00"
EST = "2018-01-20 00:00:00"
NO_PRAZO = "2018-01-15 00:00:00"
ATRASO = "2018-01-22 00:00:00"


@pytest.fixture
def origem(tmp_path: Path) -> Path:
    """u1 compra 2 vezes; u2 e u3 compram 1 vez. s1 vende mais que s2."""
    pasta = tmp_path / "csv"
    pasta.mkdir()
    o = origem_vazia(pasta)
    escrever_csv(
        o, "customers", "c1,u1,01,x,SP", "c1b,u1,01,x,SP", "c2,u2,01,x,RJ", "c3,u3,01,x,MG"
    )
    escrever_csv(o, "sellers", "s1,01,x,SP", "s2,01,x,SP")
    escrever_csv(
        o,
        "orders",
        f"o1,c1,delivered,{C},,,{ATRASO},{EST}",
        f"o2,c1b,delivered,{C},,,{NO_PRAZO},{EST}",
        f"o3,c2,delivered,{C},,,{ATRASO},{EST}",
        f"o4,c3,canceled,{C},,,,{EST}",
    )
    escrever_csv(
        o,
        "order_items",
        f"o1,1,p1,s1,{C},90.00,1.00",
        f"o2,1,p1,s1,{C},5.00,1.00",
        f"o3,1,p1,s2,{C},5.00,1.00",
    )
    escrever_csv(
        o,
        "order_payments",
        "o1,1,boleto,1,30.00",
        "o2,1,boleto,1,10.00",
        "o3,1,boleto,1,60.00",
    )
    escrever_csv(
        o,
        "order_reviews",
        f"r1,o1,1,,,{C},{C}",
        f"r1b,o1,2,,,{C},{C}",  # o1 tem duas avaliações: entra com a média 1,5
        f"r2,o2,5,,,{C},{C}",
        f"r3,o3,4,,,{C},{C}",
    )
    return o


def _por_nome(linhas: tuple[LinhaBase, ...]) -> dict[str, LinhaBase]:
    return {x.linha_base: x for x in linhas}


def test_valores_calculados_seguem_as_formulas(origem: Path, tmp_path: Path) -> None:
    """Req 25.9 a 25.16 sobre um exemplo calculado à mão."""
    lb = _por_nome(carregar(origem, banco=tmp_path / "o.duckdb").linhas_base)
    assert (lb["recompra"].numerador, lb["recompra"].n) == (1, 3)
    assert lb["recompra"].valor_calculado == pytest.approx(100 / 3)
    assert lb["compra_unica"].valor_calculado == pytest.approx(200 / 3)
    assert lb["receita_recorrente"].valor_calculado == pytest.approx(40.0)  # (30 + 10) / 100
    assert lb["pedidos_entregues"].valor_calculado == pytest.approx(75.0)
    # atrasados (Atraso_KPI): o1 com média 1,5 e o3 com 4
    assert lb["nota_atrasados"].valor_calculado == pytest.approx(2.75)
    assert lb["nota_atrasados"].n == 2
    assert lb["nota_no_prazo"].valor_calculado == pytest.approx(5.0)
    assert lb["avaliacoes_baixas_atrasados"].valor_calculado == pytest.approx(50.0)
    # top 10% de 2 sellers = ceil(0,2) = 1 seller (s1, 95 de 100)
    assert lb["concentracao_top10_sellers"].valor_calculado == pytest.approx(95.0)
    assert lb["concentracao_top10_sellers"].numerador == 1


def test_qualidade_linha_base_gravada_com_diferenca(origem: Path, tmp_path: Path) -> None:
    """Req 25.19: valor calculado, referência, diferença e unidade por linha de base."""
    banco = tmp_path / "o.duckdb"
    carregar(origem, banco=banco)
    con = duckdb.connect(str(banco), read_only=True)
    try:
        linhas = con.execute(
            "SELECT carga_id, linha_base, valor_calculado, valor_referencia, diferenca, unidade, "
            "dentro_tolerancia FROM qualidade_linha_base ORDER BY linha_base"
        ).fetchall()
    finally:
        con.close()
    assert sorted(r[1] for r in linhas) == sorted(REFERENCIAS)
    assert len({r[0] for r in linhas}) == 1 and linhas[0][0].startswith("carga_")
    for _, nome, calculado, referencia, diferenca, unidade, dentro in linhas:
        assert (referencia, unidade) == REFERENCIAS[nome]
        assert diferenca == pytest.approx(calculado - referencia)
        assert dentro is False  # o exemplo pequeno não reproduz o dataset


def test_recalculo_e_idempotente(origem: Path, tmp_path: Path) -> None:
    """Req 27.12: a mesma entrada gera a mesma qualidade_linha_base, com o mesmo carga_id."""
    banco = tmp_path / "o.duckdb"
    conteudos = []
    for _ in range(2):
        carregar(origem, banco=banco)
        con = duckdb.connect(str(banco), read_only=True)
        try:
            conteudos.append(
                con.execute("SELECT * FROM qualidade_linha_base ORDER BY ALL").fetchall()
            )
        finally:
            con.close()
    assert conteudos[0] == conteudos[1]


def test_sem_data_referencia_no_calculo(origem: Path, tmp_path: Path) -> None:
    """Req 25.8: mudar a Data_Referencia não muda as linhas de base."""
    a = carregar(origem, banco=tmp_path / "a.duckdb", data_referencia="2017-01-01").linhas_base
    b = carregar(origem, banco=tmp_path / "b.duckdb", data_referencia="2018-12-31").linhas_base
    assert [(x.linha_base, x.valor_calculado, x.n) for x in a] == [
        (x.linha_base, x.valor_calculado, x.n) for x in b
    ]


def test_dataset_vazio_da_dados_insuficientes(tmp_path: Path) -> None:
    """Sem linhas, o valor fica nulo e o relatório diz "dados insuficientes" (Req 26.4)."""
    relatorio = carregar(origem_vazia(tmp_path), banco=tmp_path / "o.duckdb")
    assert all(x.valor_calculado is None and not x.dentro_tolerancia for x in relatorio.linhas_base)
    assert "dados insuficientes" in formatar_relatorio(relatorio)


def test_sem_banco_nao_calcula(origem: Path) -> None:
    assert carregar(origem).linhas_base == ()


def _origem_um_cliente(tmp_path: Path, pedidos: int) -> Path:
    """Um cliente (u1) com ``pedidos`` pedidos, um só seller e R$ 0,69 em preço e pagamento."""
    pasta = tmp_path / "csv"
    pasta.mkdir()
    o = origem_vazia(pasta)
    ids = [f"o{i}" for i in range(1, pedidos + 1)]
    escrever_csv(o, "customers", *(f"c{i},u1,01,x,SP" for i in range(1, pedidos + 1)))
    escrever_csv(o, "sellers", "s1,01,x,SP")
    escrever_csv(
        o,
        "orders",
        *(f"{p},c{i},delivered,{C},,,{NO_PRAZO},{EST}" for i, p in enumerate(ids, 1)),
    )
    escrever_csv(o, "order_items", f"{ids[0]},1,p1,s1,{C},0.69,0.00")
    escrever_csv(o, "order_payments", f"{ids[0]},1,boleto,1,0.69")
    return o


def test_sem_pagamento_recorrente_a_receita_recorrente_e_zero(tmp_path: Path) -> None:
    """Req 25.11: sem cliente recorrente a receita recorrente é 0 p.p., e não nula."""
    lb = _por_nome(
        carregar(_origem_um_cliente(tmp_path, 1), banco=tmp_path / "o.duckdb").linhas_base
    )
    assert lb["receita_recorrente"].valor_calculado == 0.0
    assert (lb["receita_recorrente"].numerador, lb["receita_recorrente"].n) == (0, 1)


def test_todo_pagamento_recorrente_da_100_exato(tmp_path: Path) -> None:
    """Req 25.11 e 25.16: a / a dá 100 p.p. exato em DOUBLE (antes, 100,00000000000001)."""
    lb = _por_nome(
        carregar(_origem_um_cliente(tmp_path, 2), banco=tmp_path / "o.duckdb").linhas_base
    )
    assert lb["receita_recorrente"].valor_calculado == 100.0
    assert lb["concentracao_top10_sellers"].valor_calculado == 100.0
