"""Validação de esquema e guardrails comuns da saída do LLM (Req 35.2, 35.3, 35.7, 2.4).

Vale para toda saída de todo provedor, inclusive o Modo_Simulado (Req 35.7). A ordem é: JSON,
esquema do subagente e, sobre cada texto da saída, PII, termos proibidos, emojis, limite de
frases, limite de caracteres e número ausente da entrada estruturada.

* PII, termos proibidos e limite de frases não podem ser desligados. As flags ``pii``,
  ``termos_proibidos`` e ``limite_frases`` da configuração são aceitas e ignoradas (contrato
  ``comum.json#/$defs/guardrails``). Só ``emojis`` muda o comportamento.
* Número ausente da entrada (Req 2.4): todo número escrito num texto precisa existir na entrada
  estruturada, em qualquer formato ("1.234,50", "1234.5", "89,9"). Um número seguido de ``%``
  também vale se a entrada traz a proporção (``0,82`` para "82%"). O guardrail específico do
  preço do Amigão (Property 60) é mais estrito e fica com o subagente.
* Nenhuma falha repete o texto reprovado nem o valor encontrado: o detalhe traz só a categoria,
  porque a saída reprovada pode conter PII e o resultado vai ao Log_Estruturado.

A lista de termos proibidos vem da tabela ``sinteticos_termos`` (Req 13.6). A camada ``llm`` não
importa ``dados`` (ADR-003), então o chamador carrega a lista e a passa em ``ConfigGuardrails``.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Final

from olist.llm.delimitacao import INSTRUCAO_SISTEMA
from olist.llm.esquema import erros_de_esquema

# Os padrões de PII vivem em ``observabilidade.padroes_pii``, que o Mascarador_PII (``agentes``)
# também usa: é a única camada que ``agentes`` e ``llm`` podem importar (ADR-003).
from olist.observabilidade.padroes_pii import categorias_de_pii as categorias_de_pii

# Códigos de regra (estáveis: o log e as métricas usam estes nomes).
JSON_INVALIDO: Final = "json_invalido"
ESQUEMA: Final = "esquema"
PII: Final = "pii"
TERMO_PROIBIDO: Final = "termo_proibido"
EMOJI: Final = "emoji"
CARACTERE_INVISIVEL: Final = "caractere_invisivel"
VAZAMENTO_INSTRUCAO: Final = "vazamento_instrucao"
LIMITE_FRASES: Final = "limite_frases"
LIMITE_CARACTERES: Final = "limite_caracteres"
NUMERO_AUSENTE: Final = "numero_ausente"

MAX_FRASES_PADRAO: Final = 3

# ----------------------------------------------------------------------------------------------
# Emojis
# ----------------------------------------------------------------------------------------------

_EMOJI: Final = re.compile(
    "["
    "\U0001f000-\U0001faff"  # símbolos, pictogramas, bandeiras e emoticons
    "\u2194-\u21aa"
    "\u231a-\u23ff"
    "\u24c2"
    "\u25aa-\u25fe"
    "\u2600-\u27bf"
    "\u2934\u2935"
    "\u2b05-\u2b55"
    "\u3030\u303d\u3297\u3299"
    "\u200d\u20e3\ufe0f"
    "\u203c\u2049\u2122\u2139"
    "]"
)


def tem_emoji(texto: str) -> bool:
    return _EMOJI.search(texto) is not None


# ----------------------------------------------------------------------------------------------
# Termos proibidos
# ----------------------------------------------------------------------------------------------


#: Letras cirílicas e gregas que se parecem com letras latinas (achado 12). Tabela pequena, só
#: das mais comuns. Texto em pt-BR não usa esses alfabetos.
_HOMOGLIFOS: Final = str.maketrans(
    {
        **dict(
            zip(
                "\u0430\u0432\u0435\u043a\u043c\u043e\u0440\u0441\u0442\u0443\u0445\u0456\u0458\u0455\u04bb\u0501\u04cf",
                "abekmopctyxijshdl",
                strict=True,
            )
        ),
        **dict(
            zip(
                "\u0410\u0412\u0415\u041a\u041c\u041d\u041e\u0420\u0421\u0422\u0425\u0406\u0408\u0405",
                "ABEKMHOPCTXIJS",
                strict=True,
            )
        ),
        **dict(
            zip(
                "\u03b1\u03b5\u03b9\u03bd\u03bf\u03c1\u03c4\u03c5\u03c7\u03ba\u03b2",
                "aeivoptuxkb",
                strict=True,
            )
        ),
        **dict(
            zip(
                "\u0391\u0392\u0395\u0396\u0397\u0399\u039a\u039c\u039d\u039f\u03a1\u03a4\u03a5\u03a7",
                "ABEZHIKMNOPTYX",
                strict=True,
            )
        ),
    }
)
_CONTROLE_MANTIDO: Final = "\n\t\r"


def limpar_texto(texto: str) -> str:
    """Cópia do texto para comparar termos e PII (achado 12).
    Aplica NFKC (largura plena vira ASCII), remove caracteres de formato (categoria Cf, como
    U+200B e U+00AD) e de controle (Cc, exceto quebra de linha, retorno e tabulação) e troca
    homóglifos cirílicos e gregos por letras latinas.
    """
    normal = unicodedata.normalize("NFKC", texto)
    sem_invisivel = "".join(
        c for c in normal if c in _CONTROLE_MANTIDO or unicodedata.category(c) not in ("Cf", "Cc")
    )
    return sem_invisivel.translate(_HOMOGLIFOS)


def tem_caractere_invisivel(texto: str, *, emojis_permitidos: bool = False) -> bool:
    """Há caractere de formato (Cf)? U+200D, ligador de emoji, vale só se emojis são permitidos."""
    return any(
        unicodedata.category(c) == "Cf" and not (emojis_permitidos and c == "\u200d") for c in texto
    )


def normalizar(texto: str) -> str:
    """Minúsculas, sem acento, sem caractere invisível e com espaços simples."""
    decomposto = unicodedata.normalize("NFKD", limpar_texto(texto))
    sem_acento = "".join(c for c in decomposto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", sem_acento.casefold()).strip()


#: Tamanho do trecho copiado da instrução de sistema que reprova a saída (achado 19).
PALAVRAS_VAZAMENTO: Final = 6


def _palavras(texto: str) -> list[str]:
    return re.findall(r"\w+", normalizar(texto))


def _trechos_da_instrucao() -> frozenset[tuple[str, ...]]:
    palavras = _palavras(INSTRUCAO_SISTEMA)
    n = PALAVRAS_VAZAMENTO
    return frozenset(tuple(palavras[i : i + n]) for i in range(len(palavras) - n + 1))


_TRECHOS_INSTRUCAO: Final = _trechos_da_instrucao()


def vaza_instrucao(texto: str) -> bool:
    """O texto repete ``PALAVRAS_VAZAMENTO`` ou mais palavras seguidas da instrução de sistema?"""
    palavras = _palavras(texto)
    n = PALAVRAS_VAZAMENTO
    return any(
        tuple(palavras[i : i + n]) in _TRECHOS_INSTRUCAO for i in range(len(palavras) - n + 1)
    )


def _padrao_do_termo(termo: str) -> re.Pattern[str]:
    corpo = r"\s+".join(re.escape(p) for p in normalizar(termo).split(" "))
    return re.compile(rf"(?<!\w){corpo}(?!\w)")


def termos_encontrados(texto: str, termos: Iterable[str]) -> list[str]:
    """Termos da lista que aparecem no texto, ignorando caixa e acento."""
    base = normalizar(texto)
    return [t for t in termos if t.strip() and _padrao_do_termo(t).search(base)]


# ----------------------------------------------------------------------------------------------
# Frases
# ----------------------------------------------------------------------------------------------

_FIM_DE_FRASE: Final = re.compile(r"(?<=[.!?…])\s+|\n+")


def contar_frases(texto: str) -> int:
    """Conta frases separadas por ponto final, ``!``, ``?``, reticências ou quebra de linha.

    Ponto dentro de número ("1.234,50") e de sigla sem espaço depois não separa frase.
    """
    return sum(1 for parte in _FIM_DE_FRASE.split(texto) if parte.strip())


# ----------------------------------------------------------------------------------------------
# Números
# ----------------------------------------------------------------------------------------------

_NUMERO: Final = re.compile(r"\d+(?:[.,]\d+)*")
_MILHAR_PT: Final = re.compile(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?")
_MILHAR_EN: Final = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?")
_SIMPLES_PT: Final = re.compile(r"\d+,\d+")
_SIMPLES_EN: Final = re.compile(r"\d+\.\d+")


def _decimal(texto: str) -> Decimal | None:
    try:
        return Decimal(texto)
    except InvalidOperation:
        return None


def valores_do_token(token: str) -> set[Decimal]:
    """Valores possíveis de um número escrito em formato pt-BR ou internacional."""
    interpretacoes: list[str] = []
    if token.isdigit():
        interpretacoes.append(token)
    if _MILHAR_PT.fullmatch(token):
        interpretacoes.append(token.replace(".", "").replace(",", "."))
    if _MILHAR_EN.fullmatch(token):
        interpretacoes.append(token.replace(",", ""))
    if _SIMPLES_PT.fullmatch(token):
        interpretacoes.append(token.replace(",", "."))
    if _SIMPLES_EN.fullmatch(token):
        interpretacoes.append(token)
    return {v for v in map(_decimal, interpretacoes) if v is not None}


def _normalizado(valor: Decimal) -> Decimal:
    return valor.normalize() if valor else Decimal(0)


def _numeros_em_texto(texto: str) -> Iterator[tuple[str, bool]]:
    """Gera ``(token, seguido_de_percentual)`` para cada número escrito no texto."""
    for achado in _NUMERO.finditer(texto):
        resto = texto[achado.end() :].lstrip(" ")
        yield achado.group(), resto.startswith("%")


def numeros_da_entrada(entrada: object) -> frozenset[Decimal]:
    """Todo número presente na entrada estruturada, inclusive os escritos dentro de textos."""
    achados: set[Decimal] = set()

    def visitar(no: object) -> None:
        if isinstance(no, bool) or no is None:
            return
        if isinstance(no, int | float | Decimal):
            valor = _decimal(str(no))
            if valor is not None and valor.is_finite():
                achados.add(_normalizado(valor))
        elif isinstance(no, str):
            for token, _ in _numeros_em_texto(no):
                achados.update(_normalizado(v) for v in valores_do_token(token))
        elif isinstance(no, Mapping):
            for chave, valor in no.items():
                visitar(chave)
                visitar(valor)
        elif isinstance(no, Sequence | set | frozenset):
            for item in no:
                visitar(item)

    visitar(entrada)
    return frozenset(achados)


def numeros_ausentes(texto: str, permitidos: frozenset[Decimal]) -> int:
    """Quantos números do texto não existem na entrada (Req 2.4)."""
    ausentes = 0
    for token, percentual in _numeros_em_texto(texto):
        valores = {_normalizado(v) for v in valores_do_token(token)}
        if percentual:
            valores |= {_normalizado(v / 100) for v in valores}
        if not valores & permitidos:
            ausentes += 1
    return ausentes


# ----------------------------------------------------------------------------------------------
# Configuração e resultado
# ----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ConfigGuardrails:
    """Parâmetros dos guardrails de um subagente (Req 28.3, 35.3).

    ``max_frases_por_campo`` e ``max_caracteres_por_campo`` usam o nome da folha do campo
    (``resumo``, ``mensagem``). Vários itens de uma lista contam juntos: ``frases`` com três
    itens de uma frase somam três.
    """

    termos_proibidos: Sequence[str] = ()
    emojis_permitidos: bool = False
    max_frases: int = MAX_FRASES_PADRAO
    max_frases_por_campo: Mapping[str, int] = field(default_factory=dict)
    max_caracteres_total: int | None = None
    max_caracteres_por_campo: Mapping[str, int] = field(default_factory=dict)
    #: Números aceitos além dos da entrada (por exemplo, partes da Data_Referencia).
    numeros_extras: Sequence[int | float | Decimal] = ()
    #: Campos numéricos da saída JSON que o modelo pode produzir (nome da folha), como uma
    #: confiança de classificação. Todo outro número da saída precisa existir na entrada.
    campos_numericos_livres: Sequence[str] = ()

    @classmethod
    def de_configuracao(
        cls,
        guardrails: Mapping[str, Any],
        limites: Mapping[str, Any],
        termos_proibidos: Sequence[str] = (),
        **extra: Any,
    ) -> ConfigGuardrails:
        """Monta a partir de ``guardrails`` e ``limites`` da configuração efetiva.

        PII, termos proibidos e limite de frases ficam sempre ligados (Req 35.7).
        """
        return cls(
            termos_proibidos=tuple(termos_proibidos),
            emojis_permitidos=bool(guardrails.get("emojis", False)),
            max_frases=int(limites.get("max_frases", MAX_FRASES_PADRAO)),
            **extra,
        )


@dataclass(frozen=True)
class FalhaGuardrail:
    """Uma violação. ``detalhe`` nunca traz o texto reprovado nem o valor encontrado."""

    regra: str
    campo: str
    detalhe: str = ""


@dataclass(frozen=True)
class ResultadoValidacao:
    aprovado: bool
    falhas: tuple[FalhaGuardrail, ...] = ()
    #: Saída já convertida de JSON. ``None`` quando reprovada.
    saida: Any = None

    @property
    def regras(self) -> tuple[str, ...]:
        """Regras violadas, sem repetição, na ordem em que apareceram."""
        return tuple(dict.fromkeys(f.regra for f in self.falhas))


# ----------------------------------------------------------------------------------------------
# Validação
# ----------------------------------------------------------------------------------------------


def _textos(no: object, caminho: str = "") -> Iterator[tuple[str, str]]:
    """Gera ``(caminho, texto)`` para cada string do JSON, sem olhar chaves."""
    if isinstance(no, str):
        yield caminho or "texto", no
    elif isinstance(no, Mapping):
        for chave, valor in no.items():
            yield from _textos(valor, f"{caminho}/{chave}" if caminho else str(chave))
    elif isinstance(no, list):
        for i, item in enumerate(no):
            yield from _textos(item, f"{caminho}/{i}" if caminho else str(i))


def _numeros_json(no: object, caminho: str = "") -> Iterator[tuple[str, Decimal]]:
    """Gera ``(caminho, valor)`` para cada número JSON (não booleano) da saída."""
    if isinstance(no, bool):
        return
    if isinstance(no, int | float):
        valor = _decimal(str(no))
        if valor is not None and valor.is_finite():
            yield caminho or "numero", valor
    elif isinstance(no, Mapping):
        for chave, valor in no.items():
            yield from _numeros_json(valor, f"{caminho}/{chave}" if caminho else str(chave))
    elif isinstance(no, list):
        for i, item in enumerate(no):
            yield from _numeros_json(item, f"{caminho}/{i}" if caminho else str(i))


def _falhas_de_numeros_json(
    objeto: object, config: ConfigGuardrails, permitidos: frozenset[Decimal]
) -> list[FalhaGuardrail]:
    """Número JSON fora da entrada reprova, salvo campo declarado livre (Req 2.4, 35.3)."""
    livres = set(config.campos_numericos_livres)
    return [
        FalhaGuardrail(NUMERO_AUSENTE, caminho, "1 número(s) fora da entrada")
        for caminho, valor in _numeros_json(objeto)
        if _folha(caminho) not in livres and _normalizado(valor) not in permitidos
    ]


def _sem_indices(caminho: str) -> str:
    return "/".join(p for p in caminho.split("/") if not p.isdigit())


def _folha(caminho: str) -> str:
    partes = _sem_indices(caminho).split("/")
    return partes[-1] if partes else caminho


def _falhas_do_texto(
    texto: str, campo: str, config: ConfigGuardrails, permitidos: frozenset[Decimal]
) -> list[FalhaGuardrail]:
    falhas: list[FalhaGuardrail] = []
    if tem_caractere_invisivel(texto, emojis_permitidos=config.emojis_permitidos):
        falhas.append(FalhaGuardrail(CARACTERE_INVISIVEL, campo))
    for categoria in categorias_de_pii(limpar_texto(texto)):
        falhas.append(FalhaGuardrail(PII, campo, categoria))
    if vaza_instrucao(texto):
        falhas.append(FalhaGuardrail(VAZAMENTO_INSTRUCAO, campo))
    if termos_encontrados(texto, config.termos_proibidos):
        falhas.append(FalhaGuardrail(TERMO_PROIBIDO, campo, "termo da lista proibida"))
    if not config.emojis_permitidos and tem_emoji(texto):
        falhas.append(FalhaGuardrail(EMOJI, campo))
    faltando = numeros_ausentes(texto, permitidos)
    if faltando:
        falhas.append(
            FalhaGuardrail(NUMERO_AUSENTE, campo, f"{faltando} número(s) fora da entrada")
        )
    return falhas


def _permitidos(entrada: object, config: ConfigGuardrails) -> frozenset[Decimal]:
    extras = {
        _normalizado(Decimal(str(n))) for n in config.numeros_extras if not isinstance(n, bool)
    }
    return numeros_da_entrada(entrada) | extras


def _falhas_de_tamanho(
    textos: Sequence[tuple[str, str]], config: ConfigGuardrails
) -> list[FalhaGuardrail]:
    frases: dict[str, int] = {}
    caracteres: dict[str, int] = {}
    for caminho, texto in textos:
        chave = _sem_indices(caminho)
        frases[chave] = frases.get(chave, 0) + contar_frases(texto)
        caracteres[chave] = caracteres.get(chave, 0) + len(texto)
    falhas = [
        FalhaGuardrail(LIMITE_FRASES, chave, f"{total} frases, limite {limite}")
        for chave, total in frases.items()
        if total > (limite := config.max_frases_por_campo.get(_folha(chave), config.max_frases))
    ]
    falhas += [
        FalhaGuardrail(LIMITE_CARACTERES, chave, f"{total} caracteres, limite {teto}")
        for chave, total in caracteres.items()
        if (teto := config.max_caracteres_por_campo.get(_folha(chave))) is not None and total > teto
    ]
    total_geral = sum(caracteres.values())
    if config.max_caracteres_total is not None and total_geral > config.max_caracteres_total:
        falhas.append(
            FalhaGuardrail(
                LIMITE_CARACTERES,
                "(total)",
                f"{total_geral} caracteres, limite {config.max_caracteres_total}",
            )
        )
    return falhas


def validar_texto(
    texto: str,
    entrada: object = None,
    config: ConfigGuardrails | None = None,
    campo: str = "texto",
) -> ResultadoValidacao:
    """Aplica os guardrails a um texto solto, como uma frase do streaming do chat (R-14)."""
    cfg = config or ConfigGuardrails()
    falhas = _falhas_do_texto(texto, campo, cfg, _permitidos(entrada, cfg))
    falhas += _falhas_de_tamanho([(campo, texto)], cfg)
    return ResultadoValidacao(not falhas, tuple(falhas), texto if not falhas else None)


def _recusar_constante(nome: str) -> Any:
    """``NaN`` e ``Infinity`` não são JSON válido para a saída (achado 24)."""
    raise ValueError(nome)


def validar_saida(
    texto: str,
    *,
    esquema: Mapping[str, Any] | None,
    entrada: object = None,
    config: ConfigGuardrails | None = None,
    recursos_esquema: Mapping[str, Mapping[str, Any]] | None = None,
) -> ResultadoValidacao:
    """Valida a saída de um provedor: JSON, esquema do subagente e guardrails (Req 35.2, 35.3).

    Sem ``esquema`` a saída é texto livre. Com ``esquema`` ela precisa ser JSON que o satisfaz.
    A saída só é devolvida em ``saida`` quando aprovada em tudo.
    """
    cfg = config or ConfigGuardrails()
    if esquema is None:
        return validar_texto(texto, entrada, cfg)
    try:
        objeto = json.loads(texto, parse_constant=_recusar_constante)
    except (ValueError, RecursionError):
        return ResultadoValidacao(False, (FalhaGuardrail(JSON_INVALIDO, "(raiz)"),))
    desvios = erros_de_esquema(objeto, esquema, recursos_esquema)
    if desvios:
        do_esquema = tuple(FalhaGuardrail(ESQUEMA, *d.split(": ", 1)) for d in desvios)
        return ResultadoValidacao(False, do_esquema)
    permitidos = _permitidos(entrada, cfg)
    textos = list(_textos(objeto))
    falhas: list[FalhaGuardrail] = []
    for caminho, valor in textos:
        falhas += _falhas_do_texto(valor, caminho, cfg, permitidos)
    falhas += _falhas_de_numeros_json(objeto, cfg, permitidos)
    falhas += _falhas_de_tamanho(textos, cfg)
    return ResultadoValidacao(not falhas, tuple(falhas), objeto if not falhas else None)
