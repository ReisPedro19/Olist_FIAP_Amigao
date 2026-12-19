"""Montagem do Chat_Agente (tarefa 14.3; ADR-008): o ``ChatAgente`` de cada agente que tem chat.

Sem regra de negócio: constrói e liga por construtor, com os padrões de produção e argumentos
nomeados para o teste trocar qualquer peça. Hoje só o Amigão tem perfil de chat. Cada agente novo
(Reviews + Alertas, Mercado, Reativação) entra com o seu ``PerfilChat`` no mapa devolvido, e a rota
já o atende: o agente fora do mapa responde 404.

O Gateway_LLM é o mesmo do pipeline do Amigão quando a raiz o passa: o Orcamento_LLM é por agente e
conta as chamadas da análise e as do chat juntas. A configuração é lida uma vez por mensagem, da
versão vigente, e a classificação do fluxo (``dado_sensivel``) é imposta pelo motor.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date
from operator import itemgetter

from olist.agentes.amigao.chat_amigao import TIPO_CARD as TIPO_CARD_AMIGAO
from olist.agentes.amigao.chat_amigao import perfil_do_amigao
from olist.agentes.amigao.pipeline import AGENTE_ID as AGENTE_AMIGAO
from olist.agentes.comum.chat import ChatAgente
from olist.composicao.amigao import Conexao, _data_da_carga
from olist.llm.adaptadores.simulado import AdaptadorSimulado
from olist.llm.gateway import ConfigLLM, GatewayLLM
from olist.nucleo.acoes import RepositorioCards
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.observabilidade.log_estruturado import LogEstruturado


def montar_config_do_agente(
    configuracao: ConfiguracaoViva, agente_id: str
) -> Callable[[], tuple[int, ConfigLLM]]:
    """``() -> (versao_config, ConfigLLM)`` do agente, na configuração vigente no momento da
    chamada. Mesma fonte do ``ParametrosAmigao``: ``valores_llm`` e os Perfis_LLM da versão."""

    def obter() -> tuple[int, ConfigLLM]:
        vigente = configuracao.vigente()
        perfis = vigente.perfis()
        por_id = dict(zip(map(itemgetter("id"), perfis), perfis, strict=True))
        return vigente.versao, ConfigLLM.de_valores(vigente.valores_llm(agente_id), por_id)

    return obter


def montar_servico_chat(
    *,
    configuracao: ConfiguracaoViva,
    log: LogEstruturado,
    repositorio_cards: RepositorioCards,
    con: Conexao | None = None,
    gateway: GatewayLLM | None = None,
    data_referencia: Callable[[], date] | None = None,
) -> Mapping[str, ChatAgente]:
    """Chat de cada agente, por id, para ``criar_app(servico_chat=...)``.

    Gateway: só o ``AdaptadorSimulado`` até haver provedor real. Sem ``data_referencia``, vale a
    da carga em ``con``. O Card que o chat lê é o último do seller no ``repositorio_cards``.
    """
    return {
        AGENTE_AMIGAO: ChatAgente(
            perfil_do_amigao(),
            gateway=gateway
            if gateway is not None
            else GatewayLLM({"simulado": AdaptadorSimulado()}),
            configuracao=montar_config_do_agente(configuracao, AGENTE_AMIGAO),
            fonte_card=lambda seller_id: repositorio_cards.ultimo_do_seller(
                seller_id, TIPO_CARD_AMIGAO
            ),
            log=log,
            data_referencia=data_referencia
            if data_referencia is not None
            else lambda: _data_da_carga(con),
        )
    }
