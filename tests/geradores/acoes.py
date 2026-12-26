"""Geradores de ações do seller e Cards de partida (Properties 56 e F2 a F5, tarefa 10.7).

Cobrem a linha "Ações" da tabela "Geradores principais": sequências de ações do seller com e sem
ator, reenvios, ``id_acao`` reutilizado, versão defasada, seller alheio e payloads válidos e
inválidos.

**Hoje.** ``CENARIOS_DE_ACOES`` tem três cenários: ``mercado`` (18.7), ``reativacao`` (20.3) e
``ciclo_de_vida``, com os sete Cards de exemplo de
``card.json`` e cinco variantes que levam o ciclo de vida a todos os estados com ação (Amigão,
Reviews, Mercado e Reativação). Os efeitos dos agentes (``gerar_rascunho`` do Reviews) são
dublês: devolvem o ``RASCUNHO_NOVO`` de ``tests/nucleo/apoio_acoes.py``.

**Reversão (tarefa 13.9).** ``passos_do_seller`` mistura passos de ``POST /v1/acoes`` e de
``POST /v1/acoes/{id}/reversao``: reversão válida, repetida, de ação não reversível (inclusive de
outra reversão e de feedback), na borda da janela (com o relógio injetado andando), com versão
velha, reenviada, com ``id_acao`` reutilizado, sem ator, de outro seller e de ação inexistente. O
rótulo diz a **intenção** do passo. O desfecho esperado sai do estado da sequência, no oráculo da
Property 56. As ações reversíveis vêm de ``REVERSIVEIS_DO_DESIGN``, em
``tests/api/ambiente_acoes.py``.
**Como acrescentar o gerador de ação de um agente (sprints 3 a 6).** Quando o agente passar a ter
efeito, validador ou Card próprios, acrescente um ``CenarioDeAcoes`` a ``CENARIOS_DE_ACOES``. As
Properties 56 e F2 a F5 rodam sobre ele sem mudar o teste:

1. ``cards``: Cards de partida do ``SELLER_DE_TESTE`` (``card_id`` único, ``versao_card`` 1 ou
   mais, válidos no Esquema_Card 1.1). Use ``variante`` para derivar de um exemplo e recalcular
   ``estado`` e ``acoes_permitidas``. Cubra cada estado do ciclo de vida do tipo do agente.
2. ``efeitos``: o efeito real de cada ação do agente (``EfeitoAcao``), no lugar do dublê (ou
   ``preparar``, que devolve efeitos novos a cada exemplo quando o efeito guarda estado). Ações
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
from datetime import UTC, datetime, timedelta
from typing import Any, Final

from hypothesis import strategies as st

from olist.nucleo.acoes import EfeitoAcao, EfeitoReversao, ResultadoEfeito
from olist.nucleo.estados_card import TIPOS_DE_ACAO
from tests.api.ambiente_acoes import (
    ATOR_OUTRO,
    ATOR_SELLER,
    CABECALHOS_OUTRO,
    CABECALHOS_SELLER,
    JANELA_REVERSAO,
    REVERSIVEIS_DO_DESIGN,
    AmbienteDeAcoes,
    PassoDeAcao,
    PassoDeReversao,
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
from tests.nucleo.apoio_mercado import EfeitosDoMercadoEmMemoria
from tests.nucleo.apoio_reativacao import (
    EfeitosDaReativacaoEmMemoria,
    card_da_reativacao,
    pseudo,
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
    #: Efeitos de desfazer (18.15) e as linhas de ``interesse_mercado`` do cenário, quando há.
    efeitos_reversao: Mapping[str, EfeitoReversao] = field(default_factory=dict)
    interesse: Mapping[str, Any] | None = None
    #: Efeitos novos a cada exemplo, para o agente cujo efeito guarda estado que muda o desfecho
    #: das ações seguintes (o opt-out da Reativação bloqueia o ``aprovar`` do mesmo cliente).
    preparar: Callable[[], Mapping[str, EfeitoAcao]] | None = None

    def efeitos_do_exemplo(self) -> Mapping[str, EfeitoAcao]:
        """``preparar()`` quando o cenário tem estado por exemplo, senão ``efeitos``."""
        return self.preparar() if self.preparar is not None else self.efeitos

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

#: Mercado (18.7, 18.15): os dois Cards (``nova`` e ``interesse``) com os efeitos reais de
#: ``seguir``, ``ignorar`` e ``registrar_interesse`` e o de desfazer ``ignorar``, sobre gravadores
#: em memória e UF do vendedor fixa.
_MERCADO_EM_MEMORIA: Final = EfeitosDoMercadoEmMemoria(datetime(2018, 8, 20, 12, tzinfo=UTC))
CENARIO_MERCADO: Final = CenarioDeAcoes(
    nome="mercado",
    cards=(exemplo(MERCADO), variante(MERCADO, "card-mercado-0002", _interesse)),
    efeitos=_MERCADO_EM_MEMORIA.efeitos,
    efeitos_reversao=_MERCADO_EM_MEMORIA.efeitos_reversao,
    interesse=_MERCADO_EM_MEMORIA.interesse.linhas,
)


#: Reativação (20.3): Cards ``sugerida`` e ``aprovada`` de clientes diferentes, com Opt_In em dia e
#: fora do Grupo_Controle, e os efeitos reais (S6 na mensagem do ``aprovar``, ``opt_out``,
#: ``reativacao_mensagem`` e o log do Reviews) sobre portas em memória. O texto dos Cards passa no
#: S6. Recusa por contato bloqueado e por Grupo_Controle fica em
#: ``tests/propriedades/test_reativacao_acoes.py``, porque o oráculo daqui só olha o ciclo de vida.
def _efeitos_da_reativacao() -> Mapping[str, EfeitoAcao]:
    return EfeitosDaReativacaoEmMemoria(
        datetime(2018, 8, 21, 12, tzinfo=UTC), liberados=(pseudo(1), pseudo(2), pseudo(3))
    ).efeitos


CENARIO_REATIVACAO: Final = CenarioDeAcoes(
    nome="reativacao",
    cards=(
        card_da_reativacao("card-reativacao-0101", pseudo(1)),
        card_da_reativacao("card-reativacao-0102", pseudo(2), estado="aprovada"),
        card_da_reativacao("card-reativacao-0103", pseudo(3)),
    ),
    preparar=_efeitos_da_reativacao,
)
#: Cenários cobertos pelas Properties 56 e F2 a F5. Cada sprint acrescenta o do seu agente.
CENARIOS_DE_ACOES: Final[list[CenarioDeAcoes]] = [
    CENARIO_CICLO_DE_VIDA,
    CENARIO_MERCADO,
    CENARIO_REATIVACAO,
]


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

    if rotulo == "reversivel":
        # Ação que o "desfazer" reverte, para a sequência ter o que reverter.
        pares = [
            (i, a)
            for i in cenario.ids
            if ambiente.card(i)["tipo"] in REVERSIVEIS_DO_DESIGN
            for a in acoes_do_contrato(ambiente.card(i))
            if a in REVERSIVEIS_DO_DESIGN[ambiente.card(i)["tipo"]]
        ]
        if pares:
            card_id, tipo = draw(st.sampled_from(pares))
            card = ambiente.card(card_id)
            return rotulo, PassoDeAcao(
                tipo,
                card_id,
                str(draw(st.uuids(version=4))),
                int(card["versao_card"]),
                draw(cenario.payload(tipo, card)),
            )
        rotulo = "permitida"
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


# --------------------------------------------------------------------------- reversão
#: Rótulos dos passos de reversão e o peso de cada um. ``reversivel`` é uma ação comum que o
#: "desfazer" reverte, para a sequência ter o que desfazer.
ROTULOS_DE_REVERSAO: Final = (
    *("reversao_valida",) * 6,
    *("reversao_repetida",) * 4,
    *("reversao_nao_reversivel",) * 3,
    *("reversao_versao_velha",) * 3,
    *("reversao_janela",) * 6,
    *("reversao_reenvio",) * 4,
    *("reversao_id_reutilizado",) * 3,
    *("reversao_sem_ator",) * 1,
    *("reversao_outro_seller",) * 1,
    *("reversao_inexistente",) * 1,
)
ROTULOS_COM_REVERSAO: Final = (*ROTULOS, *("reversivel",) * 14, *ROTULOS_DE_REVERSAO)
#: Quanto o relógio passa do limite da janela: um segundo antes, no limite (ainda vale) e depois.
FOLGAS_DA_JANELA: Final = (
    timedelta(seconds=-1),
    timedelta(0),
    timedelta(seconds=1),
    timedelta(hours=2),
)
avancos_curtos = st.integers(min_value=0, max_value=600).map(lambda s: timedelta(seconds=s))


def _passo_de_acao(
    ambiente: AmbienteDeAcoes,
    cenario: CenarioDeAcoes,
    aceitos: Sequence[PassoDeAcao],
    rotulo: str,
) -> st.SearchStrategy[tuple[str, PassoDeAcao | PassoDeReversao]]:
    return passos_de_acao(ambiente, cenario, aceitos, [rotulo])


def _card_do_id(
    aceitos: Sequence[PassoDeAcao], reversoes: Sequence[PassoDeReversao]
) -> dict[str, str]:
    """``id_acao`` -> ``card_id`` de cada ação e de cada reversão aceita."""
    por_acao = {p.id_acao: p.card_id for p in aceitos}
    return {**por_acao, **{r.id_acao: por_acao[r.id_acao_revertida] for r in reversoes}}


@st.composite
def passos_do_seller(
    draw: st.DrawFn,
    ambiente: AmbienteDeAcoes,
    cenario: CenarioDeAcoes,
    aceitos: Sequence[PassoDeAcao],
    reversoes: Sequence[PassoDeReversao],
    instantes_aceitos: Mapping[str, datetime],
    rotulos: Sequence[str] = ROTULOS_COM_REVERSAO,
) -> tuple[str, PassoDeAcao | PassoDeReversao]:
    """Próximo passo, de ação ou de reversão, a partir do estado atual da sequência.
    ``aceitos`` e ``reversoes`` são os passos **aceitos** até agora, e ``instantes_aceitos`` guarda
    o instante em que cada ação foi aceita (``id_acao`` -> instante), para mirar a borda da janela.
    Rótulo de reversão sem a ação de que precisa (por exemplo, repetida sem nenhuma revertida) vira
    ``reversivel``, e este, sem Card que o permita, vira ``permitida``.
    """
    rotulo = draw(st.sampled_from(rotulos))
    if not rotulo.startswith("reversao_"):
        return draw(_passo_de_acao(ambiente, cenario, aceitos, rotulo))
    card_do_id = _card_do_id(aceitos, reversoes)
    revertidos = {r.id_acao_revertida for r in reversoes}
    reversiveis = [
        p
        for p in aceitos
        if p.tipo in REVERSIVEIS_DO_DESIGN.get(str(ambiente.card(p.card_id)["tipo"]), ())
    ]
    ainda_validas = [p.id_acao for p in reversiveis if p.id_acao not in revertidos]
    ja_revertidas = [p.id_acao for p in reversiveis if p.id_acao in revertidos]
    ids_reversiveis = {p.id_acao for p in reversiveis}
    nao_reversiveis = [i for i in card_do_id if i not in ids_reversiveis]
    candidatos: dict[str, list[str]] = {
        "reversao_valida": ainda_validas,
        "reversao_janela": ainda_validas,
        "reversao_repetida": ja_revertidas,
        "reversao_nao_reversivel": nao_reversiveis,
        "reversao_versao_velha": list(card_do_id),
        "reversao_reenvio": [r.id_acao for r in reversoes],
        "reversao_id_reutilizado": list(card_do_id),
        "reversao_sem_ator": ainda_validas or list(card_do_id),
        "reversao_outro_seller": ainda_validas or list(card_do_id),
        "reversao_inexistente": [""],
    }
    if not candidatos[rotulo]:
        return draw(_passo_de_acao(ambiente, cenario, aceitos, "reversivel"))
    alvo = draw(st.sampled_from(candidatos[rotulo]))
    novo_id = str(draw(st.uuids(version=4)))
    if rotulo == "reversao_inexistente":
        return rotulo, PassoDeReversao(novo_id, str(draw(st.uuids(version=4))), 1)
    versao = int(ambiente.card(card_do_id[alvo])["versao_card"])
    if rotulo == "reversao_reenvio":
        previo = next(r for r in reversoes if r.id_acao == alvo)
        outra = draw(st.integers(min_value=1, max_value=versao + 3))
        return rotulo, replace(previo, versao_card=outra, avanco=timedelta(0))
    if rotulo == "reversao_id_reutilizado":
        # O ``id_acao`` de uma ação ou de uma reversão aceita, agora para desfazer outra coisa.
        outra_revertida = draw(st.sampled_from(list(card_do_id)))
        previa = next((r for r in reversoes if r.id_acao == alvo), None)
        if previa is not None and previa.id_acao_revertida == outra_revertida:
            outra_revertida = novo_id  # mesmo ``id_acao_revertida`` seria reenvio
        return rotulo, PassoDeReversao(alvo, outra_revertida, versao)
    passo = PassoDeReversao(novo_id, alvo, versao)
    if rotulo == "reversao_versao_velha":
        return rotulo, replace(passo, versao_card=draw(_versao_diferente(versao)))
    if rotulo == "reversao_sem_ator":
        return rotulo, replace(passo, ator=None)
    if rotulo == "reversao_outro_seller":
        return rotulo, replace(passo, ator=dict(ATOR_OUTRO), cabecalhos=dict(CABECALHOS_OUTRO))
    if rotulo == "reversao_janela":
        limite = instantes_aceitos[alvo] + JANELA_REVERSAO
        folga = draw(st.sampled_from(FOLGAS_DA_JANELA))
        return rotulo, replace(passo, avanco=max(timedelta(0), limite + folga - ambiente.agora))
    if rotulo == "reversao_valida":
        return rotulo, replace(passo, avanco=draw(avancos_curtos))
    return rotulo, passo  # repetida e não reversível: o passo é o próprio pedido
