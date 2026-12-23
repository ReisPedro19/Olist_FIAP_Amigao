"""Mascarador_PII: nenhum dado pessoal chega ao Gateway_LLM (Req 11.1, 11.6, 11.8, 11.9, 11.11,
11.12, 21.2, 21.7; design, Reviews S2).

Duas entradas:

* ``mascarar_registro_cliente``: troca os campos PII de cliente (``customer_id``,
  ``customer_unique_id``, ``customer_zip_code_prefix``, ``customer_city``) por ``"<mascarado>"`` e
  limpa o texto livre da avaliação. O pseudônimo entra como ``cliente_pseudo``. Os demais campos
  (por exemplo ``order_id``) passam sem alteração. Se a PII do registro está incompleta, tudo vira
  ``"<mascarado>"``, texto livre inclusive (Req 11.6).
* ``mascarar_texto``: remove do texto livre e-mail, telefone, CPF, CNPJ, CEP, endereço, nome de
  pessoa e identificadores, trocando cada ocorrência por ``"<mascarado>"`` (Req 11.9). Texto nulo ou
  vazio sai como texto vazio, sem preenchimento (Req 11.11). Serve também à mensagem do seller no
  Chat_Agente (Req 39.6).

Como os nomes são detectados (sem NLP externo e sem dependência nova): por listas e regras de
capitalização, como o design manda (``nomes_pt_br``).

1. Apresentação: o que vem depois de "meu nome é", "me chamo" e "meu nome:".
2. Tratamento: "Sr.", "Dona", "Dr." e parecidos, seguidos de nome.
3. Saudação e assinatura: "Olá", "Obrigado", "Att", "Atenciosamente" etc., seguidos de palavras com
   maiúscula. Se o nome vem antes de pontuação ou do fim, vale qualquer palavra com maiúscula que
   não seja de uso comum. Senão só valem as palavras que estão nas listas de nomes.
4. Lista: prenome conhecido em qualquer caixa. As palavras coladas a ele que parecem sobrenome
   entram na máscara. Sobrenome conhecido com maiúscula. Nomes que também são palavras comuns
   ("Clara", "Rosa", "Costa") só com maiúscula, sem estar tudo em maiúsculas e com outro nome ao
   lado. Depois de "São", "Santo" e "Santa" é lugar ("São Paulo"), não nome.

Na dúvida, mascara. O custo de mascarar uma palavra a mais é um texto um pouco mais pobre. O de
deixar um nome passar é um dado pessoal fora do Brasil. A lista não conhece todo nome: um nome raro,
sem pista de apresentação, saudação ou assinatura, pode passar. Por isso o texto livre só segue
aos fluxos ``dado_sensivel``, atendidos por Perfil_Local ou Modo_Simulado (Req 11.12, 35.5), e a
lista é revisada no PDCA.

Não são PII a mascarar: o ``order_id`` do registro (nunca é tocado) e o ``cliente_pseudo``
(``cp1_`` mais 32 hexadecimais). No texto livre, só ficam o ``order_id`` que o chamador passar em
``preservar`` e o pseudônimo que ele passar em ``pseudonimos`` (achados 2 e 3 da revisão): um
identificador de 32 hexadecimais solto no texto também pode ser um ``customer_id``, e um valor
igual a um campo PII do registro nunca é preservado.
Tamanho: texto acima de ``max_caracteres`` (padrão ``LIMITE_PADRAO_CARACTERES``) sai inteiro como
``"<mascarado>"``, sem varredura (achado 1: custo e DoS). O limite é parâmetro: o chamador o lê da
configuração e o repassa.

O módulo não registra log e nenhuma exceção carrega texto de cliente.
"""

from __future__ import annotations

import re
import unicodedata
from bisect import bisect_left
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from olist.agentes.comum.nomes_pt_br import (
    FIM_DE_APRESENTACAO,
    LUGARES_SANTOS,
    NAO_NOMES,
    PARTICULAS,
    PRENOMES,
    PRENOMES_AMBIGUOS,
    SOBRENOMES,
    SOBRENOMES_AMBIGUOS,
)
from olist.agentes.comum.pseudonimo import eh_pseudonimo
from olist.observabilidade.padroes_pii import PADROES_PII, remover_invisiveis

