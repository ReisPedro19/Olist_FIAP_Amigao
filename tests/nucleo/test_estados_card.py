"""Máquinas de estado dos Cards (tarefa 10.5; R-15, R-18; Req 2.5, 23.5, 38.7).
Exemplos que fixam a tabela de transições e o efeito de cada ação no Card. As Properties F2 a F5
estão em ``tests/propriedades/test_ciclo_de_vida.py`` (tarefa fe 4.5). Sem rede, sem credenciais
e sem data atual.
"""

from __future__ import annotations

import copy
import json
from collections import deque
from datetime import datetime
from typing import Any

import pytest

from olist.api.montador_card import violacoes_do_card
from olist.nucleo.estados_card import (
    ACOES_QUE_MUDAM_O_CARD,
    FEEDBACK,
    TIPOS_DE_ACAO,
    TRANSICOES,
    PayloadAcao,
    TransicaoInvalida,
    acoes_permitidas,
    aplicar_acao,
    problemas_do_payload,
    proximo_estado,
)
from tests.nucleo.apoio_acoes import (
    AMIGAO,
    AMIGAO_INVALIDO,
    AMIGAO_SEM_PRECO,
    CARDS_DE_EXEMPLO,
    EXEMPLOS,
    INSTANTE,
    MERCADO,
    RAIZ,
    RASCUNHO_NOVO,
    REATIVACAO,
    REVIEW,
    REVIEW_ESCALADO,
    TEXTO_BOM,
    exemplo,
    recalcular,
)

PRECO = "92.50"


def aplicar(card: dict[str, Any], acao: str, **payload: str) -> dict[str, Any]:
    return aplicar_acao(
        card,
        acao,
        PayloadAcao(**payload),
        instante=INSTANTE,
        rascunho_novo=RASCUNHO_NOVO if acao == "gerar_rascunho" else None,
    )


def payload_valido(acao: str) -> dict[str, str]:
    return {
        "ajustar_preco": {"preco": PRECO},
        "editar": {"texto_editado": TEXTO_BOM},
    }.get(acao, {})


# --------------------------------------------------------------------------- tabelas
def test_tipos_de_acao_sao_os_do_contrato_e_sem_cancelar_nem_opt_out() -> None:
    contrato = json.loads(
        (RAIZ / "contratos" / "esquema_card" / "acoes_permitidas.json").read_text("utf-8")
    )
    assert list(TIPOS_DE_ACAO) == contrato["$defs"]["tipo_acao"]["enum"]
    assert "cancelar_preco_sugerido" not in TIPOS_DE_ACAO
    assert "opt_out" not in TIPOS_DE_ACAO


def test_estados_da_tabela_sao_os_do_ciclo_de_vida_do_contrato() -> None:
    """Origem e destino de toda transição existem no ``ciclo_de_vida.json`` do tipo."""
    ciclo = json.loads(
        (RAIZ / "contratos" / "esquema_card" / "ciclo_de_vida.json").read_text("utf-8")
    )
    estados: dict[str, set[str]] = {}
    for regra in ciclo["allOf"]:
        tipo = regra["if"]["properties"]["tipo"]["const"]
        estados[tipo] = set(regra["then"]["properties"]["estado"]["enum"])
    assert set(estados) == {"amigao", "review_caso", "mercado_oportunidade", "reativacao_mensagem"}
    for (tipo, origem, acao), destino in TRANSICOES.items():
        assert {origem, destino} <= estados[tipo], (tipo, origem, acao, destino)
        assert acao in ACOES_QUE_MUDAM_O_CARD


def test_toda_acao_permitida_de_um_estado_tem_transicao() -> None:
    """Apoio à Property F2 (exemplo): nenhuma ação de ``acoes_permitidas`` fica sem destino."""
    for card in EXEMPLOS:
        for acao in card["acoes_permitidas"]:
            assert proximo_estado(card["tipo"], card["estado"], acao) is not None, (
                card["card_id"],
                acao,
            )


