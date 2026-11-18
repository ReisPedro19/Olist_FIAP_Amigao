"""Autoverificação da infraestrutura de testes (Req 36.6, 9.3, 26.9)."""

from __future__ import annotations

import asyncio
import os
import socket
import subprocess
import sys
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


def test_rede_externa_bloqueada() -> None:
    with pytest.raises(RedeBloqueadaError):
        socket.create_connection(("203.0.113.1", 80))  # TEST-NET-3
    with pytest.raises(RedeBloqueadaError):
        socket.getaddrinfo("example.com", 80)
    with pytest.raises(RedeBloqueadaError), socket.socket() as s:
        s.connect(("203.0.113.1", 80))
    with pytest.raises(RedeBloqueadaError), socket.socket() as s:
        s.connect_ex(("203.0.113.1", 80))


def test_loopback_e_af_unix_permitidos() -> None:
    a, b = socket.socketpair()
    with a, b:
        a.sendall(b"ok")
        assert b.recv(2) == b"ok"
    servidor = socket.socket()
    with servidor:
        servidor.bind(("127.0.0.1", 0))
        servidor.listen(1)
        with socket.create_connection(servidor.getsockname()) as cliente:
            conexao, _ = servidor.accept()
            with conexao:
                cliente.sendall(b"x")
                assert conexao.recv(1) == b"x"
    assert socket.getaddrinfo("localhost", 80)


def test_asyncio_run_funciona() -> None:
    async def soma() -> int:
        await asyncio.sleep(0)
        return 1 + 1

    assert asyncio.run(soma()) == 2


def test_relogio_injetado(relogio: RelogioInjetado, data_referencia: date) -> None:
    assert relogio.hoje() == data_referencia == DATA_REFERENCIA_PADRAO
    antes = relogio.agora()
    assert relogio.agora() == antes
    relogio.avancar(days=1)
    assert relogio.hoje() == date(2018, 8, 30)


def test_profile_ativo_tem_ao_menos_100_exemplos() -> None:
    assert settings().max_examples >= MIN_EXEMPLOS


@pytest.mark.parametrize("perfil", ["ci", "padrao", "exaustivo"])
def test_todo_profile_tem_ao_menos_100_exemplos(perfil: str) -> None:
    assert settings.get_profile(perfil).max_examples >= MIN_EXEMPLOS


def test_hypothesis_profile_e_respeitada() -> None:
    perfil = os.environ.get("HYPOTHESIS_PROFILE")
    if perfil:
        assert settings().max_examples == settings.get_profile(perfil).max_examples
    env = {**os.environ, "HYPOTHESIS_PROFILE": "exaustivo"}
    saida = subprocess.run(
        [
            sys.executable,
            "-c",
            "import olist.perfis_hypothesis; from hypothesis import settings;"
            " print(settings().max_examples)",
        ],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert int(saida.stdout.strip()) == settings.get_profile("exaustivo").max_examples
    assert settings.get_profile("exaustivo").max_examples > MIN_EXEMPLOS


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


def test_duckdb_pequeno_escrita_nao_vaza_entre_testes_a(
    duckdb_pequeno: duckdb.DuckDBPyConnection,
) -> None:
    duckdb_pequeno.execute("CREATE TABLE escrita_vazada (x INTEGER)")
    duckdb_pequeno.execute("DELETE FROM olist_orders_dataset")


def test_duckdb_pequeno_escrita_nao_vaza_entre_testes_b(
    duckdb_pequeno: duckdb.DuckDBPyConnection,
) -> None:
    tabelas = {r[0] for r in duckdb_pequeno.execute("SHOW TABLES").fetchall()}
    assert "escrita_vazada" not in tabelas
    contagem = duckdb_pequeno.execute("SELECT count(*) FROM olist_orders_dataset").fetchone()
    assert contagem == (3,)
