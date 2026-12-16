"""Geradores do Amigão determinístico (design, "Geradores principais": cadastro, pedidos, rotas,
Preco_Alvo com p50 em .xx5, entregas) e o banco DuckDB em memória das Properties 7 a 12 e 59.

O banco tem as 6 tabelas originais que as visões do Amigão leem, com os tipos reais da Carga_CSV,
mais ``categoria_canonica``. ``rota_pedido`` e ``v_amigao_*`` vêm dos scripts de produção, então a
consulta roda sobre as visões reais. Montar um banco leva alguns milissegundos, o que permite
uma instância por exemplo do Hypothesis.
"""

from __future__ import annotations

import calendar
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from fractions import Fraction
from typing import Any

import duckdb
from hypothesis import strategies as st

from olist.agentes.amigao.s2_benchmark_preco import Posicao, ResultadoBenchmark
from olist.agentes.amigao.s3_estimador_frete import ResultadoFrete
from olist.agentes.amigao.s4_risco_logistico import Agregado, Nivel, ResultadoRisco
from olist.dados.carga_csv import DDL_DERIVADAS
from olist.dados.tipos import COLUNAS_TIPADAS
from olist.dados.visoes import ler_sql
from tests.geradores.datas import datas_referencia
from tests.geradores.ufs import UFS

CATEGORIAS = ("beleza_saude", "cama_mesa_banho", "esporte_lazer")
#: Existe na ``categoria_canonica`` mas nenhum produto a usa: ``sem_vendas`` e não ``ausente``.
CATEGORIA_SEM_PRODUTOS = "perfumaria"
#: Fora do schema: nem na ``categoria_canonica`` nem nos produtos (Req 4.6).
CATEGORIA_FORA_DO_SCHEMA = "categoria_que_nao_existe"
UFS_ORIGEM = ("SP", "RJ", "MG")
UFS_DESTINO_GERADAS = ("SP", "RJ", "MG", "BA", "RS")
FATOR_CUBAGEM = 6000.0
LIMITES_FAIXA = (1.0, 10.0)


# --------------------------------------------------------------------------- tempo


def um_ano_antes(data: date) -> date:
    """12 meses antes, como o ``to_months(12)`` do DuckDB: 29/02 vira 28/02."""
    ano = data.year - 1
    return date(ano, data.month, min(data.day, calendar.monthrange(ano, data.month)[1]))


def inicio_janela_dias(ref: date, dias: int = 90) -> datetime:
    return datetime.combine(ref - timedelta(days=dias), time.min)


def fim_janela(ref: date) -> datetime:
    """Exclusivo: o fim do dia da Data_Referencia."""
    return datetime.combine(ref + timedelta(days=1), time.min)


# --------------------------------------------------------------------------- pedidos


@dataclass(frozen=True)
class PedidoGerado:
    """Um pedido com ``itens`` linhas de ``order_items`` iguais (preço e frete por item)."""

    categoria: str
    preco: Decimal
    frete: Decimal
    status: str
    compra: datetime
    entrega: datetime | None
    estimada: datetime | None
    uf_origem: str
    uf_destino: str
    itens: int
    peso_g: int | None
    altura_cm: int | None
    largura_cm: int | None
    comprimento_cm: int | None

    @property
    def tem_dimensao(self) -> bool:
        """Mesma regra do Req 3.14: peso e as três dimensões presentes e não negativas."""
        medidas = (self.peso_g, self.altura_cm, self.largura_cm, self.comprimento_cm)
        return all(m is not None and m >= 0 for m in medidas)

    def volume(self, fator: float = FATOR_CUBAGEM) -> Fraction | None:
        """Volume exato (altura * largura * comprimento / fator), ``None`` sem dimensão."""
        if not self.tem_dimensao:
            return None
        assert self.altura_cm is not None
        assert self.largura_cm is not None
        assert self.comprimento_cm is not None
        return Fraction(self.altura_cm * self.largura_cm * self.comprimento_cm) / Fraction(fator)


@dataclass(frozen=True)
class Cenario:
    """Data_Referencia, pedidos e o foco dos pedidos (a consulta que costuma acertar a amostra)."""

    ref: date
    pedidos: tuple[PedidoGerado, ...]
    categoria: str = CATEGORIAS[0]
    uf_origem: str = "SP"
    volume: float = 2.0


def cents(valor: int) -> Decimal:
    return Decimal(valor).scaleb(-2)


