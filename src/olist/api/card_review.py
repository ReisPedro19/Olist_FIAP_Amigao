"""Card ``review_caso``: da análise do pipeline ao Card validado e guardado (tarefa 17.4; Req 46.4,
46.6, 48.3).

O pipeline do Reviews (``agentes.reviews.pipeline``) entrega a análise do caso. Aqui ela vira a
``EntradaCard`` do Montador, que valida o Card contra o Esquema_Card 1.1 e o descarta com
``CARD_INVALIDO`` se falhar. Só depois de válido o Card entra no repositório de Cards, de onde a
caixa de entrada (17.1) e o Serviço de Ações o leem. A camada ``api`` não importa ``agentes``: a
análise chega por ``Protocol``.

``decisoes`` (Req 48.3): o ``score_risco`` do S4 contra ``roteamento.score_limiar``, lido da
configuração da ``versao_config`` do Card. Sem LLM.

``sinais_contexto`` (FE Req 24.1): a raiz passa a porta ``NotasDoCaso``, que devolve as notas de
sinal do caso pela Data_Referencia do envelope. O Montador valida as notas com o Card.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import date
from typing import Any, Final, Protocol

from olist.api.montador_card import REGRAS_POR_TIPO, EntradaCard, MontadorCard, RegraDecisao
from olist.nucleo.acoes import RepositorioCards

TIPO_CARD: Final = "review_caso"
VERSAO_CARD_INICIAL: Final = 1


class CasoDoCard(Protocol):
    """O que o Card lê do caso (``agentes.reviews.casos.CasoAberto``)."""

    @property
    def caso_id(self) -> str: ...

    @property
    def seller_id(self) -> str: ...

    @property
    def order_id(self) -> str | None: ...


NotasDoCaso = Callable[[str, str | None, date], Sequence[Mapping[str, Any]]]
"""``(seller_id, order_id, data_referencia) -> sinais_contexto`` do Card do caso."""


class AnaliseDoCaso(Protocol):
    """O que o Card lê da análise (``agentes.reviews.pipeline.AnaliseReviews``)."""

    @property
    def etapas(self) -> Sequence[Mapping[str, Any]]: ...

    @property
    def corpo(self) -> Mapping[str, Any]: ...

    @property
    def confianca(self) -> str: ...

    @property
    def usa_llm(self) -> bool: ...

    @property
    def perfil_usado(self) -> str | None: ...

    @property
    def fallback(self) -> bool: ...

    @property
    def texto_padrao(self) -> bool: ...

    @property
    def valores(self) -> Mapping[str, Any]: ...


class EnvelopeDoCard(Protocol):
    """O que o Card lê do envelope do Orquestrador (``nucleo.orquestrador.Envelope``)."""

    @property
    def correlacao(self) -> str: ...

    @property
    def data_referencia(self) -> date: ...

    @property
    def versao_config(self) -> int: ...

    @property
    def modo_simulado(self) -> bool: ...


def _avaliar_score(valor: float, parametros: Mapping[str, Any]) -> str:
    limiar = parametros["roteamento"]["score_limiar"]
    return "risco_alto" if valor >= limiar else "sem_risco_alto"


REGRAS_REVIEWS: Final[tuple[RegraDecisao, ...]] = (
    RegraDecisao(
        regra="score_risco",
        subagente="roteador_risco",
        caminho_valor="score",
        caminho_limiar="roteamento.score_limiar",
        avaliar=_avaliar_score,
    ),
)
REGRAS_COM_REVIEWS: Final[Mapping[str, tuple[RegraDecisao, ...]]] = {
    **REGRAS_POR_TIPO,
    TIPO_CARD: REGRAS_REVIEWS,
}


def id_do_card(caso_id: str) -> str:
    """Um Card por caso: o ``card_id`` deriva do ``caso_id``."""
    return f"card-{caso_id}"


def montar_card_review(
    caso: CasoDoCard,
    analise: AnaliseDoCaso,
    envelope: EnvelopeDoCard,
    *,
    montador: MontadorCard,
    repositorio: RepositorioCards,
    notas: NotasDoCaso | None = None,
) -> Mapping[str, Any]:
    """Monta, valida e guarda o Card do caso. Levanta ``ErroApi`` se o Card for inválido."""
    sinais = () if notas is None else notas(caso.seller_id, caso.order_id, envelope.data_referencia)
    card = montador.montar(
        EntradaCard(
            tipo=TIPO_CARD,
            card_id=id_do_card(caso.caso_id),
            versao_card=VERSAO_CARD_INICIAL,
            seller_id=caso.seller_id,
            correlacao=envelope.correlacao,
            versao_config=envelope.versao_config,
            data_referencia=envelope.data_referencia,
            confianca=analise.confianca,
            n=1,
            dados_insuficientes=False,
            usa_llm=analise.usa_llm,
            perfil_usado=analise.perfil_usado,
            fallback=analise.fallback,
            texto_padrao=analise.texto_padrao,
            modo_simulado=envelope.modo_simulado,
            corpo=analise.corpo,
            etapas=analise.etapas,
            parametros=analise.valores,
            sinais_contexto=tuple(sinais),
            dado_sensivel=True,
        )
    )
    repositorio.salvar(card)
    return card
