"""Serviço de Casos: leitura da caixa de entrada do Reviews + Alertas, sem HTTP (tarefa 17.1;
Req 41.3, 41.12, 41.14, 41.9; A13).

``GET /v1/reviews/casos`` e ``GET /v1/reviews/casos/{id}`` leem Cards ``review_caso`` por uma
porta (``RepositorioCardsCaso``), que a raiz de composição liga ao repositório de Cards (tarefa
17.4). O Serviço não escreve nada e não calcula tempo: ``corpo.tempos.aberto_ha_dias`` já vem da
Data_Referencia, calculado pelo servidor quando o Card foi montado (Req 41.2).

**Filtros (Req 41.3).** ``tipo``, ``severidade`` e ``status``, combinados com E.

**Ordem (Req 41.14, 48.4).** Caso escalado primeiro. Depois a severidade (``alta``, ``media``,
``baixa``). Em empate, o caso aberto há mais tempo (``aberto_ha_dias`` maior, depois ``aberto_em``
mais antigo) e, por fim, o ``caso_id``. A chave é total, então a ordem é estável entre chamadas.

**Cursor.** Opaco, por posição na ordem (a chave do último item da página, em JSON base64url). A
página seguinte traz os itens de chave maior. Caso novo que entra antes da posição não desloca a
página. Cursor que o Serviço não reconhece levanta ``CursorInvalido`` (400 na rota).

**Dados mascarados e escopo (Req 41.9, ADR-004).** Só passa o Card que o validador injetado aceita
(Esquema_Card 1.1 e varredura de PII). A lista valida só os Cards da página devolvida (a validação
custa cerca de 20 ms por Card), então ``total`` conta também um Card recusado, e a página
pode vir com menos itens que ``limite``. Card recusado fica fora da lista e levanta
``CardDoCasoInvalido`` no detalhe. O seller recebe só os casos dele: caso inexistente e caso de
outro seller dão ``CasoNaoEncontrado``, sem distinguir os dois. ``seller_id = None`` no detalhe é
o Administrador, que lê qualquer caso (A13).

**Caso escalado (Req 41.12).** O Card sai sem ``rascunho``, mesmo que o repositório o traga.

**Camadas (ADR-003).** O ``nucleo`` não importa ``api`` nem ``dados``. O validador de Card chega
por porta.
"""

from __future__ import annotations

import base64
import binascii
import copy
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final, Protocol

from olist.nucleo.estados_card import TIPO_REVIEW

LIMITE_PADRAO: Final = 20
LIMITE_MAXIMO: Final = 100

_PESO_SEVERIDADE: Final = {"alta": 0, "media": 1, "baixa": 2}
_STATUS_ESCALADO: Final = "escalado"

ChaveOrdem = tuple[int, int, int, str, str]


class CasoNaoEncontrado(LookupError):
    """O caso não existe, não é um ``review_caso`` ou é de outro seller."""


class CursorInvalido(ValueError):
    """O cursor não é um valor que este Serviço emitiu."""


class CardDoCasoInvalido(ValueError):
    """O Card do caso não passa na validação (esquema ou PII) e não pode sair."""


class RepositorioCardsCaso(Protocol):
    """Leitura dos Cards ``review_caso``. Ligada à base de Cards pela composição (17.4)."""

    def listar_por_seller(self, seller_id: str) -> Sequence[Mapping[str, Any]]:
        """Cards ``review_caso`` do seller, em qualquer ordem."""
        ...

    def obter_por_caso(self, caso_id: str) -> Mapping[str, Any] | None:
        """Card ``review_caso`` do ``caso_id`` (de qualquer seller), ou ``None``."""
        ...


CardValido = Callable[[Mapping[str, Any]], bool]
"""``Card -> True`` se está no Esquema_Card 1.1 e sem PII. Ligado pela composição."""


@dataclass(frozen=True)
class FiltrosCasos:
    tipo: str | None = None
    severidade: str | None = None
    status: str | None = None


@dataclass(frozen=True)
class PaginaCasos:
    """Página no formato ``ListaCards`` do contrato."""

    itens: list[dict[str, Any]]
    total: int
    proximo_cursor: str | None

    def como_dict(self) -> dict[str, Any]:
        return {"itens": self.itens, "total": self.total, "proximo_cursor": self.proximo_cursor}


def _escalado(card: Mapping[str, Any]) -> bool:
    corpo = card["corpo"]
    return bool(corpo["status"] == _STATUS_ESCALADO or corpo["escalonamento"]["escalado"])


def _aberto_em(card: Mapping[str, Any]) -> str:
    instante = datetime.fromisoformat(str(card["corpo"]["tempos"]["aberto_em"]))
    if instante.tzinfo is None:
        instante = instante.replace(tzinfo=UTC)
    return instante.astimezone(UTC).isoformat()


def chave_de_ordem(card: Mapping[str, Any]) -> ChaveOrdem:
    """Chave total da ordem do Req 41.14. Menor vem primeiro."""
    corpo = card["corpo"]
    return (
        0 if _escalado(card) else 1,
        _PESO_SEVERIDADE[corpo["classificacao"]["severidade"]],
        -int(corpo["tempos"]["aberto_ha_dias"]),
        _aberto_em(card),
        str(corpo["caso_id"]),
    )


