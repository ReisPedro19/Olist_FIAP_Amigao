"""Mercado S2 Perfil_Assinante (tarefas 18.2 e 18.18; Req 16.2, 16.3, 16.17, 16.19, 26.4).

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
# Meses de ``_mensais``. Sem pedido de nenhum seller depois de 2018-07, o mês-âncora é 2018-07 e a
# janela da sazonalidade vai de 2017-08 a 2018-07 (D-M4, DA; Req 16.17).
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


def _perfil(banco: Path, seller: str = "s1", ref: date = REF) -> dict[str, Any]:
    with RepositorioDuckDB("mercado", banco) as fonte:
        resultado = s2.perfil(fonte, seller_id=seller, data_referencia=ref, parametros=PARAMETROS)
    saida = resultado.como_dict()
    _validar(saida)
    assert saida["n_pedidos_janela"] <= saida["n_pedidos"]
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
        # Mês-âncora 2018-08, janela 2017-09 a 2018-08: 2017-09 com 1 pedido, 2018-03 com 2,
        # 2018-07 com 1 e 2018-08 com 2. (2 - 0) x 12 / 6 = 4.
        "sazonalidade": "alta",
        "amplitude_relativa": 4.0,
        "mix": [
            {"categoria": "beleza_saude", "uf": "SP", "participacao": 0.5714},
            {"categoria": "cama_mesa_banho", "uf": "SP", "participacao": 0.2857},
            {"categoria": "cama_mesa_banho", "uf": "RJ", "participacao": 0.1429},
        ],
        "n_pedidos": 6,
        "n_pedidos_janela": 6,
        "dados_insuficientes": False,
        "motivo": None,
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


def test_janela_termina_no_mes_ancora_e_inclui_o_mes_incompleto(tmp_path: Path) -> None:
    """Req 16.17: com pedidos em 2018-08 (mês da Data_Referencia, incompleto), o mês-âncora é
    2018-08 e a janela vai de 2017-09 a 2018-08. Pedidos de 2017-07 e 2017-08 ficam de fora."""
    vendas = [
        *_mensais("s1", [1] * 12),
        _venda(500, "s1", "2017-07-31 23:59:59", [("p1", "10.00")]),
        _venda(501, "s1", "2018-08-01 00:00:00", [("p1", "10.00")]),
        _venda(502, "s1", "2018-08-02 00:00:00", [("p1", "10.00")]),
    ]
    saida = _perfil(_banco(tmp_path, vendas))
    # 2017-09 a 2018-07 com 1 cada (11 meses) e 2018-08 com 2: (2 - 1) x 12 / 13.
    assert saida["n_pedidos"] == 15
    assert saida["n_pedidos_janela"] == 13
    assert saida["amplitude_relativa"] == pytest.approx(12 / 13, abs=0.0001)
    assert saida["sazonalidade"] == "alta"
    # O histórico (volume) conta os 15 pedidos.
    assert saida["volume_por_categoria"] == [{"categoria": "beleza_saude", "pedidos": 15}]


def test_ancora_vem_de_qualquer_seller_e_mes_sem_pedido_do_assinante_conta_zero(
    tmp_path: Path,
) -> None:
    """O s2 vende só em 2018-03, mas o s1 vendeu em 2018-07: o mês-âncora é 2018-07 e os meses
    sem pedido do s2 contam 0 (2 pedidos em um mês: (2 - 0) x 12 / 2 = 12)."""
    vendas = [
        _venda(1, "s2", "2018-03-10 10:00:00", [("p1", "10.00")]),
        _venda(2, "s2", "2018-03-11 10:00:00", [("p1", "10.00")]),
        _venda(3, "s1", "2018-07-15 10:00:00", [("p1", "10.00")]),
    ]
    saida = _perfil(_banco(tmp_path, vendas), seller="s2")
    assert saida["n_pedidos_janela"] == 2
    assert saida["amplitude_relativa"] == 12.0


def test_ancora_ignora_pedidos_nao_entregues_e_posteriores_a_referencia(tmp_path: Path) -> None:
    """Só pedido delivered até o fim do dia da Data_Referencia define o mês-âncora."""
    vendas = [
        _venda(1, "s1", "2018-03-10 10:00:00", [("p1", "10.00")]),
        _venda(2, "s2", "2018-07-10 10:00:00", [("p1", "10.00")], status="canceled"),
        _venda(3, "s2", "2018-08-21 00:00:00", [("p1", "10.00")]),  # depois da referência
        _venda(4, "s2", "2018-08-20 23:59:59", [("p1", "10.00")]),  # no último dia
    ]
    banco = _banco(tmp_path, vendas)
    # Âncora 2018-08 (pedido 4): a janela vai de 2017-09 a 2018-08, e o pedido 3 não entra.
    s2_ = _perfil(banco, seller="s2")
    assert (s2_["n_pedidos"], s2_["n_pedidos_janela"]) == (1, 1)
    # Antes do pedido 4, a âncora é 2018-03: nada do s1 muda.
    saida = _perfil(banco, ref=date(2018, 7, 31))
    assert (saida["n_pedidos"], saida["n_pedidos_janela"]) == (1, 1)


def test_pedido_do_assinante_depois_da_referencia_no_mes_ancora_fica_fora(tmp_path: Path) -> None:
    """Mesmo dentro do mês-âncora, pedido depois do fim do dia da Data_Referencia não conta."""
    vendas = [
        _venda(1, "s1", "2018-08-10 10:00:00", [("p1", "10.00")]),
        _venda(2, "s1", "2018-08-25 10:00:00", [("p1", "10.00")]),
    ]
    saida = _perfil(_banco(tmp_path, vendas))
    assert (saida["n_pedidos"], saida["n_pedidos_janela"]) == (1, 1)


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
def _assert_insuficiente(saida: Mapping[str, Any]) -> None:
    """Req 16.19 e 26.4: perfil incompleto, sem estimativa de ticket nem sazonalidade."""
    assert saida["dados_insuficientes"] is True
    assert saida["motivo"] == "perfil_insuficiente"
    assert saida["ticket_medio"] is None
    assert saida["ticket_p75"] is None
    assert saida["sazonalidade"] is None
    assert saida["amplitude_relativa"] is None
    assert 0 in (saida["n_pedidos"], saida["n_pedidos_janela"])


def test_sem_pedido_do_assinante_devolve_perfil_insuficiente(banco_exemplo: Path) -> None:
    """Req 16.19, 26.4: sem histórico, nenhuma estimativa e contadores em 0."""
    for seller, ref in (("s2", date(2018, 3, 1)), ("inexistente", REF)):
        saida = _perfil(banco_exemplo, seller=seller, ref=ref)
        _assert_insuficiente(saida)
        assert (saida["n_pedidos"], saida["n_pedidos_janela"]) == (0, 0)
        assert saida["volume_por_categoria"] == []
        assert saida["mix"] == []


def test_sem_pedido_na_janela_devolve_perfil_insuficiente_com_volume_e_mix(tmp_path: Path) -> None:
    """Req 16.19, DB: tem histórico fora da janela. O perfil é incompleto, não vazio: volume e mix
    saem preenchidos (o S3 usa o mix para a exclusão "já vende")."""
    vendas = [
        _venda(1, "s1", "2017-07-01 10:00:00", [("p2", "10.00")]),
        _venda(2, "s2", "2018-07-15 10:00:00", [("p1", "10.00")]),  # âncora 2018-07
    ]
    saida = _perfil(_banco(tmp_path, vendas))
    _assert_insuficiente(saida)
    assert (saida["n_pedidos"], saida["n_pedidos_janela"]) == (1, 0)
    assert saida["volume_por_categoria"] == [{"categoria": "cama_mesa_banho", "pedidos": 1}]
    assert saida["mix"] == [{"categoria": "cama_mesa_banho", "uf": "SP", "participacao": 1.0}]


def test_so_pedidos_nao_entregues_devolve_perfil_insuficiente(tmp_path: Path) -> None:
    banco = _banco(
        tmp_path,
        [_venda(1, "s1", "2018-03-01 10:00:00", [("p1", "10.00")], status="canceled")],
    )
    saida = _perfil(banco)
    _assert_insuficiente(saida)
    assert (saida["n_pedidos"], saida["n_pedidos_janela"]) == (0, 0)


def test_plataforma_sem_pedido_entregue_nao_tem_ancora(tmp_path: Path) -> None:
    """Sem nenhum delivered até a Data_Referencia, a janela é vazia e o perfil é insuficiente."""
    banco = _banco(tmp_path, [_venda(1, "s1", "2018-09-01 10:00:00", [("p1", "10.00")])])
    saida = _perfil(banco)
    _assert_insuficiente(saida)
    assert (saida["n_pedidos"], saida["n_pedidos_janela"]) == (0, 0)


def test_contadores_vem_da_mesma_fonte_com_price_nulo(tmp_path: Path) -> None:
    """Pedido delivered com price nulo conta em n_pedidos e em n_pedidos_janela (sem filtro de
    price) e fica fora do ticket."""
    o = origem_vazia(tmp_path)
    escrever_csv(o, "customers", "c1,u1,01000,cidade,SP")
    escrever_csv(o, "sellers", "s1,01000,sp,SP")
    escrever_csv(o, "products", "p1,beleza_saude,10,20,1,100,10,10,10")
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
        "o2,1,p1,s1,2018-09-01 00:00:00,,1.00",
    )
    saida = _perfil(_carregar(o, tmp_path))
    assert (saida["n_pedidos"], saida["n_pedidos_janela"]) == (2, 2)
    assert saida["ticket_medio"] == 10.0
    assert saida["dados_insuficientes"] is False


def test_todos_os_pedidos_sem_price_acusa_erro(tmp_path: Path) -> None:
    o = origem_vazia(tmp_path)
    escrever_csv(o, "customers", "c1,u1,01000,cidade,SP")
    escrever_csv(o, "sellers", "s1,01000,sp,SP")
    escrever_csv(o, "products", "p1,beleza_saude,10,20,1,100,10,10,10")
    escrever_csv(
        o,
        "orders",
        "o1,c1,delivered,2018-03-10 10:00:00,,,2018-09-01 00:00:00,2018-09-15 00:00:00",
    )
    escrever_csv(o, "order_items", "o1,1,p1,s1,2018-09-01 00:00:00,,1.00")
    with pytest.raises(s2.ErroPerfil, match="price"):
        _perfil(_carregar(o, tmp_path))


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
    saida = _perfil(banco_exemplo, seller="x' OR '1'='1")
    assert (saida["n_pedidos"], saida["n_pedidos_janela"]) == (0, 0)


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
        self.ancora = ANCORA_INICIAL  # índice em MESES_PROPRIEDADE do mês-âncora atual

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


# Feature: olist-ai-agents-marketplace, Req 16.2, 16.17 e 16.19 (sem número de Property atribuído
# na matriz do design; a 18.10 cobre as Properties 22 e 23 do ranking): o perfil do SQL coincide
# com o cálculo de referência em Python para qualquer histórico, com a janela ancorada no último
# mês com pedido delivered da plataforma. Vale também a coerência de dados_insuficientes, motivo e
# nulos, n_pedidos_janela <= n_pedidos, e a saída valida contra o JSON Schema do S2.
MESES_PROPRIEDADE = [*MESES, "2018-08"]  # 13 meses; o mês-âncora mínimo é 2018-03 (índice 7)
ANCORA_INICIAL = MESES_PROPRIEDADE.index("2018-03")


@settings(max_examples=120, deadline=None)
@given(
    por_mes=st.lists(st.integers(min_value=0, max_value=6), min_size=13, max_size=13),
    antigos=st.integers(min_value=0, max_value=3),
    ignorados=st.integers(min_value=0, max_value=3),
    precos=st.lists(st.integers(min_value=1, max_value=100_000), min_size=1, max_size=200),
    ufs=st.lists(st.sampled_from(["c1", "c2"]), min_size=1, max_size=200),
)
def test_perfil_coincide_com_a_referencia(
    banco_propriedade: _BancoDaPropriedade,
    por_mes: list[int],
    antigos: int,
    ignorados: int,
    precos: list[int],
    ufs: list[str],
) -> None:
    seller = f"prop{next(banco_propriedade.sellers)}"
    datas = [
        f"{mes}-10 10:00:00"
        for mes, qtd in zip(MESES_PROPRIEDADE, por_mes, strict=True)
        for _ in range(qtd)
    ]
    datas += ["2017-03-15 10:00:00"] * antigos  # antes de qualquer janela possível
    entregues = [
        (d, "delivered", f"{precos[i % len(precos)] / 100:.2f}", ufs[i % len(ufs)])
        for i, d in enumerate(datas)
    ]
    descartados = [("2018-03-10 10:00:00", "canceled", "999.00", "c1")] * ignorados + [
        ("2018-08-21 00:00:00", "delivered", "999.00", "c1")
    ] * ignorados
    # Mês-âncora: o mais recente entre o da plataforma até agora e o dos pedidos deste seller.
    com_pedido = [i for i, qtd in enumerate(por_mes) if qtd > 0]
    ancora = max([banco_propriedade.ancora, *com_pedido])
    banco_propriedade.ancora = ancora
    banco_propriedade.inserir(seller, entregues + descartados)
    saida = _perfil(banco_propriedade.caminho, seller=seller)
    janela = [por_mes[i] if 0 <= i < 13 else 0 for i in range(ancora - 11, ancora + 1)]
    n_janela = sum(janela)
    assert saida["n_pedidos"] == len(entregues)
    assert saida["n_pedidos_janela"] == n_janela
    assert saida["n_pedidos_janela"] <= saida["n_pedidos"]
    assert saida["dados_insuficientes"] is (n_janela == 0 or not entregues)
    assert saida["motivo"] == ("perfil_insuficiente" if saida["dados_insuficientes"] else None)
    if saida["dados_insuficientes"]:
        _assert_insuficiente(saida)
        return
    valores = [Fraction(p[2]) for p in entregues]
    assert saida["ticket_medio"] == pytest.approx(float(sum(valores) / len(valores)), abs=0.0051)
    assert saida["ticket_p75"] == pytest.approx(float(_p75(valores)), abs=0.0051)
    amplitude = Fraction((max(janela) - min(janela)) * 12, n_janela)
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


# Feature: olist-ai-agents-marketplace, Req 16.2 e 16.19 (sem número de Property atribuído):
# a regra n_pedidos_janela <= n_pedidos e a coerência de dados_insuficientes, motivo e nulos valem
# para qualquer par de contadores no objeto do perfil, e o esquema recusa o par incoerente.
@settings(max_examples=200)
@given(
    n_pedidos=st.integers(min_value=0, max_value=1000),
    n_janela=st.integers(min_value=0, max_value=1000),
)
def test_contadores_e_coerencia_do_perfil(n_pedidos: int, n_janela: int) -> None:
    insuficiente = n_pedidos < 1 or n_janela < 1
    resultado = s2.ResultadoPerfil(
        seller_id="s1",
        data_referencia=REF,
        volume_por_categoria=(),
        ticket_medio=None if insuficiente else 10.0,
        ticket_p75=None if insuficiente else 12.0,
        sazonalidade=None if insuficiente else "baixa",
        amplitude_relativa=None if insuficiente else 0.1,
        mix=(),
        n_pedidos=n_pedidos,
        n_pedidos_janela=n_janela,
    )
    saida = resultado.como_dict()
    assert saida["dados_insuficientes"] is insuficiente
    assert saida["motivo"] == ("perfil_insuficiente" if insuficiente else None)
    # O esquema aceita a saída coerente quando a regra n_pedidos_janela <= n_pedidos vale e a
    # recusa quando ela falha só se algum contador for 0 (a regra em si é do teste e do S2).
    if n_janela <= n_pedidos:
        _validar(saida)
    if insuficiente:
        assert saida["ticket_medio"] is saida["ticket_p75"] is saida["sazonalidade"] is None
        assert saida["amplitude_relativa"] is None
    else:
        # Preenchido com dados_insuficientes verdadeiro: o esquema recusa.
        assert not VALIDADOR.is_valid({**saida, "dados_insuficientes": True})
