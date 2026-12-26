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

#: Marca, no ``id``, os templates da mensagem de reativação (Req 19.6). O template não tem campo
#: de finalidade, então o prefixo separa os da Reativação dos de resposta do Reviews: o Reviews
#: nunca usa um template de reativação, e a Reativação só usa os dela (tarefa 20.1).
PREFIXO_REATIVACAO: Final = "tpl_reativacao_"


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


def eh_de_reativacao(template: TemplateAprovado) -> bool:
    """O template é de mensagem de reativação (``id`` com ``PREFIXO_REATIVACAO``)."""
    return template.id.startswith(PREFIXO_REATIVACAO)


__all__ = ["CANAIS_TEMPLATE", "PREFIXO_REATIVACAO", "TemplateAprovado", "eh_de_reativacao"]
