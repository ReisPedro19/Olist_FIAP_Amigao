"""Reversão ("desfazer") das ações do Amigão no Serviço de Ações (tarefa 13.8; gate 6.6, A-02;
Req 46.15, 2.5, 2.9, 22.2).
Exemplos que fixam cada erro, motivo e garantia da reversão. Os testes completos e as Properties
da reversão (13.9) são do qa-testes. Relógio injetado, sem rede e sem data atual.
"""

from __future__ import annotations

import copy
from datetime import timedelta
from typing import Any

import pytest

from olist.api.montador_card import violacoes_do_card
from olist.nucleo.acoes import (
    CodigoErroAcao,
    ErroAcao,
    PedidoAcao,
    PedidoReversao,
)
from olist.nucleo.estados_card import (
    ACOES_REVERSIVEIS,
    REVERSIVEIS,
    PayloadAcao,
    TransicaoInvalida,
    restaurar_estado,
)
from tests.nucleo.apoio_acoes import (
    AMIGAO,
    INSTANTE,
    MERCADO,
    SELLER,
    USUARIO,
    UUIDS,
    Montagem,
    exemplo,
    montar,
)

CORRELACAO = "c-rev-0001"
JANELA = timedelta(minutes=15)


class Relogio:
    def __init__(self) -> None:
        self.agora = INSTANTE

    def __call__(self) -> Any:
        return self.agora


def ambiente() -> tuple[Montagem, Relogio]:
    relogio = Relogio()
    return montar(instante=relogio, janela_reversao=lambda: JANELA), relogio


def acao(
    tipo: str = "ignorar_recomendacao",
    card_id: str = AMIGAO,
    *,
    n: int = 0,
    versao: int = 3,
    preco: str | None = None,
    usuario: str = USUARIO,
    seller: str = SELLER,
) -> PedidoAcao:
    return PedidoAcao(
        id_acao=UUIDS[n],
        tipo=tipo,
        card_id=card_id,
        versao_card=versao,
        payload=PayloadAcao(preco=preco),
        usuario_id=usuario,
        seller_id=seller,
        correlacao=CORRELACAO,
    )


def reversao(
    n: int = 1,
    revertida: int = 0,
    *,
    versao: int = 4,
    usuario: str = USUARIO,
    seller: str = SELLER,
) -> PedidoReversao:
    return PedidoReversao(
        id_acao=UUIDS[n],
        id_acao_revertida=UUIDS[revertida],
        versao_card=versao,
        usuario_id=usuario,
        seller_id=seller,
        correlacao=CORRELACAO,
    )


def recusa(m: Montagem, p: PedidoReversao) -> ErroAcao:
    with pytest.raises(ErroAcao) as erro:
        m.servico.reverter(p)
    return erro.value


def motivo_de(erro: ErroAcao) -> str:
    assert erro.codigo is CodigoErroAcao.ACAO_NAO_PERMITIDA
    return str(erro.detalhes[0]["motivo"])


# --------------------------------------------------------------------------- reversão aceita
@pytest.mark.parametrize(
    ("tipo", "preco"),
    [
        ("aplicar_preco_sugerido", None),
        ("ajustar_preco", "81.50"),
        ("ignorar_recomendacao", None),
    ],
)
def test_reverte_cada_acao_do_amigao_e_restaura_o_card(tipo: str, preco: str | None) -> None:
    m, _ = ambiente()
    original = m.card(AMIGAO)
    m.servico.registrar(acao(tipo, preco=preco))
    resposta = m.servico.reverter(reversao())
    assert set(resposta) == {"aceita", "id_acao", "id_acao_revertida", "card"}
    assert resposta["aceita"] is True
    assert resposta["id_acao"] == UUIDS[1] and resposta["id_acao_revertida"] == UUIDS[0]
    card = resposta["card"]
    assert card["estado"] == "analisado" and card["corpo"]["estado"] == "analisado"
    assert card["corpo"]["decisao"] == {"acao": None, "preco_final": None}
    assert card["versao_card"] == 5  # a versão sobe, não volta ao número antigo (A2)
    assert card["acoes_permitidas"] == original["acoes_permitidas"]
    esperado = copy.deepcopy(original)
    esperado["versao_card"] = 5
    assert card == esperado  # nada mais mudou, nem o Preco_Alvo
    assert m.card(AMIGAO) == card
    assert violacoes_do_card(card) == []  # o Card restaurado valida no Esquema_Card 1.1


def test_acao_reversivel_oferece_o_desfazer_com_o_fim_da_janela() -> None:
    m, _ = ambiente()
    resposta = m.servico.registrar(acao())
    assert resposta["reversao"] == {"reversivel_ate": (INSTANTE + JANELA).isoformat()}


def test_acao_sem_reversao_nao_oferece_o_desfazer() -> None:
    m, _ = ambiente()
    assert "reversao" not in m.servico.registrar(acao("feedback_util"))
    assert "reversao" not in m.servico.registrar(acao("seguir", MERCADO, n=1))


