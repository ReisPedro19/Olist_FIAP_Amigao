"""Infraestrutura comum de testes (Req 36.6, 9.3, 26.9).

- Bloqueio de rede externa: a suíte roda sem rede, em Modo_Simulado. Loopback e
  AF_UNIX seguem permitidos (o asyncio no Windows usa socketpair em loopback).
- Relógio injetado e Data_Referencia fixa: nenhum teste depende da data atual.
- Profiles Hypothesis: registrados só pelo plugin ``olist.perfis_hypothesis``
  (``HYPOTHESIS_PROFILE`` é respeitada); todos com no mínimo 100 exemplos.
- Banco DuckDB pequeno e sintético para testes de SQL.
"""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any, NoReturn

import duckdb
import pytest

from tests.relogio import DATA_REFERENCIA_PADRAO, RelogioInjetado

MIN_EXEMPLOS = 100
PASTA_FIXTURES = Path(__file__).parent / "fixtures"


class RedeBloqueadaError(RuntimeError):
    """Tentativa de acesso a rede externa durante os testes."""


def host_e_loopback(host: object) -> bool:
    """True para ``localhost`` e IPs de loopback (127.0.0.0/8, ::1)."""
    if isinstance(host, bytes):
        host = host.decode("ascii", "ignore")
    if not isinstance(host, str):
        return False
    if host.lower() in {"localhost", "localhost.localdomain"}:
        return True
    try:
        return ipaddress.ip_address(host.split("%", 1)[0]).is_loopback
    except ValueError:
        return False


def _bloquear(destino: object) -> NoReturn:
    raise RedeBloqueadaError(
        f"Acesso a rede externa bloqueado nos testes (Modo_Simulado): {destino!r}."
    )


def _checar_endereco(sock: socket.socket, endereco: object) -> None:
    if sock.family == getattr(socket, "AF_UNIX", object()):
        return
    host = endereco[0] if isinstance(endereco, tuple) and endereco else endereco
    if not host_e_loopback(host):
        _bloquear(endereco)


@pytest.fixture(scope="session", autouse=True)
def bloqueio_de_sockets() -> Iterator[None]:
    """Bloqueia destinos externos (conexão e resolução de nomes) na sessão.

    Permite AF_UNIX e loopback, necessários ao asyncio, a httpx/ASGI e ao uvicorn.
    """
    connect = socket.socket.connect
    connect_ex = socket.socket.connect_ex
    getaddrinfo = socket.getaddrinfo

    def connect_guardado(self: socket.socket, endereco: Any) -> Any:
        _checar_endereco(self, endereco)
        return connect(self, endereco)

    def connect_ex_guardado(self: socket.socket, endereco: Any) -> Any:
        _checar_endereco(self, endereco)
        return connect_ex(self, endereco)

    def getaddrinfo_guardado(host: Any, *args: Any, **kwargs: Any) -> Any:
        if host is not None and host != "" and not host_e_loopback(host):
            _bloquear(host)
        return getaddrinfo(host, *args, **kwargs)

    socket.socket.connect = connect_guardado  # type: ignore[method-assign]
    socket.socket.connect_ex = connect_ex_guardado  # type: ignore[method-assign]
    socket.getaddrinfo = getaddrinfo_guardado  # type: ignore[assignment]
    try:
        yield
    finally:
        socket.socket.connect = connect  # type: ignore[method-assign]
        socket.socket.connect_ex = connect_ex  # type: ignore[method-assign]
        socket.getaddrinfo = getaddrinfo


@pytest.fixture
def relogio() -> RelogioInjetado:
    return RelogioInjetado()


@pytest.fixture
def data_referencia() -> date:
    return DATA_REFERENCIA_PADRAO


@pytest.fixture
def duckdb_pequeno() -> Iterator[duckdb.DuckDBPyConnection]:
    """DuckDB em memória com o dataset sintético; um banco novo por teste."""
    con = duckdb.connect(":memory:")
    con.execute((PASTA_FIXTURES / "olist_pequeno.sql").read_text(encoding="utf-8"))
    try:
        yield con
    finally:
        con.close()
