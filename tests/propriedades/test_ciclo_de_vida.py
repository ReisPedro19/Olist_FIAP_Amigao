"""Properties F1 a F5 do back-end: trilha, ciclo de vida, idempotência, versão e texto editado
(tarefa fe 4.5; FE Req 23.1, 23.2, 25.1, 25.2, 25.3, 25.4, 25.5 e 25.6; R-03, R-13, R-21).

Um teste por Property, com no mínimo 100 exemplos, sobre o Serviço de Ações (``ServicoAcoes``) e o
Montador de Card (``MontadorCard`` e ``violacoes_do_card``) reais. Tudo roda em Modo_Simulado, sem
rede (o ``conftest`` bloqueia sockets e o ``EspiaoDeEnvio`` vigia o envio), sem credenciais e com
relógio injetado.

**Os quatro tipos de Card.** ``amigao``, ``review_caso``, ``mercado_oportunidade`` e
``reativacao_mensagem`` entram em todas as Properties:

- F1 roda o pipeline real do Amigão (pilha inteira, com ``ServicoAmigao`` e fonte falsa), o do
  Reviews (``PipelineReviews.preparar`` e ``concluir`` com ``montar_card_review``) e o do Mercado
  (``ServicoMercado.oportunidades`` sobre análises reais do S1 ao S4), cada um com o Montador real
  espionado. O pipeline da Reativação ainda não está na ``main`` (PR aberto da 20.4): a Reativação
  entra só pelo Montador, com a trilha das seis etapas do design. Pendência registrada na Entrega.
- F2 a F4 sorteiam os cenários de ``tests/geradores/acoes.py`` (``ciclo_de_vida`` com os quatro
  tipos, ``mercado`` e ``reativacao`` com os efeitos reais).
- F5 usa o validador de produção, ``composicao.acoes.montar_validador_texto``, com o S7 do Reviews
  (a configuração do ``PipelineReviews`` montado pela raiz de composição) e o S6 da Reativação
  (``montar_config_validador_mensagem`` sobre ``config/sinteticos.yaml``). Amigão e Mercado não
  têm ação com texto: o texto mandado neles nunca entra no Card.

**Consolidação.** F2, F3 e F4 vieram de ``tests/propriedades/test_acoes.py`` (tarefa 10.7), agora
com o validador de produção. Os oráculos do passo (``Sequencia``, ``conferir_passo``) continuam lá,
porque a Property 56 também os usa. O F5 antigo (guardrails de teste no lugar do S7 e do S6) e os
testes da Reativação em ``test_reativacao_acoes.py`` ficaram como "Apoio à Property FN".

**Oráculos.** A lista de etapas, subagentes e tipos de cada agente sai das tabelas de subagentes
do design principal. O estado de destino sai do diagrama de estados do design de front-end
(``DESTINO_DO_DESIGN``) e as ações permitidas, de ``contratos/esquema_card/ciclo_de_vida.json``.
O veredito do texto editado sai do validador do rascunho gerado (``validar_rascunho`` no Reviews e
``validar_mensagem`` na Reativação), chamado à parte do Serviço.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from functools import cache
from typing import Any, Final

import duckdb
import pytest
from hypothesis import assume, event, given, settings
from hypothesis import strategies as st

from olist.agentes.amigao import s2_benchmark_preco as s2
from olist.agentes.amigao import s3_estimador_frete as s3
from olist.agentes.amigao import s4_risco_logistico as s4
from olist.agentes.mercado.pipeline import AGENTE_ID as AGENTE_MERCADO
from olist.agentes.mercado.pipeline import AnaliseMercado
from olist.agentes.reativacao.s6_validador import cupom_do_corpo, validar_mensagem
from olist.agentes.reviews.casos import CasoAberto
from olist.agentes.reviews.pipeline import PipelineReviews, termos_por_tipo
from olist.agentes.reviews.s1_detector_atraso import PedidoMarcado
from olist.agentes.reviews.s7_validador import validar_rascunho
from olist.api.card_review import REGRAS_COM_REVIEWS, montar_card_review
from olist.api.erros import CodigoErro, ErroApi
from olist.api.montador_card import REGRAS_POR_TIPO, EntradaCard, MontadorCard, RegraDecisao
from olist.composicao.acoes import montar_config_validador_mensagem, montar_validador_texto
from olist.composicao.mercado import montar_parametros_do_mercado, montar_pipeline_mercado
from olist.composicao.reviews import montar_pipeline_reviews, montar_sinteticos
from olist.dados.estado import preparar_estado
from olist.dados.repositorio import RepositorioDuckDB
from olist.llm.adaptador import ErroProvedor, PerfilLLM, RequisicaoAdaptador, RespostaNormalizada
from olist.llm.adaptadores.simulado import AdaptadorSimulado
from olist.llm.gateway import GatewayLLM
from olist.nucleo.acoes import RepositorioCardsEmMemoria, ValidadorTexto
from olist.nucleo.composicao_reviews import parametros_da_versao
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from olist.nucleo.estados_card import FEEDBACK
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.agentes.test_mercado_relatorio_semanal import _com_piso
from tests.api.ambiente_acoes import (
    AmbienteDeAcoes,
    EspiaoDeEnvio,
    PassoDeAcao,
    acoes_do_contrato,
    conferir_erro_padronizado,
    terminal,
)
from tests.api.apoio_amigao import (
    FonteFalsa,
    configuracao_amigao,
    formulario,
    linha_benchmark,
    montar_amigao,
)
from tests.api.apoio_mercado import (
    ASSINANTE,
    CARGA,
    MINIMA,
    AnalisadorFixo,
    analise_de_exemplo,
    banco_de_exemplo,
    configuracao_viva,
    servico_de_contrato,
)
from tests.api.apoio_mercado import REF as REF_MERCADO
from tests.api.contratos import erros_de_esquema
from tests.exemplos.test_reviews import FonteFalsa as FonteReviews
from tests.geradores.acoes import (
    CENARIOS_DE_ACOES,
    CenarioDeAcoes,
    cenarios_de_acoes,
    instantes,
    passos_de_acao,
    textos_aprovados,
    textos_do_seller,
)
from tests.geradores.cards import entrada_do_exemplo
from tests.geradores.llm import FRASES_SEGURAS
from tests.geradores.validador_mensagem import casos_s6
from tests.nucleo.apoio_reativacao import card_da_reativacao, pseudo
from tests.propriedades.test_acoes import (
    ESQUEMA_CARD,
    MAX_PASSOS,
    SEM_LENTIDAO,
    Sequencia,
    _textos,
    conferir_passo,
    passo_permitido,
)
from tests.propriedades.test_reativacao_acoes import TEXTOS_INVALIDOS

# --------------------------------------------------------------------------- oráculos do design

#: Etapas de cada pipeline, na ordem, com o subagente e os tipos que o design principal admite
#: (tabelas de subagentes do Amigão, do Reviews, do Mercado e da Reativação). "SQL/REGRA" aceita
#: os dois tipos.
ETAPAS_DO_DESIGN: Final[Mapping[str, tuple[tuple[str, str, frozenset[str]], ...]]] = {
    "amigao": (
        ("S1", "normalizador", frozenset({"regra"})),
        ("S2", "benchmark_preco", frozenset({"sql"})),
        ("S3", "estimador_frete", frozenset({"sql"})),
        ("S4", "risco_logistico", frozenset({"sql"})),
        ("S5", "regras_confianca", frozenset({"regra"})),
        ("S6", "explicador_amigao", frozenset({"ia"})),
    ),
    "review_caso": (
        ("S1", "detector_atraso", frozenset({"sql", "regra"})),
        ("S2", "mascarador_pii", frozenset({"regra"})),
        ("S3", "classificador", frozenset({"ia"})),
        ("S4", "roteador_risco", frozenset({"regra"})),
        ("S5", "decisor_escalonamento", frozenset({"regra"})),
        ("S6", "redator_review", frozenset({"ia"})),
        ("S7", "validador_review", frozenset({"regra"})),
    ),
    "mercado_oportunidade": (
        ("S1", "atualidade", frozenset({"sql"})),
        ("S2", "perfil_assinante", frozenset({"sql"})),
        ("S3", "concorrencia_ranking", frozenset({"sql", "regra"})),
        ("S4", "explicador_mercado", frozenset({"ia"})),
    ),
    "reativacao_mensagem": (
        ("S1", "elegibilidade", frozenset({"sql", "regra"})),
        ("S2", "segmentacao", frozenset({"sql"})),
        ("S3", "agendador", frozenset({"regra"})),
        ("S4", "oferta", frozenset({"sql", "regra"})),
        ("S5", "redator_mensagem", frozenset({"ia"})),
        ("S6", "validador_mensagem", frozenset({"regra"})),
    ),
}
#: Campos da trilha no Esquema_Card 1.1 (R-03): o resultado de etapa sem ``saida``.
CAMPOS_DA_TRILHA: Final = frozenset(
    {"etapa", "subagente", "tipo", "status", "duracao_ms", "motivo"}
)
STATUS_DA_TRILHA: Final = frozenset({"ok", "pulado", "degradado"})
#: Estados sem saída por ação do seller, pelos diagramas do design de front-end (o Amigão pela
#: tabela de ``acoes_permitidas``). Ali o Card só pode ter feedback (F2, Req 25.3).
TERMINAIS_DO_DESIGN: Final[Mapping[str, frozenset[str]]] = {
    "amigao": frozenset({"invalido", "decidido"}),
    "review_caso": frozenset({"resolvido", "escalado"}),
    "mercado_oportunidade": frozenset({"seguida", "ignorada"}),
    "reativacao_mensagem": frozenset({"contato_confirmado", "rejeitada", "indisponivel"}),
}
INSTANTE: Final = datetime(2018, 8, 20, 12, tzinfo=UTC)
REF: Final = date(2018, 8, 20)


def conferir_trilha(tipo: str, trilha: Sequence[Mapping[str, Any]]) -> None:
    """F1 sobre a trilha de um Card emitido: uma entrada por etapa do design, na ordem."""
    esperado = ETAPAS_DO_DESIGN[tipo]
    assert [e.get("etapa") for e in trilha] == [s for s, _, _ in esperado], (tipo, trilha)
    for etapa, (numero, subagente, tipos) in zip(trilha, esperado, strict=True):
        assert set(etapa) <= CAMPOS_DA_TRILHA, etapa  # sem ``saida`` (R-03)
        assert etapa["subagente"] == subagente, (numero, etapa)
        assert etapa["tipo"] in tipos, (numero, etapa)
        assert etapa["status"] in STATUS_DA_TRILHA, (numero, etapa)  # nunca ``falhou`` (R-21)
        if etapa["status"] == "degradado":
            assert etapa["tipo"] == "ia", (numero, etapa)
        if etapa["status"] == "pulado":
            motivo = etapa.get("motivo")
            assert isinstance(motivo, str) and motivo.strip(), (numero, etapa)


# --------------------------------------------------------------------------- Montador espião


class MontadorEspiao(MontadorCard):
    """O Montador real, anotando cada entrada e o desfecho (Card ou ``ErroApi``)."""

    def __init__(
        self,
        log: LogEstruturado,
        regras_por_tipo: Mapping[str, Sequence[RegraDecisao]] = REGRAS_POR_TIPO,
    ) -> None:
        super().__init__(log, regras_por_tipo)
        self.chamadas: list[tuple[EntradaCard, dict[str, Any] | ErroApi]] = []

    def montar(self, entrada: EntradaCard) -> dict[str, Any]:
        try:
            card = super().montar(entrada)
        except ErroApi as erro:
            self.chamadas.append((entrada, erro))
            raise
        self.chamadas.append((entrada, card))
        return card


@dataclass
class Execucao:
    """Uma execução de pipeline até o Montador: o que ele recebeu, o que saiu e o que ficou."""

    tipo: str
    montador: MontadorEspiao
    repo_log: RepositorioLogEmMemoria
    #: Cards que ficaram no repositório (o que o Painel e o Serviço de Ações enxergam).
    guardados: list[dict[str, Any]]
    erro: ErroApi | None
    #: A execução falhou antes do Montador (exceção de SQL ou REGRA no próprio pipeline).
    falhou_antes: bool = False


def _novo_log() -> tuple[LogEstruturado, RepositorioLogEmMemoria]:
    repo = RepositorioLogEmMemoria()
    return LogEstruturado(repo, relogio=lambda: INSTANTE), repo


class _AdaptadorQueFalha:
    """Provedor sempre fora do ar: a Cadeia_Fallback se esgota e a etapa IA degrada."""

    def chamar(self, perfil: PerfilLLM, req: RequisicaoAdaptador) -> RespostaNormalizada:
        raise ErroProvedor("erro")


def _gateway(ia_ok: bool) -> GatewayLLM:
    return GatewayLLM({"simulado": AdaptadorSimulado() if ia_ok else _AdaptadorQueFalha()})


# --------------------------------------------------------------------------- Amigão


@dataclass(frozen=True)
class CasoAmigao:
    falhas: frozenset[str]
    ia_habilitada: bool
    n_benchmark: int
    com_nome: bool
    preco: int


casos_amigao = st.builds(
    CasoAmigao,
    falhas=st.one_of(
        st.just(frozenset[str]()),
        st.frozensets(st.sampled_from((s2.CONSULTA, s3.CONSULTA, s4.CONSULTA)), min_size=1),
    ),
    ia_habilitada=st.booleans(),
    n_benchmark=st.sampled_from((45, 12, 3)),
    com_nome=st.booleans(),
    preco=st.integers(min_value=1, max_value=5_000),
)


@cache
def _viva_amigao(ia_habilitada: bool) -> ConfiguracaoViva:
    return configuracao_amigao(ia_habilitada=ia_habilitada)


def executar_amigao(caso: CasoAmigao, form: Mapping[str, Any] | None = None) -> Execucao:
    """Formulário pelo ``ServicoAmigao`` real (Orquestrador, pipeline S1 a S6 e Montador)."""
    fonte = FonteFalsa(
        benchmark=linha_benchmark(n=caso.n_benchmark, n_ate_preco=min(25, caso.n_benchmark)),
        nome_exibicao="Cama, mesa e banho" if caso.com_nome else None,
        falhas={c: RuntimeError("falha simulada") for c in caso.falhas},
    )
    montagem = montar_amigao(fonte=fonte, viva=_viva_amigao(caso.ia_habilitada))
    log, repo = _novo_log()
    espiao = MontadorEspiao(log)
    servico = replace(montagem.servico, montador=espiao)
    erro: ErroApi | None = None
    try:
        servico.analisar(dict(form or formulario(preco=caso.preco)), correlacao="c-f1")
    except ErroApi as e:
        erro = e
    guardados = montagem.cards.listar(tipo="amigao")
    return Execucao("amigao", espiao, repo, guardados, erro)


# --------------------------------------------------------------------------- Reviews

ORDER: Final = "0123456789abcdef0123456789abcdef"
PSEUDO_REVIEW: Final = "cp1_" + "ab12cd34" * 4
SELLER_REVIEW: Final = "a" * 32
CONTATOS_REVIEW: Final[Mapping[str, Mapping[str, Any]]] = {
    "liberado": {"opt_in": True, "opt_in_validade": date(2019, 1, 1), "opt_out": False},
    "sem_opt_in": {"opt_in": False, "opt_in_validade": None, "opt_out": False},
    "vencido": {"opt_in": True, "opt_in_validade": date(2018, 8, 19), "opt_out": False},
    "opt_out": {"opt_in": True, "opt_in_validade": date(2019, 1, 1), "opt_out": True},
}


@dataclass(frozen=True)
class CasoReview:
    severidade: str
    contato: str
    reclamacao: bool
    ia_ok: bool
    dias_diff: int


casos_review = st.builds(
    CasoReview,
    severidade=st.sampled_from(("baixa", "media", "alta")),
    # Pesos para os quatro desfechos do S6 e do S7 aparecerem: ok, degradado, contato bloqueado
    # e escalado (reclamação anterior ou severidade alta).
    contato=st.sampled_from(("liberado",) * 4 + ("sem_opt_in", "vencido", "opt_out")),
    reclamacao=st.sampled_from((False, False, False, True)),
    ia_ok=st.booleans(),
    dias_diff=st.integers(min_value=1, max_value=30),
)


def _fonte_review(caso: CasoReview) -> FonteReviews:
    return FonteReviews(
        {
            "v_reviews_pedido": [
                {
                    "order_id": ORDER,
                    "cliente_pseudo": PSEUDO_REVIEW,
                    "order_status": "shipped",
                    "order_purchase_timestamp": datetime(2018, 8, 1, 10),
                    "order_delivered_customer_date": None,
                    "order_estimated_delivery_date": datetime(2018, 8, 10),
                    "uf_destino": "SP",
                }
            ],
            "v_reviews_item": [
                {
                    "order_id": ORDER,
                    "categoria_canonica": "moveis",
                    "uf_origem": "SP",
                    "seller_id": SELLER_REVIEW,
                }
            ],
            "v_reviews_avaliacao": [],
            "v_politica_contato": [
                {
                    "cliente_pseudo": PSEUDO_REVIEW,
                    "reclamacao_em_aberto": caso.reclamacao,
                    **CONTATOS_REVIEW[caso.contato],
                }
            ],
        }
    )


@dataclass
class _Reviews:
    pipeline: PipelineReviews
    fonte: list[Any]
    viva: ConfiguracaoViva


@cache
def _viva() -> ConfiguracaoViva:
    viva = ConfiguracaoViva(ServicoVersoes(RepositorioVersoesEmMemoria(), lambda: INSTANTE))
    viva.iniciar(carregar_conjunto(), "carga-inicial")
    return viva


@cache
def _reviews(ia_ok: bool) -> _Reviews:
    """``PipelineReviews`` da raiz de composição, com fonte em memória e Estado migrado."""
    con = duckdb.connect(":memory:")
    preparar_estado(con, None, "demo")
    fonte: list[Any] = []  # ``FonteFalsa`` só lê visões: o S1 (SQL) fica fora
    log, _ = _novo_log()
    pipeline = montar_pipeline_reviews(
        configuracao=_viva(),
        log=log,
        ambiente="demo",
        con=con,
        fabrica_fonte=lambda: fonte[0],
        gateway=_gateway(ia_ok),
        data_referencia=lambda: REF,
        relogio=lambda: INSTANTE,
        relogio_monotonico=lambda: 1.0,
    )
    return _Reviews(pipeline, fonte, _viva())


@dataclass(frozen=True)
class _EnvelopeReview:
    correlacao: str
    data_referencia: date
    versao_config: int
    modo_simulado: bool


def executar_review(caso: CasoReview) -> Execucao:
    """S2 a S7 reais (``preparar`` e ``concluir``) e o Card por ``montar_card_review``."""
    reviews = _reviews(caso.ia_ok)
    fonte: Any = _fonte_review(caso)
    reviews.fonte[:] = [fonte]
    versao = reviews.viva.vigente().versao
    termos = termos_por_tipo(montar_sinteticos().termos, "proibido")
    params = parametros_da_versao(reviews.viva, termos)(versao)
    severidade: Any = caso.severidade
    marcado = PedidoMarcado(ORDER, "atrasado", caso.dias_diff, severidade, 9.0, None, 0, None, REF)
    preparacao = reviews.pipeline.preparar(
        marcado, fonte=fonte, params=params, data_referencia=REF, correlacao="c-f1", duracao_s1_ms=3
    )
    aberto = CasoAberto(
        "caso-0001",
        ORDER,
        PSEUDO_REVIEW,
        SELLER_REVIEW,
        "proativo",
        "atraso",
        "aberto",
        severidade,
        INSTANTE,
    )
    analise = reviews.pipeline.concluir(
        aberto,
        preparacao,
        fonte=fonte,
        params=params,
        data_referencia=REF,
        correlacao="c-f1",
        emitir_sinal=lambda _sinal: None,
    )
    log, repo = _novo_log()
    espiao = MontadorEspiao(log, REGRAS_COM_REVIEWS)
    cards = RepositorioCardsEmMemoria()
    erro: ErroApi | None = None
    try:
        montar_card_review(
            aberto,
            analise,
            _EnvelopeReview("c-f1", REF, versao, True),
            montador=espiao,
            repositorio=cards,
        )
    except ErroApi as e:
        erro = e
    return Execucao("review_caso", espiao, repo, cards.listar(tipo="review_caso"), erro)


# --------------------------------------------------------------------------- Mercado


#: Desfecho do S4 por oportunidade: texto da IA, Texto_Padrao (Cadeia_Fallback esgotada) ou sem
#: explicação (o S4 descartou a entrada, e a oportunidade não vira Card).
DESFECHOS_S4: Final = ("ia", "texto_padrao", "sem_texto")


@dataclass(frozen=True)
class CasoMercado:
    s4_por_posicao: tuple[str, ...]
    falha_sql: bool
    versao_config: int


casos_mercado = st.builds(
    CasoMercado,
    s4_por_posicao=st.lists(st.sampled_from(DESFECHOS_S4), min_size=5, max_size=5).map(tuple),
    falha_sql=st.sampled_from((False, False, False, True)),
    versao_config=st.integers(min_value=1, max_value=10_000),
)


@cache
def _analise_mercado(ia_ok: bool) -> AnaliseMercado:
    """Análise real (S1 a S4) do seller de exemplo, com o Explicador simulado ou falhando."""
    if ia_ok:
        return analise_de_exemplo()
    viva = configuracao_viva()
    carga = duckdb.connect(str(banco_de_exemplo()), read_only=True)
    pipeline = montar_pipeline_mercado(
        configuracao=viva,
        fabrica_fonte=lambda: RepositorioDuckDB(AGENTE_MERCADO, carga.cursor()),
        carga_id=lambda: CARGA,
        gateway=_gateway(False),
        parametros_da_versao=_com_piso(montar_parametros_do_mercado(viva), MINIMA),
    )
    return pipeline.analisar(ASSINANTE, REF_MERCADO, 1, correlacao="c-f1")


def _analise_por_item(desfechos: Sequence[str]) -> AnaliseMercado:
    """A análise real com o S4 de cada oportunidade vindo da execução com IA ou da execução com o
    provedor fora do ar, ou sem explicação. S1 a S3 são os mesmos nas duas execuções."""
    com_ia, sem_ia = _analise_mercado(True), _analise_mercado(False)
    assert com_ia.ranking is not None and com_ia.explicacao is not None
    assert sem_ia.ranking is not None and sem_ia.explicacao is not None
    assert [o.como_dict() for o in com_ia.ranking.oportunidades] == [
        o.como_dict() for o in sem_ia.ranking.oportunidades
    ]
    padrao = {i.oportunidade_id: i for i in sem_ia.explicacao.itens}
    itens = []
    for posicao, item in enumerate(com_ia.explicacao.itens):
        desfecho = desfechos[posicao % len(desfechos)]
        if desfecho == "ia":
            itens.append(item)
        elif desfecho == "texto_padrao":
            itens.append(padrao[item.oportunidade_id])
    explicacao = replace(com_ia.explicacao, itens=tuple(itens))
    return replace(com_ia, seller_id=ASSINANTE, explicacao=explicacao)


@cache
def _servico_mercado() -> Any:
    servico, _estado = servico_de_contrato(ASSINANTE)
    return servico


def executar_mercado(caso: CasoMercado) -> Execucao:
    """``ServicoMercado.oportunidades`` real (ranking guardado, ``campos_dos_cards`` e Montador)."""
    log, repo = _novo_log()
    espiao = MontadorEspiao(log)
    cards = RepositorioCardsEmMemoria()
    analise = _analise_por_item(caso.s4_por_posicao)
    servico = replace(
        _servico_mercado(),
        montador=espiao,
        repositorio_cards=cards,
        versao_config=lambda: caso.versao_config,
        analisador=AnalisadorFixo(
            {ASSINANTE: analise},
            falha=(lambda: RuntimeError("falha simulada")) if caso.falha_sql else None,
        ),
    )
    erro: ErroApi | None = None
    try:
        servico.oportunidades(ASSINANTE, correlacao="c-f1")
    except ErroApi as e:
        erro = e
    return Execucao(
        "mercado_oportunidade",
        espiao,
        repo,
        cards.listar(tipo="mercado_oportunidade"),
        erro,
        falhou_antes=caso.falha_sql,
    )


# --------------------------------------------------------------------------- Reativação


@dataclass(frozen=True)
class CasoReativacao:
    status_s5: str
    motivo_s5: str
    duracoes: tuple[int, ...]


casos_reativacao = st.builds(
    CasoReativacao,
    status_s5=st.sampled_from(("ok", "degradado")),
    motivo_s5=st.sampled_from(
        ("cadeia_fallback_esgotada", "orcamento_llm_esgotado", "ia_desabilitada")
    ),
    duracoes=st.tuples(*[st.integers(min_value=0, max_value=2_000)] * 6),
)


def executar_reativacao(caso: CasoReativacao) -> Execucao:
    """Só o Montador (o pipeline da Reativação ainda não está na ``main``): a trilha das seis
    etapas do design, com o S5 ``ok`` ou ``degradado``."""
    card = card_da_reativacao("card-reativacao-0901", pseudo(9))
    etapas: list[dict[str, Any]] = []
    for (numero, subagente, tipos), duracao in zip(
        ETAPAS_DO_DESIGN["reativacao_mensagem"], caso.duracoes, strict=True
    ):
        degradado = numero == "S5" and caso.status_s5 == "degradado"
        etapas.append(
            {
                "etapa": numero,
                "subagente": subagente,
                "tipo": sorted(tipos)[0],
                "status": "degradado" if degradado else "ok",
                "duracao_ms": duracao,
                "motivo": caso.motivo_s5 if degradado else None,
                "saida": {},
            }
        )
    entrada = entrada_do_exemplo(
        card,
        etapas=etapas,
        parametros={},
        texto_padrao=caso.status_s5 == "degradado",
        usa_llm=caso.status_s5 == "ok",
        perfil_usado=None if caso.status_s5 == "degradado" else card["perfil_usado"],
    )
    log, repo = _novo_log()
    espiao = MontadorEspiao(log)
    cards = RepositorioCardsEmMemoria()
    erro: ErroApi | None = None
    try:
        cards.salvar(espiao.montar(entrada))
    except ErroApi as e:
        erro = e
    return Execucao("reativacao_mensagem", espiao, repo, cards.listar(tipo=card["tipo"]), erro)


# --------------------------------------------------------------------------- Property F1

#: Cada tipo de Card, a estratégia do caso e quem executa o pipeline dele.
PIPELINES: Final[Mapping[str, tuple[st.SearchStrategy[Any], Callable[[Any], Execucao]]]] = {
    "amigao": (casos_amigao, executar_amigao),
    "review_caso": (casos_review, executar_review),
    "mercado_oportunidade": (casos_mercado, executar_mercado),
    "reativacao_mensagem": (casos_reativacao, executar_reativacao),
}


def conferir_execucao(execucao: Execucao) -> list[tuple[EntradaCard, dict[str, Any]]]:
    """O oráculo da F1 sobre uma execução. Devolve os pares (entrada, Card) emitidos."""
    emitidos: list[tuple[EntradaCard, dict[str, Any]]] = []
    falhou_no_montador = False
    for entrada, desfecho in execucao.montador.chamadas:
        internas = list(entrada.etapas)
        if any(e.get("status") == "falhou" for e in internas):
            # R-21: falha de etapa SQL ou REGRA não emite Card, e o ``falhou`` fica no log.
            assert all(
                e["tipo"] in {"sql", "regra"} for e in internas if e.get("status") == "falhou"
            )
            assert isinstance(desfecho, ErroApi), desfecho
            assert desfecho.codigo == CodigoErro.ERRO_INTERNO
            log = [e for e in execucao.repo_log.consultar() if e.evento == "card_nao_emitido"]
            assert log and log[-1].detalhes["motivo"] == "etapa_falhou"
            assert log[-1].detalhes["etapa"] in {e["etapa"] for e in internas}
            falhou_no_montador = True
            continue
        assert isinstance(desfecho, dict), desfecho  # sem ``falhou``, o Card sai
        assert desfecho["tipo"] == execucao.tipo
        conferir_trilha(execucao.tipo, desfecho["trilha"])
        # A trilha é a lista interna sem ``saida``, na mesma ordem e com os mesmos valores.
        assert desfecho["trilha"] == [
            {k: v for k, v in e.items() if k in CAMPOS_DA_TRILHA} for e in internas
        ]
        assert erros_de_esquema(ESQUEMA_CARD, desfecho) == []
        emitidos.append((entrada, desfecho))
    if falhou_no_montador or execucao.falhou_antes:
        assert execucao.erro is not None and execucao.erro.codigo == CodigoErro.ERRO_INTERNO
        assert execucao.guardados == []  # nenhum Card chega ao Painel
    else:
        assert execucao.erro is None, execucao.erro
        assert {c["card_id"] for c in execucao.guardados} == {c["card_id"] for _, c in emitidos}
    if execucao.falhou_antes:
        assert execucao.montador.chamadas == []  # a falha subiu antes de qualquer Card
    for card in execucao.guardados:
        assert "falhou" not in json.dumps(card["trilha"])
    return emitidos


# Feature: olist-frontend-identidade-visual, Property F1: Trilha completa
@pytest.mark.parametrize("tipo", sorted(PIPELINES))
@settings(max_examples=100, suppress_health_check=SEM_LENTIDAO, deadline=None)
@given(data=st.data())
def test_property_f1_trilha_completa(tipo: str, data: st.DataObject) -> None:
    """Property F1: Trilha completa (tarefa fe 4.5).

    Para qualquer execução de pipeline que emite Card, a ``trilha`` contém uma entrada para cada
    etapa do pipeline do agente, na ordem definida, com status em {ok, pulado, degradado}, e toda
    etapa ``pulado`` tem motivo. O status ``falhou`` existe só no ``resultado_etapa`` interno e no
    Log_Estruturado: falha de etapa SQL ou REGRA não emite Card (R-21). FE Req 23.1 e 23.2.

    Um só teste, com 100 exemplos para cada tipo de Card (o parâmetro ``tipo`` garante os quatro).
    Além do que cada pipeline produz, cada Card emitido volta ao Montador com uma etapa SQL ou
    REGRA trocada por ``falhou``: o Montador recusa com ``ERRO_INTERNO`` e grava
    ``card_nao_emitido`` com a etapa.
    """
    estrategia, executar = PIPELINES[tipo]
    caso = data.draw(estrategia, label="caso")
    resultado = executar(caso)
    event(f"tipo={resultado.tipo} emitiu={resultado.erro is None}")
    emitidos = conferir_execucao(resultado)
    for entrada, card in emitidos:
        event("status=" + ",".join(e["status"] for e in card["trilha"]))
        deterministicas = [i for i, e in enumerate(entrada.etapas) if e["tipo"] in {"sql", "regra"}]
        i = data.draw(st.sampled_from(deterministicas), label="etapa_que_falha")
        etapas = [dict(e) for e in entrada.etapas]
        etapas[i] = {**etapas[i], "status": "falhou", "motivo": "falha_na_etapa", "saida": {}}
        log, repo = _novo_log()
        with pytest.raises(ErroApi) as erro:
            MontadorCard(log, REGRAS_COM_REVIEWS).montar(replace(entrada, etapas=etapas))
        assert erro.value.codigo == CodigoErro.ERRO_INTERNO
        (registro,) = [e for e in repo.consultar() if e.evento == "card_nao_emitido"]
        assert registro.detalhes["etapa"] == etapas[i]["etapa"]
        assert registro.detalhes["subagente"] == etapas[i]["subagente"]


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Defeito em src (ou na spec, a decidir pelo product-owner): o Amigão com S1 inválido emite "
        "Card com trilha só do S1 (pipeline.py, curto-circuito do Req 3.4/40.12 e exemplo "
        "card-amigao-0003 do card.json). A Property F1 pede uma entrada para cada etapa, com S2 a "
        "S6 'pulado' e motivo."
    ),
)
@settings(max_examples=100, suppress_health_check=SEM_LENTIDAO, deadline=None)
@given(
    defeito=st.sampled_from(
        (
            ("preco", -1),
            ("preco", 0),
            ("categoria", "categoria_que_nao_existe"),
            ("uf_vendedor", "XX"),
        )
    ),
    ia_habilitada=st.booleans(),
)
def test_apoio_f1_amigao_invalido_traz_todas_as_etapas(
    defeito: tuple[str, Any], ia_habilitada: bool
) -> None:
    """Apoio à Property F1: o Card ``invalido`` do Amigão também tem as seis etapas do design."""
    campo, valor = defeito
    caso = CasoAmigao(frozenset(), ia_habilitada, 45, True, 95)
    resultado = executar_amigao(caso, formulario(**{campo: valor}))
    assert [c["estado"] for c in resultado.guardados] == ["invalido"]  # o curto-circuito do S1
    conferir_execucao(resultado)


# --------------------------------------------------------------------------- Serviço de Ações


@cache
def validador_de_producao() -> ValidadorTexto:
    """O validador do texto editado como a aplicação o monta: S7 com a configuração do
    ``PipelineReviews`` e S6 com ``config/sinteticos.yaml`` (``composicao/__init__.py``)."""
    config_s7 = _reviews(True).pipeline.config_validador
    config_s6 = montar_config_validador_mensagem(montar_sinteticos().termos)
    return montar_validador_texto(config_s7, config_s6)


def novo_ambiente(cenario: CenarioDeAcoes, instante: datetime) -> AmbienteDeAcoes:
    """Serviço de Ações real com o validador de texto de produção e os efeitos do cenário."""
    return AmbienteDeAcoes(
        cenario.copias(),
        instante=instante,
        efeitos=cenario.efeitos_do_exemplo(),
        efeitos_reversao=cenario.efeitos_reversao,
        validador_texto=validador_de_producao(),
    )


def conferir_terminais(seq: Sequencia) -> None:
    """Req 25.3: Card em estado terminal do design só tem feedback em ``acoes_permitidas``."""
    for card in seq.cards().values():
        if card.get("estado") in TERMINAIS_DO_DESIGN[str(card["tipo"])]:
            assert set(card["acoes_permitidas"]) <= set(FEEDBACK), card["acoes_permitidas"]


# --------------------------------------------------------------------------- Property F2


# Feature: olist-frontend-identidade-visual, Property F2: Ações permitidas seguem o ciclo de vida
@settings(max_examples=100, suppress_health_check=SEM_LENTIDAO)
@given(cenario=cenarios_de_acoes(), instante=instantes, data=st.data())
def test_property_f2_acoes_permitidas_seguem_o_ciclo_de_vida(
    cenario: CenarioDeAcoes, instante: datetime, data: st.DataObject
) -> None:
    """Property F2: Ações permitidas seguem o ciclo de vida (tarefa fe 4.5).

    Para qualquer Card e qualquer sequência de ações, o servidor só aceita ações presentes em
    ``acoes_permitidas``, o novo estado é o definido pela máquina de estados do tipo de Card, e um
    Card em estado terminal não tem ações além de feedback. FE Req 25.1, 25.2 e 25.3.

    ``conferir_passo`` confere cada passo contra o contrato (``ciclo_de_vida.json``) e o diagrama
    do design (``DESTINO_DO_DESIGN``): ação fora da lista dá 422 sem mudar nada, e o estado novo é
    o do diagrama. O feedback não muda o Card nem a versão.
    """
    event(f"cenario={cenario.nome}")
    ambiente = novo_ambiente(cenario, instante)
    seq = Sequencia(ambiente, cenario)
    conferir_terminais(seq)
    espiao = EspiaoDeEnvio()
    with espiao.ativo():
        for _ in range(data.draw(st.integers(min_value=1, max_value=MAX_PASSOS))):
            rotulo, passo = data.draw(
                passos_de_acao(ambiente, cenario, seq.aceitos, ("permitida", "qualquer_tipo"))
            )
            antes = ambiente.card(passo.card_id)
            event(f"tipo_card={antes['tipo']} terminal={terminal(antes)} rotulo={rotulo}")
            aceita = conferir_passo(seq, rotulo, passo)
            if terminal(antes):
                assert not aceita or passo.tipo in FEEDBACK
            conferir_terminais(seq)
    assert espiao.chamadas == []
    assert all(erros_de_esquema(ESQUEMA_CARD, c) == [] for c in seq.cards().values())


# --------------------------------------------------------------------------- Property F3


# Feature: olist-frontend-identidade-visual, Property F3: Idempotência das ações
@settings(max_examples=100, suppress_health_check=SEM_LENTIDAO)
@given(
    cenario=cenarios_de_acoes(),
    instante=instantes,
    reenvios=st.integers(min_value=1, max_value=4),
    falha_antes=st.booleans(),
    data=st.data(),
)
def test_property_f3_idempotencia_das_acoes(
    cenario: CenarioDeAcoes,
    instante: datetime,
    reenvios: int,
    falha_antes: bool,
    data: st.DataObject,
) -> None:
    """Property F3: Idempotência das ações (tarefa fe 4.5).

    Para qualquer ação, enviá-la várias vezes com o mesmo ``id_acao`` produz uma única entrada no
    Log_Estruturado e a mesma resposta. FE Req 25.4.

    Vale mesmo com o Card avançando por outras ações entre os reenvios. Uma tentativa recusada
    antes (versão defasada) não consome o ``id_acao``, e o reenvio também não publica evento novo.
    """
    ambiente = novo_ambiente(cenario, instante)
    seq = Sequencia(ambiente, cenario)
    passo = passo_permitido(data, ambiente, cenario, sem_feedback=False)
    event(f"tipo_card={ambiente.card(passo.card_id)['tipo']} falha_antes={falha_antes}")
    if falha_antes:
        defasado = replace(passo, versao_card=passo.versao_card + 1)
        conferir_passo(seq, "versao_defasada", defasado)
        assert not ambiente.entradas()  # o erro não consome o id_acao
    assert conferir_passo(seq, "permitida", passo)
    primeira = seq.respostas[passo.id_acao]
    for _ in range(reenvios):
        if data.draw(st.booleans()):  # outra ação no meio, para o Card avançar
            outro = passo_permitido(data, ambiente, cenario, sem_feedback=False)
            conferir_passo(seq, "permitida", outro)
        conferir_passo(seq, "reenvio", passo)
        assert seq.respostas[passo.id_acao] == primeira
    do_id = [e for e in ambiente.entradas() if e.acao["id_acao"] == passo.id_acao]
    assert len(do_id) == 1
    assert len(ambiente.entradas()) == len(seq.aceitos)
    publicados = [
        e for e in ambiente.eventos_de_card() if e.dados["card"]["card_id"] == passo.card_id
    ]
    assert len(publicados) == sum(
        1 for p in seq.aceitos if p.card_id == passo.card_id and p.tipo not in FEEDBACK
    )


# --------------------------------------------------------------------------- Property F4


# Feature: olist-frontend-identidade-visual, Property F4: Concorrência de versão
@settings(max_examples=100, suppress_health_check=SEM_LENTIDAO)
@given(
    cenario=cenarios_de_acoes(),
    instante=instantes,
    defasagem=st.integers(min_value=1, max_value=5),
    para_tras=st.booleans(),
    data=st.data(),
)
def test_property_f4_concorrencia_de_versao(
    cenario: CenarioDeAcoes,
    instante: datetime,
    defasagem: int,
    para_tras: bool,
    data: st.DataObject,
) -> None:
    """Property F4: Concorrência de versão (tarefa fe 4.5).

    Para qualquer Card, uma ação com ``versao_card`` diferente da atual é rejeitada com
    ``CONFLITO_VERSAO``, e o estado do Card não muda. FE Req 25.5.

    A resposta traz o Card atual (``detalhes[0].card_atual``). Quando duas ações partem da mesma
    versão, só a primeira vale, e com a versão do ``card_atual`` o pedido volta a valer.
    """
    ambiente = novo_ambiente(cenario, instante)
    seq = Sequencia(ambiente, cenario)
    primeira = passo_permitido(data, ambiente, cenario, sem_feedback=True)
    versao = primeira.versao_card
    outra_versao = max(1, versao - defasagem) if para_tras else versao + defasagem
    assume(outra_versao != versao)
    event(f"tipo_card={ambiente.card(primeira.card_id)['tipo']} para_tras={para_tras}")
    conferir_passo(seq, "versao_defasada", replace(primeira, versao_card=outra_versao))

    # Duas ações na mesma versão: a primeira vence, a segunda enxerga o Card novo e perde.
    assert conferir_passo(seq, "permitida", primeira)
    card_depois = ambiente.card(primeira.card_id)
    assert card_depois["versao_card"] == versao + 1
    segunda = passo_permitido(data, ambiente, cenario, sem_feedback=False)
    atrasada = replace(segunda, card_id=primeira.card_id, versao_card=versao, payload={})
    conferir_passo(seq, "versao_defasada", atrasada)
    assert ambiente.card(primeira.card_id) == card_depois

    # Com a versão do ``card_atual`` o pedido volta a valer: aceito ou recusado pelo ciclo de vida.
    nova = replace(atrasada, id_acao=segunda.id_acao, versao_card=card_depois["versao_card"])
    rotulo = "permitida" if nova.tipo in acoes_do_contrato(card_depois) else "qualquer_tipo"
    nova = replace(nova, payload=dict(data.draw(cenario.payload(nova.tipo, card_depois))))
    conferir_passo(seq, rotulo, nova)


# --------------------------------------------------------------------------- Property F5

#: Textos que o seller digita: os do gerador de ações, os com termos da configuração, os do S6
#: (cada fragmento sabe o check que dispara) e os inválidos da Reativação. O veredito vem do
#: validador, nunca do gerador.
#: Termos ``proibido`` e ``agressivo`` de ``config/sinteticos.yaml``: os que a configuração de
#: produção do S7 e do S6 carrega (os guardrails de teste só conhecem "golpe").
TERMOS_DA_CONFIGURACAO: Final = tuple(
    termo for tipo, termo in montar_sinteticos().termos if tipo in {"proibido", "agressivo"}
)
textos_com_termo = st.tuples(
    st.sampled_from(FRASES_SEGURAS), st.sampled_from(TERMOS_DA_CONFIGURACAO)
).map(lambda par: f"{par[0]} Sobre isso: {par[1]}.")
textos_editados = st.one_of(
    textos_aprovados,
    textos_do_seller,
    textos_com_termo,
    casos_s6().map(lambda c: c.texto),
    TEXTOS_INVALIDOS,
)


def veredito_do_rascunho_gerado(card: Mapping[str, Any], texto: str) -> tuple[bool, set[str]]:
    """O validador que o rascunho gerado atravessa, chamado à parte do Serviço de Ações.

    Reviews: ``validar_rascunho`` (S7) com o texto no lugar da ``resposta``. Reativação:
    ``validar_mensagem`` (S6) com o cupom da oferta do Card, a regra única da mensagem do S5.
    """
    corpo = card["corpo"]
    if card["tipo"] == "review_caso":
        # O texto editado é a ``resposta``. O resumo é o de um rascunho gerado que passa no S7,
        # para o veredito ser só o do texto.
        config = _reviews(True).pipeline.config_validador
        limpo = {"resumo": FRASES_SEGURAS[0], "resposta": FRASES_SEGURAS[1]}
        assert validar_rascunho(limpo, config, order_id=corpo["order_id"]).aprovado
        resultado = validar_rascunho(
            {**limpo, "resposta": texto}, config, order_id=corpo["order_id"]
        )
        return resultado.aprovado, set(resultado.checks)
    config_s6 = montar_config_validador_mensagem(montar_sinteticos().termos)
    mensagem = validar_mensagem(texto, cupom=cupom_do_corpo(corpo), config=config_s6)
    return mensagem.valida, set(mensagem.checks)


# Feature: olist-frontend-identidade-visual, Property F5: Texto editado sempre revalidado
@pytest.mark.parametrize("tipo_card", sorted(TERMINAIS_DO_DESIGN))
@settings(max_examples=100, suppress_health_check=SEM_LENTIDAO)
@given(
    instante=instantes,
    texto=textos_editados,
    margem=st.sampled_from(("", " ", "\n  ")),
    data=st.data(),
)
def test_property_f5_texto_editado_sempre_revalidado(
    tipo_card: str,
    instante: datetime,
    texto: str,
    margem: str,
    data: st.DataObject,
) -> None:
    """Property F5: Texto editado sempre revalidado (tarefa fe 4.5).

    Para qualquer texto editado pelo seller, o servidor aplica os mesmos validadores do rascunho
    gerado, e um texto reprovado nunca se torna a versão atual do rascunho ou da mensagem.
    FE Req 25.6.

    Reviews: S7 real. Reativação: S6 real. O Serviço chama o validador uma vez, com o texto sem as
    bordas em branco, e o veredito e os checks são os do validador do rascunho gerado. Reprovado
    dá 422 ``VALIDACAO_TEXTO`` com os checks, e o texto não chega ao Card, ao evento nem ao log.
    Aprovado vira a versão atual. Amigão e Mercado não têm ação com texto: o texto mandado em
    qualquer ação deles é recusado e nunca entra no Card. Um só teste, com 100 exemplos para cada
    tipo de Card (o parâmetro ``tipo_card`` garante os quatro).
    """
    cenario = data.draw(
        st.sampled_from(
            [c for c in CENARIOS_DE_ACOES if any(k["tipo"] == tipo_card for k in c.cards)]
        ),
        label="cenario",
    )
    ambiente = novo_ambiente(cenario, instante)
    enviado = f"{margem}{texto}{margem}"
    limpo = enviado.strip()
    assume(limpo)
    alvos = [
        (i, a)
        for i in cenario.ids
        if ambiente.card(i)["tipo"] == tipo_card
        for a in acoes_do_contrato(ambiente.card(i))
        if tipo_card in {"amigao", "mercado_oportunidade"} or a in {"editar", "aprovar"}
    ]
    card_id, tipo = data.draw(st.sampled_from(alvos))
    card = ambiente.card(card_id)
    passo = PassoDeAcao(
        tipo,
        card_id,
        str(data.draw(st.uuids(version=4))),
        int(card["versao_card"]),
        {"texto_editado": enviado},
    )
    espiao = EspiaoDeEnvio()

    if card["tipo"] in {"amigao", "mercado_oportunidade"}:
        event(f"tipo_card={card['tipo']} sem ação com texto")
        with espiao.ativo():
            resposta = ambiente.agir(passo)
        conferir_erro_padronizado(resposta, CodigoErro.REQUISICAO_INVALIDA, 400)
        assert ambiente.card(card_id) == card
        assert limpo not in json.dumps(ambiente.card(card_id), ensure_ascii=False)
        assert ambiente.validador.chamadas == [] and espiao.chamadas == []
        return

    valido, checks = veredito_do_rascunho_gerado(card, limpo)
    event(f"tipo_card={card['tipo']} acao={tipo} aprovado={valido}")
    with espiao.ativo():
        resposta = ambiente.agir(passo)
    assert espiao.chamadas == []
    # O mesmo validador, uma vez, sobre o texto sem as bordas em branco.
    assert ambiente.validador.chamadas == [(card["tipo"], limpo, valido)]
    if not valido:
        corpo = conferir_erro_padronizado(resposta, CodigoErro.VALIDACAO_TEXTO, 422)
        assert {d["campo"] for d in corpo["detalhes"]} == {"texto_editado"}
        assert {d["motivo"] for d in corpo["detalhes"]} == checks
        assert ambiente.card(card_id) == card
        assert not ambiente.entradas() and not ambiente.eventos_de_card()
        sai = resposta.corpo.decode("utf-8") + json.dumps(
            [(e.detalhes, e.acao, e.resultado) for e in ambiente.repo_log.consultar()],
            default=str,
            ensure_ascii=False,
        )
        assert limpo not in sai
        return
    if resposta.status != 200:
        # Texto aprovado, recusa do efeito (o ``aprovar`` da Reativação revalida a mensagem do
        # Card, 20.3): o texto também não entra.
        assert resposta.status == 422, resposta.corpo
        assert ambiente.card(card_id) == card
        return
    novo = ambiente.card(card_id)
    assert limpo in _textos(novo["corpo"])  # o texto aprovado é a versão atual
    assert erros_de_esquema(ESQUEMA_CARD, novo) == []
    assert len(ambiente.entradas()) == 1
    assert limpo not in json.dumps(
        [e.acao for e in ambiente.entradas()], ensure_ascii=False, default=str
    )
