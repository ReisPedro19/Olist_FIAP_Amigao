"""Reativação S4 Oferta (tarefa 19.5; Req 19.1, 19.2, 19.3, 19.5, 19.15, 48.3; D-A1, D-A2).

Exemplos sobre um banco da Carga_CSV com CSVs mínimos (visões reais da Reativação e
``sinteticos_cupom`` real), com os valores calculados à mão, exemplos da REGRA pura e testes de
propriedade (Property 27, parte da oferta: critérios 19.1 a 19.3 e 19.5) contra uma referência
independente em Python. A Data_Referencia é argumento: nada lê a data atual nem o relógio. Sem
rede, sem credenciais.
"""

from __future__ import annotations

import ast
import dataclasses
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from itertools import pairwise
from pathlib import Path
from typing import Any

import duckdb
import pytest
from hypothesis import event, example, given, settings
from hypothesis import strategies as st
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from olist.agentes.reativacao import s4_oferta as s4
from olist.agentes.reativacao.s1_elegibilidade import ResultadoElegibilidade
from olist.agentes.reativacao.s3_agendador import ResultadoAgendador
from olist.dados.carga_csv import carregar
from olist.dados.repositorio import CONSULTAS_POR_AGENTE, ErroAcessoVisao, RepositorioDuckDB
from olist.dados.sinteticos import Cupom, carregar_sinteticos, ler_config
from olist.dados.visoes import VISOES_POR_AGENTE, ler_sql
from tests.dados.csv_util import escrever_csv, origem_vazia

RAIZ = Path(__file__).resolve().parents[2]
VALIDADOR = Draft202012Validator(
    json.loads((RAIZ / "contratos/subagentes/reativacao_s4_oferta.json").read_text("utf-8"))
)
_COMUM_CARD = json.loads((RAIZ / "contratos/esquema_card/comum.json").read_text("utf-8"))
_DECISOES = json.loads((RAIZ / "contratos/esquema_card/decisoes.json").read_text("utf-8"))
VALIDADOR_DECISOES = Draft202012Validator(
    _DECISOES,
    registry=Registry().with_resource(_COMUM_CARD["$id"], Resource.from_contents(_COMUM_CARD)),
)
PASTA_SQL = RAIZ / "src/olist/dados/sql"
REF = date(2018, 8, 20)
CHAVE = b"k" * 32
PARAMETROS = s4.ParametrosOferta(30)

A, B, C, D, E = (
    "beleza_saude",
    "cama_mesa_banho",
    "esporte_lazer",
    "moveis_decoracao",
    "informatica_acessorios",
)
PRODUTO = {A: "pa", B: "pb", C: "pc", D: "pd", E: "pe"}
PRECO = {A: "10.00", B: "50.00", C: "80.00", D: "20.00", E: "30.00"}


def _validar(saida: Mapping[str, Any]) -> None:
    erros = sorted(VALIDADOR.iter_errors(saida), key=str)
    assert not erros, [e.message for e in erros]


def _validar_decisoes(decisoes: list[dict[str, Any]]) -> None:
    erros = sorted(VALIDADOR_DECISOES.iter_errors(decisoes), key=str)
    assert not erros, [e.message for e in erros]


def _pseudo(n: int) -> str:
    return f"cp1_{n:032x}"


# Cenário (Data_Referencia 2018-08-20). Cada pedido tem um item por categoria, ao preço PRECO.
# - 30 clientes compram A e depois B; 30 compram A e depois C: n(A→B) = n(A→C) = 30. Empate em n;
#   gasto médio por pedido B = 50,00 e C = 80,00 → C vence pelo gasto médio (D-A1).
# - 29 clientes compram D e depois A: n(D→A) = 29 < 30 → sem cross-sell para D, cupom.
# - Casos da definição (A→E), só q4, q5, q6 e q7 contam → n(A→E) = 4:
#   q1: A e E no MESMO pedido (não conta); q2: E antes de A (não conta em A→E; conta em E→A);
#   q3: E depois da Data_Referencia (não conta); q4: A e depois E; q5: A, A, E (conta uma vez);
#   q6: A, E, E (conta uma vez); q7: A e E no mesmo instante, em pedidos diferentes: a ordem é
#   por order_id ("o_q7a" com A antes de "o_q7b" com E), então conta.
@dataclass(frozen=True)
class Pedido:
    cliente: str
    order_id: str
    momento: str
    categorias: tuple[str, ...]


