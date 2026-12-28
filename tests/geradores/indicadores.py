"""Geradores e oráculos da Property 53 (tarefas 21.3 e 21.6): indicadores e linhas de base.

Cobrem a linha "Indicadores" da tabela "Geradores principais" do design: clientes com 1 a N
pedidos, pagamentos, avaliações de 1 a 5, atrasos, sellers com receitas empatadas e casos com e sem
primeira resposta.

- ``cenarios``, ``conexao_indicadores`` e ``oraculo_indicadores`` (vindos da tarefa 21.3): pedidos,
  notas e casos nas Visões_Agente que ``v_indicadores`` lê, com a Data_Referencia e o mês sorteados.
- ``bases``, ``conexao_bruta`` e ``oraculo_linhas_base`` (tarefa 21.6): as cinco tabelas da
  Carga_CSV que ``v_linhas_base`` lê, com os tipos reais de ``dados.tipos.COLUNAS_TIPADAS``.
  O gerador força empates: mais de um ``customer_id`` por ``customer_unique_id``, entrega igual à
  estimativa ao segundo, pedido com duas avaliações, sellers com a mesma soma de ``price``, preço e
  pagamento zero e pedidos fora de ``delivered``.

Os oráculos refazem as fórmulas dos critérios 25.1, 25.2, 25.6, 25.9 a 25.16 e 25.18 em Python
puro, com ``Fraction``, sem importar SQL da produção. Nenhum gerador lê a data atual nem abre rede.
"""

from __future__ import annotations

import calendar
import math
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from typing import Final

import duckdb
import pytest
from hypothesis import strategies as st

from olist.dados.estado import preparar_estado
from olist.dados.tipos import COLUNAS_TIPADAS
from olist.dados.visoes import ler_sql
from tests.dados.test_indicadores import VISOES

CHAVE_ID: Final = "0123456789ab"
INICIO: Final = date(2018, 1, 1)

Resultado = tuple[float | None, str | None]


def pseudo(i: int) -> str:
    return f"cp1_{i:032x}"


def order_id(i: int) -> str:
    return f"{i:032x}"


# --------------------------------------------------------------------------- v_indicadores (21.3)


@dataclass(frozen=True)
class Pedido:
    order: int
    cliente: int
    comprado: datetime
    pago_centavos: int
    entregue: datetime | None
    estimado: datetime


@dataclass(frozen=True)
class Nota:
    order: int
    nota: int
    criada: datetime


@dataclass(frozen=True)
class Caso:
    id_: str
    order: int
    aberto: datetime
    resposta: datetime | None


@dataclass(frozen=True)
class Cenario:
    pedidos: tuple[Pedido, ...]
    notas: tuple[Nota, ...]
    casos: tuple[Caso, ...]
    ref: date
    mes: date
    minimo: int


def _instante(dias: int, hora: int) -> datetime:
    return datetime.combine(INICIO + timedelta(days=dias), datetime.min.time()) + timedelta(
        hours=hora
    )


@st.composite
def cenarios(draw: st.DrawFn) -> Cenario:
    n_clientes = draw(st.integers(1, 6))
    n_pedidos = draw(st.integers(1, 10))
    pedidos = []
    for order in range(n_pedidos):
        dias = draw(st.integers(0, 150))
        compra = _instante(dias, draw(st.integers(0, 23)))
        estimado = compra + timedelta(days=draw(st.integers(1, 20)))
        entregue = (
            None
            if draw(st.booleans()) and draw(st.booleans())
            else compra + timedelta(days=draw(st.integers(0, 30)), hours=draw(st.integers(0, 23)))
        )
        pedidos.append(
            Pedido(
                order,
                draw(st.integers(0, n_clientes - 1)),
                compra,
                draw(st.integers(0, 50_000)),
                entregue,
                estimado,
            )
        )
    # Notas e casos perto da compra do pedido, para o corte cair antes e depois deles.
    notas = []
    for _ in range(draw(st.integers(0, 12))):
        alvo = draw(st.sampled_from(pedidos))
        criada = alvo.comprado + timedelta(days=draw(st.integers(0, 40)))
        notas.append(Nota(alvo.order, draw(st.sampled_from([1, 1, 2, 2, 3, 4, 5])), criada))
    casos = []
    avaliados = sorted({n.order for n in notas}) or [p.order for p in pedidos]
    for i in range(draw(st.integers(0, 6))):
        alvo = pedidos[draw(st.sampled_from(avaliados))]
        aberto = alvo.comprado + timedelta(days=draw(st.integers(0, 40)), hours=9)
        resposta = (
            aberto + timedelta(days=draw(st.integers(0, 40))) if draw(st.booleans()) else None
        )
        casos.append(Caso(f"caso-{i}", alvo.order, aberto, resposta))
    ref = INICIO + timedelta(days=draw(st.integers(90, 220)))
    mes = (ref if draw(st.booleans()) else draw(st.dates(min_value=INICIO, max_value=ref))).replace(
        day=1
    )
    return Cenario(tuple(pedidos), tuple(notas), tuple(casos), ref, mes, draw(st.integers(1, 3)))


