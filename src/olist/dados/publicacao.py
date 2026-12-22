"""Publicação da Vitrine: o arquivo que os agentes leem (ADR-007, seção 6; tarefa 3.13).

A Carga_CSV gera a Base_Carga (``data/olist.duckdb``). Esta publicação lê a Base_Carga em somente
leitura e grava a Vitrine (``data/olist_agentes.duckdb``) com uma lista fechada de tabelas:

- as visões de ``VISOES_POR_AGENTE`` materializadas como tabelas com o mesmo nome, exceto
  ``v_politica_contato``, que é ``TEMP VIEW`` por conexão e nunca entra no arquivo;
- ``rota_pedido`` e a macro ``v_rota_p95`` (``dados.visoes.rota_p95``);
- ``sinteticos_*`` e ``categoria_canonica``;
- ``carga_meta(carga_id, data_referencia, chave_id)``.

Ficam de fora a ponte ``cliente_pseudonimo``, ``pseudonimo_meta`` e as tabelas brutas de cliente
(``customers``, ``orders``, ``order_*``, ``geolocation``). A publicação monta um arquivo temporário
na mesma pasta e o renomeia no fim. Se qualquer passo falhar, a Vitrine anterior continua no lugar.
Ela recusa publicar quando o Estado tem pseudônimos gravados com outro ``chave_id`` (D2): não há
opção para forçar. Rode com a API parada (ADR-001). Nada aqui lê o relógio do sistema.
"""

from __future__ import annotations

import argparse
import io
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Final

import duckdb

from olist.dados.carga_csv import impressao_digital
from olist.dados.estado import (
    ALIAS_ESTADO,
    ErroChaveDivergente,
    ErroEstado,
    tem_tabela,
    verificar_chave,
)
from olist.dados.visoes import VISOES_POR_AGENTE, ler_sql

#: ``v_politica_contato`` é criada por conexão, depois do ``ATTACH`` do Estado (ADR-007, seção 4).
VISOES_FORA_DA_VITRINE: Final = frozenset({"v_politica_contato"})

#: tabelas da Vitrine além das visões e das ``sinteticos_*``. Lista fechada (ADR-007, seção 6).
TABELAS_DE_APOIO: Final[tuple[str, ...]] = ("rota_pedido", "categoria_canonica")

#: tabelas e prefixos que a Vitrine nunca contém (ADR-007, seção 6). Usado na conferência final.
PROIBIDAS: Final[frozenset[str]] = frozenset(
    {
        "cliente_pseudonimo",
        "pseudonimo_meta",
        "customers",
        "geolocation",
        "orders",
        "order_reviews",
        "order_items",
        "order_payments",
    }
)

_ARQUIVO_MACRO: Final = "rota_pedido.sql"
_INICIO_MACRO: Final = "CREATE MACRO v_rota_p95"


class ErroPublicacao(ErroEstado):
    """A Vitrine não pôde ser publicada. A Vitrine anterior, se houver, não foi trocada."""


def visoes_publicadas() -> list[str]:
    """Visões materializadas na Vitrine, sem repetição e em ordem estável."""
    nomes = {v for visoes in VISOES_POR_AGENTE.values() for v in visoes}
    return sorted(nomes - VISOES_FORA_DA_VITRINE)


def _sql_macro() -> str:
    """Texto da macro ``v_rota_p95``: o trecho final de ``rota_pedido.sql``."""
    texto = ler_sql(_ARQUIVO_MACRO)
    inicio = texto.find(_INICIO_MACRO)
    if inicio < 0:
        raise ErroPublicacao("a macro v_rota_p95 não foi encontrada em rota_pedido.sql")
    return texto[inicio:]


def _literal(caminho: Path) -> str:
    return "'" + str(caminho).replace("'", "''") + "'"


def _meta_da_base(con: duckdb.DuckDBPyConnection) -> tuple[str, date, str]:
    """``(carga_id, data_referencia, chave_id)`` da Base_Carga, ou ``ErroPublicacao``."""
    if not tem_tabela(con, "pseudonimo_meta"):
        raise ErroPublicacao("a Base_Carga não tem pseudonimo_meta: rode os Dados_Sinteticos antes")
    chaves = con.execute("SELECT DISTINCT chave_id FROM pseudonimo_meta").fetchall()
    if len(chaves) != 1:
        raise ErroPublicacao("pseudonimo_meta deve ter exatamente um chave_id")
    ref = con.execute("SELECT data_referencia FROM qualidade_carga").fetchone()
    if ref is None or ref[0] is None:
        raise ErroPublicacao("a Base_Carga não tem Data_Referencia: rode a Carga_CSV antes")
    return impressao_digital(con), ref[0], str(chaves[0][0])


