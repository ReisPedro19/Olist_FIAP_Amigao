"""Testes de exemplo do Amigão S5 Regras_Confianca (tarefa 12.5; Req 7.1 a 7.7, 26.2, 26.9, 16.5).

As Properties 5 a 13 e 59 são da tarefa 12.6 (qa-testes) e não entram aqui. O S5 é REGRA pura:
os testes montam as saídas de S2, S3 e S4 na mão e validam a saída contra o JSON Schema do contrato.
"""

from __future__ import annotations

import itertools
import json
from datetime import date
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from olist.agentes.amigao import s5_regras_confianca as s5
from olist.agentes.amigao.s2_benchmark_preco import Posicao, ResultadoBenchmark
from olist.agentes.amigao.s3_estimador_frete import ResultadoFrete
from olist.agentes.amigao.s4_risco_logistico import Agregado, Nivel, ResultadoRisco

RAIZ = Path(__file__).resolve().parents[2]
COMUM = json.loads((RAIZ / "contratos/comum.json").read_text("utf-8"))
ESQUEMA = json.loads(
    (RAIZ / "contratos/subagentes/amigao_s5_regras_confianca.json").read_text("utf-8")
)
REGISTRO: Registry[Any] = Registry().with_resource(COMUM["$id"], Resource.from_contents(COMUM))
VALIDADOR = Draft202012Validator(ESQUEMA, registry=REGISTRO)
REF = date(2018, 8, 20)
LIMIARES = s5.LimiaresConfianca.de_configuracao(n_alta=30, n_media=10)


def validar(resultado: s5.ResultadoConfianca) -> dict[str, Any]:
    saida = resultado.como_dict()
    erros = [e.message for e in VALIDADOR.iter_errors(saida)]
    assert erros == []
    return saida


def benchmark(
    n: int = 100,
    *,
    insuficiente: bool = False,
    posicao: Posicao | None = "dentro_da_faixa",
    preco_alvo: str | None = "89.90",
    data: date = REF,
) -> ResultadoBenchmark:
    sem_alvo = preco_alvo is None
    return ResultadoBenchmark(
        p25=Decimal("70.00"),
        p50=Decimal("90.00"),
        p75=Decimal("110.00"),
        n=n,
        percentil_preco=None if posicao is None else Decimal("50"),
        posicao=posicao,
        dados_insuficientes=insuficiente,
        motivo="amostra_insuficiente" if insuficiente else None,
        preco_alvo=None if sem_alvo else Decimal(preco_alvo or "0"),
        motivo_preco_alvo="dados_insuficientes" if sem_alvo else None,
        data_referencia=data,
    )


def frete(
    n: int = 100, *, baixa: bool = False, pesa: bool = False, data: date = REF
) -> ResultadoFrete:
    return ResultadoFrete(
        frete_medio=Decimal("20.00"),
        frete_p75=Decimal("25.00"),
        frete_sobre_preco_pct=Decimal("25") if pesa else Decimal("10"),
        desvio_mediana_categoria=Decimal("1.0"),
        sinal_pesa=pesa,
        amostra_baixa=baixa,
        n=n,
        data_referencia=data,
        motivo="amostra_insuficiente" if baixa else None,
    )


def risco(
    n: int = 100,
    *,
    insuficiente: bool = False,
    classe: Nivel = "baixa",
    confianca_rota: Nivel = "alta",
    data: date = REF,
) -> ResultadoRisco:
    return ResultadoRisco(
        uf_origem="SP",
        agregado=Agregado(Fraction(1, 100), classe, confianca_rota, n),
        rotas=(),
        destinos_alto_risco=(),
        data_referencia=data,
        dados_insuficientes=insuficiente,
        motivo="amostra_insuficiente" if insuficiente else None,
    )


def calcular(
    b: ResultadoBenchmark | None,
    f: ResultadoFrete | None,
    r: ResultadoRisco | None,
    limiares: s5.LimiaresConfianca = LIMIARES,
) -> s5.ResultadoConfianca:
    return s5.calcular_confianca(b, f, r, limiares=limiares, data_referencia=REF)


# ---------------------------------------------------------------- Req 7.1 e 7.2


def test_n_min_e_o_menor_n_entre_s2_s3_e_s4() -> None:
    res = calcular(benchmark(80), frete(50), risco(120))
    assert res.n_min == 50
    assert validar(res)["n_min"] == 50
    assert calcular(benchmark(80), frete(90), risco(60)).n_min == 60
    assert calcular(benchmark(20), frete(90), risco(60)).n_min == 20