def test_reversao_publica_card_atualizado_e_permite_decidir_de_novo() -> None:
    m, _ = ambiente()
    m.servico.registrar(acao())
    m.servico.reverter(reversao())
    assert [c["versao_card"] for c in m.publicador.publicados] == [4, 5]
    nova = m.servico.registrar(acao("aplicar_preco_sugerido", n=2, versao=5))
    assert nova["card"]["versao_card"] == 6
    assert nova["card"]["corpo"]["decisao"]["acao"] == "aplicar_preco_sugerido"


def test_reversao_vem_so_da_tabela_de_reversiveis_e_nao_entra_nas_transicoes() -> None:
    assert {
        "aplicar_preco_sugerido",
        "ajustar_preco",
        "ignorar_recomendacao",
        "ignorar",  # Mercado (18.15)
    } == ACOES_REVERSIVEIS
    assert set(REVERSIVEIS) == {"amigao", "mercado_oportunidade"}
    assert REVERSIVEIS["mercado_oportunidade"] == {"ignorar"}
    # ``seguir`` e ``registrar_interesse`` não revertem, e o estado precisa ser o destino de ignorar.
    for acao_desfeita in ("seguir", "registrar_interesse"):
        with pytest.raises(TransicaoInvalida):
            restaurar_estado(exemplo(MERCADO), acao_desfeita=acao_desfeita, estado_anterior="nova")
    with pytest.raises(TransicaoInvalida):  # o Card está em ``nova``, e não em ``ignorada``
        restaurar_estado(exemplo(MERCADO), acao_desfeita="ignorar", estado_anterior="nova")


# --------------------------------------------------------------------------- janela
@pytest.mark.parametrize(
    ("depois", "vale"),
    [
        (timedelta(minutes=14, seconds=59), True),
        (timedelta(minutes=15), True),
        (timedelta(minutes=15, seconds=1), False),
    ],
)
def test_janela_de_15_minutos_no_relogio_injetado(depois: timedelta, vale: bool) -> None:
    m, relogio = ambiente()
    m.servico.registrar(acao())
    relogio.agora = INSTANTE + depois
    if vale:
        assert m.servico.reverter(reversao())["card"]["estado"] == "analisado"
    else:
        erro = recusa(m, reversao())
        assert motivo_de(erro) == "janela_vencida"
        assert m.card(AMIGAO)["estado"] == "decidido" and m.card(AMIGAO)["versao_card"] == 4


def test_janela_vem_da_configuracao_e_nao_e_literal() -> None:
    relogio = Relogio()
    m = montar(instante=relogio, janela_reversao=lambda: timedelta(minutes=5))
    m.servico.registrar(acao())
    relogio.agora = INSTANTE + timedelta(minutes=6)
    assert motivo_de(recusa(m, reversao())) == "janela_vencida"


def test_sem_janela_injetada_vale_o_padrao_do_contrato() -> None:
    relogio = Relogio()
    m = montar(instante=relogio)
    resposta = m.servico.registrar(acao())
    assert resposta["reversao"]["reversivel_ate"] == (INSTANTE + JANELA).isoformat()


# --------------------------------------------------------------------------- idempotência
def test_reenvio_do_mesmo_id_acao_devolve_o_mesmo_resultado_sem_novo_log() -> None:
    m, relogio = ambiente()
    m.servico.registrar(acao())
    primeira = m.servico.reverter(reversao())
    relogio.agora = INSTANTE + timedelta(hours=2)  # o reenvio vale mesmo fora da janela
    segunda = m.servico.reverter(reversao(versao=4))
    assert segunda == primeira
    assert len(m.entradas("reversao_registrada")) == 1
    assert len(m.publicador.publicados) == 2


def test_id_acao_da_reversao_divide_o_espaco_com_as_acoes() -> None:
    m, _ = ambiente()
    m.servico.registrar(acao())
    m.servico.reverter(reversao())
    com_id_da_acao = recusa(m, reversao(n=0, revertida=0, versao=5))
    assert motivo_de(com_id_da_acao) == "id_acao_reutilizado"
    outra_acao_com_id_da_reversao = acao("ignorar_recomendacao", n=1, versao=5)
    with pytest.raises(ErroAcao) as erro:
        m.servico.registrar(outra_acao_com_id_da_reversao)
    assert motivo_de(erro.value) == "id_acao_reutilizado"


def test_mesmo_id_acao_com_outra_acao_revertida_e_reutilizado() -> None:
    m, _ = ambiente()
    m.servico.registrar(acao())
    m.servico.reverter(reversao())
    assert motivo_de(recusa(m, reversao(n=1, revertida=5))) == "id_acao_reutilizado"


def test_erro_nao_consome_o_id_acao_da_reversao() -> None:
    m, _ = ambiente()
    m.servico.registrar(acao())
    assert recusa(m, reversao(versao=3)).codigo is CodigoErroAcao.CONFLITO_VERSAO
    assert m.servico.reverter(reversao(versao=4))["card"]["versao_card"] == 5


