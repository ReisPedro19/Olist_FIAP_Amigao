"""Apoio dos testes do chat da Reativação (tarefa 20.7).

``leitura`` monta à mão uma ``LeituraDaFila`` no formato que a API da Reativação (20.4) entrega
(``ResumoReativacao`` e ``ItemFilaReativacao``), e o Card citado vem do exemplo
``reativacao_mensagem`` de ``contratos/esquema_card/card.json``. ``montar_reativacao`` liga o perfil
ao motor comum com a fonte simulada. ``montar_sobre_o_servico`` liga ao ``ServicoReativacao`` real
de ``tests/api/apoio_reativacao.py`` (pipeline S1 a S6 e Grupo_Controle de verdade). Sem rede, sem
credencial e com a Data_Referencia injetada.
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from olist.agentes.comum.chat import ChatAgente
from olist.agentes.reativacao.chat import (
    FonteReativacao,
    FonteReativacaoSimulada,
    LeituraDaFila,
    card_da_fila,
    perfil_da_reativacao,
)
from olist.agentes.reativacao.pipeline import AGENTE_ID
from olist.composicao.chat import montar_config_do_agente, montar_fonte_reativacao
from olist.dados.categoria_canonica import ler_nomes
from olist.llm.gateway import ConfigLLM
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.agentes.apoio_chat_areas import EXEMPLOS, AdaptadorEspiao, Area, _gateway
from tests.api import apoio_reativacao as reativacao
from tests.api.apoio_amigao import SELLER

#: Pseudônimos de exemplo da fila (formato ``cp1_`` mais 32 hexadecimais).
PSEUDOS = tuple(f"cp1_{n:032x}" for n in range(1, 11))


def card_de_mensagem(card_id: str = "card-reativacao-0001", **corpo: Any) -> dict[str, Any]:
    exemplo = next(c for c in EXEMPLOS if c["tipo"] == "reativacao_mensagem")
    card = copy.deepcopy(exemplo)
    card["card_id"] = card_id
    card["seller_id"] = SELLER
    card["corpo"].update(corpo)
    return card


def resumo(
    *,
    elegiveis: int = 3,
    excluidos: int = 2,
    controle: int = 1,
    disponiveis: int | None = None,
    fechada: int = 1,
    limite: int = 0,
    por_motivo: Mapping[str, int] | None = None,
    por_estado: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    """``ResumoReativacao`` sem o cabeçalho (só quantidades)."""
    return {
        "seller_id": SELLER,
        "data_referencia": "2018-08-20",
        "assinante": True,
        "elegiveis": elegiveis,
        "excluidos": excluidos,
        "controle": controle,
        "por_motivo_exclusao": dict(
            por_motivo
            if por_motivo is not None
            else {"sem_opt_in": excluidos, "ja_comprou_mais_de_uma_vez": 0}
        ),
        "por_agendamento": {
            "mensagem_disponivel": elegiveis - fechada - limite
            if disponiveis is None
            else disponiveis,
            "janela_fechada": fechada,
            "ja_enviado_no_mes": limite,
        },
        "por_estado_mensagem": dict(
            por_estado if por_estado is not None else {"sem_mensagem": elegiveis}
        ),
    }


def elegivel(
    pseudo: str,
    *,
    card_id: str | None = None,
    estado: str | None = None,
    abertura: str = "2018-08-10",
    score: float = 0.3,
    agendamento: str | None = None,
    categoria: str = "cama_mesa_banho",
) -> dict[str, Any]:
    return {
        "cliente_pseudo": pseudo,
        "card_id": card_id,
        "estado": estado,
        "abertura_janela": abertura,
        "motivo_exclusao": None,
        "origem_exclusao": None,
        "categoria_principal": categoria,
        "cluster_rfm": "recente_alto_valor",
        "score_propensao": score,
        "janela": {"inicio_dias": 10, "fim_dias": 60},
        "motivo_agendamento": agendamento,
    }


def excluido(pseudo: str, motivo: str = "sem_opt_in", origem: str = "reativacao") -> dict[str, Any]:
    return {
        "cliente_pseudo": pseudo,
        "card_id": None,
        "estado": None,
        "abertura_janela": None,
        "motivo_exclusao": motivo,
        "origem_exclusao": origem,
        "categoria_principal": "beleza_saude",
    }


def leitura(
    *,
    itens: Sequence[Mapping[str, Any]] | None = None,
    fora: Sequence[Mapping[str, Any]] | None = None,
    cards: Sequence[Mapping[str, Any]] = (),
    **contagens: Any,
) -> LeituraDaFila:
    """Leitura com os ``itens`` elegíveis e os excluídos ``fora``; ``contagens`` vão ao resumo."""
    topo = (
        list(itens)
        if itens is not None
        else [
            elegivel(PSEUDOS[0], abertura="2018-08-10", score=0.3),
            elegivel(PSEUDOS[1], abertura="2018-08-15", score=0.2143),
            elegivel(PSEUDOS[2], abertura="2018-08-25", agendamento="janela_fechada"),
        ]
    )
    excluidos_ = (
        list(fora)
        if fora is not None
        else [excluido(PSEUDOS[3]), excluido(PSEUDOS[4], "reclamacao_em_aberto", "reviews_alertas")]
    )
    return LeituraDaFila(SELLER, resumo(**contagens), tuple(topo), tuple(excluidos_), tuple(cards))


def montar_reativacao(
    *,
    gateway: Any = None,
    adaptador: Any = None,
    fila: LeituraDaFila | None = None,
    sem_fila: bool = False,
    fonte: FonteReativacao | None = None,
    ia_habilitada: bool = True,
    configuracao: Callable[[], tuple[int, ConfigLLM]] | None = None,
) -> Area:
    viva = reativacao.configuracao_viva(ia_habilitada=ia_habilitada)
    simulada = FonteReativacaoSimulada()
    atual = fila if fila is not None else leitura()
    if not sem_fila:
        simulada.definir(atual)
    adaptador = adaptador or AdaptadorEspiao()
    repo_log = RepositorioLogEmMemoria()
    agente = ChatAgente(
        perfil_da_reativacao(ler_nomes()),
        gateway=_gateway(gateway, adaptador),
        configuracao=configuracao or montar_config_do_agente(viva, AGENTE_ID),
        fonte_card=card_da_fila(fonte if fonte is not None else simulada),
        log=LogEstruturado(repo_log, relogio=lambda: reativacao.INSTANTE),
        data_referencia=lambda: reativacao.REF,
    )
    citado = atual.cards[0] if atual.cards and not sem_fila else None
    return Area(agente, gateway, repo_log, dict(citado) if citado else None, adaptador)


def montar_sobre_o_servico(
    clientes: Sequence[reativacao.Cliente],
    *,
    gateway: Any = None,
    adaptador: Any = None,
    categorias: Sequence[reativacao.Categoria] | None = None,
) -> tuple[Area, reativacao.Montagem]:
    """Chat da Reativação sobre o ``ServicoReativacao`` real, pela fábrica da raiz de
    composição (``montar_fonte_reativacao``)."""
    fonte_falsa = (
        reativacao.FonteFalsa(list(clientes), tuple(categorias))
        if categorias is not None
        else reativacao.FonteFalsa(list(clientes))
    )
    montagem = reativacao.montar(fonte_falsa)
    area = montar_reativacao(
        gateway=gateway,
        adaptador=adaptador,
        fonte=montar_fonte_reativacao(montagem.servico, montagem.cards),
    )
    return area, montagem
