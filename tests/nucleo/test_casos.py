"""Serviço de Casos (tarefa 17.1; Req 41.3, 41.12, 41.14, 41.9): filtros, ordem, cursor, escopo.

Sem rede, sem credenciais e sem data atual.
"""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from olist.nucleo.casos import (
    CardDoCasoInvalido,
    CasoNaoEncontrado,
    CursorInvalido,
    FiltrosCasos,
    ServicoCasos,
)
from tests.nucleo.apoio_casos import RepositorioDeCasos, card_do_caso, servico

CONFIG = settings(max_examples=100, deadline=None)


def aceita_tudo(cards: list[dict[str, Any]]) -> ServicoCasos:
    """Sem validar o Card (19 ms cada), para o teste de propriedade rodar 100 exemplos."""
    return ServicoCasos(repositorio=RepositorioDeCasos(cards), card_valido=lambda _c: True)


def ids(pagina: Any) -> list[str]:
    return [c["corpo"]["caso_id"] for c in pagina.itens]


def test_ordem_escalado_severidade_e_caso_mais_antigo() -> None:
    cards = [
        card_do_caso(1, severidade="baixa", aberto_ha_dias=9),
        card_do_caso(2, severidade="alta", aberto_ha_dias=1),
        card_do_caso(3, severidade="media", aberto_ha_dias=5),
        card_do_caso(4, severidade="baixa", status="escalado", aberto_ha_dias=0),
        card_do_caso(5, severidade="alta", aberto_ha_dias=7),
        card_do_caso(6, severidade="alta", status="escalado", aberto_ha_dias=2),
        card_do_caso(7, severidade="alta", aberto_ha_dias=7, minutos=-30),
    ]
    pagina = servico(cards).listar(seller_id="seller_001")
    # escalados (alta antes de baixa), depois alta (mais antigo primeiro), media e baixa
    assert ids(pagina) == [f"caso-000{n}" for n in (6, 4, 7, 5, 2, 3, 1)]
    assert pagina.total == 7
    assert pagina.proximo_cursor is None


def test_filtros_tipo_severidade_e_status_se_combinam() -> None:
    cards = [
        card_do_caso(1, tipo="atraso", severidade="alta"),
        card_do_caso(2, tipo="mensagem", severidade="alta"),
        card_do_caso(3, tipo="mensagem", severidade="baixa"),
        card_do_caso(4, tipo="mensagem", severidade="alta", status="resolvido"),
    ]
    s = servico(cards)
    assert ids(s.listar(seller_id="seller_001", filtros=FiltrosCasos(tipo="mensagem"))) == [
        "caso-0002",
        "caso-0004",
        "caso-0003",
    ]
    combinado = FiltrosCasos(tipo="mensagem", severidade="alta", status="resolvido")
    pagina = s.listar(seller_id="seller_001", filtros=combinado)
    assert (ids(pagina), pagina.total) == (["caso-0004"], 1)
    assert s.listar(seller_id="seller_001", filtros=FiltrosCasos(status="escalado")).total == 0


def test_filtro_escalado_considera_escalonamento_escalado_como_a_ordenacao() -> None:
    """#17.4, achado de revisão: o caso com ``escalonamento.escalado`` vale como escalado no filtro,
    do mesmo modo que a ordem (``_escalado``) o põe primeiro."""
    escalado_so_no_escalonamento = card_do_caso(1, status="aberto", severidade="baixa")
    escalado_so_no_escalonamento["corpo"]["escalonamento"] = {
        "escalado": True,
        "motivo": "risco_alto",
        "juridico": False,
    }
    comum = card_do_caso(2, status="aberto", severidade="alta")
    escalado_pelo_status = card_do_caso(3, status="escalado")
    s = aceita_tudo([escalado_so_no_escalonamento, comum, escalado_pelo_status])
    escalados = s.listar(seller_id="seller_001", filtros=FiltrosCasos(status="escalado"))
    assert sorted(ids(escalados)) == ["caso-0001", "caso-0003"]
    abertos = s.listar(seller_id="seller_001", filtros=FiltrosCasos(status="aberto"))
    assert ids(abertos) == ["caso-0002"]
    ordem = s.listar(seller_id="seller_001")
    assert set(ids(ordem)[:2]) == {"caso-0001", "caso-0003"}  # a ordem já os pôs primeiro


def test_caso_escalado_sai_sem_rascunho_mesmo_que_o_repositorio_o_traga() -> None:
    cards = [card_do_caso(1, status="escalado", com_rascunho_indevido=True)]
    s = ServicoCasos(repositorio=RepositorioDeCasos(cards), card_valido=lambda _c: True)
    assert "rascunho" not in s.listar(seller_id="seller_001").itens[0]["corpo"]
    assert "rascunho" not in s.obter(caso_id="caso-0001", seller_id="seller_001")["corpo"]
    assert "rascunho" in cards[0]["corpo"]  # o Card guardado não é alterado


