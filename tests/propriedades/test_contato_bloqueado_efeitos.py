"""Property 50 (parte do #324): contato bloqueado depois do Card nas ações do Reviews.

Feature: olist-ai-agents-marketplace, Property 50: com opt-out gravado fora do Card, ``aprovar``,
``editar`` e ``gerar_rascunho`` feitos com o Card antigo (que ainda mostra o contato liberado) são
recusados com 422 ``ACAO_NAO_PERMITIDA`` e motivo ``contato_bloqueado``, sem registrar o
tratamento, sem chamar o S6, sem gravar ``opt_out`` e sem guardar o ``id_acao``.

Relógio injetado, Modo_Simulado, sem rede e sem credenciais.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from olist.agentes.reviews import acoes as ac
from olist.agentes.reviews.rascunhos import GeradorRascunhos
from olist.agentes.reviews.s7_validador import ConfigValidadorReview, validar_rascunho
from olist.composicao.acoes import montar_efeito_acao
from olist.composicao.rascunhos import montar_efeito_gerar_rascunho
from olist.nucleo.acoes import CodigoErroAcao, EfeitoAcao, ErroAcao, PedidoAcao
from olist.nucleo.estados_card import PayloadAcao
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.agentes.test_reviews_acoes import CasosFalsos
from tests.nucleo.apoio_acoes import (
    INSTANTE,
    REVIEW,
    SELLER,
    USUARIO,
    UUIDS,
    exemplo,
    montar,
    recalcular,
)
from tests.nucleo.apoio_rascunhos import RedatorFalso

REF = date(2018, 8, 20)
PSEUDO = "cp1_9f2c4b7a1d3e5f60a8b9c0d1e2f30415"
TEXTO_EDITADO = "Olá. Já estamos cuidando do seu pedido."


class PoliticaEmMemoria:
    """``v_politica_contato`` e ``opt_out`` do teste: gravar um opt-out aparece na leitura."""

    def __init__(self, linhas: Sequence[Mapping[str, Any]]) -> None:
        self.linhas = [dict(linha) for linha in linhas]

    def registrar(
        self, *, cliente_pseudo: str, ts: datetime, origem: str, responsavel: str
    ) -> None:
        self.linhas.append(
            {
                "cliente_pseudo": cliente_pseudo,
                "opt_in": False,
                "opt_in_validade": None,
                "opt_out": True,
            }
        )

    def ler(
        self,
        visao: str,
        colunas: Sequence[str] | None = None,
        filtros: Mapping[str, object] | None = None,
    ) -> list[dict[str, Any]]:
        filtro = (filtros or {}).get("cliente_pseudo")
        return [dict(x) for x in self.linhas if x["cliente_pseudo"] == filtro]


def _linha_opt_in(validade: date | None, opt_in: bool) -> dict[str, Any]:
    return {
        "cliente_pseudo": PSEUDO,
        "opt_in": opt_in,
        "opt_in_validade": validade,
        "opt_out": False,
    }


linhas_previas = st.lists(
    st.builds(
        _linha_opt_in,
        validade=st.one_of(st.none(), st.dates(date(2018, 1, 1), date(2019, 12, 31))),
        opt_in=st.booleans(),
    ),
    max_size=3,
)


def _card_sem_rascunho() -> dict[str, Any]:
    card = exemplo(REVIEW)
    del card["corpo"]["rascunho"]
    return recalcular(card)


def _efeitos(
    politica: PoliticaEmMemoria, casos: CasosFalsos, redator: RedatorFalso
) -> dict[str, EfeitoAcao]:
    efeitos: dict[str, EfeitoAcao] = {
        tipo: montar_efeito_acao(efeito)  # type: ignore[arg-type]
        for tipo, efeito in ac.criar_efeitos(
            gravador=politica,
            casos=casos,
            instante=lambda: INSTANTE,
            fonte=politica,
            data_referencia=lambda: REF,
        ).items()
    }
    log = LogEstruturado(RepositorioLogEmMemoria(), relogio=lambda: INSTANTE)
    gerador = GeradorRascunhos(
        redigir=redator,
        validar=lambda r, *, order_id: validar_rascunho(
            r, ConfigValidadorReview(), order_id=order_id
        ),
        log=log,
        verificar_contato=lambda pseudo: ac.verificar_contato(politica, pseudo, REF),
    )
    efeitos["gerar_rascunho"] = montar_efeito_gerar_rascunho(gerador)
    return efeitos


# Feature: olist-ai-agents-marketplace, Property 50: contato bloqueado recusa aprovar, editar e
# gerar_rascunho com o Card antigo, sem efeito colateral.
@settings(max_examples=100, deadline=None)
@given(
    acao=st.sampled_from(["aprovar", "editar", "gerar_rascunho"]),
    previas=linhas_previas,
    origem=st.sampled_from(["cliente", "tom_agressivo"]),
)
def test_property_50_opt_out_fora_do_card_recusa_aprovar_editar_e_gerar_rascunho(
    acao: str, previas: list[dict[str, Any]], origem: str
) -> None:
    politica = PoliticaEmMemoria(previas)
    casos, redator = CasosFalsos(), RedatorFalso()
    card = _card_sem_rascunho() if acao == "gerar_rascunho" else exemplo(REVIEW)
    assert card["corpo"]["contato"]["bloqueio"] is None  # o Card antigo mostra contato liberado
    m = montar(cards=[card], efeitos=_efeitos(politica, casos, redator))
    # O opt-out chega por outro caminho, depois de o Card ser montado.
    politica.registrar(cliente_pseudo=PSEUDO, ts=INSTANTE, origem=origem, responsavel=SELLER)
    antes = list(politica.linhas)

    pedido = PedidoAcao(
        id_acao=UUIDS[0],
        tipo=acao,
        card_id=REVIEW,
        versao_card=int(card["versao_card"]),
        payload=PayloadAcao(texto_editado=TEXTO_EDITADO if acao == "editar" else None, preco=None),
        usuario_id=USUARIO,
        seller_id=SELLER,
        correlacao="c-p50",
    )
    try:
        m.servico.registrar(pedido)
    except ErroAcao as erro:
        assert erro.codigo is CodigoErroAcao.ACAO_NAO_PERMITIDA
        assert [d["motivo"] for d in erro.detalhes] == ["contato_bloqueado"]
    else:
        raise AssertionError("a ação com contato bloqueado foi aceita")

    assert casos.chamadas == [] and redator.contextos == []
    assert politica.linhas == antes
    assert m.card(REVIEW) == card
    assert m.entradas() == [] and len(m.acoes) == 0 and m.publicador.publicados == []
    assert m.acoes.obter(USUARIO, UUIDS[0]) is None
