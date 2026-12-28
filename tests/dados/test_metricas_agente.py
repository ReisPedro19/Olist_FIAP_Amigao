"""``v_metricas_agente`` e o acompanhamento dos grupos da Reativação (tarefa 21.1).

Requisitos 22.3, 22.6, 22.7, 25.3, 25.4 e 25.5. Exemplos com resultado conhecido, calculado à mão.
A conexão leva só as duas Visões_Agente que a macro lê (como tabelas) e o Estado em memória,
migrado. Sem rede, sem credenciais e com a Data_Referencia fixa: nada usa a data atual.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime

import duckdb
import pytest

from olist.dados.estado import ErroEstado, preparar_estado
from olist.dados.metricas_agente import (
    LinhaAcao,
    LinhaCard,
    LinhaFeedback,
    LinhaMetrica,
    _copiar,
    linha_do_card,
    metricas_agente,
)

REF = date(2018, 10, 17)
CHAVE_ID = "0123456789ab"
SEGREDO_ID = "abcdef012345"
PERIODO = f"gc1|0.1000|{SEGREDO_ID}"
OUT = date(2018, 10, 1)
#: Corte de amostra que não suprime nada, para os exemplos com grupos pequenos calculados à mão.
SEM_CORTE = 1


def _pseudo(i: int) -> str:
    return f"cp1_{i:032x}"


def _order(i: int) -> str:
    return f"{i:032x}"


@pytest.fixture
def con() -> Iterator[duckdb.DuckDBPyConnection]:
    c = duckdb.connect(":memory:")
    c.execute(
        "CREATE TABLE v_reviews_avaliacao (review_id VARCHAR, order_id VARCHAR, "
        "review_score INTEGER, review_creation_date TIMESTAMP)"
    )
    c.execute(
        "CREATE TABLE v_reativacao_pedido (order_id VARCHAR, cliente_pseudo VARCHAR, "
        "order_status VARCHAR, order_purchase_timestamp TIMESTAMP)"
    )
    preparar_estado(c, None, "demo")
    yield c
    c.close()


def _indice(linhas: list[LinhaMetrica]) -> dict[tuple[str, date, str | None, str], LinhaMetrica]:
    return {(m.agente, m.mes, m.grupo, m.metrica): m for m in linhas}


def _card(
    card_id: str,
    agente: str = "amigao",
    *,
    dia: date = REF,
    confianca: str = "alta",
    insuficiente: bool = False,
    n: int = 40,
    preco: bool = False,
    cupom: bool = False,
) -> LinhaCard:
    return LinhaCard(card_id, agente, dia, confianca, insuficiente, n, preco, cupom)


def _caso(
    con: duckdb.DuckDBPyConnection,
    id_: str,
    aberto_em: datetime,
    *,
    order: int | None = None,
    estado: str = "aberto",
    severidade: str = "media",
    tipo: str = "avaliacao",
    resposta: datetime | None = None,
) -> None:
    con.execute(
        "INSERT INTO estado.caso_review VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'reativo', ?, NULL, "
        "NULL)",
        [
            id_,
            None if order is None else _order(order),
            _pseudo(900),
            CHAVE_ID,
            estado,
            severidade,
            estado,
            aberto_em,
            resposta,
            tipo,
        ],
    )


def _nota(con: duckdb.DuckDBPyConnection, order: int, nota: int, em: datetime) -> None:
    con.execute(
        "INSERT INTO v_reviews_avaliacao VALUES (?, ?, ?, ?)",
        [f"r{order}{nota}", _order(order), nota, em],
    )


def _grupo(
    con: duckdb.DuckDBPyConnection,
    i: int,
    grupo: str,
    d0: date,
    *,
    proporcao: str = "0.1",
) -> None:
    con.execute(
        "INSERT INTO estado.grupo_reativacao "
        "VALUES (?, ?, ?, 'gc1', CAST(? AS DECIMAL(5, 4)), ?, ?)",
        [_pseudo(i), CHAVE_ID, grupo, proporcao, SEGREDO_ID, d0],
    )


def _pedido(con: duckdb.DuckDBPyConnection, i: int, quando: datetime) -> None:
    con.execute(
        "INSERT INTO v_reativacao_pedido VALUES (?, ?, 'delivered', ?)",
        [f"o{i}{quando:%Y%m%d}", _pseudo(i), quando],
    )


# --------------------------------------------------------------------------- Cards (22.3, 25.3)


def test_confianca_dados_insuficientes_e_amostra_do_amigao(con: duckdb.DuckDBPyConnection) -> None:
    """22.3, 25.3: distribuição da confiança, % com dados insuficientes e % com n >= 30."""
    cards = [
        _card("a1", confianca="alta", n=30),
        _card("a2", confianca="media", n=29),
        _card("a3", confianca="baixa", n=5, insuficiente=True),
        _card("a4", confianca="baixa", n=0, insuficiente=True),
    ]
    m = _indice(metricas_agente(con, REF, cards=cards))
    assert m["amigao", OUT, None, "confianca_alta"].valor == pytest.approx(0.25)
    assert m["amigao", OUT, None, "confianca_media"].valor == pytest.approx(0.25)
    assert m["amigao", OUT, None, "confianca_baixa"].valor == pytest.approx(0.5)
    assert m["amigao", OUT, None, "dados_insuficientes"][6:8] == (2, 4)
    assert m["amigao", OUT, None, "amostra_suficiente"][6:8] == (1, 4)


def test_amostra_minima_vem_do_parametro(con: duckdb.DuckDBPyConnection) -> None:
    """25.3: o corte de amostra é ``limites.amostra_minima``, não um número fixo."""
    cards = [_card("a1", n=30), _card("a2", n=29)]
    m = _indice(metricas_agente(con, REF, cards=cards, amostra_minima=29))
    assert m["amigao", OUT, None, "amostra_suficiente"].valor == 1.0


def test_precisao_conta_card_com_feedback_util(con: duckdb.DuckDBPyConnection) -> None:
    """22.3: Cards com feedback útil ÷ Cards com qualquer feedback. Card sem feedback fica fora."""
    cards = [_card(f"m{i}", "mercado") for i in range(4)]
    feedbacks = [
        LinhaFeedback("m0", "util"),
        LinhaFeedback("m0", "nao_util"),
        LinhaFeedback("m1", "nao_util"),
        LinhaFeedback("m2", "interesse"),
    ]
    m = _indice(metricas_agente(con, REF, cards=cards, feedbacks=feedbacks))
    precisao = m["mercado", OUT, None, "precisao"]
    assert (precisao.numerador, precisao.denominador) == (1, 3)
    assert precisao.valor == pytest.approx(1 / 3)


def test_adocao_ignora_acao_revertida_e_acao_nao_positiva(con: duckdb.DuckDBPyConnection) -> None:
    """22.3: ação positiva (aplicar_preco_sugerido, aprovar, seguir, registrar_interesse) ÷ Cards.
    A ação desfeita (13.8) não conta, nem ``ignorar`` ou ``escalar``."""
    cards = [_card(f"m{i}", "mercado") for i in range(5)]
    acoes = [
        LinhaAcao("m0", "seguir"),
        LinhaAcao("m1", "registrar_interesse"),
        LinhaAcao("m2", "seguir", revertida=True),
        LinhaAcao("m3", "ignorar"),
    ]
    m = _indice(metricas_agente(con, REF, cards=cards, acoes=acoes))
    assert m["mercado", OUT, None, "adocao"][6:8] == (2, 5)


def test_aceitacao_do_preco_so_sobre_cards_com_preco_alvo(con: duckdb.DuckDBPyConnection) -> None:
    """25.3: ``aplicar_preco_sugerido`` ÷ Cards com Preco_Alvo não nulo."""
    cards = [_card("a1", preco=True), _card("a2", preco=True), _card("a3", preco=False)]
    acoes = [LinhaAcao("a1", "aplicar_preco_sugerido"), LinhaAcao("a3", "aplicar_preco_sugerido")]
    m = _indice(metricas_agente(con, REF, cards=cards, acoes=acoes))
    assert m["amigao", OUT, None, "aceitacao_preco"][6:8] == (1, 2)


def test_adesao_ao_cupom_da_reativacao(con: duckdb.DuckDBPyConnection) -> None:
    """25.5: Cards da Reativação com cupom aprovados ÷ Cards com cupom."""
    cards = [
        _card("r1", "reativacao", cupom=True),
        _card("r2", "reativacao", cupom=True),
        _card("r3", "reativacao", cupom=False),
    ]
    acoes = [LinhaAcao("r1", "aprovar"), LinhaAcao("r3", "aprovar")]
    m = _indice(metricas_agente(con, REF, cards=cards, acoes=acoes))
    assert m["reativacao", OUT, None, "adesao_cupom"][6:8] == (1, 2)
    assert m["reativacao", OUT, None, "adocao"][6:8] == (2, 3)


def test_sem_feedback_devolve_sem_base(con: duckdb.DuckDBPyConnection) -> None:
    """Design: denominador zero devolve valor nulo com motivo ``sem_base``."""
    m = _indice(metricas_agente(con, REF, cards=[_card("a1")]))
    precisao = m["amigao", OUT, None, "precisao"]
    assert (precisao.valor, precisao.motivo, precisao.denominador) == (None, "sem_base", 0)
    assert m["amigao", OUT, None, "aceitacao_preco"].motivo == "sem_base"


def test_mes_do_card_e_corte_na_data_referencia(con: duckdb.DuckDBPyConnection) -> None:
    """Métricas por mês civil da Data_Referencia do Card. Card posterior à Data_Referencia sai."""
    cards = [
        _card("a1", dia=date(2018, 9, 30)),
        _card("a2", dia=date(2018, 10, 1)),
        _card("a3", dia=date(2018, 10, 18)),
    ]
    linhas = metricas_agente(con, REF, cards=cards)
    m = _indice(linhas)
    assert m["amigao", date(2018, 9, 1), None, "adocao"].denominador == 1
    assert m["amigao", OUT, None, "adocao"].denominador == 1
    assert {x.mes for x in linhas} == {date(2018, 9, 1), OUT}


# -------------------------------------------------------------------- Reviews_Alertas (22.3, 25.4)


def test_escalonamento_e_criticos_encaminhados(con: duckdb.DuckDBPyConnection) -> None:
    """22.3, 25.4: escalados ÷ casos; casos de severidade alta escalados ÷ casos de severidade
    alta."""
    _caso(con, "k1", datetime(2018, 10, 2), estado="escalado", severidade="alta")
    _caso(con, "k2", datetime(2018, 10, 3), severidade="alta")
    _caso(con, "k3", datetime(2018, 10, 4), estado="escalado")
    _caso(con, "k4", datetime(2018, 10, 5), estado="resolvido")
    _caso(con, "k5", datetime(2018, 10, 18), estado="escalado", severidade="alta")  # depois da ref
    m = _indice(metricas_agente(con, REF))
    assert m["reviews_alertas", OUT, None, "escalonamento"][6:8] == (2, 4)
    assert m["reviews_alertas", OUT, None, "criticos_encaminhados"][6:8] == (1, 2)


def test_tempo_ate_a_primeira_resposta(con: duckdb.DuckDBPyConnection) -> None:
    """25.4: média em horas entre ``aberto_em`` e ``primeira_resposta_em``. Resposta depois da
    Data_Referencia ainda não aconteceu."""
    _caso(con, "k1", datetime(2018, 10, 1, 8), resposta=datetime(2018, 10, 1, 10))
    _caso(con, "k2", datetime(2018, 10, 2, 8), resposta=datetime(2018, 10, 3, 2))
    _caso(con, "k3", datetime(2018, 10, 3, 8))
    _caso(con, "k4", datetime(2018, 10, 4, 8), resposta=datetime(2018, 10, 20, 8))
    m = _indice(metricas_agente(con, REF))
    tempo = m["reviews_alertas", OUT, None, "tempo_primeira_resposta"]
    assert (tempo.unidade, tempo.denominador) == ("horas", 2)
    assert tempo.valor == pytest.approx((2 + 18) / 2)


def test_tempo_sem_resposta_e_sem_base(con: duckdb.DuckDBPyConnection) -> None:
    _caso(con, "k1", datetime(2018, 10, 1, 8))
    tempo = _indice(metricas_agente(con, REF))[
        "reviews_alertas", OUT, None, "tempo_primeira_resposta"
    ]
    assert (tempo.valor, tempo.motivo) == (None, "sem_base")


def test_avaliacoes_baixas_tratadas(con: duckdb.DuckDBPyConnection) -> None:
    """25.4: casos com nota média do pedido de 1 a 2 e primeira resposta ÷ casos com nota 1 a 2."""
    _nota(con, 1, 1, datetime(2018, 9, 30))
    _nota(con, 2, 2, datetime(2018, 9, 30))
    _nota(con, 3, 1, datetime(2018, 9, 30))
    _nota(con, 3, 4, datetime(2018, 9, 30))  # média 2,5: não é baixa
    _nota(con, 4, 1, datetime(2018, 10, 20))  # nota depois da Data_Referencia
    _caso(con, "k1", datetime(2018, 10, 1), order=1, resposta=datetime(2018, 10, 2))
    _caso(con, "k2", datetime(2018, 10, 1), order=2)
    _caso(con, "k3", datetime(2018, 10, 1), order=3, resposta=datetime(2018, 10, 2))
    _caso(con, "k4", datetime(2018, 10, 1), order=4, resposta=datetime(2018, 10, 2))
    m = _indice(metricas_agente(con, REF))
    assert m["reviews_alertas", OUT, None, "avaliacoes_baixas_tratadas"][6:8] == (1, 2)


def test_atrasados_detectados_antes_da_nota(con: duckdb.DuckDBPyConnection) -> None:
    """25.4: pedidos com caso de atraso ou iminente aberto antes da primeira nota ÷ esses pedidos.
    Pedido sem nota até a Data_Referencia conta como detectado antes. Um pedido conta uma vez."""
    _nota(con, 1, 2, datetime(2018, 10, 10))
    _nota(con, 2, 2, datetime(2018, 10, 1))
    _nota(con, 4, 3, datetime(2018, 10, 30))  # depois da Data_Referencia: ainda sem nota
    _caso(con, "k1", datetime(2018, 10, 5), order=1, tipo="iminente")
    _caso(con, "k1b", datetime(2018, 10, 8), order=1, tipo="atraso")
    _caso(con, "k2", datetime(2018, 10, 5), order=2, tipo="atraso")
    _caso(con, "k3", datetime(2018, 10, 5), order=3, tipo="atraso")
    _caso(con, "k4", datetime(2018, 10, 5), order=4, tipo="atraso")
    _caso(con, "k5", datetime(2018, 10, 5), order=5, tipo="avaliacao")
    m = _indice(metricas_agente(con, REF))
    assert m["reviews_alertas", OUT, None, "atrasados_antes_da_nota"][6:8] == (3, 4)


# --------------------------------------------------------------------- Reativação (22.6, 22.7)


def test_compra_na_janela_de_90_dias(con: duckdb.DuckDBPyConnection) -> None:
    """22.7: compra = novo pedido do mesmo cliente em (d0, d0 + 90 dias]. O pedido do próprio d0 e
    o do dia 91 não contam."""
    d0 = date(2018, 6, 1)
    for i in range(1, 5):
        _grupo(con, i, "tratamento", d0)
    _pedido(con, 1, datetime(2018, 6, 1, 23))  # mesmo dia: já é histórico
    _pedido(con, 2, datetime(2018, 6, 2, 0))  # dia 1
    _pedido(con, 3, datetime(2018, 8, 30, 12))  # dia 90
    _pedido(con, 4, datetime(2018, 8, 31, 0))  # dia 91
    m = _indice(metricas_agente(con, REF, amostra_minima=SEM_CORTE))
    assert m["reativacao", date(2018, 6, 1), "tratamento", "compra"][6:8] == (2, 4)


def test_janela_cortada_na_data_referencia(con: duckdb.DuckDBPyConnection) -> None:
    """Nenhum desfecho depois da Data_Referencia entra, e a janela ainda aberta é informada."""
    d0 = date(2018, 9, 1)
    _grupo(con, 1, "tratamento", d0)
    _grupo(con, 2, "tratamento", date(2018, 6, 1))
    _pedido(con, 1, datetime(2018, 10, 20))
    m = _indice(metricas_agente(con, REF, amostra_minima=SEM_CORTE))
    assert m["reativacao", date(2018, 9, 1), "tratamento", "compra"][6:8] == (0, 1)
    assert m["reativacao", date(2018, 9, 1), "tratamento", "janela_aberta"].valor == 1.0
    assert m["reativacao", date(2018, 6, 1), "tratamento", "janela_aberta"].valor == 0.0
    linhas = metricas_agente(con, date(2018, 10, 25), amostra_minima=SEM_CORTE)
    m2 = _indice(linhas)
    assert m2["reativacao", date(2018, 9, 1), "tratamento", "compra"][6:8] == (1, 1)


def test_entrega_e_contato_confirmado(con: duckdb.DuckDBPyConnection) -> None:
    """22.7: entrega = mensagem do cliente em ``contato_confirmado``, aprovada na janela."""
    d0 = date(2018, 9, 1)
    for i in range(1, 4):
        _grupo(con, i, "tratamento", d0)
    for i, estado in ((1, "contato_confirmado"), (2, "aprovada"), (3, "sugerida")):
        con.execute(
            "INSERT INTO estado.reativacao_mensagem VALUES (?, ?, 's1', ?, ?, ?, NULL, ?, ?)",
            [
                f"c{i}",
                f"m{i}",
                _pseudo(i),
                CHAVE_ID,
                estado,
                None if estado == "sugerida" else d0,
                d0,
            ],
        )
    m = _indice(metricas_agente(con, REF, amostra_minima=SEM_CORTE))
    assert m["reativacao", date(2018, 9, 1), "tratamento", "entrega"][6:8] == (1, 3)


def test_opt_out_por_grupo(con: duckdb.DuckDBPyConnection) -> None:
    """22.7: opt-out registrado na janela, por grupo. O registrado antes de d0 não conta."""
    d0 = date(2018, 9, 1)
    _grupo(con, 1, "tratamento", d0)
    _grupo(con, 2, "controle", d0)
    _grupo(con, 3, "controle", d0)
    for i, ts in (
        (1, datetime(2018, 9, 1, 9)),
        (2, datetime(2018, 10, 1)),
        (3, datetime(2018, 8, 1)),
    ):
        con.execute(
            "INSERT INTO estado.opt_out VALUES (?, ?, ?, 'cliente', 'seller_1')",
            [_pseudo(i), CHAVE_ID, ts],
        )
    m = _indice(metricas_agente(con, REF, amostra_minima=SEM_CORTE))
    assert m["reativacao", date(2018, 9, 1), "tratamento", "opt_out"][6:8] == (1, 1)
    assert m["reativacao", date(2018, 9, 1), "controle", "opt_out"][6:8] == (1, 2)


def test_ganho_incremental_e_clique_sem_fonte(con: duckdb.DuckDBPyConnection) -> None:
    """22.6, 22.7: ganho = compra do tratamento menos a do controle. Clique não tem fonte."""
    d0 = date(2018, 6, 1)
    for i in range(1, 5):
        _grupo(con, i, "tratamento", d0)
    for i in range(5, 10):
        _grupo(con, i, "controle", d0)
    for i in (1, 2, 3, 5):
        _pedido(con, i, datetime(2018, 7, 1))
    linhas = metricas_agente(con, REF, amostra_minima=SEM_CORTE)
    m = _indice(linhas)
    mes = date(2018, 6, 1)
    assert m["reativacao", mes, "tratamento", "clientes"].valor == 4
    assert m["reativacao", mes, "controle", "clientes"].valor == 5
    ganho = m["reativacao", mes, None, "ganho_incremental"]
    assert (ganho.periodo, ganho.unidade) == (PERIODO, "diferenca")
    assert ganho.valor == pytest.approx(3 / 4 - 1 / 5)
    clique = m["reativacao", mes, "controle", "clique"]
    assert (clique.valor, clique.motivo) == (None, "sem_fonte")


def test_grupo_vazio_sai_sem_base_e_ganho_nulo(con: duckdb.DuckDBPyConnection) -> None:
    """O controle sem cliente no mês aparece com ``sem_base``, e o ganho fica nulo."""
    _grupo(con, 1, "tratamento", date(2018, 6, 1))
    m = _indice(metricas_agente(con, REF, amostra_minima=SEM_CORTE))
    mes = date(2018, 6, 1)
    assert m["reativacao", mes, "controle", "compra"].motivo == "sem_base"
    ganho = m["reativacao", mes, None, "ganho_incremental"]
    assert (ganho.valor, ganho.motivo) == (None, "sem_base")


def test_grupo_abaixo_do_minimo_suprime_desfechos(con: duckdb.DuckDBPyConnection) -> None:
    """22.11, 22.6: com o controle de 1 cliente e ``amostra_minima`` 30, nenhum desfecho do
    controle sai (o pseudônimo está no evento ``grupo_controle`` do Log_Estruturado). Numerador e
    valor ficam nulos com ``amostra_baixa``, o ganho também, e a contagem de clientes continua."""
    d0 = date(2018, 6, 1)
    mes = date(2018, 6, 1)
    for i in range(1, 31):
        _grupo(con, i, "tratamento", d0)
    _grupo(con, 99, "controle", d0)
    for i in (1, 2, 99):
        _pedido(con, i, datetime(2018, 7, 1))
    con.execute(
        "INSERT INTO estado.opt_out VALUES (?, ?, ?, 'cliente', 'seller_1')",
        [_pseudo(99), CHAVE_ID, datetime(2018, 6, 10)],
    )
    m = _indice(metricas_agente(con, REF, amostra_minima=30))
    for metrica in ("entrega", "compra", "opt_out", "janela_aberta"):
        controle = m["reativacao", mes, "controle", metrica]
        assert (controle.numerador, controle.denominador, controle.valor, controle.motivo) == (
            None,
            1,
            None,
            "amostra_baixa",
        ), metrica
    assert m["reativacao", mes, "controle", "clientes"].valor == 1
    tratamento = m["reativacao", mes, "tratamento", "compra"]
    assert (tratamento.numerador, tratamento.denominador, tratamento.motivo) == (2, 30, None)
    assert tratamento.valor == pytest.approx(2 / 30)
    ganho = m["reativacao", mes, None, "ganho_incremental"]
    assert (ganho.valor, ganho.motivo) == (None, "amostra_baixa")


def test_tratamento_abaixo_do_minimo_tambem_anula_o_ganho(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """22.6: basta um grupo abaixo do mínimo para o ganho sair nulo com ``amostra_baixa``."""
    d0 = date(2018, 6, 1)
    for i in range(1, 3):
        _grupo(con, i, "tratamento", d0)
    for i in range(3, 6):
        _grupo(con, i, "controle", d0)
    m = _indice(metricas_agente(con, REF, amostra_minima=3))
    mes = date(2018, 6, 1)
    assert m["reativacao", mes, "tratamento", "compra"].motivo == "amostra_baixa"
    assert m["reativacao", mes, "controle", "compra"][6:10] == (0, 3, 0.0, None)
    ganho = m["reativacao", mes, None, "ganho_incremental"]
    assert (ganho.valor, ganho.motivo) == (None, "amostra_baixa")


def test_periodos_de_medicao_ficam_separados(con: duckdb.DuckDBPyConnection) -> None:
    """22.10: trocar a proporção abre outro período, medido à parte."""
    d0 = date(2018, 6, 1)
    _grupo(con, 1, "tratamento", d0)
    _grupo(con, 1, "controle", d0, proporcao="0.2")
    linhas = [x for x in metricas_agente(con, REF) if x.metrica == "clientes"]
    assert {(x.periodo, x.grupo, x.valor) for x in linhas} == {
        (PERIODO, "tratamento", 1),
        (PERIODO, "controle", 0),
        (f"gc1|0.2000|{SEGREDO_ID}", "tratamento", 0),
        (f"gc1|0.2000|{SEGREDO_ID}", "controle", 1),
    }


# ------------------------------------------------------------------------------ invariantes


def test_taxas_em_zero_a_um_e_nulas_com_motivo(con: duckdb.DuckDBPyConnection) -> None:
    """Design: toda taxa em [0, 1]; valor nulo sempre com motivo."""
    _grupo(con, 1, "tratamento", date(2018, 6, 1))
    _grupo(con, 2, "controle", date(2018, 6, 1))
    _pedido(con, 2, datetime(2018, 7, 1))
    _caso(con, "k1", datetime(2018, 10, 1), estado="escalado", resposta=datetime(2018, 10, 1, 1))
    cards = [_card("a1", preco=True), _card("r1", "reativacao", cupom=True)]
    linhas = metricas_agente(con, REF, cards=cards, feedbacks=[LinhaFeedback("a1", "util")])
    assert linhas
    for x in linhas:
        if x.valor is None:
            assert x.motivo in {"sem_base", "sem_fonte", "amostra_baixa"}
        elif x.unidade == "taxa":
            assert 0.0 <= x.valor <= 1.0
            assert x.numerador is not None and x.denominador
            assert x.valor == pytest.approx(x.numerador / x.denominador)
        elif x.unidade == "diferenca":
            assert -1.0 <= x.valor <= 1.0


def test_sem_dados_devolve_lista_vazia(con: duckdb.DuckDBPyConnection) -> None:
    assert metricas_agente(con, REF) == []


def test_nada_fica_na_conexao_nem_no_estado(con: duckdb.DuckDBPyConnection) -> None:
    """As tabelas e macros TEMP vivem no cursor da chamada. O Estado não ganha tabela."""
    antes = con.execute(
        "SELECT table_catalog, table_name FROM information_schema.tables ORDER BY ALL"
    ).fetchall()
    primeira = metricas_agente(con, REF, cards=[_card("a1")])
    depois = con.execute(
        "SELECT table_catalog, table_name FROM information_schema.tables ORDER BY ALL"
    ).fetchall()
    assert antes == depois
    assert metricas_agente(con, REF) == []  # a segunda chamada não vê os Cards da primeira
    assert primeira


def test_exige_o_estado() -> None:
    sem_estado = duckdb.connect(":memory:")
    try:
        with pytest.raises(ErroEstado):
            metricas_agente(sem_estado, REF)
    finally:
        sem_estado.close()


def test_amostra_minima_invalida(con: duckdb.DuckDBPyConnection) -> None:
    with pytest.raises(ValueError, match="amostra_minima"):
        metricas_agente(con, REF, amostra_minima=0)


# --------------------------------------------------------------------------------- linha_do_card


def _card_dict(agente: str, corpo: dict[str, object]) -> dict[str, object]:
    return {
        "card_id": "c1",
        "agente": agente,
        "data_referencia": "2018-10-17",
        "confianca": "media",
        "dados_insuficientes": False,
        "n": 31,
        "corpo": corpo,
    }


def test_linha_do_card_amigao_e_reativacao() -> None:
    amigao = linha_do_card(_card_dict("amigao", {"preco_alvo": 10.5}))
    assert amigao == LinhaCard("c1", "amigao", REF, "media", False, 31, True, False)
    sem_preco = linha_do_card(_card_dict("amigao", {"preco_alvo": None}))
    assert not sem_preco.preco_alvo_presente
    reativacao = linha_do_card(_card_dict("reativacao", {"oferta": {"tipo": "cupom"}}))
    assert (reativacao.oferta_cupom, reativacao.preco_alvo_presente) == (True, False)
    cross = linha_do_card(_card_dict("reativacao", {"oferta": {"tipo": "cross_sell"}}))
    assert not cross.oferta_cupom
    mercado = linha_do_card(_card_dict("mercado", {"preco_alvo": 1, "oferta": {"tipo": "cupom"}}))
    assert (mercado.preco_alvo_presente, mercado.oferta_cupom) == (False, False)


def test_copiar_recusa_tabela_fora_das_entradas(con: duckdb.DuckDBPyConnection) -> None:
    """A tabela do INSERT é conferida contra ``TABELAS_DE_ENTRADA``, não só por comentário."""
    with con.cursor() as cursor, pytest.raises(ValueError, match="tabela de entrada"):
        _copiar(cursor, "estado.opt_out", [("x",)])
