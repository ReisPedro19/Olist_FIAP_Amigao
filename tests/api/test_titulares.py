"""``POST /v1/admin/titulares/{cliente_pseudo}/eliminacao`` (tarefa 9.7; Req 47.4, 47.5, 47.11).

A rota é exercitada com o serviço real de ``dados.retencao`` sobre DuckDB em memória e o log em
memória. Sem rede, sem credenciais e sem data atual.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pytest
import yaml

from olist.api.app import CONTRATO_OPENAPI, criar_app
from olist.composicao import montar_servico_eliminacao
from olist.dados.retencao import hash_bloqueio
from olist.observabilidade.log_estruturado import (
    LogEstruturado,
    RepositorioLogEmMemoria,
)
from tests.api.cliente_asgi import ClienteAsgi
from tests.api.contratos import erros_de_componente, erros_de_esquema
from tests.dados.estado_util import (
    abrir,
    inserir_caso,
    inserir_grupo,
    inserir_mensagem,
    inserir_opt_out,
)

RAIZ = Path(__file__).resolve().parents[2]
DATA_REF = date(2018, 8, 29)
PSEUDO = "cp1_" + "9f2c4b7a1d3e5f60a8b9c0d1e2f30415"
OUTRO = "cp1_" + "0123456789abcdef0123456789abcdef"
ADMIN = {"X-Demo-Usuario": "admin-demo"}
SELLER = {"X-Demo-Usuario": "seller:loja_1"}


def _caminho(pseudo: str) -> str:
    return f"/v1/admin/titulares/{pseudo}/eliminacao"


@pytest.fixture
def con() -> Iterator[duckdb.DuckDBPyConnection]:
    c = abrir([PSEUDO, OUTRO])
    inserir_caso(c, "k1", PSEUDO, datetime(2018, 8, 1), estado="resolvido", order_id="1" * 32)
    inserir_caso(c, "k2", OUTRO, datetime(2018, 8, 2), estado="resolvido", order_id="2" * 32)
    inserir_opt_out(c, PSEUDO, datetime(2018, 8, 5))
    # Grupo_Controle da Reativação (tarefa 19.3): o Titular em dois períodos e o outro em um.
    inserir_grupo(c, PSEUDO, date(2018, 8, 1), versao_regra="gc1")
    inserir_grupo(c, PSEUDO, date(2018, 8, 20), versao_regra="gc2", grupo="tratamento")
    inserir_grupo(c, OUTRO, date(2018, 8, 1), versao_regra="gc1")
    # Mensagem de reativação aprovada (tarefa 20.3): só a do Titular é anonimizada.
    inserir_mensagem(c, "card-r1", PSEUDO, date(2018, 8, 20))
    inserir_mensagem(c, "card-r2", OUTRO, date(2018, 8, 20))
    yield c
    c.close()


@pytest.fixture
def repo() -> RepositorioLogEmMemoria:
    return RepositorioLogEmMemoria()


@pytest.fixture
def cliente(con: duckdb.DuckDBPyConnection, repo: RepositorioLogEmMemoria) -> ClienteAsgi:
    log = LogEstruturado(repo, relogio=lambda: datetime(2018, 8, 29, 12, 0, tzinfo=UTC))

    servico = montar_servico_eliminacao(
        con,
        registro=log,
        repositorio_log=repo,
        data_referencia=lambda: DATA_REF,
    )

    app = criar_app(
        ambiente="demo",
        auth_modo="simulado",
        log=log,
        sellers_demo=["loja_1"],
        servico_eliminacao=servico,
    )
    return ClienteAsgi(app)


def _titular_no_banco(con: duckdb.DuckDBPyConnection) -> int:
    linha = con.execute(
        "SELECT (SELECT count(*) FROM estado.caso_review WHERE cliente_pseudo = ?) "
        "+ (SELECT count(*) FROM estado.grupo_reativacao WHERE cliente_pseudo = ?) "
        "+ (SELECT count(*) FROM estado.reativacao_mensagem WHERE cliente_pseudo = ?) "
        "+ (SELECT count(*) FROM estado.opt_out WHERE cliente_pseudo = ?)",
        [PSEUDO, PSEUDO, PSEUDO, PSEUDO],
    ).fetchone()
    assert linha is not None
    return int(linha[0])


def test_administrador_elimina_e_a_resposta_segue_o_contrato(
    cliente: ClienteAsgi, con: duckdb.DuckDBPyConnection, repo: RepositorioLogEmMemoria
) -> None:
    r = cliente.post(_caminho(PSEUDO), cabecalhos=ADMIN)
    assert r.status == 200
    corpo = r.json()
    contrato = yaml.safe_load(CONTRATO_OPENAPI.read_text(encoding="utf-8"))
    # O contrato torna as cinco tabelas opcionais: a resposta cita só as que existem.
    assert erros_de_componente(contrato, "EliminacaoTitular", corpo) == []
    assert corpo == {
        "data_referencia": "2018-08-29",
        "anonimizados": {
            "caso_review": 1,
            "grupo_reativacao": 2,
            "reativacao_mensagem": 1,
            "opt_out": 1,
            "log_estruturado": 0,
        },
        "total": 5,
    }
    # feedback ainda não tem DDL: a resposta não o cita (Req 47.4, achado 28).
    assert "feedback" not in corpo["anonimizados"]
    assert PSEUDO not in r.corpo.decode()
    assert _titular_no_banco(con) == 0
    # A mensagem do Titular fica sem pseudônimo e sem texto; a do outro cliente não muda.
    linhas = con.execute(
        "SELECT card_id, cliente_pseudo, texto_aprovado FROM estado.reativacao_mensagem "
        "ORDER BY card_id"
    ).fetchall()
    assert linhas[0][1].startswith("anon_") and linhas[0][2] is None
    assert linhas[1][1:] == (OUTRO, "Olá, temos uma sugestão para a sua próxima compra.")
    # A operação entra no log com a correlação da requisição, o ator e a Data_Referencia.
    (auditoria,) = [e for e in repo.consultar() if e.evento == "eliminacao_titular"]
    assert auditoria.correlacao == r.cabecalhos["x-correlacao"]
    assert auditoria.detalhes["ator"] == "admin-demo"
    assert auditoria.detalhes["data_referencia"] == "2018-08-29"
    assert PSEUDO not in json.dumps([e.__dict__ for e in repo.consultar()], default=str)


def test_repetir_o_pedido_devolve_200_com_contagens_zero(cliente: ClienteAsgi) -> None:
    cliente.post(_caminho(PSEUDO), cabecalhos=ADMIN)
    r = cliente.post(_caminho(PSEUDO), cabecalhos=ADMIN)
    assert r.status == 200
    assert r.json()["total"] == 0
    desconhecido = cliente.post(_caminho("cp1_" + "f" * 32), cabecalhos=ADMIN)
    assert (desconhecido.status, desconhecido.json()["total"]) == (200, 0)  # nunca é 404


def test_o_bloqueio_de_contato_continua_depois_da_eliminacao(
    cliente: ClienteAsgi, con: duckdb.DuckDBPyConnection
) -> None:
    cliente.post(_caminho(PSEUDO), cabecalhos=ADMIN)
    linha = con.execute(
        "SELECT opt_in, opt_out FROM v_politica_contato WHERE cliente_pseudo = ?", [PSEUDO]
    ).fetchone()
    assert linha == (False, True)


def test_de_ponta_a_ponta_anula_o_order_id_bloqueia_e_mantem_o_opt_out(
    cliente: ClienteAsgi, con: duckdb.DuckDBPyConnection, repo: RepositorioLogEmMemoria
) -> None:
    antes = con.execute(
        "SELECT opt_in FROM v_politica_contato WHERE cliente_pseudo = ?", [PSEUDO]
    ).fetchone()
    assert antes == (False,)  # o opt-out já vale antes (a linha de Opt_In existe)
    r = cliente.post(_caminho(PSEUDO), cabecalhos=ADMIN)
    assert r.status == 200
    # O registro do Titular continua, anonimizado: id novo (sem o order_id) e order_id nulo.
    assert con.execute("SELECT count(*) FROM estado.caso_review WHERE id = 'k1'").fetchone() == (0,)
    (eliminado,) = con.execute(
        "SELECT id, order_id, cliente_pseudo FROM estado.caso_review WHERE id <> 'k2'"
    ).fetchall()
    assert eliminado[0] == "caso-avaliacao-eliminado-1"
    assert "1" * 32 not in eliminado[0]
    assert eliminado[1] is None
    assert eliminado[2] != PSEUDO
    assert con.execute(
        "SELECT id, order_id FROM estado.caso_review WHERE id = 'k2'"
    ).fetchone() == ("k2", "2" * 32)  # outro Titular não muda
    assert con.execute(
        "SELECT count(*) FROM estado.bloqueio_contato WHERE hash_pseudo = ?",
        [hash_bloqueio(PSEUDO)],
    ).fetchone() == (1,)
    depois = con.execute(
        "SELECT opt_in FROM v_politica_contato WHERE cliente_pseudo = ?", [PSEUDO]
    ).fetchall()
    assert all(linha == (False,) for linha in depois)
    textos = r.corpo.decode() + json.dumps([e.__dict__ for e in repo.consultar()], default=str)
    assert PSEUDO not in textos


def test_seller_recebe_403_e_nada_muda(
    cliente: ClienteAsgi, con: duckdb.DuckDBPyConnection, repo: RepositorioLogEmMemoria
) -> None:
    r = cliente.post(_caminho(PSEUDO), cabecalhos=SELLER)
    assert (r.status, r.json()["codigo"]) == (403, "ACESSO_NEGADO")
    assert erros_de_esquema("erro.json", r.json()) == []
    assert _titular_no_banco(con) == 5
    (entrada,) = [e for e in repo.consultar() if e.evento == "api_erro"]
    assert entrada.detalhes["rota"] == "/v1/admin/titulares/{cliente_pseudo}/eliminacao"
    assert PSEUDO not in json.dumps([e.__dict__ for e in repo.consultar()], default=str)


def test_sem_identidade_recebe_401(cliente: ClienteAsgi, con: duckdb.DuckDBPyConnection) -> None:
    r = cliente.post(_caminho(PSEUDO))
    assert (r.status, r.json()["codigo"]) == (401, "NAO_AUTENTICADO")
    assert _titular_no_banco(con) == 5


@pytest.mark.parametrize(
    "invalido",
    ["maria", "cp1_" + "G" * 32, "cp1_" + "a" * 31, "cp1_" + "a" * 33, "CP1_" + "a" * 32],
)
def test_pseudonimo_fora_do_formato_da_400_sem_ecoar_o_valor(
    cliente: ClienteAsgi, invalido: str
) -> None:
    r = cliente.post(_caminho(invalido), cabecalhos=ADMIN)
    assert (r.status, r.json()["codigo"]) == (400, "REQUISICAO_INVALIDA")
    assert invalido not in r.corpo.decode()
    assert r.json()["detalhes"][0]["campo"] == "cliente_pseudo"


def test_autorizacao_vem_antes_da_validacao_do_pseudonimo(cliente: ClienteAsgi) -> None:
    """Seller com pseudônimo inválido ainda recebe 403, e não 400."""
    r = cliente.post(_caminho("maria"), cabecalhos=SELLER)
    assert r.status == 403


def test_sem_servico_configurado_responde_500_padronizado() -> None:
    log = LogEstruturado(RepositorioLogEmMemoria())
    app = criar_app(ambiente="demo", auth_modo="simulado", log=log)
    r = ClienteAsgi(app).post(_caminho(PSEUDO), cabecalhos=ADMIN)
    assert (r.status, r.json()["codigo"]) == (500, "ERRO_INTERNO")
    assert erros_de_esquema("erro.json", r.json()) == []


def test_a_rota_e_o_esquema_batem_com_o_contrato(cliente: ClienteAsgi) -> None:
    contrato = yaml.safe_load(CONTRATO_OPENAPI.read_text(encoding="utf-8"))
    rota = contrato["paths"]["/v1/admin/titulares/{cliente_pseudo}/eliminacao"]["post"]
    assert rota["operationId"] == "eliminar_titular"
    assert rota["x-papeis"] == ["administrador"]
    assert set(rota["responses"]) == {"200", "400", "401", "403", "429", "500"}


def test_grupo_reativacao_e_anonimizado_e_o_titular_so_do_grupo_fica_bloqueado(
    cliente: ClienteAsgi, con: duckdb.DuckDBPyConnection, repo: RepositorioLogEmMemoria
) -> None:
    """Req 47.4, 47.11, 22.6: o Titular que só aparece no Grupo_Controle (sem Opt_In, caso ou
    opt-out) é anonimizado nessa tabela e ganha o bloqueio sem identificação."""
    so_grupo = "cp1_" + "fedcba9876543210fedcba9876543210"
    inserir_grupo(con, so_grupo, date(2018, 8, 1), versao_regra="gc1")
    inserir_grupo(con, so_grupo, date(2018, 8, 20), versao_regra="gc2")
    r = cliente.post(_caminho(so_grupo), cabecalhos=ADMIN)
    assert r.status == 200
    assert r.json()["anonimizados"]["grupo_reativacao"] == 2
    assert r.json()["total"] == 2
    linhas = con.execute(
        "SELECT cliente_pseudo, versao_regra FROM estado.grupo_reativacao "
        "WHERE cliente_pseudo NOT IN (?, ?) ORDER BY versao_regra",
        [PSEUDO, OUTRO],
    ).fetchall()
    assert [v for _, v in linhas] == ["gc1", "gc2"]
    assert len({p for p, _ in linhas}) == 1 and str(linhas[0][0]).startswith("anon_")
    assert con.execute(
        "SELECT count(*) FROM estado.bloqueio_contato WHERE hash_pseudo = ?",
        [hash_bloqueio(so_grupo)],
    ).fetchone() == (1,)
    textos = r.corpo.decode() + json.dumps([e.__dict__ for e in repo.consultar()], default=str)
    assert so_grupo not in textos
