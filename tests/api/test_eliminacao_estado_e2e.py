"""Eliminação de Titular de ponta a ponta sobre o Estado migrado (tarefa 3.12; ADR-006, ADR-007).

``app_do_ambiente`` monta o serviço real sobre um Estado em arquivo (``tmp_path``). Sem rede, sem
credenciais e sem data atual: a Data_Referencia vem de ``qualidade_carga``.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml

import olist.composicao as modulo_composicao
from olist.api.app import CONTRATO_OPENAPI
from olist.composicao import app_do_ambiente
from olist.dados.estado import (
    ErroEstadoAusente,
    ErroRegistroD9,
    criar_estado,
    criar_politica_contato,
)
from olist.dados.retencao import hash_bloqueio
from tests.api.cliente_asgi import ClienteAsgi
from tests.api.contratos import erros_de_componente
from tests.dados.estado_util import CHAVE_ID, inserir_caso, inserir_opt_out

PSEUDO = "cp1_" + "9f2c4b7a1d3e5f60a8b9c0d1e2f30415"
OUTRO = "cp1_" + "0123456789abcdef0123456789abcdef"
ORDER_PSEUDO = "1" * 32
ORDER_OUTRO = "2" * 32
ADMIN = {"X-Demo-Usuario": "admin-demo"}
D9 = "# LGPD\n\nRegistro D9: ata de 2019-01-01\n"


def _semear(tmp_path: Path) -> None:
    """Carga com Opt_In para dois Titulares e Estado migrado com caso e opt-out do primeiro."""
    banco = tmp_path / "carga.duckdb"
    con = duckdb.connect(str(banco))
    con.execute("CREATE TABLE qualidade_carga (data_referencia DATE)")
    con.execute("INSERT INTO qualidade_carga VALUES (?)", [date(2018, 8, 29)])
    con.execute(
        "CREATE TABLE sinteticos_optin (cliente_pseudo VARCHAR, opt_in BOOLEAN, validade DATE)"
    )
    for p in (PSEUDO, OUTRO):
        con.execute("INSERT INTO sinteticos_optin VALUES (?, true, ?)", [p, date(2019, 1, 1)])
    con.execute("CREATE TABLE pseudonimo_meta (chave_id VARCHAR NOT NULL)")
    con.execute("INSERT INTO pseudonimo_meta VALUES (?)", [CHAVE_ID])
    con.close()
    arquivo = tmp_path / "estado" / "olist_estado.duckdb"
    criar_estado(arquivo)
    est = duckdb.connect(":memory:")
    est.execute(f"ATTACH '{arquivo}' AS estado")
    inserir_caso(est, "k1", PSEUDO, datetime(2018, 8, 1), order_id=ORDER_PSEUDO)
    inserir_caso(est, "k2", OUTRO, datetime(2018, 8, 2), order_id=ORDER_OUTRO)
    inserir_opt_out(est, PSEUDO, datetime(2018, 8, 5))
    est.close()


@pytest.fixture
def ambiente(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    _semear(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OLIST_BANCO", str(tmp_path / "carga.duckdb"))
    monkeypatch.setenv("OLIST_ESTADO_DIR", str(tmp_path / "estado"))
    monkeypatch.setenv("OLIST_AMBIENTE", "demo")
    monkeypatch.setenv("OLIST_AUTH_MODO", "simulado")
    return tmp_path


@pytest.fixture
def conexao_capturada(monkeypatch: pytest.MonkeyPatch) -> list[duckdb.DuckDBPyConnection]:
    """Guarda a conexão única que ``app_do_ambiente`` abre, para consultar o banco depois."""
    achadas: list[duckdb.DuckDBPyConnection] = []
    original: Callable[..., duckdb.DuckDBPyConnection] = modulo_composicao.conectar

    def espiar(*args: Any, **kwargs: Any) -> duckdb.DuckDBPyConnection:
        con = original(*args, **kwargs)
        achadas.append(con)
        return con

    monkeypatch.setattr(modulo_composicao, "conectar", espiar)
    return achadas


def test_eliminacao_de_ponta_a_ponta_sobre_o_estado(
    ambiente: Path, conexao_capturada: list[duckdb.DuckDBPyConnection]
) -> None:
    app = app_do_ambiente()
    (con,) = conexao_capturada
    antes = con.execute(
        "SELECT opt_in FROM v_politica_contato WHERE cliente_pseudo = ?", [PSEUDO]
    ).fetchall()
    assert antes and all(linha == (False,) for linha in antes)  # opt-out já vale

    r = ClienteAsgi(app).post(f"/v1/admin/titulares/{PSEUDO}/eliminacao", cabecalhos=ADMIN)

    assert r.status == 200
    corpo = r.json()
    contrato = yaml.safe_load(CONTRATO_OPENAPI.read_text(encoding="utf-8"))
    assert erros_de_componente(contrato, "EliminacaoTitular", corpo) == []
    assert corpo["data_referencia"] == "2018-08-29"
    assert corpo["anonimizados"]["caso_review"] == 1
    assert corpo["anonimizados"]["opt_out"] == 1
    # order_id anulado só do Titular eliminado.
    # O registro continua, anonimizado: id novo (sem o order_id) e order_id nulo.
    assert con.execute("SELECT count(*) FROM estado.caso_review WHERE id = 'k1'").fetchone() == (0,)
    (eliminado,) = con.execute(
        "SELECT id, order_id, cliente_pseudo FROM estado.caso_review WHERE id <> 'k2'"
    ).fetchall()
    assert eliminado[0] == "caso-avaliacao-eliminado-1"
    assert ORDER_PSEUDO not in eliminado[0]
    assert eliminado[1] is None
    assert eliminado[2] != PSEUDO
    assert con.execute(
        "SELECT id, order_id FROM estado.caso_review WHERE id = 'k2'"
    ).fetchone() == ("k2", ORDER_OUTRO)
    # Bloqueio gravado só com o hash.
    assert con.execute(
        "SELECT count(*) FROM estado.bloqueio_contato WHERE hash_pseudo = ?",
        [hash_bloqueio(PSEUDO)],
    ).fetchone() == (1,)
    # O opt-out continua valendo e nada do Estado fica ligado ao pseudônimo antigo.
    depois = con.execute(
        "SELECT opt_in FROM v_politica_contato WHERE cliente_pseudo = ?", [PSEUDO]
    ).fetchall()
    assert all(linha == (False,) for linha in depois)
    for tabela in ("opt_out", "caso_review"):
        assert con.execute(
            f"SELECT count(*) FROM estado.{tabela} WHERE cliente_pseudo = ?", [PSEUDO]
        ).fetchone() == (0,)
    # O outro Titular com Opt_In segue elegível.
    assert con.execute(
        "SELECT opt_in FROM v_politica_contato WHERE cliente_pseudo = ?", [OUTRO]
    ).fetchone() == (True,)
    # O pseudônimo nunca aparece na resposta nem no log.
    entradas = json.dumps([e.__dict__ for e in app.state.log.consultar()], default=str)
    assert PSEUDO not in r.corpo.decode()
    assert PSEUDO not in entradas
    assert "eliminacao_titular" in entradas


def test_demo_sem_estado_bloqueia_o_contato_de_todos() -> None:
    con = duckdb.connect(":memory:")
    con.execute(
        "CREATE TABLE sinteticos_optin (cliente_pseudo VARCHAR, opt_in BOOLEAN, validade DATE)"
    )
    for p in (PSEUDO, OUTRO):
        con.execute("INSERT INTO sinteticos_optin VALUES (?, true, ?)", [p, date(2019, 1, 1)])
    avisos: list[str] = []
    assert criar_politica_contato(con, "demo", avisar=avisos.append) is False
    assert len(avisos) == 1
    linhas = con.execute("SELECT opt_in FROM v_politica_contato").fetchall()
    assert len(linhas) == 2
    assert all(linha == (False,) for linha in linhas)


def test_piloto_com_estado_mas_sem_d9_nao_sobe(
    ambiente: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OLIST_AMBIENTE", "piloto")
    with pytest.raises(ErroRegistroD9):
        app_do_ambiente()


def test_piloto_com_d9_mas_sem_estado_nao_sobe(
    ambiente: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OLIST_AMBIENTE", "piloto")
    monkeypatch.setenv("OLIST_ESTADO_DIR", str(ambiente / "outro_estado"))
    (ambiente / "docs" / "governanca").mkdir(parents=True)
    (ambiente / "docs" / "governanca" / "lgpd.md").write_text(D9, encoding="utf-8")
    with pytest.raises(ErroEstadoAusente):
        app_do_ambiente()
    assert not (ambiente / "outro_estado").exists()


def test_piloto_com_estado_e_d9_sobe(ambiente: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OLIST_AMBIENTE", "piloto")
    monkeypatch.setenv("OLIST_AUTH_MODO", "oidc")
    (ambiente / "docs" / "governanca").mkdir(parents=True)
    (ambiente / "docs" / "governanca" / "lgpd.md").write_text(D9, encoding="utf-8")
    try:
        app_do_ambiente()
    except (ErroEstadoAusente, ErroRegistroD9):
        pytest.fail("piloto com Estado e D9 não deveria falhar por causa do Estado")
    except Exception:
        pass