@pytest.mark.parametrize(
    ("n_min", "esperado"),
    [
        (0, "baixa"),
        (9, "baixa"),
        (10, "media"),
        (11, "media"),
        (29, "media"),
        (30, "alta"),
        (31, "alta"),
        (500, "alta"),
    ],
)
def test_bordas_de_30_e_10(n_min: int, esperado: str) -> None:
    res = calcular(benchmark(n_min + 40), frete(n_min + 40), risco(n_min))
    assert res.n_min == n_min
    assert res.confianca_agente == esperado
    assert validar(res)["confianca_agente"] == esperado


def test_limiares_vem_do_argumento_e_nao_de_literal() -> None:
    outros = s5.LimiaresConfianca.de_configuracao(n_alta=50, n_media=20)
    assert calcular(benchmark(40), frete(40), risco(40), outros).confianca_agente == "media"
    assert calcular(benchmark(19), frete(40), risco(40), outros).confianca_agente == "baixa"
    assert calcular(benchmark(50), frete(50), risco(50), outros).confianca_agente == "alta"


@pytest.mark.parametrize(("n_alta", "n_media"), [(10, 11), (5, 0), (0, 0), (-1, -2)])
def test_limiares_invalidos_sao_rejeitados(n_alta: int, n_media: int) -> None:
    with pytest.raises(ValueError, match="limiares de confiança"):
        s5.LimiaresConfianca(n_alta=n_alta, n_media=n_media)


# ---------------------------------------------------------------- tabela de verdade

_ESTADOS = ("ok", "insuficiente", "ausente")


def _entradas(
    eb: str, ef: str, er: str, n: int
) -> tuple[ResultadoBenchmark | None, ResultadoFrete | None, ResultadoRisco | None]:
    return (
        None if eb == "ausente" else benchmark(n, insuficiente=eb == "insuficiente"),
        None if ef == "ausente" else frete(n, baixa=ef == "insuficiente"),
        None if er == "ausente" else risco(n, insuficiente=er == "insuficiente"),
    )


def _esperado(estados: tuple[str, str, str], n: int) -> tuple[str, bool]:
    """Oráculo independente: menor entre o nível por n e os tetos de cada estado."""
    ordem = {"baixa": 0, "media": 1, "alta": 2}
    por_n = "alta" if n >= 30 else ("media" if n >= 10 else "baixa")
    nivel = por_n
    for estado in estados:
        if estado == "insuficiente" and ordem["media"] < ordem[nivel]:
            nivel = "media"
        if estado == "ausente":
            nivel = "baixa"
    return nivel, any(e != "ok" for e in estados)


@pytest.mark.parametrize("n", [5, 10, 29, 30, 100])
@pytest.mark.parametrize("estados", list(itertools.product(_ESTADOS, repeat=3)))
def test_tabela_de_verdade_dos_status_das_tres_entradas(
    estados: tuple[str, str, str], n: int
) -> None:
    b, f, r = _entradas(*estados, n)
    res = calcular(b, f, r)
    nivel, insuficiente = _esperado(estados, n)
    saida = validar(res)
    n_esperado = 0 if "ausente" in estados else n
    assert res.n_min == n_esperado
    # Entrada ausente conta como n = 0 e teto baixa; o nível final é o menor de todos.
    por_n = "alta" if n_esperado >= 30 else ("media" if n_esperado >= 10 else "baixa")
    ordem = ["baixa", "media", "alta"]
    esperado_final = min(nivel, por_n, key=ordem.index)
    assert saida["confianca_agente"] == esperado_final
    assert saida["dados_insuficientes"] is insuficiente
    assert len(saida["motivos"]) <= 3
    # O teto nunca é ultrapassado (Req 7.2 mais tetos): a confiança nunca sobe acima dele.
    assert ordem.index(saida["confianca_agente"]) <= ordem.index(res.confianca_por_n)
    assert {t.origem for t in res.tetos} == {
        o for o, e in zip(("benchmark", "frete", "risco"), estados, strict=True) if e != "ok"
    }


# ---------------------------------------------------------------- tetos (Req 7.3)


