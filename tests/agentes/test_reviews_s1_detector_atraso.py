"""Reviews S1 Detector_Atraso (tarefa 15.1; Req 10.1 a 10.7, 10.9, 48.2; D-R3, D-R4).

Exemplos sobre um banco da Carga_CSV com CSVs mínimos (as visões reais do Reviews) e propriedades
sobre a parte REGRA (Properties 16 e 47). A Data_Referencia é argumento: nada lê a data atual.
"""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import pytest
from hypothesis import given
from hypothesis import strategies as st
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from olist.agentes.reviews import s1_detector_atraso as s1
from olist.dados.carga_csv import carregar
from olist.dados.repositorio import (
    CONSULTAS_POR_AGENTE,
    ErroAcessoVisao,
    RepositorioDuckDB,
)
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from olist.dados.visoes import PASTA_SQL, VISOES_POR_AGENTE, rota_p95
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from tests.dados.csv_util import escrever_csv, origem_vazia

RAIZ = Path(__file__).resolve().parents[2]
COMUM = json.loads((RAIZ / "contratos/comum.json").read_text("utf-8"))
ESQUEMA = json.loads(
    (RAIZ / "contratos/subagentes/reviews_alertas_s1_detector_atraso.json").read_text("utf-8")
)
REGISTRO: Registry[Any] = Registry().with_resource(COMUM["$id"], Resource.from_contents(COMUM))
VALIDADOR = Draft202012Validator(ESQUEMA, registry=REGISTRO)

REF = date(2018, 8, 20)
PADRAO = s1.ParametrosDetector.de_configuracao(
    limite_baixa_dias=3, limite_media_dias=7, categorias_criticas=(), amostra_minima=30
)
CAT = "beleza_saude"
CAT_CRITICA = "brinquedos"
SELLER = "sp"


def _validar(saida: Mapping[str, Any]) -> None:
    erros = sorted(VALIDADOR.iter_errors(saida), key=str)
    assert not erros, [e.message for e in erros]


# ---------------------------------------------------------------------------
# Banco de teste
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Pedido:
    order_id: str
    destino: str = "RJ"
    status: str = "shipped"
    compra: str = "2018-08-01 12:00:00"
    estimada: str = ""
    entrega: str = ""
    categoria: str = CAT
    seller: str = SELLER


def _atrasado_ha(dias: int) -> str:
    """Estimativa com ``dias_diff = dias`` em 2018-08-20, em hora diferente de zero."""
    return f"{(REF - timedelta(days=dias)).isoformat()} 15:30:00"


