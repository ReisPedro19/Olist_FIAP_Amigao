"""Reativação S2 Segmentacao (tarefa 19.2; Req 18.9, 18.10, 18.11, 18.13).

Exemplos sobre um banco da Carga_CSV com CSVs mínimos (visões reais da Reativação), com os valores
calculados à mão, e testes de propriedade sobre tabelas em memória no formato das visões, contra
uma referência independente em Python (Properties 25 e 58; Janela_Tipica e RFM do Req 18.9). A
Data_Referencia é argumento: nada lê a data atual nem o relógio. Sem rede, sem credenciais.
"""

from __future__ import annotations

import json
import random
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from itertools import pairwise
from pathlib import Path
from typing import Any

import duckdb
import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st
from jsonschema import Draft202012Validator

from olist.agentes.reativacao import s2_segmentacao as s2
from olist.agentes.reativacao.s1_elegibilidade import ResultadoElegibilidade
from olist.dados.carga_csv import carregar
from olist.dados.pseudonimo import pseudonimo
from olist.dados.repositorio import CONSULTAS_POR_AGENTE, ErroAcessoVisao, RepositorioDuckDB
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from olist.dados.visoes import VISOES_POR_AGENTE, ler_sql
from tests.dados.csv_util import escrever_csv, origem_vazia

RAIZ = Path(__file__).resolve().parents[2]
ESQUEMA = json.loads(
    (RAIZ / "contratos/subagentes/reativacao_s2_segmentacao.json").read_text("utf-8")
)
VALIDADOR = Draft202012Validator(ESQUEMA)
PASTA_SQL = RAIZ / "src/olist/dados/sql"
REF = date(2018, 8, 20)
CHAVE = b"k" * 32
PARAMETROS = s2.ParametrosSegmentacao(30)


def _p(unico: str) -> str:
    return pseudonimo(unico, CHAVE)


def _validar(saida: Mapping[str, Any]) -> None:
    erros = sorted(VALIDADOR.iter_errors(saida), key=str)
    assert not erros, [e.message for e in erros]


def _eleg(
    pseudo: str, categoria: str | None, motivo: Any = None, *, tem_janela: bool = True
) -> ResultadoElegibilidade:
    return ResultadoElegibilidade(
        pseudo, motivo is None, motivo, categoria, categoria_tem_janela=tem_janela
    )


# Cenário (Data_Referencia 2018-08-20; coorte = primeira compra até 2018-05-22 = REF - 90):
# (cliente único, order_id, compra, produto, pagamentos). p1 beleza_saude, p2 moveis_decoracao.
# Dias até a segunda compra em beleza_saude: a 10, b 30, c 1 (23:59 → 00:01), d 90, f 91, g 29.
# Ordenados [1, 10, 29, 30, 90, 91]: p25 = 14,75 → 15 e p75 = 75. Coorte de beleza_saude:
# a, b, c, d, f, g (6). Recompra entre 30 e 90 dias: b (30) e d (90) → 2. f (91) e g (29) não.
# moveis_decoracao: só m (9 dias), janela [9, 9], primeira compra depois do corte: coorte vazia.
# Valor (soma de payment_value): y 0 (sem pagamento), e, w, z 10, a b c d f g m 20, x 50
# (dois pagamentos). Mediana dos 12 Clientes Únicos = 20.
PEDIDOS: tuple[tuple[str, str, str, str, tuple[str, ...]], ...] = (
    ("a", "o_a1", "2018-01-01 10:00:00", "p1", ("10.00",)),
    ("a", "o_a2", "2018-01-11 10:00:00", "p1", ("10.00",)),
    ("b", "o_b1", "2018-02-01 10:00:00", "p1", ("10.00",)),
    ("b", "o_b2", "2018-03-03 10:00:00", "p1", ("10.00",)),
    ("c", "o_c1", "2018-03-01 23:59:00", "p1", ("10.00",)),
    ("c", "o_c2", "2018-03-02 00:01:00", "p1", ("10.00",)),
    ("d", "o_d1", "2018-05-22 10:00:00", "p1", ("10.00",)),
    ("d", "o_d2", "2018-08-20 09:00:00", "p1", ("10.00",)),
    ("f", "o_f1", "2018-01-05 10:00:00", "p1", ("10.00",)),
    ("f", "o_f2", "2018-04-06 10:00:00", "p1", ("10.00",)),
    ("g", "o_g1", "2018-01-10 10:00:00", "p1", ("10.00",)),
    ("g", "o_g2", "2018-02-08 10:00:00", "p1", ("10.00",)),
    ("e", "o_e1", "2018-05-23 10:00:00", "p1", ("10.00",)),
    ("w", "o_w1", "2018-06-06 10:00:00", "p1", ("10.00",)),
    ("x", "o_x1", "2018-07-01 10:00:00", "p1", ("30.00", "20.00")),
    ("y", "o_y1", "2018-08-20 10:00:00", "p2", ()),
    ("z", "o_z1", "2018-07-15 10:00:00", "p1", ("10.00",)),
    # depois da Data_Referencia: não conta para nada (nenhum dado futuro)
    ("z", "o_z2", "2018-08-21 00:00:00", "p1", ("99.00",)),
    ("m", "o_m1", "2018-08-01 10:00:00", "p2", ("10.00",)),
    ("m", "o_m2", "2018-08-10 10:00:00", "p2", ("10.00",)),
)