def test_teto_limita_quando_a_configuracao_separa_os_limiares() -> None:
    # S3 com amostra_baixa mas n = 60 (amostra_minima maior que n_alta): por n seria alta.
    res = calcular(benchmark(100), frete(60, baixa=True), risco(100))
    assert res.confianca_por_n == "alta"
    assert res.confianca_agente == "media"
    assert res.dados_insuficientes is True
    assert res.tetos == (s5.Teto("frete", "dados_insuficientes", "media"),)
    validar(res)


@pytest.mark.parametrize("quem", ["benchmark", "frete", "risco"])
def test_cada_entrada_com_dados_insuficientes_limita_a_media(quem: str) -> None:
    b = benchmark(100, insuficiente=quem == "benchmark")
    f = frete(100, baixa=quem == "frete")
    r = risco(100, insuficiente=quem == "risco")
    res = calcular(b, f, r)
    assert res.confianca_agente == "media"
    assert res.dados_insuficientes is True
    assert [t.origem for t in res.tetos] == [quem]


def test_dados_suficientes_nao_limitam() -> None:
    res = calcular(benchmark(100), frete(100), risco(100))
    assert res.confianca_agente == "alta"
    assert res.dados_insuficientes is False
    assert res.tetos == ()
    assert res.motivos == ()


# ---------------------------------------------------------------- entrada ausente


@pytest.mark.parametrize("quem", ["benchmark", "frete", "risco"])
def test_entrada_ausente_conta_zero_limita_a_baixa_e_marca_insuficiente(quem: str) -> None:
    b = None if quem == "benchmark" else benchmark(100)
    f = None if quem == "frete" else frete(100)
    r = None if quem == "risco" else risco(100)
    res = calcular(b, f, r)
    assert res.n_min == 0
    assert res.confianca_agente == "baixa"
    assert res.dados_insuficientes is True
    assert res.tetos == (s5.Teto(quem, "ausente", "baixa"),)  # type: ignore[arg-type]
    assert s5._MOTIVO_AUSENTE[quem] in res.motivos  # type: ignore[index]
    validar(res)


def test_todas_as_entradas_ausentes() -> None:
    res = calcular(None, None, None)
    saida = validar(res)
    assert saida["n_min"] == 0
    assert saida["confianca_agente"] == "baixa"
    assert saida["dados_insuficientes"] is True
    assert saida["limites_ativos"] == {"fora_faixa": False, "sinal_pesa": False}
    assert saida["preco_alvo"] is None
    assert saida["motivo_preco_alvo"] == "dados_insuficientes"
    assert saida["base_preco_alvo"] == {"n": 0, "data_referencia": "2018-08-20"}
    assert saida["motivos"] == ["benchmark_ausente", "frete_ausente", "risco_ausente"]


def test_s2_ausente_zera_o_preco_alvo_e_a_base() -> None:
    res = calcular(None, frete(100, pesa=True), risco(100))
    saida = validar(res)
    assert saida["preco_alvo"] is None
    assert saida["motivo_preco_alvo"] == "dados_insuficientes"
    assert saida["base_preco_alvo"]["n"] == 0
    assert saida["limites_ativos"]["sinal_pesa"] is True


# ---------------------------------------------------------------- limites ativos (7.4, 7.5)


@pytest.mark.parametrize(
    ("posicao", "fora"),
    [
        ("dentro_da_faixa", False),
        ("abaixo_da_faixa", True),
        ("acima_da_faixa", True),
        (None, False),
    ],
)
def test_fora_faixa_segue_a_posicao_do_s2(posicao: Posicao | None, fora: bool) -> None:
    res = calcular(benchmark(100, posicao=posicao), frete(), risco())
    assert validar(res)["limites_ativos"]["fora_faixa"] is fora


@pytest.mark.parametrize("pesa", [True, False])
def test_sinal_pesa_copia_o_do_s3(pesa: bool) -> None:
    res = calcular(benchmark(), frete(pesa=pesa), risco())
    assert validar(res)["limites_ativos"]["sinal_pesa"] is pesa


# ---------------------------------------------------------------- motivos (7.6, 7.7)


def test_risco_alto_com_confianca_de_rota_baixa_fica_explicito_e_primeiro() -> None:
    r = risco(5, insuficiente=True, classe="alta", confianca_rota="baixa")
    res = calcular(benchmark(5, insuficiente=True), frete(5, baixa=True), r)
    saida = validar(res)
    assert saida["motivos"] == [
        s5.MOTIVO_RISCO_ALTO_CONFIANCA_BAIXA,
        "benchmark_dados_insuficientes",
        "frete_amostra_baixa",
    ]
    # Req 7.7: a classe do S4 não é rebaixada nem alterada pelo S5.
    assert r.agregado.classe == "alta"


