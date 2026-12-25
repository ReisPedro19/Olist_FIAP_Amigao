"""``POST /v1/agentes/amigao/analises``: o Card do Amigão (tarefa 13.3; Req 1.11, 9.1, 26.1, 40.11,
40.12, 2.8, 46.4, 46.6; R-21).
A rota autentica, confere o papel e o escopo do seller, valida a forma do formulário e entrega o
evento ao Orquestrador (Req 1.11). Ela não chama subagente nenhum (a tabela "quem chama quem" do
design): o Orquestrador escolhe o Amigão pela tabela de eventos, o pipeline roda S1 a S6 e a rota
passa a análise ao Montador de Card, que valida o Esquema_Card 1.1 e emite o Card.
- **Papel e escopo.** Só o seller (``x-papeis: [seller]``): o Administrador recebe 403
  ``ACESSO_NEGADO``. O ``seller_id`` do formulário precisa ser o do seller autenticado, e outro dá
  403, sem dizer se o seller existe.
- **Forma do formulário.** Campo ausente, de tipo errado ou fora do contrato dá 400
  ``REQUISICAO_INVALIDA`` com campo e motivo, nunca o valor recebido. Preço não positivo, UF
  inválida e categoria não mapeada são domínio, não forma: o S1 os decide e a resposta é 200 com o
  Card ``estado = invalido`` e ``erros[{campo, motivo}]`` (Req 40.12, R-02).
- **Falha.** Falha de etapa SQL ou REGRA responde 500 ``ERRO_INTERNO`` e nenhum Card, sem estimativa
  (R-21). Card fora do Esquema_Card responde 500 ``CARD_INVALIDO``. Agente desabilitado responde
  409 ``AGENTE_DESABILITADO``.
- **Orçamento de 3 s (Req 9.1).** O serviço mede, com o relógio de intervalos injetado, o tempo do
  evento ao Card montado, e registra no Log_Estruturado ``amigao_analise`` com ``duracao_ms`` e
  ``dentro_do_orcamento``. O corpo da resposta não muda.
- **Sem envio e sem aplicação.** A rota só devolve o Card. O preço só é decidido pelo seller em
  ``POST /v1/acoes`` (Req 9.2).
Sem o serviço (``criar_app(servico_amigao=...)``), a rota responde 500 ``ERRO_INTERNO``. O serviço
é síncrono e roda em thread (``run_in_threadpool``), porque o pipeline espera SQL e o Gateway_LLM.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Any, Final, Protocol

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from olist.api.autorizacao import exigir_acesso_seller, exigir_papel
from olist.api.erros import (
    MENSAGEM_ERRO_INTERNO,
    CodigoErro,
    ErroApi,
    correlacao_da,
)
from olist.api.identidade import Papel, Principal
from olist.api.montador_card import EntradaCard, MontadorCard
from olist.api.rotas.acoes import _erro_de_forma, _ler_corpo, _limites_de_tamanho
from olist.nucleo.acoes import RepositorioCards
from olist.nucleo.orquestrador import (
    AgenteNaoRegistrado,
    Envelope,
    Evento,
    FalhaNaExecucao,
    Orquestrador,
)
from olist.observabilidade.log_estruturado import LogEstruturado

#: Evento da tabela do Orquestrador que leva ao Amigão (design, "Fluxo do Amigão").
EVENTO_ANALISE: Final = "cadastro_editado"
TIPO_CARD: Final = "amigao"
VERSAO_INICIAL_DO_CARD: Final = 1
#: Req 9.1 e 26.1: o Card completo em até 3 s. Fixo na spec, não é parâmetro calibrável.
ORCAMENTO_MS: Final = 3000
EVENTO_ANALISE_LOG: Final = "amigao_analise"
EVENTO_ETAPA_FALHOU_LOG: Final = "amigao_etapa_falhou"
MENSAGEM_AGENTE_DESABILITADO: Final = "O Amigão está desabilitado nesta instalação."
MENSAGEM_INDISPONIVEL: Final = (
    "Análise do Amigão indisponível nesta instalação. Informe o código de correlação ao suporte."
)
_MAX_TEXTO: Final = 128

Numero = (
    Annotated[int, Field(strict=True)] | Annotated[float, Field(strict=True, allow_inf_nan=False)]
)
Texto = Annotated[str, Field(min_length=1, max_length=_MAX_TEXTO)]


class FormularioEntrada(BaseModel):
    """Esquema ``FormularioCadastro`` do OpenAPI. A forma é conferida aqui, o domínio no S1."""

    model_config = ConfigDict(extra="forbid")

    id_formulario: uuid.UUID
    seller_id: Texto
    categoria: Texto
    preco: Numero
    peso_g: Numero
    altura_cm: Numero
    largura_cm: Numero
    comprimento_cm: Numero
    uf_vendedor: Annotated[str, Field(max_length=_MAX_TEXTO)]
    rascunho_cadastro_id: Annotated[str, Field(max_length=_MAX_TEXTO)] | None = None

    def para_pipeline(self) -> dict[str, Any]:
        """O formulário como o S1 o recebe (``id_formulario`` em texto)."""
        campos = self.model_dump()
        campos["id_formulario"] = str(self.id_formulario)
        return campos


class AnaliseDoAgente(Protocol):
    """O que a rota lê da saída do Amigão (``agentes.amigao.pipeline.AnaliseAmigao``)."""

    @property
    def parametros(self) -> Mapping[str, Any]: ...

    @property
    def falhas(self) -> tuple[tuple[str, str], ...]: ...

    def campos_do_card(self) -> dict[str, Any]: ...


class RegistroDeAnalise(Protocol):
    """Quem recebe o Card emitido para o histórico do ``padrao_recorrente`` (tarefa 13.10).

    ``agentes.amigao.historico.HistoricoPadraoAmigao`` cumpre este contrato. Roda depois do Card
    pronto e não muda a resposta: o Preco_Alvo não depende dele (Req 9.2, 20.10).
    """

    def __call__(
        self, card: Mapping[str, Any], *, id_formulario: str, envelope: Envelope
    ) -> object: ...


def _novo_card_id() -> str:
    return f"card-amigao-{uuid.uuid4().hex[:16]}"


def _milissegundos(inicio: float, fim: float) -> int:
    return max(0, round((fim - inicio) * 1000))


@dataclass(frozen=True)
class ServicoAmigao:
    """Evento ao Orquestrador, análise ao Montador e Card de volta (Req 1.11, 46.4).
    ``data_referencia`` e ``relogio_monotonico`` são injetados: nada aqui lê a data atual.
    ``repositorio_cards``, se houver, guarda o Card emitido para o ``POST /v1/acoes`` o encontrar.
    ``historico``, se houver, recebe o Card emitido para a contagem do ``padrao_recorrente``.
    """

    orquestrador: Orquestrador
    montador: MontadorCard
    log: LogEstruturado
    data_referencia: Callable[[], date]
    relogio_monotonico: Callable[[], float]
    gerar_card_id: Callable[[], str] = _novo_card_id
    repositorio_cards: RepositorioCards | None = None
    historico: RegistroDeAnalise | None = None

    def analisar(self, formulario: Mapping[str, Any], *, correlacao: str) -> dict[str, Any]:
        """Card do Amigão para ``formulario``, ou ``ErroApi`` (409, 500)."""
        inicio = self.relogio_monotonico()
        seller_id = str(formulario["seller_id"])
        evento = Evento(
            tipo=EVENTO_ANALISE,
            identificador=str(formulario["id_formulario"]),
            seller_id=seller_id,
            payload=formulario,
        )
        try:
            resultado = self.orquestrador.encaminhar(
                evento, self.data_referencia(), correlacao=correlacao
            )
        except (AgenteNaoRegistrado, FalhaNaExecucao):
            raise ErroApi(CodigoErro.ERRO_INTERNO, MENSAGEM_ERRO_INTERNO) from None
        if resultado.status == "agente_desabilitado":
            raise ErroApi(CodigoErro.AGENTE_DESABILITADO, MENSAGEM_AGENTE_DESABILITADO)
        assert resultado.envelope is not None
        analise: AnaliseDoAgente = resultado.saida
        for etapa, excecao in analise.falhas:
            self.log.registrar(
                correlacao=correlacao,
                evento=EVENTO_ETAPA_FALHOU_LOG,
                agente=TIPO_CARD,
                versao_config=resultado.versao_config,
                resultado={"etapa": etapa, "excecao": excecao},
            )
        entrada = EntradaCard(
            tipo=TIPO_CARD,
            card_id=self.gerar_card_id(),
            versao_card=VERSAO_INICIAL_DO_CARD,
            seller_id=seller_id,
            correlacao=correlacao,
            versao_config=resultado.versao_config,
            data_referencia=resultado.envelope.data_referencia,
            modo_simulado=resultado.envelope.modo_simulado,
            parametros=analise.parametros,
            **analise.campos_do_card(),
        )
        card = self.montador.montar(entrada)
        duracao = _milissegundos(inicio, self.relogio_monotonico())
        self.log.registrar(
            correlacao=correlacao,
            evento=EVENTO_ANALISE_LOG,
            agente=TIPO_CARD,
            versao_config=resultado.versao_config,
            resultado={
                "estado": card["estado"],
                "duracao_ms": duracao,
                "dentro_do_orcamento": duracao <= ORCAMENTO_MS,
            },
        )
        if self.repositorio_cards is not None:
            self.repositorio_cards.salvar(card)
        if self.historico is not None:
            self.historico(
                card,
                id_formulario=str(formulario["id_formulario"]),
                envelope=resultado.envelope,
            )
        return card


router = APIRouter(prefix="/v1", tags=["Amigão"])


@router.post(
    "/agentes/amigao/analises",
    operation_id="gerar_analise_amigao",
    response_model=None,
    summary="Gera o Card do Amigão",
)
async def gerar_analise_amigao(
    request: Request,
    principal: Annotated[Principal, Depends(exigir_papel(Papel.SELLER))],
) -> JSONResponse:
    servico: ServicoAmigao | None = getattr(request.app.state, "servico_amigao", None)
    if servico is None:
        raise ErroApi(CodigoErro.ERRO_INTERNO, MENSAGEM_INDISPONIVEL)
    _, max_corpo = _limites_de_tamanho(request)
    corpo = await _ler_corpo(request, max_corpo)
    try:
        bruto = json.loads(corpo)
    except ValueError:
        raise ErroApi(
            CodigoErro.REQUISICAO_INVALIDA,
            "A requisição é inválida.",
            detalhes=[{"campo": "corpo", "motivo": "json_invalido"}],
        ) from None
    try:
        formulario = FormularioEntrada.model_validate(bruto)
    except ValidationError as excecao:
        raise _erro_de_forma(excecao) from None
    exigir_acesso_seller(principal, formulario.seller_id)
    card = await run_in_threadpool(
        servico.analisar, formulario.para_pipeline(), correlacao=correlacao_da(request)
    )
    return JSONResponse(card)
