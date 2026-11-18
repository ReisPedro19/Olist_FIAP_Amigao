"""Autoverificação da infraestrutura de testes (Req 36.6, 9.3, 26.9)."""

from __future__ import annotations

import socket
from datetime import date

import duckdb
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tests.conftest import MIN_EXEMPLOS, RedeBloqueadaError
from tests.geradores.datas import datas_referencia, dias_da_semana, viradas_de_ano
from tests.geradores.textos_pii import TextoComPII, textos_com_pii
from tests.geradores.ufs import UFS, ufs
from tests.relogio import DATA_REFERENCIA_PADRAO, RelogioInjetado


def test_socket_bloqueado() -> None:
    with pytest.raises(RedeBloqueadaError):
        socket.create_connection(("127.0.0.1", 9))
    with pytest.raises(RedeBloqueadaError):
        socket.getaddrinfo("example.com", 80)
    with pytest.raises(RedeBloqueadaError), socket.socket() as s:
        s.connect(("127.0.0.1", 9))


def test_relogio_injetado(relogio: RelogioInjetado, data_referencia: date) -> None:
    assert relogio.hoje() == data_referencia == DATA_REFERENCIA_PADRAO
    antes = relogio.agora()
    assert relogio.agora() == antes
    relogio.avancar(days=1)
    assert relogio.hoje() == date(2018, 8, 30)


def test_profile_ci_tem_ao_menos_100_exemplos() -> None:
    assert settings().max_examples >= MIN_EXEMPLOS


def test_duckdb_pequeno(duckdb_pequeno: duckdb.DuckDBPyConnection) -> None:
    contagens = duckdb_pequeno.execute(
        "SELECT (SELECT count(*) FROM olist_orders_dataset),"
        " (SELECT count(*) FROM olist_order_items_dataset)"
    ).fetchone()
    assert contagens == (3, 4)
    preco = duckdb_pequeno.execute(
        "SELECT price FROM olist_order_items_dataset WHERE order_id = 'o1'"
    ).fetchone()
    assert preco is not None and str(preco[0]) == "10.50"


def test_ufs_tem_27_unicas() -> None:
    assert len(UFS) == len(set(UFS)) == 27


@given(ufs)
def test_gerador_ufs(uf: str) -> None:
    assert uf in UFS


def test_geradores_cobrem_todos_os_dias_da_semana() -> None:
    @settings(max_examples=MIN_EXEMPLOS, database=None)
    @given(dias_da_semana)
    def coletar(d: date) -> None:
        vistos.add(d.weekday())

    vistos: set[int] = set()
    coletar()
    assert vistos == set(range(7))


@given(viradas_de_ano)
def test_viradas_de_ano(d: date) -> None:
    assert (d.month, d.day) in {(12, 31), (1, 1)}


@given(textos_com_pii())
def test_textos_pii_sinteticos(t: TextoComPII) -> None:
    assert t.pii
    for item in t.pii:
        assert item in t.texto
    for item in t.pii:
        if "@" in item:
            assert item.endswith("@example.com")
        if item.count(".") == 2 and item.endswith("-00"):
            assert item.startswith("000.")


def _amostra(estrategia: st.SearchStrategy[object]) -> list[object]:
    resultado: list[object] = []

    @settings(max_examples=30, derandomize=True, database=None)
    @given(estrategia)
    def coletar(x: object) -> None:
        resultado.append(x)

    coletar()
    return resultado


def test_geradores_deterministicos() -> None:
    assert _amostra(datas_referencia) == _amostra(datas_referencia)
    assert _amostra(textos_com_pii()) == _amostra(textos_com_pii())
    assert _amostra(ufs) == _amostra(ufs)
