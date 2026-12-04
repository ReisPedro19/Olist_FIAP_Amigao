"""Integridade referencial, pedidos inconsistentes e datas nulas (Req 27.6, 27.8, 6.9)."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

from olist.dados.carga_csv import carregar, formatar_relatorio
from olist.dados.qualidade import (
    RELACOES,
    VerificadorQualidade,
    excluido_do_risco,
    pedido_inconsistente,
)
from olist.dados.tipos import COLUNAS_TIPADAS, Valor
from tests.dados.csv_util import escrever_csv, origem_vazia

T0 = datetime(2018, 1, 10, 12, 0, 0)


def _linha(tabela: str, **valores: Valor) -> tuple[Valor, ...]:
    """Linha completa da tabela, com None nas colunas não informadas."""
    return tuple(valores.get(nome) for nome, _ in COLUNAS_TIPADAS[tabela])


def _pedido(oid: str, cliente: str = "c1", compra: datetime | None = T0, **extra: Valor):
    return _linha(
        "orders", order_id=oid, customer_id=cliente, order_purchase_timestamp=compra, **extra
    )


# --- regras puras -------------------------------------------------------------------------


def test_entrega_antes_da_compra_e_inconsistente() -> None:
    assert pedido_inconsistente(T0, T0 - timedelta(seconds=1))


def test_entrega_igual_ou_depois_da_compra_e_consistente() -> None:
    assert not pedido_inconsistente(T0, T0)
    assert not pedido_inconsistente(T0, T0 + timedelta(days=5))


def test_data_nula_nao_marca_inconsistencia() -> None:
    assert not pedido_inconsistente(None, T0)
    assert not pedido_inconsistente(T0, None)


def test_sem_entrega_ou_sem_estimativa_sai_do_risco() -> None:
    assert excluido_do_risco(None, T0)
    assert excluido_do_risco(T0, None)
    assert excluido_do_risco(None, None)
    assert not excluido_do_risco(T0, T0)


@given(
    st.datetimes(min_value=datetime(2016, 1, 1), max_value=datetime(2019, 1, 1)),
    st.datetimes(min_value=datetime(2016, 1, 1), max_value=datetime(2019, 1, 1)),
)
def test_inconsistente_equivale_a_entrega_menor_que_compra(a: datetime, b: datetime) -> None:
    assert pedido_inconsistente(a, b) == (b < a)


# --- integridade referencial --------------------------------------------------------------


def test_sem_orfaos_quando_todas_as_chaves_existem() -> None:
    v = VerificadorQualidade()
    v.observar("customers", [_linha("customers", customer_id="c1")])
    v.observar("orders", [_pedido("o1")])
    v.observar("sellers", [_linha("sellers", seller_id="s1")])
    v.observar("products", [_linha("products", product_id="p1")])
    v.observar(
        "order_items",
        [_linha("order_items", order_id="o1", product_id="p1", seller_id="s1")],
    )
    v.observar("order_payments", [_linha("order_payments", order_id="o1")])
    v.observar("order_reviews", [_linha("order_reviews", review_id="r1", order_id="o1")])
    r = v.resultado()
    assert len(r.orfaos) == len(RELACOES) == 6
    assert r.total_orfaos == 0


def test_cada_relacao_conta_suas_orfas() -> None:
    v = VerificadorQualidade()
    v.observar("customers", [_linha("customers", customer_id="c1")])
    v.observar("orders", [_pedido("o1", cliente="c9"), _pedido("o2")])
    v.observar("sellers", [_linha("sellers", seller_id="s1")])
    v.observar("products", [_linha("products", product_id="p1")])
    v.observar(
        "order_items",
        [
            _linha("order_items", order_id="o1", product_id="p1", seller_id="s1"),
            _linha("order_items", order_id="oX", product_id="pX", seller_id="s1"),
            _linha("order_items", order_id="oX", product_id="p1", seller_id="sX"),
        ],
    )
    v.observar(
        "order_payments",
        [_linha("order_payments", order_id="oY"), _linha("order_payments", order_id="o2")],
    )
    v.observar("order_reviews", [_linha("order_reviews", review_id="r1", order_id="oZ")])
    por_relacao = {o.relacao.nome: o for o in v.resultado().orfaos}
    assert por_relacao["orders.customer_id -> customers.customer_id"].linhas == 1
    itens_pedido = por_relacao["order_items.order_id -> orders.order_id"]
    assert (itens_pedido.linhas, itens_pedido.valores_distintos) == (2, 1)
    assert itens_pedido.exemplos == ("oX",)
    assert por_relacao["order_items.product_id -> products.product_id"].linhas == 1
    assert por_relacao["order_items.seller_id -> sellers.seller_id"].linhas == 1
    assert por_relacao["order_payments.order_id -> orders.order_id"].exemplos == ("oY",)
    assert por_relacao["order_reviews.order_id -> orders.order_id"].linhas == 1


def test_ordem_das_tabelas_nao_muda_o_resultado() -> None:
    pai = ("customers", [_linha("customers", customer_id="c1")])
    filho = ("orders", [_pedido("o1", cliente="c1"), _pedido("o2", cliente="c2")])
    a, b = VerificadorQualidade(), VerificadorQualidade()
    a.observar(*pai)
    a.observar(*filho)
    b.observar(*filho)
    b.observar(*pai)
    assert a.resultado() == b.resultado()


def test_chave_estrangeira_nula_nao_e_orfa() -> None:
    v = VerificadorQualidade()
    v.observar("orders", [_linha("orders", order_id="o1", customer_id=None)])
    assert v.resultado().total_orfaos == 0


def test_exemplos_limitados_e_ordenados() -> None:
    v = VerificadorQualidade()
    v.observar("orders", [_pedido(f"o{i}", cliente=f"x{i}") for i in (9, 3, 7, 1, 5, 2, 8)])
    (o,) = [o for o in v.resultado().orfaos if o.relacao.filha == "orders"]
    assert o.linhas == o.valores_distintos == 7
    assert o.exemplos == ("x1", "x2", "x3", "x5", "x7")


# --- pedidos inconsistentes e datas nulas -------------------------------------------------


def test_pedidos_inconsistentes_ficam_marcados_e_ordenados() -> None:
    v = VerificadorQualidade()
    antes = T0 - timedelta(days=1)
    v.observar(
        "orders",
        [
            _pedido("o2", order_delivered_customer_date=antes, order_estimated_delivery_date=T0),
            _pedido("o1", order_delivered_customer_date=antes, order_estimated_delivery_date=T0),
            _pedido(
                "o3",
                order_delivered_customer_date=T0 + timedelta(days=3),
                order_estimated_delivery_date=T0,
            ),
        ],
    )
    r = v.resultado()
    assert r.pedidos_inconsistentes == ("o1", "o2")
    assert r.pedidos_excluidos_do_risco == 0


def test_datas_nulas_sao_contabilizadas_sem_contar_duas_vezes() -> None:
    v = VerificadorQualidade()
    v.observar(
        "orders",
        [
            _pedido("o1", order_estimated_delivery_date=T0),  # sem entrega
            _pedido("o2", order_delivered_customer_date=T0),  # sem estimativa
            _pedido("o3"),  # sem as duas
            _pedido("o4", order_delivered_customer_date=T0, order_estimated_delivery_date=T0),
        ],
    )
    r = v.resultado()
    assert r.pedidos_sem_entrega == 2
    assert r.pedidos_sem_estimativa == 2
    assert r.pedidos_excluidos_do_risco == 3
    assert r.pedidos_inconsistentes == ()


def test_resultado_pode_ser_chamado_duas_vezes() -> None:
    v = VerificadorQualidade()
    v.observar("orders", [_pedido("o1")])
    assert v.resultado() == v.resultado()


# --- integração com a leitura em blocos ---------------------------------------------------

_DT = "2018-01-10 12:00:00"
_ANTES = "2018-01-09 12:00:00"


def test_carregar_preenche_o_resultado_de_qualidade(tmp_path: Path) -> None:
    origem = origem_vazia(tmp_path)
    escrever_csv(origem, "customers", "c1,u1,01000,sp,SP")
    escrever_csv(
        origem,
        "orders",
        f"o1,c1,delivered,{_DT},,,{_ANTES},{_DT}",  # entrega antes da compra
        f"o2,cX,shipped,{_DT},,,,{_DT}",  # cliente órfão e sem entrega
    )
    escrever_csv(origem, "order_payments", "oY,1,credit_card,1,10.00")
    relatorio = carregar(origem, tamanho_bloco=1)
    q = relatorio.qualidade
    assert q is not None
    assert q.pedidos_inconsistentes == ("o1",)
    assert q.pedidos_sem_entrega == 1
    assert q.pedidos_excluidos_do_risco == 1
    assert q.total_orfaos == 2  # orders.customer_id (cX) e order_payments.order_id (oY)


def test_texto_do_relatorio_traz_orfaos_e_inconsistentes(tmp_path: Path) -> None:
    origem = origem_vazia(tmp_path)
    escrever_csv(origem, "orders", f"o1,cX,delivered,{_DT},,,{_ANTES},{_DT}")
    texto = formatar_relatorio(carregar(origem))
    assert "orders.customer_id -> customers.customer_id: 1 (ex.: cX)" in texto
    assert "Pedidos inconsistentes (entrega antes da compra): 1" in texto
    assert "Pedidos fora do cálculo de risco por data nula: 0" in texto


# --- duplicidades de chave (Req 27.7) -----------------------------------------------------


def test_duplicidades_contam_as_repeticoes_por_arquivo() -> None:
    v = VerificadorQualidade()
    v.observar("customers", [_linha("customers", customer_id="c1")] * 3)  # 2 repetições
    v.observar("orders", [_pedido("o1"), _pedido("o2")])
    v.observar(
        "order_items",
        [
            _linha("order_items", order_id="o1", order_item_id=1),
            _linha("order_items", order_id="o1", order_item_id=2),  # item diferente: ok
            _linha("order_items", order_id="o1", order_item_id=1),  # repetido
        ],
    )
    v.observar(
        "order_reviews",
        [
            _linha("order_reviews", review_id="r1", order_id="o1"),
            _linha("order_reviews", review_id="r1", order_id="o2"),  # mesmo review_id, outro pedido
        ],
    )
    d = v.resultado().duplicidades
    assert d["customers"] == 2
    assert d["orders"] == 0
    assert d["order_items"] == 1
    assert d["order_reviews"] == 0
    assert d["products"] == 0  # tabela sem linhas observadas


def test_duplicidade_atravessa_blocos() -> None:
    v = VerificadorQualidade()
    v.observar("sellers", [_linha("sellers", seller_id="s1")])
    v.observar("sellers", [_linha("sellers", seller_id="s1"), _linha("sellers", seller_id="s2")])
    assert v.resultado().duplicidades["sellers"] == 1


def test_chave_com_nulo_nao_conta_como_repeticao() -> None:
    v = VerificadorQualidade()
    v.observar("customers", [_linha("customers", customer_id=None)] * 2)
    assert v.resultado().duplicidades["customers"] == 0


def test_geolocation_nao_tem_chave() -> None:
    v = VerificadorQualidade()
    v.observar("geolocation", [_linha("geolocation", geolocation_zip_code_prefix="01001")] * 2)
    assert v.resultado().duplicidades["geolocation"] is None
