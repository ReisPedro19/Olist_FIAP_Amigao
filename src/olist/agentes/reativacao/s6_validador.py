"""Reativação S6 Validador_Mensagem: Subagente_REGRA que aprova ou reprova a mensagem de
reativação (tarefa 20.2; Req 19.8, 19.9, 43.10, 19.6, 19.7, 19.12; R-13; Property 26).

Contrato de saída: ``contratos/subagentes/reativacao_s6_validador_mensagem.json`` (``valida``,
``motivo``, ``mensagem``, ``caracteres`` e ``checks``). Decisões e premissas:
``docs/decisoes/reativacao-s6-validador.md`` (S6-P1 a S6-P12). Sem LLM, sem rede, sem relógio e
sem texto da mensagem em log ou exceção.

**Só aprova ou reprova.** O S6 nunca reescreve, corta nem mascara a mensagem. Uma versão nova
nasce do S5 (``redigir``) ou do ``editar`` do seller.

**Uma regra para as duas entradas (R-13, Req 43.10).** ``validar_saida_do_s5`` valida a mensagem
do S5 contra a oferta do S4. ``revalidar_texto_editado`` valida o texto do seller contra a oferta
gravada no corpo do Card. As duas chamam ``validar_mensagem``, então um texto passa ou reprova do
mesmo jeito nas duas. A ligação com ``POST /v1/acoes`` (``editar`` com 422 ``VALIDACAO_TEXTO``)
fica em ``composicao.acoes.montar_validador_texto``.

**Checks, na ordem de ``CHECKS``.** ``motivo`` é o primeiro check reprovado nessa ordem. Os
quatro primeiros são os do Req 19.8 e 19.9. Os demais são acréscimos da 20.2 (S6-P2).

- ``excede_300``: mais de 300 caracteres (code points, como ``len`` e o ``contarCaracteres`` do
  Painel).
- ``acima_do_teto``: percentual no texto acima do teto da Alçada.
- ``pii``: os padrões compartilhados com o Mascarador_PII (e-mail, telefone, CPF, CNPJ, CEP,
  endereço, número longo e identificadores), pelo guardrail do Gateway.
- ``url_nao_autorizada``: URL, domínio ou chamada para link ("clique", "site"). Não há lista de
  URLs autorizadas na spec nem na configuração, então nenhuma é autorizada (S6-P4).
- ``variavel_ausente``: ``<falta_X>`` ou chave ``{X}`` sem preencher (Req 19.7).
- ``cupom_divergente``: percentual diferente do piso da Alçada (D-A2) ou do ``valor_pct`` do S4,
  percentual ou cupom sem oferta de cupom, ou oferta que a Alçada não cobre (valor em reais,
  brinde, frete grátis, cashback).
- ``promessa_proibida``: promessa de recompra, garantia, prazo ou urgência e ganho, os padrões de
  ``CONTEUDOS_PROIBIDOS_S5`` (Req 19.12).
- ``termo_proibido``: pedido de dado pessoal, jargão interno (``CONTEUDOS_PROIBIDOS_S5``) e os
  termos ``proibido`` de ``config/sinteticos.yaml``.
- ``formato_proibido``: emoji, caractere invisível, caixa alta ou "!" repetido (Req 19.6).
- ``mensagem_vazia``: texto vazio ou só com espaços.

**Padrões próprios e falha fechada (revisão de segurança da 20.2).** O S6 é a última barreira
antes de o seller aprovar a mensagem. Além dos padrões do S5, ele tem os seus (``checks_proprios``):
pedido de dado pessoal, URL e canal fora da plataforma, prazo e promessa, sobre o texto
normalizado e sobre a versão com as letras isoladas juntadas ("c p f"). Todo número tem de ser o
cupom da Alçada. Detalhes em ``docs/decisoes/reativacao-s6-validador.md``.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

from jsonschema import Draft202012Validator

from olist.agentes.reativacao.s4_oferta import ResultadoOferta
from olist.agentes.reativacao.s5_redator import CONTEUDOS_PROIBIDOS_S5, LIMITE_CARACTERES
from olist.llm.gateway import ConfigGuardrails, ConteudoProibido, normalizar, validar_texto

_RAIZ_REPO: Final = Path(__file__).resolve().parents[4]
CONTRATO_S6: Final = (
    _RAIZ_REPO / "contratos" / "subagentes" / "reativacao_s6_validador_mensagem.json"
)

SUBAGENTE_ID: Final = "validador_mensagem"

CHECK_EXCEDE_300: Final = "excede_300"
CHECK_ACIMA_DO_TETO: Final = "acima_do_teto"
CHECK_PII: Final = "pii"
CHECK_URL: Final = "url_nao_autorizada"
CHECK_VARIAVEL_AUSENTE: Final = "variavel_ausente"
CHECK_CUPOM_DIVERGENTE: Final = "cupom_divergente"
CHECK_PROMESSA: Final = "promessa_proibida"
CHECK_TERMO_PROIBIDO: Final = "termo_proibido"
CHECK_FORMATO: Final = "formato_proibido"
CHECK_MENSAGEM_VAZIA: Final = "mensagem_vazia"
#: Ordem do enum do contrato. ``checks`` sai nesta ordem, sem repetição, e ``motivo`` é o primeiro.
CHECKS: Final[tuple[str, ...]] = (
    CHECK_EXCEDE_300,
    CHECK_ACIMA_DO_TETO,
    CHECK_PII,
    CHECK_URL,
    CHECK_VARIAVEL_AUSENTE,
    CHECK_CUPOM_DIVERGENTE,
    CHECK_PROMESSA,
    CHECK_TERMO_PROIBIDO,
    CHECK_FORMATO,
    CHECK_MENSAGEM_VAZIA,
)

TIPO_CUPOM: Final = "cupom"

#: Categorias de ``CONTEUDOS_PROIBIDOS_S5`` e o check do S6 de cada uma. ``oferta_fora_do_template``
#: fica de fora: o template aprovado de cupom fala em "cupom de 10% de desconto", então a oferta é
#: conferida contra a Alçada (``cupom_divergente``). ``exclamacao`` também fica de fora: o Req 19.6
#: e a Property 26 proíbem "!" repetido, e o S6 aplica essa regra (S6-P5).
_CHECK_DA_CATEGORIA_S5: Final[Mapping[str, str]] = {
    "promessa_de_recompra": CHECK_PROMESSA,
    "garantia": CHECK_PROMESSA,
    "prazo_ou_urgencia": CHECK_PROMESSA,
    "promessa_de_ganho": CHECK_PROMESSA,
    "link_ou_endereco": CHECK_URL,
    "pedido_de_dado_pessoal": CHECK_TERMO_PROIBIDO,
    "jargao_interno": CHECK_TERMO_PROIBIDO,
    "caixa_alta": CHECK_FORMATO,
}

#: Domínios e encurtadores que o padrão ``link_ou_endereco`` do S5 não cobre (S6-P4).
_URL_EXTRA: Final = ConteudoProibido(
    "link_ou_endereco",
    r"\b[a-z0-9-]+\.(?:net|org|io|ly|me|app|shop|store|online|link|site|gl|co)\b"
    r"|\bbit\.ly\b|\bwa\.me\b",
)
#: Número por extenso a partir de dois. "um" e "uma" ficam de fora ("um cupom").
_NUMERO_POR_EXTENSO: Final = (
    r"(?:dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez|onze|doze|treze|quatorze|catorze"
    r"|quinze|dezesseis|dezessete|dezoito|dezenove|vinte|trinta|quarenta|cinquenta|sessenta"
    r"|setenta|oitenta|noventa|cem|cento)"
)
#: Oferta que a Alçada não cobre (S6-P6, M1 da revisão). Sobre o texto normalizado, sem acento.
#: Sem "presente", que o S5 proíbe no complemento: a categoria "relógios e presentes" entra no
#: template.
_OFERTA_FORA_DA_ALCADA: Final = ConteudoProibido(
    "oferta_fora_da_alcada",
    r"r\$|\breais\b|\bbrindes?\b|\bgratis\b|\bgratuit\w*|\bcashback\b|\bvouchers?\b"
    r"|\bbonus\b|\bcreditos?\b|\bmetade do preco\b|\boff\b|\bpct\b|\bfree\b"
    r"|\bleve\s+\S+\s+pague\b|\bpor nossa conta\b"
    # R4 da revalidação: oferta repetida, somada ou sem fim e número por extenso somado ao cupom.
    # "às vezes" passa: o "vezes" só reprova depois de outra palavra ("duas vezes").
    r"|\bdobro\b|\b(?!as\s)\w+\s+vezes\b|\bacumul\w*|\bvitalic\w*|\bpara sempre\b"
    r"|\bsegund[oa]s?\s+(?:compras?|itens|item|unidades?|produtos?|pedidos?)\b"
    rf"|\b(?:mais|outros?|outras?|extras?)\s+{_NUMERO_POR_EXTENSO}\b",
)
#: Menção a cupom ou desconto: só cabe quando a oferta do Card é cupom.
_MENCAO_A_CUPOM: Final = ConteudoProibido(
    "mencao_a_cupom", r"\bcupo(?:m|ns)\b|\bdescont\w*|\bpromoc\w*|\bliquidac\w*|\babatiment\w*"
)

#: Marcador de variável ausente, mesmo incompleto ou com espaço ("<falta_x>", "< falta x",
#: "<falta_x"), e qualquer chave ``{...}`` (B3 da revisão).
#: O marcador vai só até o fim da palavra: um "<falta_x" sem fechar não esconde o resto do texto.
_MARCADOR_FALTA: Final = re.compile(r"<\s*falta[\s_]+[^<>\s]*(?:\s*>)?", re.IGNORECASE)
_CHAVE_ABERTA: Final = re.compile(r"\{[^{}]*\}")
#: Marcação HTML ou XML ("<a", "</", "<!--", B5 da revisão). Roda sem os marcadores ``<falta_X>``.
_HTML: Final = re.compile(r"<\s*[a-z/!]", re.IGNORECASE)
#: Percentual escrito com número: "10%", "7,5 %", "10 por cento".
_PERCENTUAL: Final = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:%|por\s*cento\b)", re.IGNORECASE)
#: "%" ou "por cento" que sobra depois de tirar os percentuais com número ("dez por cento"): não
#: dá para conferir com a Alçada, então reprova.
_MAX_PERCENTUAIS: Final = 1
_PERCENTUAL_SEM_NUMERO: Final = re.compile(r"%|\bpor\s*cento\b", re.IGNORECASE)
#: Exclamação depois de NFKC: "!", "¡" e U+01C3 (letra clique que parece "!"). Mais de uma no texto
#: inteiro reprova (B2 da revisão). Uma só continua aceita (S6-P5).
_EXCLAMACAO: Final = re.compile("[!\u00a1\u01c3]")
_MAX_EXCLAMACOES: Final = 1
#: Número escrito com algarismos (qualquer sistema Unicode, depois de NFKC) e o sufixo que o torna
#: percentual. Falha fechada (M1 da revisão): todo número tem de ser o cupom da Alçada.
_NUMERO: Final = re.compile(r"\d+(?:[.,]\d+)*")
_SUFIXO_PERCENTUAL: Final = re.compile(r"\s*(?:%|por\s*cento\b|pct\b)", re.IGNORECASE)
#: Faixa aceita para ``valor_pct``, ``piso`` e ``teto`` no corpo do Card (B6 da revisão).
_PCT_MINIMO: Final = Decimal(0)
_PCT_MAXIMO: Final = Decimal(100)

# Padrões próprios do S6 (revisão de segurança da 20.2). Rodam sobre o texto normalizado
# (``normalizar``: minúsculas, sem acento, sem invisível, homóglifos trocados) e sobre a versão com
# as letras isoladas juntadas ("c p f", "C.P.F.", "G a r a n t i m o s"). Não dependem do S5.
#: "conta" fica fora da janela do possessivo ("Sua opinião conta" é verbo) e entra só colada a
#: ele ou depois de verbo de pedido (``_CONTA``).
_SENSIVEL: Final = (
    r"(?:cpf|rg|cnh|documentos?|telefones?|celular(?:es)?|numeros?|whats\w*|zap\w*|e-?mails?"
    r"|enderecos?|ceps?|senhas?|cartao|cartoes|pix|chaves?|agencias?|codigos?|dados"
    r"|nascimento|nome completo"
    # R3 da revalidação: dado pessoal por paráfrase.
    r"|identidade|cadastr\w*|contatos?|informac\w*\s+pessoa\w*|localizac\w*|aniversarios?"
    r"|mae|login)"
)
_CONTA: Final = r"contas?"
#: Até 3 palavras entre o gatilho e o substantivo sensível.
_ATE_3_PALAVRAS: Final = r"(?:[\W_]+\w+){0,3}?[\W_]+"
#: A1: pedido de dado pessoal, por possessivo ou interrogativo e por verbo de pedido.
_PEDIDO_DE_DADO: Final = re.compile(
    r"\b(?:seu|sua|teu|tua|seus|suas|qual|quais|me|nos)" + _ATE_3_PALAVRAS + _SENSIVEL + r"\b"
    r"|\b(?:sua|suas|tua|tuas|qual|quais)\s+(?:as?\s+)?" + _CONTA + r"\b"
    r"|\b(?:informe|envie|mande|manda|passe|passa|compartilhe|diga|conte|preencha|responda"
    r"|confirme|digite|atualize|deixe|confirmar|informar)"
    + _ATE_3_PALAVRAS
    + rf"(?:{_SENSIVEL}|{_CONTA})\b"
)
_TLD_COMUM: Final = r"(?:com|br|net|org)"
#: TLD que reprova colado depois de vírgula ("minhaloja,com"). "cama, mesa" tem espaço e passa.
_TLD_DE_VIRGULA: Final = r"(?:com|br|net|org|shop|store|site|online|app|io)"
#: Conectivo depois de "ponto" ou "barra" que não forma domínio ("ponto de encontro").
_CONECTIVO: Final = (
    r"(?:de|do|da|dos|das|e|a|o|as|os|em|no|na|nos|nas|para|pra|por|pelo|pela|que|ou|se|um|uma)"
)
#: A2: URL, domínio e canal fora da plataforma.
_URL_OU_CANAL: Final = re.compile(
    # Domínio genérico, caminho, IPv4 e esquema ("javascript:", "mailto:", "tel:").
    r"\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,24}\b|/|\b\d{1,3}(?:\.\d{1,3}){3}\b"
    r"|\b[a-z][a-z0-9+.-]{1,15}:(?=\S)"
    r"|\b(?:javascript|vbscript|data|mailto|tel|sms|https?|ftp|file|whatsapp|intent)\s*:"
    # Domínio por extenso ou com espaço ("olist ponto com", "olist . com", "olist com barra").
    # R1 da revalidação: "ponto" ou "barra" seguido de palavra que não é conectivo ("loja ponto
    # shop", "olist barra promo"), vírgula colada a TLD ("loja,com") e encurtador sem ponto.
    rf"|\bponto\s+(?!{_CONECTIVO}\b)[a-z]{{2,24}}\b|\b(?:{_TLD_COMUM}|www)\W+barra\b"
    rf"|\bbarra\s+(?!{_CONECTIVO}\b)[a-z0-9-]+|[a-z0-9-]\s+\.\s*[a-z]{{2,24}}\b"
    rf"|\.\s+{_TLD_COMUM}\b(?=\s*(?:[./]|$))|[a-z0-9-],(?:{_TLD_DE_VIRGULA})\b"
    r"|\btinyurl\b|\bbit\s?ly\b|\bhxxps?\b"
    # Chamada para link, perfil, canal fora da plataforma e link em markdown.
    r"|\bwww\b|\blinks?\b|\bclique\b|\bclica\b|\bsite\b|\burl\b"
    r"|@\w+|\bwhats\w*|zap\w*|\binsta(?:gram)?s?\b|\btelegram\w*|\[[^\]]*\]\s*\("
    # R2 da revalidação: conversa privada, rede social, telefone, QR code e busca externa.
    r"|\bprivado\b|\bpv\b|\binbox\b|\bdm\b|\bdirect\b|\bmensage(?:m|ns)\s+diretas?\b"
    r"|\bwpp\b|\bface(?:book)?\b|\btiktok\b|\bsignal\b|\blig(?:a|ar|ue|uem|amos)\b|\bqr\b"
    r"|\bgoogle\b|\b(?:busque|procure|pesquise)\b[^.!?]{0,60}\b(?:no|na)\s+(?:web|internet)\b"
)
#: R1 da revalidação: ponto disfarçado. Os pontos ideográficos (U+3002, U+FF61 e U+FE12), "(.)",
#: "[.]", "(dot)" e " dot " viram "." antes da busca de URL.
_PONTO_DISFARCADO: Final = re.compile(
    r"[\u3002\uff61\ufe12]|\s*[(\[{]\s*(?:\.|dot|ponto)\s*[)\]}]\s*|\s+dot\s+"
)
_DIAS_DA_SEMANA: Final = r"(?:domingo|segunda|terca|quarta|quinta|sexta|sabado)"
#: M2: prazo e promessa que o S5 não cobre.
_PROMESSA_S6: Final = re.compile(
    rf"\bate\s+(?:(?:o|a|esta|este|essa|esse|proxim[oa])\s+)?{_DIAS_DA_SEMANA}\b"
    r"|\bgarant\w+|\bassegur\w*|\bprometemos\b|\breserve\b|\bcompra segura\b|\bentrega rapida\b"
    r"|\b(?:compre|garanta|aproveite|corra|venha|peca|use|acesse|confira|resgate|ative"
    r"|clique|escolha|leve)\s+(?:\w+\s+)?ja\b"
)
#: Duas ou mais letras isoladas, separadas por espaço ou ponto ("c p f", "C.P.F.").
_LETRAS_ISOLADAS: Final = re.compile(r"(?<!\w)[^\W\d_](?:[\s.]+[^\W\d_](?!\w))+")
_SEPARADOR_DE_LETRAS: Final = re.compile(r"[\s.]+")
#: Dentro de uma sequência de letras isoladas, espaço duplo ou ". " separa palavras
#: ("P A R A  V O C Ê. G a r a n t i m o s" vira "PARA VOCÊ Garantimos").
_SEPARADOR_DE_PALAVRAS: Final = re.compile(r"\s{2,}|\.\s+")
#: Três ou mais letras isoladas seguidas são disfarce de palavra e reprovam como formato, mesmo
#: que a palavra juntada não bata com nenhum padrão ("c p f e o rg" vira "cpfeo"). Falha fechada.
_LETRAS_DISFARCADAS: Final = re.compile(r"(?<!\w)[^\W\d_](?:[\s.]+[^\W\d_](?!\w)){2,}")

_REGRA_PII: Final = "pii"
_REGRAS_DE_FORMATO: Final = frozenset({"emoji", "caractere_invisivel"})
_REGRAS_DE_TERMO: Final = frozenset({"termo_proibido", "conteudo_proibido"})


class ErroValidadorMensagem(ValueError):
    """Entrada inconsistente do S6. A mensagem de erro nunca traz o texto avaliado."""


@dataclass(frozen=True)
class ConfigValidadorMensagem:
    """Listas que o S6 lê da configuração. ``termos_proibidos`` vem de ``termos.proibido``
    (``config/sinteticos.yaml``), passado pela raiz de composição. Nada literal aqui."""

    termos_proibidos: tuple[str, ...] = ()
    #: Nomes de categoria com algarismo ("Casa e conforto (linha 2)", de
    #: ``config/categorias_nome.yaml``). O algarismo deles não conta como número da oferta (M1).
    #: Sem a lista, a mensagem com esse nome reprova (falha fechada).
    nomes_com_numero: tuple[str, ...] = ()

    @classmethod
    def de_listas(
        cls, *, termos_proibidos: Iterable[str] = (), nomes_categoria: Iterable[str] = ()
    ) -> ConfigValidadorMensagem:
        com_numero = tuple(n for n in nomes_categoria if any(c.isdigit() for c in n))
        return cls(tuple(termos_proibidos), com_numero)


@dataclass(frozen=True)
class CupomDaAlcada:
    """Cupom da oferta (S4 ou corpo do Card) na unidade de ``valor_pct`` (0 a 100)."""

    valor_pct: Decimal
    piso: Decimal
    teto: Decimal

    def aceita(self, percentual: Decimal) -> bool:
        """O percentual escrito é o cupom proposto: igual ao piso e ao ``valor_pct`` (D-A2)."""
        return percentual == self.piso == self.valor_pct and percentual <= self.teto


@dataclass(frozen=True)
class ResultadoValidacaoMensagem:
    """Saída do S6. ``checks`` são códigos do enum, nunca trechos do texto."""

    mensagem: str
    checks: tuple[str, ...] = ()

    @property
    def valida(self) -> bool:
        return not self.checks

    @property
    def motivo(self) -> str | None:
        return self.checks[0] if self.checks else None

    @property
    def caracteres(self) -> int:
        return len(self.mensagem)

    def como_dict(self) -> dict[str, Any]:
        """Saída no formato do contrato do S6."""
        return {
            "valida": self.valida,
            "motivo": self.motivo,
            "mensagem": self.mensagem,
            "caracteres": self.caracteres,
            "checks": list(self.checks),
        }

    def validacao_do_card(self) -> dict[str, Any]:
        """Bloco ``validacao`` do corpo do Card ``reativacao_mensagem``."""
        return {"valida": self.valida, "motivo": self.motivo}

    def detalhes_log(self) -> dict[str, Any]:
        """Campos do Log_Estruturado (Req 19.9): resultado, checks e tamanho, sem o texto."""
        return {
            "subagente": SUBAGENTE_ID,
            "valida": self.valida,
            "motivo": self.motivo,
            "checks": list(self.checks),
            "caracteres": self.caracteres,
        }


# ----------------------------------------------------------------------------------------------
# Oferta
# ----------------------------------------------------------------------------------------------
def cupom_do_s4(oferta: ResultadoOferta) -> CupomDaAlcada | None:
    """Cupom da saída do S4, ou ``None`` quando a oferta não é cupom."""
    cupom = oferta.cupom
    if oferta.tipo != TIPO_CUPOM or cupom is None:
        return None
    return CupomDaAlcada(cupom.valor_pct, cupom.piso, cupom.teto)


def _decimal(valor: object) -> Decimal | None:
    if isinstance(valor, bool) or not isinstance(valor, int | float | str | Decimal):
        return None
    try:
        numero = Decimal(str(valor))
    except InvalidOperation:
        return None
    return numero if numero.is_finite() else None


def cupom_do_corpo(corpo: object) -> CupomDaAlcada | None:
    """Cupom de ``corpo.oferta`` do Card ``reativacao_mensagem``, ou ``None``.

    Falha fechada: oferta ausente, que não é cupom ou com número inválido devolve ``None``, e aí
    qualquer percentual ou menção a cupom no texto reprova como ``cupom_divergente``.
    """
    oferta = corpo.get("oferta") if isinstance(corpo, Mapping) else None
    cupom = oferta.get("cupom") if isinstance(oferta, Mapping) else None
    if not isinstance(oferta, Mapping) or oferta.get("tipo") != TIPO_CUPOM:
        return None
    if not isinstance(cupom, Mapping):
        return None
    valores = [_decimal(cupom.get(chave)) for chave in ("valor_pct", "piso", "teto")]
    if any(v is None or not _PCT_MINIMO <= v <= _PCT_MAXIMO for v in valores):
        return None
    valor_pct, piso, teto = (v for v in valores if v is not None)
    return CupomDaAlcada(valor_pct, piso, teto)


# ----------------------------------------------------------------------------------------------
# Regras
# ----------------------------------------------------------------------------------------------
def _regras(texto: str, config: ConfigGuardrails) -> set[str]:
    """Regras do guardrail do Gateway que o texto viola (só a categoria, nunca o trecho)."""
    return {f.regra for f in validar_texto(texto, None, config).falhas}


def _categorias(texto: str, conteudos: Iterable[ConteudoProibido]) -> set[str]:
    """Categorias de ``conteudos`` que o texto viola, uma chamada por conteúdo."""
    return {
        c.categoria
        for c in conteudos
        if _REGRAS_DE_TERMO
        & _regras(texto, ConfigGuardrails(emojis_permitidos=True, conteudos_proibidos=(c,)))
    }


def _colapsar(texto: str) -> str:
    """Junta letras isoladas separadas por espaço ou ponto: "c p f" e "C.P.F." viram "cpf"."""

    def juntar(achado: re.Match[str]) -> str:
        palavras = _SEPARADOR_DE_PALAVRAS.split(achado.group())
        return " ".join(_SEPARADOR_DE_LETRAS.sub("", p) for p in palavras)

    return _LETRAS_ISOLADAS.sub(juntar, texto)


def _valor_do_numero(bruto: str) -> Decimal | None:
    """Valor de um número em pt-BR, com vírgula decimal. Ponto ou mais de uma vírgula é ambíguo
    ("10.000", "1.234,50") e devolve ``None``, que reprova (falha fechada)."""
    digitos = "".join(str(unicodedata.digit(c)) if c.isdigit() else c for c in bruto)
    if "." in digitos or digitos.count(",") > 1:
        return None
    return _decimal(digitos.replace(",", "."))


def _numeros(texto: str) -> list[tuple[Decimal | None, bool]]:
    """Cada número do texto, com o valor e se é percentual ("10%", "10 por cento", "10 pct")."""
    return [
        (_valor_do_numero(m.group()), _SUFIXO_PERCENTUAL.match(texto, m.end()) is not None)
        for m in _NUMERO.finditer(texto)
    ]


def _sem_nomes_de_categoria(texto: str, nomes: Iterable[str]) -> str:
    for nome in nomes:
        texto = re.sub(re.escape(nome), " ", texto, flags=re.IGNORECASE)
    return texto


def _checks_da_oferta(
    sem_marcas: str,
    variantes: tuple[str, ...],
    cupom: CupomDaAlcada | None,
    nomes_com_numero: Iterable[str],
) -> set[str]:
    """Cupom e números (S6-P6 e M1 da revisão). Todo número tem de ser o cupom da Alçada."""
    checks: set[str] = set()
    sem_nomes = _sem_nomes_de_categoria(sem_marcas, nomes_com_numero)
    if _PERCENTUAL_SEM_NUMERO.search(_PERCENTUAL.sub(" ", sem_nomes)):
        checks.add(CHECK_CUPOM_DIVERGENTE)
    # R4 da revalidação: a oferta tem um cupom, então o texto cita no máximo um percentual.
    if len(_PERCENTUAL.findall(sem_nomes)) > _MAX_PERCENTUAIS:
        checks.add(CHECK_CUPOM_DIVERGENTE)
    if any(_categorias(v, (_OFERTA_FORA_DA_ALCADA,)) for v in variantes):
        checks.add(CHECK_CUPOM_DIVERGENTE)
    if cupom is None and any(_categorias(v, (_MENCAO_A_CUPOM,)) for v in variantes):
        checks.add(CHECK_CUPOM_DIVERGENTE)
    for valor, percentual in _numeros(sem_nomes):
        if valor is None or cupom is None:
            checks.add(CHECK_CUPOM_DIVERGENTE)
        elif percentual and valor > cupom.teto:
            checks.add(CHECK_ACIMA_DO_TETO)
        elif not cupom.aceita(valor):
            checks.add(CHECK_CUPOM_DIVERGENTE)
    return checks


def _variantes(texto: str) -> tuple[str, ...]:
    """O texto como veio e com as letras isoladas juntadas ("c p f", "G.a.r.a.n.t.i.d.o")."""
    return tuple(dict.fromkeys((texto, _colapsar(texto))))


def checks_proprios(texto: str) -> set[str]:
    """Checks dos padrões do S6 que não dependem do S5 (A1, A2 e M2 da revisão de segurança).

    ``validar_mensagem`` aplica estes padrões junto com os do S5. Exposto para o teste conferir
    que o S6 reprova sozinho, mesmo que o S5 mude.
    """
    return _checks_proprios(normalizar(v) for v in _variantes(texto))


def _checks_proprios(normalizados: Iterable[str]) -> set[str]:
    checks: set[str] = set()
    for normalizado in normalizados:
        if _PEDIDO_DE_DADO.search(normalizado):
            checks.add(CHECK_TERMO_PROIBIDO)
        if _URL_OU_CANAL.search(normalizado) or _URL_OU_CANAL.search(
            _PONTO_DISFARCADO.sub(".", normalizado)
        ):
            checks.add(CHECK_URL)
        if _PROMESSA_S6.search(normalizado):
            checks.add(CHECK_PROMESSA)
    return checks


def _checks(texto: str, cupom: CupomDaAlcada | None, config: ConfigValidadorMensagem) -> set[str]:
    nfkc = unicodedata.normalize("NFKC", texto)
    checks: set[str] = set()
    if not texto.strip():
        checks.add(CHECK_MENSAGEM_VAZIA)
    if len(texto) > LIMITE_CARACTERES:
        checks.add(CHECK_EXCEDE_300)
    if _MARCADOR_FALTA.search(nfkc) or _CHAVE_ABERTA.search(nfkc):
        checks.add(CHECK_VARIAVEL_AUSENTE)
    # Os marcadores saem só da busca de jargão, de HTML e de oferta: "<falta_cupom>" não é jargão.
    sem_marcas = _CHAVE_ABERTA.sub(" ", _MARCADOR_FALTA.sub(" ", nfkc))
    variantes = _variantes(sem_marcas)

    base = ConfigGuardrails(emojis_permitidos=True)
    if _REGRA_PII in _regras(texto, base):
        checks.add(CHECK_PII)
    if _REGRAS_DE_FORMATO & _regras(texto, ConfigGuardrails(emojis_permitidos=False)):
        checks.add(CHECK_FORMATO)
    if (
        len(_EXCLAMACAO.findall(nfkc)) > _MAX_EXCLAMACOES
        or _HTML.search(sem_marcas)
        or _LETRAS_DISFARCADAS.search(sem_marcas)
    ):
        checks.add(CHECK_FORMATO)

    conteudos = [c for c in CONTEUDOS_PROIBIDOS_S5 if c.categoria in _CHECK_DA_CATEGORIA_S5]
    termos = ConfigGuardrails(emojis_permitidos=True, termos_proibidos=config.termos_proibidos)
    for variante in variantes:
        for categoria in _categorias(variante, (*conteudos, _URL_EXTRA)):
            checks.add(_CHECK_DA_CATEGORIA_S5[categoria])
        if _REGRAS_DE_TERMO & _regras(variante, termos):
            checks.add(CHECK_TERMO_PROIBIDO)
    checks |= _checks_proprios(normalizar(v) for v in variantes)
    checks |= _checks_da_oferta(sem_marcas, variantes, cupom, config.nomes_com_numero)
    return checks


def _ordenar(checks: Iterable[str]) -> tuple[str, ...]:
    achados = set(checks)
    return tuple(c for c in CHECKS if c in achados)


# ----------------------------------------------------------------------------------------------
# Pontos de entrada
# ----------------------------------------------------------------------------------------------
def validar_mensagem(
    mensagem: str,
    *,
    cupom: CupomDaAlcada | None,
    config: ConfigValidadorMensagem | None = None,
) -> ResultadoValidacaoMensagem:
    """Valida uma mensagem de reativação contra o cupom da oferta (``None``: oferta sem cupom).

    É a regra única do S6: a mensagem do S5 e o texto editado pelo seller passam por aqui.
    Só lê: a mensagem volta idêntica em ``mensagem``.
    """
    if not isinstance(mensagem, str):
        raise ErroValidadorMensagem("a mensagem do S6 precisa ser texto")
    checks = _checks(mensagem, cupom, config or ConfigValidadorMensagem())
    return ResultadoValidacaoMensagem(mensagem=mensagem, checks=_ordenar(checks))


def validar_saida_do_s5(
    saida: Mapping[str, Any],
    *,
    oferta: ResultadoOferta,
    config: ConfigValidadorMensagem | None = None,
) -> ResultadoValidacaoMensagem:
    """Valida a saída do S5 (``mensagem`` e ``faltantes``) contra a oferta do S4 (Req 19.8).

    ``faltantes`` não vazio reprova com ``variavel_ausente`` mesmo que o marcador tenha saído do
    texto (falha fechada, Req 19.7).
    """
    mensagem = saida.get("mensagem")
    if not isinstance(mensagem, str):
        raise ErroValidadorMensagem("saída do S5 sem mensagem")
    resultado = validar_mensagem(mensagem, cupom=cupom_do_s4(oferta), config=config)
    if not saida.get("faltantes"):
        return resultado
    return ResultadoValidacaoMensagem(
        mensagem=mensagem, checks=_ordenar((*resultado.checks, CHECK_VARIAVEL_AUSENTE))
    )


def revalidar_texto_editado(
    texto: str,
    corpo: Mapping[str, Any] | None,
    config: ConfigValidadorMensagem | None = None,
) -> ResultadoValidacaoMensagem:
    """Revalida o texto editado pelo seller contra a oferta do corpo do Card (R-13, Req 43.10).

    Mesma regra de ``validar_saida_do_s5``. O cupom vem de ``corpo.oferta`` (``cupom_do_corpo``).
    """
    return validar_mensagem(texto, cupom=cupom_do_corpo(corpo), config=config)


@lru_cache(maxsize=1)
def _validador_contrato() -> Draft202012Validator:
    esquema: Mapping[str, Any] = json.loads(CONTRATO_S6.read_text(encoding="utf-8"))
    return Draft202012Validator(dict(esquema))


def validar_no_contrato(saida: Mapping[str, Any]) -> bool:
    """A saída do S6 valida contra o contrato (Req 35.2)."""
    return _validador_contrato().is_valid(dict(saida))


__all__ = [
    "CHECKS",
    "ConfigValidadorMensagem",
    "CupomDaAlcada",
    "ErroValidadorMensagem",
    "ResultadoValidacaoMensagem",
    "checks_proprios",
    "cupom_do_corpo",
    "cupom_do_s4",
    "revalidar_texto_editado",
    "validar_mensagem",
    "validar_no_contrato",
    "validar_saida_do_s5",
]
