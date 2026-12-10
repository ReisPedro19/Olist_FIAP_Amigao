"""Achados da revisão de segurança da Sprint 2, parte 1 (docs/revisoes/seguranca-sprint-2.md).

Cada teste demonstra um achado com ``xfail(strict=True)``. Quando o dono corrigir o código, o teste
passa, o ``strict`` o reprova e quem corrigiu remove a marca ``xfail``.
"""

from __future__ import annotations

import time

import pytest

from olist.agentes.comum.mascarador_pii import mascarar_registro_cliente, mascarar_texto

_ID = "a1b2c3d4" * 4


@pytest.mark.xfail(
    strict=True,
    reason="Achado 1 (alta): mascarar_texto tem custo quadrático e não limita o tamanho do texto",
)
def test_achado_1_texto_longo_nao_trava_o_mascarador() -> None:
    texto = "a." * 6000  # 12 mil caracteres: o tempo medido foi de ~2 s e cresce com o quadrado
    inicio = time.perf_counter()
    mascarar_texto(texto)
    assert time.perf_counter() - inicio < 0.5


@pytest.mark.xfail(
    strict=True,
    reason="Achado 2 (média): preservar aceita o customer_id e o devolve em claro no texto",
)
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


@pytest.mark.xfail(
    strict=True,
    reason="Achado 3 (média): qualquer 32 hexadecimais depois de 'cp1_' é tratado como pseudônimo",
)
def test_achado_3_customer_id_com_prefixo_cp1_nao_passa() -> None:
    assert _ID not in mascarar_texto(f"cp1_{_ID}")
    assert _ID not in mascarar_texto(f"xcp1_{_ID}")
