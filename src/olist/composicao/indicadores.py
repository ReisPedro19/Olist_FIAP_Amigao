"""Montagem de ``GET /v1/indicadores`` e ``GET /v1/inicio`` (tarefa 21.3; ADR-008).

Liga as fontes do ``ServicoIndicadores`` à conexão única, à configuração viva, ao repositório de
Cards e ao portão de assinatura do Mercado. Sem regra de negócio: cada função só lê as entradas e
chama a camada que calcula (``dados.indicadores``).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import date
from functools import partial
from typing import Any

from olist.api.rotas.contexto import AGENTES
from olist.api.rotas.indicadores import RepositorioCardsLido, ServicoIndicadores
from olist.dados.estado import data_referencia_da_carga
from olist.dados.indicadores import LinhaIndicador, indicadores, seller_na_carga
from olist.dados.transacao import com_cursor
from olist.nucleo.configuracao.heranca import ID_GLOBAL
from olist.nucleo.configuracao.recarga import ConfiguracaoViva

Conexao = Any


def montar_servico_indicadores(
    *,
    con: Conexao,
    configuracao: ConfiguracaoViva,
    repositorio_cards: RepositorioCardsLido,
    assinante: Callable[[str, date | None], bool],
    data_referencia: Callable[[], date | None] | None = None,
) -> ServicoIndicadores:
    """Fontes das duas rotas. A Data_Referencia é a da carga, salvo ``data_referencia``
    injetada. ``amostra_minima`` é a da Configuracao_Global vigente, lida a cada pedido."""
    fonte = data_referencia or (lambda: com_cursor(con, data_referencia_da_carga))

    def ler_indicadores(dia: date, mes: date) -> Sequence[LinhaIndicador]:
        limites = configuracao.vigente().efetiva(ID_GLOBAL).valores["limites"]
        return indicadores(con, dia, mes=mes, amostra_minima=int(limites["amostra_minima"]))

    def ler_habilitados() -> Mapping[str, bool]:
        vigente = configuracao.vigente()
        return dict(zip(AGENTES, map(vigente.esta_habilitado, AGENTES), strict=True))

    return ServicoIndicadores(
        data_referencia=fonte,
        indicadores=ler_indicadores,
        repositorio_cards=repositorio_cards,
        seller_existe=lambda seller_id: com_cursor(
            con, partial(seller_na_carga, seller_id=seller_id)
        ),
        assinante=assinante,
        habilitados=ler_habilitados,
    )
