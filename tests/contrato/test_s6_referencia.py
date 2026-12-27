"""Fixture de referência do S6 Validador_Mensagem para a API simulada do Painel (tarefa 20.5).

A fixture `tests/frontend/s6.referencia.json` guarda `texto, oferta -> checks` calculado por
`revalidar_texto_editado` do back-end, com a mesma configuração da raiz de composição. O teste em
JS (`reativacao.test.js`) confere que `revisarMensagemReativacao` da API simulada devolve os mesmos
checks, sem rodar Python no `npm test`. Este teste detecta divergência futura: se o S6 mudar, a
fixture deixa de bater e precisa ser regenerada.

Regenerar: `$env:OLIST_REGENERAR_FIXTURE='1'; pytest tests/contrato/test_s6_referencia.py`.
"""

from __future__ import annotations

import itertools
import json
import os
from pathlib import Path
from typing import Any

from olist.agentes.reativacao.s6_validador import revalidar_texto_editado
from olist.composicao.acoes import montar_config_validador_mensagem
from olist.composicao.reviews import montar_sinteticos

FIXTURE = Path(__file__).resolve().parents[1] / "frontend" / "s6.referencia.json"
CONFIG = montar_config_validador_mensagem(montar_sinteticos().termos)

#: Ofertas do Card de exemplo do protótipo (cupom de 10% com piso 10 e teto 50) e de cross-sell.
OFERTAS: dict[str, dict[str, Any]] = {
    "cupom": {
        "tipo": "cupom",
        "categoria_sugerida": None,
        "coocorrencia_n": 0,
        "cupom": {"valor_pct": 10, "piso": 10.0, "teto": 50.0},
        "motivo": None,
    },
    "cross_sell": {
        "tipo": "cross_sell",
        "categoria_sugerida": "cama_mesa_banho",
        "coocorrencia_n": 12,
        "cupom": None,
        "motivo": None,
    },
}
CUPOM = (
    "Olá, tudo bem? Para a sua próxima compra de relógios e presentes, você pode usar um cupom "
    "de 10% de desconto. Fique à vontade para usar quando quiser."
)
CROSS = (
    "Olá, tudo bem? Separamos opções de cama, mesa e banho que combinam com a sua última compra. "
    "Fique à vontade para conhecer quando quiser."
)
_MANUAIS: tuple[tuple[str, str], ...] = (
    ("cupom", CUPOM),
    ("cupom", ""),
    ("cupom", "   "),
    ("cupom", "a" * 300),
    ("cupom", "a" * 301),
    ("cupom", "Olá. " + "é" * 296),
    ("cupom", "Olá! " + CUPOM[5:]),
    ("cupom", "Olá!! " + CUPOM[5:]),
    ("cupom", "OLÁ, tudo bem? " + CUPOM[15:]),
    ("cupom", CUPOM + " 😀"),
    ("cupom", CUPOM.replace("10%", "20%")),
    ("cupom", CUPOM.replace("10%", "60%")),
    ("cupom", CUPOM.replace("10%", "10,5%")),
    ("cupom", CUPOM.replace("10%", "dez por cento")),
    ("cupom", CUPOM.replace("10%", "<falta_cupom>")),
    ("cupom", CUPOM.replace("10%", "{cupom}")),
    ("cupom", "Olá, tudo bem? Fique à vontade para voltar quando quiser."),
    ("cross_sell", CROSS),
    ("cross_sell", CUPOM),
    ("cross_sell", CROSS + " Use o cupom de desconto."),
    ("cross_sell", CROSS.replace("cama, mesa e banho", "<falta_categoria>")),
)
#: Frases somadas ao fim da mensagem de cupom: cada uma exercita um check (ou nenhum).
_COMPLEMENTOS: tuple[str, ...] = (
    "",
    "Fale comigo em ana@exemplo.com.",
    "Meu telefone é (11) 98765-4321.",
    "Ligue para a loja.",
    "Acesse www.minhaloja.com.br.",
    "Clique no link abaixo.",
    "Veja em minhaloja.net/promo.",
    "Informe o seu CPF para continuar.",
    "Qual é o seu e-mail?",
    "Melhor preço do mercado.",
    "Garantimos a entrega.",
    "Você vai voltar a comprar com a gente.",
    "Aproveite hoje.",
    "Só até sexta.",
    "Você vai economizar.",
    "Frete grátis na compra.",
    "Ganhe um brinde.",
    "Compre 2 unidades.",
    "Cupom acumulativo.",
    "Mais um cupom de 10% também.",
    "Esperamos ver você de novo.",
    "Seu cliente_pseudo está aqui.",
    "Rua das Flores, 123.",
    "Obrigado pela preferência.",
    "Até logo.",
    "Com carinho, da equipe.",
)
_ABERTURAS: tuple[str, ...] = ("Olá, tudo bem?", "Oi.", "Olá!", "PROMOÇÃO.")


def casos() -> list[tuple[str, str]]:
    """Ofertas e textos de referência determinísticos: manuais e combinações."""
    combinados = [("cupom", f"{CUPOM} {c}".strip()) for c in _COMPLEMENTOS] + [
        ("cupom", f"{a} {CUPOM[15:]} {c}".strip())
        for a, c in itertools.product(_ABERTURAS, _COMPLEMENTOS[:6])
    ]
    return list(dict.fromkeys([*_MANUAIS, *combinados]))


def tabela() -> list[dict[str, object]]:
    return [
        {
            "oferta": oferta,
            "texto": texto,
            "checks": list(
                revalidar_texto_editado(texto, {"oferta": OFERTAS[oferta]}, CONFIG).checks
            ),
        }
        for oferta, texto in casos()
    ]


def test_fixture_do_s6_igual_ao_backend() -> None:
    """Req 19.8, 19.9, 43.4, 43.10; R-13: a fixture usada pela API simulada é igual ao S6."""
    if os.environ.get("OLIST_REGENERAR_FIXTURE") == "1":
        FIXTURE.write_text(
            json.dumps({"ofertas": OFERTAS, "casos": tabela()}, ensure_ascii=False, indent=0)
            + "\n",
            encoding="utf-8",
            newline="\n",
        )
    gravada = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert gravada == {"ofertas": OFERTAS, "casos": tabela()}
    assert {c for caso in gravada["casos"] for c in caso["checks"]} >= {
        "excede_300",
        "acima_do_teto",
        "pii",
        "url_nao_autorizada",
        "variavel_ausente",
        "cupom_divergente",
        "promessa_proibida",
        "termo_proibido",
        "formato_proibido",
        "mensagem_vazia",
    }
