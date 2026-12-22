"""Issue #314: e-mail disfarçado, celular com o 9 separado e hexadecimal maior que 32.

Achados M-B, B-1 e "baixa" da revisão do seguranca-lgpd.
"""

from __future__ import annotations

import pytest

from olist.agentes.comum.mascarador_pii import MASCARA, mascarar_registro_cliente, mascarar_texto
from olist.observabilidade.padroes_pii import categorias_de_pii

_ORDER_ID = "a1b2c3d4" * 4
_PSEUDO = "cp1_" + "0123abcd" * 4


@pytest.mark.parametrize(
    "texto",
    [
        "ana.silva (at) exemplo (dot) com",
        "ana.silva [at] exemplo [dot] com",
        "ana . silva @ exemplo . com",
        "ana.silva arroba exemplo ponto com",
        "ana silva@exemplo . com . br",
        "joao_99 (AT) loja (DOT) com (DOT) br",
        "ana ponto silva arroba exemplo ponto com",
    ],
)
def test_email_disfarcado_e_mascarado_por_inteiro(texto: str) -> None:
    assert mascarar_texto(texto) == MASCARA
    assert mascarar_texto(f"Escreva para {texto} hoje") == f"Escreva para {MASCARA} hoje"


@pytest.mark.parametrize(
    "texto",
    [
        "ana.silva (arroba) exemplo (ponto) com",
        "ana.silva(arroba)exemplo(ponto)com",
        "ana.silva {at} exemplo {dot} com",
        "ana.silva [at] exemplo [.] com",
        "ana.silva (at) exemplo (.) com",
        "ana.silva {at} exemplo [ dot ] com . br",
        "ana.silva @ exemplo dot com",
        "ana.silva arroba exemplo dot com",
        "ana dot silva @ exemplo dot com dot br",
        "ana.silva-at-exemplo-dot-com",
        "ana.silva\n@\nexemplo\n.\ncom",
        "ana.silva\narroba\nexemplo\nponto\ncom",
        "ana.silva\u00a0@\u00a0exemplo\u00a0ponto\u00a0com",
        "ANA.SILVA (ARROBA) EXEMPLO (PONTO) COM",
    ],
)
def test_variantes_restantes_de_email_disfarcado(texto: str) -> None:
    assert mascarar_texto(texto) == MASCARA
    assert "email" in categorias_de_pii(texto)
    saida = mascarar_texto(f"Escreva para {texto} hoje")
    assert "exemplo" not in saida.casefold()
    assert saida.startswith("Escreva para ")


@pytest.mark.parametrize(
    "texto",
    [
        "Chegou at the door, tudo dot ok com a loja.",
        "O ponto dot com da loja at home ficou bom.",
        "Eu disse at exemplo dot com no aviso.",
        "loja at exemplo dot com",
        "Fui no ponto (ponto) final do jogo.",
        "linha um\nponto final\ndot com\nat home",
        "Nota (at) 5 e [dot] 3 no total.",
    ],
)
def test_at_e_dot_em_texto_comum_nao_sao_email(texto: str) -> None:
    assert mascarar_texto(texto) == texto
    assert "email" not in categorias_de_pii(texto)


@pytest.mark.parametrize(
    "texto",
    [
        "9  1234  5678",
        "9\u00a01234\u00a05678",
        "11 9  1234 5678",
        "11  91234  5678",
        "91234  5678",
        "91234\u00a05678",
        "11.91234..5678",
    ],
)
def test_telefone_com_dois_separadores_ou_nbsp(texto: str) -> None:
    assert "telefone" in categorias_de_pii(texto) or "cpf" in categorias_de_pii(texto)
    saida = mascarar_texto(f"ligue {texto} hoje")
    assert "5678" not in saida
    assert "1234" not in saida


def test_email_disfarcado_adversarial_nao_tem_backtracking_exponencial() -> None:
    import time

    entradas = [
        "a" * 5000 + " (at) " * 50,
        "a " * 3000,
        "a.b" * 2000 + " dot " * 100,
        "\n" * 5000 + "@" + "\n" * 5000,
        "ana@" + "x. " * 3000,
        " dot " * 3000 + "@",
        "9 " * 3000,
    ]
    inicio = time.perf_counter()
    for e in entradas:
        mascarar_texto(e, max_caracteres=20000)
        categorias_de_pii(e)
    assert time.perf_counter() - inicio < 5


