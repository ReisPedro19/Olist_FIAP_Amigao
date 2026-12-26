"""Efeitos por tipo de Card e texto reprovado pelo efeito no Serviço de Ações (tarefa 20.3).

``aprovar``, ``editar``, ``rejeitar`` e ``registrar_pedido_opt_out`` existem no Reviews e na
Reativação. ``efeitos_por_tipo_de_card`` escolhe o efeito pelo ``tipo`` do Card e falha fechado
quando o tipo não tem efeito para a ação. ``ResultadoEfeito.texto_reprovado`` vira 422
``VALIDACAO_TEXTO`` sem aplicar a ação.
"""

from __future__ import annotations

from typing import Any

import pytest

from olist.nucleo.acoes import (
    ContextoEfeito,
    ErroAcao,
    PedidoAcao,
    ResultadoEfeito,
    efeitos_por_tipo_de_card,
)
from olist.nucleo.estados_card import PayloadAcao
from tests.nucleo.apoio_acoes import (
    REATIVACAO,
    REVIEW,
    SELLER,
    USUARIO,
    UUIDS,
    exemplo,
    montar,
)


class Gravador:
    def __init__(self, nome: str, resultado: ResultadoEfeito | None = None) -> None:
        self.nome = nome
        self.chamadas: list[tuple[str, str]] = []
        self._resultado = resultado or ResultadoEfeito(detalhes_log={"quem": nome})

    def __call__(self, contexto: ContextoEfeito) -> ResultadoEfeito:
        self.chamadas.append((str(contexto.card["tipo"]), contexto.acao))
        return self._resultado


def _pedido(card: dict[str, Any], tipo: str, n: int = 0) -> PedidoAcao:
    return PedidoAcao(
        id_acao=UUIDS[n],
        tipo=tipo,
        card_id=str(card["card_id"]),
        versao_card=int(card["versao_card"]),
        payload=PayloadAcao(),
        usuario_id=USUARIO,
        seller_id=SELLER,
        correlacao="c-por-tipo",
    )


def test_cada_card_recebe_o_efeito_do_seu_tipo() -> None:
    reviews, reativacao = Gravador("reviews"), Gravador("reativacao")
    efeitos = efeitos_por_tipo_de_card(
        {
            "review_caso": {"registrar_pedido_opt_out": reviews},
            "reativacao_mensagem": {"registrar_pedido_opt_out": reativacao},
        }
    )
    assert set(efeitos) == {"registrar_pedido_opt_out"}
    montagem = montar(cards=[exemplo(REVIEW), exemplo(REATIVACAO)], efeitos=efeitos)
    montagem.servico.registrar(_pedido(exemplo(REVIEW), "registrar_pedido_opt_out", 1))
    montagem.servico.registrar(_pedido(exemplo(REATIVACAO), "registrar_pedido_opt_out", 2))
    assert reviews.chamadas == [("review_caso", "registrar_pedido_opt_out")]
    assert reativacao.chamadas == [("reativacao_mensagem", "registrar_pedido_opt_out")]
    entradas = montagem.entradas()
    assert [e.acao["quem"] for e in entradas] == ["reviews", "reativacao"]


def test_tipo_sem_efeito_para_a_acao_falha_fechado_e_nada_muda() -> None:
    """Sem o efeito da Reativação, o opt-out do Card da Reativação não é aceito sem ``opt_out``."""
    efeitos = efeitos_por_tipo_de_card({"review_caso": {"registrar_pedido_opt_out": Gravador("r")}})
    card = exemplo(REATIVACAO)
    montagem = montar(cards=[card], efeitos=efeitos)
    with pytest.raises(ErroAcao) as erro:
        montagem.servico.registrar(_pedido(card, "registrar_pedido_opt_out"))
    assert erro.value.codigo.value == "ERRO_INTERNO"
    assert montagem.card(REATIVACAO) == card
    assert montagem.entradas() == []


def test_texto_reprovado_pelo_efeito_da_422_validacao_texto() -> None:
    efeito = Gravador("reativacao", ResultadoEfeito(texto_reprovado=("cupom_divergente", "x y")))
    card = exemplo(REATIVACAO)
    montagem = montar(
        cards=[card], efeitos=efeitos_por_tipo_de_card({"reativacao_mensagem": {"aprovar": efeito}})
    )
    with pytest.raises(ErroAcao) as erro:
        montagem.servico.registrar(_pedido(card, "aprovar"))
    assert erro.value.codigo.value == "VALIDACAO_TEXTO"
    # Código fora do formato vira ``texto_invalido``: o detalhe nunca carrega trecho de texto.
    assert list(erro.value.detalhes) == [
        {"campo": "texto_editado", "motivo": "cupom_divergente"},
        {"campo": "texto_editado", "motivo": "texto_invalido"},
    ]
    assert montagem.card(REATIVACAO) == card
    assert montagem.entradas() == []
