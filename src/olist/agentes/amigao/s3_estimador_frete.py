"""Amigão S3 Estimador_Frete: Subagente_SQL com cache de 24 h, sem LLM (Req 5, 26.6).
Contrato de saída: ``contratos/subagentes/amigao_s3_estimador_frete.json``. Requisitos: 5.1 a 5.8
e 26.6. A entrada é o resultado do S1 (``valido`` ou ``com_avisos``).
**Onde está o cálculo.** A soma, a contagem, o p75 e a mediana da categoria saem do SQL
``olist/dados/sql/amigao_frete.sql``, que lê só as visões do Amigão. Este módulo não abre DuckDB:
recebe uma ``FonteConsulta`` (como o S2). A média, o percentual, o desvio e o sinal são REGRA,
em ``Decimal``. Nenhum número vem de LLM (Req 26.6).
**Janela e filtro (Req 5.1).** Pedidos ``delivered`` de ``Data_Referencia - 90 dias`` até o fim do
dia da Data_Referencia, filtrados por ``seller_state`` de origem, Categoria_Canonica e faixa de
cubagem. Produto do dataset sem peso ou dimensão fica fora da faixa (Req 3.14), a mesma regra de
``DimensoesNormalizadas.na_faixa_cubagem`` do S1. O volume é ``altura * largura * comprimento /
fator``, igual ao ``volume_cm3`` do S1, e o ``fator_cubagem`` vem da configuração do Amigão.
**Faixa de cubagem (premissa, a confirmar com o product-owner).** A spec não define as faixas.
Aqui, ``limites_faixa_cubagem`` é uma lista crescente de volumes: a faixa ``i`` cobre
``[limites[i-1], limites[i])``, a primeira começa em 0 e a última não tem teto. Os limites são
argumento obrigatório (nenhum valor literal aqui) e esperam uma chave na Configuracao_Agente. Sem
volume ou com ``dimensao_ausente`` no cadastro, a faixa é indefinida e o S3 não estima: devolve
``motivo = faixa_indefinida`` e não consulta o banco.
**Percentual e sinal (Req 5.2, 5.4, 5.6).** ``frete_sobre_preco_pct = frete_medio / preço * 100``,
com o ``frete_medio`` já arredondado a 2 casas, como sai no contrato. O sinal usa o valor exato e
``sinal_pesa_pct`` da configuração (``frete.sinal_pesa_pct``): ``sinal_pesa`` é verdadeiro quando
o percentual é maior que o limiar. A saída leva o percentual com 2 casas. Preço zero dá 0 e
``sinal_pesa`` falso, sem consultar nada de diferente.
**Desvio (Req 5.3).** ``frete_medio`` menos a mediana de ``freight_value`` da categoria na janela
(sem filtro de UF e faixa), as duas com 2 casas.
**Amostra mínima (Req 5.5, 26.4).** ``amostra_minima`` vem da configuração
(``limites.amostra_minima``) e é argumento obrigatório. Com ``n`` abaixo dela, ``amostra_baixa`` é
verdadeiro e nenhum valor é estimado: frete, p75, percentual e desvio saem 0, e ``sinal_pesa`` sai
falso, como no S2. O motivo (``amostra_insuficiente``, ``sem_vendas``, ``categoria_ausente``)
fica no atributo ``motivo``, que o contrato não tem (``additionalProperties`` falso).
**Cache de 24 h (Req 5.7).** O que se guarda são as estatísticas do SQL, que não dependem do preço
pretendido, então um preço novo reaproveita o cálculo. A chave é categoria, UF de origem e faixa
(os limites da faixa e o fator vão junto, e a Data_Referencia e a janela também: mudar qualquer
um deles não pode devolver um valor de outro cálculo). O cache entra por injeção (``cache``): as
camadas do ADR-003 não deixam ``agentes`` importar ``dados.cache``. Quem monta a aplicação passa
um ``CacheTTL(ttl=timedelta(hours=TTL_CACHE_HORAS), relogio=...)``. Sem cache, calcula sempre.
**Sem região (Req 5.8).** A saída não tem campo de destino, e a consulta não lê ``customer_*``.
Sem relógio e sem data atual aqui: a Data_Referencia é argumento.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Hashable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from itertools import pairwise
from typing import Any, Final, Literal, Protocol, TypeVar

from olist.agentes.amigao.s1_normalizador import ResultadoNormalizacao
from olist.dados.repositorio import FonteConsulta

T = TypeVar("T")
#: Req 5.1: janela do frete, em dias antes da Data_Referencia. Não é parâmetro calibrável.
JANELA_DIAS: Final = 90
#: Req 5.7: validade do cache. Fixa na spec, então não é parâmetro calibrável.
TTL_CACHE_HORAS: Final = 24
CONSULTA: Final = "amigao_frete"
Motivo = Literal["amostra_insuficiente", "sem_vendas", "categoria_ausente", "faixa_indefinida"]
_CASAS: Final = Decimal("0.01")
_CEM: Final = Decimal(100)


class ErroFrete(RuntimeError):
    """Resultado do SQL inconsistente."""


class CacheEstatisticas(Protocol):
    """O que o S3 precisa do cache. ``olist.dados.cache.CacheTTL`` cumpre este contrato."""

    def obter_ou_calcular(self, chave: Hashable, calcular: Callable[[], T]) -> T: ...


@dataclass(frozen=True)
class EstatisticasFrete:
    """Saída do SQL: é o que o cache guarda. Sem preço, sem identificador de cliente."""

    categoria_existe: bool
    n: int
    soma_frete: Decimal
    frete_p75: Decimal
    mediana_categoria: Decimal | None


@dataclass(frozen=True)
class ResultadoFrete:
    """Saída do S3, no formato de ``contratos/subagentes/amigao_s3_estimador_frete.json``."""

    frete_medio: Decimal
    frete_p75: Decimal
    frete_sobre_preco_pct: Decimal
    desvio_mediana_categoria: Decimal
    sinal_pesa: bool
    amostra_baixa: bool
    n: int
    data_referencia: date
    motivo: Motivo | None = None

    def como_dict(self) -> dict[str, Any]:
        return {
            "frete_medio": float(self.frete_medio),
            "frete_p75": float(self.frete_p75),
            "frete_sobre_preco_pct": float(self.frete_sobre_preco_pct),
            "desvio_mediana_categoria": float(self.desvio_mediana_categoria),
            "sinal_pesa": self.sinal_pesa,
            "amostra_baixa": self.amostra_baixa,
            "n": self.n,
            "data_referencia": self.data_referencia.isoformat(),
        }


def _sem_estimativa(n: int, motivo: Motivo, data_referencia: date) -> ResultadoFrete:
    zero = Decimal("0.00")
    return ResultadoFrete(
        frete_medio=zero,
        frete_p75=zero,
        frete_sobre_preco_pct=zero,
        desvio_mediana_categoria=zero,
        sinal_pesa=False,
        amostra_baixa=True,
        n=n,
        data_referencia=data_referencia,
        motivo=motivo,
    )


def validar_limites_faixa(limites: Sequence[float]) -> tuple[float, ...]:
    """Limites finitos, positivos e estritamente crescentes (lista vazia: uma faixa só)."""
    valores = tuple(float(x) for x in limites)
    if any(not math.isfinite(x) or x <= 0 for x in valores):
        raise ValueError("limites_faixa_cubagem devem ser finitos e positivos")
    if any(a >= b for a, b in pairwise(valores)):
        raise ValueError("limites_faixa_cubagem devem ser estritamente crescentes")
    return valores


def faixa_cubagem(volume: float, limites: Sequence[float]) -> int:
    """Índice da faixa de ``volume``: a faixa ``i`` cobre ``[limites[i-1], limites[i])``."""
    return sum(1 for x in limites if volume >= x)


def limites_da_faixa(indice: int, limites: Sequence[float]) -> tuple[float | None, float | None]:
    """(mínimo incluído, máximo excluído) da faixa ``indice``. ``None`` é aberto."""
    minimo = limites[indice - 1] if indice > 0 else None
    maximo = limites[indice] if indice < len(limites) else None
    return minimo, maximo


def peso_do_frete(
    frete_medio: Decimal, preco: Decimal, sinal_pesa_pct: Decimal
) -> tuple[Decimal, bool]:
    """(``frete_sobre_preco_pct`` com 2 casas, ``sinal_pesa``). Preço zero dá (0, falso).
    O percentual é ``frete_medio / preco * 100`` e o sinal vale quando ele passa de
    ``sinal_pesa_pct``, comparado antes do arredondamento (Req 5.2, 5.4, 5.6)."""
    if preco == 0:
        return Decimal("0.00"), False
    exato = frete_medio / preco * _CEM
    return exato.quantize(_CASAS, rounding=ROUND_HALF_UP), exato > sinal_pesa_pct


def _estatisticas(linhas: list[dict[str, Any]]) -> EstatisticasFrete:
    if len(linhas) != 1:
        raise ErroFrete("a consulta do frete deve devolver uma linha")
    linha = linhas[0]
    n = int(linha["n"])
    if n and (linha["soma_frete"] is None or linha["frete_p75"] is None):
        raise ErroFrete("o SQL devolveu amostra sem soma ou p75")
    mediana = linha["mediana_categoria"]
    return EstatisticasFrete(
        categoria_existe=bool(linha["categoria_existe"]),
        n=n,
        soma_frete=Decimal(0) if linha["soma_frete"] is None else Decimal(linha["soma_frete"]),
        frete_p75=Decimal(0) if linha["frete_p75"] is None else Decimal(linha["frete_p75"]),
        mediana_categoria=None if mediana is None else Decimal(mediana),
    )


def estimar_frete(
    fonte: FonteConsulta,
    *,
    categoria: str,
    uf_origem: str,
    volume_cm3: float | None,
    preco: Decimal,
    data_referencia: date,
    amostra_minima: int,
    sinal_pesa_pct: Decimal,
    fator_cubagem: float,
    limites_faixa_cubagem: Sequence[float],
    cache: CacheEstatisticas | None = None,
    janela_dias: int = JANELA_DIAS,
) -> ResultadoFrete:
    """Frete estimado da ``categoria`` saindo de ``uf_origem``, na faixa do ``volume_cm3``.
    ``volume_cm3`` é o do S1 (``None`` quando a cubagem ou uma dimensão está ausente)."""
    if amostra_minima < 1:
        raise ValueError("amostra_minima deve ser maior que zero")
    if janela_dias < 1:
        raise ValueError("janela_dias deve ser maior que zero")
    if not preco.is_finite() or preco < 0:
        raise ValueError("preco não pode ser negativo")
    if not sinal_pesa_pct.is_finite() or sinal_pesa_pct < 0:
        raise ValueError("sinal_pesa_pct não pode ser negativo")
    if not math.isfinite(fator_cubagem) or fator_cubagem <= 0:
        raise ValueError("fator_cubagem deve ser positivo")
    limites = validar_limites_faixa(limites_faixa_cubagem)
    if volume_cm3 is None or not math.isfinite(volume_cm3) or volume_cm3 < 0:
        return _sem_estimativa(0, "faixa_indefinida", data_referencia)
    faixa = faixa_cubagem(volume_cm3, limites)
    minimo, maximo = limites_da_faixa(faixa, limites)
    parametros: Mapping[str, object] = {
        "categoria": categoria,
        "uf_origem": uf_origem,
        "data_referencia": data_referencia,
        "janela_dias": janela_dias,
        "fator_cubagem": fator_cubagem,
        "volume_min": minimo,
        "volume_max": maximo,
    }

    def calcular() -> EstatisticasFrete:
        return _estatisticas(fonte.consultar(CONSULTA, parametros))

    if cache is None:
        est = calcular()
    else:
        chave = (
            CONSULTA,
            categoria,
            uf_origem,
            faixa,
            minimo,
            maximo,
            fator_cubagem,
            data_referencia,
            janela_dias,
        )
        est = cache.obter_ou_calcular(chave, calcular)
    if est.n == 0:
        motivo: Motivo = "sem_vendas" if est.categoria_existe else "categoria_ausente"
        return _sem_estimativa(0, motivo, data_referencia)
    if est.n < amostra_minima:
        return _sem_estimativa(est.n, "amostra_insuficiente", data_referencia)
    assert est.mediana_categoria is not None  # n > 0 na faixa implica vendas na categoria
    medio = (est.soma_frete / est.n).quantize(_CASAS, rounding=ROUND_HALF_UP)
    p75 = est.frete_p75.quantize(_CASAS, rounding=ROUND_HALF_UP)
    mediana = est.mediana_categoria.quantize(_CASAS, rounding=ROUND_HALF_UP)
    pct, pesa = peso_do_frete(medio, preco, sinal_pesa_pct)
    return ResultadoFrete(
        frete_medio=medio,
        frete_p75=p75,
        frete_sobre_preco_pct=pct,
        desvio_mediana_categoria=medio - mediana,
        sinal_pesa=pesa,
        amostra_baixa=False,
        n=est.n,
        data_referencia=data_referencia,
    )


def executar(
    fonte: FonteConsulta,
    normalizado: ResultadoNormalizacao,
    *,
    data_referencia: date,
    amostra_minima: int,
    sinal_pesa_pct: Decimal,
    fator_cubagem: float,
    limites_faixa_cubagem: Sequence[float],
    cache: CacheEstatisticas | None = None,
) -> ResultadoFrete:
    """S3 sobre a saída do S1. ``invalido`` e ``categoria_nao_mapeada`` não chegam (Req 3.4)."""
    if normalizado.interrompe_cadeia or normalizado.preco_brl is None:
        raise ValueError("o S3 só roda sobre cadastro com status valido ou com_avisos")
    assert normalizado.categoria_canonica is not None
    na_faixa = "dimensao_ausente" not in normalizado.avisos  # Req 3.14
    return estimar_frete(
        fonte,
        categoria=normalizado.categoria_canonica,
        uf_origem=str(normalizado.original["uf_vendedor"]).strip().upper(),
        volume_cm3=normalizado.volume_cm3 if na_faixa else None,
        preco=Decimal(normalizado.preco_brl),
        data_referencia=data_referencia,
        amostra_minima=amostra_minima,
        sinal_pesa_pct=sinal_pesa_pct,
        fator_cubagem=fator_cubagem,
        limites_faixa_cubagem=limites_faixa_cubagem,
        cache=cache,
    )
