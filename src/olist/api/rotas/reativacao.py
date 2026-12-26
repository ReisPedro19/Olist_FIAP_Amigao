"""``GET /v1/reativacao/fila``, ``GET /v1/reativacao/resumo`` e
``GET /v1/reativacao/mensagens/{cliente_pseudo}`` (tarefa 20.4; Req 43.1, 43.2, 43.3, 43.8, 43.9,
43.11, 48.5, 19.16, 22.6, 22.11; R-16, R-21, D-A3).

A rota autentica, confere o escopo do seller e entrega a leitura ao ``ServicoReativacao``. O serviço
não calcula número de negócio nem ordena: o pipeline da Reativação (S1 a S6,
``agentes.reativacao.pipeline``) faz isso, e o Montador de Card valida cada Card contra o
Esquema_Card 1.1. A camada ``api`` não importa ``agentes``, então tudo o que vem de lá chega por
``Protocol``. As decisões estão em ``docs/decisoes/reativacao-api.md``.

**Análise guardada.** O serviço fixa a ``versao_config`` e a Data_Referencia no início da leitura
(Req 30.7) e guarda a análise do seller (S1, S2, Grupo_Controle e S3) por
``(Data_Referencia, versao_config, marca do Estado)``. A marca muda com opt-out, reclamação,
ação sobre mensagem e sinal novo: a fila nunca mostra um cliente que já saiu dela. Uma trava por
``seller_id`` cerca o cálculo e a montagem do Card.

**Fila (43.9, 43.11).** Elegíveis do tratamento na ordem do pipeline (D-A3) e excluídos com o
motivo do S1, paginados por cursor. O Grupo_Controle não aparece em nenhuma das listas. O
``card_id`` e o ``estado`` só saem quando o Card existe (no ``RepositorioCards`` ou na tabela
``reativacao_mensagem``).

**Resumo (22.6).** Só quantidades: elegíveis, excluídos e controle, os excluídos por motivo, os
elegíveis por agendamento e por estado da mensagem.

**Mensagem (43.3, 43.8, 19.16).** O Card ``reativacao_mensagem`` do cliente, preparado na primeira
leitura (S4, S5 e S6) e guardado no ``RepositorioCards``, de onde o Serviço de Ações o lê. Cliente
fora da fila (excluído, controle, de outro seller ou desconhecido), com a janela fechada ou o
limite mensal, sem contato liberado ou com a mensagem reprovada pelo S6 dá o mesmo 404
``RECURSO_NAO_ENCONTRADO``: a resposta não revela o Grupo_Controle (R-16). O motivo vai ao
Log_Estruturado.

**Não assinante (F-D2).** A fila e o resumo respondem 200 com ``assinante = false`` e sem itens. A
mensagem dá 404.

**Erros.** Falha de etapa SQL ou REGRA responde 500 ``ERRO_INTERNO`` sem estimativa (R-21). Card
fora do Esquema_Card responde 500 ``CARD_INVALIDO``. Agente desabilitado responde 409
``AGENTE_DESABILITADO``. Cursor desconhecido responde 400 ``REQUISICAO_INVALIDA``. Sem o serviço,
500 ``ERRO_INTERNO``.

**RBAC.** Seller só lê o próprio ``seller_id`` (403 ``ACESSO_NEGADO``). O Administrador informa o
``seller_id`` (400 sem ele).
"""

from __future__ import annotations

import re
import threading
from collections.abc import Callable, Hashable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Annotated, Any, Final, Literal, Protocol

from fastapi import APIRouter, Depends, Path, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from olist.api.erros import MENSAGEM_ERRO_INTERNO, CodigoErro, ErroApi, correlacao_da
from olist.api.identidade import Principal, obter_principal
from olist.api.montador_card import EntradaCard, MontadorCard
from olist.api.rotas.reviews import _seller_da_consulta
from olist.nucleo.acoes import RepositorioCardsComVersao, TravasPorChave
from olist.nucleo.casos import LIMITE_MAXIMO, LIMITE_PADRAO
from olist.observabilidade.log_estruturado import LogEstruturado

AGENTE: Final = "reativacao"
TIPO_CARD: Final = "reativacao_mensagem"
VERSAO_INICIAL_DO_CARD: Final = 1
EVENTO_FILA: Final = "reativacao_fila_calculada"
EVENTO_ETAPA_FALHOU: Final = "reativacao_etapa_falhou"
EVENTO_PREPARADA: Final = "reativacao_mensagem_preparada"
EVENTO_NAO_PREPARADA: Final = "reativacao_mensagem_nao_preparada"
PADRAO_PSEUDO: Final = r"^cp1_[0-9a-f]{32}$"
#: O ``seller_id`` do Olist (32 hexadecimais) só fica isento da omissão do log com esse formato.
_SELLER_ID_OLIST: Final = re.compile(r"[0-9a-f]{32}")
_CARD_ID: Final = re.compile(r"card-reativacao-[0-9a-f]{16}")
MENSAGEM_AGENTE_DESABILITADO: Final = "A Reativação está desabilitada nesta instalação."
MENSAGEM_INDISPONIVEL: Final = (
    "A Reativação está indisponível nesta instalação. Informe o código de correlação ao suporte."
)
MENSAGEM_SEM_MENSAGEM: Final = "Não há mensagem de reativação para este cliente."
MENSAGEM_CURSOR: Final = "O cursor não é válido."


