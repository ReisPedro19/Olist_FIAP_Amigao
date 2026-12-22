"""Serviço de Rascunhos: ``POST /v1/reviews/casos/{id}/rascunhos`` sem HTTP (tarefa 16.4; R-19,
R-15; Req 2.7, 41.5).

A rota é um atalho de ``POST /v1/acoes`` com ``tipo = gerar_rascunho``: o Serviço localiza o Card
``review_caso`` do caso e entrega o pedido ao ``ServicoAcoes``, que garante idempotência (F3),
versão (F4), ciclo de vida (F2), log (Req 2.9) e o evento ``card.atualizado``. Este módulo não
repete nenhuma dessas regras. O efeito (S6 e S7) é do Reviews e entra no ``ServicoAcoes`` pela
porta ``EfeitoAcao``.

**Contrato sem corpo.** O OpenAPI 1.6.0 não traz ``requestBody`` na rota, então o Painel não envia
``id_acao`` nem ``versao_card``. Sem eles, o Serviço usa a versão do Card que acabou de ler e
deriva o ``id_acao`` (UUID v5) de ``card_id``, dessa versão e do usuário. Dois pedidos
simultâneos sobre a mesma versão têm o mesmo ``id_acao`` e a segunda resposta é a guardada da
primeira, sem nova versão do rascunho. Uma ação que mude o Card entre a leitura e o registro dá
409 ``CONFLITO_VERSAO``. Quem chama pode passar ``id_acao`` e ``versao_card`` explícitos, para o
dia em que o contrato os aceitar (pedido ao arquiteto-python registrado na entrega).

**Dono do caso.** O localizador recebe o ``seller_id`` e devolve só o Card dele. Caso inexistente e
caso de outro seller dão ``CasoNaoEncontrado``, para a resposta não revelar quais casos existem
(ADR-004).

**Camadas (ADR-003).** O ``nucleo`` não importa ``api`` nem ``dados``: o localizador chega por
porta, ligado pela raiz de composição (tarefa 17.4).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, Final
from uuid import UUID, uuid5

from olist.nucleo.acoes import PedidoAcao, ServicoAcoes
from olist.nucleo.estados_card import TIPO_REVIEW, PayloadAcao

TIPO_ACAO: Final = "gerar_rascunho"
#: Espaço de nomes fixo do ``id_acao`` derivado. O valor não é segredo.
ESPACO_ID_ACAO: Final = UUID("6f0f3c1e-5a52-4f0e-9a43-0b4c1d7e8a16")

LocalizadorCardCaso = Callable[[str, str], Mapping[str, Any] | None]
"""``(caso_id, seller_id) -> Card review_caso`` do seller, ou ``None``. Ligado pela composição."""


class CasoNaoEncontrado(LookupError):
    """O caso não existe, não é um ``review_caso`` ou é de outro seller."""


def id_acao_derivado(card_id: str, versao_card: int, usuario_id: str) -> str:
    """UUID v5 estável para o mesmo Card, versão e usuário."""
    return str(uuid5(ESPACO_ID_ACAO, f"{TIPO_ACAO}|{card_id}|{versao_card}|{usuario_id}"))


class ServicoRascunhos:
    """Pede ao Serviço de Ações uma nova versão do rascunho do caso."""

    def __init__(self, *, acoes: ServicoAcoes, localizar_card: LocalizadorCardCaso) -> None:
        self._acoes = acoes
        self._localizar_card = localizar_card

    def gerar(
        self,
        *,
        caso_id: str,
        usuario_id: str,
        seller_id: str,
        correlacao: str,
        id_acao: str | None = None,
        versao_card: int | None = None,
    ) -> dict[str, Any]:
        """Devolve o Card atualizado. Levanta ``CasoNaoEncontrado`` e ``ErroAcao``."""
        card = self._localizar_card(caso_id, seller_id)
        if card is None or card.get("tipo") != TIPO_REVIEW or card.get("seller_id") != seller_id:
            raise CasoNaoEncontrado("Caso não encontrado.")
        card_id = str(card["card_id"])
        versao = versao_card if versao_card is not None else int(card["versao_card"])
        resposta = self._acoes.registrar(
            PedidoAcao(
                id_acao=id_acao or id_acao_derivado(card_id, versao, usuario_id),
                tipo=TIPO_ACAO,
                card_id=card_id,
                versao_card=versao,
                payload=PayloadAcao(),
                usuario_id=usuario_id,
                seller_id=seller_id,
                correlacao=correlacao,
            )
        )
        card_novo: dict[str, Any] = resposta["card"]
        return card_novo


__all__ = [
    "CasoNaoEncontrado",
    "LocalizadorCardCaso",
    "ServicoRascunhos",
    "id_acao_derivado",
]