MASCARA: Final = "<mascarado>"

#: Campos PII de cliente (Req 11.9, 21.7). Nenhum valor deles vai ao Gateway_LLM.
CAMPOS_PII_CLIENTE: Final[tuple[str, ...]] = (
    "customer_id",
    "customer_unique_id",
    "customer_zip_code_prefix",
    "customer_city",
)

#: Texto livre da avaliação (Req 11.9).
CAMPOS_TEXTO_AVALIACAO: Final[tuple[str, ...]] = (
    "review_comment_title",
    "review_comment_message",
)

CAMPO_PSEUDONIMO: Final = "cliente_pseudo"

#: Tamanho máximo do texto livre que o Mascarador varre. Acima disso o texto todo vira máscara
#: ("na dúvida, mascarar"). Avaliação do Olist tem até ~200 caracteres e a mensagem do chat cabe
#: folgada em 5.000. Para mudar, passe ``max_caracteres`` (o chamador lê da configuração).
LIMITE_PADRAO_CARACTERES: Final = 5000
_TAMANHO_MINIMO_VALOR: Final = 3
_MAX_PALAVRAS_APRESENTACAO: Final = 4
_MAX_PALAVRAS_NOME: Final = 4


# ----------------------------------------------------------------------------------------------
# Normalização
# ----------------------------------------------------------------------------------------------


def _limpar(texto: str) -> str:
    """NFKC e sem caracteres invisíveis, que escondem PII dentro de um número (achados 42 e 43).

    A definição de invisível é a mesma dos guardrails (``padroes_pii.eh_invisivel``).
    NFKC leva letras e símbolos de largura total a ASCII (a arroba de largura total vira ``@``).
    O tamanho pode mudar aqui, uma única vez:
    ``_plano`` e todos os trechos usam o texto já normalizado.
    """
    return remover_invisiveis(unicodedata.normalize("NFKC", texto))


def _plano(texto: str) -> str:
    """Minúsculas, sem acento e com dígitos ASCII, **com o mesmo tamanho** do texto.

    Cada caractere vira exatamente um caractere, então um trecho achado no texto plano tem a
    mesma posição no texto original.
    """
    saida: list[str] = []
    for c in texto:
        if unicodedata.category(c) == "Nd":
            saida.append(str(unicodedata.digit(c)))
            continue
        base = unicodedata.normalize("NFD", c)[0]
        minuscula = base.lower()
        saida.append(minuscula if len(minuscula) == 1 else base)
    return "".join(saida)


# ----------------------------------------------------------------------------------------------
# Padrões (identificadores)
# ----------------------------------------------------------------------------------------------

_ID32: Final = re.compile(r"(?<![0-9a-fA-F])[0-9a-fA-F]{32}(?![0-9a-fA-F])")

#: Trechos que nunca são mascarados: a própria máscara e o ``cliente_pseudo``.
_PROTEGIDO_FIXO: Final = re.compile(re.escape(MASCARA))
_HEX32: Final = re.compile(r"[0-9a-fA-F]{32}")

_MAIUSCULA: Final = "A-ZÀ-ÖØ-Þ"

# Formas de "." e "@" por extenso (issues #314 e #325). Tudo com quantificadores limitados e sem
# alternativas que casem o mesmo trecho de dois jeitos, para não haver backtracking exponencial.
# ``\s`` cobre quebra de linha e NBSP. "dot" e "at" soltos não são delimitados: "dot" só vale
# quando a forma tem "@" ou "arroba" (``_EMAIL_DISFARCADO_DOT``); "at" solto nunca vale.
_PONTO_DELIM: Final = (
    r"\s{0,3}(?:\.|[{(\[]\s{0,2}(?:dot|\.)\s{0,2}[})\]]|\(ponto\)|-dot-)\s{0,3}"
    r"|\s{1,3}\(?ponto\)?\s{1,3}"
)
_PONTO_SOLTO: Final = _PONTO_DELIM + r"|\s{1,3}dot\s{1,3}"
_ARROBA_DELIM: Final = (
    r"\s{0,3}(?:@|[{(\[]\s{0,2}at\s{0,2}[})\]]|\(arroba\)|-at-)\s{0,3}"
    r"|\s{1,3}\(?arroba\)?\s{1,3}"
)
_ARROBA_SIMPLES: Final = r"\s{0,3}@\s{0,3}|\s{1,3}\(?arroba\)?\s{1,3}|\s{0,3}\(arroba\)\s{0,3}"


