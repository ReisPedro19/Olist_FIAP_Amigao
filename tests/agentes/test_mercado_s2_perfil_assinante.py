"""Mercado S2 Perfil_Assinante (tarefa 18.2; Req 16.2, 16.3).

Exemplos sobre um banco da Carga_CSV com CSVs mínimos (as visões reais do Mercado) e testes de
propriedade da sazonalidade e do perfil completo contra uma referência em Python puro. A
Data_Referencia é argumento: nada lê a data atual. Sem rede, sem credenciais, sem LLM.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import date
from fractions import Fraction
from itertools import count
from pathlib import Path
from typing import Any

import duckdb
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from olist.agentes.mercado import s2_perfil_assinante as s2
from olist.dados.carga_csv import carregar
from olist.dados.repositorio import CONSULTAS_POR_AGENTE, ErroAcessoVisao, RepositorioDuckDB
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.heranca import resolver
from tests.dados.csv_util import escrever_csv, origem_vazia

RAIZ = Path(__file__).resolve().parents[2]
COMUM = json.loads((RAIZ / "contratos/comum.json").read_text("utf-8"))
ESQUEMA = json.loads(
    (RAIZ / "contratos/subagentes/mercado_s2_perfil_assinante.json").read_text("utf-8")
)
REGISTRO: Registry[Any] = Registry().with_resource(COMUM["$id"], Resource.from_contents(COMUM))
VALIDADOR = Draft202012Validator(ESQUEMA, registry=REGISTRO)

REF = date(2018, 8, 20)
# Janela da sazonalidade para REF: os 12 meses civis completos de 2017-08 a 2018-07.
MESES = [f"2017-{m:02d}" for m in range(8, 13)] + [f"2018-{m:02d}" for m in range(1, 8)]
PARAMETROS = s2.ParametrosPerfil(Fraction(1, 5), Fraction(2, 5))
CHAVE = b"k" * 32

# Venda de teste: (numero, seller, compra, [(produto, preço)], status, cliente).
Venda = tuple[int, str, str, Sequence[tuple[str, str]], str, str]


def _validar(saida: Mapping[str, Any]) -> None:
    erros = sorted(VALIDADOR.iter_errors(saida), key=str)
    assert not erros, [e.message for e in erros]


def _venda(
    n: int,
    seller: str,
    compra: str,
    itens: Sequence[tuple[str, str]],
    status: str = "delivered",
    cliente: str = "c1",
) -> Venda:
    return (n, seller, compra, itens, status, cliente)


def _carregar(origem: Path, tmp_path: Path) -> Path:
    destino = tmp_path / "o.duckdb"
    carregar(origem, banco=destino)
    carregar_sinteticos(destino, ler_config(RAIZ / "config" / "sinteticos.yaml"), CHAVE, REF)
    return destino


def _banco(tmp_path: Path, vendas: Sequence[Venda]) -> Path:
    o = origem_vazia(tmp_path)
    escrever_csv(o, "customers", "c1,u1,01000,cidade,SP", "c2,u2,01000,cidade,RJ")
    escrever_csv(o, "sellers", "s1,01000,sp,SP", "s2,01000,sp,SP")
    escrever_csv(
        o,
        "products",
        "p1,beleza_saude,10,20,1,100,10,10,10",
        "p2,cama_mesa_banho,10,20,1,100,10,10,10",
    )
    escrever_csv(
        o,
        "orders",
        *(
            f"o{n},{cliente},{status},{compra},,,2018-09-01 00:00:00,2018-09-15 00:00:00"
            for n, _, compra, _, status, cliente in vendas
        ),
    )
    escrever_csv(
        o,
        "order_items",
        *(
            f"o{n},{i},{produto},{seller},2018-09-01 00:00:00,{preco},1.00"
            for n, seller, _, itens, _, _ in vendas
            for i, (produto, preco) in enumerate(itens, start=1)
        ),
    )
    return _carregar(o, tmp_path)


def _perfil(banco: Path, seller: str = "s1", ref: date = REF) -> dict[str, Any] | None:
    with RepositorioDuckDB("mercado", banco) as fonte:
        resultado = s2.perfil(fonte, seller_id=seller, data_referencia=ref, parametros=PARAMETROS)
    if resultado is None:
        return None
    saida = resultado.como_dict()
    _validar(saida)
    return saida


def _mensais(seller: str, por_mes: Sequence[int], primeiro: int = 1) -> list[Venda]:
    """``por_mes[i]`` pedidos delivered de 10,00 em ``MESES[i]``, com numeração a partir de
    ``primeiro``."""
    vendas: list[Venda] = []
    n = primeiro
    for mes, qtd in zip(MESES, por_mes, strict=True):
        for _ in range(qtd):
            vendas.append(_venda(n, seller, f"{mes}-10 10:00:00", [("p1", "10.00")]))
            n += 1
    return vendas


# ---------------------------------------------------------------------------- exemplo completo
@pytest.fixture
def banco_exemplo(tmp_path: Path) -> Path:
    """Seis pedidos entregues do s1 contados no perfil e seis pedidos que não podem contar."""
    vendas = [
        _venda(1, "s1", "2017-09-05 10:00:00", [("p1", "10.00")]),
        _venda(2, "s1", "2018-03-10 10:00:00", [("p1", "20.00"), ("p2", "30.00")]),
        _venda(3, "s1", "2018-03-11 10:00:00", [("p2", "40.00")], cliente="c2"),
        _venda(4, "s1", "2018-07-31 23:59:59", [("p1", "90.00")]),
        _venda(5, "s1", "2018-08-05 10:00:00", [("p1", "60.00")]),  # mês da referência
        _venda(6, "s1", "2018-08-20 23:00:00", [("p2", "70.00")]),  # no dia da referência
        _venda(7, "s1", "2018-03-12 10:00:00", [("p1", "500.00")], status="canceled"),
        _venda(8, "s1", "2018-08-21 00:00:00", [("p1", "500.00")]),  # depois da referência
        _venda(9, "s2", "2018-03-12 10:00:00", [("p1", "500.00")]),  # outro seller
        _venda(10, "s1", "2018-03-13 10:00:00", [("p1", "500.00")], status="shipped"),
    ]
    return _banco(tmp_path, vendas)


def test_perfil_completo_do_exemplo(banco_exemplo: Path) -> None:
    """Req 16.2, 16.3: volume, ticket médio e p75, mix e sazonalidade do assinante."""
    assert _perfil(banco_exemplo) == {
        "seller_id": "s1",
        "volume_por_categoria": [
            {"categoria": "beleza_saude", "pedidos": 4},
            {"categoria": "cama_mesa_banho", "pedidos": 3},
        ],
        # Pedidos: 10, 50, 40, 90, 60 e 70. Média 320 / 6, p75 = 60 + 0,75 x (70 - 60).
        "ticket_medio": 53.33,
        "ticket_p75": 67.5,
        # Janela: 2017-09 com 1 pedido, 2018-03 com 2 e 2018-07 com 1. (2 - 0) x 12 / 4 = 6.
        "sazonalidade": "alta",
        "amplitude_relativa": 6.0,
        "mix": [
            {"categoria": "beleza_saude", "uf": "SP", "participacao": 0.5714},
            {"categoria": "cama_mesa_banho", "uf": "SP", "participacao": 0.2857},
            {"categoria": "cama_mesa_banho", "uf": "RJ", "participacao": 0.1429},
        ],
        "data_referencia": "2018-08-20",
    }


def test_pedido_com_dois_itens_entra_uma_vez_no_ticket(banco_exemplo: Path) -> None:
    """O ticket é o valor do pedido (10 + 20 + ... por pedido), não o preço do item."""
    saida = _perfil(banco_exemplo)
    assert saida is not None
    assert saida["ticket_medio"] == pytest.approx(320 / 6, abs=0.005)


def test_referencia_anterior_exclui_os_pedidos_posteriores(banco_exemplo: Path) -> None:
    """Req 16.2: o perfil depende da Data_Referencia recebida e não da data atual."""
    saida = _perfil(banco_exemplo, ref=date(2018, 3, 20))
    assert saida is not None
    assert saida["data_referencia"] == "2018-03-20"
    # Até 2018-03-20 só há os pedidos 1, 2 e 3: 10, 50 e 40.
    assert saida["ticket_medio"] == pytest.approx(100 / 3, abs=0.005)
    assert saida["volume_por_categoria"] == [
        {"categoria": "beleza_saude", "pedidos": 2},  # empate: ordem alfabética
        {"categoria": "cama_mesa_banho", "pedidos": 2},
    ]
    assert _perfil(banco_exemplo) != saida


# ------------------------------------------------------------------- sazonalidade na fronteira
@pytest.mark.parametrize(
    ("por_mes", "amplitude", "classe"),
    [
        ([4] * 4 + [3] * 8, 0.3, "media"),  # 12 / 40
        ([3] * 6 + [2] * 6, 0.4, "media"),  # 12 / 30: exatamente 0,4 é media
        ([3] * 5 + [2] * 7, 0.4138, "alta"),  # 12 / 29: logo acima de 0,4
        ([11] * 6 + [9] * 6, 0.2, "media"),  # 24 / 120: exatamente 0,2 é media
        ([11] * 5 + [10] * 2 + [9] * 5, 0.2, "media"),  # outra combinação em 24 / 120
        ([5] * 12, 0.0, "baixa"),  # volume constante
        ([11, 9] + [10] * 10, 0.2, "media"),  # 24 / 120
        ([10] * 10 + [9, 12], 0.2975, "media"),  # 36 / 121
        ([0] * 11 + [1], 12.0, "alta"),  # um mês só: amplitude 12
    ],
)
def test_classe_da_sazonalidade_nas_fronteiras(
    tmp_path: Path, por_mes: list[int], amplitude: float, classe: str
) -> None:
    """Req 16.3: acima de 0,4 é alta, de 0,2 a 0,4 inclusive é media, abaixo de 0,2 é baixa."""
    esperada = Fraction((max(por_mes) - min(por_mes)) * 12, sum(por_mes))
    assert float(esperada) == pytest.approx(amplitude, abs=0.0001)
    saida = _perfil(_banco(tmp_path, _mensais("s1", por_mes)))
    assert saida is not None
    assert saida["sazonalidade"] == classe
    assert saida["amplitude_relativa"] == pytest.approx(amplitude, abs=0.0001)


def test_abaixo_de_0_2_e_baixa(tmp_path: Path) -> None:
    """24 / 121 = 0,198: logo abaixo de 0,2 é baixa."""
    # 6 meses de 11, 5 de 9 e 1 de 10: total 121, amplitude 24 / 121.
    saida = _perfil(_banco(tmp_path, _mensais("s1", [11] * 6 + [9] * 5 + [10])))
    assert saida is not None
    assert saida["amplitude_relativa"] == pytest.approx(24 / 121, abs=0.0001)
    assert saida["sazonalidade"] == "baixa"


def test_mes_sem_venda_conta_zero_na_janela(tmp_path: Path) -> None:
    """Dois pedidos no mesmo mês: (2 - 0) x 12 / 2 = 12, e a classe é alta."""
    saida = _perfil(_banco(tmp_path, _mensais("s1", [2] + [0] * 11)))
    assert saida is not None
    assert saida["amplitude_relativa"] == 12.0
    assert saida["sazonalidade"] == "alta"


def test_janela_vai_dos_12_meses_civis_antes_do_mes_da_referencia(tmp_path: Path) -> None:
    """Pedidos de 2017-07 (antes) e de 2018-08 (mês corrente) não entram na sazonalidade."""
    vendas = [
        *_mensais("s1", [1] * 12),
        _venda(500, "s1", "2017-07-31 23:59:59", [("p1", "10.00")]),
        _venda(501, "s1", "2018-08-01 00:00:00", [("p1", "10.00")]),
        _venda(502, "s1", "2018-08-02 00:00:00", [("p1", "10.00")]),
    ]
    saida = _perfil(_banco(tmp_path, vendas))
    assert saida is not None
    assert saida["amplitude_relativa"] == 0.0
    assert saida["sazonalidade"] == "baixa"
    # O histórico (volume) conta os 15 pedidos.
    assert saida["volume_por_categoria"] == [{"categoria": "beleza_saude", "pedidos": 15}]


def test_limiares_vem_da_configuracao(tmp_path: Path) -> None:
    """Req 48.2: mudar os limiares muda a classe sem mudar o código."""
    banco = _banco(tmp_path, _mensais("s1", [3] * 6 + [2] * 6))  # amplitude 0,4
    with RepositorioDuckDB("mercado", banco) as fonte:

        def classe(media: str, alta: str) -> str:
            parametros = s2.ParametrosPerfil(Fraction(media), Fraction(alta))
            resultado = s2.perfil(fonte, seller_id="s1", data_referencia=REF, parametros=parametros)
            assert resultado is not None
            return resultado.sazonalidade

        assert classe("0.2", "0.4") == "media"
        assert classe("0.2", "0.39") == "alta"
        assert classe("0.41", "0.5") == "baixa"


def test_parametros_padrao_da_configuracao_efetiva() -> None:
    """Os limiares do arquivo ``config/agentes/mercado.yaml`` são 0,2 e 0,4 (Req 16.3)."""
    efetiva = resolver(carregar_conjunto(), "mercado")
    parametros = s2.ParametrosPerfil.de_valores(efetiva.valores)
    assert (parametros.limiar_media, parametros.limiar_alta) == (Fraction(1, 5), Fraction(2, 5))


def test_parametros_invalidos_sao_recusados() -> None:
    for media, alta in ((0, 1), (-1, 1), (2, 1), (1, 1)):
        with pytest.raises(ValueError, match="limiar_media"):
            s2.ParametrosPerfil(Fraction(media), Fraction(alta))
    with pytest.raises(s2.ErroPerfil):
        s2.ParametrosPerfil.de_valores({})
    with pytest.raises(s2.ErroPerfil):
        s2.ParametrosPerfil.de_valores({"sazonalidade": {"limiar_media": 0.2}})
    with pytest.raises(s2.ErroPerfil):
        s2.ParametrosPerfil.de_valores({"sazonalidade": {"limiar_media": "x", "limiar_alta": 1}})
    with pytest.raises(s2.ErroPerfil):
        s2.ParametrosPerfil.de_valores({"sazonalidade": {"limiar_media": True, "limiar_alta": 1}})


# --------------------------------------------------------------------- dados insuficientes
def test_sem_pedido_do_assinante_devolve_none(banco_exemplo: Path) -> None:
    """Req 26.4: sem histórico, nenhuma estimativa."""
    assert _perfil(banco_exemplo, seller="s2", ref=date(2018, 3, 1)) is None
    assert _perfil(banco_exemplo, seller="inexistente") is None


def test_sem_pedido_na_janela_devolve_none(tmp_path: Path) -> None:
    """Tem histórico, mas nada nos 12 meses da janela: sem média mensal, sem estimativa."""
    banco = _banco(tmp_path, [_venda(1, "s1", "2017-07-01 10:00:00", [("p1", "10.00")])])
    assert _perfil(banco) is None


def test_so_pedidos_nao_entregues_devolve_none(tmp_path: Path) -> None:
    banco = _banco(
        tmp_path,
        [_venda(1, "s1", "2018-03-01 10:00:00", [("p1", "10.00")], status="canceled")],
    )
    assert _perfil(banco) is None


def test_item_sem_categoria_conta_no_ticket_mas_nao_no_volume(tmp_path: Path) -> None:
    """Produto sem categoria: entra no ticket e na sazonalidade, fica fora de volume e mix."""
    o = origem_vazia(tmp_path)
    escrever_csv(o, "customers", "c1,u1,01000,cidade,SP")
    escrever_csv(o, "sellers", "s1,01000,sp,SP")
    escrever_csv(o, "products", "p1,beleza_saude,10,20,1,100,10,10,10", "p3,,10,20,1,100,10,10,10")
    escrever_csv(
        o,
        "orders",
        "o1,c1,delivered,2018-03-10 10:00:00,,,2018-09-01 00:00:00,2018-09-15 00:00:00",
        "o2,c1,delivered,2018-03-11 10:00:00,,,2018-09-01 00:00:00,2018-09-15 00:00:00",
    )
    escrever_csv(
        o,
        "order_items",
        "o1,1,p1,s1,2018-09-01 00:00:00,10.00,1.00",
        "o2,1,p3,s1,2018-09-01 00:00:00,30.00,1.00",
    )
    saida = _perfil(_carregar(o, tmp_path))
    assert saida is not None
    assert saida["ticket_medio"] == 20.0
    assert saida["volume_por_categoria"] == [{"categoria": "beleza_saude", "pedidos": 1}]
    assert saida["mix"] == [{"categoria": "beleza_saude", "uf": "SP", "participacao": 1.0}]
    assert saida["amplitude_relativa"] == 12.0  # dois pedidos no mesmo mês


# --------------------------------------------------------------------- entrada e segurança
def test_entradas_invalidas_sao_recusadas(banco_exemplo: Path) -> None:
    with RepositorioDuckDB("mercado", banco_exemplo) as fonte:
        with pytest.raises(ValueError, match="seller_id"):
            s2.perfil(fonte, seller_id="", data_referencia=REF, parametros=PARAMETROS)
        with pytest.raises(ValueError, match="data_referencia"):
            s2.perfil(
                fonte,
                seller_id="s1",
                data_referencia=None,  # type: ignore[arg-type]
                parametros=PARAMETROS,
            )


def test_valor_malicioso_vai_como_parametro(banco_exemplo: Path) -> None:
    """O seller_id é parâmetro da consulta, nunca texto do SQL."""
    assert _perfil(banco_exemplo, seller="x' OR '1'='1") is None


def test_saida_nao_tem_pii() -> None:
    """A saída só tem as chaves do contrato, e nenhuma é de cliente."""
    assert set(ESQUEMA["properties"]) == {
        "seller_id",
        "volume_por_categoria",
        "ticket_medio",
        "ticket_p75",
        "sazonalidade",
        "amplitude_relativa",
        "n_pedidos",
        "n_pedidos_janela",
        "dados_insuficientes",
        "motivo",
        "mix",
        "data_referencia",
    }


# ------------------------------------------------------------------- visão e acesso do agente
CONSULTAS = (
    s2.CONSULTA_TICKET,
    s2.CONSULTA_VOLUME,
    s2.CONSULTA_MIX,
    s2.CONSULTA_SAZONALIDADE,
)


def test_consultas_do_perfil_sao_so_do_mercado(banco_exemplo: Path) -> None:
    """Req 21.5: as quatro consultas estão registradas no Mercado e nos outros agentes não."""
    for nome in CONSULTAS:
        assert CONSULTAS_POR_AGENTE["mercado"][nome] == f"{nome}.sql"
        for outro in ("amigao", "reviews_alertas", "reativacao"):
            assert nome not in CONSULTAS_POR_AGENTE.get(outro, {})
            with RepositorioDuckDB(outro, banco_exemplo) as fonte, pytest.raises(ErroAcessoVisao):
                fonte.consultar(nome, {})


def test_sql_do_perfil_le_so_a_visao_de_demanda_e_nao_usa_a_data_atual() -> None:
    for nome in CONSULTAS:
        sql = (RAIZ / "src/olist/dados/sql" / f"{nome}.sql").read_text("utf-8").lower()
        assert "v_mercado_demanda" in sql
        for proibido in ("now()", "current_date", "current_timestamp", "today()"):
            assert proibido not in sql
        for tabela in ("from orders", "from customers", "from sellers", "join "):
            assert tabela not in sql.replace("left join por_mes", "").replace(
                "from meses left join vendas", ""
            ), (nome, tabela)


def test_perfil_nao_depende_da_data_atual(banco_exemplo: Path) -> None:
    """Mesma Data_Referencia, mesma saída (nada lê relógio)."""
    assert _perfil(banco_exemplo) == _perfil(banco_exemplo)


# --------------------------------------------------------------------- propriedades
# Feature: olist-ai-agents-marketplace, Req 16.3 (sem número de Property atribuído na matriz do
# design; a 18.10 cobre as Properties 22 e 23 do ranking): a classe da sazonalidade segue a
# amplitude relativa exata e os limiares para qualquer limiar e qualquer volume mensal.
@settings(max_examples=300)
@given(
    por_mes=st.lists(st.integers(min_value=0, max_value=500), min_size=12, max_size=12),
    media=st.fractions(min_value=Fraction(1, 100), max_value=Fraction(3, 2)),
    folga=st.fractions(min_value=Fraction(1, 100), max_value=Fraction(3, 2)),
)
def test_classe_segue_a_amplitude_e_os_limiares(
    por_mes: list[int], media: Fraction, folga: Fraction
) -> None:
    alta = media + folga
    parametros = s2.ParametrosPerfil(media, alta)
    amplitude = s2.amplitude_relativa(sum(por_mes), max(por_mes), min(por_mes))
    if sum(por_mes) == 0:
        assert amplitude is None
        return
    assert amplitude is not None
    assert amplitude == Fraction((max(por_mes) - min(por_mes)) * 12, sum(por_mes))
    classe = s2.classificar_sazonalidade(amplitude, parametros)
    assert classe == ("alta" if amplitude > alta else "media" if amplitude >= media else "baixa")
    # Fronteiras exatas: o limiar alta ainda é media, e o limiar media já é media.
    assert s2.classificar_sazonalidade(alta, parametros) == "media"
    assert s2.classificar_sazonalidade(media, parametros) == "media"
    assert s2.classificar_sazonalidade(media - Fraction(1, 10**9), parametros) == "baixa"
    assert s2.classificar_sazonalidade(alta + Fraction(1, 10**9), parametros) == "alta"


class _BancoDaPropriedade:
    """Um banco único da Carga_CSV, ao qual cada exemplo acrescenta um seller novo."""

    def __init__(self, caminho: Path) -> None:
        self.caminho = caminho
        self.sellers = count(1)
        self.pedidos = count(1)

    def inserir(self, seller: str, pedidos: Sequence[tuple[str, str, str, str]]) -> None:
        """``pedidos``: (compra, status, preço, UF 'c1' ou 'c2')."""
        con = duckdb.connect(str(self.caminho))
        try:
            for compra, status, preco, cliente in pedidos:
                n = next(self.pedidos)
                con.execute(
                    "INSERT INTO orders (order_id, customer_id, order_status, "
                    "order_purchase_timestamp) VALUES (?, ?, ?, CAST(? AS TIMESTAMP))",
                    [f"x{n}", cliente, status, compra],
                )
                con.execute(
                    "INSERT INTO order_items (order_id, order_item_id, product_id, seller_id, "
                    "price, freight_value) VALUES (?, 1, 'p1', ?, CAST(? AS DECIMAL(12,2)), 1)",
                    [f"x{n}", seller, preco],
                )
        finally:
            con.close()


@pytest.fixture(scope="module")
def banco_propriedade(tmp_path_factory: pytest.TempPathFactory) -> _BancoDaPropriedade:
    pasta = tmp_path_factory.mktemp("perfil_propriedade")
    return _BancoDaPropriedade(
        _banco(pasta, [_venda(1, "s2", "2018-03-10 10:00:00", [("p1", "1")])])
    )


def _p75(valores: list[Fraction]) -> Fraction:
    """quantile_cont(0,75): interpolação linear sobre a lista ordenada."""
    ordenados = sorted(valores)
    posicao = Fraction(3, 4) * (len(ordenados) - 1)
    baixo = int(posicao)
    alto = min(baixo + 1, len(ordenados) - 1)
    return ordenados[baixo] + (posicao - baixo) * (ordenados[alto] - ordenados[baixo])


# Feature: olist-ai-agents-marketplace, Req 16.2 e 16.3 (sem número de Property atribuído): o
# perfil do SQL coincide com o cálculo de referência em Python para qualquer histórico, e a saída
# sempre valida contra o JSON Schema do S2.
@settings(max_examples=120, deadline=None)
@given(
    por_mes=st.lists(st.integers(min_value=0, max_value=6), min_size=12, max_size=12),
    mes_corrente=st.integers(min_value=0, max_value=3),
    antigos=st.integers(min_value=0, max_value=3),
    ignorados=st.integers(min_value=0, max_value=3),
    precos=st.lists(st.integers(min_value=1, max_value=100_000), min_size=1, max_size=200),
    ufs=st.lists(st.sampled_from(["c1", "c2"]), min_size=1, max_size=200),
)
def test_perfil_coincide_com_a_referencia(
    banco_propriedade: _BancoDaPropriedade,
    por_mes: list[int],
    mes_corrente: int,
    antigos: int,
    ignorados: int,
    precos: list[int],
    ufs: list[str],
) -> None:
    seller = f"prop{next(banco_propriedade.sellers)}"
    datas = [
        f"{mes}-10 10:00:00" for mes, qtd in zip(MESES, por_mes, strict=True) for _ in range(qtd)
    ]
    datas += ["2018-08-05 10:00:00"] * mes_corrente + ["2017-06-15 10:00:00"] * antigos
    entregues = [
        (d, "delivered", f"{precos[i % len(precos)] / 100:.2f}", ufs[i % len(ufs)])
        for i, d in enumerate(datas)
    ]
    descartados = [("2018-03-10 10:00:00", "canceled", "999.00", "c1")] * ignorados + [
        ("2018-08-21 00:00:00", "delivered", "999.00", "c1")
    ] * ignorados
    banco_propriedade.inserir(seller, entregues + descartados)

    saida = _perfil(banco_propriedade.caminho, seller=seller)
    na_janela = sum(por_mes)
    if not entregues or na_janela == 0:
        assert saida is None
        return
    assert saida is not None

    valores = [Fraction(p[2]) for p in entregues]
    assert saida["ticket_medio"] == pytest.approx(float(sum(valores) / len(valores)), abs=0.0051)
    assert saida["ticket_p75"] == pytest.approx(float(_p75(valores)), abs=0.0051)

    amplitude = Fraction((max(por_mes) - min(por_mes)) * 12, na_janela)
    assert saida["amplitude_relativa"] == pytest.approx(float(amplitude), abs=0.00006)
    assert saida["sazonalidade"] == s2.classificar_sazonalidade(amplitude, PARAMETROS)

    volume = {v["categoria"]: v["pedidos"] for v in saida["volume_por_categoria"]}
    assert volume == {"beleza_saude": len(entregues)}
    esperado_mix: dict[str, int] = {}
    for _, _, _, cliente in entregues:
        uf = "SP" if cliente == "c1" else "RJ"
        esperado_mix[uf] = esperado_mix.get(uf, 0) + 1
    mix = {m["uf"]: m["participacao"] for m in saida["mix"]}
    assert set(mix) == set(esperado_mix)
    for uf, qtd in esperado_mix.items():
        assert mix[uf] == pytest.approx(qtd / len(entregues), abs=0.00006)
    assert sum(mix.values()) == pytest.approx(1.0, abs=0.0005)
