"""Parâmetros do Amigão por ``versao_config`` (tarefa 13.3; Req 30.7, 48.2).

O pipeline (``agentes.amigao.pipeline``) não lê configuração: recebe ``ParametrosAmigao``. Esta
função liga as duas pontas. Dado o número da versão que o Orquestrador fixou no envelope, devolve
os parâmetros daquela versão, e não os da versão vigente agora, para uma Recarga_Quente no meio da
execução não misturar duas configurações no mesmo Card.
"""

from __future__ import annotations

from collections.abc import Callable

from olist.agentes.amigao.pipeline import AGENTE_ID, ParametrosAmigao
from olist.nucleo.configuracao.recarga import ConfiguracaoViva


def parametros_da_versao(
    configuracao: ConfiguracaoViva, termos_proibidos: tuple[str, ...] = ()
) -> Callable[[int], ParametrosAmigao]:
    """Função ``versao -> ParametrosAmigao`` para o ``AgenteAmigao``."""

    def obter(versao: int) -> ParametrosAmigao:
        fotografia = configuracao.na_versao(versao)
        return ParametrosAmigao.de_configuracao(
            fotografia.valores_llm(AGENTE_ID), fotografia.perfis(), termos_proibidos
        )

    return obter
