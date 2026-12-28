"""Geradores de respostas brutas dos provedores reais (tarefa 23.1; Properties 38, 39 e 44).

``respostas_validas`` gera um corpo 200 no formato documentado de cada provedor, com o resultado
normalizado esperado. ``valores_json`` e ``corpos_mutados`` geram respostas fora do formato, para
conferir que o adaptador só devolve ``RespostaNormalizada`` ou ``ErroProvedor``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Final

from hypothesis import strategies as st

from tests.llm.apoio_provedores import PROVEDORES_REAIS

#: Prompt fixo de ``apoio_provedores.requisicao``: a estimativa de tokens de entrada sai dele.
_PROMPT: Final = "Instrução de sistema." + "Dados do pedido."


def _estimar(texto: str) -> int:
    return math.ceil(len(texto) / 4)


@dataclass(frozen=True)
class RespostaValida:
    provedor: str
    corpo: dict[str, Any]
    texto: str
    motivo_termino: str
    tokens_entrada: int
    tokens_saida: int


textos = st.text(max_size=120)
tokens = st.one_of(st.none(), st.integers(min_value=0, max_value=10**6))
provedores_reais = st.sampled_from(PROVEDORES_REAIS)


def _esperados(entrada: int | None, saida: int | None, texto: str) -> tuple[int, int]:
    return (
        _estimar(_PROMPT) if entrada is None else entrada,
        _estimar(texto) if saida is None else saida,
    )


@st.composite
def _openai(draw: st.DrawFn, provedor: str) -> RespostaValida:
    bruto, motivo = draw(
        st.sampled_from([("stop", "stop"), ("length", "length"), ("content_filter", "filtro")])
    )
    texto = draw(textos)
    recusa = draw(st.one_of(st.none(), st.just(""), textos.filter(bool)))
    conteudo: str | None = texto
    if motivo == "filtro" and draw(st.booleans()):
        conteudo = None
    entrada, saida = draw(tokens), draw(tokens)
    corpo: dict[str, Any] = {
        "id": "chatcmpl-x",
        "object": "chat.completion",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": conteudo, "refusal": recusa},
                "finish_reason": bruto,
            }
        ],
    }
    uso = {
        k: v for k, v in (("prompt_tokens", entrada), ("completion_tokens", saida)) if v is not None
    }
    if uso or draw(st.booleans()):
        corpo["usage"] = uso
    if recusa:
        final, motivo_final = "", "filtro"
    else:
        final, motivo_final = (conteudo or ""), motivo
    e, s = _esperados(entrada, saida, final)
    return RespostaValida(provedor, corpo, final, motivo_final, e, s)


_ANTHROPIC: Final = {
    "end_turn": "stop",
    "stop_sequence": "stop",
    "max_tokens": "length",
    "model_context_window_exceeded": "length",
    "refusal": "filtro",
}


@st.composite
def _anthropic(draw: st.DrawFn) -> RespostaValida:
    bruto = draw(st.sampled_from(sorted(_ANTHROPIC)))
    motivo = _ANTHROPIC[bruto]
    partes = draw(st.lists(textos, min_size=0 if motivo == "filtro" else 1, max_size=3))
    blocos: list[dict[str, Any]] = [{"type": "text", "text": t} for t in partes]
    if draw(st.booleans()):
        blocos.insert(0, {"type": "thinking", "thinking": draw(textos), "signature": "s"})
    entrada, saida = draw(tokens), draw(tokens)
    corpo: dict[str, Any] = {"type": "message", "role": "assistant", "content": blocos,
                             "stop_reason": bruto}  # fmt: skip
    if entrada is not None or saida is not None:
        corpo["usage"] = {
            k: v for k, v in (("input_tokens", entrada), ("output_tokens", saida)) if v is not None
        }
    texto = "".join(partes)
    return RespostaValida("anthropic", corpo, texto, motivo, *_esperados(entrada, saida, texto))


_GEMINI: Final = {
    "STOP": "stop",
    "MAX_TOKENS": "length",
    "SAFETY": "filtro",
    "RECITATION": "filtro",
    "LANGUAGE": "filtro",
    "BLOCKLIST": "filtro",
    "PROHIBITED_CONTENT": "filtro",
    "SPII": "filtro",
}


@st.composite
def _gemini(draw: st.DrawFn) -> RespostaValida:
    bruto = draw(st.sampled_from(sorted(_GEMINI)))
    motivo = _GEMINI[bruto]
    partes = draw(st.lists(st.tuples(textos, st.booleans()), max_size=3))
    entrada, saida, pensamento = draw(tokens), draw(tokens), draw(tokens)
    candidato: dict[str, Any] = {"finishReason": bruto, "index": 0}
    sem_conteudo = motivo == "filtro" and draw(st.booleans())
    if not sem_conteudo:
        candidato["content"] = {
            "role": "model",
            "parts": [{"text": t, "thought": True} if p else {"text": t} for t, p in partes],
        }
    corpo: dict[str, Any] = {"candidates": [candidato]}
    uso = {
        k: v
        for k, v in (
            ("promptTokenCount", entrada),
            ("candidatesTokenCount", saida),
            ("thoughtsTokenCount", pensamento),
        )
        if v is not None
    }
    if uso:
        corpo["usageMetadata"] = uso
    texto = "" if sem_conteudo else "".join(t for t, p in partes if not p)
    saida_esperada = saida + pensamento if saida is not None and pensamento is not None else saida
    return RespostaValida(
        "gemini", corpo, texto, motivo, *_esperados(entrada, saida_esperada, texto)
    )


_BEDROCK: Final = {
    "end_turn": "stop",
    "stop_sequence": "stop",
    "max_tokens": "length",
    "model_context_window_exceeded": "length",
    "guardrail_intervened": "filtro",
    "content_filtered": "filtro",
}


@st.composite
def _bedrock(draw: st.DrawFn) -> RespostaValida:
    bruto = draw(st.sampled_from(sorted(_BEDROCK)))
    motivo = _BEDROCK[bruto]
    partes = draw(st.lists(textos, min_size=0 if motivo == "filtro" else 1, max_size=3))
    entrada, saida = draw(tokens), draw(tokens)
    corpo: dict[str, Any] = {
        "output": {"message": {"role": "assistant", "content": [{"text": t} for t in partes]}},
        "stopReason": bruto,
        "metrics": {"latencyMs": draw(st.integers(0, 10**5))},
    }
    uso = {k: v for k, v in (("inputTokens", entrada), ("outputTokens", saida)) if v is not None}
    if uso:
        corpo["usage"] = uso
    texto = "".join(partes)
    return RespostaValida("bedrock", corpo, texto, motivo, *_esperados(entrada, saida, texto))


@st.composite
def _ollama(draw: st.DrawFn) -> RespostaValida:
    bruto = draw(st.sampled_from([None, "stop", "length"]))
    texto = draw(textos)
    entrada, saida = draw(tokens), draw(tokens)
    corpo: dict[str, Any] = {"model": "m", "message": {"role": "assistant", "content": texto},
                             "done": True}  # fmt: skip
    if bruto is not None:
        corpo["done_reason"] = bruto
    if entrada is not None:
        corpo["prompt_eval_count"] = entrada
    if saida is not None:
        corpo["eval_count"] = saida
    motivo = "length" if bruto == "length" else "stop"
    return RespostaValida("ollama", corpo, texto, motivo, *_esperados(entrada, saida, texto))


def resposta_valida(provedor: str) -> st.SearchStrategy[RespostaValida]:
    if provedor in ("openai", "azure_openai", "openai_compativel"):
        return _openai(provedor)
    return {"anthropic": _anthropic, "gemini": _gemini, "bedrock": _bedrock, "ollama": _ollama}[
        provedor
    ]()


respostas_validas = provedores_reais.flatmap(resposta_valida)

valores_json = st.recursive(
    st.none()
    | st.booleans()
    | st.integers()
    | st.floats(allow_nan=False, allow_infinity=False)
    | st.text(max_size=20),
    lambda filhos: (
        st.lists(filhos, max_size=4) | st.dictionaries(st.text(max_size=12), filhos, max_size=4)
    ),
    max_leaves=12,
)


def _caminhos(valor: Any, prefixo: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    caminhos: list[tuple[Any, ...]] = [prefixo] if prefixo else []
    if isinstance(valor, dict):
        for chave, filho in valor.items():
            caminhos += _caminhos(filho, (*prefixo, chave))
    elif isinstance(valor, list):
        for indice, filho in enumerate(valor):
            caminhos += _caminhos(filho, (*prefixo, indice))
    return caminhos


@st.composite
def corpos_mutados(draw: st.DrawFn) -> tuple[str, Any]:
    """Corpo válido com um campo removido ou trocado por um valor JSON qualquer."""
    valida = draw(respostas_validas)
    corpo = _copiar(valida.corpo)
    caminhos = _caminhos(corpo)
    if not caminhos:
        return valida.provedor, corpo
    caminho = draw(st.sampled_from(caminhos))
    pai: Any = corpo
    for passo in caminho[:-1]:
        pai = pai[passo]
    if draw(st.booleans()):
        del pai[caminho[-1]]
    else:
        pai[caminho[-1]] = draw(valores_json)
    return valida.provedor, corpo


def _copiar(valor: Any) -> Any:
    if isinstance(valor, dict):
        return {k: _copiar(v) for k, v in valor.items()}
    if isinstance(valor, list):
        return [_copiar(v) for v in valor]
    return valor


#: Desfechos de uma tentativa num provedor real, para a Cadeia_Fallback (Property 39).
DESFECHOS: Final = ("ok", "filtro", "401", "429", "500", "503", "timeout", "malformado")
desfechos = st.sampled_from(DESFECHOS)
