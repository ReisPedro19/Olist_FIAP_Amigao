"""Parâmetros do Amigão por ``versao_config`` (tarefas 13.3 e 13.10; Req 30.7, 48.2).

O pipeline (``agentes.amigao.pipeline``) e o histórico (``agentes.amigao.historico``) não leem
configuração: recebem ``ParametrosAmigao`` e ``LimiaresPadraoAmigao``. Estas funções ligam as
duas pontas. Dado o número da versão que o Orquestrador fixou no envelope, devolvem os valores
daquela versão, e não os da versão vigente agora, para uma Recarga_Quente no meio da execução não
misturar duas configurações no mesmo Card.
"""

from __future__ import annotations

from collections.abc import Callable

from olist.agentes.amigao.historico import LimiaresPadraoAmigao
from olist.agentes.amigao.pipeline import AGENTE_ID, ParametrosAmigao
from olist.agentes.amigao.s6_explicador import SUBAGENTE_ID as SUBAGENTE_S6
from olist.nucleo.configuracao.recarga import ConfiguracaoViva

BLOCO_PADRAO_RECORRENTE = "padrao_recorrente"


def parametros_da_versao(
    configuracao: ConfiguracaoViva, termos_proibidos: tuple[str, ...] = ()
) -> Callable[[int], ParametrosAmigao]:
    """Função ``versao -> ParametrosAmigao`` para o ``AgenteAmigao``."""

    def obter(versao: int) -> ParametrosAmigao:
        fotografia = configuracao.na_versao(versao)
        return ParametrosAmigao.de_configuracao(
            fotografia.valores_llm(AGENTE_ID),
            fotografia.perfis(),
            termos_proibidos,
            valores_subagentes={SUBAGENTE_S6: fotografia.valores_llm(SUBAGENTE_S6)},
        )

    return obter


def limiares_padrao_da_versao(
    configuracao: ConfiguracaoViva,
) -> Callable[[int], LimiaresPadraoAmigao]:
    """Função ``versao -> LimiaresPadraoAmigao`` (bloco ``padrao_recorrente`` do Amigão, F-D3)."""

    def obter(versao: int) -> LimiaresPadraoAmigao:
        valores = configuracao.na_versao(versao).efetiva(AGENTE_ID).valores
        return LimiaresPadraoAmigao.de_configuracao(valores[BLOCO_PADRAO_RECORRENTE])

    return obter
