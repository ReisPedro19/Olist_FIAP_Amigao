"""Tipos comuns do Serviço de Configuração (Req 28.6, 29.8).

``Violacao`` é a unidade de rejeição: o campo e o motivo, como pede o critério 28.6, e uma
mensagem em pt-BR. A mensagem nunca traz o valor rejeitado, porque o valor pode ser um segredo
(Req 32.3, 32.4).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Final

Documento = dict[str, Any]

# Código do campo da configuração. ``[i]`` indica posição em lista (``llm.fallback[0]``).
Campo = str


@dataclass(frozen=True)
class Violacao:
    """Um motivo de rejeição da configuração, com o campo que o causou."""

    campo: Campo
    motivo: str
    mensagem: str
    arquivo: str | None = None

    def __str__(self) -> str:
        onde = f"{self.arquivo}: " if self.arquivo else ""
        return f"{onde}{self.campo}: {self.motivo}. {self.mensagem}"


class ErroConfiguracao(ValueError):
    """Configuração rejeitada. A versão em uso não muda (Req 28.6, 30.4)."""

    def __init__(self, violacoes: list[Violacao]) -> None:
        self.violacoes: Final = tuple(violacoes)
        resumo = "; ".join(f"{v.campo} ({v.motivo})" for v in self.violacoes[:5])
        super().__init__(f"Configuração rejeitada: {resumo}")


@dataclass(frozen=True)
class ConjuntoConfiguracao:
    """Configuracao_Global, Configuracao_Agente de cada agente e Perfis_LLM, em dicionários.

    Os dicionários são JSON puro (o mesmo conteúdo do YAML), prontos para validar contra os
    esquemas de ``contratos/configuracao`` e para gravar em ``config_versao``.
    """

    global_: Documento
    agentes: dict[str, Documento] = field(default_factory=dict)
    perfis: list[Documento] = field(default_factory=list)