def test_percorre_toda_a_maquina_e_cada_card_novo_e_valido_e_sobe_a_versao() -> None:
    """Aplica cada ação permitida, em largura, até esgotar os estados alcançáveis.
    Todo Card gerado passa pelo Esquema_Card 1.1 (que inclui o ciclo de vida), a versão sobe em
    1 e o estado terminal só aceita feedback.
    """
    fila: deque[dict[str, Any]] = deque(exemplo(c) for c in CARDS_DE_EXEMPLO)
    # Variações que os exemplos não cobrem: sem rascunho e com contato bloqueado.
    sem_rascunho = exemplo(REVIEW)
    sem_rascunho["corpo"].pop("rascunho")
    bloqueado = exemplo(REVIEW)
    bloqueado["corpo"]["contato"] = {"opt_in": False, "bloqueio": "sem_opt_in"}
    interesse = exemplo(MERCADO)
    interesse["corpo"]["status"] = "interesse"
    aprovada = exemplo(REATIVACAO)
    aprovada["corpo"]["status"] = "aprovada"
    fila.extend(recalcular(c) for c in (sem_rascunho, bloqueado, interesse, aprovada))
    visitados: set[tuple[str, str, str]] = set()
    terminais: set[tuple[str, str]] = set()
    while fila:
        card = fila.popleft()
        chave = (card["card_id"], card["estado"], json.dumps(card["acoes_permitidas"]))
        if chave in visitados:
            continue
        visitados.add(chave)
        especificas = [a for a in card["acoes_permitidas"] if a not in FEEDBACK]
        if not especificas:
            terminais.add((card["tipo"], card["estado"]))
        for acao in especificas:
            novo = aplicar(card, acao, **payload_valido(acao))
            assert violacoes_do_card(novo) == [], (card["card_id"], card["estado"], acao)
            assert novo["versao_card"] == card["versao_card"] + 1
            assert novo["estado"] == proximo_estado(card["tipo"], card["estado"], acao)
            fila.append(novo)
    assert terminais == {
        ("amigao", "invalido"),
        ("amigao", "decidido"),
        ("review_caso", "escalado"),
        ("review_caso", "resolvido"),
        ("mercado_oportunidade", "seguida"),
        ("mercado_oportunidade", "ignorada"),
        ("reativacao_mensagem", "rejeitada"),
        ("reativacao_mensagem", "contato_confirmado"),
    }


def test_acao_fora_do_estado_levanta_transicao_invalida() -> None:
    with pytest.raises(TransicaoInvalida):
        aplicar(exemplo(AMIGAO_INVALIDO), "ajustar_preco", preco=PRECO)
    with pytest.raises(TransicaoInvalida):
        aplicar(exemplo(MERCADO), "aprovar")
    with pytest.raises(TransicaoInvalida):
        aplicar(exemplo(REVIEW_ESCALADO), "escalar")


def test_aplicar_acao_nao_altera_o_card_recebido() -> None:
    card = exemplo(REVIEW)
    antes = copy.deepcopy(card)
    aplicar(card, "aprovar", texto_editado=TEXTO_BOM)
    assert card == antes


def test_aplicar_acao_exige_instante_com_fuso() -> None:
    with pytest.raises(TransicaoInvalida):
        aplicar_acao(exemplo(REVIEW), "aprovar", PayloadAcao(), instante=datetime(2018, 8, 20))


# --------------------------------------------------------------------------- feedback
@pytest.mark.parametrize("acao", FEEDBACK)
@pytest.mark.parametrize("card_id", CARDS_DE_EXEMPLO)
def test_feedback_nao_muda_card_nem_versao(card_id: str, acao: str) -> None:
    """O feedback não muda o estado nem a versão (A2), em qualquer estado, terminal ou não."""
    card = exemplo(card_id)
    assert aplicar(card, acao) == card


