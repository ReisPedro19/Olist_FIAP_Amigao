"""Geradores e oráculos da Property 67 (tarefa 21.6): caixa de entrada, fila e destaques.

Cobrem a linha "Ordenação" da tabela "Geradores principais" do design: casos com severidades e
``aberto_em`` empatados, filas com janelas e propensões iguais e destaques de todos os níveis.

- ``casos_da_caixa``: Cards ``review_caso`` (a partir de ``tests/nucleo/apoio_casos.card_do_caso``)
  com os quatro status, ``escalonamento.escalado`` sem ``status`` escalado, ``aberto_em`` sorteado
  de um conjunto pequeno de instantes (empates de minuto e de dia, viradas de dia) e escrito com
  ``+00:00``, ``Z`` ou ``-03:00`` para o mesmo instante. ``aberto_ha_dias`` sai da Data_Referencia
  injetada ``REF_CAIXA``, em dias de calendário UTC, como no Montador.
- ``carteiras`` e ``categorias``: clientes da Reativação dos dois grupos do Grupo_Controle (sal de
  teste) e Janelas_Tipicas com coortes em volta do piso de 30, com recências repetidas para forçar
  empate na abertura da janela e coortes abaixo do piso para forçar empate no score.
- ``cards_inicio``: Cards dos exemplos do protótipo levados a estados válidos pelas transições
  reais (``nucleo.estados_card.aplicar_acao``) e com severidade, idade, escalonamento, score e
  posição sorteados.

Os oráculos (``ordem_da_caixa``, ``fila_de_referencia``, ``nivel_oraculo`` e ``chave_oraculo``)
refazem as regras em Python a partir do texto dos critérios 41.14, 43.11 e 48.8, sem usar as
funções de ordenação da produção. Nenhum gerador lê a data atual nem abre rede.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from functools import cache
from typing import Any, Final

from hypothesis import strategies as st

from olist.nucleo.estados_card import FEEDBACK, PayloadAcao, TransicaoInvalida, aplicar_acao
from tests.api.apoio_indicadores import cards_de_exemplo
from tests.api.apoio_reativacao import REF as REF_REATIVACAO
from tests.api.apoio_reativacao import Categoria, Cliente, controle, grupo_de, tratamento
from tests.nucleo.apoio_casos import BASE, card_do_caso

# --------------------------------------------------------------------------- caixa de entrada

#: Data_Referencia injetada da caixa de entrada. Todos os instantes ficam antes dela.
REF_CAIXA: Final = date(2018, 8, 25)
PESO_SEVERIDADE: Final = {"alta": 0, "media": 1, "baixa": 2}
#: Deslocamentos em minutos a partir de ``BASE`` (2018-08-20 09:00 UTC): empates exatos, um minuto
#: de diferença, a virada do dia em UTC (14 h 59 e 15 h 00 depois de BASE) e dias inteiros.
DESLOCAMENTOS: Final = (-2 * 1440, -1, 0, 0, 1, 30, 899, 900, 1440, 1441, 3 * 1440)
FUSO_BRASILIA: Final = timezone(timedelta(hours=-3))


@dataclass(frozen=True)
class CasoGerado:
    n: int
    severidade: str
    status: str
    escalonamento: bool
    minutos: int
    formato: str


@st.composite
def casos_da_caixa(draw: st.DrawFn) -> list[CasoGerado]:
    numeros = draw(st.lists(st.integers(1, 60), max_size=12, unique=True))
    casos = []
    for n in numeros:
        status = draw(st.sampled_from(["aberto", "em_tratamento", "escalado", "resolvido"]))
        casos.append(
            CasoGerado(
                n=n,
                severidade=draw(st.sampled_from(["alta", "media", "baixa"])),
                status=status,
                escalonamento=status != "escalado" and draw(st.booleans()),
                minutos=draw(st.sampled_from(DESLOCAMENTOS)),
                formato=draw(st.sampled_from(["utc", "z", "brasilia"])),
            )
        )
    return casos


def instante_do_caso(caso: CasoGerado) -> datetime:
    return BASE + timedelta(minutes=caso.minutos)


def card_da_caixa(caso: CasoGerado) -> dict[str, Any]:
    """Card ``review_caso`` do caso, com ``aberto_ha_dias`` calculado sobre ``REF_CAIXA``."""
    instante = instante_do_caso(caso)
    card = card_do_caso(
        caso.n,
        severidade=caso.severidade,
        status=caso.status,
        aberto_ha_dias=max((REF_CAIXA - instante.astimezone(UTC).date()).days, 0),
    )
    if caso.formato == "z":
        texto = instante.astimezone(UTC).isoformat().replace("+00:00", "Z")
    elif caso.formato == "brasilia":
        texto = instante.astimezone(FUSO_BRASILIA).isoformat()
    else:
        texto = instante.astimezone(UTC).isoformat()
    card["corpo"]["tempos"]["aberto_em"] = texto
    if caso.escalonamento:
        card["corpo"]["escalonamento"] = {
            "escalado": True,
            "motivo": "risco_alto",
            "juridico": False,
        }
    return card


def ordem_da_caixa(casos: list[CasoGerado]) -> list[str]:
    """Critério 41.14: escalado (por status ou por escalonamento) primeiro, depois a severidade
    (alta, media, baixa), depois o ``aberto_em`` mais antigo; empate final pelo ``caso_id``."""
    return [
        f"caso-{c.n:04d}"
        for c in sorted(
            casos,
            key=lambda c: (
                not (c.status == "escalado" or c.escalonamento),
                PESO_SEVERIDADE[c.severidade],
                instante_do_caso(c),
                f"caso-{c.n:04d}",
            ),
        )
    ]


# --------------------------------------------------------------------------- fila da Reativação

NOMES: Final = ("cama_mesa_banho", "beleza_saude", "esporte_lazer")
#: limites.amostra_minima de config/global.yaml (conferido no teste da fila).
AMOSTRA_MINIMA: Final = 30
#: Pseudônimos dos dois grupos: o sorteio é o do sal de teste, então o controle é conhecido.
POOL: Final = tuple(tratamento(n) for n in range(20)) + tuple(controle(n) for n in range(6))


@st.composite
def categorias(draw: st.DrawFn) -> tuple[Categoria, ...]:
    saida = []
    for nome in NOMES:
        inicio = draw(st.integers(0, 40))
        fim = draw(st.integers(inicio, inicio + 40))
        coorte = draw(st.sampled_from([0, 10, 29, 30, 50, 100, 100]))
        recompra = draw(st.integers(0, coorte))
        saida.append(Categoria(nome, inicio, fim, coorte, recompra))
    return tuple(saida)


@st.composite
def carteiras(draw: st.DrawFn) -> list[Cliente]:
    pseudos = draw(st.lists(st.sampled_from(POOL), min_size=1, max_size=18, unique=True))
    return [
        Cliente(
            p,
            draw(st.sampled_from(NOMES)),
            recencia=draw(st.integers(0, 150) | st.sampled_from([5, 5, 40, 40])),
            n_pedidos=draw(st.sampled_from([1, 1, 1, 2])),
            opt_in=draw(st.booleans() | st.just(True)),
        )
        for p in pseudos
    ]


def score_de(c: Categoria) -> float:
    """``score_propensao`` do S2: recompra / coorte com 4 casas, zero abaixo do piso."""
    if c.n_coorte < AMOSTRA_MINIMA or c.n_coorte == 0:
        return 0.0
    return float(
        (Decimal(c.n_recompra) / Decimal(c.n_coorte)).quantize(Decimal("0.0001"), ROUND_HALF_UP)
    )


def abertura_da_janela(cliente: Cliente, c: Categoria, referencia: date) -> date:
    """Janela k do Req 18.14, refeita aqui: [inicio + (k-1)·D, fim + (k-1)·D]."""
    ultima = referencia - timedelta(days=cliente.recencia)
    duracao = c.fim_dias - c.inicio_dias + 1
    if cliente.recencia < c.inicio_dias:
        return ultima + timedelta(days=c.inicio_dias)
    k = (cliente.recencia - c.inicio_dias) // duracao + 1
    return ultima + timedelta(days=c.inicio_dias + (k - 1) * duracao)


def fila_de_referencia(clientes: list[Cliente], cats: tuple[Categoria, ...]) -> list[str]:
    """Critério 43.11: elegíveis do tratamento pela abertura da janela mais próxima e, em empate,
    ``score_propensao`` decrescente; empate final pelo ``cliente_pseudo``."""
    por_nome = {c.nome: c for c in cats}
    elegiveis = [
        c for c in clientes if c.n_pedidos == 1 and c.opt_in and grupo_de(c.pseudo) == "tratamento"
    ]
    return [
        c.pseudo
        for c in sorted(
            elegiveis,
            key=lambda c: (
                abertura_da_janela(c, por_nome[c.categoria], REF_REATIVACAO),
                -score_de(por_nome[c.categoria]),
                c.pseudo,
            ),
        )
    ]


def paginas_da_fila(servico: Any, seller: str, status: str, limite: int) -> list[dict[str, Any]]:
    """Todos os itens da fila, página a página, seguindo o cursor."""
    itens: list[dict[str, Any]] = []
    cursor = None
    while True:
        pagina = servico.fila(
            seller, status=status, limite=limite, cursor=cursor, correlacao="c-p67"
        )
        itens += pagina["itens"]
        cursor = pagina["proximo_cursor"]
        if cursor is None:
            return itens


# --------------------------------------------------------------------------- destaques do Início

INSTANTE_ACAO: Final = datetime(2018, 8, 20, 12, tzinfo=UTC)
#: Ações que dependem de texto, preço ou rascunho novo não entram: a variante viria inválida.
_SEM_PAYLOAD: Final = frozenset({"ajustar_preco", "gerar_rascunho", "editar", *FEEDBACK})


@cache
def _bases() -> dict[str, dict[str, Any]]:
    return {c["card_id"]: c for c in cards_de_exemplo()}


@cache
def _variantes(card_id: str) -> tuple[tuple[str, ...], ...]:
    """Sequências de até duas ações reais que partem do exemplo ``card_id`` (inclusive nenhuma)."""
    saida: list[tuple[str, ...]] = [()]
    fronteira: list[tuple[tuple[str, ...], dict[str, Any]]] = [((), _bases()[card_id])]
    for _ in range(2):
        seguinte = []
        for acoes, card in fronteira:
            for acao in card["acoes_permitidas"]:
                if acao in _SEM_PAYLOAD:
                    continue
                try:
                    novo = aplicar_acao(card, acao, PayloadAcao(), instante=INSTANTE_ACAO)
                except TransicaoInvalida:
                    continue
                seguinte.append(((*acoes, acao), novo))
                saida.append((*acoes, acao))
        fronteira = seguinte
    return tuple(saida)


def _aplicar(card_id: str, acoes: tuple[str, ...]) -> dict[str, Any]:
    card = copy.deepcopy(_bases()[card_id])
    for acao in acoes:
        card = aplicar_acao(card, acao, PayloadAcao(), instante=INSTANTE_ACAO)
    return card


@st.composite
def cards_inicio(draw: st.DrawFn) -> list[dict[str, Any]]:
    """Cards de todos os tipos e estados alcançáveis, com severidade, idade, escalonamento, score e
    posição sorteados. ``card_id`` único; ``caso_id`` e ``cliente_pseudo`` podem repetir."""
    cards = []
    for i in range(draw(st.integers(0, 12))):
        base = draw(st.sampled_from(sorted(_bases())))
        card = _aplicar(base, draw(st.sampled_from(_variantes(base))))
        card["card_id"] = f"card-{i:02d}"
        corpo = card["corpo"]
        if card["tipo"] == "review_caso":
            corpo["caso_id"] = f"caso-{draw(st.integers(0, 3))}"
            corpo["classificacao"]["severidade"] = draw(st.sampled_from(["alta", "media", "baixa"]))
            corpo["tempos"]["aberto_ha_dias"] = draw(st.integers(0, 3))
            if corpo["status"] != "escalado" and draw(st.booleans()):
                corpo["escalonamento"] = {
                    "escalado": True,
                    "motivo": "tom_severo",
                    "juridico": False,
                }
        elif card["tipo"] == "reativacao_mensagem":
            corpo["segmento"]["score_propensao"] = draw(st.sampled_from([0.0, 0.25, 0.5, 1.0]))
        elif card["tipo"] == "mercado_oportunidade":
            corpo["posicao_ranking"] = draw(st.integers(1, 5))
        cards.append(card)
    return cards


def _escalado_oraculo(card: dict[str, Any]) -> bool:
    return card["corpo"]["status"] == "escalado" or card["corpo"]["escalonamento"]["escalado"]


def nivel_oraculo(card: dict[str, Any]) -> int | None:
    """Critério 48.8: 0 caso escalado (não resolvido), 1 caso aberto de severidade alta, 2 mensagem
    a aprovar (``sugerida``), 3 oportunidade ``nova``. Os demais não são destaque."""
    corpo = card["corpo"]
    if card["tipo"] == "review_caso":
        if corpo["status"] == "resolvido":
            return None
        if _escalado_oraculo(card):
            return 0
        aberto = corpo["status"] in ("aberto", "em_tratamento")
        return 1 if aberto and corpo["classificacao"]["severidade"] == "alta" else None
    if card["tipo"] == "reativacao_mensagem":
        return 2 if card["estado"] == "sugerida" else None
    if card["tipo"] == "mercado_oportunidade":
        return 3 if card["estado"] == "nova" else None
    return None


def chave_oraculo(card: dict[str, Any]) -> tuple[Any, ...]:
    """Nível, depois a ordem da lista de origem (caixa 41.14, fila sem a janela, ranking)."""
    corpo = card["corpo"]
    if card["tipo"] == "review_caso":
        origem: tuple[Any, ...] = (
            PESO_SEVERIDADE[corpo["classificacao"]["severidade"]],
            -corpo["tempos"]["aberto_ha_dias"],
            datetime.fromisoformat(corpo["tempos"]["aberto_em"]).astimezone(UTC),
            corpo["caso_id"],
        )
    elif card["tipo"] == "reativacao_mensagem":
        origem = (-corpo["segmento"]["score_propensao"], corpo["cliente_pseudo"])
    else:
        origem = (corpo["posicao_ranking"],)
    return (nivel_oraculo(card), origem, card["card_id"])
