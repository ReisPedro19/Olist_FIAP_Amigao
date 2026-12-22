"""Consulta ``pedidos_por_dimensao`` (15.8): denominador do limiar do ``padrao_recorrente``.

Req 20.3 e 20.9. Fixture com contagens conhecidas e bordas da janela, e o dataset real conferido
por um script independente (só a biblioteca padrão, sem DuckDB).
"""

from __future__ import annotations

import csv
import os
import re
import unicodedata
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from olist.agentes.reviews.padroes import (
    DIMENSOES,
    formato_categoria_valido,
    formato_seller_valido,
    formato_uf_valido,
)
from olist.dados.carga_csv import ARQUIVOS, carregar
from olist.dados.repositorio import ErroAcessoVisao, RepositorioDuckDB, pedidos_por_dimensao
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from tests.dados.csv_util import escrever_csv, origem_vazia

RAIZ = Path(__file__).resolve().parents[2]
CHAVE = b"k" * 32
REF = date(2018, 3, 31)
JANELA = 30
PROPRIAS = ("dimensao", "valor", "pedidos", "data_referencia")


def _pedido(i: str, cliente: str, compra: str, estimada: str, status: str = "delivered") -> str:
    return f"{i},{cliente},{status},{compra},,,,{estimada}"


@pytest.fixture
def banco(tmp_path: Path) -> Path:
    """Janela de 30 dias com ref 2018-03-31: ``(2018-03-01, 2018-03-31]``.

    Dentro: o2, o3 (23:00 do último dia), o6 (dois itens do mesmo seller e categoria) e o7
    (cancelado, dois sellers e duas categorias). Fora: o1 (dia 01, borda aberta), o4 (dia 04-01)
    e o5 (sem prazo previsto).
    """
    o = origem_vazia(tmp_path)
    escrever_csv(o, "customers", "c1,u1,01000,sao paulo,SP", "c2,u2,02000,rio,RJ")
    escrever_csv(o, "sellers", "s1,01000,sp,SP", "s2,30000,bh,MG")
    escrever_csv(
        o,
        "products",
        "p1,beleza_saude,10,20,1,100,10,10,10",
        "p2,cama_mesa_banho,10,20,1,100,10,10,10",
    )
    compra = "2018-02-20 10:00:00"
    escrever_csv(
        o,
        "orders",
        _pedido("o1", "c1", compra, "2018-03-01 12:00:00"),
        _pedido("o2", "c1", compra, "2018-03-02 00:00:00"),
        _pedido("o3", "c2", "2018-03-31 10:00:00", "2018-03-31 23:00:00"),
        _pedido("o4", "c2", compra, "2018-04-01 00:00:00"),
        _pedido("o5", "c1", compra, ""),
        _pedido("o6", "c1", compra, "2018-03-15 00:00:00"),
        _pedido("o7", "c2", compra, "2018-03-20 00:00:00", "canceled"),
    )
    envio = "2018-02-22 00:00:00"
    escrever_csv(
        o,
        "order_items",
        f"o1,1,p1,s1,{envio},10.00,1.00",
        f"o2,1,p1,s1,{envio},10.00,1.00",
        f"o3,1,p1,s2,{envio},10.00,1.00",
        f"o4,1,p1,s1,{envio},10.00,1.00",
        f"o5,1,p1,s1,{envio},10.00,1.00",
        f"o6,1,p1,s1,{envio},10.00,1.00",
        f"o6,2,p1,s1,{envio},10.00,1.00",
        f"o7,1,p1,s1,{envio},10.00,1.00",
        f"o7,2,p2,s2,{envio},10.00,1.00",
    )
    destino = tmp_path / "o.duckdb"
    carregar(o, banco=destino)
    carregar_sinteticos(destino, ler_config(RAIZ / "config" / "sinteticos.yaml"), CHAVE)
    return destino


ESPERADO = {
    ("seller", "s1"): 3,  # o2, o6 (uma vez, apesar dos dois itens), o7
    ("seller", "s2"): 2,  # o3, o7
    ("uf", "SP"): 2,  # o2, o6
    ("uf", "RJ"): 2,  # o3, o7
    ("categoria", "beleza_saude"): 4,  # o2, o3, o6, o7
    ("categoria", "cama_mesa_banho"): 1,  # o7
}


def test_contagens_conhecidas_na_janela(banco: Path) -> None:
    with RepositorioDuckDB("reviews_alertas", banco) as repo:
        assert repo.pedidos_por_dimensao(REF, JANELA) == ESPERADO


