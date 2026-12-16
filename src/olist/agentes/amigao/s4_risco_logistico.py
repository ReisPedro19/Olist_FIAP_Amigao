"""Amigão S4 Risco_Logistico: Subagente_SQL com cache de 12 h e sinal ``risco_logistico_alto``.

Contrato de saída: ``contratos/subagentes/amigao_s4_risco_logistico.json``. Requisitos: 6.1, 6.3 a
6.7, 6.9, 20.2 e 9.6, com o ajuste R-01 (27 rotas e agregado ponderado, decisão F-D6). A entrada
é o resultado do S1 (``valido`` ou ``com_avisos``).

**Onde está o cálculo.** Contagens, atrasos e prazo médio saem do SQL
``olist/dados/sql/amigao_risco_logistico.sql``, que lê só as visões do Amigão. Este módulo não abre
DuckDB: recebe uma ``FonteConsulta``, como o S3. Taxas, classes, confiança e agregado são REGRA,
em ``Fraction``, para que as bordas (5% e 15%) sejam exatas. Nenhum número vem de LLM.

**27 rotas (Req 6.5).** Uma rota por UF de destino, todas com a UF de origem do vendedor (o
formulário não tem destino, R-01). A saída sempre traz as 27 UFs, na ordem do contrato.

**Atraso (Req 6.2).** Atraso_Operacional (``dias_diff >= 1``), não o Atraso_KPI. Pedido com entrega
ou estimativa nula, ou inconsistente (entrega antes da compra), fica fora de ``prob_atraso`` e do
prazo (Req 6.8, 6.9, 27.8). Janela: 12 meses antes da Data_Referencia, como ``v_rota_p95``.

**Classes (Req 6.3, 6.4).** ``prob_atraso`` até ``prob_atraso_media`` é ``baixa``, até
``prob_atraso_alta`` é ``media`` e acima é ``alta``. A confiança da rota é ``alta`` com ``n`` a
partir de ``rota_alta``, ``media`` a partir de ``rota_media`` e ``baixa`` abaixo. Os quatro valores
vêm de ``config/agentes/amigao.yaml`` (``risco`` e ``confianca``) e são argumentos obrigatórios.

**Rota sem dados (Req 6.6).** ``prob_atraso`` 0, classe e confiança ``baixa`` e aviso
``rota_sem_dados``. Com ``n`` entre 1 e ``rota_media - 1`` o risco é calculado, com confiança
``baixa`` e aviso ``amostra_baixa``.

**Agregado ponderado (R-01, F-D6).** ``prob_atraso_ponderada`` é ``soma(peso_uf * prob_uf)``
dividido por ``soma(peso_uf)``, com ``peso_uf`` igual aos pedidos distintos da categoria com
destino na UF, na mesma janela (todas as origens), e não a média simples das taxas.
Premissas (a confirmar com o product-owner): só entram as UFs com rota com dados (``n > 0``) e
peso positivo, porque rota sem dados não tem taxa e tratá-la como 0 puxaria o agregado para
baixo. ``agregado.n`` é a soma dos ``n`` dessas rotas. A classe e a confiança do agregado usam
os mesmos limiares das rotas.

**Dados insuficientes (Req 26.4, 7.3).** O agregado com confiança ``baixa`` (``n`` abaixo de
``rota_media``) marca ``dados_insuficientes`` e ``motivo`` (``sem_dados`` ou
``amostra_insuficiente``), atributos que o contrato não tem (``additionalProperties`` falso), como
no S3. Nesse caso nunca há sinal.

**Sinal (Req 20.2).** ``risco_logistico_alto`` sai uma vez por execução, só quando
``agregado.classe = "alta"`` e a amostra é suficiente. O agente não importa o Barramento: usa a
função ``emitir_sinal`` que o Orquestrador injeta, que completa ``data_referencia``,
``versao_config`` e ``correlacao``. O payload não tem PII: só ``seller_id``, categoria, UFs, classe,
confiança, ``id_formulario`` e ``valido_ate`` (Data_Referencia mais a validade da configuração). A
emissão não atrasa nem derruba o resultado: uma falha vira ``sinal_emitido = False``.

**Cache de 12 h (Req 6.7).** Guarda as linhas do SQL, que dependem só de origem, categoria,
Data_Referencia e janela. Entra por injeção (``cache``): as camadas do ADR-003 não deixam
``agentes`` importar ``dados.cache``. Quem monta a aplicação passa um
``CacheTTL(ttl=timedelta(hours=TTL_CACHE_HORAS), relogio=...)``. O sinal não passa pelo cache.
Sem relógio e sem data atual aqui: a Data_Referencia é argumento.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from typing import Any, Final, Literal, Protocol, TypeVar

from olist.agentes.amigao.s1_normalizador import ResultadoNormalizacao
from olist.dados.repositorio import FonteConsulta

T = TypeVar("T")

#: Req 6.1: janela da rota, em meses antes da Data_Referencia. Não é parâmetro calibrável.
JANELA_MESES: Final = 12
#: Req 6.7: validade do cache. Fixa na spec, então não é parâmetro calibrável.
TTL_CACHE_HORAS: Final = 12
CONSULTA: Final = "amigao_risco_logistico"
PONDERACAO: Final = "participacao_pedidos_categoria_por_uf"

#: Req 6.5: as 27 UFs de destino, na ordem do contrato do S4.
UFS_DESTINO: Final[tuple[str, ...]] = (
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA",
    "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO",
)  # fmt: skip

#: Status do ``ResultadoSinal`` do Barramento em que o sinal não foi aceito.
STATUS_SEM_ENTREGA: Final = frozenset({"rejeitado", "falhou"})

Nivel = Literal["baixa", "media", "alta"]
MotivoInsuficiente = Literal["sem_dados", "amostra_insuficiente"]
AvisoRota = Literal["rota_sem_dados", "amostra_baixa"]

_UM: Final = Decimal("1")
_QUATRO: Final = Decimal("0.0001")


class ErroRisco(RuntimeError):
    """Resultado do SQL inconsistente."""


class CacheEstatisticas(Protocol):
    """O que o S4 precisa do cache. ``olist.dados.cache.CacheTTL`` cumpre este contrato."""

    def obter_ou_calcular(self, chave: Hashable, calcular: Callable[[], T]) -> T: ...


#: Função que o Orquestrador injeta (``olist.nucleo.orquestrador.EmitirSinal``). Repetida aqui
#: porque ``agentes`` não importa ``nucleo`` (ADR-003).
EmitirSinal = Callable[[Mapping[str, Any]], Any]


@dataclass(frozen=True)
class LimiaresRisco:
    """Limiares da Configuracao_Agente do Amigão (``risco`` e ``confianca``).

    ``prob_atraso_media`` e ``prob_atraso_alta`` são proporções de 0 a 1 (Req 6.3). Os valores
    entram como ``Fraction`` do texto decimal, para o limiar ser exato (0.05 é 1/20).
    """

    prob_atraso_media: Fraction
    prob_atraso_alta: Fraction
    rota_alta: int
    rota_media: int

    @classmethod
    def de_configuracao(
        cls, *, prob_atraso_media: float, prob_atraso_alta: float, rota_alta: int, rota_media: int
    ) -> LimiaresRisco:
        return cls(
            Fraction(str(prob_atraso_media)),
            Fraction(str(prob_atraso_alta)),
            rota_alta,
            rota_media,
        )

    def __post_init__(self) -> None:
        if not 0 <= self.prob_atraso_media < self.prob_atraso_alta <= 1:
            raise ValueError("limiares de risco devem cumprir 0 <= media < alta <= 1")
        if not 1 <= self.rota_media <= self.rota_alta:
            raise ValueError("limiares de confiança da rota devem cumprir 1 <= media <= alta")

    def classe(self, prob: Fraction) -> Nivel:
        """Req 6.3: até o limiar médio é baixa, até o alto é média, acima é alta."""
        if prob <= self.prob_atraso_media:
            return "baixa"
        return "media" if prob <= self.prob_atraso_alta else "alta"

    def confianca(self, n: int) -> Nivel:
        """Req 6.4: ``n`` a partir de ``rota_alta`` é alta, de ``rota_media`` é média."""
        if n >= self.rota_alta:
            return "alta"
        return "media" if n >= self.rota_media else "baixa"


@dataclass(frozen=True)
class EstatisticasRota:
    """Uma linha do SQL: é o que o cache guarda. Sem identificador de cliente."""

    uf_destino: str
    n: int
    atrasados: int
    prazo_medio_dias: float | None
    pedidos_categoria: int


@dataclass(frozen=True)
class Rota:
    uf_destino: str
    prazo_medio_dias: float
    prob_atraso: Fraction
    classe: Nivel
    confianca_rota: Nivel
    n: int
    aviso: AvisoRota | None


@dataclass(frozen=True)
class Agregado:
    prob_atraso_ponderada: Fraction
    classe: Nivel
    confianca_rota: Nivel
    n: int


@dataclass(frozen=True)
class ResultadoRisco:
    """Saída do S4, no formato de ``contratos/subagentes/amigao_s4_risco_logistico.json``."""

    uf_origem: str
    agregado: Agregado
    rotas: tuple[Rota, ...]
    destinos_alto_risco: tuple[str, ...]
    data_referencia: date
    dados_insuficientes: bool
    motivo: MotivoInsuficiente | None = None
    sinal_emitido: bool = False

    @property
    def publica_sinal(self) -> bool:
        """Req 20.2: agregado ``alta`` com amostra suficiente."""
        return self.agregado.classe == "alta" and not self.dados_insuficientes

    def como_dict(self) -> dict[str, Any]:
        return {
            "uf_origem": self.uf_origem,
            "agregado": {
                "prob_atraso_ponderada": _proporcao(self.agregado.prob_atraso_ponderada),
                "classe": self.agregado.classe,
                "confianca_rota": self.agregado.confianca_rota,
                "n": self.agregado.n,
                "ponderacao": PONDERACAO,
            },
            "rotas": [
                {
                    "uf_destino": r.uf_destino,
                    "prazo_medio_dias": r.prazo_medio_dias,
                    "prob_atraso": _proporcao(r.prob_atraso),
                    "classe": r.classe,
                    "confianca_rota": r.confianca_rota,
                    "n": r.n,
                    "aviso": r.aviso,
                }
                for r in self.rotas
            ],
            "destinos_alto_risco": list(self.destinos_alto_risco),
            "data_referencia": self.data_referencia.isoformat(),
        }


def _proporcao(valor: Fraction) -> float:
    """Proporção com 4 casas, meio para cima. A classe usa o valor exato, não este."""
    exato = Decimal(valor.numerator) / Decimal(valor.denominator)
    return float(exato.quantize(_QUATRO, rounding=ROUND_HALF_UP))


def _prazo(valor: float | None) -> float:
    return (
        0.0 if valor is None else float(Decimal(str(valor)).quantize(Decimal("0.1"), ROUND_HALF_UP))
    )


def montar_rota(est: EstatisticasRota | None, uf: str, limiares: LimiaresRisco) -> Rota:
    """Rota da UF ``uf``. Sem linha ou com ``n = 0``: Req 6.6."""
    if est is None or est.n == 0:
        return Rota(uf, 0.0, Fraction(0), "baixa", "baixa", 0, "rota_sem_dados")
    prob = Fraction(est.atrasados, est.n)
    confianca = limiares.confianca(est.n)
    return Rota(
        uf_destino=uf,
        prazo_medio_dias=_prazo(est.prazo_medio_dias),
        prob_atraso=prob,
        classe=limiares.classe(prob),
        confianca_rota=confianca,
        n=est.n,
        aviso="amostra_baixa" if confianca == "baixa" else None,
    )


def agregar(rotas: Sequence[Rota], pesos: Mapping[str, int], limiares: LimiaresRisco) -> Agregado:
    """Agregado ponderado pelos pedidos da categoria por UF de destino (R-01, F-D6).

    Entram as rotas com ``n > 0`` e peso positivo. Sem nenhuma, o agregado é 0, ``baixa``, ``n`` 0.
    """
    entram = [r for r in rotas if r.n > 0 and pesos.get(r.uf_destino, 0) > 0]
    total = sum(pesos[r.uf_destino] for r in entram)
    if not entram:
        return Agregado(Fraction(0), "baixa", "baixa", 0)
    prob = sum((pesos[r.uf_destino] * r.prob_atraso for r in entram), Fraction(0)) / total
    n = sum(r.n for r in entram)
    return Agregado(prob, limiares.classe(prob), limiares.confianca(n), n)


def _estatisticas(linhas: list[dict[str, Any]]) -> tuple[EstatisticasRota, ...]:
    saida: list[EstatisticasRota] = []
    for linha in linhas:
        n = int(linha["n"])
        atrasados = int(linha["atrasados"])
        if atrasados > n or atrasados < 0 or n < 0:
            raise ErroRisco("o SQL devolveu atrasos fora de [0, n]")
        prazo = linha["prazo_medio_dias"]
        saida.append(
            EstatisticasRota(
                uf_destino=str(linha["uf_destino"]),
                n=n,
                atrasados=atrasados,
                prazo_medio_dias=None if prazo is None else float(prazo),
                pedidos_categoria=int(linha["pedidos_categoria"]),
            )
        )
    return tuple(saida)


def calcular_risco(
    estatisticas: Sequence[EstatisticasRota],
    *,
    uf_origem: str,
    limiares: LimiaresRisco,
    data_referencia: date,
) -> ResultadoRisco:
    """Parte REGRA do S4 sobre as linhas do SQL: 27 rotas, agregado e destinos de alto risco."""
    por_uf = {e.uf_destino: e for e in estatisticas if e.uf_destino in UFS_DESTINO}
    rotas = tuple(montar_rota(por_uf.get(uf), uf, limiares) for uf in UFS_DESTINO)
    pesos = {uf: e.pedidos_categoria for uf, e in por_uf.items()}
    agregado = agregar(rotas, pesos, limiares)
    alto = tuple(r.uf_destino for r in rotas if r.classe == "alta" and r.confianca_rota != "baixa")
    insuficiente = agregado.confianca_rota == "baixa"
    motivo: MotivoInsuficiente | None = None
    if insuficiente:
        motivo = "sem_dados" if agregado.n == 0 else "amostra_insuficiente"
    return ResultadoRisco(
        uf_origem=uf_origem,
        agregado=agregado,
        rotas=rotas,
        destinos_alto_risco=alto,
        data_referencia=data_referencia,
        dados_insuficientes=insuficiente,
        motivo=motivo,
    )


def avaliar_risco(
    fonte: FonteConsulta,
    *,
    categoria: str,
    uf_origem: str,
    data_referencia: date,
    limiares: LimiaresRisco,
    cache: CacheEstatisticas | None = None,
    janela_meses: int = JANELA_MESES,
) -> ResultadoRisco:
    """Risco das 27 rotas saindo de ``uf_origem`` e agregado ponderado pela ``categoria``.

    Não emite sinal: ``executar`` faz isso. Com ``cache``, as linhas do SQL são reaproveitadas
    por 12 h para a mesma origem, categoria, Data_Referencia e janela.
    """
    if janela_meses < 1:
        raise ValueError("janela_meses deve ser maior que zero")
    parametros: Mapping[str, object] = {
        "uf_origem": uf_origem,
        "categoria": categoria,
        "data_referencia": data_referencia,
        "janela_meses": janela_meses,
    }

    def calcular() -> tuple[EstatisticasRota, ...]:
        return _estatisticas(fonte.consultar(CONSULTA, parametros))

    if cache is None:
        est = calcular()
    else:
        chave = (CONSULTA, uf_origem, categoria, data_referencia, janela_meses)
        est = cache.obter_ou_calcular(chave, calcular)
    return calcular_risco(
        est, uf_origem=uf_origem, limiares=limiares, data_referencia=data_referencia
    )


def montar_sinal(
    resultado: ResultadoRisco,
    *,
    seller_id: str,
    categoria: str,
    id_formulario: str,
    validade_dias: int,
) -> dict[str, Any]:
    """Sinal parcial ``risco_logistico_alto`` (``contratos/sinais/risco_logistico_alto.json``).

    Sem ``data_referencia``, ``versao_config`` e ``correlacao``: o emissor do Orquestrador os
    completa. Sem PII (R-09: este sinal nem chega a citar cliente).
    """
    if validade_dias < 0:
        raise ValueError("validade_dias não pode ser negativa")
    return {
        "tipo": "risco_logistico_alto",
        "origem": "amigao",
        "destino": "detector_atraso",
        "payload": {
            "seller_id": seller_id,
            "categoria_canonica": categoria,
            "uf_origem": resultado.uf_origem,
            "classe": "alta",
            "confianca_rota": resultado.agregado.confianca_rota,
            "destinos_alto_risco": list(resultado.destinos_alto_risco),
            "id_formulario": id_formulario,
            "valido_ate": (resultado.data_referencia + timedelta(days=validade_dias)).isoformat(),
        },
    }


def executar(
    fonte: FonteConsulta,
    normalizado: ResultadoNormalizacao,
    *,
    data_referencia: date,
    limiares: LimiaresRisco,
    validade_sinal_dias: int,
    emitir_sinal: EmitirSinal,
    cache: CacheEstatisticas | None = None,
) -> ResultadoRisco:
    """S4 sobre a saída do S1. ``invalido`` e ``categoria_nao_mapeada`` não chegam (Req 3.4).

    Publica ``risco_logistico_alto`` uma vez, só com agregado ``alta`` e amostra suficiente
    (Req 20.2), sem esperar resposta e sem derrubar o resultado se a emissão falhar.
    """
    if normalizado.interrompe_cadeia or normalizado.categoria_canonica is None:
        raise ValueError("o S4 só roda sobre cadastro com status valido ou com_avisos")
    categoria = normalizado.categoria_canonica
    resultado = avaliar_risco(
        fonte,
        categoria=categoria,
        uf_origem=str(normalizado.original["uf_vendedor"]).strip().upper(),
        data_referencia=data_referencia,
        limiares=limiares,
        cache=cache,
    )
    if not resultado.publica_sinal:
        return resultado
    sinal = montar_sinal(
        resultado,
        seller_id=str(normalizado.original["seller_id"]),
        categoria=categoria,
        id_formulario=str(normalizado.original["id_formulario"]),
        validade_dias=validade_sinal_dias,
    )
    try:
        retorno = emitir_sinal(sinal)
    except Exception:  # a publicação não pode atrasar nem derrubar o Card (Req 20.2)
        return resultado
    # o Barramento não levanta: devolve ResultadoSinal com status "rejeitado" ou "falhou"
    if getattr(retorno, "status", None) in STATUS_SEM_ENTREGA:
        return resultado
    return replace(resultado, sinal_emitido=True)
