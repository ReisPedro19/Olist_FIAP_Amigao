"""Serviço de Cards: leitura de ``GET /v1/cards`` e ``GET /v1/cards/{card_id}``, sem HTTP (FUM-1;
Req 46.1, 46.4, 46.6, 41.12; R-15).

**Fonte.** O mesmo repositório de Cards em que o Serviço de Ações, o Amigão, o Reviews, o Mercado
e a Reativação gravam. O Serviço não escreve nada, não roda pipeline e não lê relógio.

**Ordem (contrato).** Do Card criado há menos tempo para o mais antigo e, em empate, por
``card_id`` crescente. "Criado" é o primeiro salvamento do ``card_id`` no repositório: uma versão
nova do Card não o traz de volta ao topo. A chave é total, então a ordem é estável entre chamadas.

**Cursor.** Opaco, por posição na ordem (a chave do último item, em JSON base64url), como na caixa
de entrada do Reviews. Cursor que o Serviço não emitiu levanta ``CursorInvalido`` (400 na rota).

**Card inválido (Req 46.6).** Só sai o Card que o validador injetado aceita (Esquema_Card 1.1 e
varredura de PII). A lista valida só os Cards da página e descarta o recusado, então ``total``
conta também um Card recusado e a página pode vir com menos itens que ``limite``. O detalhe de um
Card recusado levanta ``CardInvalido`` (500 ``CARD_INVALIDO``).

**Escopo (ADR-004).** A lista é sempre de um seller. No detalhe, ``seller_id = None`` é o
Administrador, que lê qualquer Card. Card de outro seller e Card inexistente levantam o mesmo
``CardNaoEncontrado``, para a resposta não revelar quais Cards existem. Caso escalado do Reviews
sai sem ``rascunho`` (Req 41.12), como em ``GET /v1/reviews/casos``.
"""

from __future__ import annotations

import base64
import binascii
import copy
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, Protocol

from olist.nucleo.casos import (
    LIMITE_MAXIMO,
    LIMITE_PADRAO,
    CardValido,
    CursorInvalido,
    PaginaCasos,
    sem_rascunho_se_escalado,
)
from olist.nucleo.estados_card import TIPO_REVIEW

ChaveCard = tuple[int, str]
"""(menos a ordem de criação, ``card_id``). Menor vem primeiro."""

_TAMANHO_CHAVE: Final = 2


class CardNaoEncontrado(LookupError):
    """O Card não existe ou é de outro seller."""


class CardInvalido(ValueError):
    """O Card guardado não passa na validação (esquema ou PII) e não pode sair."""


class RepositorioCardsLeitura(Protocol):
    """Leitura dos Cards guardados, de todos os tipos."""

    def obter(self, card_id: str) -> Mapping[str, Any] | None: ...

    def listar_do_seller(self, seller_id: str) -> Sequence[tuple[int, Mapping[str, Any]]]:
        """``(ordem_de_criacao, Card)`` dos Cards do seller, em qualquer ordem."""
        ...


def _para_sair(card: Mapping[str, Any]) -> dict[str, Any]:
    """Cópia do Card. Só o ``review_caso`` tem rascunho e escalonamento."""
    if card.get("tipo") == TIPO_REVIEW:
        return sem_rascunho_se_escalado(card)
    return copy.deepcopy(dict(card))


def _chave(item: tuple[int, Mapping[str, Any]]) -> ChaveCard:
    ordem, card = item
    return (-ordem, str(card["card_id"]))


def _codificar(chave: ChaveCard) -> str:
    bruto = json.dumps(list(chave), separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(bruto).decode("ascii").rstrip("=")


def _decodificar(cursor: str) -> ChaveCard:
    try:
        bruto = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        valor = json.loads(bruto.decode("utf-8"))
    except (binascii.Error, ValueError):
        raise CursorInvalido("cursor não reconhecido") from None
    if not (
        isinstance(valor, list)
        and len(valor) == _TAMANHO_CHAVE
        and type(valor[0]) is int
        and isinstance(valor[1], str)
    ):
        raise CursorInvalido("cursor não reconhecido")
    return (valor[0], valor[1])


@dataclass(frozen=True)
class ServicoCards:
    """Lista e detalha os Cards do seller."""

    repositorio: RepositorioCardsLeitura
    card_valido: CardValido
    seller_existe: Callable[[str], bool]

    def listar(
        self,
        *,
        seller_id: str,
        agente: str | None = None,
        limite: int = LIMITE_PADRAO,
        cursor: str | None = None,
    ) -> PaginaCasos:
        """Página dos Cards do seller. Levanta ``CardNaoEncontrado`` (seller fora da carga),
        ``CursorInvalido`` e ``ValueError`` (limite)."""
        if not 1 <= limite <= LIMITE_MAXIMO:
            raise ValueError("limite fora de 1 a 100")
        posicao = _decodificar(cursor) if cursor is not None else None
        if not self.seller_existe(seller_id):
            raise CardNaoEncontrado("Seller não encontrado.")
        filtrados = sorted(
            (
                item
                for item in self.repositorio.listar_do_seller(seller_id)
                if item[1].get("seller_id") == seller_id
                and (agente is None or item[1].get("agente") == agente)
            ),
            key=_chave,
        )
        restantes = [i for i in filtrados if posicao is None or _chave(i) > posicao]
        pagina = restantes[:limite]
        tem_mais = len(restantes) > limite
        return PaginaCasos(
            itens=[_para_sair(c) for _, c in pagina if self.card_valido(c)],
            total=len(filtrados),
            proximo_cursor=_codificar(_chave(pagina[-1])) if tem_mais else None,
        )

    def obter(self, *, card_id: str, seller_id: str | None) -> dict[str, Any]:
        """Card na versão atual. ``seller_id = None`` é o Administrador.

        Levanta ``CardNaoEncontrado`` e ``CardInvalido``.
        """
        card = self.repositorio.obter(card_id)
        if card is None or (seller_id is not None and card.get("seller_id") != seller_id):
            raise CardNaoEncontrado("Card não encontrado.")
        if not self.card_valido(card):
            raise CardInvalido("Card fora do Esquema_Card.")
        return _para_sair(card)


__all__ = [
    "CardInvalido",
    "CardNaoEncontrado",
    "RepositorioCardsLeitura",
    "ServicoCards",
]
