"""``gerar_rascunho`` e ``ServicoRascunhos`` (tarefa 16.4; R-19, R-15; Req 2.7, 41.5, 14.6).

O Serviço de Ações é o real, com os Cards de exemplo do contrato, o S7 real e um S6 de dublê. Sem
rede, sem credenciais e sem data atual.
"""

from __future__ import annotations

from typing import Any

import pytest

from olist.agentes.reviews.s7_validador import ConfigValidadorReview, validar_rascunho
from olist.nucleo.acoes import CodigoErroAcao, ErroAcao, PedidoAcao
from olist.nucleo.estados_card import PayloadAcao
from olist.nucleo.rascunhos import CasoNaoEncontrado, id_acao_derivado
from tests.api.contratos import erros_de_esquema
from tests.nucleo.apoio_acoes import REVIEW, REVIEW_ESCALADO, SELLER, USUARIO, UUIDS
from tests.nucleo.apoio_rascunhos import (
    CASO_ID,
    ORDER_ID,
    RESPOSTA,
    RESUMO,
    Rascunhos,
    montar_rascunhos,
)

EMAIL = "fulano@exemplo.com"


def rejeitar(r: Rascunhos, *, n: int = 40, versao: int = 3) -> dict[str, Any]:
    """O seller rejeita o rascunho atual: ``gerar_rascunho`` passa a valer (R-19)."""
    resposta = r.montagem.servico.registrar(
        PedidoAcao(
            id_acao=UUIDS[n],
            tipo="rejeitar",
            card_id=REVIEW,
            versao_card=versao,
            payload=PayloadAcao(),
            usuario_id=USUARIO,
            seller_id=SELLER,
            correlacao="c-rej",
        )
    )
    card: dict[str, Any] = resposta["card"]
    return card


def codigo(excecao: pytest.ExceptionInfo[ErroAcao]) -> CodigoErroAcao:
    return excecao.value.codigo


# --------------------------------------------------------------------------- caminho feliz
def test_depois_de_rejeitar_gerar_rascunho_cria_nova_versao_do_mesmo_rascunho() -> None:
    r = montar_rascunhos()
    rejeitado = rejeitar(r)
    assert rejeitado["corpo"]["rascunho"]["status"] == "rejeitado"
    assert "gerar_rascunho" in rejeitado["acoes_permitidas"]

    card = r.gerar()

    rascunho = card["corpo"]["rascunho"]
    assert rascunho["rascunho_id"] == "rasc-0001"  # o id do caso não muda entre versões
    assert rascunho["versao"] == 2  # o dublê do Gateway não conhecia o id: a guarda sobe a versão
    assert (rascunho["status"], rascunho["checks"]) == ("proposto", [])
    assert (rascunho["resumo"], rascunho["resposta"]) == (RESUMO, RESPOSTA)
    assert (card["versao_card"], card["estado"]) == (5, "em_tratamento")
    assert erros_de_esquema("esquema_card/card.json", card) == []
    assert r.montagem.card(REVIEW) == card


def test_versao_so_cresce_a_cada_geracao() -> None:
    r = montar_rascunhos()
    rejeitar(r)
    versoes = [r.gerar()["corpo"]["rascunho"]["versao"]]
    rejeitar(r, n=41, versao=5)
    versoes.append(r.gerar()["corpo"]["rascunho"]["versao"])
    rejeitar(r, n=42, versao=7)
    versoes.append(r.gerar()["corpo"]["rascunho"]["versao"])
    assert versoes == [2, 3, 4]


def test_s6_recebe_o_rascunho_anterior_e_o_s7_recebe_o_order_id_do_caso() -> None:
    r = montar_rascunhos()
    rejeitar(r)
    r.gerar()
    contexto = r.redator.contextos[0]
    assert (contexto.caso_id, contexto.order_id) == (CASO_ID, ORDER_ID)
    assert (contexto.rascunho_id_anterior, contexto.versao_anterior) == ("rasc-0001", 1)
    assert contexto.seller_id == SELLER
    assert r.ordens_do_s7 == [ORDER_ID]


