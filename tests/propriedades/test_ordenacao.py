"""Property 67 consolidada (tarefa 21.6; Req 41.14, 43.11, 48.4, 48.5, 48.8): ordem da caixa de
entrada do Reviews_Alertas, da fila da Reativação e dos destaques do Início.

Um único teste de propriedade percorre as três ordenações com peças reais:

- caixa de entrada: ``GET /v1/reviews/casos`` pela aplicação real (``criar_app``) sobre o
  ``ServicoCasos`` real, com a lista inteira, a lista paginada pelo cursor e o repositório em outra
  ordem. O validador de Card é a porta da composição; aqui ele aceita tudo, porque a validação do
  Esquema_Card (cerca de 20 ms por Card) não muda a ordem e já tem teste próprio
  (``tests/api/test_reviews_casos.py``);
- fila: ``ServicoReativacao.fila`` com o pipeline real S1 a S6 e o Grupo_Controle real (sal de
  teste) sobre a fonte falsa de ``tests/api/apoio_reativacao.py``, página a página e com as linhas
  da fonte em ordem invertida;
- destaques: ``ordenar_destaques`` e ``montar_inicio`` sobre Cards levados a estados válidos pelas
  transições reais.

Os oráculos ficam em ``tests/geradores/ordenacao.py`` e não usam as funções de ordenação da
produção. Os testes das tarefas 17.1, 20.4 e 21.3 ficam como "Apoio à Property 67". Sem rede, sem
credenciais e com a Data_Referencia injetada.
"""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from functools import cache
from typing import Any, Final

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from olist.api.app import criar_app
from olist.api.montador_card import violacoes_do_card
from olist.api.rotas.indicadores import montar_inicio, ordenar_destaques
from olist.nucleo.casos import ServicoCasos
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.api.apoio_indicadores import REF as REF_INICIO
from tests.api.apoio_indicadores import SELLER as SELLER_INICIO
from tests.api.apoio_indicadores import TODOS
from tests.api.apoio_reativacao import SELLER as SELLER_REATIVACAO
from tests.api.apoio_reativacao import (
    Categoria,
    Cliente,
    FonteFalsa,
    configuracao_viva,
    grupo_de,
    montar,
)
from tests.api.cliente_asgi import ClienteAsgi
from tests.geradores.ordenacao import (
    AMOSTRA_MINIMA,
    CasoGerado,
    card_da_caixa,
    cards_inicio,
    carteiras,
    casos_da_caixa,
    categorias,
    chave_oraculo,
    fila_de_referencia,
    nivel_oraculo,
    ordem_da_caixa,
    paginas_da_fila,
)

SEM_LENTIDAO = [HealthCheck.too_slow, HealthCheck.data_too_large]
CAMINHO: Final = "/v1/reviews/casos"
SELLER_CAIXA: Final = {"X-Demo-Usuario": "seller:seller_001"}
SEVERIDADE_DO_NIVEL: Final = ("alta", "alta", "media", "baixa")


class RepositorioTrocavel:
    """``RepositorioCardsCaso`` em memória cujo conteúdo o teste troca a cada exemplo."""

    def __init__(self) -> None:
        self.cards: list[dict[str, Any]] = []

    def listar_por_seller(self, seller_id: str) -> Sequence[Mapping[str, Any]]:
        return [c for c in self.cards if c["seller_id"] == seller_id]

    def obter_por_caso(self, caso_id: str) -> Mapping[str, Any] | None:
        return next((c for c in self.cards if c["corpo"]["caso_id"] == caso_id), None)


@cache
def _caixa() -> tuple[ClienteAsgi, RepositorioTrocavel]:
    repositorio = RepositorioTrocavel()
    app = criar_app(
        ambiente="demo",
        auth_modo="simulado",
        log=LogEstruturado(
            RepositorioLogEmMemoria(), relogio=lambda: datetime(2018, 8, 25, tzinfo=UTC)
        ),
        sellers_demo=["seller_001"],
        servico_casos=ServicoCasos(repositorio=repositorio, card_valido=lambda _c: True),
    )
    return ClienteAsgi(app), repositorio


def _lista_da_api(cards: list[dict[str, Any]], limite: int) -> list[str]:
    cliente, repositorio = _caixa()
    repositorio.cards = cards
    ids: list[str] = []
    cursor = None
    for _ in range(len(cards) + 2):
        consulta = f"?limite={limite}" + (f"&cursor={cursor}" if cursor else "")
        resposta = cliente.get(CAMINHO + consulta, cabecalhos=SELLER_CAIXA)
        assert resposta.status == 200, resposta.json()
        corpo = resposta.json()
        assert corpo["total"] == len(cards)
        ids += [c["corpo"]["caso_id"] for c in corpo["itens"]]
        cursor = corpo["proximo_cursor"]
        if cursor is None:
            return ids
    raise AssertionError("o cursor não terminou")


