"""Mercado S2 Perfil_Assinante, Subagente_SQL (Req 16.2, 16.3).

Contrato de saída: ``contratos/subagentes/mercado_s2_perfil_assinante.json`` (esquema da R-11).

**O que calcula (Req 16.2).** Para um assinante, na Data_Referencia: volume histórico por
Categoria_Canonica, ticket médio, ticket p75, mix de categoria e UF de destino e sazonalidade.
Os números vêm de quatro consultas registradas no repositório do agente ``mercado``
(``mercado_perfil_ticket``, ``_volume``, ``_mix`` e ``_sazonalidade``), que leem só
``v_mercado_demanda``. A visão não tem coluna de cliente, então o perfil não toca PII. Este
módulo não abre DuckDB e não usa LLM.

**Sazonalidade (Req 16.3).** Amplitude relativa = (máximo - mínimo) ÷ média mensal dos pedidos dos
12 meses civis completos antes do mês da Data_Referencia. A classe usa os limiares da
Configuracao_Agente (``sazonalidade.limiar_media`` e ``limiar_alta``, Req 48.2): acima de
``limiar_alta`` é ``alta``, de ``limiar_media`` a ``limiar_alta`` (inclusive) é ``media`` e abaixo
de ``limiar_media`` é ``baixa``. O SQL devolve total, máximo e mínimo mensais. A amplitude e a
classe são calculadas aqui com frações exatas (média = total ÷ 12), sem erro de ponto flutuante na
fronteira. O valor publicado é a amplitude arredondada a 4 casas, mas a classe usa o valor exato.

**Dados insuficientes (Req 26.4).** Sem pedido ``delivered`` do assinante até a Data_Referencia, ou
sem pedido nos 12 meses da janela, não há ticket nem média mensal para calcular. ``perfil`` devolve
``None`` e nunca uma estimativa. O contrato de saída não tem campo de motivo para esse caso.

**Entradas de contexto.** ``data_referencia`` é argumento obrigatório (o S1 já tratou a ausência) e
nenhuma consulta usa a data atual. O portão de assinatura (``verificar_assinatura`` do S1) roda
antes, no pipeline.

Premissas, a confirmar com o product-owner:
- Volume, ticket e mix usam toda a história do assinante até o fim do dia da Data_Referencia, só com
  pedidos ``delivered`` (mesmo filtro do S1 e do benchmark do Amigão). A janela de 90 dias é das
  métricas de mercado do S3, não do perfil.
- Ticket é o valor do pedido do assinante: soma de ``price`` dos itens dele no pedido, sem frete.
- Sazonalidade mede pedidos (não receita) por mês, na janela de 12 meses civis completos, e mês sem
  venda conta 0. Seller que começou a vender no meio da janela tem amplitude alta por isso.
- ``participacao`` do mix é pedidos do par ÷ soma dos pedidos de todos os pares. Pedido com itens de
  duas categorias conta em cada uma, e as participações somam 1.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from typing import Any, Final, Literal

from olist.dados.repositorio import FonteConsulta

CONSULTA_TICKET: Final = "mercado_perfil_ticket"
CONSULTA_VOLUME: Final = "mercado_perfil_volume"
CONSULTA_MIX: Final = "mercado_perfil_mix"
CONSULTA_SAZONALIDADE: Final = "mercado_perfil_sazonalidade"

#: Req 16.3 e design: janela da sazonalidade, em meses civis completos. Não é calibrável.
MESES_SAZONALIDADE: Final = 12

#: Casas decimais da amplitude relativa publicada.
CASAS_AMPLITUDE: Final = 4

Sazonalidade = Literal["baixa", "media", "alta"]


class ErroPerfil(RuntimeError):
    """Resultado do SQL ou da configuração fora do esperado."""


def _fracao(valor: Any, nome: str) -> Fraction:
    """Converte um número da configuração em fração exata, pelo texto (0.4 vira 2/5)."""
    if isinstance(valor, bool) or not isinstance(valor, (int, float, str)):
        raise ValueError(f"{nome} deve ser número")
    try:
        return Fraction(str(valor))
    except ValueError as erro:
        raise ValueError(f"{nome} deve ser número") from erro


@dataclass(frozen=True)
class ParametrosPerfil:
    """Parametros_Calibraveis do S2: ``sazonalidade.limiar_media`` (0,2) e ``limiar_alta`` (0,4)."""

    limiar_media: Fraction
    limiar_alta: Fraction

    def __post_init__(self) -> None:
        if not 0 < self.limiar_media < self.limiar_alta:
            raise ValueError("limiar_media deve ser positivo e menor que limiar_alta")

    @classmethod
    def de_valores(cls, valores: Mapping[str, Any]) -> ParametrosPerfil:
        """Valores efetivos do Mercado (``ConfiguracaoEfetiva.valores``)."""
        try:
            bloco = valores["sazonalidade"]
            return cls(
                _fracao(bloco["limiar_media"], "limiar_media"),
                _fracao(bloco["limiar_alta"], "limiar_alta"),
            )
        except (KeyError, TypeError, ValueError) as erro:
            raise ErroPerfil("A configuração efetiva do Mercado está incompleta.") from erro


def classificar_sazonalidade(amplitude: Fraction, parametros: ParametrosPerfil) -> Sazonalidade:
    """Classe da sazonalidade pela amplitude relativa exata (Req 16.3), nas fronteiras: acima do
    ``limiar_alta`` é ``alta``, de ``limiar_media`` a ``limiar_alta`` inclusive é ``media``."""
    if amplitude > parametros.limiar_alta:
        return "alta"
    if amplitude >= parametros.limiar_media:
        return "media"
    return "baixa"


def amplitude_relativa(pedidos_total: int, pedidos_max: int, pedidos_min: int) -> Fraction | None:
    """(máximo - mínimo) ÷ média mensal, com média = total ÷ 12. ``None`` sem pedido na janela."""
    if pedidos_total <= 0:
        return None
    return Fraction((pedidos_max - pedidos_min) * MESES_SAZONALIDADE, pedidos_total)


@dataclass(frozen=True)
class ResultadoPerfil:
    """Saída do S2, no formato de ``contratos/subagentes/mercado_s2_perfil_assinante.json``."""

    seller_id: str
    data_referencia: date
    volume_por_categoria: tuple[tuple[str, int], ...]
    ticket_medio: float
    ticket_p75: float
    sazonalidade: Sazonalidade
    amplitude_relativa: float
    mix: tuple[tuple[str, str, float], ...]

    def como_dict(self) -> dict[str, Any]:
        return {
            "seller_id": self.seller_id,
            "volume_por_categoria": [
                {"categoria": c, "pedidos": n} for c, n in self.volume_por_categoria
            ],
            "ticket_medio": self.ticket_medio,
            "ticket_p75": self.ticket_p75,
            "sazonalidade": self.sazonalidade,
            "amplitude_relativa": self.amplitude_relativa,
            "mix": [{"categoria": c, "uf": u, "participacao": p} for c, u, p in self.mix],
            "data_referencia": self.data_referencia.isoformat(),
        }


def _uma_linha(linhas: list[dict[str, Any]], consulta: str) -> dict[str, Any]:
    if len(linhas) != 1:
        raise ErroPerfil(f"A consulta {consulta} deve devolver uma linha.")
    return linhas[0]


def perfil(
    fonte: FonteConsulta,
    *,
    seller_id: str,
    data_referencia: date,
    parametros: ParametrosPerfil,
) -> ResultadoPerfil | None:
    """S2 Perfil_Assinante (Req 16.2, 16.3). ``None`` quando o assinante não tem pedido
    ``delivered`` até a Data_Referencia ou nos 12 meses da janela (dados insuficientes)."""
    if not isinstance(seller_id, str) or not seller_id:
        raise ValueError("seller_id deve ser texto não vazio")
    if not isinstance(data_referencia, date):
        raise ValueError("data_referencia deve ser uma data")
    base = {"seller_id": seller_id, "data_referencia": data_referencia}

    ticket = _uma_linha(fonte.consultar(CONSULTA_TICKET, base), CONSULTA_TICKET)
    if int(ticket["pedidos"]) < 1:
        return None
    sazonal = _uma_linha(
        fonte.consultar(CONSULTA_SAZONALIDADE, {**base, "meses": MESES_SAZONALIDADE}),
        CONSULTA_SAZONALIDADE,
    )
    amplitude = amplitude_relativa(
        int(sazonal["pedidos_total"]), int(sazonal["pedidos_max"]), int(sazonal["pedidos_min"])
    )
    if amplitude is None:
        return None
    volume = fonte.consultar(CONSULTA_VOLUME, base)
    mix = fonte.consultar(CONSULTA_MIX, base)
    return ResultadoPerfil(
        seller_id=seller_id,
        data_referencia=data_referencia,
        volume_por_categoria=tuple((str(r["categoria"]), int(r["pedidos"])) for r in volume),
        ticket_medio=float(ticket["ticket_medio"]),
        ticket_p75=float(ticket["ticket_p75"]),
        sazonalidade=classificar_sazonalidade(amplitude, parametros),
        amplitude_relativa=round(float(amplitude), CASAS_AMPLITUDE),
        mix=tuple((str(r["categoria"]), str(r["uf"]), float(r["participacao"])) for r in mix),
    )