def test_resposta_com_o_numero_do_pedido_nao_reprova_no_s7() -> None:
    texto = (
        f"Olá. Lamentamos o ocorrido e já estamos cuidando do seu pedido {ORDER_ID} com atenção."
    )
    r = montar_rascunhos(resposta=texto)
    rejeitar(r)
    rascunho = r.gerar()["corpo"]["rascunho"]
    assert (rascunho["status"], rascunho["checks"]) == ("proposto", [])
    sem_order_id = validar_rascunho({"resumo": RESUMO, "resposta": texto}, ConfigValidadorReview())
    assert "vazamento_pii" in sem_order_id.checks  # sem o order_id do caso, o S7 reprovaria


# --------------------------------------------------------------------------- S7 reprova
def test_s7_reprovado_volta_card_com_rascunho_descartado_sem_textos() -> None:
    r = montar_rascunhos(resposta=f"Fale conosco em {EMAIL} para saber mais.")
    rejeitar(r)

    card = r.gerar()

    rascunho = card["corpo"]["rascunho"]
    assert rascunho == {
        "rascunho_id": "rasc-0001",
        "versao": 2,
        "checks": ["vazamento_pii"],
        "status": "descartado",
    }
    assert erros_de_esquema("esquema_card/card.json", card) == []
    assert "gerar_rascunho" in card["acoes_permitidas"]  # o seller pode pedir outra versão
    assert "aprovar" not in card["acoes_permitidas"]


def test_depois_do_descarte_uma_nova_geracao_cria_a_versao_seguinte() -> None:
    r = montar_rascunhos(resposta=f"Escreva para {EMAIL}.")
    rejeitar(r)
    assert r.gerar()["corpo"]["rascunho"]["versao"] == 2
    r.redator.resposta = RESPOSTA
    rascunho = r.gerar()["corpo"]["rascunho"]
    assert (rascunho["versao"], rascunho["status"]) == (3, "proposto")


# --------------------------------------------------------------------------- S6 sem rascunho
def test_s6_sem_rascunho_da_erro_interno_e_o_card_nao_muda() -> None:
    r = montar_rascunhos(degradar="sem_perfil_local")
    antes = rejeitar(r)
    with pytest.raises(ErroAcao) as erro:
        r.gerar()
    assert codigo(erro) is CodigoErroAcao.ERRO_INTERNO
    assert r.montagem.card(REVIEW) == antes
    indisponivel = r.entradas("rascunho_indisponivel")
    assert [e.detalhes["motivo"] for e in indisponivel] == ["sem_perfil_local"]


# --------------------------------------------------------------------------- ciclo de vida
def test_com_rascunho_proposto_gerar_rascunho_e_acao_nao_permitida() -> None:
    r = montar_rascunhos()
    antes = r.montagem.card(REVIEW)
    assert "gerar_rascunho" not in antes["acoes_permitidas"]
    with pytest.raises(ErroAcao) as erro:
        r.gerar()
    assert codigo(erro) is CodigoErroAcao.ACAO_NAO_PERMITIDA
    assert erro.value.detalhes[0]["motivo"] == "fora_de_acoes_permitidas"
    assert r.montagem.card(REVIEW) == antes
    assert r.redator.contextos == []  # o S6 nem roda


def test_caso_escalado_nao_gera_rascunho() -> None:
    r = montar_rascunhos()
    with pytest.raises(ErroAcao) as erro:
        r.gerar("caso-0002")
    assert codigo(erro) is CodigoErroAcao.ACAO_NAO_PERMITIDA
    assert r.montagem.card(REVIEW_ESCALADO)["versao_card"] == 3


# --------------------------------------------------------------------------- dono do caso
@pytest.mark.parametrize("caso_id", ["caso-9999", "caso-0002-inexistente"])
def test_caso_inexistente_da_nao_encontrado(caso_id: str) -> None:
    r = montar_rascunhos()
    with pytest.raises(CasoNaoEncontrado):
        r.gerar(caso_id)


