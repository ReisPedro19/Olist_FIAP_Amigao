"""Tabelas derivadas e visões SQL sobre a Carga_CSV (Req 6.1, 6.2, 6.8, 10.4, 25.13).

Os scripts ficam em ``olist/dados/sql``. ``criar_derivadas`` roda cada um na conexão dada, na
ordem de ``SCRIPTS``, e é chamada pela Carga_CSV dentro da mesma transação. Rodar de novo
recria tudo com o mesmo conteúdo (idempotente).

``rota_pedido`` traz as duas definições de atraso com nomes distintos (Property 63):

- ``atraso_kpi``: order_status 'delivered' e entrega posterior à estimativa por timestamp;
- ``atraso_operacional``: ``dias_diff >= 1``, em dias de calendário entre as datas sem hora.

``v_rota_p95`` é uma macro de tabela, porque depende da Data_Referencia e da amostra mínima:
``SELECT * FROM v_rota_p95(?, ?)``. Nenhuma consulta usa a data atual.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Final

import duckdb

PASTA_SQL: Final = Path(__file__).with_name("sql")

#: scripts das derivadas, na ordem em que rodam. Só dependem da Carga_CSV.
SCRIPTS: Final[tuple[str, ...]] = (
    "rota_pedido.sql",
    "visoes_amigao.sql",
    "visoes_mercado.sql",
    "linhas_base.sql",  # v_linhas_base (Req 25.8 a 25.16)
)

#: visões com cliente_pseudo. Dependem da ponte ``cliente_pseudonimo`` dos Dados_Sinteticos e
#: rodam ao fim de ``gravar_sinteticos`` (Req 21.5, 21.6; R-09).
SCRIPTS_CLIENTE: Final[tuple[str, ...]] = (
    "visoes_reviews.sql",
    "visoes_reativacao.sql",
    "visoes_mercado_assinatura.sql",  # v_mercado_assinatura, por seller, lê sinteticos_assinatura
)

#: ``v_politica_contato`` não está em nenhuma das listas acima: é uma TEMP VIEW criada por conexão
#: depois do ATTACH do Estado, em duas variantes (ADR-007, seção 4). O DDL de ``opt_out``,
#: ``bloqueio_contato`` e ``caso_review`` existe só nas migrações do Estado.
SQL_POLITICA_COM_ESTADO: Final = "politica_contato.sql"
SQL_POLITICA_SEM_ESTADO: Final = "politica_contato_sem_estado.sql"

#: ``v_metricas_agente`` também não está nas listas: é uma macro TEMP criada por cursor em
#: ``dados.metricas_agente``, porque lê o Estado e as entradas de Card, feedback e ação (tarefa
#: 21.1; Req 22.3, 22.7). Nenhum agente a lê, então ela fica fora de ``VISOES_POR_AGENTE``.
SQL_METRICAS_AGENTE: Final = "metricas_agente.sql"
#: ``v_indicadores`` segue o mesmo padrão: macro TEMP por cursor em ``dados.indicadores``, porque
#: lê ``caso_review`` do Estado (tarefa 21.3; Req 25.18). Nenhum agente a lê.
SQL_INDICADORES: Final = "indicadores.sql"
#: ``v_metricas_llm`` segue o mesmo modelo: macro TEMP por cursor em ``dados.metricas_llm``, sobre
#: os eventos ``llm_chamada`` do Log_Estruturado (tarefa 21.2; Req 34.7).
SQL_METRICAS_LLM: Final = "metricas_llm.sql"
#: visões que cada agente pode ler (Req 21.5; design, matriz de acesso). Fonte única do
#: ``RepositorioLeitura``.
VISOES_POR_AGENTE: Final[dict[str, tuple[str, ...]]] = {
    "amigao": ("v_amigao_vendas", "v_amigao_produto", "v_amigao_seller", "v_amigao_rota"),
    "reviews_alertas": (
        "v_reviews_pedido",
        "v_reviews_item",
        "v_reviews_avaliacao",
        "v_politica_contato",
    ),
    "mercado": ("v_mercado_demanda", "v_mercado_seller", "v_mercado_assinatura"),
    "reativacao": (
        "v_reativacao_pedido",
        "v_reativacao_item",
        "v_reativacao_pagamento",
        "v_reativacao_cupom",
        "v_politica_contato",
    ),
}

AMOSTRA_MINIMA_PADRAO: Final = 30  # limites.amostra_minima (Req 10.4)


def ler_sql(nome: str) -> str:
    return (PASTA_SQL / nome).read_text(encoding="utf-8")


def criar_derivadas(con: duckdb.DuckDBPyConnection) -> None:
    """Recria as tabelas derivadas e as visões na conexão ``con``."""
    for nome in SCRIPTS:
        con.execute(ler_sql(nome))


def criar_visoes_cliente(con: duckdb.DuckDBPyConnection) -> None:
    """Recria as visões com ``cliente_pseudo``. Exige a tabela ``cliente_pseudonimo``."""
    for nome in SCRIPTS_CLIENTE:
        con.execute(ler_sql(nome))


def rota_p95(
    con: duckdb.DuckDBPyConnection,
    data_referencia: date,
    amostra_minima: int = AMOSTRA_MINIMA_PADRAO,
) -> list[tuple[str, str, int, float | None, str | None]]:
    """Linhas de ``v_rota_p95``: (seller_state, customer_state, n_rota, p95, aviso)."""
    if amostra_minima < 1:
        raise ValueError("amostra_minima deve ser maior que zero")
    linhas = con.execute(
        "SELECT seller_state, customer_state, n_rota, p95_prazo_rota_dias, aviso "
        "FROM v_rota_p95(?, ?)",
        [data_referencia, amostra_minima],
    ).fetchall()
    return [(str(a), str(b), int(n), p, av) for a, b, n, p, av in linhas]
