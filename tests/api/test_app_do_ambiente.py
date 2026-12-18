"""``app_do_ambiente`` monta o serviço de eliminação sobre o Estado (achado 28; ADR-007).

Roda em ``tmp_path``, sem rede e sem data atual: a Data_Referencia vem de ``qualidade_carga``.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import duckdb
import pytest

from olist.composicao import app_do_ambiente
from olist.dados.estado import ErroEstadoAusente, ErroRegistroD9
from tests.api.cliente_asgi import ClienteAsgi

PSEUDO = "cp1_" + "9f2c4b7a1d3e5f60a8b9c0d1e2f30415"
ADMIN = {"X-Demo-Usuario": "admin-demo"}


@pytest.fixture
def ambiente(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    banco = tmp_path / "carga.duckdb"
    con = duckdb.connect(str(banco))
    con.execute("CREATE TABLE qualidade_carga (data_referencia DATE)")
    con.execute("INSERT INTO qualidade_carga VALUES (?)", [date(2018, 8, 29)])
    con.execute(
        "CREATE TABLE sinteticos_optin (cliente_pseudo VARCHAR, opt_in BOOLEAN, validade DATE)"
    )
    con.execute("CREATE TABLE pseudonimo_meta (chave_id VARCHAR NOT NULL)")
    con.execute("INSERT INTO pseudonimo_meta VALUES ('0123456789ab')")
    con.close()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OLIST_BANCO", str(banco))
    monkeypatch.setenv("OLIST_ESTADO_DIR", str(tmp_path / "estado"))
    monkeypatch.setenv("OLIST_AMBIENTE", "demo")
    monkeypatch.setenv("OLIST_AUTH_MODO", "simulado")
    return tmp_path


def test_a_demo_cria_o_estado_e_a_eliminacao_responde_200(ambiente: Path) -> None:
    app = app_do_ambiente()
    assert (ambiente / "estado" / "olist_estado.duckdb").is_file()
    r = ClienteAsgi(app).post(f"/v1/admin/titulares/{PSEUDO}/eliminacao", cabecalhos=ADMIN)
    assert r.status == 200
    assert r.json()["data_referencia"] == "2018-08-29"
    assert PSEUDO not in r.corpo.decode()


def test_o_aviso_de_estado_novo_entra_no_log(ambiente: Path) -> None:
    app = app_do_ambiente()
    avisos = [e for e in app.state.log.consultar() if e.evento == "estado_aviso"]
    assert any("Estado criado do zero" in str(e.detalhes["mensagem"]) for e in avisos)


@pytest.mark.parametrize("amb", ["piloto", "expansao"])
def test_piloto_e_expansao_nao_sobem_sem_o_estado(
    ambiente: Path, monkeypatch: pytest.MonkeyPatch, amb: str
) -> None:
    monkeypatch.setenv("OLIST_AMBIENTE", amb)
    with pytest.raises((ErroEstadoAusente, ErroRegistroD9)):
        app_do_ambiente()
    assert not (ambiente / "estado").exists()
