"""Mercado: portão de assinatura (R-12) e S1 Atualidade, Subagente_SQL (Req 16.1, 16.9, 42.5).
Contrato de saída do S1: ``contratos/subagentes/mercado_s1_atualidade.json`` (esquema da R-11).
**Portão de assinatura (R-12).** Antes do S1, ``verificar_assinatura`` confere em
``v_mercado_assinatura`` (a visão sobre ``sinteticos_assinatura``) se o seller é assinante do Olist
Plus na Data_Referencia: existe linha com ``ativo_desde <= ref`` e ``ativo_ate`` nulo ou
``>= ref``. Não assinante não roda o pipeline, e o Painel mostra "disponível para assinantes". O
portão não é um motivo de lista vazia: o contrato do S1 só tem os três motivos do critério 42.5.
**S1 (Req 16.1).** ``atualidade`` verifica, nesta ordem de precedência (design, Mercado; Req 42.5),
e devolve o primeiro motivo que vale:
1. ``sem_data_referencia``: a Data_Referencia não está configurada (nula);
2. ``sem_carga``: não há Carga_CSV concluída (identificador da carga ausente ou em branco);
3. ``amostra_insuficiente`` (Req 16.9): nenhum par (Categoria_Canonica, UF de destino) atinge a
   amostra mínima.
Com ``apto`` verdadeiro o motivo é nulo e ``candidatos_com_amostra`` é a quantidade de pares no
piso. O SQL só roda quando os dois primeiros motivos não valem, e nos dois primeiros
``candidatos_com_amostra`` é 0 (nenhuma estimativa, Req 26.4).
**Onde está o cálculo.** A contagem de pares sai do SQL ``olist/dados/sql/mercado_atualidade.sql``,
que lê só ``v_mercado_demanda``. Este módulo não abre DuckDB: recebe uma ``FonteConsulta`` do agente
``mercado``. A precedência e a decisão de aptidão são REGRA, sem LLM.
**Entradas de contexto.** ``data_referencia`` e ``ultima_carga_id`` são argumentos, lidos pela raiz
de composição da carga (``carga_meta`` na Vitrine). Nada aqui usa a data atual nem relógio.
**Limiar.** ``amostra_minima`` vem de ``limites.amostra_minima`` da Configuracao_Agente (herdado da
Global, Req 16.4, 48.2) e é argumento obrigatório, sem valor literal aqui.
Premissas, a confirmar com o product-owner:
- O n de um par é o número de pedidos ``delivered`` distintos nos 90 dias até a Data_Referencia, a
  mesma janela e o mesmo filtro do benchmark do Amigão. O S3 (tarefa 18.3) deve usar a mesma
  definição, para o S1 não declarar apto onde o S3 não acha candidato.
- Sem Data_Referencia o portão não consegue conferir a vigência. Ele só exige que o seller tenha
  linha de assinatura, e o S1 responde ``sem_data_referencia``. Seller sem linha é não assinante.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any, Final, Literal

from olist.dados.repositorio import FonteConsulta

CONSULTA: Final = "mercado_atualidade"
VISAO_ASSINATURA: Final = "v_mercado_assinatura"
#: Req 16.4: janela das métricas do Mercado, em dias antes da Data_Referencia. Não é calibrável.
JANELA_DIAS: Final = 90

Motivo = Literal["sem_data_referencia", "sem_carga", "amostra_insuficiente"]


class ErroAtualidade(RuntimeError):
    """Resultado do SQL ou da configuração fora do esperado."""


@dataclass(frozen=True)
class ParametrosAtualidade:
    """Parametro_Calibravel do S1: ``limites.amostra_minima`` (30, herdado da Global)."""

    amostra_minima: int

    def __post_init__(self) -> None:
        if isinstance(self.amostra_minima, bool) or self.amostra_minima < 1:
            raise ValueError("amostra_minima deve ser inteiro maior ou igual a 1")

    @classmethod
    def de_valores(cls, valores: Mapping[str, Any]) -> ParametrosAtualidade:
        """Valores efetivos do Mercado (``ConfiguracaoEfetiva.valores``)."""
        try:
            return cls(int(valores["limites"]["amostra_minima"]))
        except (KeyError, TypeError, ValueError) as erro:
            raise ErroAtualidade("A configuração efetiva do Mercado está incompleta.") from erro


@dataclass(frozen=True)
class ResultadoPortao:
    """Resultado do portão de assinatura (R-12)."""

    seller_id: str
    assinante: bool
    plano: str | None

    def como_dict(self) -> dict[str, Any]:
        return {"seller_id": self.seller_id, "assinante": self.assinante, "plano": self.plano}


@dataclass(frozen=True)
class ResultadoAtualidade:
    """Saída do S1, no formato de ``contratos/subagentes/mercado_s1_atualidade.json``."""

    apto: bool
    data_referencia: date | None
    ultima_carga_id: str | None
    candidatos_com_amostra: int
    motivo: Motivo | None

    def como_dict(self) -> dict[str, Any]:
        return {
            "apto": self.apto,
            "data_referencia": None
            if self.data_referencia is None
            else self.data_referencia.isoformat(),
            "ultima_carga_id": self.ultima_carga_id,
            "candidatos_com_amostra": self.candidatos_com_amostra,
            "motivo": self.motivo,
        }


def _vigente(desde: date | None, ate: date | None, referencia: date | None) -> bool:
    if referencia is None:
        return True  # sem Data_Referencia não há como conferir a vigência (premissa no módulo)
    if desde is None or desde > referencia:
        return False
    return ate is None or ate >= referencia


def verificar_assinatura(
    fonte: FonteConsulta, seller_id: str, data_referencia: date | None
) -> ResultadoPortao:
    """Portão de assinatura (R-12): o seller é assinante do Olist Plus na Data_Referencia?

    Lê só ``v_mercado_assinatura``, filtrada por ``seller_id`` como parâmetro. A vigência usa a
    Data_Referencia, nunca a data atual. Com mais de uma linha, basta uma vigente (a de plano em
    ordem alfabética sai primeiro, para a saída ser determinística)."""
    if not isinstance(seller_id, str) or not seller_id:
        raise ValueError("seller_id deve ser texto não vazio")
    linhas = fonte.ler(VISAO_ASSINATURA, filtros={"seller_id": seller_id})
    for linha in sorted(linhas, key=lambda r: str(r["plano"])):
        if _vigente(linha["ativo_desde"], linha["ativo_ate"], data_referencia):
            return ResultadoPortao(seller_id, True, str(linha["plano"]))
    return ResultadoPortao(seller_id, False, None)


def atualidade(
    fonte: FonteConsulta,
    *,
    data_referencia: date | None,
    ultima_carga_id: str | None,
    parametros: ParametrosAtualidade,
) -> ResultadoAtualidade:
    """S1 Atualidade (Req 16.1, 16.9, 42.5): motivos na precedência
    ``sem_data_referencia``, ``sem_carga`` e ``amostra_insuficiente``."""
    carga = ultima_carga_id.strip() if isinstance(ultima_carga_id, str) else None
    carga = carga or None
    if data_referencia is None:
        return ResultadoAtualidade(False, None, ultima_carga_id, 0, "sem_data_referencia")
    if carga is None:
        return ResultadoAtualidade(False, data_referencia, None, 0, "sem_carga")
    linhas = fonte.consultar(
        CONSULTA,
        {
            "data_referencia": data_referencia,
            "janela_dias": JANELA_DIAS,
            "amostra_minima": parametros.amostra_minima,
        },
    )
    if len(linhas) != 1:
        raise ErroAtualidade("A consulta de atualidade deve devolver uma linha.")
    pares = int(linhas[0]["candidatos_com_amostra"])
    if pares < 1:
        return ResultadoAtualidade(False, data_referencia, carga, 0, "amostra_insuficiente")
    return ResultadoAtualidade(True, data_referencia, carga, pares, None)