def pedidos_do_cenario() -> list[Pedido]:
    p: list[Pedido] = []
    # Rota SP -> RJ com 40 entregues: 38 em 20 dias e 2 em 30 dias. p95 = 20 + 0,05 * 10 = 20,5.
    for i in range(40):
        dias = 20 if i < 38 else 30
        entrega = datetime(2018, 6, 1, 12) + timedelta(days=dias)
        p.append(
            Pedido(
                f"rj{i:02d}",
                status="delivered",
                compra="2018-06-01 12:00:00",
                estimada="2018-06-30 00:00:00",
                entrega=entrega.strftime("%Y-%m-%d %H:%M:%S"),
            )
        )
    # Rota SP -> MG com 10 entregues: abaixo do piso de 30, p95 nulo.
    for i in range(10):
        p.append(
            Pedido(
                f"mg{i:02d}",
                destino="MG",
                status="delivered",
                compra="2018-06-01 12:00:00",
                estimada="2018-06-30 00:00:00",
                entrega="2018-06-16 12:00:00",
            )
        )
    # Atrasados não entregues, de 1 a 8 dias (bordas 3/4 e 7/8)
    for k in (1, 2, 3, 4, 5, 7, 8, 30):
        p.append(Pedido(f"atraso{k:02d}", estimada=_atrasado_ha(k), compra="2018-07-01 12:00:00"))
    p.append(Pedido("atraso_mg", destino="MG", estimada=_atrasado_ha(2)))
    p.append(Pedido("atraso_invoiced", status="invoiced", estimada=_atrasado_ha(2)))  # Req 10.9
    p.append(Pedido("atraso_critico", estimada=_atrasado_ha(1), categoria=CAT_CRITICA))
    # Iminentes: previsto de 18,5 e 19,5 dias, abaixo do p95 de 20,5
    p.append(Pedido("imin_0", estimada="2018-08-20 00:00:00"))  # dias_diff 0, previsto 18,5
    p.append(Pedido("imin_menos1", estimada="2018-08-21 00:00:00"))  # dias_diff -1, previsto 19,5
    p.append(Pedido("imin_critico", estimada="2018-08-20 00:00:00", categoria=CAT_CRITICA))
    p.append(Pedido("fora_p95", estimada="2018-08-20 00:00:00", compra="2018-07-01 00:00:00"))
    p.append(Pedido("fora_dias", estimada="2018-08-22 00:00:00"))  # dias_diff -2
    p.append(Pedido("imin_mg", destino="MG", estimada="2018-08-20 00:00:00"))  # p95 nulo
    # Entregues: um atrasado de 3 dias (Req 10.1) e um no prazo
    p.append(
        Pedido(
            "entregue_tarde",
            destino="SC",
            status="delivered",
            compra="2018-06-01 12:00:00",
            estimada="2018-06-10 00:00:00",
            entrega="2018-06-13 12:00:00",
        )
    )
    p.append(
        Pedido(
            "entregue_no_prazo",
            destino="SC",
            status="delivered",
            compra="2018-06-01 12:00:00",
            estimada="2018-06-10 00:00:00",
            entrega="2018-06-09 12:00:00",
        )
    )
    # Descartes
    p.append(Pedido("cancelado", status="canceled", estimada=_atrasado_ha(5)))
    p.append(Pedido("indisponivel", status="unavailable", estimada=_atrasado_ha(5)))
    p.append(Pedido("delivered_sem_data", status="delivered", estimada=_atrasado_ha(5)))
    p.append(Pedido("sem_estimativa", estimada=""))
    p.append(Pedido("estimativa_antes_da_compra", estimada="2018-07-01 00:00:00"))
    p.append(Pedido("outro_seller", seller="rj", estimada=_atrasado_ha(5)))
    return p


def montar_banco(pasta: Path, pedidos: Sequence[Pedido]) -> Path:
    pasta.mkdir(parents=True, exist_ok=True)
    o = origem_vazia(pasta)
    escrever_csv(o, "customers", *(f"c_{uf},u_{uf},01000,cidade,{uf}" for uf in ("RJ", "MG", "SC")))
    escrever_csv(o, "sellers", "sp,01000,sao paulo,SP", "rj,20000,rio,RJ")
    categorias = sorted({p.categoria for p in pedidos})
    escrever_csv(o, "products", *(f"{c}|p,{c},10,20,1,500,20,20,30" for c in categorias))
    escrever_csv(
        o,
        "orders",
        *(
            f"{p.order_id},c_{p.destino},{p.status},{p.compra},,,{p.entrega},{p.estimada}"
            for p in pedidos
        ),
    )
    escrever_csv(
        o,
        "order_items",
        *(
            f"{p.order_id},1,{p.categoria}|p,{p.seller},2018-12-01 00:00:00,50.00,10.00"
            for p in pedidos
        ),
    )
    destino = pasta / "o.duckdb"
    carregar(o, banco=destino)
    carregar_sinteticos(destino, ler_config(RAIZ / "config" / "sinteticos.yaml"), b"k" * 32)
    return destino


@pytest.fixture(scope="module")
def pedidos() -> list[Pedido]:
    return pedidos_do_cenario()


@pytest.fixture(scope="module")
def banco(tmp_path_factory: pytest.TempPathFactory, pedidos: list[Pedido]) -> Path:
    return montar_banco(tmp_path_factory.mktemp("reviews_s1"), pedidos)


@pytest.fixture(scope="module")
def repo(banco: Path) -> Iterator[RepositorioDuckDB]:
    with RepositorioDuckDB("reviews_alertas", banco) as r:
        yield r


def _ids(pedidos: Sequence[Pedido], seller: str = SELLER) -> list[str]:
    return [p.order_id for p in pedidos if p.seller == seller or p.order_id == "outro_seller"]


def _detectar(
    repo: RepositorioDuckDB,
    pedidos: Sequence[Pedido],
    *,
    parametros: s1.ParametrosDetector = PADRAO,
    data_referencia: date | None = REF,
    order_ids: Sequence[str] | None = None,
) -> s1.ResultadoDeteccao:
    return s1.executar(
        repo,
        seller_id=SELLER,
        order_ids=_ids(pedidos) if order_ids is None else order_ids,
        parametros=parametros,
        data_referencia=data_referencia,
    )