def test_email_disfarcado_nao_reescreve_o_resto_do_texto() -> None:
    saida = mascarar_texto("Chegou atrasado. Contato: ana.silva (at) exemplo (dot) com. Obrigado")
    assert "(at)" not in saida
    assert "exemplo" not in saida
    assert saida.startswith("Chegou atrasado. Contato: ")


@pytest.mark.parametrize(
    "texto",
    [
        "O ponto de venda fechou antes das 18h.",
        "Troquei a arroba do teclado e o ponto final.",
        "Fui no ponto de ônibus e comprei por R$ 89,90.",
        "Use arroba e ponto para escrever o endereço.",
        "Use (arroba) e (ponto) para escrever.",
        "Chegou em 3 dias, nota 5, 12/03/2018 às 14:30.",
    ],
)
def test_arroba_e_ponto_em_outro_sentido_nao_sao_email(texto: str) -> None:
    assert mascarar_texto(texto) == texto


def test_email_disfarcado_e_idempotente() -> None:
    uma_vez = mascarar_texto("fale com ana.silva (at) exemplo (dot) com agora")
    assert mascarar_texto(uma_vez) == uma_vez


def test_email_disfarcado_preserva_order_id_e_pseudonimo() -> None:
    saida = mascarar_texto(
        f"pedido {_ORDER_ID} de {_PSEUDO}: ana.silva [at] exemplo [dot] com",
        preservar=[_ORDER_ID],
        pseudonimos=[_PSEUDO],
    )
    assert _ORDER_ID in saida
    assert _PSEUDO in saida
    assert "exemplo" not in saida


def test_email_disfarcado_no_registro_de_cliente() -> None:
    registro = {
        "order_id": _ORDER_ID,
        "customer_id": "c" * 32,
        "customer_unique_id": "d" * 32,
        "customer_zip_code_prefix": "01310",
        "customer_city": "campinas",
        "review_comment_message": "meu contato ana.silva (at) exemplo (dot) com",
    }
    saida = mascarar_registro_cliente(registro, cliente_pseudo=_PSEUDO, preservar=[_ORDER_ID])
    assert "exemplo" not in saida["review_comment_message"]
    assert saida["order_id"] == _ORDER_ID


@pytest.mark.parametrize(
    "texto",
    [
        "9 1234 5678",
        "9-1234-5678",
        "9.1234.5678",
        "ligue 9 1234 5678 agora",
    ],
)
def test_celular_com_o_9_separado_e_pii(texto: str) -> None:
    assert "telefone" in categorias_de_pii(texto)
    saida = mascarar_texto(texto)
    assert "1234" not in saida
    assert "5678" not in saida


@pytest.mark.parametrize(
    "texto",
    [
        "paguei R$ 9 1234,50 no pedido",
        "Entrega em 9 dias, nota 5.",
        "Comprei 9 itens por 1234 reais",
        "Chegou em 2018-09-12 às 09:30",
        "Total R$ 1.234,56 e 9,5 de nota",
    ],
)
def test_valores_datas_horarios_e_contagens_nao_sao_pii(texto: str) -> None:
    assert categorias_de_pii(texto) == []
    assert mascarar_texto(texto) == texto


@pytest.mark.parametrize("sufixo", ["ab", "abcd1234", "0" * 32])
def test_hex_com_mais_de_32_caracteres_e_identificador(sufixo: str) -> None:
    longo = _ORDER_ID + sufixo
    assert "identificador" in categorias_de_pii(f"codigo {longo}")
    saida = mascarar_texto(f"codigo {longo} veio", preservar=[_ORDER_ID])
    assert _ORDER_ID not in saida
    assert saida == f"codigo {MASCARA} veio"


def test_order_id_exato_continua_preservado() -> None:
    saida = mascarar_texto(f"pedido {_ORDER_ID} atrasou", preservar=[_ORDER_ID])
    assert saida == f"pedido {_ORDER_ID} atrasou"


def test_hex_curto_nao_e_identificador() -> None:
    assert categorias_de_pii("codigo abcdef12 e 0123abcd4567ef89") == []
