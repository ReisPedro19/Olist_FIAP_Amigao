"""Adaptadores no formato Chat Completions: OpenAI, Azure OpenAI e ``openai_compativel`` (Req 31.2).

Formato de referência (documentação oficial, consultada na tarefa 23.1):

* OpenAI: ``POST {endpoint}/chat/completions`` com ``Authorization: Bearer``. Endpoint padrão
  ``https://api.openai.com/v1``. O limite de saída vai em ``max_completion_tokens``, que substitui o
  ``max_tokens`` descontinuado.
* Azure OpenAI (API v1): ``POST https://<recurso>.openai.azure.com/openai/v1/chat/completions`` com
  o cabeçalho ``api-key``. O ``modelo`` do perfil é o nome da implantação. O endpoint do perfil é a
  URL do recurso, com ou sem ``/openai/v1``. Filtro de conteúdo do Azure no prompt responde 400 com
  ``error.code = "content_filter"`` e vira ``filtro``.
* ``openai_compativel`` (vLLM, LM Studio, llama.cpp e afins): mesmo caminho da OpenAI sobre o
  endpoint do perfil, com ``max_tokens`` (o campo que esses servidores aceitam) e ``Bearer`` só
  quando o perfil tem ``segredo_ref``.

Resposta: ``choices[0].message.content``, ``choices[0].finish_reason`` (``stop``, ``length``,
``content_filter``, ``tool_calls``) e ``usage.prompt_tokens``/``usage.completion_tokens``. Uma
recusa do modelo (``message.refusal`` preenchido) vira ``filtro``.
"""

from __future__ import annotations

from typing import Any, ClassVar, Final

from olist.llm.adaptador import MotivoFalha, MotivoTermino, PerfilLLM, RequisicaoAdaptador
from olist.llm.adaptadores.base import (
    AdaptadorHTTP,
    Interpretada,
    RespostaMalformada,
    campo,
    inteiro_opcional,
    mensagens_chat,
    motivo_do_status,
)
from olist.llm.adaptadores.transporte import PedidoHTTP
from olist.llm.cofre import Segredo

MOTIVOS_OPENAI: Final[dict[str, MotivoTermino]] = {
    "stop": "stop",
    "length": "length",
    "content_filter": "filtro",
}

_SUFIXO_AZURE: Final = "/openai/v1"


def interpretar_chat_completions(corpo: Any) -> Interpretada:
    """Resposta 200 do Chat Completions, igual nos três provedores."""
    escolha = campo(corpo, "choices", 0)
    mensagem = campo(escolha, "message")
    if not isinstance(mensagem, dict):
        raise RespostaMalformada("message não é objeto")
    uso = corpo.get("usage")
    entrada = inteiro_opcional(uso, "prompt_tokens")
    saida = inteiro_opcional(uso, "completion_tokens")
    if mensagem.get("refusal"):
        return Interpretada("", "filtro", entrada, saida)
    motivo = MOTIVOS_OPENAI.get(campo(escolha, "finish_reason"))
    if motivo is None:
        # ``tool_calls`` e ``function_call``: o Gateway não oferece ferramentas ao modelo.
        raise RespostaMalformada("finish_reason fora do esperado")
    conteudo = mensagem.get("content")
    if conteudo is None and motivo == "filtro":
        conteudo = ""
    if not isinstance(conteudo, str):
        raise RespostaMalformada("content ausente")
    return Interpretada(conteudo, motivo, entrada, saida)


def corpo_chat(req: RequisicaoAdaptador, campo_limite: str, modelo: str) -> dict[str, Any]:
    return {
        "model": modelo,
        "messages": mensagens_chat(req),
        "temperature": req.temperatura,
        campo_limite: req.max_tokens,
    }


class AdaptadorOpenAI(AdaptadorHTTP):
    provedor: ClassVar[str] = "openai"
    endpoint_padrao: ClassVar[str | None] = "https://api.openai.com/v1"
    campo_limite: ClassVar[str] = "max_completion_tokens"

    def url(self, perfil: PerfilLLM) -> str:
        return f"{self.base_url(perfil)}/chat/completions"

    def autenticacao(self, segredo: Segredo | None) -> dict[str, str]:
        return {} if segredo is None else {"Authorization": f"Bearer {segredo.revelar().strip()}"}

    def montar_pedido(
        self, perfil: PerfilLLM, req: RequisicaoAdaptador, segredo: Segredo | None
    ) -> PedidoHTTP:
        corpo = corpo_chat(req, self.campo_limite, self.modelo(perfil))
        return PedidoHTTP(
            url=self.url(perfil),
            cabecalhos=self.cabecalhos_json(**self.autenticacao(segredo)),
            corpo=self.corpo_json(corpo),
            timeout_s=req.timeout_ms / 1000,
        )

    def interpretar(self, corpo: Any) -> Interpretada:
        return interpretar_chat_completions(corpo)


class AdaptadorAzureOpenAI(AdaptadorOpenAI):
    provedor: ClassVar[str] = "azure_openai"
    endpoint_padrao: ClassVar[str | None] = None

    def url(self, perfil: PerfilLLM) -> str:
        base = self.base_url(perfil)
        if not base.endswith(_SUFIXO_AZURE):
            base += _SUFIXO_AZURE
        return f"{base}/chat/completions"

    def autenticacao(self, segredo: Segredo | None) -> dict[str, str]:
        return {} if segredo is None else {"api-key": segredo.revelar().strip()}

    def interpretar_erro(self, status: int, corpo: Any) -> Interpretada | MotivoFalha:
        erro = corpo.get("error") if isinstance(corpo, dict) else None
        if status == 400 and isinstance(erro, dict) and erro.get("code") == "content_filter":
            return Interpretada("", "filtro", None, 0)
        return motivo_do_status(status)


class AdaptadorOpenAICompativel(AdaptadorOpenAI):
    provedor: ClassVar[str] = "openai_compativel"
    endpoint_padrao: ClassVar[str | None] = None
    exige_segredo: ClassVar[bool] = False
    campo_limite: ClassVar[str] = "max_tokens"
