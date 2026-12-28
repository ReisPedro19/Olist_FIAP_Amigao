"""Parâmetros do Reviews por ``versao_config`` (tarefa 17.4; Req 30.7, 48.2).

O pipeline (``agentes.reviews.pipeline``) não lê configuração: recebe ``ParametrosReviews``. Esta
função liga as duas pontas. Dada a versão que o Orquestrador fixou no envelope, devolve os
parâmetros daquela versão, e não os da vigente agora, para uma Recarga_Quente no meio da execução
não misturar duas configurações no mesmo Card. O detector de padrão lê os limiares da versão
vigente na hora da varredura, então muda quando a configuração muda (R-10, F-D3).
"""

from __future__ import annotations

from collections.abc import Callable

from olist.agentes.reviews.pipeline import AGENTE_ID, ParametrosReviews
from olist.agentes.reviews.s3_classificador import SUBAGENTE_ID as SUBAGENTE_S3
from olist.agentes.reviews.s6_redator import SUBAGENTE_ID as SUBAGENTE_S6
from olist.nucleo.configuracao.recarga import ConfiguracaoViva


def parametros_da_versao(
    configuracao: ConfiguracaoViva, termos_proibidos: tuple[str, ...] = ()
) -> Callable[[int], ParametrosReviews]:
    """Função ``versao -> ParametrosReviews`` para o Agente e o detector do Reviews."""

    def obter(versao: int) -> ParametrosReviews:
        fotografia = configuracao.na_versao(versao)
        return ParametrosReviews.de_configuracao(
            fotografia.valores_llm(AGENTE_ID),
            fotografia.perfis(),
            termos_proibidos,
            valores_subagentes={
                sub: fotografia.valores_llm(sub) for sub in (SUBAGENTE_S3, SUBAGENTE_S6)
            },
        )

    return obter


def parametros_vigentes(
    configuracao: ConfiguracaoViva, termos_proibidos: tuple[str, ...] = ()
) -> Callable[[], ParametrosReviews]:
    """Parâmetros da versão vigente no momento da chamada (usado por ``gerar_rascunho``)."""
    por_versao = parametros_da_versao(configuracao, termos_proibidos)
    return lambda: por_versao(configuracao.vigente().versao)
