"""Score do Card de oportunidade do Mercado, de 0 a 1 (Req 16.6, 16.15), nos contratos.

O corpo do Card e o contrato do S3 usam a mesma semântica. Os exemplos inválidos que levavam
``score`` 7.42 passaram a 0.74 e continuam falhando pelo motivo original, não pelo score.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.fumaca import test_contratos as fumaca

RAIZ = Path(__file__).resolve().parents[2] / "contratos"
CORPO = "corpo_mercado_oportunidade"

# Exemplos inválidos que contêm um ``score`` e os erros originais (caminho, palavra-chave),
# registrados antes da troca de 7.42 por 0.74. Nenhum é do ``score``.
MOTIVO_ESPERADO: dict[str, set[tuple[tuple[str, ...], str]]] = {
    "corpo_mercado_oportunidade__posicao_6": {(("posicao_ranking",), "maximum")},
    "corpo_mercado_oportunidade__quatro_bullets": {(("texto", "bullets"), "maxItems")},
    "corpo_mercado_oportunidade__concentracao_fora_de_0_a_1": {
        (("metricas", "concentracao_top10"), "maximum")
    },
    "corpo_mercado_oportunidade__campo_de_preco_do_seller": {((), "additionalProperties")},
    "card__estado_de_outro_tipo": {(("corpo", "status"), "enum"), (("estado",), "enum")},
    "card__acao_fora_do_estado": {
        (("acoes_permitidas", "0"), "enum"),
        (("acoes_permitidas", "1"), "enum"),
        (("acoes_permitidas", "2"), "enum"),
    },
    "erro__card_atual_fora_de_conflito": {(("detalhes", "0"), "not")},
}


def _validador(nome: str) -> Any:
    alvo = next(p for p in fumaca.ARQUIVOS_SCHEMA if p.stem == nome)
    return fumaca._validador({"$ref": fumaca.DOCS[alvo]["$id"]})


def _erros(erros: list[Any]) -> set[tuple[tuple[str, ...], str]]:
    achados: set[tuple[tuple[str, ...], str]] = set()

    def descer(erro: Any) -> None:
        achados.add((tuple(str(p) for p in erro.absolute_path), erro.validator))
        for filho in erro.context or ():
            descer(filho)

    for erro in erros:
        descer(erro)
    return achados


def test_corpo_do_card_limita_o_score_a_0_1() -> None:
    schema = json.loads((RAIZ / "esquema_card" / f"{CORPO}.json").read_text("utf-8"))
    assert schema["properties"]["score"]["minimum"] == 0
    assert schema["properties"]["score"]["maximum"] == 1
    exemplo = schema["examples"][0]
    validador = _validador(CORPO)
    assert not list(validador.iter_errors(exemplo))
    for valido in (0, 0.74, 1):
        assert not list(validador.iter_errors({**exemplo, "score": valido}))
    for invalido in (7.42, 1.01, -0.01):
        erros = list(validador.iter_errors({**exemplo, "score": invalido}))
        assert [tuple(e.absolute_path) for e in erros] == [("score",)]


def test_nenhum_exemplo_do_contrato_usa_score_fora_de_0_a_1() -> None:
    texto = "".join(p.read_text("utf-8") for p in RAIZ.rglob("*.json"))
    assert '"score": 7.42' not in texto


@pytest.mark.parametrize("caso", sorted(MOTIVO_ESPERADO))
def test_exemplo_invalido_falha_pelo_motivo_original_e_nao_pelo_score(caso: str) -> None:
    exemplo = json.loads((RAIZ / "_exemplos_invalidos" / f"{caso}.json").read_text("utf-8"))
    assert '"score": 0.74' in json.dumps(exemplo, ensure_ascii=False)
    erros = _erros(list(_validador(caso.split("__")[0]).iter_errors(exemplo)))
    assert erros == MOTIVO_ESPERADO[caso]