#: Centavos de 1 a 40 repetem preços e fazem p50 cair em .xx5 (n par com preços vizinhos).
_precos = st.one_of(
    st.integers(min_value=1, max_value=40).map(cents),
    st.integers(min_value=1, max_value=200_000).map(cents),
)
_fretes = st.one_of(
    st.integers(min_value=0, max_value=30).map(cents),
    st.integers(min_value=0, max_value=20_000).map(cents),
)
_medida = st.one_of(
    st.integers(min_value=1, max_value=60),
    st.integers(min_value=1, max_value=60),
    st.integers(min_value=1, max_value=60),
    st.sampled_from([0, -1]),
    st.none(),
)
_status = st.sampled_from(["delivered"] * 6 + ["canceled", "shipped"])


#: Volumes (cm3 / 6000) colados nos limites de faixa 1 e 10: 1,0 e 10,0 exatos e vizinhos.
TRIPLAS_DE_BORDA = (
    (10, 20, 30),
    (15, 20, 20),
    (30, 40, 50),
    (25, 40, 60),
    (10, 20, 29),
    (11, 20, 30),
    (30, 40, 49),
    (30, 40, 51),
    (20, 20, 20),
    (5, 5, 5),
)


@st.composite
def _compra(draw: st.DrawFn, ref: date, foco: bool = False) -> datetime:
    """Compras dentro, nas bordas e fora das janelas de 90 dias e de 12 meses."""
    instantes = (
        inicio_janela_dias(ref),
        inicio_janela_dias(ref) - timedelta(seconds=1),
        fim_janela(ref) - timedelta(seconds=1),
        fim_janela(ref),
        datetime.combine(um_ano_antes(ref), time.min),
        datetime.combine(um_ano_antes(ref), time.min) - timedelta(seconds=1),
    )
    sorteio = draw(st.integers(0, 99))
    if sorteio < 20:
        return draw(st.sampled_from(instantes))
    if foco and sorteio < 70:
        return datetime.combine(
            ref - timedelta(days=draw(st.integers(0, 85))), time.min
        ) + timedelta(seconds=draw(st.integers(0, 86_399)))
    borda_90 = (inicio_janela_dias(ref).date() - ref).days
    borda_12m = (um_ano_antes(ref) - ref).days
    dia = draw(
        st.one_of(
            st.integers(min_value=-400, max_value=2),
            st.integers(min_value=-95, max_value=0),
            st.sampled_from(
                [borda_90 - 1, borda_90, borda_90 + 1, borda_12m - 1, borda_12m, borda_12m + 1]
            ),
            st.sampled_from([-1, 0, 1]),
        )
    )
    segundo = draw(st.one_of(st.integers(0, 86_399), st.sampled_from([0, 1, 86_398, 86_399])))
    return datetime.combine(ref + timedelta(days=dia), time.min) + timedelta(seconds=segundo)


@st.composite
def pedidos_gerados(draw: st.DrawFn, ref: date, foco: Cenario | None = None) -> PedidoGerado:
    """Um pedido. Com ``foco``, a maioria dos campos repete o do foco para a amostra ficar densa."""
    no_foco = foco is not None
    compra = draw(_compra(ref, no_foco))
    # Estimativa à meia-noite (como no dataset) ou com hora; a entrega mede o atraso em torno dela.
    estimada_dia = compra.date() + timedelta(days=draw(st.integers(1, 20)))
    estimada = datetime.combine(estimada_dia, time.min) + timedelta(
        seconds=draw(st.sampled_from([0, 0, 0, 3_600, 43_200]))
    )
    delta = draw(
        st.one_of(
            st.integers(min_value=-3 * 86_400, max_value=3 * 86_400),
            st.sampled_from([-86_400, -1, 0, 1, 86_399, 86_400, 86_401, 172_800]),
        )
    )
    entrega: datetime | None = datetime.combine(estimada_dia, time.min) + timedelta(seconds=delta)
    if draw(st.integers(0, 14)) == 0:  # entrega antes da compra: inconsistente (Req 27.8)
        entrega = compra - timedelta(seconds=draw(st.integers(1, 86_400 * 3)))
    chance_nulo = draw(st.integers(0, 11))
    estimada_final: datetime | None = estimada
    if chance_nulo == 0:
        entrega = None
    elif chance_nulo == 1:
        estimada_final = None
    elif chance_nulo == 2:
        entrega = None
        estimada_final = None
    categoria = draw(st.sampled_from([CATEGORIAS[0]] * 3 + list(CATEGORIAS[1:])))
    uf_origem = draw(st.sampled_from(UFS_ORIGEM))
    status = draw(_status)
    peso: int | None = draw(st.one_of(st.integers(1, 5_000), st.none()))
    medidas: tuple[int | None, int | None, int | None] = (
        draw(_medida),
        draw(_medida),
        draw(_medida),
    )
    if foco is not None and draw(st.integers(0, 99)) < 65:
        categoria, uf_origem = foco.categoria, foco.uf_origem
    if foco is not None and draw(st.integers(0, 99)) < 75:
        status = "delivered"
    if foco is not None and draw(st.integers(0, 99)) < 70:
        peso = draw(st.integers(1, 5_000))
        medidas = draw(st.sampled_from(TRIPLAS_DE_BORDA))
    return PedidoGerado(
        categoria=categoria,
        preco=draw(_precos),
        frete=draw(_fretes),
        status=status,
        compra=compra,
        entrega=entrega,
        estimada=estimada_final,
        uf_origem=uf_origem,
        uf_destino=draw(st.sampled_from(UFS_DESTINO_GERADAS)),
        itens=draw(st.sampled_from([1, 1, 1, 2])),
        peso_g=peso,
        altura_cm=medidas[0],
        largura_cm=medidas[1],
        comprimento_cm=medidas[2],
    )


