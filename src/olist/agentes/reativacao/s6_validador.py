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
from olist.llm.gateway import ConfigGuardrails, ConteudoProibido, validar_texto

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
#: Oferta que a Alçada não cobre (S6-P6). Sobre o texto normalizado, sem acento. Sem "presente",
#: que o S5 proíbe no complemento: a categoria "relógios e presentes" entra no template.
_OFERTA_FORA_DA_ALCADA: Final = ConteudoProibido(
    "oferta_fora_da_alcada",
    r"r\$|\breais\b|\bbrindes?\b|\bgratis\b|\bgratuit\w*|\bcashback\b|\bvouchers?\b"
    r"|\bbonus\b|\bcreditos?\b|\bmetade do preco\b",
)
#: Menção a cupom ou desconto: só cabe quando a oferta do Card é cupom.
_MENCAO_A_CUPOM: Final = ConteudoProibido(
    "mencao_a_cupom", r"\bcupo(?:m|ns)\b|\bdescont\w*|\bpromoc\w*|\bliquidac\w*|\babatiment\w*"
)

_MARCADOR_FALTA: Final = re.compile(r"<\s*falta_[^<>\s]*\s*>", re.IGNORECASE)
_CHAVE_ABERTA: Final = re.compile(r"\{\s*[A-Za-z_][A-Za-z0-9_]*\s*\}")
#: Percentual escrito com número: "10%", "7,5 %", "10 por cento".
_PERCENTUAL: Final = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:%|por\s*cento\b)", re.IGNORECASE)
#: "%" ou "por cento" que sobra depois de tirar os percentuais com número ("dez por cento"): não
#: dá para conferir com a Alçada, então reprova.
_PERCENTUAL_SEM_NUMERO: Final = re.compile(r"%|\bpor\s*cento\b", re.IGNORECASE)
_EXCLAMACAO_REPETIDA: Final = re.compile(r"!\s*!")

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

    @classmethod
    def de_listas(cls, *, termos_proibidos: Iterable[str] = ()) -> ConfigValidadorMensagem:
        return cls(tuple(termos_proibidos))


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
    if any(v is None for v in valores):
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


def _percentuais(texto: str) -> list[Decimal]:
    valores = []
    for achado in _PERCENTUAL.finditer(texto):
        numero = _decimal(achado.group(1).replace(",", "."))
        if numero is not None:
            valores.append(numero)
    return valores


def _checks_da_oferta(nfkc: str, sem_marcas: str, cupom: CupomDaAlcada | None) -> set[str]:
    checks: set[str] = set()
    percentuais = _percentuais(nfkc)
    if _PERCENTUAL_SEM_NUMERO.search(_PERCENTUAL.sub(" ", nfkc)):
        checks.add(CHECK_CUPOM_DIVERGENTE)
    if _categorias(sem_marcas, (_OFERTA_FORA_DA_ALCADA,)):
        checks.add(CHECK_CUPOM_DIVERGENTE)
    if cupom is None:
        if percentuais or _categorias(sem_marcas, (_MENCAO_A_CUPOM,)):
            checks.add(CHECK_CUPOM_DIVERGENTE)
        return checks
    for percentual in percentuais:
        if percentual > cupom.teto:
            checks.add(CHECK_ACIMA_DO_TETO)
        elif not cupom.aceita(percentual):
            checks.add(CHECK_CUPOM_DIVERGENTE)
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
    # Os marcadores saem só da busca de jargão e de oferta: "<falta_cupom>" não é jargão.
    sem_marcas = _CHAVE_ABERTA.sub(" ", _MARCADOR_FALTA.sub(" ", nfkc))

    base = ConfigGuardrails(emojis_permitidos=True)
    if _REGRA_PII in _regras(texto, base):
        checks.add(CHECK_PII)
    if _REGRAS_DE_FORMATO & _regras(texto, ConfigGuardrails(emojis_permitidos=False)):
        checks.add(CHECK_FORMATO)
    if _EXCLAMACAO_REPETIDA.search(nfkc):
        checks.add(CHECK_FORMATO)

    conteudos = [c for c in CONTEUDOS_PROIBIDOS_S5 if c.categoria in _CHECK_DA_CATEGORIA_S5]
    for categoria in _categorias(sem_marcas, (*conteudos, _URL_EXTRA)):
        checks.add(_CHECK_DA_CATEGORIA_S5[categoria])
    termos = ConfigGuardrails(emojis_permitidos=True, termos_proibidos=config.termos_proibidos)
    if _REGRAS_DE_TERMO & _regras(sem_marcas, termos):
        checks.add(CHECK_TERMO_PROIBIDO)

    checks |= _checks_da_oferta(nfkc, sem_marcas, cupom)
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
    "cupom_do_corpo",
    "cupom_do_s4",
    "revalidar_texto_editado",
    "validar_mensagem",
    "validar_no_contrato",
    "validar_saida_do_s5",
]