def test_so_os_casos_do_seller_entram_na_lista() -> None:
    cards = [card_do_caso(1), card_do_caso(2, seller_id="seller_002")]
    pagina = servico(cards).listar(seller_id="seller_001")
    assert (ids(pagina), pagina.total) == (["caso-0001"], 1)


def test_detalhe_de_outro_seller_e_de_caso_inexistente_dao_o_mesmo_erro() -> None:
    s = servico([card_do_caso(1, seller_id="seller_002")])
    with pytest.raises(CasoNaoEncontrado):
        s.obter(caso_id="caso-0001", seller_id="seller_001")
    with pytest.raises(CasoNaoEncontrado):
        s.obter(caso_id="caso-9999", seller_id="seller_001")
    assert s.obter(caso_id="caso-0001", seller_id=None)["seller_id"] == "seller_002"  # admin


def test_card_com_pii_fica_fora_da_lista_e_recusa_o_detalhe() -> None:
    sujo = card_do_caso(1, tipo="mensagem")
    sujo["corpo"]["mensagem_cliente"] = "Meu e-mail é fulano@exemplo.com, me responda."
    s = servico([sujo, card_do_caso(2)])
    pagina = s.listar(seller_id="seller_001")
    assert ids(pagina) == ["caso-0002"]
    assert pagina.total == 2  # o total conta o Card recusado: só a página é validada
    with pytest.raises(CardDoCasoInvalido):
        s.obter(caso_id="caso-0001", seller_id="seller_001")


def test_cursor_percorre_a_lista_sem_repetir_nem_perder_caso() -> None:
    cards = [card_do_caso(n, aberto_ha_dias=n % 4, minutos=n) for n in range(1, 8)]
    s = servico(cards)
    vistos: list[str] = []
    cursor = None
    while True:
        pagina = s.listar(seller_id="seller_001", limite=3, cursor=cursor)
        vistos += ids(pagina)
        cursor = pagina.proximo_cursor
        if cursor is None:
            break
    assert vistos == ids(s.listar(seller_id="seller_001"))
    assert len(set(vistos)) == 7


@pytest.mark.parametrize("cursor", ["!!!", "bnVsbA", "W10", "WzEsMiwzLDQsNV0"])
def test_cursor_desconhecido_levanta_cursor_invalido(cursor: str) -> None:
    with pytest.raises(CursorInvalido):
        servico([card_do_caso(1)]).listar(seller_id="seller_001", cursor=cursor)


@pytest.mark.parametrize("limite", [0, 101])
def test_limite_fora_de_1_a_100_e_recusado(limite: int) -> None:
    with pytest.raises(ValueError, match="limite"):
        servico([]).listar(seller_id="seller_001", limite=limite)


_CASO = st.fixed_dictionaries(
    {
        "tipo": st.sampled_from(["atraso", "iminente", "avaliacao", "mensagem"]),
        "severidade": st.sampled_from(["alta", "media", "baixa"]),
        "status": st.sampled_from(["aberto", "em_tratamento", "escalado", "resolvido"]),
        "aberto_ha_dias": st.integers(0, 6),
        "minutos": st.integers(0, 600),
    }
)


@CONFIG
@given(casos=st.lists(_CASO, max_size=12), limite=st.integers(1, 5))
def test_property_67_ordem_da_caixa_de_entrada_e_estavel_entre_paginas(
    casos: list[dict[str, Any]], limite: int
) -> None:
    """Apoio à Property 67 (teste em propriedades/test_ordenacao.py): Ordenação da caixa de entrada.

    A lista está por escalado, severidade e caso mais antigo, e a ordem é a mesma com qualquer
    permutação da entrada e com qualquer tamanho de página.
    """
    cards = [card_do_caso(n, **c) for n, c in enumerate(casos, start=1)]
    pesos = {"alta": 0, "media": 1, "baixa": 2}
    esperado = sorted(
        cards,
        key=lambda c: (
            c["corpo"]["status"] != "escalado",
            pesos[c["corpo"]["classificacao"]["severidade"]],
            -c["corpo"]["tempos"]["aberto_ha_dias"],
            c["corpo"]["tempos"]["aberto_em"],
            c["corpo"]["caso_id"],
        ),
    )
    inteira = aceita_tudo(cards).listar(seller_id="seller_001", limite=100)
    assert ids(inteira) == [c["corpo"]["caso_id"] for c in esperado]
    invertida = aceita_tudo(list(reversed(cards))).listar(seller_id="seller_001", limite=100)
    assert ids(invertida) == ids(inteira)
    s = aceita_tudo(cards)
    paginas: list[str] = []
    cursor = None
    for _ in range(len(cards) + 1):
        pagina = s.listar(seller_id="seller_001", limite=limite, cursor=cursor)
        paginas += ids(pagina)
        cursor = pagina.proximo_cursor
        if cursor is None:
            break
    assert paginas == ids(inteira)