def _cenario() -> tuple[Pedido, ...]:
    pedidos: list[Pedido] = []
    base = datetime(2018, 1, 1, 10)
    for i in range(30):
        t = base + timedelta(days=i)
        pedidos.append(Pedido(f"b{i}", f"o_b{i}_1", f"{t:%Y-%m-%d %H:%M:%S}", (A,)))
        pedidos.append(Pedido(f"b{i}", f"o_b{i}_2", f"{t + timedelta(days=40):%F %T}", (B,)))
        pedidos.append(Pedido(f"c{i}", f"o_c{i}_1", f"{t:%F %T}", (A,)))
        pedidos.append(Pedido(f"c{i}", f"o_c{i}_2", f"{t + timedelta(days=50):%F %T}", (C,)))
    for i in range(29):
        t = base + timedelta(days=i)
        pedidos.append(Pedido(f"d{i}", f"o_d{i}_1", f"{t:%F %T}", (D,)))
        pedidos.append(Pedido(f"d{i}", f"o_d{i}_2", f"{t + timedelta(days=20):%F %T}", (A,)))
    pedidos += [
        Pedido("q1", "o_q1_1", "2018-03-01 10:00:00", (A, E)),
        Pedido("q2", "o_q2_1", "2018-03-01 10:00:00", (E,)),
        Pedido("q2", "o_q2_2", "2018-03-05 10:00:00", (A,)),
        Pedido("q3", "o_q3_1", "2018-08-20 23:00:00", (A,)),
        Pedido("q3", "o_q3_2", "2018-08-21 00:00:00", (E,)),  # depois da Data_Referencia
        Pedido("q4", "o_q4_1", "2018-03-01 10:00:00", (A,)),
        Pedido("q4", "o_q4_2", "2018-03-02 10:00:00", (E,)),
        Pedido("q5", "o_q5_1", "2018-03-01 10:00:00", (A,)),
        Pedido("q5", "o_q5_2", "2018-03-02 10:00:00", (A,)),
        Pedido("q5", "o_q5_3", "2018-03-03 10:00:00", (E,)),
        Pedido("q6", "o_q6_1", "2018-03-01 10:00:00", (A,)),
        Pedido("q6", "o_q6_2", "2018-03-02 10:00:00", (E,)),
        Pedido("q6", "o_q6_3", "2018-03-03 10:00:00", (E,)),
        # mesmo instante: a ordem é por order_id ("o_q7a" antes de "o_q7b")
        Pedido("q7", "o_q7a", "2018-03-01 10:00:00", (A,)),
        Pedido("q7", "o_q7b", "2018-03-01 10:00:00", (E,)),
    ]
    return tuple(pedidos)


PEDIDOS = _cenario()

#: Alçadas de teste: s1 usa o padrão do YAML (piso 10, teto 50, 5 cupons).
ALCADAS_TESTE = (
    ("s_acima", Cupom(Decimal("20.00"), Decimal("10.00"), 5)),
    ("s_zerado", Cupom(Decimal("10.00"), Decimal("50.00"), 0)),
    ("s_ambos", Cupom(Decimal("20.00"), Decimal("10.00"), 0)),
    ("s_igual", Cupom(Decimal("15.00"), Decimal("15.00"), 1)),
)


def _montar(tmp_path: Path) -> Path:
    (tmp_path / "csv").mkdir(parents=True)
    o = origem_vazia(tmp_path / "csv")
    clientes = sorted({p.cliente for p in PEDIDOS})
    escrever_csv(o, "customers", *(f"c_{p.order_id},{p.cliente},01000,cidade,SP" for p in PEDIDOS))
    escrever_csv(o, "sellers", "s1,01000,sp,SP")
    escrever_csv(
        o, "products", *(f"{PRODUTO[c]},{c},10,20,1,100,10,10,10" for c in (A, B, C, D, E))
    )
    escrever_csv(
        o, "orders", *(f"{p.order_id},c_{p.order_id},delivered,{p.momento},,,," for p in PEDIDOS)
    )
    escrever_csv(
        o,
        "order_items",
        *(
            f"{p.order_id},{n},{PRODUTO[c]},s1,2018-08-05 00:00:00,{PRECO[c]},1.00"
            for p in PEDIDOS
            for n, c in enumerate(p.categorias, start=1)
        ),
    )
    assert clientes
    banco = tmp_path / "o.duckdb"
    carregar(o, banco=banco)
    config = dataclasses.replace(
        ler_config(RAIZ / "config" / "sinteticos.yaml"), cupom_por_seller=ALCADAS_TESTE
    )
    carregar_sinteticos(banco, config, CHAVE, REF)
    return banco