def _codificar(chave: ChaveOrdem) -> str:
    bruto = json.dumps(list(chave), separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(bruto).decode("ascii").rstrip("=")


def _decodificar(cursor: str) -> ChaveOrdem:
    try:
        bruto = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        valor = json.loads(bruto.decode("utf-8"))
    except (binascii.Error, ValueError):
        raise CursorInvalido("cursor não reconhecido") from None
    formato_ok = (
        isinstance(valor, list)
        and len(valor) == 5
        and all(type(v) is int for v in valor[:3])
        and all(isinstance(v, str) for v in valor[3:])
    )
    if not formato_ok:
        raise CursorInvalido("cursor não reconhecido")
    return (valor[0], valor[1], valor[2], valor[3], valor[4])


def sem_rascunho_se_escalado(card: Mapping[str, Any]) -> dict[str, Any]:
    """Cópia do Card. O caso escalado sai sem ``rascunho`` (Req 41.12), em toda rota que o lê."""
    copia: dict[str, Any] = copy.deepcopy(dict(card))
    if _escalado(copia):
        copia["corpo"].pop("rascunho", None)
    return copia


def _ordenavel(card: Mapping[str, Any]) -> bool:
    """O Card tem os campos da chave de ordem e dos filtros. Card sem eles fica fora."""
    try:
        chave_de_ordem(card)
        _passa_nos_filtros(card, FiltrosCasos(tipo="", severidade="", status=""))
    except (KeyError, TypeError, ValueError):
        return False
    return True


def _do_tipo_review(card: Mapping[str, Any]) -> bool:
    return card.get("tipo") == TIPO_REVIEW


def _passa_nos_filtros(card: Mapping[str, Any], filtros: FiltrosCasos) -> bool:
    corpo = card["corpo"]
    return (
        (filtros.tipo is None or corpo["tipo"] == filtros.tipo)
        and (
            filtros.severidade is None or corpo["classificacao"]["severidade"] == filtros.severidade
        )
        and (filtros.status is None or _status_para_filtro(card) == filtros.status)
    )


def _status_para_filtro(card: Mapping[str, Any]) -> str:
    """Status que o filtro enxerga. Caso com ``escalonamento.escalado`` conta como ``escalado``,
    como na ordenação (``_escalado``), mesmo que o ``status`` do corpo ainda não o diga."""
    corpo = card["corpo"]
    return _STATUS_ESCALADO if _escalado(card) else str(corpo["status"])


class ServicoCasos:
    """Lista e detalha os casos da caixa de entrada do Reviews + Alertas."""

    def __init__(self, *, repositorio: RepositorioCardsCaso, card_valido: CardValido) -> None:
        self._repositorio = repositorio
        self._card_valido = card_valido

    def listar(
        self,
        *,
        seller_id: str,
        filtros: FiltrosCasos = FiltrosCasos(),
        limite: int = LIMITE_PADRAO,
        cursor: str | None = None,
    ) -> PaginaCasos:
        """Página dos casos do seller. Levanta ``CursorInvalido`` e ``ValueError`` (limite)."""
        if not 1 <= limite <= LIMITE_MAXIMO:
            raise ValueError("limite fora de 1 a 100")
        posicao = _decodificar(cursor) if cursor is not None else None
        do_seller = [
            c
            for c in self._repositorio.listar_por_seller(seller_id)
            if _do_tipo_review(c) and c.get("seller_id") == seller_id and _ordenavel(c)
        ]
        filtrados = sorted(
            (c for c in do_seller if _passa_nos_filtros(c, filtros)), key=chave_de_ordem
        )
        restantes = [c for c in filtrados if posicao is None or chave_de_ordem(c) > posicao]
        pagina = restantes[:limite]
        tem_mais = len(restantes) > limite
        return PaginaCasos(
            itens=[sem_rascunho_se_escalado(c) for c in pagina if self._card_valido(c)],
            total=len(filtrados),
            proximo_cursor=_codificar(chave_de_ordem(pagina[-1])) if tem_mais else None,
        )

    def obter(self, *, caso_id: str, seller_id: str | None) -> dict[str, Any]:
        """Card do caso. ``seller_id = None`` é o Administrador (A13).

        Levanta ``CasoNaoEncontrado`` e ``CardDoCasoInvalido``.
        """
        card = self._repositorio.obter_por_caso(caso_id)
        if card is None or not _do_tipo_review(card):
            raise CasoNaoEncontrado("Caso não encontrado.")
        if seller_id is not None and card.get("seller_id") != seller_id:
            raise CasoNaoEncontrado("Caso não encontrado.")
        if not self._card_valido(card):
            raise CardDoCasoInvalido("Card do caso fora do Esquema_Card.")
        return sem_rascunho_se_escalado(card)


__all__ = [
    "LIMITE_MAXIMO",
    "LIMITE_PADRAO",
    "CardDoCasoInvalido",
    "CardValido",
    "CasoNaoEncontrado",
    "CursorInvalido",
    "FiltrosCasos",
    "PaginaCasos",
    "RepositorioCardsCaso",
    "ServicoCasos",
    "chave_de_ordem",
    "sem_rascunho_se_escalado",
]
