"""``v_indicadores`` e ``indicador_snapshot`` (tarefa 21.3; Req 25.1, 25.2, 25.5, 25.6, 25.7, 25.17,
25.18). Exemplos com resultado conhecido, calculado à mão.

A conexão leva as Visões_Agente que a macro lê (como tabelas, com só as colunas usadas) e o Estado
em memória, migrado. Sem rede, sem credenciais e com a Data_Referencia fixa: nada usa a data atual.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime

import duckdb
import pytest

from olist.dados.estado import ErroEstado, preparar_estado
from olist.dados.indicadores import (
    LinhaIndicador,
    indicadores,
    registrar_snapshot,
    seller_na_carga,
)

REF = date(2018, 10, 17)
CHAVE_ID = "0123456789ab"
#: Corte de amostra que não suprime nada, para os exemplos pequenos calculados à mão.
SEM_CORTE = 1

ORDEM = [
    "recompra",
    "receita_recorrente",
    "nota_media_atrasados",
    "avaliacoes_baixas_sem_tratamento",
    "assinantes_ativos",
    "retencao_assinantes",
    "herfindahl_sellers",
    "recompra_coorte_30",
    "recompra_coorte_60",
    "recompra_coorte_90",
]

VISOES = (
    "CREATE TABLE v_reativacao_pedido (order_id VARCHAR, cliente_pseudo VARCHAR, "
    "order_status VARCHAR, order_purchase_timestamp TIMESTAMP)",
    "CREATE TABLE v_reativacao_pagamento (order_id VARCHAR, payment_value DECIMAL(12, 2))",
    "CREATE TABLE v_reviews_pedido (order_id VARCHAR, cliente_pseudo VARCHAR, "
    "order_status VARCHAR, order_purchase_timestamp TIMESTAMP, "
    "order_delivered_customer_date TIMESTAMP, order_estimated_delivery_date TIMESTAMP)",
    "CREATE TABLE v_reviews_avaliacao (review_id VARCHAR, order_id VARCHAR, "
    "review_score INTEGER, review_creation_date TIMESTAMP)",
    "CREATE TABLE v_mercado_demanda (order_id VARCHAR, seller_id VARCHAR, price DECIMAL(12, 2), "
    "order_purchase_timestamp TIMESTAMP)",
    "CREATE TABLE v_mercado_assinatura (seller_id VARCHAR, plano VARCHAR, ativo_desde DATE, "
    "ativo_ate DATE)",
    "CREATE TABLE v_mercado_seller (seller_id VARCHAR, seller_state VARCHAR)",
)


def _pseudo(i: int) -> str:
    return f"cp1_{i:032x}"


def _order(i: int) -> str:
    return f"{i:032x}"


@pytest.fixture
def con() -> Iterator[duckdb.DuckDBPyConnection]:
    c = duckdb.connect(":memory:")
    for ddl in VISOES:
        c.execute(ddl)
    preparar_estado(c, None, "demo")
    yield c
    c.close()


def _pedido(
    con: duckdb.DuckDBPyConnection,
    order: int,
    cliente: int,
    quando: datetime,
    *,
    pago: str = "10.00",
    status: str = "delivered",
    entregue: datetime | None = None,
    estimado: datetime | None = None,
) -> None:
    con.execute(
        "INSERT INTO v_reativacao_pedido VALUES (?, ?, ?, ?)",
        [_order(order), _pseudo(cliente), status, quando],
    )
    con.execute("INSERT INTO v_reativacao_pagamento VALUES (?, ?)", [_order(order), pago])
    con.execute(
        "INSERT INTO v_reviews_pedido VALUES (?, ?, ?, ?, ?, ?)",
        [_order(order), _pseudo(cliente), status, quando, entregue, estimado],
    )


def _nota(con: duckdb.DuckDBPyConnection, order: int, nota: int, em: datetime) -> None:
    con.execute(
        "INSERT INTO v_reviews_avaliacao VALUES (?, ?, ?, ?)",
        [f"r{order}-{nota}-{em:%Y%m%d}", _order(order), nota, em],
    )


def _caso(
    con: duckdb.DuckDBPyConnection,
    id_: str,
    order: int,
    aberto_em: datetime,
    resposta: datetime | None = None,
) -> None:
    con.execute(
        "INSERT INTO estado.caso_review VALUES (?, ?, ?, ?, 'aberto', 'media', 'aberto', ?, ?, "
        "'reativo', 'avaliacao', NULL, NULL)",
        [id_, _order(order), _pseudo(900), CHAVE_ID, aberto_em, resposta],
    )


def _venda(con: duckdb.DuckDBPyConnection, seller: str, preco: str, quando: datetime) -> None:
    con.execute(
        "INSERT INTO v_mercado_demanda VALUES (?, ?, ?, ?)", [f"o-{seller}", seller, preco, quando]
    )


def _assinatura(
    con: duckdb.DuckDBPyConnection, seller: str, desde: date, ate: date | None = None
) -> None:
    con.execute(
        "INSERT INTO v_mercado_assinatura VALUES (?, 'olist_plus', ?, ?)", [seller, desde, ate]
    )


def _por_id(linhas: list[LinhaIndicador]) -> dict[str, LinhaIndicador]:
    return {x.indicador: x for x in linhas}


# --------------------------------------------------------------------------- forma e corte


def test_dez_indicadores_na_ordem_do_catalogo_com_metas_e_corte(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """25.1, 25.2, 25.7: um item por indicador, na ordem fixa, período do mês da Data_Referencia,
    corte na Data_Referencia, metas de 12% e 20% e o texto do design nos demais."""
    linhas = indicadores(con, REF)
    assert [x.indicador for x in linhas] == ORDEM
    assert {x.periodo for x in linhas} == {"2018-10"}
    assert {x.data_referencia for x in linhas} == {REF}
    meta = {x.indicador: x.meta for x in linhas}
    assert meta["recompra"] == pytest.approx(0.12)
    assert meta["receita_recorrente"] == pytest.approx(0.20)
    assert meta["herfindahl_sellers"] == "a definir"
    agentes = {x.indicador: x.agente for x in linhas}
    assert agentes["avaliacoes_baixas_sem_tratamento"] == "reviews_alertas"
    assert agentes["herfindahl_sellers"] == "mercado"
    assert agentes["recompra_coorte_90"] == "reativacao"
    assert agentes["recompra"] is None


def test_banco_vazio_da_sem_base_e_contagem_zero(con: duckdb.DuckDBPyConnection) -> None:
    """Sem dados: toda taxa e nota nula com ``sem_base``; zero assinante é valor, não ausência."""
    linhas = _por_id(indicadores(con, REF))
    for nome, linha in linhas.items():
        if nome == "assinantes_ativos":
            assert (linha.valor, linha.motivo, linha.n) == (0.0, None, 0)
        else:
            assert (linha.valor, linha.motivo) == (None, "sem_base"), nome


def test_mes_do_periodo_corta_no_fim_do_mes_e_mes_futuro_nao_tem_medicao(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """25.7: o período de setembro mede até 30/09; outubro, até a Data_Referencia; novembro (depois
    da Data_Referencia) não tem medição."""
    _pedido(con, 1, 1, datetime(2018, 9, 10))
    _pedido(con, 2, 1, datetime(2018, 10, 5))
    _pedido(con, 3, 2, datetime(2018, 9, 12))
    _pedido(con, 4, 2, datetime(2018, 10, 20))  # depois da Data_Referencia: nunca entra
    setembro = _por_id(indicadores(con, REF, mes=date(2018, 9, 1), amostra_minima=SEM_CORTE))
    outubro = _por_id(indicadores(con, REF, mes=date(2018, 10, 1), amostra_minima=SEM_CORTE))
    assert setembro["recompra"].data_referencia == date(2018, 9, 30)
    assert (setembro["recompra"].n, setembro["recompra"].valor) == (2, 0.0)
    assert outubro["recompra"].data_referencia == REF
    assert (outubro["recompra"].n, outubro["recompra"].valor) == (2, 0.5)
    assert indicadores(con, REF, mes=date(2018, 11, 1)) == []


# --------------------------------------------------------------------------- 25.1, 25.2


def test_recompra_e_receita_recorrente_com_linha_de_base_sem_corte(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """25.1, 25.2, 25.8: no corte de setembro, o cliente 1 tem 2 pedidos e o 2 tem 1: recompra 1/2
    e receita 30/(30 + 50). A base usa o dataset inteiro: o cliente 2 recompra em outubro, então
    a base é 2/2 e 1,0 de receita, e não muda com o período."""
    _pedido(con, 1, 1, datetime(2018, 9, 1), pago="10.00")
    _pedido(con, 2, 1, datetime(2018, 9, 2), pago="20.00")
    _pedido(con, 3, 2, datetime(2018, 9, 3), pago="50.00")
    _pedido(con, 4, 2, datetime(2018, 10, 1), pago="20.00")
    linhas = _por_id(indicadores(con, REF, mes=date(2018, 9, 1), amostra_minima=SEM_CORTE))
    assert linhas["recompra"].valor == pytest.approx(0.5)
    assert linhas["receita_recorrente"].valor == pytest.approx(30 / 80)
    assert linhas["recompra"].base == pytest.approx(1.0)
    assert linhas["receita_recorrente"].base == pytest.approx(1.0)
    outra = _por_id(indicadores(con, date(2018, 9, 15), amostra_minima=SEM_CORTE))
    assert outra["recompra"].base == linhas["recompra"].base


def test_recompra_conta_order_id_distinto(con: duckdb.DuckDBPyConnection) -> None:
    """25.9: duas linhas do mesmo pedido não fazem recompra."""
    _pedido(con, 1, 1, datetime(2018, 9, 1))
    con.execute(
        "INSERT INTO v_reativacao_pedido VALUES (?, ?, 'delivered', ?)",
        [_order(1), _pseudo(1), datetime(2018, 9, 1)],
    )
    assert _por_id(indicadores(con, REF, amostra_minima=SEM_CORTE))["recompra"].valor == 0.0


# --------------------------------------------------------------------------- 25.6, 25.13


def test_nota_media_dos_atrasados_por_pedido_ate_o_corte(con: duckdb.DuckDBPyConnection) -> None:
    """25.6: só pedidos delivered com entrega depois da estimada; cada pedido entra com a média das
    suas notas criadas até o corte. Pedido no prazo, nota depois do corte e entrega depois do corte
    ficam fora. Base: dataset inteiro, então a nota de novembro entra nela."""
    atrasado = {"entregue": datetime(2018, 9, 10), "estimado": datetime(2018, 9, 5)}
    _pedido(con, 1, 1, datetime(2018, 9, 1), **atrasado)
    _nota(con, 1, 1, datetime(2018, 9, 11))
    _nota(con, 1, 2, datetime(2018, 9, 12))  # pedido 1: média 1,5
    _pedido(con, 2, 2, datetime(2018, 9, 1), **atrasado)
    _nota(con, 2, 4, datetime(2018, 9, 11))
    _nota(con, 2, 1, datetime(2018, 11, 1))  # depois do corte: só na base
    _pedido(
        con,
        3,
        3,
        datetime(2018, 9, 1),
        entregue=datetime(2018, 9, 4),
        estimado=atrasado["estimado"],
    )
    _nota(con, 3, 5, datetime(2018, 9, 5))  # no prazo
    _pedido(
        con,
        4,
        4,
        datetime(2018, 9, 1),
        entregue=datetime(2018, 10, 20),
        estimado=atrasado["estimado"],
    )
    _nota(con, 4, 1, datetime(2018, 10, 21))  # entregue depois do corte
    no_limite = datetime(2018, 9, 5)
    _pedido(con, 5, 5, datetime(2018, 9, 1), entregue=no_limite, estimado=no_limite)
    _nota(con, 5, 1, datetime(2018, 9, 6))  # entregue na hora estimada: no prazo
    linha = _por_id(indicadores(con, REF, amostra_minima=SEM_CORTE))["nota_media_atrasados"]
    assert linha.n == 2
    assert linha.valor == pytest.approx((1.5 + 4) / 2)
    assert linha.base == pytest.approx((1.5 + 2.5 + 1) / 3)


# --------------------------------------------------------------------------- 25.17, 25.18


def test_avaliacoes_baixas_sem_tratamento_pelos_casos(con: duckdb.DuckDBPyConnection) -> None:
    """25.18: casos com nota média até 2 sem primeira resposta até o corte ÷ casos com nota média
    até 2. Resposta depois do corte ainda não aconteceu (MA-P10). Base declarada 14% (25.17)."""
    for order, nota in ((1, 1), (2, 2), (3, 2), (4, 5)):
        _pedido(con, order, order, datetime(2018, 9, 1))
        _nota(con, order, nota, datetime(2018, 9, 2))
    _caso(con, "c1", 1, datetime(2018, 9, 3), resposta=datetime(2018, 9, 4))
    _caso(con, "c2", 2, datetime(2018, 9, 3))
    _caso(con, "c3", 3, datetime(2018, 9, 3), resposta=datetime(2018, 10, 30))
    _caso(con, "c4", 4, datetime(2018, 9, 3))  # nota 5: fora
    _caso(con, "c5", 1, datetime(2018, 10, 20))  # aberto depois da Data_Referencia
    linha = _por_id(indicadores(con, REF, amostra_minima=SEM_CORTE))[
        "avaliacoes_baixas_sem_tratamento"
    ]
    assert (linha.n, linha.valor) == (3, pytest.approx(2 / 3))
    assert linha.base == pytest.approx(0.14)


# --------------------------------------------------------------------------- 25.5 (Olist Plus)


def test_assinantes_ativos_e_retencao_no_mes(con: duckdb.DuckDBPyConnection) -> None:
    """25.5: s1 e s2 assinavam em 01/10; s2 encerrou em 10/10; s3 entrou em 05/10; s4 só em
    novembro; s5 encerra na própria Data_Referencia (o dia do fim ainda vale); s6 entrou em
    12/10. No corte (17/10): ativos s1, s3, s5 e s6; retenção: dos 3 de 01/10 (s1, s2, s5),
    2 continuam."""
    _assinatura(con, "s1", date(2018, 1, 1))
    _assinatura(con, "s2", date(2018, 1, 1), date(2018, 10, 10))
    _assinatura(con, "s3", date(2018, 10, 5))
    _assinatura(con, "s4", date(2018, 11, 1))
    _assinatura(con, "s5", date(2018, 1, 1), REF)
    _assinatura(con, "s6", date(2018, 10, 12))
    linhas = _por_id(indicadores(con, REF))
    assert (linhas["assinantes_ativos"].valor, linhas["assinantes_ativos"].n) == (4.0, 4)
    assert linhas["retencao_assinantes"].valor == pytest.approx(2 / 3)
    assert linhas["retencao_assinantes"].n == 3


def test_herfindahl_da_receita_por_seller_em_90_dias(con: duckdb.DuckDBPyConnection) -> None:
    """25.5: participações 0,75 e 0,25 dão 0,5625+0,0625 = 0,625. Venda de 91 dias antes e depois da
    Data_Referencia não entra. Seller não é Titular: sem supressão com amostra_minima padrão."""
    _venda(con, "s1", "30.00", datetime(2018, 10, 1))
    _venda(con, "s2", "10.00", datetime(2018, 7, 20))
    _venda(con, "s3", "99.00", datetime(2018, 7, 18))  # 91 dias antes
    _venda(con, "s4", "99.00", datetime(2018, 10, 18))  # depois da Data_Referencia
    linha = _por_id(indicadores(con, REF))["herfindahl_sellers"]
    assert (linha.n, linha.motivo) == (2, None)
    assert linha.valor == pytest.approx(0.625)


def test_recompra_por_coorte_de_30_60_e_90_dias(con: duckdb.DuckDBPyConnection) -> None:
    """25.5, IN-P5: para d dias, a coorte é quem fez a primeira compra em (ref - d - 30, ref - d].
    Com ref 17/10: coorte 30 = 18/08 a 17/09; 60 = 19/07 a 18/08; 90 = 19/06 a 19/07."""
    _pedido(con, 1, 1, datetime(2018, 9, 1, 10))
    _pedido(con, 2, 1, datetime(2018, 9, 20, 10))  # 19 dias: recompra em 30
    _pedido(con, 3, 2, datetime(2018, 9, 10, 10))  # sem segundo pedido
    _pedido(con, 4, 3, datetime(2018, 8, 1, 10))
    _pedido(con, 5, 3, datetime(2018, 9, 25, 10))  # 55 dias: recompra em 60
    _pedido(con, 6, 4, datetime(2018, 7, 1, 10))
    _pedido(con, 7, 4, datetime(2018, 10, 5, 10))  # 96 dias: fora dos 90
    linhas = _por_id(indicadores(con, REF, amostra_minima=SEM_CORTE))
    assert (linhas["recompra_coorte_30"].n, linhas["recompra_coorte_30"].valor) == (2, 0.5)
    assert (linhas["recompra_coorte_60"].n, linhas["recompra_coorte_60"].valor) == (1, 1.0)
    assert (linhas["recompra_coorte_90"].n, linhas["recompra_coorte_90"].valor) == (1, 0.0)


def test_supressao_de_celula_pequena_nos_indicadores_de_pessoas(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """22.11, MA-P15, IN-P6: com população de 1 a minimo - 1, os indicadores de cliente, pedido e
    caso saem nulos com ``amostra_baixa`` (e a base calculada também). Os de seller, não."""
    _pedido(
        con,
        1,
        1,
        datetime(2018, 9, 1),
        entregue=datetime(2018, 9, 10),
        estimado=datetime(2018, 9, 5),
    )
    _pedido(con, 2, 1, datetime(2018, 9, 20))
    _nota(con, 1, 1, datetime(2018, 9, 11))
    _caso(con, "c1", 1, datetime(2018, 9, 12))
    _venda(con, "s1", "10.00", datetime(2018, 10, 1))
    _assinatura(con, "s1", date(2018, 1, 1))
    linhas = _por_id(indicadores(con, REF, amostra_minima=30))
    for nome in (
        "recompra",
        "receita_recorrente",
        "nota_media_atrasados",
        "avaliacoes_baixas_sem_tratamento",
        "recompra_coorte_30",
    ):
        assert (linhas[nome].valor, linhas[nome].motivo) == (None, "amostra_baixa"), nome
    assert linhas["recompra"].base is None
    assert linhas["herfindahl_sellers"].valor == pytest.approx(1.0)
    assert linhas["assinantes_ativos"].valor == 1.0
    assert linhas["retencao_assinantes"].valor == 1.0
    com_corte_um = _por_id(indicadores(con, REF, amostra_minima=1))
    assert com_corte_um["recompra"].valor == 1.0


def test_saida_so_tem_agregados(con: duckdb.DuckDBPyConnection) -> None:
    """Nenhum ``cliente_pseudo``, ``order_id`` ou ``seller_id`` aparece na saída."""
    _pedido(con, 1, 1, datetime(2018, 9, 1))
    _venda(con, "seller-x", "10.00", datetime(2018, 10, 1))
    texto = repr(indicadores(con, REF, amostra_minima=SEM_CORTE))
    assert "cp1_" not in texto and _order(1) not in texto and "seller-x" not in texto


# --------------------------------------------------------------------------- erros e snapshot


def test_exige_o_estado_e_amostra_minima_positiva() -> None:
    c = duckdb.connect(":memory:")
    try:
        with pytest.raises(ErroEstado):
            indicadores(c, REF)
    finally:
        c.close()


def test_amostra_minima_invalida(con: duckdb.DuckDBPyConnection) -> None:
    with pytest.raises(ValueError, match="amostra_minima"):
        indicadores(con, REF, amostra_minima=0)


def test_registrar_snapshot_e_idempotente_e_guarda_base_e_meta(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """25.7: gravar duas vezes o mesmo período deixa uma linha por indicador. Base e meta ficam
    como número ou texto. Outro período soma linhas sem apagar as anteriores."""
    _pedido(con, 1, 1, datetime(2018, 9, 1))
    primeiro = registrar_snapshot(con, REF, amostra_minima=SEM_CORTE)
    segundo = registrar_snapshot(con, REF, amostra_minima=SEM_CORTE)
    assert primeiro == segundo
    gravadas = con.execute(
        "SELECT indicador, valor, motivo, base_valor, base_texto, meta_valor, meta_texto "
        "FROM estado.indicador_snapshot WHERE periodo = '2018-10' ORDER BY indicador"
    ).fetchall()
    assert len(gravadas) == len(ORDEM)
    por_id = {g[0]: g for g in gravadas}
    assert por_id["recompra"][1:] == (0.0, None, 0.0, None, 0.12, None)
    assert por_id["assinantes_ativos"][4:] == ("a calcular", None, "a definir")
    registrar_snapshot(con, REF, mes=date(2018, 9, 1), amostra_minima=SEM_CORTE)
    total = con.execute("SELECT count(*) FROM estado.indicador_snapshot").fetchone()
    assert total == (2 * len(ORDEM),)


def test_registrar_snapshot_desfaz_tudo_se_a_gravacao_falha(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """Uma linha fora do CHECK desfaz a transação: as linhas anteriores do período continuam."""
    registrar_snapshot(con, REF)
    con.execute("ALTER TABLE estado.indicador_snapshot ADD COLUMN extra INTEGER")
    with pytest.raises(duckdb.Error):
        registrar_snapshot(con, REF)
    total = con.execute("SELECT count(*) FROM estado.indicador_snapshot").fetchone()
    assert total == (len(ORDEM),)


def test_seller_na_carga(con: duckdb.DuckDBPyConnection) -> None:
    con.execute("INSERT INTO v_mercado_seller VALUES ('s1', 'SP')")
    assert seller_na_carga(con, "s1") is True
    assert seller_na_carga(con, "s2") is False
