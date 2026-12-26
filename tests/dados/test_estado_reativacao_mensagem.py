"""``reativacao_mensagem`` no Estado (migração 008, tarefa 20.3; Req 19.13, 22.11; R-16, R-17;
ADR-007).

O armazém grava uma linha por Card, recusa o Grupo_Controle e o Card de outro seller ou cliente,
guarda a primeira aprovação (o mês do limite mensal é o da aprovação, S3-P6) e entra na conferência
de chave da publicação (``chaves_do_estado`` e ``verificar_chave``).
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from typing import Any

import duckdb
import pytest

from olist.dados.estado import (
    ArmazemReativacaoMensagem,
    ErroChaveDivergente,
    ErroMensagemReativacao,
    chaves_do_estado,
    verificar_chave,
)
from tests.dados.estado_util import CHAVE_ID, abrir, inserir_grupo

CLIENTE = "cp1_" + "1" * 32
OUTRO = "cp1_" + "2" * 32
CONTROLE = "cp1_" + "3" * 32
AGOSTO = date(2018, 8, 21)
SETEMBRO = date(2018, 9, 2)


@pytest.fixture
def con() -> Iterator[duckdb.DuckDBPyConnection]:
    c = abrir()
    inserir_grupo(c, CONTROLE, date(2018, 8, 1))
    inserir_grupo(c, CLIENTE, date(2018, 8, 1), grupo="tratamento")
    yield c
    c.close()


def _registrar(armazem: ArmazemReativacaoMensagem, **mudanca: Any) -> None:
    linha: dict[str, Any] = {
        "card_id": "r1",
        "mensagem_id": "m1",
        "seller_id": "seller_001",
        "cliente_pseudo": CLIENTE,
        "chave_id": CHAVE_ID,
        "estado": "sugerida",
        "texto_aprovado": None,
        "aprovada_em": None,
        "data_referencia": date(2018, 8, 20),
    }
    armazem.registrar(**{**linha, **mudanca})


def test_a_primeira_aprovacao_vale_e_o_estado_acompanha_a_acao(
    con: duckdb.DuckDBPyConnection,
) -> None:
    armazem = ArmazemReativacaoMensagem(con)
    _registrar(armazem)
    _registrar(armazem, estado="aprovada", texto_aprovado="Olá.", aprovada_em=AGOSTO)
    _registrar(armazem, estado="contato_confirmado", texto_aprovado="Outro.", aprovada_em=SETEMBRO)
    linha = armazem.obter("r1")
    assert linha is not None
    assert (linha["estado"], linha["texto_aprovado"], linha["aprovada_em"]) == (
        "contato_confirmado",
        "Olá.",
        AGOSTO,
    )
    assert armazem.aprovadas_entre([CLIENTE], inicio=date(2018, 9, 1), fim=SETEMBRO) == []
    assert armazem.aprovadas_entre([CLIENTE, OUTRO], inicio=date(2018, 8, 1), fim=AGOSTO) == [
        (CLIENTE, "contato_confirmado", AGOSTO)
    ]
    assert armazem.aprovadas_entre([], inicio=date(2018, 8, 1), fim=AGOSTO) == []


@pytest.mark.parametrize(
    "mudanca",
    [{"cliente_pseudo": OUTRO}, {"seller_id": "outro_seller"}],
)
def test_card_ja_gravado_com_outro_cliente_ou_seller_e_recusado(
    con: duckdb.DuckDBPyConnection, mudanca: dict[str, str]
) -> None:
    armazem = ArmazemReativacaoMensagem(con)
    _registrar(armazem)
    with pytest.raises(ErroMensagemReativacao) as erro:
        _registrar(armazem, estado="rejeitada", **mudanca)
    assert OUTRO not in str(erro.value) and CLIENTE not in str(erro.value)
    linha = armazem.obter("r1")
    assert linha is not None and (linha["estado"], linha["cliente_pseudo"]) == ("sugerida", CLIENTE)


def test_grupo_controle_nunca_ganha_linha(con: duckdb.DuckDBPyConnection) -> None:
    armazem = ArmazemReativacaoMensagem(con)
    with pytest.raises(ErroMensagemReativacao):
        _registrar(armazem, card_id="r2", cliente_pseudo=CONTROLE)
    assert armazem.obter("r2") is None


def test_aprovada_sem_data_e_texto_longo_violam_o_check(con: duckdb.DuckDBPyConnection) -> None:
    armazem = ArmazemReativacaoMensagem(con)
    with pytest.raises(duckdb.ConstraintException):
        _registrar(armazem, estado="aprovada")
    with pytest.raises(duckdb.ConstraintException):
        _registrar(armazem, estado="aprovada", aprovada_em=AGOSTO, texto_aprovado="a" * 301)
    with pytest.raises(duckdb.ConstraintException):
        _registrar(armazem, estado="indisponivel")  # sem ação que leve a ele


def test_chave_da_mensagem_entra_na_conferencia_da_publicacao(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """ADR-007: linha gravada com outra ``PSEUDONIMO_CHAVE`` impede a publicação."""
    con.execute("DELETE FROM estado.grupo_reativacao")
    _registrar(ArmazemReativacaoMensagem(con), chave_id="fedcba987654")
    assert chaves_do_estado(con) == {"fedcba987654"}
    with pytest.raises(ErroChaveDivergente):
        verificar_chave(con, CHAVE_ID)


def test_tem_controle_por_qualquer_periodo(con: duckdb.DuckDBPyConnection) -> None:
    from olist.dados.estado import ArmazemGrupoReativacao

    grupo = ArmazemGrupoReativacao(con)
    assert grupo.tem_controle(CONTROLE) is True
    assert grupo.tem_controle(CLIENTE) is False  # só tratamento
    assert grupo.tem_controle(OUTRO) is False  # sem atribuição
    inserir_grupo(con, CLIENTE, date(2018, 8, 20), versao_regra="gc2")  # controle noutro período
    assert grupo.tem_controle(CLIENTE) is True