def test_borda_inferior_aberta_e_superior_fechada(banco: Path) -> None:
    """o1 (prazo em 03-01) fica fora de ``(03-01, 03-31]``; o3 (03-31 às 23:00) entra."""
    so_o1 = {("seller", "s1"): 1, ("uf", "SP"): 1, ("categoria", "beleza_saude"): 1}
    so_o3 = {("seller", "s2"): 1, ("uf", "RJ"): 1, ("categoria", "beleza_saude"): 1}
    with RepositorioDuckDB("reviews_alertas", banco) as repo:
        assert repo.pedidos_por_dimensao(REF, 1) == so_o3  # (03-30, 03-31]
        assert repo.pedidos_por_dimensao(REF, 2) == so_o3  # (03-29, 03-31]
        assert repo.pedidos_por_dimensao(REF - timedelta(days=1), 1) == {}  # (03-29, 03-30]
        assert repo.pedidos_por_dimensao(date(2018, 3, 1), 1) == so_o1  # (02-28, 03-01]
        assert repo.pedidos_por_dimensao(REF, 31)[("seller", "s1")] == 4  # 31 dias incluem o1


def test_pedido_sem_prazo_e_pedido_apos_a_referencia_ficam_fora(banco: Path) -> None:
    with RepositorioDuckDB("reviews_alertas", banco) as repo:
        todos = repo.pedidos_por_dimensao(date(2018, 4, 1), 365)
    # o5 (sem prazo) nunca entra; o4 (prazo 04-01) entra só com ref >= 04-01
    assert todos[("seller", "s1")] == 5  # o1, o2, o4, o6, o7
    assert sum(v for (d, _), v in todos.items() if d == "uf") == 6  # 6 pedidos com prazo


def test_sem_data_referencia_vale_o_maximo_de_compra(banco: Path) -> None:
    """Sem ref, vale a última compra do dataset (2018-03-31), igual à ref explícita."""
    with RepositorioDuckDB("reviews_alertas", banco) as repo:
        assert repo.pedidos_por_dimensao(None, JANELA) == ESPERADO


def test_saida_sem_pii_e_sem_order_id(banco: Path) -> None:
    with RepositorioDuckDB("reviews_alertas", banco) as repo:
        linhas = repo.consultar(
            "reviews_pedidos_por_dimensao", {"data_referencia": REF, "janela_dias": JANELA}
        )
    assert linhas
    for linha in linhas:
        assert tuple(linha) == PROPRIAS
        assert linha["dimensao"] in DIMENSOES
        assert linha["data_referencia"] == REF
    sql = (RAIZ / "src/olist/dados/sql/reviews_pedidos_por_dimensao.sql").read_text("utf-8")
    codigo = "\n".join(x for x in sql.splitlines() if not x.lstrip().startswith("--"))
    assert "cliente_pseudo" not in codigo and "now()" not in codigo.lower()
    assert "current_date" not in codigo.lower() and "current_timestamp" not in codigo.lower()


def test_so_o_reviews_pode_pedir(banco: Path) -> None:
    with RepositorioDuckDB("amigao", banco) as repo, pytest.raises(ErroAcessoVisao):
        repo.consultar(
            "reviews_pedidos_por_dimensao", {"data_referencia": REF, "janela_dias": JANELA}
        )


@pytest.mark.parametrize("janela", [0, -1, True])
def test_janela_invalida_e_recusada(banco: Path, janela: int) -> None:
    with (
        RepositorioDuckDB("reviews_alertas", banco) as repo,
        pytest.raises(ValueError, match="janela_dias"),
    ):
        repo.pedidos_por_dimensao(REF, janela)


def test_consulta_le_so_as_visoes_do_reviews(banco: Path) -> None:
    sql = (RAIZ / "src/olist/dados/sql/reviews_pedidos_por_dimensao.sql").read_text("utf-8")
    achadas = set(re.findall(r"\b(?:FROM|JOIN)\s+([a-z_0-9]+)", sql))
    assert achadas == {"v_reviews_pedido", "v_reviews_item", "janela", "par", "pares"}


# --------------------------------------------------------------------------- dataset real
def _canonica(nome: str) -> str:
    """Regra da Categoria_Canonica reescrita aqui, de forma independente do código de produção."""
    sem_acento = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", sem_acento.lower()).strip("_")


