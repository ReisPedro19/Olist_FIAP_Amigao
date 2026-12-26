"""Estado da Plataforma: migrações, armazéns e subida por ambiente (tarefa 3.12; ADR-006, ADR-007).

Sem rede, sem credenciais e sem data atual: os horários são fixos.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pytest

from olist.dados.estado import (
    ALIAS_ESTADO,
    ArmazemBloqueio,
    ArmazemCasoReview,
    ArmazemConfigVersao,
    ArmazemOptOut,
    ErroChaveDivergente,
    ErroEstado,
    ErroEstadoAusente,
    ErroRegistroD9,
    LinhaCasoReview,
    LinhaConfigVersao,
    anexar_estado,
    arquivo_do_estado,
    conectar,
    conferir_migracoes,
    criar_estado,
    migracoes_aplicadas,
    migracoes_disponiveis,
    migrar,
    pasta_do_ambiente,
    preparar_estado,
    verificar_chave,
)
from olist.dados.pseudonimo import ErroChavePseudonimo, chave_id, pseudonimo
from olist.nucleo.configuracao.versoes import (
    ArmazemLinhas,
    RepositorioVersoesSql,
    ServicoVersoes,
    VersaoConfiguracao,
)

PSEUDO = "cp1_" + "9f2c4b7a1d3e5f60a8b9c0d1e2f30415"
ORDER = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
CHAVE_ID = "0123456789ab"
OUTRA_CHAVE_ID = "ba9876543210"
TS = datetime(2018, 10, 17, 9, 0, tzinfo=UTC)


@pytest.fixture
def con() -> Iterator[duckdb.DuckDBPyConnection]:
    c = duckdb.connect(":memory:")
    preparar_estado(c, None, "demo")
    yield c
    c.close()


def _caso(**campos: object) -> LinhaCasoReview:
    base: dict[str, object] = {
        "id": "caso-1",
        "order_id": ORDER,
        "cliente_pseudo": PSEUDO,
        "chave_id": CHAVE_ID,
        "estado": "aberto",
        "severidade": "media",
        "status": "aberto",
        "aberto_em": datetime(2018, 8, 1, 10, 0),
        "primeira_resposta_em": None,
        "modo": "reativo",
        "tipo": "avaliacao",
        "rascunho_versao": None,
    }
    return LinhaCasoReview(**{**base, **campos})  # type: ignore[arg-type]


# -------------------------------------------------------------------------- migrações
def test_migracoes_sao_idempotentes_e_registradas(con: duckdb.DuckDBPyConnection) -> None:
    """ADR-007, teste 5: ``estado_migracao`` traz o que rodou, e rodar de novo não muda nada."""
    esperadas = [(v, n) for v, n, _ in migracoes_disponiveis()]
    assert esperadas[0] == (1, "estado_inicial")
    assert migracoes_aplicadas(con) == esperadas
    assert migrar(con) == []
    assert migracoes_aplicadas(con) == esperadas
    conferir_migracoes(con)
    tabelas = {
        r[0]
        for r in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_catalog = ?",
            [ALIAS_ESTADO],
        ).fetchall()
    }
    assert {"estado_migracao", "opt_out", "bloqueio_contato", "caso_review", "config_versao"} <= (
        tabelas
    )


def test_migrar_nao_muda_o_catalogo_padrao(con: duckdb.DuckDBPyConnection) -> None:
    linha = con.execute("SELECT current_database()").fetchone()
    assert linha == ("memory",)


def test_migrar_sem_estado_anexado_falha() -> None:
    c = duckdb.connect(":memory:")
    try:
        with pytest.raises(ErroEstado):
            migrar(c)
    finally:
        c.close()


def test_migracao_com_erro_nao_deixa_registro(tmp_path: Path) -> None:
    pasta = tmp_path / "m"
    pasta.mkdir()
    (pasta / "001_ok.sql").write_text(
        "CREATE TABLE estado_migracao (versao INTEGER PRIMARY KEY, "
        "nome VARCHAR NOT NULL); CREATE TABLE a (x INTEGER);"
    )
    (pasta / "002_quebrada.sql").write_text("CREATE TABLE b (x INTEGER); SELECT * FROM nao_existe;")
    c = duckdb.connect(":memory:")
    try:
        anexar_estado(c, None, criar=True)
        with pytest.raises(duckdb.Error):
            migrar(c, pasta)
        assert migracoes_aplicadas(c) == [(1, "ok")]
        existe_b = c.execute(
            "SELECT count(*) FROM information_schema.tables WHERE table_name = 'b'"
        ).fetchone()
        assert existe_b == (0,)  # a migração 002 foi desfeita inteira
    finally:
        c.close()


def test_nome_de_migracao_fora_do_padrao_e_recusado(tmp_path: Path) -> None:
    (tmp_path / "1_sem_zeros.sql").write_text("SELECT 1;")
    with pytest.raises(ErroEstado):
        migracoes_disponiveis(tmp_path)


def test_ddl_so_existe_nas_migracoes() -> None:
    """ADR-006: o DDL das tabelas de estado fica só em ``migracoes/`` (e a Carga não o cria)."""
    dados = Path(__file__).resolve().parents[2] / "src" / "olist" / "dados"
    ddl = re.compile(r"\bCREATE\s+TABLE\b", re.IGNORECASE)
    tabelas = ("opt_out", "bloqueio_contato", "caso_review", "config_versao")
    for arquivo in [*dados.glob("*.py"), *dados.glob("sql/*.sql")]:
        texto = arquivo.read_text(encoding="utf-8")
        for m in ddl.finditer(texto):
            resto = texto[m.end() : m.end() + 80]
            assert not any(t in resto for t in tabelas), (
                f"DDL de estado fora das migrações: {arquivo}"
            )


# ------------------------------------------------------------------------------ CHECKs
@pytest.mark.parametrize("pseudo", ["9f2c4b7a1d3e5f60a8b9c0d1e2f30415", "cp1_curto", "u123"])
def test_check_recusa_pseudonimo_sem_prefixo_ou_malformado(
    con: duckdb.DuckDBPyConnection, pseudo: str
) -> None:
    """ADR-007, teste 6: 32 hex sem o prefixo ``cp1_`` não entra no Estado."""
    with pytest.raises(duckdb.ConstraintException):
        ArmazemOptOut(con).registrar(
            cliente_pseudo=pseudo, chave_id=CHAVE_ID, ts=TS, origem="cliente", responsavel="s1"
        )
    with pytest.raises(duckdb.ConstraintException):
        ArmazemCasoReview(con).gravar(_caso(cliente_pseudo=pseudo))


def test_check_aceita_o_descartavel_da_eliminacao(con: duckdb.DuckDBPyConnection) -> None:
    ArmazemOptOut(con).registrar(
        cliente_pseudo="anon_" + "0" * 32,
        chave_id=CHAVE_ID,
        ts=TS,
        origem="cliente",
        responsavel="s1",
    )
    assert ArmazemOptOut(con).contar() == 1


@pytest.mark.parametrize("order_id", ["o1", "A1B2C3D4E5F60718293A4B5C6D7E8F90", ORDER + "0", ""])
def test_check_recusa_order_id_que_nao_tem_32_hex(
    con: duckdb.DuckDBPyConnection, order_id: str
) -> None:
    with pytest.raises(duckdb.ConstraintException):
        ArmazemCasoReview(con).gravar(_caso(order_id=order_id))


def test_order_id_nulo_e_aceito_e_o_valor_do_dataset_volta_igual(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """ADR-007, D5: ``order_id`` do dataset sem derivação, anulável para a eliminação."""
    armazem = ArmazemCasoReview(con)
    armazem.gravar(_caso(id="a", order_id=ORDER))
    armazem.gravar(_caso(id="b", order_id=None))
    a, b = armazem.obter("a"), armazem.obter("b")
    assert a is not None and a.order_id == ORDER
    assert b is not None and b.order_id is None
    assert armazem.obter("nao_existe") is None


def test_chave_id_e_obrigatorio_e_tem_12_hex(con: duckdb.DuckDBPyConnection) -> None:
    for ruim in ("", "XYZ", "0123456789a", "0123456789abc"):
        with pytest.raises(duckdb.ConstraintException):
            ArmazemBloqueio(con).bloquear(hash_pseudo="h" + ruim, chave_id=ruim)


@pytest.mark.parametrize(
    "campos",
    [
        {"estado": "fechado"},
        {"modo": "outro"},
        {"tipo": "x"},
        {"status": "?"},
        {"severidade": "leve"},
    ],
)
def test_check_dos_enums_do_caso(con: duckdb.DuckDBPyConnection, campos: dict[str, str]) -> None:
    with pytest.raises(duckdb.ConstraintException):
        ArmazemCasoReview(con).gravar(_caso(**campos))


# ------------------------------------------------------------------------------ armazéns
def test_opt_out_repetido_nao_duplica_e_grava_chave_id(con: duckdb.DuckDBPyConnection) -> None:
    armazem = ArmazemOptOut(con)
    for _ in range(2):
        armazem.registrar(
            cliente_pseudo=PSEUDO, chave_id=CHAVE_ID, ts=TS, origem="cliente", responsavel="s1"
        )
    assert armazem.contar() == 1
    linha = con.execute(f"SELECT chave_id, ts FROM {ALIAS_ESTADO}.opt_out").fetchone()
    assert linha == (CHAVE_ID, datetime(2018, 10, 17, 9, 0))


def test_origem_e_responsavel_invalidos_sao_recusados(con: duckdb.DuckDBPyConnection) -> None:
    armazem = ArmazemOptOut(con)
    with pytest.raises(duckdb.ConstraintException):
        armazem.registrar(
            cliente_pseudo=PSEUDO, chave_id=CHAVE_ID, ts=TS, origem="outra", responsavel="s1"
        )
    with pytest.raises(duckdb.ConstraintException):
        armazem.registrar(
            cliente_pseudo=PSEUDO, chave_id=CHAVE_ID, ts=TS, origem="cliente", responsavel="  "
        )


def _versao(agente: str, versao: int, rollback: int | None = None) -> LinhaConfigVersao:
    return LinhaConfigVersao(agente, versao, TS, "admin-demo", '{"a":1}', "f" * 64, rollback)


def test_config_versao_grava_lê_e_mantem_cache(con: duckdb.DuckDBPyConnection) -> None:
    armazem = ArmazemConfigVersao(con)
    assert armazem.listar() == []
    armazem.gravar([_versao("global", 1), _versao("amigao", 1)])
    armazem.gravar([_versao("global", 2, rollback=1)])
    outro = ArmazemConfigVersao(con)  # leitura do banco, sem o cache do primeiro
    assert [(x.agente_id, x.versao) for x in outro.listar()] == [
        ("amigao", 1),
        ("global", 1),
        ("global", 2),
    ]
    ultimo = outro.listar()[-1]
    assert ultimo.origem_rollback == 1
    assert ultimo.ts == TS  # volta com fuso UTC
    assert armazem.listar() == [_versao("global", 1), _versao("amigao", 1), _versao("global", 2, 1)]


def test_armazem_satisfaz_o_protocol_do_nucleo_e_faz_ida_e_volta(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """ADR-006: o armazém real atende ao ``ArmazemLinhas`` por estrutura e não perde nada."""
    armazem: ArmazemLinhas = ArmazemConfigVersao(con)  # o mypy confere a estrutura
    repo = RepositorioVersoesSql(armazem)
    v1 = VersaoConfiguracao.criar("global", 1, TS, "ana", {"a": "ç", "b": [1, 2]})
    v2 = VersaoConfiguracao.criar("global", 2, TS, "bia", {"a": "x"}, origem_rollback=1)
    repo.gravar([v1])
    repo.gravar([v2])
    assert repo.listar() == (v1, v2)
    do_banco = RepositorioVersoesSql(ArmazemConfigVersao(con)).listar()  # sem o cache
    assert do_banco == (v1, v2)
    assert do_banco[1].origem_rollback == 1 and do_banco[0].origem_rollback is None
    assert do_banco[0].conteudo == {"a": "ç", "b": [1, 2]}


def test_servico_de_versoes_sobre_o_armazem_duckdb(con: duckdb.DuckDBPyConnection) -> None:
    from tests.nucleo.configuracao.conftest import conjunto_basico

    def relogio() -> datetime:
        return TS

    servico = ServicoVersoes(RepositorioVersoesSql(ArmazemConfigVersao(con)), relogio)
    conjunto = conjunto_basico(amigao={"agente": "amigao", "tipo": "agente"})
    assert servico.registrar_inicial(conjunto, "carga") == 1
    novo = {"agente": "amigao", "tipo": "agente", "habilitado": False}
    servico.aplicar("amigao", novo, "ana")
    servico.reverter("amigao", 1, "ana")
    reaberto = ServicoVersoes(RepositorioVersoesSql(ArmazemConfigVersao(con)), relogio)
    assert reaberto.versao_atual() == 3
    assert reaberto.versao_do_item("amigao", 3).origem_rollback == 1
    assert reaberto.conjunto_em() == conjunto


def test_config_versao_e_tudo_ou_nada(con: duckdb.DuckDBPyConnection) -> None:
    """ADR-006: uma linha repetida desfaz o lote inteiro e o cache não muda."""
    armazem = ArmazemConfigVersao(con)
    armazem.gravar([_versao("global", 1)])
    with pytest.raises(duckdb.ConstraintException):
        armazem.gravar([_versao("amigao", 1), _versao("global", 1)])
    assert [(x.agente_id, x.versao) for x in ArmazemConfigVersao(con).listar()] == [("global", 1)]
    assert len(armazem.listar()) == 1


def test_config_versao_converte_fuso_para_utc(con: duckdb.DuckDBPyConnection) -> None:
    from datetime import timedelta, timezone

    brasilia = timezone(timedelta(hours=-3))
    linha = _versao("global", 1)._replace(ts=datetime(2018, 10, 17, 6, 0, tzinfo=brasilia))
    ArmazemConfigVersao(con).gravar([linha])
    (lida,) = ArmazemConfigVersao(con).listar()
    assert lida.ts == TS


def test_sql_do_armazem_e_parametrizado(con: duckdb.DuckDBPyConnection) -> None:
    """Valor com aspas e SQL dentro vai como dado, nunca como comando."""
    linha = _versao("global'); DROP TABLE estado.opt_out; --", 1)
    ArmazemConfigVersao(con).gravar([linha])
    assert ArmazemOptOut(con).contar() == 0
    assert ArmazemConfigVersao(con).listar()[0].agente_id == linha.agente_id


# --------------------------------------------------------------------------- ambientes
def test_demo_cria_o_arquivo_com_aviso(tmp_path: Path) -> None:
    arquivo = arquivo_do_estado(tmp_path / "estado")
    avisos: list[str] = []
    c = duckdb.connect(":memory:")
    try:
        preparar_estado(c, arquivo, "sandbox", avisar=avisos.append)
        assert arquivo.is_file()
        assert len(avisos) == 1 and PSEUDO not in avisos[0]
    finally:
        c.close()
    c = duckdb.connect(":memory:")
    try:
        preparar_estado(c, arquivo, "sandbox", avisar=avisos.append)  # já existe: sem novo aviso
        assert len(avisos) == 1
    finally:
        c.close()


@pytest.mark.parametrize("ambiente", ["piloto", "expansao", "producao"])
def test_piloto_e_expansao_nao_sobem_sem_o_arquivo(tmp_path: Path, ambiente: str) -> None:
    """ADR-007, teste 4 (subida): sem o Estado o processo não sobe e nada é criado."""
    lgpd = tmp_path / "lgpd.md"
    lgpd.write_text("Registro D9: ata de 2027-01-10\n", encoding="utf-8")
    arquivo = arquivo_do_estado(tmp_path / "estado")
    c = duckdb.connect(":memory:")
    try:
        with pytest.raises(ErroEstadoAusente):
            preparar_estado(c, arquivo, ambiente, lgpd_md=lgpd)
    finally:
        c.close()
    assert not arquivo.exists()
    assert not arquivo.parent.exists()


@pytest.mark.parametrize("ambiente", ["piloto", "expansao"])
def test_piloto_e_expansao_exigem_o_registro_da_decisao_d9(tmp_path: Path, ambiente: str) -> None:
    """ADR-007, teste 9: o gatilho 1 da D5 não passa despercebido."""
    arquivo = arquivo_do_estado(tmp_path / "estado")
    criar_estado(arquivo)
    ausente = tmp_path / "nao_existe.md"
    sem_registro = tmp_path / "lgpd.md"
    sem_registro.write_text("D9 em aberto\nRegistro D9:\n", encoding="utf-8")
    for lgpd in (None, ausente, sem_registro):
        c = duckdb.connect(":memory:")
        try:
            with pytest.raises(ErroRegistroD9):
                preparar_estado(c, arquivo, ambiente, lgpd_md=lgpd)
        finally:
            c.close()
    sem_registro.write_text("- **Registro D9**: ata de 2027-01-10\n", encoding="utf-8")
    c = duckdb.connect(":memory:")
    try:
        preparar_estado(c, arquivo, ambiente, lgpd_md=sem_registro)  # com registro, sobe
        conferir_migracoes(c)
    finally:
        c.close()


def test_o_lgpd_do_repositorio_ainda_nao_registra_a_d9() -> None:
    """Enquanto o ``seguranca-lgpd`` não registrar a D9, piloto e expansão não sobem."""
    from olist.dados.estado import registro_d9_existe

    lgpd = Path(__file__).resolve().parents[2] / "docs" / "governanca" / "lgpd.md"
    assert lgpd.is_file()
    assert registro_d9_existe(lgpd) is False


def test_estado_em_memoria_so_vale_em_demo_e_sandbox() -> None:
    c = duckdb.connect(":memory:")
    try:
        with pytest.raises(ErroEstadoAusente):
            preparar_estado(c, None, "piloto")
    finally:
        c.close()


def test_criar_estado_e_migra(tmp_path: Path) -> None:
    arquivo = arquivo_do_estado(tmp_path / "x" / "estado")
    aplicadas = criar_estado(arquivo)
    assert aplicadas == [v for v, _, _ in migracoes_disponiveis()]
    assert criar_estado(arquivo) == []  # repetir não faz nada


def test_conectar_compartilha_uma_instancia_com_o_banco_somente_leitura(tmp_path: Path) -> None:
    banco = tmp_path / "o.duckdb"
    base = duckdb.connect(str(banco))
    base.execute("CREATE TABLE t (x INTEGER)")
    base.close()
    c = conectar(banco, arquivo_do_estado(tmp_path / "estado"), "demo")
    try:
        with pytest.raises(duckdb.Error):
            c.execute("CREATE TABLE no_principal (x INTEGER)")  # o catálogo principal é leitura
        ArmazemOptOut(c).registrar(
            cliente_pseudo=PSEUDO, chave_id=CHAVE_ID, ts=TS, origem="cliente", responsavel="s1"
        )
        assert ArmazemOptOut(c).contar() == 1
    finally:
        c.close()


def test_conectar_sem_arquivo_de_estado_mostra_a_carga_a_todo_cursor(tmp_path: Path) -> None:
    """Defeito achado na 18.11: sem arquivo de Estado, o ``USE carga`` valia só para a conexão,
    e um ``cursor()`` novo voltava ao catálogo em memória. O espelho da carga resolve tabela,
    visão, visão em esquema próprio e macro (de tabela e escalar) em todo cursor, e a carga
    continua sem aceitar escrita."""
    banco = tmp_path / "o.duckdb"
    base = duckdb.connect(str(banco))
    base.execute(
        "CREATE TABLE t (x INTEGER); INSERT INTO t VALUES (1), (2); "
        "CREATE VIEW v_t AS SELECT x * 10 AS y FROM t; "
        'CREATE SCHEMA extra; CREATE VIEW extra."v com aspas""" AS SELECT 7 AS z; '
        "CREATE MACRO m_tabela(a) AS TABLE SELECT x + a AS s FROM t; "
        "CREATE MACRO m_escalar(a, b) AS a * b"
    )
    base.close()
    c = conectar(banco, None, "demo")
    try:
        cursor = c.cursor()
        try:
            assert cursor.execute("SELECT sum(x) FROM t").fetchall() == [(3,)]
            assert cursor.execute("SELECT sum(y) FROM v_t").fetchall() == [(30,)]
            assert cursor.execute('SELECT z FROM extra."v com aspas"""').fetchall() == [(7,)]
            assert cursor.execute("SELECT sum(s) FROM m_tabela(5)").fetchall() == [(13,)]
            assert cursor.execute("SELECT m_escalar(3, 4)").fetchall() == [(12,)]
            assert cursor.execute("SELECT count(*) FROM estado.estado_migracao").fetchone()
            with pytest.raises(duckdb.Error):
                cursor.execute("INSERT INTO t VALUES (3)")  # a carga continua somente leitura
            with pytest.raises(duckdb.Error):
                cursor.execute("INSERT INTO carga.t VALUES (3)")
        finally:
            cursor.close()
        assert c.execute("SELECT current_database()").fetchall() == [("carga",)]
        assert c.execute("SELECT sum(y) FROM v_t").fetchall() == [(30,)]
    finally:
        c.close()