def _email_disfarcado(arroba: str, ponto: str) -> re.Pattern[str]:
    return re.compile(
        rf"(?<![\w+-])[\w+-]{{1,64}}(?:(?:{ponto})[\w+-]{{1,64}}){{0,4}}(?:{arroba})"
        rf"[\w-]{{2,63}}(?:(?:{ponto})[\w-]{{1,63}}){{0,6}}(?:{ponto})[a-z]{{2,24}}(?![\w-])"
    )


_EMAIL_DISFARCADO: Final = _email_disfarcado(_ARROBA_DELIM, _PONTO_DELIM)
_EMAIL_DISFARCADO_DOT: Final = _email_disfarcado(_ARROBA_SIMPLES, _PONTO_SOLTO)
#: Padrões sobre o texto plano (minúsculo, sem acento) além dos de ``observabilidade.padroes_pii``.
_PADROES_EXTRAS_PLANO: Final[tuple[re.Pattern[str], ...]] = (
    # e-mail escrito por extenso ou com (at)
    # (quantificadores limitados: sem custo quadrático; espaços ao redor de "@" e ".", achado 7)
    re.compile(
        r"[\w.+-]{1,64}[ \t]{0,3}(?:\(at\)|\[at\]|\(arroba\)|\barroba\b|@)[ \t]{0,3}[\w-]{2,63}"
        r"(?:[ \t]{0,3}\.[ \t]{0,3}[\w-]{1,63}|[ \t]{1,3}ponto[ \t]{1,3}[\w-]{1,63}){1,8}"
    ),
    # e-mail disfarçado: "ana.silva (at) exemplo (dot) com", "ana . silva @ exemplo . com",
    # "ana arroba exemplo ponto com". Só vale a forma completa (usuário, arroba, domínio,
    # ponto e TLD), então "o ponto de venda" e "arroba" em outro sentido ficam (achado M-B).
    _EMAIL_DISFARCADO,
    _EMAIL_DISFARCADO_DOT,
    # usuário de rede social
    re.compile(r"(?<![\w@.])@[a-z0-9_.]{3,30}"),
    # endereço de internet
    re.compile(r"(?:https?://|www\.)\S+"),
    # documento com rótulo
    re.compile(r"\b(?:rg|cpf|cnpj|cnh|pis)\b[^\d\n]{0,8}(?P<pii>\d[\d.\-/x]{2,}\d)"),
    # CPF com espaços no lugar dos pontos
    re.compile(r"(?<!\d)\d{3}[.\s]\d{3}[.\s]\d{3}[-.\s]?\d{2}(?!\d)"),
    # CEP com rótulo, com hífen, ponto ou espaço: "cep: 01.310-100", "cep 01310 100" (achado 5)
    re.compile(r"\bcep\b[^\d\n]{0,4}(?P<pii>\d{2}\.?\d{3}[-. ]?\d{3})(?!\d)"),
    # CEP sem rótulo: oito dígitos seguidos, que não sejam parte de número maior nem de valor
    re.compile(r"(?<![\d.,])\d{8}(?!\d|[.,]\d)"),
    # CEP com pontos e sem rótulo: "01.310.100" (achado 43)
    re.compile(r"(?<![\d.,])\d{2}\.\d{3}[.-]\d{3}(?![\d]|[.,]\d)"),
    # telefone com pontos e sem rótulo: "11.99999.8888", "11.9999.8888" (achado 43)
    re.compile(r"(?<![\d.,])\d{2}\.9?\d{4}\.\d{4}(?![\d]|[.,]\d)"),
    # telefone de 8 ou 9 dígitos sem separador, depois de rótulo (achado 8)
    re.compile(
        r"\b(?:fone|tel|telefone|cel|celular|whats|whatsapp|zap)\b[^\d\n]{0,6}(?P<pii>\d{8,9})(?!\d)"
    ),
    # telefone sem DDD (8 ou 9 dígitos), exceto intervalo de anos ("2017-2018")
    re.compile(
        r"(?<![\d.,-])(?!(?:19|20)\d{2}[\s\u00a0-]{1,2}(?:19|20)\d{2})[2-9]\d{3}[\s\u00a0-]{1,2}\d{4}(?!\d)"
    ),
    re.compile(r"(?<![\d.,-])9\d{4}[\s\u00a0-]{1,2}\d{4}(?!\d)"),
    # complemento de endereço
    re.compile(r"\b(?:apto?|apartamento|ap\.)\s*(?:n[º°o.]?\s*)?\d+[a-z]?\b"),
    # logradouro sem número, com preposição: "rua das flores"
    re.compile(r"\b(?:rua|avenida|alameda|travessa|rodovia|praca)\s+d[aeo]s?\s+\w+"),
)

