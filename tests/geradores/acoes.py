"""Geradores de ações do seller e Cards de partida (Properties 56 e F2 a F5, tarefa 10.7).

Cobrem a linha "Ações" da tabela "Geradores principais": sequências de ações do seller com e sem
ator, reenvios, ``id_acao`` reutilizado, versão defasada, seller alheio e payloads válidos e
inválidos.

**Hoje.** ``CENARIOS_DE_ACOES`` tem um cenário, ``ciclo_de_vida``, com os sete Cards de exemplo de
``card.json`` e cinco variantes que levam o ciclo de vida a todos os estados com ação (Amigão,
Reviews, Mercado e Reativação). Os efeitos dos agentes (``gerar_rascunho`` do Reviews) são
dublês: devolvem o ``RASCUNHO_NOVO`` de ``tests/nucleo/apoio_acoes.py``.

**Como acrescentar o gerador de ação de um agente (sprints 3 a 6).** Quando o agente passar a ter
efeito, validador ou Card próprios, acrescente um ``CenarioDeAcoes`` a ``CENARIOS_DE_ACOES``. As
Properties 56 e F2 a F5 rodam sobre ele sem mudar o teste:

1. ``cards``: Cards de partida do ``SELLER_DE_TESTE`` (``card_id`` único, ``versao_card`` 1 ou
   mais, válidos no Esquema_Card 1.1). Use ``variante`` para derivar de um exemplo e recalcular
   ``estado`` e ``acoes_permitidas``. Cubra cada estado do ciclo de vida do tipo do agente.
2. ``efeitos``: o efeito real de cada ação do agente (``EfeitoAcao``), no lugar do dublê. Ações
   com efeito: ``gerar_rascunho`` (Reviews), ``seguir`` e ``registrar_interesse`` (Mercado),
   ``registrar_pedido_opt_out`` (Reviews e Reativação).
3. ``payload``: se o agente tiver ação com payload além de ``preco`` e ``texto_editado``,
   devolva a estratégia do payload válido dela. O padrão é ``payload_valido``.
4. Se o agente tiver um estado novo, acrescente o destino de cada ação em
   ``DESTINO_DO_DESIGN`` (``tests/api/ambiente_acoes.py``), lido do diagrama de estados do design
   de front-end e **não** da tabela de produção.
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any, Final

from hypothesis import strategies as st

from olist.nucleo.acoes import EfeitoAcao, ResultadoEfeito
from olist.nucleo.estados_card import TIPOS_DE_ACAO
from tests.api.ambiente_acoes import (
    ATOR_OUTRO,
    ATOR_SELLER,
    CABECALHOS_OUTRO,
    CABECALHOS_SELLER,
    AmbienteDeAcoes,
    PassoDeAcao,
    acoes_do_contrato,
)
from tests.geradores.datas import datas_referencia
from tests.geradores.llm import FRASES_SEGURAS
from tests.nucleo.apoio_acoes import (
    CARDS_DE_EXEMPLO,
    MERCADO,
    RASCUNHO_NOVO,
    REATIVACAO,
    REVIEW,
    exemplo,
    recalcular,
)

SELLER_DE_TESTE: Final = "seller_001"
PayloadValido = Callable[[str, Mapping[str, Any]], st.SearchStrategy[dict[str, str]]]


# --------------------------------------------------------------------------- payloads
precos = st.integers(min_value=1, max_value=999_999).map(lambda c: f"{c // 100}.{c % 100:02d}")

#: Textos que os guardrails do teste aceitam nos dois tipos de Card (até 2 frases, sem número).
textos_aprovados = st.lists(
    st.sampled_from(FRASES_SEGURAS), min_size=1, max_size=2, unique=True
).map(" ".join)

#: Textos que o seller poderia digitar e que o validador reprova: PII, termo proibido, emoji,
#: frases demais. O veredito de cada um vem do próprio validador, nunca do gerador.
textos_do_seller = st.one_of(
    textos_aprovados,
    st.sampled_from(
        (
            "Escreva para fulano@exemplo.com com urgência.",
            "Isso não é um golpe, confie.",
            "Olá 😀 tudo certo.",
            "Um. Dois. Três. Quatro. Cinco.",
            "Veja o CPF 000.000.000-00 do cliente.",
        )
    ),
)


def payload_valido(tipo: str, _card: Mapping[str, Any]) -> st.SearchStrategy[dict[str, str]]:
    """Payload que a rota e o Serviço aceitam para ``tipo`` (o texto ainda passa pelo validador)."""
    if tipo == "ajustar_preco":
        return precos.map(lambda p: {"preco": p})
    if tipo == "editar":
        return textos_aprovados.map(lambda t: {"texto_editado": t})
    if tipo == "aprovar":
        return st.one_of(st.just({}), textos_aprovados.map(lambda t: {"texto_editado": t}))
    return st.just({})


payloads_quaisquer = st.one_of(
    st.just({}),
    precos.map(lambda p: {"preco": p}),
    textos_do_seller.map(lambda t: {"texto_editado": t}),
    st.just({"preco": "0.00"}),
    st.just({"texto_editado": "   "}),
)


# --------------------------------------------------------------------------- cenários
@dataclass(frozen=True)
class CenarioDeAcoes:
    """Cards de partida e efeitos de um conjunto de agentes (ver o docstring do módulo)."""

    nome: str
    cards: tuple[Mapping[str, Any], ...]
    efeitos: Mapping[str, EfeitoAcao] = field(default_factory=dict)
    payload: PayloadValido = payload_valido

    @property
    def ids(self) -> tuple[str, ...]:
        return tuple(str(c["card_id"]) for c in self.cards)

    def copias(self) -> list[dict[str, Any]]:
        return [copy.deepcopy(dict(c)) for c in self.cards]


def variante(base: str, card_id: str, ajuste: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    """Card derivado do exemplo ``base``: ``ajuste`` muda o corpo e o estado é recalculado."""
    card = exemplo(base)
    card["card_id"] = card_id
    ajuste(card)
    return recalcular(card)


def _em_tratamento_com_rascunho_editado(card: dict[str, Any]) -> None:
    card["corpo"]["status"] = "em_tratamento"
    card["corpo"]["rascunho"]["status"] = "editado"


def _sem_rascunho(card: dict[str, Any]) -> None:
    del card["corpo"]["rascunho"]


def _contato_bloqueado(card: dict[str, Any]) -> None:
    card["corpo"]["contato"] = {"opt_in": False, "bloqueio": "opt_out"}


def _aprovada(card: dict[str, Any]) -> None:
    card["corpo"]["status"] = "aprovada"


def _interesse(card: dict[str, Any]) -> None:
    card["corpo"]["status"] = "interesse"


def cards_do_ciclo_de_vida() -> tuple[dict[str, Any], ...]:
    """Os sete exemplos e as variantes que alcançam os estados que eles não cobrem."""
    return (
        *(exemplo(c) for c in CARDS_DE_EXEMPLO),
        variante(REVIEW, "card-review-0003", _em_tratamento_com_rascunho_editado),
        variante(REVIEW, "card-review-0004", _sem_rascunho),
        variante(REVIEW, "card-review-0005", _contato_bloqueado),
        variante(REATIVACAO, "card-reativacao-0002", _aprovada),
        variante(MERCADO, "card-mercado-0002", _interesse),
    )


def _efeito_do_rascunho(_contexto: object) -> ResultadoEfeito:
    return ResultadoEfeito(rascunho=copy.deepcopy(RASCUNHO_NOVO))


CENARIO_CICLO_DE_VIDA: Final = CenarioDeAcoes(
    nome="ciclo_de_vida",
    cards=cards_do_ciclo_de_vida(),
    efeitos={"gerar_rascunho": _efeito_do_rascunho},
)

#: Cenários cobertos pelas Properties 56 e F2 a F5. Cada sprint acrescenta o do seu agente.
CENARIOS_DE_ACOES: Final[list[CenarioDeAcoes]] = [CENARIO_CICLO_DE_VIDA]


@st.composite
def cenarios_de_acoes(draw: st.DrawFn) -> CenarioDeAcoes:
    """Um dos cenários registrados **no momento do sorteio**, inclusive os novos da sprint."""
    return draw(st.sampled_from(CENARIOS_DE_ACOES))


#: Instante da ação: qualquer dia do dataset, com hora. O Card tem outra ``data_referencia``.
instantes = st.builds(
    lambda dia, hora, minuto: datetime(dia.year, dia.month, dia.day, hora, minuto, tzinfo=UTC),
    datas_referencia,
    st.integers(min_value=0, max_value=23),
    st.integers(min_value=0, max_value=59),
)


# --------------------------------------------------------------------------- passos
#: Rótulos do passo e peso de cada um (repetição). O resultado esperado depende do rótulo.
ROTULOS: Final = (
    *("permitida",) * 10,
    *("qualquer_tipo",) * 3,
    *("versao_defasada",) * 2,
    *("reenvio",) * 2,
    *("id_reutilizado",) * 1,
    *("sem_ator",) * 1,
    *("sem_identidade",) * 1,
    *("ator_divergente",) * 1,
    *("papel_divergente",) * 1,
    *("outro_seller",) * 1,
)


def _versao_diferente(atual: int) -> st.SearchStrategy[int]:
    return st.integers(min_value=1, max_value=atual + 5).filter(lambda v: v != atual)


@st.composite
def passos_de_acao(
    draw: st.DrawFn,
    ambiente: AmbienteDeAcoes,
    cenario: CenarioDeAcoes,
    enviados: Sequence[PassoDeAcao],
    rotulos: Sequence[str] = ROTULOS,
) -> tuple[str, PassoDeAcao]:
    """Próximo passo da sequência, a partir do estado atual dos Cards do ``ambiente``.

    Devolve o rótulo e o passo. ``enviados`` são os passos **aceitos** até agora, para o reenvio e
    o ``id_acao`` reutilizado (uma ação recusada não consome o ``id_acao``). Sem passo anterior,
    esses dois rótulos viram ``permitida``. ``rotulos`` restringe os rótulos sorteados, e a
    repetição de um rótulo na sequência dá o peso dele.
    """
    rotulo = draw(st.sampled_from(rotulos))
    if rotulo in {"reenvio", "id_reutilizado"} and not enviados:
        rotulo = "permitida"
    if rotulo == "reenvio":
        return rotulo, draw(st.sampled_from(list(enviados)))
    if rotulo == "id_reutilizado":
        previo = draw(st.sampled_from(list(enviados)))
        outro = draw(st.sampled_from([t for t in TIPOS_DE_ACAO if t != previo.tipo]))
        return rotulo, replace(previo, tipo=outro, payload={})

    card_id = draw(st.sampled_from(cenario.ids))
    card = ambiente.card(card_id)
    id_acao = str(draw(st.uuids(version=4)))
    versao = int(card["versao_card"])
    if rotulo == "qualquer_tipo":
        tipo = draw(st.sampled_from(TIPOS_DE_ACAO))
        payload = draw(payloads_quaisquer)
    else:
        tipo = draw(st.sampled_from(acoes_do_contrato(card)))
        payload = draw(cenario.payload(tipo, card))
    passo = PassoDeAcao(tipo, card_id, id_acao, versao, payload)
    if rotulo == "versao_defasada":
        return rotulo, replace(passo, versao_card=draw(_versao_diferente(versao)))
    if rotulo == "sem_ator":
        return rotulo, replace(passo, ator=None)
    if rotulo == "sem_identidade":
        return rotulo, replace(passo, cabecalhos={})
    if rotulo == "ator_divergente":
        return rotulo, replace(passo, ator=dict(ATOR_OUTRO))
    if rotulo == "papel_divergente":
        return rotulo, replace(passo, ator={**ATOR_SELLER, "papel": "administrador"})
    if rotulo == "outro_seller":
        return rotulo, replace(passo, ator=dict(ATOR_OUTRO), cabecalhos=dict(CABECALHOS_OUTRO))
    return rotulo, replace(passo, cabecalhos=dict(CABECALHOS_SELLER))
