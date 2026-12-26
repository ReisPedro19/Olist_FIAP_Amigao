"""Retenção, expurgo e anonimização por ``cliente_pseudo`` (tarefa 9.7; Req 47.3 a 47.5, 47.11).

Sem relógio do sistema: a Data_Referencia e o relógio do log são fixos.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, date, datetime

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
    descartavel_aleatorio,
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
from tests.dados.estado_util import (
    abrir,
    inserir_caso,
    inserir_grupo,
    inserir_mensagem,
    inserir_opt_out,
)

DATA_REF = date(2018, 8, 29)
PSEUDO = "cp1_" + "9f2c4b7a1d3e5f60a8b9c0d1e2f30415"
OUTRO = "cp1_" + "0123456789abcdef0123456789abcdef"
DESCARTAVEL = "anon_" + "0" * 32


@pytest.fixture
def con() -> Iterator[duckdb.DuckDBPyConnection]:
    c = abrir([PSEUDO, OUTRO])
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
    # aberto_em é NOT NULL no Estado, então "registro sem data" não existe mais em caso_review.
    inserir_caso(con, "vencido", PSEUDO, datetime(2018, 7, 29, 23, 59), estado="resolvido")
    inserir_caso(con, "no_corte", PSEUDO, datetime(2018, 7, 30, 0, 0), estado="resolvido")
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
    restantes = {str(x[0]) for x in con.execute("SELECT id FROM estado.caso_review").fetchall()}
    assert restantes == {"no_corte"}
    eventos = [e for e in repo_log.consultar() if e.evento == EVENTO_EXPURGO]
    por_tabela = {e.detalhes["tabela"]: e.detalhes for e in eventos}
    assert por_tabela["caso_review"]["removidos"] == 1
    assert por_tabela["log_estruturado"]["removidos"] == 1
    assert {d["data_referencia"] for d in por_tabela.values()} == {"2018-08-29"}


def test_prazo_nulo_nao_expurga_e_avisa(
    con: duckdb.DuckDBPyConnection, repo_log: RepositorioLogEmMemoria, log: LogEstruturado
) -> None:
    """LGPD 4.3: em demo e sandbox, prazo nulo mantém o dado e deixa um aviso por tabela."""
    inserir_caso(con, "a", PSEUDO, datetime(2010, 1, 1))
    r = executar_expurgo(
        tabelas=tabelas_duckdb(con),
        prazos={
            "caso_review": None,
            "grupo_reativacao": None,
            "reativacao_mensagem": None,
            "opt_out": None,
        },
        data_referencia=DATA_REF,
        registro=log,
        correlacao="job-2",
    )
    assert _contar(con, "estado.caso_review") == 1
    tabelas = ("caso_review", "grupo_reativacao", "reativacao_mensagem", "opt_out")
    assert r.sem_prazo == tabelas
    avisos = [e for e in repo_log.consultar() if e.evento == EVENTO_AVISO_PRAZO_NULO]
    assert tuple(e.detalhes["tabela"] for e in avisos) == tabelas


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
    inserir_opt_out(con, PSEUDO, datetime(2017, 1, 1, 9, 0))
    assert _politica(con, PSEUDO) == (False, True)

    executar_expurgo(
        tabelas=tabelas_duckdb(con),
        prazos={"opt_out": 365},
        data_referencia=DATA_REF,
        registro=log,
        correlacao="job-3",
    )

    assert _contar(con, "estado.opt_out") == 0
    assert _politica(con, PSEUDO) == (False, True)  # continua bloqueado
    assert _politica(con, OUTRO) == (True, False)  # quem não pediu segue com Opt_In
    linhas = con.execute("SELECT hash_pseudo FROM estado.bloqueio_contato").fetchall()
    assert linhas == [(hash_bloqueio(PSEUDO),)]
    assert PSEUDO not in json.dumps(linhas)


def test_hash_do_python_e_o_sha256_da_visao(con: duckdb.DuckDBPyConnection) -> None:
    linha = con.execute("SELECT sha256('olist.bloqueio.v1:' || ?)", [PSEUDO]).fetchone()
    assert linha == (hash_bloqueio(PSEUDO),)


def _popular_titular(con: duckdb.DuckDBPyConnection, repo_log: RepositorioLogEmMemoria) -> None:
    inserir_caso(con, "k1", PSEUDO, datetime(2018, 8, 1), estado="resolvido")
    inserir_caso(con, "k2", PSEUDO, datetime(2018, 8, 2), estado="resolvido")
    inserir_caso(con, "k3", OUTRO, datetime(2018, 8, 3), estado="resolvido")
    inserir_opt_out(con, PSEUDO, datetime(2018, 8, 5, 9, 0))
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

    assert dict(r.anonimizados) == {
        "caso_review": 2,
        "grupo_reativacao": 0,
        "reativacao_mensagem": 0,
        "opt_out": 1,
        "log_estruturado": 2,
    }
    assert r.total == 5
    assert r.data_referencia == DATA_REF
    # Nenhum rastro do pseudônimo no banco nem no log, inclusive na entrada da própria operação.
    banco = json.dumps(
        [
            con.execute(f"SELECT * FROM {t}").fetchall()
            for t in ("estado.caso_review", "estado.opt_out", "estado.bloqueio_contato")
        ],
        default=str,
    )
    assert PSEUDO not in banco
    assert PSEUDO not in json.dumps([e.__dict__ for e in repo_log.consultar()], default=str)
    # O outro Titular e o que não é texto do Titular ficam como estavam.
    assert con.execute(
        "SELECT cliente_pseudo FROM estado.caso_review WHERE id = 'k3'"
    ).fetchone() == (OUTRO,)
    ids = {str(x[0]) for x in con.execute("SELECT id FROM estado.caso_review").fetchall()}
    assert ids == {"k3", "caso-avaliacao-eliminado-1", "caso-avaliacao-eliminado-2"}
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
    assert con.execute("SELECT hash_pseudo FROM estado.bloqueio_contato").fetchall() == [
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
    assert set(segunda.anonimizados) == {
        "caso_review",
        "grupo_reativacao",
        "reativacao_mensagem",
        "opt_out",
        "log_estruturado",
    }
    assert _contar(con, "estado.bloqueio_contato") == 1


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
        "reativacao_mensagem": 365,
        "opt_out": 730,
    }
    for ambiente in ("demo", "sandbox"):
        verificar_prazos(ambiente, {})
    for ambiente in ("piloto", "expansao"):
        verificar_prazos(ambiente, completos)
        with pytest.raises(ErroPrazoRetencaoAusente):
            verificar_prazos(ambiente, {**completos, "opt_out": None})
        with pytest.raises(ErroPrazoRetencaoAusente):  # tabela da tarefa 20.3
            verificar_prazos(ambiente, {**completos, "reativacao_mensagem": None})
        with pytest.raises(ErroPrazoRetencaoAusente):
            verificar_prazos(ambiente, {})
    with pytest.raises(ErroPrazoRetencaoAusente):  # ambiente desconhecido falha fechado
        verificar_prazos("producao", {})


def test_transacao_desfeita_quando_a_tabela_falha(con: duckdb.DuckDBPyConnection) -> None:
    """Falha no meio da anonimização de ``opt_out`` não deixa bloqueio nem troca pela metade."""
    inserir_opt_out(con, PSEUDO, datetime(2018, 8, 5, 9, 0))
    con.execute("DROP TABLE estado.bloqueio_contato CASCADE")  # força erro depois do SELECT
    (tabela,) = [t for t in tabelas_duckdb(con) if t.nome == "opt_out"]
    with pytest.raises(duckdb.Error):
        tabela.anonimizar(PSEUDO, DESCARTAVEL)
    assert con.execute("SELECT cliente_pseudo FROM estado.opt_out").fetchall() == [(PSEUDO,)]


# --------------------------------------------------------------------------- grupo_reativacao
# Tarefa 19.3 sobre a 9.7 (Req 47.3, 47.4, 47.11, 22.6): a tabela do Grupo_Controle entra na
# rotina pela coluna DATE ``data_referencia`` e é anonimizada por ``cliente_pseudo``.
SEM_OPT_IN = "cp1_" + "fedcba9876543210fedcba9876543210"


def _grupos(con: duckdb.DuckDBPyConnection) -> list[tuple[object, ...]]:
    return [
        tuple(r)
        for r in con.execute(
            "SELECT cliente_pseudo, versao_regra, data_referencia FROM estado.grupo_reativacao "
            "ORDER BY versao_regra, cliente_pseudo"
        ).fetchall()
    ]


def test_grupo_reativacao_esta_sob_retencao(con: duckdb.DuckDBPyConnection) -> None:
    assert "grupo_reativacao" in {t.nome for t in tabelas_duckdb(con)}


def test_expurgo_do_grupo_reativacao_pela_coluna_date(
    con: duckdb.DuckDBPyConnection, repo_log: RepositorioLogEmMemoria, log: LogEstruturado
) -> None:
    """Req 47.3: corte de 30 dias sobre 2018-08-29 é 2018-07-30, e o dia do corte ainda vale."""
    inserir_grupo(con, PSEUDO, date(2018, 7, 29), versao_regra="gc1")
    inserir_grupo(con, PSEUDO, date(2018, 7, 30), versao_regra="gc2")
    inserir_grupo(con, OUTRO, date(2018, 8, 28), versao_regra="gc1")
    r = executar_expurgo(
        tabelas=tabelas_duckdb(con),
        prazos={"grupo_reativacao": 30},
        data_referencia=DATA_REF,
        registro=log,
        correlacao="job-g",
    )
    assert r.removidos == {"grupo_reativacao": 1}
    assert _grupos(con) == [(OUTRO, "gc1", date(2018, 8, 28)), (PSEUDO, "gc2", date(2018, 7, 30))]
    (evento,) = [e for e in repo_log.consultar() if e.evento == EVENTO_EXPURGO]
    assert evento.detalhes == {
        "tabela": "grupo_reativacao",
        "removidos": 1,
        "retencao_dias": 30,
        "data_referencia": "2018-08-29",
    }
    # Expirar uma atribuição não é pedido de bloqueio: nenhum hash é gravado.
    assert _contar(con, "estado.bloqueio_contato") == 0


def test_eliminacao_anonimiza_o_grupo_em_varios_periodos_sem_violar_pk_nem_check(
    con: duckdb.DuckDBPyConnection, log: LogEstruturado
) -> None:
    """Req 47.4: o mesmo descartável ``anon_<32 hex>`` em dois períodos mantém a PK única."""
    inserir_grupo(con, PSEUDO, date(2018, 7, 1), versao_regra="gc1")
    inserir_grupo(con, PSEUDO, date(2018, 8, 1), versao_regra="gc2", grupo="tratamento")
    inserir_grupo(con, PSEUDO, date(2018, 8, 1), proporcao_controle="0.2000")
    inserir_grupo(con, OUTRO, date(2018, 7, 1), versao_regra="gc1")
    r = eliminar_titular(
        cliente_pseudo=PSEUDO,
        tabelas=tabelas_duckdb(con),
        data_referencia=DATA_REF,
        registro=log,
        correlacao="req-g",
        ator="admin-demo",
    )
    assert r.anonimizados["grupo_reativacao"] == 3
    linhas = con.execute(
        "SELECT cliente_pseudo, grupo, versao_regra, CAST(proporcao_controle AS VARCHAR), "
        "data_referencia FROM estado.grupo_reativacao ORDER BY ALL"
    ).fetchall()
    assert len(linhas) == 4
    assert PSEUDO not in json.dumps(linhas, default=str)
    anonimas = [x for x in linhas if x[0] != OUTRO]
    assert len({x[0] for x in anonimas}) == 1  # um descartável por eliminação
    assert all(str(x[0]).startswith("anon_") and len(str(x[0])) == 37 for x in anonimas)
    # Grupo, período e data seguem: a medição agregada do período continua valendo.
    assert sorted((x[1], x[2], x[3], x[4]) for x in anonimas) == [
        ("controle", "gc1", "0.1000", date(2018, 7, 1)),
        ("controle", "gc1", "0.2000", date(2018, 8, 1)),
        ("tratamento", "gc2", "0.1000", date(2018, 8, 1)),
    ]
    # Outro Titular continua com o próprio pseudônimo.
    assert (OUTRO, "controle", "gc1", "0.1000", date(2018, 7, 1)) in linhas
    # Repetir não acha nada e não viola a PK.
    segunda = eliminar_titular(
        cliente_pseudo=PSEUDO,
        tabelas=tabelas_duckdb(con),
        data_referencia=DATA_REF,
        registro=log,
        correlacao="req-g2",
        ator="admin-demo",
    )
    assert segunda.anonimizados["grupo_reativacao"] == 0


def test_descartavel_aleatorio_passa_no_check_do_grupo_reativacao(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """O CHECK da migração 007 aceita ``(cp1|anon)_[0-9a-f]{32}``. ``anon_`` não é ``cp1_``."""
    for _ in range(20):
        valor = descartavel_aleatorio()
        linha = con.execute(
            "SELECT regexp_full_match(?, '(cp1|anon)_[0-9a-f]{32}')", [valor]
        ).fetchone()
        assert linha == (True,)
        assert not valor.startswith("cp1_")


def test_eliminacao_bloqueia_titular_que_so_existe_no_grupo_reativacao(
    con: duckdb.DuckDBPyConnection, log: LogEstruturado
) -> None:
    """LGPD 4.4: o Titular sem Opt_In, sem caso e sem opt-out existe por estar no grupo."""
    inserir_grupo(con, SEM_OPT_IN, date(2018, 8, 1))
    eliminar_titular(
        cliente_pseudo=SEM_OPT_IN,
        tabelas=tabelas_duckdb(con),
        data_referencia=DATA_REF,
        registro=log,
        correlacao="req-g3",
        ator="admin-demo",
    )
    assert con.execute("SELECT * FROM estado.bloqueio_contato").fetchall() == [
        (hash_bloqueio(SEM_OPT_IN), "0123456789ab")
    ]
    # Titular que não existe em tabela nenhuma não gera bloqueio.
    eliminar_titular(
        cliente_pseudo="cp1_" + "e" * 32,
        tabelas=tabelas_duckdb(con),
        data_referencia=DATA_REF,
        registro=log,
        correlacao="req-g4",
        ator="admin-demo",
    )
    assert _contar(con, "estado.bloqueio_contato") == 1


# ----------------------------------------------------------------------- reativacao_mensagem
# Tarefa 20.3 sobre a 9.7 (Req 47.3, 47.4, 47.11): a tabela das mensagens da Reativação entra na
# rotina pela ``data_referencia`` do Card, e a eliminação anula ``texto_aprovado``.
def _mensagens(con: duckdb.DuckDBPyConnection) -> list[tuple[object, ...]]:
    return [
        tuple(r)
        for r in con.execute(
            "SELECT card_id, cliente_pseudo, estado, texto_aprovado, aprovada_em "
            "FROM estado.reativacao_mensagem ORDER BY card_id"
        ).fetchall()
    ]


def test_reativacao_mensagem_esta_sob_retencao(con: duckdb.DuckDBPyConnection) -> None:
    assert "reativacao_mensagem" in {t.nome for t in tabelas_duckdb(con)}


def test_expurgo_da_reativacao_mensagem_pela_data_referencia(
    con: duckdb.DuckDBPyConnection, repo_log: RepositorioLogEmMemoria, log: LogEstruturado
) -> None:
    """Req 47.3: corte de 30 dias sobre 2018-08-29 é 2018-07-30, e o dia do corte ainda vale."""
    inserir_mensagem(con, "r1", PSEUDO, date(2018, 7, 29))
    inserir_mensagem(con, "r2", PSEUDO, date(2018, 7, 30), estado="rejeitada", texto_aprovado=None)
    inserir_mensagem(con, "r3", OUTRO, date(2018, 8, 28))
    r = executar_expurgo(
        tabelas=tabelas_duckdb(con),
        prazos={"reativacao_mensagem": 30},
        data_referencia=DATA_REF,
        registro=log,
        correlacao="job-m",
    )
    assert r.removidos == {"reativacao_mensagem": 1}
    assert [m[0] for m in _mensagens(con)] == ["r2", "r3"]
    (evento,) = [e for e in repo_log.consultar() if e.evento == EVENTO_EXPURGO]
    assert evento.detalhes["tabela"] == "reativacao_mensagem"
    assert _contar(con, "estado.bloqueio_contato") == 0


def test_eliminacao_anonimiza_a_mensagem_e_apaga_o_texto(
    con: duckdb.DuckDBPyConnection, log: LogEstruturado
) -> None:
    """Req 47.4: pseudônimo trocado por ``anon_``, texto aprovado anulado, estado e datas seguem,
    e o Titular que só existe na tabela fica bloqueado sem identificação (LGPD 4.4)."""
    inserir_mensagem(con, "r1", SEM_OPT_IN, date(2018, 8, 1))
    inserir_mensagem(con, "r2", SEM_OPT_IN, date(2018, 8, 2), estado="contato_confirmado")
    inserir_mensagem(con, "r3", OUTRO, date(2018, 8, 1))
    r = eliminar_titular(
        cliente_pseudo=SEM_OPT_IN,
        tabelas=tabelas_duckdb(con),
        data_referencia=DATA_REF,
        registro=log,
        correlacao="req-m",
        ator="admin-demo",
    )
    assert r.anonimizados["reativacao_mensagem"] == 2
    linhas = _mensagens(con)
    assert SEM_OPT_IN not in json.dumps(linhas, default=str)
    assert [(m[0], m[2], m[3], m[4]) for m in linhas[:2]] == [
        ("r1", "aprovada", None, date(2018, 8, 1)),
        ("r2", "contato_confirmado", None, date(2018, 8, 2)),
    ]
    assert all(str(m[1]).startswith("anon_") for m in linhas[:2])
    assert linhas[2][1] == OUTRO and linhas[2][3] is not None
    assert con.execute("SELECT * FROM estado.bloqueio_contato").fetchall() == [
        (hash_bloqueio(SEM_OPT_IN), "0123456789ab")
    ]
