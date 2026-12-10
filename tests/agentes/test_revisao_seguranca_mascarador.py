"""Achados da revisão de segurança da Sprint 2, parte 1 (docs/revisoes/seguranca-sprint-2.md).

Os testes dos achados 1 a 3 eram ``xfail(strict=True)`` e agora são regressão. Os dos achados 5 a 8
foram acrescentados na correção.
"""

from __future__ import annotations

import time

import pytest

from olist.agentes.comum.mascarador_pii import mascarar_registro_cliente, mascarar_texto

_ID = "a1b2c3d4" * 4


def test_achado_1_texto_longo_nao_trava_o_mascarador() -> None:
    texto = "a." * 2400  # 4,8 mil caracteres, abaixo do limite: tem de varrer rápido
    inicio = time.perf_counter()
    mascarar_texto(texto)
    assert time.perf_counter() - inicio < 0.5


def test_achado_2_preservar_nao_pode_proteger_valor_de_campo_pii() -> None:
    registro = {
        "order_id": "f" * 32,
        "customer_id": _ID,
        "customer_unique_id": "9" * 32,
        "customer_zip_code_prefix": "01310",
        "customer_city": "campinas",
        "review_comment_message": f"codigo {_ID} veio errado",
    }
    saida = mascarar_registro_cliente(registro, preservar=[_ID])
    assert _ID not in saida["review_comment_message"]


def test_achado_3_customer_id_com_prefixo_cp1_nao_passa() -> None:
    assert _ID not in mascarar_texto(f"cp1_{_ID}")
    assert _ID not in mascarar_texto(f"xcp1_{_ID}")


def test_achado_1_texto_acima_do_limite_vira_mascara_sem_varrer() -> None:
    inicio = time.perf_counter()
    assert mascarar_texto("a." * 8000) == "<mascarado>"
    assert mascarar_texto("a" * 101, max_caracteres=100) == "<mascarado>"
    assert mascarar_texto("a" * 100, max_caracteres=100) == "a" * 100
    assert time.perf_counter() - inicio < 0.5


@pytest.mark.parametrize("unidade", ["a.", "a ", "A ", "1 ", ". ", "a@", "@a", "rua ", "a-", "9 "])
def test_achado_1_entradas_patologicas_no_limite_sao_rapidas(unidade: str) -> None:
    texto = (unidade * 5000)[:5000]
    inicio = time.perf_counter()
    mascarar_texto(texto)
    assert time.perf_counter() - inicio < 1.0


def test_achado_1_limite_vale_no_registro() -> None:
    registro = {
        "customer_id": _ID,
        "customer_unique_id": "9" * 32,
        "customer_zip_code_prefix": "01310",
        "customer_city": "campinas",
        "review_comment_message": "ok " * 3000,
    }
    saida = mascarar_registro_cliente(registro)
    assert saida["review_comment_message"] == "<mascarado>"
    assert mascarar_registro_cliente(registro, max_caracteres=10_000)["review_comment_message"]


def test_achado_2_preservar_exige_32_hexadecimais() -> None:
    saida = mascarar_texto("fale com joao@x.com", preservar=["joao@x.com"])
    assert "joao@x.com" not in saida


def test_achado_3_pseudonimo_so_fica_se_o_chamador_passa() -> None:
    pseudo = "cp1_" + "ab12cd34" * 4
    assert mascarar_texto(f"cliente {pseudo}", pseudonimos=[pseudo]) == f"cliente {pseudo}"
    assert pseudo not in mascarar_texto(f"cliente {pseudo}")
    assert "ab12cd34" not in mascarar_texto(f"cliente {pseudo}")
    # pseudônimo passado cujo hexadecimal é um customer_id: não é protegido
    assert _ID not in mascarar_texto(f"cp1_{_ID}", pseudonimos=[f"cp1_{_ID}"], valores_pii=[_ID])


@pytest.mark.parametrize(
    "texto",
    ["cep: 01.310-100", "cep 01310 100", "CEP 01310100", "entregue em 01310100 ontem", "01310-100"],
)
def test_achado_5_cep_completo_em_varias_formas(texto: str) -> None:
    saida = mascarar_texto(texto)
    assert "310" not in saida and "100" not in saida


def test_achado_6_largura_total_e_normalizada() -> None:
    assert "gmail" not in mascarar_texto(
        "escreva para " + "joao@gmail.com".translate({c: c + 0xFEE0 for c in range(0x21, 0x7F)})
    )


@pytest.mark.parametrize(
    "texto",
    [
        "joao.silva @ gmail . com",
        "joao.silva@gmail . com",
        "joão (arroba) gmail.com",
        "joao arroba gmail ponto com",
    ],
)
def test_achado_7_email_com_espacos_ou_por_extenso(texto: str) -> None:
    saida = mascarar_texto(texto)
    assert "gmail" not in saida and "silva" not in saida and "joao" not in saida.lower()


@pytest.mark.parametrize(
    "texto", ["fone: 33334444", "tel 33334444", "whats 999998888", "cel:988887777"]
)
def test_achado_8_telefone_sem_separador_depois_de_rotulo(texto: str) -> None:
    assert not any(c.isdigit() for c in mascarar_texto(texto))


def test_texto_comum_com_numeros_curtos_nao_e_mascarado() -> None:
    for texto in ["Comprei 2 unidades por 150,90 e chegou em 12 dias.", "Nota 10, produto 123456"]:
        assert mascarar_texto(texto) == texto


# Achado 43: invisível fora de Cf, CEP e telefone com pontos sem rótulo, id escrito como UUID.
@pytest.mark.parametrize(
    "texto",
    [
        "123.456.789\u034f-09",
        "(11) 9999\u034f9-8888",
        "cpf 123.456.789\u2800-09",
        "01.310.100",
        "meu cep 01.310.100 ok",
        "11.99999.8888",
        "ligue 11.9999.8888",
        "joao@gma\u034fil.com",
        "joao@gmail\u2800.com",
    ],
)
def test_achado_43_invisivel_fora_de_cf_ponto_e_sem_rotulo(texto: str) -> None:
    saida = mascarar_texto(texto)
    assert not any(c.isdigit() for c in saida)
    assert "gma" not in saida and "gmail" not in saida


def test_achado_43_customer_id_como_uuid_e_mascarado_inteiro() -> None:
    uuid = "a1b2c3d4-e5f6-a7b8-c9d0-e1f2a3b4c5d6"
    saida = mascarar_texto(f"meu id é {uuid} e pronto")
    assert saida == "meu id é <mascarado> e pronto"
    assert mascarar_texto(f"id {uuid.upper()}") == "id <mascarado>"
    com_invisivel = uuid.replace("-", "\u2800-")
    assert mascarar_texto(f"id {com_invisivel}") == "id <mascarado>"
