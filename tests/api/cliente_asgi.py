"""Cliente ASGI mínimo para testar a API sem ``httpx`` (que o ``TestClient`` exige).

Chama a aplicação direto, sem rede e sem servidor. Lê o corpo inteiro da resposta, então não
serve para SSE (a tarefa 10.4 decide o que usar). Quando o ``httpx`` entrar nas dependências de
teste, este módulo pode ser trocado pelo ``TestClient``.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from starlette.types import ASGIApp, Message


@dataclass(frozen=True)
class Resposta:
    status: int
    cabecalhos: Mapping[str, str]
    corpo: bytes

    def json(self) -> Any:
        return json.loads(self.corpo)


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

    def get(self, caminho: str, **kwargs: Any) -> Resposta:
        return self.requisitar("GET", caminho, **kwargs)

    def post(self, caminho: str, *, json_corpo: Any = None, **kwargs: Any) -> Resposta:
        cabecalhos = dict(kwargs.pop("cabecalhos", None) or {})
        corpo = kwargs.pop("corpo", b"")
        if json_corpo is not None:
            corpo = json.dumps(json_corpo).encode("utf-8")
            cabecalhos.setdefault("Content-Type", "application/json")
        return self.requisitar("POST", caminho, cabecalhos=cabecalhos, corpo=corpo)

    async def _requisitar(
        self, metodo: str, caminho: str, cabecalhos: Mapping[str, str], corpo: bytes
    ) -> Resposta:
        partes = urlsplit(caminho)
        scope = {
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
                saida.update(
                    {
                        k.decode("latin-1").lower(): v.decode("latin-1")
                        for k, v in mensagem["headers"]
                    }
                )
            elif mensagem["type"] == "http.response.body":
                blocos.append(mensagem.get("body", b""))

        await self._app(scope, receber, enviar)  # type: ignore[arg-type]
        return Resposta(status, saida, b"".join(blocos))
