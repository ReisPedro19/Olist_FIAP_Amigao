"""Adaptador do Amazon Bedrock pela API Converse, com chave de API do Bedrock (Req 31.2).

Formato de referência (documentação oficial, consultada na tarefa 23.1):
``POST https://bedrock-runtime.<regiao>.amazonaws.com/model/<modelo>/converse`` com
``Authorization: Bearer <chave de API do Bedrock>``. A chave de API dispensa a assinatura SigV4 e,
com ela, o SDK da AWS. O ``modelo`` (id do modelo, perfil de inferência ou ARN) vai codificado no
caminho. Sem ``endpoint`` no perfil, a URL sai de ``regiao_processamento``, que precisa ter a forma
de uma região da AWS (``sa-east-1``).

Resposta: ``output.message.content[*].text``, ``stopReason`` (``end_turn``, ``stop_sequence``,
``max_tokens``, ``guardrail_intervened``, ``content_filtered`` e outros) e
``usage.inputTokens``/``usage.outputTokens``. Erros: 429 (``ThrottlingException`` e
``ModelNotReadyException``) é ``limite_taxa``; 408 (``ModelTimeoutException``) é ``timeout``; 401 e
403 (``AccessDeniedException``) são ``nao_autorizado``; 424 e 5xx são ``erro``.
"""

from __future__ import annotations

import re
from typing import Any, ClassVar, Final
from urllib.parse import quote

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

#: Região da AWS (``sa-east-1``, ``us-gov-west-1``). Recusa qualquer coisa que mude o host.
REGIAO_AWS: Final = re.compile(r"[a-z]{2}(?:-[a-z]+)+-\d{1,2}")

MOTIVOS_BEDROCK: Final[dict[str, MotivoTermino]] = {
    "end_turn": "stop",
    "stop_sequence": "stop",
    "max_tokens": "length",
    "model_context_window_exceeded": "length",
    "guardrail_intervened": "filtro",
    "content_filtered": "filtro",
}


class AdaptadorBedrock(AdaptadorHTTP):
    provedor: ClassVar[str] = "bedrock"

    def base_url(self, perfil: PerfilLLM) -> str:
        if perfil.endpoint:
            return perfil.endpoint.rstrip("/")
        regiao = perfil.regiao_processamento or ""
        if REGIAO_AWS.fullmatch(regiao) is None:
            raise RespostaMalformada("região inválida")
        return f"https://bedrock-runtime.{regiao}.amazonaws.com"

    def montar_pedido(
        self, perfil: PerfilLLM, req: RequisicaoAdaptador, segredo: Segredo | None
    ) -> PedidoHTTP:
        if segredo is None:
            raise RespostaMalformada("segredo obrigatório")
        modelo = quote(self.modelo(perfil), safe="")
        corpo = {
            "system": [{"text": req.prompt_sistema}],
            "messages": [{"role": "user", "content": [{"text": req.prompt_usuario}]}],
            "inferenceConfig": {"maxTokens": req.max_tokens, "temperature": req.temperatura},
        }
        return PedidoHTTP(
            url=f"{self.base_url(perfil)}/model/{modelo}/converse",
            cabecalhos=self.cabecalhos_json(Authorization=f"Bearer {segredo.revelar().strip()}"),
            corpo=self.corpo_json(corpo),
            timeout_s=req.timeout_ms / 1000,
        )

    def interpretar(self, corpo: Any) -> Interpretada:
        motivo = MOTIVOS_BEDROCK.get(campo(corpo, "stopReason"))
        if motivo is None:
            raise RespostaMalformada("stopReason fora do esperado")
        uso = corpo.get("usage")
        entrada = inteiro_opcional(uso, "inputTokens")
        saida = inteiro_opcional(uso, "outputTokens")
        blocos = campo(corpo, "output", "message", "content")
        if not isinstance(blocos, list):
            raise RespostaMalformada("content não é lista")
        partes = [
            texto_de(bloco["text"])
            for bloco in blocos
            if isinstance(bloco, dict) and "text" in bloco
        ]
        if not partes and motivo != "filtro":
            raise RespostaMalformada("sem bloco de texto")
        return Interpretada("".join(partes), motivo, entrada, saida)
