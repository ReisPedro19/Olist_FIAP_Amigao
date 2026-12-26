"""Reativação S2 Segmentacao, Subagente_SQL (tarefa 19.2; Req 18.9, 18.10, 18.11, 18.13).

Contrato de saída: ``contratos/subagentes/reativacao_s2_segmentacao.json``. Decisões e premissas:
``docs/decisoes/reativacao-s2-segmentacao.md``.

**Onde está o cálculo.** Duas consultas registradas no repositório do agente ``reativacao``:

- ``reativacao_segmentacao_categoria`` (uma linha por Categoria_Canonica): Janela_Tipica, com
  ``inicio_dias`` = round(p25) e ``fim_dias`` = round(p75) dos dias até a segunda compra, e a
  coorte histórica da propensão (``n_coorte`` e ``n_recompra``);
- ``reativacao_segmentacao_cliente`` (uma linha por Cliente_Unico): recência, frequência, valor
  (soma de ``payment_value``) e a mediana do valor da base inteira.

As duas leem só ``v_reativacao_pedido``, ``v_reativacao_item`` e ``v_reativacao_pagamento`` e
usam a mesma base do S1 (premissa P4 da 19.1): pedidos comprados até o fim do dia da
Data_Referencia, de qualquer status, e a categoria de um cliente é cada Categoria_Canonica da
primeira compra. Assim toda categoria que o S1 libera tem Janela_Tipica aqui. Nada lê
``review_score`` (18.13, Property 58).

**REGRA deste módulo.** Sem novo número de negócio, só classificação sobre os números do SQL:

- cluster RFM ``<recencia>_<valor>_valor``: ``recente`` quando a recência não passa do
  ``fim_dias`` da Janela_Tipica da categoria principal, ``antigo`` depois; ``alto`` quando o valor
  é maior ou igual à mediana da base, ``baixo`` abaixo. A frequência sai no resultado, mas não
  entra no nome: todo cliente que o S1 libera tem exatamente 1 compra (18.2);
- ``cohort_insuficiente`` (18.10) quando ``n_coorte < limites.amostra_minima`` (30, Req 48.2);
- ``score_propensao`` = ``n_recompra / n_coorte`` arredondado a 4 casas. Sem coorte (18.11) e com
  coorte insuficiente, o score é 0: abaixo da amostra mínima não há estimativa (Req 26.4).

**Entradas.** A categoria principal vem do S1 (P3), não é recalculada. O S2 segmenta os elegíveis
e também os bloqueados por ``reclamacao_em_aberto``, porque o S3 precisa da Janela_Tipica para
agendar a Segunda_Janela (18.5, 18.14). ``data_referencia`` é argumento obrigatório e nenhuma
consulta usa a data atual. Sem PII: o cliente aparece só como ``cliente_pseudo``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Final, Literal

from olist.agentes.comum.pseudonimo import PADRAO
from olist.agentes.reativacao.s1_elegibilidade import ResultadoElegibilidade
from olist.dados.repositorio import FonteConsulta

CONSULTA_CATEGORIA: Final = "reativacao_segmentacao_categoria"
CONSULTA_CLIENTE: Final = "reativacao_segmentacao_cliente"
#: Req 18.9: a coorte histórica mede a recompra entre 30 e 90 dias depois da primeira compra.
#: É a definição do requisito, não um limiar de decisão (premissa S2-P4).
COORTE_MIN_DIAS: Final = 30
COORTE_MAX_DIAS: Final = 90
#: Casas decimais do ``score_propensao`` publicado.
CASAS_SCORE: Final = Decimal("0.0001")

Recencia = Literal["recente", "antigo"]
Valor = Literal["alto", "baixo"]
#: Os quatro clusters possíveis, na ordem de exibição.
CLUSTERS: Final[tuple[str, ...]] = (
    "recente_alto_valor",
    "recente_baixo_valor",
    "antigo_alto_valor",
    "antigo_baixo_valor",
)


class ErroSegmentacao(RuntimeError):
    """Configuração, entrada ou resultado do SQL fora do esperado. Sem dado de cliente na
    mensagem."""


def _inteiro(valor: Any, nome: str, minimo: int) -> int:
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < minimo:
        raise ErroSegmentacao(f"{nome} deve ser inteiro maior ou igual a {minimo}.")
    return valor


@dataclass(frozen=True)
class ParametrosSegmentacao:
    """Parametro_Calibravel do S2: ``limites.amostra_minima`` (30, Req 18.10, 48.2)."""

    amostra_minima: int

    def __post_init__(self) -> None:
        _inteiro(self.amostra_minima, "amostra_minima", 1)

    @classmethod
    def de_valores(cls, valores: Mapping[str, Any]) -> ParametrosSegmentacao:
        """Valores efetivos da Reativação (``ConfiguracaoEfetiva.valores``)."""
        try:
            return cls(valores["limites"]["amostra_minima"])
        except (KeyError, TypeError) as erro:
            raise ErroSegmentacao(
                "A configuração efetiva não tem limites.amostra_minima."
            ) from erro


@dataclass(frozen=True)
class EstatisticaCategoria:
    """Uma linha de ``reativacao_segmentacao_categoria``."""

    categoria: str
    n_janela: int
    inicio_dias: int | None
    fim_dias: int | None
    n_coorte: int
    n_recompra: int

    @classmethod
    def de_linha(cls, linha: Mapping[str, Any]) -> EstatisticaCategoria:
        try:
            inicio, fim = linha["inicio_dias"], linha["fim_dias"]
            est = cls(
                categoria=str(linha["categoria_canonica"]),
                n_janela=_inteiro(linha["n_janela"], "n_janela", 0),
                inicio_dias=None if inicio is None else _inteiro(inicio, "inicio_dias", 0),
                fim_dias=None if fim is None else _inteiro(fim, "fim_dias", 0),
                n_coorte=_inteiro(linha["n_coorte"], "n_coorte", 0),
                n_recompra=_inteiro(linha["n_recompra"], "n_recompra", 0),
            )
        except KeyError as erro:
            raise ErroSegmentacao("A consulta por categoria devolveu linha inválida.") from erro
        com_janela = est.n_janela > 0
        if (est.inicio_dias is None) == com_janela or (est.fim_dias is None) == com_janela:
            raise ErroSegmentacao("Janela_Tipica incoerente com a contagem da categoria.")
        if (
            com_janela
            and est.inicio_dias is not None
            and est.fim_dias is not None
            and est.inicio_dias > est.fim_dias
        ):
            raise ErroSegmentacao("Janela_Tipica com início depois do fim.")
        if est.n_recompra > est.n_coorte:
            raise ErroSegmentacao("A coorte tem mais recompras do que clientes.")
        return est


@dataclass(frozen=True)
class FatosRfm:
    """Uma linha de ``reativacao_segmentacao_cliente``."""

    cliente_pseudo: str
    recencia_dias: int
    frequencia: int
    valor: Decimal
    mediana_valor: Decimal

    @classmethod
    def de_linha(cls, linha: Mapping[str, Any]) -> FatosRfm:
        try:
            valor, mediana = linha["valor"], linha["mediana_valor"]
            if not isinstance(valor, Decimal) or not isinstance(mediana, Decimal):
                raise ErroSegmentacao("O valor do RFM deve vir em DECIMAL.")
            return cls(
                cliente_pseudo=str(linha["cliente_pseudo"]),
                recencia_dias=_inteiro(linha["recencia_dias"], "recencia_dias", 0),
                frequencia=_inteiro(linha["frequencia"], "frequencia", 1),
                valor=valor,
                mediana_valor=mediana,
            )
        except KeyError as erro:
            raise ErroSegmentacao("A consulta por cliente devolveu linha inválida.") from erro


def classificar_rfm(recencia_dias: int, fim_dias: int, valor: Decimal, mediana: Decimal) -> str:
    """REGRA do cluster RFM: recência contra o fim da Janela_Tipica, valor contra a mediana."""
    recencia: Recencia = "recente" if recencia_dias <= fim_dias else "antigo"
    faixa: Valor = "alto" if valor >= mediana else "baixo"
    return f"{recencia}_{faixa}_valor"


def score_propensao(n_coorte: int, n_recompra: int, amostra_minima: int) -> tuple[float, bool]:
    """``(score, cohort_insuficiente)``. Sem coorte, ou coorte menor que ``amostra_minima``, o
    score é 0 (18.10, 18.11, 26.4). Senão, ``n_recompra / n_coorte`` com 4 casas, meio para
    cima."""
    insuficiente = n_coorte < amostra_minima
    if insuficiente or n_coorte == 0:
        return 0.0, insuficiente
    taxa = (Decimal(n_recompra) / Decimal(n_coorte)).quantize(CASAS_SCORE, ROUND_HALF_UP)
    return float(taxa), insuficiente


@dataclass(frozen=True)
class ResultadoSegmentacao:
    """Saída do S2. ``como_dict`` segue o contrato; os contadores vão só ao Log_Estruturado."""

    cliente_pseudo: str
    categoria_principal: str
    data_referencia: date
    cluster_rfm: str
    recencia_dias: int
    frequencia: int
    valor: Decimal
    score_propensao: float
    cohort_insuficiente: bool
    n_coorte: int
    n_recompra: int
    n_janela: int
    inicio_dias: int
    fim_dias: int

    def como_dict(self) -> dict[str, Any]:
        return {
            "cluster_rfm": self.cluster_rfm,
            "score_propensao": self.score_propensao,
            "cohort_insuficiente": self.cohort_insuficiente,
            "janela": {"inicio_dias": self.inicio_dias, "fim_dias": self.fim_dias},
        }


def segmentavel(resultado: ResultadoElegibilidade) -> bool:
    """O S2 segmenta os elegíveis e os bloqueados por ``reclamacao_em_aberto`` cuja categoria
    principal tem Janela_Tipica (o S3 agenda a Segunda_Janela deles). O bloqueado por reclamação
    sem categoria ou sem Janela_Tipica não tem Segunda_Janela e, como os demais excluídos, não
    segue no pipeline (D-19.6-1, Req 18.5, 18.6)."""
    return resultado.elegivel or resultado.reavaliar_na_segunda_janela


def estatisticas_por_categoria(
    fonte: FonteConsulta, data_referencia: date
) -> dict[str, EstatisticaCategoria]:
    """Janela_Tipica e coorte de cada Categoria_Canonica na Data_Referencia."""
    linhas = fonte.consultar(
        CONSULTA_CATEGORIA,
        {
            "data_referencia": data_referencia,
            "coorte_min_dias": COORTE_MIN_DIAS,
            "coorte_max_dias": COORTE_MAX_DIAS,
        },
    )
    estatisticas = [EstatisticaCategoria.de_linha(linha) for linha in linhas]
    return {e.categoria: e for e in estatisticas}


def segmentar(
    fonte: FonteConsulta,
    *,
    data_referencia: date,
    parametros: ParametrosSegmentacao,
    clientes: Iterable[ResultadoElegibilidade],
) -> tuple[ResultadoSegmentacao, ...]:
    """S2 Segmentacao (Req 18.9 a 18.11) dos ``clientes`` vindos do S1, em ordem de
    ``cliente_pseudo``. Recusa cliente que não é ``segmentavel`` ou sem categoria principal.

    Com um único cliente (gatilho ``pedido_entregue``), a consulta por cliente vai filtrada pelo
    pseudônimo, como parâmetro. A mediana do valor é sempre a da base inteira, então o resultado
    de um cliente não depende de quem mais foi segmentado."""
    if not isinstance(data_referencia, date) or isinstance(data_referencia, datetime):
        raise ValueError("data_referencia é obrigatória e deve ser uma data, sem hora")
    alvos: dict[str, str] = {}
    for r in clientes:
        if not segmentavel(r):
            raise ErroSegmentacao("O S2 recebeu um cliente excluído pelo S1.")
        if r.categoria_principal is None or not PADRAO.fullmatch(r.cliente_pseudo):
            raise ErroSegmentacao("O S2 recebeu um cliente sem categoria ou sem pseudônimo.")
        alvos[r.cliente_pseudo] = r.categoria_principal
    if not alvos:
        return ()
    categorias = estatisticas_por_categoria(fonte, data_referencia)
    unico = next(iter(alvos)) if len(alvos) == 1 else None
    linhas = fonte.consultar(
        CONSULTA_CLIENTE, {"data_referencia": data_referencia, "cliente_pseudo": unico}
    )
    fatos = {
        f.cliente_pseudo: f for f in map(FatosRfm.de_linha, linhas) if f.cliente_pseudo in alvos
    }
    resultados = []
    for pseudo in sorted(alvos):
        categoria = categorias.get(alvos[pseudo])
        rfm = fatos.get(pseudo)
        if categoria is None or categoria.inicio_dias is None or categoria.fim_dias is None:
            raise ErroSegmentacao("Categoria principal sem Janela_Tipica no S2.")
        if rfm is None:
            raise ErroSegmentacao("Cliente sem compra até a Data_Referencia no S2.")
        score, insuficiente = score_propensao(
            categoria.n_coorte, categoria.n_recompra, parametros.amostra_minima
        )
        resultados.append(
            ResultadoSegmentacao(
                cliente_pseudo=pseudo,
                categoria_principal=categoria.categoria,
                data_referencia=data_referencia,
                cluster_rfm=classificar_rfm(
                    rfm.recencia_dias, categoria.fim_dias, rfm.valor, rfm.mediana_valor
                ),
                recencia_dias=rfm.recencia_dias,
                frequencia=rfm.frequencia,
                valor=rfm.valor,
                score_propensao=score,
                cohort_insuficiente=insuficiente,
                n_coorte=categoria.n_coorte,
                n_recompra=categoria.n_recompra,
                n_janela=categoria.n_janela,
                inicio_dias=categoria.inicio_dias,
                fim_dias=categoria.fim_dias,
            )
        )
    return tuple(resultados)


def contagem_por_cluster(resultados: Iterable[ResultadoSegmentacao]) -> dict[str, int]:
    """Quantidade de clientes por cluster RFM, na ordem de ``CLUSTERS``. Só números."""
    contagem = dict.fromkeys(CLUSTERS, 0)
    for r in resultados:
        contagem[r.cluster_rfm] += 1
    return contagem