def test_caso_de_outro_seller_da_nao_encontrado_e_nada_muda() -> None:
    r = montar_rascunhos()
    antes = rejeitar(r)
    with pytest.raises(CasoNaoEncontrado):
        r.gerar(usuario_id="seller:seller_002", seller_id="seller_002")
    assert r.montagem.card(REVIEW) == antes
    assert r.redator.contextos == []


# --------------------------------------------------------------------------- F3 e F4
def test_reenvio_com_o_mesmo_id_acao_devolve_a_mesma_resposta_sem_nova_versao() -> None:
    r = montar_rascunhos()
    rejeitar(r)
    primeira = r.gerar(id_acao=UUIDS[7], versao_card=4)
    segunda = r.gerar(id_acao=UUIDS[7], versao_card=4)
    assert segunda == primeira
    assert len(r.redator.contextos) == 1
    assert len(r.montagem.entradas()) == 2  # rejeitar e gerar_rascunho, uma vez cada
    assert r.montagem.card(REVIEW)["versao_card"] == 5


def test_id_acao_derivado_torna_o_pedido_repetido_na_mesma_versao_idempotente() -> None:
    r = montar_rascunhos()
    rejeitar(r)
    versao = r.montagem.card(REVIEW)["versao_card"]
    esperado = id_acao_derivado(REVIEW, versao, USUARIO)
    assert esperado == id_acao_derivado(REVIEW, versao, USUARIO)
    assert esperado != id_acao_derivado(REVIEW, versao + 1, USUARIO)
    assert esperado != id_acao_derivado(REVIEW, versao, "seller:outro")
    r.gerar()
    registrada = r.montagem.acoes.obter(USUARIO, esperado)
    assert registrada is not None and registrada.tipo == "gerar_rascunho"


def test_versao_card_desatualizada_da_conflito_e_nao_gera() -> None:
    r = montar_rascunhos()
    rejeitar(r)
    with pytest.raises(ErroAcao) as erro:
        r.gerar(versao_card=3)  # o Card está na versão 4
    assert codigo(erro) is CodigoErroAcao.CONFLITO_VERSAO
    assert erro.value.detalhes[0]["card_atual"]["versao_card"] == 4
    assert r.redator.contextos == []
    assert r.montagem.card(REVIEW)["versao_card"] == 4


def test_id_acao_reutilizado_com_outro_conteudo_da_acao_nao_permitida() -> None:
    r = montar_rascunhos()
    rejeitar(r)
    # O UUIDS[40] já foi usado em ``rejeitar``: outro tipo com o mesmo id_acao.
    with pytest.raises(ErroAcao) as erro:
        r.gerar(id_acao=UUIDS[40])
    assert codigo(erro) is CodigoErroAcao.ACAO_NAO_PERMITIDA
    assert erro.value.detalhes[0]["motivo"] == "id_acao_reutilizado"


# --------------------------------------------------------------------------- log e envio
def test_log_registra_a_acao_sem_texto_do_rascunho_nem_do_cliente() -> None:
    r = montar_rascunhos(resposta=f"Fale conosco em {EMAIL} para saber mais.")
    rejeitar(r)
    r.gerar()
    gerar = [e for e in r.montagem.entradas() if e.acao["tipo"] == "gerar_rascunho"]
    assert len(gerar) == 1
    acao = gerar[0].acao
    assert acao["rascunho_id"] == "rasc-0001"
    assert acao["rascunho_versao"] == 2
    assert (acao["rascunho_status"], acao["rascunho_checks"]) == ("descartado", ["vazamento_pii"])
    assert acao["card_id"] == REVIEW and acao["id_acao"]
    assert gerar[0].decisao_humana == {"usuario_id": USUARIO, "papel": "seller"}
    tudo = repr([*r.repo_log.consultar()])
    for trecho in (EMAIL, RESPOSTA, RESUMO, "cuidando do seu pedido"):
        assert trecho not in tudo


def test_nenhum_efeito_fora_do_card_a_acao_so_registra_e_publica_o_card() -> None:
    r = montar_rascunhos()
    rejeitar(r)
    r.montagem.publicador.publicados.clear()
    r.gerar()
    assert [c["card_id"] for c in r.montagem.publicador.publicados] == [REVIEW]
    assert r.montagem.feedback.itens == []