@pytest.fixture(scope="module")
def banco(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _montar(tmp_path_factory.mktemp("reativacao_s4"))


def _ofertar(banco: Path, entradas: Sequence[s4.EntradaOferta]) -> dict[str, s4.ResultadoOferta]:
    with RepositorioDuckDB("reativacao", banco) as fonte:
        resultados = s4.ofertar(
            fonte, data_referencia=REF, parametros=PARAMETROS, entradas=entradas
        )
    for r in resultados:
        _validar(r.como_dict())
        _validar_decisoes(r.decisoes())
    return {r.cliente_pseudo: r for r in resultados}


# ------------------------------------------------------------------------------ exemplos (SQL)


def test_coocorrencia_e_gasto_medio_por_categoria(banco: Path) -> None:
    """Req 19.1 (S4-P1, S4-P3): n = clientes distintos com a categoria de destino em pedido
    posterior ao primeiro com a origem. Mesmo pedido, compra anterior e compra depois da
    Data_Referencia não contam."""
    with RepositorioDuckDB("reativacao", banco) as fonte:
        por_origem = s4.coocorrencias(fonte, REF)
    resumo = {
        origem: {c.categoria: (c.n, c.gasto_medio) for c in candidatos}
        for origem, candidatos in por_origem.items()
    }
    assert resumo == {
        A: {
            B: (30, Decimal("50.00")),
            C: (30, Decimal("80.00")),
            E: (4, Decimal("30.00")),
        },
        D: {A: (29, Decimal("10.00"))},
        E: {A: (1, Decimal("10.00"))},
    }


def test_filtro_por_categoria_e_parametro(banco: Path) -> None:
    with RepositorioDuckDB("reativacao", banco) as fonte:
        todas = s4.coocorrencias(fonte, REF)
        so_d = s4.coocorrencias(fonte, REF, D)
    assert so_d == {D: todas[D]}


def test_nenhum_dado_futuro(banco: Path) -> None:
    """Com Data_Referencia antes das segundas compras, não há coocorrência (R-04)."""
    with RepositorioDuckDB("reativacao", banco) as fonte:
        assert s4.coocorrencias(fonte, date(2018, 1, 15)) == {}


# --------------------------------------------------------------------------- exemplos (S4)

CLIENTE_A, CLIENTE_D = _pseudo(1), _pseudo(2)


def test_cross_sell_empate_em_n_decidido_pelo_gasto_medio(banco: Path) -> None:
    """Req 19.1, D-A1 (Ex. empate por gasto médio): B e C com n = 30; C tem gasto médio maior."""
    saida = _ofertar(banco, [s4.EntradaOferta(CLIENTE_A, A, "s1")])[CLIENTE_A]
    assert saida.como_dict() == {
        "tipo": "cross_sell",
        "categoria_sugerida": C,
        "coocorrencia_n": 30,
        "cupom": None,
        "motivo": None,
    }
    assert saida.criterio == "gasto_medio"
    assert saida.decisoes() == [
        {"regra": "coocorrencia_cross_sell", "valor": 30, "limiar": 30, "resultado": "cross_sell"},
        {"regra": "desempate_cross_sell", "valor": 80, "limiar": None, "resultado": "gasto_medio"},
    ]


def test_n_29_cai_para_cupom_no_piso(banco: Path) -> None:
    """Req 19.1, 19.2, 19.15 (Ex. n = 29; nenhum elegível → cupom): cupom = piso da Alçada
    padrão de sinteticos_cupom (10, teto 50)."""
    saida = _ofertar(banco, [s4.EntradaOferta(CLIENTE_D, D, "s1")])[CLIENTE_D]
    assert saida.como_dict() == {
        "tipo": "cupom",
        "categoria_sugerida": None,
        "coocorrencia_n": 0,
        "cupom": {"valor_pct": 10, "piso": 10, "teto": 50},
        "motivo": None,
    }
    assert saida.decisoes() == [
        {
            "regra": "coocorrencia_cross_sell",
            "valor": 29,
            "limiar": 30,
            "resultado": "sem_cross_sell",
        },
        {"regra": "cupom_alcada", "valor": 10, "limiar": 50, "resultado": "piso_dentro_do_teto"},
        {"regra": "cupons_disponiveis", "valor": 5, "limiar": None, "resultado": "disponivel"},
    ]


def test_mesma_amostra_com_minimo_29_vira_cross_sell(banco: Path) -> None:
    """Borda n = 29 com coocorrencia_minima = 29: n >= limiar é elegível."""
    with RepositorioDuckDB("reativacao", banco) as fonte:
        (saida,) = s4.ofertar(
            fonte,
            data_referencia=REF,
            parametros=s4.ParametrosOferta(29),
            entradas=[s4.EntradaOferta(CLIENTE_D, D, "s1")],
        )
    assert (saida.tipo, saida.categoria_sugerida, saida.coocorrencia_n) == ("cross_sell", A, 29)
    assert saida.criterio == "maior_n"


@pytest.mark.parametrize(
    ("seller", "esperado", "decisoes_alcada"),
    [
        (
            "s_acima",
            {"tipo": "indisponivel", "cupom": None, "motivo": "acima_do_teto"},
            [{"regra": "cupom_alcada", "valor": 20, "limiar": 10, "resultado": "acima_do_teto"}],
        ),
        (
            "s_zerado",
            {"tipo": "indisponivel", "cupom": None, "motivo": "cupom_zerado"},
            [
                {
                    "regra": "cupom_alcada",
                    "valor": 10,
                    "limiar": 50,
                    "resultado": "piso_dentro_do_teto",
                },
                {
                    "regra": "cupons_disponiveis",
                    "valor": 0,
                    "limiar": None,
                    "resultado": "cupom_zerado",
                },
            ],
        ),
        (
            # piso > teto e sem cupons: acima_do_teto vence (S4-P5, ordem 19.3 antes de 19.5)
            "s_ambos",
            {"tipo": "indisponivel", "cupom": None, "motivo": "acima_do_teto"},
            [{"regra": "cupom_alcada", "valor": 20, "limiar": 10, "resultado": "acima_do_teto"}],
        ),
        (
            # piso = teto não excede: cupom no piso
            "s_igual",
            {"tipo": "cupom", "cupom": {"valor_pct": 15, "piso": 15, "teto": 15}, "motivo": None},
            [
                {
                    "regra": "cupom_alcada",
                    "valor": 15,
                    "limiar": 15,
                    "resultado": "piso_dentro_do_teto",
                },
                {
                    "regra": "cupons_disponiveis",
                    "valor": 1,
                    "limiar": None,
                    "resultado": "disponivel",
                },
            ],
        ),
    ],
)
def test_alcada_por_seller(
    banco: Path, seller: str, esperado: dict[str, Any], decisoes_alcada: list[dict[str, Any]]
) -> None:
    """Req 19.2, 19.3, 19.5, 19.15 (D-A2): Alçada do seller vinda só de sinteticos_cupom."""
    saida = _ofertar(banco, [s4.EntradaOferta(CLIENTE_D, D, seller)])[CLIENTE_D]
    assert saida.como_dict() == {"categoria_sugerida": None, "coocorrencia_n": 0, **esperado}
    assert saida.decisoes()[1:] == decisoes_alcada


def test_lote_igual_a_um_por_um(banco: Path) -> None:
    """A leitura em lote (sem filtro) e a filtrada por categoria/seller dão o mesmo resultado."""
    entradas = [
        s4.EntradaOferta(_pseudo(10), A, "s1"),
        s4.EntradaOferta(_pseudo(11), D, "s1"),
        s4.EntradaOferta(_pseudo(12), D, "s_acima"),
        s4.EntradaOferta(_pseudo(13), D, "s_zerado"),
        s4.EntradaOferta(_pseudo(14), E, "s_igual"),
    ]
    lote = _ofertar(banco, entradas)
    for e in entradas:
        assert _ofertar(banco, [e])[e.cliente_pseudo] == lote[e.cliente_pseudo]
    assert list(lote) == sorted(lote)
    assert s4.contagem_por_tipo(lote.values()) == {
        "cross_sell": 1,
        "cupom": 2,
        "indisponivel": 2,
        "acima_do_teto": 1,
        "cupom_zerado": 1,
    }
    texto = json.dumps(
        [r.como_dict() for r in lote.values()] + [r.decisoes() for r in lote.values()]
    )
    assert "cp1_" not in texto and "s_acima" not in texto


def test_seller_sem_alcada_falha_fechado(banco: Path) -> None:
    with pytest.raises(s4.ErroOferta, match="Alçada"):
        _ofertar(banco, [s4.EntradaOferta(CLIENTE_D, D, "s_inexistente")])


def test_cross_sell_nao_le_alcada(banco: Path) -> None:
    """Com cross-sell elegível o seller nem precisa de Alçada (o cupom não entra)."""
    saida = _ofertar(banco, [s4.EntradaOferta(CLIENTE_A, A, "s_inexistente")])[CLIENTE_A]
    assert saida.tipo == "cross_sell"


# ------------------------------------------------------------------- exemplos (REGRA pura)


def _cand(categoria: str, n: int, gasto: str | None = "100.00", pedidos: int = 1) -> Any:
    return s4.CandidatoCrossSell(categoria, n, None if gasto is None else Decimal(gasto), pedidos)


def test_borda_29_30() -> None:
    """Req 19.1 (Ex. n = 29/30): 30 é elegível, 29 não."""
    assert s4.escolher_cross_sell([_cand("x", 29)], 30) is None
    assert s4.escolher_cross_sell([_cand("x", 30)], 30) == (_cand("x", 30), "maior_n")


def test_maior_n_vence_mesmo_com_gasto_menor() -> None:
    escolha = s4.escolher_cross_sell([_cand("a", 31, "1.00"), _cand("b", 30, "999.00")], 30)
    assert escolha == (_cand("a", 31, "1.00"), "maior_n")


def test_empate_final_em_ordem_alfabetica() -> None:
    """D-A1 (Ex. empate final alfabético): mesmo n e mesmo gasto médio em centavos → ordem
    alfabética, qualquer que seja a ordem de chegada."""
    iguais = [_cand("zeta", 40, "10.00"), _cand("alfa", 40, "10.00"), _cand("beta", 40, "10.00")]
    assert s4.escolher_cross_sell(iguais, 30) == (_cand("alfa", 40, "10.00"), "alfabetica")
    assert s4.escolher_cross_sell(list(reversed(iguais)), 30) == (
        _cand("alfa", 40, "10.00"),
        "alfabetica",
    )
    # 20,01 / 2 = 10,005 → 10,01 vence 10,00 pelo gasto, apesar da ordem alfabética
    meio = [_cand("alfa", 40, "10.00"), _cand("beta", 40, "20.01", 2)]
    assert s4.escolher_cross_sell(meio, 30) == (_cand("beta", 40, "20.01", 2), "gasto_medio")
    # 20,00 / 2 = 10,00 empata com 10,00 → alfabética
    empate = [_cand("beta", 40, "20.00", 2), _cand("alfa", 40, "10.00")]
    assert s4.escolher_cross_sell(empate, 30) == (_cand("alfa", 40, "10.00"), "alfabetica")


def test_gasto_sem_preco_perde_o_desempate() -> None:
    escolha = s4.escolher_cross_sell([_cand("a", 40, None), _cand("b", 40, "0.00")], 30)
    assert escolha == (_cand("b", 40, "0.00"), "gasto_medio")


def test_decidir_alfabetica_registra_a_categoria() -> None:
    entrada = s4.EntradaOferta(CLIENTE_A, A, "s1")
    r = s4.decidir(
        entrada,
        data_referencia=REF,
        candidatos=[_cand("b", 40, "10.00"), _cand("c", 40, "10.00")],
        alcada=None,
        parametros=PARAMETROS,
    )
    assert r.decisoes()[1] == {
        "regra": "desempate_cross_sell",
        "valor": "b",
        "limiar": None,
        "resultado": "alfabetica",
    }
    _validar(r.como_dict())


def test_decidir_recusa_candidatos_incoerentes() -> None:
    entrada = s4.EntradaOferta(CLIENTE_A, A, "s1")
    for candidatos in ([_cand("b", 40), _cand("b", 41)], [_cand(A, 40)]):
        with pytest.raises(s4.ErroOferta):
            s4.decidir(
                entrada,
                data_referencia=REF,
                candidatos=candidatos,
                alcada=None,
                parametros=PARAMETROS,
            )
    with pytest.raises(ValueError, match="data_referencia"):
        s4.decidir(
            entrada,
            data_referencia=datetime(2018, 8, 20),  # type: ignore[arg-type]
            candidatos=[],
            alcada=None,
            parametros=PARAMETROS,
        )


# ------------------------------------------------------------------ entrada, contrato, config


def _s1(pseudo: str, elegivel: bool = True, categoria: str | None = A) -> ResultadoElegibilidade:
    return ResultadoElegibilidade(pseudo, elegivel, None if elegivel else "sem_opt_in", categoria)


def _s3(pseudo: str, motivo: Any = None) -> ResultadoAgendador:
    return ResultadoAgendador(
        cliente_pseudo=pseudo,
        data_referencia=REF,
        estado="aberta",
        janela_aberta=motivo != "janela_fechada",
        k=1,
        proximo_disparo=None,
        bloqueado_ate=None,
        motivo=motivo,
        ultima_compra=REF - timedelta(days=30),
        enviadas_no_mes=1 if motivo == "ja_enviado_no_mes" else 0,
    )


def test_entrada_so_aceita_cliente_liberado_pelo_s3() -> None:
    """O S4 não devolve ja_enviado_no_mes (decisão #193-P1): o cliente bloqueado pelo S3 nem
    entra no S4."""
    p = _pseudo(5)
    assert s4.EntradaOferta.de_etapas(_s1(p), _s3(p), seller_id="s1") == s4.EntradaOferta(
        p, A, "s1"
    )
    for motivo in ("ja_enviado_no_mes", "janela_fechada", "reclamacao_em_aberto"):
        with pytest.raises(s4.ErroOferta):
            s4.EntradaOferta.de_etapas(_s1(p), _s3(p, motivo), seller_id="s1")
    for s1 in (_s1(p, elegivel=False), _s1(p, categoria=None), _s1(_pseudo(6))):
        with pytest.raises(s4.ErroOferta):
            s4.EntradaOferta.de_etapas(s1, _s3(p), seller_id="s1")
    with pytest.raises(s4.ErroOferta, match="pseudônimo"):
        s4.EntradaOferta("cliente@exemplo.com", A, "s1")


def test_motivo_do_s4_nunca_e_ja_enviado_no_mes() -> None:
    assert "ja_enviado_no_mes" not in s4.PRECEDENCIA_ALCADA


def test_coocorrencia_minima_vem_da_configuracao() -> None:
    """Req 19.1, 48.2: o piso de 30 vem de oferta.coocorrencia_minima da configuração efetiva."""
    from olist.nucleo.configuracao.carregador import carregar_conjunto
    from olist.nucleo.configuracao.heranca import resolver

    efetiva = resolver(carregar_conjunto(RAIZ / "config", RAIZ / "contratos"), "reativacao")
    assert s4.ParametrosOferta.de_valores(efetiva.valores).coocorrencia_minima == 30
    ruins: list[Any] = [
        {},
        {"oferta": {}},
        {"oferta": {"coocorrencia_minima": "30"}},
        {"oferta": {"coocorrencia_minima": 30, "cupom": "teto_da_alcada"}},
    ]
    for ruim in ruins:
        with pytest.raises(s4.ErroOferta):
            s4.ParametrosOferta.de_valores(ruim)
    for invalido in (0, -1, True):
        with pytest.raises(s4.ErroOferta):
            s4.ParametrosOferta(invalido)


def test_alcada_so_dos_dados_sinteticos(banco: Path) -> None:
    """Req 19.15 (Ex 19.15 da matriz): a visão expõe a origem e o S4 só aceita 'sintetico'."""
    with RepositorioDuckDB("reativacao", banco) as fonte:
        assert fonte.colunas(s4.VISAO_CUPOM) == (
            "seller_id",
            "piso",
            "teto",
            "disponiveis",
            "origem",
        )
        assert {r["origem"] for r in fonte.ler(s4.VISAO_CUPOM)} == {"sintetico"}
        assert s4.alcadas(fonte, ["s1"])["s1"] == s4.Alcada(
            "s1", Decimal("10.00"), Decimal("50.00"), 5
        )
    linha = {"seller_id": "s1", "piso": Decimal(1), "teto": Decimal(2), "disponiveis": 1}
    with pytest.raises(s4.ErroOferta, match="Dados_Sinteticos"):
        s4.Alcada.de_linha({**linha, "origem": "olist"})
    for ruim in (
        {"piso": Decimal(101)},
        {"teto": Decimal(-1)},
        {"piso": 1.5},
        {"disponiveis": -1},
    ):
        with pytest.raises(s4.ErroOferta):
            s4.Alcada.de_linha({**linha, "origem": "sintetico", **ruim})


def test_consulta_e_visao_so_da_reativacao(banco: Path) -> None:
    assert CONSULTAS_POR_AGENTE["reativacao"][s4.CONSULTA] == "reativacao_oferta_coocorrencia.sql"
    assert "v_reativacao_cupom" in VISOES_POR_AGENTE["reativacao"]
    for outro in ("amigao", "reviews_alertas", "mercado"):
        with RepositorioDuckDB(outro, banco) as fonte:
            with pytest.raises(ErroAcessoVisao):
                fonte.consultar(s4.CONSULTA, {"data_referencia": REF, "categoria_origem": None})
            with pytest.raises(ErroAcessoVisao):
                fonte.ler(s4.VISAO_CUPOM)


def test_sql_le_so_visoes_da_reativacao_sem_avaliacao_nem_data_atual() -> None:
    """Req 18.13, 21.5, 26.9: só v_reativacao_pedido e v_reativacao_item; nada de review, now()
    ou current_date."""
    texto = (PASTA_SQL / "reativacao_oferta_coocorrencia.sql").read_text("utf-8").lower()
    codigo = "\n".join(linha.split("--")[0] for linha in texto.splitlines())
    for proibido in ("review", "now()", "current_date", "current_timestamp", "today()"):
        assert proibido not in codigo, proibido
    palavras = codigo.split()
    origens = {b.strip("(),;") for a, b in pairwise(palavras) if a in {"from", "join"}}
    ctes = set(re.findall(r"(\w+)\s+as\s*\(", codigo))
    assert origens - ctes - {""} == {"v_reativacao_pedido", "v_reativacao_item"}


def test_modulo_sem_relogio_nem_valor_literal_do_limiar() -> None:
    """Req 48.2, 26.9: nenhum literal 30 no código (só na configuração) e nenhum relógio."""
    fonte = (RAIZ / "src/olist/agentes/reativacao/s4_oferta.py").read_text("utf-8")
    arvore = ast.parse(fonte)
    inteiros = {
        n.value for n in ast.walk(arvore) if isinstance(n, ast.Constant) and type(n.value) is int
    }
    assert 30 not in inteiros
    nomes = {n.attr for n in ast.walk(arvore) if isinstance(n, ast.Attribute)}
    assert not nomes & {"today", "now", "utcnow", "time", "perf_counter"}


# ------------------------------------------------------------ propriedades (REGRA pura)

_CATS = st.sampled_from(["c0", "c1", "c2", "c3", "c4", "c5"])
_PCT = st.decimals(min_value=0, max_value=100, places=2, allow_nan=False, allow_infinity=False)


@st.composite
def _candidatos(draw: st.DrawFn) -> list[s4.CandidatoCrossSell]:
    nomes = draw(st.lists(_CATS, unique=True, max_size=6))
    return [
        s4.CandidatoCrossSell(
            nome,
            draw(st.integers(1, 6)),
            draw(st.none() | st.decimals(0, 50, places=2)),
            draw(st.integers(1, 3)),
        )
        for nome in nomes
    ]


def _referencia(
    candidatos: Sequence[s4.CandidatoCrossSell], minimo: int, alcada: s4.Alcada
) -> dict[str, Any]:
    """Referência independente da Property 27 (19.1 a 19.3, 19.5), passo a passo, sem o
    ``sort`` do módulo."""
    elegiveis = [c for c in candidatos if c.n >= minimo]
    if elegiveis:
        topo_n = max(c.n for c in elegiveis)
        com_n = [c for c in elegiveis if c.n == topo_n]

        def gasto(c: s4.CandidatoCrossSell) -> Decimal:
            if c.gasto_total is None:
                return Decimal(-1)
            return (c.gasto_total / c.n_pedidos).quantize(Decimal("0.01"), ROUND_HALF_UP)

        topo_g = max(gasto(c) for c in com_n)
        nome = min(c.categoria for c in com_n if gasto(c) == topo_g)
        return {
            "tipo": "cross_sell",
            "categoria_sugerida": nome,
            "coocorrencia_n": topo_n,
            "cupom": None,
            "motivo": None,
        }
    base = {"categoria_sugerida": None, "coocorrencia_n": 0}
    if alcada.piso > alcada.teto:
        return {**base, "tipo": "indisponivel", "cupom": None, "motivo": "acima_do_teto"}
    if alcada.disponiveis == 0:
        return {**base, "tipo": "indisponivel", "cupom": None, "motivo": "cupom_zerado"}
    v = {"valor_pct": alcada.piso, "piso": alcada.piso, "teto": alcada.teto}
    return {**base, "tipo": "cupom", "cupom": {k: float(x) for k, x in v.items()}, "motivo": None}


def _normalizar(saida: dict[str, Any]) -> dict[str, Any]:
    if saida["cupom"] is not None:
        saida = {**saida, "cupom": {k: float(v) for k, v in saida["cupom"].items()}}
    return saida


@settings(max_examples=300, deadline=None)
@given(
    candidatos=_candidatos(),
    minimo=st.integers(1, 6),
    piso=_PCT,
    teto=_PCT,
    disponiveis=st.integers(0, 3),
)
# bordas: n = minimo - 1 e n = minimo; empate em n e gasto (alfabética); piso = teto; piso > teto
@example(candidatos=[_cand("c1", 2)], minimo=3, piso=Decimal(10), teto=Decimal(50), disponiveis=1)
@example(candidatos=[_cand("c1", 3)], minimo=3, piso=Decimal(10), teto=Decimal(50), disponiveis=1)
@example(
    candidatos=[_cand("c2", 3, "5.00"), _cand("c1", 3, "5.00")],
    minimo=3,
    piso=Decimal(10),
    teto=Decimal(50),
    disponiveis=1,
)
@example(
    candidatos=[_cand("c1", 3, "5.00"), _cand("c2", 3, "5.01")],
    minimo=3,
    piso=Decimal(10),
    teto=Decimal(50),
    disponiveis=1,
)
# meio centavo: 20,01 / 2 = 10,005 → 10,01 (meio para cima) vence 10,00 pelo gasto médio
@example(
    candidatos=[_cand("c1", 3, "10.00"), _cand("c2", 3, "20.01", 2)],
    minimo=3,
    piso=Decimal(10),
    teto=Decimal(50),
    disponiveis=1,
)
@example(candidatos=[], minimo=1, piso=Decimal(15), teto=Decimal(15), disponiveis=1)
@example(candidatos=[], minimo=1, piso=Decimal("15.01"), teto=Decimal(15), disponiveis=1)
@example(candidatos=[], minimo=1, piso=Decimal(10), teto=Decimal(50), disponiveis=0)
@example(candidatos=[], minimo=1, piso=Decimal(60), teto=Decimal(50), disponiveis=0)
def test_propriedade_oferta_regra(
    candidatos: list[s4.CandidatoCrossSell],
    minimo: int,
    piso: Decimal,
    teto: Decimal,
    disponiveis: int,
) -> None:
    # Apoio à Property 27 (teste em propriedades/test_reativacao_deterministico.py).
    # Oferta, Alçada e limite mensal
    # (parte da oferta, critérios 19.1 a 19.3 e 19.5; a 19.6 consolida com o limite mensal do S3)
    alcada = s4.Alcada("s1", piso, teto, disponiveis)
    entrada = s4.EntradaOferta(CLIENTE_A, "principal", "s1")
    r = s4.decidir(
        entrada,
        data_referencia=REF,
        candidatos=candidatos,
        alcada=alcada,
        parametros=s4.ParametrosOferta(minimo),
    )
    saida = r.como_dict()
    event(f"{saida['tipo']}:{saida['motivo'] or r.criterio}")
    _validar(saida)
    _validar_decisoes(r.decisoes())
    assert _normalizar(saida) == _referencia(candidatos, minimo, alcada)
    assert saida["motivo"] != "ja_enviado_no_mes"
    assert r.decisoes()[0]["valor"] == max((c.n for c in candidatos), default=0)
    assert r.decisoes()[0]["limiar"] == minimo


# ---------------------------------------------- propriedade sobre o SQL (tabelas em memória)


class _FonteMemoria:
    """FonteConsulta sobre DuckDB em memória com tabelas no formato das visões da Reativação."""

    def __init__(self, con: duckdb.DuckDBPyConnection) -> None:
        self.con = con

    def consultar(self, nome: str, parametros: Mapping[str, object]) -> list[dict[str, Any]]:
        cursor = self.con.execute(ler_sql(CONSULTAS_POR_AGENTE["reativacao"][nome]), parametros)
        colunas = [d[0] for d in cursor.description]
        return [dict(zip(colunas, linha, strict=True)) for linha in cursor.fetchall()]

    def ler(
        self,
        visao: str,
        colunas: Sequence[str] | None = None,
        filtros: Mapping[str, object] | None = None,
    ) -> list[dict[str, Any]]:
        assert visao == s4.VISAO_CUPOM and colunas is None
        sql, args = f"SELECT * FROM {s4.VISAO_CUPOM}", []  # nosec B608 - nome constante
        if filtros:
            sql += " WHERE seller_id = ?"
            args = [filtros["seller_id"]]
        cursor = self.con.execute(sql, args)
        nomes = [d[0] for d in cursor.description]
        return [dict(zip(nomes, linha, strict=True)) for linha in cursor.fetchall()]


@dataclass(frozen=True)
class Compra:
    cliente: int
    dia: int  # dias depois de 2018-01-01; >= 60 fica depois da Data_Referencia da propriedade
    itens: tuple[tuple[str | None, Decimal | None], ...]


_REF_PROP = date(2018, 1, 1) + timedelta(days=59)
_ITEM = st.tuples(
    st.sampled_from(["c0", "c1", "c2", "c3", None]),
    st.none() | st.decimals(0, 99, places=2),
)
_COMPRAS = st.lists(
    st.builds(
        Compra,
        cliente=st.integers(0, 4),
        dia=st.integers(0, 64),
        itens=st.lists(_ITEM, min_size=1, max_size=3).map(tuple),
    ),
    min_size=6,
    max_size=30,
)


def _memoria(compras: Sequence[Compra], alcada: Cupom) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:")
    con.execute(
        "CREATE TABLE v_reativacao_pedido (order_id VARCHAR, cliente_pseudo VARCHAR, "
        "order_status VARCHAR, order_purchase_timestamp TIMESTAMP)"
    )
    con.execute(
        "CREATE TABLE v_reativacao_item (order_id VARCHAR, seller_id VARCHAR, "
        "categoria_canonica VARCHAR, price DECIMAL(12,2))"
    )
    con.execute(
        "CREATE TABLE v_reativacao_cupom (seller_id VARCHAR, piso DECIMAL(12,2), "
        "teto DECIMAL(12,2), disponiveis INTEGER, origem VARCHAR)"
    )
    con.execute(
        "INSERT INTO v_reativacao_cupom VALUES ('s1', ?, ?, ?, 'sintetico')",
        [alcada.piso, alcada.teto, alcada.disponiveis],
    )
    for n, c in enumerate(compras):
        oid = f"o{n:03d}"
        momento = datetime(2018, 1, 1, 12) + timedelta(days=c.dia)
        con.execute(
            "INSERT INTO v_reativacao_pedido VALUES (?, ?, 'delivered', ?)",
            [oid, _pseudo(c.cliente), momento],
        )
        for cat, preco in c.itens:
            con.execute("INSERT INTO v_reativacao_item VALUES (?, 's1', ?, ?)", [oid, cat, preco])
    return con


def _coocorrencia_referencia(compras: Sequence[Compra], origem: str) -> list[s4.CandidatoCrossSell]:
    """Coocorrência (S4-P1) e gasto médio (S4-P3) em Python puro, sobre as compras até a
    Data_Referencia, na ordem (momento, order_id)."""
    validas = [(c.dia, f"o{n:03d}", c) for n, c in enumerate(compras) if c.dia <= 59]
    por_cliente: dict[int, list[tuple[int, str, Compra]]] = {}
    for item in sorted(validas, key=lambda x: (x[0], x[1])):
        por_cliente.setdefault(item[2].cliente, []).append(item)
    clientes_por_destino: dict[str, set[int]] = {}
    for cliente, pedidos in por_cliente.items():
        cats = [{cat for cat, _ in p[2].itens if cat is not None} for p in pedidos]
        primeira = next((i for i, cs in enumerate(cats) if origem in cs), None)
        if primeira is None:
            continue
        for cs in cats[primeira + 1 :]:
            for destino in cs - {origem}:
                clientes_por_destino.setdefault(destino, set()).add(cliente)
    candidatos = []
    for destino, clientes in clientes_por_destino.items():
        precos = [
            p for _, _, c in validas for cat, p in c.itens if cat == destino and p is not None
        ]
        pedidos_cat = {oid for _, oid, c in validas if any(cat == destino for cat, _ in c.itens)}
        total = sum(precos, Decimal(0)) if precos else None
        candidatos.append(s4.CandidatoCrossSell(destino, len(clientes), total, len(pedidos_cat)))
    return candidatos


@settings(max_examples=150, deadline=None)
@given(
    compras=_COMPRAS,
    origem=st.sampled_from(["c0", "c1"]),
    minimo=st.integers(1, 3),
    piso=_PCT,
    teto=_PCT,
    disponiveis=st.integers(0, 2),
)
# borda n = minimo exato (2 clientes c0 → c1) e n = minimo - 1 (1 cliente), e compra após a ref
@example(
    compras=[
        Compra(0, 0, (("c0", Decimal(1)),)),
        Compra(0, 1, (("c1", Decimal(2)),)),
        Compra(1, 0, (("c0", Decimal(1)),)),
        Compra(1, 2, (("c1", Decimal(4)),)),
        Compra(2, 0, (("c0", Decimal(1)),)),
        Compra(2, 60, (("c1", Decimal(4)),)),
    ],
    origem="c0",
    minimo=2,
    piso=Decimal(10),
    teto=Decimal(50),
    disponiveis=1,
)
@example(
    compras=[Compra(0, 0, (("c0", Decimal(1)), ("c1", Decimal(1)))), Compra(1, 0, (("c0", None),))],
    origem="c0",
    minimo=1,
    piso=Decimal(10),
    teto=Decimal(5),
    disponiveis=0,
)
def test_propriedade_oferta_sobre_o_sql(
    compras: list[Compra],
    origem: str,
    minimo: int,
    piso: Decimal,
    teto: Decimal,
    disponiveis: int,
) -> None:
    # Apoio à Property 27 (teste em propriedades/test_reativacao_deterministico.py).
    # Oferta, Alçada e limite mensal
    # (parte da oferta, 19.1 a 19.3 e 19.5, com a coocorrência do SQL contra a referência)
    alcada = Cupom(piso, teto, disponiveis)
    con = _memoria(compras, alcada)
    try:
        fonte = _FonteMemoria(con)
        (r,) = s4.ofertar(
            fonte,  # type: ignore[arg-type]
            data_referencia=_REF_PROP,
            parametros=s4.ParametrosOferta(minimo),
            entradas=[s4.EntradaOferta(CLIENTE_A, origem, "s1")],
        )
        obtidos = sorted(
            s4.coocorrencias(fonte, _REF_PROP).get(origem, ()), key=lambda c: c.categoria
        )  # type: ignore[arg-type]
    finally:
        con.close()
    esperados = sorted(_coocorrencia_referencia(compras, origem), key=lambda c: c.categoria)
    assert obtidos == esperados
    event(f"{r.tipo}:{r.motivo or r.criterio}; candidatos={min(len(obtidos), 3)}")
    _validar(r.como_dict())
    assert _normalizar(r.como_dict()) == _referencia(
        esperados, minimo, s4.Alcada("s1", piso, teto, disponiveis)
    )
