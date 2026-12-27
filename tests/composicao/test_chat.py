"""Raiz de composição do chat (tarefas 18.16 e 20.7; ADR-008; Req 39.1, 39.2, 41.14, 43.11, 46.2).
Quais agentes têm chat, o padrão sem fonte do Mercado, a caixa do Reviews ligada ao
``ServicoCasos`` (mesma fonte e mesma ordem da tela de casos) e a fila da Reativação ligada ao
``ServicoReativacao`` (mesma leitura da tela, sem preparar mensagem).
"""

from __future__ import annotations

from olist.agentes.mercado.chat import FonteMercadoSemAnalise
from olist.agentes.reativacao.chat import (
    ITENS_NO_CONTEXTO,
    SEM_ANALISE,
    FonteReativacaoSemAnalise,
)
from olist.composicao import montar_servico_chat
from olist.composicao.chat import montar_fonte_reativacao
from olist.llm.adaptadores.simulado import AdaptadorSimulado
from olist.llm.gateway import GatewayLLM
from olist.nucleo.acoes import RepositorioCardsEmMemoria
from olist.nucleo.caixa_do_chat import CaixaDoServicoCasos
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.api.apoio_amigao import DATA_REFERENCIA, INSTANTE, SELLER, configuracao_amigao
from tests.api.apoio_reativacao import SELLER as SELLER_REATIVACAO
from tests.api.apoio_reativacao import (
    Cliente,
    FonteFalsa,
    configuracao_viva,
    montar,
    tratamento,
)
from tests.nucleo.apoio_casos import servico_casos_de_exemplo


def _servico(**extra: object) -> dict[str, object]:
    return dict(
        montar_servico_chat(
            configuracao=configuracao_amigao(),
            log=LogEstruturado(RepositorioLogEmMemoria(), relogio=lambda: INSTANTE),
            repositorio_cards=RepositorioCardsEmMemoria(),
            gateway=GatewayLLM({"simulado": AdaptadorSimulado()}),
            data_referencia=lambda: DATA_REFERENCIA,
            **extra,  # type: ignore[arg-type]
        )
    )


def test_tem_chat_os_quatro_agentes() -> None:
    """Req 39.1: Amigão (14.3), Mercado e Reviews (18.16) e Reativação (20.7)."""
    assert sorted(_servico()) == ["amigao", "mercado", "reativacao", "reviews_alertas"]


def test_sem_servico_o_chat_da_reativacao_diz_que_nao_ha_fila() -> None:
    assert FonteReativacaoSemAnalise().leitura(SELLER) is None
    resposta = _servico()["reativacao"].responder(  # type: ignore[attr-defined]
        seller_id=SELLER, mensagem="Quantos clientes estão na fila?", correlacao="c-1"
    )
    assert resposta.frases == SEM_ANALISE and resposta.cards == ()


def test_fonte_da_reativacao_le_o_resumo_e_a_fila_do_servico_sem_preparar_mensagem() -> None:
    """Req 39.4, 43.11, R-16: a mesma leitura da tela, o topo da fila na ordem da API, só o Card
    que já existe no ``RepositorioCards`` e nenhuma mensagem preparada pelo chat."""
    m = montar(FonteFalsa([Cliente(tratamento(n), recencia=20 + n) for n in range(7)]))
    fonte = montar_fonte_reativacao(m.servico, m.cards)
    antes = fonte.leitura(SELLER_REATIVACAO)
    assert antes is not None and antes.cards == ()
    assert antes.resumo["elegiveis"] == 7 and len(antes.elegiveis) == ITENS_NO_CONTEXTO
    pagina = m.servico.fila(
        SELLER_REATIVACAO, status="elegivel", limite=ITENS_NO_CONTEXTO, cursor=None, correlacao="c"
    )
    assert list(antes.elegiveis) == pagina["itens"]
    assert m.eventos("reativacao_mensagem_preparada") == []
    terceiro = pagina["itens"][2]["cliente_pseudo"]
    card = m.servico.mensagem(SELLER_REATIVACAO, terceiro, correlacao="c-abrir")
    depois = fonte.leitura(SELLER_REATIVACAO)
    assert depois is not None and [c["card_id"] for c in depois.cards] == [card["card_id"]]
    assert len(m.eventos("reativacao_mensagem_preparada")) == 1


def test_fonte_da_reativacao_sem_assinatura_ou_desabilitada_nao_tem_fila() -> None:
    """F-D2: quem não assina não tem fila. Agente desabilitado (409 na API) vira "sem fila"."""
    clientes = [Cliente(tratamento(0))]
    sem_assinatura = montar(FonteFalsa(clientes), assinantes=())
    assert (
        montar_fonte_reativacao(sem_assinatura.servico, sem_assinatura.cards).leitura(
            SELLER_REATIVACAO
        )
        is None
    )
    desligada = montar(FonteFalsa(clientes), configuracao=configuracao_viva(habilitado=False))
    assert (
        montar_fonte_reativacao(desligada.servico, desligada.cards).leitura(SELLER_REATIVACAO)
        is None
    )


def test_sem_fonte_o_chat_do_mercado_diz_que_nao_ha_analise() -> None:
    """Até a 18.8 ligar o pipeline do Mercado, a porta padrão nunca tem análise."""
    assert FonteMercadoSemAnalise().analise(SELLER) is None
    resposta = _servico()["mercado"].responder(  # type: ignore[attr-defined]
        seller_id=SELLER, mensagem="Quais são as oportunidades?", correlacao="c-1"
    )
    assert resposta.frases[0] == "Ainda não há oportunidades para explicar."
    assert resposta.cards == ()


def test_caixa_do_chat_usa_a_ordem_e_as_contagens_do_servico_de_casos() -> None:
    servico = servico_casos_de_exemplo()
    caixa = CaixaDoServicoCasos(servico)
    ordem_da_tela = [c["card_id"] for c in servico.listar(seller_id="seller_001").itens]
    assert [c["card_id"] for c in caixa.casos("seller_001", 10)] == ordem_da_tela
    assert caixa.total("seller_001") == 2
    assert caixa.total("seller_001", severidade="alta") == 1
    assert caixa.total("seller_001", status="escalado") == 1
    assert caixa.total("seller_001", severidade="baixa") == 0
    assert caixa.casos("seller_002", 10)[0]["seller_id"] == "seller_002"
    assert caixa.total("seller_inexistente") == 0
