"""Gateway_LLM: ponto único de chamada a LLM (Req 31, 2.2).

Esta versão cobre a interface e a restrição às quatro tarefas de linguagem. Cadeia_Fallback,
guardrails, orçamento e fluxos sensíveis entram nas tarefas 8.5, 8.6, 8.7 e 8.10.
O Gateway não calcula número de negócio: os números vêm do contexto estruturado (SQL e REGRA).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Final

from olist.llm.adaptador import (
    AdaptadorLLM,
    PerfilLLM,
    RequisicaoAdaptador,
    RespostaNormalizada,
    Tarefa,
    validar_tarefa,
)

TEXTO_PADRAO_GENERICO: Final = "Os números foram calculados. Este resumo é um texto padrão, sem IA."


class PerfilNaoConfigurado(LookupError):
    """O perfil pedido pela configuração não existe em ``perfis_llm`` (Req 31.3)."""


@dataclass(frozen=True)
class ConfigLLM:
    """Parte da configuração efetiva que o Gateway usa (Req 28.3, 29.8).

    Não importa ``nucleo``: o chamador entrega os valores resolvidos (``ConfiguracaoEfetiva
    .valores``) e os perfis, e ``de_valores`` extrai o que interessa.
    """

    perfil: str
    perfis: Mapping[str, PerfilLLM]
    temperatura: float = 0.2
    max_tokens: int = 400
    timeout_ms: int = 1500
    timeout_total_ms: int = 2000
    texto_padrao: str = TEXTO_PADRAO_GENERICO

    def perfil_ativo(self) -> PerfilLLM:
        try:
            return self.perfis[self.perfil]
        except KeyError:
            raise PerfilNaoConfigurado(self.perfil) from None

    @classmethod
    def de_valores(
        cls, valores: Mapping[str, Any], perfis: Mapping[str, Mapping[str, Any]]
    ) -> ConfigLLM:
        llm = valores.get("llm") or {}
        return cls(
            perfil=str(llm["perfil"]),
            perfis={pid: PerfilLLM.de_documento(doc) for pid, doc in perfis.items()},
            temperatura=float(llm.get("temperatura", 0.2)),
            max_tokens=int(llm.get("max_tokens", 400)),
            timeout_ms=int(llm.get("timeout_ms", 1500)),
            timeout_total_ms=int(llm.get("timeout_total_ms", 2000)),
            texto_padrao=str(valores.get("texto_padrao") or TEXTO_PADRAO_GENERICO),
        )


@dataclass(frozen=True)
class RequisicaoLLM:
    """Pedido de um Subagente_IA ao Gateway (contexto já estruturado e mascarado)."""

    agente_id: str
    subagente_id: str
    tarefa: str
    contexto: Mapping[str, Any]
    data_referencia: date
    esquema_saida: Mapping[str, Any] | None = field(default=None, repr=False)


@dataclass(frozen=True)
class RespostaLLM:
    """Resultado de ``completar`` com o que o Card precisa (Req 33.10)."""

    texto: str
    perfil_usado: str
    resposta: RespostaNormalizada


def entrada_canonica(req: RequisicaoLLM) -> str:
    """Texto estável que identifica a chamada: subagente, tarefa e contexto estruturado.

    O Modo_Simulado deriva a saída daqui (Req 36.2). Chaves ordenadas, então a mesma entrada
    gera o mesmo texto em qualquer ordem de montagem do contexto.
    """
    return json.dumps(
        {"subagente": req.subagente_id, "tarefa": req.tarefa, "contexto": req.contexto},
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    )


class GatewayLLM:
    """Resolve o perfil pela configuração e chama o adaptador do provedor (Req 31.3)."""

    def __init__(self, adaptadores: Mapping[str, AdaptadorLLM]) -> None:
        self._adaptadores = dict(adaptadores)

    def completar(self, req: RequisicaoLLM, config: ConfigLLM) -> RespostaLLM:
        tarefa: Tarefa = validar_tarefa(req.tarefa)
        perfil = config.perfil_ativo()
        adaptador = self._adaptadores[perfil.provedor]
        chamada = RequisicaoAdaptador(
            subagente_id=req.subagente_id,
            tarefa=tarefa,
            prompt_sistema="",
            prompt_usuario="",
            entrada=entrada_canonica(req),
            data_referencia=req.data_referencia,
            temperatura=config.temperatura,
            max_tokens=config.max_tokens,
            timeout_ms=config.timeout_ms,
            esquema_saida=req.esquema_saida,
            contexto=req.contexto,
        )
        resposta = adaptador.chamar(perfil, chamada)
        return RespostaLLM(texto=resposta.texto, perfil_usado=perfil.id, resposta=resposta)
