"""Interface do Adaptador_LLM, resposta normalizada e tarefas permitidas (Req 31.1, 31.6, 2.2).

Todo Provedor_LLM, inclusive o Modo_Simulado, implementa ``AdaptadorLLM.chamar`` e devolve a
mesma ``RespostaNormalizada`` (Property 38). Os adaptadores falam só com o provedor: orçamento,
fallback, guardrails e log ficam no Gateway_LLM.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Final, Literal, Protocol, runtime_checkable

#: Única lista de tarefas aceitas pelo Gateway_LLM (Req 2.2). Qualquer outra é rejeitada.
TAREFAS_PERMITIDAS: Final = ("resumir", "classificar", "redigir", "explicar")
Tarefa = Literal["resumir", "classificar", "redigir", "explicar"]

MotivoTermino = Literal["stop", "length", "erro", "filtro"]
MOTIVOS_TERMINO: Final = ("stop", "length", "erro", "filtro")

#: Falhas de provedor (Req 33.2). ``erro``, ``timeout`` e ``limite_taxa`` levam à retentativa e
#: depois ao próximo perfil. ``nao_autorizado`` (HTTP 401 ou 403: chave recusada ou sem permissão)
#: vai direto ao próximo perfil, sem retentativa, porque repetir não muda a resposta.
MotivoFalha = Literal["erro", "timeout", "limite_taxa", "nao_autorizado"]
MOTIVOS_FALHA: Final = ("erro", "timeout", "limite_taxa", "nao_autorizado")

PROVEDORES_SUPORTADOS: Final = (
    "openai",
    "anthropic",
    "gemini",
    "azure_openai",
    "bedrock",
    "ollama",
    "openai_compativel",
    "simulado",
)


class TarefaNaoPermitida(ValueError):
    """A tarefa pedida ao Gateway_LLM está fora da lista de linguagem (Req 2.2).

    O código de erro da API é ``LLM_NAO_PERMITIDO`` (contratos/erro.json).
    """

    codigo = "LLM_NAO_PERMITIDO"

    def __init__(self, tarefa: object) -> None:
        # O valor recebido pode ser qualquer coisa: só o tipo e uma versão curta vão à mensagem.
        super().__init__(
            f"Tarefa fora da lista permitida {TAREFAS_PERMITIDAS}: {str(tarefa)[:40]!r}."
        )
        self.tarefa = str(tarefa)[:40]


def validar_tarefa(tarefa: object) -> Tarefa:
    """Devolve a tarefa se ela é de linguagem. Caso contrário levanta ``TarefaNaoPermitida``."""
    if isinstance(tarefa, str) and tarefa in TAREFAS_PERMITIDAS:
        return tarefa  # type: ignore[return-value]
    raise TarefaNaoPermitida(tarefa)


class ErroProvedor(Exception):
    """Falha de um provedor que o Gateway trata com retentativa e fallback (Req 33.2).

    ``duracao_ms`` é o tempo que a tentativa consumiu e entra na conta do ``timeout_total_ms``.
    A mensagem nunca traz segredo, endpoint com credencial nem texto do prompt (Req 32.4).
    """

    def __init__(self, motivo: MotivoFalha, duracao_ms: int = 0) -> None:
        if motivo not in MOTIVOS_FALHA:
            raise ValueError(f"motivo de falha desconhecido: {motivo!r}")
        super().__init__(f"Falha do provedor: {motivo}.")
        self.motivo: MotivoFalha = motivo
        self.duracao_ms = max(int(duracao_ms), 0)


class ErroTimeout(ErroProvedor):
    def __init__(self, duracao_ms: int = 0) -> None:
        super().__init__("timeout", duracao_ms)


class ErroLimiteTaxa(ErroProvedor):
    def __init__(self, duracao_ms: int = 0) -> None:
        super().__init__("limite_taxa", duracao_ms)


class ErroNaoAutorizado(ErroProvedor):
    """O provedor recusou a credencial ou a permissão (HTTP 401 ou 403). Sem retentativa."""

    def __init__(self, duracao_ms: int = 0) -> None:
        super().__init__("nao_autorizado", duracao_ms)


@dataclass(frozen=True)
class PerfilLLM:
    """Perfil_LLM em uso (Req 31.4). Guarda só o NOME do segredo, nunca o valor (Req 32.2)."""

    id: str
    provedor: str
    local: bool
    modelo: str | None = None
    endpoint: str | None = None
    segredo_ref: str | None = None
    regiao_processamento: str | None = None
    temperatura: float | None = None
    max_tokens: int | None = None
    preco_mil_tokens: float | None = None

    @classmethod
    def de_documento(cls, doc: Mapping[str, Any]) -> PerfilLLM:
        """Monta o perfil a partir do documento já validado por ``perfil_llm.json``."""
        parametros = doc.get("parametros") or {}
        return cls(
            id=str(doc["id"]),
            provedor=str(doc["provedor"]),
            local=bool(doc["local"]),
            modelo=doc.get("modelo"),
            endpoint=doc.get("endpoint"),
            segredo_ref=doc.get("segredo_ref"),
            regiao_processamento=doc.get("regiao_processamento"),
            temperatura=parametros.get("temperatura"),
            max_tokens=parametros.get("max_tokens"),
            preco_mil_tokens=parametros.get("preco_mil_tokens"),
        )


@dataclass(frozen=True)
class RequisicaoAdaptador:
    """O que o adaptador recebe de uma tentativa, já com o prompt montado pelo Gateway.

    ``prompt_sistema`` e ``prompt_usuario`` são o que um provedor real enviaria. ``entrada``
    reúne os campos que identificam a chamada sem o texto montado: o Modo_Simulado deriva a
    saída só deles (Req 36.2), porque o prompt traz um identificador aleatório por chamada.
    """

    subagente_id: str
    tarefa: Tarefa
    prompt_sistema: str
    prompt_usuario: str
    entrada: str
    data_referencia: date
    temperatura: float
    max_tokens: int
    timeout_ms: int
    prompt_id: str = "padrao"
    prompt_versao: int = 1
    esquema_saida: Mapping[str, Any] | None = field(default=None, repr=False)
    #: Esquemas auxiliares por ``$id`` para resolver ``$ref`` do esquema de saída.
    recursos_esquema: Mapping[str, Mapping[str, Any]] = field(default_factory=dict, repr=False)
    contexto: Mapping[str, Any] = field(default_factory=dict, repr=False)


@dataclass(frozen=True)
class RespostaNormalizada:
    """Resposta comum a todos os provedores (Req 31.6, Property 38)."""

    texto: str
    motivo_termino: MotivoTermino
    tokens_entrada: int
    tokens_saida: int
    perfil: str
    latencia_ms: int

    def __post_init__(self) -> None:
        if self.motivo_termino not in MOTIVOS_TERMINO:
            raise ValueError(f"motivo_termino desconhecido: {self.motivo_termino!r}")
        if self.tokens_entrada < 0 or self.tokens_saida < 0 or self.latencia_ms < 0:
            raise ValueError("tokens e latência não podem ser negativos")


@runtime_checkable
class AdaptadorLLM(Protocol):
    """Interface única de provedor (Req 31.1).

    Falhas viram ``ErroProvedor`` (erro, timeout ou limite de taxa). Qualquer outra exceção
    é bug do adaptador e o Gateway a trata como ``erro``.
    """

    def chamar(self, perfil: PerfilLLM, req: RequisicaoAdaptador) -> RespostaNormalizada: ...
