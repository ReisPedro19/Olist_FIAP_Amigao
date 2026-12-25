"""Raiz de composição do chat (tarefa 18.16; ADR-008; Req 39.1, 39.2, 41.14, 46.2).
Quais agentes têm chat, o padrão sem fonte do Mercado e a caixa do Reviews ligada ao
``ServicoCasos`` (mesma fonte e mesma ordem da tela de casos).
"""

from __future__ import annotations

from olist.agentes.mercado.chat import FonteMercadoSemAnalise
from olist.composicao import montar_servico_chat
from olist.llm.adaptadores.simulado import AdaptadorSimulado
from olist.llm.gateway import GatewayLLM
from olist.nucleo.acoes import RepositorioCardsEmMemoria
from olist.nucleo.caixa_do_chat import CaixaDoServicoCasos
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.api.apoio_amigao import DATA_REFERENCIA, INSTANTE, SELLER, configuracao_amigao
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


def test_tem_chat_o_amigao_o_mercado_e_o_reviews_e_a_reativacao_fica_para_a_20_7() -> None:
    assert sorted(_servico()) == ["amigao", "mercado", "reviews_alertas"]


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