@contextmanager
def conexao_indicadores(c: Cenario) -> Iterator[duckdb.DuckDBPyConnection]:
    """Visões_Agente como tabelas, só com as colunas que ``v_indicadores`` lê, e o Estado."""
    con = duckdb.connect(":memory:")
    try:
        for ddl in VISOES:
            con.execute(ddl)
        preparar_estado(con, None, "demo")
        for p in c.pedidos:
            con.execute(
                "INSERT INTO v_reativacao_pedido VALUES (?, ?, 'delivered', ?)",
                [order_id(p.order), pseudo(p.cliente), p.comprado],
            )
            con.execute(
                "INSERT INTO v_reativacao_pagamento VALUES (?, CAST(? AS DECIMAL(12, 2)) / 100)",
                [order_id(p.order), p.pago_centavos],
            )
            con.execute(
                "INSERT INTO v_reviews_pedido VALUES (?, ?, 'delivered', ?, ?, ?)",
                [order_id(p.order), pseudo(p.cliente), p.comprado, p.entregue, p.estimado],
            )
        for i, n in enumerate(c.notas):
            con.execute(
                "INSERT INTO v_reviews_avaliacao VALUES (?, ?, ?, ?)",
                [f"r{i}", order_id(n.order), n.nota, n.criada],
            )
        for k in c.casos:
            con.execute(
                "INSERT INTO estado.caso_review VALUES (?, ?, ?, ?, 'aberto', 'media', 'aberto', "
                "?, ?, 'reativo', 'avaliacao', NULL, NULL)",
                [k.id_, order_id(k.order), pseudo(900), CHAVE_ID, k.aberto, k.resposta],
            )
        yield con
    finally:
        con.close()


def _taxa(num: Fraction, den: Fraction, pop: int, minimo: int) -> Resultado:
    if pop == 0 or den == 0:
        return None, "sem_base"
    if pop < minimo:
        return None, "amostra_baixa"
    return float(num / den), None


def oraculo_indicadores(c: Cenario, corte: date | None) -> dict[str, Resultado]:
    """Os quatro indicadores com o corte (inclusive) ou sem corte (linha de base)."""

    def ate(instante: datetime | None) -> bool:
        return instante is not None and (corte is None or instante.date() <= corte)

    pedidos = [p for p in c.pedidos if ate(p.comprado)]
    por_cliente: dict[int, set[int]] = {}
    for p in pedidos:
        por_cliente.setdefault(p.cliente, set()).add(p.order)
    recorrentes = {k for k, v in por_cliente.items() if len(v) > 1}
    pop = len(por_cliente)
    recompra = _taxa(Fraction(len(recorrentes)), Fraction(pop), pop, c.minimo)
    total = Fraction(sum(p.pago_centavos for p in pedidos))
    recorrente = Fraction(sum(p.pago_centavos for p in pedidos if p.cliente in recorrentes))
    receita = _taxa(recorrente, total, pop, c.minimo)

    notas: dict[int, list[int]] = {}
    for n in c.notas:
        if ate(n.criada):
            notas.setdefault(n.order, []).append(n.nota)
    media = {o: Fraction(sum(v), len(v)) for o, v in notas.items()}
    atrasados = [
        media[p.order]
        for p in c.pedidos
        if p.order in media
        and p.entregue is not None
        and p.entregue > p.estimado
        and (corte is None or p.entregue.date() <= corte)
    ]
    if not atrasados:
        nota: Resultado = (None, "sem_base")
    elif len(atrasados) < c.minimo:
        nota = (None, "amostra_baixa")
    else:
        nota = (float(sum(atrasados) / len(atrasados)), None)

    baixos = [k for k in c.casos if ate(k.aberto) and k.order in media and media[k.order] <= 2]
    sem_resposta = [k for k in baixos if not ate(k.resposta)]
    sem_tratamento = _taxa(
        Fraction(len(sem_resposta)), Fraction(len(baixos)), len(baixos), c.minimo
    )
    return {
        "recompra": recompra,
        "receita_recorrente": receita,
        "nota_media_atrasados": nota,
        "avaliacoes_baixas_sem_tratamento": sem_tratamento,
    }


def corte_do_mes(c: Cenario) -> date:
    ultimo = calendar.monthrange(c.mes.year, c.mes.month)[1]
    return min(c.mes.replace(day=ultimo), c.ref)


