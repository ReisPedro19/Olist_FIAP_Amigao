"""Geradores da Reativação determinística (tarefa 19.6): população, política, sinais, Alçada,
mensagens do mês e configuração efetiva.

Cobrem as linhas "clientes M2", "pedidos", "datas", "configuração" e "janelas de reativação" da
tabela "Geradores principais" do design para o Modulo_Reativacao. Servem às Properties 24, 25, 27,
49, 51 e 58 (``tests/propriedades/test_reativacao_deterministico.py``). Nenhum gerador lê a data
atual nem abre rede, e nenhum chama a produção para decidir o que sorteia: o oráculo fica no teste.

- ``cenarios_reativacao``: uma Data_Referencia de ``datas_referencia`` (todos os dias da semana e
  viradas de ano), compras livres de até 8 Clientes Únicos em volta dela (inclusive depois dela,
  que não podem contar), mais um grupo de recompra (dá Janela_Tipica e coocorrência às
  categorias) e um grupo de compra única (os candidatos à reativação), itens com e sem
  categoria e preço, pagamentos, linhas da política de contato (inclusive várias linhas e
  valores nulos, para a combinação fechada da P9), reclamações em aberto, sinais
  ``atendimento_recentemente_aberto``, a Alçada do seller, o histórico de mensagens e os
  Parametro_Calibravel sorteados em volta das bordas (30 da amostra mínima e da coocorrência).
- ``cenarios_segunda_janela``: uma categoria cuja Janela_Tipica sai dos dias até a segunda compra
  de clientes antigos, um cliente-alvo de compra única e o estado da reclamação na abertura de
  cada janela.
- ``banco_em_memoria`` e ``FonteMemoria``: DuckDB em memória com tabelas no formato das visões da
  Reativação, onde rodam as consultas registradas de verdade.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Final

import duckdb
from hypothesis import strategies as st

from olist.dados.repositorio import CONSULTAS_POR_AGENTE
from olist.dados.visoes import ler_sql
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.heranca import resolver
from tests.geradores.datas import datas_referencia

#: Configuração efetiva real da Reativação e do Amigão (validade do sinal, D-O2), lida uma vez.
CONJUNTO_BASE: Final = carregar_conjunto()
VALORES_REATIVACAO: Final[Mapping[str, Any]] = copy.deepcopy(
    dict(resolver(CONJUNTO_BASE, "reativacao").valores)
)
VALORES_AMIGAO: Final[Mapping[str, Any]] = copy.deepcopy(
    dict(resolver(CONJUNTO_BASE, "amigao").valores)
)

#: Nomes do Dataset_Olist que a carga mantém como Categoria_Canonica.
CATEGORIAS: Final = ("beleza_saude", "cama_mesa_banho", "esporte_lazer", "moveis_decoracao")
SELLER: Final = "s1"
STATUS_MENSAGEM: Final = ("sugerida", "aprovada", "rejeitada", "contato_confirmado", "indisponivel")
SAL_PADRAO: Final = "sal-de-teste-da-reativacao-0123456789"


def pseudo(cliente: int) -> str:
    """Pseudônimo de teste no formato ``cp1_<32 hex>``."""
    return f"cp1_{cliente:032x}"


def meia_noite(dia: date) -> datetime:
    return datetime(dia.year, dia.month, dia.day)


@dataclass(frozen=True)
class Compra:
    """Um pedido. ``dias_antes`` conta a partir da Data_Referencia (negativo = depois dela)."""

    cliente: int
    dias_antes: int
    minuto: int
    itens: tuple[tuple[str | None, Decimal | None], ...]
    pagamentos: tuple[Decimal, ...] = ()

    def momento(self, ref: date) -> datetime:
        return meia_noite(ref) - timedelta(days=self.dias_antes) + timedelta(minutes=self.minuto)


@dataclass(frozen=True)
class LinhaPolitica:
    """Uma linha de ``v_politica_contato``. ``validade`` em dias depois da Data_Referencia."""

    cliente: int
    opt_in: bool | None
    validade: int | None
    opt_out: bool | None
    reclamacao: bool | None


@dataclass(frozen=True)
class AlcadaGerada:
    piso: Decimal
    teto: Decimal
    disponiveis: int


@dataclass(frozen=True)
class MensagemGerada:
    """Mensagem de reativação. ``aprovada`` em dias depois da Data_Referencia (nulo = sem data)."""

    cliente: int
    status: str
    aprovada: int | None


@dataclass(frozen=True)
class CenarioReativacao:
    ref: date
    compras: tuple[Compra, ...]
    politica: tuple[LinhaPolitica, ...]
    sinais: tuple[tuple[int, int], ...]  # (cliente, dias antes da Data_Referencia)
    validade_sinal: int
    alcada: AlcadaGerada
    mensagens: tuple[MensagemGerada, ...]
    amostra_minima: int
    coocorrencia_minima: int
    frequencia_mensal_max: int
    proporcao_controle: float
    sal: str = SAL_PADRAO
    clientes: tuple[int, ...] = field(default=())

    def valores_reativacao(self) -> dict[str, Any]:
        """Configuração efetiva real da Reativação com os parâmetros sorteados."""
        valores = copy.deepcopy(dict(VALORES_REATIVACAO))
        valores["limites"] = {**valores["limites"], "amostra_minima": self.amostra_minima}
        valores["oferta"] = {**valores["oferta"], "coocorrencia_minima": self.coocorrencia_minima}
        valores["frequencia_mensal_max"] = self.frequencia_mensal_max
        valores["grupo_controle"] = {
            **valores["grupo_controle"],
            "proporcao_controle": self.proporcao_controle,
        }
        return valores

    def valores_amigao(self) -> dict[str, Any]:
        valores = copy.deepcopy(dict(VALORES_AMIGAO))
        valores["sinais"] = {
            **valores["sinais"],
            "validade_atendimento_recentemente_aberto_dias": self.validade_sinal,
        }
        return valores

    def sinais_do_barramento(self) -> list[dict[str, Any]]:
        return [
            {
                "tipo": "atendimento_recentemente_aberto",
                "origem": "reviews_alertas",
                "destino": "reativacao",
                "payload": {
                    "cliente_pseudo": pseudo(c),
                    "motivo": "termo_critico",
                    "caso_id": "caso-atraso-a1b2c3d4e5f60718293a4b5c6d7e8f90",
                },
                "data_referencia": (self.ref - timedelta(days=d)).isoformat(),
                "versao_config": 1,
                "correlacao": "c-propriedade",
            }
            for c, d in self.sinais
        ]


# --- estratégias -------------------------------------------------------------------------------

#: Clientes: 0 a 7 com compras livres, 8 a 11 com recompra, 12 a 17 com compra única.
CLIENTES: Final = range(18)
_LIVRES = st.integers(0, 7)


_PRECOS = st.one_of(
    st.integers(min_value=0, max_value=60).map(Decimal),
    st.decimals(min_value=0, max_value=99, places=2),
    st.none(),
)
_ITENS = st.lists(
    st.tuples(st.sampled_from((*CATEGORIAS[:3], None)), _PRECOS), min_size=0, max_size=3
).map(tuple)
_PAGAMENTOS = st.lists(st.integers(0, 9000).map(lambda c: Decimal(c) / 100), max_size=2).map(tuple)
#: Dias antes da Data_Referencia: bordas da coorte (90), dos 12 meses (365/366), recência curta
#: e compras depois da Data_Referencia (negativos), além do intervalo inteiro.
_DIAS = st.one_of(
    st.integers(-3, 400),
    st.sampled_from((-1, 0, 1, 2, 89, 90, 91, 364, 365, 366)),
    st.integers(0, 40),
)
_COMPRA = st.builds(
    Compra,
    cliente=_LIVRES,
    dias_antes=_DIAS,
    minuto=st.sampled_from((0, 1, 720, 1438, 1439)) | st.integers(0, 1439),
    itens=_ITENS,
    pagamentos=_PAGAMENTOS,
)


@st.composite
def _recompra(draw: st.DrawFn, cliente: int) -> list[Compra]:
    """Duas ou três compras: a primeira de 100 a 400 dias antes, as outras de 0 a 60 dias depois
    da anterior (sempre até a Data_Referencia)."""
    dias = draw(st.integers(100, 400))
    compras = []
    for _ in range(draw(st.integers(2, 3))):
        compras.append(
            Compra(
                cliente,
                dias,
                draw(st.integers(0, 1439)),
                draw(_ITENS.filter(bool)),
                draw(_PAGAMENTOS),
            )
        )
        dias -= draw(st.sampled_from((0, 30, 90)) | st.integers(0, 60))
    return compras


_OPT_IN = st.sampled_from((True, True, True, True, False, None))
_FLAG_RARA = st.sampled_from((False, False, False, False, True, None))
_VALIDADE = st.one_of(st.sampled_from((-1, 0, 1, 365)), st.integers(-30, 400), st.none())
_LINHA = st.builds(
    LinhaPolitica,
    cliente=st.sampled_from(CLIENTES),
    opt_in=_OPT_IN,
    validade=st.one_of(st.just(365), _VALIDADE),
    opt_out=_FLAG_RARA,
    reclamacao=_FLAG_RARA,
)
_PCT = st.one_of(
    st.sampled_from((Decimal(0), Decimal(10), Decimal(15), Decimal("15.01"), Decimal(50))),
    st.decimals(min_value=0, max_value=100, places=2),
)


@st.composite
def _alcada(draw: st.DrawFn) -> AlcadaGerada:
    """Piso e teto independentes (piso acima do teto aparece) ou teto a partir do piso (o cupom
    no piso cabe), inclusive piso igual ao teto; cupons disponíveis com o zero em peso."""
    piso = draw(_PCT)
    teto = draw(
        st.one_of(_PCT, st.just(piso), st.decimals(min_value=piso, max_value=100, places=2))
    )
    return AlcadaGerada(piso, teto, draw(st.sampled_from((0, 1, 5)) | st.integers(0, 9)))


_ALCADA = _alcada()


_UNICOS = st.integers(12, 17)
_MENSAGEM = st.builds(
    MensagemGerada,
    cliente=_UNICOS | st.sampled_from(CLIENTES),
    status=st.sampled_from(STATUS_MENSAGEM),
    aprovada=st.one_of(st.integers(-70, 40), st.sampled_from((-31, -1, 0, 1))),
)


@st.composite
def cenarios_reativacao(draw: st.DrawFn) -> CenarioReativacao:
    """População pequena em volta de uma Data_Referencia sorteada, com a política sem
    reclamação e com Opt_In válido na maior parte dos clientes, para que S2, S3 e S4 recebam
    clientes; as bordas de cada regra entram com peso."""
    ref = draw(datas_referencia)
    livres = draw(st.lists(_COMPRA, max_size=10))
    recompras = [c for k in range(8, 8 + draw(st.integers(0, 4))) for c in draw(_recompra(k))]
    unicas = [
        Compra(
            k,
            draw(st.integers(0, 80) | st.integers(-2, 400)),
            draw(st.integers(0, 1439)),
            draw(_ITENS.filter(bool)),
            draw(_PAGAMENTOS),
        )
        for k in range(12, 12 + draw(st.integers(0 if livres else 1, 6)))
    ]
    compras = tuple(draw(st.permutations([*livres, *recompras, *unicas])))
    clientes = tuple(sorted({c.cliente for c in compras}))
    # Um cliente pode ficar sem a linha padrão (falha fechada quando também não tem extra).
    sem_linha = draw(st.sets(st.sampled_from(clientes), max_size=1))
    padrao = [LinhaPolitica(c, True, 365, False, False) for c in clientes if c not in sem_linha]
    # Reclamação em aberto numa segunda linha (a combinação fechada faz valer o pior caso).
    reclamantes = [
        LinhaPolitica(k, True, 365, False, True) for k in draw(st.sets(_UNICOS, max_size=2))
    ]
    politica = (*padrao, *reclamantes, *draw(st.lists(_LINHA, max_size=6)))
    mensagens = draw(st.lists(_MENSAGEM, max_size=8))
    # Mensagens que contam, aprovadas no mês civil da Data_Referencia (do dia 1 até ela).
    mensagens += draw(
        st.lists(
            st.builds(
                MensagemGerada,
                cliente=_UNICOS,
                status=st.sampled_from(("aprovada", "contato_confirmado")),
                aprovada=st.integers(1 - ref.day, 0),
            ),
            max_size=6,
        )
    )
    # Mensagens que contam (aprovada e contato_confirmado) precisam de data (S3-P8).
    mensagens = [
        m
        if m.status not in ("aprovada", "contato_confirmado") or m.aprovada is not None
        else MensagemGerada(m.cliente, m.status, 0)
        for m in mensagens
    ]
    return CenarioReativacao(
        ref=ref,
        compras=compras,
        politica=politica,
        sinais=tuple(
            draw(
                st.lists(
                    st.tuples(
                        st.sampled_from(CLIENTES), st.integers(-3, 45) | st.sampled_from((0, 30))
                    ),
                    max_size=2,
                )
            )
        ),
        validade_sinal=draw(st.sampled_from((30, 1)) | st.integers(1, 40)),
        alcada=draw(_ALCADA),
        mensagens=tuple(mensagens),
        amostra_minima=draw(st.sampled_from((30, 1, 2)) | st.integers(1, 4)),
        coocorrencia_minima=draw(st.sampled_from((30, 1, 2)) | st.integers(1, 3)),
        frequencia_mensal_max=draw(st.sampled_from((1, 2)) | st.integers(1, 3)),
        proporcao_controle=draw(
            st.sampled_from((0.0, 0.1, 0.5)) | st.floats(0, 0.9999, allow_nan=False)
        ),
        sal=draw(st.just(SAL_PADRAO) | st.text("abcdefghij0123456789-_", min_size=32, max_size=40)),
        clientes=clientes,
    )


@dataclass(frozen=True)
class CenarioSegundaJanela:
    """Categoria com Janela_Tipica tirada de ``gaps`` (dias até a segunda compra de clientes
    antigos) e o estado da reclamação na abertura de cada janela do cliente-alvo."""

    ref_compra: date
    gaps: tuple[int, ...]
    estados: tuple[bool, ...]
    alcada: AlcadaGerada


@st.composite
def cenarios_segunda_janela(draw: st.DrawFn) -> CenarioSegundaJanela:
    gaps = draw(
        st.one_of(
            st.lists(st.integers(0, 40), min_size=1, max_size=6),
            st.integers(0, 30).map(lambda g: [g]),  # Janela_Tipica de um dia só
        )
    )
    return CenarioSegundaJanela(
        ref_compra=draw(datas_referencia),
        gaps=tuple(gaps),
        estados=tuple(draw(st.lists(st.booleans(), min_size=1, max_size=5))),
        alcada=AlcadaGerada(Decimal(10), Decimal(50), draw(st.integers(1, 5))),
    )


# --- DuckDB em memória no formato das visões ---------------------------------------------------


def banco_em_memoria(
    ref: date,
    compras: Sequence[Compra],
    politica: Sequence[LinhaPolitica],
    alcada: AlcadaGerada,
) -> duckdb.DuckDBPyConnection:
    """Tabelas com o nome e as colunas das visões da Reativação. ``order_id`` é ``o<n>`` na
    ordem de ``compras``."""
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
    con.execute(
        "CREATE TABLE v_reativacao_cupom (seller_id VARCHAR, piso DECIMAL(12,2), "
        "teto DECIMAL(12,2), disponiveis INTEGER, origem VARCHAR)"
    )
    con.execute(
        "INSERT INTO v_reativacao_cupom VALUES (?, ?, ?, ?, 'sintetico')",
        [SELLER, alcada.piso, alcada.teto, alcada.disponiveis],
    )
    for n, c in enumerate(compras):
        oid = order_id(n)
        con.execute(
            "INSERT INTO v_reativacao_pedido VALUES (?, ?, 'delivered', ?)",
            [oid, pseudo(c.cliente), c.momento(ref)],
        )
        for cat, preco in c.itens:
            con.execute(
                "INSERT INTO v_reativacao_item VALUES (?, ?, ?, ?)", [oid, SELLER, cat, preco]
            )
        for valor in c.pagamentos:
            con.execute("INSERT INTO v_reativacao_pagamento VALUES (?, ?)", [oid, valor])
    for linha in politica:
        validade = None if linha.validade is None else ref + timedelta(days=linha.validade)
        con.execute(
            "INSERT INTO v_politica_contato VALUES (?, ?, ?, ?, ?, NULL)",
            [pseudo(linha.cliente), linha.opt_in, validade, linha.opt_out, linha.reclamacao],
        )
    return con


def order_id(n: int) -> str:
    return f"o{n:03d}"


class FonteMemoria:
    """``FonteConsulta`` sobre o banco em memória: as consultas registradas da Reativação, sem
    mudança, e a leitura de ``v_reativacao_cupom``."""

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
        assert visao == "v_reativacao_cupom" and colunas is None
        sql, args = "SELECT * FROM v_reativacao_cupom", []
        if filtros:
            sql += " WHERE seller_id = ?"
            args = [filtros["seller_id"]]
        cursor = self.con.execute(sql, args)
        nomes = [d[0] for d in cursor.description]
        return [dict(zip(nomes, linha, strict=True)) for linha in cursor.fetchall()]
