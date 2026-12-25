"""Agente do Mercado para o Orquestrador (tarefa 18.6; Req 1.5, 17.5).

Implementa a interface ``executar`` que o Orquestrador exige (ADR-003, regra 3). Por ora só o
evento ``relatorio_semanal`` tem efeito: gera o relatório de cada assinante pela Data_Referencia
e pela ``versao_config`` do envelope, fixadas no início da execução (Req 30.7). Os demais eventos
roteados ao Mercado (``consulta_chat_assinante`` e ``base_atualizada``) são registrados como não
tratados, sem erro, até as tarefas que os implementam.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any, Final, Protocol

from olist.agentes.mercado.pipeline import AGENTE_ID
from olist.agentes.mercado.relatorio_semanal import ServicoRelatorioSemanal
from olist.observabilidade.log_estruturado import LogEstruturado

EVENTO_RELATORIO_SEMANAL: Final = "relatorio_semanal"
EVENTO_NAO_TRATADO: Final = "evento_nao_tratado"


class EnvelopeDoEvento(Protocol):
    """O que o agente lê do envelope do Orquestrador (``nucleo.orquestrador.Envelope``)."""

    @property
    def correlacao(self) -> str: ...

    @property
    def evento(self) -> str: ...

    @property
    def data_referencia(self) -> date: ...

    @property
    def versao_config(self) -> int: ...


EmitirSinal = Callable[[Mapping[str, Any]], Any]


@dataclass(frozen=True)
class ResumoExecucaoMercado:
    """Saída opaca para o Orquestrador. Só contagens, sem dado de seller."""

    evento: str
    relatorios_gravados: int = 0
    nao_assinantes: int = 0
    gerado: bool = False


class AgenteMercado:
    """Recebe os eventos do Mercado e delega ao serviço do relatório semanal."""

    def __init__(self, *, relatorio: ServicoRelatorioSemanal, log: LogEstruturado) -> None:
        self._relatorio = relatorio
        self._log = log

    def executar(
        self, envelope: EnvelopeDoEvento, payload: Mapping[str, Any], emitir_sinal: EmitirSinal
    ) -> ResumoExecucaoMercado:
        if envelope.evento != EVENTO_RELATORIO_SEMANAL:
            self._log.registrar(
                correlacao=envelope.correlacao,
                evento=EVENTO_NAO_TRATADO,
                agente=AGENTE_ID,
                versao_config=envelope.versao_config,
                detalhes={"tipo_evento": envelope.evento},
            )
            return ResumoExecucaoMercado(envelope.evento)
        resultado = self._relatorio.gerar(
            envelope.data_referencia, envelope.versao_config, correlacao=envelope.correlacao
        )
        return ResumoExecucaoMercado(
            envelope.evento,
            relatorios_gravados=len(resultado.sellers_gravados),
            nao_assinantes=resultado.nao_assinantes,
            gerado=resultado.gerado,
        )
