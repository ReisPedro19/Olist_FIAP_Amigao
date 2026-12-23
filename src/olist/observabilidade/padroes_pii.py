"""Padrões de PII compartilhados entre o Mascarador_PII (``agentes``) e os guardrails (``llm``).

Motivo da extração (ADR-003): ``agentes`` só importa ``llm.gateway`` e ``llm`` não importa
``agentes``, então nenhuma das duas camadas alcança a outra. ``observabilidade`` é a única
camada que as duas podem importar, e este módulo não tem estado nem dependência. Assim os
padrões de e-mail, CPF, CNPJ, telefone, CEP, endereço, identificador de 32 hexadecimais e
número longo ficam numa fonte única: o que o Mascarador remove é o que o guardrail reprova.

Nomes de pessoa não entram aqui, porque não há padrão para eles. O Mascarador os trata com
listas e regras próprias (``agentes.comum.mascarador_pii``).

Os padrões não sabem de ``cliente_pseudo`` nem de ``order_id``: o identificador de 32
hexadecimais é PII para o guardrail de saída. Quem precisa preservar esses dois valores
(o Mascarador) protege os trechos antes de aplicar os padrões.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Final

PADROES_PII: Final[tuple[tuple[str, re.Pattern[str]], ...]] = (
    ("email", re.compile(r"[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63}){1,8}")),
    ("cnpj", re.compile(r"(?<!\d)\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}(?!\d)")),
    ("cpf", re.compile(r"(?<!\d)\d{3}\.?\d{3}\.?\d{3}-?\d{2}(?!\d)")),
    ("telefone", re.compile(r"\+55[\s-]?\(?\d{2}\)?[\s-]?9?\d{4}[\s-]?\d{4}(?!\d)")),
    ("telefone", re.compile(r"\(\d{2}\)\s?9?\d{4}[\s-]?\d{4}(?!\d)")),
    ("telefone", re.compile(r"(?<!\d)\d{2}[\s-]?9\d{4}[\s-]?\d{4}(?!\d)")),
    # telefone com pontos e/ou sem DDD: "11.91234.5678", "91234-5678" (revisão de segurança)
    (
        "telefone",
        re.compile(
            r"(?<![\w.,])\d{2}[\s.\u00a0-]{1,2}9?\d{4}(?:[\s.\u00a0-]{1,2})?\d{4}(?![\w]|[.,]\d)"
        ),
    ),
    ("telefone", re.compile(r"(?<![\w.,])9\d{4}[\s.\u00a0-]{0,2}\d{4}(?![\w]|[.,]\d)")),
    # celular com o 9 separado: "9 1234 5678", "9.1234.5678" (achado B-1)
    (
        "telefone",
        re.compile(r"(?<![\w.,])9[\s.\u00a0-]{1,2}\d{4}[\s.\u00a0-]{1,2}\d{4}(?![\w]|[.,]\d)"),
    ),
    # 11 dígitos com qualquer separador entre eles: "123 456 789 09", "123-456-789.09"
    ("cpf", re.compile(r"(?<![\w.,])\d(?:[\s.\-]?\d){10}(?![\w]|[.,]\d)")),
    ("cep", re.compile(r"(?<!\d)\d{5}-\d{3}(?!\d)")),
    # CEP sem hífen: com separador ("01310 100") ou com o rótulo ("CEP 01310100")
    ("cep", re.compile(r"(?<![\w.,])\d{5}[\s.]\d{3}(?![\w]|[.,]\d)")),
    ("cep", re.compile(r"\bcep\b[^\d\n]{0,4}\d{2}\.?\d{3}[-.\s]?\d{3}(?!\d)", re.IGNORECASE)),
    # pseudônimo do cliente, mesmo curto ou truncado: "cp1_abcd1234"
    ("identificador", re.compile(r"\bcp1_[0-9a-f]", re.IGNORECASE)),
    # 32 ou mais hexadecimais, com ou sem hífens entre eles (UUID 8-4-4-4-12, achado 43; hash
    # maior que o id também é identificador)
    (
        "identificador",
        re.compile(r"(?<![0-9a-f])(?:[0-9a-f]-?){31}[0-9a-f](?![0-9a-f])", re.IGNORECASE),
    ),
    (
        "identificador",
        # mais de 32: só com algum dígito, para "aaaa..." e palavras longas não serem hash
        re.compile(
            r"(?<![0-9a-f])(?=[0-9a-f-]{0,300}\d)(?:[0-9a-f]-?){32,}[0-9a-f](?![0-9a-f])",
            re.IGNORECASE,
        ),
    ),
    ("numero_longo", re.compile(r"(?<!\d)\d{10,}")),
    (
        "endereco",
        re.compile(
            r"\b(?:rua|avenida|av\.?|alameda|travessa|rodovia|estrada|pra[cç]a)\s{1,8}"
            r"[^\n,.;]{2,60},?\s{0,8}(?:n[º°o.]?\s{0,8})?\d+",
            re.IGNORECASE,
        ),
    ),
)


_PADRAO_EMAIL: Final = PADROES_PII[0][1]
_ARROBA_POR_EXTENSO: Final = re.compile(
    r"\s{0,3}(?:[{(\[]\s{0,2}at\s{0,2}[})\]]|\(arroba\)|-at-)\s{0,3}|\s{1,3}\(?arroba\)?\s{1,3}",
    re.IGNORECASE,
)
_ESPACOS_NO_ARROBA: Final = re.compile(r"\s{1,3}@\s{0,3}|@\s{1,3}")
# "dot" solto só entra aqui porque a troca só roda quando já há "@" (ou "arroba", "[at]") no texto.
_PONTO_POR_EXTENSO: Final = re.compile(
    r"\s{0,3}(?:[{(\[]\s{0,2}(?:dot|\.)\s{0,2}[})\]]|\(ponto\)|-dot-)\s{0,3}"
    r"|\s{1,3}(?:\(?ponto\)?|dot)\s{1,3}",
    re.IGNORECASE,
)
_PONTO_ESPACADO: Final = re.compile(r"(?<=\w)\s{1,3}\.\s{1,3}(?=\w)")


def normalizar_email_disfarcado(texto: str) -> str:
    """Troca ``[at]``, ``{at}``, ``(arroba)``, ``-at-``, `` arroba ``, ``[dot]``, ``[.]``, ``(.)``,
    ``(ponto)``, `` ponto ``, `` dot `` e espaços (inclusive quebra de linha) ao redor de ``@`` e
    ``.`` pelo caractere real. As trocas de ponto só valem se houver ``@`` (assim
    "o ponto de venda" fica como está). Serve só para detectar, nunca para mostrar."""
    t = _ARROBA_POR_EXTENSO.sub("@", texto)
    if "@" not in t:
        return t
    t = _ESPACOS_NO_ARROBA.sub("@", t)
    t = _PONTO_POR_EXTENSO.sub(".", t)
    return _PONTO_ESPACADO.sub(".", t)


def categorias_de_pii(texto: str) -> list[str]:
    """Categorias de PII encontradas no texto (sem repetir o valor encontrado)."""
    achadas: list[str] = []
    for categoria, padrao in PADROES_PII:
        if padrao.search(texto) and categoria not in achadas:
            achadas.append(categoria)
    if "email" not in achadas and _PADRAO_EMAIL.search(normalizar_email_disfarcado(texto)):
        achadas.insert(0, "email")
    return achadas


# ----------------------------------------------------------------------------------------------
# Caractere invisível ou sem valor visual (achados 12, 42 e 43)
# ----------------------------------------------------------------------------------------------
# Definição ÚNICA. Alimenta a cópia limpa dos guardrails (termos e PII), a regra
# ``caractere_invisivel``, ``llm.delimitacao.neutralizar`` e o Mascarador_PII, para os quatro
# nunca divergirem.

#: Espaço comum, quebra de linha e tabulação: únicos "brancos" que ficam.
_BRANCOS_MANTIDOS: Final = " \n\t"

#: Categorias que nunca têm valor visual: formato, controle e todos os separadores.
_CATEGORIAS_INVISIVEIS: Final = frozenset({"Cf", "Cc", "Zs", "Zl", "Zp"})

#: Faixas de caracteres sem forma que o Unicode não põe nas categorias acima: preenchedores
#: hangul, braille vazio, vogais inerentes khmer, seletores de variação, marca de combinação
#: sem efeito, ligador de grafema e etiquetas.
FAIXAS_INVISIVEIS: Final[tuple[tuple[int, int], ...]] = (
    (0x034F, 0x034F),  # combining grapheme joiner (Mn)
    (0x115F, 0x1160),  # preenchedores hangul choseong e jungseong (Lo)
    (0x17B4, 0x17B5),  # vogais inerentes khmer (Mn)
    (0x180B, 0x180F),  # seletores de variação mongóis e U+180E (Mn, Cf)
    (0x2060, 0x206F),  # junção de palavra, operadores invisíveis e controles obsoletos
    (0x2800, 0x2800),  # braille vazio (So)
    (0x3164, 0x3164),  # preenchedor hangul (Lo)
    (0xFE00, 0xFE0F),  # seletores de variação
    (0xFFA0, 0xFFA0),  # preenchedor hangul de meia largura (Lo)
    (0xE0000, 0xE007F),  # etiquetas
    (0xE0100, 0xE01EF),  # seletores de variação suplementares
)

#: Com emojis permitidos, o ligador (ZWJ) e os seletores de emoji e de texto são legítimos.
_LIGADORES_DE_EMOJI: Final = frozenset({0x200D, 0xFE0E, 0xFE0F})


def eh_invisivel(c: str) -> bool:
    """O caractere é invisível ou sem valor visual? (Não cobre a marca de combinação sem base.)

    Cobre as categorias Cf, Cc e Zs/Zl/Zp (menos espaço comum, ``\\n`` e ``\\t``) e as
    faixas de ``FAIXAS_INVISIVEIS``.
    """
    if c in _BRANCOS_MANTIDOS:
        return False
    if unicodedata.category(c) in _CATEGORIAS_INVISIVEIS:
        return True
    cp = ord(c)
    return any(ini <= cp <= fim for ini, fim in FAIXAS_INVISIVEIS)


def _marcar_invisiveis(texto: str, emojis_permitidos: bool) -> list[bool]:
    """Para cada caractere, é invisível? Marca de combinação (Mn, Me) sem base visível também."""
    marcas: list[bool] = []
    base_visivel = False
    for c in texto:
        if emojis_permitidos and ord(c) in _LIGADORES_DE_EMOJI:
            marcas.append(False)
            continue
        if eh_invisivel(c):
            marcas.append(True)
            base_visivel = False
        elif unicodedata.category(c) in ("Mn", "Me"):
            marcas.append(not base_visivel)
        else:
            marcas.append(False)
            base_visivel = not c.isspace()
    return marcas


def tem_invisivel(texto: str, *, emojis_permitidos: bool = False) -> bool:
    """Há caractere invisível ou sem valor visual no texto?"""
    return any(_marcar_invisiveis(texto, emojis_permitidos))


def remover_invisiveis(texto: str) -> str:
    """O texto sem caracteres invisíveis (inclui o ligador de emoji)."""
    marcas = _marcar_invisiveis(texto, False)
    return "".join(c for c, invisivel in zip(texto, marcas, strict=True) if not invisivel)


HOMOGLIFOS: Final = str.maketrans(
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
        # letras latinas fora do ASCII que NFKC não leva a ASCII (achado 42)
        "\u0131": "i",  # i sem ponto
        "\u0261": "g",  # g de uma perna só
        "\u0251": "a",  # a de uma perna só
        "\u017f": "s",  # s longo (NFKC já o leva a "s")
        "\u212a": "K",  # sinal Kelvin (NFKC já o leva a "K")
    }
)


def limpar_para_comparar(texto: str) -> str:
    """NFKC, sem invisíveis e com homóglifos trocados por letras latinas.

    NFKC leva largura plena, parcial e letras matemáticas a ASCII. O resultado serve para
    comparar termos proibidos e achar PII, nunca para mostrar ao usuário.
    """
    return remover_invisiveis(unicodedata.normalize("NFKC", texto)).translate(HOMOGLIFOS)
