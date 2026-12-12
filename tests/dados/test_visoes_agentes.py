"""Visões particionadas por agente e repositório de leitura (Req 21.5, 21.6, 24.3, 9.3)."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from olist.dados.carga_csv import carregar
from olist.dados.pseudonimo import PADRAO
from olist.dados.repositorio import ErroAcessoVisao, FonteLeitura, RepositorioDuckDB
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from olist.dados.visoes import VISOES_POR_AGENTE
from tests.dados.csv_util import escrever_csv, origem_vazia

RAIZ = Path(__file__).resolve().parents[2]
CHAVE = b"k" * 32
COMPRA = "2018-01-10 12:00:00"

#: colunas do dataset que identificam ou localizam o cliente.
COLUNAS_CLIENTE = {
    "customer_id",
    "customer_unique_id",
    "customer_zip_code_prefix",
    "customer_city",
}


@pytest.fixture
def banco(tmp_path: Path) -> Path:
    o = origem_vazia(tmp_path)
    escrever_csv(o, "customers", "c1,u1,01000,sao paulo,RJ", "c2,u2,02000,rio,SP")
    escrever_csv(o, "sellers", "s1,01000,sp,SP")
    escrever_csv(o, "products", "p1,beleza_saude,10,20,1,100,10,10,10")
    escrever_csv(
        o,
        "orders",
        f"o1,c1,delivered,{COMPRA},,,2018-01-15 00:00:00,2018-01-20 00:00:00",
        f"o2,c2,shipped,{COMPRA},,,,2018-01-20 00:00:00",
    )
    escrever_csv(
        o,
        "order_items",
        "o1,1,p1,s1,2018-01-12 00:00:00,10.00,1.00",
        "o2,1,p1,s1,2018-01-12 00:00:00,20.00,2.00",
    )
    escrever_csv(o, "order_reviews", "r1,o1,5,,ok,2018-01-16 00:00:00,2018-01-17 00:00:00")
    destino = tmp_path / "o.duckdb"
    carregar(o, banco=destino)
    carregar_sinteticos(destino, ler_config(RAIZ / "config" / "sinteticos.yaml"), CHAVE)
    return destino


def test_cada_agente_le_suas_visoes(banco: Path) -> None:
    """Req 21.5: todas as visões declaradas existem no banco após a carga."""
    for agente, visoes in VISOES_POR_AGENTE.items():
        with RepositorioDuckDB(agente, banco) as repo:
            for visao in visoes:
                assert repo.colunas(visao), (agente, visao)


@pytest.mark.parametrize("agente", sorted(VISOES_POR_AGENTE))
def test_nenhuma_visao_expoe_identificador_de_cliente(banco: Path, agente: str) -> None:
    """Req 21.6, R-09: sem customer_id, customer_unique_id, CEP ou cidade do cliente."""
    with RepositorioDuckDB(agente, banco) as repo:
        for visao in repo.visoes:
            assert not COLUNAS_CLIENTE & set(repo.colunas(visao)), visao


def test_amigao_nao_tem_colunas_de_cliente(banco: Path) -> None:
    """Req 21.6: o Amigão também não vê cliente_pseudo nem a UF por cliente."""
    with RepositorioDuckDB("amigao", banco) as repo:
        for visao in repo.visoes:
            colunas = set(repo.colunas(visao))
            assert "cliente_pseudo" not in colunas
            assert "customer_state" not in colunas


def test_reativacao_nao_le_review_score(banco: Path) -> None:
    """Req 18.13: a Reativação não tem a nota da avaliação."""
    with RepositorioDuckDB("reativacao", banco) as repo:
        for visao in repo.visoes:
            assert "review_score" not in repo.colunas(visao)


def test_cliente_aparece_so_como_pseudonimo(banco: Path) -> None:
    """R-09: v_reviews_pedido traz cliente_pseudo no formato cp1_ e não o id original."""
    with RepositorioDuckDB("reviews_alertas", banco) as repo:
        linhas = repo.ler("v_reviews_pedido", ["order_id", "cliente_pseudo"])
    assert [r["order_id"] for r in linhas] == ["o1", "o2"]
    assert all(PADRAO.fullmatch(r["cliente_pseudo"]) for r in linhas)


def test_agente_nao_le_visao_de_outro_agente_nem_tabela_original(banco: Path) -> None:
    """Design, matriz de acesso: cada agente lê só suas visões."""
    with RepositorioDuckDB("amigao", banco) as repo:
        for proibida in ("v_reviews_pedido", "customers", "cliente_pseudonimo"):
            with pytest.raises(ErroAcessoVisao):
                repo.ler(proibida)


def test_filtros_sao_parametrizados_e_colunas_conferidas(banco: Path) -> None:
    """Valores vão como parâmetro; coluna fora do esquema é recusada."""
    with RepositorioDuckDB("amigao", banco) as repo:
        linhas = repo.ler("v_amigao_vendas", ["order_id", "price"], {"order_status": "delivered"})
        assert [r["order_id"] for r in linhas] == ["o1"]
        assert repo.ler("v_amigao_vendas", ["order_id"], {"order_id": "o1' OR '1'='1"}) == []
        with pytest.raises(ErroAcessoVisao, match="colunas fora"):
            repo.ler("v_amigao_vendas", ['order_id" FROM customers --'])
        with pytest.raises(ErroAcessoVisao, match="colunas fora"):
            repo.ler("v_amigao_vendas", filtros={"customer_id": "c1"})


def test_categoria_canonica_nas_visoes(banco: Path) -> None:
    with RepositorioDuckDB("mercado", banco) as repo:
        linhas = repo.ler("v_mercado_demanda", ["order_id", "categoria_canonica", "uf_destino"])
    assert linhas == [
        {"order_id": "o1", "categoria_canonica": "beleza_saude", "uf_destino": "RJ"},
        {"order_id": "o2", "categoria_canonica": "beleza_saude", "uf_destino": "SP"},
    ]


def test_repositorio_abre_somente_leitura(banco: Path) -> None:
    repo: FonteLeitura = RepositorioDuckDB("amigao", banco)
    assert isinstance(repo, RepositorioDuckDB)
    with pytest.raises(duckdb.Error):
        repo._con.execute("CREATE TABLE x (a INTEGER)")
    repo.close()


def test_agente_desconhecido(banco: Path) -> None:
    with pytest.raises(ErroAcessoVisao):
        RepositorioDuckDB("outro", banco)


def test_recarga_mantem_visoes_validas(banco: Path, tmp_path: Path) -> None:
    """Rodar a Carga_CSV de novo não invalida as visões já criadas."""
    carregar(tmp_path, banco=banco)
    with RepositorioDuckDB("reviews_alertas", banco) as repo:
        assert len(repo.ler("v_reviews_pedido")) == 2


def test_leitura_sem_colunas_omite_texto_livre(banco: Path) -> None:
    """M1: o texto livre da avaliação só sai quando as colunas são pedidas pelo nome."""
    texto = {"review_comment_title", "review_comment_message"}
    with RepositorioDuckDB("reviews_alertas", banco) as repo:
        linhas = repo.ler("v_reviews_avaliacao")
        assert len(linhas) == 1
        assert not texto & set(linhas[0])
        assert {"review_id", "order_id", "review_score"} <= set(linhas[0])
        explicito = repo.ler("v_reviews_avaliacao", ["review_id", "review_comment_message"])
        assert explicito == [{"review_id": "r1", "review_comment_message": "ok"}]


#: Visões que podem ligar ``order_id`` a ``cliente_pseudo`` (ADR-007, D5): o caso precisa do par.
VISOES_COM_PAR_AUTORIZADO = frozenset({"v_reviews_pedido", "v_reativacao_pedido"})


def test_order_id_com_cliente_pseudo_so_nas_visoes_autorizadas(banco: Path) -> None:
    """ADR-007, D5: o ``order_id`` mantém o valor do dataset, então o par ``order_id`` +
    ``cliente_pseudo`` só pode existir na lista fechada. Outra visão que o exponha falha aqui."""
    con = duckdb.connect(str(banco), read_only=True)
    try:
        com_par = set()
        for visoes in VISOES_POR_AGENTE.values():
            for visao in visoes:
                try:
                    colunas = {r[0] for r in con.execute(f'DESCRIBE "{visao}"').fetchall()}
                except duckdb.CatalogException:
                    continue  # v_politica_contato é TEMP VIEW e não tem order_id
                if {"order_id", "cliente_pseudo"} <= colunas:
                    com_par.add(visao)
    finally:
        con.close()
    assert com_par == VISOES_COM_PAR_AUTORIZADO


def test_nenhuma_visao_expoe_customer_id_unique_id_nem_cep(banco: Path) -> None:
    """ADR-007, D5 e M6: o cliente só aparece como ``cliente_pseudo``, nunca pelos identificadores
    do dataset nem pelo CEP, em nenhuma visão de nenhum agente."""
    con = duckdb.connect(str(banco), read_only=True)
    try:
        achadas: dict[str, list[str]] = {}
        for visoes in VISOES_POR_AGENTE.values():
            for visao in visoes:
                try:
                    colunas = [r[0] for r in con.execute(f'DESCRIBE "{visao}"').fetchall()]
                except duckdb.CatalogException:
                    continue
                ruins = [c for c in colunas if c in COLUNAS_CLIENTE or "zip" in c.lower()]
                if ruins:
                    achadas[visao] = ruins
    finally:
        con.close()
    assert achadas == {}
