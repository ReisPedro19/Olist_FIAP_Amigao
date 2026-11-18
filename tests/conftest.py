"""Infraestrutura comum de testes (Req 36.6, 9.3, 26.9).

- Bloqueio de sockets: a suíte roda sem rede, em Modo_Simulado.
- Relógio injetado e Data_Referencia fixa: nenhum teste depende da data atual.
- Profile Hypothesis ``ci`` com no mínimo 100 exemplos por propriedade.
- Banco DuckDB pequeno e sintético para testes de SQL.
"""

from __future__ import annotations

import socket
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any, NoReturn

import duckdb
import pytest
from hypothesis import HealthCheck, settings

from tests.relogio import DATA_REFERENCIA_PADRAO, RelogioInjetado

MIN_EXEMPLOS = 100
PASTA_FIXTURES = Path(__file__).parent / "fixtures"

settings.register_profile(
    "ci",
    max_examples=MIN_EXEMPLOS,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.load_profile("ci")


class RedeBloqueadaError(RuntimeError):
    """Tentativa de acesso à rede durante os testes."""


def _bloqueado(*_args: Any, **_kwargs: Any) -> NoReturn:
    raise RedeBloqueadaError("Acesso à rede bloqueado nos testes (Modo_Simulado).")


@pytest.fixture(scope="session", autouse=True)
def bloqueio_de_sockets() -> Iterator[None]:
    """Bloqueia conexões e resolução de nomes durante toda a sessão."""
    alvos = [
        (socket.socket, "connect"),
        (socket.socket, "connect_ex"),
        (socket, "create_connection"),
        (socket, "getaddrinfo"),
    ]
    originais = [(obj, nome, getattr(obj, nome)) for obj, nome in alvos]
    for obj, nome in alvos:
        setattr(obj, nome, _bloqueado)
    try:
        yield
    finally:
        for obj, nome, original in originais:
            setattr(obj, nome, original)


@pytest.fixture
def relogio() -> RelogioInjetado:
    return RelogioInjetado()


@pytest.fixture
def data_referencia() -> date:
    return DATA_REFERENCIA_PADRAO


@pytest.fixture(scope="session")
def duckdb_pequeno() -> Iterator[duckdb.DuckDBPyConnection]:
    """Conexão DuckDB em memória com o dataset sintético de fixture (somente leitura)."""
    con = duckdb.connect(":memory:")
    con.execute((PASTA_FIXTURES / "olist_pequeno.sql").read_text(encoding="utf-8"))
    try:
        yield con
    finally:
        con.close()