def _montar(tmp_path: Path, nota: int = 5) -> Path:
    (tmp_path / "csv").mkdir(parents=True)
    o = origem_vazia(tmp_path / "csv")
    escrever_csv(o, "customers", *(f"c_{oid},{u},01000,cidade,SP" for u, oid, *_ in PEDIDOS))
    escrever_csv(o, "sellers", "s1,01000,sp,SP")
    escrever_csv(
        o,
        "products",
        "p1,beleza_saude,10,20,1,100,10,10,10",
        "p2,moveis_decoracao,10,20,1,100,10,10,10",
    )
    escrever_csv(
        o, "orders", *(f"{oid},c_{oid},delivered,{ts},,,," for _, oid, ts, _, _ in PEDIDOS)
    )
    escrever_csv(
        o,
        "order_items",
        *(f"{oid},1,{prod},s1,2018-08-05 00:00:00,9.00,1.00" for _, oid, _, prod, _ in PEDIDOS),
    )
    escrever_csv(
        o,
        "order_payments",
        *(
            f"{oid},{n},credit_card,1,{valor}"
            for _, oid, _, _, valores in PEDIDOS
            for n, valor in enumerate(valores, start=1)
        ),
    )
    escrever_csv(
        o,
        "order_reviews",
        *(f"r_{oid},{oid},{nota},t,c,2018-08-10 00:00:00," for _, oid, *_ in PEDIDOS),
    )
    banco = tmp_path / "o.duckdb"
    carregar(o, banco=banco)
    carregar_sinteticos(banco, ler_config(RAIZ / "config" / "sinteticos.yaml"), CHAVE, REF)
    return banco


