"""Reviews + Alertas S7 Validador_Review: Subagente_REGRA que aprova ou reprova o rascunho do S6
(Req 14.7 a 14.11, 41.13; R-13). Contrato de saída:
``contratos/subagentes/reviews_alertas_s7_validador_review.json`` (``aprovado`` e ``checks``).
Sem LLM, sem rede, sem relógio e sem texto de cliente em log, exceção ou resultado.

**Só aprova ou reprova (Req 14.9, decisão #193-P4).** O S7 nunca reescreve, corta nem mascara o
texto: ``validar_rascunho`` e ``revalidar_texto_editado`` devolvem só ``aprovado`` e ``checks``.
Uma nova versão do texto nasce de ``gerar_rascunho`` (S6) ou de ``editar`` (seller).

**Duas entradas, uma regra.** ``validar_rascunho`` valida ``resumo`` e ``resposta`` do S6.
``revalidar_texto_editado`` valida o texto que o seller editou (R-13, Req 41.13), por padrão como
``resposta``. As duas chamam ``_checks_do_campo``, então um texto passa ou reprova do mesmo jeito
nas duas. A ligação com ``POST /v1/acoes`` (``editar`` com 422 ``VALIDACAO_TEXTO``) é do Serviço de
Ações, que recebe um validador pela porta ``ValidadorTexto``.

**Checks (enum único de ``contratos/erro.json`` e do contrato do S7).**
- ``vazamento_pii``: os padrões compartilhados de PII (e-mail, CPF, CNPJ, telefone, CEP, endereço,
  número longo e identificador de 32 hexadecimais, que cobre ``customer_unique_id`` e o hexadecimal
  do ``cliente_pseudo``) pelo guardrail do Gateway. Nomes de pessoa não têm padrão: o Mascarador_PII
  cuida deles antes do S6.
- ``card_ilegivel`` (Req 14.11): texto vazio, menos de 2 palavras, caractere de controle ou mais
  de 30% de caracteres não alfabéticos. Premissa: o percentual conta sobre os caracteres que não
  são espaço, para que a pontuação e os números de um texto normal não o reprovem por causa dos
  espaços. Controle é a categoria Unicode ``Cc``, exceto quebra de linha, retorno e tabulação.
- ``limite_frases`` (Req 14.10): no máximo 2 frases no resumo e 4 na resposta.
- ``termo_proibido``: ``CONTEUDOS_PROIBIDOS_S6`` (reembolso, troca, prazo, decisão final, culpa,
  compensação, promessa genérica, exclamação e caixa alta) e a lista ``termos_proibidos`` da
  configuração.
- ``tom_agressivo`` (Req 14.9, OpenAPI 1.6.0): só dispara com termo da lista ``termos.agressivo``
  dos Dados_Sinteticos. Caixa alta e exclamação continuam ``termo_proibido``.

**Decisões (Req 48.3).** ``decisoes`` leva ``regra``, ``valor``, ``limiar`` e ``resultado`` de cada
verificação. O ``valor`` é sempre um número (contagem ou percentual), nunca o texto.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Final

from olist.agentes.reviews.s4_roteador_risco import ItemDecisao
from olist.agentes.reviews.s6_redator import (
    CANAL_COMENTARIO_PUBLICO,
    CONTEUDOS_PROIBIDOS_S6,
    MAX_FRASES_RESPOSTA,
    MAX_FRASES_RESUMO,
)
from olist.llm.gateway import ConfigGuardrails, ConteudoProibido, contar_frases, validar_texto

#: Menor trecho do ``order_id`` que o comentário público não pode conter (prefixo ou sufixo).
MIN_TRECHO_ORDER_ID: Final = 6
CHECK_VAZAMENTO_PII: Final = "vazamento_pii"
CHECK_CARD_ILEGIVEL: Final = "card_ilegivel"
CHECK_LIMITE_FRASES: Final = "limite_frases"
CHECK_TERMO_PROIBIDO: Final = "termo_proibido"
CHECK_TOM_AGRESSIVO: Final = "tom_agressivo"
#: Ordem do enum do contrato. ``checks`` sai sempre nesta ordem, sem repetição.
CHECKS: Final[tuple[str, ...]] = (
    CHECK_VAZAMENTO_PII,
    CHECK_CARD_ILEGIVEL,
    CHECK_LIMITE_FRASES,
    CHECK_TERMO_PROIBIDO,
    CHECK_TOM_AGRESSIVO,
)

CAMPO_RESUMO: Final = "resumo"
CAMPO_RESPOSTA: Final = "resposta"
MAX_FRASES_POR_CAMPO: Final[Mapping[str, int]] = {
    CAMPO_RESUMO: MAX_FRASES_RESUMO,
    CAMPO_RESPOSTA: MAX_FRASES_RESPOSTA,
}

#: Req 14.11 e design do Reviews.
MIN_PALAVRAS: Final = 2
MAX_PERCENTUAL_NAO_ALFABETICO: Final = 30

STATUS_APROVADO: Final = "aprovado"
STATUS_REPROVADO: Final = "reprovado"
STATUS_CARD_DESCARTADO: Final = "descartado"

#: Regras do guardrail do Gateway que o S7 usa (``llm.guardrails``).
_REGRA_PII: Final = "pii"
_REGRAS_TERMO: Final = frozenset({"termo_proibido", "conteudo_proibido"})
_CONTROLE_PERMITIDO: Final = frozenset("\n\r\t")
_PALAVRA: Final = re.compile(r"[^\W\d_]+")


class ErroValidador(ValueError):
    """Entrada inconsistente do S7. A mensagem nunca traz texto de cliente."""


@dataclass(frozen=True)
class ConfigValidadorReview:
    """Listas da configuração que o S7 usa.

    ``termos_proibidos`` vem da configuração do agente e ``termos_agressivos`` de
    ``termos.agressivo`` (``sinteticos_termos``). Nada literal aqui.
    """

    termos_proibidos: tuple[str, ...] = ()
    termos_agressivos: tuple[str, ...] = ()
    conteudos_proibidos: tuple[ConteudoProibido, ...] = CONTEUDOS_PROIBIDOS_S6

    @classmethod
    def de_listas(
        cls,
        *,
        termos_proibidos: Iterable[str] = (),
        termos_agressivos: Iterable[str] = (),
    ) -> ConfigValidadorReview:
        return cls(tuple(termos_proibidos), tuple(termos_agressivos))


@dataclass(frozen=True)
class ResultadoValidacaoReview:
    """Saída do S7. ``checks`` são códigos do enum, nunca trechos do texto."""

    aprovado: bool
    checks: tuple[str, ...] = ()
    #: Itens de ``decisoes`` do Card (Req 48.3). Fora do contrato.
    decisoes: tuple[ItemDecisao, ...] = ()

    def como_dict(self) -> dict[str, Any]:
        """Saída no formato do contrato do S7."""
        return {"aprovado": self.aprovado, "checks": list(self.checks)}

    def decisoes_do_card(self) -> list[dict[str, Any]]:
        return [d.como_dict() for d in self.decisoes]


def aplicar_ao_rascunho_do_card(
    rascunho: Mapping[str, Any], resultado: ResultadoValidacaoReview
) -> dict[str, Any]:
    """Cópia do ``rascunho`` do Card com ``checks`` e ``status`` do S7.

    Reprovado, o ``status`` vira ``descartado``. Aprovado, o ``status`` não muda. ``resumo`` e
    ``resposta`` seguem idênticos: o S7 não reescreve (Req 14.9).
    """
    final = dict(rascunho)
    final["checks"] = list(resultado.checks)
    if not resultado.aprovado:
        final["status"] = STATUS_CARD_DESCARTADO
    return final


# ----------------------------------------------------------------------------------------------
# Regras
# ----------------------------------------------------------------------------------------------
def percentual_nao_alfabetico(texto: str) -> float:
    """Percentual (0 a 100) dos caracteres que não são espaço e não são letra."""
    uteis = [c for c in texto if not c.isspace()]
    if not uteis:
        return 100.0
    return 100.0 * sum(1 for c in uteis if not c.isalpha()) / len(uteis)


def _tem_controle(texto: str) -> bool:
    return any(unicodedata.category(c) == "Cc" and c not in _CONTROLE_PERMITIDO for c in texto)


def _ilegivel(texto: str) -> tuple[bool, float]:
    """``(ilegível, percentual não alfabético)`` do texto (Req 14.11)."""
    percentual = percentual_nao_alfabetico(texto)
    ilegivel = (
        not texto.strip()
        or len(_PALAVRA.findall(texto)) < MIN_PALAVRAS
        or _tem_controle(texto)
        or percentual > MAX_PERCENTUAL_NAO_ALFABETICO
    )
    return ilegivel, round(percentual, 1)


def _falhas(texto: str, config: ConfigGuardrails, campo: str) -> list[str]:
    """Regras do guardrail do Gateway que o texto viola. Emoji, número e invisível não contam."""
    resultado = validar_texto(texto, None, config, campo=campo)
    return [f.regra for f in resultado.falhas]


def _sem_order_id(texto: str, order_id: str | None) -> str:
    """Cópia do texto sem as ocorrências exatas do ``order_id`` do caso, só para detectar PII.

    O S6 preenche ``{numero_pedido}`` com o ``order_id`` (32 hexadecimais, permitido pelo
    ADR-007). A busca ignora maiúscula e exige que o valor não encoste em outro caractere
    alfanumérico, para que um hexadecimal maior que o contenha continue reprovando. Sem
    ``order_id``, não remove nada (falha fechada).
    """
    if not isinstance(order_id, str) or not order_id.strip():
        return texto
    padrao = rf"(?<![0-9A-Za-z]){re.escape(order_id.strip())}(?![0-9A-Za-z])"
    return re.sub(padrao, " ", texto, flags=re.IGNORECASE)


def _tem_trecho_do_order_id(texto: str, order_id: str | None) -> bool:
    """Verdadeiro se o texto traz qualquer trecho de 6 ou mais caracteres do ``order_id``.

    Cobre o valor completo e prefixo ou sufixo de 6 ou mais hexadecimais (comentário público,
    issue #307). A busca ignora maiúscula. Sem ``order_id``, não há o que comparar.
    """
    if not isinstance(order_id, str):
        return False
    alvo = order_id.strip().lower()
    minusculo = texto.lower()
    n = MIN_TRECHO_ORDER_ID
    return any(alvo[i : i + n] in minusculo for i in range(max(len(alvo) - n + 1, 0)))


def _checks_do_campo(
    texto: object,
    campo: str,
    config: ConfigValidadorReview,
    order_id: str | None = None,
    canal: str | None = None,
) -> tuple[set[str], list[ItemDecisao]]:
    """Checks e decisões de um campo. Valor que não é texto é ilegível."""
    limite = MAX_FRASES_POR_CAMPO[campo]
    if not isinstance(texto, str):
        item = ItemDecisao(f"{CHECK_CARD_ILEGIVEL}_{campo}", None, None, STATUS_REPROVADO)
        return {CHECK_CARD_ILEGIVEL}, [item]
    base = ConfigGuardrails(emojis_permitidos=True)
    publico = canal == CANAL_COMENTARIO_PUBLICO
    # Comentário público não mostra order_id, nem completo nem parcial (issue #307).
    para_pii = texto if publico else _sem_order_id(texto, order_id)
    em_pii = sum(1 for r in _falhas(para_pii, base, campo) if r == _REGRA_PII)
    if publico and _tem_trecho_do_order_id(texto, order_id):
        em_pii = max(em_pii, 1)
    proibidos = ConfigGuardrails(
        emojis_permitidos=True,
        termos_proibidos=config.termos_proibidos,
        conteudos_proibidos=config.conteudos_proibidos,
    )
    em_termos = sum(1 for r in _falhas(texto, proibidos, campo) if r in _REGRAS_TERMO)
    agressivos = ConfigGuardrails(emojis_permitidos=True, termos_proibidos=config.termos_agressivos)
    em_agressivo = sum(1 for r in _falhas(texto, agressivos, campo) if r in _REGRAS_TERMO)
    ilegivel, percentual = _ilegivel(texto)
    frases = contar_frases(texto)

    checks: set[str] = set()
    if em_pii:
        checks.add(CHECK_VAZAMENTO_PII)
    if ilegivel:
        checks.add(CHECK_CARD_ILEGIVEL)
    if frases > limite:
        checks.add(CHECK_LIMITE_FRASES)
    if em_termos:
        checks.add(CHECK_TERMO_PROIBIDO)
    if em_agressivo:
        checks.add(CHECK_TOM_AGRESSIVO)

    def _resultado(reprovou: bool) -> str:
        return STATUS_REPROVADO if reprovou else STATUS_APROVADO

    decisoes = [
        ItemDecisao(f"{CHECK_VAZAMENTO_PII}_{campo}", em_pii, 0, _resultado(em_pii > 0)),
        ItemDecisao(
            f"{CHECK_CARD_ILEGIVEL}_{campo}",
            percentual,
            MAX_PERCENTUAL_NAO_ALFABETICO,
            _resultado(ilegivel),
        ),
        ItemDecisao(f"{CHECK_LIMITE_FRASES}_{campo}", frases, limite, _resultado(frases > limite)),
        ItemDecisao(f"{CHECK_TERMO_PROIBIDO}_{campo}", em_termos, 0, _resultado(em_termos > 0)),
        ItemDecisao(
            f"{CHECK_TOM_AGRESSIVO}_{campo}", em_agressivo, 0, _resultado(em_agressivo > 0)
        ),
    ]
    return checks, decisoes


def _montar(
    por_campo: list[tuple[set[str], list[ItemDecisao]]],
) -> ResultadoValidacaoReview:
    achados: set[str] = set().union(*(c for c, _ in por_campo))
    checks = tuple(c for c in CHECKS if c in achados)
    decisoes = tuple(d for _, itens in por_campo for d in itens)
    return ResultadoValidacaoReview(aprovado=not checks, checks=checks, decisoes=decisoes)


# ----------------------------------------------------------------------------------------------
# Pontos de entrada
# ----------------------------------------------------------------------------------------------
def validar_rascunho(
    rascunho: Mapping[str, Any],
    config: ConfigValidadorReview | None = None,
    *,
    order_id: str | None = None,
    canal: str | None = None,
) -> ResultadoValidacaoReview:
    """Valida o rascunho do S6 (``resumo`` e ``resposta``). Campo ausente ou que não é texto é
    ``card_ilegivel``. Só lê: o rascunho não é alterado (Req 14.9).

    ``order_id`` é o do caso: suas ocorrências exatas não contam como ``vazamento_pii``, porque o
    S6 o usa como número do pedido (ADR-007). Qualquer outro identificador continua reprovando.
    Com ``canal="comentario_publico"`` não há exceção: o ``order_id``, inteiro ou em trecho de 6
    ou mais caracteres, reprova como ``vazamento_pii``.
    """
    cfg = config or ConfigValidadorReview()
    return _montar(
        [
            _checks_do_campo(rascunho.get(campo), campo, cfg, order_id, canal)
            for campo in (CAMPO_RESUMO, CAMPO_RESPOSTA)
        ]
    )


def revalidar_texto_editado(
    texto: str,
    config: ConfigValidadorReview | None = None,
    *,
    campo: str = CAMPO_RESPOSTA,
    order_id: str | None = None,
    canal: str | None = None,
) -> ResultadoValidacaoReview:
    """Revalida o texto editado pelo seller com a mesma regra do rascunho (R-13, Req 41.13).

    ``campo`` é ``resposta`` (padrão, limite de 4 frases) ou ``resumo`` (limite de 2).
    ``order_id`` e ``canal`` têm o mesmo efeito de ``validar_rascunho``.
    """
    if campo not in MAX_FRASES_POR_CAMPO:
        raise ErroValidador("campo desconhecido")
    return _montar(
        [_checks_do_campo(texto, campo, config or ConfigValidadorReview(), order_id, canal)]
    )


__all__ = [
    "CHECKS",
    "ConfigValidadorReview",
    "ErroValidador",
    "ResultadoValidacaoReview",
    "aplicar_ao_rascunho_do_card",
    "percentual_nao_alfabetico",
    "revalidar_texto_editado",
    "validar_rascunho",
]
