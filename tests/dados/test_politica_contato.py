"""``opt_out`` e ``v_politica_contato`` (Req 21.1, 21.4, 18.5; R-08)."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import duckdb
import pytest

from olist.dados.carga_csv import carregar
from olist.dados.politica_contato import ErroOptOut, registrar_opt_out
from olist.dados.repositorio import RepositorioDuckDB
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from tests.dados.csv_util import escrever_csv, origem_vazia

RAIZ = Path(__file__).resolve().parents[2]
CHAVE = b"k" * 32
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


def _politica(banco: Path) -> dict[str, dict[str, object]]:
    with RepositorioDuckDB("reativacao", banco) as repo:
        return {str(r["cliente_pseudo"]): r for r in repo.ler("v_politica_contato")}


def _pseudos(banco: Path) -> list[str]:
    con = duckdb.connect(str(banco), read_only=True)
    try:
        linhas = con.execute("SELECT cliente_pseudo FROM sinteticos_optin ORDER BY 1").fetchall()
        return [r[0] for r in linhas]
    finally:
        con.close()


def test_politica_reune_opt_in_de_cada_cliente(banco: Path) -> None:
    """R-08, 21.3: um registro por cliente com Opt_In e validade dos Dados_Sinteticos."""
    politica = _politica(banco)
    assert sorted(politica) == _pseudos(banco)
    for r in politica.values():
        assert isinstance(r["opt_in"], bool)
        assert isinstance(r["opt_in_validade"], date)
        assert r["opt_out"] is False
        assert r["reclamacao_em_aberto"] is False


def test_opt_out_revoga_opt_in(banco: Path) -> None:
    """Req 21.4: depois do opt-out, o cliente perde o Opt_In e aparece com opt_out."""
    alvo = next(p for p, r in _politica(banco).items() if r["opt_in"])
    con = duckdb.connect(str(banco))
    try:
        registrar_opt_out(con, alvo, TS, "cliente", "seller_1")
        registrar_opt_out(con, alvo, TS, "cliente", "seller_1")  # repetido não duplica
        total = con.execute("SELECT count(*) FROM opt_out").fetchone()
    finally:
        con.close()
    assert total == (1,)
    r = _politica(banco)[alvo]
    assert (r["opt_in"], r["opt_out"]) == (False, True)


def test_reclamacao_em_aberto_vem_do_caso_review(banco: Path) -> None:
    """Req 18.5: caso aberto ou em tratamento marca reclamacao_em_aberto; fechado não."""
    a, b, c = _pseudos(banco)[:3]
    con = duckdb.connect(str(banco))
    try:
        con.executemany(
            "INSERT INTO caso_review (id, cliente_pseudo, estado) VALUES (?, ?, ?)",
            [("k1", a, "aberto"), ("k2", b, "em_tratamento"), ("k3", c, "resolvido")],
        )
    finally:
        con.close()
    politica = _politica(banco)
    assert politica[a]["reclamacao_em_aberto"] is True
    assert politica[b]["reclamacao_em_aberto"] is True
    assert politica[c]["reclamacao_em_aberto"] is False


def test_opt_out_sobrevive_a_nova_carga(banco: Path, tmp_path: Path) -> None:
    """Req 21.4: recarregar o dataset e os sintéticos não apaga o opt-out registrado."""
    alvo = _pseudos(banco)[0]
    con = duckdb.connect(str(banco))
    try:
        registrar_opt_out(con, alvo, TS, "tom_agressivo", "regra_23_1")
    finally:
        con.close()
    carregar(tmp_path, banco=banco)
    carregar_sinteticos(banco, ler_config(RAIZ / "config" / "sinteticos.yaml"), CHAVE)
    assert _politica(banco)[alvo]["opt_out"] is True


def test_visao_e_a_mesma_para_reviews_e_reativacao(banco: Path) -> None:
    """Req 21.1: política única, lida pelos dois agentes; o Amigão não a lê."""
    with RepositorioDuckDB("reviews_alertas", banco) as repo:
        reviews = repo.ler("v_politica_contato")
    with RepositorioDuckDB("reativacao", banco) as repo:
        reativacao = repo.ler("v_politica_contato")
    assert reviews == reativacao
    with RepositorioDuckDB("amigao", banco) as repo:
        assert "v_politica_contato" not in repo.visoes


@pytest.mark.parametrize(
    ("pseudo", "origem", "responsavel"),
    [
        ("u1", "cliente", "s1"),
        ("cp1_" + "0" * 32, "outro", "s1"),
        ("cp1_" + "0" * 32, "cliente", " "),
    ],
)
def test_opt_out_invalido(banco: Path, pseudo: str, origem: str, responsavel: str) -> None:
    con = duckdb.connect(str(banco))
    try:
        with pytest.raises(ErroOptOut):
            registrar_opt_out(con, pseudo, TS, origem, responsavel)  # type: ignore[arg-type]
    finally:
        con.close()