class AnaliseLida(Protocol):
    """O que o serviço lê da ``AnaliseReativacao`` do pipeline."""

    @property
    def seller_id(self) -> str: ...
    @property
    def data_referencia(self) -> date: ...
    @property
    def versao_config(self) -> int: ...
    @property
    def assinante(self) -> bool: ...
    def item(self, cliente_pseudo: str) -> Any: ...
    def card_ids(self) -> list[str]: ...
    def fila(
        self, status: str, *, limite: int, cursor: str | None, estados: Mapping[str, str]
    ) -> dict[str, Any]: ...
    def resumo(self, estados: Mapping[str, str]) -> dict[str, Any]: ...
    def para_log(self) -> dict[str, Any]: ...


class PreparoLido(Protocol):
    """O que o serviço lê da ``MensagemPreparada``."""

    @property
    def item(self) -> Mapping[str, Any] | None: ...
    @property
    def motivo(self) -> str | None: ...
    @property
    def detalhes_log(self) -> Mapping[str, Any]: ...


class AnalisadorReativacao(Protocol):
    """O pipeline da Reativação (``agentes.reativacao.pipeline.PipelineReativacao``)."""

    def analisar(
        self, seller_id: str, data_referencia: date, versao_config: int, *, correlacao: str
    ) -> Any: ...

    def preparar_mensagem(
        self,
        analise: Any,
        cliente_pseudo: str,
        *,
        correlacao: str,
        estado_gravado: str | None = None,
        texto_gravado: str | None = None,
    ) -> Any: ...


#: ``card_ids -> {card_id: linha de reativacao_mensagem}`` (``ArmazemReativacaoMensagem.por_card``).
LerMensagens = Callable[[Sequence[str]], Mapping[str, Mapping[str, Any]]]


def _isencao_do_seller(seller_id: str) -> frozenset[str]:
    return frozenset({"seller_id"}) if _SELLER_ID_OLIST.fullmatch(seller_id) else frozenset()


