"""Properties 5 a 13 e 59: Amigão determinístico (S1 a S5). Tarefa 12.6.

Requisitos: 3.2, 3.5 a 3.11, 4.1 a 4.9, 5.2, 5.4 a 5.7, 6.2 a 6.4, 6.7 a 6.9, 7.1 a 7.6, 16.5, 26.2,
26.4, 26.6 e 26.9.

Os oráculos são independentes do código de produção: Python puro com ``Fraction`` e laços simples,
sem passar pelo SQL nem pelas funções de regra testadas. Os percentis usam ``referencia_python``
(tipo 7, ``Fraction``) do teste de exemplo do S2. O SQL do S2, S3 e S4 roda sobre um banco DuckDB
em memória com as visões reais do Amigão (``tests/geradores/amigao.py``), um banco por exemplo.
Tudo roda em Modo_Simulado, sem rede e com relógio injetado: nada lê a data atual.

Limites conhecidos:

- A Property 9 cita o M1 (Mercado, Req 16.5). O M1 ainda não existe neste ramo, então ela cobre S2 e
  S3 e o M1 entra na tarefa 18.x.
- O "contabilizados" da Property 12 (Req 6.9) é do Relatorio_Qualidade: o teste usa o
  ``VerificadorQualidade`` com os mesmos pedidos e confere as contagens.
- Dois defeitos do S1 achados aqui estão como ``xfail(strict=True)`` no fim do arquivo.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, example, given, settings
from hypothesis import strategies as st

from olist.agentes.amigao import s1_normalizador as s1
from olist.agentes.amigao import s2_benchmark_preco as s2
from olist.agentes.amigao import s3_estimador_frete as s3
from olist.agentes.amigao import s4_risco_logistico as s4
from olist.agentes.amigao import s5_regras_confianca as s5
from olist.dados.cache import CacheTTL
from olist.dados.carga_csv import COLUNAS_ESPERADAS
from olist.dados.qualidade import VerificadorQualidade
from olist.dados.repositorio import RepositorioDuckDB
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.heranca import resolver
from tests.agentes.test_amigao_s2_benchmark_preco import referencia_python
from tests.geradores.amigao import (
    CATEGORIA_FORA_DO_SCHEMA,
    CATEGORIA_SEM_PRODUTOS,
    CATEGORIAS,
    FATOR_CUBAGEM,
    LIMITES_FAIXA,
    UFS_ORIGEM,
    Cenario,
    PedidoGerado,
    cenarios,
    cents,
    fatores_de_cubagem,
    fim_janela,
    formularios,
    inicio_janela_dias,
    limiares_de_confianca,
    montar_conexao,
    precos_validos,
    trios_de_saidas,
    ufs_quaisquer,
    ufs_validas_variadas,
    um_ano_antes,
)
from tests.geradores.ufs import UFS
from tests.relogio import RelogioInjetado

RAIZ = Path(__file__).resolve().parents[2]

#: Suprime só o aviso de lentidão e de tamanho: cada exemplo monta um banco DuckDB em memória.
CONFIG = settings(
    max_examples=100,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)

# --------------------------------------------------------------------------- apoio


@contextmanager
def banco(pedidos: tuple[PedidoGerado, ...]) -> Iterator[RepositorioDuckDB]:
    con = montar_conexao(pedidos)
    try:
        yield RepositorioDuckDB("amigao", con)
    finally:
        con.close()


def arredondar_2(valor: Fraction) -> Decimal:
    """Duas casas, meio para cima (valores não negativos)."""
    return Decimal(math.floor(valor * 100 + Fraction(1, 2))).scaleb(-2)


def pedido(**mudancas: Any) -> PedidoGerado:
    base = PedidoGerado(
        categoria=CATEGORIAS[0],
        preco=Decimal("10.00"),
        frete=Decimal("5.00"),
        status="delivered",
        compra=datetime(2018, 8, 1, 12),
        entrega=datetime(2018, 8, 8, 12),
        estimada=datetime(2018, 8, 12),
        uf_origem="SP",
        uf_destino="RJ",
        itens=1,
        peso_g=500,
        altura_cm=20,
        largura_cm=20,
        comprimento_cm=30,
    )
    return replace(base, **mudancas)


def resolver_minimo(n: int, escolha: int) -> int:
    """``-1``, ``0`` e ``1`` ficam em torno de ``n`` (n-1, n, n+1); o resto é livre (1 a 11)."""
    if escolha <= 1:
        return max(1, n + escolha)
    return escolha - 1


escolhas_de_minimo = st.integers(min_value=-1, max_value=12)
categorias_consultadas = st.sampled_from(
    [*CATEGORIAS, CATEGORIAS[0], CATEGORIAS[0], CATEGORIA_SEM_PRODUTOS, CATEGORIA_FORA_DO_SCHEMA]
)
precos_pretendidos = st.one_of(
    st.integers(min_value=1, max_value=45).map(cents),
    st.integers(min_value=1, max_value=250_000).map(cents),
)


# --------------------------------------------------------------------------- oráculo do S2


def vendas_s2(pedidos: tuple[PedidoGerado, ...], categoria: str, ref: date) -> list[Decimal]:
    """Preços por item de pedidos ``delivered`` da categoria nos 90 dias anteriores (Req 4.1)."""
    ini, fim = inicio_janela_dias(ref), fim_janela(ref)
    return [
        p.preco
        for p in pedidos
        if p.categoria == categoria and p.status == "delivered" and ini <= p.compra < fim
        for _ in range(p.itens)
    ]


def categoria_existe(pedidos: tuple[PedidoGerado, ...], categoria: str) -> bool:
    return any(p.categoria == categoria for p in pedidos)


def quartis(precos: list[Decimal]) -> tuple[Fraction, Fraction, Fraction]:
    return (
        referencia_python(precos, Fraction(1, 4)),
        referencia_python(precos, Fraction(1, 2)),
        referencia_python(precos, Fraction(3, 4)),
    )


def posicao_esperada(preco: Decimal, p25: Fraction, p75: Fraction) -> str:
    if Fraction(preco) < p25:
        return "abaixo_da_faixa"
    if Fraction(preco) > p75:
        return "acima_da_faixa"
    return "dentro_da_faixa"


def precos_de_prova(p25: Fraction, p75: Fraction) -> set[Decimal]:
    """Preços em centavos colados nos quartis: o quartil, o centavo abaixo e o acima."""
    provas: set[Decimal] = set()
    for q in (p25, p75):
        base = math.floor(q * 100)
        provas.update(cents(base + d) for d in (-1, 0, 1, 2) if base + d > 0)
    return provas


def benchmark(
    repo: RepositorioDuckDB, c: Cenario, categoria: str, preco: Decimal, minimo: int
) -> s2.ResultadoBenchmark:
    return s2.benchmark_preco(
        repo, categoria=categoria, preco=preco, data_referencia=c.ref, amostra_minima=minimo
    )


# --------------------------------------------------------------------------- oráculo do S3


def amostra_s3(
    pedidos: tuple[PedidoGerado, ...],
    categoria: str,
    uf: str,
    ref: date,
    volume: float,
) -> list[Decimal]:
    """Fretes por item da UF de origem e da faixa de cubagem do ``volume`` (Req 5.1)."""
    ini, fim = inicio_janela_dias(ref), fim_janela(ref)
    faixa = sum(1 for x in LIMITES_FAIXA if Fraction(volume) >= Fraction(x))
    minimo = Fraction(LIMITES_FAIXA[faixa - 1]) if faixa > 0 else None
    maximo = Fraction(LIMITES_FAIXA[faixa]) if faixa < len(LIMITES_FAIXA) else None
    saida: list[Decimal] = []
    for p in pedidos:
        vol = p.volume()
        if (
            p.categoria != categoria
            or p.status != "delivered"
            or not ini <= p.compra < fim
            or p.uf_origem != uf
            or vol is None
            or (minimo is not None and vol < minimo)
            or (maximo is not None and vol >= maximo)
        ):
            continue
        saida.extend([p.frete] * p.itens)
    return saida


def fretes_da_categoria(
    pedidos: tuple[PedidoGerado, ...], categoria: str, ref: date
) -> list[Decimal]:
    ini, fim = inicio_janela_dias(ref), fim_janela(ref)
    return [
        p.frete
        for p in pedidos
        if p.categoria == categoria and p.status == "delivered" and ini <= p.compra < fim
        for _ in range(p.itens)
    ]


volumes = st.one_of(
    st.floats(min_value=0, max_value=40, allow_nan=False, allow_infinity=False),
    st.sampled_from([0.0, 0.25, 0.999999, 1.0, 1.000001, 2.0, 9.999999, 10.0, 10.5, 16.67]),
    st.just(None),
)


# =========================================================================== Property 5

#: Mapeamento mínimo: só "cama_mesa_banho" e "Cama, mesa, banho" têm Categoria_Canonica.
_MAPA = {"cama_mesa_banho": "cama_mesa_banho", "Cama, mesa, banho": "cama_mesa_banho"}


def mapear(categoria: str | None) -> str | None:
    return _MAPA.get(categoria or "")


def _preco_ruim(preco: float) -> bool:
    return not math.isfinite(preco) or preco <= 0


_BASE_VALIDA: dict[str, Any] = {
    "id_formulario": "f",
    "seller_id": "s",
    "categoria": "cama_mesa_banho",
    "preco": 10.0,
    "peso_g": 1,
    "altura_cm": 1,
    "largura_cm": 1,
    "comprimento_cm": 1,
    "uf_vendedor": "SP",
}


# Feature: olist-ai-agents-marketplace, Property 5: Validação do Normalizador
@CONFIG
@given(
    formulario=formularios(
        uf=st.one_of(ufs_quaisquer, st.from_regex(r"[A-Za-z]{2}", fullmatch=True))
    )
)
@example(formulario={**_BASE_VALIDA, "preco": 0})
@example(formulario={**_BASE_VALIDA, "preco": 0.01})
@example(formulario={**_BASE_VALIDA, "preco": -0.0})
@example(formulario={**_BASE_VALIDA, "uf_vendedor": "DF"})
@example(formulario={**_BASE_VALIDA, "uf_vendedor": "XX", "preco": -1})
@example(formulario={**_BASE_VALIDA, "altura_cm": None, "peso_g": -3, "largura_cm": float("nan")})
def test_property_5_validacao_do_normalizador(formulario: dict[str, Any]) -> None:
    foto = repr(formulario)
    r = s1.normalizar(formulario, fator_cubagem=FATOR_CUBAGEM, mapear=mapear)
    preco_ruim = _preco_ruim(formulario["preco"])
    uf_ruim = formulario["uf_vendedor"].strip().upper() not in UFS

    # Req 3.8: preço <= 0 → preco_nao_positivo. Req 3.9: UF fora das 27 → uf_invalida.
    assert (("preco", "preco_nao_positivo") in r.erros) == preco_ruim
    assert (("uf_vendedor", "uf_invalida") in r.erros) == uf_ruim
    if preco_ruim:
        assert r.motivo_invalido == "preco_nao_positivo"
    elif uf_ruim:
        assert r.motivo_invalido == "uf_invalida"
    else:
        assert r.motivo_invalido is None
    assert (r.status == "invalido") == (preco_ruim or uf_ruim)
    if r.status == "invalido":
        assert r.interrompe_cadeia
        assert r.volume_cm3 is None
        assert r.avisos == ()
    else:
        assert r.status in {"valido", "com_avisos", "categoria_nao_mapeada"}
        assert (r.status == "categoria_nao_mapeada") == (mapear(formulario["categoria"]) is None)

    # Req 3.10: os valores originais ficam intactos, com ou sem avisos.
    assert repr(formulario) == foto
    assert repr(dict(r.original)) == foto
    assert r.como_dict()["original"] == dict(r.original)

    # Req 3.9: cada uma das 27 UFs é aceita, e nenhum par de letras fora delas é.
    for uf in UFS:
        assert (
            s1.normalizar(
                {**_BASE_VALIDA, "uf_vendedor": uf}, fator_cubagem=1.0, mapear=mapear
            ).status
            == "valido"
        )
    aceitas = {
        a + b
        for a in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        for b in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        if s1.normalizar(
            {**_BASE_VALIDA, "uf_vendedor": a + b}, fator_cubagem=1.0, mapear=mapear
        ).status
        != "invalido"
    }
    assert aceitas == set(UFS)


# =========================================================================== Property 6


def _medida_ok(valor: Any) -> bool:
    return (
        isinstance(valor, int | float)
        and not isinstance(valor, bool)
        and math.isfinite(valor)
        and valor >= 0
    )


def _preco_esperado(preco: float) -> str:
    centavos = math.floor(Fraction(Decimal(repr(preco))) * 100 + Fraction(1, 2))
    return f"{centavos // 100}.{centavos % 100:02d}"


# Feature: olist-ai-agents-marketplace, Property 6: Padronização e cubagem
@CONFIG
@given(
    formulario=formularios(preco=precos_validos, uf=ufs_validas_variadas),
    fator=fatores_de_cubagem,
)
@example(
    formulario={
        **_BASE_VALIDA,
        "preco": 0.125,
        "altura_cm": 10,
        "largura_cm": 20,
        "comprimento_cm": 30,
    },
    fator=6000.0,
)
@example(formulario={**_BASE_VALIDA, "preco": 2.675}, fator=0)
@example(formulario={**_BASE_VALIDA, "preco": 1.005}, fator=None)
@example(formulario={**_BASE_VALIDA, "preco": 0.285, "peso_g": None}, fator=6000.0)
def test_property_6_padronizacao_e_cubagem(formulario: dict[str, Any], fator: float | None) -> None:
    r = s1.normalizar(formulario, fator_cubagem=fator, mapear=lambda _: "cama_mesa_banho")
    assert r.status in {"valido", "com_avisos"}

    # Req 3.5: preço em BRL com duas casas, meio para cima.
    assert r.preco_brl == _preco_esperado(formulario["preco"])
    assert re.fullmatch(r"\d+\.\d{2}", r.preco_brl or "")

    medidas = [formulario[c] for c in ("altura_cm", "largura_cm", "comprimento_cm")]
    faltam = not all(_medida_ok(m) for m in (formulario["peso_g"], *medidas))
    fator_ok = fator is not None and math.isfinite(fator) and fator > 0

    # Req 3.6: volume = altura * largura * comprimento / fator.
    if fator_ok and all(_medida_ok(m) for m in medidas):
        assert fator is not None
        exato = Fraction(medidas[0]) * Fraction(medidas[1]) * Fraction(medidas[2]) / Fraction(fator)
        assert r.volume_cm3 is not None
        assert math.isclose(r.volume_cm3, float(exato), rel_tol=1e-9, abs_tol=1e-12)
    else:
        assert r.volume_cm3 is None

    # Req 3.7: fator ausente ou zero → cubagem_indefinida; faltou medida → dimensao_ausente.
    assert ("cubagem_indefinida" in r.avisos) == (not fator_ok)
    assert ("dimensao_ausente" in r.avisos) == faltam
    assert set(r.avisos) == {
        a
        for a, ativo in (("cubagem_indefinida", not fator_ok), ("dimensao_ausente", faltam))
        if ativo
    }
    assert r.status == ("com_avisos" if r.avisos else "valido")

    # Peso e dimensões saem como foram informados (gramas e centímetros), ou nulos se inválidos.
    esperado = tuple(m if _medida_ok(m) else None for m in medidas)
    assert r.dimensoes_cm == esperado
    assert r.peso_g == (formulario["peso_g"] if _medida_ok(formulario["peso_g"]) else None)


# =========================================================================== Property 7


class _Mapeador:
    def __init__(self) -> None:
        self.chamadas = 0

    def __call__(self, categoria: str | None) -> str | None:
        self.chamadas += 1
        return mapear(categoria)


def _resumo_risco(r: s4.ResultadoRisco) -> dict[str, Any]:
    return {**r.como_dict(), "dados_insuficientes": r.dados_insuficientes, "motivo": r.motivo}


# Feature: olist-ai-agents-marketplace, Property 7: Idempotência e determinismo dos subagentes SQL e REGRA  # noqa: E501
@CONFIG
@given(
    usar_foco=st.booleans(),
    c=cenarios(max_pedidos=25),
    formulario=formularios(preco=precos_validos, uf=ufs_validas_variadas),
    outro_fator=fatores_de_cubagem,
    categoria=categorias_consultadas,
    uf=st.sampled_from([*UFS_ORIGEM, "BA"]),
    volume=volumes,
    preco=precos_pretendidos,
    minimo=st.integers(1, 6),
    trio=trios_de_saidas(),
    limites=limiares_de_confianca(),
)
def test_property_7_idempotencia_e_determinismo(
    usar_foco: bool,
    c: Cenario,
    formulario: dict[str, Any],
    outro_fator: float | None,
    categoria: str,
    uf: str,
    volume: float | None,
    preco: Decimal,
    minimo: int,
    trio: tuple[Any, ...],
    limites: tuple[int, int],
) -> None:
    if usar_foco:
        categoria = c.categoria
        uf = c.uf_origem
        volume = c.volume
    # S1 (Req 3.11): o mesmo id_formulario devolve o mesmo resultado, sem reprocessar.
    mapeador = _Mapeador()
    normalizador = s1.Normalizador(mapeador)
    primeiro = normalizador.executar(formulario, fator_cubagem=FATOR_CUBAGEM)
    chamadas = mapeador.chamadas
    segundo = normalizador.executar(dict(formulario), fator_cubagem=outro_fator)
    assert segundo is primeiro
    assert mapeador.chamadas == chamadas
    refeito = s1.normalizar(formulario, fator_cubagem=FATOR_CUBAGEM, mapear=mapear)
    assert refeito.como_dict() == primeiro.como_dict()

    # S2, S3 e S4 (Req 26.2, 26.9): duas execuções iguais, também sobre um banco refeito com os
    # pedidos em outra ordem. A Data_Referencia é argumento, e o relógio do cache não muda o valor.
    limiares_risco = s4.LimiaresRisco.de_configuracao(
        prob_atraso_media=0.05, prob_atraso_alta=0.15, rota_alta=8, rota_media=3
    )

    def rodar(repo: RepositorioDuckDB, cache_s3: CacheTTL | None, cache_s4: CacheTTL | None) -> Any:
        return (
            s2.benchmark_preco(
                repo,
                categoria=categoria,
                preco=preco,
                data_referencia=c.ref,
                amostra_minima=minimo,
            ),
            s3.estimar_frete(
                repo,
                categoria=categoria,
                uf_origem=uf,
                volume_cm3=volume,
                preco=preco,
                data_referencia=c.ref,
                amostra_minima=minimo,
                sinal_pesa_pct=Decimal(20),
                fator_cubagem=FATOR_CUBAGEM,
                limites_faixa_cubagem=LIMITES_FAIXA,
                cache=cache_s3,
            ),
            _resumo_risco(
                s4.avaliar_risco(
                    repo,
                    categoria=categoria,
                    uf_origem=uf,
                    data_referencia=c.ref,
                    limiares=limiares_risco,
                    cache=cache_s4,
                )
            ),
        )

    def caches(inicio: datetime) -> tuple[CacheTTL, CacheTTL]:
        relogio = RelogioInjetado(inicio)
        return (
            CacheTTL(ttl=timedelta(hours=24), relogio=relogio.agora),
            CacheTTL(ttl=timedelta(hours=12), relogio=relogio.agora),
        )

    with banco(c.pedidos) as repo:
        a = rodar(repo, None, None)
        b = rodar(repo, None, None)
        com_cache_cedo = rodar(repo, *caches(datetime(2018, 1, 1)))
        com_cache_tarde = rodar(repo, *caches(datetime(2031, 12, 31, 23, 59)))
    with banco(tuple(reversed(c.pedidos))) as repo_invertido:
        invertido = rodar(repo_invertido, None, None)
    assert a == b == com_cache_cedo == com_cache_tarde == invertido
    assert a[0].data_referencia == a[1].data_referencia == c.ref

    # S5 (Req 26.2): função pura das três entradas.
    ref, bench, frete, risco = trio
    lim = s5.LimiaresConfianca.de_configuracao(n_alta=limites[0], n_media=limites[1])
    r1 = s5.calcular_confianca(bench, frete, risco, limiares=lim, data_referencia=ref)
    r2 = s5.calcular_confianca(bench, frete, risco, limiares=lim, data_referencia=ref)
    assert r1 == r2
    assert r1.como_dict() == r2.como_dict()


def test_property_7_nada_le_a_data_atual() -> None:
    """Req 26.9: nem o SQL nem o Python de S1 a S5 consultam o relógio do sistema."""
    proibido = re.compile(
        r"current_date|current_timestamp|current_time\b|\bnow\s*\(|\btoday\s*\(|\bget_current|"
        r"\bdatetime\.now|\bdate\.today|\btime\.time\s*\(|\butcnow|\bimport\s+time\b",
        re.IGNORECASE,
    )
    pasta_py = RAIZ / "src/olist/agentes/amigao"
    pasta_sql = RAIZ / "src/olist/dados/sql"
    arquivos = [
        *(
            pasta_py / f"{m}.py"
            for m in (
                "s1_normalizador",
                "s2_benchmark_preco",
                "s3_estimador_frete",
                "s4_risco_logistico",
                "s5_regras_confianca",
            )
        ),
        *(
            pasta_sql / f"{n}.sql"
            for n in (
                "amigao_benchmark",
                "amigao_frete",
                "amigao_risco_logistico",
                "visoes_amigao",
                "rota_pedido",
            )
        ),
    ]
    for arquivo in arquivos:
        texto = arquivo.read_text(encoding="utf-8")
        # as linhas de comentário e docstrings citam "data atual" em prosa: só código e SQL contam
        codigo = "\n".join(
            linha for linha in texto.splitlines() if not linha.lstrip().startswith(("--", "#"))
        )
        achado = proibido.search(re.sub(r'""".*?"""', "", codigo, flags=re.DOTALL))
        assert achado is None, f"{arquivo.name}: {achado and achado.group(0)}"


# =========================================================================== Property 8


# Feature: olist-ai-agents-marketplace, Property 8: Estatísticas e posição do benchmark
@CONFIG
@given(
    usar_foco=st.booleans(),
    c=cenarios(),
    categoria=categorias_consultadas,
    preco=precos_pretendidos,
    escolha=escolhas_de_minimo,
)
@example(
    usar_foco=False,
    c=Cenario(
        date(2018, 8, 29),
        (
            *(
                pedido(preco=cents(p), compra=datetime(2018, 8, 29, 23, 59, 59) - timedelta(days=d))
                for p, d in [(1000, 0), (1001, 90), (1002, 91), (1003, 1), (1004, 89)]
            ),
            pedido(preco=cents(5000), status="canceled"),
            pedido(preco=cents(6000), compra=datetime(2018, 8, 30)),
        ),
    ),
    categoria=CATEGORIAS[0],
    preco=cents(1002),
    escolha=0,
)
def test_property_8_estatisticas_e_posicao_do_benchmark(
    usar_foco: bool, c: Cenario, categoria: str, preco: Decimal, escolha: int
) -> None:
    if usar_foco:
        categoria = c.categoria
    precos = vendas_s2(c.pedidos, categoria, c.ref)
    n = len(precos)
    minimo = resolver_minimo(n, escolha)
    with banco(c.pedidos) as repo:
        r = benchmark(repo, c, categoria, preco, minimo)
        # Req 4.4: a Data_Referencia e o n vão no resultado. O n só conta delivered na janela.
        assert r.n == n
        assert r.data_referencia == c.ref
        saida = r.como_dict()
        assert saida["data_referencia"] == c.ref.isoformat()
        assert saida["n"] == n
        if n < minimo:
            return  # abaixo da amostra mínima é a Property 9
        p25, p50, p75 = quartis(precos)
        # Req 4.1: p25 <= p50 <= p75, tipo 7.
        assert r.p25 <= r.p50 <= r.p75
        assert (r.p25, r.p50, r.p75) == (p25, p50, p75)
        assert min(precos) <= r.p25 and r.p75 <= max(precos)
        # Req 4.2: percentil do preço pretendido, de 0 a 100.
        ate = sum(1 for x in precos if x <= preco)
        assert r.percentil_preco == Decimal((20_000 * ate + n) // (2 * n)).scaleb(-2)
        assert r.percentil_preco is not None and 0 <= r.percentil_preco <= 100
        # Req 4.3: abaixo, dentro ou acima da faixa, com p25 e p75 inclusos em "dentro".
        assert r.posicao == posicao_esperada(preco, p25, p75)
        for prova in precos_de_prova(p25, p75):
            outro = benchmark(repo, c, categoria, prova, minimo)
            assert outro.posicao == posicao_esperada(prova, p25, p75), (prova, p25, p75)


# =========================================================================== Property 9


# Feature: olist-ai-agents-marketplace, Property 9: Dados insuficientes não classificam
@CONFIG
@given(
    usar_foco=st.booleans(),
    c=cenarios(),
    categoria=categorias_consultadas,
    uf=st.sampled_from(UFS_ORIGEM),
    volume=volumes,
    preco=precos_pretendidos,
    escolha_s2=escolhas_de_minimo,
    escolha_s3=escolhas_de_minimo,
)
def test_property_9_dados_insuficientes_nao_classificam(
    usar_foco: bool,
    c: Cenario,
    categoria: str,
    uf: str,
    volume: float | None,
    preco: Decimal,
    escolha_s2: int,
    escolha_s3: int,
) -> None:
    if usar_foco:
        categoria = c.categoria
        uf = c.uf_origem
        volume = c.volume
    precos = vendas_s2(c.pedidos, categoria, c.ref)
    minimo_s2 = resolver_minimo(len(precos), escolha_s2)
    fretes = amostra_s3(c.pedidos, categoria, uf, c.ref, volume) if volume is not None else []
    minimo_s3 = resolver_minimo(len(fretes), escolha_s3)
    with banco(c.pedidos) as repo:
        b = benchmark(repo, c, categoria, preco, minimo_s2)
        f = s3.estimar_frete(
            repo,
            categoria=categoria,
            uf_origem=uf,
            volume_cm3=volume,
            preco=preco,
            data_referencia=c.ref,
            amostra_minima=minimo_s3,
            sinal_pesa_pct=Decimal(20),
            fator_cubagem=FATOR_CUBAGEM,
            limites_faixa_cubagem=LIMITES_FAIXA,
        )

    # S2 (Req 4.5, 26.4): n < mínimo marca dados_insuficientes e não classifica nem estima.
    assert b.dados_insuficientes == (len(precos) < minimo_s2)
    if b.dados_insuficientes:
        assert b.posicao is None
        assert b.percentil_preco is None
        assert b.preco_alvo is None
        assert b.motivo is not None
        assert (b.p25, b.p50, b.p75) == (0, 0, 0)
        assert b.n == len(precos) or not categoria_existe(c.pedidos, categoria)
    else:
        assert b.posicao is not None
        assert b.motivo is None

    # S3 (Req 5.5): n < mínimo marca amostra_baixa e não estima. Sem volume, nem consulta a faixa.
    if volume is None:
        assert f.amostra_baixa and f.motivo == "faixa_indefinida" and f.n == 0
    else:
        assert f.amostra_baixa == (len(fretes) < minimo_s3)
    if f.amostra_baixa:
        assert not f.sinal_pesa
        assert (f.frete_medio, f.frete_p75, f.frete_sobre_preco_pct) == (0, 0, 0)
        assert f.desvio_mediana_categoria == 0
        if volume is not None:
            assert f.n == len(fretes)
    else:
        assert f.motivo is None
        assert f.n == len(fretes)
        # os fretes são Decimal: Fraction(Decimal, int) não existe, então converte a soma antes
        medio = arredondar_2(Fraction(sum(fretes, Decimal(0))) / len(fretes))
        assert f.frete_medio == medio
        assert f.frete_p75 == arredondar_2(referencia_python(fretes, Fraction(3, 4)))
        mediana = referencia_python(
            fretes_da_categoria(c.pedidos, categoria, c.ref), Fraction(1, 2)
        )
        assert f.desvio_mediana_categoria == medio - arredondar_2(mediana)


# =========================================================================== Property 10


def _pct_esperado(frete: Decimal, preco: Decimal) -> tuple[Decimal, Fraction]:
    exato = Fraction(frete) / Fraction(preco) * 100
    return arredondar_2(exato), exato


_fretes_medios = st.integers(min_value=0, max_value=200_000)
#: Preço e frete em centavos; a segunda forma amarra o preço ao frete para o percentual cair em 20%.
_pares_frete_preco = st.one_of(
    st.tuples(_fretes_medios, st.integers(min_value=1, max_value=400_000)),
    _fretes_medios.flatmap(
        lambda f: st.tuples(
            st.just(f), st.integers(min_value=-2, max_value=2).map(lambda d: max(1, 5 * f + d))
        )
    ),
    st.tuples(st.integers(0, 40), st.integers(1, 200)),
)


class _FonteDeUmaLinha:
    """Fonte que devolve as estatísticas fixas de uma amostra de ``n`` fretes iguais."""

    def __init__(self, n: int, frete: Decimal) -> None:
        self._linha = {
            "categoria_existe": True,
            "n": n,
            "soma_frete": frete * n,
            "frete_p75": frete,
            "mediana_categoria": frete,
        }

    def ler(self, *a: Any, **k: Any) -> list[dict[str, Any]]:
        raise AssertionError("o S3 só consulta")

    def consultar(self, nome: str, parametros: Mapping[str, object]) -> list[dict[str, Any]]:
        return [dict(self._linha)]


# Feature: olist-ai-agents-marketplace, Property 10: Peso do frete sobre o preço
@CONFIG
@given(
    par=_pares_frete_preco, n=st.integers(1, 5), limiar=st.one_of(st.just(20), st.integers(0, 60))
)
@example(
    par=(2001, 10004), n=1, limiar=20
)  # exato 20,0019...: o sinal vale e o percentual sai 20,00
@example(par=(2000, 10000), n=2, limiar=20)  # exatamente 20%: não pesa
@example(par=(2001, 10000), n=3, limiar=20)
@example(par=(0, 0), n=1, limiar=20)
def test_property_10_peso_do_frete_sobre_o_preco(par: tuple[int, int], n: int, limiar: int) -> None:
    frete, preco = cents(par[0]), cents(par[1])
    pct, pesa = s3.peso_do_frete(frete, preco, Decimal(limiar))
    if preco == 0:
        # Req 5.6: preço zero dá 0 e sinal_pesa falso.
        assert (pct, pesa) == (0, False)
    else:
        esperado, exato = _pct_esperado(frete, preco)
        # Req 5.2: frete_medio / preço * 100. Req 5.4: pesa só acima do limiar (20 no padrão).
        assert pct == esperado
        assert pesa == (exato > limiar)
        if limiar == 20:
            assert pesa == (frete * 100 > preco * 20)

    # Mesma conta ponta a ponta no S3: a média vem do SQL (soma / n).
    est = s3.estimar_frete(
        _FonteDeUmaLinha(n, frete),
        categoria="beleza_saude",
        uf_origem="SP",
        volume_cm3=2.0,
        preco=preco,
        data_referencia=date(2018, 8, 29),
        amostra_minima=n,
        sinal_pesa_pct=Decimal(limiar),
        fator_cubagem=FATOR_CUBAGEM,
        limites_faixa_cubagem=LIMITES_FAIXA,
    )
    assert not est.amostra_baixa
    assert est.frete_medio == frete
    assert (est.frete_sobre_preco_pct, est.sinal_pesa) == (pct, pesa)


# =========================================================================== Property 11


class _FonteContada:
    """Devolve linhas que mudam a cada consulta: recalcular fica visível no resultado."""

    def __init__(self, montar: Callable[[int], list[dict[str, Any]]]) -> None:
        self.consultas = 0
        self._montar = montar

    def ler(self, *a: Any, **k: Any) -> list[dict[str, Any]]:
        raise AssertionError("só consulta")

    def consultar(self, nome: str, parametros: Mapping[str, object]) -> list[dict[str, Any]]:
        self.consultas += 1
        return self._montar(self.consultas)


def _linha_frete(i: int) -> list[dict[str, Any]]:
    return [
        {
            "categoria_existe": True,
            "n": i,
            "soma_frete": Decimal(10 * i),
            "frete_p75": Decimal(10),
            "mediana_categoria": Decimal(10),
        }
    ]


def _linha_risco(i: int) -> list[dict[str, Any]]:
    return [
        {
            "uf_destino": "SP",
            "n": i,
            "atrasados": 0,
            "prazo_medio_dias": 5.0,
            "pedidos_categoria": 1,
        }
    ]


_TTL_FRETE = 24 * 3600
_TTL_RISCO = 12 * 3600
_saltos = st.one_of(
    st.sampled_from(
        [
            0,
            1,
            _TTL_RISCO - 1,
            _TTL_RISCO,
            _TTL_RISCO + 1,
            _TTL_FRETE - 1,
            _TTL_FRETE,
            _TTL_FRETE + 1,
        ]
    ),
    st.integers(min_value=0, max_value=3 * _TTL_FRETE),
)
_operacoes = st.lists(
    st.tuples(
        _saltos,
        st.sampled_from(["beleza_saude", "esporte_lazer"]),
        st.sampled_from(["SP", "RJ"]),
        st.sampled_from([0.5, 0.9, 5.0]),  # 0,5 e 0,9 são a mesma faixa de cubagem
        st.sampled_from([date(2018, 8, 29), date(2018, 8, 30)]),
    ),
    min_size=1,
    max_size=12,
)


# Feature: olist-ai-agents-marketplace, Property 11: Cache respeita o TTL
@CONFIG
@given(operacoes=_operacoes)
def test_property_11_cache_respeita_o_ttl(
    operacoes: list[tuple[int, str, str, float, date]],
) -> None:
    assert s3.TTL_CACHE_HORAS == 24  # Req 5.7
    assert s4.TTL_CACHE_HORAS == 12  # Req 6.7
    relogio = RelogioInjetado(datetime(2018, 8, 29, 8, 0))
    cache_frete = CacheTTL(ttl=timedelta(hours=24), relogio=relogio.agora)
    cache_risco = CacheTTL(ttl=timedelta(hours=12), relogio=relogio.agora)
    fonte_frete, fonte_risco = _FonteContada(_linha_frete), _FonteContada(_linha_risco)
    limiares = s4.LimiaresRisco.de_configuracao(
        prob_atraso_media=0.05, prob_atraso_alta=0.15, rota_alta=200, rota_media=30
    )
    # Modelo: chave → (instante da gravação, identificador do valor). Quem manda é o relógio.
    guardado_frete: dict[Any, tuple[datetime, int]] = {}
    guardado_risco: dict[Any, tuple[datetime, int]] = {}
    for salto, categoria, uf, volume, ref in operacoes:
        agora = relogio.avancar(seconds=salto)
        faixa = sum(1 for x in LIMITES_FAIXA if volume >= x)
        for fonte, guardado, ttl, chave in (
            (fonte_frete, guardado_frete, timedelta(hours=24), (categoria, uf, faixa, ref)),
            (fonte_risco, guardado_risco, timedelta(hours=12), (categoria, uf, ref)),
        ):
            antes = fonte.consultas
            vale = chave in guardado and agora - guardado[chave][0] < ttl
            if not vale:
                guardado[chave] = (agora, antes + 1)
            esperado = guardado[chave][1]
            if fonte is fonte_frete:
                obtido = s3.estimar_frete(
                    fonte,
                    categoria=categoria,
                    uf_origem=uf,
                    volume_cm3=volume,
                    preco=Decimal(100),
                    data_referencia=ref,
                    amostra_minima=1,
                    sinal_pesa_pct=Decimal(20),
                    fator_cubagem=FATOR_CUBAGEM,
                    limites_faixa_cubagem=LIMITES_FAIXA,
                    cache=cache_frete,
                ).n
            else:
                obtido = s4.avaliar_risco(
                    fonte,
                    categoria=categoria,
                    uf_origem=uf,
                    data_referencia=ref,
                    limiares=limiares,
                    cache=cache_risco,
                ).agregado.n
            # Req 5.7 e 6.7: dentro do TTL, o valor guardado e nenhuma consulta nova; depois dele,
            # recalcula (o valor novo vem da consulta de número antes + 1).
            assert obtido == esperado
            assert fonte.consultas == antes + (0 if vale else 1)


# =========================================================================== Property 12


def esperado_rotas(
    pedidos: tuple[PedidoGerado, ...], ref: date, uf_origem: str, categoria: str
) -> tuple[dict[str, list[tuple[bool, float]]], dict[str, int]]:
    """(atraso, prazo) por pedido da rota, e pedidos distintos da categoria por UF de destino."""
    ini = datetime.combine(um_ano_antes(ref), time.min)
    fim = fim_janela(ref)
    rotas: dict[str, list[tuple[bool, float]]] = {}
    pesos: dict[str, int] = {}
    for p in pedidos:
        if p.entrega is None or p.estimada is None:  # Req 6.9: datas nulas ficam de fora
            continue
        if p.entrega < p.compra or not ini <= p.compra < fim:  # inconsistente (27.8) ou fora
            continue
        atrasado = (p.entrega.date() - p.estimada.date()).days >= 1  # Req 6.2: dias_diff >= 1
        prazo = (p.entrega - p.compra).total_seconds() / 86_400
        if p.uf_origem == uf_origem:
            rotas.setdefault(p.uf_destino, []).append((atrasado, prazo))
        if p.categoria == categoria:
            pesos[p.uf_destino] = pesos.get(p.uf_destino, 0) + 1
    return rotas, pesos


def classe_esperada(prob: Fraction, media: Fraction, alta: Fraction) -> str:
    return "baixa" if prob <= media else ("media" if prob <= alta else "alta")


def confianca_esperada(n: int, rota_alta: int, rota_media: int) -> str:
    return "alta" if n >= rota_alta else ("media" if n >= rota_media else "baixa")


_PROBS = [0.05, 0.1, 0.15, 0.2, 0.25, 0.5, 0.9]


@st.composite
def _limiares_s4(draw: st.DrawFn) -> dict[str, Any]:
    media = draw(st.integers(0, len(_PROBS) - 2))
    alta = draw(st.integers(media + 1, len(_PROBS) - 1))
    rota_media = draw(st.integers(1, 6))
    return {
        "prob_atraso_media": _PROBS[media],
        "prob_atraso_alta": _PROBS[alta],
        "rota_media": rota_media,
        "rota_alta": draw(st.integers(rota_media, 12)),
    }


@st.composite
def _bordas(draw: st.DrawFn) -> tuple[int, int]:
    """(n, atrasados) colados nos limiares de 5% e 15% e nos de 30 e 200 observações."""
    n = draw(
        st.one_of(
            st.integers(1, 400),
            st.sampled_from([1, 20, 29, 30, 31, 40, 60, 100, 199, 200, 201, 400]),
        )
    )
    candidatos = {0, 1, n}
    for fracao in (Fraction(1, 20), Fraction(3, 20)):
        base = math.floor(n * fracao)
        candidatos.update({base - 1, base, base + 1, base + 2})
    return n, draw(st.sampled_from(sorted(c for c in candidatos if 0 <= c <= n)))


def _linha_de_pedido(p: PedidoGerado, i: int) -> tuple[object, ...]:
    valores = {
        "order_id": f"o{i}",
        "order_purchase_timestamp": p.compra,
        "order_delivered_customer_date": p.entrega,
        "order_estimated_delivery_date": p.estimada,
    }
    return tuple(valores.get(coluna) for coluna in COLUNAS_ESPERADAS["orders"])


# Feature: olist-ai-agents-marketplace, Property 12: Classificação de risco logístico
@CONFIG
@given(
    usar_foco=st.booleans(),
    c=cenarios(),
    categoria=categorias_consultadas,
    uf=st.sampled_from([*UFS_ORIGEM, "BA"]),
    limiares=_limiares_s4(),
    bordas=st.lists(_bordas(), min_size=1, max_size=10),
)
@example(
    usar_foco=False,
    c=Cenario(
        date(2020, 2, 29),
        (
            # 12 meses antes de 29/02/2020 é 28/02/2019: a compra de 28/02 entra, a de 27/02 não
            pedido(
                compra=datetime(2019, 2, 28),
                entrega=datetime(2019, 3, 3),
                estimada=datetime(2019, 3, 2),
            ),
            pedido(
                compra=datetime(2019, 2, 27, 23, 59, 59),
                entrega=datetime(2019, 3, 3),
                estimada=datetime(2019, 3, 2),
            ),
            # 23:59:59 no dia previsto não é atraso; 00:00:00 do dia seguinte é
            pedido(
                compra=datetime(2019, 6, 1),
                entrega=datetime(2019, 6, 10, 23, 59, 59),
                estimada=datetime(2019, 6, 10),
            ),
            pedido(
                compra=datetime(2019, 6, 1),
                entrega=datetime(2019, 6, 11),
                estimada=datetime(2019, 6, 10),
            ),
        ),
    ),
    categoria=CATEGORIAS[0],
    uf="SP",
    limiares={"prob_atraso_media": 0.05, "prob_atraso_alta": 0.5, "rota_media": 1, "rota_alta": 2},
    bordas=[(20, 1), (20, 3), (20, 4), (29, 29), (30, 0), (199, 10), (200, 30)],
)
def test_property_12_classificacao_de_risco_logistico(
    usar_foco: bool,
    c: Cenario,
    categoria: str,
    uf: str,
    limiares: dict[str, Any],
    bordas: list[tuple[int, int]],
) -> None:
    if usar_foco:
        categoria = c.categoria
        uf = c.uf_origem
    lim = s4.LimiaresRisco.de_configuracao(**limiares)
    media, alta = (
        Fraction(str(limiares["prob_atraso_media"])),
        Fraction(str(limiares["prob_atraso_alta"])),
    )
    rotas, pesos = esperado_rotas(c.pedidos, c.ref, uf, categoria)
    with banco(c.pedidos) as repo:
        r = s4.avaliar_risco(
            repo, categoria=categoria, uf_origem=uf, data_referencia=c.ref, limiares=lim
        )
        # Req 6.8, 6.9: pedidos com data nula ou inconsistentes não entram em nenhuma rota.
        total_sql = sum(
            sum(x.n for x in s4.avaliar_risco(
                repo, categoria=categoria, uf_origem=o, data_referencia=c.ref, limiares=lim
            ).rotas)
            for o in UFS_ORIGEM
        )  # fmt: skip
    ini, fim = datetime.combine(um_ano_antes(c.ref), time.min), fim_janela(c.ref)
    validos = [
        p
        for p in c.pedidos
        if p.entrega is not None
        and p.estimada is not None
        and p.entrega >= p.compra
        and ini <= p.compra < fim
    ]
    assert total_sql == len(validos)

    # ... e são contabilizados no Relatorio_Qualidade (Req 6.9).
    verificador = VerificadorQualidade()
    verificador.observar("orders", [_linha_de_pedido(p, i) for i, p in enumerate(c.pedidos)])
    q = verificador.resultado()
    assert q.pedidos_sem_entrega == sum(p.entrega is None for p in c.pedidos)
    assert q.pedidos_sem_estimativa == sum(p.estimada is None for p in c.pedidos)
    assert q.pedidos_excluidos_do_risco == sum(
        p.entrega is None or p.estimada is None for p in c.pedidos
    )

    # Rotas: uma por UF de destino, só com pedidos da UF de origem.
    assert [x.uf_destino for x in r.rotas] == list(s4.UFS_DESTINO)
    for rota in r.rotas:
        dados = rotas.get(rota.uf_destino, [])
        assert rota.n == len(dados)
        if not dados:
            assert (rota.prob_atraso, rota.classe, rota.confianca_rota) == (0, "baixa", "baixa")
            assert rota.aviso == "rota_sem_dados"
            continue
        atrasados = sum(1 for a, _ in dados if a)
        prob = Fraction(atrasados, len(dados))
        # Req 6.2: atraso só com entrega >= 1 dia depois da estimativa.
        assert rota.prob_atraso == prob
        # Req 6.3: classe pelos limiares. Req 6.4: confiança da rota pelo n.
        assert rota.classe == classe_esperada(prob, media, alta)
        assert rota.confianca_rota == confianca_esperada(
            len(dados), limiares["rota_alta"], limiares["rota_media"]
        )
        assert (rota.aviso == "amostra_baixa") == (rota.confianca_rota == "baixa")
        medio = sum(p for _, p in dados) / len(dados)
        assert abs(rota.prazo_medio_dias - medio) <= 0.05 + 1e-9

    # Agregado ponderado pelos pedidos da categoria por destino (R-01), não a média simples.
    entram = [(uf_d, d) for uf_d, d in rotas.items() if d and pesos.get(uf_d, 0) > 0]
    if entram:
        total = sum(pesos[u] for u, _ in entram)
        ponderada = (
            sum(
                (pesos[u] * Fraction(sum(1 for a, _ in d if a), len(d)) for u, d in entram),
                Fraction(0),
            )
            / total
        )
        n_agregado = sum(len(d) for _, d in entram)
        assert r.agregado.prob_atraso_ponderada == ponderada
        assert r.agregado.classe == classe_esperada(ponderada, media, alta)
        assert r.agregado.n == n_agregado
        assert r.agregado.confianca_rota == confianca_esperada(
            n_agregado, limiares["rota_alta"], limiares["rota_media"]
        )
    else:
        assert (r.agregado.prob_atraso_ponderada, r.agregado.n) == (0, 0)
        assert r.agregado.classe == "baixa" and r.agregado.confianca_rota == "baixa"
    assert r.dados_insuficientes == (r.agregado.confianca_rota == "baixa")
    assert r.destinos_alto_risco == tuple(
        x.uf_destino for x in r.rotas if x.classe == "alta" and x.confianca_rota != "baixa"
    )

    # Limiares da spec (5%, 15%, 30 e 200) colados nas bordas, com contagens exatas.
    spec = s4.LimiaresRisco.de_configuracao(
        prob_atraso_media=0.05, prob_atraso_alta=0.15, rota_alta=200, rota_media=30
    )
    for n, atrasados in bordas:
        est = s4.EstatisticasRota("SP", n, atrasados, 3.0, 1)
        rota = s4.montar_rota(est, "SP", spec)
        assert rota.classe == (
            "baixa" if atrasados * 20 <= n else ("media" if atrasados * 20 <= 3 * n else "alta")
        )
        assert rota.confianca_rota == ("alta" if n >= 200 else ("media" if n >= 30 else "baixa"))
        agregado = s4.calcular_risco(
            [est], uf_origem="RJ", limiares=spec, data_referencia=c.ref
        ).agregado
        assert agregado.classe == rota.classe
        assert agregado.confianca_rota == rota.confianca_rota


def test_property_12_limiares_da_configuracao_sao_os_da_spec() -> None:
    """Req 6.3 e 6.4: o padrão entregue (5%, 15%, 30 e 200) é o da spec."""
    valores = resolver(carregar_conjunto(), "amigao").valores
    assert valores["risco"]["prob_atraso_media"] == 0.05
    assert valores["risco"]["prob_atraso_alta"] == 0.15
    assert valores["confianca"]["rota_media"] == 30
    assert valores["confianca"]["rota_alta"] == 200


# =========================================================================== Property 13

_MOTIVOS_CONHECIDOS = {
    "risco_alto_confianca_rota_baixa",
    "benchmark_ausente",
    "frete_ausente",
    "risco_ausente",
    "benchmark_dados_insuficientes",
    "frete_amostra_baixa",
    "risco_dados_insuficientes",
    "amostra_pequena",
}
_ORDEM_NIVEL = ("baixa", "media", "alta")
_INSUF_BENCH = "benchmark_dados_insuficientes"


# Feature: olist-ai-agents-marketplace, Property 13: Consolidação de confiança
@CONFIG
@given(trio=trios_de_saidas(), limites=limiares_de_confianca())
def test_property_13_consolidacao_de_confianca(
    trio: tuple[Any, Any, Any, Any], limites: tuple[int, int]
) -> None:
    ref, bench, frete, risco = trio
    n_alta, n_media = limites
    r = s5.calcular_confianca(
        bench,
        frete,
        risco,
        limiares=s5.LimiaresConfianca.de_configuracao(n_alta=n_alta, n_media=n_media),
        data_referencia=ref,
    )

    # Req 7.1: n_min é o menor n; entrada ausente conta zero.
    ns = (
        0 if bench is None else bench.n,
        0 if frete is None else frete.n,
        0 if risco is None else risco.agregado.n,
    )
    assert r.n_min == min(ns)

    # Req 7.2 e 7.3: confiança por n_min (30 e 10 no padrão) e tetos por entrada com poucos dados.
    por_n = "alta" if r.n_min >= n_alta else ("media" if r.n_min >= n_media else "baixa")
    assert r.confianca_por_n == por_n
    insuficientes = {
        "benchmark": None if bench is None else bench.dados_insuficientes,
        "frete": None if frete is None else frete.amostra_baixa,
        "risco": None if risco is None else risco.dados_insuficientes,
    }
    tetos = [
        "baixa" if estado is None else "media"
        for estado in insuficientes.values()
        if estado is not False
    ]
    esperada = min([por_n, *tetos], key=_ORDEM_NIVEL.index)
    assert r.confianca_agente == esperada
    assert _ORDEM_NIVEL.index(r.confianca_agente) <= _ORDEM_NIVEL.index(por_n)
    # Req 7.3: dados_insuficientes se qualquer subagente indicar (ou faltar).
    assert r.dados_insuficientes == any(estado is not False for estado in insuficientes.values())

    # Req 7.4 e 7.5: limites ativos refletem a posição e o sinal_pesa.
    posicao = None if bench is None else bench.posicao
    assert r.fora_faixa == (posicao in {"abaixo_da_faixa", "acima_da_faixa"})
    assert r.sinal_pesa == (frete is not None and frete.sinal_pesa)
    assert r.limites_ativos == {"fora_faixa": r.fora_faixa, "sinal_pesa": r.sinal_pesa}

    # Req 7.6 e 7.7: no máximo 3 motivos, sem repetição, e o risco alto com rota pouco confiável
    # aparece primeiro (a classe não é rebaixada: o S5 nem a devolve).
    assert len(r.motivos) <= 3
    assert len(set(r.motivos)) == len(r.motivos)
    assert set(r.motivos) <= _MOTIVOS_CONHECIDOS
    risco_alto_incerto = (
        risco is not None
        and risco.agregado.classe == "alta"
        and risco.agregado.confianca_rota == "baixa"
    )
    assert ("risco_alto_confianca_rota_baixa" in r.motivos) == risco_alto_incerto
    if risco_alto_incerto:
        assert r.motivos[0] == "risco_alto_confianca_rota_baixa"
    if r.dados_insuficientes or por_n == "baixa":
        assert r.motivos
    if r.dados_insuficientes:
        causas = [
            motivo
            for origem, estado, ausente, pouco in (
                ("benchmark", insuficientes["benchmark"], "benchmark_ausente", _INSUF_BENCH),
                ("frete", insuficientes["frete"], "frete_ausente", "frete_amostra_baixa"),
                ("risco", insuficientes["risco"], "risco_ausente", "risco_dados_insuficientes"),
            )
            if estado is not False
            for motivo in [ausente if estado is None else pouco]
        ]  # fmt: skip
        if len(r.motivos) < 3:
            assert set(causas) <= set(r.motivos)
        else:
            assert set(r.motivos) & set(causas)

    # O S5 só repassa o Preco_Alvo, a mesma Data_Referencia e o n do S2.
    assert r.preco_alvo == (None if bench is None else bench.preco_alvo)
    assert r.data_referencia == ref
    assert r.base_n == ns[0]


# =========================================================================== Property 59


def preco_alvo_esperado(precos: list[Decimal]) -> Decimal:
    """``round(p50, 2)`` do p50 de referência, meio para cima."""
    return arredondar_2(referencia_python(precos, Fraction(1, 2)))


# Feature: olist-ai-agents-marketplace, Property 59: Cálculo do Preco_Alvo
@CONFIG
@given(
    usar_foco=st.booleans(),
    c=cenarios(),
    categoria=categorias_consultadas,
    preco=precos_pretendidos,
    escolha=escolhas_de_minimo,
)
@example(  # p50 = 10,005: round(p50, 2) = 10,01, e o arredondamento para o par daria 10,00
    usar_foco=False,
    c=Cenario(date(2018, 8, 29), (pedido(preco=Decimal("10.00")), pedido(preco=Decimal("10.01")))),
    categoria=CATEGORIAS[0],
    preco=Decimal("10.00"),
    escolha=0,
)
@example(  # p50 = 0,285 com n par: meio para cima dá 0,29
    usar_foco=False,
    c=Cenario(date(2018, 8, 29), (pedido(preco=Decimal("0.28")), pedido(preco=Decimal("0.29")))),
    categoria=CATEGORIAS[0],
    preco=Decimal("0.28"),
    escolha=0,
)
@example(  # só dados de fora da janela e de outro status: sem vendas
    usar_foco=False,
    c=Cenario(
        date(2018, 8, 29),
        (pedido(compra=datetime(2018, 5, 1)), pedido(status="canceled")),
    ),
    categoria=CATEGORIAS[0],
    preco=Decimal("10.00"),
    escolha=0,
)
def test_property_59_calculo_do_preco_alvo(
    usar_foco: bool, c: Cenario, categoria: str, preco: Decimal, escolha: int
) -> None:
    if usar_foco:
        categoria = c.categoria
    precos = vendas_s2(c.pedidos, categoria, c.ref)
    minimo = resolver_minimo(len(precos), escolha)
    with banco(c.pedidos) as repo:
        r = benchmark(repo, c, categoria, preco, minimo)
    saida = r.como_dict()

    # base_preco_alvo traz o mesmo n e a mesma Data_Referencia do resultado, em todos os casos.
    assert saida["base_preco_alvo"] == {"n": r.n, "data_referencia": c.ref.isoformat()}
    assert r.data_referencia == c.ref

    if not categoria_existe(c.pedidos, categoria):
        # Req 4.6 e 4.8: categoria fora do schema não tem Preco_Alvo, e diz por quê.
        assert r.dados_insuficientes
        assert r.preco_alvo is None and saida["preco_alvo"] is None
        assert r.motivo_preco_alvo == "categoria_ausente"
        assert r.n == 0
    elif len(precos) < minimo:
        # Req 4.8: dados insuficientes (ou sem vendas) → Preco_Alvo nulo com motivo.
        assert r.dados_insuficientes
        assert r.preco_alvo is None and saida["preco_alvo"] is None
        assert r.motivo_preco_alvo == ("sem_vendas" if not precos else "dados_insuficientes")
        assert r.n == len(precos)
    else:
        # Req 4.7 e 4.9: preco_alvo = round(p50, 2), do mesmo p50 do resultado.
        assert not r.dados_insuficientes
        assert r.motivo_preco_alvo is None
        esperado = preco_alvo_esperado(precos)
        assert r.preco_alvo == esperado
        assert saida["preco_alvo"] == format(esperado, "f")
        assert re.fullmatch(r"\d+\.\d{2}", saida["preco_alvo"])
        assert r.p50 == referencia_python(precos, Fraction(1, 2))
        assert arredondar_2(Fraction(r.p50)) == r.preco_alvo
        assert r.n == len(precos)


# =========================================================================== defeitos do S1


@pytest.mark.xfail(
    strict=True,
    raises=InvalidOperation,
    reason=(
        "s1_normalizador.py:_formatar_preco (linha ~151): Decimal(repr(1e30)).quantize(0.01) "
        "estoura a precisão do contexto (28 dígitos) e levanta decimal.InvalidOperation. Preço "
        "muito grande vira erro não tratado em vez de status invalido. Corrigir: dev-backend."
    ),
)
@pytest.mark.parametrize("preco", [1e30, 1e300])
def test_defeito_s1_preco_enorme_nao_deve_estourar(preco: float) -> None:
    r = s1.normalizar({**_BASE_VALIDA, "preco": preco}, fator_cubagem=FATOR_CUBAGEM, mapear=mapear)
    assert r.status in {"valido", "com_avisos", "invalido", "categoria_nao_mapeada"}


@pytest.mark.xfail(
    strict=True,
    reason=(
        "s1_normalizador.py:normalizar (linha ~180): preço positivo que arredonda para 0,00 "
        "(0,004) sai valido com preco_brl '0.00', e o S2 e o S3 recusam esse preço com "
        "ValueError('preco deve ser positivo'). Corrigir: dev-backend (decidir com o "
        "product-owner se é invalido/preco_nao_positivo)."
    ),
)
@pytest.mark.parametrize("preco", [0.004, 0.0049, 5e-324])
def test_defeito_s1_preco_que_arredonda_para_zero_nao_pode_seguir_como_valido(preco: float) -> None:
    r = s1.normalizar({**_BASE_VALIDA, "preco": preco}, fator_cubagem=FATOR_CUBAGEM, mapear=mapear)
    if r.status in {"valido", "com_avisos"}:
        assert r.preco_brl is not None and Decimal(r.preco_brl) > 0
