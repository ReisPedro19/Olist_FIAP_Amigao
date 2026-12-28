"""Serviço do Reviews + Alertas na aplicação: caixa de entrada, rascunhos, Fila e varredura diária
(tarefa 17.4; ADR-008; Req 1.3, 20.6, 20.7, 41.14).

Este módulo reúne o que as rotas e o Agendador usam do Reviews, sem HTTP e sem SQL:

- ``CardsDeCasos`` liga o repositório de Cards às portas do ``ServicoCasos`` (17.1) e do
  ``ServicoRascunhos`` (16.4).
- ``FatosDoReviews`` é a ``FonteDeFatos`` do Agendador (9.3). ``prazo_vencido`` e
  ``avaliacao_registrada`` (Req 15.1) têm fonte. A mensagem do cliente e os fatos da Reativação
  ainda não estão ligados, então voltam vazios. Os eventos de outros agentes que o Agendador
  gera (``agendador_diario``, ``relatorio_semanal``, ``base_atualizada``) não passam: a varredura
  só entrega ao Orquestrador os eventos que a tabela de roteamento manda ao ``reviews_alertas``.
- ``ServicoReviews.varrer_dia`` é a varredura diária de uma Data_Referencia (R-04): o Agendador gera
  os eventos, o Orquestrador os entrega ao Agente (que abre os casos) e o detector de
  ``padrao_recorrente`` (15.5) varre os casos do dia e emite o sinal pelo Barramento, que o manda à
  Fila de Análise Humana (Req 20.7).

Nenhum cálculo usa a data atual. A Data_Referencia é argumento e o relógio é injetado.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Final

from olist.nucleo.acoes import Card, RepositorioCardsEmMemoria
from olist.nucleo.agendador import SELLER_DA_PLATAFORMA, Agendador, Fato
from olist.nucleo.analise_humana import FilaAnaliseHumana
from olist.nucleo.barramento import Barramento
from olist.nucleo.casos import ServicoCasos
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.estados_card import TIPO_REVIEW
from olist.nucleo.orquestrador import Envelope, Orquestrador
from olist.nucleo.rascunhos import ServicoRascunhos

AGENTE_REVIEWS: Final = "reviews_alertas"
EVENTO_VARREDURA: Final = "varredura_diaria"

Prazos = Callable[[date], Iterable[tuple[str, str]]]
"""``Data_Referencia -> (seller_id, order_id)`` dos pedidos de prazo vencido."""
Avaliacoes = Callable[[date], Iterable[tuple[str, str, str]]]
"""``Data_Referencia -> (seller_id, review_id, order_id)`` das avaliações do dia."""


class CardsDeCasos:
    """Cards ``review_caso`` do repositório, nas portas da caixa de entrada e dos rascunhos."""

    def __init__(self, cards: RepositorioCardsEmMemoria) -> None:
        self._cards = cards

    def listar_por_seller(self, seller_id: str) -> list[Card]:
        return self._cards.listar(tipo=TIPO_REVIEW, seller_id=seller_id)

    def obter_por_caso(self, caso_id: str) -> Card | None:
        for card in self._cards.listar(tipo=TIPO_REVIEW):
            if card.get("corpo", {}).get("caso_id") == caso_id:
                return card
        return None

    def localizar(self, caso_id: str, seller_id: str) -> Card | None:
        """Porta ``LocalizadorCardCaso``: o Serviço de Rascunhos confere o dono depois."""
        return self.obter_por_caso(caso_id)

    def de_atraso(self) -> list[Card]:
        """Cards de casos de ``atraso``, de todos os sellers, para o detector de padrão."""
        return [
            c for c in self._cards.listar(tipo=TIPO_REVIEW) if c["corpo"].get("tipo") == "atraso"
        ]


class FatosDoReviews:
    """``FonteDeFatos`` do Agendador com os prazos vencidos e as avaliações do dia do Reviews."""

    def __init__(self, prazos: Prazos, avaliacoes: Avaliacoes = lambda data: ()) -> None:
        self._prazos = prazos
        self._avaliacoes = avaliacoes

    def prazos_vencidos(self, data: date) -> Iterable[Fato]:
        return [
            Fato(identificador=order_id, seller_id=seller_id, dados={"order_id": order_id})
            for seller_id, order_id in self._prazos(data)
        ]

    def avaliacoes_do_dia(self, data: date) -> Iterable[Fato]:
        """Um fato por avaliação e seller, com o payload de ``avaliacao_registrada.json``."""
        return [
            Fato(
                identificador=review_id,
                seller_id=seller_id,
                dados={"review_id": review_id, "order_id": order_id},
            )
            for seller_id, review_id, order_id in self._avaliacoes(data)
        ]

    def mensagens_do_dia(self, data: date) -> Iterable[Fato]:
        return ()

    def pedidos_entregues_no_dia(self, data: date) -> Iterable[Fato]:
        return ()

    def carga_concluida(self, data: date) -> str | None:
        return None


@dataclass(frozen=True)
class ResultadoDoDia:
    """O que a varredura de uma Data_Referencia fez. Só contagens."""

    data_referencia: date
    eventos: int
    falhas: int
    padroes_emitidos: int
    padroes_suprimidos: int
    padroes_recusados: int


class ServicoReviews:
    """O que a aplicação usa do Reviews: leitura de casos, rascunhos, Fila e varredura."""

    def __init__(
        self,
        *,
        casos: ServicoCasos,
        rascunhos: ServicoRascunhos,
        fila: FilaAnaliseHumana,
        agendador: Agendador,
        orquestrador: Orquestrador,
        barramento: Barramento,
        configuracao: ConfiguracaoViva,
        varrer_padroes: Callable[..., Any],
        relogio: Callable[[], datetime],
        correlacao: Callable[[], str],
        modo_simulado: Callable[[], bool] = lambda: True,
    ) -> None:
        self.casos = casos
        self.rascunhos = rascunhos
        self.fila = fila
        self._agendador = agendador
        self._orquestrador = orquestrador
        self._barramento = barramento
        self._configuracao = configuracao
        self._varrer_padroes = varrer_padroes
        self._relogio = relogio
        self._correlacao = correlacao
        self._modo_simulado = modo_simulado

    def varrer_dia(self, data_referencia: date) -> ResultadoDoDia:
        """Varredura diária do Reviews na ``data_referencia`` (R-04).

        Com o agente desabilitado (Req 29.7) o Orquestrador ignora os eventos e o detector não
        roda. O resultado traz só contagens.
        """
        eventos = [
            e
            for e in self._agendador.eventos_do_dia(data_referencia)
            if self._orquestrador.agente_do_evento(e.tipo) == AGENTE_REVIEWS
        ]
        resultados = self._orquestrador.processar_dia(eventos, data_referencia)
        falhas = sum(1 for r in resultados if r.status == "falhou")
        vigente = self._configuracao.vigente()
        if not vigente.esta_habilitado(AGENTE_REVIEWS):
            return ResultadoDoDia(data_referencia, len(resultados), falhas, 0, 0, 0)
        correlacao = self._correlacao()
        envelope = Envelope(
            correlacao=correlacao,
            evento=EVENTO_VARREDURA,
            agente=AGENTE_REVIEWS,
            seller_id=SELLER_DA_PLATAFORMA,
            data_referencia=data_referencia,
            versao_config=vigente.versao,
            modo_simulado=self._modo_simulado(),
            iniciado_em=self._relogio(),
        )
        padroes = self._varrer_padroes(
            data_referencia=data_referencia,
            correlacao=correlacao,
            versao_config=vigente.versao,
            emitir_sinal=self._barramento.emissor_para(envelope),
        )
        return ResultadoDoDia(
            data_referencia,
            len(resultados),
            falhas,
            len(padroes.emitidos),
            len(padroes.suprimidos),
            len(padroes.recusados),
        )
