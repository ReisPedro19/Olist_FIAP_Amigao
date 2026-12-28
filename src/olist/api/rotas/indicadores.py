"""``GET /v1/indicadores`` e ``GET /v1/inicio`` (tarefa 21.3; Req 25.1, 25.2, 25.6, 25.7, 25.18,
48.8; R-18, D-I1; FE Req 6). Decisões em ``docs/decisoes/indicadores.md``.

**Indicadores (só Administrador, Decisão B).** O ``AutorizacaoAdminMiddleware`` nega o seller
antes do roteamento no prefixo ``/v1/indicadores``, e ``exigir_administrador`` repete a regra na
rota. As linhas vêm de ``v_indicadores`` (``dados.indicadores``) e a rota só as põe na forma do
contrato. ``periodo`` (``AAAA-MM``) escolhe o mês; sem ele vale o mês da Data_Referencia. Mês
posterior ao da Data_Referencia não tem medição: ``itens`` vazio. Sem Data_Referencia, ``periodo``
nulo e ``itens`` vazio. Só agregados: nenhum ``cliente_pseudo``, ``seller_id`` ou ``order_id``.

**Início (seller e Administrador).** O seller só lê o próprio ``seller_id`` (403
``ACESSO_NEGADO``), e ``seller_id`` fora da carga dá 404. A tela é montada sobre os Cards já
emitidos e guardados no repositório de Cards: a rota não roda pipeline (IN-P8). Só entram Cards
válidos no Esquema_Card 1.1, com Data_Referencia até a vigente, de agente habilitado. Mercado e
Reativação só entram para assinante do Olist Plus na Data_Referencia (R-12, F-D2).

- Indicadores do bloco (até quatro, FE Req 6.2): casos em aberto e pedidos atrasados (Reviews),
  oportunidades novas (Mercado) e mensagens para aprovar (Reativação). São contagens dos Cards do
  próprio seller, sem supressão (IN-P9).
- Destaques (até três, 48.8 e D-I1): caso escalado, caso de severidade alta, mensagem de reativação
  a aprovar com janela aberta e oportunidade nova. Dentro de cada nível vale a ordem da lista de
  origem: caixa de entrada (41.14, ``nucleo.casos.chave_de_ordem``), fila da Reativação (43.11:
  ``score_propensao`` decrescente e ``cliente_pseudo``) e ranking do Mercado (``posicao_ranking``).
  Empate final pelo ``card_id``. O Painel não reordena (FE Req 6.6).
- Prévia: o Card mais recente de cada agente (o último salvo). Caso escalado sai sem o rascunho,
  como na caixa de entrada (41.8).

Nada lê a data atual. As fontes chegam por ``ServicoIndicadores``, montado na raiz de composição.
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Any, Final, Protocol

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from olist.api.autorizacao import exigir_acesso_seller, exigir_administrador
from olist.api.erros import CodigoErro, ErroApi
from olist.api.identidade import Principal, obter_principal
from olist.api.montador_card import violacoes_do_card
from olist.api.rotas.contexto import AGENTES
from olist.nucleo.casos import chave_de_ordem

MENSAGEM_INDISPONIVEL: Final = (
    "Indicadores indisponíveis nesta instalação. Informe o código de correlação ao suporte."
)
MENSAGEM_SEM_DATA: Final = (
    "A tela Início ainda não tem Data_Referencia. Informe o código de correlação ao suporte."
)
MENSAGEM_SELLER: Final = "Seller não encontrado na carga."
PADRAO_PERIODO: Final = r"^\d{4}-(0[1-9]|1[0-2])$"

LIMITE_INDICADORES: Final = 4
LIMITE_PRIORIDADES: Final = 3
#: Tipo de Card de cada agente (Esquema_Card 1.1: o ``tipo`` fixa o ``agente``).
TIPO_DO_AGENTE: Final[Mapping[str, str]] = {
    "amigao": "amigao",
    "reviews_alertas": "review_caso",
    "mercado": "mercado_oportunidade",
    "reativacao": "reativacao_mensagem",
}
#: Módulos do Olist Plus: só para assinante (R-12, F-D2).
OLIST_PLUS: Final = frozenset({"mercado", "reativacao"})
STATUS_ABERTOS: Final = frozenset({"aberto", "em_tratamento"})
#: Níveis do critério 48.8, do mais urgente (0) ao menos urgente (3), com a severidade exibida.
NIVEL_ESCALADO: Final = 0
NIVEL_SEVERIDADE_ALTA: Final = 1
NIVEL_MENSAGEM: Final = 2
NIVEL_OPORTUNIDADE: Final = 3
SEVERIDADE_DO_NIVEL: Final = ("alta", "alta", "media", "baixa")
TITULO_DO_NIVEL: Final = (
    "Caso escalado para atendimento humano",
    "Caso de severidade alta para responder",
    "Mensagem de reativação para aprovar",
    "Nova oportunidade",
)

Card = Mapping[str, Any]


class LinhaIndicadorLida(Protocol):
    """Forma de uma linha de ``v_indicadores`` (``dados.indicadores.LinhaIndicador``)."""

    @property
    def indicador(self) -> str: ...
    @property
    def agente(self) -> str | None: ...
    @property
    def valor(self) -> float | None: ...
    @property
    def motivo(self) -> str | None: ...
    @property
    def base(self) -> float | str | None: ...
    @property
    def meta(self) -> float | str | None: ...
    @property
    def data_referencia(self) -> date: ...


class RepositorioCardsLido(Protocol):
    """Leitura do repositório de Cards (``nucleo.acoes.RepositorioCardsEmMemoria``)."""

    def listar(self, *, tipo: str, seller_id: str | None = None) -> list[dict[str, Any]]: ...


@dataclass(frozen=True)
class ServicoIndicadores:
    """Fontes das duas rotas. Cada função roda numa thread do servidor (pode ler o DuckDB).

    ``indicadores(ref, mes)`` devolve as linhas do mês. ``habilitados()`` lê a configuração
    vigente uma vez por pedido. ``assinante(seller_id, ref)`` é o portão do Olist Plus."""

    data_referencia: Callable[[], date | None]
    indicadores: Callable[[date, date], Sequence[LinhaIndicadorLida]]
    repositorio_cards: RepositorioCardsLido
    seller_existe: Callable[[str], bool]
    assinante: Callable[[str, date], bool]
    habilitados: Callable[[], Mapping[str, bool]]


router = APIRouter(prefix="/v1")


def _servico(request: Request) -> ServicoIndicadores:
    servico: ServicoIndicadores | None = getattr(request.app.state, "servico_indicadores", None)
    if servico is None:
        raise ErroApi(CodigoErro.ERRO_INTERNO, MENSAGEM_INDISPONIVEL)
    return servico


# --------------------------------------------------------------------------- indicadores


def montar_indicadores(periodo: str, linhas: Sequence[LinhaIndicadorLida]) -> dict[str, Any]:
    """Corpo de ``Indicadores``: uma linha de ``indicador_snapshot`` por item, na ordem dada."""
    return {
        "periodo": periodo,
        "itens": [
            {
                "indicador": x.indicador,
                "agente": x.agente,
                "valor": x.valor,
                "motivo": x.motivo,
                "base": x.base,
                "meta": x.meta,
                "data_referencia": x.data_referencia.isoformat(),
            }
            for x in linhas
        ],
    }


def _mes(periodo: str | None, dia: date) -> date:
    if periodo is None:
        return dia.replace(day=1)
    ano, mes = periodo.split("-")
    return date(int(ano), int(mes), 1)


# --------------------------------------------------------------------------- Início


def _escalado(card: Card) -> bool:
    corpo = card["corpo"]
    return bool(corpo["status"] == "escalado" or corpo["escalonamento"]["escalado"])


def _caso_aberto(card: Card) -> bool:
    return card["corpo"]["status"] in STATUS_ABERTOS and not _escalado(card)


def nivel_de_prioridade(card: Card) -> int | None:
    """Nível do critério 48.8 de um Card válido, ou ``None`` se ele não é destaque.

    A mensagem ``sugerida`` só existe com a janela aberta: o S3 não prepara mensagem com
    ``janela_fechada`` (IN-P10)."""
    tipo = card["tipo"]
    if tipo == "review_caso":
        if card["corpo"]["status"] == "resolvido":
            return None
        if _escalado(card):
            return NIVEL_ESCALADO
        alta = card["corpo"]["classificacao"]["severidade"] == "alta"
        return NIVEL_SEVERIDADE_ALTA if alta and _caso_aberto(card) else None
    if tipo == "reativacao_mensagem":
        return NIVEL_MENSAGEM if card["estado"] == "sugerida" else None
    if tipo == "mercado_oportunidade":
        return NIVEL_OPORTUNIDADE if card["estado"] == "nova" else None
    return None


def _ordem_na_origem(card: Card) -> tuple[Any, ...]:
    """Ordem da lista de origem do Card, dentro do nível (D-I1)."""
    corpo = card["corpo"]
    if card["tipo"] == "review_caso":
        return chave_de_ordem(card)
    if card["tipo"] == "reativacao_mensagem":
        return (-float(corpo["segmento"]["score_propensao"]), str(corpo["cliente_pseudo"]))
    return (int(corpo["posicao_ranking"]),)


def _titulo(card: Card, nivel: int) -> str:
    if nivel == NIVEL_OPORTUNIDADE:
        texto = card["corpo"].get("texto") or {}
        titulo = texto.get("titulo") or card["corpo"].get("nome_exibicao")
        if isinstance(titulo, str) and titulo.strip():
            return f"Nova oportunidade: {titulo.strip()}"
    return TITULO_DO_NIVEL[nivel]


def ordenar_destaques(cards: Sequence[Card]) -> list[tuple[int, Card]]:
    """Todos os destaques com o nível, na ordem do critério 48.8. Ordenação estável e total."""
    com_nivel = [(n, c) for c in cards if (n := nivel_de_prioridade(c)) is not None]
    return sorted(com_nivel, key=lambda x: (x[0], _ordem_na_origem(x[1]), str(x[1]["card_id"])))


def _data_do_card(card: Card) -> date | None:
    try:
        return date.fromisoformat(str(card["data_referencia"]))
    except (KeyError, ValueError):
        return None


def _visivel(card: Card, data_referencia: date) -> bool:
    """Card válido no Esquema_Card 1.1 e com Data_Referencia até a vigente."""
    dia = _data_do_card(card)
    return dia is not None and dia <= data_referencia and not violacoes_do_card(card)


def _previa(cards: Sequence[Card]) -> dict[str, Any] | None:
    if not cards:
        return None
    previa = copy.deepcopy(dict(cards[-1]))
    if previa["tipo"] == "review_caso" and _escalado(previa):
        previa["corpo"].pop("rascunho", None)
    return previa


def _indicador(
    id_: str, rotulo: str, cards: Sequence[Card], data_referencia: date
) -> dict[str, Any]:
    n = len(cards)
    return {
        "id": id_,
        "rotulo": rotulo,
        "valor": n,
        "origem": {"data_referencia": data_referencia.isoformat(), "n": n},
    }


def montar_inicio(
    seller_id: str,
    data_referencia: date,
    cards_por_agente: Mapping[str, Sequence[Card]],
    habilitados: Mapping[str, bool],
    assinante: bool,
) -> dict[str, Any]:
    """Corpo de ``Inicio``. ``cards_por_agente`` traz os Cards do seller na ordem do último
    salvamento. Nenhuma conta além de contagem e ordenação."""
    ativos = {
        a for a in AGENTES if habilitados.get(a, False) and (a not in OLIST_PLUS or assinante)
    }
    visiveis = {
        a: [c for c in cards_por_agente.get(a, ()) if _visivel(c, data_referencia)]
        if a in ativos
        else []
        for a in AGENTES
    }
    indicadores: list[dict[str, Any]] = []
    if "reviews_alertas" in ativos:
        abertos = [c for c in visiveis["reviews_alertas"] if _caso_aberto(c)]
        atrasados = [c for c in abertos if c["corpo"]["tipo"] == "atraso"]
        indicadores.append(
            _indicador("casos_em_aberto", "Casos em aberto", abertos, data_referencia)
        )
        indicadores.append(
            _indicador("pedidos_atrasados", "Pedidos atrasados", atrasados, data_referencia)
        )
    if "mercado" in ativos:
        novas = [c for c in visiveis["mercado"] if c["estado"] == "nova"]
        indicadores.append(
            _indicador("oportunidades_novas", "Oportunidades novas", novas, data_referencia)
        )
    if "reativacao" in ativos:
        sugeridas = [c for c in visiveis["reativacao"] if c["estado"] == "sugerida"]
        indicadores.append(
            _indicador(
                "mensagens_para_aprovar", "Mensagens para aprovar", sugeridas, data_referencia
            )
        )
    destaques = ordenar_destaques([c for a in AGENTES for c in visiveis[a]])
    return {
        "seller_id": seller_id,
        "data_referencia": data_referencia.isoformat(),
        "indicadores": indicadores[:LIMITE_INDICADORES],
        "prioridades": [
            {
                "agente": str(c["agente"]),
                "severidade": SEVERIDADE_DO_NIVEL[n],
                "titulo": _titulo(c, n),
                "card_id": str(c["card_id"]),
            }
            for n, c in destaques[:LIMITE_PRIORIDADES]
        ],
        "agentes": [
            {
                "agente": a,
                "habilitado": bool(habilitados.get(a, False)),
                "previa": _previa(visiveis[a]),
            }
            for a in AGENTES
        ],
    }


def _ler_inicio(servico: ServicoIndicadores, seller_id: str) -> dict[str, Any]:
    if not servico.seller_existe(seller_id):
        raise ErroApi(CodigoErro.RECURSO_NAO_ENCONTRADO, MENSAGEM_SELLER)
    dia = servico.data_referencia()
    if dia is None:
        raise ErroApi(CodigoErro.ERRO_INTERNO, MENSAGEM_SEM_DATA)
    habilitados = servico.habilitados()  # uma leitura da configuração por pedido (Req 30.7)
    cards = {
        a: servico.repositorio_cards.listar(tipo=TIPO_DO_AGENTE[a], seller_id=seller_id)
        for a in AGENTES
    }
    assinante = servico.assinante(seller_id, dia)
    return montar_inicio(seller_id, dia, cards, habilitados, assinante)


# --------------------------------------------------------------------------- rotas

PeriodoConsulta = Annotated[str | None, Query(pattern=PADRAO_PERIODO)]


@router.get(
    "/indicadores",
    operation_id="consultar_indicadores",
    response_model=None,
    summary="Indicadores de negócio",
    tags=["Log, métricas e indicadores"],
)
async def consultar_indicadores(
    request: Request,
    _principal: Annotated[Principal, Depends(exigir_administrador)],
    periodo: PeriodoConsulta = None,
) -> JSONResponse:
    servico = _servico(request)
    dia = await run_in_threadpool(servico.data_referencia)
    if dia is None:
        return JSONResponse({"periodo": None, "itens": []})
    mes = _mes(periodo, dia)
    linhas = await run_in_threadpool(servico.indicadores, dia, mes)
    return JSONResponse(montar_indicadores(f"{mes.year:04d}-{mes.month:02d}", linhas))


@router.get(
    "/inicio",
    operation_id="obter_inicio",
    response_model=None,
    summary="Dados da tela Início",
    tags=["Início"],
)
async def obter_inicio(
    request: Request,
    principal: Annotated[Principal, Depends(obter_principal)],
    seller_id: Annotated[str, Query(min_length=1, max_length=128)],
) -> JSONResponse:
    exigir_acesso_seller(principal, seller_id)  # antes de qualquer leitura: não revela existência
    servico = _servico(request)
    return JSONResponse(await run_in_threadpool(_ler_inicio, servico, seller_id))


__all__ = [
    "LinhaIndicadorLida",
    "RepositorioCardsLido",
    "ServicoIndicadores",
    "montar_indicadores",
    "montar_inicio",
    "nivel_de_prioridade",
    "ordenar_destaques",
    "router",
]
