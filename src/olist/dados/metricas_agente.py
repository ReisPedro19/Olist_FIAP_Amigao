"""Métricas por agente e acompanhamento dos grupos da Reativação (tarefa 21.1).

Requisitos 22.3, 22.6, 22.7, 25.3, 25.4 e 25.5. Decisões em ``docs/decisoes/metricas-agente.md``.

Todo número vem de ``sql/metricas_agente.sql`` (macro ``v_metricas_agente(ref, minimo)``). Este
módulo só abre um cursor, cria nele as tabelas e macros TEMP do script, copia para elas as linhas
de entrada (tipos primitivos, sem PII) e lê o resultado. O cursor fecha no fim, então nada fica
gravado no Estado nem na carga e chamadas concorrentes na mesma conexão não se misturam.

As entradas de Card, feedback e ação vêm do chamador porque os repositórios deles ainda vivem em
memória (ADR-006). ``linha_do_card`` tira de um Card do Esquema_Card 1.1 só os campos que a
métrica usa. O resto (casos, grupos, mensagens, opt-out e pedidos) a macro lê do Estado e das
Visões_Agente. A Data_Referencia vem do chamador; nenhuma consulta lê a data atual.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date
from typing import Any, Final, NamedTuple, Protocol

import duckdb

from olist.dados.estado import ALIAS_ESTADO, ErroEstado, tem_catalogo_estado, tem_tabela
from olist.dados.visoes import AMOSTRA_MINIMA_PADRAO, SQL_METRICAS_AGENTE, ler_sql

#: Tabelas do Estado que a macro lê.
TABELAS_DO_ESTADO: Final = ("caso_review", "grupo_reativacao", "reativacao_mensagem", "opt_out")

#: Tabelas TEMP de entrada criadas por ``sql/metricas_agente.sql``; únicas aceitas em ``_copiar``.
TABELAS_DE_ENTRADA: Final = frozenset({"metricas_card", "metricas_feedback", "metricas_acao"})
#: Tipos de Card do Esquema_Card 1.1 (``card.json``), um por agente.
TIPOS_CARD: Final = ("amigao", "review_caso", "mercado_oportunidade", "reativacao_mensagem")


class LinhaCard(NamedTuple):
    """Um Card emitido (Req 22.3). ``preco_alvo_presente`` vale só no Amigão e ``oferta_cupom``
    só na Reativação; nos demais agentes os dois são falsos."""

    card_id: str
    agente: str
    data_referencia: date
    confianca: str
    dados_insuficientes: bool
    n: int
    preco_alvo_presente: bool = False
    oferta_cupom: bool = False


class LinhaFeedback(NamedTuple):
    """Um feedback do seller sobre um Card (Req 22.2, 22.13)."""

    card_id: str
    tipo: str


class LinhaAcao(NamedTuple):
    """Uma ação aceita sobre um Card. ``revertida`` marca a ação desfeita depois (13.8)."""

    card_id: str
    tipo: str
    revertida: bool = False


class LinhaMetrica(NamedTuple):
    """Uma linha de ``v_metricas_agente``.

    ``unidade`` é ``taxa`` (em [0, 1]), ``horas``, ``contagem`` ou ``diferenca`` (ganho
    incremental, em [-1, 1]). ``periodo`` e ``grupo`` só existem nas linhas da Reativação.
    ``valor`` nulo vem com ``motivo``: ``sem_base`` (denominador zero), ``sem_fonte`` ou
    ``amostra_baixa`` (grupo da Reativação com menos clientes que ``amostra_minima``; o numerador
    também sai nulo, Req 22.11).
    """

    agente: str
    mes: date
    periodo: str | None
    grupo: str | None
    metrica: str
    unidade: str
    numerador: int | None
    denominador: int | None
    valor: float | None
    motivo: str | None


def linha_do_card(card: Mapping[str, Any]) -> LinhaCard:
    """Campos de métrica de um Card do Esquema_Card 1.1. Não lê ``cliente_pseudo`` nem texto."""
    corpo = card.get("corpo") or {}
    agente = str(card["agente"])
    oferta = (corpo.get("oferta") or {}) if agente == "reativacao" else {}
    return LinhaCard(
        card_id=str(card["card_id"]),
        agente=agente,
        data_referencia=date.fromisoformat(str(card["data_referencia"])),
        confianca=str(card["confianca"]),
        dados_insuficientes=bool(card["dados_insuficientes"]),
        n=int(card["n"]),
        preco_alvo_presente=agente == "amigao" and corpo.get("preco_alvo") is not None,
        oferta_cupom=oferta.get("tipo") == "cupom",
    )


class _Feedback(Protocol):
    """Forma de ``FeedbackRegistrado`` (``nucleo.acoes``), que ``dados`` não importa (ADR-003)."""

    @property
    def card_id(self) -> str: ...
    @property
    def tipo(self) -> str: ...


class _Acao(Protocol):
    """Forma de ``AcaoRegistrada`` (``nucleo.acoes``): ação ou reversão (``id_acao_revertida``)."""

    @property
    def usuario_id(self) -> str: ...
    @property
    def id_acao(self) -> str: ...
    @property
    def card_id(self) -> str: ...
    @property
    def tipo(self) -> str: ...
    @property
    def id_acao_revertida(self) -> str | None: ...


def linhas_de_cards(listar: Callable[..., Iterable[Mapping[str, Any]]]) -> list[LinhaCard]:
    """``linha_do_card`` dos Cards de cada tipo do Esquema_Card 1.1, lidos por ``listar(tipo=...)``
    (``RepositorioCardsEmMemoria.listar``). O repositório guarda só a versão atual de cada Card.
    ``card_id`` repetido conta uma vez (vale a primeira ocorrência)."""
    vistos: set[str] = set()
    linhas: list[LinhaCard] = []
    for tipo in TIPOS_CARD:
        for card in listar(tipo=tipo):
            linha = linha_do_card(card)
            if linha.card_id not in vistos:
                vistos.add(linha.card_id)
                linhas.append(linha)
    return linhas


def linhas_de_feedback(feedbacks: Iterable[_Feedback]) -> list[LinhaFeedback]:
    """Feedbacks do repositório do Serviço de Ações (``util`` e ``nao_util``)."""
    return [LinhaFeedback(str(f.card_id), str(f.tipo)) for f in feedbacks]


def linhas_de_acao(acoes: Iterable[_Acao]) -> list[LinhaAcao]:
    """Ações aceitas do repositório do Serviço de Ações, com ``revertida`` resolvida (13.8).

    A reversão é uma linha própria (``tipo = reversao``) que aponta para a ação desfeita pelo
    ``id_acao_revertida`` do mesmo usuário. Ela não vira ``LinhaAcao``: só marca a desfeita.
    """
    todas = list(acoes)
    desfeitas = {
        (a.usuario_id, a.id_acao_revertida) for a in todas if a.id_acao_revertida is not None
    }
    return [
        LinhaAcao(str(a.card_id), str(a.tipo), (a.usuario_id, a.id_acao) in desfeitas)
        for a in todas
        if a.id_acao_revertida is None
    ]


def _copiar(
    cursor: duckdb.DuckDBPyConnection, tabela: str, linhas: Sequence[tuple[Any, ...]]
) -> None:
    if tabela not in TABELAS_DE_ENTRADA:
        raise ValueError(f"tabela de entrada desconhecida: {tabela!r}")
    if not linhas:
        return
    marcas = ", ".join("?" * len(linhas[0]))
    # ``tabela`` foi conferida contra ``TABELAS_DE_ENTRADA``; os valores vão como parâmetro
    cursor.executemany(f"INSERT INTO {tabela} VALUES ({marcas})", linhas)  # nosec B608


def metricas_agente(
    con: duckdb.DuckDBPyConnection,
    data_referencia: date,
    *,
    cards: Iterable[LinhaCard] = (),
    feedbacks: Iterable[LinhaFeedback] = (),
    acoes: Iterable[LinhaAcao] = (),
    amostra_minima: int = AMOSTRA_MINIMA_PADRAO,
) -> list[LinhaMetrica]:
    """Linhas de ``v_metricas_agente`` na Data_Referencia, ordenadas por agente, mês, período,
    grupo e métrica. Exige o Estado anexado e migrado (``ErroEstado`` se faltar)."""
    if amostra_minima < 1:
        raise ValueError("amostra_minima deve ser maior que zero")
    if not tem_catalogo_estado(con) or not all(
        tem_tabela(con, t, ALIAS_ESTADO) for t in TABELAS_DO_ESTADO
    ):
        raise ErroEstado("as métricas por agente exigem o Estado anexado e migrado")
    with con.cursor() as cursor:
        cursor.execute(ler_sql(SQL_METRICAS_AGENTE))
        _copiar(cursor, "metricas_card", [tuple(c) for c in cards])
        _copiar(cursor, "metricas_feedback", [tuple(f) for f in feedbacks])
        _copiar(cursor, "metricas_acao", [tuple(a) for a in acoes])
        linhas = cursor.execute(
            "SELECT * FROM v_metricas_agente(?, ?)", [data_referencia, amostra_minima]
        ).fetchall()
    return [
        LinhaMetrica(
            agente=str(a),
            mes=m,
            periodo=p,
            grupo=g,
            metrica=str(me),
            unidade=str(u),
            numerador=None if nu is None else int(nu),
            denominador=None if de is None else int(de),
            valor=None if v is None else float(v),
            motivo=mo,
        )
        for a, m, p, g, me, u, nu, de, v, mo in linhas
    ]
