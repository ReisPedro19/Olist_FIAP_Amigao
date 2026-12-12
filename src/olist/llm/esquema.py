"""Esquemas JSON de saída dos Subagentes_IA: registro de ``$ref`` e validação (Req 35.2).

Os esquemas ficam em ``contratos/subagentes`` e usam ``$ref`` para ``contratos/comum.json``. O
chamador entrega os documentos auxiliares por ``$id`` (``RequisicaoAdaptador.recursos_esquema``),
então nada aqui lê arquivo nem abre rede. O Modo_Simulado gera a saída a partir do mesmo esquema
que o validador usa depois (Req 36.3).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

#: ``$id`` usado quando o esquema de saída não declara um.
ID_RAIZ_PADRAO: Final = "urn:olist:esquema-saida"


def _recurso(doc: Mapping[str, Any]) -> Resource[Any]:
    return Resource.from_contents(doc, default_specification=DRAFT202012)


def registro_de(
    esquema: Mapping[str, Any], recursos: Mapping[str, Mapping[str, Any]]
) -> tuple[Registry[Any], str]:
    """Monta o registro com o esquema raiz e os auxiliares. Devolve também o ``$id`` da raiz."""
    raiz_id = str(esquema.get("$id") or ID_RAIZ_PADRAO)
    registro: Registry[Any] = Registry().with_resources(
        [(raiz_id, _recurso(esquema)), *((uri, _recurso(doc)) for uri, doc in recursos.items())]
    )
    return registro, raiz_id


def resolvedor_raiz(esquema: Mapping[str, Any], recursos: Mapping[str, Mapping[str, Any]]) -> Any:
    """Resolvedor posicionado na raiz do esquema, para seguir ``$ref`` relativos."""
    registro, raiz_id = registro_de(esquema, recursos)
    return registro.resolver(base_uri=raiz_id)


def erros_de_esquema(
    valor: object,
    esquema: Mapping[str, Any],
    recursos: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[str]:
    """Lista os desvios de ``valor`` em relação ao esquema, sem repetir o valor recebido.

    Cada item traz o caminho do campo e a palavra-chave que falhou (por exemplo
    ``frases/3: maxItems``). O valor do campo fica de fora porque a saída do LLM pode conter PII.
    """
    registro, _ = registro_de(esquema, recursos or {})
    validador = Draft202012Validator(dict(esquema), registry=registro)
    achados = []
    for erro in validador.iter_errors(valor):
        caminho = "/".join(str(p) for p in erro.absolute_path) or "(raiz)"
        achados.append(f"{caminho}: {erro.validator}")
    return sorted(set(achados))
