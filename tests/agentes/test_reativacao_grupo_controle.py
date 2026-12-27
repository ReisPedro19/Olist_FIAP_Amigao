"""Reativação: Grupo_Controle por hash e tabela ``grupo_reativacao`` (tarefa 19.3; R-16,
Req 22.6, 22.9, 22.10, 22.11).

Exemplos com valores conferidos à mão e por uma referência independente do HMAC, sobre o
armazém em memória e sobre o Estado migrado (migração 007), e testes de propriedade da
Property 49. O sal vem de um ``CofreAmbiente`` com ``Mapping``: sem variável de ambiente real,
sem rede, sem relógio (o log usa relógio injetado).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import random
from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from olist.agentes.reativacao import grupo_controle as gc
from olist.dados.estado import (
    ArmazemGrupoReativacao,
    ErroChaveDivergente,
    anexar_estado,
    migrar,
    verificar_chave,
)
from olist.llm.cofre import CofreAmbiente
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria

RAIZ = Path(__file__).resolve().parents[2]
REF = date(2018, 10, 17)
SAL = "s" * 32
COFRE = CofreAmbiente({"REATIVACAO_SALT": SAL})
CHAVE_ID = "a1b2c3d4e5f6"
PADRAO = gc.ParametrosGrupoControle(1000, "REATIVACAO_SALT")
INSTANTE = datetime(2018, 10, 17, 12, tzinfo=UTC)
# Baldes conferidos com a referência independente (``_balde_ref``) para o sal "s" * 32.
P_CONTROLE = "cp1_9f2c4b7a1d3e5f60a8b9c0d1e2f30415"  # balde 183 < 1000
P_ZEROS = "cp1_" + "0" * 32  # balde 3478
P_EFES = "cp1_" + "f" * 32  # balde 4952


def _balde_ref(pseudo: str, sal: bytes) -> int:
    """Referência independente da fórmula do design: HMAC-SHA256, 8 bytes, mod 10000."""
    d = hmac.new(sal, b"olist.grupo_controle.v1:" + pseudo.encode(), hashlib.sha256).digest()
    return int.from_bytes(d[:8], "big") % 10_000


def _pseudos(semente: int, n: int) -> list[str]:
    return ["cp1_" + hashlib.sha256(f"{semente}:{i}".encode()).hexdigest()[:32] for i in range(n)]


def _log() -> tuple[LogEstruturado, RepositorioLogEmMemoria]:
    repo = RepositorioLogEmMemoria()
    return LogEstruturado(repo, relogio=lambda: INSTANTE), repo


@pytest.fixture
def con() -> Iterator[duckdb.DuckDBPyConnection]:
    c = duckdb.connect(":memory:")
    anexar_estado(c, None, criar=True)
    migrar(c)
    try:
        yield c
    finally:
        c.close()


def _servico(armazem: Any, cofre: Any = COFRE) -> tuple[gc.GrupoControleReativacao, Any]:
    log, repo = _log()
    servico = gc.GrupoControleReativacao(
        armazem=armazem, log=log, cofre=cofre, chave_id=lambda: CHAVE_ID
    )
    return servico, repo


# ------------------------------------------------------------------------------ exemplos
def test_parametros_padrao_vem_da_configuracao() -> None:
    """Req 22.9, 48.2: 0,10 e REATIVACAO_SALT lidos da configuração efetiva da Reativação."""
    from olist.nucleo.configuracao.carregador import carregar_conjunto
    from olist.nucleo.configuracao.heranca import resolver

    efetiva = resolver(carregar_conjunto(RAIZ / "config", RAIZ / "contratos"), "reativacao")
    p = gc.ParametrosGrupoControle.de_valores(efetiva.valores)
    assert p == PADRAO
    assert p.proporcao_controle == Decimal("0.1000")


@pytest.mark.parametrize(
    ("proporcao", "limiar"),
    [(0, 0), (0.0, 0), (0.1, 1000), (0.12345, 1235), (0.00005, 1), (0.00004, 0), (0.99995, 10000)],
)
def test_proporcao_vira_baldes_com_meio_para_cima(proporcao: float, limiar: int) -> None:
    valores = {"grupo_controle": {"proporcao_controle": proporcao, "segredo_experimento_ref": "X"}}
    assert gc.ParametrosGrupoControle.de_valores(valores).limiar_baldes == limiar


@pytest.mark.parametrize(
    "bloco",
    [
        None,
        {},
        {"proporcao_controle": 0.1},
        {"proporcao_controle": "0.1", "segredo_experimento_ref": "X"},
        {"proporcao_controle": True, "segredo_experimento_ref": "X"},
        {"proporcao_controle": 1.0, "segredo_experimento_ref": "X"},
        {"proporcao_controle": -0.01, "segredo_experimento_ref": "X"},
        {"proporcao_controle": float("nan"), "segredo_experimento_ref": "X"},
        {"proporcao_controle": 0.1, "segredo_experimento_ref": ""},
    ],
)
def test_configuracao_invalida_e_recusada(bloco: Any) -> None:
    valores = {} if bloco is None else {"grupo_controle": bloco}
    with pytest.raises(gc.ErroGrupoControle):
        gc.ParametrosGrupoControle.de_valores(valores)


def test_balde_e_grupo_conferidos() -> None:
    """Design: ``hash(segredo + cliente) mod 10000 < proporcao_controle * 10000`` (22.9)."""
    sal = SAL.encode()
    assert [gc.balde(p, sal) for p in (P_CONTROLE, P_ZEROS, P_EFES)] == [183, 3478, 4952]
    assert [_balde_ref(p, sal) for p in (P_CONTROLE, P_ZEROS, P_EFES)] == [183, 3478, 4952]
    assert gc.grupo_do_cliente(P_CONTROLE, sal, 1000) == "controle"
    assert gc.grupo_do_cliente(P_CONTROLE, sal, 183) == "tratamento"  # balde = limiar: fora
    assert gc.grupo_do_cliente(P_CONTROLE, sal, 184) == "controle"
    assert gc.grupo_do_cliente(P_ZEROS, sal, 1000) == "tratamento"
    assert gc.grupo_do_cliente(P_CONTROLE, sal, 0) == "tratamento"
    assert gc.grupo_do_cliente(P_EFES, sal, 10000) == "controle"
    # outro sal, outro sorteio
    assert gc.balde(P_CONTROLE, b"t" * 32) == _balde_ref(P_CONTROLE, b"t" * 32) != 183


def test_sal_ausente_curto_ou_invalido_falha_fechado() -> None:
    """Req 32.2: o sal vem só do Cofre_Segredos, pelo nome. A mensagem não traz o valor."""
    for cofre in (CofreAmbiente({}), CofreAmbiente({"REATIVACAO_SALT": "   "})):
        with pytest.raises(gc.ErroGrupoControle, match="REATIVACAO_SALT"):
            gc.sal_do_cofre(cofre, "REATIVACAO_SALT")
    curto = "segredo-curto-123"
    with pytest.raises(gc.ErroGrupoControle) as erro:
        gc.sal_do_cofre(CofreAmbiente({"REATIVACAO_SALT": curto}), "REATIVACAO_SALT")
    assert curto not in str(erro.value)
    assert gc.sal_do_cofre(COFRE, "REATIVACAO_SALT") == SAL.encode()


def test_segredo_id_identifica_o_sal_sem_revelar() -> None:
    sid = gc.segredo_id(SAL.encode())
    assert sid == "0960ff2d6287"
    assert gc.segredo_id(b"t" * 32) != sid
    assert SAL not in sid


def test_atribuir_recusa_identificador_bruto_e_deduplica() -> None:
    """R-16: o sorteio usa o cliente_pseudo, nunca o customer_unique_id."""
    for ruim in ("9f2c4b7a1d3e5f60a8b9c0d1e2f30415", "cp1_curto", "CP1_" + "0" * 32, 7):
        with pytest.raises(gc.ErroGrupoControle):
            gc.atribuir([ruim], parametros=PADRAO, sal=SAL.encode())  # type: ignore[list-item]
    saida = gc.atribuir([P_ZEROS, P_CONTROLE, P_ZEROS], parametros=PADRAO, sal=SAL.encode())
    assert saida == (
        gc.Atribuicao(P_ZEROS, "tratamento"),
        gc.Atribuicao(P_CONTROLE, "controle"),
    )
    assert gc.contagem_por_grupo(saida) == {"tratamento": 1, "controle": 1}
    assert gc.atribuir([], parametros=PADRAO, sal=SAL.encode()) == ()


def test_servico_separa_grava_e_registra_controle_no_log(con: duckdb.DuckDBPyConnection) -> None:
    """Req 22.6, 22.11: controle fora do S3, gravado no Estado e com entrada ``grupo_controle``
    no Log_Estruturado, sem mensagem preparada."""
    servico, repo = _servico(ArmazemGrupoReativacao(con))
    r = servico(
        [P_EFES, P_CONTROLE, P_ZEROS],
        data_referencia=REF,
        parametros=PADRAO,
        correlacao="corr-1",
        versao_config=3,
    )
    assert (r.tratamento, r.controle) == ((P_ZEROS, P_EFES), (P_CONTROLE,))
    assert r.contagem() == {"tratamento": 2, "controle": 1}
    (entrada,) = repo.consultar()
    assert (entrada.evento, entrada.agente, entrada.subagente) == (
        "grupo_controle",
        "reativacao",
        "grupo_controle",
    )
    assert entrada.versao_config == 3
    assert entrada.detalhes["cliente_pseudo"] == P_CONTROLE
    assert entrada.detalhes["proporcao_controle"] == "0.1000"
    assert entrada.resultado == {"grupo": "controle", "mensagem_preparada": False}
    linhas = con.execute(
        "SELECT cliente_pseudo, chave_id, grupo, versao_regra, proporcao_controle, segredo_id, "
        "data_referencia FROM estado.grupo_reativacao ORDER BY cliente_pseudo"
    ).fetchall()
    sid = gc.segredo_id(SAL.encode())
    assert linhas == [
        (P_ZEROS, CHAVE_ID, "tratamento", "gc1", Decimal("0.1000"), sid, REF),
        (P_CONTROLE, CHAVE_ID, "controle", "gc1", Decimal("0.1000"), sid, REF),
        (P_EFES, CHAVE_ID, "tratamento", "gc1", Decimal("0.1000"), sid, REF),
    ]


def test_reexecucao_e_idempotente_e_mantem_a_primeira_data(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """Req 22.10: o mesmo cliente fica no mesmo grupo entre execuções; a tabela não duplica."""
    clientes = _pseudos(1, 500)
    servico, repo = _servico(ArmazemGrupoReativacao(con))
    a = servico(clientes, data_referencia=REF, parametros=PADRAO, correlacao="c1")
    b = servico(
        list(reversed(clientes)),
        data_referencia=date(2018, 10, 18),
        parametros=PADRAO,
        correlacao="c2",
    )
    assert (a.tratamento, a.controle) == (b.tratamento, b.controle)
    total, datas = con.execute(
        "SELECT count(*), list(DISTINCT data_referencia) FROM estado.grupo_reativacao"
    ).fetchone()  # type: ignore[misc]
    assert (total, datas) == (500, [REF])
    # 22.11: cada execução registra os clientes de controle avaliados nela
    assert len(repo.consultar()) == 2 * len(a.controle)
    assert (
        ArmazemGrupoReativacao(con).contar(
            versao_regra="gc1", proporcao_controle=Decimal("0.1000"), segredo_id=a.segredo_id
        )
        == a.contagem()
    )


def test_grupo_gravado_divergente_interrompe(con: duckdb.DuckDBPyConnection) -> None:
    """Se o Estado diz outro grupo no mesmo período, nada segue e nada é registrado no log."""
    ArmazemGrupoReativacao(con).registrar(
        atribuicoes=[(P_CONTROLE, "tratamento")],
        chave_id=CHAVE_ID,
        versao_regra="gc1",
        proporcao_controle=Decimal("0.1000"),
        segredo_id=gc.segredo_id(SAL.encode()),
        data_referencia=REF,
    )
    servico, repo = _servico(ArmazemGrupoReativacao(con))
    with pytest.raises(gc.ErroGrupoControle, match="diverge"):
        servico([P_CONTROLE], data_referencia=REF, parametros=PADRAO, correlacao="c")
    assert repo.consultar() == []


def test_nova_proporcao_abre_outro_periodo_e_so_amplia_o_controle(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """Req 22.10: trocar a proporção grava outro período; com o mesmo sal, quem era controle
    continua controle."""
    clientes = _pseudos(2, 2000)
    servico, _ = _servico(ArmazemGrupoReativacao(con))
    dez = servico(clientes, data_referencia=REF, parametros=PADRAO, correlacao="c")
    vinte = servico(
        clientes,
        data_referencia=REF,
        parametros=gc.ParametrosGrupoControle(2000, "REATIVACAO_SALT"),
        correlacao="c",
    )
    assert set(dez.controle) < set(vinte.controle)
    periodos = con.execute(
        "SELECT proporcao_controle, count(*) FROM estado.grupo_reativacao GROUP BY 1 ORDER BY 1"
    ).fetchall()
    assert periodos == [(Decimal("0.1000"), 2000), (Decimal("0.2000"), 2000)]


def test_armazem_devolve_so_o_grupo_do_periodo(con: duckdb.DuckDBPyConnection) -> None:
    """O grupo devolvido é o do período pedido, mesmo com o cliente gravado em outro período."""
    armazem = ArmazemGrupoReativacao(con)

    def gravar(grupo: str, proporcao: str) -> dict[str, str]:
        return armazem.registrar(
            atribuicoes=[(P_CONTROLE, grupo)],
            chave_id=CHAVE_ID,
            versao_regra="gc1",
            proporcao_controle=Decimal(proporcao),
            segredo_id="0" * 12,
            data_referencia=REF,
        )

    assert gravar("tratamento", "0.1000") == {P_CONTROLE: "tratamento"}
    assert gravar("controle", "0.2000") == {P_CONTROLE: "controle"}
    assert gravar("tratamento", "0.1000") == {P_CONTROLE: "tratamento"}
    assert armazem.contar(
        versao_regra="gc1", proporcao_controle=Decimal("0.2000"), segredo_id="0" * 12
    ) == {"tratamento": 0, "controle": 1}


def test_recarga_quente_com_a_mesma_proporcao_nao_muda_grupo() -> None:
    """Req 22.10: uma Recarga_Quente que muda outro parâmetro mantém os grupos."""
    v1 = {
        "frequencia_mensal_max": 1,
        "grupo_controle": {"proporcao_controle": 0.1, "segredo_experimento_ref": "REATIVACAO_SALT"},
    }
    v2 = {**v1, "frequencia_mensal_max": 2}
    clientes = _pseudos(3, 300)
    armazem = gc.ArmazemGrupoEmMemoria()
    servico, _ = _servico(armazem)
    a = servico(
        clientes,
        data_referencia=REF,
        parametros=gc.ParametrosGrupoControle.de_valores(v1),
        correlacao="c",
        versao_config=1,
    )
    b = servico(
        clientes,
        data_referencia=REF,
        parametros=gc.ParametrosGrupoControle.de_valores(v2),
        correlacao="c",
        versao_config=2,
    )
    assert a == b
    assert len(armazem.linhas) == 300


def test_sem_sal_nada_e_gravado(con: duckdb.DuckDBPyConnection) -> None:
    servico, repo = _servico(ArmazemGrupoReativacao(con), cofre=CofreAmbiente({}))
    with pytest.raises(gc.ErroGrupoControle):
        servico([P_CONTROLE], data_referencia=REF, parametros=PADRAO, correlacao="c")
    assert con.execute("SELECT count(*) FROM estado.grupo_reativacao").fetchone() == (0,)
    assert repo.consultar() == []


def test_data_referencia_obrigatoria_e_sem_hora() -> None:
    servico, _ = _servico(gc.ArmazemGrupoEmMemoria())
    for invalida in (None, datetime(2018, 10, 17, 10)):
        with pytest.raises(ValueError, match="data_referencia"):
            servico([P_CONTROLE], data_referencia=invalida, parametros=PADRAO, correlacao="c")  # type: ignore[arg-type]


def test_tabela_sem_pii_nem_sal(con: duckdb.DuckDBPyConnection) -> None:
    """Req 21.5, 32.2: só pseudônimo, grupo, período e data. O sal não vai à tabela nem ao log."""
    colunas = [
        r[0]
        for r in con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'grupo_reativacao' ORDER BY ordinal_position"
        ).fetchall()
    ]
    assert colunas == [
        "cliente_pseudo",
        "chave_id",
        "grupo",
        "versao_regra",
        "proporcao_controle",
        "segredo_id",
        "data_referencia",
    ]
    servico, repo = _servico(ArmazemGrupoReativacao(con))
    servico(_pseudos(4, 200), data_referencia=REF, parametros=PADRAO, correlacao="c")
    texto = json.dumps(
        [list(map(str, r)) for r in con.execute("SELECT * FROM estado.grupo_reativacao").fetchall()]
    ) + json.dumps([e.detalhes for e in repo.consultar()])
    assert SAL not in texto


@pytest.mark.parametrize(
    ("pseudo", "grupo"),
    [("9f2c4b7a1d3e5f60a8b9c0d1e2f30415", "controle"), (P_CONTROLE, "teste")],
)
def test_check_da_migracao(con: duckdb.DuckDBPyConnection, pseudo: str, grupo: str) -> None:
    with pytest.raises(duckdb.ConstraintException):
        ArmazemGrupoReativacao(con).registrar(
            atribuicoes=[(pseudo, grupo)],
            chave_id=CHAVE_ID,
            versao_regra="gc1",
            proporcao_controle=Decimal("0.1000"),
            segredo_id="0" * 12,
            data_referencia=REF,
        )


def test_chave_divergente_no_grupo_reativacao_e_detectada(con: duckdb.DuckDBPyConnection) -> None:
    """ADR-007, M3: a tabela entra na verificação do ``chave_id`` antes da publicação."""
    servico, _ = _servico(ArmazemGrupoReativacao(con))
    servico([P_CONTROLE], data_referencia=REF, parametros=PADRAO, correlacao="c")
    verificar_chave(con, CHAVE_ID)
    with pytest.raises(ErroChaveDivergente):
        verificar_chave(con, "ffffffffffff")


# ------------------------------------------------------------------------- propriedades
PSEUDO = st.from_regex(r"\Acp1_[0-9a-f]{32}\Z")
SAIS = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789-_", min_size=32, max_size=48)
LIMIARES = st.integers(min_value=0, max_value=10_000)


# Apoio à Property 49 (teste em propriedades/test_reativacao_deterministico.py).
# Atribuição determinística do Grupo_Controle
# (Req 22.6, 22.9, 22.10, 22.11). Para qualquer conjunto de clientes, sal e proporção, o grupo
# de cada cliente é ``controle`` exatamente quando HMAC(sal, cliente) mod 10000 < limiar, não
# depende da ordem nem de quem mais está no lote, é o mesmo em duas execuções do mesmo período
# (a tabela ``grupo_reativacao`` guarda uma linha por cliente, com a data da primeira), e só os
# clientes de controle geram entrada ``grupo_controle`` no Log_Estruturado.
@settings(max_examples=150, deadline=None)
@example(clientes=[P_CONTROLE, P_ZEROS], sal=SAL, limiar=183)
@example(clientes=[P_CONTROLE, P_ZEROS], sal=SAL, limiar=184)
@example(clientes=[P_ZEROS, P_CONTROLE, P_EFES], sal=SAL, limiar=4952)
@example(clientes=[P_CONTROLE], sal=SAL, limiar=0)
@example(clientes=[P_EFES], sal=SAL, limiar=10_000)
@example(clientes=[], sal=SAL, limiar=1000)
@given(
    clientes=st.lists(PSEUDO, min_size=0, max_size=40),
    sal=SAIS,
    limiar=LIMIARES,
)
def test_propriedade_atribuicao_deterministica(clientes: list[str], sal: str, limiar: int) -> None:
    params = gc.ParametrosGrupoControle(limiar, "REATIVACAO_SALT")
    cofre = CofreAmbiente({"REATIVACAO_SALT": sal})
    estado = duckdb.connect(":memory:")
    try:
        anexar_estado(estado, None, criar=True)
        migrar(estado)
        servico, repo = _servico(ArmazemGrupoReativacao(estado), cofre)
        embaralhados = list(clientes)
        random.Random(len(clientes)).shuffle(embaralhados)
        a = servico(clientes, data_referencia=REF, parametros=params, correlacao="a")
        b = servico(
            embaralhados, data_referencia=date(2018, 11, 1), parametros=params, correlacao="b"
        )
        linhas = estado.execute(
            "SELECT cliente_pseudo, grupo, data_referencia FROM estado.grupo_reativacao"
        ).fetchall()
    finally:
        estado.close()
    assert a.tratamento == b.tratamento and a.controle == b.controle
    esperado_controle = sorted({c for c in clientes if _balde_ref(c, sal.encode()) < limiar})
    assert list(a.controle) == esperado_controle
    assert set(a.tratamento) | set(a.controle) == set(clientes)
    assert not set(a.tratamento) & set(a.controle)
    for c in set(clientes):
        sozinho = gc.atribuir([c], parametros=params, sal=sal.encode())
        assert sozinho[0].grupo == ("controle" if c in a.controle else "tratamento")
    logados = [e.detalhes["cliente_pseudo"] for e in repo.consultar()]
    assert logados == list(a.controle) * 2
    assert all(e.evento == "grupo_controle" for e in repo.consultar())
    assert sorted(linhas) == sorted(
        (c, "controle" if c in a.controle else "tratamento", REF) for c in set(clientes)
    )


# Apoio à Property 49 (teste em propriedades/test_reativacao_deterministico.py).
# Atribuição determinística do Grupo_Controle
# (Req 22.9). Para qualquer população de pelo menos 10.000 clientes, qualquer sal e qualquer
# proporção configurada, a fração atribuída ao controle fica a até 2 pontos percentuais da
# proporção configurada.
@settings(max_examples=100, deadline=None)
@example(semente=0, sal=SAL, proporcao=0.1)
@example(semente=1, sal=SAL, proporcao=0.0)
@example(semente=2, sal=SAL, proporcao=0.9999)
@example(semente=3, sal=SAL, proporcao=0.00005)
@given(
    semente=st.integers(min_value=0, max_value=2**32),
    sal=SAIS,
    proporcao=st.floats(min_value=0, max_value=0.9999, allow_nan=False),
)
def test_propriedade_proporcao_observada(semente: int, sal: str, proporcao: float) -> None:
    valores = {"grupo_controle": {"proporcao_controle": proporcao, "segredo_experimento_ref": "X"}}
    params = gc.ParametrosGrupoControle.de_valores(valores)
    saida = gc.atribuir(_pseudos(semente, 10_000), parametros=params, sal=sal.encode())
    fracao = gc.contagem_por_grupo(saida)["controle"] / len(saida)
    assert abs(fracao - proporcao) <= 0.02


# Apoio à Property 49 (teste em propriedades/test_reativacao_deterministico.py).
# Atribuição determinística do Grupo_Controle
# (Req 22.10). Para qualquer sal e quaisquer duas proporções p1 <= p2, todo cliente de controle
# com p1 continua no controle com p2 (o balde do cliente não muda com a proporção).
@settings(max_examples=100, deadline=None)
@example(clientes=[P_CONTROLE, P_ZEROS, P_EFES], sal=SAL, l1=183, l2=184)
@given(
    clientes=st.lists(PSEUDO, min_size=1, max_size=40),
    sal=SAIS,
    l1=LIMIARES,
    l2=LIMIARES,
)
def test_propriedade_controle_monotono(clientes: list[str], sal: str, l1: int, l2: int) -> None:
    menor, maior = sorted((l1, l2))

    def controle(limiar: int) -> set[str]:
        p = gc.ParametrosGrupoControle(limiar, "X")
        return {
            a.cliente_pseudo
            for a in gc.atribuir(clientes, parametros=p, sal=sal.encode())
            if a.grupo == "controle"
        }

    assert controle(menor) <= controle(maior)
