"""Testes de exemplo do Amigão S3 Estimador_Frete (tarefa 12.3; Req 5.1 a 5.8, 26.6).
As Properties 9, 10 e 11 são da tarefa 12.6 (qa-testes) e não entram aqui. O banco vem da
Carga_CSV sobre CSVs mínimos, então a consulta roda sobre as visões reais do Amigão. O esperado
é calculado em Python puro a partir da lista de vendas, sem passar pelo SQL.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from olist.agentes.amigao import s3_estimador_frete as s3
from olist.agentes.amigao.s1_normalizador import normalizar, normalizar_produto_dataset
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
from tests.agentes.test_amigao_s2_benchmark_preco import referencia_python
from tests.dados.csv_util import escrever_csv, origem_vazia
from tests.relogio import RelogioInjetado

RAIZ = Path(__file__).resolve().parents[2]
ESQUEMA = json.loads(
    (RAIZ / "contratos/subagentes/amigao_s3_estimador_frete.json").read_text("utf-8")
)
REF = date(2018, 8, 20)
N_MIN = 30
LIMIAR = Decimal(20)
FATOR = 6000.0
LIMITES = (1.0, 10.0)  # faixas: [0, 1), [1, 10), [10, ∞)
CAT = "beleza_saude"
CAT_PEQUENA = "cama_mesa_banho"
CAT_SEM_VENDAS = "perfumaria"
#: produto → (peso, comprimento, altura, largura) no CSV, que vira product_*_cm do dataset
PRODUTOS: dict[str, tuple[str, str, str, str]] = {
    "peq": ("100", "10", "10", "10"),  # 1000 / 6000 = 0,17: faixa 0
    "med": ("500", "20", "20", "30"),  # 12000 / 6000 = 2: faixa 1
    "grande": ("900", "50", "40", "50"),  # 100000 / 6000 = 16,67: faixa 2
    "semdim": ("", "20", "", "30"),  # altura e peso nulos: fora da faixa (Req 3.14)
}


@dataclass(frozen=True)
class Venda:
    categoria: str
    produto: str
    seller: str  # "sp" ou "rj"
    frete: str
    quando: str = "2018-08-01 12:00:00"
    status: str = "delivered"
    n: int = 1


UF_DO_SELLER = {"sp": "SP", "rj": "RJ"}


def _validar(saida: dict[str, Any]) -> None:
    from referencing import Registry, Resource

    comum = json.loads((RAIZ / "contratos/comum.json").read_text("utf-8"))
    registro = Registry().with_resource("../comum.json", Resource.from_contents(comum))
    erros = list(Draft202012Validator(ESQUEMA, registry=registro).iter_errors(saida))
    assert not erros, [e.message for e in erros]


def montar_banco(pasta: Path, vendas: Sequence[Venda]) -> Path:
    pasta.mkdir(parents=True, exist_ok=True)
    o = origem_vazia(pasta)
    escrever_csv(o, "customers", "c1,u1,01000,sao paulo,SP")
    escrever_csv(o, "sellers", "sp,01000,sao paulo,SP", "rj,20000,rio,RJ")
    categorias = {v.categoria for v in vendas} | {CAT, CAT_SEM_VENDAS}
    produtos = [
        f"{c}|{p},{c},10,20,1,{peso},{comp},{alt},{lar}"
        for c in sorted(categorias)
        for p, (peso, comp, alt, lar) in PRODUTOS.items()
    ]
    escrever_csv(o, "products", *produtos)
    pedidos, itens = [], []
    i = 0
    for v in vendas:
        for _ in range(v.n):
            pedidos.append(
                f"o{i},c1,{v.status},{v.quando},,,2018-12-01 00:00:00,2018-12-10 00:00:00"
            )
            itens.append(
                f"o{i},1,{v.categoria}|{v.produto},{v.seller},2018-12-01 00:00:00,50.00,{v.frete}"
            )
            i += 1
    escrever_csv(o, "orders", *pedidos)
    escrever_csv(o, "order_items", *itens)
    destino = pasta / "o.duckdb"
    carregar(o, banco=destino)
    carregar_sinteticos(destino, ler_config(RAIZ / "config" / "sinteticos.yaml"), b"k" * 32)
    return destino


def _fretes(inicio: str, passo: str, n: int) -> list[str]:
    a, p = Decimal(inicio), Decimal(passo)
    return [format(a + p * i, "f") for i in range(n)]


def vendas_base() -> list[Venda]:
    """40 vendas na amostra (SP, faixa 1) e vários grupos que devem ficar de fora dela."""
    vendas = [Venda(CAT, "med", "sp", f) for f in _fretes("10.00", "0.50", 40)]  # 10,00 a 29,50
    vendas += [
        Venda(CAT, "med", "sp", "99.00", quando="2018-01-01 12:00:00", n=5),  # fora da janela
        Venda(CAT, "med", "sp", "99.00", status="canceled", n=5),
        Venda(CAT, "med", "sp", "99.00", quando="2018-08-21 00:00:00", n=2),  # depois da ref.
        Venda(CAT, "med", "sp", "12.00", quando="2018-08-20 23:00:00", n=2),  # dentro (fim do dia)
        Venda(CAT, "med", "rj", "50.00", n=5),  # outra UF de origem
        Venda(CAT, "peq", "sp", "5.00", n=5),  # outra faixa
        Venda(CAT, "grande", "sp", "70.00", n=3),  # outra faixa
        Venda(CAT, "semdim", "sp", "77.00", n=5),  # sem dimensão: fora da faixa (Req 3.14)
    ]
    # categoria pequena: 29 vendas na faixa 1 de SP, e nenhuma da categoria sem vendas
    vendas += [Venda(CAT_PEQUENA, "med", "sp", f) for f in _fretes("8.00", "0.10", 29)]
    return vendas


def esperado(
    vendas: Sequence[Venda],
    *,
    categoria: str,
    uf: str,
    faixa: int,
    preco: Decimal,
    ref: date = REF,
) -> dict[str, Any]:
    """Cálculo independente, em Python puro: nada daqui passa pelo SQL."""
    ini = datetime.combine(ref - timedelta(days=90), datetime.min.time())
    fim = datetime.combine(ref + timedelta(days=1), datetime.min.time())
    na_janela = [
        v
        for v in vendas
        if v.categoria == categoria
        and v.status == "delivered"
        and ini <= datetime.fromisoformat(v.quando) < fim
    ]
    amostra: list[Decimal] = []
    for v in na_janela:
        if UF_DO_SELLER[v.seller] != uf:
            continue
        peso, comp, alt, lar = PRODUTOS[v.produto]
        dims = normalizar_produto_dataset(
            {
                "product_weight_g": int(peso) if peso else None,
                "product_length_cm": int(comp) if comp else None,
                "product_height_cm": int(alt) if alt else None,
                "product_width_cm": int(lar) if lar else None,
            },
            FATOR,
        )
        if not dims.na_faixa_cubagem or dims.volume_cm3 is None:
            continue
        if s3.faixa_cubagem(dims.volume_cm3, LIMITES) == faixa:
            amostra += [Decimal(v.frete)] * v.n
    todos = [Decimal(v.frete) for v in na_janela for _ in range(v.n)]
    saida: dict[str, Any] = {"n": len(amostra)}
    if amostra:
        medio = (sum(amostra) / len(amostra)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        p75 = referencia_python(amostra, Fraction(3, 4))
        mediana = referencia_python(todos, Fraction(1, 2))
        saida["frete_medio"] = medio
        saida["frete_p75"] = Decimal(p75.numerator) / Decimal(p75.denominator)
        saida["mediana"] = Decimal(mediana.numerator) / Decimal(mediana.denominator)
        exato = medio / preco * 100
        saida["pct"] = exato.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        saida["pesa"] = exato > 20
    return saida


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


@pytest.fixture(scope="module")
def vendas() -> list[Venda]:
    return vendas_base()


@pytest.fixture(scope="module")
def repo(
    tmp_path_factory: pytest.TempPathFactory, vendas: list[Venda]
) -> Iterator[RepositorioDuckDB]:
    banco = montar_banco(tmp_path_factory.mktemp("s3"), vendas)
    with RepositorioDuckDB("amigao", banco) as r:
        yield r


def _estimar(fonte: FonteConsulta, preco: str = "100.00", **kw: Any) -> s3.ResultadoFrete:
    kw.setdefault("categoria", CAT)
    kw.setdefault("uf_origem", "SP")
    kw.setdefault("volume_cm3", 2.0)
    kw.setdefault("data_referencia", REF)
    kw.setdefault("amostra_minima", N_MIN)
    kw.setdefault("sinal_pesa_pct", LIMIAR)
    kw.setdefault("fator_cubagem", FATOR)
    kw.setdefault("limites_faixa_cubagem", LIMITES)
    return s3.estimar_frete(fonte, preco=Decimal(preco), **kw)


def test_estima_frete_da_faixa_de_cubagem_e_confere_com_python_puro(
    repo: RepositorioDuckDB, vendas: list[Venda]
) -> None:
    """Req 5.1 a 5.4: filtros de UF, categoria, faixa, janela e status; percentual e desvio."""
    r = _estimar(repo, "100.00")
    e = esperado(vendas, categoria=CAT, uf="SP", faixa=1, preco=Decimal("100.00"))
    assert r.n == e["n"] == 42  # 40 + 2 vendas de 20/08 às 23h; nada de fora da janela
    assert r.frete_medio == e["frete_medio"]
    assert r.frete_p75 == e["frete_p75"].quantize(Decimal("0.01"))
    assert r.frete_sobre_preco_pct == e["pct"]
    assert r.sinal_pesa is e["pesa"]
    assert r.desvio_mediana_categoria == r.frete_medio - e["mediana"].quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    assert not r.amostra_baixa
    assert r.motivo is None
    assert r.data_referencia == REF
    _validar(r.como_dict())


def test_valores_do_caso_simples(repo: RepositorioDuckDB) -> None:
    """Valores escritos à mão: a soma dos 42 fretes é 40 de 10,00..29,50 (790) mais 2 de 12,00."""
    r = _estimar(repo, "100.00")
    assert r.frete_medio == (Decimal(790 + 24) / 42).quantize(Decimal("0.01"), ROUND_HALF_UP)
    assert r.frete_medio == Decimal("19.38")
    assert r.frete_sobre_preco_pct == Decimal("19.38")
    assert not r.sinal_pesa


@pytest.mark.parametrize(("faixa", "volume", "n"), [(0, 0.5, 5), (1, 2.0, 42), (2, 16.0, 3)])
def test_cada_faixa_de_cubagem_usa_so_os_produtos_dela(
    repo: RepositorioDuckDB, vendas: list[Venda], faixa: int, volume: float, n: int
) -> None:
    """Req 5.1: a faixa vem do volume do cadastro. Produto sem dimensão fica fora de todas."""
    r = _estimar(repo, volume_cm3=volume, amostra_minima=1)
    e = esperado(vendas, categoria=CAT, uf="SP", faixa=faixa, preco=Decimal("100.00"))
    assert r.n == e["n"] == n
    assert r.frete_medio == e["frete_medio"]


def test_limites_da_faixa_sao_fechados_embaixo_e_abertos_em_cima() -> None:
    assert [s3.faixa_cubagem(v, LIMITES) for v in (0, 0.99, 1.0, 9.99, 10.0, 500)] == [
        0,
        0,
        1,
        1,
        2,
        2,
    ]
    assert s3.faixa_cubagem(123.0, ()) == 0
    assert s3.limites_da_faixa(0, LIMITES) == (None, 1.0)
    assert s3.limites_da_faixa(1, LIMITES) == (1.0, 10.0)
    assert s3.limites_da_faixa(2, LIMITES) == (10.0, None)
    assert s3.limites_da_faixa(0, ()) == (None, None)


@pytest.mark.parametrize("limites", [(0.0,), (-1.0, 2.0), (2.0, 2.0), (3.0, 1.0), (float("nan"),)])
def test_limites_de_faixa_invalidos_sao_recusados(limites: tuple[float, ...]) -> None:
    with pytest.raises(ValueError, match="limites_faixa_cubagem"):
        s3.validar_limites_faixa(limites)


def test_uf_de_origem_filtra(repo: RepositorioDuckDB, vendas: list[Venda]) -> None:
    """Req 5.1: seller_state de origem. RJ tem 5 vendas de 50,00 na faixa 1."""
    r = _estimar(repo, uf_origem="RJ", amostra_minima=1)
    assert (r.n, r.frete_medio, r.frete_p75) == (5, Decimal("50.00"), Decimal("50.00"))
    assert (
        r.frete_medio
        == esperado(vendas, categoria=CAT, uf="RJ", faixa=1, preco=Decimal("100"))["frete_medio"]
    )


def test_amostra_abaixo_do_minimo_nao_estima(repo: RepositorioDuckDB) -> None:
    """Req 5.5, 26.4: 29 vendas e mínimo 30 dão amostra_baixa, sem frete estimado."""
    r = _estimar(repo, categoria=CAT_PEQUENA)
    assert r.n == 29
    assert r.amostra_baixa and r.motivo == "amostra_insuficiente"
    assert (r.frete_medio, r.frete_p75, r.frete_sobre_preco_pct) == (0, 0, 0)
    assert r.desvio_mediana_categoria == 0 and not r.sinal_pesa
    _validar(r.como_dict())


def test_amostra_no_minimo_estima(repo: RepositorioDuckDB) -> None:
    r = _estimar(repo, categoria=CAT_PEQUENA, amostra_minima=29)
    assert r.n == 29 and not r.amostra_baixa and r.motivo is None
    assert r.frete_medio == Decimal("9.40")  # média de 8,00 a 10,80 em passos de 0,10


def test_amostra_minima_vem_do_argumento(repo: RepositorioDuckDB) -> None:
    assert _estimar(repo, amostra_minima=43).amostra_baixa  # a amostra tem 42
    assert not _estimar(repo, amostra_minima=42).amostra_baixa
    with pytest.raises(ValueError, match="amostra_minima"):
        _estimar(repo, amostra_minima=0)


def test_categoria_sem_vendas_e_categoria_ausente(repo: RepositorioDuckDB) -> None:
    sem_vendas = _estimar(repo, categoria=CAT_SEM_VENDAS)
    assert sem_vendas.n == 0 and sem_vendas.motivo == "sem_vendas" and sem_vendas.amostra_baixa
    ausente = _estimar(repo, categoria="categoria_que_nao_existe")
    assert ausente.n == 0 and ausente.motivo == "categoria_ausente" and ausente.amostra_baixa
    _validar(sem_vendas.como_dict())
    _validar(ausente.como_dict())


def test_produto_sem_dimensao_nao_tem_faixa_e_nao_consulta(repo: RepositorioDuckDB) -> None:
    """Req 3.14: sem volume, a faixa é indefinida e o banco não é consultado."""
    fonte = FonteContadora(repo)
    r = _estimar(fonte, volume_cm3=None)  # type: ignore[arg-type]
    assert r.motivo == "faixa_indefinida" and r.amostra_baixa and r.n == 0
    assert fonte.consultas == 0
    _validar(r.como_dict())


def _formulario(**mudancas: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id_formulario": "0b9f2a6e-7a53-4a4b-9a43-3b1f5f0a6c11",
        "seller_id": "sp",
        "categoria": CAT,
        "preco": 100.0,
        "peso_g": 500,
        "altura_cm": 20,
        "largura_cm": 30,
        "comprimento_cm": 20,
        "uf_vendedor": "sp",
    }
    return base | mudancas


def _executar(repo: FonteConsulta, **mudancas: Any) -> s3.ResultadoFrete:
    norm = normalizar(_formulario(**mudancas), fator_cubagem=FATOR, mapear=lambda c: c)
    return s3.executar(
        repo,
        norm,
        data_referencia=REF,
        amostra_minima=N_MIN,
        sinal_pesa_pct=LIMIAR,
        fator_cubagem=FATOR,
        limites_faixa_cubagem=LIMITES,
    )


def test_executar_sobre_a_saida_do_s1(repo: RepositorioDuckDB) -> None:
    """A UF sai do cadastro (aqui em minúsculas), e o volume é o do S1: 20 x 30 x 20 / 6000 = 2."""
    r = _executar(repo)
    assert r.n == 42 and r.frete_medio == Decimal("19.38")


def test_executar_com_dimensao_ausente_nao_estima(repo: RepositorioDuckDB) -> None:
    r = _executar(repo, altura_cm=None)
    assert r.motivo == "faixa_indefinida"


def test_executar_com_peso_ausente_tambem_fica_fora_da_faixa(repo: RepositorioDuckDB) -> None:
    """Peso nulo gera dimensao_ausente no S1 (Req 3.14), mesmo com o volume calculável."""
    assert _executar(repo, peso_g=None).motivo == "faixa_indefinida"


def test_executar_recusa_cadastro_que_interrompe_a_cadeia(repo: RepositorioDuckDB) -> None:
    norm = normalizar(_formulario(preco=0), fator_cubagem=FATOR, mapear=lambda c: c)
    with pytest.raises(ValueError, match="valido ou com_avisos"):
        s3.executar(
            repo,
            norm,
            data_referencia=REF,
            amostra_minima=N_MIN,
            sinal_pesa_pct=LIMIAR,
            fator_cubagem=FATOR,
            limites_faixa_cubagem=LIMITES,
        )


def test_preco_zero_zera_percentual_e_sinal(repo: RepositorioDuckDB) -> None:
    """Req 5.6: percentual 0 e sinal_pesa falso, com o frete estimado normal."""
    r = _estimar(repo, "0")
    assert r.frete_sobre_preco_pct == 0 and r.sinal_pesa is False
    assert r.frete_medio == Decimal("19.38") and not r.amostra_baixa
    _validar(r.como_dict())


def test_preco_negativo_e_recusado(repo: RepositorioDuckDB) -> None:
    with pytest.raises(ValueError, match="preco"):
        _estimar(repo, "-1")


@pytest.mark.parametrize(
    ("frete", "preco", "pct", "pesa"),
    [
        ("20.00", "100.00", "20.00", False),  # no limiar não pesa (maior que 20)
        ("20.01", "100.00", "20.01", True),
        ("19.99", "100.00", "19.99", False),
        ("18.40", "89.90", "20.47", True),
        ("5.00", "0", "0.00", False),
        ("60.00", "30.00", "200.00", True),  # o frete pode superar o preço
    ],
)
def test_peso_do_frete(frete: str, preco: str, pct: str, pesa: bool) -> None:
    """Req 5.2, 5.4, 5.6."""
    assert s3.peso_do_frete(Decimal(frete), Decimal(preco), LIMIAR) == (Decimal(pct), pesa)


def test_sinal_usa_o_limiar_da_configuracao_e_o_valor_exato() -> None:
    assert s3.peso_do_frete(Decimal("15"), Decimal("100"), Decimal(10)) == (Decimal("15.00"), True)
    # 20,004% arredonda para 20,00 na saída, mas pesa: o sinal compara o valor exato
    assert s3.peso_do_frete(Decimal("20.004"), Decimal("100"), LIMIAR) == (Decimal("20.00"), True)


def test_sinal_pesa_na_estimativa_com_preco_baixo(repo: RepositorioDuckDB) -> None:
    r = _estimar(repo, "80.00")  # 19,38 / 80 = 24,2%
    assert r.sinal_pesa and r.frete_sobre_preco_pct == Decimal("24.23")


def test_saida_nao_tem_regiao_de_destino(repo: RepositorioDuckDB) -> None:
    """Req 5.8: nada de destino na saída, e a consulta não toca em cliente."""
    saida = _estimar(repo).como_dict()
    assert not [c for c in saida if re.search(r"destino|customer|regiao|uf", c)]
    assert set(saida) == set(ESQUEMA["properties"])


def test_consulta_so_le_visoes_do_amigao() -> None:
    """Req 21.5, 5.8: o SQL cita só visões do Amigão, sem cliente e sem data atual."""
    sql = (PASTA_SQL / CONSULTAS_POR_AGENTE["amigao"]["amigao_frete"]).read_text("utf-8")
    sem_comentarios = "\n".join(
        linha for linha in sql.splitlines() if not linha.lstrip().startswith("--")
    )
    fontes = set(re.findall(r"\b(?:FROM|JOIN)\s+(\w+)", sem_comentarios, flags=re.IGNORECASE))
    assert fontes - {"janela", "amostra"} <= set(VISOES_POR_AGENTE["amigao"])
    assert not re.search(r"customer|now\(|current_date|current_timestamp", sql, re.IGNORECASE)


def test_repositorio_recusa_a_consulta_de_frete_para_outro_agente(
    repo: RepositorioDuckDB, tmp_path: Path
) -> None:
    banco = montar_banco(tmp_path, [Venda(CAT, "med", "sp", "10.00")])
    with RepositorioDuckDB("mercado", banco) as outro, pytest.raises(ErroAcessoVisao):
        outro.consultar("amigao_frete", {})


def test_valores_de_entrada_nao_entram_no_texto_do_sql(repo: RepositorioDuckDB) -> None:
    """Valores vão como parâmetros: uma categoria com aspas e SQL só dá categoria ausente."""
    r = _estimar(repo, categoria="x'; DROP TABLE orders; --", uf_origem="SP' OR '1'='1")
    assert r.motivo == "categoria_ausente"
    assert _estimar(repo).n == 42


# --- cache de 24 h (Req 5.7) ---
@pytest.fixture
def cache_e_relogio() -> tuple[CacheTTL, RelogioInjetado]:
    relogio = RelogioInjetado()
    return CacheTTL(ttl=timedelta(hours=s3.TTL_CACHE_HORAS), relogio=relogio.agora), relogio


def test_ttl_do_frete_e_de_24_horas() -> None:
    assert s3.TTL_CACHE_HORAS == 24


def test_cache_hit_nao_volta_ao_banco_e_preco_novo_reaproveita(
    repo: RepositorioDuckDB, cache_e_relogio: tuple[CacheTTL, RelogioInjetado]
) -> None:
    cache, _ = cache_e_relogio
    fonte = FonteContadora(repo)
    a = _estimar(fonte, "100.00", cache=cache)  # type: ignore[arg-type]
    b = _estimar(fonte, "80.00", cache=cache)  # type: ignore[arg-type]
    assert fonte.consultas == 1
    assert (cache.acertos, cache.falhas) == (1, 1)
    assert a.frete_medio == b.frete_medio and a.n == b.n
    assert a.frete_sobre_preco_pct != b.frete_sobre_preco_pct  # o preço é recalculado
    assert not a.sinal_pesa and b.sinal_pesa


def test_cache_expira_so_depois_de_24_horas(
    repo: RepositorioDuckDB, cache_e_relogio: tuple[CacheTTL, RelogioInjetado]
) -> None:
    """Relógio injetado, sem sleep: 23h59 ainda vale e 24h01 recalcula."""
    cache, relogio = cache_e_relogio
    fonte = FonteContadora(repo)
    _estimar(fonte, cache=cache)  # type: ignore[arg-type]
    relogio.avancar(hours=23, minutes=59)
    _estimar(fonte, cache=cache)  # type: ignore[arg-type]
    assert fonte.consultas == 1
    relogio.avancar(minutes=2)  # 24h01 desde a gravação
    _estimar(fonte, cache=cache)  # type: ignore[arg-type]
    assert fonte.consultas == 2
    relogio.avancar(hours=23, minutes=59)  # a regravação reinicia o prazo
    _estimar(fonte, cache=cache)  # type: ignore[arg-type]
    assert fonte.consultas == 2


def test_cache_chave_separa_categoria_uf_faixa_e_data_referencia(
    repo: RepositorioDuckDB, cache_e_relogio: tuple[CacheTTL, RelogioInjetado]
) -> None:
    cache, _ = cache_e_relogio
    fonte = FonteContadora(repo)
    base: dict[str, Any] = {"cache": cache}
    _estimar(fonte, **base)  # type: ignore[arg-type]
    _estimar(fonte, categoria=CAT_PEQUENA, **base)  # type: ignore[arg-type]
    _estimar(fonte, uf_origem="RJ", **base)  # type: ignore[arg-type]
    _estimar(fonte, volume_cm3=0.5, **base)  # type: ignore[arg-type]
    _estimar(fonte, data_referencia=date(2018, 8, 19), **base)  # type: ignore[arg-type]
    assert fonte.consultas == 5
    # dois volumes da mesma faixa compartilham a entrada
    _estimar(fonte, volume_cm3=3.0, **base)  # type: ignore[arg-type]
    assert fonte.consultas == 5


def test_cache_guarda_a_amostra_insuficiente_sem_trocar_o_resultado(
    repo: RepositorioDuckDB, cache_e_relogio: tuple[CacheTTL, RelogioInjetado]
) -> None:
    """A amostra mínima é aplicada depois do cache: mudar o mínimo muda o status sem novo SQL."""
    cache, _ = cache_e_relogio
    fonte = FonteContadora(repo)
    assert _estimar(fonte, categoria=CAT_PEQUENA, cache=cache).amostra_baixa  # type: ignore[arg-type]
    assert not _estimar(fonte, categoria=CAT_PEQUENA, amostra_minima=29, cache=cache).amostra_baixa  # type: ignore[arg-type]
    assert fonte.consultas == 1


def test_resultado_com_cache_e_igual_ao_resultado_sem_cache(
    repo: RepositorioDuckDB, cache_e_relogio: tuple[CacheTTL, RelogioInjetado]
) -> None:
    cache, _ = cache_e_relogio
    sem = _estimar(repo)
    primeira = _estimar(repo, cache=cache)
    segunda = _estimar(repo, cache=cache)
    assert sem == primeira == segunda


def test_cache_nao_guarda_chave_com_dado_pessoal(
    repo: RepositorioDuckDB, cache_e_relogio: tuple[CacheTTL, RelogioInjetado]
) -> None:
    """A chave só tem categoria, UF, faixa, fator, data e janela (sem seller, produto ou preço)."""
    chaves: list[Any] = []

    class Espia:
        def obter_ou_calcular(self, chave: Any, calcular: Any) -> Any:
            chaves.append(chave)
            return calcular()

    _estimar(repo, cache=Espia())
    (chave,) = chaves
    assert chave[1:3] == (CAT, "SP")
    assert not any(isinstance(x, str) and x in {"sp", "rj", "100.00"} for x in chave)
    assert Decimal("100.00") not in chave