#: Padrões sobre o texto original, porque dependem de maiúscula: "Rua Augusta", "Av. Brasil".
_PADROES_EXTRAS_ORIGINAL: Final[tuple[re.Pattern[str], ...]] = (
    re.compile(
        r"\b(?i:rua|avenida|av\.?|alameda|travessa|rodovia|estrada|praça|praca|largo"
        r"|viela|beco)[ \t]+(?:(?i:d[aeo]s?)[ \t]+)?"
        rf"[{_MAIUSCULA}][\w'-]*(?:[ \t]+(?:(?i:d[aeo]s?)[ \t]+)?[{_MAIUSCULA}][\w'-]*){{0,4}}"
        r"(?:[ \t]*,?[ \t]*(?:(?i:n[º°o.]?)[ \t]*)?\d+)?"
    ),
)

# ----------------------------------------------------------------------------------------------
# Nomes
# ----------------------------------------------------------------------------------------------

_APRESENTACAO: Final = re.compile(
    r"\bmeu nome (?:(?:completo|correto|verdadeiro) )?(?:nao )?(?:e|eh)\b|\bme chamo\b"
    r"|\bmeu nome\s*:|\b(?:aqui|quem fala) (?:e|eh) (?:a|o)\b"
)
_TRATAMENTO: Final = re.compile(
    r"\b(?:sr|sra|srta|dr|dra|prof|profa|dona|senhor|senhora)\b\.?[ \t]+"
)
_PISTA: Final = re.compile(
    r"\b(?:ola|oi|oie|bom dia|boa tarde|boa noite|prezad[oa]s?|querid[oa]|obrigad[oa]|obg|obgd[oa]"
    r"|valeu|grat[oa]|agradeco|att|atenciosamente|abracos?|abs|beijos?|cordialmente)\b"
    r"[ \t]*[,;:!-]?[ \t]*(?:\n[ \t]*)?"
)
_FIM_DE_CLAUSULA: Final = re.compile(r"[ \t]*(?:[,.!?;:\n]|$)")
_ESPACOS: Final = re.compile(r"[ \t]+")
_PALAVRA: Final = re.compile(r"[^\W\d_]+(?:['\u2019-][^\W\d_]+)*")


@dataclass(frozen=True, slots=True)
class _Palavra:
    ini: int
    fim: int
    norm: str
    maiuscula: bool
    #: Palavra toda em maiúsculas ("DIAS"): texto gritado, não indica nome próprio.
    gritada: bool
    #: Partes de um nome composto com hífen ou apóstrofo ("ana-maria" dá "ana" e "maria").
    partes: tuple[str, ...]


