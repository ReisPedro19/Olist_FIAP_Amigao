"""Contrato dos templates aprovados que os agentes de ``agentes`` recebem por argumento (ADR-003).

A matriz de camadas só deixa ``agentes`` importar ``dados.repositorio``. Os templates de
``sinteticos_template`` são tipos de ``dados.sinteticos``, então os agentes dependem deste
``Protocol`` e a camada de cima injeta o objeto. ``dados.sinteticos.Template`` satisfaz o
protocolo por estrutura. Um teste confere que ``CANAIS_TEMPLATE`` daqui é igual ao de ``dados``.
"""

from __future__ import annotations

from typing import Final, Protocol, runtime_checkable

#: Canais de resposta com template (Req 14.5). Igual a ``dados.sinteticos.CANAIS_TEMPLATE``.
CANAIS_TEMPLATE: Final[tuple[str, ...]] = ("email", "chat", "marketplace", "comentario_publico")


@runtime_checkable
class TemplateAprovado(Protocol):
    """Template aprovado de mensagem ao cliente: ``id``, canal, texto e variáveis."""

    @property
    def id(self) -> str: ...

    @property
    def canal(self) -> str: ...

    @property
    def texto(self) -> str: ...

    @property
    def variaveis(self) -> tuple[str, ...]: ...


__all__ = ["CANAIS_TEMPLATE", "TemplateAprovado"]
