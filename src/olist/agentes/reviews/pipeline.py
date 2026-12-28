"""Reviews: pipeline do caso (S1 a S7), Agente do Orquestrador e varredura de padrões (tarefa 17.4;
Req 1.3, 10.8, 14.1, 15.3, 20.6, 20.7, 48.2).

Este módulo é a regra de ligação entre os subagentes. A raiz de composição só o constrói
(ADR-008). Nada aqui lê o relógio do sistema: a Data_Referencia vem do envelope ou da composição,
e o tempo de cada etapa vem de um relógio monotônico injetado.

**Ordem (R-21, Req 11.5).** ``preparar`` roda S2 a S5 como cálculo puro, **antes** de o caso ser
gravado. O S2 lê ``reclamacao_em_aberto`` de ``v_politica_contato`` e o próprio caso, depois de
gravado, contaria como reclamação anterior e escalaria todo caso. ``concluir`` roda depois da
gravação: aplica os efeitos do S5 (opt-out preventivo, sinal, Jurídico), confere o contato (Req
15.3), redige o rascunho (S6 e S7, via ``GeradorRascunhos``) e monta o corpo do Card. O Montador
(``api``) valida o Card. Etapa SQL ou REGRA que falha não gera Card (sem estimativa, R-21).

**Modo.** ``prazo_vencido`` abre casos proativos: o S1 marca os pedidos e o S3 fica ``pulado``,
com a classificação pela REGRA do modo proativo (R-05). ``avaliacao_registrada`` abre o caso
reativo (Req 15.1, R-06): a avaliação é lida de ``v_reviews_avaliacao``, o filtro de abertura
(F-D1: nota 1 ou 2, ou comentário não vazio) roda antes de qualquer etapa, e o caso segue sem S1,
com o texto mascarado pelo S2 e classificado pelo S3 (IA, fluxo ``dado_sensivel``). Avaliação que
o filtro não abre fica só no log. ``mensagem_recebida`` ainda não está ligada: o Agente a registra
no log e não abre caso.

**Privacidade.** Nenhum log leva ``cliente_pseudo`` nem texto do cliente. O texto que segue ao
Gateway_LLM passou pelo Mascarador_PII no S2, e o contexto do S6 não leva ``order_id`` nem
pseudônimo.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from fractions import Fraction
from functools import partial
from typing import Any, Final, Protocol

from olist.agentes.comum.templates import TemplateAprovado
from olist.agentes.reviews import s1_detector_atraso as s1
from olist.agentes.reviews import s3_classificador as s3
from olist.agentes.reviews.acoes import ContatoReview, verificar_contato
from olist.agentes.reviews.casos import (
    AbridorDeCasos,
    CasoAberto,
    ErroAberturaCaso,
    deve_abrir_por_avaliacao,
)
from olist.agentes.reviews.padroes import (
    CasoAtraso,
    DetectorPadraoRecorrente,
    LimiaresPadrao,
    ResultadoVarredura,
)
from olist.agentes.reviews.rascunhos import ContextoRascunho, GeradorRascunhos
from olist.agentes.reviews.s1_detector_atraso import (
    ParametrosDetector,
    PedidoMarcado,
    ResultadoDeteccao,
)
from olist.agentes.reviews.s2_enriquecimento import (
    CasoReview,
    ErroEnriquecimento,
    FonteCanal,
    ResultadoEnriquecimento,
    enriquecer,
)
from olist.agentes.reviews.s4_roteador_risco import LimiaresRoteamento, ResultadoRisco, rotear_risco
from olist.agentes.reviews.s5_decisor_escalonamento import (
    EfeitosEscalonamento,
    FilaJuridico,
    RegistroOptOutPreventivo,
    ResultadoEscalonamento,
    TermosReviews,
    aplicar_escalonamento,
    decidir_escalonamento,
)
from olist.agentes.reviews.s6_redator import SUBAGENTE_ID as SUBAGENTE_S6
from olist.agentes.reviews.s6_redator import ResultadoRedacao, redigir
from olist.agentes.reviews.s7_validador import ConfigValidadorReview, validar_rascunho
from olist.dados.repositorio import FonteConsulta, pedidos_por_dimensao
from olist.llm.gateway import ConfigLLM, GatewayLLM
from olist.observabilidade.log_estruturado import LogEstruturado

AGENTE_ID: Final = "reviews_alertas"
EVENTO_PRAZO_VENCIDO: Final = "prazo_vencido"
EVENTO_AVALIACAO: Final = "avaliacao_registrada"
EVENTO_AVALIACAO_SEM_CASO: Final = "avaliacao_sem_caso"
EVENTO_NAO_TRATADO: Final = "evento_nao_tratado"
EVENTO_CASO_NAO_PREPARADO: Final = "caso_nao_preparado"
CHAVES_ISENTAS_DO_LOG: Final = frozenset({"caso_id"})
TIPO_CARD: Final = "review_caso"
MODO_PROATIVO: Final = "proativo"
MODO_REATIVO: Final = "reativo"
VISAO_AVALIACAO: Final = "v_reviews_avaliacao"
#: A nota e o texto bruto, que vão direto ao S2 (Mascarador_PII) e não saem deste módulo.
_COLUNAS_AVALIACAO: Final = ("review_score", "review_comment_title", "review_comment_message")
#: Motivos que ``resultado_etapa.json`` aceita em etapa ``degradado``. Outro motivo do S3
#: (``sem_perfil_local``, eco do texto, saída reprovada) vira a Cadeia_Fallback esgotada.
_MOTIVOS_DEGRADADO: Final = frozenset(
    {
        "cadeia_fallback_esgotada",
        "tempo_total_excedido",
        "orcamento_llm_esgotado",
        "ia_desabilitada",
    }
)
STATUS_ABERTO: Final = "aberto"
STATUS_ESCALADO: Final = "escalado"
_CAMPOS_DA_CLASSIFICACAO: Final = ("motivo", "sentimento", "severidade", "confianca_clf", "origem")
_ORIGEM_NO_CARD: Final[Mapping[str, str]] = {s3.ORIGEM_REGRA_PROATIVA: "regra"}
_MOTIVO_ESCALADO: Final = "caso_escalado_sem_rascunho"
_MOTIVO_CONTATO: Final = "contato_bloqueado"
_MOTIVO_S3_PROATIVO: Final = "modo_proativo_sem_texto_do_cliente"
_MOTIVO_S6_DEGRADADO: Final = "cadeia_fallback_esgotada"
_MOTIVO_FALHA: Final = "falha_na_etapa"
_ETAPAS: Final[Mapping[str, tuple[str, str]]] = {
    "S1": ("detector_atraso", "sql"),
    "S2": ("mascarador_pii", "regra"),
    "S3": ("classificador", "ia"),
    "S4": ("roteador_risco", "regra"),
    "S5": ("decisor_escalonamento", "regra"),
    "S6": ("redator_review", "ia"),
    "S7": ("validador_review", "regra"),
}


class ConfiguracaoReviewsInvalida(ValueError):
    """A configuração efetiva do Reviews não traz um parâmetro que o pipeline exige."""


class EnvelopeDoEvento(Protocol):
    """O que o Agente lê do envelope do Orquestrador (``nucleo.orquestrador.Envelope``)."""

    @property
    def correlacao(self) -> str: ...

    @property
    def evento(self) -> str: ...

    @property
    def seller_id(self) -> str: ...

    @property
    def data_referencia(self) -> date: ...

    @property
    def versao_config(self) -> int: ...

    @property
    def modo_simulado(self) -> bool: ...


EmitirSinal = Callable[[Mapping[str, Any]], Any]


# ---------------------------------------------------------------------------------- parâmetros
@dataclass(frozen=True)
class ParametrosReviews:
    """Parâmetros do Reviews lidos da configuração efetiva de uma ``versao_config`` (Req 48.2).

    Nenhum limiar, lista ou tom mora no código: tudo sai de ``config/agentes/reviews_alertas.yaml``
    e da herança da Global.
    """

    valores: Mapping[str, Any] = field(repr=False)
    #: ``ConfigLLM`` do S3 (``classificador``).
    config_llm: ConfigLLM = field(repr=False)
    #: ``ConfigLLM`` do S6 (``redator_review``).
    config_llm_redator: ConfigLLM = field(repr=False)
    detector: ParametrosDetector
    roteamento: LimiaresRoteamento
    padrao: LimiaresPadrao
    tom_por_canal: Mapping[str, str]

    @classmethod
    def de_configuracao(
        cls,
        valores: Mapping[str, Any],
        perfis: Sequence[Mapping[str, Any]],
        termos_proibidos: tuple[str, ...] = (),
        *,
        valores_subagentes: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> ParametrosReviews:
        """``valores`` são os efetivos do Reviews mais ``ia_habilitada`` (``valores_llm``).

        ``valores_subagentes`` traz os efetivos de cada Subagente_IA por nome, para valer o
        ``llm.perfil`` que o Console_Admin mostra no subagente (Req 29.2, 29.8). Ausente, vale o
        do agente.
        """
        try:
            roteamento = valores["roteamento"]
            padrao = valores["padrao_recorrente"]
            por_id = {str(p["id"]): p for p in perfis}
            subagentes = valores_subagentes or {}
            return cls(
                valores=dict(valores),
                config_llm=ConfigLLM.de_valores(
                    subagentes.get(s3.SUBAGENTE_ID, valores), por_id, termos_proibidos
                ),
                config_llm_redator=ConfigLLM.de_valores(
                    subagentes.get(SUBAGENTE_S6, valores), por_id, termos_proibidos
                ),
                detector=ParametrosDetector.de_valores(valores),
                roteamento=LimiaresRoteamento.de_configuracao(
                    score_limiar=roteamento["score_limiar"],
                    confianca_zera_score=roteamento["confianca_zera_score"],
                    limiar_duvida_confianca=roteamento["limiar_duvida_confianca"],
                ),
                padrao=LimiaresPadrao.de_configuracao(
                    janela_dias=padrao["janela_dias"],
                    limiar_casos=padrao["limiar_casos"],
                    limiar_taxa_atraso=padrao["limiar_taxa_atraso"],
                ),
                tom_por_canal=dict(valores["redator_review"]["tom_por_canal"]),
            )
        except (KeyError, TypeError, AttributeError) as erro:
            raise ConfiguracaoReviewsInvalida(
                "A configuração efetiva do Reviews está incompleta."
            ) from erro


def termos_por_tipo(termos: Iterable[tuple[str, str]], tipo: str) -> tuple[str, ...]:
    """Termos de um ``tipo`` (``critico``, ``proibido`` ou ``agressivo``) dos Dados_Sinteticos."""
    return tuple(termo for tipo_do_termo, termo in termos if tipo_do_termo == tipo)


# --------------------------------------------------------------------------------- resultados
@dataclass(frozen=True)
class Preparacao:
    """S1 a S5 de um pedido marcado (proativo) ou S2 a S5 de uma avaliação (reativo, ``marcado``
    nulo), ainda sem efeito nenhum (cálculo puro)."""

    marcado: PedidoMarcado | None
    enriquecimento: ResultadoEnriquecimento
    classificacao: s3.ResultadoClassificacao
    risco: ResultadoRisco
    escalonamento: ResultadoEscalonamento
    duracoes_ms: Mapping[str, int]


@dataclass(frozen=True)
class AnaliseReviews:
    """O que o Montador precisa para emitir o Card do caso (``EntradaCard``)."""

    #: Resultados de etapa de ``contratos/resultado_etapa.json``, com ``saida``, em ordem.
    etapas: tuple[Mapping[str, Any], ...]
    corpo: Mapping[str, Any]
    confianca: str
    usa_llm: bool
    perfil_usado: str | None
    fallback: bool
    texto_padrao: bool
    #: Configuração efetiva usada, para as ``decisoes`` do Montador.
    valores: Mapping[str, Any] = field(repr=False)


@dataclass(frozen=True)
class ResumoExecucao:
    """Saída do Agente para o Orquestrador. Só contagens e identificadores de caso."""

    marcados: int
    abertos: int
    existentes: int
    sem_card: int
    nao_preparados: int


ConstrutorDoCard = Callable[[CasoAberto, AnaliseReviews, EnvelopeDoEvento], Mapping[str, Any]]
"""``(caso, analise, envelope) -> Card`` já validado e guardado. A raiz o liga ao Montador."""

FabricaAbridor = Callable[..., AbridorDeCasos]
"""``(construtor_card=...) -> AbridorDeCasos``. A raiz fixa o armazém, o relógio e o publicador."""

FabricaFonte = Callable[[], FonteConsulta]


def _etapa(
    etapa: str,
    status: str,
    duracao_ms: int,
    *,
    motivo: str | None = None,
    saida: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    subagente, tipo = _ETAPAS[etapa]
    return {
        "etapa": etapa,
        "subagente": subagente,
        "tipo": tipo,
        "status": status,
        "duracao_ms": duracao_ms,
        "motivo": motivo,
        "saida": dict(saida or {}),
    }


def _milissegundos(inicio: float, fim: float) -> int:
    return max(round((fim - inicio) * 1000), 0)


def _classificacao_do_card(classificacao: Mapping[str, Any]) -> dict[str, Any]:
    """Cinco campos do corpo do Card. A origem ``regra_proativa`` do contrato do S3 é ``regra`` no
    Esquema_Card 1.1 (``corpo_review_caso.json``)."""
    corpo = {campo: classificacao[campo] for campo in _CAMPOS_DA_CLASSIFICACAO}
    corpo["origem"] = _ORIGEM_NO_CARD.get(corpo["origem"], corpo["origem"])
    return corpo


def _escalonamento_do_card(esc: ResultadoEscalonamento) -> dict[str, Any]:
    return {
        "escalado": esc.escalar,
        "motivo": esc.motivo,
        "juridico": esc.encaminhar_juridico,
    }


def _etapa_s3(classificacao: s3.ResultadoClassificacao, duracao_ms: int) -> dict[str, Any]:
    """S3 na Trilha_Pipeline: ``pulado`` no modo proativo (R-05), ``degradado`` sem classificação
    (D-R1) e ``ok`` com a classificação do S3."""
    if classificacao.status_etapa == s3.STATUS_PULADO:
        return _etapa("S3", "pulado", duracao_ms, motivo=_MOTIVO_S3_PROATIVO)
    if classificacao.classificacao is None:
        motivo = classificacao.motivo
        return _etapa(
            "S3",
            "degradado",
            duracao_ms,
            motivo=motivo if motivo in _MOTIVOS_DEGRADADO else _MOTIVO_S6_DEGRADADO,
        )
    return _etapa("S3", "ok", duracao_ms, saida=classificacao.classificacao)


def _nao_escalar() -> ResultadoEscalonamento:
    return ResultadoEscalonamento(escalar=False, motivo=None, encaminhar_juridico=False)


# ----------------------------------------------------------------------------------- pipeline
class PipelineReviews:
    """S2 a S7 do Reviews. Constrói-se uma vez e atende toda execução."""

    def __init__(
        self,
        *,
        fabrica_fonte: FabricaFonte,
        canais: FonteCanal,
        gateway: GatewayLLM,
        templates: Sequence[TemplateAprovado],
        termos: TermosReviews,
        config_validador: ConfigValidadorReview,
        canal_padrao: str,
        fila_juridico: FilaJuridico,
        opt_out: RegistroOptOutPreventivo,
        log: LogEstruturado,
        parametros_vigentes: Callable[[], ParametrosReviews],
        data_referencia: Callable[[], date],
        relogio_monotonico: Callable[[], float],
    ) -> None:
        self._fabrica_fonte = fabrica_fonte
        self._canais = canais
        self._gateway = gateway
        self._templates = tuple(templates)
        self._termos = termos
        self._config_validador = config_validador
        self._canal_padrao = canal_padrao
        self._fila_juridico = fila_juridico
        self._opt_out = opt_out
        self._log = log
        self._parametros_vigentes = parametros_vigentes
        self._data_referencia = data_referencia
        self._relogio = relogio_monotonico

    # ------------------------------------------------------------------------------ S1
    def detectar(
        self,
        fonte: FonteConsulta,
        *,
        seller_id: str,
        order_ids: Sequence[str],
        params: ParametrosReviews,
        data_referencia: date,
    ) -> tuple[ResultadoDeteccao, int]:
        """S1 sobre os pedidos do seller. Devolve a detecção e a duração em ms."""
        inicio = self._relogio()
        deteccao = s1.executar(
            fonte,
            seller_id=seller_id,
            order_ids=order_ids,
            parametros=params.detector,
            data_referencia=data_referencia,
        )
        return deteccao, _milissegundos(inicio, self._relogio())

    # ------------------------------------------------------------------------ S2 a S5
    def preparar(
        self,
        marcado: PedidoMarcado,
        *,
        fonte: FonteConsulta,
        params: ParametrosReviews,
        data_referencia: date,
        correlacao: str,
        duracao_s1_ms: int,
    ) -> Preparacao:
        """S2 a S5 como cálculo puro. Levanta ``ErroEnriquecimento`` e erros de REGRA."""
        t0 = self._relogio()
        enriquecimento = enriquecer(
            CasoReview(order_id=marcado.order_id),
            fonte,
            self._canais,
            data_referencia=data_referencia,
            canal_padrao=self._canal_padrao,
        )
        t1 = self._relogio()
        classificacao = s3.classificar(
            self._gateway,
            params.config_llm,
            modo=MODO_PROATIVO,
            severidade_provisoria=marcado.severidade_provisoria,
            data_referencia=data_referencia,
            correlacao=correlacao,
        )
        return self._rotear(
            marcado, enriquecimento, classificacao, params, (t0, t1), {"S1": duracao_s1_ms}
        )

    def preparar_avaliacao(
        self,
        avaliacao: CasoReview,
        *,
        nota: int,
        fonte: FonteConsulta,
        params: ParametrosReviews,
        data_referencia: date,
        correlacao: str,
    ) -> Preparacao:
        """S2 a S5 do caso reativo (Req 15.1), sem S1. O S3 classifica o texto mascarado."""
        t0 = self._relogio()
        enriquecimento = enriquecer(
            avaliacao,
            fonte,
            self._canais,
            data_referencia=data_referencia,
            canal_padrao=self._canal_padrao,
        )
        t1 = self._relogio()
        classificacao = s3.classificar(
            self._gateway,
            params.config_llm,
            modo=MODO_REATIVO,
            enriquecimento=enriquecimento,
            nota=nota,
            data_referencia=data_referencia,
            correlacao=correlacao,
        )
        return self._rotear(None, enriquecimento, classificacao, params, (t0, t1), {})

    def _rotear(
        self,
        marcado: PedidoMarcado | None,
        enriquecimento: ResultadoEnriquecimento,
        classificacao: s3.ResultadoClassificacao,
        params: ParametrosReviews,
        inicio: tuple[float, float],
        duracoes: Mapping[str, int],
    ) -> Preparacao:
        """S4 e S5 sobre a classificação (da REGRA ou do S3). ``inicio`` são os instantes do
        começo do S2 e do S3."""
        t0, t1 = inicio
        t2 = self._relogio()
        risco = rotear_risco(
            classificacao.classificacao,
            enriquecimento.tem_reclamacao_anterior,
            params.roteamento,
        )
        t3 = self._relogio()
        escalonamento = decidir_escalonamento(
            risco,
            enriquecimento.texto,
            enriquecimento.tem_reclamacao_anterior,
            self._termos,
            params.roteamento,
        )
        t4 = self._relogio()
        return Preparacao(
            marcado=marcado,
            enriquecimento=enriquecimento,
            classificacao=classificacao,
            risco=risco,
            escalonamento=escalonamento,
            duracoes_ms={
                **duracoes,
                "S2": _milissegundos(t0, t1),
                "S3": _milissegundos(t1, t2),
                "S4": _milissegundos(t2, t3),
                "S5": _milissegundos(t3, t4),
            },
        )

    # ------------------------------------------------------------------------ S5 a S7
    def concluir(
        self,
        caso: CasoAberto,
        preparacao: Preparacao,
        *,
        fonte: FonteConsulta,
        params: ParametrosReviews,
        data_referencia: date,
        correlacao: str,
        emitir_sinal: EmitirSinal,
    ) -> AnaliseReviews:
        """Efeitos do S5, contato, S6, S7 e o corpo do Card. Roda depois de o caso ser gravado."""
        esc = preparacao.escalonamento
        efeitos = self._aplicar_efeitos(caso, preparacao, correlacao, emitir_sinal)
        contato = verificar_contato(fonte, caso.cliente_pseudo, data_referencia)
        redacoes: list[ResultadoRedacao] = []
        t0 = self._relogio()
        gerado = (
            None
            if esc.escalar
            else self._gerador(fonte, params, data_referencia, redacoes).gerar(
                ContextoRascunho(
                    caso_id=caso.caso_id,
                    order_id=caso.order_id,
                    seller_id=caso.seller_id,
                    rascunho_id_anterior=None,
                    versao_anterior=0,
                    correlacao=correlacao,
                    cliente_pseudo=caso.cliente_pseudo,
                    classificacao=preparacao.classificacao.classificacao,
                )
            )
        )
        duracao_s6 = _milissegundos(t0, self._relogio())
        rascunho = None if gerado is None else gerado.rascunho
        corpo = self._corpo(caso, preparacao, contato, rascunho, data_referencia)
        etapas = self._etapas(preparacao, contato, redacoes, gerado, duracao_s6, efeitos)
        redacao = redacoes[0] if redacoes else None
        clf = preparacao.risco.classificacao
        limiar = params.roteamento.limiar_duvida_confianca
        classificador = preparacao.classificacao
        perfil = None if redacao is None else redacao.perfil_usado
        return AnaliseReviews(
            etapas=tuple(etapas),
            corpo=corpo,
            confianca=self._confianca(clf.confianca_clf if clf else None, limiar),
            usa_llm=perfil is not None or classificador.perfil_usado is not None,
            perfil_usado=perfil if perfil is not None else classificador.perfil_usado,
            fallback=(redacao is not None and redacao.fallback) or classificador.fallback,
            texto_padrao=redacao is not None and redacao.texto_padrao is not None,
            valores=params.valores,
        )

    def _aplicar_efeitos(
        self, caso: CasoAberto, preparacao: Preparacao, correlacao: str, emitir_sinal: EmitirSinal
    ) -> EfeitosEscalonamento:
        return aplicar_escalonamento(
            preparacao.escalonamento,
            cliente_pseudo=caso.cliente_pseudo,
            caso_id=caso.caso_id,
            emitir_sinal=emitir_sinal,
            fila_juridico=self._fila_juridico,
            opt_out=self._opt_out,
        )

    @staticmethod
    def _confianca(confianca_clf: float | None, limiar: Fraction) -> str:
        """Req 26.7: ``baixa`` sem classificação, ``alta`` com a confiança do S3 ou da regra no
        limiar de dúvida da configuração ou acima, ``media`` abaixo dele."""
        if confianca_clf is None:
            return "baixa"
        return "alta" if Fraction(str(confianca_clf)) >= limiar else "media"

    def _gerador(
        self,
        fonte: FonteConsulta,
        params: ParametrosReviews,
        data_referencia: date,
        redacoes: list[ResultadoRedacao],
    ) -> GeradorRascunhos:
        def redigir_guardando(contexto: ContextoRascunho) -> ResultadoRedacao:
            resultado = self._redigir(contexto, fonte, params, data_referencia)
            redacoes.append(resultado)
            return resultado

        return GeradorRascunhos(
            redigir=redigir_guardando,
            validar=partial(validar_rascunho, config=self._config_validador),
            log=self._log,
            verificar_contato=lambda pseudo: verificar_contato(fonte, pseudo, data_referencia),
        )

    def _redigir(
        self,
        contexto: ContextoRascunho,
        fonte: FonteConsulta,
        params: ParametrosReviews,
        data_referencia: date,
    ) -> ResultadoRedacao:
        """S2 (para o pedido e o canal) e S6 sobre a classificação do caso."""
        if contexto.order_id is None:
            raise ErroEnriquecimento("o caso não tem order_id para o S6")
        enriquecimento = enriquecer(
            CasoReview(order_id=contexto.order_id),
            fonte,
            self._canais,
            data_referencia=data_referencia,
            canal_padrao=self._canal_padrao,
        )
        return redigir(
            self._gateway,
            params.config_llm_redator,
            enriquecimento=enriquecimento,
            escalonamento=_nao_escalar(),
            classificacao=contexto.classificacao,
            templates=self._templates,
            tom_por_canal=params.tom_por_canal,
            rascunho_id=contexto.rascunho_id_anterior,
            data_referencia=data_referencia,
            correlacao=contexto.correlacao,
        )

    @property
    def config_validador(self) -> ConfigValidadorReview:
        """Listas do S7 (``termos.agressivo`` e termos proibidos), para o validador do texto
        editado e para o rascunho."""
        return self._config_validador

    def gerador_de_rascunhos(self) -> GeradorRascunhos:
        """``GeradorRascunhos`` do efeito ``gerar_rascunho`` (R-19), com a configuração vigente, a
        Data_Referencia da carga e o contato conferido na hora (#324)."""
        return GeradorRascunhos(
            redigir=self.redigir_versao,
            validar=partial(validar_rascunho, config=self._config_validador),
            log=self._log,
            verificar_contato=self._contato_vigente,
        )

    def _contato_vigente(self, cliente_pseudo: str) -> ContatoReview:
        return verificar_contato(self._fabrica_fonte(), cliente_pseudo, self._data_referencia())

    def redigir_versao(self, contexto: ContextoRascunho) -> ResultadoRedacao:
        """Porta ``RedigirVersao`` do ``gerar_rascunho`` (R-19): vale a configuração vigente e a
        Data_Referencia da carga."""
        return self._redigir(
            contexto,
            self._fabrica_fonte(),
            self._parametros_vigentes(),
            self._data_referencia(),
        )

    # ------------------------------------------------------------------------------ corpo
    @staticmethod
    def _corpo(
        caso: CasoAberto,
        preparacao: Preparacao,
        contato: ContatoReview,
        rascunho: Mapping[str, Any] | None,
        data_referencia: date,
    ) -> dict[str, Any]:
        esc = preparacao.escalonamento
        clf = preparacao.risco.como_dict()["classificacao"]
        corpo: dict[str, Any] = {
            "caso_id": caso.caso_id,
            "modo": caso.modo,
            "tipo": caso.tipo,
            "status": STATUS_ESCALADO if esc.escalar else STATUS_ABERTO,
            "cliente_pseudo": caso.cliente_pseudo,
            "order_id": caso.order_id,
            "mensagem_cliente": preparacao.enriquecimento.texto,
            "classificacao": _classificacao_do_card(clf),
            "escalonamento": _escalonamento_do_card(esc),
            "contato": contato.como_corpo(),
            "tempos": {
                "aberto_em": caso.aberto_em.isoformat(),
                "aberto_ha_dias": caso.aberto_ha_dias(data_referencia),
                "primeira_resposta_em": None,
            },
        }
        if rascunho is not None and not esc.escalar:
            corpo["rascunho"] = dict(rascunho)
        return corpo

    def _etapas(
        self,
        preparacao: Preparacao,
        contato: ContatoReview,
        redacoes: Sequence[ResultadoRedacao],
        gerado: Any,
        duracao_s6: int,
        efeitos: EfeitosEscalonamento,
    ) -> list[dict[str, Any]]:
        d = preparacao.duracoes_ms
        esc = preparacao.escalonamento
        reclamacao = preparacao.enriquecimento.tem_reclamacao_anterior
        etapas = [
            # O caso reativo não passa pelo S1, que só detecta atraso (design, pipeline do Reviews).
            *(
                []
                if preparacao.marcado is None
                else [_etapa("S1", "ok", d["S1"], saida=preparacao.marcado.como_dict())]
            ),
            _etapa("S2", "ok", d["S2"], saida={"tem_reclamacao_anterior": reclamacao}),
            _etapa_s3(preparacao.classificacao, d["S3"]),
            _etapa("S4", "ok", d["S4"], saida=preparacao.risco.como_dict()),
            _etapa(
                "S5",
                "ok",
                d["S5"],
                saida={**esc.como_dict(), "sinal_emitido": efeitos.sinal_emitido},
            ),
        ]
        if esc.escalar:
            return [
                *etapas,
                _etapa("S6", "pulado", 0, motivo=_MOTIVO_ESCALADO),
                _etapa("S7", "pulado", 0, motivo=_MOTIVO_ESCALADO),
            ]
        if not contato.liberado:
            return [
                *etapas,
                _etapa("S6", "pulado", 0, motivo=_MOTIVO_CONTATO),
                _etapa("S7", "pulado", 0, motivo=_MOTIVO_CONTATO),
            ]
        if gerado is None or gerado.rascunho is None:
            return [
                *etapas,
                _etapa("S6", "degradado", duracao_s6, motivo=_MOTIVO_S6_DEGRADADO),
                _etapa("S7", "pulado", 0, motivo=_MOTIVO_FALHA),
            ]
        return [*etapas, _etapa("S6", "ok", duracao_s6), _etapa("S7", "ok", 0)]


# -------------------------------------------------------------------------------------- agente
class AgenteReviews:
    """Agente do Orquestrador: ``prazo_vencido`` de um seller abre os casos proativos (Req 10.8) e
    ``avaliacao_registrada`` abre o caso reativo da avaliação (Req 15.1)."""

    def __init__(
        self,
        *,
        pipeline: PipelineReviews,
        parametros: Callable[[int], ParametrosReviews],
        fabrica_fonte: FabricaFonte,
        fabrica_abridor: FabricaAbridor,
        construtor_do_card: ConstrutorDoCard,
        log: LogEstruturado,
    ) -> None:
        self._pipeline = pipeline
        self._parametros = parametros
        self._fabrica_fonte = fabrica_fonte
        self._fabrica_abridor = fabrica_abridor
        self._construtor = construtor_do_card
        self._log = log

    def executar(
        self, envelope: EnvelopeDoEvento, payload: Mapping[str, Any], emitir_sinal: EmitirSinal
    ) -> ResumoExecucao:
        if envelope.evento == EVENTO_AVALIACAO:
            return self._avaliacao(envelope, payload, emitir_sinal)
        if envelope.evento != EVENTO_PRAZO_VENCIDO:
            self._log.registrar(
                correlacao=envelope.correlacao,
                evento=EVENTO_NAO_TRATADO,
                agente=AGENTE_ID,
                versao_config=envelope.versao_config,
                detalhes={"tipo_evento": envelope.evento},
            )
            return ResumoExecucao(0, 0, 0, 0, 0)
        params = self._parametros(envelope.versao_config)
        fonte = self._fabrica_fonte()
        deteccao, duracao_s1 = self._pipeline.detectar(
            fonte,
            seller_id=envelope.seller_id,
            order_ids=list(payload.get("order_ids", ())),
            params=params,
            data_referencia=envelope.data_referencia,
        )
        preparos = self._preparar_todos(deteccao.marcados, fonte, params, envelope, duracao_s1)

        def construir(caso: CasoAberto) -> Mapping[str, Any]:
            analise = self._pipeline.concluir(
                caso,
                preparos[caso.order_id or ""],
                fonte=fonte,
                params=params,
                data_referencia=envelope.data_referencia,
                correlacao=envelope.correlacao,
                emitir_sinal=emitir_sinal,
            )
            return self._construtor(caso, analise, envelope)

        abridor = self._fabrica_abridor(construtor_card=construir)
        abertos = abridor.abrir_proativos(
            [m for m in deteccao.marcados if m.order_id in preparos],
            cliente_do_pedido={o: p.enriquecimento.cliente_pseudo for o, p in preparos.items()},
            seller_id=envelope.seller_id,
            correlacao=envelope.correlacao,
            data_referencia=envelope.data_referencia,
            # O caso que o S5 escala já nasce escalado, como o Card (#405).
            escalados=frozenset(o for o, p in preparos.items() if p.escalonamento.escalar),
        )
        criados = [r for r in abertos if r.criado]
        return ResumoExecucao(
            marcados=len(deteccao.marcados),
            abertos=len(criados),
            existentes=len(abertos) - len(criados),
            sem_card=sum(1 for r in criados if not r.evento_publicado),
            nao_preparados=len(deteccao.marcados) - len(preparos),
        )

    def _avaliacao(
        self, envelope: EnvelopeDoEvento, payload: Mapping[str, Any], emitir_sinal: EmitirSinal
    ) -> ResumoExecucao:
        """Req 15.1: a avaliação do dia vira caso reativo e Card, se o filtro F-D1 a abre."""
        order_id = str(payload["order_id"])
        fonte = self._fabrica_fonte()
        linhas = fonte.ler(
            VISAO_AVALIACAO,
            _COLUNAS_AVALIACAO,
            {"review_id": str(payload["review_id"]), "order_id": order_id},
        )
        if not linhas:
            self._nao_preparado(envelope, ErroEnriquecimento("avaliação fora da visão"))
            return ResumoExecucao(1, 0, 0, 0, 1)
        linha = linhas[0]
        nota = linha["review_score"]
        titulo, mensagem = linha["review_comment_title"], linha["review_comment_message"]
        tem_comentario = any(isinstance(t, str) and t.strip() for t in (titulo, mensagem))
        try:
            abre = deve_abrir_por_avaliacao(nota, tem_comentario=tem_comentario)
        except ErroAberturaCaso as falha:  # nota fora de 1 a 5: sem caso e sem estimativa
            self._nao_preparado(envelope, falha)
            return ResumoExecucao(1, 0, 0, 0, 1)
        if not abre:
            self._log.registrar(
                correlacao=envelope.correlacao,
                evento=EVENTO_AVALIACAO_SEM_CASO,
                agente=AGENTE_ID,
                versao_config=envelope.versao_config,
                detalhes={"nota": nota},
            )
            return ResumoExecucao(0, 0, 0, 0, 0)
        params = self._parametros(envelope.versao_config)
        try:
            preparo = self._pipeline.preparar_avaliacao(
                CasoReview(order_id=order_id, titulo=titulo, mensagem=mensagem),
                nota=nota,
                fonte=fonte,
                params=params,
                data_referencia=envelope.data_referencia,
                correlacao=envelope.correlacao,
            )
        except (ErroEnriquecimento, ErroAberturaCaso) as falha:
            self._nao_preparado(envelope, falha)
            return ResumoExecucao(1, 0, 0, 0, 1)

        def construir(caso: CasoAberto) -> Mapping[str, Any]:
            analise = self._pipeline.concluir(
                caso,
                preparo,
                fonte=fonte,
                params=params,
                data_referencia=envelope.data_referencia,
                correlacao=envelope.correlacao,
                emitir_sinal=emitir_sinal,
            )
            return self._construtor(caso, analise, envelope)

        aberto = self._fabrica_abridor(construtor_card=construir).abrir_por_avaliacao(
            order_id=order_id,
            nota=nota,
            tem_comentario=tem_comentario,
            severidade=preparo.risco.como_dict()["classificacao"]["severidade"],
            cliente_pseudo=preparo.enriquecimento.cliente_pseudo,
            seller_id=envelope.seller_id,
            correlacao=envelope.correlacao,
            data_referencia=envelope.data_referencia,
            escalado=preparo.escalonamento.escalar,
        )
        criado = aberto is not None and aberto.criado
        return ResumoExecucao(
            marcados=1,
            abertos=int(criado),
            existentes=int(aberto is not None and not aberto.criado),
            sem_card=int(criado and aberto is not None and not aberto.evento_publicado),
            nao_preparados=0,
        )

    def _nao_preparado(self, envelope: EnvelopeDoEvento, falha: Exception) -> None:
        """R-21: etapa REGRA que falha não gera Card nem caso. O log leva só o tipo."""
        self._log.registrar(
            correlacao=envelope.correlacao,
            evento=EVENTO_CASO_NAO_PREPARADO,
            agente=AGENTE_ID,
            versao_config=envelope.versao_config,
            detalhes={"motivo": _MOTIVO_FALHA, "falha": type(falha).__name__},
        )

    def _preparar_todos(
        self,
        marcados: Iterable[PedidoMarcado],
        fonte: FonteConsulta,
        params: ParametrosReviews,
        envelope: EnvelopeDoEvento,
        duracao_s1: int,
    ) -> dict[str, Preparacao]:
        preparos: dict[str, Preparacao] = {}
        for marcado in marcados:
            try:
                preparos[marcado.order_id] = self._pipeline.preparar(
                    marcado,
                    fonte=fonte,
                    params=params,
                    data_referencia=envelope.data_referencia,
                    correlacao=envelope.correlacao,
                    duracao_s1_ms=duracao_s1,
                )
            except (ErroEnriquecimento, ErroAberturaCaso) as falha:
                self._nao_preparado(envelope, falha)
        return preparos


# -------------------------------------------------------------------------- padrões (15.5)
def casos_de_atraso(cards: Iterable[Mapping[str, Any]], fonte: FonteConsulta) -> list[CasoAtraso]:
    """``CasoAtraso`` dos Cards ``review_caso`` de tipo ``atraso``, com a chave da jornada.

    O seller vem do Card. A UF de destino e a data do evento (prazo previsto) vêm de
    ``v_reviews_pedido`` e a categoria de ``v_reviews_item``. Um pedido com mais de uma
    categoria gera um ``CasoAtraso`` por categoria, com o mesmo ``caso_id``: o detector conta o
    caso uma vez por dimensão.
    """
    casos: list[CasoAtraso] = []
    for card in cards:
        corpo = card.get("corpo") or {}
        order_id = corpo.get("order_id")
        if corpo.get("tipo") != "atraso" or not isinstance(order_id, str):
            continue
        pedidos = fonte.ler("v_reviews_pedido", None, {"order_id": order_id})
        itens = fonte.ler("v_reviews_item", None, {"order_id": order_id})
        seller = str(card["seller_id"])
        categorias = sorted(
            {
                str(i["categoria_canonica"])
                for i in itens
                if i["seller_id"] == seller and i["categoria_canonica"]
            }
        )
        for pedido in pedidos:
            prazo, uf = pedido["order_estimated_delivery_date"], pedido["uf_destino"]
            if prazo is None or not uf:
                continue
            casos.extend(
                CasoAtraso(
                    caso_id=str(corpo["caso_id"]),
                    seller_id=seller,
                    uf_destino=str(uf),
                    categoria_canonica=categoria,
                    data_evento=prazo.date() if hasattr(prazo, "date") else prazo,
                )
                for categoria in categorias
            )
    return casos


class VarreduraDePadroes:
    """Detector de ``padrao_recorrente`` (15.5) ligado aos casos, ao denominador e à Fila."""

    def __init__(
        self,
        *,
        log: LogEstruturado,
        fabrica_fonte: FabricaFonte,
        cards_de_atraso: Callable[[], Iterable[Mapping[str, Any]]],
        limiares: Callable[[int], LimiaresPadrao],
        padrao_pendente: Callable[[str, str, str], bool],
    ) -> None:
        self._log = log
        self._fabrica_fonte = fabrica_fonte
        self._cards = cards_de_atraso
        self._limiares = limiares
        self._pendente = padrao_pendente

    def __call__(
        self,
        *,
        data_referencia: date,
        correlacao: str,
        versao_config: int,
        emitir_sinal: EmitirSinal,
    ) -> ResultadoVarredura:
        limiares = self._limiares(versao_config)
        fonte = self._fabrica_fonte()
        return DetectorPadraoRecorrente(limiares, self._log, self._pendente).varrer(
            casos=casos_de_atraso(self._cards(), fonte),
            pedidos_por_dimensao=pedidos_por_dimensao(fonte, data_referencia, limiares.janela_dias),
            data_referencia=data_referencia,
            correlacao=correlacao,
            versao_config=versao_config,
            emitir_sinal=emitir_sinal,
        )


__all__ = [
    "AGENTE_ID",
    "AgenteReviews",
    "AnaliseReviews",
    "ConfiguracaoReviewsInvalida",
    "EnvelopeDoEvento",
    "ParametrosReviews",
    "PipelineReviews",
    "Preparacao",
    "ResumoExecucao",
    "VarreduraDePadroes",
    "casos_de_atraso",
    "termos_por_tipo",
]
