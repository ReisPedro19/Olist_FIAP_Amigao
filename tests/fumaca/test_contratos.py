"""Fumaça dos contratos (tarefa 3.6; Req 26.3, 46.10).

Verifica, sem rede e sem credenciais, que:
- todo JSON Schema de ``contratos/`` é draft 2020-12, tem ``$id`` único e compila;
- todo ``$ref`` resolve no ``referencing.Registry`` montado por ``$id``;
- todo item de ``examples`` valida contra o seu schema;
- todo arquivo de ``contratos/_exemplos_invalidos/`` (``<schema>__<caso>.json``) é rejeitado;
- ``contratos/openapi.yaml`` é um OpenAPI 3.1 válido, com ``$ref`` de arquivo resolvíveis e
  ``operationId`` únicos.

Não cobre Properties. Nenhum teste lê a data atual.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from jsonschema import Draft202012Validator
from openapi_spec_validator import validate as validar_openapi
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

RAIZ = Path(__file__).resolve().parents[2] / "contratos"
INVALIDOS = RAIZ / "_exemplos_invalidos"
OPENAPI = RAIZ / "openapi.yaml"
DRAFT_2020_12 = "https://json-schema.org/draft/2020-12/schema"
METODOS_HTTP = ("get", "put", "post", "delete", "options", "head", "patch", "trace")


def _carregar(caminho: Path) -> Any:
    return json.loads(caminho.read_text(encoding="utf-8"))


def _rel(caminho: Path) -> str:
    return caminho.relative_to(RAIZ).as_posix()


ARQUIVOS_SCHEMA = sorted(p for p in RAIZ.rglob("*.json") if INVALIDOS not in p.parents)
DOCS: dict[Path, Any] = {p: _carregar(p) for p in ARQUIVOS_SCHEMA}
ARQUIVOS_INVALIDOS = sorted(INVALIDOS.glob("*.json"))
IDS_SCHEMA = [_rel(p) for p in ARQUIVOS_SCHEMA]


def _registro() -> Registry[Any]:
    registro: Registry[Any] = Registry()
    for doc in DOCS.values():
        registro = registro.with_resource(
            doc["$id"], Resource.from_contents(doc, default_specification=DRAFT202012)
        )
    return registro


REGISTRO = _registro()


def _percorrer(no: Any, ponteiro: str = "") -> Iterator[tuple[str, Any]]:
    """Gera ``(ponteiro JSON, nó)`` para todo dict e lista do documento."""
    yield ponteiro, no
    if isinstance(no, dict):
        for chave, valor in no.items():
            sub = ponteiro + "/" + str(chave).replace("~", "~0").replace("/", "~1")
            yield from _percorrer(valor, sub)
    elif isinstance(no, list):
        for i, valor in enumerate(no):
            yield from _percorrer(valor, f"{ponteiro}/{i}")


def _refs(doc: Any) -> list[str]:
    return [
        no["$ref"]
        for _, no in _percorrer(doc)
        if isinstance(no, dict) and isinstance(no.get("$ref"), str)
    ]


def _validador(schema: Any) -> Draft202012Validator:
    return Draft202012Validator(
        schema, registry=REGISTRO, format_checker=Draft202012Validator.FORMAT_CHECKER
    )


def test_descoberta_encontrou_contratos() -> None:
    assert ARQUIVOS_SCHEMA, "nenhum JSON Schema encontrado em contratos/"
    assert ARQUIVOS_INVALIDOS, (
        "nenhum exemplo inválido encontrado em contratos/_exemplos_invalidos/"
    )
    assert OPENAPI.is_file()


def test_ids_dos_schemas_sao_unicos() -> None:
    repetidos = [i for i, n in Counter(d["$id"] for d in DOCS.values()).items() if n > 1]
    assert not repetidos, f"$id repetido: {repetidos}"


@pytest.mark.parametrize("caminho", ARQUIVOS_SCHEMA, ids=IDS_SCHEMA)
def test_schema_compila(caminho: Path) -> None:
    doc = DOCS[caminho]
    assert doc.get("$schema") == DRAFT_2020_12
    assert isinstance(doc.get("$id"), str)
    Draft202012Validator.check_schema(doc)


@pytest.mark.parametrize("caminho", ARQUIVOS_SCHEMA, ids=IDS_SCHEMA)
def test_refs_do_schema_resolvem(caminho: Path) -> None:
    doc = DOCS[caminho]
    resolvedor = REGISTRO.resolver(base_uri=doc["$id"])
    for ref in _refs(doc):
        resolvedor.lookup(ref)  # levanta Unresolvable se o $ref não resolver


@pytest.mark.parametrize("caminho", ARQUIVOS_SCHEMA, ids=IDS_SCHEMA)
def test_exemplos_do_schema_sao_validos(caminho: Path) -> None:
    doc = DOCS[caminho]
    for ponteiro, no in _percorrer(doc):
        if not (isinstance(no, dict) and isinstance(no.get("examples"), list)):
            continue
        alvo = _validador({"$ref": f"{doc['$id']}#{ponteiro}"})
        for i, exemplo in enumerate(no["examples"]):
            erros = [e.message for e in alvo.iter_errors(exemplo)]
            assert not erros, f"{_rel(caminho)}#{ponteiro}/examples/{i}: {erros}"


def test_ha_exemplos_validos_no_conjunto() -> None:
    total = sum(
        len(no["examples"])
        for doc in DOCS.values()
        for _, no in _percorrer(doc)
        if isinstance(no, dict) and isinstance(no.get("examples"), list)
    )
    assert total > 0


def _alvo_do_invalido(caminho: Path) -> Path:
    nome_schema = caminho.stem.split("__", 1)[0]
    candidatos = [p for p in ARQUIVOS_SCHEMA if p.stem == nome_schema]
    assert len(candidatos) == 1, (
        f"{caminho.name}: o schema '{nome_schema}' deve existir uma única vez, "
        f"achei {[_rel(p) for p in candidatos]}"
    )
    return candidatos[0]


@pytest.mark.parametrize("caminho", ARQUIVOS_INVALIDOS, ids=lambda p: p.stem)
def test_exemplo_invalido_e_rejeitado(caminho: Path) -> None:
    assert "__" in caminho.stem, "nome esperado: <schema>__<caso>.json"
    alvo = _alvo_do_invalido(caminho)
    validador = _validador({"$ref": DOCS[alvo]["$id"]})
    erros = list(validador.iter_errors(_carregar(caminho)))
    assert erros, f"{caminho.name} deveria ser rejeitado por {_rel(alvo)}"


# ------------------------------------------------------------------ OpenAPI


def _openapi() -> dict[str, Any]:
    doc = yaml.safe_load(OPENAPI.read_text(encoding="utf-8"))
    assert isinstance(doc, dict)
    return doc


def test_openapi_e_valido_e_3_1() -> None:
    doc = _openapi()
    assert str(doc["openapi"]).startswith("3.1."), doc["openapi"]
    validar_openapi(doc, base_uri=OPENAPI.as_uri())


def test_openapi_refs_de_arquivo_resolvem() -> None:
    arquivos = 0
    for ref in _refs(_openapi()):
        if ref.startswith("#"):
            continue
        arquivo, _, fragmento = ref.partition("#")
        alvo = (OPENAPI.parent / arquivo).resolve()
        assert alvo in DOCS, f"$ref aponta para arquivo fora dos contratos: {ref}"
        resolvedor = REGISTRO.resolver(base_uri=DOCS[alvo]["$id"])
        resolvedor.lookup(f"#{fragmento}" if fragmento else DOCS[alvo]["$id"])
        arquivos += 1
    assert arquivos > 0, "o OpenAPI deveria referenciar esquema_card/*.json e erro.json"


def test_openapi_referencia_esquema_card_e_erro() -> None:
    destinos = {ref.partition("#")[0] for ref in _refs(_openapi()) if not ref.startswith("#")}
    assert "esquema_card/card.json" in destinos
    assert "erro.json" in destinos


def test_openapi_operation_ids_sao_unicos() -> None:
    ids = [
        operacao["operationId"]
        for item in _openapi()["paths"].values()
        for metodo, operacao in item.items()
        if metodo in METODOS_HTTP and "operationId" in operacao
    ]
    assert ids
    repetidos = [i for i, n in Counter(ids).items() if n > 1]
    assert not repetidos, f"operationId repetido: {repetidos}"


# ------------------------------------------------------------------ eventos (tarefa 9.6)
EVENTOS = RAIZ / "eventos"
ARQUIVOS_EVENTO = sorted(EVENTOS.glob("*.json"))
PADRAO_PLATAFORMA = {"agendador_diario", "relatorio_semanal", "base_atualizada"}


def test_ha_um_esquema_por_evento_do_envelope() -> None:
    """Os 10 eventos do Orquestrador (``envelope.json``) têm um esquema em ``eventos/``."""
    do_envelope = set(DOCS[RAIZ / "envelope.json"]["properties"]["evento"]["enum"])
    assert len(do_envelope) == 10
    assert {p.stem for p in ARQUIVOS_EVENTO} == do_envelope


@pytest.mark.parametrize("caminho", ARQUIVOS_EVENTO, ids=lambda p: p.stem)
def test_esquema_de_evento_fixa_o_tipo_e_tem_exemplo_e_invalido(caminho: Path) -> None:
    doc = DOCS[caminho]
    assert doc["properties"]["tipo"]["const"] == caminho.stem
    assert doc["examples"], f"{_rel(caminho)} sem exemplo válido"
    assert all(e["tipo"] == caminho.stem for e in doc["examples"])
    assert any(p.stem.startswith(f"{caminho.stem}__") for p in ARQUIVOS_INVALIDOS), (
        f"{_rel(caminho)} sem exemplo inválido em _exemplos_invalidos/"
    )


@pytest.mark.parametrize("caminho", ARQUIVOS_EVENTO, ids=lambda p: p.stem)
def test_seller_do_evento_da_plataforma(caminho: Path) -> None:
    """Evento da Plataforma toda usa ``seller_id = plataforma``. Os demais não podem usá-lo."""
    seller = DOCS[caminho]["properties"]["seller_id"]
    if caminho.stem in PADRAO_PLATAFORMA:
        assert seller["const"] == "plataforma"
    else:
        assert seller["not"] == {"const": "plataforma"}