class _Nomes:
    """Detecta nomes de pessoa num texto. Devolve trechos ``(início, fim)`` do texto original."""

    def __init__(self, original: str, plano: str) -> None:
        self.original = original
        self.palavras = [
            _Palavra(
                m.start(),
                m.end(),
                plano[m.start() : m.end()],
                original[m.start()].isupper(),
                m.group().isupper() and len(m.group()) > 1,
                tuple(re.split(r"['\u2019-]", plano[m.start() : m.end()])),
            )
            for m in _PALAVRA.finditer(original)
        ]
        self.inicios = [p.ini for p in self.palavras]
        self.marcadas: set[int] = set()

    # --- classificação -------------------------------------------------------------------------

    @staticmethod
    def _em(p: _Palavra, lista: frozenset[str]) -> bool:
        return any(parte in lista for parte in p.partes)

    def _prenome(self, p: _Palavra) -> bool:
        return self._em(p, PRENOMES)

    def _sobrenome(self, p: _Palavra) -> bool:
        return p.maiuscula and self._em(p, SOBRENOMES)

    def _ambiguo(self, p: _Palavra) -> bool:
        return (
            p.maiuscula
            and not p.gritada
            and (self._em(p, PRENOMES_AMBIGUOS) or self._em(p, SOBRENOMES_AMBIGUOS))
        )

    def _da_lista(self, p: _Palavra) -> bool:
        return self._prenome(p) or self._sobrenome(p) or self._ambiguo(p)

    def _com_maiuscula(self, p: _Palavra) -> bool:
        """Palavra com maiúscula que não é de uso comum nas avaliações."""
        return p.maiuscula and not p.gritada and len(p.norm) >= 2 and p.norm not in NAO_NOMES

    def _candidata(self, p: _Palavra) -> bool:
        return self._da_lista(p) or self._com_maiuscula(p)

    def _ligada(self, i: int) -> bool:
        """A palavra ``i`` e a seguinte estão separadas só por espaço ou tabulação."""
        if i + 1 >= len(self.palavras):
            return False
        a, b = self.palavras[i], self.palavras[i + 1]
        return _ESPACOS.fullmatch(self.original, a.fim, b.ini) is not None

    def _inicio_de_frase(self, i: int) -> bool:
        antes = self.original[: self.palavras[i].ini].rstrip(" \t\"'(\u201c\u2018")
        return not antes or antes[-1] in ".!?\u2026\n"

    def _primeira_apos(self, posicao: int) -> int | None:
        """Índice da palavra que começa em ``posicao`` ou logo depois, só com espaço no meio."""
        i = bisect_left(self.inicios, posicao)
        if i >= len(self.palavras):
            return None
        gap = self.original[posicao : self.palavras[i].ini]
        return i if not gap.strip(" \t") else None

    # --- regras --------------------------------------------------------------------------------

    def _cadeia(self, i: int, limite: int, aceita: Callable[[_Palavra], bool]) -> list[int]:
        """Palavras ligadas a partir de ``i`` que ``aceita``. Partícula só entre duas aceitas."""
        indices: list[int] = []
        j = i
        while j < len(self.palavras) and len(indices) < limite:
            p = self.palavras[j]
            if aceita(p) or (
                p.norm in PARTICULAS
                and indices
                and j + 1 < len(self.palavras)
                and aceita(self.palavras[j + 1])
                and self._ligada(j)
            ):
                indices.append(j)
            else:
                break
            if not self._ligada(j):
                break
            j += 1
        while indices and self.palavras[indices[-1]].norm in PARTICULAS:
            indices.pop()
        return indices

    def _apresentacao(self, plano: str) -> None:
        for m in _APRESENTACAO.finditer(plano):
            i = self._primeira_apos(m.end())
            if i is None:
                continue
            indices: list[int] = []
            j = i
            while j < len(self.palavras) and len(indices) < _MAX_PALAVRAS_APRESENTACAO:
                p = self.palavras[j]
                if p.norm in FIM_DE_APRESENTACAO:
                    break
                indices.append(j)
                if not self._ligada(j):
                    break
                j += 1
            while indices and self.palavras[indices[-1]].norm in PARTICULAS:
                indices.pop()
            self.marcadas.update(indices)

    def _tratamento(self, plano: str) -> None:
        for m in _TRATAMENTO.finditer(plano):
            i = self._primeira_apos(m.end())
            if i is not None:
                self.marcadas.update(self._cadeia(i, 3, self._candidata))

    def _pistas(self, plano: str) -> None:
        for m in _PISTA.finditer(plano):
            i = self._primeira_apos(m.end())
            if i is None:
                continue
            cadeia = self._cadeia(i, 3, self._candidata)
            if not cadeia:
                continue
            fim = self.palavras[cadeia[-1]].fim
            if _FIM_DE_CLAUSULA.match(self.original, fim):
                self.marcadas.update(cadeia)
                continue
            # Sem pontuação depois: só as palavras que as listas conhecem.
            conhecidas: list[int] = []
            for k in cadeia:
                if not self._da_lista(self.palavras[k]):
                    break
                conhecidas.append(k)
            self.marcadas.update(conhecidas)

    def _lugar(self, i: int) -> bool:
        """A palavra vem depois de "São", "Santo" ou "Santa": é lugar ("São Paulo"), não nome."""
        return i > 0 and self._ligada(i - 1) and self.palavras[i - 1].norm in LUGARES_SANTOS

    def _vizinha_da_lista(self, i: int) -> bool:
        """Alguma palavra ligada à ``i`` é prenome ou sobrenome conhecido."""
        vizinhas = []
        if self._ligada(i):
            vizinhas.append(self.palavras[i + 1])
        if i > 0 and self._ligada(i - 1):
            vizinhas.append(self.palavras[i - 1])
        return any(self._prenome(v) or self._sobrenome(v) for v in vizinhas)

    def _listas(self) -> None:
        for i, p in enumerate(self.palavras):
            if self._lugar(i):
                continue
            if self._prenome(p):
                cadeia = self._cadeia(i, _MAX_PALAVRAS_NOME, self._depois_de_prenome(i))
                self.marcadas.update(cadeia)
                self.marcadas.add(i)
            elif self._sobrenome(p):
                self.marcadas.add(i)
            elif self._ambiguo(p) and self._vizinha_da_lista(i):
                # "Clara", "Rosa" e "Costa" também são palavras comuns: só com um nome ao lado.
                self.marcadas.add(i)

    def _depois_de_prenome(self, inicio: int) -> Callable[[_Palavra], bool]:
        """Aceita o próprio prenome e as palavras que o seguem e parecem sobrenome."""
        primeira = self.palavras[inicio]

        def aceita(p: _Palavra) -> bool:
            return (
                p is primeira or self._prenome(p) or self._candidata(p) or self._em(p, SOBRENOMES)
            )

        return aceita

    # --- resultado -----------------------------------------------------------------------------

    def trechos(self, plano: str) -> list[tuple[int, int]]:
        self._apresentacao(plano)
        self._tratamento(plano)
        self._pistas(plano)
        self._listas()
        # Partícula entre duas palavras marcadas ("Maria da Silva").
        for i in sorted(self.marcadas):
            if (
                i + 2 < len(self.palavras)
                and self.palavras[i + 1].norm in PARTICULAS
                and i + 2 in self.marcadas
                and self._ligada(i)
                and self._ligada(i + 1)
            ):
                self.marcadas.add(i + 1)
        return [(self.palavras[i].ini, self.palavras[i].fim) for i in sorted(self.marcadas)]


