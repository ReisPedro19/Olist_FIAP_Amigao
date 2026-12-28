"""Adaptador da API Messages da Anthropic (Req 31.2).

Formato de referência (documentação oficial, consultada na tarefa 23.1):
``POST {endpoint}/messages``
com os cabeçalhos ``x-api-key`` e ``anthropic-version: 2023-06-01``. Endpoint padrão
``https://api.anthropic.com/v1``. O prompt de sistema vai no campo ``system``, fora de
``messages``.

Resposta: ``content`` (lista de blocos, só os do tipo ``text`` entram no texto), ``stop_reason``
(``end_turn``, ``stop_sequence``, ``max_tokens``, ``refusal``, ``tool_use``, ``pause_turn``) e
``usage.input_tokens``/``usage.output_tokens``. Erros chegam como
``{"type": "error", "error": {"type": ..., "message": ...}}``: 429 é ``rate_limit_error`` e 529 é
``overloaded_error``, tratado como ``erro`` (5xx).
"""

from __future__ import annotations

from typing import Any, ClassVar, Final

from olist.llm.adaptador import MotivoTermino, PerfilLLM, RequisicaoAdaptador
from olist.llm.adaptadores.base import (
    AdaptadorHTTP,
    Interpretada,
    RespostaMalformada,
    campo,
    inteiro_opcional,
    texto_de,
)
from olist.llm.adaptadores.transporte import PedidoHTTP
from olist.llm.cofre import Segredo

VERSAO_API: Final = "2023-06-01"

MOTIVOS_ANTHROPIC: Final[dict[str, MotivoTermino]] = {
    "end_turn": "stop",
    "stop_sequence": "stop",
    "max_tokens": "length",
    "model_context_window_exceeded": "length",
    "refusal": "filtro",
}


class AdaptadorAnthropic(AdaptadorHTTP):
    provedor: ClassVar[str] = "anthropic"
    endpoint_padrao: ClassVar[str | None] = "https://api.anthropic.com/v1"

    def montar_pedido(
        self, perfil: PerfilLLM, req: RequisicaoAdaptador, segredo: Segredo | None
    ) -> PedidoHTTP:
        if segredo is None:
            raise RespostaMalformada("segredo obrigatório")
        corpo = {
            "model": self.modelo(perfil),
            "max_tokens": req.max_tokens,
            "temperature": req.temperatura,
            "system": req.prompt_sistema,
            "messages": [{"role": "user", "content": req.prompt_usuario}],
        }
        cabecalhos = self.cabecalhos_json(
            **{"x-api-key": segredo.revelar().strip(), "anthropic-version": VERSAO_API}
        )
        return PedidoHTTP(
            url=f"{self.base_url(perfil)}/messages",
            cabecalhos=cabecalhos,
            corpo=self.corpo_json(corpo),
            timeout_s=req.timeout_ms / 1000,
        )

    def interpretar(self, corpo: Any) -> Interpretada:
        blocos = campo(corpo, "content")
        if not isinstance(blocos, list):
            raise RespostaMalformada("content não é lista")
        uso = corpo.get("usage")
        entrada = inteiro_opcional(uso, "input_tokens")
        saida = inteiro_opcional(uso, "output_tokens")
        motivo = MOTIVOS_ANTHROPIC.get(campo(corpo, "stop_reason"))
        if motivo is None:
            raise RespostaMalformada("stop_reason fora do esperado")
        partes = [
            texto_de(campo(bloco, "text"))
            for bloco in blocos
            if isinstance(bloco, dict) and bloco.get("type") == "text"
        ]
        if not partes and motivo != "filtro":
            raise RespostaMalformada("sem bloco de texto")
        return Interpretada("".join(partes), motivo, entrada, saida)
