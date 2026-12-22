"""Regressão do espião de envio no Windows: o socketpair do ProactorEventLoop não é envio.

No Windows, ``socket.socketpair`` faz listen/connect em 127.0.0.1 para criar o self-pipe do
``ProactorEventLoop``. O espião aceita só esse connect; qualquer outro continua detectado
(Req 2.5, 23.5, 48.9).
"""

from __future__ import annotations

import socket

import pytest

from tests.api.ambiente_acoes import EnvioAoClienteDetectado, EspiaoDeEnvio


def test_socketpair_nao_e_registrado_como_envio() -> None:
    espiao = EspiaoDeEnvio()
    with espiao.ativo():
        a, b = socket.socketpair()
        try:
            a.sendall(b"x")
            assert b.recv(1) == b"x"
        finally:
            a.close()
            b.close()
    assert espiao.chamadas == []


@pytest.mark.parametrize("destino", [("127.0.0.1", 9), ("203.0.113.10", 80)])
@pytest.mark.parametrize("metodo", ["connect", "connect_ex"])
def test_connect_explicito_continua_detectado(destino: tuple[str, int], metodo: str) -> None:
    espiao = EspiaoDeEnvio()
    with espiao.ativo(), socket.socket() as s, pytest.raises(EnvioAoClienteDetectado):
        getattr(s, metodo)(destino)
    assert espiao.chamadas == [metodo]
