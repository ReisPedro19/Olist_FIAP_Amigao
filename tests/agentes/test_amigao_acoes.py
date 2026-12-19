"""Ações do Amigão (tarefa 13.4; Req 9.2, 9.4, 9.7, 9.8, 40.13, 23.4).

Os efeitos entram no Serviço de Ações pela porta ``EfeitoAcao`` (``composicao.acoes``), como na
aplicação real. Exemplos que fixam cada garantia: confirmação, "Cancelar" do modal, ajuste inválido,
idempotência por ``id_acao``, conflito de versão, ação fora de ``acoes_permitidas`` e Card válido no
Esquema_Card 1.1. Sem rede, sem credenciais e sem data atual.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest

from olist.agentes.amigao import acoes as acoes_amigao
from olist.agentes.amigao.acoes import ErroAcaoAmigao, cancelar_preco_sugerido
from olist.api.montador_card import violacoes_do_card
from olist.composicao.acoes import montar_efeitos_amigao
from olist.nucleo.acoes import MOTIVO_FORA_DAS_ACOES, CodigoErroAcao, ErroAcao, PedidoAcao
from olist.nucleo.estados_card import PayloadAcao
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.api.ambiente_acoes import EspiaoDeEnvio
from tests.nucleo.apoio_acoes import (
    AMIGAO,
    AMIGAO_SEM_PRECO,
    INSTANTE,
    SELLER,
    USUARIO,
    UUIDS,
    Montagem,
    exemplo,
    montar,
)

CORRELACAO = "c-amigao-0001"


def _montar() -> Montagem:
    return montar(efeitos=dict(montar_efeitos_amigao()))


def _pedido(
    tipo: str,
    card_id: str = AMIGAO,
    *,
    n: int = 0,
    versao: int = 3,
    preco: str | None = None,
    seller: str = SELLER,
) -> PedidoAcao:
    return PedidoAcao(
        id_acao=UUIDS[n],
        tipo=tipo,
        card_id=card_id,
        versao_card=versao,
        payload=PayloadAcao(preco=preco),
        usuario_id=f"seller:{seller}",
        seller_id=seller,
        correlacao=CORRELACAO,
    )


def _recusada(m: Montagem, pedido: PedidoAcao) -> ErroAcao:
    with pytest.raises(ErroAcao) as erro:
        m.servico.registrar(pedido)
    return erro.value


# ------------------------------------------------------------------ aplicar_preco_sugerido


def test_aplicar_preco_sugerido_usa_o_preco_alvo_do_card_e_decide() -> None:
    m = _montar()
    antes = m.card(AMIGAO)
    resposta = m.servico.registrar(_pedido("aplicar_preco_sugerido"))
    card = resposta["card"]
    assert card["estado"] == "decidido" and card["corpo"]["estado"] == "decidido"
    assert card["versao_card"] == antes["versao_card"] + 1
    assert card["corpo"]["decisao"] == {"acao": "aplicar_preco_sugerido", "preco_final": "89.90"}
    assert card["corpo"]["preco_alvo"] == antes["corpo"]["preco_alvo"] == "89.90"
    assert card["acoes_permitidas"] == ["feedback_util", "feedback_nao_util"]
    assert violacoes_do_card(card) == []
    assert m.card(AMIGAO) == card


def test_aplicar_preco_sugerido_registra_preco_e_confirmacao_no_log() -> None:
    m = _montar()
    m.servico.registrar(_pedido("aplicar_preco_sugerido"))
    (entrada,) = m.entradas()
    assert entrada.acao["tipo"] == "aplicar_preco_sugerido"
    assert entrada.acao["preco_final"] == "89.90"
    assert entrada.acao["confirmado_pelo_seller"] is True
    assert entrada.acao["estado_anterior"] == "analisado"
    assert entrada.acao["estado_novo"] == "decidido"
    assert entrada.decisao_humana == {"usuario_id": USUARIO, "papel": "seller"}


def test_aplicar_com_preco_no_pedido_nao_e_aceito() -> None:
    m = _montar()
    erro = _recusada(m, _pedido("aplicar_preco_sugerido", preco="10.00"))
    assert erro.codigo == CodigoErroAcao.REQUISICAO_INVALIDA
    assert m.card(AMIGAO)["estado"] == "analisado"


def test_aplicar_sem_preco_alvo_fica_fora_de_acoes_permitidas() -> None:
    m = _montar()
    erro = _recusada(m, _pedido("aplicar_preco_sugerido", AMIGAO_SEM_PRECO))
    assert erro.codigo == CodigoErroAcao.ACAO_NAO_PERMITIDA
    assert m.card(AMIGAO_SEM_PRECO)["estado"] == "analisado"
    assert m.entradas() == []


def test_o_efeito_tambem_barra_aplicar_sem_preco_alvo_se_o_servico_deixar_passar() -> None:
    """Defesa em profundidade: o efeito não confia só em ``acoes_permitidas``."""
    card = exemplo(AMIGAO_SEM_PRECO)
    contexto = _Contexto(card, PayloadAcao())
    with pytest.raises(ErroAcaoAmigao):
        acoes_amigao.registrar_aceite_do_preco_sugerido(contexto)


class _Contexto:
    def __init__(self, card: dict[str, Any], payload: PayloadAcao) -> None:
        self.card = card
        self.payload = payload


# ------------------------------------------------------------------ cancelar (só o modal)


def _log() -> tuple[LogEstruturado, RepositorioLogEmMemoria]:
    repo = RepositorioLogEmMemoria()
    return LogEstruturado(repo, relogio=lambda: INSTANTE), repo


def test_cancelar_nao_muda_estado_nem_versao_e_registra_no_log() -> None:
    log, repo = _log()
    card = exemplo(AMIGAO)
    original = copy.deepcopy(card)
    devolvido = cancelar_preco_sugerido(
        card=card, usuario_id=USUARIO, seller_id=SELLER, correlacao=CORRELACAO, log=log
    )
    assert devolvido == original and card == original
    assert devolvido is not card
    assert devolvido["estado"] == "analisado" and devolvido["versao_card"] == 3
    (entrada,) = repo.consultar()
    assert entrada.evento == "preco_sugerido_cancelado"
    assert entrada.acao == {
        "tipo": "cancelar_preco_sugerido",
        "card_id": AMIGAO,
        "versao_card": 3,
        "estado": "analisado",
    }
    assert entrada.resultado == {"aceita": True, "muda_o_card": False}
    assert entrada.decisao_humana == {"usuario_id": USUARIO, "papel": "seller"}


def test_cancelar_nao_grava_nada_no_servico_de_acoes() -> None:
    m = _montar()
    log, _ = _log()
    cancelar_preco_sugerido(
        card=m.card(AMIGAO), usuario_id=USUARIO, seller_id=SELLER, correlacao=CORRELACAO, log=log
    )
    assert m.card(AMIGAO)["versao_card"] == 3
    assert len(m.acoes) == 0 and m.entradas() == [] and m.publicador.publicados == []


def test_cancelar_nao_e_tipo_do_servico_de_acoes() -> None:
    m = _montar()
    erro = _recusada(m, _pedido("cancelar_preco_sugerido"))
    assert erro.codigo == CodigoErroAcao.ACAO_NAO_PERMITIDA
    assert m.card(AMIGAO)["versao_card"] == 3


@pytest.mark.parametrize(
    ("card", "seller"),
    [
        (exemplo(AMIGAO_SEM_PRECO), SELLER),
        (exemplo(AMIGAO), "seller_002"),
        (exemplo("card-review-0001"), SELLER),
    ],
    ids=["sem_preco_sugerido", "outro_seller", "outro_tipo_de_card"],
)
def test_cancelar_so_vale_para_o_dono_com_preco_sugerido_em_um_card_do_amigao(
    card: dict[str, Any], seller: str
) -> None:
    log, repo = _log()
    with pytest.raises(ErroAcaoAmigao):
        cancelar_preco_sugerido(
            card=card, usuario_id=USUARIO, seller_id=seller, correlacao=CORRELACAO, log=log
        )
    assert repo.consultar() == []


# ------------------------------------------------------------------ ajustar_preco


def test_ajustar_preco_guarda_o_preco_do_seller_e_nunca_muda_o_preco_alvo() -> None:
    m = _montar()
    card = m.servico.registrar(_pedido("ajustar_preco", preco="99.50"))["card"]
    assert card["estado"] == "decidido"
    assert card["corpo"]["decisao"] == {"acao": "ajustar_preco", "preco_final": "99.50"}
    assert card["corpo"]["preco_alvo"] == "89.90"
    assert card["corpo"]["base_preco_alvo"] == exemplo(AMIGAO)["corpo"]["base_preco_alvo"]
    assert violacoes_do_card(card) == []
    (entrada,) = m.entradas()
    assert entrada.acao["preco"] == "99.50" and entrada.acao["preco_final"] == "99.50"
    assert entrada.acao["preco_alvo"] == "89.90"
    assert entrada.acao["fora_da_faixa"] is False


@pytest.mark.parametrize(("preco", "fora"), [("69.99", True), ("70.00", False), ("120.01", True)])
def test_ajuste_fora_da_faixa_so_registra_a_decisao_sem_insistir(preco: str, fora: bool) -> None:
    """Req 23.4: o preço fora de p25 a p75 é aceito e registrado, sem erro nem nova pergunta."""
    m = _montar()
    card = m.servico.registrar(_pedido("ajustar_preco", preco=preco))["card"]
    assert card["corpo"]["decisao"]["preco_final"] == preco
    assert m.entradas()[0].acao["fora_da_faixa"] is fora


def test_ajuste_sem_faixa_nao_diz_se_esta_fora_dela() -> None:
    m = _montar()
    m.servico.registrar(_pedido("ajustar_preco", AMIGAO_SEM_PRECO, preco="250.00"))
    assert m.entradas()[0].acao["fora_da_faixa"] is None
    assert m.entradas()[0].acao["preco_alvo"] is None


@pytest.mark.parametrize(
    ("preco", "motivo"),
    [
        (None, "obrigatorio"),
        ("10,50", "formato_invalido"),
        ("10.5", "formato_invalido"),
        ("10", "formato_invalido"),
        ("-5.00", "formato_invalido"),
        ("0.00", "preco_nao_positivo"),
        ("abc", "formato_invalido"),
    ],
)
def test_ajuste_invalido_nao_muda_o_card(preco: str | None, motivo: str) -> None:
    m = _montar()
    erro = _recusada(m, _pedido("ajustar_preco", preco=preco))
    assert erro.codigo == CodigoErroAcao.REQUISICAO_INVALIDA
    assert erro.detalhes == ({"campo": "payload.preco", "motivo": motivo},)
    assert m.card(AMIGAO)["versao_card"] == 3 and m.entradas() == []


# ------------------------------------------------------------------ ignorar_recomendacao


def test_ignorar_recomendacao_decide_sem_preco_e_registra_no_log() -> None:
    m = _montar()
    card = m.servico.registrar(_pedido("ignorar_recomendacao"))["card"]
    assert card["estado"] == "decidido"
    assert card["corpo"]["decisao"] == {"acao": "ignorar_recomendacao", "preco_final": None}
    assert card["corpo"]["preco_alvo"] == "89.90"
    assert violacoes_do_card(card) == []
    (entrada,) = m.entradas()
    assert entrada.acao["tipo"] == "ignorar_recomendacao"
    assert entrada.acao["preco_final"] is None and entrada.acao["preco_alvo"] == "89.90"


def test_ignorar_com_preco_no_pedido_nao_e_aceito() -> None:
    m = _montar()
    erro = _recusada(m, _pedido("ignorar_recomendacao", preco="10.00"))
    assert erro.codigo == CodigoErroAcao.REQUISICAO_INVALIDA


# ------------------------------------------------------------------ idempotência, versão, estado

ACOES = [
    ("aplicar_preco_sugerido", None),
    ("ajustar_preco", "99.50"),
    ("ignorar_recomendacao", None),
]


@pytest.mark.parametrize(("tipo", "preco"), ACOES)
def test_reenvio_com_o_mesmo_id_acao_devolve_a_mesma_resposta_sem_novo_efeito(
    tipo: str, preco: str | None
) -> None:
    m = _montar()
    primeira = m.servico.registrar(_pedido(tipo, preco=preco))
    segunda = m.servico.registrar(_pedido(tipo, preco=preco))
    assert segunda == primeira
    assert len(m.entradas()) == 1 and len(m.publicador.publicados) == 1
    assert m.card(AMIGAO)["versao_card"] == 4


def test_mesmo_id_acao_com_outro_preco_e_recusado() -> None:
    m = _montar()
    m.servico.registrar(_pedido("ajustar_preco", preco="99.50"))
    erro = _recusada(m, _pedido("ajustar_preco", preco="80.00"))
    assert erro.codigo == CodigoErroAcao.ACAO_NAO_PERMITIDA
    assert erro.detalhes[0]["motivo"] == "id_acao_reutilizado"
    assert m.card(AMIGAO)["corpo"]["decisao"]["preco_final"] == "99.50"


@pytest.mark.parametrize(("tipo", "preco"), ACOES)
def test_versao_desatualizada_da_conflito_com_o_card_atual_e_nada_muda(
    tipo: str, preco: str | None
) -> None:
    m = _montar()
    erro = _recusada(m, _pedido(tipo, versao=2, preco=preco))
    assert erro.codigo == CodigoErroAcao.CONFLITO_VERSAO
    assert erro.detalhes[0]["card_atual"]["versao_card"] == 3
    assert m.card(AMIGAO) == exemplo(AMIGAO) and m.entradas() == []


@pytest.mark.parametrize(("tipo", "preco"), ACOES)
def test_com_o_card_decidido_a_acao_esta_fora_de_acoes_permitidas(
    tipo: str, preco: str | None
) -> None:
    m = _montar()
    m.servico.registrar(_pedido("ignorar_recomendacao", n=0))
    decidido = m.card(AMIGAO)
    erro = _recusada(m, _pedido(tipo, n=1, versao=decidido["versao_card"], preco=preco))
    assert erro.codigo == CodigoErroAcao.ACAO_NAO_PERMITIDA
    assert erro.detalhes[0]["motivo"] == MOTIVO_FORA_DAS_ACOES
    assert m.card(AMIGAO) == decidido


@pytest.mark.parametrize(("tipo", "preco"), ACOES)
def test_card_de_outro_seller_da_acesso_negado_sem_revelar_o_card(
    tipo: str, preco: str | None
) -> None:
    m = _montar()
    erro = _recusada(m, _pedido(tipo, preco=preco, seller="seller_002"))
    assert erro.codigo == CodigoErroAcao.ACESSO_NEGADO
    assert m.card(AMIGAO) == exemplo(AMIGAO)


# ------------------------------------------------------------------ Esquema_Card 1.1 e N3


class _CardInvalidoDepoisDoEfeito:
    """Validador que reprova o Card novo: a ação não vale e o Card guardado não muda."""

    def __call__(self, card: Any) -> list[dict[str, str]]:
        return [{"campo": "corpo.decisao", "motivo": "teste"}]


def test_card_reprovado_no_esquema_barra_a_acao() -> None:
    m = montar(efeitos=dict(montar_efeitos_amigao()), validar_card=_CardInvalidoDepoisDoEfeito())
    erro = _recusada(m, _pedido("aplicar_preco_sugerido"))
    assert erro.codigo == CodigoErroAcao.CARD_INVALIDO
    assert m.card(AMIGAO) == exemplo(AMIGAO)


@pytest.mark.parametrize(("tipo", "preco"), ACOES)
def test_a_acao_nao_envia_nada_ao_cliente_nem_chama_sistema_externo(
    tipo: str, preco: str | None
) -> None:
    m = _montar()
    espiao = EspiaoDeEnvio()
    with espiao.ativo():
        m.servico.registrar(_pedido(tipo, preco=preco))
    assert espiao.chamadas == []


@pytest.mark.parametrize(("tipo", "preco"), ACOES)
def test_o_log_nao_leva_o_card_inteiro_nem_texto_livre(tipo: str, preco: str | None) -> None:
    m = _montar()
    m.servico.registrar(_pedido(tipo, preco=preco))
    (entrada,) = m.entradas()
    assert set(entrada.acao) <= {
        "tipo",
        "id_acao",
        "card_id",
        "versao_card_anterior",
        "versao_card_nova",
        "estado_anterior",
        "estado_novo",
        "preco",
        "preco_final",
        "preco_alvo",
        "fora_da_faixa",
        "confirmado_pelo_seller",
    }
    assert "corpo" not in str(entrada)