# --------------------------------------------------------------------------- Amigão
def test_amigao_aplicar_preco_sugerido_registra_a_decisao_sem_aplicar_nada() -> None:
    novo = aplicar(exemplo(AMIGAO), "aplicar_preco_sugerido")
    assert novo["estado"] == novo["corpo"]["estado"] == "decidido"
    assert novo["corpo"]["decisao"] == {"acao": "aplicar_preco_sugerido", "preco_final": "89.90"}
    assert novo["acoes_permitidas"] == ["feedback_util", "feedback_nao_util"]
    assert novo["corpo"]["cadastro"] == exemplo(AMIGAO)["corpo"]["cadastro"]


def test_amigao_ajustar_preco_usa_o_preco_do_payload() -> None:
    novo = aplicar(exemplo(AMIGAO_SEM_PRECO), "ajustar_preco", preco=PRECO)
    assert novo["corpo"]["decisao"] == {"acao": "ajustar_preco", "preco_final": PRECO}


def test_amigao_ignorar_recomendacao_nao_grava_preco() -> None:
    novo = aplicar(exemplo(AMIGAO), "ignorar_recomendacao")
    assert novo["corpo"]["decisao"] == {"acao": "ignorar_recomendacao", "preco_final": None}


# --------------------------------------------------------------------------- Reviews
def test_review_aprovar_resolve_grava_a_primeira_resposta_e_nao_envia_nada() -> None:
    novo = aplicar(exemplo(REVIEW), "aprovar")
    assert novo["estado"] == novo["corpo"]["status"] == "resolvido"
    assert novo["corpo"]["rascunho"]["status"] == "aprovado"
    assert novo["corpo"]["tempos"]["primeira_resposta_em"] == INSTANTE.isoformat()
    assert novo["acoes_permitidas"] == ["feedback_util", "feedback_nao_util"]


def test_review_aprovar_nao_regrava_a_primeira_resposta() -> None:
    card = exemplo(REVIEW)
    card["corpo"]["tempos"]["primeira_resposta_em"] = "2018-08-20T10:00:00+00:00"
    novo = aplicar(card, "aprovar")
    assert novo["corpo"]["tempos"]["primeira_resposta_em"] == "2018-08-20T10:00:00+00:00"


def test_review_aprovar_com_texto_editado_grava_o_texto_e_sobe_a_versao_do_rascunho() -> None:
    novo = aplicar(exemplo(REVIEW), "aprovar", texto_editado=f"  {TEXTO_BOM}  ")
    rascunho = novo["corpo"]["rascunho"]
    assert rascunho["resposta"] == TEXTO_BOM
    assert rascunho["versao"] == 2
    assert rascunho["status"] == "aprovado"


def test_review_editar_vai_a_em_tratamento_e_mantem_o_rascunho_ativo() -> None:
    novo = aplicar(exemplo(REVIEW), "editar", texto_editado=TEXTO_BOM)
    assert novo["estado"] == "em_tratamento"
    assert novo["corpo"]["rascunho"]["status"] == "editado"
    assert novo["corpo"]["rascunho"]["resposta"] == TEXTO_BOM
    assert "aprovar" in novo["acoes_permitidas"]


def test_review_rejeitar_descarta_o_rascunho_e_abre_a_geracao_de_outro() -> None:
    novo = aplicar(exemplo(REVIEW), "rejeitar")
    assert novo["estado"] == "em_tratamento"
    assert novo["corpo"]["rascunho"]["status"] == "rejeitado"
    assert novo["acoes_permitidas"] == [
        "gerar_rascunho",
        "escalar",
        "registrar_pedido_opt_out",
        "feedback_util",
        "feedback_nao_util",
    ]


def test_review_gerar_rascunho_grava_o_rascunho_novo() -> None:
    rejeitado = aplicar(exemplo(REVIEW), "rejeitar")
    novo = aplicar(rejeitado, "gerar_rascunho")
    assert novo["estado"] == "em_tratamento"
    assert novo["corpo"]["rascunho"] == RASCUNHO_NOVO
    assert "aprovar" in novo["acoes_permitidas"]


def test_review_gerar_rascunho_exige_o_rascunho_novo() -> None:
    sem = exemplo(REVIEW)
    sem["corpo"].pop("rascunho")
    with pytest.raises(TransicaoInvalida):
        aplicar_acao(recalcular(sem), "gerar_rascunho", PayloadAcao(), instante=INSTANTE)


