"""Validação de respostas contra os JSON Schemas de ``contratos/`` (sem rede)."""

from __future__ import annotations

import json
from functools import cache, lru_cache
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


@cache
def validador_de_esquema(arquivo: str) -> Draft202012Validator:
    """Validador de ``contratos/<arquivo>``, com os ``$ref`` entre contratos resolvidos."""
    doc = json.loads((RAIZ_CONTRATOS / arquivo).read_text(encoding="utf-8"))
    return Draft202012Validator(doc, registry=_registro())


def erros_de_esquema(arquivo: str, instancia: Any) -> list[str]:
    """Mensagens de violação de ``instancia`` contra ``contratos/<arquivo>`` (vazio se válida)."""
    return [e.message for e in validador_de_esquema(arquivo).iter_errors(instancia)]


BASE_COMPONENTES = "https://olist-amigao.example/contratos/_componente.json"


def erros_de_schema_openapi(contrato: dict[str, Any], schema: Any, instancia: Any) -> list[str]:
    """Violações de ``instancia`` contra um schema qualquer do OpenAPI (resposta, corpo, evento).

    O schema pode trazer ``$ref`` de arquivo (relativos a ``contratos/``) e ``$ref`` interno
    (``#/components/...``). Ganha o mesmo ``$id`` e os mesmos ``components`` de
    ``erros_de_componente``, então os dois tipos de referência resolvem.
    """
    raiz = {**schema, "$id": BASE_COMPONENTES, "components": contrato["components"]}
    validador = Draft202012Validator(raiz, registry=_registro())
    return [e.message for e in validador.iter_errors(instancia)]


def erros_de_componente(contrato: dict[str, Any], nome: str, instancia: Any) -> list[str]:
    """Violações de ``instancia`` contra ``components/schemas/<nome>`` do OpenAPI.

    Os ``$ref`` de arquivo do contrato são relativos a ``contratos/``, então o componente ganha
    um ``$id`` nessa pasta para o registro resolvê-los. ``components`` acompanha o componente para
    resolver os ``$ref`` internos (``#/components/schemas/...``).
    """
    return erros_de_schema_openapi(contrato, contrato["components"]["schemas"][nome], instancia)
