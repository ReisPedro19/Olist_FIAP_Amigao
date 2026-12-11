"""``opt_out`` e ``v_politica_contato`` sobre o Estado da Plataforma (Req 21.1, 21.4, 18.5; R-08).

O Estado vive em ``estado/olist_estado.duckdb``, arquivo separado da Base_Carga (ADR-007). Por isso
uma nova carga não apaga o opt-out, e a versão da chave (``chave_id``) é gravada em cada linha.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import duckdb
import pytest

from olist.dados.carga_csv import carregar
from olist.dados.estado import ArmazemCasoReview, LinhaCasoReview, conectar, criar_politica_contato
from olist.dados.politica_contato import ErroOptOut, registrar_opt_out
from olist.dados.pseudonimo import chave_id
from olist.dados.repositorio import RepositorioDuckDB
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from tests.dados.csv_util import escrever_csv, origem_vazia

RAIZ = Path(__file__).resolve().parents[2]
CHAVE = b"k" * 32
OUTRA_CHAVE = b"z" * 32
CHAVE_ID = chave_id(CHAVE)
TS = datetime(2018, 10, 17, 9, 0, 0)


@pytest.fixture
def banco(tmp_path: Path) -> Path:
    o = origem_vazia(tmp_path)
    escrever_csv(o, "customers", *(f"c{i},u{i},01000,sp,SP" for i in range(10)))
    escrever_csv(o, "orders", *(f"o{i},c{i},delivered,2018-01-10 12:00:00,,,," for i in range(10)))
    destino = tmp_path / "o.duckdb"
    carregar(o, banco=destino)
    carregar_sinteticos(destino, ler_config(RAIZ / "config" / "sinteticos.yaml"), CHAVE)
    return destino


@pytest.fixture
def estado(tmp_path: Path) -> Path:
    return tmp_path / "estado" / "olist_estado.duckdb"


def _escrever(banco: Path, estado: Path) -> duckdb.DuckDBPyConnection:
    """Conexão que escreve no Estado, com a Base_Carga só para leitura."""
    estado.parent.mkdir(parents=True, exist_ok=True)
    return conectar(banco, estado, "demo")


def _politica(banco: Path, estado: Path) -> dict[str, dict[str, object]]:
    with RepositorioDuckDB("reativacao", banco, estado=estado) as repo:
        return {str(r["cliente_pseudo"]): r for r in repo.ler("v_politica_contato")}


def _pseudos(banco: Path) -> list[str]:
    con = duckdb.connect(str(banco), read_only=True)
    try:
        linhas = con.execute("SELECT cliente_pseudo FROM sinteticos_optin ORDER BY 1").fetchall()
        return [r[0] for r in linhas]
    finally:
        con.close()


def test_politica_reune_opt_in_de_cada_cliente(banco: Path, estado: Path) -> None:
    """R-08, 21.3: um registro por cliente com Opt_In e validade dos Dados_Sinteticos."""
    politica = _politica(banco, estado)
    assert sorted(politica) == _pseudos(banco)
    for r in politica.values():
        assert isinstance(r["opt_in"], bool)
        assert isinstance(r["opt_in_validade"], date)
        assert r["opt_out"] is False
        assert r["reclamacao_em_aberto"] is False


def test_opt_out_revoga_opt_in(banco: Path, estado: Path) -> None:
    """Req 21.4: depois do opt-out, o cliente perde o Opt_In e aparece com opt_out."""
    alvo = next(p for p, r in _politica(banco, estado).items() if r["opt_in"])
    con = _escrever(banco, estado)
    try:
        registrar_opt_out(con, alvo, TS, "cliente", "seller_1", CHAVE_ID)
        registrar_opt_out(con, alvo, TS, "cliente", "seller_1", CHAVE_ID)  # repetido não duplica
        total = con.execute("SELECT count(*) FROM estado.opt_out").fetchone()
    finally:
        con.close()
    assert total == (1,)
    r = _politica(banco, estado)[alvo]
    assert (r["opt_in"], r["opt_out"]) == (False, True)


def test_reclamacao_em_aberto_vem_do_caso_review(banco: Path, estado: Path) -> None:
    """Req 18.5: caso aberto ou em tratamento marca reclamacao_em_aberto; fechado não."""
    a, b, c = _pseudos(banco)[:3]
    con = _escrever(banco, estado)
    try:
        casos = ArmazemCasoReview(con)
        for id_, pseudo, situacao in (
            ("k1", a, "aberto"),
            ("k2", b, "em_tratamento"),
            ("k3", c, "resolvido"),
        ):
            casos.gravar(
                LinhaCasoReview(
                    id=id_,
                    order_id=None,
                    cliente_pseudo=pseudo,
                    chave_id=CHAVE_ID,
                    estado=situacao,
                    severidade="media",
                    status=situacao,
                    aberto_em=TS,
                    primeira_resposta_em=None,
                    modo="reativo",
                    tipo="avaliacao",
                    rascunho_versao=None,
                )
            )
    finally:
        con.close()
    politica = _politica(banco, estado)
    assert politica[a]["reclamacao_em_aberto"] is True
    assert politica[b]["reclamacao_em_aberto"] is True
    assert politica[c]["reclamacao_em_aberto"] is False


def test_opt_out_sobrevive_a_nova_carga(banco: Path, estado: Path, tmp_path: Path) -> None:
    """Req 21.4: recarregar o dataset e os sintéticos não apaga o opt-out registrado.

    O Estado é um arquivo à parte (ADR-007), então a Carga_CSV nunca o toca.
    """
    alvo = _pseudos(banco)[0]
    con = _escrever(banco, estado)
    try:
        registrar_opt_out(con, alvo, TS, "tom_agressivo", "regra_23_1", CHAVE_ID)
    finally:
        con.close()
    carregar(tmp_path, banco=banco)
    carregar_sinteticos(banco, ler_config(RAIZ / "config" / "sinteticos.yaml"), CHAVE)
    assert _politica(banco, estado)[alvo]["opt_out"] is True


def test_troca_de_chave_sem_rechaveamento_bloqueia_o_contato_de_todos(
    banco: Path, estado: Path, tmp_path: Path
) -> None:
    """ADR-007, D2: o opt-out guarda a versão da chave. Se a chave muda sem re-chaveamento, a
    visão bloqueia o contato de todos (``opt_in = false``) em vez de desfazer o opt-out."""
    alvo = _pseudos(banco)[0]
    con = _escrever(banco, estado)
    try:
        registrar_opt_out(con, alvo, TS, "cliente", "seller_1", CHAVE_ID)
    finally:
        con.close()
    assert any(r["opt_in"] for r in _politica(banco, estado).values())

    carregar_sinteticos(banco, ler_config(RAIZ / "config" / "sinteticos.yaml"), OUTRA_CHAVE)
    politica = _politica(banco, estado)
    assert politica
    assert not any(r["opt_in"] for r in politica.values())


def test_visao_e_a_mesma_para_reviews_e_reativacao(banco: Path, estado: Path) -> None:
    """Req 21.1: política única, lida pelos dois agentes; o Amigão não a lê."""
    with RepositorioDuckDB("reviews_alertas", banco, estado=estado) as repo:
        reviews = repo.ler("v_politica_contato")
    with RepositorioDuckDB("reativacao", banco, estado=estado) as repo:
        reativacao = repo.ler("v_politica_contato")
    assert reviews == reativacao
    with RepositorioDuckDB("amigao", banco, estado=estado) as repo:
        assert "v_politica_contato" not in repo.visoes


def test_sem_estado_o_contato_fica_bloqueado_em_demo(banco: Path) -> None:
    """ADR-007: sem o Estado a política falha fechada, com ``opt_in = false`` para todos."""
    con = duckdb.connect(":memory:")
    con.execute(f"ATTACH '{banco}' AS carga (READ_ONLY)")
    con.execute("USE carga")
    try:
        usou_estado = criar_politica_contato(con, "demo")
        linhas = con.execute("SELECT opt_in FROM v_politica_contato").fetchall()
    finally:
        con.close()
    assert usou_estado is False
    assert all(r[0] is False for r in linhas)


@pytest.mark.parametrize(
    ("pseudo", "origem", "responsavel", "chave"),
    [
        ("u1", "cliente", "s1", CHAVE_ID),
        ("cp1_" + "0" * 32, "outro", "s1", CHAVE_ID),
        ("cp1_" + "0" * 32, "cliente", " ", CHAVE_ID),
        ("cp1_" + "0" * 32, "cliente", "s1", "nao-e-chave"),
    ],
)
def test_opt_out_invalido(
    banco: Path, estado: Path, pseudo: str, origem: str, responsavel: str, chave: str
) -> None:
    con = _escrever(banco, estado)
    try:
        with pytest.raises(ErroOptOut):
            registrar_opt_out(con, pseudo, TS, origem, responsavel, chave)  # type: ignore[arg-type]
    finally:
        con.close()