def iguais(obtido: Resultado, esperado: Resultado) -> bool:
    if obtido[1] != esperado[1] or (obtido[0] is None) != (esperado[0] is None):
        return False
    return obtido[0] is None or obtido[0] == pytest.approx(esperado[0], rel=1e-9, abs=1e-12)


# --------------------------------------------------------------------------- v_linhas_base (21.6)

STATUS: Final = ("delivered", "delivered", "delivered", "shipped", "canceled", "invoiced")
#: Preços em centavos com repetição, para empatar a soma de ``price`` entre sellers.
PRECOS: Final = (0, 100, 500, 500, 1_000, 9_999, 25_000)
#: Entrega em relação à estimativa: antes, um segundo antes, igual, um segundo depois e depois.
DESVIOS: Final = (
    timedelta(days=-3),
    timedelta(seconds=-1),
    timedelta(0),
    timedelta(seconds=1),
    timedelta(days=2),
)
TOPO_SELLERS: Final = Fraction(1, 10)


@dataclass(frozen=True)
class PedidoBruto:
    order: int
    customer: int
    status: str
    compra: datetime
    entregue: datetime | None
    estimado: datetime | None


@dataclass(frozen=True)
class Base:
    """Linhas das tabelas ``customers``, ``orders``, ``order_items``, ``order_payments`` e
    ``order_reviews``. ``unico[j]`` é o ``customer_unique_id`` do ``customer_id`` j."""

    unico: tuple[int, ...]
    pedidos: tuple[PedidoBruto, ...]
    itens: tuple[tuple[int, int, int], ...]  # (order, seller, price em centavos)
    pagamentos: tuple[tuple[int, int], ...]  # (order, payment_value em centavos)
    avaliacoes: tuple[tuple[int, int], ...]  # (order, review_score)


@st.composite
def bases(draw: st.DrawFn) -> Base:
    n_unicos = draw(st.integers(1, 6))
    unico = tuple(draw(st.lists(st.integers(0, n_unicos - 1), min_size=1, max_size=9)))
    pedidos = []
    for order in range(draw(st.integers(0, 12))):
        compra = _instante(draw(st.integers(0, 200)), draw(st.integers(0, 23)))
        estimado = (
            None
            if draw(st.integers(0, 9)) == 0
            else datetime.combine(
                (compra + timedelta(days=draw(st.integers(1, 20)))).date(), datetime.min.time()
            )
        )
        entregue = (
            None
            if estimado is None or draw(st.integers(0, 4)) == 0
            else estimado + draw(st.sampled_from(DESVIOS))
        )
        pedidos.append(
            PedidoBruto(
                order,
                draw(st.integers(0, len(unico) - 1)),
                draw(st.sampled_from(STATUS)),
                compra,
                entregue,
                estimado,
            )
        )
    ordens = st.sampled_from([p.order for p in pedidos]) if pedidos else st.nothing()
    tamanho = 15 if pedidos else 0
    # Cada seller vende ao menos um item: com até 25 sellers, o topo de 10% passa de 1 a 3 sellers.
    n_sellers = draw(st.integers(0, 25)) if pedidos else 0
    itens = [(draw(ordens), seller, draw(st.sampled_from(PRECOS))) for seller in range(n_sellers)]
    itens += draw(
        st.lists(
            st.tuples(ordens, st.integers(0, max(n_sellers - 1, 0)), st.sampled_from(PRECOS)),
            max_size=tamanho,
        )
    )
    pagamentos = draw(
        st.lists(st.tuples(ordens, st.integers(0, 50_000) | st.just(0)), max_size=tamanho)
    )
    avaliacoes = draw(st.lists(st.tuples(ordens, st.integers(1, 5)), max_size=tamanho))
    return Base(unico, tuple(pedidos), tuple(itens), tuple(pagamentos), tuple(avaliacoes))


def _inserir(con: duckdb.DuckDBPyConnection, tabela: str, valores: dict[str, object]) -> None:
    """Uma linha com todas as colunas de ``COLUNAS_TIPADAS``; as não informadas ficam nulas."""
    colunas = [nome for nome, _ in COLUNAS_TIPADAS[tabela]]
    marcas = ", ".join("?" * len(colunas))
    # ``tabela`` vem das constantes do teste; os valores vão como parâmetro.
    con.execute(f'INSERT INTO "{tabela}" VALUES ({marcas})', [valores.get(c) for c in colunas])