@dataclass
class ServicoReativacao:
    """Leitura da Reativação para o Painel. Tudo o que muda (data, versão, marca) é injetado."""

    analisador: AnalisadorReativacao
    montador: MontadorCard
    log: LogEstruturado
    repositorio_cards: RepositorioCardsComVersao
    ler_mensagens: LerMensagens
    data_referencia: Callable[[], date]
    versao_config: Callable[[], int]
    agente_habilitado: Callable[[], bool]
    modo_simulado: Callable[[], bool]
    marca_do_estado: Callable[[], Hashable] = lambda: ()
    _guardado: dict[str, tuple[Hashable, Any]] = field(default_factory=dict, init=False, repr=False)
    _trava: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)
    _travas_seller: TravasPorChave = field(default_factory=TravasPorChave, init=False, repr=False)

    # ------------------------------------------------------------------ análise guardada
    def _exigir_habilitado(self) -> None:
        if not self.agente_habilitado():
            raise ErroApi(CodigoErro.AGENTE_DESABILITADO, MENSAGEM_AGENTE_DESABILITADO)

    def _falhou(self, erro: Exception, correlacao: str, versao: int | None) -> ErroApi:
        """R-21: etapa SQL ou REGRA com falha não gera estimativa. O log leva só a exceção."""
        self.log.registrar(
            correlacao=correlacao,
            evento=EVENTO_ETAPA_FALHOU,
            agente=AGENTE,
            versao_config=versao,
            resultado={"excecao": type(erro).__name__},
        )
        return ErroApi(CodigoErro.ERRO_INTERNO, MENSAGEM_ERRO_INTERNO)

    def _analise(self, seller_id: str, correlacao: str) -> AnaliseLida:
        """Análise do seller, calculada uma vez por ``(Data_Referencia, versao_config, marca)``.
        Roda sob a trava do seller: a segunda leitura simultânea espera e usa o guardado."""
        versao = self.versao_config()
        with self._travas_seller.travar(seller_id):
            try:
                referencia = self.data_referencia()
                chave = (referencia, versao, self.marca_do_estado())
            except Exception as erro:
                raise self._falhou(erro, correlacao, versao) from None
            with self._trava:
                guardado = self._guardado.get(seller_id)
            if guardado is not None and guardado[0] == chave:
                analise: AnaliseLida = guardado[1]
                return analise
            try:
                analise = self.analisador.analisar(
                    seller_id, referencia, versao, correlacao=correlacao
                )
            except Exception as erro:
                raise self._falhou(erro, correlacao, versao) from None
            self.log.registrar(
                correlacao=correlacao,
                evento=EVENTO_FILA,
                agente=AGENTE,
                versao_config=versao,
                resultado=analise.para_log(),
                detalhes={"seller_id": seller_id, "data_referencia": referencia.isoformat()},
                chaves_isentas=_isencao_do_seller(seller_id),
            )
            with self._trava:
                self._guardado[seller_id] = (chave, analise)
            return analise

    def _estados(self, card_ids: Sequence[str]) -> dict[str, str]:
        """Estado de cada Card que existe: o do ``RepositorioCards`` (dono: Serviço de Ações)
        vale; sem ele, a linha de ``reativacao_mensagem`` (reinício do processo)."""
        estados: dict[str, str] = {}
        faltam: list[str] = []
        for card_id in card_ids:
            card = self.repositorio_cards.obter(card_id)
            if card is None:
                faltam.append(card_id)
            else:
                estados[card_id] = str(card["estado"])
        linhas = self.ler_mensagens(faltam) if faltam else {}
        estados.update({c: str(linha["estado"]) for c, linha in linhas.items()})
        return estados

    @staticmethod
    def _cabecalho(analise: AnaliseLida, seller_id: str) -> dict[str, Any]:
        return {
            "seller_id": seller_id,
            "data_referencia": analise.data_referencia.isoformat(),
            "assinante": analise.assinante,
        }

    # ------------------------------------------------------------------ fila e resumo
    def fila(
        self,
        seller_id: str,
        *,
        status: str,
        limite: int,
        cursor: str | None,
        correlacao: str,
    ) -> dict[str, Any]:
        """``FilaReativacao`` do OpenAPI, ou ``ErroApi`` (400, 409, 500)."""
        self._exigir_habilitado()
        analise = self._analise(seller_id, correlacao)
        try:
            pagina = analise.fila(
                status, limite=limite, cursor=cursor, estados=self._estados(analise.card_ids())
            )
        except ValueError:  # CursorInvalido do pipeline
            raise ErroApi(
                CodigoErro.REQUISICAO_INVALIDA,
                MENSAGEM_CURSOR,
                detalhes=[{"campo": "cursor", "motivo": "nao_reconhecido"}],
            ) from None
        return {**self._cabecalho(analise, seller_id), "status": status, **pagina}

    def resumo(self, seller_id: str, *, correlacao: str) -> dict[str, Any]:
        """``ResumoReativacao`` do OpenAPI: só quantidades (R-16)."""
        self._exigir_habilitado()
        analise = self._analise(seller_id, correlacao)
        return {
            **self._cabecalho(analise, seller_id),
            **analise.resumo(self._estados(analise.card_ids())),
        }

    # ------------------------------------------------------------------ mensagem
    def mensagem(self, seller_id: str, cliente_pseudo: str, *, correlacao: str) -> dict[str, Any]:
        """Card ``reativacao_mensagem`` do cliente, ou ``ErroApi`` 404 (sem distinguir o motivo)."""
        self._exigir_habilitado()
        analise = self._analise(seller_id, correlacao)
        item = analise.item(cliente_pseudo) if analise.assinante else None
        if item is None or item.card_id is None:
            raise ErroApi(CodigoErro.RECURSO_NAO_ENCONTRADO, MENSAGEM_SEM_MENSAGEM)
        card_id = str(item.card_id)
        with self._travas_seller.travar(seller_id):
            guardado = self.repositorio_cards.obter(card_id)
            if guardado is not None:
                return dict(guardado)
            return self._preparar(analise, seller_id, cliente_pseudo, card_id, correlacao)

    def _preparar(
        self,
        analise: AnaliseLida,
        seller_id: str,
        cliente_pseudo: str,
        card_id: str,
        correlacao: str,
    ) -> dict[str, Any]:
        versao = int(analise.versao_config)
        try:
            linha = self.ler_mensagens([card_id]).get(card_id)
            preparo: PreparoLido = self.analisador.preparar_mensagem(
                analise,
                cliente_pseudo,
                correlacao=correlacao,
                estado_gravado=None if linha is None else str(linha["estado"]),
                texto_gravado=None if linha is None else _texto(linha.get("texto_aprovado")),
            )
        except Exception as erro:
            raise self._falhou(erro, correlacao, versao) from None
        detalhes = {
            "cliente_pseudo": cliente_pseudo,
            "card_id": card_id,
            "seller_id": seller_id,
            **dict(preparo.detalhes_log),
        }
        isentas = _isencao_do_seller(seller_id) | (
            frozenset({"card_id"}) if _CARD_ID.fullmatch(card_id) else frozenset()
        )
        if preparo.item is None:
            self.log.registrar(
                correlacao=correlacao,
                evento=EVENTO_NAO_PREPARADA,
                agente=AGENTE,
                versao_config=versao,
                resultado={"motivo": preparo.motivo},
                detalhes=detalhes,
                chaves_isentas=isentas,
            )
            raise ErroApi(CodigoErro.RECURSO_NAO_ENCONTRADO, MENSAGEM_SEM_MENSAGEM)
        card = self._montar(preparo.item, seller_id=seller_id, correlacao=correlacao, versao=versao)
        if not self.repositorio_cards.salvar_se_versao(card, None):
            vigente = self.repositorio_cards.obter(card_id)
            if vigente is None:
                raise ErroApi(CodigoErro.ERRO_INTERNO, MENSAGEM_ERRO_INTERNO)
            return dict(vigente)
        self.log.registrar(
            correlacao=correlacao,
            evento=EVENTO_PREPARADA,
            agente=AGENTE,
            versao_config=versao,
            resultado={"estado": card["estado"]},
            detalhes=detalhes,
            chaves_isentas=isentas,
        )
        return card

    def _montar(
        self, item: Mapping[str, Any], *, seller_id: str, correlacao: str, versao: int
    ) -> dict[str, Any]:
        return self.montador.montar(
            EntradaCard(
                tipo=TIPO_CARD,
                card_id=str(item["card_id"]),
                versao_card=VERSAO_INICIAL_DO_CARD,
                seller_id=seller_id,
                correlacao=correlacao,
                versao_config=versao,
                data_referencia=date.fromisoformat(str(item["data_referencia"])),
                modo_simulado=self.modo_simulado(),
                parametros={},
                **item["campos"],
            )
        )