@st.composite
def cenarios(draw: st.DrawFn, max_pedidos: int = 40) -> Cenario:
    """Data_Referencia (todos os dias da semana e viradas de ano) e os pedidos em torno dela."""
    ref = draw(datas_referencia)
    alt, lar, comp = draw(st.sampled_from(TRIPLAS_DE_BORDA))
    foco = Cenario(
        ref,
        (),
        categoria=draw(st.sampled_from(CATEGORIAS)),
        uf_origem=draw(st.sampled_from(UFS_ORIGEM)),
        volume=alt * lar * comp / FATOR_CUBAGEM,
    )
    pedidos = draw(st.lists(pedidos_gerados(ref, foco), min_size=0, max_size=max_pedidos))
    return replace(foco, pedidos=tuple(pedidos))


# --------------------------------------------------------------------------- banco


def _criar(con: duckdb.DuckDBPyConnection, tabela: str) -> list[str]:
    colunas = COLUNAS_TIPADAS[tabela]
    ddl = ", ".join(f'"{nome}" {tipo.sql}' for nome, tipo in colunas)
    con.execute(f'CREATE TABLE "{tabela}" ({ddl})')
    return [nome for nome, _ in colunas]


def _inserir(
    con: duckdb.DuckDBPyConnection,
    tabela: str,
    colunas: list[str],
    linhas: Sequence[dict[str, Any]],
) -> None:
    if not linhas:
        return
    lista = ", ".join(f'"{c}"' for c in colunas)
    marcas = ", ".join("?" for _ in colunas)
    con.executemany(
        f'INSERT INTO "{tabela}" ({lista}) VALUES ({marcas})',
        [[linha.get(c) for c in colunas] for linha in linhas],
    )


def sellers_do_banco() -> dict[str, str]:
    """``seller_id`` → UF de origem."""
    return {f"s_{uf}": uf for uf in UFS_ORIGEM}