# --------------------------------------------------------------------------- erros
def test_acao_inexistente_ou_de_outro_usuario_e_acesso_negado() -> None:
    m, _ = ambiente()
    assert recusa(m, reversao(revertida=9)).codigo is CodigoErroAcao.ACESSO_NEGADO
    m.servico.registrar(acao())
    alheio = reversao(usuario="seller:seller_002", seller="seller_002")
    assert recusa(m, alheio).codigo is CodigoErroAcao.ACESSO_NEGADO
    assert m.card(AMIGAO)["estado"] == "decidido"


def test_card_de_outro_seller_e_acesso_negado() -> None:
    m, _ = ambiente()
    m.servico.registrar(acao())
    assert recusa(m, reversao(seller="seller_002")).codigo is CodigoErroAcao.ACESSO_NEGADO


def test_versao_desatualizada_da_conflito_com_o_card_atual_e_nada_muda() -> None:
    m, _ = ambiente()
    m.servico.registrar(acao())
    erro = recusa(m, reversao(versao=3))
    assert erro.codigo is CodigoErroAcao.CONFLITO_VERSAO
    assert erro.detalhes[0]["card_atual"] == m.card(AMIGAO)
    assert m.entradas("reversao_registrada") == []


def test_versao_vem_antes_da_reversibilidade() -> None:
    m, _ = ambiente()
    m.servico.registrar(acao("feedback_util"))  # não reversível, mas a versão errada ganha
    assert recusa(m, reversao(versao=2)).codigo is CodigoErroAcao.CONFLITO_VERSAO
    assert motivo_de(recusa(m, reversao(versao=3))) == "acao_nao_reversivel"


def test_acao_nao_reversivel() -> None:
    m, _ = ambiente()
    m.servico.registrar(acao("feedback_nao_util"))
    assert motivo_de(recusa(m, reversao(versao=3))) == "acao_nao_reversivel"


def test_reversao_nao_se_desfaz() -> None:
    m, _ = ambiente()
    m.servico.registrar(acao())
    m.servico.reverter(reversao())
    assert motivo_de(recusa(m, reversao(n=2, revertida=1, versao=5))) == "acao_nao_reversivel"


def test_segunda_reversao_da_mesma_acao_e_recusada() -> None:
    m, _ = ambiente()
    m.servico.registrar(acao())
    m.servico.reverter(reversao())
    assert motivo_de(recusa(m, reversao(n=2, revertida=0, versao=5))) == "acao_ja_revertida"


def test_card_que_mudou_depois_da_acao_nao_e_revertido() -> None:
    m, _ = ambiente()
    m.servico.registrar(acao())
    mudado = m.card(AMIGAO)
    mudado["versao_card"] = 5  # por exemplo, a nova Data_Referencia refez a análise
    m.cards.salvar(mudado)
    assert motivo_de(recusa(m, reversao(versao=5))) == "card_mudou_depois"


def test_card_novo_invalido_nao_e_gravado() -> None:
    reprovar = lambda _card: [{"campo": "corpo", "motivo": "incoerente"}]  # noqa: E731
    m, _ = ambiente()
    m.servico.registrar(acao())
    m.servico._validar_card = reprovar  # type: ignore[assignment]
    erro = recusa(m, reversao())
    assert erro.codigo is CodigoErroAcao.CARD_INVALIDO
    assert m.card(AMIGAO)["estado"] == "decidido"
    assert m.entradas("reversao_registrada") == []


# --------------------------------------------------------------------------- log
def test_log_grava_a_reversao_antes_do_card_sem_preco_e_sem_mexer_na_entrada_original() -> None:
    m, _ = ambiente()
    m.servico.registrar(acao("ajustar_preco", preco="81.50"))
    original = list(m.entradas())
    visto: list[int] = []
    salvar = m.cards.salvar

    def salvar_e_contar(card: Any) -> None:
        visto.append(len(m.entradas("reversao_registrada")))
        salvar(card)

    m.cards.salvar = salvar_e_contar  # type: ignore[method-assign]
    m.servico.reverter(reversao())
    assert visto == [1]  # a entrada já estava no log quando o Card foi gravado (Req 2.9)
    (entrada,) = m.entradas("reversao_registrada")
    assert entrada.decisao_humana == {"usuario_id": USUARIO, "papel": "seller"}
    assert entrada.acao == {
        "tipo": "reversao",
        "id_acao": UUIDS[1],
        "id_acao_revertida": UUIDS[0],
        "tipo_desfeito": "ajustar_preco",
        "card_id": AMIGAO,
        "versao_card_anterior": 4,
        "versao_card_nova": 5,
        "estado_anterior": "decidido",
        "estado_novo": "analisado",
    }
    assert "81.50" not in repr(entrada)
    assert m.entradas() == original


def test_log_da_acao_guarda_o_estado_anterior_para_a_reversao() -> None:
    m, _ = ambiente()
    m.servico.registrar(acao())
    gravada = m.acoes.obter(USUARIO, UUIDS[0])
    assert gravada is not None
    assert gravada.estado_anterior == "analisado" and gravada.versao_card == 4
    assert gravada.instante == INSTANTE
    assert gravada.reversivel_ate == INSTANTE + JANELA
