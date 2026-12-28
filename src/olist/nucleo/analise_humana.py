"""Fila de Análise Humana do sinal ``padrao_recorrente`` (tarefa 9.2; R-10, Req 20.6, 20.7).

O item entra pendente e sai com uma de três decisões: ``piloto_mercado``, ``revisao_pdca`` ou
``sem_acao``. Nada aqui aciona agente (Req 20.7). O mesmo padrão não entra de novo enquanto
houver item pendente dele (R-10). Cada entrada e cada decisão vão ao Log_Estruturado.

Persistência por porta (ADR-006): o núcleo não importa ``duckdb``. ``RepositorioAnaliseHumana``
é a porta e ``RepositorioAnaliseHumanaEmMemoria`` atende testes e a demonstração. O relógio é
injetado e só preenche ``ts``.
"""

from __future__ import annotations

import copy
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Final, Literal, Protocol

from olist.observabilidade.log_estruturado import LogEstruturado

DECISOES: Final[tuple[str, ...]] = ("piloto_mercado", "revisao_pdca", "sem_acao")
Status = Literal["pendente", "decidido"]
ChavePadrao = tuple[str, str, str]


class ErroAnaliseHumana(Exception):
    """Base dos erros da fila."""


class ItemInexistente(ErroAnaliseHumana):
    """Não há item com o identificador pedido."""


class ItemJaDecidido(ErroAnaliseHumana):
    """O item já tem decisão. A API traduz em 422 ``ACAO_NAO_PERMITIDA``."""


class DecisaoInvalida(ErroAnaliseHumana):
    """A decisão está fora das três saídas permitidas."""


@dataclass(frozen=True)
class ItemAnaliseHumana:
    """Linha de ``analise_humana`` (``contratos/openapi.yaml``, ``ItemAnaliseHumana``)."""

    id: str
    sinal: Mapping[str, Any]
    status: Status
    decisao: str | None
    responsavel: str | None
    ts: datetime

    @property
    def chave(self) -> ChavePadrao:
        return chave_do_padrao(self.sinal)


def chave_do_padrao(sinal: Mapping[str, Any]) -> ChavePadrao:
    """Identifica o padrão: origem, dimensão e valor (seller, UF ou categoria)."""
    payload = sinal["payload"]
    return (payload["origem"], payload["dimensao"], payload["valor"])


class RepositorioAnaliseHumana(Protocol):
    """Porta de armazenamento de ``analise_humana``."""

    def listar(self) -> Sequence[ItemAnaliseHumana]: ...

    def salvar(self, item: ItemAnaliseHumana) -> None:
        """Insere o item ou substitui o de mesmo ``id``."""
        ...


class RepositorioAnaliseHumanaEmMemoria:
    def __init__(self) -> None:
        self._itens: dict[str, ItemAnaliseHumana] = {}

    def listar(self) -> Sequence[ItemAnaliseHumana]:
        return tuple(self._itens.values())

    def salvar(self, item: ItemAnaliseHumana) -> None:
        self._itens[item.id] = item


@dataclass(frozen=True)
class ResultadoRegistro:
    """``duplicado`` indica que já havia item pendente do mesmo padrão e nada foi criado."""

    item: ItemAnaliseHumana
    duplicado: bool


class FilaAnaliseHumana:
    """Fila de itens de ``padrao_recorrente``."""

    def __init__(
        self,
        repositorio: RepositorioAnaliseHumana,
        log: LogEstruturado,
        relogio: Callable[[], datetime],
    ) -> None:
        self._repositorio = repositorio
        self._log = log
        self._relogio = relogio
        self._trava = threading.Lock()

    def registrar(self, sinal: Mapping[str, Any]) -> ResultadoRegistro:
        """Coloca o sinal na fila, a menos que o padrão já esteja pendente (R-10)."""
        chave = chave_do_padrao(sinal)
        with self._trava:
            existentes = self._repositorio.listar()
            for item in existentes:
                if item.status == "pendente" and item.chave == chave:
                    self._registrar_log(sinal, "analise_humana_duplicada", item.id)
                    return ResultadoRegistro(item, duplicado=True)
            item = ItemAnaliseHumana(
                id=f"ah-{len(existentes) + 1:04d}",
                sinal=copy.deepcopy(dict(sinal)),
                status="pendente",
                decisao=None,
                responsavel=None,
                ts=self._relogio(),
            )
            self._repositorio.salvar(item)
        self._registrar_log(sinal, "analise_humana_registrada", item.id)
        return ResultadoRegistro(item, duplicado=False)

    def padrao_pendente(self, origem: str, dimensao: str, valor: str) -> bool:
        """Há item pendente do padrão ``(origem, dimensao, valor)``? É a consulta que o detector
        faz antes de emitir o sinal (R-10, Req 20.6)."""
        chave = (origem, dimensao, valor)
        return any(i.status == "pendente" and i.chave == chave for i in self._repositorio.listar())

    def listar(self, status: Status | None = None) -> list[ItemAnaliseHumana]:
        """Itens em ordem de ``id``. Sob a trava: a API lê enquanto a varredura grava (21.5)."""
        with self._trava:
            itens = [i for i in self._repositorio.listar() if status in (None, i.status)]
        return sorted(itens, key=lambda i: i.id)

    def decidir(self, item_id: str, decisao: str, responsavel: str) -> ItemAnaliseHumana:
        """Registra a decisão humana e a grava no log (Req 20.7)."""
        if decisao not in DECISOES:
            raise DecisaoInvalida(f"Decisão fora das saídas permitidas: {decisao!r}.")
        with self._trava:
            atual = next((i for i in self._repositorio.listar() if i.id == item_id), None)
            if atual is None:
                raise ItemInexistente(f"Item de análise humana inexistente: {item_id!r}.")
            if atual.status == "decidido":
                raise ItemJaDecidido(f"O item {item_id!r} já foi decidido.")
            decidido = replace(
                atual,
                status="decidido",
                decisao=decisao,
                responsavel=responsavel,
                ts=self._relogio(),
            )
            self._repositorio.salvar(decidido)
        self._log.registrar(
            correlacao=str(atual.sinal["correlacao"]),
            evento="analise_humana_decidida",
            versao_config=int(atual.sinal["versao_config"]),
            decisao_humana={"decisao": decisao, "responsavel": responsavel},
            detalhes={"item_id": item_id},
        )
        return decidido

    def _registrar_log(self, sinal: Mapping[str, Any], evento: str, item_id: str) -> None:
        origem, dimensao, valor = chave_do_padrao(sinal)
        self._log.registrar(
            correlacao=str(sinal["correlacao"]),
            evento=evento,
            agente=origem,
            versao_config=int(sinal["versao_config"]),
            detalhes={"item_id": item_id, "dimensao": dimensao, "valor": valor},
        )
