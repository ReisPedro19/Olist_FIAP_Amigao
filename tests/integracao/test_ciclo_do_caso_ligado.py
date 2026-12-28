"""Ciclo do caso pela aplicação real (issue #405; Req 18.5, 20.14; design, ciclo do caso).

``app_do_ambiente`` com o Serviço de Ações e os efeitos do Reviews ligados pela raiz de composição:
cada ação aceita sobre o Card ``review_caso`` leva ``caso_review`` ao mesmo estado, com a
Data_Referencia da carga em ``estado_desde``, e ``v_politica_contato`` deixa de marcar a
reclamação quando o caso é resolvido. Modo_Simulado, sem rede e sem credenciais.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest

from olist.dados.estado import ArmazemCasoReview, LinhaCasoReview, criar_politica_contato
from tests.api.apoio_reviews import DATA_REFERENCIA
from tests.integracao.test_cenario_integrado import INSTANTE, REF, Cenario, banco, cenario
from tests.integracao.test_reviews_ligado import Ligado, _primeiro_card, montar

__all__ = ["banco", "cenario", "montar"]  # fixtures dos módulos vizinhos, usadas por nome


def _caso(ligado: Ligado, caso_id: str) -> tuple[Any, ...]:
    linha = (
        ligado.con.cursor()
        .execute(
            "SELECT estado, status, estado_desde FROM estado.caso_review WHERE id = ?", [caso_id]
        )
        .fetchone()
    )
    assert linha is not None
    return tuple(linha)


def _reclamacao(ligado: Ligado, cliente_pseudo: str) -> tuple[Any, ...]:
    cursor = ligado.con.cursor()
    criar_politica_contato(cursor, "demo")
    linha = cursor.execute(
        "SELECT reclamacao_em_aberto, reclamacao_desde FROM v_politica_contato "
        "WHERE cliente_pseudo = ?",
        [cliente_pseudo],
    ).fetchone()
    assert linha is not None
    return tuple(linha)


def test_rejeitar_e_depois_aprovar_levam_o_caso_a_em_tratamento_e_resolvido(montar: Any) -> None:
    ligado = montar()
    card = _primeiro_card(ligado)
    caso_id = card["corpo"]["caso_id"]
    pseudo = card["corpo"]["cliente_pseudo"]
    assert _caso(ligado, caso_id) == ("aberto", "aberto", DATA_REFERENCIA)
    assert _reclamacao(ligado, pseudo) == (True, DATA_REFERENCIA)

    rejeitado = ligado.agir(card, "rejeitar", "7a0c0405-0000-4000-8000-000000000001")
    assert rejeitado.status == 200, rejeitado.corpo
    assert _caso(ligado, caso_id) == ("em_tratamento", "em_tratamento", DATA_REFERENCIA)

    gerado = ligado.cliente.post(
        f"/v1/reviews/casos/{caso_id}/rascunhos",
        cabecalhos={"X-Demo-Usuario": f"seller:{card['seller_id']}"},
    )
    assert gerado.status == 201, gerado.corpo
    aprovado = ligado.agir(gerado.json(), "aprovar", "7a0c0405-0000-4000-8000-000000000002")
    assert aprovado.status == 200, aprovado.corpo
    assert aprovado.json()["card"]["estado"] == "resolvido"
    assert _caso(ligado, caso_id) == ("resolvido", "resolvido", DATA_REFERENCIA)


def test_escalar_leva_o_caso_a_escalado_e_continua_bloqueando(montar: Any) -> None:
    ligado = montar()
    card = _primeiro_card(ligado)
    r = ligado.agir(card, "escalar", "7a0c0405-0000-4000-8000-000000000003")
    assert r.status == 200, r.corpo
    assert _caso(ligado, card["corpo"]["caso_id"]) == ("escalado", "escalado", DATA_REFERENCIA)
    assert _reclamacao(ligado, card["corpo"]["cliente_pseudo"])[0] is True


# --------------------------------------------------------------------------- Reativação (cenário)


def _caso_escalado_ha(cenario: Cenario, cliente_pseudo: str, dias: int) -> None:
    """Caso do Reviews escalado ``dias`` antes da Data_Referencia, pelo armazém do Estado."""
    (chave_id,) = cenario.con.execute("SELECT chave_id FROM carga_meta").fetchone() or ("",)
    ArmazemCasoReview(cenario.con).gravar(
        LinhaCasoReview(
            id="caso-mensagem-405",
            order_id=None,
            cliente_pseudo=cliente_pseudo,
            chave_id=chave_id,
            estado="escalado",
            severidade="alta",
            status="escalado",
            aberto_em=INSTANTE - timedelta(days=dias),
            primeira_resposta_em=None,
            modo="reativo",
            tipo="mensagem",
            rascunho_versao=None,
            estado_desde=REF - timedelta(days=dias),
        )
    )


@pytest.mark.integracao
@pytest.mark.parametrize(("dias", "na_fila"), [(30, False), (31, True)])
def test_caso_escalado_bloqueia_a_mensagem_da_reativacao_so_dentro_da_validade(
    cenario: Cenario, dias: int, na_fila: bool
) -> None:
    """Req 18.5, 20.14 pela aplicação: com 30 dias o caso escalado ainda tira o cliente da fila e
    da mensagem; com 31 o cliente volta e a mensagem sai (S1 e preparo usam a mesma validade)."""
    alvo = cenario.fila("elegivel")[0]["cliente_pseudo"]
    _caso_escalado_ha(cenario, alvo, dias)
    elegiveis = {i["cliente_pseudo"] for i in cenario.fila("elegivel")}
    assert (alvo in elegiveis) is na_fila
    resposta = cenario.get(f"/v1/reativacao/mensagens/{alvo}")
    assert resposta.status == (200 if na_fila else 404), resposta.corpo
    if na_fila:
        assert resposta.json()["corpo"]["mensagem"]["texto"]