@contextmanager
def conexao_bruta(b: Base) -> Iterator[duckdb.DuckDBPyConnection]:
    """As tabelas da Carga_CSV com os tipos reais e ``sql/linhas_base.sql`` rodado sobre elas."""
    con = duckdb.connect(":memory:")
    try:
        for tabela in ("customers", "orders", "order_items", "order_payments", "order_reviews"):
            colunas = ", ".join(f'"{n}" {t.sql}' for n, t in COLUNAS_TIPADAS[tabela])
            con.execute(f'CREATE TABLE "{tabela}" ({colunas})')
        for j, u in enumerate(b.unico):
            _inserir(
                con,
                "customers",
                {"customer_id": f"c{j}", "customer_unique_id": f"u{u}", "customer_state": "SP"},
            )
        for p in b.pedidos:
            _inserir(
                con,
                "orders",
                {
                    "order_id": order_id(p.order),
                    "customer_id": f"c{p.customer}",
                    "order_status": p.status,
                    "order_purchase_timestamp": p.compra,
                    "order_delivered_customer_date": p.entregue,
                    "order_estimated_delivery_date": p.estimado,
                },
            )
        for i, (order, seller, preco) in enumerate(b.itens):
            _inserir(
                con,
                "order_items",
                {
                    "order_id": order_id(order),
                    "order_item_id": i + 1,
                    "seller_id": f"s{seller}",
                    "price": Decimal(preco) / 100,
                },
            )
        for i, (order, valor) in enumerate(b.pagamentos):
            _inserir(
                con,
                "order_payments",
                {
                    "order_id": order_id(order),
                    "payment_sequential": i + 1,
                    "payment_value": Decimal(valor) / 100,
                },
            )
        for i, (order, nota) in enumerate(b.avaliacoes):
            _inserir(
                con,
                "order_reviews",
                {"review_id": f"r{i}", "order_id": order_id(order), "review_score": nota},
            )
        con.execute(ler_sql("linhas_base.sql"))
        yield con
    finally:
        con.close()


@dataclass(frozen=True)
class EsperadoBase:
    valor: Fraction | None
    numerador: int | None
    n: int


def _pp(num: int | Fraction, den: int | Fraction) -> Fraction | None:
    return None if den == 0 else 100 * Fraction(num) / Fraction(den)


def oraculo_linhas_base(b: Base) -> dict[str, EsperadoBase]:
    """Critérios 25.9 a 25.16 escritos de novo: taxas em p.p. e notas na escala de 1 a 5."""
    por_unico: dict[int, set[int]] = {}
    for p in b.pedidos:
        por_unico.setdefault(b.unico[p.customer], set()).add(p.order)
    clientes = len(por_unico)
    multiplos = sum(1 for v in por_unico.values() if len(v) > 1)
    unicos = sum(1 for v in por_unico.values() if len(v) == 1)
    recorrentes = {o for v in por_unico.values() if len(v) > 1 for o in v}

    total_pago = sum(v for _, v in b.pagamentos)
    pago_recorrente = sum(v for o, v in b.pagamentos if o in recorrentes)
    pedidos_pagos = {o for o, _ in b.pagamentos}

    entregues = [p for p in b.pedidos if p.status == "delivered"]
    notas: dict[int, list[int]] = {}
    for o, n in b.avaliacoes:
        notas.setdefault(o, []).append(n)
    media = {o: Fraction(sum(v), len(v)) for o, v in notas.items()}

    def comparados(atrasado: bool) -> list[Fraction]:
        saida = []
        for p in entregues:
            if p.order not in media or p.entregue is None or p.estimado is None:
                continue
            if (p.entregue > p.estimado) == atrasado:
                saida.append(media[p.order])
        return saida

    atrasados = comparados(True)
    no_prazo = comparados(False)
    baixas = sum(1 for n in atrasados if n <= 2)

    vendas: dict[int, int] = {}
    for _, seller, preco in b.itens:
        vendas[seller] = vendas.get(seller, 0) + preco
    totais = sorted(vendas.values(), reverse=True)
    topo = math.ceil(TOPO_SELLERS * len(totais))

    def media_de(xs: list[Fraction]) -> Fraction | None:
        return None if not xs else sum(xs, Fraction(0)) / len(xs)

    return {
        "recompra": EsperadoBase(_pp(multiplos, clientes), multiplos, clientes),
        "compra_unica": EsperadoBase(_pp(unicos, clientes), unicos, clientes),
        "receita_recorrente": EsperadoBase(
            _pp(pago_recorrente, total_pago),
            len(pedidos_pagos & recorrentes),
            len(pedidos_pagos),
        ),
        "pedidos_entregues": EsperadoBase(
            _pp(len(entregues), len(b.pedidos)), len(entregues), len(b.pedidos)
        ),
        "nota_atrasados": EsperadoBase(media_de(atrasados), None, len(atrasados)),
        "nota_no_prazo": EsperadoBase(media_de(no_prazo), None, len(no_prazo)),
        "avaliacoes_baixas_atrasados": EsperadoBase(
            _pp(baixas, len(atrasados)), baixas, len(atrasados)
        ),
        "concentracao_top10_sellers": EsperadoBase(
            _pp(sum(totais[:topo]), sum(totais)), topo, len(totais)
        ),
    }