@cache
def _viva() -> ConfiguracaoViva:
    viva = configuracao_viva()
    minimo = viva.vigente().efetiva("reativacao").valores["limites"]["amostra_minima"]
    assert minimo == AMOSTRA_MINIMA
    return viva


# Feature: olist-ai-agents-marketplace, Property 67: Ordenação da caixa de entrada, da fila e dos destaques  # noqa: E501
@settings(max_examples=150, deadline=None, suppress_health_check=SEM_LENTIDAO)
@given(
    casos=casos_da_caixa(),
    limite_caixa=st.integers(1, 5),
    clientes=carteiras(),
    cats=categorias(),
    limite_fila=st.integers(1, 7),
    cards=cards_inicio(),
    semente=st.randoms(use_true_random=False),
)
def test_property_67_ordenacao_da_caixa_da_fila_e_dos_destaques(
    casos: list[CasoGerado],
    limite_caixa: int,
    clientes: list[Cliente],
    cats: tuple[Categoria, ...],
    limite_fila: int,
    cards: list[dict[str, Any]],
    semente: random.Random,
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 67: Ordenação da caixa de entrada, da fila e
    dos destaques.

    Para qualquer conjunto de casos do Reviews_Alertas, a lista da API está ordenada por escalado
    primeiro, depois severidade ("alta", "media", "baixa") e depois ``aberto_em`` mais antigo. Para
    qualquer conjunto de clientes elegíveis, a fila da Reativação está ordenada pela abertura da
    janela mais próxima e, em empate, por ``score_propensao`` decrescente, sem clientes do
    Grupo_Controle. Para qualquer conjunto de itens, os destaques do Início seguem a ordem de
    níveis do critério 48.8. Em todos os casos, a ordenação é estável e determinística para a
    mesma entrada.
    """
    # Caixa de entrada (41.14, 48.4): a lista inteira, a paginada e a de outra ordem de chegada.
    cards_caixa = [card_da_caixa(c) for c in casos]
    esperada = ordem_da_caixa(casos)
    inteira = _lista_da_api(cards_caixa, 100)
    assert inteira == esperada
    assert _lista_da_api(cards_caixa, limite_caixa) == esperada
    embaralhados = list(cards_caixa)
    semente.shuffle(embaralhados)
    assert _lista_da_api(embaralhados, limite_caixa) == esperada

    # Fila da Reativação (43.11, 48.5): sem Grupo_Controle, por janela e score, em páginas.
    servico = montar(FonteFalsa(clientes, cats), configuracao=_viva()).servico
    fila = paginas_da_fila(servico, SELLER_REATIVACAO, "elegivel", limite_fila)
    assert [i["cliente_pseudo"] for i in fila] == fila_de_referencia(clientes, cats)
    assert all(grupo_de(i["cliente_pseudo"]) == "tratamento" for i in fila)
    chaves = [(i["abertura_janela"], -i["score_propensao"]) for i in fila]
    assert chaves == sorted(chaves)
    invertida = montar(FonteFalsa(clientes[::-1], cats[::-1]), configuracao=_viva()).servico
    assert paginas_da_fila(invertida, SELLER_REATIVACAO, "elegivel", limite_fila) == fila

    # Destaques do Início (48.8): níveis, ordem de origem dentro do nível e os três primeiros.
    assert all(violacoes_do_card(c) == [] for c in cards)
    destaques = ordenar_destaques(cards)
    esperados = sorted((c for c in cards if nivel_oraculo(c) is not None), key=chave_oraculo)
    assert [c["card_id"] for _, c in destaques] == [c["card_id"] for c in esperados]
    assert [n for n, _ in destaques] == [nivel_oraculo(c) for c in esperados]
    outra_ordem = list(cards)
    semente.shuffle(outra_ordem)
    assert [c["card_id"] for _, c in ordenar_destaques(outra_ordem)] == [
        c["card_id"] for c in esperados
    ]
    por_agente: dict[str, list[dict[str, Any]]] = {a: [] for a in TODOS}
    for card in outra_ordem:
        por_agente[card["agente"]].append(card)
    inicio = montar_inicio(SELLER_INICIO, REF_INICIO, por_agente, dict.fromkeys(TODOS, True), True)
    assert [p["card_id"] for p in inicio["prioridades"]] == [c["card_id"] for c in esperados[:3]]
    assert [p["severidade"] for p in inicio["prioridades"]] == [
        SEVERIDADE_DO_NIVEL[nivel_oraculo(c) or 0] for c in esperados[:3]
    ]
