"""Envelope de execução e Orquestrador por tabela de roteamento (tarefa 9.1).

Requisitos: 1.2, 1.3, 1.4, 1.5, 1.6, 29.7 e 30.7 (envelope), 30.8 (versão no log).

O Orquestrador só roteia. A tabela ``AGENTE_POR_EVENTO`` é a única lógica de negócio dele
(Req 1.6): ele não lê o conteúdo do payload nem da saída do agente, não importa agentes (ADR-003,
regra 2) e recebe os agentes registrados na criação da aplicação.

Em cada chamada ele:
1. escolhe o agente pela tabela (Req 1.2 a 1.5);
2. fixa a versão da configuração com uma única chamada a ``vigente()`` (Req 30.7) e dela lê
   se o agente está habilitado (Req 29.7). Agente desabilitado não recebe o evento, a decisão
   vai ao Log_Estruturado e o resultado informa o Painel (``AGENTE_DESABILITADO``);
3. monta o envelope de ``contratos/envelope.json`` e chama ``agente.executar``;
4. registra o início e o fim no Log_Estruturado com a ``versao_config`` (Req 30.8).

A Data_Referencia chega como argumento. O relógio, sempre injetado (ADR-003, regra 8), só
preenche ``iniciado_em``. O agente recebe também a função de emitir sinais (ADR-003, regra 3).

A ordem de processamento do critério 48.6 fica em ``nucleo/ordem_eventos.py``, ponto único
usado pelo Orquestrador e pelo Agendador (tarefa 9.6).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any, Final, Literal, Protocol

from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.ordem_eventos import ordenar_eventos
from olist.observabilidade.log_estruturado import LogEstruturado

AGENTE_POR_EVENTO: Final[Mapping[str, str]] = {
    "cadastro_aberto": "amigao",
    "cadastro_editado": "amigao",
    "prazo_vencido": "reviews_alertas",
    "avaliacao_registrada": "reviews_alertas",
    "mensagem_recebida": "reviews_alertas",
    "consulta_chat_assinante": "mercado",
    "base_atualizada": "mercado",
    "relatorio_semanal": "mercado",
    "pedido_entregue": "reativacao",
    "agendador_diario": "reativacao",
}

CodigoResultado = Literal["agente_desabilitado", "erro_interno"]


class ErroOrquestrador(Exception):
    """Falha de roteamento ou de execução. ``correlacao`` liga o erro ao log."""

    def __init__(self, mensagem: str, correlacao: str | None = None) -> None:
        super().__init__(mensagem)
        self.correlacao = correlacao


class EventoDesconhecido(ErroOrquestrador):
    """O tipo de evento não está na tabela de roteamento."""


class AgenteNaoRegistrado(ErroOrquestrador):
    """O agente da tabela está habilitado, mas ninguém o registrou na aplicação."""


class FalhaNaExecucao(ErroOrquestrador):
    """O agente levantou exceção. A API traduz em ``ERRO_INTERNO``, sem estimativa (R-21)."""

    def __init__(
        self, mensagem: str, correlacao: str | None = None, versao_config: int | None = None
    ) -> None:
        super().__init__(mensagem, correlacao)
        self.versao_config = versao_config


@dataclass(frozen=True)
class Envelope:
    """Envelope de execução (``contratos/envelope.json``). Fixa versão e data no início."""

    correlacao: str
    evento: str
    agente: str
    seller_id: str
    data_referencia: date
    versao_config: int
    modo_simulado: bool
    iniciado_em: datetime

    def como_dict(self) -> dict[str, Any]:
        return {
            "correlacao": self.correlacao,
            "evento": self.evento,
            "agente": self.agente,
            "seller_id": self.seller_id,
            "data_referencia": self.data_referencia.isoformat(),
            "versao_config": self.versao_config,
            "modo_simulado": self.modo_simulado,
            "iniciado_em": self.iniciado_em.isoformat(),
        }


@dataclass(frozen=True)
class Evento:
    """Evento de negócio a rotear. ``identificador`` desempata a ordem dentro do tipo."""

    tipo: str
    identificador: str
    seller_id: str
    payload: Mapping[str, Any] = field(default_factory=dict)


EmitirSinal = Callable[[Mapping[str, Any]], Any]


class Agente(Protocol):
    """Interface que o Orquestrador exige do agente (ADR-003, regra 3)."""

    def executar(
        self, envelope: Envelope, payload: Mapping[str, Any], emitir_sinal: EmitirSinal
    ) -> Any: ...


@dataclass(frozen=True)
class ResultadoEncaminhamento:
    """O que o Orquestrador devolve à API_Painel. ``saida`` é opaca para ele."""

    status: Literal["encaminhado", "agente_desabilitado", "falhou"]
    evento: str
    agente: str
    correlacao: str
    versao_config: int
    envelope: Envelope | None = None
    saida: Any = None
    codigo: CodigoResultado | None = None


def _nova_correlacao() -> str:
    return f"c-{uuid.uuid4().hex[:12]}"


def _sem_barramento(_envelope: Envelope) -> EmitirSinal:
    def emitir(_sinal: Mapping[str, Any]) -> Any:
        raise ErroOrquestrador("Barramento de Sinais não configurado nesta aplicação.")

    return emitir


class Orquestrador:
    """Roteia evento para agente pela tabela. Não decide nada de negócio (Req 1.6)."""

    def __init__(
        self,
        configuracao: ConfiguracaoViva,
        log: LogEstruturado,
        agentes: Mapping[str, Agente],
        *,
        relogio: Callable[[], datetime],
        fabrica_emissor: Callable[[Envelope], EmitirSinal] | None = None,
        modo_simulado: Callable[[], bool] = lambda: True,
        gerar_correlacao: Callable[[], str] = _nova_correlacao,
        ordenar: Callable[[Iterable[Evento]], list[Evento]] = ordenar_eventos,
    ) -> None:
        self._configuracao = configuracao
        self._log = log
        self._agentes = dict(agentes)
        self._modo_simulado = modo_simulado
        self._relogio = relogio
        self._fabrica_emissor = fabrica_emissor or _sem_barramento
        self._gerar_correlacao = gerar_correlacao
        self._ordenar = ordenar

    @staticmethod
    def agente_do_evento(tipo: str) -> str:
        """Agente da tabela de roteamento, ou ``EventoDesconhecido``."""
        try:
            return AGENTE_POR_EVENTO[tipo]
        except KeyError:
            raise EventoDesconhecido(f"Evento fora da tabela de roteamento: {tipo!r}.") from None

    def encaminhar(
        self,
        evento: Evento,
        data_referencia: date,
        correlacao: str | None = None,
    ) -> ResultadoEncaminhamento:
        """Encaminha um evento ao agente da tabela (Req 1.2 a 1.5, 29.7, 30.7)."""
        agente_id = self.agente_do_evento(evento.tipo)
        correlacao = correlacao or self._gerar_correlacao()
        vigente = self._configuracao.vigente()  # versão fixa até o fim da execução (Req 30.7)
        versao = vigente.versao
        if not vigente.esta_habilitado(agente_id):
            self._log.registrar(
                correlacao=correlacao,
                evento="evento_ignorado",
                agente=agente_id,
                versao_config=versao,
                resultado={"motivo": "agente_desabilitado"},
                detalhes={"tipo_evento": evento.tipo, "identificador": evento.identificador},
            )
            return ResultadoEncaminhamento(
                status="agente_desabilitado",
                evento=evento.tipo,
                agente=agente_id,
                correlacao=correlacao,
                versao_config=versao,
                codigo="agente_desabilitado",
            )
        agente = self._agentes.get(agente_id)
        if agente is None:
            self._log.registrar(
                correlacao=correlacao,
                evento="evento_ignorado",
                agente=agente_id,
                versao_config=versao,
                resultado={"motivo": "agente_nao_registrado"},
                detalhes={"tipo_evento": evento.tipo, "identificador": evento.identificador},
            )
            raise AgenteNaoRegistrado(f"Agente {agente_id!r} não registrado.", correlacao)
        envelope = self._abrir_envelope(evento, agente_id, data_referencia, versao, correlacao)
        try:
            saida = agente.executar(envelope, evento.payload, self._fabrica_emissor(envelope))
        except Exception as erro:
            self._log.registrar(
                correlacao=correlacao,
                evento="execucao_falhou",
                agente=agente_id,
                versao_config=versao,
                resultado={"erro": type(erro).__name__},
            )
            raise FalhaNaExecucao(f"Falha ao executar {agente_id}.", correlacao, versao) from erro
        self._log.registrar(
            correlacao=correlacao,
            evento="execucao_concluida",
            agente=agente_id,
            versao_config=versao,
        )
        return ResultadoEncaminhamento(
            status="encaminhado",
            evento=evento.tipo,
            agente=agente_id,
            correlacao=correlacao,
            versao_config=versao,
            envelope=envelope,
            saida=saida,
        )

    def processar_dia(
        self, eventos: Iterable[Evento], data_referencia: date
    ) -> list[ResultadoEncaminhamento]:
        """Processa os eventos de uma Data_Referencia na ordem fixa do critério 48.6.

        Falha de um agente para só a execução dele (R-21): o evento entra no resultado com
        ``status="falhou"`` e ``codigo="erro_interno"``, sem saída, e os demais seguem.
        """
        resultados: list[ResultadoEncaminhamento] = []
        for evento in self._ordenar(eventos):
            try:
                resultados.append(self.encaminhar(evento, data_referencia))
            except FalhaNaExecucao as falha:
                resultados.append(
                    ResultadoEncaminhamento(
                        status="falhou",
                        evento=evento.tipo,
                        agente=self.agente_do_evento(evento.tipo),
                        correlacao=falha.correlacao or "",
                        versao_config=falha.versao_config or 0,
                        codigo="erro_interno",
                    )
                )
        return resultados

    def _abrir_envelope(
        self, evento: Evento, agente_id: str, data: date, versao: int, correlacao: str
    ) -> Envelope:
        agora = self._relogio()
        if agora.tzinfo is None:
            agora = agora.replace(tzinfo=UTC)
        envelope = Envelope(
            correlacao=correlacao,
            evento=evento.tipo,
            agente=agente_id,
            seller_id=evento.seller_id,
            data_referencia=data,
            versao_config=versao,
            modo_simulado=self._modo_simulado(),
            iniciado_em=agora,
        )
        self._log.registrar(
            correlacao=correlacao,
            evento="execucao_iniciada",
            agente=agente_id,
            versao_config=versao,
            detalhes={
                "tipo_evento": evento.tipo,
                "identificador": evento.identificador,
                "seller_id": evento.seller_id,
                "data_referencia": data.isoformat(),
            },
        )
        return envelope