def _marcado(r: s1.ResultadoDeteccao, order_id: str) -> s1.PedidoMarcado:
    achados = [p for p in r.marcados if p.order_id == order_id]
    assert len(achados) == 1, f"{order_id} não foi marcado"
    return achados[0]


def _descartado(r: s1.ResultadoDeteccao, order_id: str) -> s1.PedidoDescartado:
    achados = [d for d in r.descartados if d.order_id == order_id]
    assert len(achados) == 1, f"{order_id} não foi descartado"
    return achados[0]


# ---------------------------------------------------------------------------
# Atraso e severidade (Req 10.1 a 10.3; D-R3, D-R4)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("order_id", "dias", "severidade"),
    [
        ("atraso01", 1, "baixa"),
        ("atraso02", 2, "baixa"),
        ("atraso03", 3, "baixa"),
        ("atraso04", 4, "media"),
        ("atraso05", 5, "media"),
        ("atraso07", 7, "media"),
        ("atraso08", 8, "alta"),
        ("atraso30", 30, "alta"),
    ],
)
def test_severidade_do_atraso_segue_as_faixas_de_3_e_7_dias(
    repo: RepositorioDuckDB, pedidos: list[Pedido], order_id: str, dias: int, severidade: str
) -> None:
    p = _marcado(_detectar(repo, pedidos), order_id)
    assert (p.estado, p.dias_diff, p.severidade_provisoria) == ("atrasado", dias, severidade)
    assert p.data_referencia == REF


def test_nao_entregue_fora_de_delivered_usa_a_data_referencia(
    repo: RepositorioDuckDB, pedidos: list[Pedido]
) -> None:
    """Req 10.9: sem entrega e com status diferente de delivered, vale a Data_Referencia."""
    p = _marcado(_detectar(repo, pedidos), "atraso_invoiced")
    assert (p.estado, p.dias_diff) == ("atrasado", 2)


def test_entregue_com_atraso_usa_a_data_de_entrega(
    repo: RepositorioDuckDB, pedidos: list[Pedido]
) -> None:
    """Req 10.1: entregue, ``dias_diff`` é entrega menos estimativa, não a Data_Referencia."""
    r = _detectar(repo, pedidos)
    p = _marcado(r, "entregue_tarde")
    assert (p.estado, p.dias_diff, p.severidade_provisoria) == ("atrasado", 3, "baixa")
    assert _descartado(r, "entregue_no_prazo").motivo == "no_prazo"


def test_categoria_critica_eleva_atraso_e_iminente_a_alta(
    repo: RepositorioDuckDB, pedidos: list[Pedido]
) -> None:
    """Req 10.3, D-R3: com a categoria na lista, atraso de 1 dia e iminente viram alta."""
    critica = replace(PADRAO, categorias_criticas=frozenset({CAT_CRITICA}))
    r = _detectar(repo, pedidos, parametros=critica)
    assert _marcado(r, "atraso_critico").severidade_provisoria == "alta"
    assert _marcado(r, "imin_critico").severidade_provisoria == "alta"
    assert _marcado(r, "atraso01").severidade_provisoria == "baixa"  # outra categoria


def test_lista_vazia_por_padrao_nao_eleva_nada(
    repo: RepositorioDuckDB, pedidos: list[Pedido]
) -> None:
    r = _detectar(repo, pedidos)
    assert _marcado(r, "atraso_critico").severidade_provisoria == "baixa"
    assert _marcado(r, "imin_critico").severidade_provisoria == "baixa"


def test_limites_de_severidade_vem_da_configuracao(
    repo: RepositorioDuckDB, pedidos: list[Pedido]
) -> None:
    """Req 48.2: trocar 3 e 7 por 1 e 2 muda as faixas sem mexer no código."""
    p = replace(PADRAO, limite_baixa_dias=1, limite_media_dias=2)
    r = _detectar(repo, pedidos, parametros=p)
    sev = {m.order_id: m.severidade_provisoria for m in r.marcados}
    assert (sev["atraso01"], sev["atraso02"], sev["atraso03"]) == ("baixa", "media", "alta")


def test_vocabulario_de_severidade_tem_so_tres_valores(
    repo: RepositorioDuckDB, pedidos: list[Pedido]
) -> None:
    r = _detectar(repo, pedidos, parametros=replace(PADRAO, categorias_criticas=frozenset({CAT})))
    assert {p.severidade_provisoria for p in r.marcados} <= {"baixa", "media", "alta"}


