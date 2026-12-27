"""Apoio dos testes da política de contato: uma conexão com o Estado e a ``TEMP VIEW`` (ADR-007).

``main`` leva só ``sinteticos_optin`` e ``pseudonimo_meta`` (o que a Base_Carga tem), o Estado é
anexado em memória e migrado, e ``v_politica_contato`` é criada na mesma conexão.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime

import duckdb

from olist.dados.estado import criar_politica_contato, preparar_estado

CHAVE_ID = "0123456789ab"
ORDER_ID = "a1b2c3d4e5f60718293a4b5c6d7e8f90"


def abrir(
    pseudos_optin: Iterable[str] = (),
    *,
    chave_id: str | None = CHAVE_ID,
    validade: date = date(2019, 1, 1),
) -> duckdb.DuckDBPyConnection:
    """Conexão em memória com Opt_In para ``pseudos_optin`` e a política criada (demo)."""
    con = duckdb.connect(":memory:")
    con.execute(
        "CREATE TABLE sinteticos_optin (cliente_pseudo VARCHAR, opt_in BOOLEAN, validade DATE)"
    )
    linhas = [(p, validade) for p in pseudos_optin]
    if linhas:
        con.executemany("INSERT INTO sinteticos_optin VALUES (?, true, ?)", linhas)
    con.execute("CREATE TABLE pseudonimo_meta (chave_id VARCHAR NOT NULL)")
    if chave_id is not None:
        con.execute("INSERT INTO pseudonimo_meta VALUES (?)", [chave_id])
    preparar_estado(con, None, "demo")
    criar_politica_contato(con, "demo")
    return con


def inserir_opt_out(
    con: duckdb.DuckDBPyConnection,
    pseudo: str,
    ts: datetime,
    *,
    origem: str = "cliente",
    responsavel: str = "seller_1",
    chave_id: str = CHAVE_ID,
) -> None:
    con.execute(
        "INSERT INTO estado.opt_out VALUES (?, ?, ?, ?, ?)",
        [pseudo, chave_id, ts, origem, responsavel],
    )


def inserir_caso(
    con: duckdb.DuckDBPyConnection,
    id_: str,
    pseudo: str,
    aberto_em: datetime,
    *,
    estado: str = "aberto",
    order_id: str | None = ORDER_ID,
    chave_id: str = CHAVE_ID,
) -> None:
    con.execute(
        "INSERT INTO estado.caso_review VALUES (?, ?, ?, ?, ?, 'media', ?, ?, NULL, 'reativo', "
        "'avaliacao', NULL, NULL)",
        [id_, order_id, pseudo, chave_id, estado, estado, aberto_em],
    )


def inserir_grupo(
    con: duckdb.DuckDBPyConnection,
    pseudo: str,
    data_referencia: date,
    *,
    versao_regra: str = "gc1",
    grupo: str = "controle",
    proporcao_controle: str = "0.1000",
    segredo_id: str = "abcdef012345",
    chave_id: str = CHAVE_ID,
) -> None:
    """Uma atribuição em ``grupo_reativacao`` (migração 007). Mesmo cliente e mesmo período não
    duplicam: a chave primária inclui o período, e a primeira atribuição vale."""
    con.execute(
        "INSERT OR IGNORE INTO estado.grupo_reativacao VALUES "
        "(?, ?, ?, ?, CAST(? AS DECIMAL(5, 4)), ?, ?)",
        [pseudo, chave_id, grupo, versao_regra, proporcao_controle, segredo_id, data_referencia],
    )


def inserir_mensagem(
    con: duckdb.DuckDBPyConnection,
    card_id: str,
    pseudo: str,
    data_referencia: date,
    *,
    estado: str = "aprovada",
    texto_aprovado: str | None = "Olá, temos uma sugestão para a sua próxima compra.",
    aprovada_em: date | None = None,
    seller_id: str = "seller_001",
    chave_id: str = CHAVE_ID,
) -> None:
    """Uma linha em ``reativacao_mensagem`` (migração 008), direto na tabela, sem a regra do
    armazém (que recusa o Grupo_Controle). ``aprovada_em`` padrão: a ``data_referencia`` quando o
    estado conta no limite mensal."""
    conta = estado in {"aprovada", "contato_confirmado"}
    con.execute(
        "INSERT INTO estado.reativacao_mensagem VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            card_id,
            "msg-" + card_id,
            seller_id,
            pseudo,
            chave_id,
            estado,
            texto_aprovado,
            aprovada_em if aprovada_em is not None or not conta else data_referencia,
            data_referencia,
        ],
    )
