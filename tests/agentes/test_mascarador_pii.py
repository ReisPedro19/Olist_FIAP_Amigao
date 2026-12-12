"""Mascarador_PII: exemplos de PII removida e de texto que deve ficar (Req 11.1, 11.6, 11.9, 11.11,
21.2, 21.7).

As Properties 2, 4 e 3 são da tarefa 11.3 (qa-testes). Aqui ficam os testes de exemplo e unitários.
Todo dado pessoal dos exemplos é fictício: CPFs com prefixo 000, e-mails em ``example.com``,
telefones 99999-xxxx e nomes de pessoa inventados.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from olist.agentes.comum.mascarador_pii import (
    CAMPOS_PII_CLIENTE,
    MASCARA,
    mascarar_registro_cliente,
    mascarar_texto,
    pii_incompleta,
)
from olist.llm.guardrails import categorias_de_pii
from olist.observabilidade import padroes_pii

RAIZ = Path(__file__).resolve().parents[2]
ORDER_ID = "e481f51cbdc54678b7cc49136f2d6af7"
CUSTOMER_ID = "9ef432eb625129730ab6c1bb1a2d0e55"
CUSTOMER_UNIQUE_ID = "7c396fd4830fd04220f754e42b4e5bff"
PSEUDO = "cp1_" + "ab12cd34" * 4


def _largos(digitos: str) -> str:
    """Dígitos de largura total (U+FF10 a U+FF19), usados para disfarçar um telefone."""
    return "".join(chr(ord(c) + 0xFEE0) for c in digitos)


def _registro(**extra: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "order_id": ORDER_ID,
        "customer_id": CUSTOMER_ID,
        "customer_unique_id": CUSTOMER_UNIQUE_ID,
        "customer_zip_code_prefix": "01310",
        "customer_city": "sao paulo",
        "review_score": 1,
        "review_comment_title": "Não chegou",
        "review_comment_message": "O pedido atrasou e ninguém responde.",
    }
    base.update(extra)
    return base


# ------------------------------------------------------------------------- texto vazio (11.11)


@pytest.mark.parametrize("vazio", [None, "", " ", "\n\t  "])
def test_texto_nulo_ou_vazio_sai_vazio(vazio: str | None) -> None:
    assert mascarar_texto(vazio) == ""


def test_registro_com_texto_vazio_repassa_vazio_sem_preencher() -> None:
    saida = mascarar_registro_cliente(
        _registro(review_comment_title=None, review_comment_message="")
    )
    assert saida["review_comment_title"] == ""
    assert saida["review_comment_message"] == ""


# ----------------------------------------------------------------------- campos de cliente


def test_campos_pii_viram_mascara_e_o_resto_passa() -> None:
    saida = mascarar_registro_cliente(_registro(), cliente_pseudo=PSEUDO)
    for campo in CAMPOS_PII_CLIENTE:
        assert saida[campo] == MASCARA
    assert saida["cliente_pseudo"] == PSEUDO
    assert saida["order_id"] == ORDER_ID
    assert saida["review_score"] == 1
    assert saida["review_comment_title"] == "Não chegou"
    assert saida["review_comment_message"] == "O pedido atrasou e ninguém responde."


def test_nenhum_valor_pii_sobra_no_registro_mascarado() -> None:
    saida = json.dumps(mascarar_registro_cliente(_registro(), cliente_pseudo=PSEUDO))
    for valor in (CUSTOMER_ID, CUSTOMER_UNIQUE_ID, "01310", "sao paulo"):
        assert valor not in saida


def test_registro_nao_e_alterado_no_lugar() -> None:
    registro = _registro()
    copia = dict(registro)
    mascarar_registro_cliente(registro, cliente_pseudo=PSEUDO)
    assert registro == copia


def test_valores_do_cliente_citados_no_texto_tambem_somem() -> None:
    registro = _registro(
        review_comment_message="Moro em São Paulo, CEP 01310, e meu id é " + CUSTOMER_ID
    )
    saida = mascarar_registro_cliente(registro, cliente_pseudo=PSEUDO)
    texto = saida["review_comment_message"]
    for valor in ("São Paulo", "01310", CUSTOMER_ID):
        assert valor not in texto
    assert texto.startswith("Moro em " + MASCARA)


def test_cep_com_zero_a_esquerda_perdido_em_inteiro_tambem_some() -> None:
    registro = _registro(
        customer_zip_code_prefix=1310, review_comment_message="Entrega no 01310 atrasou."
    )
    saida = mascarar_registro_cliente(registro, cliente_pseudo=PSEUDO)
    assert "01310" not in saida["review_comment_message"]


def test_registro_mascarado_de_novo_nao_muda() -> None:
    uma = mascarar_registro_cliente(_registro(), cliente_pseudo=PSEUDO)
    duas = mascarar_registro_cliente(uma)
    assert duas == uma


def test_sem_pseudonimo_o_campo_sai_mascarado() -> None:
    assert mascarar_registro_cliente(_registro())["cliente_pseudo"] == MASCARA


def test_pseudonimo_fora_do_formato_falha_sem_repetir_o_valor() -> None:
    with pytest.raises(ValueError, match="cliente_pseudo") as erro:
        mascarar_registro_cliente(_registro(), cliente_pseudo=CUSTOMER_UNIQUE_ID)
    assert CUSTOMER_UNIQUE_ID not in str(erro.value)


# -------------------------------------------------------------------- PII incompleta (11.6)


@pytest.mark.parametrize("campo", CAMPOS_PII_CLIENTE)
@pytest.mark.parametrize("estado", ["ausente", "nulo", "vazio"])
def test_pii_incompleta_mascara_tudo(campo: str, estado: str) -> None:
    registro = _registro()
    if estado == "ausente":
        del registro[campo]
    else:
        registro[campo] = None if estado == "nulo" else "  "
    assert pii_incompleta(registro)
    saida = mascarar_registro_cliente(registro, cliente_pseudo=PSEUDO)
    for c in CAMPOS_PII_CLIENTE:
        assert saida[c] == MASCARA
    assert saida["cliente_pseudo"] == MASCARA
    assert saida["review_comment_title"] == MASCARA
    assert saida["review_comment_message"] == MASCARA
    assert saida["order_id"] == ORDER_ID
    assert saida["review_score"] == 1


def test_pii_incompleta_mantem_texto_vazio_como_vazio() -> None:
    registro = _registro(customer_city=None, review_comment_title="", review_comment_message=None)
    saida = mascarar_registro_cliente(registro)
    assert saida["review_comment_title"] == ""
    assert saida["review_comment_message"] == ""


def test_pii_completa_nao_e_incompleta() -> None:
    assert not pii_incompleta(_registro())


# ----------------------------------------------------------------- identificadores (11.9)


@pytest.mark.parametrize(
    ("texto", "sobra"),
    [
        ("Escreva para maria.silva+loja@example.com hoje.", "example.com"),
        ("Meu e-mail: JOAO.TESTE@EXAMPLE.COM", "EXAMPLE"),
        ("manda no joao arroba example ponto com", "arroba"),
        ("manda no joao(at)example.com.br", "example"),
        ("CPF 000.123.456-00 do cliente.", "000.123"),
        ("CPF 00012345600 do cliente.", "000123"),
        ("cpf: 000 123 456 00", "000 123"),
        ("RG 12.345.678-9 e CNH 12345678900", "12.345"),
        ("CNPJ 00.000.000/0001-91 da loja.", "0001-91"),
        ("Ligue (11) 99999-1234 agora.", "99999"),
        ("Ligue +55 11 99999-1234 agora.", "99999"),
        ("Ligue 11 99999 1234 agora.", "99999"),
        ("Ligue 11999991234 agora.", "999991234"),
        ("Fale no 99999-1234 ou no 3333-4444.", "3333"),
        ("Whats " + _largos("01199999 1234".replace(" ", "")) + " agora.", _largos("9999")),
        ("CPF 000.\u200b123.456-00 do cliente.", "123.456"),
        ("CEP 01310-100.", "01310"),
        ("cep 01310100", "01310100"),
        ("Entregue na Rua das Flores, 123 ontem.", "Flores"),
        ("Entregue na Av. Paulista 1578 ontem.", "Paulista"),
        ("Moro na Rua Augusta, apto 45.", "Augusta"),
        ("moro na rua das flores", "flores"),
        ("meu apartamento 12 fica lá", "12"),
        ("Me siga em @fulana_teste ou em www.example.com/perfil.", "fulana_teste"),
        ("Veja https://example.com/perfil/123 aqui.", "example.com"),
        ("Cliente 9ef432eb625129730ab6c1bb1a2d0e55 reclamou.", CUSTOMER_ID),
        ("Protocolo 1234567890123 aberto.", "1234567890123"),
    ],
)
def test_remove_identificadores(texto: str, sobra: str) -> None:
    saida = mascarar_texto(texto)
    assert MASCARA in saida
    assert sobra not in saida
    assert categorias_de_pii(saida) == []


def test_cada_ocorrencia_vira_uma_mascara() -> None:
    saida = mascarar_texto("Email a@example.com, fone (11) 99999-1234 e CPF 000.123.456-00.")
    assert saida == f"Email {MASCARA}, fone {MASCARA} e CPF {MASCARA}."


# ---------------------------------------------------------------------------- nomes (11.9)


@pytest.mark.parametrize(
    ("texto", "nome"),
    [
        ("Meu nome é Ana Paula Exemplo, e ainda não recebi.", "Exemplo"),
        ("meu nome correto é Maria Fictícia Santos", "Fictícia"),
        ("meu nome não é Zildete, não estou entendendo", "Zildete"),
        ("me chamo joao carlos silva e comprei um relógio", "carlos"),
        ("Meu nome: Beltrano Teste", "Beltrano"),
        ("Produto chegou bem.\nAtenciosamente,\nCarla Ficticia", "Ficticia"),
        ("Gostei. Att, Fulano de Tal", "Fulano"),
        ("Olá Fulano, recebi o produto", "Fulano"),
        ("Obrigado Beltrano!", "Beltrano"),
        ("Obrigada Maria pela atenção", "Maria"),
        ("Dona Zefa Teste comprou", "Zefa"),
        ("Falei com o Sr. Beltrano ontem", "Beltrano"),
        ("O produto chegou Ana Exemplo 😀", "Exemplo"),
        ("Gostei da embalagem Bruno Teste ❤", "Teste"),
        ("Entrega ok. Diego Sintetico", "Sintetico"),
        ("Quem atendeu foi a maria, muito educada", "maria"),
        ("Falei com JOSÉ ontem", "JOSÉ"),
        ("Pedi para o Pedro Silva e ele não mandou", "Silva"),
        ("joao silva me ligou", "silva"),
        ("Maria da Silva reclamou", "Silva"),
        ("Fale com Ana-Maria hoje", "Ana"),
        ("Vendedor Santos nunca responde", "Santos"),
        ("Clara Santos reclamou da entrega", "Clara"),
        ("Atendimento da Rosa Silva foi ótimo", "Rosa"),
    ],
)
def test_remove_nome_de_pessoa(texto: str, nome: str) -> None:
    saida = mascarar_texto(texto)
    assert MASCARA in saida
    assert nome not in saida


def test_nome_no_meio_do_texto_preserva_o_resto() -> None:
    assert (
        mascarar_texto("O vendedor Carlos Exemplo mandou o produto errado.")
        == f"O vendedor {MASCARA} mandou o produto errado."
    )


def test_apresentacao_para_na_conjuncao() -> None:
    assert mascarar_texto("meu nome é João e comprei um relógio") == (
        f"meu nome é {MASCARA} e comprei um relógio"
    )


# -------------------------------------------------------- o que NÃO deve ser mascarado


@pytest.mark.parametrize(
    "texto",
    [
        "Produto chegou bem, recomendo.",
        "Meu pedido ainda não chegou e ninguém responde.",
        "O preço sugerido é R$ 1.234,50 para o produto.",
        "Atraso médio de 12 dias em 2018-08-29.",
        "Comprei 3 itens por R$ 89,90 e recebi 2.",
        "Modelo 2017-2018, pedido 123456789, 5 DIAS de atraso.",
        "Entrega em São Paulo, depois em Santa Catarina e São José dos Campos.",
        "A cor clara não combina. A cor Rosa é bonita. Chegou em Março.",
        "Obrigado pelo retorno! Lamentamos o ocorrido.",
        "Olá! Seu pedido está com a entrega prevista.",
        "Oi Tudo bem? Recebi o produto.",
        "Obrigada Olist, ótimo atendimento.",
        "Entrega pelos Correios. Procon foi acionado.",
        "meu nome está incorreto e não consigo corrigi-lo",
        "Na rua tem muita gente que reclamou do produto.",
        "Use o marcador <mascarado> no lugar do dado.",
    ],
)
def test_texto_comum_passa_sem_alteracao(texto: str) -> None:
    assert mascarar_texto(texto) == texto


def test_dados_sinteticos_de_mensagem_e_template_passam_sem_alteracao() -> None:
    bruto = yaml.safe_load((RAIZ / "config" / "sinteticos.yaml").read_text(encoding="utf-8"))
    textos = list(bruto["mensagem"]["textos"]) + [t["texto"] for t in bruto["templates"]]
    assert len(textos) >= 10
    for texto in textos:
        assert mascarar_texto(texto) == texto


# ---------------------------------------------------- order_id e cliente_pseudo (falso positivo)


def test_cliente_pseudo_no_texto_nao_e_mascarado() -> None:
    texto = f"Caso do cliente {PSEUDO} aberto."
    assert mascarar_texto(texto, pseudonimos=[PSEUDO]) == texto


def test_order_id_do_registro_nunca_e_tocado() -> None:
    order_id_com_digitos = "1234567890123456abcdef0123456789"
    saida = mascarar_registro_cliente(
        _registro(order_id=order_id_com_digitos), cliente_pseudo=PSEUDO
    )
    assert saida["order_id"] == order_id_com_digitos


def test_order_id_no_texto_so_fica_quando_o_chamador_pede() -> None:
    texto = f"Pedido {ORDER_ID} atrasou."
    assert mascarar_texto(texto) == f"Pedido {MASCARA} atrasou."
    assert mascarar_texto(texto, preservar=[ORDER_ID]) == texto


def test_order_id_com_longa_sequencia_de_digitos_preservado_inteiro() -> None:
    order_id = "1234567890123456abcdef0123456789"
    texto = f"Pedido {order_id} atrasou. Fone (11) 99999-1234."
    assert mascarar_texto(texto, preservar=[order_id]) == (
        f"Pedido {order_id} atrasou. Fone {MASCARA}."
    )


def test_pseudonimo_colado_a_pii_nao_impede_a_mascara_do_resto() -> None:
    saida = mascarar_texto(f"{PSEUDO} usou a@example.com", pseudonimos=[PSEUDO])
    assert saida == f"{PSEUDO} usou {MASCARA}"


# ---------------------------------------------------------------------------- propriedades


def test_mascarar_duas_vezes_da_o_mesmo_resultado() -> None:
    texto = (
        "Meu nome é Beltrano Teste, CPF 000.123.456-00, a@example.com, "
        "(11) 99999-1234, Rua das Flores 12. Obrigado Maria."
    )
    uma = mascarar_texto(texto)
    assert mascarar_texto(uma) == uma


def test_mesmo_texto_mesma_saida() -> None:
    texto = "Falei com Ana Exemplo no (11) 99999-1234."
    assert mascarar_texto(texto) == mascarar_texto(texto)


def test_texto_longo_nao_trava() -> None:
    texto = ("O produto chegou bem e eu gostei muito. " * 2000) + "Fone (11) 99999-1234."
    assert mascarar_texto(texto) == MASCARA  # acima do limite padrão: tudo mascarado (achado 1)
    assert mascarar_texto(texto, max_caracteres=100_000).endswith(f"Fone {MASCARA}.")


def test_mascara_nao_ecoa_o_texto_em_erro() -> None:
    with pytest.raises(ValueError, match="cliente_pseudo") as erro:
        mascarar_registro_cliente(_registro(), cliente_pseudo="joao@example.com")
    assert "joao" not in str(erro.value)
    assert "joao" not in repr(erro.value)


def test_campo_de_texto_com_tipo_inesperado_vira_mascara() -> None:
    saida = mascarar_registro_cliente(_registro(review_comment_message=12345))
    assert saida["review_comment_message"] == MASCARA


# ---------------------------------------------------------------------- padrões compartilhados


def test_guardrails_e_mascarador_usam_os_mesmos_padroes() -> None:
    assert categorias_de_pii is padroes_pii.categorias_de_pii
    assert {nome for nome, _ in padroes_pii.PADROES_PII} >= {
        "email",
        "cpf",
        "cnpj",
        "telefone",
        "cep",
        "endereco",
        "identificador",
        "numero_longo",
    }
