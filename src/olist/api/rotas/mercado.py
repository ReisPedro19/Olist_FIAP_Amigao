"""``GET /v1/mercado/oportunidades`` e ``GET /v1/mercado/relatorio-semanal`` (tarefa 18.8; Req 42.8,
42.11, 42.12, 16.12, 16.13, 16.17 a 16.19, 16.21, 16.22, 17.4, 17.5; R-12, R-21).
A rota autentica, confere o escopo do seller e entrega a leitura ao ``ServicoMercado``. O serviço
não calcula número de negócio: o pipeline do Mercado (S1 a S4, ``agentes.mercado``) o calcula, e o
Montador de Card valida cada Card contra o Esquema_Card 1.1. A camada ``api`` não importa
``agentes``, então tudo o que vem de lá chega por ``Protocol`` ou por função injetada pela raiz de
composição. As decisões estão em ``docs/decisoes/mercado-api.md``.
**Oportunidades.** O serviço fixa a ``versao_config`` e a Data_Referencia no início da leitura
(Req 30.7) e pergunta ao pipeline. Seller que não assina o Olist Plus recebe 200 com
``assinante = false``, sem itens e sem motivo (Req 42.11 e 42.12), e o pipeline para no portão
(R-12). Para o assinante:
- ``motivo_lista_vazia`` vem do S1 quando ele não está apto (``sem_data_referencia``,
  ``sem_carga``) e do S3 quando o S1 está apto (``amostra_insuficiente``). Com itens, é nulo.
- ``atingiram_piso`` é a quantidade do S3, e fica nula se o S3 não rodou.
- ``perfil_insuficiente`` (D-M4) é aviso da lista e nunca motivo de lista vazia.
- Até 5 Cards ``mercado_oportunidade``, na ordem do ranking, com ``trilha`` (F1), ``decisoes``
  (Req 48.3) e o estado vindo de ``interesse_mercado``. A oportunidade ignorada na Data_Referencia
  fica oculta (Req 17.10). O Card ignorado volta a aparecer na próxima Data_Referencia, porque o
  ``oportunidade_id`` leva a data.
- A cada execução do S3 o serviço grava no Log_Estruturado o que ``ResultadoRanking.para_log()``
  reúne e ``descartados_incompletos`` (Req 16.21 e 16.22), sem PII.
O ranking de um seller é calculado uma vez por ``(Data_Referencia, versao_config)`` e guardado em
memória (design, "O ranking é calculado uma vez e guardado"). Os Cards ficam no
``RepositorioCards``, de onde o Serviço de Ações os lê.
**Relatório.** Devolve o relatório mais recente do seller assinante. O ``conteudo.oportunidades``
traz Cards montados na leitura a partir do ranking guardado (R8 de ``mercado-relatorio-semanal``),
e ``conteudo.perfil_insuficiente`` repete a flag (Req 17.5). Sem relatório, ou sem assinatura
vigente, a resposta é 404 ``RECURSO_NAO_ENCONTRADO``.
**Erros.** Falha de etapa SQL ou REGRA responde 500 ``ERRO_INTERNO`` sem estimativa (R-21). Card
fora do Esquema_Card responde 500 ``CARD_INVALIDO``. Agente desabilitado responde 409
``AGENTE_DESABILITADO``. Sem o serviço, a rota responde 500 ``ERRO_INTERNO``.
**RBAC.** Seller só lê o próprio ``seller_id`` (403 ``ACESSO_NEGADO``). O Administrador informa o
``seller_id``.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Annotated, Any, Final, Protocol

from fastapi import APIRouter, Depends, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from olist.api.erros import (
    MENSAGEM_ERRO_INTERNO,
    CodigoErro,
    ErroApi,
    correlacao_da,
)
from olist.api.identidade import Principal, obter_principal
from olist.api.montador_card import EntradaCard, MontadorCard
from olist.api.rotas.reviews import _seller_da_consulta
from olist.dados.estado import LinhaRelatorioSemanal
from olist.nucleo.acoes import RepositorioCards
from olist.nucleo.agendador import SELLER_DA_PLATAFORMA
from olist.nucleo.orquestrador import Evento
from olist.observabilidade.log_estruturado import LogEstruturado

AGENTE: Final = "mercado"
TIPO_CARD: Final = "mercado_oportunidade"
SUBAGENTE_S3: Final = "concorrencia_ranking"
EVENTO_RANKING_S3: Final = "mercado_s3_ranking"
EVENTO_ETAPA_FALHOU: Final = "mercado_etapa_falhou"
VERSAO_INICIAL_DO_CARD: Final = 1
PREFIXO_CARD_ID: Final = "card-mercado-"
STATUS_NOVA: Final = "nova"
ACAO_SEGUIR: Final = "seguir"
ACAO_IGNORAR: Final = "ignorar"
ACAO_REGISTRAR_INTERESSE: Final = "registrar_interesse"
#: Estado do Card que cada ação grava em ``interesse_mercado``, da mais forte para a mais fraca.
_ESTADO_POR_ACAO: Final = (
    (ACAO_SEGUIR, "seguida"),
    (ACAO_IGNORAR, "ignorada"),
    (ACAO_REGISTRAR_INTERESSE, "interesse"),
)
ESTADO_IGNORADA: Final = "ignorada"
EVENTO_RELATORIO_SEMANAL: Final = "relatorio_semanal"
MENSAGEM_AGENTE_DESABILITADO: Final = "O Mercado está desabilitado nesta instalação."
MENSAGEM_INDISPONIVEL: Final = (
    "O Mercado está indisponível nesta instalação. Informe o código de correlação ao suporte."
)
MENSAGEM_SEM_RELATORIO: Final = "Ainda não há relatório semanal para este seller."


class RankingLido(Protocol):
    """O que o serviço lê do ``ResultadoRanking`` do S3."""

    @property
    def atingiram_piso(self) -> int: ...
    @property
    def descartados_incompletos(self) -> int: ...
    @property
    def oportunidades(self) -> Sequence[Any]: ...
    def para_log(self) -> dict[str, Any]: ...


class AnaliseLida(Protocol):
    """O que o serviço lê da ``AnaliseMercado`` do pipeline."""

    @property
    def seller_id(self) -> str: ...
    @property
    def assinante(self) -> bool: ...
    @property
    def perfil_insuficiente(self) -> bool: ...
    @property
    def motivo_lista_vazia(self) -> str | None: ...
    @property
    def ranking(self) -> RankingLido | None: ...


class AnalisadorMercado(Protocol):
    """O pipeline do Mercado (``agentes.mercado.pipeline.PipelineMercado``)."""

    def assinante(self, seller_id: str, data_referencia: date | None) -> bool: ...

    def analisar(
        self,
        seller_id: str,
        data_referencia: date | None,
        versao_config: int,
        *,
        correlacao: str | None = None,
    ) -> Any: ...


#: ``analise -> ranking guardado`` e ``analise -> explicações do S4`` (``agentes.mercado.cards``).
RankingDaAnalise = Callable[[Any], Mapping[str, Any]]
ExplicacoesDaAnalise = Callable[[Any], Sequence[Mapping[str, Any]]]
#: ``(ranking, explicacoes, nomes, status_de) -> campos dos Cards`` (``campos_dos_cards``).
CamposDosCards = Callable[..., list[dict[str, Any]]]
LerInteresses = Callable[[str], Sequence[Mapping[str, Any]]]
LerRelatorio = Callable[[str], LinhaRelatorioSemanal | None]


@dataclass(frozen=True)
class VisaoDoChat:
    """O que o chat do Mercado lê: a análise do pipeline e os Cards da lista (na ordem do
    ranking, também as ocultas por ``ignorar``)."""

    analise: Any
    cards: tuple[dict[str, Any], ...]


def _id_do_card(oportunidade_id: str) -> str:
    """Um Card por oportunidade: o ``card_id`` deriva do ``oportunidade_id``, que já leva o
    seller, a Data_Referencia, a categoria e a UF."""
    return PREFIXO_CARD_ID + oportunidade_id


def _estado_dos_interesses(
    interesses: Sequence[Mapping[str, Any]], data_referencia: date
) -> Callable[[str, str, str], str]:
    """``(oportunidade_id, categoria, uf) -> estado`` lido de ``interesse_mercado``: só valem as
    linhas da Data_Referencia do Card, e a ação mais forte vence (``seguir``, ``ignorar``,
    ``registrar_interesse``)."""
    acoes: dict[tuple[str, str], set[str]] = {}
    for linha in interesses:
        if linha.get("data_referencia") == data_referencia:
            chave = (str(linha["categoria"]), str(linha["uf"]))
            acoes.setdefault(chave, set()).add(str(linha["acao"]))

    def estado(_oportunidade_id: str, categoria: str, uf: str) -> str:
        feitas = acoes.get((categoria, uf), set())
        return next((e for a, e in _ESTADO_POR_ACAO if a in feitas), STATUS_NOVA)

    return estado


def _instante_iso(valor: datetime) -> str:
    """``gerado_em`` do Estado é UTC sem fuso (ADR-007): sai com ``+00:00``."""
    return (valor if valor.tzinfo is not None else valor.replace(tzinfo=UTC)).isoformat()


@dataclass
class ServicoMercado:
    """Leitura do Mercado para o Painel. Tudo o que muda (data, versão, relógio) é injetado."""

    analisador: AnalisadorMercado
    montador: MontadorCard
    log: LogEstruturado
    repositorio_cards: RepositorioCards
    ranking_da_analise: RankingDaAnalise
    explicacoes_da_analise: ExplicacoesDaAnalise
    campos_dos_cards: CamposDosCards
    nomes_categoria: Mapping[str, str]
    ler_interesses: LerInteresses
    ler_relatorio: LerRelatorio
    data_referencia: Callable[[], date | None]
    versao_config: Callable[[], int]
    agente_habilitado: Callable[[], bool]
    modo_simulado: Callable[[], bool]
    #: ``Orquestrador.encaminhar`` do Mercado (``relatorio_semanal`` chega ao ``AgenteMercado``).
    encaminhar: Callable[[Evento, date, str], Any] | None = None
    _guardado: dict[str, tuple[tuple[date | None, int], Any]] = field(
        default_factory=dict, init=False, repr=False
    )
    _trava: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)

    # ------------------------------------------------------------------ análise guardada
    def _analise(
        self, seller_id: str, referencia: date | None, versao: int, correlacao: str
    ) -> Any:
        """Análise do seller na ``(Data_Referencia, versao_config)``, calculada uma vez. A
        execução do S3 vai ao Log_Estruturado (16.21, 16.22). O pipeline fica fora da trava:
        duas requisições simultâneas podem calcular, e a última guarda o mesmo resultado."""
        chave = (referencia, versao)
        with self._trava:
            guardado = self._guardado.get(seller_id)
        if guardado is not None and guardado[0] == chave:
            return guardado[1]
        try:
            analise = self.analisador.analisar(seller_id, referencia, versao, correlacao=correlacao)
        except Exception as erro:  # R-21: falha de etapa SQL ou REGRA não gera estimativa
            self.log.registrar(
                correlacao=correlacao,
                evento=EVENTO_ETAPA_FALHOU,
                agente=AGENTE,
                versao_config=versao,
                resultado={"excecao": type(erro).__name__},
            )
            raise ErroApi(CodigoErro.ERRO_INTERNO, MENSAGEM_ERRO_INTERNO) from None
        self._registrar_s3(analise, referencia, versao, correlacao)
        with self._trava:
            self._guardado[seller_id] = (chave, analise)
        return analise

    def _registrar_s3(
        self, analise: AnaliseLida, referencia: date | None, versao: int, correlacao: str
    ) -> None:
        """Req 16.21 e 16.22: ``para_log()`` do S3 e ``descartados_incompletos``."""
        ranking = analise.ranking
        if ranking is None or referencia is None:
            return
        self.log.registrar(
            correlacao=correlacao,
            evento=EVENTO_RANKING_S3,
            agente=AGENTE,
            subagente=SUBAGENTE_S3,
            versao_config=versao,
            resultado=ranking.para_log(),
            detalhes={
                "seller_id": analise.seller_id,
                "data_referencia": referencia.isoformat(),
                "descartados_incompletos": ranking.descartados_incompletos,
            },
            chaves_isentas=frozenset({"seller_id"}),
        )

    # ------------------------------------------------------------------ Cards
    def _montar(
        self,
        item: Mapping[str, Any],
        *,
        seller_id: str,
        correlacao: str,
        versao_config: int,
        versao_card: int,
    ) -> dict[str, Any]:
        return self.montador.montar(
            EntradaCard(
                tipo=TIPO_CARD,
                card_id=_id_do_card(str(item["oportunidade_id"])),
                versao_card=versao_card,
                seller_id=seller_id,
                correlacao=correlacao,
                versao_config=versao_config,
                data_referencia=date.fromisoformat(str(item["data_referencia"])),
                modo_simulado=self.modo_simulado(),
                parametros={},
                **item["campos"],
            )
        )

    def _campos(
        self, ranking: Mapping[str, Any], explicacoes: Sequence[Mapping[str, Any]], seller_id: str
    ) -> list[dict[str, Any]]:
        interesses = self.ler_interesses(seller_id)
        lista = ranking["oportunidades"]
        if not lista:
            return []
        referencia = date.fromisoformat(str(lista[0]["origem"]["data_referencia"]))
        return self.campos_dos_cards(
            ranking,
            explicacoes,
            nomes_categoria=self.nomes_categoria,
            status_de=_estado_dos_interesses(interesses, referencia),
        )

    def _cards_da_analise(
        self, analise: Any, *, correlacao: str, versao_config: int
    ) -> list[dict[str, Any]]:
        """Cards da lista do seller, já no ``RepositorioCards``. Card guardado na mesma versão de
        configuração vale como está, porque o Serviço de Ações é dono do estado e da
        ``versao_card``. Com outra versão, o Card nasce de novo e herda o estado do guardado."""
        itens = self._campos(
            self.ranking_da_analise(analise),
            self.explicacoes_da_analise(analise),
            analise.seller_id,
        )
        cards: list[dict[str, Any]] = []
        for item in itens:
            guardado = self.repositorio_cards.obter(_id_do_card(item["oportunidade_id"]))
            if guardado is not None and guardado.get("versao_config") == versao_config:
                cards.append(dict(guardado))
                continue
            versao_card = VERSAO_INICIAL_DO_CARD
            if guardado is not None:
                versao_card = int(guardado["versao_card"]) + 1
                item["campos"]["corpo"]["status"] = guardado["estado"]
            card = self._montar(
                item,
                seller_id=analise.seller_id,
                correlacao=correlacao,
                versao_config=versao_config,
                versao_card=versao_card,
            )
            self.repositorio_cards.salvar(card)
            cards.append(card)
        return cards

    # ------------------------------------------------------------------ oportunidades
    def oportunidades(self, seller_id: str, *, correlacao: str) -> dict[str, Any]:
        """``Oportunidades`` do OpenAPI para o seller, ou ``ErroApi`` (409, 500)."""
        if not self.agente_habilitado():
            raise ErroApi(CodigoErro.AGENTE_DESABILITADO, MENSAGEM_AGENTE_DESABILITADO)
        referencia, versao = self.data_referencia(), self.versao_config()
        analise: AnaliseLida = self._analise(seller_id, referencia, versao, correlacao)
        resposta: dict[str, Any] = {
            "seller_id": seller_id,
            "data_referencia": None if referencia is None else referencia.isoformat(),
            "assinante": analise.assinante,
            "motivo_lista_vazia": None,
            "perfil_insuficiente": False,
            "atingiram_piso": None,
            "itens": [],
        }
        if not analise.assinante:
            return resposta
        cards = self._cards_da_analise(analise, correlacao=correlacao, versao_config=versao)
        visiveis = [c for c in cards if c["estado"] != ESTADO_IGNORADA]
        ranking = analise.ranking
        resposta["perfil_insuficiente"] = analise.perfil_insuficiente
        resposta["atingiram_piso"] = None if ranking is None else ranking.atingiram_piso
        resposta["itens"] = visiveis
        resposta["motivo_lista_vazia"] = None if cards else analise.motivo_lista_vazia
        return resposta

    # ------------------------------------------------------------------ evento semanal
    def gerar_relatorio_semanal(self, data_referencia: date, *, correlacao: str) -> Any:
        """Entrega o evento ``relatorio_semanal`` da Data_Referencia ao Orquestrador, que o
        roteia ao ``AgenteMercado`` pela tabela de eventos. Sem rota HTTP: o Agendador e os
        testes a chamam. Fora da quinta-feira o agente não grava nada (Req 17.5)."""
        if self.encaminhar is None:
            raise ErroApi(CodigoErro.ERRO_INTERNO, MENSAGEM_INDISPONIVEL)
        iso = data_referencia.isoformat()
        evento = Evento(
            tipo=EVENTO_RELATORIO_SEMANAL,
            identificador=iso,
            seller_id=SELLER_DA_PLATAFORMA,
            payload={"data_referencia": iso},
        )
        return self.encaminhar(evento, data_referencia, correlacao)

    # ------------------------------------------------------------------ chat
    def visao_do_chat(self, seller_id: str, *, correlacao: str) -> VisaoDoChat | None:
        """Análise e Cards que o chat do Mercado explica, ou ``None`` sem análise (não assinante,
        sem Data_Referencia, sem ranking ou com falha de etapa: o chat não estima)."""
        referencia, versao = self.data_referencia(), self.versao_config()
        if referencia is None or not self.agente_habilitado():
            return None
        try:
            analise: AnaliseLida = self._analise(seller_id, referencia, versao, correlacao)
            if not analise.assinante or analise.ranking is None:
                return None
            cards = self._cards_da_analise(analise, correlacao=correlacao, versao_config=versao)
        except ErroApi:
            return None  # a falha já foi ao Log_Estruturado, e o chat responde "sem análise"
        return VisaoDoChat(analise, tuple(cards))

    # ------------------------------------------------------------------ relatório
    def relatorio_semanal(self, seller_id: str, *, correlacao: str) -> dict[str, Any]:
        """``RelatorioSemanal`` do OpenAPI, ou ``ErroApi`` 404 sem relatório do assinante."""
        linha = self.ler_relatorio(seller_id)
        if linha is None or not self.analisador.assinante(seller_id, self.data_referencia()):
            raise ErroApi(CodigoErro.RECURSO_NAO_ENCONTRADO, MENSAGEM_SEM_RELATORIO)
        conteudo: dict[str, Any] = json.loads(linha.conteudo)
        ranking: dict[str, Any] = json.loads(linha.ranking)
        itens = self._campos(ranking, conteudo.get("explicacoes", []), seller_id)
        conteudo["oportunidades"] = [
            self._montar(
                item,
                seller_id=seller_id,
                correlacao=correlacao,
                versao_config=linha.versao_config,
                versao_card=VERSAO_INICIAL_DO_CARD,
            )
            for item in itens
        ]
        conteudo["perfil_insuficiente"] = bool(linha.perfil_insuficiente)
        return {
            "seller_id": seller_id,
            "data_referencia": linha.data_referencia.isoformat(),
            "gerado_em": _instante_iso(linha.gerado_em),
            "conteudo": conteudo,
        }


router = APIRouter(prefix="/v1", tags=["Olist Plus · Mercado"])


def _servico(request: Request) -> ServicoMercado:
    servico: ServicoMercado | None = getattr(request.app.state, "servico_mercado", None)
    if servico is None:
        raise ErroApi(CodigoErro.ERRO_INTERNO, MENSAGEM_INDISPONIVEL)
    return servico


@router.get(
    "/mercado/oportunidades",
    operation_id="listar_oportunidades_mercado",
    response_model=None,
    summary="Top 5 de oportunidades",
)
async def listar_oportunidades_mercado(
    request: Request,
    principal: Annotated[Principal, Depends(obter_principal)],
    seller_id: Annotated[str | None, Query(min_length=1, max_length=128)] = None,
) -> JSONResponse:
    servico = _servico(request)
    alvo = _seller_da_consulta(principal, seller_id)
    resposta = await run_in_threadpool(
        servico.oportunidades, alvo, correlacao=correlacao_da(request)
    )
    return JSONResponse(resposta)


@router.get(
    "/mercado/relatorio-semanal",
    operation_id="obter_relatorio_semanal",
    response_model=None,
    summary="Relatório semanal mais recente",
)
async def obter_relatorio_semanal(
    request: Request,
    principal: Annotated[Principal, Depends(obter_principal)],
    seller_id: Annotated[str | None, Query(min_length=1, max_length=128)] = None,
) -> JSONResponse:
    servico = _servico(request)
    alvo = _seller_da_consulta(principal, seller_id)
    resposta = await run_in_threadpool(
        servico.relatorio_semanal, alvo, correlacao=correlacao_da(request)
    )
    return JSONResponse(resposta)


__all__ = ["ServicoMercado", "VisaoDoChat", "router"]
