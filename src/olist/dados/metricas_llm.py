"""Uso de LLM por agente e por Perfil_LLM (tarefa 21.2; Req 34.7, 34.8).

Decisões em ``docs/decisoes/metricas-llm.md``. Todo número vem de ``sql/metricas_llm.sql``
(macro ``v_metricas_llm(ref)``). Este módulo abre um cursor, cria nele as tabelas e a macro TEMP
do script, copia para elas as chamadas e os preços (tipos primitivos) e lê o resultado. O cursor
fecha no fim, então nada fica gravado no Estado nem na carga.

As chamadas vêm dos eventos ``llm_chamada`` do Log_Estruturado (``linhas_de_chamada``). O evento
só tem metadados (Req 34.1): perfil, provedor, tokens, latência, ``fallback`` e a Data_Referencia
da requisição. Prompt, texto de cliente e resposta nunca chegam ao log, então também não chegam
aqui. A Data_Referencia vem do chamador; nenhuma consulta lê a data atual.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from typing import Any, Final, NamedTuple

import duckdb

from olist.dados.visoes import SQL_METRICAS_LLM, ler_sql
from olist.observabilidade.log_estruturado import EntradaLog

#: Nome do evento do Gateway_LLM por chamada concluída (``olist.llm.gateway.EVENTO_CHAMADA``).
#: Repetido aqui porque ``dados`` não importa ``llm`` (ADR-003).
EVENTO_CHAMADA_LLM: Final = "llm_chamada"
#: Tabelas TEMP de entrada criadas por ``sql/metricas_llm.sql``; únicas aceitas em ``_copiar``.
TABELAS_DE_ENTRADA: Final = frozenset({"metricas_llm_chamada", "metricas_llm_preco"})


class LinhaChamadaLLM(NamedTuple):
    """Uma chamada concluída ao LLM (evento ``llm_chamada``). ``perfil`` é o que respondeu."""

    agente: str
    perfil: str
    data_referencia: date
    tokens_entrada: int
    tokens_saida: int
    latencia_ms: float
    fallback: bool


class LinhaMetricaLLM(NamedTuple):
    """Uma linha de ``v_metricas_llm``: uso de um Perfil_LLM por um agente num mês civil.

    ``taxa_fallback`` fica em [0, 1]. ``custo_estimado`` está na moeda do ``preco_mil_tokens``
    dos perfis (D8, pendente).
    """

    agente: str
    mes: date
    perfil: str
    chamadas: int
    tokens_entrada: int
    tokens_saida: int
    tokens: int
    custo_estimado: float
    chamadas_fallback: int
    taxa_fallback: float
    latencia_media_ms: float


def linhas_de_chamada(entradas: Iterable[EntradaLog]) -> list[LinhaChamadaLLM]:
    """Chamadas dos eventos ``llm_chamada``, na ordem recebida.

    Evento sem ``agente`` ou sem ``data_referencia`` (gravado antes da tarefa 21.2) fica de fora:
    sem a Data_Referencia não há como pôr a chamada num mês. Campo com tipo errado levanta erro,
    porque o evento é produzido só pelo Gateway_LLM.
    """
    linhas: list[LinhaChamadaLLM] = []
    for entrada in entradas:
        if entrada.evento != EVENTO_CHAMADA_LLM or not entrada.agente:
            continue
        detalhes = entrada.detalhes
        dia = detalhes.get("data_referencia")
        if dia is None:
            continue
        linhas.append(
            LinhaChamadaLLM(
                agente=entrada.agente,
                perfil=str(detalhes["perfil"]),
                data_referencia=date.fromisoformat(str(dia)),
                tokens_entrada=_inteiro(detalhes["tokens_entrada"]),
                tokens_saida=_inteiro(detalhes["tokens_saida"]),
                latencia_ms=float(detalhes["latencia_ms"]),
                fallback=_booleano(detalhes["fallback"]),
            )
        )
    return linhas


def precos_dos_perfis(perfis: Iterable[Mapping[str, Any]]) -> dict[str, float | None]:
    """``preco_mil_tokens`` de cada Perfil_LLM da configuração, por ``id``."""
    precos: dict[str, float | None] = {}
    for perfil in perfis:
        preco = perfil.get("preco_mil_tokens")
        precos[str(perfil["id"])] = None if preco is None else float(preco)
    return precos


def _inteiro(valor: Any) -> int:
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise ValueError("contagem de tokens precisa ser inteira")
    return valor


def _booleano(valor: Any) -> bool:
    if not isinstance(valor, bool):
        raise ValueError("fallback precisa ser verdadeiro ou falso")
    return valor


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


def metricas_llm(
    con: duckdb.DuckDBPyConnection,
    data_referencia: date,
    *,
    chamadas: Iterable[LinhaChamadaLLM] = (),
    precos: Mapping[str, float | None] | None = None,
) -> list[LinhaMetricaLLM]:
    """Linhas de ``v_metricas_llm`` na Data_Referencia, ordenadas por agente, mês e perfil."""
    with con.cursor() as cursor:
        cursor.execute(ler_sql(SQL_METRICAS_LLM))
        _copiar(cursor, "metricas_llm_chamada", [tuple(c) for c in chamadas])
        _copiar(cursor, "metricas_llm_preco", list((precos or {}).items()))
        linhas = cursor.execute("SELECT * FROM v_metricas_llm(?)", [data_referencia]).fetchall()
    return [
        LinhaMetricaLLM(
            agente=str(a),
            mes=m,
            perfil=str(p),
            chamadas=int(ch),
            tokens_entrada=int(te),
            tokens_saida=int(ts),
            tokens=int(t),
            custo_estimado=float(c),
            chamadas_fallback=int(cf),
            taxa_fallback=float(tf),
            latencia_media_ms=float(lat),
        )
        for a, m, p, ch, te, ts, t, c, cf, tf, lat in linhas
    ]