def test_no_maximo_tres_motivos_com_o_risco_alto_no_topo() -> None:
    r = risco(0, insuficiente=True, classe="alta", confianca_rota="baixa")
    res = calcular(None, None, r)
    assert len(res.motivos) == 3
    assert res.motivos[0] == s5.MOTIVO_RISCO_ALTO_CONFIANCA_BAIXA
    validar(res)


def test_risco_alto_com_confianca_de_rota_alta_nao_gera_motivo() -> None:
    res = calcular(benchmark(), frete(), risco(classe="alta", confianca_rota="alta"))
    assert res.motivos == ()


def test_amostra_pequena_quando_so_o_n_limita() -> None:
    res = calcular(benchmark(5), frete(5), risco(5))
    assert res.confianca_agente == "baixa"
    assert res.dados_insuficientes is False
    assert res.motivos == (s5.MOTIVO_AMOSTRA_PEQUENA,)
    validar(res)


def test_confianca_media_sem_teto_nao_lista_motivo() -> None:
    res = calcular(benchmark(20), frete(20), risco(20))
    assert res.confianca_agente == "media"
    assert res.motivos == ()


# ---------------------------------------------------------------- Preco_Alvo e contrato


def test_preco_alvo_e_repassado_sem_alteracao() -> None:
    b = benchmark(100, preco_alvo="89.90")
    saida = validar(calcular(b, frete(), risco()))
    assert saida["preco_alvo"] == "89.90"
    assert saida["motivo_preco_alvo"] is None
    assert saida["base_preco_alvo"] == {"n": 100, "data_referencia": "2018-08-20"}


def test_preco_alvo_nulo_repassa_o_motivo_do_s2() -> None:
    b = benchmark(5, insuficiente=True, preco_alvo=None)
    saida = validar(calcular(b, frete(), risco()))
    assert saida["preco_alvo"] is None
    assert saida["motivo_preco_alvo"] == "dados_insuficientes"


def test_entradas_nao_sao_alteradas() -> None:
    b, f, r = benchmark(5, insuficiente=True), frete(5, baixa=True), risco(5, insuficiente=True)
    antes = (b.como_dict(), f.como_dict(), r.como_dict())
    calcular(b, f, r)
    assert (b.como_dict(), f.como_dict(), r.como_dict()) == antes


def test_saida_e_deterministica() -> None:
    b, f, r = benchmark(25), frete(25), risco(25)
    assert calcular(b, f, r) == calcular(b, f, r)
    assert calcular(b, f, r).como_dict() == calcular(b, f, r).como_dict()


def test_executar_e_equivalente_a_calcular_confianca() -> None:
    b, f, r = benchmark(25), frete(25, pesa=True), risco(25)
    direto = s5.executar(b, f, r, limiares=LIMIARES, data_referencia=REF)
    assert direto == calcular(b, f, r)


def test_data_referencia_divergente_e_rejeitada() -> None:
    outra = date(2018, 8, 19)
    with pytest.raises(ValueError, match="mesma Data_Referencia"):
        calcular(benchmark(data=outra), frete(), risco())
    with pytest.raises(ValueError, match="mesma Data_Referencia"):
        calcular(benchmark(), frete(data=outra), risco())
    with pytest.raises(ValueError, match="mesma Data_Referencia"):
        calcular(benchmark(), frete(), risco(data=outra))


def test_saida_sem_chave_fora_do_contrato() -> None:
    saida = calcular(benchmark(), frete(), risco()).como_dict()
    assert set(saida) == set(ESQUEMA["properties"])


def test_exemplo_do_contrato_e_reproduzido() -> None:
    exemplo = ESQUEMA["examples"][0]
    res = calcular(benchmark(340, preco_alvo="89.90"), frete(210, pesa=True), risco(210))
    assert res.como_dict() == {**exemplo, "base_preco_alvo": exemplo["base_preco_alvo"]}


def test_o_modulo_nao_usa_relogio_nem_llm_nem_sql() -> None:
    fonte = (RAIZ / "src/olist/agentes/amigao/s5_regras_confianca.py").read_text("utf-8")
    for proibido in ("datetime.now", "date.today", "import duckdb", "gateway_llm", "import time"):
        assert proibido not in fonte
