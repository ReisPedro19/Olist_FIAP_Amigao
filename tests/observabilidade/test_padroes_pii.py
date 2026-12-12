"""Padrões de PII com custo linear no tamanho do texto (achado 35; mesma causa do achado 1).
Os quantificadores são limitados, então um texto de 32 mil caracteres não leva segundos. O limite de
tempo é folgado de propósito (a medição fica em torno de 0,1 s), só para pegar a volta do custo
quadrático, que levava cerca de 10 s.
"""

from __future__ import annotations

import time

import pytest

from olist.observabilidade.padroes_pii import categorias_de_pii

TAMANHO = 32_000
ENTRADAS = {
    "frases": "a." * (TAMANHO // 2),
    "letras_e_arroba": "x" * TAMANHO + "@",
    "dominio_longo": "a@" + "b." * (TAMANHO // 2),
    "digitos": "1" * TAMANHO,
    "espacos_depois_de_rua": "rua" + " " * TAMANHO,
    "palavras": "rua das flores " * (TAMANHO // 15),
}


@pytest.mark.parametrize("nome", list(ENTRADAS))
def test_texto_grande_e_analisado_em_tempo_limitado(nome: str) -> None:
    inicio = time.perf_counter()
    categorias_de_pii(ENTRADAS[nome])
    assert time.perf_counter() - inicio < 2.0


@pytest.mark.parametrize(
    ("texto", "categoria"),
    [
        ("fale com ana.silva+x@exemplo.com.br hoje", "email"),
        ("moro na Rua  das Flores, nº 123", "endereco"),
        ("protocolo 123456789012345678901234567890", "numero_longo"),
    ],
)
def test_padroes_limitados_continuam_detectando(texto: str, categoria: str) -> None:
    assert categoria in categorias_de_pii(texto)
