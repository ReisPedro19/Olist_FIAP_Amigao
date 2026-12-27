"""Adaptador da API Gemini (``generateContent``) do Google (Req 31.2).

Formato de referência (documentação oficial, consultada na tarefa 23.1):
``POST {endpoint}/models/{modelo}:generateContent`` com o cabeçalho ``x-goog-api-key``. Endpoint
padrão ``https://generativelanguage.googleapis.com/v1beta``. A chave nunca vai na query string
(``?key=``), que acabaria em log de proxy. O prompt de sistema vai em ``systemInstruction``.

Resposta: ``candidates[0].content.parts[*].text`` (as partes com ``thought: true`` ficam de fora),
``candidates[0].finishReason`` e ``usageMetadata``. ``thoughtsTokenCount`` entra nos tokens de
saída, porque é cobrado como saída. Prompt bloqueado chega sem ``candidates`` e com
``promptFeedback.blockReason``, e vira ``filtro``. Erros seguem
``{"error": {"code", "message", "status"}}``; 429 é ``RESOURCE_EXHAUSTED``.
"""

from __future__ import annotations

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

#: ``finishReason`` conhecidos. Os de bloqueio viram ``filtro``. Os outros (``OTHER``,
#: ``MALFORMED_FUNCTION_CALL``, ``UNEXPECTED_TOOL_CALL`` etc.) são ``erro``.
MOTIVOS_GEMINI: Final[dict[str, MotivoTermino]] = {
    "STOP": "stop",
    "MAX_TOKENS": "length",
    "SAFETY": "filtro",
    "RECITATION": "filtro",
    "LANGUAGE": "filtro",
    "BLOCKLIST": "filtro",
    "PROHIBITED_CONTENT": "filtro",
    "SPII": "filtro",
}


class AdaptadorGemini(AdaptadorHTTP):
    provedor: ClassVar[str] = "gemini"
    endpoint_padrao: ClassVar[str | None] = "https://generativelanguage.googleapis.com/v1beta"

    def montar_pedido(
        self, perfil: PerfilLLM, req: RequisicaoAdaptador, segredo: Segredo | None
    ) -> PedidoHTTP:
        if segredo is None:
            raise RespostaMalformada("segredo obrigatório")
        modelo = quote(self.modelo(perfil), safe="")
        corpo = {
            "systemInstruction": {"parts": [{"text": req.prompt_sistema}]},
            "contents": [{"role": "user", "parts": [{"text": req.prompt_usuario}]}],
            "generationConfig": {
                "temperature": req.temperatura,
                "maxOutputTokens": req.max_tokens,
            },
        }
        return PedidoHTTP(
            url=f"{self.base_url(perfil)}/models/{modelo}:generateContent",
            cabecalhos=self.cabecalhos_json(**{"x-goog-api-key": segredo.revelar().strip()}),
            corpo=self.corpo_json(corpo),
            timeout_s=req.timeout_ms / 1000,
        )

    def interpretar(self, corpo: Any) -> Interpretada:
        if not isinstance(corpo, dict):
            raise RespostaMalformada("corpo não é objeto")
        uso = corpo.get("usageMetadata")
        entrada = inteiro_opcional(uso, "promptTokenCount")
        candidatos = corpo.get("candidates")
        if not candidatos:
            if isinstance(corpo.get("promptFeedback"), dict) and corpo["promptFeedback"].get(
                "blockReason"
            ):
                return Interpretada("", "filtro", entrada, 0)
            raise RespostaMalformada("sem candidates")
        candidato = campo(candidatos, 0)
        saida = inteiro_opcional(uso, "candidatesTokenCount")
        pensamento = inteiro_opcional(uso, "thoughtsTokenCount")
        if saida is not None and pensamento is not None:
            saida += pensamento
        motivo = MOTIVOS_GEMINI.get(campo(candidato, "finishReason"))
        if motivo is None:
            raise RespostaMalformada("finishReason fora do esperado")
        conteudo = candidato.get("content") if isinstance(candidato, dict) else None
        partes = conteudo.get("parts") if isinstance(conteudo, dict) else None
        if partes is None and motivo == "filtro":
            return Interpretada("", motivo, entrada, saida)
        if not isinstance(partes, list):
            raise RespostaMalformada("parts ausente")
        textos = [
            texto_de(campo(parte, "text"))
            for parte in partes
            if isinstance(parte, dict) and "text" in parte and not parte.get("thought")
        ]
        return Interpretada("".join(textos), motivo, entrada, saida)
