"""Carrega YAML e JSON e valida a configuração contra os esquemas.

Requisitos: 28.1, 28.2, 28.5 a 28.7 e 29.1.

Os esquemas ficam em ``contratos/configuracao`` e são a única fonte das regras de formato:
nenhum limite ou padrão é repetido aqui. O carregador registra os cinco arquivos pelo ``$id``
(``referencing.Registry``), então a validação não vai à rede.

Configuração inválida levanta ``ErroConfiguracao`` com um ``Violacao`` por campo e motivo
(Req 28.6). O carregador não guarda estado: quem chama mantém a versão em uso (Req 30.4).
As regras cruzadas que o JSON Schema não expressa ficam em ``regras.py``.

Layout lido (ADR-003): ``global.yaml``, ``perfis_llm.yaml`` e ``agentes/<agente>.yaml``. Os
Subagentes ficam aninhados em ``subagentes`` dentro do arquivo do agente (design, "Esquema da
Configuracao_Agente"), então todo arquivo de ``agentes/`` tem ``tipo: agente``.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any, Final, Literal

import yaml
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError, best_match
from referencing import Registry, Resource

from olist.nucleo.configuracao.modelos import (
    Campo,
    ConjuntoConfiguracao,
    Documento,
    ErroConfiguracao,
    Violacao,
)

RAIZ_REPO: Final = Path(__file__).resolve().parents[4]
PASTA_CONFIG: Final = RAIZ_REPO / "config"
PASTA_CONTRATOS: Final = RAIZ_REPO / "contratos"

SUFIXOS: Final = (".yaml", ".yml", ".json")
PREFIXO_ID: Final = "https://olist-amigao.example/contratos/configuracao/"
RAIZ_DOCUMENTO: Final = "(raiz)"

Esquema = Literal["global", "agente", "agente_efetiva", "perfis"]

_REFERENCIAS: Final[dict[Esquema, str]] = {
    "global": "configuracao_global.json",
    "agente": "configuracao_agente.json",
    "agente_efetiva": "configuracao_agente.json#/$defs/efetiva",
    "perfis": "perfis_llm.json",
}

_MENSAGENS: Final = {
    "campo_obrigatorio": "O campo é obrigatório e não foi informado.",
    "campo_desconhecido": "O campo não existe neste nível da configuração.",
    "campo_nao_permitido": "O campo não é permitido neste contexto.",
    "tipo_invalido": "O valor tem o tipo errado.",
    "fora_do_intervalo": "O valor está fora do intervalo ou do tamanho permitido.",
    "formato_invalido": "O valor não segue o formato esperado.",
    "valor_invalido": "O valor não está entre os permitidos.",
    "itens_repetidos": "A lista não pode ter itens repetidos.",
    "limiar_invalido": "O limiar está fora do intervalo permitido ou não tem o tipo esperado.",
    "provedor_nao_suportado": "O provedor de LLM não é suportado.",
    "segredo_em_configuracao": "O valor parece uma chave de API. Informe só o nome do segredo.",
    "arquivo_ausente": "O arquivo não foi encontrado.",
    "arquivo_ilegivel": "O arquivo não pôde ser lido.",
    "yaml_invalido": "O YAML está malformado.",
    "json_invalido": "O JSON está malformado.",
    "estrutura_invalida": "O arquivo deve conter um objeto na raiz.",
    "tipo_de_arquivo_invalido": (
        "Todo arquivo de agente tem tipo 'agente'. Subagentes ficam em 'subagentes'."
    ),
    "agente_duplicado": "O mesmo agente aparece em mais de um arquivo.",
    "agente_divergente": "O campo 'agente' deve ser igual ao id do agente alterado.",
    "responsavel_obrigatorio": "Informe o responsável pela alteração.",
    "perfil_duplicado": "Já existe um Perfil_LLM com este id e conteúdo diferente.",
    "id_divergente": "O id do corpo deve ser igual ao id do perfil na rota.",
    "teste_conexao_falhou": "O teste de conexão falhou. O perfil não pode ser ativado.",
    "ripd_ausente": "Fora da demonstração, perfil não local só ativa com o RIPD aprovado.",
    "sem_perfil_real_ativo": (
        "Para desligar o Modo_Simulado, ative antes um Perfil_LLM real com segredo presente."
    ),
}

_MOTIVO_POR_VALIDADOR: Final = {
    "type": "tipo_invalido",
    "minimum": "fora_do_intervalo",
    "maximum": "fora_do_intervalo",
    "exclusiveMinimum": "fora_do_intervalo",
    "exclusiveMaximum": "fora_do_intervalo",
    "minLength": "fora_do_intervalo",
    "maxLength": "fora_do_intervalo",
    "minItems": "fora_do_intervalo",
    "maxItems": "fora_do_intervalo",
    "pattern": "formato_invalido",
    "enum": "valor_invalido",
    "const": "valor_invalido",
    "uniqueItems": "itens_repetidos",
    # Todo `not` dos esquemas de configuração recusa valor com cara de chave de API.
    "not": "segredo_em_configuracao",
}


def violacao(campo: Campo, motivo: str, arquivo: str | None = None) -> Violacao:
    """Monta uma ``Violacao`` com a mensagem padrão do motivo (sem o valor rejeitado)."""
    return Violacao(campo, motivo, _MENSAGENS.get(motivo, "Valor rejeitado."), arquivo)


def juntar(base: Campo, *partes: str | int) -> Campo:
    """Compõe o caminho do campo: ``llm.fallback[0]``. Base vazia não gera ponto inicial."""
    caminho = base
    for p in partes:
        if isinstance(p, int):
            caminho += f"[{p}]"
        else:
            caminho = f"{caminho}.{p}" if caminho else p
    return caminho


# ------------------------------------------------------------------- leitura de arquivo


def ler_arquivo(caminho: Path, nome: str | None = None) -> Documento:
    """Lê um arquivo YAML (``safe_load``) ou JSON e devolve o objeto da raiz (Req 28.2).

    Levanta ``ErroConfiguracao`` se o arquivo falta, não abre, está malformado ou não tem um
    objeto na raiz. A mensagem indica a linha, nunca o conteúdo.
    """
    rotulo = nome or caminho.name
    try:
        texto = caminho.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ErroConfiguracao([violacao(RAIZ_DOCUMENTO, "arquivo_ausente", rotulo)]) from None
    except (OSError, UnicodeDecodeError):
        raise ErroConfiguracao([violacao(RAIZ_DOCUMENTO, "arquivo_ilegivel", rotulo)]) from None
    try:
        if caminho.suffix.lower() == ".json":
            conteudo: Any = json.loads(texto)
        else:
            conteudo = yaml.safe_load(texto)
    except json.JSONDecodeError as e:
        raise ErroConfiguracao(
            [_com_linha(violacao(RAIZ_DOCUMENTO, "json_invalido", rotulo), e.lineno)]
        ) from None
    except yaml.YAMLError as e:
        marca = getattr(e, "problem_mark", None)
        linha = marca.line + 1 if marca is not None else None
        raise ErroConfiguracao(
            [_com_linha(violacao(RAIZ_DOCUMENTO, "yaml_invalido", rotulo), linha)]
        ) from None
    if not isinstance(conteudo, dict) or not all(isinstance(k, str) for k in conteudo):
        raise ErroConfiguracao([violacao(RAIZ_DOCUMENTO, "estrutura_invalida", rotulo)])
    return conteudo


def _com_linha(v: Violacao, linha: int | None) -> Violacao:
    if linha is None:
        return v
    return Violacao(v.campo, v.motivo, f"{v.mensagem} Linha {linha}.", v.arquivo)


# --------------------------------------------------------------------- validação de esquema


@lru_cache(maxsize=4)
def _registro(pasta_contratos: Path) -> Registry[Any]:
    registro: Registry[Any] = Registry()
    for arquivo in sorted((pasta_contratos / "configuracao").glob("*.json")):
        conteudo = json.loads(arquivo.read_text(encoding="utf-8"))
        registro = registro.with_resource(conteudo["$id"], Resource.from_contents(conteudo))
    return registro


@lru_cache(maxsize=16)
def _validador(pasta_contratos: Path, esquema: Esquema) -> Draft202012Validator:
    alvo = {"$ref": PREFIXO_ID + _REFERENCIAS[esquema]}
    return Draft202012Validator(alvo, registry=_registro(pasta_contratos))


def validar_documento(
    documento: Mapping[str, Any],
    esquema: Esquema,
    arquivo: str | None = None,
    pasta_contratos: Path = PASTA_CONTRATOS,
) -> list[Violacao]:
    """Valida um documento contra o esquema e devolve uma violação por campo e motivo.

    ``documento`` pode vir de arquivo ou de uma requisição da API. A lista vazia significa
    válido (Req 28.5). Cada esquema traz os campos obrigatórios que lhe cabem: a Global exige
    todos os de 28.3 e 28.4 (Req 29.1) e ``agente_efetiva`` exige os mesmos na configuração
    já resolvida.
    """
    erros = sorted(
        _validador(pasta_contratos, esquema).iter_errors(documento),
        key=lambda e: [str(p) for p in e.absolute_path],
    )
    achados: list[Violacao] = []
    for erro in erros:
        achados.extend(_converter(erro, documento, arquivo))
    return _sem_repeticao(achados)


def _sem_repeticao(violacoes: list[Violacao]) -> list[Violacao]:
    vistos: set[tuple[str, str, str | None]] = set()
    unicas: list[Violacao] = []
    for v in violacoes:
        chave = (v.campo, v.motivo, v.arquivo)
        if chave not in vistos:
            vistos.add(chave)
            unicas.append(v)
    return unicas


def _base(erro: ValidationError) -> Campo:
    campo: Campo = ""
    for parte in erro.absolute_path:
        campo = juntar(campo, parte)
    return campo


def _converter(
    erro: ValidationError, raiz: Mapping[str, Any], arquivo: str | None
) -> list[Violacao]:
    """Traduz um erro do jsonschema em violações com campo e motivo (sem o valor)."""
    base = _base(erro)
    validador = erro.validator
    esquema = erro.schema if isinstance(erro.schema, dict) else {}
    instancia: Any = erro.instance
    exigidos: Any = erro.validator_value
    if validador in {"oneOf", "anyOf"}:
        interno = best_match(erro.context or [])
        if interno is not None:
            return _converter(interno, raiz, arquivo)
        return [violacao(base or RAIZ_DOCUMENTO, "valor_invalido", arquivo)]
    if validador == "required":
        ausentes = [n for n in exigidos if n not in instancia]
        return [violacao(juntar(base, n), "campo_obrigatorio", arquivo) for n in ausentes]
    if validador == "additionalProperties":
        conhecidos = set(esquema.get("properties", {}))
        extras = sorted(str(k) for k in instancia if k not in conhecidos)
        return [violacao(juntar(base, n), "campo_desconhecido", arquivo) for n in extras]
    if "propertyNames" in erro.absolute_schema_path:
        return [violacao(juntar(base, str(instancia)), "campo_desconhecido", arquivo)]
    if validador is None:
        # Esquema `false`: o jsonschema não informa a chave, então ela é achada pela identidade
        # do valor dentro do objeto pai.
        return [
            violacao(campo, "campo_nao_permitido", arquivo)
            for campo in _chaves_proibidas(raiz, erro)
        ]
    motivo = esquema.get("x-motivo-rejeicao") or _MOTIVO_POR_VALIDADOR.get(
        str(validador), "valor_invalido"
    )
    return [violacao(base or RAIZ_DOCUMENTO, str(motivo), arquivo)]


def _chaves_proibidas(raiz: Mapping[str, Any], erro: ValidationError) -> Iterator[Campo]:
    pai: Any = raiz
    for parte in erro.absolute_path:
        pai = pai[parte]
    base = _base(erro)
    if isinstance(pai, dict):
        achou = False
        for chave, valor in pai.items():
            if valor is erro.instance:
                achou = True
                yield juntar(base, str(chave))
        if achou:
            return
    yield base or RAIZ_DOCUMENTO


def _validar_partes(
    doc_global: Mapping[str, Any],
    agentes: Mapping[str, Mapping[str, Any]],
    doc_perfis: Mapping[str, Any],
    nomes: Mapping[str, str],
    pasta_contratos: Path,
) -> list[Violacao]:
    achados = validar_documento(
        doc_global, "global", nomes.get("global", "global"), pasta_contratos
    )
    for id_agente, doc in sorted(agentes.items()):
        rotulo = nomes.get(id_agente, id_agente)
        achados += validar_documento(doc, "agente", rotulo, pasta_contratos)
        if doc.get("tipo") != "agente":
            achados.append(violacao("tipo", "tipo_de_arquivo_invalido", rotulo))
    achados += validar_documento(
        doc_perfis, "perfis", nomes.get("perfis", "perfis"), pasta_contratos
    )
    return achados


def validar_esquema_conjunto(
    conjunto: ConjuntoConfiguracao,
    pasta_contratos: Path = PASTA_CONTRATOS,
    nomes: Mapping[str, str] | None = None,
) -> list[Violacao]:
    """Valida Global, cada agente e a lista de perfis contra os esquemas (Req 28.5, 29.1).

    Serve a conjuntos montados em memória, como uma alteração submetida pela API (Req 30.2).
    ``nomes`` mapeia o rótulo lógico (``global``, ``perfis``, id do agente) ao nome mostrado
    na violação.
    """
    return _sem_repeticao(
        _validar_partes(
            conjunto.global_,
            conjunto.agentes,
            {"perfis": conjunto.perfis},
            nomes or {},
            pasta_contratos,
        )
    )


# ------------------------------------------------------------------ conjunto em disco


def _arquivo_de(pasta: Path, nome: str) -> Path | None:
    for sufixo in SUFIXOS:
        candidato = pasta / f"{nome}{sufixo}"
        if candidato.is_file():
            return candidato
    return None


def carregar_conjunto(
    pasta_config: Path = PASTA_CONFIG, pasta_contratos: Path = PASTA_CONTRATOS
) -> ConjuntoConfiguracao:
    """Lê ``global``, ``perfis_llm`` e ``agentes/*`` e valida tudo contra os esquemas.

    Aplica a Configuracao_Global como base de herança (Req 29.1, 29.2): o conjunto devolvido
    traz os três níveis, e ``heranca.py`` resolve cada valor. Qualquer problema levanta
    ``ErroConfiguracao`` com todas as violações de todos os arquivos, sem efeito colateral
    (Req 28.6). Quem chama mantém a versão em uso.
    """
    violacoes: list[Violacao] = []
    nomes: dict[str, str] = {}

    def ler(caminho: Path | None, rotulo: str, esperado: str) -> Documento | None:
        if caminho is None:
            violacoes.append(violacao(RAIZ_DOCUMENTO, "arquivo_ausente", esperado))
            return None
        nomes[rotulo] = caminho.relative_to(pasta_config).as_posix()
        try:
            return ler_arquivo(caminho, nomes[rotulo])
        except ErroConfiguracao as e:
            violacoes.extend(e.violacoes)
            return None

    doc_global = ler(_arquivo_de(pasta_config, "global"), "global", "global.yaml")
    doc_perfis = ler(_arquivo_de(pasta_config, "perfis_llm"), "perfis", "perfis_llm.yaml")
    agentes: dict[str, Documento] = {}
    pasta_agentes = pasta_config / "agentes"
    arquivos = sorted(
        p
        for p in pasta_agentes.glob("*")
        if p.is_file() and p.suffix.lower() in SUFIXOS and p.stem.upper() != "README"
    )
    for caminho in arquivos:
        doc = ler(caminho, f"agentes/{caminho.stem}", caminho.name)
        if doc is None:
            continue
        id_agente = doc.get("agente")
        if not isinstance(id_agente, str):
            violacoes.extend(  # `agente` ausente ou com tipo errado: o esquema informa o motivo
                validar_documento(doc, "agente", nomes[f"agentes/{caminho.stem}"], pasta_contratos)
            )
            continue
        if id_agente in agentes:
            violacoes.append(
                violacao("agente", "agente_duplicado", nomes[f"agentes/{caminho.stem}"])
            )
            continue
        agentes[id_agente] = doc
        nomes[id_agente] = nomes[f"agentes/{caminho.stem}"]

    if doc_global is None or doc_perfis is None:
        raise ErroConfiguracao(violacoes)
    violacoes += _validar_partes(doc_global, agentes, doc_perfis, nomes, pasta_contratos)
    if violacoes:
        raise ErroConfiguracao(_sem_repeticao(violacoes))
    perfis = doc_perfis["perfis"]
    return ConjuntoConfiguracao(global_=doc_global, agentes=agentes, perfis=list(perfis))
