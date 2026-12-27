"""Reviews: adaptadores finos das portas do pipeline (tarefa 17.4; ADR-003, ADR-008).

A raiz de composição não pode declarar classe, e as portas do Reviews (``GravadorOptOut``,
``RegistroOptOutPreventivo``, ``FilaJuridico``, ``FonteCanal``) são ``Protocol`` com método. Estes
adaptadores as satisfazem e recebem a parte que depende de outra camada (a gravação no Estado) por
função, que a raiz liga. Nenhum deles guarda texto de cliente, e nenhum log leva ``cliente_pseudo``.

- ``GravadorOptOutPorFuncao``: grava o opt-out do pedido do cliente (``origem = cliente``).
- ``OptOutPreventivo``: grava o opt-out de ``tom_agressivo`` do S5 (Req 23.1), em nome do sistema.
- ``FilaJuridicoNoLog``: a fila do Jurídico (Req 13.10) ainda não tem armazém. O encaminhamento
  fica no Log_Estruturado, só com ``caso_id`` e motivo, até a Console_Admin ter a fila.
- ``CanalPadrao``: ``sinteticos_canal`` não tem visão para o Reviews (Req 21.5). Sem a fonte, todo
  cliente cai no canal padrão (``canal_origem = padrao``), como o S2 manda.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime
from typing import Final, Literal, cast

from olist.agentes.reviews.casos import ArmazemCasos, LinhaCaso
from olist.dados.repositorio import FonteConsulta, Registro
from olist.observabilidade.log_estruturado import LogEstruturado

OrigemOptOut = Literal["cliente", "tom_agressivo"]

AGENTE: Final = "reviews_alertas"
ORIGEM_TOM_AGRESSIVO: Final = "tom_agressivo"
RESPONSAVEL_SISTEMA: Final = "sistema"
EVENTO_JURIDICO: Final = "caso_encaminhado_ao_juridico"
CHAVES_ISENTAS: Final = frozenset({"caso_id"})

#: ``(cliente_pseudo, ts, origem, responsavel, chave_id) -> None``. A raiz liga a
#: ``olist.dados.politica_contato.registrar_opt_out`` sobre o Estado.
GravarOptOut = Callable[[str, datetime, OrigemOptOut, str, str], None]


class GravadorOptOutPorFuncao:
    """``GravadorOptOut`` do efeito ``registrar_pedido_opt_out`` (Req 21.4, 21.8)."""

    def __init__(self, gravar: GravarOptOut, chave_id: Callable[[], str]) -> None:
        self._gravar = gravar
        self._chave_id = chave_id

    def registrar(
        self, *, cliente_pseudo: str, ts: datetime, origem: str, responsavel: str
    ) -> None:
        # ``registrar_opt_out`` confere a origem e levanta ``ErroOptOut`` se for outra.
        self._gravar(cliente_pseudo, ts, cast(OrigemOptOut, origem), responsavel, self._chave_id())


class OptOutPreventivo:
    """``RegistroOptOutPreventivo`` do S5: ``origem = tom_agressivo``, responsável o sistema."""

    def __init__(
        self, gravar: GravarOptOut, chave_id: Callable[[], str], instante: Callable[[], datetime]
    ) -> None:
        self._gravar = gravar
        self._chave_id = chave_id
        self._instante = instante

    def registrar(self, cliente_pseudo: str) -> None:
        self._gravar(
            cliente_pseudo,
            self._instante(),
            ORIGEM_TOM_AGRESSIVO,
            RESPONSAVEL_SISTEMA,
            self._chave_id(),
        )


class FilaJuridicoNoLog:
    """``FilaJuridico`` sem armazém: registra o encaminhamento no Log_Estruturado."""

    def __init__(self, log: LogEstruturado, correlacao: Callable[[], str]) -> None:
        self._log = log
        self._correlacao = correlacao

    def encaminhar(self, caso_id: str, motivo: str) -> None:
        self._log.registrar(
            correlacao=self._correlacao(),
            evento=EVENTO_JURIDICO,
            agente=AGENTE,
            chaves_isentas=CHAVES_ISENTAS,
            detalhes={"caso_id": caso_id, "motivo": motivo},
        )


class FonteSobDemanda:
    """``FonteConsulta`` que pede uma fonte nova (cursor próprio) a cada leitura.

    Os efeitos do Serviço de Ações rodam em threads do servidor e a conexão do DuckDB não se divide
    entre threads. Uma fonte nova por leitura evita a conexão compartilhada, e cria
    ``v_politica_contato`` (temporária) na conexão nova.
    """

    def __init__(self, fabrica: Callable[[], FonteConsulta]) -> None:
        self._fabrica = fabrica

    def ler(
        self,
        visao: str,
        colunas: Sequence[str] | None = None,
        filtros: Mapping[str, object] | None = None,
    ) -> list[Registro]:
        return self._fabrica().ler(visao, colunas, filtros)

    def consultar(self, nome: str, parametros: Mapping[str, object]) -> list[Registro]:
        return self._fabrica().consultar(nome, parametros)


class ArmazemSobDemanda:
    """``ArmazemCasos`` que pede um armazém novo (cursor próprio) a cada operação.

    O Serviço de Ações e a varredura rodam em threads diferentes, e o cursor do DuckDB não se
    divide entre threads. Um armazém por operação evita o cursor compartilhado.
    """

    def __init__(self, fabrica: Callable[[], ArmazemCasos]) -> None:
        self._fabrica = fabrica

    def gravar(self, linha: LinhaCaso) -> None:
        self._fabrica().gravar(linha)

    def obter(self, id_: str) -> LinhaCaso | None:
        return self._fabrica().obter(id_)

    def registrar_primeira_resposta(self, id_: str, ts: datetime) -> bool:
        return self._fabrica().registrar_primeira_resposta(id_, ts)

    def mudar_estado(self, id_: str, estado: str, desde: date) -> bool:
        return self._fabrica().mudar_estado(id_, estado, desde)


class CanalPadrao:
    """``FonteCanal`` sem fonte: nenhum cliente tem canal próprio."""

    def canal_preferido(self, cliente_pseudo: str) -> str | None:
        return None