def montar_conexao(pedidos: Sequence[PedidoGerado]) -> duckdb.DuckDBPyConnection:
    """Banco em memória com as visões do Amigão, pronto para o ``RepositorioDuckDB``."""
    con = duckdb.connect(":memory:")
    c_clientes = _criar(con, "customers")
    c_sellers = _criar(con, "sellers")
    c_produtos = _criar(con, "products")
    c_pedidos = _criar(con, "orders")
    c_itens = _criar(con, "order_items")
    con.execute(f"CREATE TABLE categoria_canonica ({DDL_DERIVADAS['categoria_canonica']})")
    ufs = sorted(set(UFS) | set(UFS_DESTINO_GERADAS))
    _inserir(
        con,
        "customers",
        c_clientes,
        [
            {"customer_id": f"c_{uf}", "customer_unique_id": f"u_{uf}", "customer_state": uf}
            for uf in ufs
        ],
    )
    _inserir(
        con,
        "sellers",
        c_sellers,
        [{"seller_id": f"s_{uf}", "seller_state": uf} for uf in UFS_ORIGEM],
    )
    con.executemany(
        # Colunas nomeadas: a tabela ganhou nome_exibicao na 12.8 (anulável), e um INSERT sem
        # nomes quebra quando a contagem de colunas muda.
        "INSERT INTO categoria_canonica "
        "(categoria_canonica, product_category_name, traducao_en, origem) "
        "VALUES (?, ?, NULL, 'teste')",
        [[c, c] for c in (*CATEGORIAS, CATEGORIA_SEM_PRODUTOS)],
    )
    produtos, linhas_pedido, itens = [], [], []
    for i, p in enumerate(pedidos):
        produtos.append(
            {
                "product_id": f"p{i}",
                "product_category_name": p.categoria,
                "product_weight_g": p.peso_g,
                "product_length_cm": p.comprimento_cm,
                "product_height_cm": p.altura_cm,
                "product_width_cm": p.largura_cm,
            }
        )
        linhas_pedido.append(
            {
                "order_id": f"o{i}",
                "customer_id": f"c_{p.uf_destino}",
                "order_status": p.status,
                "order_purchase_timestamp": p.compra,
                "order_delivered_customer_date": p.entrega,
                "order_estimated_delivery_date": p.estimada,
            }
        )
        itens.extend(
            {
                "order_id": f"o{i}",
                "order_item_id": k,
                "product_id": f"p{i}",
                "seller_id": f"s_{p.uf_origem}",
                "price": p.preco,
                "freight_value": p.frete,
            }
            for k in range(1, p.itens + 1)
        )
    _inserir(con, "products", c_produtos, produtos)
    _inserir(con, "orders", c_pedidos, linhas_pedido)
    _inserir(con, "order_items", c_itens, itens)
    con.execute(ler_sql("rota_pedido.sql"))
    con.execute(ler_sql("visoes_amigao.sql"))
    return con


# --------------------------------------------------------------------------- cadastro (S1)

_PRECOS_RUINS = st.sampled_from([0, 0.0, -0.0, -0.01, -1, -250.5, float("-inf"), float("nan")])
_PRECOS_BOM = st.one_of(
    st.integers(min_value=1, max_value=10_000_000).map(lambda c: c / 100),
    # três casas, com 5 no fim: o arredondamento meio para cima aparece na saída
    st.integers(min_value=1, max_value=1_000_000).map(lambda m: float(f"{m * 10 + 5}e-3")),
    st.sampled_from([0.005, 0.015, 0.125, 0.285, 1.005, 2.675, 89.9, 1e-2, 1e12, 123456789.125]),
    st.floats(min_value=0.01, max_value=1e9, allow_nan=False, allow_infinity=False),
)
#: Preços quaisquer: positivos, zero, negativos, NaN e infinito.
precos_quaisquer = st.one_of(_PRECOS_BOM, _PRECOS_BOM, _PRECOS_RUINS, st.just(float("inf")))
precos_validos = _PRECOS_BOM
_UFS_INVALIDAS = st.sampled_from(["", "  ", "XX", "S", "SPP", "br", "Sp1", "ZZ", "00", "São"])
_UFS_VALIDAS_VARIADAS = st.sampled_from(UFS).flatmap(
    lambda uf: st.sampled_from([uf, uf.lower(), f" {uf} ", f"\t{uf.lower()}\n"])
)
ufs_quaisquer = st.one_of(_UFS_VALIDAS_VARIADAS, _UFS_VALIDAS_VARIADAS, _UFS_INVALIDAS)
ufs_validas_variadas = _UFS_VALIDAS_VARIADAS
_MEDIDAS_CADASTRO = st.one_of(
    st.integers(min_value=1, max_value=200),
    st.floats(min_value=0.1, max_value=200, allow_nan=False, allow_infinity=False),
    st.sampled_from([0, 0.0, 1, 10, 20, 30]),
    st.none(),
    st.sampled_from([-1, -0.5, float("nan"), float("inf")]),
)
_FATORES = st.one_of(
    st.sampled_from([6000.0, 5000, 4000.0, 1.0]),
    st.floats(min_value=0.5, max_value=20_000, allow_nan=False, allow_infinity=False),
    st.sampled_from([None, 0, 0.0, -1.0, float("nan"), float("inf")]),
)
fatores_de_cubagem = _FATORES
_TEXTO_ID = st.text("abcdef0123456789-", min_size=1, max_size=12)


