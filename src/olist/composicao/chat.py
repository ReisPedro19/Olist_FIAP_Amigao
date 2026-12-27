"""Montagem do Chat_Agente (tarefa 14.3; ADR-008): o ``ChatAgente`` de cada agente que tem chat.

Sem regra de negócio: constrói e liga por construtor, com os padrões de produção e argumentos
nomeados para o teste trocar qualquer peça. Têm perfil de chat o Amigão (14.3), o Mercado e o
Reviews + Alertas (18.16) e a Reativação (20.7). Agente fora do mapa responde 404.
**Mercado.** O ranking vem da porta ``FonteMercado``. A raiz da aplicação a liga ao ranking que a
API do Mercado guarda (``montar_fonte_mercado``, tarefa 18.8). Sem ela, o padrão é
``FonteMercadoSemAnalise`` e o chat responde que ainda não há análise.
**Reviews.** A caixa de entrada vem da porta ``CaixaDeEntrada``. A raiz da aplicação a liga ao
``ServicoCasos`` (``nucleo.caixa_do_chat.CaixaDoServicoCasos``); sem ela, a caixa é vazia.
**Reativação.** A fila vem da porta ``FonteReativacao``. Com o ``servico_reativacao``, a porta é
``FonteReativacaoDoServico``: a mesma leitura de ``GET /v1/reativacao/resumo`` e ``/fila`` (S1 a
S3 e o Grupo_Controle sob demanda, como a tela; S4 a S6 nunca rodam pelo chat) e os Cards do
``repositorio_cards``. O ``ErroApi`` da leitura vira "sem fila". Sem serviço nem fonte, o padrão é
``FonteReativacaoSemAnalise``.

O Gateway_LLM é o mesmo do pipeline do Amigão quando a raiz o passa: o Orcamento_LLM é por agente e
conta as chamadas da análise e as do chat juntas. A configuração é lida uma vez por mensagem, da
versão vigente, e a classificação do fluxo (``dado_sensivel``) é imposta pelo motor.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date
from functools import partial
from operator import itemgetter
from typing import Any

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
from olist.agentes.reativacao.chat import (
    FonteReativacao,
    FonteReativacaoDoServico,
    FonteReativacaoSemAnalise,
    card_da_fila,
    perfil_da_reativacao,
)
from olist.agentes.reativacao.pipeline import AGENTE_ID as AGENTE_REATIVACAO
from olist.agentes.reviews.casos import AGENTE as AGENTE_REVIEWS
from olist.agentes.reviews.chat import (
    CaixaDeEntrada,
    CaixaSemCasos,
    card_da_caixa,
    perfil_do_reviews,
)
from olist.api.app import correlacao_aleatoria
from olist.api.erros import ErroApi
from olist.api.rotas.reativacao import ServicoReativacao
from olist.composicao.amigao import Conexao, montar_data_da_carga
from olist.dados.categoria_canonica import ler_nomes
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


def _ler_resumo(servico: ServicoReativacao, seller_id: str) -> dict[str, Any]:
    return servico.resumo(seller_id, correlacao=correlacao_aleatoria())


def _ler_fila(
    servico: ServicoReativacao, seller_id: str, status: str, limite: int
) -> dict[str, Any]:
    return servico.fila(
        seller_id, status=status, limite=limite, cursor=None, correlacao=correlacao_aleatoria()
    )


def montar_fonte_reativacao(
    servico: ServicoReativacao, repositorio_cards: RepositorioCards
) -> FonteReativacaoDoServico:
    """Fábrica real da porta ``FonteReativacao`` do chat (20.7): o resumo e o topo da fila que a
    API da Reativação guarda, e os Cards de mensagem que já existem. Só consulta."""
    return FonteReativacaoDoServico(
        ler_resumo=partial(_ler_resumo, servico),
        ler_fila=partial(_ler_fila, servico),
        ler_card=repositorio_cards.obter,
        erros=(ErroApi,),
    )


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
    servico_reativacao: ServicoReativacao | None = None,
    fonte_reativacao: FonteReativacao | None = None,
    nomes_categoria: Mapping[str, str] | None = None,
) -> Mapping[str, ChatAgente]:
    """Chat de cada agente, por id, para ``criar_app(servico_chat=...)``.

    O ``gateway`` é obrigatório: quem compõe decide o provedor. Sem ``data_referencia``, vale a
    da carga em ``con``. O Card que o chat do Amigão lê é o último do seller no
    ``repositorio_cards``. O do Mercado e o do Reviews vêm das portas ``fonte_mercado`` e
    ``caixa_reviews``. A fila da Reativação vem de ``fonte_reativacao`` ou, sem ela, do
    ``servico_reativacao``. ``nomes_categoria`` (padrão: ``ler_nomes()``) dá o nome legível das
    categorias da fila.
    """
    mercado = fonte_mercado if fonte_mercado is not None else FonteMercadoSemAnalise()
    caixa = caixa_reviews if caixa_reviews is not None else CaixaSemCasos()
    hoje = data_referencia if data_referencia is not None else lambda: montar_data_da_carga(con)
    fila: FonteReativacao = (
        fonte_reativacao
        if fonte_reativacao is not None
        else FonteReativacaoSemAnalise()
        if servico_reativacao is None
        else montar_fonte_reativacao(servico_reativacao, repositorio_cards)
    )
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
        AGENTE_REATIVACAO: ChatAgente(
            perfil_da_reativacao(nomes_categoria if nomes_categoria is not None else ler_nomes()),
            gateway=gateway,
            configuracao=montar_config_do_agente(configuracao, AGENTE_REATIVACAO),
            fonte_card=card_da_fila(fila),
            log=log,
            data_referencia=hoje,
        ),
    }