# ---------------------------------------------------------------------------
# Iminente e p95 da rota (Req 10.4; Property 47)
# ---------------------------------------------------------------------------
def test_iminente_entre_menos_1_e_1_exclusive_com_p95_acima_do_previsto(
    repo: RepositorioDuckDB, pedidos: list[Pedido]
) -> None:
    r = _detectar(repo, pedidos)
    zero = _marcado(r, "imin_0")
    assert (zero.estado, zero.dias_diff, zero.severidade_provisoria) == ("iminente", 0, "baixa")
    assert (zero.prazo_previsto_dias, zero.p95_prazo_rota_dias) == (18.5, 20.5)
    assert zero.n_rota == 40 and zero.aviso is None
    menos = _marcado(r, "imin_menos1")
    assert (menos.estado, menos.dias_diff, menos.prazo_previsto_dias) == ("iminente", -1, 19.5)


def test_previsto_acima_do_p95_nao_e_iminente(
    repo: RepositorioDuckDB, pedidos: list[Pedido]
) -> None:
    d = _descartado(_detectar(repo, pedidos), "fora_p95")  # previsto de 50 dias
    assert (d.motivo, d.aviso) == ("no_prazo", None)


def test_dias_diff_menor_que_menos_1_nao_e_iminente(
    repo: RepositorioDuckDB, pedidos: list[Pedido]
) -> None:
    assert _descartado(_detectar(repo, pedidos), "fora_dias").motivo == "no_prazo"


def test_amostra_baixa_nao_marca_iminente_e_avisa(
    repo: RepositorioDuckDB, pedidos: list[Pedido]
) -> None:
    """Req 10.4, 26.4: com 10 pedidos na rota o p95 é nulo e não há estimativa."""
    r = _detectar(repo, pedidos)
    d = _descartado(r, "imin_mg")
    assert (d.motivo, d.aviso) == ("no_prazo", "p95_amostra_baixa")
    assert ("imin_mg", "p95_amostra_baixa") in r.avisos


def test_atrasado_em_rota_de_amostra_baixa_leva_o_aviso_e_p95_nulo(
    repo: RepositorioDuckDB, pedidos: list[Pedido]
) -> None:
    p = _marcado(_detectar(repo, pedidos), "atraso_mg")
    assert (p.p95_prazo_rota_dias, p.n_rota, p.aviso) == (None, 10, "p95_amostra_baixa")


def test_amostra_minima_vem_da_configuracao(repo: RepositorioDuckDB, pedidos: list[Pedido]) -> None:
    """Com piso de 10, a rota SP -> MG (n = 10) passa a ter p95, de 15 dias."""
    r = _detectar(repo, pedidos, parametros=replace(PADRAO, amostra_minima=10))
    p = _marcado(r, "atraso_mg")
    assert (p.p95_prazo_rota_dias, p.aviso) == (15.0, None)
    r41 = _detectar(repo, pedidos, parametros=replace(PADRAO, amostra_minima=41))
    assert _marcado(r41, "atraso01").p95_prazo_rota_dias is None


def test_p95_do_sql_e_o_mesmo_de_v_rota_p95(
    banco: Path, repo: RepositorioDuckDB, pedidos: list[Pedido]
) -> None:
    """A consulta refaz a macro sobre as visões do Reviews: os valores têm de coincidir."""
    con = duckdb.connect(str(banco), read_only=True)
    try:
        referencia = {(a, b): (n, p95) for a, b, n, p95, _ in rota_p95(con, REF, 30)}
    finally:
        con.close()
    r = _detectar(repo, pedidos)
    rj, mg = referencia[("SP", "RJ")], referencia[("SP", "MG")]
    assert rj == (40, pytest.approx(20.5)) and mg == (10, None)
    for order_id, esperado in (("atraso01", rj), ("atraso_mg", mg)):
        p = _marcado(r, order_id)
        assert p.n_rota == esperado[0]
        assert p.p95_prazo_rota_dias == (
            None if esperado[1] is None else pytest.approx(esperado[1], abs=0.005)
        )


