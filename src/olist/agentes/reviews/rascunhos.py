"""Reviews: nova versão do rascunho do caso (``gerar_rascunho``, R-19; Req 2.7, 41.5, 14.6).

Depois de ``rejeitar``, ou de um rascunho descartado pelo S7, o seller pede outro rascunho. Este
módulo roda o S6 (redação) e o S7 (validação) e devolve o ``rascunho`` do corpo do Card
``review_caso``, pronto para o Serviço de Ações gravar. Ele não envia nada ao cliente (Req 14.6),
não lê o relógio e não escreve texto do cliente nem texto do rascunho no log.

**Versão (Req 2.7).** O S6 recebe o ``rascunho_id`` do rascunho anterior e o Gateway devolve a
versão seguinte. Se a versão que voltar não for maior que a anterior (por exemplo, o Gateway
reiniciou e perdeu o contador), a versão vira ``anterior + 1``. O ``rascunho_id`` do caso não muda
entre versões.

**S7 (R-13, Req 14.9).** O S7 só aprova ou reprova, e recebe o ``order_id`` do caso para não tratar
o número do pedido, que o S6 usa no template, como ``vazamento_pii``.

- Aprovado: ``{rascunho_id, versao, resumo, resposta, tom, checks: [], status: "proposto"}``.
- Reprovado: ``{rascunho_id, versao, checks, status: "descartado"}``, sem os textos (Esquema_Card
  1.1, ``corpo_review_caso.json``). O Card volta sem rascunho utilizável, com o check que explica
  o descarte, e o seller pode pedir outra versão.
- S6 sem rascunho (caso escalado, sem template, Gateway degradado): nenhuma versão nasce.
  ``rascunho`` fica ``None`` e o Serviço de Ações responde ``ERRO_INTERNO``, sem estimativa.
  O motivo, um código da REGRA ou do Gateway, vai ao Log_Estruturado.

**Camadas (ADR-003).** O módulo só conhece as portas ``RedigirVersao`` e ``ValidarRascunho``. A
raiz de composição liga a primeira ao pipeline do Reviews (S2 a S6) e a segunda ao S7 com a
``ConfigValidadorReview`` da configuração.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Final, Protocol

from olist.agentes.reviews.acoes import MOTIVO_CONTATO_BLOQUEADO, ContatoReview
from olist.agentes.reviews.s6_redator import CANAL_COMENTARIO_PUBLICO, ResultadoRedacao
from olist.agentes.reviews.s7_validador import (
    STATUS_CARD_DESCARTADO,
    ResultadoValidacaoReview,
)
from olist.observabilidade.log_estruturado import LogEstruturado

AGENTE: Final = "reviews_alertas"
EVENTO_RASCUNHO_INDISPONIVEL: Final = "rascunho_indisponivel"
STATUS_PROPOSTO: Final = "proposto"
MOTIVO_SEM_RASCUNHO: Final = "sem_rascunho"
CHAVES_ISENTAS_DO_LOG: Final = frozenset({"caso_id"})


@dataclass(frozen=True)
class ContextoRascunho:
    """O que o pipeline precisa para redigir a próxima versão. Sem texto do cliente."""

    caso_id: str
    order_id: str | None
    seller_id: str
    rascunho_id_anterior: str | None
    versao_anterior: int
    correlacao: str
    cliente_pseudo: str | None = None
    #: ``corpo.classificacao`` do Card (motivo, sentimento, severidade). O S6 usa só esses três.
    classificacao: Mapping[str, Any] | None = None


class RedigirVersao(Protocol):
    """Porta do S6: redige o rascunho do caso, com o ``rascunho_id`` anterior se houver."""

    def __call__(self, contexto: ContextoRascunho) -> ResultadoRedacao: ...


class ValidarRascunho(Protocol):
    """Porta do S7 (``validar_rascunho`` com a configuração vigente)."""

    def __call__(
        self, rascunho: Mapping[str, Any], *, order_id: str | None, canal: str | None = None
    ) -> ResultadoValidacaoReview: ...


VerificarContato = Callable[[str], ContatoReview]
"""``cliente_pseudo -> ContatoReview``: ``verificar_contato`` com fonte e Data_Referencia
injetadas pela raiz de composição. Pseudônimo fora do formato dá ``sem_opt_in``."""


@dataclass(frozen=True)
class RascunhoGerado:
    """``rascunho`` é o do corpo do Card, ou ``None`` quando o S6 não entregou rascunho.
    ``detalhes_log`` só leva identificadores, versão, status e códigos de check."""

    rascunho: Mapping[str, Any] | None
    detalhes_log: Mapping[str, Any]
    recusa: str | None = None


def contexto_do_card(card: Mapping[str, Any], *, correlacao: str) -> ContextoRascunho:
    """Lê do Card ``review_caso`` o caso, o pedido e o rascunho anterior."""
    corpo = card.get("corpo")
    corpo = corpo if isinstance(corpo, Mapping) else {}
    anterior = corpo.get("rascunho")
    anterior = anterior if isinstance(anterior, Mapping) else {}
    rascunho_id = anterior.get("rascunho_id")
    versao = anterior.get("versao")
    order_id = corpo.get("order_id")
    return ContextoRascunho(
        caso_id=str(corpo.get("caso_id", "")),
        order_id=order_id if isinstance(order_id, str) else None,
        seller_id=str(card.get("seller_id", "")),
        rascunho_id_anterior=rascunho_id if isinstance(rascunho_id, str) else None,
        versao_anterior=versao if isinstance(versao, int) and not isinstance(versao, bool) else 0,
        correlacao=correlacao,
        cliente_pseudo=corpo.get("cliente_pseudo")
        if isinstance(corpo.get("cliente_pseudo"), str)
        else None,
        classificacao=corpo["classificacao"]
        if isinstance(corpo.get("classificacao"), Mapping)
        else None,
    )


class GeradorRascunhos:
    """Roda S6 e S7 e monta o ``rascunho`` versionado do Card."""

    def __init__(
        self,
        *,
        redigir: RedigirVersao,
        validar: ValidarRascunho,
        log: LogEstruturado,
        verificar_contato: VerificarContato,
    ) -> None:
        self._verificar_contato = verificar_contato
        self._redigir = redigir
        self._validar = validar
        self._log = log

    def gerar_do_card(self, card: Mapping[str, Any], *, correlacao: str) -> RascunhoGerado:
        return self.gerar(contexto_do_card(card, correlacao=correlacao))

    def gerar(self, contexto: ContextoRascunho) -> RascunhoGerado:
        contato = self._verificar_contato(contexto.cliente_pseudo or "")
        if not contato.liberado:  # Req 15.3, 21.3: com bloqueio o S6 nem roda
            return RascunhoGerado(
                rascunho=None,
                detalhes_log={"rascunho_motivo": MOTIVO_CONTATO_BLOQUEADO},
                recusa=MOTIVO_CONTATO_BLOQUEADO,
            )
        redacao = self._redigir(contexto)
        if redacao.rascunho is None:
            return self._sem_rascunho(contexto, redacao)
        rascunho_id = contexto.rascunho_id_anterior or redacao.rascunho_id
        if rascunho_id is None:
            return self._sem_rascunho(contexto, redacao)
        versao = max(redacao.versao or 0, contexto.versao_anterior + 1)
        if redacao.canal == CANAL_COMENTARIO_PUBLICO:  # sem order_id no texto público (#307)
            validacao = self._validar(
                redacao.rascunho, order_id=contexto.order_id, canal=redacao.canal
            )
        else:
            validacao = self._validar(redacao.rascunho, order_id=contexto.order_id)
        rascunho = _rascunho_do_card(rascunho_id, versao, redacao.rascunho, validacao)
        return RascunhoGerado(
            rascunho=rascunho,
            detalhes_log={
                "rascunho_id": rascunho_id,
                "rascunho_versao": versao,
                "rascunho_status": rascunho["status"],
                "rascunho_checks": list(validacao.checks),
            },
        )

    def _sem_rascunho(
        self, contexto: ContextoRascunho, redacao: ResultadoRedacao
    ) -> RascunhoGerado:
        motivo = redacao.motivo or redacao.status_etapa or MOTIVO_SEM_RASCUNHO
        self._log.registrar(
            correlacao=contexto.correlacao,
            evento=EVENTO_RASCUNHO_INDISPONIVEL,
            agente=AGENTE,
            chaves_isentas=CHAVES_ISENTAS_DO_LOG,
            detalhes={"caso_id": contexto.caso_id, "motivo": motivo},
        )
        return RascunhoGerado(rascunho=None, detalhes_log={"rascunho_motivo": motivo})


def _rascunho_do_card(
    rascunho_id: str,
    versao: int,
    redigido: Mapping[str, Any],
    validacao: ResultadoValidacaoReview,
) -> dict[str, Any]:
    if not validacao.aprovado:
        return {
            "rascunho_id": rascunho_id,
            "versao": versao,
            "checks": list(validacao.checks),
            "status": STATUS_CARD_DESCARTADO,
        }
    return {
        "rascunho_id": rascunho_id,
        "versao": versao,
        "resumo": redigido["resumo"],
        "resposta": redigido["resposta"],
        "tom": redigido["tom"],
        "checks": [],
        "status": STATUS_PROPOSTO,
    }


__all__ = [
    "ContextoRascunho",
    "GeradorRascunhos",
    "RascunhoGerado",
    "RedigirVersao",
    "ValidarRascunho",
    "VerificarContato",
    "contexto_do_card",
]
