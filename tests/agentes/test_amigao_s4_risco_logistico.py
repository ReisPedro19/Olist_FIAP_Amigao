"""Testes de exemplo do Amigão S4 Risco_Logistico (tarefa 12.4; Req 6.1, 6.3 a 6.7, 6.9, 20.2, 9.6).

As Properties 5 a 13 e 59 são da tarefa 12.6 (qa-testes) e não entram aqui. O banco vem da
Carga_CSV sobre CSVs mínimos, então a consulta roda sobre as visões reais do Amigão. O esperado é
calculado em Python puro a partir da lista de pedidos, sem passar pelo SQL.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from olist.agentes.amigao import s4_risco_logistico as s4
from olist.agentes.amigao.s1_normalizador import normalizar
from olist.dados.cache import CacheTTL
from olist.dados.carga_csv import carregar
from olist.dados.repositorio import (
    CONSULTAS_POR_AGENTE,
    ErroAcessoVisao,
    FonteConsulta,
    RepositorioDuckDB,
)
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from olist.dados.visoes import PASTA_SQL, VISOES_POR_AGENTE
from tests.dados.csv_util import escrever_csv, origem_vazia
from tests.relogio import RelogioInjetado

RAIZ = Path(__file__).resolve().parents[2]
COMUM = json.loads((RAIZ / "contratos/comum.json").read_text("utf-8"))
ESQUEMA = json.loads(
    (RAIZ / "contratos/subagentes/amigao_s4_risco_logistico.json").read_text("utf-8")
)
ESQUEMA_SINAL = json.loads((RAIZ / "contratos/sinais/risco_logistico_alto.json").read_text("utf-8"))
REGISTRO: Registry[Any] = Registry().with_resource(COMUM["$id"], Resource.from_contents(COMUM))

REF = date(2018, 8, 20)
LIMIARES = s4.LimiaresRisco.de_configuracao(
    prob_atraso_media=0.05, prob_atraso_alta=0.15, rota_alta=200, rota_media=30
)
VALIDADE_SINAL = 90

CAT = "beleza_saude"  # cenário do agregado ponderado
CAT_ALTO = "esporte_lazer"  # agregado alta com amostra suficiente
CAT_AMOSTRA_BAIXA = "brinquedos"  # alta, mas com n = 29
CAT_JANELA = "informatica_acessorios"  # bordas da janela de 12 meses
CAT_SEM_PEDIDOS = "perfumaria"

# ---------------------------------------------------------------------------
# Pedidos de teste
# ---------------------------------------------------------------------------

COMPRA = "2018-06-01 12:00:00"
ESTIMADA = "2018-06-15 00:00:00"
NO_PRAZO = "2018-06-13 12:00:00"  # 2 dias antes
NO_DIA = "2018-06-15 15:00:00"  # no dia previsto, depois da meia-noite: KPI sim, operacional não
ATRASADA = "2018-06-16 10:00:00"  # dias_diff = 1: Atraso_Operacional


@dataclass(frozen=True)
class Pedido:
    categoria: str
    seller: str  # "sp" ou "rj"
    destino: str
    entrega: str = NO_PRAZO
    compra: str = COMPRA
    estimada: str = ESTIMADA
    status: str = "delivered"
    n: int = 1
    itens: int = 1


UF_DO_SELLER = {"sp": "SP", "rj": "RJ"}


def montar_banco(pasta: Path, pedidos: Sequence[Pedido]) -> Path:
    pasta.mkdir(parents=True, exist_ok=True)
    o = origem_vazia(pasta)
    escrever_csv(o, "customers", *(f"c_{uf},u_{uf},01000,cidade,{uf}" for uf in s4.UFS_DESTINO))
    escrever_csv(o, "sellers", "sp,01000,sao paulo,SP", "rj,20000,rio,RJ")
    categorias = {p.categoria for p in pedidos} | {CAT_SEM_PEDIDOS}
    escrever_csv(o, "products", *(f"{c}|p,{c},10,20,1,500,20,20,30" for c in sorted(categorias)))
    linhas_pedido, linhas_item = [], []
    i = 0
    for p in pedidos:
        for _ in range(p.n):
            linhas_pedido.append(
                f"o{i},c_{p.destino},{p.status},{p.compra},,,{p.entrega},{p.estimada}"
            )
            for k in range(1, p.itens + 1):
                linhas_item.append(
                    f"o{i},{k},{p.categoria}|p,{p.seller},2018-12-01 00:00:00,50.00,10.00"
                )
            i += 1
    escrever_csv(o, "orders", *linhas_pedido)
    escrever_csv(o, "order_items", *linhas_item)
    destino = pasta / "o.duckdb"
    carregar(o, banco=destino)
    carregar_sinteticos(destino, ler_config(RAIZ / "config" / "sinteticos.yaml"), b"k" * 32)
    return destino


def pedidos_base() -> list[Pedido]:
    p: list[Pedido] = []
    # --- CAT: SP -> RJ tem n = 50 (20 atrasados, 20 no prazo, 10 no dia previsto), p = 0,4
    p += [Pedido(CAT, "sp", "RJ", ATRASADA, n=20)]
    p += [Pedido(CAT, "sp", "RJ", NO_PRAZO, n=20)]
    p += [Pedido(CAT, "sp", "RJ", NO_DIA, n=10)]
    # fora das rotas: sem entrega, sem estimativa, inconsistente, fora da janela (Req 6.8, 6.9)
    p += [Pedido(CAT, "sp", "RJ", "", status="shipped", n=5)]
    p += [Pedido(CAT, "sp", "RJ", ATRASADA, estimada="", n=5)]
    p += [Pedido(CAT, "sp", "RJ", "2018-05-30 12:00:00", n=5)]  # entrega antes da compra
    p += [Pedido(CAT, "sp", "RJ", ATRASADA, compra="2017-06-01 12:00:00", n=5)]
    p += [Pedido(CAT, "sp", "RJ", ATRASADA, compra="2018-08-21 00:00:00", n=5)]
    # SP -> MG tem n = 400 no prazo, p = 0 (os 10 primeiros têm 2 itens: o peso conta pedidos)
    p += [Pedido(CAT, "sp", "MG", NO_PRAZO, n=10, itens=2), Pedido(CAT, "sp", "MG", n=390)]
    # outra origem, mesma categoria: pesa no agregado (todas as origens), não muda a rota de SP
    p += [Pedido(CAT, "rj", "RJ", ATRASADA, n=50)]
    # --- CAT_ALTO: SP -> SC, n = 60, 30 atrasados
    p += [Pedido(CAT_ALTO, "sp", "SC", ATRASADA, n=30), Pedido(CAT_ALTO, "sp", "SC", n=30)]
    # --- CAT_AMOSTRA_BAIXA: SP -> BA, n = 29, todos atrasados
    p += [Pedido(CAT_AMOSTRA_BAIXA, "sp", "BA", ATRASADA, n=29)]
    # --- CAT_JANELA: SP -> PR, só as bordas que entram (Req 6.1)
    p += [
        Pedido(  # fim do dia da Data_Referencia
            CAT_JANELA,
            "sp",
            "PR",
            "2018-09-05 10:00:00",
            compra="2018-08-20 23:00:00",
            estimada="2018-09-01 00:00:00",
            n=2,
        ),
        Pedido(CAT_JANELA, "sp", "PR", ATRASADA, compra="2017-08-20 00:00:00"),  # início, incluído
        Pedido(CAT_JANELA, "sp", "PR", ATRASADA, compra="2017-08-19 23:59:59"),  # fora
    ]
    return p


def referencia(
    pedidos: Sequence[Pedido], *, uf_origem: str, categoria: str, ref: date = REF
) -> dict[str, Any]:
    """Cálculo independente, em Python puro: nada daqui passa pelo SQL."""
    ini = datetime.combine(ref, datetime.min.time()).replace(year=ref.year - 1)
    fim = datetime.combine(ref + timedelta(days=1), datetime.min.time())
    rotas: dict[str, list[tuple[bool, float]]] = {}
    pesos: dict[str, int] = {}
    for p in pedidos:
        if not p.entrega or not p.estimada:
            continue
        compra, entrega = datetime.fromisoformat(p.compra), datetime.fromisoformat(p.entrega)
        estimada = datetime.fromisoformat(p.estimada)
        if entrega < compra or not ini <= compra < fim:
            continue
        atrasado = (entrega.date() - estimada.date()).days >= 1  # Atraso_Operacional
        prazo = (entrega - compra).total_seconds() / 86400
        if UF_DO_SELLER[p.seller] == uf_origem:
            rotas.setdefault(p.destino, []).extend([(atrasado, prazo)] * p.n)
        if p.categoria == categoria:
            pesos[p.destino] = pesos.get(p.destino, 0) + p.n  # pedidos distintos (itens não somam)
    return {"rotas": rotas, "pesos": pesos}


@pytest.fixture(scope="module")
def pedidos() -> list[Pedido]:
    return pedidos_base()


@pytest.fixture(scope="module")
def repo(
    tmp_path_factory: pytest.TempPathFactory, pedidos: list[Pedido]
) -> Iterator[RepositorioDuckDB]:
    banco = montar_banco(tmp_path_factory.mktemp("s4"), pedidos)
    with RepositorioDuckDB("amigao", banco) as r:
        yield r


class FonteContadora:
    """Embrulha a fonte e conta quantas consultas chegaram ao banco."""

    def __init__(self, base: RepositorioDuckDB) -> None:
        self._base = base
        self.consultas = 0

    def ler(self, *a: Any, **k: Any) -> list[dict[str, Any]]:
        return self._base.ler(*a, **k)

    def consultar(self, nome: str, parametros: Mapping[str, object]) -> list[dict[str, Any]]:
        self.consultas += 1
        return self._base.consultar(nome, parametros)


def _validar(saida: dict[str, Any]) -> None:
    erros = list(Draft202012Validator(ESQUEMA, registry=REGISTRO).iter_errors(saida))
    assert not erros, [e.message for e in erros]


def _avaliar(fonte: FonteConsulta, **kw: Any) -> s4.ResultadoRisco:
    kw.setdefault("categoria", CAT)
    kw.setdefault("uf_origem", "SP")
    kw.setdefault("data_referencia", REF)
    kw.setdefault("limiares", LIMIARES)
    return s4.avaliar_risco(fonte, **kw)


def _rota(r: s4.ResultadoRisco, uf: str) -> s4.Rota:
    return next(x for x in r.rotas if x.uf_destino == uf)


# ---------------------------------------------------------------------------
# 27 rotas (Req 6.1, 6.5, 6.8)
# ---------------------------------------------------------------------------


def test_as_27_ufs_de_destino_estao_na_saida_e_no_contrato(repo: RepositorioDuckDB) -> None:
    """Req 6.5: uma rota por UF, na saída e no esquema, sem repetir."""
    r = _avaliar(repo)
    assert [x.uf_destino for x in r.rotas] == list(s4.UFS_DESTINO)
    assert len(set(s4.UFS_DESTINO)) == 27
    assert set(s4.UFS_DESTINO) == set(COMUM["$defs"]["uf"]["enum"])
    _validar(r.como_dict())


def test_rota_com_dados_do_cenario_ponderado(
    repo: RepositorioDuckDB, pedidos: list[Pedido]
) -> None:
    """Req 6.1, 6.2, 6.8, 6.9: exclui sem entrega, sem estimativa, inconsistente e fora da janela;
    o pedido entregue no dia previsto não é Atraso_Operacional."""
    r = _avaliar(repo)
    rj = _rota(r, "RJ")
    assert (rj.n, rj.prob_atraso) == (50, Fraction(2, 5))
    assert (rj.classe, rj.confianca_rota, rj.aviso) == ("alta", "media", None)
    # prazo (dias de compra a entrega): 20 x 14,92, 20 x 12,00 e 10 x 14,125
    esperado = referencia(pedidos, uf_origem="SP", categoria=CAT)["rotas"]["RJ"]
    assert rj.n == len(esperado)
    assert rj.prazo_medio_dias == round(sum(p for _, p in esperado) / len(esperado), 1) == 13.6
    mg = _rota(r, "MG")
    assert (mg.n, mg.prob_atraso, mg.classe, mg.confianca_rota) == (400, 0, "baixa", "alta")


def test_a_rota_so_considera_a_uf_de_origem(repo: RepositorioDuckDB) -> None:
    """O pedido do seller do RJ não entra na rota de SP, e a rota do RJ tem só os dele."""
    sp = _avaliar(repo, uf_origem="SP")
    rj = _avaliar(repo, uf_origem="RJ")
    assert _rota(sp, "RJ").n == 50
    assert (_rota(rj, "RJ").n, _rota(rj, "RJ").prob_atraso) == (50, 1)
    assert _rota(rj, "MG").n == 0


def test_rota_sem_dados_tem_zero_baixa_baixa_e_aviso(repo: RepositorioDuckDB) -> None:
    """Req 6.6."""
    r = _avaliar(repo)
    vazia = _rota(r, "AM")
    assert (vazia.n, vazia.prob_atraso, vazia.classe, vazia.confianca_rota) == (
        0,
        0,
        "baixa",
        "baixa",
    )
    assert vazia.prazo_medio_dias == 0 and vazia.aviso == "rota_sem_dados"
    assert sum(1 for x in r.rotas if x.aviso == "rota_sem_dados") == 22  # só RJ, MG, SC, BA, PR têm


def test_rota_com_amostra_baixa_calcula_o_risco_com_confianca_baixa(
    repo: RepositorioDuckDB,
) -> None:
    """Req 6.4: n = 29 é confiança baixa. Com risco alto, a rota não vira destino de alto risco."""
    r = _avaliar(repo)
    ba = _rota(r, "BA")
    assert (ba.n, ba.prob_atraso, ba.classe, ba.confianca_rota) == (29, 1, "alta", "baixa")
    assert ba.aviso == "amostra_baixa"
    assert "BA" not in r.destinos_alto_risco


def test_janela_de_12_meses_inclui_inicio_e_fim_do_dia_da_referencia(
    repo: RepositorioDuckDB,
) -> None:
    """Req 6.1: [Data_Referencia - 12 meses, fim do dia da Data_Referencia]."""
    pr = _rota(_avaliar(repo, categoria=CAT_JANELA), "PR")
    assert (pr.n, pr.prob_atraso) == (3, 1)
    # a Data_Referencia anterior deixa de fora as duas compras de 20/08 às 23h
    antes = _rota(_avaliar(repo, categoria=CAT_JANELA, data_referencia=date(2018, 8, 19)), "PR")
    assert antes.n == 2  # fica só o início (2017-08-20) e entra 2017-08-19 23:59:59


def test_destinos_de_alto_risco_pedem_confianca_media_ou_alta(repo: RepositorioDuckDB) -> None:
    """Contrato: UFs com classe alta e confianca_rota media ou alta."""
    r = _avaliar(repo)
    assert {x.uf_destino for x in r.rotas if x.classe == "alta"} == {"RJ", "SC", "BA", "PR"}
    assert r.destinos_alto_risco == ("RJ", "SC")  # BA e PR têm n < 30


# ---------------------------------------------------------------------------
# Limiares nas bordas (Req 6.3, 6.4)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("atrasados", "n", "classe"),
    [
        (0, 200, "baixa"),
        (10, 200, "baixa"),  # 0,05 exato: até 5% é baixa
        (11, 200, "media"),
        (1, 20, "baixa"),  # 0,05 exato
        (2, 39, "media"),  # 0,0513
        (30, 200, "media"),  # 0,15 exato: até 15% é média
        (31, 200, "alta"),
        (3, 20, "media"),  # 0,15 exato
        (4, 26, "alta"),  # 0,1538
        (200, 200, "alta"),
    ],
)
def test_limiares_de_risco_nas_bordas(atrasados: int, n: int, classe: str) -> None:
    est = s4.EstatisticasRota("RJ", n, atrasados, 10.0, 1)
    assert s4.montar_rota(est, "RJ", LIMIARES).classe == classe


@pytest.mark.parametrize(
    ("n", "nivel"),
    [(1, "baixa"), (29, "baixa"), (30, "media"), (199, "media"), (200, "alta"), (5000, "alta")],
)
def test_confianca_da_rota_nas_bordas(n: int, nivel: str) -> None:
    est = s4.EstatisticasRota("RJ", n, 0, 10.0, 1)
    assert s4.montar_rota(est, "RJ", LIMIARES).confianca_rota == nivel


def test_os_limiares_vem_da_configuracao_e_nao_do_codigo() -> None:
    """Outros valores mudam as classes: nada de 0,05, 0,15, 30 ou 200 fixo no módulo."""
    outros = s4.LimiaresRisco.de_configuracao(
        prob_atraso_media=0.10, prob_atraso_alta=0.30, rota_alta=50, rota_media=5
    )
    est = s4.EstatisticasRota("RJ", 50, 10, 9.0, 1)  # 0,20
    rota = s4.montar_rota(est, "RJ", outros)
    assert (rota.classe, rota.confianca_rota) == ("media", "alta")
    assert s4.montar_rota(est, "RJ", LIMIARES).classe == "alta"
    config = (RAIZ / "config/agentes/amigao.yaml").read_text("utf-8")
    assert re.search(r"prob_atraso_alta:\s*0\.15", config)  # o valor padrão mora na configuração


@pytest.mark.parametrize(
    "kw",
    [
        {"prob_atraso_media": 0.15, "prob_atraso_alta": 0.15, "rota_alta": 200, "rota_media": 30},
        {"prob_atraso_media": -0.1, "prob_atraso_alta": 0.15, "rota_alta": 200, "rota_media": 30},
        {"prob_atraso_media": 0.05, "prob_atraso_alta": 1.5, "rota_alta": 200, "rota_media": 30},
        {"prob_atraso_media": 0.05, "prob_atraso_alta": 0.15, "rota_alta": 20, "rota_media": 30},
        {"prob_atraso_media": 0.05, "prob_atraso_alta": 0.15, "rota_alta": 200, "rota_media": 0},
    ],
)
def test_limiares_invalidos_sao_recusados(kw: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="limiares"):
        s4.LimiaresRisco.de_configuracao(**kw)


# ---------------------------------------------------------------------------
# Agregado ponderado (R-01, F-D6)
# ---------------------------------------------------------------------------


def test_agregado_ponderado_difere_da_media_simples(
    repo: RepositorioDuckDB, pedidos: list[Pedido]
) -> None:
    """RJ: p = 0,4 e peso 100 (50 de SP e 50 do seller do RJ). MG: p = 0 e peso 400. O agregado
    ponderado é 0,08 (média); a média simples das taxas das duas rotas seria 0,2 (alta)."""
    r = _avaliar(repo)
    assert r.agregado.prob_atraso_ponderada == Fraction(2, 25)  # 40 / 500
    assert r.agregado.classe == "media"
    assert (r.agregado.n, r.agregado.confianca_rota) == (450, "alta")
    simples = (_rota(r, "RJ").prob_atraso + _rota(r, "MG").prob_atraso) / 2
    assert simples == Fraction(1, 5) and LIMIARES.classe(simples) == "alta"
    # confere com o cálculo independente
    ref = referencia(pedidos, uf_origem="SP", categoria=CAT)
    assert (ref["pesos"]["RJ"], ref["pesos"]["MG"]) == (100, 400)


def test_agregado_so_pondera_ufs_com_rota_e_peso() -> None:
    """Rota sem dados não entra (não vira taxa 0), e UF sem pedidos da categoria tem peso 0."""
    est = [
        s4.EstatisticasRota("RJ", 100, 50, 10.0, 10),  # p = 0,5, peso 10
        s4.EstatisticasRota("MG", 100, 0, 10.0, 30),  # p = 0, peso 30
        s4.EstatisticasRota("SC", 100, 100, 10.0, 0),  # p = 1, peso 0: fora
        s4.EstatisticasRota("BA", 0, 0, None, 500),  # sem rota, peso alto: fora
    ]
    r = s4.calcular_risco(est, uf_origem="SP", limiares=LIMIARES, data_referencia=REF)
    assert r.agregado.prob_atraso_ponderada == Fraction(1, 8)  # (10 x 0,5) / 40
    assert r.agregado.n == 200


def test_agregado_de_uma_so_uf_e_a_taxa_dela(repo: RepositorioDuckDB) -> None:
    r = _avaliar(repo, categoria=CAT_ALTO)
    assert r.agregado.prob_atraso_ponderada == Fraction(1, 2)
    assert (r.agregado.classe, r.agregado.confianca_rota, r.agregado.n) == ("alta", "media", 60)
    assert r.destinos_alto_risco == ("RJ", "SC")  # por rota, não pelo peso da categoria
    assert not r.dados_insuficientes and r.motivo is None
    _validar(r.como_dict())


def test_categoria_sem_pedidos_nao_tem_agregado(repo: RepositorioDuckDB) -> None:
    """Sem peso em nenhuma UF não há ponderação: dados insuficientes, nada de estimativa."""
    for categoria in (CAT_SEM_PEDIDOS, "categoria_que_nao_existe"):
        r = _avaliar(repo, categoria=categoria)
        assert r.agregado.n == 0 and r.agregado.prob_atraso_ponderada == 0
        assert (r.agregado.classe, r.agregado.confianca_rota) == ("baixa", "baixa")
        assert r.dados_insuficientes and r.motivo == "sem_dados"
        assert len(r.rotas) == 27 and _rota(r, "RJ").n == 50  # as rotas continuam
        _validar(r.como_dict())


def test_origem_sem_pedidos_devolve_27_rotas_sem_dados(repo: RepositorioDuckDB) -> None:
    r = _avaliar(repo, uf_origem="AC")
    assert all(x.aviso == "rota_sem_dados" and x.n == 0 for x in r.rotas)
    assert r.dados_insuficientes and r.motivo == "sem_dados" and not r.destinos_alto_risco
    _validar(r.como_dict())


def test_amostra_do_agregado_abaixo_da_minima_e_dados_insuficientes(
    repo: RepositorioDuckDB,
) -> None:
    """Req 26.4: n = 29 é alta com confiança baixa, e S5 recebe dados insuficientes."""
    r = _avaliar(repo, categoria=CAT_AMOSTRA_BAIXA)
    assert (r.agregado.classe, r.agregado.confianca_rota, r.agregado.n) == ("alta", "baixa", 29)
    assert r.dados_insuficientes and r.motivo == "amostra_insuficiente"
    assert not r.publica_sinal
    _validar(r.como_dict())


def test_saida_cumpre_o_contrato_e_traz_a_ponderacao(
    repo: RepositorioDuckDB, pedidos: list[Pedido]
) -> None:
    saida = _avaliar(repo).como_dict()
    _validar(saida)
    assert saida["agregado"]["ponderacao"] == "participacao_pedidos_categoria_por_uf"
    assert saida["data_referencia"] == "2018-08-20" and saida["uf_origem"] == "SP"
    assert saida["agregado"]["prob_atraso_ponderada"] == 0.08
    assert set(saida) == set(ESQUEMA["properties"])


# ---------------------------------------------------------------------------
# Consulta nomeada e segurança (Req 21.5, 9.6)
# ---------------------------------------------------------------------------


def test_consulta_so_le_visoes_do_amigao() -> None:
    sql = (PASTA_SQL / CONSULTAS_POR_AGENTE["amigao"]["amigao_risco_logistico"]).read_text("utf-8")
    sem_comentarios = "\n".join(
        linha for linha in sql.splitlines() if not linha.lstrip().startswith("--")
    )
    fontes = set(re.findall(r"\b(?:FROM|JOIN)\s+(\w+)", sem_comentarios, flags=re.IGNORECASE))
    assert fontes - {"base", "rota", "peso"} <= set(VISOES_POR_AGENTE["amigao"])
    assert not re.search(
        r"customer_(id|unique|zip|city|state)|now\(|current_date|current_timestamp",
        sql,
        re.IGNORECASE,
    )


def test_visao_da_rota_nao_expoe_cliente(repo: RepositorioDuckDB) -> None:
    colunas = set(repo.colunas("v_amigao_rota"))
    assert "order_id" in colunas
    assert not [
        c
        for c in colunas
        if re.search(r"customer_(id|unique|zip|city|state)|cliente|zip|city|cidade", c)
    ]


def test_repositorio_recusa_a_consulta_para_outro_agente(tmp_path: Path) -> None:
    banco = montar_banco(tmp_path, [Pedido(CAT, "sp", "RJ")])
    with RepositorioDuckDB("mercado", banco) as outro, pytest.raises(ErroAcessoVisao):
        outro.consultar("amigao_risco_logistico", {})


def test_valores_de_entrada_nao_entram_no_texto_do_sql(repo: RepositorioDuckDB) -> None:
    r = _avaliar(repo, categoria="x'; DROP TABLE orders; --", uf_origem="SP' OR '1'='1")
    assert r.motivo == "sem_dados" and all(x.n == 0 for x in r.rotas)
    assert _rota(_avaliar(repo), "RJ").n == 50


def test_janela_invalida_e_recusada(repo: RepositorioDuckDB) -> None:
    with pytest.raises(ValueError, match="janela_meses"):
        _avaliar(repo, janela_meses=0)


# ---------------------------------------------------------------------------
# Cache de 12 h (Req 6.7)
# ---------------------------------------------------------------------------


@pytest.fixture
def cache_e_relogio() -> tuple[CacheTTL, RelogioInjetado]:
    relogio = RelogioInjetado()
    return CacheTTL(ttl=timedelta(hours=s4.TTL_CACHE_HORAS), relogio=relogio.agora), relogio


def test_ttl_do_risco_e_de_12_horas() -> None:
    assert s4.TTL_CACHE_HORAS == 12


def test_cache_hit_nao_volta_ao_banco(
    repo: RepositorioDuckDB, cache_e_relogio: tuple[CacheTTL, RelogioInjetado]
) -> None:
    cache, _ = cache_e_relogio
    fonte = FonteContadora(repo)
    a = _avaliar(fonte, cache=cache)  # type: ignore[arg-type]
    b = _avaliar(fonte, cache=cache)  # type: ignore[arg-type]
    assert fonte.consultas == 1 and (cache.acertos, cache.falhas) == (1, 1)
    assert a == b


def test_cache_expira_so_depois_de_12_horas(
    repo: RepositorioDuckDB, cache_e_relogio: tuple[CacheTTL, RelogioInjetado]
) -> None:
    """Relógio injetado, sem sleep: 11h59 ainda vale, 12h01 recalcula, e a regravação reinicia."""
    cache, relogio = cache_e_relogio
    fonte = FonteContadora(repo)
    _avaliar(fonte, cache=cache)  # type: ignore[arg-type]
    relogio.avancar(hours=11, minutes=59)
    _avaliar(fonte, cache=cache)  # type: ignore[arg-type]
    assert fonte.consultas == 1
    relogio.avancar(minutes=2)  # 12h01 desde a gravação
    _avaliar(fonte, cache=cache)  # type: ignore[arg-type]
    assert fonte.consultas == 2
    relogio.avancar(hours=11, minutes=59)
    _avaliar(fonte, cache=cache)  # type: ignore[arg-type]
    assert fonte.consultas == 2


def test_cache_no_instante_exato_de_12_horas_ja_expirou(
    repo: RepositorioDuckDB, cache_e_relogio: tuple[CacheTTL, RelogioInjetado]
) -> None:
    cache, relogio = cache_e_relogio
    fonte = FonteContadora(repo)
    _avaliar(fonte, cache=cache)  # type: ignore[arg-type]
    relogio.avancar(hours=12)
    _avaliar(fonte, cache=cache)  # type: ignore[arg-type]
    assert fonte.consultas == 2


def test_cache_chave_separa_origem_categoria_e_data_referencia(
    repo: RepositorioDuckDB, cache_e_relogio: tuple[CacheTTL, RelogioInjetado]
) -> None:
    cache, _ = cache_e_relogio
    fonte = FonteContadora(repo)
    for kw in (
        {},
        {"uf_origem": "RJ"},
        {"categoria": CAT_ALTO},
        {"data_referencia": date(2018, 8, 19)},
    ):
        _avaliar(fonte, cache=cache, **kw)  # type: ignore[arg-type]
    assert fonte.consultas == 4
    _avaliar(fonte, cache=cache)  # type: ignore[arg-type]
    assert fonte.consultas == 4


def test_cache_guarda_so_agregados_sem_cliente(
    repo: RepositorioDuckDB, cache_e_relogio: tuple[CacheTTL, RelogioInjetado]
) -> None:
    cache, _ = cache_e_relogio
    _avaliar(repo, cache=cache)
    valores = [v for _, v in cache._itens.values()]
    assert all(isinstance(e, s4.EstatisticasRota) for tupla in valores for e in tupla)  # type: ignore[attr-defined]


# ---------------------------------------------------------------------------
# Sinal risco_logistico_alto (Req 20.2, 9.6)
# ---------------------------------------------------------------------------

ID_FORMULARIO = "0b9f2a6e-7a53-4a4b-9a43-3b1f5f0a6c11"


def _formulario(**mudancas: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id_formulario": ID_FORMULARIO,
        "seller_id": "sp",
        "categoria": CAT_ALTO,
        "preco": 100.0,
        "peso_g": 500,
        "altura_cm": 20,
        "largura_cm": 30,
        "comprimento_cm": 20,
        "uf_vendedor": "sp",
    }
    return base | mudancas


class Emissor:
    """Emissor injetado: guarda os sinais, como a função que o Orquestrador entrega."""

    def __init__(self, retorno: Any = None, falha: Exception | None = None) -> None:
        self.sinais: list[dict[str, Any]] = []
        self._retorno = retorno
        self._falha = falha

    def __call__(self, sinal: Mapping[str, Any]) -> Any:
        self.sinais.append(dict(sinal))
        if self._falha:
            raise self._falha
        return self._retorno


def _executar(
    fonte: FonteConsulta, emissor: Callable[[Mapping[str, Any]], Any], **mudancas: Any
) -> s4.ResultadoRisco:
    norm = normalizar(_formulario(**mudancas), fator_cubagem=6000.0, mapear=lambda c: c)
    return s4.executar(
        fonte,
        norm,
        data_referencia=REF,
        limiares=LIMIARES,
        validade_sinal_dias=VALIDADE_SINAL,
        emitir_sinal=emissor,
    )


def test_risco_alto_com_amostra_suficiente_emite_o_sinal_uma_vez(repo: RepositorioDuckDB) -> None:
    emissor = Emissor()
    r = _executar(repo, emissor)
    assert r.agregado.classe == "alta" and r.agregado.confianca_rota == "media"
    assert r.sinal_emitido and len(emissor.sinais) == 1
    sinal = emissor.sinais[0]
    assert sinal["tipo"] == "risco_logistico_alto"
    assert sinal["origem"] == "amigao" and sinal["destino"] == "detector_atraso"
    assert sinal["payload"] == {
        "seller_id": "sp",
        "categoria_canonica": CAT_ALTO,
        "uf_origem": "SP",
        "classe": "alta",
        "confianca_rota": "media",
        "destinos_alto_risco": ["RJ", "SC"],
        "id_formulario": ID_FORMULARIO,
        "valido_ate": "2018-11-18",  # 20/08 + 90 dias, da Data_Referencia
    }


def test_sinal_completado_pelo_emissor_cumpre_o_contrato(repo: RepositorioDuckDB) -> None:
    """O Orquestrador completa data_referencia, versao_config e correlacao (Barramento)."""
    emissor = Emissor()
    # seller_id do dataset (32 hexadecimais): o contrato do sinal exige esse formato (M4).
    _executar(repo, emissor, seller_id="3442f8959a84dea7ee197c632cb2df15")
    completo = {
        **emissor.sinais[0],
        "data_referencia": REF.isoformat(),
        "versao_config": 12,
        "correlacao": "c-7f3a",
    }
    validador = Draft202012Validator(
        ESQUEMA_SINAL, registry=REGISTRO, format_checker=Draft202012Validator.FORMAT_CHECKER
    )
    assert not list(validador.iter_errors(completo))


def test_payload_do_sinal_nao_leva_pii(repo: RepositorioDuckDB) -> None:
    """Req 9.6, R-09: só as chaves do contrato, sem cliente, CEP, cidade ou texto livre."""
    emissor = Emissor()
    _executar(repo, emissor)
    payload = emissor.sinais[0]["payload"]
    assert set(payload) == set(ESQUEMA_SINAL["$defs"]["payload"]["properties"])
    assert set(emissor.sinais[0]) == {"tipo", "origem", "destino", "payload"}
    assert not re.search(r"customer|cliente|zip|cep|cidade|nome|email", json.dumps(payload).lower())


def test_risco_medio_nao_emite(repo: RepositorioDuckDB) -> None:
    emissor = Emissor()
    r = _executar(repo, emissor, categoria=CAT)
    assert r.agregado.classe == "media" and not r.sinal_emitido and emissor.sinais == []


def test_risco_alto_com_confianca_baixa_nao_emite(repo: RepositorioDuckDB) -> None:
    """Amostra insuficiente (n = 29): classe alta, mas sem sinal."""
    emissor = Emissor()
    r = _executar(repo, emissor, categoria=CAT_AMOSTRA_BAIXA)
    assert r.agregado.classe == "alta" and r.agregado.confianca_rota == "baixa"
    assert not r.sinal_emitido and emissor.sinais == []


def test_sem_dados_nao_emite(repo: RepositorioDuckDB) -> None:
    emissor = Emissor()
    r = _executar(repo, emissor, categoria=CAT_SEM_PEDIDOS)
    assert r.motivo == "sem_dados" and emissor.sinais == []


def test_cada_execucao_emite_uma_vez_mesmo_com_cache(
    repo: RepositorioDuckDB, cache_e_relogio: tuple[CacheTTL, RelogioInjetado]
) -> None:
    """O sinal não passa pelo cache: cada execução que dá risco alto publica o seu."""
    cache, _ = cache_e_relogio
    emissor = Emissor()
    norm = normalizar(_formulario(), fator_cubagem=6000.0, mapear=lambda c: c)
    for _ in range(2):
        s4.executar(
            repo,
            norm,
            data_referencia=REF,
            limiares=LIMIARES,
            validade_sinal_dias=VALIDADE_SINAL,
            emitir_sinal=emissor,
            cache=cache,
        )
    assert cache.acertos == 1 and len(emissor.sinais) == 2


def test_falha_na_emissao_nao_derruba_o_resultado(repo: RepositorioDuckDB) -> None:
    """Req 20.2: a publicação não atrasa o Card."""
    emissor = Emissor(falha=RuntimeError("barramento fora"))
    r = _executar(repo, emissor)
    assert r.agregado.classe == "alta" and not r.sinal_emitido and len(emissor.sinais) == 1


def test_sinal_rejeitado_pelo_barramento_nao_conta_como_emitido(repo: RepositorioDuckDB) -> None:
    @dataclass
    class Retorno:
        status: str

    r = _executar(repo, Emissor(retorno=Retorno("rejeitado")))
    assert not r.sinal_emitido
    assert _executar(repo, Emissor(retorno=Retorno("entregue"))).sinal_emitido


def test_executar_usa_a_data_referencia_na_validade_do_sinal(repo: RepositorioDuckDB) -> None:
    emissor = Emissor()
    norm = normalizar(_formulario(), fator_cubagem=6000.0, mapear=lambda c: c)
    s4.executar(
        repo,
        norm,
        data_referencia=REF,
        limiares=LIMIARES,
        validade_sinal_dias=30,
        emitir_sinal=emissor,
    )
    assert emissor.sinais[0]["payload"]["valido_ate"] == "2018-09-19"


def test_executar_recusa_cadastro_que_interrompe_a_cadeia(repo: RepositorioDuckDB) -> None:
    norm = normalizar(_formulario(preco=0), fator_cubagem=6000.0, mapear=lambda c: c)
    with pytest.raises(ValueError, match="valido ou com_avisos"):
        s4.executar(
            repo,
            norm,
            data_referencia=REF,
            limiares=LIMIARES,
            validade_sinal_dias=VALIDADE_SINAL,
            emitir_sinal=Emissor(),
        )


def test_o_modulo_nao_importa_barramento_nem_cache() -> None:
    """ADR-003: o sinal sai pela função injetada, e o cache entra por injeção."""
    fonte = (RAIZ / "src/olist/agentes/amigao/s4_risco_logistico.py").read_text("utf-8")
    assert not re.search(r"^\s*(from|import)\s+olist\.(nucleo|dados\.cache)", fonte, re.MULTILINE)