@pytest.fixture(scope="module")
def banco(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _montar(tmp_path_factory.mktemp("reativacao_s2"))


def _segmentar(
    banco: Path, clientes: Sequence[ResultadoElegibilidade], **kw: Any
) -> dict[str, s2.ResultadoSegmentacao]:
    argumentos: dict[str, Any] = {"data_referencia": REF, "parametros": PARAMETROS}
    argumentos.update(kw)
    with RepositorioDuckDB("reativacao", banco) as fonte:
        resultados = s2.segmentar(fonte, clientes=clientes, **argumentos)
    for r in resultados:
        _validar(r.como_dict())
    return {r.cliente_pseudo: r for r in resultados}


CLIENTES_EXEMPLO = (
    ("x", "beleza_saude"),
    ("w", "beleza_saude"),
    ("e", "beleza_saude"),
    ("m", "moveis_decoracao"),
)


# ------------------------------------------------------------------------------ exemplos
def test_janela_tipica_e_coorte_por_categoria(banco: Path) -> None:
    """Req 18.9: Janela_Tipica = round(p25) e round(p75) dos dias até a segunda compra; coorte com
    primeira compra até REF - 90 e recompra entre 30 e 90 dias, inclusive."""
    with RepositorioDuckDB("reativacao", banco) as fonte:
        stats = s2.estatisticas_por_categoria(fonte, REF)
    assert stats == {
        "beleza_saude": s2.EstatisticaCategoria("beleza_saude", 6, 15, 75, 6, 2),
        "moveis_decoracao": s2.EstatisticaCategoria("moveis_decoracao", 1, 9, 9, 0, 0),
    }


def test_rfm_cluster_score_e_contrato(banco: Path) -> None:
    """Req 18.9 a 18.11 (Ex 18.9 da matriz): RFM, propensão e Janela_Tipica sobre a fixture."""
    saida = _segmentar(banco, [_eleg(_p(u), c) for u, c in CLIENTES_EXEMPLO])
    resumo = {
        u: (saida[_p(u)].recencia_dias, saida[_p(u)].valor, saida[_p(u)].como_dict())
        for u, _ in CLIENTES_EXEMPLO
    }
    assert resumo == {
        # recência 50 <= fim 75 e valor 50 >= mediana 20. Coorte de 6 < 30: score 0 (18.10)
        "x": (50, Decimal("50.00"), _saida("recente_alto_valor", True, _j(15, 75))),
        # recência 75 = fim da janela ainda é recente; valor 10 < 20
        "w": (75, Decimal("10.00"), _saida("recente_baixo_valor", True, _j(15, 75))),
        "e": (89, Decimal("10.00"), _saida("antigo_baixo_valor", True, _j(15, 75))),
        # recência 10 > fim 9; valor 20 = mediana conta como alto. Sem coorte: score 0 (18.11)
        "m": (10, Decimal("20.00"), _saida("antigo_alto_valor", True, _j(9, 9))),
    }
    assert saida[_p("x")].frequencia == 1
    assert (saida[_p("m")].n_coorte, saida[_p("m")].n_janela) == (0, 1)
    assert s2.contagem_por_cluster(saida.values()) == dict.fromkeys(s2.CLUSTERS, 1)


def _j(inicio: int, fim: int) -> dict[str, int]:
    return {"inicio_dias": inicio, "fim_dias": fim}


def _saida(cluster: str, insuficiente: bool, janela: dict[str, int]) -> dict[str, Any]:
    return {
        "cluster_rfm": cluster,
        "score_propensao": 0.0,
        "cohort_insuficiente": insuficiente,
        "janela": janela,
    }


def test_coorte_no_piso_e_abaixo(banco: Path) -> None:
    """Req 18.10: coorte de 6 com amostra mínima 6 dá o score 2/6; com 7, cohort_insuficiente e
    score 0 (sem estimativa abaixo da amostra mínima, Req 26.4)."""
    alvo = [_eleg(_p("x"), "beleza_saude")]
    no_piso = _segmentar(banco, alvo, parametros=s2.ParametrosSegmentacao(6))[_p("x")]
    abaixo = _segmentar(banco, alvo, parametros=s2.ParametrosSegmentacao(7))[_p("x")]
    assert (no_piso.score_propensao, no_piso.cohort_insuficiente) == (0.3333, False)
    assert (abaixo.score_propensao, abaixo.cohort_insuficiente) == (0.0, True)
    assert (abaixo.n_coorte, abaixo.n_recompra) == (6, 2)


def test_um_cliente_igual_ao_lote(banco: Path) -> None:
    """Gatilho pedido_entregue: segmentar um cliente sozinho dá o mesmo que no lote (a mediana é
    da base inteira)."""
    lote = _segmentar(banco, [_eleg(_p(u), c) for u, c in CLIENTES_EXEMPLO])
    for u, c in CLIENTES_EXEMPLO:
        assert _segmentar(banco, [_eleg(_p(u), c)]) == {_p(u): lote[_p(u)]}


def test_reclamacao_em_aberto_e_segmentada(banco: Path) -> None:
    """O S3 agenda a Segunda_Janela do bloqueado por reclamação: o S2 entrega a janela dele."""
    r = _eleg(_p("x"), "beleza_saude", "reclamacao_em_aberto")
    assert s2.segmentavel(r)
    assert _segmentar(banco, [r])[_p("x")].fim_dias == 75


@pytest.mark.parametrize(
    ("categoria", "tem_janela"),
    [("beleza_saude", False), (None, False), (None, True)],
    ids=["categoria_sem_janela", "sem_categoria", "sem_categoria_com_marca"],
)
def test_reclamacao_sem_janela_tipica_nao_e_segmentavel(
    banco: Path, categoria: str | None, tem_janela: bool
) -> None:
    """D-19.6-1 (Req 18.5, 18.6, 18.14): o bloqueado por reclamação sem categoria principal ou
    sem Janela_Tipica não tem Segunda_Janela. Ele não é segmentável, e o filtro por
    ``segmentavel`` deixa o resto do lote seguir sem ``ErroSegmentacao``."""
    sem = _eleg(_p("x"), categoria, "reclamacao_em_aberto", tem_janela=tem_janela)
    assert not sem.reavaliar_na_segunda_janela
    assert not s2.segmentavel(sem)
    lote = [sem, _eleg(_p("y"), "beleza_saude")]
    assert list(_segmentar(banco, [r for r in lote if s2.segmentavel(r)])) == [_p("y")]


@pytest.mark.parametrize(
    "cliente",
    [
        _eleg("cp1_" + "0" * 32, "beleza_saude", "reclamacao_em_aberto", tem_janela=False),
        _eleg("cp1_" + "0" * 32, "beleza_saude", "sem_opt_in"),
        _eleg("cp1_" + "0" * 32, "beleza_saude", "categoria_sem_janela"),
        _eleg("cp1_" + "0" * 32, None),
        _eleg("cliente-bruto", "beleza_saude"),
    ],
)
def test_entrada_fora_do_s1_e_recusada(banco: Path, cliente: ResultadoElegibilidade) -> None:
    with pytest.raises(s2.ErroSegmentacao):
        _segmentar(banco, [cliente])


def test_categoria_sem_janela_ou_cliente_sem_compra_falha(banco: Path) -> None:
    with pytest.raises(s2.ErroSegmentacao, match="Janela_Tipica"):
        _segmentar(banco, [_eleg(_p("x"), "esporte_lazer")])
    with pytest.raises(s2.ErroSegmentacao, match="sem compra"):
        _segmentar(banco, [_eleg(_p("nunca_comprou"), "beleza_saude")])
    with pytest.raises(s2.ErroSegmentacao, match="sem compra"):
        # z só tem compra depois de 2018-07-14
        _segmentar(banco, [_eleg(_p("z"), "beleza_saude")], data_referencia=date(2018, 7, 14))


def test_lista_vazia_nao_consulta() -> None:
    class FonteQueFalha:
        def consultar(self, nome: str, parametros: Mapping[str, object]) -> list[dict[str, Any]]:
            raise AssertionError("não deveria consultar")

    vazio = s2.segmentar(
        FonteQueFalha(),  # type: ignore[arg-type]
        data_referencia=REF,
        parametros=PARAMETROS,
        clientes=(),
    )
    assert vazio == ()


def test_data_referencia_obrigatoria_e_sem_hora() -> None:
    for invalida in (None, datetime(2018, 8, 20, 10)):
        with pytest.raises(ValueError, match="data_referencia"):
            s2.segmentar(
                None,  # type: ignore[arg-type]
                data_referencia=invalida,  # type: ignore[arg-type]
                parametros=PARAMETROS,
                clientes=(),
            )


def test_nota_de_avaliacao_nao_altera_nada(tmp_path: Path) -> None:
    """Req 18.13, exemplo de apoio à Property 58:
    trocar todas as notas não muda cluster, score nem Janela_Tipica."""
    clientes = [_eleg(_p(u), c) for u, c in CLIENTES_EXEMPLO]
    alto = _segmentar(_montar(tmp_path / "a", 5), clientes)
    baixo = _segmentar(_montar(tmp_path / "b", 1), clientes)
    assert alto == baixo


def test_saida_sem_pii(banco: Path) -> None:
    saida = _segmentar(banco, [_eleg(_p(u), c) for u, c in CLIENTES_EXEMPLO])
    texto = json.dumps([r.como_dict() for r in saida.values()])
    for u, oid, *_ in PEDIDOS:
        assert f'"{u}"' not in texto and oid not in texto and "cp1_" not in texto


def test_consultas_sao_so_da_reativacao(banco: Path) -> None:
    assert CONSULTAS_POR_AGENTE["reativacao"][s2.CONSULTA_CATEGORIA] == (
        "reativacao_segmentacao_categoria.sql"
    )
    assert CONSULTAS_POR_AGENTE["reativacao"][s2.CONSULTA_CLIENTE] == (
        "reativacao_segmentacao_cliente.sql"
    )
    assert "v_reativacao_pagamento" in VISOES_POR_AGENTE["reativacao"]
    for outro in ("amigao", "reviews_alertas", "mercado"):
        with RepositorioDuckDB(outro, banco) as fonte, pytest.raises(ErroAcessoVisao):
            fonte.consultar(s2.CONSULTA_CLIENTE, {"data_referencia": REF, "cliente_pseudo": None})


def test_visao_de_pagamento_sem_cliente(banco: Path) -> None:
    """Req 21.5, 21.6: a visão nova tem só order_id e payment_value."""
    with RepositorioDuckDB("reativacao", banco) as fonte:
        assert fonte.colunas("v_reativacao_pagamento") == ("order_id", "payment_value")


@pytest.mark.parametrize(
    ("arquivo", "permitidas"),
    [
        (
            "reativacao_segmentacao_categoria.sql",
            {"v_reativacao_pedido", "v_reativacao_item"},
        ),
        (
            "reativacao_segmentacao_cliente.sql",
            {"v_reativacao_pedido", "v_reativacao_pagamento"},
        ),
    ],
)
def test_sql_le_so_visoes_da_reativacao_sem_avaliacao_nem_data_atual(
    arquivo: str, permitidas: set[str]
) -> None:
    """Req 18.13, 21.5, 26.9: só v_reativacao_*; nada de review, now() ou current_date."""
    texto = (PASTA_SQL / arquivo).read_text("utf-8").lower()
    codigo = "\n".join(linha.split("--")[0] for linha in texto.splitlines())
    for proibido in ("review", "now()", "current_date", "current_timestamp", "today()"):
        assert proibido not in codigo, proibido
    palavras = codigo.split()
    origens = {b.strip("(),;") for a, b in pairwise(palavras) if a in {"from", "join"}}
    ctes = set(re.findall(r"(\w+)\s+as\s*\(", codigo))
    assert origens - ctes - {""} == permitidas


def test_amostra_minima_vem_da_configuracao() -> None:
    """Req 18.10, 48.2: o piso de 30 vem de limites.amostra_minima da configuração efetiva."""
    from olist.nucleo.configuracao.carregador import carregar_conjunto
    from olist.nucleo.configuracao.heranca import resolver

    efetiva = resolver(carregar_conjunto(RAIZ / "config", RAIZ / "contratos"), "reativacao")
    assert s2.ParametrosSegmentacao.de_valores(efetiva.valores).amostra_minima == 30
    for ruim in ({}, {"limites": {}}, {"limites": {"amostra_minima": "30"}}):
        with pytest.raises(s2.ErroSegmentacao):
            s2.ParametrosSegmentacao.de_valores(ruim)
    for invalido in (0, -1, True):
        with pytest.raises(s2.ErroSegmentacao):
            s2.ParametrosSegmentacao(invalido)


@pytest.mark.parametrize(
    "linha",
    [
        {"categoria_canonica": "a", "n_janela": 1, "inicio_dias": None, "fim_dias": 3},
        {"categoria_canonica": "a", "n_janela": 0, "inicio_dias": 1, "fim_dias": 3},
        {"categoria_canonica": "a", "n_janela": 2, "inicio_dias": 5, "fim_dias": 3},
        {"categoria_canonica": "a", "n_janela": 2, "inicio_dias": 1, "fim_dias": 3, "n_coorte": 1},
    ],
)
def test_linha_incoerente_do_sql_falha(linha: dict[str, Any]) -> None:
    completa = {"n_coorte": 0, "n_recompra": 0, **linha}
    if "n_coorte" in linha:
        completa["n_recompra"] = 2
    with pytest.raises(s2.ErroSegmentacao):
        s2.EstatisticaCategoria.de_linha(completa)
    with pytest.raises(s2.ErroSegmentacao):
        s2.FatosRfm.de_linha({"cliente_pseudo": "cp1_" + "0" * 32})
    with pytest.raises(s2.ErroSegmentacao, match="DECIMAL"):
        s2.FatosRfm.de_linha(
            {
                "cliente_pseudo": "cp1_" + "0" * 32,
                "recencia_dias": 1,
                "frequencia": 1,
                "valor": 1.5,
                "mediana_valor": Decimal(1),
            }
        )


# ------------------------------------------------------ propriedades sobre tabelas em memória
class _FonteMemoria:
    """FonteConsulta sobre DuckDB em memória com tabelas no formato das visões da Reativação."""

    def __init__(self, con: duckdb.DuckDBPyConnection) -> None:
        self.con = con

    def consultar(self, nome: str, parametros: Mapping[str, object]) -> list[dict[str, Any]]:
        cursor = self.con.execute(ler_sql(CONSULTAS_POR_AGENTE["reativacao"][nome]), parametros)
        colunas = [d[0] for d in cursor.description]
        return [dict(zip(colunas, linha, strict=True)) for linha in cursor.fetchall()]


@dataclass(frozen=True)
class Compra:
    cliente: int
    momento: datetime
    categorias: tuple[str | None, ...]
    pagamentos: tuple[Decimal, ...]


def _memoria(compras: Sequence[Compra], embaralhar: int | None = None) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:")
    con.execute(
        "CREATE TABLE v_reativacao_pedido (order_id VARCHAR, cliente_pseudo VARCHAR, "
        "order_status VARCHAR, order_purchase_timestamp TIMESTAMP)"
    )
    con.execute(
        "CREATE TABLE v_reativacao_item (order_id VARCHAR, seller_id VARCHAR, "
        "categoria_canonica VARCHAR, price DECIMAL(18,2))"
    )
    con.execute(
        "CREATE TABLE v_reativacao_pagamento (order_id VARCHAR, payment_value DECIMAL(12,2))"
    )
    con.execute(
        "CREATE TABLE v_politica_contato (cliente_pseudo VARCHAR, opt_in BOOLEAN, "
        "opt_in_validade DATE, opt_out BOOLEAN, reclamacao_em_aberto BOOLEAN, "
        "reclamacao_desde DATE)"
    )
    linhas: list[tuple[str, list[Any]]] = []
    for n, c in enumerate(compras):
        oid = f"o{n:03d}"
        linhas.append(
            (
                "INSERT INTO v_reativacao_pedido VALUES (?, ?, 'delivered', ?)",
                [oid, _pseudo(c.cliente), c.momento],
            )
        )
        for cat in c.categorias:
            linhas.append(("INSERT INTO v_reativacao_item VALUES (?, 's1', ?, 1)", [oid, cat]))
        for valor in c.pagamentos:
            linhas.append(("INSERT INTO v_reativacao_pagamento VALUES (?, ?)", [oid, valor]))
    if embaralhar is not None:
        random.Random(embaralhar).shuffle(linhas)
    for sql, valores in linhas:
        con.execute(sql, valores)
    return con


def _pseudo(cliente: int) -> str:
    return f"cp1_{cliente:032x}"


def _quantil(valores: Sequence[int], q: Fraction) -> int:
    """quantile_cont (interpolação linear) exato, arredondado meio para cima."""
    x = sorted(valores)
    pos = q * (len(x) - 1)
    baixo = int(pos)
    alto = min(baixo + 1, len(x) - 1)
    valor = x[baixo] + (pos - baixo) * (x[alto] - x[baixo])
    decimal = Decimal(valor.numerator) / Decimal(valor.denominator)
    return int(decimal.quantize(Decimal(1), ROUND_HALF_UP))


Estatisticas = dict[str, tuple[int, int | None, int | None, int, int]]
FatosReferencia = dict[str, tuple[int, int, Decimal]]


def _referencia(
    compras: Sequence[Compra], ref: date
) -> tuple[Estatisticas, FatosReferencia, Decimal]:
    """Referência independente: estatísticas por categoria, fatos do RFM e mediana."""
    limite = datetime(ref.year, ref.month, ref.day) + timedelta(days=1)
    numeradas = [(f"o{n:03d}", c) for n, c in enumerate(compras) if c.momento < limite]
    por_cliente: dict[int, list[tuple[str, Compra]]] = {}
    for oid, c in numeradas:
        por_cliente.setdefault(c.cliente, []).append((oid, c))
    dias_janela: dict[str, list[int]] = {}
    coorte: dict[str, list[int]] = {}
    rfm: dict[str, tuple[int, int, Decimal]] = {}
    for cliente, lista in por_cliente.items():
        lista.sort(key=lambda par: (par[1].momento, par[0]))
        primeira = lista[0][1]
        cats = {c for c in primeira.categorias if c is not None}
        d0 = primeira.momento.date()
        for cat in cats:
            if len(lista) > 1:
                dias_janela.setdefault(cat, []).append((lista[1][1].momento.date() - d0).days)
            if d0 <= ref - timedelta(days=s2.COORTE_MAX_DIAS):
                recomprou = any(
                    s2.COORTE_MIN_DIAS <= (c.momento.date() - d0).days <= s2.COORTE_MAX_DIAS
                    for _, c in lista[1:]
                )
                coorte.setdefault(cat, []).append(int(recomprou))
        valor = sum((Decimal(str(v)) for _, c in lista for v in c.pagamentos), Decimal(0))
        ultima = max(c.momento.date() for _, c in lista)
        rfm[_pseudo(cliente)] = ((ref - ultima).days, len(lista), valor)
    todas = sorted(
        {c for lista in por_cliente.values() for c in lista[0][1].categorias if c is not None}
    )
    stats: Estatisticas = {}
    for cat in todas:
        dias = dias_janela.get(cat, [])
        k = coorte.get(cat, [])
        stats[cat] = (
            len(dias),
            _quantil(dias, Fraction(1, 4)) if dias else None,
            _quantil(dias, Fraction(3, 4)) if dias else None,
            len(k),
            sum(k),
        )
    valores = sorted(v for _, _, v in rfm.values())
    n = len(valores)
    mediana = (valores[(n - 1) // 2] + valores[n // 2]) / 2 if n else Decimal(0)
    return stats, rfm, mediana


CATS = st.sampled_from(["a_cat", "b_cat", "c_cat", None])
REF_P = date(2018, 8, 20)
_BASE = datetime(2018, 1, 1)
COMPRA = st.builds(
    Compra,
    cliente=st.integers(min_value=0, max_value=4),
    momento=st.integers(min_value=0, max_value=240 * 24 * 60).map(
        lambda m: _BASE + timedelta(minutes=m)
    ),
    categorias=st.lists(CATS, min_size=0, max_size=2).map(tuple),
    pagamentos=st.lists(
        st.integers(min_value=0, max_value=5000).map(lambda c: Decimal(c) / 100), max_size=2
    ).map(tuple),
)


def _em(dia: date, hora: int = 12, minuto: int = 0) -> datetime:
    return datetime(dia.year, dia.month, dia.day, hora, minuto)


_CORTE = REF_P - timedelta(days=90)
# Bordas da coorte e da Janela_Tipica: primeira compra no dia do corte (entra) e no dia seguinte
# (não entra); recompra com 29, 30, 90 e 91 dias; segunda compra no fim do dia da Data_Referencia
# (conta) e no dia seguinte (não conta); 23:59 → 00:01 é 1 dia de calendário.
EXEMPLOS_BORDA: tuple[list[Compra], ...] = (
    [
        Compra(0, _em(_CORTE), ("a_cat",), (Decimal(1),)),
        Compra(0, _em(_CORTE + timedelta(days=30)), ("b_cat",), ()),
        Compra(1, _em(_CORTE + timedelta(days=1)), ("a_cat",), ()),
        Compra(1, _em(_CORTE + timedelta(days=31)), ("a_cat",), ()),
    ],
    [
        Compra(0, _em(_CORTE - timedelta(days=5)), ("a_cat",), ()),
        Compra(0, _em(_CORTE + timedelta(days=24)), ("a_cat",), ()),
        Compra(1, _em(_CORTE - timedelta(days=5)), ("a_cat",), ()),
        Compra(1, _em(_CORTE + timedelta(days=86)), ("a_cat",), ()),
        Compra(2, _em(_CORTE - timedelta(days=5)), ("a_cat",), ()),
        Compra(2, _em(_CORTE + timedelta(days=85)), ("a_cat",), ()),
    ],
    [
        Compra(0, _em(_CORTE - timedelta(days=1), 23, 59), ("a_cat", "b_cat"), (Decimal(3),)),
        Compra(0, _em(_CORTE, 0, 1), ("c_cat",), (Decimal(4),)),
        Compra(1, _em(REF_P - timedelta(days=3)), ("a_cat",), ()),
        Compra(1, _em(REF_P, 23, 59), ("a_cat",), ()),
        Compra(2, _em(REF_P - timedelta(days=3)), ("b_cat",), (Decimal(5),)),
        Compra(2, _em(REF_P + timedelta(days=1), 0, 0), ("b_cat",), ()),
    ],
    [
        Compra(0, _em(_CORTE - timedelta(days=10)), (None,), ()),
        Compra(0, _em(_CORTE + timedelta(days=20)), ("a_cat",), ()),
        Compra(1, _em(_CORTE - timedelta(days=10)), ("a_cat",), ()),
        Compra(1, _em(_CORTE - timedelta(days=10)), ("a_cat",), ()),
        Compra(1, _em(_CORTE + timedelta(days=40)), ("a_cat",), ()),
    ],
    # recência igual ao fim da Janela_Tipica ([10, 10]): o cliente 1 ainda é "recente"; o cliente 2,
    # um dia depois, já é "antigo". Valores 2, 2 e 2: todos iguais à mediana, todos "alto".
    [
        Compra(0, _em(REF_P - timedelta(days=60)), ("a_cat",), (Decimal(1),)),
        Compra(0, _em(REF_P - timedelta(days=50)), ("a_cat",), (Decimal(1),)),
        Compra(1, _em(REF_P - timedelta(days=10), 23, 59), ("a_cat",), (Decimal(2),)),
        Compra(2, _em(REF_P - timedelta(days=11), 0, 0), ("a_cat",), (Decimal(2),)),
    ],
)


def _com_exemplos(f: Any) -> Any:
    for compras in EXEMPLOS_BORDA:
        f = example(compras=compras)(f)
    return f


# Apoio à Property 25 (teste em propriedades/test_reativacao_deterministico.py).
# (Req 18.9, 18.10, 18.11): para qualquer
# conjunto de compras e Data_Referencia, a coorte da categoria são os Clientes Únicos com primeira
# compra até Data_Referencia - 90 dias, a recompra é outra compra entre 30 e 90 dias depois, a
# Janela_Tipica é round(p25) e round(p75) dos dias até a segunda compra, coorte menor que a
# amostra mínima marca cohort_insuficiente e ausência de coorte dá score 0.
@settings(max_examples=150, deadline=None)
@_com_exemplos
@given(compras=st.lists(COMPRA, min_size=1, max_size=12))
def test_propriedade_janela_tipica_e_coorte(compras: list[Compra]) -> None:
    con = _memoria(compras)
    try:
        fonte = _FonteMemoria(con)
        obtido = s2.estatisticas_por_categoria(fonte, REF_P)  # type: ignore[arg-type]
    finally:
        con.close()
    esperado, _, _ = _referencia(compras, REF_P)
    assert {
        c: (e.n_janela, e.inicio_dias, e.fim_dias, e.n_coorte, e.n_recompra)
        for c, e in obtido.items()
    } == esperado
    for e in obtido.values():
        for minimo in (1, 2, 3, 30):
            score, insuficiente = s2.score_propensao(e.n_coorte, e.n_recompra, minimo)
            assert insuficiente == (e.n_coorte < minimo)
            if e.n_coorte == 0 or insuficiente:
                assert score == 0.0
            else:
                assert abs(score - e.n_recompra / e.n_coorte) <= 0.00005
            assert 0.0 <= score <= 1.0


# Apoio à Property 25 (teste em propriedades/test_reativacao_deterministico.py).
# (Req 18.9; cluster RFM): para qualquer
# conjunto de compras, a recência, a frequência e o valor (soma de payment_value) de cada cliente e
# a mediana exata do valor da base batem com a referência, o cluster é "recente" quando a recência
# não passa do fim da Janela_Tipica e "alto" quando o valor é maior ou igual à mediana, e o
# resultado de cada cliente não depende da ordem das linhas nem de quem mais foi segmentado.
@settings(max_examples=150, deadline=None)
@_com_exemplos
@given(compras=st.lists(COMPRA, min_size=1, max_size=12))
def test_propriedade_rfm(compras: list[Compra]) -> None:
    stats, rfm, mediana = _referencia(compras, REF_P)
    alvos = []
    for pseudo in sorted(rfm):
        cliente = int(pseudo[4:], 16)
        candidatas = sorted(
            {
                cat
                for c in compras
                if c.cliente == cliente
                for cat in c.categorias
                if cat is not None and stats.get(cat, (0,))[0] > 0
            }
        )
        if candidatas:
            alvos.append(_eleg(pseudo, candidatas[0]))
    con = _memoria(compras)
    outra = _memoria(compras, embaralhar=len(compras))
    try:
        a = s2.segmentar(
            _FonteMemoria(con),  # type: ignore[arg-type]
            data_referencia=REF_P,
            parametros=PARAMETROS,
            clientes=alvos,
        )
        b = s2.segmentar(
            _FonteMemoria(outra),  # type: ignore[arg-type]
            data_referencia=REF_P,
            parametros=PARAMETROS,
            clientes=list(reversed(alvos)),
        )
        sozinhos = [
            s2.segmentar(
                _FonteMemoria(con),  # type: ignore[arg-type]
                data_referencia=REF_P,
                parametros=PARAMETROS,
                clientes=[alvo],
            )[0]
            for alvo in alvos
        ]
    finally:
        con.close()
        outra.close()
    assert a == b == tuple(sozinhos)
    for r in a:
        recencia, frequencia, valor = rfm[r.cliente_pseudo]
        assert (r.recencia_dias, r.frequencia, r.valor) == (recencia, frequencia, valor)
        fim = stats[r.categoria_principal][2]
        assert fim is not None
        esperado = ("recente" if recencia <= fim else "antigo") + (
            "_alto_valor" if valor >= mediana else "_baixo_valor"
        )
        assert r.cluster_rfm == esperado
        _validar(r.como_dict())


# Apoio às Properties 24 e 25 (teste em propriedades/test_reativacao_deterministico.py).
# (Req 18.6, 18.9; premissa P4 da 19.1):
# para qualquer conjunto de compras, a categoria principal tem Janela_Tipica no S1 exatamente
# quando o S2 calcula a Janela_Tipica dela (n_janela > 0), então o S1 nunca libera um cliente cuja
# janela o S2 não consegue calcular.
@settings(max_examples=100, deadline=None)
@_com_exemplos
@given(compras=st.lists(COMPRA, min_size=1, max_size=12))
def test_propriedade_mesma_base_do_s1(compras: list[Compra]) -> None:
    con = _memoria(compras)
    try:
        fonte = _FonteMemoria(con)
        s1 = fonte.consultar(
            "reativacao_elegibilidade", {"data_referencia": REF_P, "cliente_pseudo": None}
        )
        stats = s2.estatisticas_por_categoria(fonte, REF_P)  # type: ignore[arg-type]
    finally:
        con.close()
    for linha in s1:
        cat = linha["categoria_principal"]
        tem = cat is not None and cat in stats and stats[cat].n_janela > 0
        assert bool(linha["categoria_tem_janela"]) == tem