# ---------------------------------------------------------------------------
# Descartes (Req 10.5, 10.6) e Data_Referencia (Req 10.7)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("order_id", "motivo", "aviso"),
    [
        ("cancelado", "sem_entrega_registrada", None),
        ("indisponivel", "sem_entrega_registrada", None),
        ("delivered_sem_data", "sem_entrega_registrada", None),
        ("sem_estimativa", "sem_estimativa", "sem_estimativa"),
        ("estimativa_antes_da_compra", "dados_inconsistentes", None),
        ("outro_seller", "nao_encontrado", None),
        ("entregue_no_prazo", "no_prazo", None),
    ],
)
def test_descartes_com_motivo(
    repo: RepositorioDuckDB,
    pedidos: list[Pedido],
    order_id: str,
    motivo: str,
    aviso: str | None,
) -> None:
    d = _descartado(_detectar(repo, pedidos), order_id)
    assert (d.motivo, d.aviso) == (motivo, aviso)
    assert order_id not in {p.order_id for p in _detectar(repo, pedidos).marcados}


def test_pedido_que_nao_existe_e_nao_encontrado(
    repo: RepositorioDuckDB, pedidos: list[Pedido]
) -> None:
    r = _detectar(repo, pedidos, order_ids=["nao_existe"])
    assert r.marcados == () and r.descartados == (
        s1.PedidoDescartado("nao_existe", "nao_encontrado"),
    )


def test_sem_data_referencia_vale_o_maximo_da_compra(
    repo: RepositorioDuckDB, pedidos: list[Pedido]
) -> None:
    """Req 10.7: o máximo de ``order_purchase_timestamp`` do banco de teste é 2018-08-01."""
    r = _detectar(repo, pedidos, data_referencia=None)
    assert r.data_referencia == date(2018, 8, 1)
    # com ref em 08-01, a estimativa de 08-20 está 19 dias no futuro: nada iminente nem atrasado
    assert not [p for p in r.marcados if p.order_id.startswith("imin")]


def test_data_referencia_explicita_vale_sobre_o_padrao(
    repo: RepositorioDuckDB, pedidos: list[Pedido]
) -> None:
    r = _detectar(repo, pedidos, data_referencia=date(2018, 8, 22))
    assert r.data_referencia == date(2018, 8, 22)
    assert (_marcado(r, "imin_0").estado, _marcado(r, "imin_0").dias_diff) == ("atrasado", 2)
    assert _marcado(r, "atraso01").dias_diff == 3


def test_resultado_ordenado_e_sem_repeticao(repo: RepositorioDuckDB, pedidos: list[Pedido]) -> None:
    ids = _ids(pedidos)
    r = _detectar(repo, pedidos, order_ids=[*ids, *ids])
    todos = [p.order_id for p in r.marcados] + [d.order_id for d in r.descartados]
    assert sorted(todos) == sorted(set(ids)) and len(todos) == len(set(ids))
    assert [p.order_id for p in r.marcados] == sorted(p.order_id for p in r.marcados)


# ---------------------------------------------------------------------------
# Contrato e segurança (Req 21.5, 9.6)
# ---------------------------------------------------------------------------
def test_toda_saida_cumpre_o_contrato(repo: RepositorioDuckDB, pedidos: list[Pedido]) -> None:
    critica = replace(PADRAO, categorias_criticas=frozenset({CAT_CRITICA}))
    for params in (PADRAO, critica):
        r = _detectar(repo, pedidos, parametros=params)
        assert r.marcados
        for p in r.marcados:
            _validar(p.como_dict())
            assert set(p.como_dict()) == set(ESQUEMA["properties"])


def test_severidade_leve_nao_existe_no_contrato() -> None:
    assert ESQUEMA["properties"]["severidade_provisoria"]["enum"] == ["baixa", "media", "alta"]


def test_consulta_so_le_visoes_do_reviews() -> None:
    sql = (PASTA_SQL / CONSULTAS_POR_AGENTE["reviews_alertas"][s1.CONSULTA]).read_text("utf-8")
    sem_comentarios = "\n".join(
        linha for linha in sql.splitlines() if not linha.lstrip().startswith("--")
    )
    fontes = set(re.findall(r"\b(?:FROM|JOIN)\s+(\w+)", sem_comentarios, flags=re.IGNORECASE))
    assert fontes - {"par", "rota_pedido_reviews", "p95", "alvo"} <= set(
        VISOES_POR_AGENTE["reviews_alertas"]
    )
    assert not re.search(r"now\(|current_date|current_timestamp|customer_unique", sql, re.I)


