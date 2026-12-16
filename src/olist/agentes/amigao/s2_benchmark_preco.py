"""Amigão S2 Benchmark_Preco e Preco_Alvo: Subagente_SQL, sem LLM (Req 4, 26.4).

Contrato de saída: ``contratos/subagentes/amigao_s2_benchmark_preco.json``. Requisitos: 4.1 a
4.10 e 26.4. A entrada é o resultado do S1 (``valido`` ou ``com_avisos``, Req 4.1).

**Onde está o cálculo.** Os percentis, o percentil do preço pretendido e o ``round(p50, 2)`` saem
do SQL ``olist/dados/sql/amigao_benchmark.sql``, que lê só ``v_amigao_vendas`` e
``v_amigao_produto``. Este módulo não abre DuckDB: recebe uma ``FonteConsulta`` (por exemplo,
``RepositorioDuckDB("amigao", banco)``), como o S1 recebe ``mapear``. A regra fica aqui: amostra
mínima, posição na faixa, motivos e conferência de consistência. Nenhum número vem de LLM.

**Janela e filtro.** Pedidos ``delivered`` da Categoria_Canonica, de ``Data_Referencia - 90 dias``
até o fim do dia da Data_Referencia (a mesma convenção de ``rota_pedido.sql``). A Data_Referencia
é argumento: nada aqui usa a data atual.

**Percentil (regra de interpolação).** ``quantile_cont``: ordena os ``n`` preços e interpola
linearmente entre os dois postos vizinhos da posição ``(n - 1) * q``, contada de zero (tipo 7, a
mesma de ``numpy.percentile`` e ``PERCENTILE.INC``). Com ``n = 1`` os três percentis são o único
preço. O cálculo é em DECIMAL(18,6), então p25, p50 e p75 não têm erro de ponto flutuante. A mesma
entrada dá a mesma saída. ``percentil_preco`` é ``100 * (vendas com price <= preço) / n``, com 2
casas (meio para cima, em Decimal), de 0 a 100. O SQL conta as vendas e o S2 faz a razão.

**Posição (Req 4.3).** ``abaixo_da_faixa`` se preço < p25, ``acima_da_faixa`` se preço > p75, e
``dentro_da_faixa`` em [p25, p75]. A comparação usa os valores exatos do SQL.

**Amostra mínima (Req 4.5, 26.4).** ``amostra_minima`` vem da configuração
(``limites.amostra_minima``, padrão 30) e é argumento obrigatório, sem valor literal aqui. Com
``n`` abaixo dela, ``dados_insuficientes`` é verdadeiro, ``motivo`` é ``amostra_insuficiente``,
posição e percentil são nulos, p25, p50 e p75 saem 0 (nenhuma estimativa) e o Preco_Alvo é nulo
com ``motivo_preco_alvo = dados_insuficientes``. Com ``n = 0`` o motivo é ``sem_vendas``. Categoria
fora do schema devolve p25 = p50 = p75 = 0, n = 0 e ``categoria_ausente`` (Req 4.6).

**Preco_Alvo (Req 4.7 a 4.9).** Com dados suficientes, ``round(p50, 2)`` do SQL, meio para cima,
o mesmo p50 do resultado. ``base_preco_alvo`` traz o mesmo ``n`` e a mesma Data_Referencia. Antes
de devolver, ``_conferir`` garante ``min <= p25 <= p50 <= p75 <= max`` e que o Preco_Alvo fica
entre o menor e o maior preço da amostra que o SQL devolveu.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Final, Literal

from olist.agentes.amigao.s1_normalizador import ResultadoNormalizacao
from olist.dados.repositorio import FonteConsulta

#: Req 4.1: janela do benchmark, em dias antes da Data_Referencia. Não é parâmetro calibrável.
JANELA_DIAS: Final = 90
CONSULTA: Final = "amigao_benchmark"

Posicao = Literal["abaixo_da_faixa", "dentro_da_faixa", "acima_da_faixa"]
Motivo = Literal["amostra_insuficiente", "sem_vendas", "categoria_ausente"]
MotivoPrecoAlvo = Literal["dados_insuficientes", "sem_vendas", "categoria_ausente"]

_CASAS: Final = Decimal("0.01")


class ErroBenchmark(RuntimeError):
    """Resultado do SQL inconsistente (percentis fora de ordem ou Preco_Alvo fora da amostra)."""


@dataclass(frozen=True)
class ResultadoBenchmark:
    """Saída do S2, no formato de ``contratos/subagentes/amigao_s2_benchmark_preco.json``."""

    p25: Decimal
    p50: Decimal
    p75: Decimal
    n: int
    percentil_preco: Decimal | None
    posicao: Posicao | None
    dados_insuficientes: bool
    motivo: Motivo | None
    preco_alvo: Decimal | None
    motivo_preco_alvo: MotivoPrecoAlvo | None
    data_referencia: date

    def como_dict(self) -> dict[str, Any]:
        return {
            "p25": float(self.p25),
            "p50": float(self.p50),
            "p75": float(self.p75),
            "n": self.n,
            "percentil_preco": None
            if self.percentil_preco is None
            else float(self.percentil_preco),
            "posicao": self.posicao,
            "dados_insuficientes": self.dados_insuficientes,
            "motivo": self.motivo,
            "preco_alvo": None if self.preco_alvo is None else format(self.preco_alvo, "f"),
            "motivo_preco_alvo": self.motivo_preco_alvo,
            "base_preco_alvo": {"n": self.n, "data_referencia": self.data_referencia.isoformat()},
            "data_referencia": self.data_referencia.isoformat(),
        }


def _sem_dados(
    n: int, motivo: Motivo, motivo_alvo: MotivoPrecoAlvo, data_referencia: date
) -> ResultadoBenchmark:
    zero = Decimal(0)
    return ResultadoBenchmark(
        p25=zero,
        p50=zero,
        p75=zero,
        n=n,
        percentil_preco=None,
        posicao=None,
        dados_insuficientes=True,
        motivo=motivo,
        preco_alvo=None,
        motivo_preco_alvo=motivo_alvo,
        data_referencia=data_referencia,
    )


def classificar_posicao(preco: Decimal, p25: Decimal, p75: Decimal) -> Posicao:
    """Abaixo de p25, dentro de [p25, p75] ou acima de p75 (Req 4.3)."""
    if preco < p25:
        return "abaixo_da_faixa"
    if preco > p75:
        return "acima_da_faixa"
    return "dentro_da_faixa"


def _conferir(linha: Mapping[str, Any]) -> None:
    minimo, p25, p50, p75, maximo, alvo = (
        linha[c] for c in ("preco_min", "p25", "p50", "p75", "preco_max", "preco_alvo")
    )
    if not minimo <= p25 <= p50 <= p75 <= maximo:
        raise ErroBenchmark("percentis fora de ordem ou fora da amostra devolvidos pelo SQL")
    if not minimo <= alvo <= maximo:
        raise ErroBenchmark("Preco_Alvo fora do intervalo de preços da amostra")


def benchmark_preco(
    fonte: FonteConsulta,
    *,
    categoria: str,
    preco: Decimal,
    data_referencia: date,
    amostra_minima: int,
    janela_dias: int = JANELA_DIAS,
) -> ResultadoBenchmark:
    """Benchmark e Preco_Alvo da ``categoria`` na janela anterior à ``data_referencia``."""
    if amostra_minima < 1:
        raise ValueError("amostra_minima deve ser maior que zero")
    if janela_dias < 1:
        raise ValueError("janela_dias deve ser maior que zero")
    if not preco.is_finite() or preco <= 0:
        raise ValueError("preco deve ser positivo")
    linhas = fonte.consultar(
        CONSULTA,
        {
            "categoria": categoria,
            "data_referencia": data_referencia,
            "janela_dias": janela_dias,
            "preco": format(preco, "f"),
        },
    )
    if len(linhas) != 1:
        raise ErroBenchmark("a consulta do benchmark deve devolver uma linha")
    linha = linhas[0]
    n = int(linha["n"])
    if n == 0:
        if not linha["categoria_existe"]:
            return _sem_dados(0, "categoria_ausente", "categoria_ausente", data_referencia)
        return _sem_dados(0, "sem_vendas", "sem_vendas", data_referencia)
    if n < amostra_minima:
        return _sem_dados(n, "amostra_insuficiente", "dados_insuficientes", data_referencia)
    _conferir(linha)
    p25, p50, p75 = (Decimal(linha[c]) for c in ("p25", "p50", "p75"))
    return ResultadoBenchmark(
        p25=p25,
        p50=p50,
        p75=p75,
        n=n,
        percentil_preco=(Decimal(100 * int(linha["n_ate_preco"])) / n).quantize(
            _CASAS, rounding=ROUND_HALF_UP
        ),
        posicao=classificar_posicao(preco, p25, p75),
        dados_insuficientes=False,
        motivo=None,
        preco_alvo=Decimal(linha["preco_alvo"]).quantize(_CASAS, rounding=ROUND_HALF_UP),
        motivo_preco_alvo=None,
        data_referencia=data_referencia,
    )


def executar(
    fonte: FonteConsulta,
    normalizado: ResultadoNormalizacao,
    *,
    data_referencia: date,
    amostra_minima: int,
) -> ResultadoBenchmark:
    """S2 sobre a saída do S1. ``invalido`` e ``categoria_nao_mapeada`` não chegam (Req 3.4)."""
    if normalizado.interrompe_cadeia or normalizado.preco_brl is None:
        raise ValueError("o S2 só roda sobre cadastro com status valido ou com_avisos")
    assert normalizado.categoria_canonica is not None
    return benchmark_preco(
        fonte,
        categoria=normalizado.categoria_canonica,
        preco=Decimal(normalizado.preco_brl),
        data_referencia=data_referencia,
        amostra_minima=amostra_minima,
    )