def _conferir_estado(estado: Path | None, chave_id_carga: str) -> None:
    """Recusa a publicação se o Estado tem outro ``chave_id`` (ADR-007, D2). Só leitura."""
    if estado is None or not estado.exists():
        return  # sem Estado não há o que divergir
    con = duckdb.connect(":memory:")
    try:
        con.execute(f"ATTACH {_literal(estado)} AS {ALIAS_ESTADO} (READ_ONLY)")
        if all(
            tem_tabela(con, t, ALIAS_ESTADO) for t in ("opt_out", "bloqueio_contato", "caso_review")
        ):
            verificar_chave(con, chave_id_carga)
    finally:
        con.close()


def _montar(base: Path, temporario: Path, meta: tuple[str, date, str]) -> None:
    """Grava a Vitrine em ``temporario``, lendo a Base_Carga anexada como somente leitura."""
    con = duckdb.connect(str(temporario))
    try:
        con.execute(f"ATTACH {_literal(base)} AS base (READ_ONLY)")
        sinteticos = [
            str(r[0])
            for r in con.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_catalog = 'base' AND table_schema = 'main' "
                "AND table_type = 'BASE TABLE' AND starts_with(table_name, 'sinteticos_') "
                "ORDER BY 1"
            ).fetchall()
        ]
        for nome in [*visoes_publicadas(), *TABELAS_DE_APOIO, *sinteticos]:
            # nomes vêm de listas fechadas e do catálogo da própria Base_Carga
            con.execute(f'CREATE TABLE main."{nome}" AS SELECT * FROM base.main."{nome}"')  # nosec B608
        con.execute(
            "CREATE TABLE carga_meta "
            "(carga_id VARCHAR NOT NULL, data_referencia DATE NOT NULL, chave_id VARCHAR NOT NULL)"
        )
        con.execute("INSERT INTO carga_meta VALUES (?, ?, ?)", list(meta))
        con.execute(_sql_macro())
        con.execute("DETACH base")
    finally:
        con.close()


def _conferir_vitrine(arquivo: Path) -> None:
    """Confere a lista fechada: nenhuma tabela proibida e nenhuma coluna de cliente."""
    con = duckdb.connect(str(arquivo), read_only=True)
    try:
        nomes = {
            str(r[0])
            for r in con.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'"
            ).fetchall()
        }
        if nomes & PROIBIDAS:
            raise ErroPublicacao(f"a Vitrine saiu com tabela proibida: {sorted(nomes & PROIBIDAS)}")
        colunas = {
            str(r[0])
            for r in con.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_schema = 'main'"
            ).fetchall()
        }
        indevidas = colunas & {
            "customer_id",
            "customer_unique_id",
            "customer_zip_code_prefix",
            "customer_city",
        }
        if indevidas:
            raise ErroPublicacao(f"a Vitrine saiu com coluna de cliente: {sorted(indevidas)}")
    finally:
        con.close()


def publicar(base: Path, saida: Path, estado: Path | None = None) -> str:
    """Publica a Vitrine em ``saida`` e devolve o ``carga_id``.

    Passos: (1) lê o ``chave_id`` da Base_Carga; (2) recusa se o Estado diverge; (3) monta o
    arquivo temporário ``saida.tmp``; (4) confere a lista fechada; (5) renomeia. Qualquer erro
    apaga o temporário e deixa a Vitrine anterior como estava.
    """
    if not base.exists():
        raise ErroPublicacao("a Base_Carga não existe")
    con = duckdb.connect(str(base), read_only=True)
    try:
        meta = _meta_da_base(con)
    finally:
        con.close()
    try:
        _conferir_estado(estado, meta[2])
    except ErroChaveDivergente as e:
        raise ErroPublicacao(str(e)) from e
    saida.parent.mkdir(parents=True, exist_ok=True)
    temporario = saida.with_name(saida.name + ".tmp")
    for sobra in (temporario, temporario.with_name(temporario.name + ".wal")):
        sobra.unlink(missing_ok=True)
    try:
        _montar(base, temporario, meta)
        _conferir_vitrine(temporario)
        temporario.replace(saida)
    except BaseException:
        temporario.unlink(missing_ok=True)
        temporario.with_name(temporario.name + ".wal").unlink(missing_ok=True)
        raise
    return meta[0]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m olist.dados.publicacao",
        description="Publica a Vitrine (data/olist_agentes.duckdb) a partir da Base_Carga.",
    )
    parser.add_argument("--base", type=Path, default=Path("data/olist.duckdb"))
    parser.add_argument("--saida", type=Path, default=Path("data/olist_agentes.duckdb"))
    parser.add_argument("--estado", type=Path, default=Path("estado/olist_estado.duckdb"))
    args = parser.parse_args(argv)
    for fluxo in (sys.stdout, sys.stderr):
        if isinstance(fluxo, io.TextIOWrapper):
            fluxo.reconfigure(encoding="utf-8")
    try:
        carga_id = publicar(args.base, args.saida, args.estado)
    except (ErroEstado, duckdb.Error) as e:
        print(f"Publicação recusada: {e}", file=sys.stderr)
        return 1
    print(f"Vitrine publicada em {args.saida} (carga_id {carga_id})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
