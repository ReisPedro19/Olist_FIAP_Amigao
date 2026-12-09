"""Validação de respostas contra os JSON Schemas de ``contratos/`` (sem rede)."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

RAIZ_CONTRATOS = Path(__file__).resolve().parents[2] / "contratos"


@lru_cache(maxsize=1)
def _registro() -> Registry[Any]:
    registro: Registry[Any] = Registry()
    for arquivo in RAIZ_CONTRATOS.rglob("*.json"):
        if "_exemplos_invalidos" in arquivo.parts:
            continue
        doc = json.loads(arquivo.read_text(encoding="utf-8"))
        registro = registro.with_resource(
            doc["$id"], Resource.from_contents(doc, default_specification=DRAFT202012)
        )
    return registro


def erros_de_esquema(arquivo: str, instancia: Any) -> list[str]:
    """Mensagens de violação de ``instancia`` contra ``contratos/<arquivo>`` (vazio se válida)."""
    doc = json.loads((RAIZ_CONTRATOS / arquivo).read_text(encoding="utf-8"))
    validador = Draft202012Validator(doc, registry=_registro())
    return [e.message for e in validador.iter_errors(instancia)]
