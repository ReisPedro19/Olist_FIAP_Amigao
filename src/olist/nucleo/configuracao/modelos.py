"""Tipos comuns do Serviço de Configuração (Req 28.6, 29.8).

``Violacao`` é a unidade de rejeição: o campo e o motivo, como pede o critério 28.6, e uma
mensagem em pt-BR. A mensagem nunca traz o valor rejeitado, porque o valor pode ser um segredo
(Req 32.3, 32.4).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Final, Literal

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


# ------------------------------------------------------------------ níveis da herança

Origem = Literal["global", "agente", "subagente"]
Nivel = tuple[Origem, Mapping[str, Any]]

# Chaves que descrevem o próprio arquivo ou o agrupamento, e que não são valor de configuração.
CHAVES_DE_ESTRUTURA: Final = frozenset({"versao_esquema", "agente", "tipo", "subagentes"})
# Existem só na Configuracao_Global (openapi, parâmetro `AgenteConfigId`): não descem aos agentes.
CHAVES_SO_GLOBAIS: Final = frozenset(
    {
        "ia_habilitada",
        "modo_simulado",
        "retencao_dias",
        "rate_limit",
        "limites_requisicao",
        "reversao",
    }
)


def ia_habilitada_do_global(documento: Mapping[str, Any]) -> bool:
    """Interruptor global da IA de um documento da Configuracao_Global (Req 47.7).
    Ausente vale verdadeiro. Valor que não é booleano é erro, nunca "ligado por engano".
    """
    valor = documento.get("ia_habilitada", True)
    if not isinstance(valor, bool):
        raise ValueError("ia_habilitada precisa ser verdadeiro ou falso")
    return valor


def modo_simulado_do_global(documento: Mapping[str, Any]) -> bool:
    """Modo_Simulado global de um documento da Configuracao_Global (Req 36.4, 44.5).

    Ausente vale verdadeiro, o padrão da demonstração (D7). Valor que não é booleano é erro.
    """
    valor = documento.get("modo_simulado", True)
    if not isinstance(valor, bool):
        raise ValueError("modo_simulado precisa ser verdadeiro ou falso")
    return valor


class _Ausente:
    """Marca "o campo não existe em nenhum nível" (nulo é um valor válido)."""

    def __repr__(self) -> str:
        return "AUSENTE"


AUSENTE: Final = _Ausente()


def subagentes_de(doc_agente: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    """Subagentes declarados em um agente, ignorando entradas que não são objetos."""
    bruto = doc_agente.get("subagentes")
    if not isinstance(bruto, Mapping):
        return {}
    return {str(k): v for k, v in bruto.items() if isinstance(v, Mapping)}


def niveis_do_agente(
    conjunto: ConjuntoConfiguracao, agente_id: str, subagente: str | None = None
) -> list[Nivel]:
    """Níveis da herança, do mais geral ao mais específico: global, agente e subagente (29.2).

    Cada nível traz só valores de configuração. ``agente_id`` ou ``subagente`` desconhecidos
    levantam ``KeyError``.
    """
    agente = conjunto.agentes[agente_id]
    niveis: list[Nivel] = [("global", conjunto.global_)]
    niveis.append(("agente", {k: v for k, v in agente.items() if k not in CHAVES_DE_ESTRUTURA}))
    if subagente is not None:
        sub = subagentes_de(agente)[subagente]
        niveis.append(("subagente", {k: v for k, v in sub.items() if k != "tipo"}))
    return niveis


def buscar(niveis: Sequence[Nivel], caminho: str) -> tuple[Any, Origem | None]:
    """Valor de ``caminho`` (ex.: ``llm.timeout_ms``) no nível mais específico que o define.

    Devolve ``(AUSENTE, None)`` quando nenhum nível define o campo (29.3). O resultado é o
    mesmo da mescla profunda de ``heranca.py``: dicionários se combinam por chave, e valores
    folha (inclusive listas e nulo) vêm inteiros do nível mais específico.
    """
    partes = caminho.split(".")
    for origem, doc in reversed(niveis):
        atual: Any = doc
        for parte in partes:
            if isinstance(atual, Mapping) and parte in atual:
                atual = atual[parte]
            else:
                atual = AUSENTE
                break
        if atual is not AUSENTE:
            return atual, origem
    return AUSENTE, None
