"""Apoio aos testes dos adaptadores reais (tarefa 23.1): respostas gravadas e transporte falso.

As respostas gravadas ficam em ``tests/fixtures/provedores_llm/<provedor>.json``, escritas a partir
da documentação oficial de cada provedor (lista em ``fonte``). Nenhuma traz cabeçalho de
autenticação, chave ou token. O nome do cabeçalho de autenticação de cada provedor fica aqui, em
``AUTENTICACAO``, e o valor é um segredo fictício injetado pelo teste.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any, Final

from olist.llm.adaptador import PerfilLLM, RequisicaoAdaptador
from olist.llm.adaptadores.anthropic import AdaptadorAnthropic
from olist.llm.adaptadores.base import AdaptadorHTTP
from olist.llm.adaptadores.bedrock import AdaptadorBedrock
from olist.llm.adaptadores.gemini import AdaptadorGemini
from olist.llm.adaptadores.ollama import AdaptadorOllama
from olist.llm.adaptadores.openai import (
    AdaptadorAzureOpenAI,
    AdaptadorOpenAI,
    AdaptadorOpenAICompativel,
)
from olist.llm.adaptadores.transporte import FalhaTransporte, PedidoHTTP, RespostaHTTP
from olist.llm.cofre import CofreAmbiente

PASTA: Final = Path(__file__).resolve().parents[1] / "fixtures" / "provedores_llm"

ADAPTADORES: Final[dict[str, type[AdaptadorHTTP]]] = {
    "openai": AdaptadorOpenAI,
    "anthropic": AdaptadorAnthropic,
    "gemini": AdaptadorGemini,
    "azure_openai": AdaptadorAzureOpenAI,
    "bedrock": AdaptadorBedrock,
    "ollama": AdaptadorOllama,
    "openai_compativel": AdaptadorOpenAICompativel,
}
PROVEDORES_REAIS: Final = tuple(ADAPTADORES)

#: Cabeçalho de autenticação e prefixo do valor, pela documentação de cada provedor. ``None``:
#: o perfil gravado não usa segredo (Ollama e ``openai_compativel`` locais).
AUTENTICACAO: Final[dict[str, tuple[str, str] | None]] = {
    "openai": ("Authorization", "Bearer "),
    "anthropic": ("x-api-key", ""),
    "gemini": ("x-goog-api-key", ""),
    "azure_openai": ("api-key", ""),
    "bedrock": ("Authorization", "Bearer "),
    "ollama": None,
    "openai_compativel": None,
}

#: Segredo fictício dos testes de exemplo. Não tem formato de chave de nenhum provedor.
SEGREDO_FICTICIO: Final = "valor-ficticio-de-teste-Xq9Zk7"

#: Gateway de produção com o Modo_Simulado desligado e todo perfil ativo: só para exercitar os
#: adaptadores reais sobre o transporte gravado, sem rede (Req 36.1, 34.6).
REDE_LIBERADA: Final[dict[str, Any]] = {
    "modo_simulado": lambda: False,
    "perfil_ativo": lambda _perfil_id: True,
}

ESQUEMA_QUALQUER: Final[dict[str, Any]] = {"type": "object"}


@cache
def gravacao(provedor: str) -> dict[str, Any]:
    return json.loads((PASTA / f"{provedor}.json").read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def cenarios() -> list[tuple[str, str]]:
    return [(p, nome) for p in PROVEDORES_REAIS for nome in gravacao(p)["cenarios"]]


def resposta_http(gravada: dict[str, Any]) -> RespostaHTTP:
    if "corpo_bruto" in gravada:
        corpo = gravada["corpo_bruto"].encode("utf-8")
    else:
        corpo = json.dumps(gravada["corpo"], ensure_ascii=False).encode("utf-8")
    return RespostaHTTP(gravada["status"], corpo, dict(gravada.get("cabecalhos") or {}))


def perfil_de(provedor: str, **mudancas: Any) -> PerfilLLM:
    doc = {**gravacao(provedor)["perfil"], **mudancas}
    return PerfilLLM.de_documento(doc)


def ambiente_de(provedor: str, valor: str = SEGREDO_FICTICIO) -> dict[str, str]:
    ref = gravacao(provedor)["perfil"].get("segredo_ref")
    return {} if ref is None else {ref: valor}


def requisicao(
    provedor: str, *, esquema: bool = False, timeout_ms: int | None = None
) -> RequisicaoAdaptador:
    prompt = gravacao(provedor)["prompt"]
    return RequisicaoAdaptador(
        subagente_id="explicador_amigao",
        tarefa="explicar",
        prompt_sistema=prompt["sistema"],
        prompt_usuario=prompt["usuario"],
        entrada="{}",
        data_referencia=date(2018, 8, 31),
        temperatura=prompt["temperatura"],
        max_tokens=prompt["max_tokens"],
        timeout_ms=prompt["timeout_ms"] if timeout_ms is None else timeout_ms,
        esquema_saida=ESQUEMA_QUALQUER if esquema else None,
    )


@dataclass
class TransporteGravado:
    """Devolve as respostas na ordem. ``FalhaTransporte`` ou outra exceção na fila é levantada."""

    respostas: list[RespostaHTTP | BaseException]
    pedidos: list[PedidoHTTP] = field(default_factory=list)

    def requisitar(self, pedido: PedidoHTTP) -> RespostaHTTP:
        self.pedidos.append(pedido)
        if not self.respostas:
            raise AssertionError("transporte gravado sem resposta para este pedido")
        proxima = self.respostas.pop(0)
        if isinstance(proxima, BaseException):
            raise proxima
        return proxima


@dataclass
class RelogioPasso:
    """Relógio monotônico que anda ``passo_s`` a cada leitura."""

    passo_s: float = 0.05
    agora: float = 100.0

    def __call__(self) -> float:
        valor = self.agora
        self.agora += self.passo_s
        return valor


def adaptador(
    provedor: str,
    respostas: Iterable[RespostaHTTP | BaseException],
    *,
    ambiente: dict[str, str] | None = None,
    relogio: RelogioPasso | None = None,
) -> tuple[AdaptadorHTTP, TransporteGravado]:
    transporte = TransporteGravado(list(respostas))
    cofre = CofreAmbiente(ambiente_de(provedor) if ambiente is None else ambiente)
    instancia = ADAPTADORES[provedor](
        cofre=cofre, transporte=transporte, relogio=relogio or RelogioPasso()
    )
    return instancia, transporte


def falha(motivo: str) -> FalhaTransporte:
    return FalhaTransporte(motivo)  # type: ignore[arg-type]