# ----------------------------------------------------------------------------------------------
# Texto livre
# ----------------------------------------------------------------------------------------------


def _padrao_de_valor(valor: object) -> re.Pattern[str] | None:
    """Padrão (sobre o texto plano) que acha o valor de um campo PII dentro do texto livre."""
    if valor is None:
        return None
    plano = _plano(_limpar(str(valor))).strip()
    if len(plano) < _TAMANHO_MINIMO_VALOR:
        return None
    corpo = r"\s+".join(re.escape(parte) for parte in plano.split())
    return re.compile(rf"(?<![a-z0-9]){corpo}(?![a-z0-9])")


def _protegidos(
    original: str, preservar: Iterable[str], pseudonimos: Iterable[str] = ()
) -> list[tuple[int, int]]:
    trechos = [m.span() for m in _PROTEGIDO_FIXO.finditer(original)]
    for identificador in (*preservar, *pseudonimos):
        if not identificador:
            continue
        padrao = re.compile(rf"(?<!\w){re.escape(identificador)}(?!\w)", re.IGNORECASE)
        trechos.extend(m.span() for m in padrao.finditer(original))
    return sorted(trechos)


def _trecho(achado: re.Match[str]) -> tuple[int, int]:
    """Trecho a mascarar: o grupo ``pii`` quando o padrão tem um (deixa o rótulo "CPF" no texto)."""
    return achado.span("pii") if "pii" in achado.re.groupindex else achado.span()