def test_rascunho_novo_so_vale_em_gerar_rascunho() -> None:
    with pytest.raises(TransicaoInvalida):
        aplicar_acao(
            exemplo(REVIEW), "rejeitar", PayloadAcao(), instante=INSTANTE, rascunho_novo={}
        )


def test_review_escalar_remove_o_rascunho_e_registra_o_motivo() -> None:
    novo = aplicar(exemplo(REVIEW), "escalar")
    assert novo["estado"] == "escalado"
    assert "rascunho" not in novo["corpo"]
    assert novo["corpo"]["escalonamento"] == {
        "escalado": True,
        "motivo": "duvida",
        "juridico": False,
    }


def test_review_opt_out_bloqueia_o_contato_e_tira_aprovar_da_lista() -> None:
    novo = aplicar(exemplo(REVIEW), "registrar_pedido_opt_out")
    assert novo["estado"] == "aberto"
    assert novo["corpo"]["contato"] == {"opt_in": False, "bloqueio": "opt_out"}
    assert novo["acoes_permitidas"] == [
        "editar",
        "rejeitar",
        "escalar",
        "feedback_util",
        "feedback_nao_util",
    ]


# --------------------------------------------------------------------------- Mercado
@pytest.mark.parametrize(
    ("inicial", "acao", "final"),
    [
        ("nova", "seguir", "seguida"),
        ("nova", "ignorar", "ignorada"),
        ("nova", "registrar_interesse", "interesse"),
        ("interesse", "seguir", "seguida"),
        ("interesse", "ignorar", "ignorada"),
    ],
)
def test_mercado_transicoes(inicial: str, acao: str, final: str) -> None:
    card = exemplo(MERCADO)
    card["corpo"]["status"] = inicial
    novo = aplicar(recalcular(card), acao)
    assert novo["estado"] == novo["corpo"]["status"] == final
    corpo_antes = {k: v for k, v in card["corpo"].items() if k != "status"}
    assert {k: v for k, v in novo["corpo"].items() if k != "status"} == corpo_antes


# --------------------------------------------------------------------------- Reativação
def test_reativacao_fluxo_completo_ate_contato_confirmado() -> None:
    aprovada = aplicar(exemplo(REATIVACAO), "aprovar")
    assert aprovada["estado"] == "aprovada"
    assert aprovada["acoes_permitidas"][:2] == ["confirmar_reativacao", "registrar_pedido_opt_out"]
    confirmada = aplicar(aprovada, "confirmar_reativacao")
    assert confirmada["estado"] == "contato_confirmado"
    assert confirmada["acoes_permitidas"] == ["feedback_util", "feedback_nao_util"]


def test_reativacao_editar_troca_o_texto_e_conta_os_caracteres() -> None:
    novo = aplicar(exemplo(REATIVACAO), "editar", texto_editado=TEXTO_BOM)
    assert novo["estado"] == "sugerida"
    assert novo["corpo"]["mensagem"] == {
        "versao": 2,
        "texto": TEXTO_BOM,
        "caracteres": len(TEXTO_BOM),
        "limite": 300,
    }
    assert novo["corpo"]["validacao"] == {"valida": True, "motivo": None}


def test_reativacao_rejeitar_vai_a_rejeitada() -> None:
    assert aplicar(exemplo(REATIVACAO), "rejeitar")["estado"] == "rejeitada"


@pytest.mark.parametrize("inicial", ["sugerida", "aprovada"])
def test_reativacao_opt_out_encerra_a_mensagem(inicial: str) -> None:
    card = exemplo(REATIVACAO)
    card["corpo"]["status"] = inicial
    novo = aplicar(recalcular(card), "registrar_pedido_opt_out")
    assert novo["estado"] == "rejeitada"
    assert novo["acoes_permitidas"] == ["feedback_util", "feedback_nao_util"]


