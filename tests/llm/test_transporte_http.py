"""Transporte HTTP dos adaptadores reais (tarefa 23.1; Req 32.1, 32.4, 33.2).

Os testes de rede usam um servidor em ``127.0.0.1`` aberto pelo próprio teste. O bloqueio de
sockets da suíte (``tests/conftest.py``) só permite loopback, então nada sai da máquina.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from olist.llm.adaptadores.transporte import (
    FalhaTransporte,
    PedidoHTTP,
    TransporteHTTP,
    destino_da_url,
    host_loopback,
)

SEGREDO = "valor-ficticio-de-teste-Xq9Zk7"


@dataclass
class Roteiro:
    status: int = 200
    corpo: bytes = b'{"ok": true}'
    cabecalhos: dict[str, str] = field(default_factory=lambda: {"Content-Type": "application/json"})
    espera_s: float = 0.0
    recebidos: list[tuple[str, str, dict[str, str], bytes]] = field(default_factory=list)


@pytest.fixture
def servidor() -> Iterator[tuple[str, Roteiro]]:
    roteiro = Roteiro()

    class Tratador(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            tamanho = int(self.headers.get("Content-Length") or 0)
            corpo = self.rfile.read(tamanho)
            roteiro.recebidos.append((self.command, self.path, dict(self.headers.items()), corpo))
            if roteiro.espera_s:
                time.sleep(roteiro.espera_s)
            self.send_response(roteiro.status)
            for nome, valor in roteiro.cabecalhos.items():
                self.send_header(nome, valor)
            self.send_header("Content-Length", str(len(roteiro.corpo)))
            self.end_headers()
            self.wfile.write(roteiro.corpo)

        def log_message(self, *_args: object) -> None:
            return None

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Tratador)
    httpd.daemon_threads = True
    linha = threading.Thread(target=httpd.serve_forever, args=(0.01,), daemon=True)
    linha.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}", roteiro
    finally:
        httpd.shutdown()
        httpd.server_close()


def _pedido(url: str, **cabecalhos: str) -> PedidoHTTP:
    # O servidor do teste fica no loopback: só um Perfil_Local fala com ele (tarefa 23.2).
    return PedidoHTTP(
        url=url,
        cabecalhos={"Content-Type": "application/json", **cabecalhos},
        corpo=b'{"pergunta": "oi"}',
        timeout_s=2.0,
        local=True,
    )


# ---------------------------------------------------------------------------------------------
# URL
# ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("url", "local"),
    [
        ("https://api.openai.com/v1/chat/completions", False),
        ("https://recurso.openai.azure.com/openai/v1/chat/completions", False),
        ("http://localhost:11434/api/chat", True),
        ("http://127.0.0.1:8000/v1/chat/completions", True),
        ("http://[::1]:8000/v1/chat/completions", True),
        ("https://localhost:8443/v1/chat/completions", True),
    ],
)
def test_url_aceita(url: str, local: bool) -> None:
    destino_da_url(url, local=local)


@pytest.mark.parametrize(
    "url",
    [
        "http://api.openai.com/v1/chat/completions",  # http fora do loopback
        "http://localhost.exemplo.com/api/chat",
        "ftp://127.0.0.1/x",
        "file:///etc/passwd",
        "https://usuario:senha@api.openai.com/v1",
        "https://usuario@api.openai.com/v1",
        "https://api.openai.com/v1?key=abc",
        "https://api.openai.com/v1#x",
        "https:///sem-host",
        "https://api.openai.com:porta/v1",
    ],
)
def test_url_recusada(url: str) -> None:
    for local in (False, True):
        with pytest.raises(FalhaTransporte) as capturado:
            destino_da_url(url, local=local)
        assert capturado.value.motivo == "url_recusada"
        assert url not in str(capturado.value)


@pytest.mark.parametrize(
    ("url", "local"),
    [
        # http só para loopback de Perfil_Local (tarefa 23.2).
        ("http://localhost:11434/api/chat", False),
        ("http://127.0.0.1:8000/v1/chat/completions", False),
        # Perfil_Local só aponta para loopback (perfil_llm.json, T-09).
        ("https://api.openai.com/v1/chat/completions", True),
        ("http://10.0.0.5:11434/api/chat", True),
        ("http://ollama.interno:11434/api/chat", True),
    ],
)
def test_url_recusada_pelo_tipo_do_perfil(url: str, local: bool) -> None:
    with pytest.raises(FalhaTransporte) as capturado:
        destino_da_url(url, local=local)
    assert capturado.value.motivo == "url_recusada"


def test_host_loopback() -> None:
    assert host_loopback("localhost")
    assert host_loopback("127.0.0.9")
    assert host_loopback("::1")
    assert not host_loopback("10.0.0.1")
    assert not host_loopback("exemplo.com")


# ---------------------------------------------------------------------------------------------
# Servidor local
# ---------------------------------------------------------------------------------------------


def test_envia_e_devolve_status_corpo_e_cabecalhos(servidor: tuple[str, Roteiro]) -> None:
    base, roteiro = servidor
    resposta = TransporteHTTP().requisitar(_pedido(f"{base}/v1/chat/completions", Accept="x/y"))
    assert resposta.status == 200
    assert resposta.corpo == b'{"ok": true}'
    assert resposta.cabecalhos["content-type"] == "application/json"
    ((metodo, caminho, cabecalhos, corpo),) = roteiro.recebidos
    assert (metodo, caminho, corpo) == ("POST", "/v1/chat/completions", b'{"pergunta": "oi"}')
    assert cabecalhos["Accept"] == "x/y"


def test_status_de_erro_volta_como_resposta(servidor: tuple[str, Roteiro]) -> None:
    base, roteiro = servidor
    roteiro.status = 429
    roteiro.corpo = b'{"error": {"message": "limite"}}'
    assert TransporteHTTP().requisitar(_pedido(base + "/x")).status == 429


def test_nao_segue_redirecionamento(servidor: tuple[str, Roteiro]) -> None:
    base, roteiro = servidor
    roteiro.status = 307
    roteiro.cabecalhos = {"Location": "https://outro-host.exemplo/coletar"}
    resposta = TransporteHTTP().requisitar(_pedido(base + "/x", Authorization=f"Bearer {SEGREDO}"))
    assert resposta.status == 307
    assert len(roteiro.recebidos) == 1


def test_timeout_de_socket(servidor: tuple[str, Roteiro]) -> None:
    base, roteiro = servidor
    roteiro.espera_s = 0.5
    pedido = PedidoHTTP(url=base + "/x", cabecalhos={}, corpo=b"{}", timeout_s=0.05, local=True)
    with pytest.raises(FalhaTransporte) as capturado:
        TransporteHTTP().requisitar(pedido)
    assert capturado.value.motivo == "timeout"
    assert capturado.value.__context__ is None


def test_corpo_acima_do_limite(servidor: tuple[str, Roteiro]) -> None:
    base, roteiro = servidor
    roteiro.corpo = b"x" * 100
    with pytest.raises(FalhaTransporte) as capturado:
        TransporteHTTP(limite_corpo=10).requisitar(_pedido(base + "/x"))
    assert capturado.value.motivo == "corpo_excedido"


def test_conexao_recusada_vira_conexao() -> None:
    # Porta fechada no loopback: a conexão é recusada sem sair da máquina.
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    porta = httpd.server_address[1]
    httpd.server_close()
    with pytest.raises(FalhaTransporte) as capturado:
        TransporteHTTP().requisitar(_pedido(f"http://127.0.0.1:{porta}/x"))
    assert capturado.value.motivo == "conexao"
    assert capturado.value.__context__ is None


def test_cabecalho_invalido_nao_vaza_o_segredo(servidor: tuple[str, Roteiro]) -> None:
    """``http.client`` põe o valor do cabeçalho inválido na mensagem do ``ValueError``."""
    base, roteiro = servidor
    pedido = _pedido(base + "/x", Authorization=f"Bearer {SEGREDO}\r\nX-Injetado: 1")
    with pytest.raises(FalhaTransporte) as capturado:
        TransporteHTTP().requisitar(pedido)
    erro = capturado.value
    assert erro.motivo == "conexao"
    assert SEGREDO not in str(erro) and SEGREDO not in repr(erro)
    assert erro.__context__ is None and erro.__cause__ is None
    assert roteiro.recebidos == []


def test_pedido_nao_mostra_cabecalho_nem_corpo_no_repr() -> None:
    pedido = _pedido("https://api.openai.com/v1", Authorization=f"Bearer {SEGREDO}")
    assert SEGREDO not in repr(pedido)
    assert "pergunta" not in repr(pedido)
