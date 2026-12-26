"""Propriedades das ações do Mercado (tarefa 18.7): o trecho do Mercado da Property 56.
Requisitos: 17.6, 17.10 e 23.5. Tudo roda em Modo_Simulado, sem rede, sem credenciais e com o
instante injetado, com no mínimo 100 exemplos. As Properties 56 e F2 a F5 também rodam sobre o
cenário ``mercado`` de ``tests/geradores/acoes.py`` (``tests/propriedades/test_acoes.py``).
A Property 55 (cadastro guiado) foi para ``tests/propriedades/test_mercado.py`` na tarefa 18.10,
que reaproveita ``oportunidades``, ``_pedido``, ``sellers`` e os conjuntos de campos daqui. A
Property 66 (``decisoes``) é do Card, e o trecho do Mercado está em ``test_mercado_api.py``.
O oráculo da 56 usa o diagrama de estados do design (``nova`` e ``interesse``), não a tabela de
produção.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st

from olist.api.montador_card import violacoes_do_card
from olist.nucleo.acoes import ErroAcao, PedidoAcao
from olist.nucleo.estados_card import PayloadAcao
from tests.geradores.ufs import ufs
from tests.nucleo.apoio_acoes import INSTANTE, MERCADO, SELLER, USUARIO, UUIDS, exemplo, montar
from tests.nucleo.apoio_mercado import EfeitosDoMercadoEmMemoria

SEM_LENTIDAO = [HealthCheck.too_slow, HealthCheck.data_too_large]
CAMPOS_DE_CADASTRO = ("preco", "peso_g", "altura_cm", "largura_cm", "comprimento_cm")
CAMPOS_DO_RASCUNHO = {
    "id",
    "origem",
    "categoria",
    "nome_exibicao",
    "uf_vendedor",
    "uf_destino_oportunidade",
    "referencia_faixa",
    *CAMPOS_DE_CADASTRO,
}
DESTINO_DO_DESIGN = {
    "nova": {"seguir": "seguida", "ignorar": "ignorada", "registrar_interesse": "interesse"},
    "interesse": {"seguir": "seguida", "ignorar": "ignorada"},
}

categorias = st.from_regex(r"[a-z]{3,12}(_[a-z]{3,12}){0,2}", fullmatch=True)
valores = st.integers(min_value=1, max_value=2_000_000).map(lambda c: c / 100)
datas = st.dates(min_value=date(2016, 9, 4), max_value=date(2018, 10, 17))
sellers = st.from_regex(r"[a-f0-9]{32}", fullmatch=True)
nomes = st.one_of(
    st.none(), st.text(alphabet="abcdefghij ", min_size=1, max_size=20).map(str.strip)
)


@st.composite
def oportunidades(draw: st.DrawFn) -> dict[str, Any]:
    """Card ``mercado_oportunidade`` válido no Esquema_Card 1.1 com os campos sorteados."""
    card = exemplo(MERCADO)
    corpo = card["corpo"]
    categoria, uf, ref = draw(categorias), draw(ufs), draw(datas)
    p25 = draw(valores)
    corpo["categoria"], corpo["uf"] = categoria, uf
    corpo["oportunidade_id"] = f"op-{categoria}-{uf}-{ref.isoformat()}"
    corpo["metricas"]["preco_p25"] = p25
    corpo["metricas"]["preco_p75"] = p25 + draw(valores)
    corpo["origem"]["data_referencia"] = ref.isoformat()
    nome = draw(nomes)
    corpo.pop("nome_exibicao", None)
    if nome:
        corpo["nome_exibicao"] = nome
    card["data_referencia"] = ref.isoformat()
    assume(violacoes_do_card(card) == [])
    return card


def _pedido(tipo: str, card: dict[str, Any], seller: str, n: int, versao: int) -> PedidoAcao:
    return PedidoAcao(
        id_acao=UUIDS[n],
        tipo=tipo,
        card_id=card["card_id"],
        versao_card=versao,
        payload=PayloadAcao(),
        usuario_id=f"seller:{seller}",
        seller_id=seller,
        correlacao="c-prop-0187",
    )


passos = st.lists(
    st.tuples(
        st.sampled_from(("seguir", "ignorar", "registrar_interesse")),
        st.sampled_from(("atual", "antiga")),
    ),
    min_size=1,
    max_size=6,
)


@settings(max_examples=100, deadline=None, suppress_health_check=SEM_LENTIDAO)
@given(card=oportunidades(), sequencia=passos, uf_seller=ufs)
def test_property_56_cada_acao_aceita_do_mercado_tem_uma_entrada_e_nenhuma_envia(
    card: dict[str, Any], sequencia: list[tuple[str, str]], uf_seller: str
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 56: Toda ação do seller é registrada e
    nenhuma envia (trecho do Mercado: seguir, ignorar e registrar_interesse).

    Para qualquer sequência de ações, o Log_Estruturado ganha exatamente uma entrada por ação
    aceita, com o ator humano, o alvo e a Data_Referencia do Card. Ação em estado errado ou com
    versão antiga é recusada sem rastro. ``interesse_mercado`` tem uma linha por ação aceita e
    nada é gravado fora das duas tabelas do Mercado.
    """
    montagem = EfeitosDoMercadoEmMemoria(INSTANTE, uf_seller)
    m = montar(cards=[card], efeitos=dict(montagem.efeitos))
    estado, versao, aceitas = "nova", int(card["versao_card"]), []
    for n, (tipo, versao_pedida) in enumerate(sequencia):
        enviada = versao if versao_pedida == "atual" else versao - 1
        deve_aceitar = versao_pedida == "atual" and tipo in DESTINO_DO_DESIGN.get(estado, {})
        try:
            m.servico.registrar(_pedido(tipo, card, SELLER, n, enviada))
        except ErroAcao:
            assert not deve_aceitar
            continue
        assert deve_aceitar
        estado, versao = DESTINO_DO_DESIGN[estado][tipo], versao + 1
        aceitas.append(tipo)
        assert m.card(card["card_id"])["estado"] == estado
        assert m.card(card["card_id"])["versao_card"] == versao

    entradas = m.entradas()
    assert [e.acao["tipo"] for e in entradas] == aceitas
    assert all(e.decisao_humana == {"usuario_id": USUARIO, "papel": "seller"} for e in entradas)
    assert all(e.acao["card_id"] == card["card_id"] for e in entradas)
    assert sorted(x["acao"] for x in montagem.interesse.linhas.values()) == sorted(aceitas)
    assert all(
        x["data_referencia"].isoformat() == card["corpo"]["origem"]["data_referencia"]
        for x in montagem.interesse.linhas.values()
    )
    assert len(montagem.rascunhos.linhas) == aceitas.count("seguir")
