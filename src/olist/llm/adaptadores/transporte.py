"""Transporte HTTP dos adaptadores reais, sobre ``http.client`` da biblioteca padrão (Req 31.2).

Os adaptadores montam um ``PedidoHTTP`` e recebem um ``RespostaHTTP``. Os testes trocam o
``TransporteHTTP`` por respostas gravadas, então nenhum teste abre conexão externa.

Regras de segurança (Req 32.1, 32.4):

* só ``https``, e ``http`` apenas para loopback de Perfil_Local (Ollama e ``openai_compativel``
  locais);
* URL sem usuário, senha, query string nem fragmento: credencial só viaja em cabeçalho;
* destino conferido depois da resolução de DNS, contra SSRF (tarefa 23.2). Perfil_Local só fala
  com loopback (``127.0.0.0/8``, ``::1``), como pede o ``perfil_llm.json``. Perfil não local só
  fala com endereço público: RFC 1918, loopback, link-local (``169.254.0.0/16``, onde fica o
  serviço de metadados da nuvem, ``169.254.169.254``), CGNAT, ULA, multicast e reservados são
  recusados com ``destino_recusado``, inclusive quando chegam embutidos em IPv6 (``::ffff:``,
  6to4, Teredo, NAT64). Basta um endereço proibido entre os resolvidos para recusar. A conexão é
  aberta no endereço conferido, e não no nome, então uma segunda resolução (DNS rebinding) não
  muda o destino. O TLS continua validando o certificado pelo nome do host;
* redirecionamento não é seguido (``http.client`` não segue), para a chave não ir a outro host;
* corpo da resposta limitado a ``LIMITE_CORPO`` bytes;
* toda falha vira ``FalhaTransporte`` sem a mensagem original. ``http.client`` coloca o valor do
  cabeçalho na mensagem de ``ValueError`` quando ele é inválido, e esse valor pode ser a chave. A
  exceção é levantada fora do bloco ``except``, então ``__context__`` fica vazio.
"""

from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final, Literal, Protocol
from urllib.parse import urlsplit

#: Tamanho máximo do corpo lido da resposta (4 MiB). Uma resposta de texto curto cabe com folga.
LIMITE_CORPO: Final = 4 * 1024 * 1024

MotivoTransporte = Literal[
    "timeout", "conexao", "url_recusada", "destino_recusado", "corpo_excedido"
]

#: NAT64 bem conhecido (RFC 6052): os últimos 32 bits são um IPv4.
_NAT64: Final = ipaddress.ip_network("64:ff9b::/96")

#: Faixas IPv6 que o ``is_global`` do Python ainda aceita e que o perfil não local recusa:
#: IPv4-compatível (RFC 4291, obsoleto, carrega um IPv4 nos últimos 32 bits) e site-local
#: (RFC 3879, obsoleto, rede interna).
_IPV6_RECUSADAS: Final = (
    ipaddress.ip_network("::/96"),
    ipaddress.ip_network("fec0::/10"),
)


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
    #: Perfil_Local: o destino só pode ser loopback. Falso: só endereço público, por ``https``.
    local: bool = False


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


def destino_da_url(url: str, *, local: bool = False) -> Destino:
    """Confere o texto da URL e devolve host, porta e caminho. Levanta ``FalhaTransporte``.

    ``http`` só vale para loopback de Perfil_Local, e Perfil_Local só aponta para loopback.
    """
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
        or (partes.scheme == "http" and not local)
        or (local and not host_loopback(host))
    )
    if recusada:
        raise FalhaTransporte("url_recusada")
    return Destino(partes.scheme == "https", host, porta, partes.path or "/")


Endereco = ipaddress.IPv4Address | ipaddress.IPv6Address

#: Resolve ``(host, porta)`` nos endereços IP, em texto. Os testes injetam um resolvedor falso.
Resolvedor = Callable[[str, int], Sequence[str]]