def test_visoes_lidas_nao_expoem_dado_pessoal_em_claro(repo: RepositorioDuckDB) -> None:
    for visao in ("v_reviews_pedido", "v_reviews_item"):
        colunas = set(repo.colunas(visao))
        assert not [c for c in colunas if re.search(r"customer_(unique|zip|city)|cpf|email", c)]


def test_saida_nao_traz_cliente(repo: RepositorioDuckDB, pedidos: list[Pedido]) -> None:
    texto = json.dumps(_detectar(repo, pedidos).como_dict())
    assert "cp1_" not in texto and "cliente" not in texto and "u_RJ" not in texto


def test_repositorio_recusa_a_consulta_para_outro_agente(banco: Path) -> None:
    with RepositorioDuckDB("amigao", banco) as outro, pytest.raises(ErroAcessoVisao):
        outro.consultar(s1.CONSULTA, {})


def test_valores_de_entrada_nao_entram_no_texto_do_sql(
    repo: RepositorioDuckDB, pedidos: list[Pedido]
) -> None:
    r = s1.executar(
        repo,
        seller_id="x' OR '1'='1",
        order_ids=["a'; DROP TABLE orders; --", "atraso01"],
        parametros=PADRAO,
        data_referencia=REF,
    )
    assert r.marcados == () and len(r.descartados) == 2
    assert _marcado(_detectar(repo, pedidos), "atraso01").dias_diff == 1


def test_sem_pedidos_e_sem_data_referencia_e_erro(repo: RepositorioDuckDB) -> None:
    with pytest.raises(s1.ErroDetectorAtraso, match="Data_Referencia"):
        s1.executar(repo, seller_id="sp", order_ids=["x"], parametros=PADRAO)


# ---------------------------------------------------------------------------
# Configuração (Req 48.2, D-R3)
# ---------------------------------------------------------------------------
def _valores_efetivos(**ajustes: Any) -> Mapping[str, Any]:
    conjunto = carregar_conjunto()
    reviews = copy.deepcopy(conjunto.agentes["reviews_alertas"])
    for caminho, valor in ajustes.items():
        bloco, chave = caminho.split("__")
        reviews.setdefault(bloco, {})[chave] = valor
    conjunto.agentes["reviews_alertas"] = reviews
    viva = ConfiguracaoViva(
        ServicoVersoes(RepositorioVersoesEmMemoria(), lambda: datetime(2018, 8, 20, 12, tzinfo=UTC))
    )
    viva.iniciar(conjunto, "carga-inicial")
    return viva.vigente().efetiva("reviews_alertas").valores


def test_parametros_padrao_vem_da_configuracao_do_reviews() -> None:
    p = s1.ParametrosDetector.de_valores(_valores_efetivos())
    assert p == PADRAO
    assert p.categorias_criticas == frozenset()  # D-R3: vazia por padrão


def test_configuracao_troca_limites_lista_e_amostra() -> None:
    p = s1.ParametrosDetector.de_valores(
        _valores_efetivos(
            severidade__limite_baixa_dias=2,
            severidade__limite_media_dias=5,
            severidade__categorias_criticas=[CAT_CRITICA],
            limites__amostra_minima=50,
        )
    )
    assert (p.limite_baixa_dias, p.limite_media_dias, p.amostra_minima) == (2, 5, 50)
    assert p.categorias_criticas == frozenset({CAT_CRITICA})


def test_configuracao_incompleta_e_erro_claro() -> None:
    with pytest.raises(s1.ErroDetectorAtraso, match="incompleta"):
        s1.ParametrosDetector.de_valores({})


@pytest.mark.parametrize(
    ("baixa", "media", "amostra"), [(0, 7, 30), (7, 7, 30), (8, 7, 30), (3, 7, 0)]
)
def test_parametros_invalidos_sao_recusados(baixa: int, media: int, amostra: int) -> None:
    with pytest.raises(ValueError, match=r"limites|amostra"):
        s1.ParametrosDetector.de_configuracao(
            limite_baixa_dias=baixa,
            limite_media_dias=media,
            categorias_criticas=(),
            amostra_minima=amostra,
        )


# ---------------------------------------------------------------------------
# Regra pura: bordas (sem banco)
# ---------------------------------------------------------------------------
COMPRA = datetime(2018, 8, 1, 12)


