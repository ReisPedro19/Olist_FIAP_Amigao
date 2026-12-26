"""Montagem única da Fila de Análise Humana e do Barramento de Sinais (tarefa 13.10; ADR-008).

A aplicação tem uma Fila e um Barramento só. ``app_do_ambiente`` chama ``montar_barramento`` uma
vez e entrega os dois a ``montar_servico_reviews`` e a ``montar_servico_amigao``: o
``padrao_recorrente`` dos dois agentes cai na mesma Fila, e a consulta de padrão pendente (R-10)
vale entre eles (Req 20.3, 20.6). Sem regra de negócio: só constrói e liga.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from olist.nucleo.analise_humana import FilaAnaliseHumana, RepositorioAnaliseHumanaEmMemoria
from olist.nucleo.barramento import Barramento
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.observabilidade.log_estruturado import LogEstruturado, agora_utc


def montar_barramento(
    configuracao: ConfiguracaoViva,
    log: LogEstruturado,
    relogio: Callable[[], datetime] = agora_utc,
) -> tuple[FilaAnaliseHumana, Barramento]:
    """A Fila de Análise Humana (em memória) e o Barramento que entrega a ela, nessa ordem."""
    fila = FilaAnaliseHumana(RepositorioAnaliseHumanaEmMemoria(), log, relogio)
    return fila, Barramento(configuracao, log, fila)
