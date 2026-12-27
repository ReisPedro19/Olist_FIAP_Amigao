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

* Guarda do preço (Property 60, Req 8.5, 8.9): opcional, por ``ConfigGuardrails.guarda_preco``.
  Ver ``GuardaPreco`` para a definição exata de "citar o Preco_Alvo como sugestão".
* Conteúdos proibidos de um subagente (``ConfigGuardrails.conteudos_proibidos``): padrões sobre o
  texto já normalizado, com a categoria no log e nunca o trecho.
* Vazamento do prompt versionado (``ConfigGuardrails.instrucoes_protegidas``): o Gateway põe ali as
  ``instrucoes`` da requisição. A janela é maior que a da instrução de sistema (ver
  ``PALAVRAS_VAZAMENTO_INSTRUCOES``).
A lista de termos proibidos vem da tabela ``sinteticos_termos`` (Req 13.6). A camada ``llm`` não
importa ``dados`` (ADR-003), então o chamador carrega a lista e a passa em ``ConfigGuardrails``.
"""

from __future__ import annotations

import json
import math
import re
import unicodedata
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from functools import lru_cache
from typing import Any, Final

from olist.llm.delimitacao import INSTRUCAO_SISTEMA
from olist.llm.esquema import erros_de_esquema

# Os padrões de PII vivem em ``observabilidade.padroes_pii``, que o Mascarador_PII (``agentes``)
# também usa: é a única camada que ``agentes`` e ``llm`` podem importar (ADR-003).
from olist.observabilidade.padroes_pii import (
    categorias_de_pii as categorias_de_pii,
)
from olist.observabilidade.padroes_pii import (
    limpar_para_comparar,
    tem_invisivel,
)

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
PRECO_FORA_DO_ALVO: Final = "preco_fora_do_alvo"
CONTEUDO_PROIBIDO: Final = "conteudo_proibido"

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


def limpar_texto(texto: str) -> str:
    """Cópia do texto para comparar termos e PII (achados 12 e 42).

    Definição única em ``observabilidade.padroes_pii``: NFKC, sem caractere invisível e com
    homóglifos trocados por letras latinas.
    """
    return limpar_para_comparar(texto)


def tem_caractere_invisivel(texto: str, *, emojis_permitidos: bool = False) -> bool:
    """Há caractere invisível ou sem valor visual (``padroes_pii.eh_invisivel``)?

    U+200D e U+FE0F, ligador e seletor de emoji, valem só se emojis são permitidos. O texto é
    conferido como veio e depois de NFKC (que leva U+FFA0 a U+3164, por exemplo).
    """
    return tem_invisivel(texto, emojis_permitidos=emojis_permitidos) or tem_invisivel(
        unicodedata.normalize("NFKC", texto), emojis_permitidos=emojis_permitidos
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


#: Janela para o prompt versionado. Maior que a da instrução de sistema porque o texto legítimo do
#: subagente repete frases curtas que o prompt manda dizer (por exemplo, "o preço está fora da
#: faixa dos últimos 90 dias", 10 palavras). Copiar 12 palavras seguidas já expõe o prompt.
PALAVRAS_VAZAMENTO_INSTRUCOES: Final = 12


@lru_cache(maxsize=16)
def _trechos_de(instrucoes: str) -> frozenset[tuple[str, ...]]:
    palavras = _palavras(instrucoes)
    n = PALAVRAS_VAZAMENTO_INSTRUCOES
    return frozenset(tuple(palavras[i : i + n]) for i in range(len(palavras) - n + 1))


def vaza_instrucoes_versionadas(texto: str, instrucoes: str | None) -> bool:
    """O texto repete ``PALAVRAS_VAZAMENTO_INSTRUCOES`` palavras seguidas do prompt versionado?"""
    if not instrucoes:
        return False
    trechos = _trechos_de(instrucoes)
    palavras = _palavras(texto)
    n = PALAVRAS_VAZAMENTO_INSTRUCOES
    return any(tuple(palavras[i : i + n]) in trechos for i in range(len(palavras) - n + 1))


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
#: Grupo de milhar não começa com zero: "0,125" e "0.500" só têm a leitura decimal (#400).
_MILHAR_PT: Final = re.compile(r"[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?")
_MILHAR_EN: Final = re.compile(r"[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?")
_SIMPLES_PT: Final = re.compile(r"\d+,\d+")
_SIMPLES_EN: Final = re.compile(r"\d+\.\d+")


def _decimal(texto: str) -> Decimal | None:
    try:
        return Decimal(texto)
    except InvalidOperation:
        return None


def valores_do_token(token: str) -> set[Decimal]:
    """Valores possíveis de um número escrito em formato pt-BR ou internacional.

    Token com leitura de milhar ("1.000", "1,000", "2,500") não ganha também a leitura de três
    casas decimais (1,000 e 2,5). Com as duas, o número passava em ``numeros_ausentes`` por
    qualquer uma: 1 na entrada liberava "1.000 unidades" na saída, e "1.000" na entrada liberava
    "1" (Req 2.4, issue #400). Fica a leitura de milhar. Três casas sem leitura de milhar
    continuam valendo ("0,125", "1.2345").
    """
    interpretacoes: list[str] = []
    if token.isdigit():
        interpretacoes.append(token)
    if _MILHAR_PT.fullmatch(token):
        interpretacoes.append(token.replace(".", "").replace(",", "."))
    if _MILHAR_EN.fullmatch(token):
        interpretacoes.append(token.replace(",", ""))
    if not interpretacoes:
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
    """Todo número presente na entrada estruturada, inclusive os escritos dentro de textos.

    Os textos da entrada passam por NFKC, como a saída em ``numeros_ausentes``: as duas pontas
    são comparadas no mesmo formato ("m²" na entrada libera o "2" de "m²" na saída).
    """
    achados: set[Decimal] = set()

    def visitar(no: object) -> None:
        if isinstance(no, bool) or no is None:
            return
        if isinstance(no, int | float | Decimal):
            valor = _decimal(str(no))
            if valor is not None and valor.is_finite():
                achados.add(_normalizado(valor))
        elif isinstance(no, str):
            for token, _ in _numeros_em_texto(unicodedata.normalize("NFKC", no)):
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
    """Quantos números do texto não existem na entrada (Req 2.4).

    O texto passa por NFKC antes da busca: algarismo sobrescrito, subscrito ou circulado ("¹",
    "₂", "③") vira o algarismo comum e não escapa da regra (achado da tarefa 20.1).
    """
    ausentes = 0
    for token, percentual in _numeros_em_texto(unicodedata.normalize("NFKC", texto)):
        valores = {_normalizado(v) for v in valores_do_token(token)}
        if percentual:
            valores |= {_normalizado(v / 100) for v in valores}
        if not valores & permitidos:
            ausentes += 1
    return ausentes


# ----------------------------------------------------------------------------------------------
# Guarda do preço (Property 60) e conteúdos proibidos
# ----------------------------------------------------------------------------------------------
_DUAS_CASAS: Final = Decimal("0.01")
_TOKEN_NUMERICO: Final = re.compile(r"\d(?:[\d.,]*\d)?")
_FRONTEIRA_DE_ORACAO: Final = re.compile(r"[.!?…](?=\s|$)|[;\n]|(?<!\d),|,(?!\d)")
_DECIMAL_NO_FIM: Final = re.compile(r"[.,]\d{1,2}$")
_EXTENSO: Final = re.compile(r"\b([a-z]+)\s+(?:reais|real|centavos?)\b")
_PALAVRAS_QUE_NAO_SAO_VALOR: Final = frozenset(
    {"em", "de", "do", "da", "dos", "das", "o", "a", "os", "as", "e", "ou", "por", "no", "na"}
    | {"nos", "nas"}
)
#: Palavra (normalizada) que, antes ou logo depois de um valor, o apresenta como sugestão. Prefixo.
_RADICAIS_DE_SUGESTAO: Final = (
    "sugest", "sugir", "recomend", "ideal", "ajust", "cobr", "precific", "defin", "usar", "use",
    "utiliz", "coloq", "coloc", "troque", "mude", "mudar", "baixe", "baixar", "subir", "suba",
    "aument", "reduz", "anunci", "vender", "adot", "fix", "pong", "opt", "melhor", "alvo",
    "meta", "dever", "pratique", "praticar",
)  # fmt: skip
_PALAVRAS_DE_PRECO: Final = ("preco", "valor", "custo", "custa", "centavo")
_UNIDADES: Final = (
    "dia", "venda", "pedido", "iten", "item", "produto", "unidade", "seller", "vendedor", "vez",
    "ano", "mes", "semana", "hora", "cadastro", "categoria", "amostra", "registro", "compra",
    "avalia", "por cento",
)  # fmt: skip
#: Quantas palavras depois do valor ainda contam como "apresentado como" ("R$ 100 é o ideal").
_PALAVRAS_APOS_O_VALOR: Final = 3


@dataclass(frozen=True)
class ApoioMonetario:
    """Valores legítimos do contexto que não são o Preco_Alvo (faixa p25 e p75, frete).

    ``ancoras`` são palavras (sem acento, em minúsculas) das quais ao menos uma precisa estar na
    mesma oração do valor, para o valor aparecer descrevendo o que é ("faixa", "frete").
    """

    rotulo: str
    valores: tuple[Decimal, ...]
    ancoras: tuple[str, ...]


@dataclass(frozen=True)
class GuardaPreco:
    """Regra do preço do Amigão (Property 60, Req 8.5, 8.9, 8.10, 8.11).

    **O que é um valor monetário no texto.** Um número é monetário quando (a) vem depois de ``R$``
    ou ``BRL`` ou antes de ``reais``/``real``/``centavos``, (b) termina em separador decimal com
    uma ou duas casas ("89,90", "89.9"), ou (c) é inteiro ou milhar e a oração tem ``R$``,
    ``reais`` ou uma palavra de preço ou de sugestão ("coloque 90"). Número seguido de ``%`` ou de
    unidade (dias, vendas, pedidos) não é monetário. Valor por extenso ("noventa reais") é
    reprovado sempre, porque não dá para comparar.

    **O que é aceito.** Um valor monetário passa só se (1) for igual ao Preco_Alvo, com o mesmo
    valor das duas casas do SQL (``89.9``, ``89,90`` e ``R$ 89,90`` valem para ``89.90``, mas
    ``89,899`` e ``90`` não valem; "R$ 1.000" é mil e não vale para ``1.00``), ou (2) for um
    valor de apoio do contexto, a oração trouxer a âncora do apoio e o valor não vier apresentado
    como sugestão. Leitura com três casas ou mais é descartada. Todo o resto reprova, inclusive
    um valor que existe no contexto (p25, p75, frete) usado como sugestão e o preço do seller.

    **Apresentado como sugestão.** Há uma palavra de sugestão (radicais em
    ``_RADICAIS_DE_SUGESTAO``: "sugerido", "recomendo", "ideal", "coloque"...) entre o valor
    monetário anterior (ou o começo da oração) e o valor, ou nas ``_PALAVRAS_APOS_O_VALOR``
    palavras seguintes. A oração acaba em ponto final, ``!``, ``?``, ``;``, quebra de linha
    ou vírgula fora de número.

    **Limite assumido (falha fechada).** A regra é lexical. Frase que não passa por ela mesmo
    sendo inocente, como ``0,82`` sem ``%`` ou um valor de apoio sem a âncora na oração, reprova e
    o S6 cai no Texto_Padrao. Preço escrito de forma que nenhuma das regras acima enxerga (dígitos
    por extenso sem "reais") não é decidível por regex: o prompt proíbe e o guardrail
    ``numero_ausente`` cobre o resto.

    ``preco_alvo`` ``None`` (Req 8.11) reprova qualquer valor monetário que não seja de apoio.
    """

    preco_alvo: Decimal | None
    apoios: tuple[ApoioMonetario, ...] = ()

    def _eh_alvo(self, valores: set[Decimal]) -> bool:
        if self.preco_alvo is None:
            return False
        alvo = self.preco_alvo
        alvo2 = alvo.quantize(_DUAS_CASAS, rounding=ROUND_HALF_UP)
        return any(v in (alvo, alvo2) for v in valores)

    def _apoios_de(self, valores: set[Decimal]) -> tuple[ApoioMonetario, ...]:
        """Todos os apoios que têm o valor. Um mesmo valor pode ser, ao mesmo tempo, o frete e
        um percentil da faixa: olhar só o primeiro exigiria a âncora errada ("faixa" numa frase
        sobre o frete) e reprovaria uma frase legítima."""
        casados = []
        for apoio in self.apoios:
            quantizados = {v.quantize(_DUAS_CASAS, rounding=ROUND_HALF_UP) for v in apoio.valores}
            if any(v in quantizados for v in valores):
                casados.append(apoio)
        return tuple(casados)

    def violacoes(self, texto: str) -> list[str]:
        """Detalhes (sem o texto nem o valor) de cada violação encontrada em ``texto``."""
        limpo = limpar_texto(texto)
        achados = list(_monetarios(limpo))
        detalhes: list[str] = []
        for i, (ini, fim, token) in enumerate(achados):
            valores = _valores_monetarios(token)
            if not valores:
                detalhes.append("valor ilegível")
                continue
            if self._eh_alvo(valores):
                continue
            apoios = self._apoios_de(valores)
            if not apoios:
                detalhes.append("valor monetário diferente do Preco_Alvo")
                continue
            ant = achados[i - 1][1] if i else 0
            prox = achados[i + 1][0] if i + 1 < len(achados) else len(limpo)
            c_ini, c_fim = _oracao(limpo, ini, fim)
            oracao = normalizar(limpo[c_ini:c_fim])
            if not any(a in oracao for apoio in apoios for a in apoio.ancoras):
                detalhes.append("valor de apoio sem âncora")
                continue
            antes = _palavras(limpo[max(c_ini, ant) : ini])
            depois = _palavras(limpo[fim : min(c_fim, prox)])[:_PALAVRAS_APOS_O_VALOR]
            if any(_eh_sugestao(p) for p in (*antes, *depois)):
                detalhes.append("valor de apoio apresentado como sugestão")
        for m in _EXTENSO.finditer(normalizar(limpo)):
            if m.group(1) not in _PALAVRAS_QUE_NAO_SAO_VALOR:
                detalhes.append("valor por extenso")
        return detalhes


def _valores_monetarios(token: str) -> set[Decimal]:
    """Leituras de ``token`` que podem ser um valor em reais: no máximo duas casas decimais.

    Valor em reais não tem três casas. ``valores_do_token`` já lê "1.000" e "1,000" só como mil
    (#400), o que impede "R$ 1.000" de passar como o Preco_Alvo de R$ 1,00 (Property 60). Este
    filtro tira as leituras de três casas ou mais que sobram sem milhar ("0,125", "1,0001"). Token
    só com essas leituras fica sem valor e reprova.
    """
    return {
        _normalizado(v)
        for v in valores_do_token(token)
        if isinstance(expoente := v.as_tuple().exponent, int) and expoente >= -2
    }


def _eh_sugestao(palavra: str) -> bool:
    return palavra.startswith(_RADICAIS_DE_SUGESTAO)


def _oracao(texto: str, ini: int, fim: int) -> tuple[int, int]:
    comeco, termino = 0, len(texto)
    for m in _FRONTEIRA_DE_ORACAO.finditer(texto):
        if m.end() <= ini:
            comeco = m.end()
        elif m.start() >= fim:
            termino = m.start()
            break
    return comeco, termino


def _tem_unidade(depois: str) -> bool:
    base = normalizar(depois).lstrip()
    return base.startswith(_UNIDADES)


def _monetarios(texto: str) -> Iterator[tuple[int, int, str]]:
    """Gera ``(inicio, fim, token)`` de cada número do texto que conta como valor monetário."""
    for m in _TOKEN_NUMERICO.finditer(texto):
        ini, fim, token = m.start(), m.end(), m.group()
        antes = texto[:ini].rstrip().casefold()
        depois = texto[fim:].lstrip()
        if depois.startswith("%") or normalizar(depois).startswith("por cento"):
            continue
        marcado = antes.endswith(("r$", "brl", "$")) or normalizar(depois).startswith(
            ("reais", "real", "centavo")
        )
        if marcado or _DECIMAL_NO_FIM.search(token):
            yield ini, fim, token
            continue
        if _tem_unidade(depois):
            continue
        c_ini, c_fim = _oracao(texto, ini, fim)
        oracao = normalizar(texto[c_ini:c_fim])
        palavras = _palavras(oracao)
        if "r$" in oracao or any(
            p in {"real", "reais"} or p.startswith(_PALAVRAS_DE_PRECO) or _eh_sugestao(p)
            for p in palavras
        ):
            yield ini, fim, token


@dataclass(frozen=True)
class ConteudoProibido:
    """Categoria de conteúdo que um subagente não pode escrever, como padrão regex.

    ``padrao`` roda sobre o texto normalizado (``normalizar``: minúsculas, sem acento, sem
    invisível, homóglifos trocados), então escreva-o sem acento. ``negavel`` aceita o trecho
    quando uma palavra de negação ("não", "nem", "sem", "nunca", "jamais") aparece nas 3 palavras
    anteriores, como em "não é uma garantia". ``caixa_original`` roda o padrão no texto limpo com
    a caixa original (siglas de UF).
    """

    categoria: str
    padrao: str
    negavel: bool = False
    caixa_original: bool = False

    def encontrou(self, limpo: str, normalizado: str) -> bool:
        alvo = limpo if self.caixa_original else normalizado
        for m in re.finditer(self.padrao, alvo):
            if not self.negavel:
                return True
            antes = re.sub(r"\bsem\s+duvidas?\b", " ", alvo[: m.start()])
            if not set(_ultimas_palavras(antes)) & _NEGACOES:
                return True
        return False


_NEGACOES: Final = frozenset({"nao", "nem", "sem", "nunca", "jamais"})


def _ultimas_palavras(texto: str, n: int = 3) -> list[str]:
    return re.findall(r"\w+", texto)[-n:]


def categorias_proibidas(texto: str, conteudos: Iterable[ConteudoProibido]) -> list[str]:
    """Categorias de ``conteudos`` que o texto viola, sem repetição e sem o trecho."""
    limpo = limpar_texto(texto)
    base = normalizar(texto)
    return list(dict.fromkeys(c.categoria for c in conteudos if c.encontrou(limpo, base)))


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
    #: Guarda do preço (Property 60). ``None`` desliga.
    guarda_preco: GuardaPreco | None = None
    #: Conteúdos que o subagente não pode escrever, por categoria (Req 8.9).
    conteudos_proibidos: Sequence[ConteudoProibido] = ()
    #: Prompt versionado cujo texto não pode vazar na saída. O Gateway preenche com as
    #: ``instrucoes`` da requisição. Fora do ``repr`` para não ir a log.
    instrucoes_protegidas: str | None = field(default=None, repr=False)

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
    if vaza_instrucao(texto) or vaza_instrucoes_versionadas(texto, config.instrucoes_protegidas):
        falhas.append(FalhaGuardrail(VAZAMENTO_INSTRUCAO, campo))
    if config.guarda_preco is not None:
        for detalhe in dict.fromkeys(config.guarda_preco.violacoes(texto)):
            falhas.append(FalhaGuardrail(PRECO_FORA_DO_ALVO, campo, detalhe))
    for categoria in categorias_proibidas(texto, config.conteudos_proibidos):
        falhas.append(FalhaGuardrail(CONTEUDO_PROIBIDO, campo, categoria))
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


def _numero_finito(texto: str) -> float:
    """``1e999`` vira infinito ao ler como ``float``: número não finito não é saída válida."""
    valor = float(texto)
    if not math.isfinite(valor):
        raise ValueError(texto)
    return valor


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
        objeto = json.loads(texto, parse_constant=_recusar_constante, parse_float=_numero_finito)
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