def test_pasta_do_ambiente(tmp_path: Path) -> None:
    assert pasta_do_ambiente(tmp_path, {}) == tmp_path / "estado"
    assert pasta_do_ambiente(tmp_path, {"OLIST_ESTADO_DIR": "outro"}) == tmp_path / "outro"
    absoluta = tmp_path / "abs"
    assert pasta_do_ambiente(tmp_path, {"OLIST_ESTADO_DIR": str(absoluta)}) == absoluta


# ------------------------------------------------------------------------------- chave
def test_chave_id_deriva_da_chave() -> None:
    a, b = b"a" * 32, b"b" * 32
    assert chave_id(a) == chave_id(a)
    assert chave_id(a) != chave_id(b)
    assert re.fullmatch(r"[0-9a-f]{12}", chave_id(a))
    assert chave_id(a) not in pseudonimo("u1", a)  # não é o mesmo HMAC do pseudônimo
    with pytest.raises(ErroChavePseudonimo):
        chave_id(b"curta")


def test_verificar_chave_recusa_estado_de_outra_chave(con: duckdb.DuckDBPyConnection) -> None:
    """ADR-007, D2-ii: a publicação recusa quando o Estado tem outra chave."""
    verificar_chave(con, CHAVE_ID)  # Estado vazio passa
    ArmazemOptOut(con).registrar(
        cliente_pseudo=PSEUDO, chave_id=CHAVE_ID, ts=TS, origem="cliente", responsavel="s1"
    )
    verificar_chave(con, CHAVE_ID)
    with pytest.raises(ErroChaveDivergente) as erro:
        verificar_chave(con, OUTRA_CHAVE_ID)
    assert PSEUDO not in str(erro.value) and CHAVE_ID not in str(erro.value)