def _trechos_de_pii(
    original: str, plano: str, valores: Sequence[re.Pattern[str]]
) -> list[tuple[int, int]]:
    trechos: list[tuple[int, int]] = []
    for _, padrao in PADROES_PII:
        trechos.extend(m.span() for m in padrao.finditer(plano))
    for padrao in _PADROES_EXTRAS_PLANO:
        trechos.extend(_trecho(m) for m in padrao.finditer(plano))
    for padrao in _PADROES_EXTRAS_ORIGINAL:
        trechos.extend(m.span() for m in padrao.finditer(original))
    for padrao in valores:
        trechos.extend(m.span() for m in padrao.finditer(plano))
    trechos.extend(_Nomes(original, plano).trechos(plano))
    return trechos


def _unir(trechos: Iterable[tuple[int, int]], original: str) -> list[tuple[int, int]]:
    """Une trechos que se tocam, se sobrepõem ou só têm espaço entre si."""
    unidos: list[tuple[int, int]] = []
    for ini, fim in sorted(trechos):
        if unidos and (ini <= unidos[-1][1] or not original[unidos[-1][1] : ini].strip(" \t")):
            unidos[-1] = (unidos[-1][0], max(unidos[-1][1], fim))
        else:
            unidos.append((ini, fim))
    return unidos


def _mascarar_segmento(segmento: str, valores: Sequence[re.Pattern[str]]) -> str:
    if not segmento.strip():
        return segmento
    plano = _plano(segmento)
    trechos = _unir(_trechos_de_pii(segmento, plano, valores), segmento)
    partes: list[str] = []
    cursor = 0
    for ini, fim in trechos:
        partes.append(segmento[cursor:ini])
        partes.append(MASCARA)
        cursor = fim
    partes.append(segmento[cursor:])
    return "".join(partes)


def mascarar_texto(
    texto: str | None,
    *,
    preservar: Iterable[str] = (),
    valores_pii: Iterable[object] = (),
    pseudonimos: Iterable[str] = (),
    max_caracteres: int = LIMITE_PADRAO_CARACTERES,
) -> str:
    """Remove a PII do texto livre, trocando cada ocorrência por ``"<mascarado>"`` (Req 11.9).

    Texto nulo, vazio ou só com espaços sai como texto vazio (Req 11.11). O mesmo texto sempre dá
    a mesma saída, e mascarar o resultado de novo não muda nada.

    * ``preservar``: identificadores que ficam no texto, como o ``order_id`` do caso. Cada item
      precisa ter 32 hexadecimais e não pode ser igual a um valor de ``valores_pii`` (senão é
      descartado e o valor é mascarado).
    * ``pseudonimos``: ``cliente_pseudo`` que ficam no texto. Só o que o chamador passa fica; um
      ``cp1_<hex>`` qualquer no texto é mascarado.
    * ``valores_pii``: valores dos campos PII do registro (cidade, CEP, identificadores). Se
      aparecem no texto, são mascarados, em qualquer caixa e com ou sem acento.
    * ``max_caracteres``: texto maior que isso sai como ``"<mascarado>"``, sem varredura.
    """
    if texto is None or not texto.strip():
        return ""
    if len(texto) > max_caracteres:
        return MASCARA
    original = _limpar(texto)
    if not original.strip():
        return ""
    if len(original) > max_caracteres:
        return MASCARA
    proibidos = {str(v).strip().casefold() for v in valores_pii if v is not None}
    preservar = [
        i
        for i in preservar
        if isinstance(i, str) and _HEX32.fullmatch(i) and i.casefold() not in proibidos
    ]
    pseudonimos = [
        p
        for p in pseudonimos
        if eh_pseudonimo(p) and p.removeprefix("cp1_").casefold() not in proibidos
    ]
    valores = [p for p in (_padrao_de_valor(v) for v in valores_pii) if p is not None]
    partes: list[str] = []
    cursor = 0
    for ini, fim in _protegidos(original, preservar, pseudonimos):
        if ini < cursor:
            continue
        partes.append(_mascarar_segmento(original[cursor:ini], valores))
        partes.append(original[ini:fim])
        cursor = fim
    partes.append(_mascarar_segmento(original[cursor:], valores))
    return "".join(partes)


