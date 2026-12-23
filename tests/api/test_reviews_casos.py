"""``GET /v1/reviews/casos`` e ``GET /v1/reviews/casos/{id}`` (tarefa 17.1; Req 41.3, 41.9, 41.12,
41.14; A13).

Os status e os esquemas de resposta estão em ``tests/contrato/test_openapi.py``. Aqui ficam a
ordem, os filtros, a paginação, o escopo por seller e o que a resposta não pode ter.
Sem rede, sem credenciais e sem data atual.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Final

from olist.api.app import criar_app
from olist.nucleo.casos import ServicoCasos
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.api.cliente_asgi import ClienteAsgi, Resposta
from tests.api.contratos import erros_de_esquema
from tests.nucleo.apoio_casos import RepositorioDeCasos, card_do_caso, servico

SELLER_1: Final = {"X-Demo-Usuario": "seller:seller_001"}
SELLER_2: Final = {"X-Demo-Usuario": "seller:seller_002"}
ADMIN: Final = {"X-Demo-Usuario": "admin-demo"}
CAMINHO: Final = "/v1/reviews/casos"


def cliente(cards: list[dict[str, Any]], com: ServicoCasos | None = None) -> ClienteAsgi:
    app = criar_app(
        ambiente="demo",
        auth_modo="simulado",
        log=LogEstruturado(
            RepositorioLogEmMemoria(), relogio=lambda: datetime(2018, 8, 20, tzinfo=UTC)
        ),
        sellers_demo=["seller_001", "seller_002"],
        servico_casos=com or servico(cards),
    )
    return ClienteAsgi(app)


def ids(resposta: Resposta) -> list[str]:
    return [c["corpo"]["caso_id"] for c in resposta.json()["itens"]]


CARDS: Final = [
    card_do_caso(1, severidade="baixa", aberto_ha_dias=9),
    card_do_caso(2, severidade="alta", aberto_ha_dias=1, tipo="mensagem"),
    card_do_caso(3, severidade="media", aberto_ha_dias=5, tipo="avaliacao"),
    card_do_caso(4, severidade="baixa", status="escalado", tipo="mensagem"),
    card_do_caso(5, seller_id="seller_002", severidade="alta"),
]


def test_lista_na_ordem_do_41_14_e_so_com_os_casos_do_seller() -> None:
    resposta = cliente(CARDS).get(CAMINHO, cabecalhos=SELLER_1)
    assert resposta.status == 200
    assert ids(resposta) == ["caso-0004", "caso-0002", "caso-0003", "caso-0001"]
    corpo = resposta.json()
    assert (corpo["total"], corpo["proximo_cursor"]) == (4, None)
    assert all(erros_de_esquema("esquema_card/card.json", c) == [] for c in corpo["itens"])


def test_filtros_por_tipo_severidade_e_status() -> None:
    c = cliente(CARDS)
    assert ids(c.get(CAMINHO + "?tipo=mensagem", cabecalhos=SELLER_1)) == ["caso-0004", "caso-0002"]
    assert ids(c.get(CAMINHO + "?severidade=baixa", cabecalhos=SELLER_1)) == [
        "caso-0004",
        "caso-0001",
    ]
    assert ids(c.get(CAMINHO + "?status=aberto&tipo=avaliacao", cabecalhos=SELLER_1)) == [
        "caso-0003"
    ]


def test_paginacao_pelo_cursor_cobre_a_lista_sem_repetir() -> None:
    c = cliente(CARDS)
    primeira = c.get(CAMINHO + "?limite=3", cabecalhos=SELLER_1)
    assert primeira.json()["total"] == 4 and len(ids(primeira)) == 3
    cursor = primeira.json()["proximo_cursor"]
    segunda = c.get(CAMINHO + f"?limite=3&cursor={cursor}", cabecalhos=SELLER_1)
    assert ids(primeira) + ids(segunda) == ["caso-0004", "caso-0002", "caso-0003", "caso-0001"]
    assert segunda.json()["proximo_cursor"] is None


def test_caso_escalado_nao_traz_rascunho_na_lista_nem_no_detalhe() -> None:
    cards = [card_do_caso(1, status="escalado", com_rascunho_indevido=True)]
    repositorio = RepositorioDeCasos(cards)
    aceita_tudo = ServicoCasos(repositorio=repositorio, card_valido=lambda _c: True)
    c = cliente(cards, aceita_tudo)
    lista = c.get(CAMINHO, cabecalhos=SELLER_1).json()["itens"][0]
    detalhe = c.get(CAMINHO + "/caso-0001", cabecalhos=SELLER_1).json()
    assert "rascunho" not in lista["corpo"] and "rascunho" not in detalhe["corpo"]
    assert detalhe["corpo"]["escalonamento"]["escalado"] is True


def test_seller_nao_le_o_caso_de_outro_e_o_erro_nao_distingue_do_inexistente() -> None:
    c = cliente(CARDS)
    alheio = c.get(CAMINHO + "/caso-0005", cabecalhos=SELLER_1)
    inexistente = c.get(CAMINHO + "/caso-9999", cabecalhos=SELLER_1)
    assert (alheio.status, inexistente.status) == (404, 404)
    assert alheio.json()["mensagem"] == inexistente.json()["mensagem"]
    assert c.get(CAMINHO + "/caso-0005", cabecalhos=SELLER_2).status == 200


def test_administrador_lista_o_seller_informado_e_le_qualquer_caso() -> None:
    c = cliente(CARDS)
    assert ids(c.get(CAMINHO + "?seller_id=seller_002", cabecalhos=ADMIN)) == ["caso-0005"]
    assert c.get(CAMINHO + "/caso-0005", cabecalhos=ADMIN).status == 200
    assert c.get(CAMINHO, cabecalhos=ADMIN).status == 400


def test_mensagem_do_cliente_so_sai_mascarada_e_card_com_pii_e_barrado() -> None:
    sujo = card_do_caso(1, tipo="mensagem")
    sujo["corpo"]["mensagem_cliente"] = "Falem comigo em fulano@exemplo.com por favor."
    c = cliente([sujo, card_do_caso(2, tipo="mensagem")])
    lista = c.get(CAMINHO, cabecalhos=SELLER_1)
    assert ids(lista) == ["caso-0002"]
    assert "fulano@exemplo.com" not in lista.corpo.decode()
    detalhe = c.get(CAMINHO + "/caso-0001", cabecalhos=SELLER_1)
    assert (detalhe.status, detalhe.json()["codigo"]) == (500, "CARD_INVALIDO")
    assert "fulano@exemplo.com" not in detalhe.corpo.decode()
