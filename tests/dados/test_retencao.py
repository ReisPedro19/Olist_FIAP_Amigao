"""Retenção, expurgo e anonimização por ``cliente_pseudo`` (tarefa 9.7; Req 47.3 a 47.5, 47.11).

Sem relógio do sistema: a Data_Referencia e o relógio do log são fixos.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pytest

from olist.dados.retencao import (
    EVENTO_AVISO_PRAZO_NULO,
    EVENTO_ELIMINACAO,
    EVENTO_ELIMINACAO_FALHA,
    EVENTO_EXPURGO,
    ErroPrazoRetencaoAusente,
    ErroRetencao,
    TabelaLog,
    eliminar_titular,
    executar_expurgo,
    hash_bloqueio,
    tabelas_duckdb,
    verificar_prazos,
)
from olist.observabilidade.log_estruturado import (
    EntradaLog,
    LogEstruturado,
    ManutencaoLogEmMemoria,
    RepositorioLogEmMemoria,
)

RAIZ = Path(__file__).resolve().parents[2]
SQL_POLITICA = RAIZ / "src" / "olist" / "dados" / "sql" / "politica_contato.sql"
DATA_REF = date(2018, 8, 29)
PSEUDO = "cp1_" + "9f2c4b7a1d3e5f60a8b9c0d1e2f30415"
OUTRO = "cp1_" + "0123456789abcdef0123456789abcdef"
DESCARTAVEL = "anon_" + "0" * 32


@pytest.fixture
def con() -> Iterator[duckdb.DuckDBPyConnection]:
    c = duckdb.connect(":memory:")
    c.execute(
        "CREATE TABLE sinteticos_optin (cliente_pseudo VARCHAR, opt_in BOOLEAN, validade DATE)"
    )
    c.executemany(
        "INSERT INTO sinteticos_optin VALUES (?, true, DATE '2019-01-01')", [(PSEUDO,), (OUTRO,)]
    )
    c.execute(SQL_POLITICA.read_text(encoding="utf-8"))
    yield c
    c.close()


@pytest.fixture
def repo_log() -> RepositorioLogEmMemoria:
    return RepositorioLogEmMemoria()


@pytest.fixture
def log(repo_log: RepositorioLogEmMemoria) -> LogEstruturado:
    return LogEstruturado(repo_log, relogio=lambda: datetime(2018, 8, 29, 12, 0, tzinfo=UTC))


def _politica(con: duckdb.DuckDBPyConnection, pseudo: str) -> tuple[bool, bool]:
    linha = con.execute(
        "SELECT opt_in, opt_out FROM v_politica_contato WHERE cliente_pseudo = ?", [pseudo]
    ).fetchone()
    assert linha is not None
    return bool(linha[0]), bool(linha[1])


def _contar(con: duckdb.DuckDBPyConnection, tabela: str) -> int:
    linha = con.execute(f"SELECT count(*) FROM {tabela}").fetchone()
    assert linha is not None
    return int(linha[0])


def _entrada_antiga(repo: RepositorioLogEmMemoria, id_: int, dia: date, **campos: object) -> None:
    repo.anexar(
        EntradaLog(
            id=id_,
            ts=datetime(dia.year, dia.month, dia.day, 10, 0, tzinfo=UTC),
            correlacao=f"c-{id_}",
            evento="decisao",
            **campos,  # type: ignore[arg-type]
        )
    )


def test_expurgo_conta_da_data_referencia_e_registra_no_log(
    con: duckdb.DuckDBPyConnection, repo_log: RepositorioLogEmMemoria, log: LogEstruturado
) -> None:
    """Req 47.3: vence quem tem data anterior a Data_Referencia - retencao_dias."""
    # Corte de 30 dias sobre 2018-08-29 é 2018-07-30: o dia do corte ainda vale.
    con.executemany(
        "INSERT INTO caso_review (id, cliente_pseudo, aberto_em) VALUES (?, ?, ?)",
        [
            ("vencido", PSEUDO, datetime(2018, 7, 29, 23, 59)),
            ("no_corte", PSEUDO, datetime(2018, 7, 30, 0, 0)),
            ("sem_data", PSEUDO, None),
        ],
    )
    _entrada_antiga(repo_log, 1, date(2018, 7, 1))
    _entrada_antiga(repo_log, 2, date(2018, 8, 1))
    tabelas = [*tabelas_duckdb(con), TabelaLog(ManutencaoLogEmMemoria(repo_log))]

    r = executar_expurgo(
        tabelas=tabelas,
        prazos={"caso_review": 30, "log_estruturado": 40, "opt_out": 30},
        data_referencia=DATA_REF,
        registro=log,
        correlacao="job-1",
    )

    assert dict(r.removidos) == {"caso_review": 1, "opt_out": 0, "log_estruturado": 1}
    restantes = {str(x[0]) for x in con.execute("SELECT id FROM caso_review").fetchall()}
    assert restantes == {"no_corte", "sem_data"}
    eventos = [e for e in repo_log.consultar() if e.evento == EVENTO_EXPURGO]
    por_tabela = {e.detalhes["tabela"]: e.detalhes for e in eventos}
    assert por_tabela["caso_review"]["removidos"] == 1
    assert por_tabela["log_estruturado"]["removidos"] == 1
    assert {d["data_referencia"] for d in por_tabela.values()} == {"2018-08-29"}


def test_prazo_nulo_nao_expurga_e_avisa(
    con: duckdb.DuckDBPyConnection, repo_log: RepositorioLogEmMemoria, log: LogEstruturado
) -> None:
    """LGPD 4.3: em demo e sandbox, prazo nulo mantém o dado e deixa um aviso por tabela."""
    con.execute(
        "INSERT INTO caso_review (id, cliente_pseudo, aberto_em) VALUES ('a', ?, ?)",
        [PSEUDO, datetime(2010, 1, 1)],
    )
    r = executar_expurgo(
        tabelas=tabelas_duckdb(con),
        prazos={"caso_review": None, "opt_out": None},
        data_referencia=DATA_REF,
        registro=log,
        correlacao="job-2",
    )
    assert _contar(con, "caso_review") == 1
    assert r.sem_prazo == ("caso_review", "opt_out")
    avisos = [e for e in repo_log.consultar() if e.evento == EVENTO_AVISO_PRAZO_NULO]
    assert [e.detalhes["tabela"] for e in avisos] == ["caso_review", "opt_out"]


def test_prazo_invalido_e_recusado(con: duckdb.DuckDBPyConnection, log: LogEstruturado) -> None:
    with pytest.raises(ErroRetencao):
        executar_expurgo(
            tabelas=tabelas_duckdb(con),
            prazos={"caso_review": 0},
            data_referencia=DATA_REF,
            registro=log,
            correlacao="job-x",
        )


def test_expurgo_do_opt_out_preserva_o_bloqueio_sem_identificacao(
    con: duckdb.DuckDBPyConnection, log: LogEstruturado
) -> None:
    """LGPD 4.4: o opt-out vencido some, o bloqueio fica e só guarda o hash."""
    con.execute(
        "INSERT INTO opt_out VALUES (?, ?, 'cliente', 'seller_1')",
        [PSEUDO, datetime(2017, 1, 1, 9, 0)],
    )
    assert _politica(con, PSEUDO) == (False, True)

    executar_expurgo(
        tabelas=tabelas_duckdb(con),
        prazos={"opt_out": 365},
        data_referencia=DATA_REF,
        registro=log,
        correlacao="job-3",
    )

    assert _contar(con, "opt_out") == 0
    assert _politica(con, PSEUDO) == (False, True)  # continua bloqueado
    assert _politica(con, OUTRO) == (True, False)  # quem não pediu segue com Opt_In
    linhas = con.execute("SELECT hash_pseudo FROM bloqueio_contato").fetchall()
    assert linhas == [(hash_bloqueio(PSEUDO),)]
    assert PSEUDO not in json.dumps(linhas)


def test_hash_do_python_e_o_sha256_da_visao(con: duckdb.DuckDBPyConnection) -> None:
    linha = con.execute("SELECT sha256('olist.bloqueio.v1:' || ?)", [PSEUDO]).fetchone()
    assert linha == (hash_bloqueio(PSEUDO),)


def _popular_titular(con: duckdb.DuckDBPyConnection, repo_log: RepositorioLogEmMemoria) -> None:
    con.executemany(
        "INSERT INTO caso_review (id, order_id, cliente_pseudo, aberto_em) VALUES (?, ?, ?, ?)",
        [
            ("k1", "o1", PSEUDO, datetime(2018, 8, 1)),
            ("k2", "o2", PSEUDO, datetime(2018, 8, 2)),
            ("k3", "o3", OUTRO, datetime(2018, 8, 3)),
        ],
    )
    con.execute(
        "INSERT INTO opt_out VALUES (?, ?, 'cliente', 'seller_1')",
        [PSEUDO, datetime(2018, 8, 5, 9, 0)],
    )
    _entrada_antiga(
        repo_log,
        101,
        date(2018, 8, 1),
        prompt=f"cliente {PSEUDO}",
        resposta="texto livre",
        entrada_hash="h1",
        detalhes={"cliente_pseudo": PSEUDO, "card_id": "c9"},
    )
    _entrada_antiga(repo_log, 102, date(2018, 8, 2), acao={"alvo": [PSEUDO, OUTRO]}, resposta="r")
    _entrada_antiga(
        repo_log, 103, date(2018, 8, 3), entrada_hash="h3", detalhes={"cliente_pseudo": OUTRO}
    )


def test_eliminacao_anonimiza_conta_e_nao_deixa_o_pseudonimo(
    con: duckdb.DuckDBPyConnection, repo_log: RepositorioLogEmMemoria, log: LogEstruturado
) -> None:
    """Req 47.4, 47.5: troca o pseudônimo, apaga texto do log e registra sem o pseudônimo."""
    _popular_titular(con, repo_log)
    tabelas = [TabelaLog(ManutencaoLogEmMemoria(repo_log)), *tabelas_duckdb(con)]

    r = eliminar_titular(
        cliente_pseudo=PSEUDO,
        tabelas=tabelas,
        data_referencia=DATA_REF,
        registro=log,
        correlacao="req-1",
        ator="admin-demo",
        gerar_descartavel=lambda: DESCARTAVEL,
    )

    assert dict(r.anonimizados) == {"caso_review": 2, "opt_out": 1, "log_estruturado": 2}
    assert r.total == 5
    assert r.data_referencia == DATA_REF
    # Nenhum rastro do pseudônimo no banco nem no log, inclusive na entrada da própria operação.
    banco = json.dumps(
        [
            con.execute(f"SELECT * FROM {t}").fetchall()
            for t in ("caso_review", "opt_out", "bloqueio_contato")
        ],
        default=str,
    )
    assert PSEUDO not in banco
    assert PSEUDO not in json.dumps([e.__dict__ for e in repo_log.consultar()], default=str)
    # O outro Titular e o que não é texto do Titular ficam como estavam.
    assert con.execute("SELECT cliente_pseudo FROM caso_review WHERE id = 'k3'").fetchone() == (
        OUTRO,
    )
    por_id = {e.id: e for e in repo_log.consultar() if e.id > 100}
    assert por_id[101].prompt is None and por_id[101].resposta is None
    assert por_id[101].entrada_hash is None
    assert por_id[101].detalhes == {"cliente_pseudo": DESCARTAVEL, "card_id": "c9"}
    assert por_id[102].acao == {"alvo": [DESCARTAVEL, OUTRO]}
    assert por_id[103].entrada_hash == "h3"
    assert por_id[103].detalhes == {"cliente_pseudo": OUTRO}
    # A operação grava quem pediu, a Data_Referencia e as contagens.
    auditoria = next(e for e in repo_log.consultar() if e.evento == EVENTO_ELIMINACAO)
    assert auditoria.correlacao == "req-1"
    assert auditoria.detalhes["ator"] == "admin-demo"
    assert auditoria.detalhes["data_referencia"] == "2018-08-29"
    assert auditoria.detalhes["anonimizados"] == dict(r.anonimizados)


def test_eliminacao_preserva_o_bloqueio_de_contato(
    con: duckdb.DuckDBPyConnection, repo_log: RepositorioLogEmMemoria, log: LogEstruturado
) -> None:
    """LGPD 4.4, 5.3 passo 4: depois de eliminar, o cliente continua bloqueado."""
    _popular_titular(con, repo_log)
    eliminar_titular(
        cliente_pseudo=PSEUDO,
        tabelas=tabelas_duckdb(con),
        data_referencia=DATA_REF,
        registro=log,
        correlacao="req-2",
        ator="admin-demo",
    )
    assert _politica(con, PSEUDO) == (False, True)
    assert con.execute("SELECT hash_pseudo FROM bloqueio_contato").fetchall() == [
        (hash_bloqueio(PSEUDO),)
    ]


def test_repetir_a_eliminacao_devolve_contagens_zero(
    con: duckdb.DuckDBPyConnection, repo_log: RepositorioLogEmMemoria, log: LogEstruturado
) -> None:
    """LGPD 5.3 passo 6: idempotente, sem distinguir 'nunca existiu' de 'já eliminado'."""
    _popular_titular(con, repo_log)
    args = {
        "cliente_pseudo": PSEUDO,
        "tabelas": [*tabelas_duckdb(con), TabelaLog(ManutencaoLogEmMemoria(repo_log))],
        "data_referencia": DATA_REF,
        "registro": log,
        "ator": "admin-demo",
    }
    primeira = eliminar_titular(correlacao="req-3", **args)  # type: ignore[arg-type]
    segunda = eliminar_titular(correlacao="req-4", **args)  # type: ignore[arg-type]
    assert primeira.total == 5
    assert segunda.total == 0
    assert set(segunda.anonimizados) == {"caso_review", "opt_out", "log_estruturado"}
    assert _contar(con, "bloqueio_contato") == 1


def test_eliminacao_recusa_pseudonimo_fora_do_formato(log: LogEstruturado) -> None:
    with pytest.raises(ErroRetencao) as erro:
        eliminar_titular(
            cliente_pseudo="maria@exemplo.com",
            tabelas=[],
            data_referencia=DATA_REF,
            registro=log,
            correlacao="req-5",
            ator="admin-demo",
        )
    assert "maria" not in str(erro.value)


class _TabelaQuebrada:
    nome = "feedback"

    def expurgar_antes_de(self, corte: date) -> int:
        return 0

    def anonimizar(self, cliente_pseudo: str, descartavel: str) -> int:
        raise RuntimeError(f"falha com {cliente_pseudo}")


def test_falha_numa_tabela_registra_sem_pseudonimo_e_repropaga(
    con: duckdb.DuckDBPyConnection, repo_log: RepositorioLogEmMemoria, log: LogEstruturado
) -> None:
    _popular_titular(con, repo_log)
    with pytest.raises(RuntimeError):
        eliminar_titular(
            cliente_pseudo=PSEUDO,
            tabelas=[*tabelas_duckdb(con), _TabelaQuebrada()],
            data_referencia=DATA_REF,
            registro=log,
            correlacao="req-6",
            ator="admin-demo",
        )
    falha = next(e for e in repo_log.consultar() if e.evento == EVENTO_ELIMINACAO_FALHA)
    assert falha.detalhes["erro"] == "RuntimeError"
    assert PSEUDO not in json.dumps(falha.__dict__, default=str)
    assert not [e for e in repo_log.consultar() if e.evento == EVENTO_ELIMINACAO]


def test_trava_de_subida_por_ambiente() -> None:
    """LGPD 4.3: piloto e expansão não sobem com prazo nulo. Demo e sandbox passam."""
    completos = {
        "log_estruturado": 365,
        "caso_review": 365,
        "grupo_reativacao": 365,
        "opt_out": 730,
    }
    for ambiente in ("demo", "sandbox"):
        verificar_prazos(ambiente, {})
    for ambiente in ("piloto", "expansao"):
        verificar_prazos(ambiente, completos)
        with pytest.raises(ErroPrazoRetencaoAusente):
            verificar_prazos(ambiente, {**completos, "opt_out": None})
        with pytest.raises(ErroPrazoRetencaoAusente):
            verificar_prazos(ambiente, {})
    with pytest.raises(ErroPrazoRetencaoAusente):  # ambiente desconhecido falha fechado
        verificar_prazos("producao", {})


def test_transacao_desfeita_quando_a_tabela_falha(con: duckdb.DuckDBPyConnection) -> None:
    """Falha no meio da anonimização de ``opt_out`` não deixa bloqueio nem troca pela metade."""
    con.execute(
        "INSERT INTO opt_out VALUES (?, ?, 'cliente', 'seller_1')",
        [PSEUDO, datetime(2018, 8, 5, 9, 0)],
    )
    con.execute("DROP TABLE bloqueio_contato CASCADE")  # força erro depois do SELECT
    (tabela,) = [t for t in tabelas_duckdb(con) if t.nome == "opt_out"]
    with pytest.raises(duckdb.Error):
        tabela.anonimizar(PSEUDO, DESCARTAVEL)
    assert con.execute("SELECT cliente_pseudo FROM opt_out").fetchall() == [(PSEUDO,)]
