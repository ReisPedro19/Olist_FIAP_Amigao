"""Publicação da Vitrine (ADR-007, seção 6; tarefa 3.13; Req 21.5, 21.6, 47.11)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pytest

from olist.composicao import montar_servico_eliminacao
from olist.dados.carga_csv import carregar, impressao_digital_arquivo
from olist.dados.estado import (
    conectar,
    criar_estado,
    criar_politica_contato,
    data_referencia_da_carga,
    tem_tabela,
)
from olist.dados.pseudonimo import chave_id
from olist.dados.publicacao import (
    PROIBIDAS,
    ErroPublicacao,
    main,
    publicar,
    visoes_publicadas,
)
from olist.dados.repositorio import (
    ErroAcessoVisao,
    RepositorioDuckDB,
    conferir_banco_do_ambiente,
)
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from olist.dados.visoes import VISOES_POR_AGENTE, rota_p95
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.dados.csv_util import escrever_csv, origem_vazia

RAIZ = Path(__file__).resolve().parents[2]
CHAVE = b"k" * 32
COMPRA = "2018-01-10 12:00:00"
O1 = "a" * 32


@pytest.fixture
def base(tmp_path: Path) -> Path:
    o = origem_vazia(tmp_path)
    escrever_csv(o, "customers", "c1,u1,01000,sao paulo,RJ", "c2,u2,02000,rio,SP")
    escrever_csv(o, "sellers", "s1,01000,sp,SP")
    escrever_csv(o, "products", "p1,beleza_saude,10,20,1,100,10,10,10")
    escrever_csv(
        o,
        "orders",
        f"{O1},c1,delivered,{COMPRA},,,2018-01-15 00:00:00,2018-01-20 00:00:00",
        f"o2,c2,shipped,{COMPRA},,,,2018-01-20 00:00:00",
    )
    escrever_csv(
        o,
        "order_items",
        f"{O1},1,p1,s1,2018-01-12 00:00:00,10.00,1.00",
        "o2,1,p1,s1,2018-01-12 00:00:00,20.00,2.00",
    )
    escrever_csv(o, "order_reviews", f"r1,{O1},5,,ok,2018-01-16 00:00:00,2018-01-17 00:00:00")
    destino = tmp_path / "o.duckdb"
    carregar(o, banco=destino)
    carregar_sinteticos(destino, ler_config(RAIZ / "config" / "sinteticos.yaml"), CHAVE)
    return destino


def _tabelas(arquivo: Path) -> set[str]:
    con = duckdb.connect(str(arquivo), read_only=True)
    try:
        return {
            str(r[0])
            for r in con.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'"
            ).fetchall()
        }
    finally:
        con.close()


def test_a_vitrine_nao_tem_a_ponte_nem_as_tabelas_brutas(base: Path, tmp_path: Path) -> None:
    vitrine = tmp_path / "v.duckdb"
    publicar(base, vitrine)
    nomes = _tabelas(vitrine)
    assert not nomes & PROIBIDAS
    assert {"cliente_pseudonimo", "customers", "orders", "order_items", "order_reviews"}.isdisjoint(
        nomes
    )
    # a Base_Carga segue com a ponte: a publicação não a altera
    assert "cliente_pseudonimo" in _tabelas(base)


def test_a_vitrine_tem_as_visoes_os_sinteticos_e_o_apoio(base: Path, tmp_path: Path) -> None:
    vitrine = tmp_path / "v.duckdb"
    publicar(base, vitrine)
    nomes = _tabelas(vitrine)
    assert set(visoes_publicadas()) <= nomes
    assert {"rota_pedido", "categoria_canonica", "carga_meta", "sinteticos_optin"} <= nomes
    # v_politica_contato é TEMP VIEW por conexão: não entra no arquivo
    assert "v_politica_contato" not in nomes


def test_nenhuma_coluna_da_vitrine_identifica_o_cliente(base: Path, tmp_path: Path) -> None:
    vitrine = tmp_path / "v.duckdb"
    publicar(base, vitrine)
    con = duckdb.connect(str(vitrine), read_only=True)
    try:
        colunas = {
            str(r[0])
            for r in con.execute("SELECT column_name FROM information_schema.columns").fetchall()
        }
    finally:
        con.close()
    assert colunas.isdisjoint(
        {"customer_id", "customer_unique_id", "customer_zip_code_prefix", "customer_city"}
    )


def test_carga_meta_traz_carga_id_data_referencia_e_chave_id(base: Path, tmp_path: Path) -> None:
    vitrine = tmp_path / "v.duckdb"
    carga_id = publicar(base, vitrine)
    con = duckdb.connect(str(vitrine), read_only=True)
    try:
        linhas = con.execute(
            "SELECT carga_id, CAST(data_referencia AS VARCHAR), chave_id FROM carga_meta"
        ).fetchall()
    finally:
        con.close()
    assert linhas == [(carga_id, "2018-01-10", chave_id(CHAVE))]
    assert carga_id == impressao_digital_arquivo(base)


def test_a_vitrine_abre_somente_leitura_e_escrever_falha(base: Path, tmp_path: Path) -> None:
    vitrine = tmp_path / "v.duckdb"
    publicar(base, vitrine)
    con = duckdb.connect(str(vitrine), read_only=True)
    try:
        with pytest.raises(duckdb.Error):
            con.execute("DELETE FROM carga_meta")
        with pytest.raises(duckdb.Error):
            con.execute("CREATE TABLE intruso (x INTEGER)")
    finally:
        con.close()


def test_publicacao_e_deterministica_com_a_mesma_chave(base: Path, tmp_path: Path) -> None:
    a = publicar(base, tmp_path / "a.duckdb")
    b = publicar(base, tmp_path / "b.duckdb")
    assert a == b


def test_visoes_e_macro_da_vitrine_dao_o_mesmo_resultado_da_base(
    base: Path, tmp_path: Path
) -> None:
    vitrine = tmp_path / "v.duckdb"
    publicar(base, vitrine)
    con_base = duckdb.connect(str(base), read_only=True)
    con_vit = duckdb.connect(str(vitrine), read_only=True)
    try:
        for visao in visoes_publicadas():
            sql = f'SELECT * FROM "{visao}" ORDER BY ALL'
            assert con_vit.execute(sql).fetchall() == con_base.execute(sql).fetchall(), visao
        ref = con_base.execute("SELECT data_referencia FROM qualidade_carga").fetchone()
        assert ref is not None
        da_vitrine = rota_p95(con_vit, ref[0], 1)
        assert da_vitrine
        assert da_vitrine == rota_p95(con_base, ref[0], 1)
    finally:
        con_base.close()
        con_vit.close()


def test_toda_visao_de_agente_exceto_a_politica_esta_na_vitrine() -> None:
    todas = {v for vs in VISOES_POR_AGENTE.values() for v in vs}
    assert set(visoes_publicadas()) == todas - {"v_politica_contato"}


def _estado_com_opt_out(tmp_path: Path, chave: str) -> Path:
    arquivo = tmp_path / "estado" / "olist_estado.duckdb"
    criar_estado(arquivo)
    con = duckdb.connect(str(arquivo))
    try:
        con.execute(
            "INSERT INTO opt_out VALUES (?, ?, TIMESTAMP '2018-01-01 00:00:00', 'cliente', 's1')",
            ["cp1_" + "0" * 32, chave],
        )
    finally:
        con.close()
    return arquivo


def test_publicacao_recusa_estado_de_outra_chave_e_mantem_a_vitrine_anterior(
    base: Path, tmp_path: Path
) -> None:
    vitrine = tmp_path / "v.duckdb"
    publicar(base, vitrine)
    antes = vitrine.read_bytes()
    estado = _estado_com_opt_out(tmp_path, chave_id(b"outra-chave" * 3))
    with pytest.raises(ErroPublicacao, match="outra PSEUDONIMO_CHAVE"):
        publicar(base, vitrine, estado)
    assert vitrine.read_bytes() == antes
    assert not vitrine.with_name(vitrine.name + ".tmp").exists()


def test_publicacao_aceita_estado_da_mesma_chave(base: Path, tmp_path: Path) -> None:
    estado = _estado_com_opt_out(tmp_path, chave_id(CHAVE))
    publicar(base, tmp_path / "v.duckdb", estado)
    assert (tmp_path / "v.duckdb").exists()


def test_publicacao_sem_pseudonimo_meta_e_recusada(base: Path, tmp_path: Path) -> None:
    con = duckdb.connect(str(base))
    con.execute("DROP TABLE pseudonimo_meta")
    con.close()
    with pytest.raises(ErroPublicacao, match="pseudonimo_meta"):
        publicar(base, tmp_path / "v.duckdb")
    assert not (tmp_path / "v.duckdb").exists()


def test_cli_recusa_com_codigo_1_e_publica_com_0(
    base: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    saida = tmp_path / "v.duckdb"
    estado = _estado_com_opt_out(tmp_path, chave_id(b"outra-chave" * 3))
    args = ["--base", str(base), "--saida", str(saida)]
    assert main([*args, "--estado", str(estado)]) == 1
    assert "Publicação recusada" in capsys.readouterr().err
    assert not saida.exists()
    assert main([*args, "--estado", str(tmp_path / "nao_existe.duckdb")]) == 0
    assert saida.exists()


# ------------------------------------------------- repositório sobre a Vitrine (ADR-007, seção 6)
def test_repositorio_da_vitrine_devolve_as_mesmas_linhas_da_base(
    base: Path, tmp_path: Path
) -> None:
    vitrine = tmp_path / "v.duckdb"
    publicar(base, vitrine)
    filtros = {
        "v_amigao_vendas": {"order_status": "delivered"},
        "v_reviews_pedido": {"order_id": O1},
    }
    for agente, visoes in VISOES_POR_AGENTE.items():
        with (
            RepositorioDuckDB(agente, base) as da_base,
            RepositorioDuckDB(agente, vitrine, vitrine=True) as da_vitrine,
        ):
            for visao in visoes:
                for f in (None, filtros.get(visao)):
                    assert da_vitrine.ler(visao, filtros=f) == da_base.ler(visao, filtros=f), visao
                assert da_vitrine.colunas(visao) == da_base.colunas(visao), visao


def test_repositorio_da_vitrine_nao_escreve_e_nao_ve_a_ponte(base: Path, tmp_path: Path) -> None:
    vitrine = tmp_path / "v.duckdb"
    publicar(base, vitrine)
    with RepositorioDuckDB("amigao", vitrine, vitrine=True) as repo:
        with pytest.raises(duckdb.Error):
            repo._con.execute("CREATE TABLE intruso (x INTEGER)")
        with pytest.raises(duckdb.Error):
            repo._con.execute("DELETE FROM carga_meta")
        for tabela in ("cliente_pseudonimo", "customers", "orders", "carga_meta"):
            with pytest.raises(ErroAcessoVisao):
                repo.ler(tabela)


def test_vitrine_true_recusa_a_base_carga_e_conexao(base: Path, tmp_path: Path) -> None:
    with pytest.raises(ErroAcessoVisao, match="não é a Vitrine"):
        RepositorioDuckDB("amigao", base, vitrine=True)
    con = duckdb.connect(":memory:")
    try:
        with pytest.raises(ErroAcessoVisao, match="caminho da Vitrine"):
            RepositorioDuckDB("amigao", con, vitrine=True)
    finally:
        con.close()


def test_politica_de_contato_sobre_a_vitrine_com_o_estado(base: Path, tmp_path: Path) -> None:
    vitrine = tmp_path / "v.duckdb"
    estado = _estado_com_opt_out(tmp_path, chave_id(CHAVE))
    publicar(base, vitrine, estado)
    pseudo = "cp1_" + "0" * 32
    with RepositorioDuckDB("reativacao", vitrine, estado=estado, vitrine=True) as repo:
        politica = {r["cliente_pseudo"]: r for r in repo.ler("v_politica_contato")}
    with RepositorioDuckDB("reativacao", base, estado=estado) as repo:
        assert repo.ler("v_politica_contato") == [politica[k] for k in sorted(politica)]
    assert politica
    opt_in = {r["cliente_pseudo"] for r in politica.values() if r["opt_in"]}
    assert opt_in, "o fixture deveria ter ao menos um cliente com Opt_In"
    alvo = sorted(opt_in)[0]
    con = duckdb.connect(str(estado))
    try:
        con.execute(
            "INSERT INTO opt_out VALUES (?, ?, TIMESTAMP '2018-01-02 00:00:00', 'cliente', 's1')",
            [alvo, chave_id(CHAVE)],
        )
    finally:
        con.close()
    with RepositorioDuckDB("reativacao", vitrine, estado=estado, vitrine=True) as repo:
        depois = {r["cliente_pseudo"]: r for r in repo.ler("v_politica_contato")}
    assert (depois[alvo]["opt_in"], depois[alvo]["opt_out"]) == (False, True)
    assert pseudo not in politica or politica[pseudo]["opt_in"] is False


def test_politica_sobre_a_vitrine_com_estado_vazio_segue_os_sinteticos(
    base: Path, tmp_path: Path
) -> None:
    """Em demo, sem arquivo de Estado, nasce um Estado vazio em memória (ADR-007, seção 2).
    Estado vazio não tem opt-out: a política vem dos Dados_Sinteticos, como na Base_Carga."""
    vitrine = tmp_path / "v.duckdb"
    publicar(base, vitrine)
    with RepositorioDuckDB("reativacao", vitrine, vitrine=True) as repo:
        linhas = repo.ler("v_politica_contato")
    assert linhas
    assert any(r["opt_in"] is True for r in linhas)
    assert all(r["opt_out"] is False for r in linhas)


def test_politica_sobre_a_vitrine_sem_o_catalogo_do_estado_bloqueia_todos(
    base: Path, tmp_path: Path
) -> None:
    """Falha fechada (ADR-007, seção 4): se a conexão nem tem o catálogo do Estado, a variante
    sem Estado vale e ``opt_in = false`` para todos."""
    vitrine = tmp_path / "v.duckdb"
    publicar(base, vitrine)
    con = duckdb.connect(str(vitrine), read_only=True)
    try:
        usou_estado = criar_politica_contato(con, "demo")
        linhas = con.execute("SELECT opt_in FROM v_politica_contato").fetchall()
    finally:
        con.close()
    assert usou_estado is False
    assert linhas
    assert all(r[0] is False for r in linhas)


#: Relógio fixo do log (a DoD proíbe a data atual nos testes).
INSTANTE = datetime(2018, 9, 1, 12, 0, tzinfo=UTC)


def test_data_referencia_e_lida_da_vitrine(base: Path, tmp_path: Path) -> None:
    """A Vitrine não tem ``qualidade_carga``: a Data_Referencia vem de ``carga_meta``. Sem isso, a
    eliminação de Titular sobre a Vitrine (caminho de produção) falhava com 500 (Req 47.4)."""
    vitrine = tmp_path / "v.duckdb"
    publicar(base, vitrine)
    con_base = duckdb.connect(str(base), read_only=True)
    con_vitrine = duckdb.connect(str(vitrine), read_only=True)
    try:
        assert not tem_tabela(con_vitrine, "qualidade_carga")
        esperada = data_referencia_da_carga(con_base)
        assert esperada is not None
        assert data_referencia_da_carga(con_vitrine) == esperada
    finally:
        con_base.close()
        con_vitrine.close()


def test_eliminacao_sobre_a_vitrine_acha_a_data_referencia(base: Path, tmp_path: Path) -> None:
    """O serviço de eliminação montado sobre a Vitrine com o Estado não levanta ``ErroEstado``."""
    vitrine = tmp_path / "v.duckdb"
    publicar(base, vitrine)
    estado = tmp_path / "estado" / "olist_estado.duckdb"
    estado.parent.mkdir(parents=True)
    con = conectar(vitrine, estado, "demo")
    try:
        repo_log = RepositorioLogEmMemoria()
        servico = montar_servico_eliminacao(
            con,
            registro=LogEstruturado(repo_log, relogio=lambda: INSTANTE),
            repositorio_log=repo_log,
        )
        resultado = servico(cliente_pseudo="cp1_" + "a" * 32, ator="admin-demo", correlacao="c-1")
    finally:
        con.close()
    assert resultado.total == 0


@pytest.mark.parametrize("ambiente", ["piloto", "expansao"])
def test_fora_de_demo_a_api_recusa_a_base_carga(base: Path, ambiente: str) -> None:
    """ADR-007, seções 1 e 5: a Base_Carga tem a ponte cliente ↔ pseudônimo e não pode servir a
    API em piloto nem em expansão."""
    con = duckdb.connect(str(base), read_only=True)
    try:
        with pytest.raises(ErroAcessoVisao):
            conferir_banco_do_ambiente(con, ambiente, com_banco=True)
        with pytest.raises(ErroAcessoVisao):
            conferir_banco_do_ambiente(con, ambiente, com_banco=False)
        conferir_banco_do_ambiente(con, "demo", com_banco=True)  # desenvolvimento segue aceito
    finally:
        con.close()


def test_fora_de_demo_a_api_aceita_a_vitrine(base: Path, tmp_path: Path) -> None:
    vitrine = tmp_path / "v.duckdb"
    publicar(base, vitrine)
    con = duckdb.connect(str(vitrine), read_only=True)
    try:
        conferir_banco_do_ambiente(con, "piloto", com_banco=True)
    finally:
        con.close()