def _linha(**campos: Any) -> s1.LinhaPedido:
    base: dict[str, Any] = {
        "order_id": "o1",
        "order_status": "shipped",
        "compra": COMPRA,
        "estimada": datetime(2018, 8, 20),
        "entregue_em": None,
        "categorias": (CAT,),
        "n_rota": 100,
        "p95_prazo_rota_dias": 30.0,
    }
    base.update(campos)
    return s1.LinhaPedido(**base)


def test_p95_igual_ao_previsto_nao_e_iminente() -> None:
    previsto = (datetime(2018, 8, 20) - COMPRA).total_seconds() / 86400  # 18,5
    igual = s1.avaliar_pedido(
        _linha(p95_prazo_rota_dias=previsto), data_referencia=REF, parametros=PADRAO
    )
    assert isinstance(igual, s1.PedidoDescartado) and igual.motivo == "no_prazo"
    acima = s1.avaliar_pedido(
        _linha(p95_prazo_rota_dias=previsto + 0.001), data_referencia=REF, parametros=PADRAO
    )
    assert isinstance(acima, s1.PedidoMarcado) and acima.estado == "iminente"


def test_entregue_dentro_da_faixa_do_iminente_nao_e_iminente() -> None:
    r = s1.avaliar_pedido(
        _linha(order_status="delivered", entregue_em=datetime(2018, 8, 20, 9)),
        data_referencia=REF,
        parametros=PADRAO,
    )
    assert isinstance(r, s1.PedidoDescartado) and r.motivo == "no_prazo"


def test_dias_de_calendario_ignoram_a_hora() -> None:
    """Entrega às 00:30 do dia seguinte à estimativa de 23:59 é 1 dia, não 0,02."""
    e = datetime(2018, 8, 10, 23, 59)
    assert s1.dias_diff(e, data_referencia=REF, entregue_em=datetime(2018, 8, 11, 0, 30)) == 1
    assert s1.dias_diff(e, data_referencia=REF, entregue_em=datetime(2018, 8, 10, 23, 59)) == 0


def test_resultado_vazio_serializa() -> None:
    r = s1.detectar((), [], data_referencia=REF, parametros=PADRAO)
    assert r.como_dict() == {"marcados": [], "descartados": [], "data_referencia": "2018-08-20"}


# ---------------------------------------------------------------------------
# Propriedades (REGRA pura). Mínimo de 100 iterações pelo profile do Hypothesis.
# ---------------------------------------------------------------------------
_categorias = st.lists(st.sampled_from([CAT, CAT_CRITICA, "esporte_lazer"]), max_size=3)
_limites = st.integers(min_value=1, max_value=20).flatmap(
    lambda baixa: st.tuples(st.just(baixa), st.integers(min_value=baixa + 1, max_value=40))
)
_dia_ref = st.dates(min_value=date(2017, 1, 1), max_value=date(2018, 12, 31))
_segundos = st.integers(min_value=0, max_value=86_399)


def _estimada(ref: date, dias_diff: int, segundos: int) -> datetime:
    return datetime.combine(ref - timedelta(days=dias_diff), datetime.min.time()) + timedelta(
        seconds=segundos
    )


