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
- ``ocultas_por_ignorar`` conta as oportunidades da Data_Referencia que o seller ignorou, e
  ``aviso_lista`` é o texto do S4 (Req 17.4) sobre a lista antes de ocultar as ignoradas. Os dois
  são nulos para o não assinante.
O ranking de um seller é calculado uma vez por ``(Data_Referencia, versao_config)`` e guardado em
memória (design, "O ranking é calculado uma vez e guardado"). Os Cards ficam no
``RepositorioCards``, de onde o Serviço de Ações os lê.
**Concorrência.** Uma trava por ``seller_id`` cerca o cálculo da análise e a montagem dos Cards.
A gravação do Card remontado é condicionada à ``versao_card`` lida (``salvar_se_versao``): uma
ação do Serviço de Ações que chega no meio não é sobrescrita.
**Relatório (18.13, Req 17.12, 42.8).** Devolve o relatório mais recente do seller assinante. A
coluna ``ranking`` é a fonte das oportunidades: ``conteudo.oportunidades`` traz os Cards montados na
leitura a partir dela (R8 e R15 de ``mercado-relatorio-semanal``). O resto do ``conteudo`` (resumo,
janela, origem, ``atingiram_piso``, ``aviso_lista``) vem de ``conteudo_do_relatorio``, injetada
pela composição, que preenche os campos que uma linha antiga não tem. As explicações do S4 ficam
gravadas no ``conteudo`` e só servem para montar os Cards: não saem na resposta (M2 do #379).
``conteudo.perfil_insuficiente`` repete a flag (Req 17.5). Sem relatório, ou sem assinatura
vigente, a resposta é 404 ``RECURSO_NAO_ENCONTRADO``.
**Erros.** Falha de etapa SQL ou REGRA responde 500 ``ERRO_INTERNO`` sem estimativa (R-21). Card
fora do Esquema_Card responde 500 ``CARD_INVALIDO``. Agente desabilitado responde 409
``AGENTE_DESABILITADO``. Sem o serviço, a rota responde 500 ``ERRO_INTERNO``.
**RBAC.** Seller só lê o próprio ``seller_id`` (403 ``ACESSO_NEGADO``). O Administrador informa o
``seller_id``.
"""

from __future__ import annotations

import copy
import json
import re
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
from olist.nucleo.acoes import RepositorioCardsComVersao, TravasPorChave
from olist.nucleo.agendador import SELLER_DA_PLATAFORMA
from olist.nucleo.orquestrador import Evento
from olist.observabilidade.log_estruturado import LogEstruturado

AGENTE: Final = "mercado"
TIPO_CARD: Final = "mercado_oportunidade"
SUBAGENTE_S3: Final = "concorrencia_ranking"
EVENTO_RANKING_S3: Final = "mercado_s3_ranking"
EVENTO_ETAPA_FALHOU: Final = "mercado_etapa_falhou"
VERSAO_INICIAL_DO_CARD: Final = 1
#: Quantas vezes a remontagem de um Card tenta gravar quando o Serviço de Ações o mudou no meio.
TENTATIVAS_DE_GRAVACAO: Final = 3
#: Formatos que o Log_Estruturado pode isentar da omissão de 32 hexadecimais: o ``seller_id`` do
#: Olist (32 hexadecimais em minúsculas) e o ``oportunidade_id`` do S3 (``op_`` e 16 hexadecimais).
_SELLER_ID_OLIST: Final = re.compile(r"[0-9a-f]{32}")
_OPORTUNIDADE_ID: Final = re.compile(r"op_[0-9a-f]{16}")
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
    def omitidas_por_corte(self) -> int: ...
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


class AvisoDaLista(Protocol):
    """``(mostradas, atingiram_piso, *, omitidas_por_corte) -> aviso`` do S4
    (``s4_explicador.aviso_da_lista``, Req 17.4)."""

    def __call__(
        self, mostradas: int, atingiram_piso: int, *, omitidas_por_corte: int
    ) -> str | None: ...


#: ``(conteudo gravado, ranking, Data_Referencia, perfil_insuficiente) -> conteudo`` do contrato,
#: sem ``oportunidades`` (``relatorio_semanal.conteudo_de_leitura``).
ConteudoDoRelatorio = Callable[[Mapping[str, Any], Mapping[str, Any], date, bool], dict[str, Any]]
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
    repositorio_cards: RepositorioCardsComVersao
    ranking_da_analise: RankingDaAnalise
    explicacoes_da_analise: ExplicacoesDaAnalise
    campos_dos_cards: CamposDosCards
    aviso_da_lista: AvisoDaLista
    nomes_categoria: Mapping[str, str]
    ler_interesses: LerInteresses
    ler_relatorio: LerRelatorio
    data_referencia: Callable[[], date | None]
    versao_config: Callable[[], int]
    agente_habilitado: Callable[[], bool]
    modo_simulado: Callable[[], bool]
    conteudo_do_relatorio: ConteudoDoRelatorio
    #: ``Orquestrador.encaminhar`` do Mercado (``relatorio_semanal`` chega ao ``AgenteMercado``).
    encaminhar: Callable[[Evento, date, str], Any] | None = None
    _guardado: dict[str, tuple[tuple[date | None, int], Any]] = field(
        default_factory=dict, init=False, repr=False
    )
    _trava: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)
    #: Uma trava por ``seller_id`` em volta de "calcular e guardar a análise" e de "montar e
    #: salvar os Cards": duas leituras do mesmo seller não rodam o pipeline duas vezes.
    _travas_seller: TravasPorChave = field(default_factory=TravasPorChave, init=False, repr=False)

    # ------------------------------------------------------------------ análise guardada
    def _analise(
        self, seller_id: str, referencia: date | None, versao: int, correlacao: str
    ) -> Any:
        """Análise do seller na ``(Data_Referencia, versao_config)``, calculada uma vez. A
        execução do S3 vai ao Log_Estruturado (16.21, 16.22). Roda sob a trava do seller: a
        segunda leitura simultânea espera e usa o guardado."""
        with self._travas_seller.travar(seller_id):
            return self._analise_sob_trava(seller_id, referencia, versao, correlacao)

    def _analise_sob_trava(
        self, seller_id: str, referencia: date | None, versao: int, correlacao: str
    ) -> Any:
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
        """Req 16.21 e 16.22: ``para_log()`` do S3 e ``descartados_incompletos``. O ``seller_id`` só
        fica isento da omissão de 32 hexadecimais com o formato do Olist, e o ``oportunidade_id``
        de ``resultado.itens[]`` só com o formato do S3 e o seller validado."""
        ranking = analise.ranking
        if ranking is None or referencia is None:
            return
        resultado = ranking.para_log()
        seller_valido = _SELLER_ID_OLIST.fullmatch(analise.seller_id) is not None
        ids_validos = seller_valido and all(
            isinstance(i, Mapping)
            and isinstance(i.get("oportunidade_id"), str)
            and _OPORTUNIDADE_ID.fullmatch(i["oportunidade_id"]) is not None
            for i in resultado.get("itens", [])
        )
        self.log.registrar(
            correlacao=correlacao,
            evento=EVENTO_RANKING_S3,
            agente=AGENTE,
            subagente=SUBAGENTE_S3,
            versao_config=versao,
            resultado=resultado,
            detalhes={
                "seller_id": analise.seller_id,
                "data_referencia": referencia.isoformat(),
                "descartados_incompletos": ranking.descartados_incompletos,
            },
            chaves_isentas=frozenset({"seller_id"}) if seller_valido else frozenset(),
            chaves_isentas_resultado=frozenset({"oportunidade_id"}) if ids_validos else frozenset(),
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
        """Cards da lista do seller, já no ``RepositorioCards``, sob a trava do seller."""
        with self._travas_seller.travar(str(analise.seller_id)):
            itens = self._campos(
                self.ranking_da_analise(analise),
                self.explicacoes_da_analise(analise),
                analise.seller_id,
            )
            return [
                self._card_do_item(
                    item,
                    seller_id=analise.seller_id,
                    correlacao=correlacao,
                    versao_config=versao_config,
                )
                for item in itens
            ]

    def _card_do_item(
        self, item: Mapping[str, Any], *, seller_id: str, correlacao: str, versao_config: int
    ) -> dict[str, Any]:
        """Card guardado na mesma versão de configuração vale como está, porque o Serviço de
        Ações é dono do estado e da ``versao_card``. Com outra versão, o Card nasce de novo e herda
        o estado do guardado. A gravação só vale se o guardado ainda tem a ``versao_card`` lida:
        se o Serviço de Ações mudou o Card no meio (``ignorar``, por exemplo), a remontagem lê de
        novo e herda o estado novo. Esgotadas as tentativas, fica o Card vigente."""
        card_id = _id_do_card(str(item["oportunidade_id"]))
        for _ in range(TENTATIVAS_DE_GRAVACAO):
            guardado = self.repositorio_cards.obter(card_id)
            if guardado is not None and guardado.get("versao_config") == versao_config:
                return dict(guardado)
            entrada = copy.deepcopy(dict(item))
            versao_lida = None if guardado is None else int(guardado["versao_card"])
            if guardado is not None:
                entrada["campos"]["corpo"]["status"] = guardado["estado"]
            card = self._montar(
                entrada,
                seller_id=seller_id,
                correlacao=correlacao,
                versao_config=versao_config,
                versao_card=VERSAO_INICIAL_DO_CARD if versao_lida is None else versao_lida + 1,
            )
            if self.repositorio_cards.salvar_se_versao(card, versao_lida):
                return card
        vigente = self.repositorio_cards.obter(card_id)
        if vigente is None:
            raise ErroApi(CodigoErro.ERRO_INTERNO, MENSAGEM_ERRO_INTERNO)
        return dict(vigente)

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
            "ocultas_por_ignorar": None,
            "aviso_lista": None,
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
        resposta["ocultas_por_ignorar"] = len(cards) - len(visiveis)
        # Req 17.4: o aviso do S4 sobre a lista do ranking, antes de ocultar as ignoradas.
        resposta["aviso_lista"] = (
            self.aviso_da_lista(
                len(cards), ranking.atingiram_piso, omitidas_por_corte=ranking.omitidas_por_corte
            )
            if cards and ranking is not None
            else None
        )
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
        ranking: dict[str, Any] = json.loads(linha.ranking)
        gravado: dict[str, Any] = json.loads(linha.conteudo)
        conteudo = self.conteudo_do_relatorio(
            gravado, ranking, linha.data_referencia, bool(linha.perfil_insuficiente)
        )
        explicacoes = gravado.get("explicacoes")
        itens = self._campos(
            ranking, explicacoes if isinstance(explicacoes, list) else [], seller_id
        )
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