def resolver_dns(host: str, porta: int) -> list[str]:
    """Endereços TCP de ``host`` pelo resolvedor do sistema, sem o escopo do IPv6 (``%eth0``)."""
    infos = socket.getaddrinfo(host, porta, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    return list(dict.fromkeys(str(info[4][0]).split("%", 1)[0] for info in infos))


def _embutidos(ip: Endereco) -> list[Endereco]:
    """O próprio endereço e os IPv4 que um IPv6 carrega (``::ffff:``, 6to4, Teredo, NAT64)."""
    if not isinstance(ip, ipaddress.IPv6Address):
        return [ip]
    achados: list[Endereco] = [ip]
    if ip.ipv4_mapped is not None:
        achados.append(ip.ipv4_mapped)
    if ip.sixtofour is not None:
        achados.append(ip.sixtofour)
    if ip.teredo is not None:
        achados.extend(ip.teredo)
    if ip in _NAT64:
        achados.append(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
    return achados


def endereco_permitido(endereco: str, *, local: bool) -> bool:
    """Perfil_Local: só loopback. Não local: só endereço público, também no IPv4 embutido.

    O perfil não local também recusa endereço com zona (``%``), IPv4-compatível (``::/96``) e
    site-local (``fec0::/10``).
    """
    try:
        ip = ipaddress.ip_address(endereco)
    except ValueError:
        return False
    if local:
        efetivo = ip.ipv4_mapped if isinstance(ip, ipaddress.IPv6Address) else None
        return (efetivo or ip).is_loopback
    if isinstance(ip, ipaddress.IPv6Address) and (
        ip.scope_id is not None or any(ip in rede for rede in _IPV6_RECUSADAS)
    ):
        return False  # zona (``%eth0``) amarra a uma interface; ::/96 e fec0::/10 são internos
    return all(e.is_global and not e.is_multicast for e in _embutidos(ip))


def endereco_conferido(
    destino: Destino, *, local: bool, resolvedor: Resolvedor = resolver_dns
) -> str:
    """Resolve o host e confere todos os endereços. Devolve o primeiro, onde a conexão abre.

    Falha na resolução é ``conexao``. Endereço proibido é ``destino_recusado``. A exceção sai fora
    do ``except``, sem a mensagem do resolvedor.
    """
    porta = destino.porta or (443 if destino.seguro else 80)
    if not local and "%" in destino.host:
        raise FalhaTransporte("destino_recusado")
    try:
        ipaddress.ip_address(destino.host)
        literal = True
    except ValueError:
        literal = False
    enderecos: list[str] = []
    if literal:
        enderecos = [destino.host]
    else:
        falhou = False
        try:
            enderecos = [str(e) for e in resolvedor(destino.host, porta)]
        except Exception:
            falhou = True
        if falhou or not enderecos:
            raise FalhaTransporte("conexao")
    if not all(endereco_permitido(e, local=local) for e in enderecos):
        raise FalhaTransporte("destino_recusado")
    return enderecos[0]


def _conectar(
    endereco: str, porta: int, timeout: float | None, origem: tuple[str, int] | None
) -> socket.socket:
    return socket.create_connection((endereco, porta), timeout, origem)


class _ConexaoFixa(http.client.HTTPConnection):
    """Conexão aberta no endereço já conferido. O nome segue no cabeçalho ``Host``."""

    def __init__(self, host: str, porta: int | None, *, endereco: str, timeout: float) -> None:
        super().__init__(host, porta, timeout=timeout)
        self._endereco = endereco
        self._create_connection = self._no_endereco

    def _no_endereco(
        self,
        alvo: tuple[str, int],
        timeout: float | None = None,
        source_address: tuple[str, int] | None = None,
    ) -> socket.socket:
        return _conectar(self._endereco, alvo[1], timeout, source_address)


class _ConexaoSeguraFixa(http.client.HTTPSConnection):
    """Como ``_ConexaoFixa``, com TLS: SNI e certificado conferidos pelo nome do host."""

    def __init__(
        self,
        host: str,
        porta: int | None,
        *,
        endereco: str,
        timeout: float,
        context: ssl.SSLContext,
    ) -> None:
        super().__init__(host, porta, timeout=timeout, context=context)
        self._endereco = endereco
        self._create_connection = self._no_endereco

    def _no_endereco(
        self,
        alvo: tuple[str, int],
        timeout: float | None = None,
        source_address: tuple[str, int] | None = None,
    ) -> socket.socket:
        return _conectar(self._endereco, alvo[1], timeout, source_address)


class TransporteHTTP:
    """Transporte real com ``http.client``. Um pedido por conexão, sem pool (YAGNI)."""

    def __init__(
        self, *, limite_corpo: int = LIMITE_CORPO, resolvedor: Resolvedor = resolver_dns
    ) -> None:
        self._limite = limite_corpo
        self._resolvedor = resolvedor

    def requisitar(self, pedido: PedidoHTTP) -> RespostaHTTP:
        destino = destino_da_url(pedido.url, local=pedido.local)
        endereco = endereco_conferido(destino, local=pedido.local, resolvedor=self._resolvedor)
        falha: MotivoTransporte | None = None
        status = 0
        corpo = b""
        cabecalhos: dict[str, str] = {}
        try:
            conexao = self._conexao(destino, endereco, pedido.timeout_s)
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
    def _conexao(destino: Destino, endereco: str, timeout_s: float) -> http.client.HTTPConnection:
        if destino.seguro:
            return _ConexaoSeguraFixa(
                destino.host,
                destino.porta,
                endereco=endereco,
                timeout=timeout_s,
                context=ssl.create_default_context(),
            )
        return _ConexaoFixa(destino.host, destino.porta, endereco=endereco, timeout=timeout_s)
