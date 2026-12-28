"""Adaptador entre a porta ``RegistroEventos`` do Gateway_LLM e o Log_Estruturado (Req 34.1, 2.7).

O Gateway, o executor da cadeia e o Orcamento_LLM anexam ``EventoLLM``. O repositório do
Log_Estruturado recebe ``EntradaLog``, que tem ``id`` e ``ts``. Este adaptador faz a conversão e
nada mais: o relógio e a fonte de ``id`` são injetados, então nenhum teste lê a data atual (o
ADR-003 só deixa ``observabilidade`` consultar o relógio do sistema).

O ``id`` precisa vir da mesma sequência que o ``LogEstruturado.registrar`` usa, senão dois
registros do mesmo repositório podem ter o mesmo ``id``. Com o repositório em DuckDB (ADR-006) a
sequência é a do banco e ``proximo_id`` a consulta.

Tudo passa por ``omitir_segredos`` antes de ser anexado, porque o repositório não o faz. O evento
já nasce sem prompt, sem texto de cliente e sem resposta bruta: ``prompt`` da entrada leva só a
referência ``{"id", "versao"}`` do prompt versionado e ``resposta`` fica vazio.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Final

from olist.llm.fallback import EventoLLM
from olist.observabilidade.log_estruturado import (
    EntradaLog,
    LogEstruturado,
    RepositorioLog,
    omitir_segredos,
)

#: ``correlacao`` quando o chamador não informou nenhuma. ``EntradaLog.correlacao`` é obrigatória.
CORRELACAO_AUSENTE: Final = "sem_correlacao"


class SequenciaIds:
    """Sequência de ``id`` crescente e segura entre threads, para testes e uso em memória."""

    def __init__(self, inicio: int = 1) -> None:
        self._proximo = inicio
        self._trava = threading.Lock()

    def __call__(self) -> int:
        with self._trava:
            numero = self._proximo
            self._proximo += 1
        return numero


def entrada_log_de_evento(evento: EventoLLM, *, id_entrada: int, ts: datetime) -> EntradaLog:
    """Converte um ``EventoLLM`` em ``EntradaLog``, sem segredos e com ``ts`` em UTC."""
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=UTC)
    prompt: Any = None if evento.prompt_ref is None else omitir_segredos(dict(evento.prompt_ref))
    return EntradaLog(
        id=id_entrada,
        ts=ts,
        correlacao=evento.correlacao or CORRELACAO_AUSENTE,
        evento=evento.evento,
        agente=evento.agente,
        subagente=evento.subagente,
        prompt=prompt,
        modelo=evento.modelo,
        detalhes=omitir_segredos(dict(evento.detalhes)),
    )


class RegistroNoLog:
    """``RegistroEventos`` que grava cada ``EventoLLM`` por ``LogEstruturado.registrar``.

    É o registro que a raiz de composição liga ao Gateway_LLM de produção (tarefa 21.2): o ``id``
    e o ``ts`` vêm da mesma sequência e do mesmo relógio das demais entradas do log, e o
    ``registrar`` já omite os segredos. ``v_metricas_llm`` lê daqui os eventos ``llm_chamada``.
    """

    def __init__(self, log: LogEstruturado) -> None:
        self._log = log

    def anexar(self, evento: EventoLLM) -> None:
        self._log.registrar(
            correlacao=evento.correlacao or CORRELACAO_AUSENTE,
            evento=evento.evento,
            agente=evento.agente,
            subagente=evento.subagente,
            prompt=None if evento.prompt_ref is None else dict(evento.prompt_ref),
            modelo=evento.modelo,
            detalhes=evento.detalhes,
        )


class RegistroLogEstruturado:
    """``RegistroEventos`` que grava cada ``EventoLLM`` no repositório do Log_Estruturado."""

    def __init__(
        self,
        repositorio: RepositorioLog,
        *,
        relogio: Callable[[], datetime],
        proximo_id: Callable[[], int],
    ) -> None:
        self._repositorio = repositorio
        self._relogio = relogio
        self._proximo_id = proximo_id

    def anexar(self, evento: EventoLLM) -> None:
        self._repositorio.anexar(
            entrada_log_de_evento(evento, id_entrada=self._proximo_id(), ts=self._relogio())
        )