def _texto(valor: object) -> str | None:
    return valor if isinstance(valor, str) and valor else None


router = APIRouter(prefix="/v1", tags=["Olist Plus · Reativação"])


def _servico(request: Request) -> ServicoReativacao:
    servico: ServicoReativacao | None = getattr(request.app.state, "servico_reativacao", None)
    if servico is None:
        raise ErroApi(CodigoErro.ERRO_INTERNO, MENSAGEM_INDISPONIVEL)
    return servico


SellerDaConsulta = Annotated[str | None, Query(min_length=1, max_length=128)]


@router.get(
    "/reativacao/fila",
    operation_id="listar_fila_reativacao",
    response_model=None,
    summary="Elegíveis e excluídos",
)
async def listar_fila_reativacao(
    request: Request,
    principal: Annotated[Principal, Depends(obter_principal)],
    status: Literal["elegivel", "excluido"] = "elegivel",
    seller_id: SellerDaConsulta = None,
    limite: Annotated[int, Query(ge=1, le=LIMITE_MAXIMO)] = LIMITE_PADRAO,
    cursor: Annotated[str | None, Query(min_length=1, max_length=512)] = None,
) -> JSONResponse:
    servico = _servico(request)
    alvo = _seller_da_consulta(principal, seller_id)
    resposta = await run_in_threadpool(
        servico.fila,
        alvo,
        status=status,
        limite=limite,
        cursor=cursor,
        correlacao=correlacao_da(request),
    )
    return JSONResponse(resposta)


@router.get(
    "/reativacao/resumo",
    operation_id="obter_resumo_reativacao",
    response_model=None,
    summary="Quantidades da Reativação",
)
async def obter_resumo_reativacao(
    request: Request,
    principal: Annotated[Principal, Depends(obter_principal)],
    seller_id: SellerDaConsulta = None,
) -> JSONResponse:
    servico = _servico(request)
    alvo = _seller_da_consulta(principal, seller_id)
    resposta = await run_in_threadpool(servico.resumo, alvo, correlacao=correlacao_da(request))
    return JSONResponse(resposta)


@router.get(
    "/reativacao/mensagens/{cliente_pseudo}",
    operation_id="obter_mensagem_reativacao",
    response_model=None,
    summary="Mensagem sugerida e validação",
)
async def obter_mensagem_reativacao(
    request: Request,
    principal: Annotated[Principal, Depends(obter_principal)],
    cliente_pseudo: Annotated[str, Path(pattern=PADRAO_PSEUDO)],
    seller_id: SellerDaConsulta = None,
) -> JSONResponse:
    servico = _servico(request)
    alvo = _seller_da_consulta(principal, seller_id)
    resposta = await run_in_threadpool(
        servico.mensagem, alvo, cliente_pseudo, correlacao=correlacao_da(request)
    )
    return JSONResponse(resposta)


__all__ = ["ServicoReativacao", "router"]
