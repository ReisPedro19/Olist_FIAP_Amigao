"""Entradas de ``v_metricas_agente`` lidas dos repositórios do Serviço de Ações (tarefa 21.2).

``GET /v1/metricas`` passa à macro da 21.1 os Cards de ``RepositorioCardsEmMemoria``, os
feedbacks de ``RepositorioFeedbackEmMemoria`` e as ações de ``RepositorioAcoesEmMemoria``. Estes
exemplos conferem a conversão, com os tipos reais do ``nucleo.acoes``.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from olist.dados.metricas_agente import (
    TIPOS_CARD,
    LinhaAcao,
    LinhaCard,
    LinhaFeedback,
    linhas_de_acao,
    linhas_de_cards,
    linhas_de_feedback,
)
from olist.nucleo.acoes import (
    AcaoRegistrada,
    FeedbackRegistrado,
    RepositorioAcoesEmMemoria,
    RepositorioCardsEmMemoria,
    RepositorioFeedbackEmMemoria,
)

REF = date(2018, 10, 17)


def _card(card_id: str, tipo: str, agente: str, **corpo: Any) -> dict[str, Any]:
    return {
        "card_id": card_id,
        "tipo": tipo,
        "agente": agente,
        "seller_id": "s" * 32,
        "data_referencia": REF.isoformat(),
        "confianca": "alta",
        "dados_insuficientes": False,
        "n": 40,
        "corpo": corpo,
    }


def _acao(
    usuario: str, id_acao: str, card_id: str, tipo: str, revertida: str | None = None
) -> AcaoRegistrada:
    return AcaoRegistrada(
        usuario_id=usuario,
        id_acao=id_acao,
        impressao="x",
        card_id=card_id,
        versao_card=2,
        tipo=tipo,
        resposta={},
        id_acao_revertida=revertida,
    )


def test_os_tipos_de_card_sao_os_do_esquema_card() -> None:
    card = Path(__file__).resolve().parents[2] / "contratos" / "esquema_card" / "card.json"
    enum = json.loads(card.read_text(encoding="utf-8"))["properties"]["tipo"]["enum"]
    assert sorted(TIPOS_CARD) == sorted(enum)


def test_linhas_de_cards_le_todos_os_tipos_do_repositorio() -> None:
    repo = RepositorioCardsEmMemoria(
        [
            _card("a1", "amigao", "amigao", preco_alvo=10.0),
            _card("r1", "review_caso", "reviews_alertas"),
            _card("m1", "mercado_oportunidade", "mercado"),
            _card("x1", "reativacao_mensagem", "reativacao", oferta={"tipo": "cupom"}),
        ]
    )
    linhas = linhas_de_cards(repo.listar)
    assert [(c.card_id, c.agente) for c in linhas] == [
        ("a1", "amigao"),
        ("r1", "reviews_alertas"),
        ("m1", "mercado"),
        ("x1", "reativacao"),
    ]
    assert linhas[0] == LinhaCard("a1", "amigao", REF, "alta", False, 40, True, False)
    assert linhas[3].oferta_cupom is True


def test_linhas_de_cards_nao_repete_card_id() -> None:
    def listar(*, tipo: str) -> list[dict[str, Any]]:
        return [_card("a1", "amigao", "amigao")] if tipo in ("amigao", "review_caso") else []

    assert [c.card_id for c in linhas_de_cards(listar)] == ["a1"]


def test_linhas_de_feedback_do_repositorio() -> None:
    repo = RepositorioFeedbackEmMemoria()
    repo.registrar(FeedbackRegistrado("i1", "a1", "util", "seller:x", "x"))
    repo.registrar(FeedbackRegistrado("i2", "a1", "nao_util", "seller:x", "x"))
    assert linhas_de_feedback(repo.listar()) == [
        LinhaFeedback("a1", "util"),
        LinhaFeedback("a1", "nao_util"),
    ]


def test_linhas_de_acao_marcam_a_desfeita_e_nao_contam_a_reversao() -> None:
    repo = RepositorioAcoesEmMemoria()
    repo.guardar(_acao("u1", "i1", "a1", "aplicar_preco_sugerido"))
    repo.guardar(_acao("u1", "i2", "a2", "seguir"))
    repo.guardar(_acao("u1", "i3", "a2", "reversao", revertida="i2"))
    # Mesmo id_acao de outro usuário: a reversão de u1 não o desfaz (A23).
    repo.guardar(_acao("u2", "i2", "a3", "aprovar"))
    linhas = linhas_de_acao(repo.listar())
    assert sorted(linhas) == sorted(
        [
            LinhaAcao("a1", "aplicar_preco_sugerido", False),
            LinhaAcao("a2", "seguir", True),
            LinhaAcao("a3", "aprovar", False),
        ]
    )


def test_listar_dos_repositorios_devolve_copias() -> None:
    acoes = RepositorioAcoesEmMemoria()
    acoes.guardar(_acao("u1", "i1", "a1", "seguir"))
    assert len(acoes.listar()) == len(acoes) == 1
    feedback = RepositorioFeedbackEmMemoria()
    feedback.registrar(FeedbackRegistrado("i1", "a1", "util", "u", "s"))
    copia = feedback.listar()
    copia.clear()
    assert len(feedback.listar()) == 1
