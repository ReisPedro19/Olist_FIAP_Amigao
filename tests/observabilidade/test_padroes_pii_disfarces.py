"""PII disfarçada que passava pelos padrões compartilhados (revisão de segurança da tarefa 16.3).

Cobre e-mail com ``[at]``, ``(at)``, ``arroba``, ``[dot]``, ``ponto`` e espaços, telefone com
pontos ou sem DDD, CPF, CEP e telefone com separadores entre dígitos e ``cp1_`` curto. Também
garante que valor monetário, data e texto comum não viram PII. Telefone por extenso fica fora.
"""

from __future__ import annotations

import pytest

from olist.agentes.reviews import s7_validador as s7
from olist.llm.gateway import ConfigGuardrails, validar_texto
from olist.observabilidade.padroes_pii import categorias_de_pii, limpar_para_comparar

BYPASSES: dict[str, str] = {
    "joao [at] gmail.com": "email",
    "joao(at)gmail.com": "email",
    "joao@gmail[dot]com": "email",
    "joao arroba gmail ponto com": "email",
    "joao @ gmail . com": "email",
    "11.91234.5678": "telefone",
    "91234-5678": "telefone",
    "123 456 789 09": "cpf",
    "CEP 01310100": "cep",
    "01310 100": "cep",
    "cp1_abcd1234": "identificador",
    "CP1_ABCD1234": "identificador",
}


@pytest.mark.parametrize(("trecho", "categoria"), list(BYPASSES.items()))
def test_forma_disfarcada_e_detectada(trecho: str, categoria: str) -> None:
    texto = f"Olá, fale com a gente pelo contato {trecho} quando puder."
    assert categoria in categorias_de_pii(limpar_para_comparar(texto))


@pytest.mark.parametrize("trecho", list(BYPASSES))
def test_forma_disfarcada_reprova_no_guardrail_e_no_s7(trecho: str) -> None:
    texto = f"Olá, fale com a gente pelo contato {trecho} quando puder."
    falhas = validar_texto(texto, None, ConfigGuardrails(emojis_permitidos=True), campo="resposta")
    assert any(f.regra == "pii" for f in falhas.falhas)
    assert s7.CHECK_VAZAMENTO_PII in s7.revalidar_texto_editado(texto).checks


@pytest.mark.parametrize(
    "texto",
    [
        "O valor ficou em R$ 1.234,50 no total.",
        "Foram R$ 12.345,67 em vendas.",
        "O pedido foi feito em 20/08/2018 e entregue em 02/09/2018.",
        "Entre 2017-2018 e 2018 2019 houve queda.",
        "A data é 2018-08-20 e o prazo, 2 dias.",
        "O preço alvo é 89,90 e o frete 1234.5.",
        "O ponto de venda fica longe e a nota foi 4 ou 5.",
        "Escreva (at) quando precisar e ponto final.",
        "Chegou em 3 dias, 12 de 15 itens.",
        "O pedido " + "0123456789abcdef0123456789abcdef"[:8] + " foi entregue.",
    ],
)
def test_texto_comum_nao_vira_pii(texto: str) -> None:
    assert categorias_de_pii(limpar_para_comparar(texto)) == []


def test_ponto_por_extenso_so_vale_com_arroba() -> None:
    assert categorias_de_pii("o ponto de venda, não o ponto de entrega") == []
    assert "email" in categorias_de_pii("ana arroba loja ponto com ponto br")


def test_custo_continua_linear_nas_entradas_disfarçadas() -> None:
    import time

    entradas = [
        "a [at] " * 4000,
        "x" * 32_000 + " arroba ",
        "a@b" + " . b" * 8000,
        "1 " * 16_000,
        "1.2" * 10_000,
    ]
    for entrada in entradas:
        inicio = time.perf_counter()
        categorias_de_pii(entrada)
        assert time.perf_counter() - inicio < 2.0