# --------------------------------------------------------------------------- payload
@pytest.mark.parametrize(
    ("acao", "payload", "problemas"),
    [
        ("ajustar_preco", {"preco": PRECO}, []),
        ("ajustar_preco", {}, [("payload.preco", "obrigatorio")]),
        ("ajustar_preco", {"preco": "0.00"}, [("payload.preco", "preco_nao_positivo")]),
        ("ajustar_preco", {"preco": "9,5"}, [("payload.preco", "formato_invalido")]),
        ("aplicar_preco_sugerido", {"preco": PRECO}, [("payload.preco", "campo_nao_aplicavel")]),
        ("editar", {"texto_editado": TEXTO_BOM}, []),
        ("editar", {}, [("payload.texto_editado", "obrigatorio")]),
        ("editar", {"texto_editado": "   "}, [("payload.texto_editado", "vazio")]),
        ("aprovar", {}, []),
        ("aprovar", {"texto_editado": TEXTO_BOM}, []),
        ("aprovar", {"texto_editado": ""}, [("payload.texto_editado", "vazio")]),
        (
            "rejeitar",
            {"texto_editado": TEXTO_BOM},
            [("payload.texto_editado", "campo_nao_aplicavel")],
        ),
        ("feedback_util", {}, []),
    ],
)
def test_problemas_do_payload(
    acao: str, payload: dict[str, str], problemas: list[tuple[str, str]]
) -> None:
    achados = problemas_do_payload(acao, PayloadAcao(**payload))
    assert [(d["campo"], d["motivo"]) for d in achados] == problemas


def test_problemas_do_payload_nunca_repetem_o_valor() -> None:
    texto = "fulano@exemplo.com   "
    achados = problemas_do_payload("rejeitar", PayloadAcao(texto_editado=texto))
    assert "fulano" not in json.dumps(achados)


_FB = ["feedback_util", "feedback_nao_util"]
#: Reviews com contato bloqueado (#331): (rascunho utilizável?, bloqueio) -> ações do Card.
_REVIEW_BLOQUEADO = [
    (True, None, ["aprovar", "editar", "rejeitar", "escalar", "registrar_pedido_opt_out"]),
    (True, "sem_opt_in", ["editar", "rejeitar", "escalar", "registrar_pedido_opt_out"]),
    (True, "opt_out", ["editar", "rejeitar", "escalar"]),
    (False, None, ["gerar_rascunho", "escalar", "registrar_pedido_opt_out"]),
    (False, "sem_opt_in", ["escalar", "registrar_pedido_opt_out"]),
    (False, "opt_out", ["escalar"]),
]


@pytest.mark.parametrize("estado", ["aberto", "em_tratamento"])
@pytest.mark.parametrize(("com_rascunho", "bloqueio", "esperadas"), _REVIEW_BLOQUEADO)
def test_review_com_contato_bloqueado_oferece_so_o_que_o_servico_aceita(
    estado: str, com_rascunho: bool, bloqueio: str | None, esperadas: list[str]
) -> None:
    """#331: com bloqueio saem `aprovar` e `gerar_rascunho`, e o opt-out sai só com `opt_out`."""
    card = exemplo(REVIEW)
    card["corpo"]["status"] = estado
    card["corpo"]["contato"] = {"opt_in": bloqueio is None, "bloqueio": bloqueio}
    if not com_rascunho:
        card["corpo"].pop("rascunho")
    assert recalcular(card)["acoes_permitidas"] == [*esperadas, *_FB]  # recalcular valida o esquema
    # O Esquema_Card 1.1 recusa a ação que o back-end recusaria.
    todas = ("aprovar", "gerar_rascunho", "registrar_pedido_opt_out")
    for acao in (a for a in todas if a not in esperadas):
        com_a_mais = {**card, "acoes_permitidas": [*esperadas, acao, *_FB]}
        assert violacoes_do_card(com_a_mais), acao


def test_acoes_permitidas_do_estado_batem_com_o_card_de_exemplo() -> None:
    for card in EXEMPLOS:
        assert (
            acoes_permitidas(
                card["tipo"],
                card["estado"],
                card["corpo"],
                dados_insuficientes=card["dados_insuficientes"],
            )
            == card["acoes_permitidas"]
        )
