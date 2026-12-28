"""Falsos do Gateway_LLM para os testes de propriedade: relógio, registro e adaptadores.

Nada aqui abre rede, lê a data atual ou dorme. O relógio é injetado no ``ExecutorCadeia``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from olist.llm.adaptador import (
    ErroLimiteTaxa,
    ErroNaoAutorizado,
    ErroProvedor,
    ErroTimeout,
    PerfilLLM,
    RequisicaoAdaptador,
    RespostaNormalizada,
)
from olist.llm.fallback import EventoLLM

#: Cada passo avança o relógio em ``ms + FOLGA_MS``. A folga de um quarto de milissegundo evita
#: que o erro de ponto flutuante de ``(fim - inicio) * 1000`` trunque 299,99999 para 299.
FOLGA_MS = 0.25


class RelogioMonotonico:
    """Relógio monotônico em segundos, controlado pelos adaptadores falsos."""

    def __init__(self) -> None:
        self.ms = 0.0

    def __call__(self) -> float:
        return self.ms / 1000

    def avancar(self, ms: int) -> None:
        self.ms += ms + FOLGA_MS


class Registro:
    """``RegistroEventos`` em memória."""

    def __init__(self) -> None:
        self.eventos: list[EventoLLM] = []

    def anexar(self, evento: EventoLLM) -> None:
        self.eventos.append(evento)


@dataclass
class PassoRoteiro:
    """Um resultado de tentativa: ``tipo`` e duração em milissegundos."""

    tipo: str
    ms: int


class AdaptadorRoteirizado:
    """Adaptador que segue um roteiro de passos e guarda as chamadas recebidas.

    Tipos: ``ok`` (texto válido), ``invalida`` (texto com PII), ``erro``, ``limite_taxa``,
    ``nao_autorizado`` e ``timeout`` (``ErroProvedor``), ``excecao`` (bug do adaptador:
    ``RuntimeError``).
    """

    TEXTO_VALIDO = "Resumo pronto."
    TEXTO_INVALIDO = "Fale com ana@example.com agora."

    def __init__(self, relogio: RelogioMonotonico, passos: list[PassoRoteiro]) -> None:
        self.relogio = relogio
        self.passos = list(passos)
        self.chamadas: list[tuple[PerfilLLM, RequisicaoAdaptador]] = []

    def chamar(self, perfil: PerfilLLM, req: RequisicaoAdaptador) -> RespostaNormalizada:
        self.chamadas.append((perfil, req))
        passo = self.passos.pop(0)
        self.relogio.avancar(passo.ms)
        if passo.tipo == "erro":
            raise ErroProvedor("erro", passo.ms)
        if passo.tipo == "limite_taxa":
            raise ErroLimiteTaxa(passo.ms)
        if passo.tipo == "nao_autorizado":
            raise ErroNaoAutorizado(passo.ms)
        if passo.tipo == "timeout":
            raise ErroTimeout(passo.ms)
        if passo.tipo == "excecao":
            raise RuntimeError("falha interna do adaptador")
        texto = self.TEXTO_VALIDO if passo.tipo == "ok" else self.TEXTO_INVALIDO
        return RespostaNormalizada(texto, "stop", 10, 5, perfil.id, passo.ms)


@dataclass
class AdaptadorFixo:
    """Adaptador que devolve sempre o mesmo texto e guarda as chamadas."""

    texto: str
    tokens: tuple[int, int] = (3, 2)
    chamadas: list[tuple[PerfilLLM, RequisicaoAdaptador]] = field(default_factory=list)

    def chamar(self, perfil: PerfilLLM, req: RequisicaoAdaptador) -> RespostaNormalizada:
        self.chamadas.append((perfil, req))
        return RespostaNormalizada(self.texto, "stop", *self.tokens, perfil.id, 10)


@dataclass
class AdaptadorPorFuncao:
    """Adaptador que delega a uma função e guarda as chamadas."""

    funcao: Callable[[PerfilLLM, RequisicaoAdaptador], RespostaNormalizada]
    chamadas: list[tuple[PerfilLLM, RequisicaoAdaptador]] = field(default_factory=list)

    def chamar(self, perfil: PerfilLLM, req: RequisicaoAdaptador) -> RespostaNormalizada:
        self.chamadas.append((perfil, req))
        return self.funcao(perfil, req)


class FonteIdFixa:
    """Identificador de bloco fixo, para comparar prompts entre chamadas."""

    def __init__(self, valor: str = "idfixo0123456789") -> None:
        self.valor = valor

    def novo(self) -> str:
        return self.valor


def perfil_doc(
    pid: str, provedor: str, *, local: bool, segredo_ref: str | None = None
) -> dict[str, Any]:
    """Documento de perfil no formato de ``contratos/configuracao/perfil_llm.json``."""
    doc: dict[str, Any] = {"id": pid, "provedor": provedor, "local": local}
    if segredo_ref is not None:
        doc["segredo_ref"] = segredo_ref
    return doc


def perfis_de(docs: Mapping[str, Mapping[str, Any]]) -> dict[str, PerfilLLM]:
    return {pid: PerfilLLM.de_documento(doc) for pid, doc in docs.items()}
