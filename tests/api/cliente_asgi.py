"""Cliente ASGI mínimo para testar a API sem ``httpx`` (que o ``TestClient`` exige).

Chama a aplicação direto, sem rede e sem servidor. ``requisitar`` lê o corpo inteiro da resposta.
Para SSE, ``transmitir`` roda a aplicação em uma tarefa e entrega os blocos à medida que chegam,
com a desconexão do cliente sob controle do teste (tarefa 10.4). Quando o ``httpx`` entrar nas
dependências de teste, este módulo pode ser trocado pelo ``TestClient``.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from starlette.types import ASGIApp, Message

# Teto de espera de um teste que travaria, não um atraso: a espera termina quando o evento chega.
LIMITE_DE_ESPERA_S = 5.0


@dataclass(frozen=True)
class Resposta:
    status: int
    cabecalhos: Mapping[str, str]
    corpo: bytes

    def json(self) -> Any:
        return json.loads(self.corpo)


def escopo_http(metodo: str, caminho: str, cabecalhos: Mapping[str, str]) -> dict[str, Any]:
    partes = urlsplit(caminho)
    return {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": metodo,
        "scheme": "http",
        "path": partes.path,
        "raw_path": partes.path.encode("ascii"),
        "query_string": partes.query.encode("ascii"),
        "root_path": "",
        "headers": [
            (k.lower().encode("latin-1"), v.encode("latin-1"))
            for k, v in {"host": "testserver", **cabecalhos}.items()
        ],
        "client": ("127.0.0.1", 50000),
        "server": ("testserver", 80),
    }


def _cabecalhos_da(mensagem: Message) -> dict[str, str]:
    return {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in mensagem["headers"]}


class Fluxo:
    """Resposta em andamento. O teste lê os blocos e decide quando o cliente desconecta."""

    def __init__(
        self,
        status: int,
        cabecalhos: Mapping[str, str],
        saida: asyncio.Queue[Message],
        entrada: asyncio.Queue[Message],
        tarefa: asyncio.Task[None],
    ) -> None:
        self.status = status
        self.cabecalhos = cabecalhos
        self._saida = saida
        self._entrada = entrada
        self.tarefa = tarefa

    async def ler_bloco(self) -> bytes:
        """Próximo bloco do corpo. Vazio quando a resposta terminou."""
        mensagem = await asyncio.wait_for(self._saida.get(), LIMITE_DE_ESPERA_S)
        return bytes(mensagem.get("body", b""))

    async def ler_corpo_ate_o_fim(self) -> bytes:
        blocos: list[bytes] = []
        while True:
            mensagem = await asyncio.wait_for(self._saida.get(), LIMITE_DE_ESPERA_S)
            blocos.append(bytes(mensagem.get("body", b"")))
            if not mensagem.get("more_body", False):
                return b"".join(blocos)

    async def desconectar(self) -> None:
        await self._entrada.put({"type": "http.disconnect"})

    async def aguardar_fim(self) -> None:
        """Espera a aplicação terminar e repete a exceção dela, se houve."""
        await asyncio.wait_for(asyncio.shield(self.tarefa), LIMITE_DE_ESPERA_S)


class ClienteAsgi:
    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    def requisitar(
        self,
        metodo: str,
        caminho: str,
        *,
        cabecalhos: Mapping[str, str] | None = None,
        corpo: bytes | Any = b"",
    ) -> Resposta:
        return asyncio.run(self._requisitar(metodo, caminho, cabecalhos or {}, corpo))

    async def requisitar_assincrono(
        self,
        metodo: str,
        caminho: str,
        *,
        cabecalhos: Mapping[str, str] | None = None,
        corpo: bytes = b"",
    ) -> Resposta:
        """``requisitar`` para quem já roda dentro de um laço (um teste com SSE aberto)."""
        return await self._requisitar(metodo, caminho, cabecalhos or {}, corpo)

    def get(self, caminho: str, **kwargs: Any) -> Resposta:
        return self.requisitar("GET", caminho, **kwargs)

    def post(self, caminho: str, *, json_corpo: Any = None, **kwargs: Any) -> Resposta:
        cabecalhos = dict(kwargs.pop("cabecalhos", None) or {})
        corpo = kwargs.pop("corpo", b"")
        if json_corpo is not None:
            corpo = json.dumps(json_corpo).encode("utf-8")
            cabecalhos.setdefault("Content-Type", "application/json")
        return self.requisitar("POST", caminho, cabecalhos=cabecalhos, corpo=corpo)

    @asynccontextmanager
    async def transmitir(
        self,
        caminho: str,
        *,
        cabecalhos: Mapping[str, str] | None = None,
        metodo: str = "GET",
        json_corpo: Any = None,
    ) -> AsyncIterator[Fluxo]:
        """Requisição em stream (GET, ou ``metodo`` com ``json_corpo``). Ao sair, desconecta o
        cliente e espera a aplicação terminar."""
        saida: asyncio.Queue[Message] = asyncio.Queue()
        entrada: asyncio.Queue[Message] = asyncio.Queue()
        corpo = b"" if json_corpo is None else json.dumps(json_corpo).encode("utf-8")
        entrada.put_nowait({"type": "http.request", "body": corpo, "more_body": False})

        async def receber() -> Message:
            return await entrada.get()

        async def enviar(mensagem: Message) -> None:
            await saida.put(mensagem)

        enviados = dict(cabecalhos or {})
        if json_corpo is not None:
            enviados.setdefault("Content-Type", "application/json")
        escopo = escopo_http(metodo, caminho, enviados)
        tarefa = asyncio.create_task(self._app(escopo, receber, enviar))  # type: ignore[arg-type]
        inicio = await asyncio.wait_for(saida.get(), LIMITE_DE_ESPERA_S)
        fluxo = Fluxo(inicio["status"], _cabecalhos_da(inicio), saida, entrada, tarefa)
        try:
            yield fluxo
        finally:
            await fluxo.desconectar()
            await asyncio.wait({tarefa}, timeout=LIMITE_DE_ESPERA_S)
            if not tarefa.done():
                tarefa.cancel()
                raise AssertionError("a aplicação não encerrou o stream após a desconexão")

    async def _requisitar(
        self, metodo: str, caminho: str, cabecalhos: Mapping[str, str], corpo: bytes
    ) -> Resposta:
        scope = escopo_http(metodo, caminho, cabecalhos)
        entregue = False

        async def receber() -> Message:
            nonlocal entregue
            if not entregue:
                entregue = True
                return {"type": "http.request", "body": corpo, "more_body": False}
            return {"type": "http.disconnect"}

        status = 0
        saida: dict[str, str] = {}
        blocos: list[bytes] = []

        async def enviar(mensagem: Message) -> None:
            nonlocal status
            if mensagem["type"] == "http.response.start":
                status = mensagem["status"]
                saida.update(_cabecalhos_da(mensagem))
            elif mensagem["type"] == "http.response.body":
                blocos.append(mensagem.get("body", b""))

        await self._app(scope, receber, enviar)  # type: ignore[arg-type]
        return Resposta(status, saida, b"".join(blocos))