@given(
    ref=_dia_ref,
    dias=st.integers(min_value=-5, max_value=60),
    segundos=_segundos,
    limites=_limites,
    criticas=st.sets(st.sampled_from([CAT, CAT_CRITICA, "esporte_lazer"])),
    categorias=_categorias,
)
def test_propriedade_16_deteccao_e_severidade_do_atraso(
    ref: date,
    dias: int,
    segundos: int,
    limites: tuple[int, int],
    criticas: set[str],
    categorias: list[str],
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 16: Detecção e severidade de atraso."""
    parametros = s1.ParametrosDetector.de_configuracao(
        limite_baixa_dias=limites[0],
        limite_media_dias=limites[1],
        categorias_criticas=sorted(criticas),
        amostra_minima=30,
    )
    estimada = _estimada(ref, dias, segundos)
    linha = _linha(
        estimada=estimada,
        compra=estimada - timedelta(days=15),
        categorias=tuple(categorias),
        p95_prazo_rota_dias=None,
    )
    r = s1.avaliar_pedido(linha, data_referencia=ref, parametros=parametros)
    if dias < 1:
        assert isinstance(r, s1.PedidoDescartado)  # no prazo (sem p95 nunca é iminente)
        return
    assert isinstance(r, s1.PedidoMarcado) and r.estado == "atrasado" and r.dias_diff == dias
    critica = any(c in criticas for c in categorias)
    if critica or dias > limites[1]:
        esperado = "alta"
    elif dias > limites[0]:
        esperado = "media"
    else:
        esperado = "baixa"
    assert r.severidade_provisoria == esperado
    assert r.severidade_provisoria in {"baixa", "media", "alta"}
    _validar(r.como_dict())


@given(
    ref=_dia_ref,
    dias=st.integers(min_value=1, max_value=30),
    segundos=_segundos,
    atraso_entrega=st.integers(min_value=-3, max_value=10),
    status=st.sampled_from(["delivered", "shipped", "canceled", "unavailable", "invoiced"]),
    com_entrega=st.booleans(),
    com_estimativa=st.booleans(),
)
def test_propriedade_16_descartes_e_nao_entregues(
    ref: date,
    dias: int,
    segundos: int,
    atraso_entrega: int,
    status: str,
    com_entrega: bool,
    com_estimativa: bool,
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 16: pedidos sem estimativa, sem entrega
    registrada ou sem data de entrega fora de delivered tratados conforme 10.1, 10.5, 10.6, 10.9."""
    estimada = _estimada(ref, dias, segundos)
    entregue_em = estimada + timedelta(days=atraso_entrega, hours=1) if com_entrega else None
    linha = _linha(
        order_status=status,
        estimada=estimada if com_estimativa else None,
        compra=estimada - timedelta(days=30),
        entregue_em=entregue_em,
        p95_prazo_rota_dias=None,
    )
    r = s1.avaliar_pedido(linha, data_referencia=ref, parametros=PADRAO)
    if not com_estimativa:
        assert r == s1.PedidoDescartado("o1", "sem_estimativa", "sem_estimativa")
    elif entregue_em is None and status in s1.STATUS_SEM_ENTREGA_DESCARTADOS:
        assert r == s1.PedidoDescartado("o1", "sem_entrega_registrada")
    elif entregue_em is None:
        assert isinstance(r, s1.PedidoMarcado) and r.dias_diff == dias  # Req 10.9
    else:
        esperado = (entregue_em.date() - estimada.date()).days
        assert (isinstance(r, s1.PedidoMarcado)) == (esperado >= 1)
        if isinstance(r, s1.PedidoMarcado):
            assert r.dias_diff == esperado


@given(
    ref=_dia_ref,
    dias=st.integers(min_value=-4, max_value=3),
    segundos=_segundos,
    prazo_s=st.integers(min_value=86_400, max_value=60 * 86_400),
    p95_s=st.one_of(st.none(), st.integers(min_value=86_400, max_value=60 * 86_400)),
    entregue=st.booleans(),
)
def test_propriedade_47_iminente_exatamente_na_faixa_com_p95_acima_do_previsto(
    ref: date,
    dias: int,
    segundos: int,
    prazo_s: int,
    p95_s: int | None,
    entregue: bool,
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 47: p95 da rota e estado iminente."""
    estimada = _estimada(ref, dias, segundos)
    compra = estimada - timedelta(seconds=prazo_s)
    p95 = None if p95_s is None else p95_s / 86_400
    linha = _linha(
        order_status="delivered" if entregue else "shipped",
        estimada=estimada,
        compra=compra,
        entregue_em=(compra + timedelta(days=1)) if entregue else None,
        p95_prazo_rota_dias=p95,
        n_rota=40 if p95 is not None else 5,
    )
    r = s1.avaliar_pedido(linha, data_referencia=ref, parametros=PADRAO)
    previsto = prazo_s / 86_400
    dias_diff = (ref - estimada.date()).days
    deve_ser_iminente = not entregue and -1 <= dias_diff < 1 and p95 is not None and p95 > previsto
    marcado_iminente = isinstance(r, s1.PedidoMarcado) and r.estado == "iminente"
    assert marcado_iminente == deve_ser_iminente
    if isinstance(r, s1.PedidoMarcado) and r.estado == "iminente":
        assert r.p95_prazo_rota_dias is not None and r.aviso is None
        assert r.dias_diff in (-1, 0)
        _validar(r.como_dict())
    if p95 is None and not entregue and -1 <= dias_diff < 1:
        assert isinstance(r, s1.PedidoDescartado) and r.aviso == "p95_amostra_baixa"
