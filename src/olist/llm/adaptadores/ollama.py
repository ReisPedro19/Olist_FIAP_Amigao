"""Adaptador do Ollama pela API nativa ``/api/chat`` (Req 31.2, Perfil_Local).

Formato de referência (documentação oficial, consultada na tarefa 23.1):
``POST {endpoint}/api/chat``
com ``"stream": false``. Temperatura e limite de saída vão em ``options`` (``temperature`` e
``num_predict``). Sem autenticação por padrão. Com ``segredo_ref`` no perfil (Ollama atrás de um
proxy local), o adaptador manda ``Authorization: Bearer``.

Resposta: ``message.content``, ``done``, ``done_reason`` (``stop`` ou ``length``) e as contagens
``prompt_eval_count`` e ``eval_count``. ``prompt_eval_count`` some quando o prompt está em cache, e
aí vale a estimativa de 1 token a cada 4 caracteres. Erros chegam como ``{"error": "..."}``.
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
    mensagens_chat,
    texto_de,
)
from olist.llm.adaptadores.transporte import PedidoHTTP
from olist.llm.cofre import Segredo

MOTIVOS_OLLAMA: Final[dict[str, MotivoTermino]] = {"stop": "stop", "length": "length"}


class AdaptadorOllama(AdaptadorHTTP):
    provedor: ClassVar[str] = "ollama"
    exige_segredo: ClassVar[bool] = False

    def montar_pedido(
        self, perfil: PerfilLLM, req: RequisicaoAdaptador, segredo: Segredo | None
    ) -> PedidoHTTP:
        corpo = {
            "model": self.modelo(perfil),
            "messages": mensagens_chat(req),
            "stream": False,
            "options": {"temperature": req.temperatura, "num_predict": req.max_tokens},
        }
        extras = {} if segredo is None else {"Authorization": f"Bearer {segredo.revelar().strip()}"}
        return PedidoHTTP(
            url=f"{self.base_url(perfil)}/api/chat",
            cabecalhos=self.cabecalhos_json(**extras),
            corpo=self.corpo_json(corpo),
            timeout_s=req.timeout_ms / 1000,
        )

    def interpretar(self, corpo: Any) -> Interpretada:
        if campo(corpo, "done") is not True:
            raise RespostaMalformada("resposta incompleta")
        motivo = MOTIVOS_OLLAMA.get(corpo.get("done_reason") or "stop")
        if motivo is None:
            # ``load`` e ``unload``: o modelo foi carregado ou descarregado, sem geração.
            raise RespostaMalformada("done_reason fora do esperado")
        texto = texto_de(campo(corpo, "message", "content"))
        return Interpretada(
            texto,
            motivo,
            inteiro_opcional(corpo, "prompt_eval_count"),
            inteiro_opcional(corpo, "eval_count"),
        )
