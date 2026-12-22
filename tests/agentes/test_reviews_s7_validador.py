"""Reviews S7 Validador_Review: exemplos da tarefa 16.3 (Req 14.7 a 14.11, 41.13; R-13).

Roda sem rede, sem credencial e sem relógio. O S7 é REGRA: nenhum teste usa Gateway ou LLM.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from olist.agentes.reviews import s7_validador as s7
from olist.agentes.reviews.s7_validador import ConfigValidadorReview

RAIZ = Path(__file__).resolve().parents[2]
CONTRATO = RAIZ / "contratos" / "subagentes" / "reviews_alertas_s7_validador_review.json"

HEX32 = "0123456789abcdef0123456789abcdef"
RESUMO_OK = "Cliente relata atraso na entrega. Pede uma resposta."
RESPOSTA_OK = (
    "Olá, lamentamos o ocorrido com o seu pedido. "
    "Vamos analisar o caso com atenção. Pode nos contar mais detalhes?"
)

# 69 letras, 31 caracteres não alfabéticos sem PII: 31% exatos. Com 70 e 30, o limite não passa.
_L = "a" * 34 + " " + "b" * 35
TEXTO_31_POR_CENTO = f"{_L} {'#' * 31}"
TEXTO_30_POR_CENTO = f"{'a' * 35} {'b' * 35} {'#' * 30}"


def _rascunho(**mudancas: Any) -> dict[str, Any]:
    base = {"resumo": RESUMO_OK, "resposta": RESPOSTA_OK, "tom": "empatico"}
    return {**base, **mudancas}


# ----------------------------------------------------------------------------------------------
# Aprovação e contrato
# ----------------------------------------------------------------------------------------------
def test_texto_valido_e_aprovado_sem_checks() -> None:
    r = s7.validar_rascunho(_rascunho())
    assert r.aprovado is True
    assert r.checks == ()


def test_saida_valida_no_contrato_e_reprovacao_exige_check() -> None:
    validador = Draft202012Validator(json.loads(CONTRATO.read_text(encoding="utf-8")))
    for texto in (RESPOSTA_OK, "", "a@b.com ligue agora"):
        saida = s7.revalidar_texto_editado(texto).como_dict()
        assert validador.is_valid(saida), saida
        assert saida["aprovado"] == (not saida["checks"])


def test_checks_do_enum_igual_ao_contrato() -> None:
    contrato = json.loads(CONTRATO.read_text(encoding="utf-8"))
    enum = contrato["properties"]["checks"]["items"]["enum"]
    assert list(s7.CHECKS) == enum


# ----------------------------------------------------------------------------------------------
# card_ilegivel (Req 14.11)
# ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "texto",
    [
        "",
        "   \n ",
        "Obrigado.",
        "12345 67890",
        "Recebemos sua mensagem.\x07 Obrigado pelo aviso.",
        "Recebemos sua mensagem.\x00 Obrigado pelo aviso.",
        TEXTO_31_POR_CENTO,
    ],
)
def test_card_ilegivel(texto: str) -> None:
    r = s7.revalidar_texto_editado(texto)
    assert r.aprovado is False
    assert s7.CHECK_CARD_ILEGIVEL in r.checks


def test_exatamente_30_por_cento_nao_alfabetico_nao_e_ilegivel() -> None:
    assert s7.percentual_nao_alfabetico(TEXTO_30_POR_CENTO) == 30.0
    assert s7.percentual_nao_alfabetico(TEXTO_31_POR_CENTO) == 31.0
    assert s7.revalidar_texto_editado(TEXTO_30_POR_CENTO).checks == ()


def test_borda_de_2_palavras_aprova_e_1_palavra_reprova() -> None:
    assert s7.revalidar_texto_editado("Obrigado pelo").checks == ()
    assert s7.CHECK_CARD_ILEGIVEL in s7.revalidar_texto_editado("Obrigado").checks


def test_quebra_de_linha_e_tabulacao_nao_sao_controle() -> None:
    texto = "Olá, recebemos o seu pedido.\nVamos olhar com atenção.\tObrigado."
    assert s7.CHECK_CARD_ILEGIVEL not in s7.revalidar_texto_editado(texto).checks


@pytest.mark.parametrize("valor", [None, 5, ["texto"]])
def test_campo_que_nao_e_texto_e_ilegivel(valor: object) -> None:
    r = s7.validar_rascunho({"resumo": RESUMO_OK, "resposta": valor})
    assert r.checks == (s7.CHECK_CARD_ILEGIVEL,)


def test_campo_ausente_e_ilegivel() -> None:
    r = s7.validar_rascunho({"resumo": RESUMO_OK})
    assert r.checks == (s7.CHECK_CARD_ILEGIVEL,)


# ----------------------------------------------------------------------------------------------
# vazamento_pii (Req 14.7, 14.8)
# ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "trecho",
    [
        "joao.silva@exemplo.com.br",
        "(11) 98765-4321",
        "11 98765-4321",
        "123.456.789-09",
        "cp1_" + HEX32,
        HEX32,
        "12345678901",
    ],
)
def test_pii_em_claro_reprova_com_vazamento_pii(trecho: str) -> None:
    texto = f"Olá, lamentamos o ocorrido. Fale com a gente pelo contato {trecho} quando puder."
    r = s7.revalidar_texto_editado(texto)
    assert r.aprovado is False
    assert r.checks == (s7.CHECK_VAZAMENTO_PII,)


def test_pii_no_resumo_reprova_o_rascunho() -> None:
    r = s7.validar_rascunho(_rascunho(resumo="Cliente joao@exemplo.com relata atraso."))
    assert r.checks == (s7.CHECK_VAZAMENTO_PII,)


# ----------------------------------------------------------------------------------------------
# limite_frases (Req 14.10)
# ----------------------------------------------------------------------------------------------
def test_resumo_com_3_frases_reprova_e_com_2_aprova() -> None:
    tres = "Cliente relata atraso. Pede resposta. Quer atualização."
    assert s7.validar_rascunho(_rascunho(resumo=tres)).checks == (s7.CHECK_LIMITE_FRASES,)
    duas = "Cliente relata atraso. Pede resposta."
    assert s7.validar_rascunho(_rascunho(resumo=duas)).aprovado is True


def test_resposta_com_5_frases_reprova_e_com_4_aprova() -> None:
    cinco = "Olá. Recebemos o aviso. Vamos olhar o caso. Obrigado pela paciência. Até logo."
    quatro = "Olá. Recebemos o aviso. Vamos olhar o caso. Obrigado pela paciência."
    assert s7.validar_rascunho(_rascunho(resposta=cinco)).checks == (s7.CHECK_LIMITE_FRASES,)
    assert s7.validar_rascunho(_rascunho(resposta=quatro)).aprovado is True


def test_texto_editado_como_resumo_usa_o_limite_de_2_frases() -> None:
    tres = "Cliente relata atraso. Pede resposta. Quer atualização."
    r = s7.revalidar_texto_editado(tres, campo=s7.CAMPO_RESUMO)
    assert r.checks == (s7.CHECK_LIMITE_FRASES,)
    assert s7.revalidar_texto_editado(tres).aprovado is True


def test_campo_desconhecido_e_recusado() -> None:
    with pytest.raises(s7.ErroValidador):
        s7.revalidar_texto_editado(RESPOSTA_OK, campo="tom")


# ----------------------------------------------------------------------------------------------
# termo_proibido (Req 14.9)
# ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "texto",
    [
        "Olá, lamentamos o ocorrido. Vamos reembolsar o valor do pedido.",
        "Olá, lamentamos o ocorrido. Enviaremos um novo produto ao senhor.",
        "Olá, lamentamos o ocorrido. O pedido chega em 3 dias.",
        "Olá, lamentamos o ocorrido. A culpa foi da transportadora.",
        "Olá, lamentamos o ocorrido. Esta é a decisão final da loja.",
        "Olá, lamentamos o ocorrido. Vamos mandar um cupom de desconto.",
        "Olá, lamentamos muito o ocorrido!",
        "Olá, lamentamos o ocorrido com o PEDIDO.",
    ],
)
def test_conteudo_proibido_reprova_com_termo_proibido(texto: str) -> None:
    r = s7.revalidar_texto_editado(texto)
    assert r.aprovado is False
    assert r.checks == (s7.CHECK_TERMO_PROIBIDO,)


def test_caixa_alta_e_exclamacao_nao_sao_tom_agressivo() -> None:
    config = ConfigValidadorReview.de_listas(termos_agressivos=["idiota"])
    texto = "Olá, lamentamos muito o ocorrido!"
    assert s7.revalidar_texto_editado(texto, config).checks == (s7.CHECK_TERMO_PROIBIDO,)


def test_termo_da_lista_de_configuracao_reprova() -> None:
    config = ConfigValidadorReview.de_listas(termos_proibidos=["procon"])
    texto = "Olá, lamentamos o ocorrido. Isso é assunto para o Procon."
    assert s7.revalidar_texto_editado(texto).aprovado is True
    assert s7.revalidar_texto_editado(texto, config).checks == (s7.CHECK_TERMO_PROIBIDO,)


def test_tom_agressivo_sai_como_tom_agressivo_e_fica_em_decisoes() -> None:
    config = ConfigValidadorReview.de_listas(termos_agressivos=["idiota"])
    texto = "Olá, recebemos o aviso. Seu pedido foi analisado, mas você é idiota."
    r = s7.revalidar_texto_editado(texto, config)
    assert r.checks == (s7.CHECK_TOM_AGRESSIVO,)
    item = next(d for d in r.decisoes if d.regra == "tom_agressivo_resposta")
    assert (item.valor, item.limiar, item.resultado) == (1, 0, s7.STATUS_REPROVADO)


# ----------------------------------------------------------------------------------------------
# Vários checks, ordem e mesma regra para rascunho e edição (R-13)
# ----------------------------------------------------------------------------------------------
def test_varios_checks_saem_na_ordem_do_enum_sem_repeticao() -> None:
    texto = "Reembolso para a@b.com. Ok. Sim. Não. Talvez."
    r = s7.revalidar_texto_editado(texto)
    assert r.checks == (
        s7.CHECK_VAZAMENTO_PII,
        s7.CHECK_LIMITE_FRASES,
        s7.CHECK_TERMO_PROIBIDO,
    )


@pytest.mark.parametrize(
    "texto",
    [
        RESPOSTA_OK,
        "",
        "Obrigado.",
        "Escreva para a@b.com sobre o pedido.",
        "Vamos reembolsar o seu pedido.",
        "Uma. Duas. Três. Quatro. Cinco.",
        TEXTO_31_POR_CENTO,
    ],
)
def test_edicao_e_rascunho_seguem_a_mesma_regra(texto: str) -> None:
    editado = s7.revalidar_texto_editado(texto)
    rascunho = s7.validar_rascunho(_rascunho(resposta=texto))
    assert rascunho.checks == editado.checks
    assert rascunho.aprovado == editado.aprovado


# ----------------------------------------------------------------------------------------------
# Não reescreve e não vaza (Req 14.9, 11.9)
# ----------------------------------------------------------------------------------------------
def test_validar_nao_altera_o_rascunho() -> None:
    rascunho = _rascunho(resposta="Vamos reembolsar a@b.com agora mesmo.")
    antes = copy.deepcopy(rascunho)
    s7.validar_rascunho(rascunho)
    assert rascunho == antes


def test_resultado_nao_carrega_o_texto_nem_a_pii() -> None:
    texto = "Fale com joao.silva@exemplo.com.br sobre o reembolso do pedido."
    r = s7.revalidar_texto_editado(texto)
    exibicao = repr(r) + json.dumps(r.como_dict()) + json.dumps(r.decisoes_do_card())
    assert "joao" not in exibicao
    assert "exemplo.com" not in exibicao
    assert "reembolso" not in exibicao


def test_decisoes_trazem_regra_valor_limiar_e_resultado() -> None:
    r = s7.validar_rascunho(_rascunho(resposta="Uma. Duas. Três. Quatro. Cinco."))
    por_regra = {d["regra"]: d for d in r.decisoes_do_card()}
    frases = por_regra["limite_frases_resposta"]
    assert frases == {
        "regra": "limite_frases_resposta",
        "valor": 5,
        "limiar": 4,
        "resultado": "reprovado",
    }
    assert por_regra["limite_frases_resumo"]["resultado"] == "aprovado"
    assert all(set(d) == {"regra", "valor", "limiar", "resultado"} for d in r.decisoes_do_card())


def test_aplicar_ao_card_descarta_sem_mexer_no_texto() -> None:
    card = {
        "rascunho_id": "r1",
        "versao": 1,
        **_rascunho(resposta="Vamos reembolsar o seu pedido."),
        "checks": [],
        "status": "proposto",
    }
    r = s7.validar_rascunho(card)
    final = s7.aplicar_ao_rascunho_do_card(card, r)
    assert final["status"] == "descartado"
    assert final["checks"] == [s7.CHECK_TERMO_PROIBIDO]
    assert final["resposta"] == card["resposta"]
    assert card["status"] == "proposto"


def test_aplicar_ao_card_aprovado_mantem_o_status() -> None:
    card = {"rascunho_id": "r1", "versao": 1, **_rascunho(), "checks": [], "status": "editado"}
    final = s7.aplicar_ao_rascunho_do_card(card, s7.validar_rascunho(card))
    assert final["status"] == "editado"
    assert final["checks"] == []
