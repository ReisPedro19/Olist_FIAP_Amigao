"""Personas_Seller da demonstração lidas da carga (FUM-2; Req 37.3, 37.11; ADR-004).
DuckDB em memória, sem CSV real e sem data atual."""

from __future__ import annotations

import duckdb
import pytest

from olist.dados.personas import PersonasInvalidas, ler_ids_demo, personas_da_carga


def _carga(*, com_demanda: bool = True) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("CREATE TABLE sellers (seller_id VARCHAR, seller_state VARCHAR)")
    con.execute(
        "INSERT INTO sellers VALUES ('a', 'SP'), ('b', 'RJ'), ('c', 'MG'), ('d', NULL), "
        "('e', 'XX'), ('f', 'SP')"
    )
    con.execute("CREATE VIEW v_mercado_seller AS SELECT seller_id, seller_state FROM sellers")
    if com_demanda:
        con.execute("CREATE TABLE v_mercado_demanda (order_id VARCHAR, seller_id VARCHAR)")
        con.execute(
            "INSERT INTO v_mercado_demanda VALUES ('o1', 'c'), ('o2', 'c'), ('o2', 'c'), "
            "('o3', 'b'), ('o4', 'd'), ('o5', 'd'), ('o6', 'd'), ('o7', 'f')"
        )
    return con


def test_sem_lista_vem_os_de_mais_pedidos_com_desempate_por_id_e_uf_valida() -> None:
    # c: 2 pedidos distintos; b e f: 1; a: 0. d tem 3, mas sem UF; e tem UF fora das 27.
    assert personas_da_carga(_carga(), limite=4) == [
        ("c", "MG"),
        ("b", "RJ"),
        ("f", "SP"),
        ("a", "SP"),
    ]


def test_sem_visao_de_demanda_a_ordem_e_por_seller_id() -> None:
    assert personas_da_carga(_carga(com_demanda=False), limite=2) == [("a", "SP"), ("b", "RJ")]


def test_com_lista_vale_a_ordem_pedida() -> None:
    assert personas_da_carga(_carga(), ["f", "a"]) == [("f", "SP"), ("a", "SP")]


@pytest.mark.parametrize("ids", [["a", "zzz"], ["d"], ["e"]])
def test_id_fora_da_carga_ou_sem_uf_valida_recusa_a_subida(ids: list[str]) -> None:
    with pytest.raises(PersonasInvalidas, match="OLIST_SELLERS_DEMO"):
        personas_da_carga(_carga(), ids)


def test_carga_sem_sellers_nao_tem_persona_e_recusa_lista_explicita() -> None:
    vazia = duckdb.connect()
    assert personas_da_carga(vazia) == []
    with pytest.raises(PersonasInvalidas):
        personas_da_carga(vazia, ["a"])


def test_limite_precisa_ser_positivo() -> None:
    with pytest.raises(ValueError, match="limite"):
        personas_da_carga(_carga(), limite=0)


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        (None, None),
        ("", None),
        ("  , ", None),
        ("b, a ,b,,c", ("b", "a", "c")),
    ],
)
def test_ler_ids_demo(valor: str | None, esperado: tuple[str, ...] | None) -> None:
    assert ler_ids_demo(valor) == esperado