def _contagem_independente(origem: Path, ref: date, janela: int) -> dict[tuple[str, str], int]:
    """Conta com ``csv`` da biblioteca padrão: sem DuckDB, sem SQL, sem as visões."""
    inicio = ref - timedelta(days=janela)

    def ler(tabela: str) -> list[dict[str, str]]:
        with (origem / ARQUIVOS[tabela]).open(encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))

    uf_cliente = {c["customer_id"]: c["customer_state"] for c in ler("customers")}
    categoria = {p["product_id"]: p["product_category_name"] for p in ler("products")}
    na_janela: dict[str, str] = {}
    for o in ler("orders"):
        previsto = o["order_estimated_delivery_date"].strip()
        if not previsto:
            continue
        dia = datetime.strptime(previsto, "%Y-%m-%d %H:%M:%S").date()
        if inicio < dia <= ref:
            na_janela[o["order_id"]] = uf_cliente.get(o["customer_id"], "")
    pares: dict[tuple[str, str], set[str]] = defaultdict(set)
    for oid, uf in na_janela.items():
        if uf:
            pares[("uf", uf)].add(oid)
    for it in ler("order_items"):
        oid = it["order_id"]
        if oid not in na_janela:
            continue
        if it["seller_id"]:
            pares[("seller", it["seller_id"])].add(oid)
        nome = categoria.get(it["product_id"], "")
        if nome.strip() and _canonica(nome):
            pares[("categoria", _canonica(nome))].add(oid)
    return {chave: len(ids) for chave, ids in pares.items()}


@pytest.fixture(scope="module")
def origem_real() -> Path:
    pasta = os.environ.get("OLIST_DATA_DIR")
    origem = Path(pasta) if pasta else RAIZ / "Database_Olist"
    if not (origem / ARQUIVOS["orders"]).is_file():
        pytest.skip(f"Dataset_Olist não encontrado em {origem}")
    return origem


@pytest.fixture(scope="module")
def banco_real(origem_real: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    destino = tmp_path_factory.mktemp("pedidos_por_dimensao") / "olist.duckdb"
    carregar(origem_real, banco=destino)
    carregar_sinteticos(destino, ler_config(RAIZ / "config" / "sinteticos.yaml"), CHAVE)
    return destino


@pytest.mark.dataset
def test_dataset_contagem_confere_com_script_independente(
    origem_real: Path, banco_real: Path
) -> None:
    """Data_Referencia padrão (D19) e janela de 30 dias: todas as chaves e contagens iguais."""
    ref = date(2018, 10, 17)
    esperado = _contagem_independente(origem_real, ref, JANELA)
    with RepositorioDuckDB("reviews_alertas", banco_real) as repo:
        obtido = repo.pedidos_por_dimensao(ref, JANELA)
        sem_ref = repo.pedidos_por_dimensao(None, JANELA)
    assert esperado, "o script independente não achou pedido na janela"
    assert obtido == esperado
    assert sem_ref == obtido  # o máximo de compra do dataset é a própria Data_Referencia padrão
    por_dimensao = {d: sum(1 for (x, _) in obtido if x == d) for d in DIMENSOES}
    assert all(n > 0 for n in por_dimensao.values()), por_dimensao
    # cada pedido tem um único UF de destino: a soma por UF é o total de pedidos da janela
    assert sum(v for (d, _), v in obtido.items() if d == "uf") > 0


@pytest.mark.dataset
def test_dataset_valores_tem_o_formato_que_o_detector_valida(banco_real: Path) -> None:
    ref = date(2018, 10, 17)
    validadores = {
        "seller": formato_seller_valido,
        "uf": formato_uf_valido,
        "categoria": formato_categoria_valido,
    }
    with RepositorioDuckDB("reviews_alertas", banco_real) as repo:
        obtido = repo.pedidos_por_dimensao(ref, JANELA)
    invalidos = [(d, v) for (d, v) in obtido if not validadores[d](v)]
    assert invalidos == []
    assert all(n >= 1 for n in obtido.values())


def test_funcao_sobre_fonte_da_fixture_e_metodo_delegam_igual(banco: Path) -> None:
    """A função do módulo roda sobre qualquer ``FonteConsulta`` e dá o mesmo que o método."""
    with RepositorioDuckDB("reviews_alertas", banco) as repo:
        assert pedidos_por_dimensao(repo, REF, JANELA) == ESPERADO
        assert pedidos_por_dimensao(repo, None, JANELA) == repo.pedidos_por_dimensao(None, JANELA)


@pytest.mark.parametrize("janela", [0, -1, True])
def test_funcao_recusa_janela_invalida(banco: Path, janela: int) -> None:
    with RepositorioDuckDB("reviews_alertas", banco) as repo, pytest.raises(ValueError):
        pedidos_por_dimensao(repo, REF, janela)