@st.composite
def formularios(
    draw: st.DrawFn,
    *,
    preco: st.SearchStrategy[float] = precos_quaisquer,
    uf: st.SearchStrategy[str] = ufs_quaisquer,
    medidas: st.SearchStrategy[Any] = _MEDIDAS_CADASTRO,
) -> dict[str, Any]:
    """Cadastro completo e bem tipado (presença e tipo são da Req 3.1)."""
    formulario: dict[str, Any] = {
        "id_formulario": draw(_TEXTO_ID),
        "seller_id": draw(_TEXTO_ID),
        "categoria": draw(st.sampled_from(["Cama, mesa, banho", "cama_mesa_banho", "beleza"])),
        "preco": draw(preco),
        "peso_g": draw(medidas),
        "altura_cm": draw(medidas),
        "largura_cm": draw(medidas),
        "comprimento_cm": draw(medidas),
        "uf_vendedor": draw(uf),
    }
    if draw(st.booleans()):
        formulario["rascunho_cadastro_id"] = draw(st.one_of(st.none(), _TEXTO_ID))
    return formulario


# --------------------------------------------------------------------------- S5

_niveis: st.SearchStrategy[Nivel] = st.sampled_from(["baixa", "media", "alta"])
_ns = st.one_of(
    st.integers(min_value=0, max_value=60),
    st.sampled_from([0, 1, 9, 10, 11, 29, 30, 31, 199, 200, 201]),
)
_POSICOES: list[Posicao | None] = ["abaixo_da_faixa", "dentro_da_faixa", "acima_da_faixa", None]


@st.composite
def benchmarks(draw: st.DrawFn, ref: date) -> ResultadoBenchmark:
    n = draw(_ns)
    insuficiente = draw(st.booleans())
    posicao = None if insuficiente else draw(st.sampled_from(_POSICOES))
    alvo = None if insuficiente else draw(st.sampled_from([Decimal("89.90"), Decimal("0.01")]))
    zero = Decimal(0)
    return ResultadoBenchmark(
        p25=zero if insuficiente else Decimal("70.00"),
        p50=zero if insuficiente else Decimal("90.00"),
        p75=zero if insuficiente else Decimal("110.00"),
        n=n,
        percentil_preco=None if posicao is None else Decimal("50.00"),
        posicao=posicao,
        dados_insuficientes=insuficiente,
        motivo="amostra_insuficiente" if insuficiente else None,
        preco_alvo=alvo,
        motivo_preco_alvo="dados_insuficientes" if insuficiente else None,
        data_referencia=ref,
    )


@st.composite
def fretes(draw: st.DrawFn, ref: date) -> ResultadoFrete:
    baixa = draw(st.booleans())
    pesa = False if baixa else draw(st.booleans())
    zero = Decimal("0.00")
    return ResultadoFrete(
        frete_medio=zero if baixa else Decimal("20.00"),
        frete_p75=zero if baixa else Decimal("25.00"),
        frete_sobre_preco_pct=zero if baixa else Decimal("25.00" if pesa else "10.00"),
        desvio_mediana_categoria=zero,
        sinal_pesa=pesa,
        amostra_baixa=baixa,
        n=draw(_ns),
        data_referencia=ref,
        motivo="amostra_insuficiente" if baixa else None,
    )


@st.composite
def riscos(draw: st.DrawFn, ref: date) -> ResultadoRisco:
    insuficiente = draw(st.booleans())
    return ResultadoRisco(
        uf_origem="SP",
        agregado=Agregado(
            Fraction(draw(st.integers(0, 100)), 100), draw(_niveis), draw(_niveis), draw(_ns)
        ),
        rotas=(),
        destinos_alto_risco=(),
        data_referencia=ref,
        dados_insuficientes=insuficiente,
        motivo="amostra_insuficiente" if insuficiente else None,
    )


@st.composite
def trios_de_saidas(
    draw: st.DrawFn,
) -> tuple[date, ResultadoBenchmark | None, ResultadoFrete | None, ResultadoRisco | None]:
    """Saídas de S2, S3 e S4 (cada uma pode estar ausente) sobre a mesma Data_Referencia."""
    ref = draw(datas_referencia)
    b = draw(st.one_of(st.none(), benchmarks(ref), benchmarks(ref)))
    f = draw(st.one_of(st.none(), fretes(ref), fretes(ref)))
    r = draw(st.one_of(st.none(), riscos(ref), riscos(ref)))
    return ref, b, f, r


@st.composite
def limiares_de_confianca(draw: st.DrawFn) -> tuple[int, int]:
    """(n_alta, n_media): os padrões 30 e 10 e pares quaisquer com n_media <= n_alta."""
    padrao = draw(st.booleans())
    if padrao:
        return 30, 10
    n_media = draw(st.integers(1, 40))
    return draw(st.integers(n_media, 60)), n_media
