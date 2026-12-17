"""Amigão S5 Regras_Confianca: Subagente_REGRA puro, sem LLM e sem SQL (Req 7, 26.2, 26.9, 16.5).

Contrato de saída: ``contratos/subagentes/amigao_s5_regras_confianca.json``. Requisitos: 7.1 a 7.7.
Combina as saídas do S2 (benchmark), S3 (frete) e S4 (risco) em ``confianca_agente``,
``dados_insuficientes``, ``limites_ativos`` e ``motivos``. Não altera o Preco_Alvo: só o repassa do
S2 (a independência do Preco_Alvo em relação aos sinais não é desta etapa). Sem data atual, sem
relógio, sem PII: a Data_Referencia é argumento e só serve para conferir que as três entradas
vêm da mesma data.

**n_min (Req 7.1).** Menor ``n`` entre S2 (``n``), S3 (``n``) e S4 (``agregado.n``).

**Confiança por n (Req 7.2).** ``n_min >= n_alta`` é alta, ``n_media <= n_min < n_alta`` é média e
abaixo de ``n_media`` é baixa. Os limiares (30 e 10) vêm da Configuracao_Agente
(``amigao.confianca.n_alta`` e ``n_media``) e entram por ``LimiaresConfianca``, como o S4 recebe
``LimiaresRisco``. Nenhum valor literal aqui.

**Tetos (premissa, a confirmar com o product-owner).** A confiança nunca passa do menor teto das
entradas. Cada entrada que indica dados insuficientes impõe teto ``media``: S2 com
``dados_insuficientes``, S3 com ``amostra_baixa`` e S4 com ``dados_insuficientes``. O teto é
``media`` (e não ``baixa``) para não contradizer o Req 7.2, que dá "media" a ``n_min`` de 10 a 29.
Com a configuração padrão (``amostra_minima`` 30 no S2 e S3, ``rota_media`` 30 no S4) o teto nunca
muda o resultado, porque dado insuficiente já implica ``n < 30``. Ele passa a valer quando a
configuração separa os limiares (por exemplo, ``amostra_minima`` maior que ``n_alta``). O nível do
teto é constante da regra, não parâmetro calibrável: a spec não dá número para ele.

**Entrada ausente (``None``).** O S2, S3 ou S4 que não produziu saída conta como ``n = 0``, impõe
teto ``baixa`` e marca ``dados_insuficientes``. Sem S2 o Preco_Alvo é nulo, com
``motivo_preco_alvo = dados_insuficientes``. Isso cobre a omissão controlada, não a falha: etapa SQL
ou REGRA que falha leva a ``ERRO_INTERNO`` no pipeline, sem estimativa (R-21), e nem chega ao S5.
Cadastro interrompido pelo S1 (``invalido`` ou ``categoria_nao_mapeada``, Req 3.4) também não chama
o S5.

**Limites ativos (Req 7.4, 7.5).** ``fora_faixa`` é verdadeiro quando a posição do S2 existe e é
diferente de ``dentro_da_faixa``. Posição nula (sem faixa calculada) dá falso: não há faixa para
estar fora dela, e o Explicador (Req 8.5) citaria um Preco_Alvo que não existe. ``sinal_pesa`` copia
o do S3 (falso quando S3 não estimou).

**Motivos (Req 7.6, 7.7).** No máximo 3, em ordem de prioridade: risco alto com ``confianca_rota``
baixa (a classe nunca é rebaixada, Req 7.7), entrada ausente, entrada com dados insuficientes e, se
a confiança por n é baixa sem nenhum desses, ``amostra_pequena``. Os motivos só listam causas que
limitam a confiança, então com confiança alta a lista é vazia.

**O que o Montador de Card precisa (``confianca_agente`` na Matriz_Decisao).** ``n_min`` e o limiar
sozinhos não reproduzem o resultado, porque os tetos podem rebaixá-lo. O resultado traz, fora do
contrato (``additionalProperties`` falso), ``confianca_por_n`` (o nível antes dos tetos) e
``tetos`` (cada teto que se aplicou e a origem). Uma ``RegraDecisao`` do Montador teria
``valor = n_min``, ``limiar = n_alta`` e ``resultado = confianca_agente``, e só reproduz a regra
lendo também ``confianca_por_n`` e ``tetos``. A regra não entra em ``REGRAS_AMIGAO`` enquanto o
Montador só sabe ``avaliar(valor, configuração)``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Final, Literal

from olist.agentes.amigao.s2_benchmark_preco import ResultadoBenchmark
from olist.agentes.amigao.s3_estimador_frete import ResultadoFrete
from olist.agentes.amigao.s4_risco_logistico import ResultadoRisco

Nivel = Literal["baixa", "media", "alta"]
Origem = Literal["benchmark", "frete", "risco"]
MotivoTeto = Literal["ausente", "dados_insuficientes"]

#: Ordem dos níveis, do menor para o maior.
_ORDEM: Final[tuple[Nivel, ...]] = ("baixa", "media", "alta")
#: Teto de uma entrada com dados insuficientes (premissa; ver o docstring do módulo).
TETO_DADOS_INSUFICIENTES: Final[Nivel] = "media"
#: Teto de uma entrada ausente.
TETO_ENTRADA_AUSENTE: Final[Nivel] = "baixa"
#: Req 7.6: máximo de motivos.
MAX_MOTIVOS: Final = 3

MOTIVO_RISCO_ALTO_CONFIANCA_BAIXA: Final = "risco_alto_confianca_rota_baixa"
MOTIVO_AMOSTRA_PEQUENA: Final = "amostra_pequena"
_MOTIVO_AUSENTE: Final[dict[Origem, str]] = {
    "benchmark": "benchmark_ausente",
    "frete": "frete_ausente",
    "risco": "risco_ausente",
}
_MOTIVO_INSUFICIENTE: Final[dict[Origem, str]] = {
    "benchmark": "benchmark_dados_insuficientes",
    "frete": "frete_amostra_baixa",
    "risco": "risco_dados_insuficientes",
}
_ORIGENS: Final[tuple[Origem, ...]] = ("benchmark", "frete", "risco")


@dataclass(frozen=True)
class LimiaresConfianca:
    """Limiares da Configuracao_Agente do Amigão (``confianca.n_alta`` e ``confianca.n_media``)."""

    n_alta: int
    n_media: int

    def __post_init__(self) -> None:
        if not 1 <= self.n_media <= self.n_alta:
            raise ValueError("limiares de confiança devem cumprir 1 <= n_media <= n_alta")

    @classmethod
    def de_configuracao(cls, *, n_alta: int, n_media: int) -> LimiaresConfianca:
        return cls(n_alta=n_alta, n_media=n_media)

    def nivel(self, n_min: int) -> Nivel:
        """Req 7.2: de ``n_alta`` em diante é alta, de ``n_media`` em diante é média."""
        if n_min >= self.n_alta:
            return "alta"
        return "media" if n_min >= self.n_media else "baixa"


@dataclass(frozen=True)
class Teto:
    """Teto de confiança imposto por uma entrada. Fora do contrato (ver o docstring do módulo)."""

    origem: Origem
    motivo: MotivoTeto
    nivel: Nivel


@dataclass(frozen=True)
class ResultadoConfianca:
    """Saída do S5, no formato de ``contratos/subagentes/amigao_s5_regras_confianca.json``."""

    n_min: int
    confianca_agente: Nivel
    dados_insuficientes: bool
    fora_faixa: bool
    sinal_pesa: bool
    motivos: tuple[str, ...]
    preco_alvo: Decimal | None
    motivo_preco_alvo: str | None
    base_n: int
    data_referencia: date
    #: Nível de ``n_min`` antes dos tetos. Fora do contrato, para o Montador de Card.
    confianca_por_n: Nivel = "baixa"
    #: Tetos que se aplicaram. Fora do contrato, para o Montador de Card.
    tetos: tuple[Teto, ...] = ()

    @property
    def limites_ativos(self) -> dict[str, bool]:
        return {"fora_faixa": self.fora_faixa, "sinal_pesa": self.sinal_pesa}

    def como_dict(self) -> dict[str, Any]:
        return {
            "n_min": self.n_min,
            "confianca_agente": self.confianca_agente,
            "dados_insuficientes": self.dados_insuficientes,
            "limites_ativos": self.limites_ativos,
            "motivos": list(self.motivos),
            "preco_alvo": None if self.preco_alvo is None else format(self.preco_alvo, "f"),
            "motivo_preco_alvo": self.motivo_preco_alvo,
            "base_preco_alvo": {
                "n": self.base_n,
                "data_referencia": self.data_referencia.isoformat(),
            },
        }


def _menor(niveis: Sequence[Nivel]) -> Nivel:
    return min(niveis, key=_ORDEM.index)


def _tetos(
    benchmark: ResultadoBenchmark | None,
    frete: ResultadoFrete | None,
    risco: ResultadoRisco | None,
) -> tuple[Teto, ...]:
    """Um teto por entrada ausente ou com dados insuficientes, na ordem S2, S3, S4."""
    insuficiente: dict[Origem, bool | None] = {
        "benchmark": None if benchmark is None else benchmark.dados_insuficientes,
        "frete": None if frete is None else frete.amostra_baixa,
        "risco": None if risco is None else risco.dados_insuficientes,
    }
    tetos: list[Teto] = []
    for origem in _ORIGENS:
        estado = insuficiente[origem]
        if estado is None:
            tetos.append(Teto(origem, "ausente", TETO_ENTRADA_AUSENTE))
        elif estado:
            tetos.append(Teto(origem, "dados_insuficientes", TETO_DADOS_INSUFICIENTES))
    return tuple(tetos)


def _motivos(risco: ResultadoRisco | None, tetos: Sequence[Teto], por_n: Nivel) -> tuple[str, ...]:
    motivos: list[str] = []
    if (
        risco is not None
        and risco.agregado.classe == "alta"
        and risco.agregado.confianca_rota == "baixa"
    ):
        motivos.append(MOTIVO_RISCO_ALTO_CONFIANCA_BAIXA)
    motivos += [_MOTIVO_AUSENTE[t.origem] for t in tetos if t.motivo == "ausente"]
    motivos += [_MOTIVO_INSUFICIENTE[t.origem] for t in tetos if t.motivo == "dados_insuficientes"]
    if por_n == "baixa" and not tetos:
        motivos.append(MOTIVO_AMOSTRA_PEQUENA)
    return tuple(motivos[:MAX_MOTIVOS])


def _conferir_data(
    data_referencia: date,
    benchmark: ResultadoBenchmark | None,
    frete: ResultadoFrete | None,
    risco: ResultadoRisco | None,
) -> None:
    entradas = (benchmark, frete, risco)
    if any(e is not None and e.data_referencia != data_referencia for e in entradas):
        raise ValueError("S2, S3 e S4 devem usar a mesma Data_Referencia do S5")


def calcular_confianca(
    benchmark: ResultadoBenchmark | None,
    frete: ResultadoFrete | None,
    risco: ResultadoRisco | None,
    *,
    limiares: LimiaresConfianca,
    data_referencia: date,
) -> ResultadoConfianca:
    """Regras_Confianca sobre as saídas de S2, S3 e S4. ``None`` é entrada ausente."""
    _conferir_data(data_referencia, benchmark, frete, risco)
    ns = (
        0 if benchmark is None else benchmark.n,
        0 if frete is None else frete.n,
        0 if risco is None else risco.agregado.n,
    )
    n_min = min(ns)
    por_n = limiares.nivel(n_min)
    tetos = _tetos(benchmark, frete, risco)
    confianca = _menor([por_n, *(t.nivel for t in tetos)])
    posicao = None if benchmark is None else benchmark.posicao
    return ResultadoConfianca(
        n_min=n_min,
        confianca_agente=confianca,
        dados_insuficientes=bool(tetos),
        fora_faixa=posicao is not None and posicao != "dentro_da_faixa",
        sinal_pesa=False if frete is None else frete.sinal_pesa,
        motivos=_motivos(risco, tetos, por_n),
        preco_alvo=None if benchmark is None else benchmark.preco_alvo,
        motivo_preco_alvo=(
            "dados_insuficientes" if benchmark is None else benchmark.motivo_preco_alvo
        ),
        base_n=ns[0],
        data_referencia=data_referencia,
        confianca_por_n=por_n,
        tetos=tetos,
    )


def executar(
    benchmark: ResultadoBenchmark | None,
    frete: ResultadoFrete | None,
    risco: ResultadoRisco | None,
    *,
    limiares: LimiaresConfianca,
    data_referencia: date,
) -> ResultadoConfianca:
    """S5 do pipeline do Amigão. Mesmo cálculo de ``calcular_confianca``, com o nome dos demais."""
    return calcular_confianca(
        benchmark, frete, risco, limiares=limiares, data_referencia=data_referencia
    )
