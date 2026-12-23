"""Apoio dos testes de ``gerar_rascunho`` (tarefa 16.4): S6 e S7 com dublês sobre o Serviço de
Ações real. O S6 é um dublê que usa o ``VersionadorRascunhos`` do Gateway (mesma regra de versão),
e o S7 é o real. Sem rede, sem credenciais e sem data atual.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Final

from olist.agentes.reviews.acoes import LIBERADO
from olist.agentes.reviews.rascunhos import ContextoRascunho, GeradorRascunhos
from olist.agentes.reviews.s6_redator import STATUS_DEGRADADO, STATUS_OK, ResultadoRedacao
from olist.agentes.reviews.s7_validador import (
    ConfigValidadorReview,
    ResultadoValidacaoReview,
    validar_rascunho,
)
from olist.composicao.rascunhos import montar_efeito_gerar_rascunho
from olist.llm.rascunhos import FonteRascunhoSequencial, VersionadorRascunhos
from olist.nucleo.acoes import EfeitoAcao
from olist.nucleo.rascunhos import ServicoRascunhos
from olist.observabilidade.log_estruturado import (
    EntradaLog,
    LogEstruturado,
    RepositorioLogEmMemoria,
)
from tests.nucleo.apoio_acoes import (
    INSTANTE,
    REVIEW,
    REVIEW_ESCALADO,
    SELLER,
    USUARIO,
    Montagem,
    montar,
)

RESUMO: Final = "Pedido atrasado e cliente aguardando retorno."
RESPOSTA: Final = "Olá. Lamentamos o ocorrido e já estamos cuidando do seu pedido."
TOM: Final = "empatico"
CASO_ID: Final = "caso-0001"
ORDER_ID: Final = "e481f51cbdc54678b7cc49136f2d6af7"
CORRELACAO: Final = "c-0001"


@dataclass
class RedatorFalso:
    """S6 do teste. ``textos`` é a fila de saídas; ``degradar`` simula o Gateway sem rascunho."""

    resposta: str = RESPOSTA
    degradar: str | None = None
    contextos: list[ContextoRascunho] = field(default_factory=list)
    versionador: VersionadorRascunhos = field(
        default_factory=lambda: VersionadorRascunhos(FonteRascunhoSequencial())
    )

    def __call__(self, contexto: ContextoRascunho) -> ResultadoRedacao:
        self.contextos.append(contexto)
        if self.degradar is not None:
            return ResultadoRedacao(
                rascunho=None, status_etapa=STATUS_DEGRADADO, motivo=self.degradar
            )
        ref = self.versionador.registrar(contexto.rascunho_id_anterior)
        return ResultadoRedacao(
            rascunho={"resumo": RESUMO, "resposta": self.resposta, "tom": TOM},
            status_etapa=STATUS_OK,
            rascunho_id=ref.rascunho_id,
            versao=ref.versao,
        )


@dataclass
class Rascunhos:
    montagem: Montagem
    servico: ServicoRascunhos
    redator: RedatorFalso
    repo_log: RepositorioLogEmMemoria
    ordens_do_s7: list[str | None]

    def entradas(self, evento: str) -> list[EntradaLog]:
        return [e for e in self.repo_log.consultar() if e.evento == evento]

    def gerar(self, caso_id: str = CASO_ID, **extra: Any) -> dict[str, Any]:
        return self.servico.gerar(
            caso_id=caso_id,
            usuario_id=extra.pop("usuario_id", USUARIO),
            seller_id=extra.pop("seller_id", SELLER),
            correlacao=CORRELACAO,
            **extra,
        )


def localizador(
    montagem: Montagem, *, obsoleto: bool = False
) -> Callable[[str, str], Mapping[str, Any] | None]:
    """Localiza o Card pelo ``corpo.caso_id`` entre os Cards do seller, como a 17.4 fará.

    ``obsoleto`` devolve o Card com a versão anterior à gravada, como se outra ação tivesse
    mudado o Card entre a leitura e o registro (corrida que dá 409 ``CONFLITO_VERSAO``).
    """
    ids = {"caso-0001": REVIEW, "caso-0002": REVIEW_ESCALADO}

    def achar(caso_id: str, seller_id: str) -> Mapping[str, Any] | None:
        card_id = ids.get(caso_id)
        card = montagem.cards.obter(card_id) if card_id else None
        if card is None or card.get("seller_id") != seller_id:
            return None
        if obsoleto:
            card["versao_card"] = int(card["versao_card"]) - 1
        return card

    return achar


def efeitos_de_rascunho(
    redator: RedatorFalso, log: LogEstruturado, ordens: list[str | None] | None = None
) -> dict[str, EfeitoAcao]:
    """``efeitos`` de ``ServicoAcoes`` com ``gerar_rascunho`` sobre o S6 de dublê e o S7 real."""

    def s7(rascunho: Mapping[str, Any], *, order_id: str | None) -> ResultadoValidacaoReview:
        if ordens is not None:
            ordens.append(order_id)
        return validar_rascunho(rascunho, ConfigValidadorReview(), order_id=order_id)

    gerador = GeradorRascunhos(
        redigir=redator, validar=s7, log=log, verificar_contato=lambda _: LIBERADO
    )
    return {"gerar_rascunho": montar_efeito_gerar_rascunho(gerador)}


def montar_rascunhos(
    *,
    resposta: str = RESPOSTA,
    degradar: str | None = None,
    instante: Callable[[], datetime] | None = None,
) -> Rascunhos:
    repo_log = RepositorioLogEmMemoria()
    log = LogEstruturado(repo_log, relogio=lambda: datetime(2018, 8, 20, tzinfo=UTC))
    redator = RedatorFalso(resposta=resposta, degradar=degradar)
    ordens: list[str | None] = []
    montagem = montar(
        efeitos=efeitos_de_rascunho(redator, log, ordens),
        instante=instante or (lambda: INSTANTE),
    )
    servico = ServicoRascunhos(acoes=montagem.servico, localizar_card=localizador(montagem))
    return Rascunhos(montagem, servico, redator, repo_log, ordens)