def test_verificar_chave_ignora_linhas_anonimizadas(con: duckdb.DuckDBPyConnection) -> None:
    ArmazemOptOut(con).registrar(
        cliente_pseudo="anon_" + "1" * 32,
        chave_id=CHAVE_ID,
        ts=TS,
        origem="cliente",
        responsavel="s1",
    )
    verificar_chave(con, OUTRA_CHAVE_ID)


def test_verificar_chave_olha_bloqueio_e_caso(con: duckdb.DuckDBPyConnection) -> None:
    ArmazemBloqueio(con).bloquear(hash_pseudo="h" * 64, chave_id=CHAVE_ID)
    with pytest.raises(ErroChaveDivergente):
        verificar_chave(con, OUTRA_CHAVE_ID)
    con.execute(f"DELETE FROM {ALIAS_ESTADO}.bloqueio_contato")
    ArmazemCasoReview(con).gravar(_caso())
    with pytest.raises(ErroChaveDivergente):
        verificar_chave(con, OUTRA_CHAVE_ID)


def test_a_vitrine_so_tem_as_macros_que_o_espelho_em_memoria_suporta() -> None:
    """Guarda do espelho de ``conectar`` sem arquivo de Estado (PR #385): as macros da carga são
    copiadas para o catálogo em memória repassando os parâmetros por posição, então uma macro nova
    com valor padrão ou sobrecarregada quebraria o cursor ou a subida. Quem acrescentar uma macro
    à Vitrine precisa revisar o espelho e atualizar esta lista."""
    import re
    from pathlib import Path as _Path

    raiz = _Path(__file__).resolve().parents[2] / "src" / "olist" / "dados"
    macros = set()
    for arquivo in raiz.rglob("*.sql"):
        macros.update(
            re.findall(r"CREATE\s+(?:OR\s+REPLACE\s+)?MACRO\s+(\w+)", arquivo.read_text(), re.I)
        )
    assert macros == {"v_rota_p95"}
