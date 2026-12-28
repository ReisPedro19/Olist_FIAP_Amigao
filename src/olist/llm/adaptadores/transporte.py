"""Transporte HTTP dos adaptadores reais, sobre ``http.client`` da biblioteca padrão (Req 31.2).

Os adaptadores montam um ``PedidoHTTP`` e recebem um ``RespostaHTTP``. Os testes trocam o
``TransporteHTTP`` por respostas gravadas, então nenhum teste abre conexão externa.

Regras de segurança (Req 32.1, 32.4):

* só ``https``, e ``http`` apenas para loopback (Ollama e ``openai_compativel`` locais);
* URL sem usuário, senha, query string nem fragmento: credencial só viaja em cabeçalho;
* redirecionamento não é seguido (``http.client`` não segue), para a chave não ir a outro host;
* corpo da resposta limitado a ``LIMITE_CORPO`` bytes;
* toda falha vira ``FalhaTransporte`` sem a mensagem original. ``http.client`` coloca o valor do
  cabeçalho na mensagem de ``ValueError`` quando ele é inválido, e esse valor pode ser a chave. A
  exceção é levantada fora do bloco ``except``, então ``__context__`` fica vazio.
"""

from __future__ import annotations

import http.client
import ipaddress
import ssl
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Final, Literal, Protocol
from urllib.parse import urlsplit

#: Tamanho máximo do corpo lido da resposta (4 MiB). Uma resposta de texto curto cabe com folga.
LIMITE_CORPO: Final = 4 * 1024 * 1024

MotivoTransporte = Literal["timeout", "conexao", "url_recusada", "corpo_excedido"]


class FalhaTransporte(Exception):
    """Falha antes de haver resposta HTTP. A mensagem traz só o motivo, nunca URL nem cabeçalho."""

    def __init__(self, motivo: MotivoTransporte) -> None:
        super().__init__(f"Falha de transporte: {motivo}.")
        self.motivo: MotivoTransporte = motivo


@dataclass(frozen=True)
class PedidoHTTP:
    """Pedido ao provedor. Cabeçalhos e corpo ficam fora do ``repr``: levam a chave e o prompt."""

    url: str
    cabecalhos: Mapping[str, str] = field(repr=False)
    corpo: bytes = field(repr=False)
    timeout_s: float
    metodo: str = "POST"


@dataclass(frozen=True)
class RespostaHTTP:
    """Resposta bruta do provedor. Os nomes dos cabeçalhos vêm em minúsculas."""

    status: int
    corpo: bytes = field(repr=False)
    cabecalhos: Mapping[str, str] = field(default_factory=dict, repr=False)


class Transporte(Protocol):
    """Porta de rede dos adaptadores. Levanta ``FalhaTransporte`` quando não há resposta."""

    def requisitar(self, pedido: PedidoHTTP) -> RespostaHTTP: ...


@dataclass(frozen=True)
class Destino:
    seguro: bool
    host: str
    porta: int | None
    caminho: str


def host_loopback(host: str) -> bool:
    """``localhost``, ``127.0.0.0/8`` ou ``::1``."""
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def destino_da_url(url: str) -> Destino:
    """Confere a URL e devolve host, porta e caminho. Levanta ``FalhaTransporte`` se recusada."""
    try:
        partes = urlsplit(url)
        porta = partes.port
    except ValueError:
        raise FalhaTransporte("url_recusada") from None
    host = partes.hostname or ""
    recusada = (
        partes.scheme not in ("https", "http")
        or not host
        or partes.username is not None
        or partes.password is not None
        or bool(partes.query)
        or bool(partes.fragment)
        or (partes.scheme == "http" and not host_loopback(host))
    )
    if recusada:
        raise FalhaTransporte("url_recusada")
    return Destino(partes.scheme == "https", host, porta, partes.path or "/")


class TransporteHTTP:
    """Transporte real com ``http.client``. Um pedido por conexão, sem pool (YAGNI)."""

    def __init__(self, *, limite_corpo: int = LIMITE_CORPO) -> None:
        self._limite = limite_corpo

    def requisitar(self, pedido: PedidoHTTP) -> RespostaHTTP:
        destino = destino_da_url(pedido.url)
        falha: MotivoTransporte | None = None
        status = 0
        corpo = b""
        cabecalhos: dict[str, str] = {}
        try:
            conexao = self._conexao(destino, pedido.timeout_s)
            try:
                conexao.request(
                    pedido.metodo,
                    destino.caminho,
                    body=pedido.corpo,
                    headers=dict(pedido.cabecalhos),
                )
                resposta = conexao.getresponse()
                status = resposta.status
                cabecalhos = {nome.lower(): valor for nome, valor in resposta.getheaders()}
                corpo = resposta.read(self._limite + 1)
            finally:
                conexao.close()
        except TimeoutError:
            falha = "timeout"
        except Exception:
            # A mensagem original pode conter o valor de um cabeçalho (a chave). Fica de fora.
            falha = "conexao"
        if falha is not None:
            raise FalhaTransporte(falha)
        if len(corpo) > self._limite:
            raise FalhaTransporte("corpo_excedido")
        return RespostaHTTP(status, corpo, cabecalhos)

    @staticmethod
    def _conexao(destino: Destino, timeout_s: float) -> http.client.HTTPConnection:
        if destino.seguro:
            return http.client.HTTPSConnection(
                destino.host,
                destino.porta,
                timeout=timeout_s,
                context=ssl.create_default_context(),
            )
        return http.client.HTTPConnection(destino.host, destino.porta, timeout=timeout_s)