# ----------------------------------------------------------------------------------------------
# Registro de cliente
# ----------------------------------------------------------------------------------------------


def _vazio(valor: object) -> bool:
    return valor is None or (isinstance(valor, str) and not valor.strip())


def pii_incompleta(registro: Mapping[str, Any]) -> bool:
    """Verdadeiro se algum campo PII de cliente falta, é nulo ou está vazio (Req 11.6)."""
    return any(_vazio(registro.get(campo)) for campo in CAMPOS_PII_CLIENTE)


def _valores_pii(registro: Mapping[str, Any]) -> list[object]:
    valores: list[object] = []
    for campo in CAMPOS_PII_CLIENTE:
        valor = registro.get(campo)
        if campo == "customer_zip_code_prefix" and valor is not None:
            valor = str(valor).strip().zfill(5)
        valores.append(valor)
    return valores


def _texto_ou_mascara(
    valor: object,
    valores: Sequence[object],
    preservar: Iterable[str],
    pseudonimos: Sequence[str],
    max_caracteres: int,
) -> str:
    if valor is None or isinstance(valor, str):
        return mascarar_texto(
            valor,
            preservar=preservar,
            valores_pii=valores,
            pseudonimos=pseudonimos,
            max_caracteres=max_caracteres,
        )
    return MASCARA  # tipo inesperado: na dúvida, mascara


def mascarar_registro_cliente(
    registro: Mapping[str, Any],
    *,
    cliente_pseudo: str | None = None,
    campos_texto: Sequence[str] = CAMPOS_TEXTO_AVALIACAO,
    preservar: Iterable[str] = (),
    max_caracteres: int = LIMITE_PADRAO_CARACTERES,
) -> dict[str, Any]:
    """Devolve o registro pronto para o contexto do Gateway_LLM (Req 11.1, 11.6, 11.9, 21.7).

    Os quatro campos PII saem como ``"<mascarado>"`` e o pseudônimo vai em ``cliente_pseudo``.
    Os campos de ``campos_texto`` passam por ``mascarar_texto`` (vazio continua vazio). Todo o
    resto (``order_id``, nota, categoria) passa como veio.

    Com PII incompleta (``pii_incompleta``), os campos PII, o ``cliente_pseudo`` e todo texto
    livre não vazio saem como ``"<mascarado>"``.

    ``cliente_pseudo`` precisa ter o formato ``cp1_`` mais 32 hexadecimais. Um valor fora do
    formato (por exemplo um ``customer_unique_id`` passado por engano) levanta ``ValueError`` sem
    repetir o valor. Sem pseudônimo, o campo sai ``"<mascarado>"``. O pseudônimo do registro é o
    único que fica no texto livre. ``preservar`` aceita só 32 hexadecimais e descarta o valor de
    qualquer campo PII do registro. Texto maior que ``max_caracteres`` sai ``"<mascarado>"``.
    """
    existente = registro.get(CAMPO_PSEUDONIMO)
    if cliente_pseudo is not None:
        pseudonimo: Any = cliente_pseudo
    else:
        pseudonimo = None if existente == MASCARA else existente
    if pseudonimo is not None and not eh_pseudonimo(pseudonimo):
        raise ValueError("cliente_pseudo fora do formato cp1_ mais 32 hexadecimais")

    saida = {
        k: v for k, v in registro.items() if k not in CAMPOS_PII_CLIENTE and k != CAMPO_PSEUDONIMO
    }
    saida.update(dict.fromkeys(CAMPOS_PII_CLIENTE, MASCARA))

    if pii_incompleta(registro):
        saida[CAMPO_PSEUDONIMO] = MASCARA
        for campo in campos_texto:
            if campo in registro:
                vazio = _vazio(registro[campo])
                saida[campo] = "" if vazio else MASCARA
        return saida

    valores = _valores_pii(registro)
    saida[CAMPO_PSEUDONIMO] = pseudonimo if pseudonimo is not None else MASCARA
    for campo in campos_texto:
        if campo in registro:
            saida[campo] = _texto_ou_mascara(
                registro[campo],
                valores,
                list(preservar),
                [pseudonimo] if pseudonimo is not None else [],
                max_caracteres,
            )
    return saida
