"""Geradores de Cards, de entradas do Montador e de documentos do contrato (Properties 29, 45 e 46).

Cobrem as linhas "Cadastro", "Datas" e "Decisões do Card" da tabela "Geradores principais" do
design. Todo valor é sintético. Os Cards partem dos sete exemplos de
``contratos/esquema_card/card.json`` e variam só o que o Montador recebe do pipeline: os campos
comuns do Esquema_Card 1.1 e a procedência do texto.

**Como acrescentar um agente (sprints 3 a 6).** O Montador só monta Cards de tipo conhecido a
partir de uma ``EntradaCard``. Para cobrir o tipo do seu agente nas Properties 45 e 46:

1. Acrescente o ``card_id`` do exemplo dele em ``EXEMPLOS_DE_ENTRADA`` (o exemplo já existe em
   ``card.json``).
2. Se o pipeline dele passar a ter regras de decisão no Montador, passe as regras em
   ``REGRAS_DO_TESTE`` e as saídas de etapa em ``saidas_de_etapa``. Hoje só o Amigão tem regras.
3. Acrescente defeitos específicos do corpo do seu tipo em ``DEFEITOS_DE_CORPO``.

As decisões de cada agente (Property 66) ficam em ``tests/geradores/decisoes.py``.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any, Final

import yaml
from hypothesis import strategies as st

from olist.api.montador_card import EntradaCard
from tests.geradores.datas import datas_referencia
from tests.geradores.textos_pii import cpfs, emails, telefones

RAIZ_CONTRATOS: Final = Path(__file__).resolve().parents[2] / "contratos"

#: Exemplos do ``card.json`` que servem de base. Um por estado de partida relevante.
EXEMPLOS_DE_ENTRADA: Final = (
    "card-amigao-0001",
    "card-amigao-0002",
    "card-amigao-0003",
    "card-review-0001",
    "card-review-0002",
    "card-mercado-0001",
    "card-reativacao-0001",
)

#: Campos comuns do Esquema_Card 1.1 que o Painel lê (Req 46.5). A Property 45 apaga cada um.
CAMPOS_COMUNS_OBRIGATORIOS: Final = (
    "card_id",
    "versao_card",
    "tipo",
    "versao_esquema",
    "agente",
    "seller_id",
    "correlacao",
    "versao_config",
    "data_referencia",
    "confianca",
    "n",
    "dados_insuficientes",
    "usa_llm",
    "perfil_usado",
    "fallback",
    "texto_padrao",
    "modo_simulado",
    "estado",
    "acoes_permitidas",
    "trilha",
    "sinais_contexto",
    "corpo",
)

#: Campos de transparência (Property 46): o que o Painel precisa para exibir selos e metadados.
CAMPOS_DE_TRANSPARENCIA: Final = (
    "confianca",
    "data_referencia",
    "n",
    "usa_llm",
    "perfil_usado",
    "fallback",
    "texto_padrao",
    "modo_simulado",
)

#: Parâmetros efetivos e saídas de etapa que alimentam as regras do Amigão no Montador.
PARAMETROS_AMIGAO: Final = {
    "risco": {"prob_atraso_media": 0.05, "prob_atraso_alta": 0.15},
    "frete": {"sinal_pesa_pct": 20},
}
SAIDAS_AMIGAO: Final = {
    "risco_logistico": {"agregado": {"prob_atraso_ponderada": 0.16}},
    "estimador_frete": {"frete_sobre_preco_pct": 19.4},
}


@cache
def _exemplos() -> dict[str, dict[str, Any]]:
    documento = json.loads((RAIZ_CONTRATOS / "esquema_card" / "card.json").read_text("utf-8"))
    return {c["card_id"]: c for c in documento["examples"]}


def exemplo_de_card(card_id: str) -> dict[str, Any]:
    """Cópia profunda do Card de exemplo ``card_id``."""
    return copy.deepcopy(_exemplos()[card_id])


def entrada_do_exemplo(exemplo: Mapping[str, Any], **troca: Any) -> EntradaCard:
    """``EntradaCard`` que reproduz ``exemplo``. As saídas de etapa vêm de ``SAIDAS_AMIGAO``."""
    etapas = [{**e, "saida": SAIDAS_AMIGAO.get(e["subagente"], {})} for e in exemplo["trilha"]]
    campos: dict[str, Any] = {
        "tipo": exemplo["tipo"],
        "card_id": exemplo["card_id"],
        "versao_card": exemplo["versao_card"],
        "seller_id": exemplo["seller_id"],
        "correlacao": exemplo["correlacao"],
        "versao_config": exemplo["versao_config"],
        "data_referencia": date.fromisoformat(exemplo["data_referencia"]),
        "confianca": exemplo["confianca"],
        "n": exemplo["n"],
        "dados_insuficientes": exemplo["dados_insuficientes"],
        "usa_llm": exemplo["usa_llm"],
        "perfil_usado": exemplo["perfil_usado"],
        "fallback": exemplo["fallback"],
        "texto_padrao": exemplo["texto_padrao"],
        "modo_simulado": exemplo["modo_simulado"],
        "corpo": copy.deepcopy(exemplo["corpo"]),
        "etapas": etapas,
        "parametros": copy.deepcopy(PARAMETROS_AMIGAO),
        "sinais_contexto": copy.deepcopy(exemplo["sinais_contexto"]),
        "dado_sensivel": exemplo.get("dado_sensivel", False),
    }
    campos.update(troca)
    return EntradaCard(**campos)


# --------------------------------------------------------------------------- campos comuns
_identificadores = st.from_regex(r"[a-z]{1,6}-[0-9a-f]{4,12}", fullmatch=True)
_perfis = st.from_regex(r"[a-z][a-z0-9-]{2,20}", fullmatch=True)
_niveis = st.sampled_from(("baixa", "media", "alta"))


@dataclass(frozen=True)
class Procedencia:
    """Como o texto do Card foi gerado: o que o Gateway_LLM informa ao Montador (Req 33.10)."""

    usa_llm: bool
    perfil_usado: str | None
    fallback: bool
    texto_padrao: bool


@st.composite
def procedencias(draw: st.DrawFn) -> Procedencia:
    """Os quatro caminhos do texto: perfil primário, perfil de fallback, Texto_Padrao e sem IA."""
    caminho = draw(st.sampled_from(("primario", "fallback", "texto_padrao", "sem_ia")))
    if caminho == "primario":
        return Procedencia(True, draw(_perfis), False, False)
    if caminho == "fallback":
        return Procedencia(True, draw(_perfis), True, False)
    if caminho == "texto_padrao":
        return Procedencia(False, None, False, True)
    return Procedencia(False, None, False, False)


@st.composite
def entradas_validas(draw: st.DrawFn) -> EntradaCard:
    """Entrada do Montador sem defeito: um dos sete exemplos com os campos comuns variados."""
    base = exemplo_de_card(draw(st.sampled_from(EXEMPLOS_DE_ENTRADA)))
    origem = draw(procedencias())
    return entrada_do_exemplo(
        base,
        versao_card=draw(st.integers(min_value=1, max_value=10_000)),
        correlacao=draw(_identificadores),
        versao_config=draw(st.integers(min_value=0, max_value=10_000)),
        data_referencia=draw(datas_referencia),
        confianca=draw(_niveis),
        n=draw(st.integers(min_value=0, max_value=1_000_000)),
        usa_llm=origem.usa_llm,
        perfil_usado=origem.perfil_usado,
        fallback=origem.fallback,
        texto_padrao=origem.texto_padrao,
        modo_simulado=draw(st.booleans()),
    )


# --------------------------------------------------------------------------- defeitos
#: Cada defeito troca campos da entrada por um valor que o Esquema_Card 1.1 recusa.
DEFEITOS_DE_ENTRADA: Final[Mapping[str, Mapping[str, Any]]] = {
    "confianca_fora_do_enum": {"confianca": "altissima"},
    "n_negativo": {"n": -1},
    "n_texto": {"n": "340"},
    "n_fracionario": {"n": 3.5},
    "usa_llm_texto": {"usa_llm": "sim"},
    "fallback_nulo": {"fallback": None},
    "texto_padrao_numero": {"texto_padrao": 1},
    "modo_simulado_texto": {"modo_simulado": "true"},
    "perfil_vazio": {"perfil_usado": ""},
    "perfil_numero": {"perfil_usado": 7},
    "seller_vazio": {"seller_id": ""},
    "correlacao_vazia": {"correlacao": ""},
    "card_id_vazio": {"card_id": ""},
    "versao_card_zero": {"versao_card": 0},
    "versao_config_negativa": {"versao_config": -1},
    "tipo_desconhecido": {"tipo": "chat"},
    "corpo_vazio": {"corpo": {}},
    "n_nao_finito": {"n": float("nan")},
}

#: Defeitos que colocam PII evidente em um campo de texto livre do Card.
CAMPOS_PARA_PII: Final = ("perfil_usado", "correlacao", "seller_id")

PII_GERADORES: Final[tuple[st.SearchStrategy[str], ...]] = (emails, cpfs, telefones)


@dataclass(frozen=True)
class CasoDeEntrada:
    """Entrada do Montador e o defeito que ela carrega (``None`` quando válida)."""

    entrada: EntradaCard
    defeito: str | None
    pii: str | None = None


@st.composite
def casos_de_entrada(draw: st.DrawFn) -> CasoDeEntrada:
    """Entradas válidas (metade) e entradas com exatamente um defeito conhecido."""
    entrada = draw(entradas_validas())
    escolha = draw(st.sampled_from(("valida", "defeito", "pii")))
    if escolha == "valida":
        return CasoDeEntrada(entrada, None)
    if escolha == "defeito":
        nome = draw(st.sampled_from(sorted(DEFEITOS_DE_ENTRADA)))
        return CasoDeEntrada(replace(entrada, **DEFEITOS_DE_ENTRADA[nome]), nome)
    campo = draw(st.sampled_from(CAMPOS_PARA_PII))
    pii = draw(st.one_of(*PII_GERADORES))
    return CasoDeEntrada(replace(entrada, **{campo: f"x {pii} y"}), f"pii_em_{campo}", pii)


# --------------------------------------------------------------------------- Card armazenado
@dataclass(frozen=True)
class CardArmazenado:
    """Card no repositório do Serviço de Ações, com o defeito aplicado depois de montado."""

    card: dict[str, Any]
    defeito: str | None


#: Campos que o Serviço de Ações lê para decidir a ação. Apagar um deles muda o erro da ação,
#: então a Property 45 só apaga os demais campos comuns pela rota de ações.
CAMPOS_LIDOS_PELA_ACAO: Final = frozenset(
    {"card_id", "versao_card", "tipo", "seller_id", "estado", "corpo", "acoes_permitidas"}
)


@st.composite
def cards_armazenados(draw: st.DrawFn, base: Mapping[str, Any]) -> CardArmazenado:
    """``base`` intacto, sem um campo comum, ou com um campo comum de tipo errado."""
    card = copy.deepcopy(dict(base))
    escolha = draw(st.sampled_from(("valido", "sem_campo", "campo_errado", "campo_extra")))
    if escolha == "valido":
        return CardArmazenado(card, None)
    if escolha == "sem_campo":
        campo = draw(
            st.sampled_from(
                [c for c in CAMPOS_COMUNS_OBRIGATORIOS if c not in CAMPOS_LIDOS_PELA_ACAO]
            )
        )
        del card[campo]
        return CardArmazenado(card, f"sem_{campo}")
    if escolha == "campo_errado":
        campo = draw(st.sampled_from(("confianca", "n", "usa_llm", "fallback", "data_referencia")))
        card[campo] = draw(st.sampled_from(("altissima", -4, "sim", None, "20/08/2018")))
        return CardArmazenado(card, f"{campo}_errado")
    card[draw(st.sampled_from(("cpf_do_cliente", "senha", "extra")))] = "x"
    return CardArmazenado(card, "campo_extra")


# --------------------------------------------------------------------------- JSON do contrato
@dataclass(frozen=True)
class DocumentoDoContrato:
    """Documento válido de um contrato e o arquivo de esquema contra o qual ele valida."""

    origem: str
    esquema: str
    documento: Any


def _exemplos_do_esquema(arquivo: str) -> list[Any]:
    doc = json.loads((RAIZ_CONTRATOS / arquivo).read_text(encoding="utf-8"))
    return list(doc.get("examples", []))


@cache
def corpus_de_documentos() -> tuple[DocumentoDoContrato, ...]:
    """Exemplos publicados dos contratos: saídas de subagente, Cards e Configuracao_Agente.

    A Configuracao_Agente também vem dos YAML reais de ``config/agentes/``, que o Serviço de
    Configuração valida contra o mesmo esquema.
    """
    itens: list[DocumentoDoContrato] = []
    for arquivo in sorted((RAIZ_CONTRATOS / "subagentes").glob("*.json")):
        esquema = f"subagentes/{arquivo.name}"
        itens += [DocumentoDoContrato(esquema, esquema, e) for e in _exemplos_do_esquema(esquema)]
    esquema = "esquema_card/card.json"
    itens += [DocumentoDoContrato(esquema, esquema, e) for e in _exemplos_do_esquema(esquema)]
    esquema = "configuracao/configuracao_agente.json"
    itens += [DocumentoDoContrato(esquema, esquema, e) for e in _exemplos_do_esquema(esquema)]
    pasta = RAIZ_CONTRATOS.parent / "config" / "agentes"
    for arquivo in sorted(pasta.glob("*.yaml")):
        documento = yaml.safe_load(arquivo.read_text(encoding="utf-8"))
        itens.append(DocumentoDoContrato(f"config/agentes/{arquivo.name}", esquema, documento))
    return tuple(itens)


#: Texto sem caracteres de controle: o YAML 1.1 não os representa em texto simples.
_textos_folha = st.text(
    alphabet=st.characters(blacklist_categories=("Cs", "Cc")), max_size=40
) | st.sampled_from(("", "😀", "ação", "R$ 1.234,50", "yes", "null", "1e3", "a: b", " ", "#x"))
_folhas_por_tipo: Final[Mapping[type, st.SearchStrategy[Any]]] = {
    bool: st.booleans(),
    int: st.integers(min_value=-(10**6), max_value=10**6),
    float: st.floats(allow_nan=False, allow_infinity=False, width=64),
    str: _textos_folha,
}


def _caminhos_das_folhas(valor: Any, prefixo: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    if isinstance(valor, Mapping):
        return [c for k, v in valor.items() for c in _caminhos_das_folhas(v, (*prefixo, k))]
    if isinstance(valor, list):
        return [c for i, v in enumerate(valor) for c in _caminhos_das_folhas(v, (*prefixo, i))]
    return [prefixo] if type(valor) in _folhas_por_tipo else []


def _trocar(valor: Any, caminho: tuple[Any, ...], novo: Any) -> Any:
    if not caminho:
        return novo
    copia = copy.copy(valor)
    copia[caminho[0]] = _trocar(valor[caminho[0]], caminho[1:], novo)
    return copia


def _obter(valor: Any, caminho: tuple[Any, ...]) -> Any:
    for parte in caminho:
        valor = valor[parte]
    return valor


def _reordenar(valor: Any, chaves: Callable[[list[str]], list[str]]) -> Any:
    if isinstance(valor, Mapping):
        return {k: _reordenar(valor[k], chaves) for k in chaves(list(valor))}
    if isinstance(valor, list):
        return [_reordenar(v, chaves) for v in valor]
    return valor


@dataclass(frozen=True)
class DocumentoVariado:
    """Documento do corpus com folhas trocadas por valores do mesmo tipo e chaves reordenadas."""

    origem: str
    esquema: str
    documento: Any
    folhas_trocadas: int


def documentos_variados(
    valido: Callable[[str, Any], bool],
) -> st.SearchStrategy[DocumentoVariado]:
    """Documentos do corpus com até três folhas trocadas e a ordem das chaves invertida ou não.

    ``valido(esquema, documento)`` diz se o documento continua válido. Uma troca que invalida o
    documento é descartada e o documento volta ao anterior, então a estratégia nunca rejeita um
    exemplo e todo documento gerado é válido por construção.
    """

    @st.composite
    def montar(draw: st.DrawFn) -> DocumentoVariado:
        base = draw(st.sampled_from(corpus_de_documentos()))
        documento = copy.deepcopy(base.documento)
        aceitas = 0
        for _ in range(draw(st.integers(min_value=0, max_value=3))):
            caminhos = _caminhos_das_folhas(documento)
            if not caminhos:
                break
            caminho = draw(st.sampled_from(caminhos))
            novo = draw(_folhas_por_tipo[type(_obter(documento, caminho))])
            candidato = _trocar(documento, caminho, novo)
            if valido(base.esquema, candidato):
                documento = candidato
                aceitas += 1
        if draw(st.booleans()):
            documento = _reordenar(documento, lambda chaves: list(reversed(chaves)))
        return DocumentoVariado(base.origem, base.esquema, documento, aceitas)

    return montar()
