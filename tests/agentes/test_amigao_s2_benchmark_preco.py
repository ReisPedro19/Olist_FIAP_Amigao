"""Testes de exemplo do Amigão S2 Benchmark_Preco (tarefa 12.2; Req 4.1 a 4.10, 26.4).

As Properties 8, 9 e 59 são da tarefa 12.6 (qa-testes) e não entram aqui. O banco vem da
Carga_CSV sobre CSVs mínimos, então a consulta roda sobre as visões reais do Amigão.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Sequence
from datetime import date
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from olist.agentes.amigao import s2_benchmark_preco as s2
from olist.agentes.amigao.s1_normalizador import ResultadoNormalizacao, normalizar
from olist.dados.carga_csv import carregar
from olist.dados.repositorio import (
    CONSULTAS_POR_AGENTE,
    ErroAcessoVisao,
    RepositorioDuckDB,
)
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from olist.dados.visoes import PASTA_SQL, VISOES_POR_AGENTE
from tests.dados.csv_util import escrever_csv, origem_vazia

RAIZ = Path(__file__).resolve().parents[2]
ESQUEMA = json.loads(
    (RAIZ / "contratos/subagentes/amigao_s2_benchmark_preco.json").read_text("utf-8")
)
REF = date(2018, 8, 20)
N_MIN = 30
CAT = "beleza_saude"


def _validar(saida: dict[str, Any]) -> None:
    from referencing import Registry, Resource

    comum = json.loads((RAIZ / "contratos/comum.json").read_text("utf-8"))
    registro = Registry().with_resource("../comum.json", Resource.from_contents(comum))
    erros = list(Draft202012Validator(ESQUEMA, registry=registro).iter_errors(saida))
    assert not erros, [e.message for e in erros]


def referencia_python(precos: Sequence[Decimal], q: Fraction) -> Fraction:
    """Percentil tipo 7 em Python puro, com Fraction (sem ponto flutuante)."""
    ordenados = sorted(Fraction(p) for p in precos)
    posicao = (len(ordenados) - 1) * q
    i = int(posicao)
    frac = posicao - i
    if i + 1 >= len(ordenados):
        return ordenados[i]
    return ordenados[i] + (ordenados[i + 1] - ordenados[i]) * frac


def montar_banco(
    pasta: Path, vendas: Sequence[tuple[str, str, str, str]], categorias: Sequence[str] = (CAT,)
) -> Path:
    """``vendas``: (categoria, preço, data da compra, status). Uma venda por pedido."""
    pasta.mkdir(parents=True, exist_ok=True)
    o = origem_vazia(pasta)
    escrever_csv(o, "customers", "c1,u1,01000,sao paulo,SP")
    escrever_csv(o, "sellers", "s1,01000,sp,SP")
    escrever_csv(o, "products", *(f"p_{c},{c},10,20,1,100,10,10,10" for c in categorias))
    pedidos, itens = [], []
    for i, (cat, preco, data, status) in enumerate(vendas):
        pedidos.append(
            f"o{i},c1,{status},{data} 12:00:00,,,2018-12-01 00:00:00,2018-12-10 00:00:00"
        )
        itens.append(f"o{i},1,p_{cat},s1,2018-12-01 00:00:00,{preco},1.00")
    escrever_csv(o, "orders", *pedidos)
    escrever_csv(o, "order_items", *itens)
    destino = pasta / "o.duckdb"
    carregar(o, banco=destino)
    carregar_sinteticos(destino, ler_config(RAIZ / "config" / "sinteticos.yaml"), b"k" * 32)
    return destino


def _vendas(precos: Sequence[str], data: str = "2018-08-01", cat: str = CAT) -> list[Any]:
    return [(cat, p, data, "delivered") for p in precos]


@pytest.fixture
def abrir(tmp_path: Path) -> Iterator[Any]:
    abertos: list[RepositorioDuckDB] = []

    def _abrir(vendas: Sequence[Any], categorias: Sequence[str] = (CAT,)) -> RepositorioDuckDB:
        banco = montar_banco(tmp_path / f"b{len(abertos)}", vendas, categorias)
        repo = RepositorioDuckDB("amigao", banco)
        abertos.append(repo)
        return repo

    yield _abrir
    for r in abertos:
        r.close()


def _rodar(repo: RepositorioDuckDB, preco: str = "50.00", **kw: Any) -> s2.ResultadoBenchmark:
    kw.setdefault("categoria", CAT)
    kw.setdefault("data_referencia", REF)
    kw.setdefault("amostra_minima", N_MIN)
    return s2.benchmark_preco(repo, preco=Decimal(preco), **kw)


PRECOS_40 = [f"{10 + i}.50" for i in range(40)]  # 10.50 ... 49.50


def test_amostra_suficiente_calcula_faixa_posicao_e_preco_alvo(abrir: Any) -> None:
    """Req 4.1 a 4.4, 4.7 e 4.9."""
    r = _rodar(abrir(_vendas(PRECOS_40)), "30.00")
    precos = [Decimal(p) for p in PRECOS_40]
    assert r.n == 40
    assert not r.dados_insuficientes
    assert r.motivo is None
    assert r.p25 == referencia_python(precos, Fraction(1, 4))
    assert r.p50 == referencia_python(precos, Fraction(1, 2)) == Fraction(30)
    assert r.p75 == referencia_python(precos, Fraction(3, 4))
    assert r.preco_alvo == Decimal("30.00")
    assert r.motivo_preco_alvo is None
    assert r.posicao == "dentro_da_faixa"
    assert r.percentil_preco == Decimal("50.00")  # 20 de 40 preços são <= 30,00
    saida = r.como_dict()
    assert saida["preco_alvo"] == "30.00"
    assert saida["base_preco_alvo"] == {"n": 40, "data_referencia": "2018-08-20"}
    assert saida["data_referencia"] == "2018-08-20"
    _validar(saida)


@pytest.mark.parametrize(
    ("preco", "posicao"),
    [
        ("5.00", "abaixo_da_faixa"),
        ("20.24", "abaixo_da_faixa"),  # p25 = 20,25 (posição 9,75)
        ("20.25", "dentro_da_faixa"),  # no limite é dentro
        ("39.74", "dentro_da_faixa"),
        ("39.75", "dentro_da_faixa"),  # p75 = 39,75: no limite é dentro
        ("39.76", "acima_da_faixa"),
        ("500.00", "acima_da_faixa"),
    ],
)
def test_posicao_na_faixa(abrir: Any, preco: str, posicao: str) -> None:
    """Req 4.3: abaixo de p25, dentro de [p25, p75], acima de p75 (preço fora da faixa)."""
    r = _rodar(abrir(_vendas(PRECOS_40)), preco)
    assert (r.p25, r.p75) == (Decimal("20.25"), Decimal("39.75"))
    assert r.posicao == posicao


def test_percentil_do_preco_nos_extremos(abrir: Any) -> None:
    """Req 4.2: de 0 a 100."""
    repo = abrir(_vendas(PRECOS_40))
    assert _rodar(repo, "1.00").percentil_preco == Decimal("0.00")
    assert _rodar(repo, "999.00").percentil_preco == Decimal("100.00")


def test_amostra_insuficiente_nao_estima(abrir: Any) -> None:
    """Req 4.5, 4.8, 26.4: n abaixo do mínimo, sem posição, sem Preco_Alvo, sem estimativa."""
    r = _rodar(abrir(_vendas(PRECOS_40[:29])))
    assert (r.n, r.dados_insuficientes, r.motivo) == (29, True, "amostra_insuficiente")
    assert r.posicao is None
    assert r.percentil_preco is None
    assert r.preco_alvo is None
    assert r.motivo_preco_alvo == "dados_insuficientes"
    assert (r.p25, r.p50, r.p75) == (0, 0, 0)
    saida = r.como_dict()
    assert saida["base_preco_alvo"]["n"] == 29
    _validar(saida)


def test_amostra_exatamente_no_minimo_e_suficiente(abrir: Any) -> None:
    """Req 4.5: n < 30 é insuficiente; n = 30 não é."""
    r = _rodar(abrir(_vendas(PRECOS_40[:30])))
    assert r.n == 30
    assert not r.dados_insuficientes
    assert r.preco_alvo is not None


def test_amostra_minima_vem_do_argumento(abrir: Any) -> None:
    """Req 26.4: o mínimo é da configuração, não um literal."""
    repo = abrir(_vendas(PRECOS_40[:29]))
    assert _rodar(repo, amostra_minima=29).dados_insuficientes is False
    assert _rodar(repo, amostra_minima=30).dados_insuficientes is True


def test_categoria_sem_vendas(abrir: Any) -> None:
    """Req 4.5: categoria do schema sem vendas válidas no período."""
    r = _rodar(abrir(_vendas(PRECOS_40, cat="outra"), categorias=(CAT, "outra")))
    assert (r.n, r.motivo, r.motivo_preco_alvo) == (0, "sem_vendas", "sem_vendas")
    assert r.dados_insuficientes
    assert r.preco_alvo is None
    _validar(r.como_dict())


def test_categoria_ausente(abrir: Any) -> None:
    """Req 4.6: categoria fora do schema devolve zeros, n = 0 e `categoria_ausente`."""
    r = _rodar(abrir(_vendas(PRECOS_40)), categoria="nao_existe")
    assert (r.p25, r.p50, r.p75, r.n) == (0, 0, 0, 0)
    assert r.motivo == "categoria_ausente"
    assert r.motivo_preco_alvo == "categoria_ausente"
    assert r.dados_insuficientes
    assert r.preco_alvo is None
    saida = r.como_dict()
    assert saida["base_preco_alvo"] == {"n": 0, "data_referencia": "2018-08-20"}
    _validar(saida)


def test_so_pedidos_entregues_na_janela_de_90_dias(abrir: Any) -> None:
    """Req 4.1: ignora outros status, outras categorias e datas fora da janela.

    Janela: de 2018-05-22 (Data_Referencia - 90 dias) até o fim de 2018-08-20.
    """
    dentro = _vendas(PRECOS_40[:30])
    ruido = [
        (CAT, "9999.00", "2018-08-01", "canceled"),
        (CAT, "9999.00", "2018-08-01", "shipped"),
        (CAT, "9999.00", "2018-05-21", "delivered"),  # um dia antes da janela
        (CAT, "9999.00", "2018-08-21", "delivered"),  # depois da Data_Referencia
        ("outra", "9999.00", "2018-08-01", "delivered"),
    ]
    repo = abrir(dentro + ruido, categorias=(CAT, "outra"))
    r = _rodar(repo)
    assert r.n == 30
    assert r.p75 < 100
    borda = abrir(
        _vendas(PRECOS_40[:29], "2018-05-22") + _vendas(["99.00"], "2018-08-20"),
    )
    assert _rodar(borda).n == 30  # as duas bordas entram


def test_data_referencia_desloca_a_janela(abrir: Any) -> None:
    """Req 4.4 e 4.9: o resultado traz a Data_Referencia usada e a janela segue ela."""
    repo = abrir(_vendas(PRECOS_40[:30], "2018-08-01"))
    assert _rodar(repo, data_referencia=date(2018, 8, 20)).n == 30
    depois = _rodar(repo, data_referencia=date(2018, 12, 1))
    assert depois.n == 0
    assert depois.data_referencia == date(2018, 12, 1)
    assert depois.como_dict()["base_preco_alvo"]["data_referencia"] == "2018-12-01"


def test_preco_alvo_arredonda_meio_para_cima(abrir: Any) -> None:
    """Req 4.7: p50 = 10,015 (média de 10,01 e 10,02) vira 10,02."""
    precos = ["10.01"] * 15 + ["10.02"] * 15
    r = _rodar(abrir(_vendas(precos)))
    assert r.p50 == Decimal("10.015")
    assert r.preco_alvo == Decimal("10.02")
    _validar(r.como_dict())


def test_preco_alvo_fica_entre_o_menor_e_o_maior_preco(abrir: Any) -> None:
    """O Preco_Alvo nunca sai do que o SQL devolveu."""
    r = _rodar(abrir(_vendas(["7.77"] * 30)))
    assert r.preco_alvo == Decimal("7.77")
    assert r.p25 == r.p50 == r.p75 == Decimal("7.77")


def test_resultado_e_deterministico(abrir: Any) -> None:
    repo = abrir(_vendas(PRECOS_40))
    assert _rodar(repo, "33.33").como_dict() == _rodar(repo, "33.33").como_dict()


def test_executar_sobre_a_saida_do_s1(abrir: Any) -> None:
    """Entrada do S2 é a saída do S1 com status valido ou com_avisos."""
    repo = abrir(_vendas(PRECOS_40))
    ok = normalizar(_formulario(preco=30.0), fator_cubagem=6000, mapear=lambda c: c)
    assert ok.status == "valido"
    r = s2.executar(repo, ok, data_referencia=REF, amostra_minima=N_MIN)
    assert r.preco_alvo == Decimal("30.00")
    avisos = normalizar(_formulario(peso_g=None), fator_cubagem=6000, mapear=lambda c: c)
    assert avisos.status == "com_avisos"
    assert s2.executar(repo, avisos, data_referencia=REF, amostra_minima=N_MIN).n == 40


@pytest.mark.parametrize("mudanca", [{"preco": -1.0}, {"uf_vendedor": "XX"}])
def test_executar_recusa_cadastro_invalido(abrir: Any, mudanca: dict[str, Any]) -> None:
    """Req 3.4: `invalido` vai direto ao Montador, sem S2."""
    repo = abrir(_vendas(PRECOS_40))
    ruim: ResultadoNormalizacao = normalizar(
        _formulario(**mudanca), fator_cubagem=6000, mapear=lambda c: c
    )
    with pytest.raises(ValueError, match="valido ou com_avisos"):
        s2.executar(repo, ruim, data_referencia=REF, amostra_minima=N_MIN)


def test_executar_recusa_categoria_nao_mapeada(abrir: Any) -> None:
    repo = abrir(_vendas(PRECOS_40))
    nao_mapeada = normalizar(_formulario(), fator_cubagem=6000, mapear=lambda c: None)
    with pytest.raises(ValueError, match="valido ou com_avisos"):
        s2.executar(repo, nao_mapeada, data_referencia=REF, amostra_minima=N_MIN)


@pytest.mark.parametrize(
    ("kw", "mensagem"),
    [
        ({"amostra_minima": 0}, "amostra_minima"),
        ({"janela_dias": 0}, "janela_dias"),
        ({"preco": Decimal("0")}, "preco"),
        ({"preco": Decimal("NaN")}, "preco"),
    ],
)
def test_argumentos_invalidos(abrir: Any, kw: dict[str, Any], mensagem: str) -> None:
    repo = abrir(_vendas(PRECOS_40))
    args: dict[str, Any] = {"preco": Decimal("10"), "amostra_minima": N_MIN} | kw
    with pytest.raises(ValueError, match=mensagem):
        s2.benchmark_preco(repo, categoria=CAT, data_referencia=REF, **args)


def test_injecao_de_sql_na_categoria_e_inerte(abrir: Any) -> None:
    """Valores vão como parâmetro: uma categoria maliciosa só devolve `categoria_ausente`."""
    repo = abrir(_vendas(PRECOS_40))
    r = _rodar(repo, categoria="x' OR '1'='1")
    assert r.motivo == "categoria_ausente"


def test_conferencia_de_consistencia_rejeita_resultado_incoerente() -> None:
    """O Preco_Alvo fora da amostra devolvida pelo SQL levanta ErroBenchmark."""

    class Falsa:
        def consultar(self, nome: str, parametros: Any) -> list[dict[str, Any]]:
            d = Decimal
            return [
                {
                    "categoria_existe": True,
                    "n": 40,
                    "p25": d("1"),
                    "p50": d("2"),
                    "p75": d("3"),
                    "preco_min": d("1"),
                    "preco_max": d("3"),
                    "preco_alvo": d("9"),
                    "n_ate_preco": 20,
                }
            ]

        def ler(self, *a: Any, **k: Any) -> list[dict[str, Any]]:
            return []

    with pytest.raises(s2.ErroBenchmark, match="Preco_Alvo"):
        _rodar(Falsa(), "2.00")  # type: ignore[arg-type]


def test_consulta_so_lê_visoes_do_amigao() -> None:
    """Req 21.5: o SQL do benchmark cita só visões do Amigão e nenhuma coluna de cliente."""
    sql = (PASTA_SQL / CONSULTAS_POR_AGENTE["amigao"]["amigao_benchmark"]).read_text("utf-8")
    sem_comentarios = "\n".join(
        linha for linha in sql.splitlines() if not linha.lstrip().startswith("--")
    )
    fontes = set(re.findall(r"\b(?:FROM|JOIN)\s+(\w+)", sem_comentarios, flags=re.IGNORECASE))
    assert fontes - {"amostra", "quantis"} <= set(VISOES_POR_AGENTE["amigao"])
    assert not re.search(r"customer|now\(|current_date|current_timestamp", sql, re.IGNORECASE)


def test_repositorio_recusa_consulta_de_outro_agente(tmp_path: Path) -> None:
    banco = montar_banco(tmp_path, _vendas(PRECOS_40))
    with RepositorioDuckDB("mercado", banco) as repo, pytest.raises(ErroAcessoVisao):
        repo.consultar("amigao_benchmark", {})
    with RepositorioDuckDB("amigao", banco) as repo, pytest.raises(ErroAcessoVisao):
        repo.consultar("inexistente", {})


def _formulario(**mudancas: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id_formulario": "0b9f2a6e-7a53-4a4b-9a43-3b1f5f0a6c11",
        "seller_id": "s1",
        "categoria": CAT,
        "preco": 89.9,
        "peso_g": 1200,
        "altura_cm": 10,
        "largura_cm": 20,
        "comprimento_cm": 30,
        "uf_vendedor": "SP",
    }
    return base | mudancas
