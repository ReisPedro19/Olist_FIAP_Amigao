"""Montagem do Chat_Agente (tarefa 14.3; ADR-008): o ``ChatAgente`` de cada agente que tem chat.

Sem regra de negócio: constrói e liga por construtor, com os padrões de produção e argumentos
nomeados para o teste trocar qualquer peça. Têm perfil de chat o Amigão (14.3), o Mercado e o
Reviews + Alertas (18.16). A Reativação entra com o seu ``PerfilChat`` na 20.7: o agente fora do
mapa responde 404.
**Mercado.** O ranking vem da porta ``FonteMercado``. A raiz da aplicação a liga ao ranking que a
API do Mercado guarda (``montar_fonte_mercado``, tarefa 18.8). Sem ela, o padrão é
``FonteMercadoSemAnalise`` e o chat responde que ainda não há análise.
**Reviews.** A caixa de entrada vem da porta ``CaixaDeEntrada``. A raiz da aplicação a liga ao
``ServicoCasos`` (``nucleo.caixa_do_chat.CaixaDoServicoCasos``); sem ela, a caixa é vazia.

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
from olist.agentes.mercado.chat import (
    FonteMercado,
    FonteMercadoSemAnalise,
    card_do_ranking,
    perfil_do_mercado,
)
from olist.agentes.mercado.s4_explicador import AGENTE_ID as AGENTE_MERCADO
from olist.agentes.reviews.casos import AGENTE as AGENTE_REVIEWS
from olist.agentes.reviews.chat import (
    CaixaDeEntrada,
    CaixaSemCasos,
    card_da_caixa,
    perfil_do_reviews,
)
from olist.composicao.amigao import Conexao, montar_data_da_carga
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
    gateway: GatewayLLM,
    con: Conexao | None = None,
    data_referencia: Callable[[], date] | None = None,
    fonte_mercado: FonteMercado | None = None,
    caixa_reviews: CaixaDeEntrada | None = None,
) -> Mapping[str, ChatAgente]:
    """Chat de cada agente, por id, para ``criar_app(servico_chat=...)``.

    O ``gateway`` é obrigatório: quem compõe decide o provedor. Sem ``data_referencia``, vale a
    da carga em ``con``. O Card que o chat do Amigão lê é o último do seller no
    ``repositorio_cards``. O do Mercado e o do Reviews vêm das portas ``fonte_mercado`` e
    ``caixa_reviews``.
    """
    mercado = fonte_mercado if fonte_mercado is not None else FonteMercadoSemAnalise()
    caixa = caixa_reviews if caixa_reviews is not None else CaixaSemCasos()
    hoje = data_referencia if data_referencia is not None else lambda: montar_data_da_carga(con)
    return {
        AGENTE_AMIGAO: ChatAgente(
            perfil_do_amigao(),
            gateway=gateway,
            configuracao=montar_config_do_agente(configuracao, AGENTE_AMIGAO),
            fonte_card=lambda seller_id: repositorio_cards.ultimo_do_seller(
                seller_id, TIPO_CARD_AMIGAO
            ),
            log=log,
            data_referencia=hoje,
        ),
        AGENTE_MERCADO: ChatAgente(
            perfil_do_mercado(mercado),
            gateway=gateway,
            configuracao=montar_config_do_agente(configuracao, AGENTE_MERCADO),
            fonte_card=card_do_ranking(mercado),
            log=log,
            data_referencia=hoje,
        ),
        AGENTE_REVIEWS: ChatAgente(
            perfil_do_reviews(caixa),
            gateway=gateway,
            configuracao=montar_config_do_agente(configuracao, AGENTE_REVIEWS),
            fonte_card=card_da_caixa(caixa),
            log=log,
            data_referencia=hoje,
        ),
    }
