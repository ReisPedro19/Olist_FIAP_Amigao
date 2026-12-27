"""Reativação: dos resultados de S1 a S6 aos campos do Card ``reativacao_mensagem`` (tarefa 20.4;
Req 19.10, 19.16, 43.3, 43.8, 48.3, F1).

Este módulo é REGRA pura: não chama LLM, não abre DuckDB, não lê relógio e não registra log. Ele
traduz o que o pipeline calculou em dados neutros que o Montador de Card
(``olist.api.montador_card``) valida contra o Esquema_Card 1.1. A camada ``api`` não importa
``agentes``, então a ponte é este formato de dicionários, o mesmo do Mercado (``campos`` são os
argumentos de ``EntradaCard`` que não dependem da execução).

**Corpo** (``corpo_reativacao_mensagem.json``): ``segmento`` do S2, ``oferta`` do S4,
``mensagem`` do S5 e ``validacao`` do S6. Oferta indisponível vira ``status = indisponivel``,
sem mensagem nem validação (Req 43.8). Só mensagem aprovada pelo S6 vira Card ``sugerida``
(Req 19.16): o pipeline não chama esta função com a mensagem reprovada.

**Estado gravado.** Se ``reativacao_mensagem`` já tem a linha do Card (reinício do processo com o
Card fora do ``RepositorioCards``), o estado vem dela e, se houver ``texto_aprovado``, o texto
também. Com a oferta indisponível, o estado gravado não vale: o corpo indisponível não tem
mensagem para aprovar.

**Trilha (F1).** S1 a S6, sem ``saida``. S5 ``degradado`` só aceita os quatro motivos da lista
fechada do contrato: os motivos próprios do S5 (``variavel_ausente``,
``sem_espaco_para_complemento``, ``saida_fora_do_contrato``) viram ``cadeia_fallback_esgotada``,
como o Amigão e o Mercado fazem. S5 e S6 pulados levam ``oferta_indisponivel``.

**Decisões (Req 48.3).** Só de SQL e REGRA: ``elegibilidade`` (S1), ``cohort_minima`` (S2, contra
``limites.amostra_minima``), ``janela_reativacao`` e ``limite_mensal`` (S3, contra
``frequencia_mensal_max``) e as regras do S4 (``ResultadoOferta.decisoes``). O Grupo_Controle não
entra: o Card nunca existe para o controle, e citar o sorteio no Card do tratamento não ajuda o
seller (R-16).

**Confiança.** ``baixa`` quando a coorte da categoria está abaixo da amostra mínima
(``cohort_insuficiente``, Req 18.10) e ``media`` nos demais casos; ``n`` é o tamanho da coorte.
A Configuracao_Agente da Reativação não tem limiar de confiança alta, então ``alta`` não é usado
(premissa RAPI-P9 de ``docs/decisoes/reativacao-api.md``).

Privacidade: o cliente aparece só como ``cliente_pseudo``. O ``detalhe`` do S1 (``opt_out``,
``sem_linha_politica`` e outros) nunca entra no Card.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any, Final

from olist.agentes.reativacao.s1_elegibilidade import ResultadoElegibilidade
from olist.agentes.reativacao.s2_segmentacao import ResultadoSegmentacao
from olist.agentes.reativacao.s3_agendador import ResultadoAgendador, janela
from olist.agentes.reativacao.s4_oferta import ResultadoOferta
from olist.agentes.reativacao.s5_redator import LIMITE_CARACTERES, ResultadoMensagem
from olist.agentes.reativacao.s6_validador import ResultadoValidacaoMensagem

TIPO_CARD: Final = "reativacao_mensagem"
STATUS_SUGERIDA: Final = "sugerida"
STATUS_INDISPONIVEL: Final = "indisponivel"
TIPO_INDISPONIVEL: Final = "indisponivel"
#: Estados que a linha de ``reativacao_mensagem`` pode trazer de volta ao Card.
ESTADOS_GRAVADOS: Final = frozenset({"sugerida", "aprovada", "rejeitada", "contato_confirmado"})
#: Motivos que a Trilha_Pipeline aceita em etapa ``degradado`` (``resultado_etapa.json``).
_MOTIVOS_DE_DEGRADACAO: Final = frozenset(
    {
        "cadeia_fallback_esgotada",
        "tempo_total_excedido",
        "orcamento_llm_esgotado",
        "ia_desabilitada",
    }
)
_MOTIVO_PADRAO_DE_DEGRADACAO: Final = "cadeia_fallback_esgotada"
MOTIVO_OFERTA_INDISPONIVEL: Final = "oferta_indisponivel"
_ETAPAS_DA_ANALISE: Final = (
    ("S1", "elegibilidade", "regra"),
    ("S2", "segmentacao", "sql"),
    ("S3", "agendador", "regra"),
)
CONFIANCA_COORTE_INSUFICIENTE: Final = "baixa"
CONFIANCA_PADRAO: Final = "media"


def etapa(
    numero: str,
    subagente: str,
    tipo: str,
    duracao_ms: int,
    *,
    status: str = "ok",
    motivo: str | None = None,
) -> dict[str, Any]:
    """Um item da Trilha_Pipeline, sem ``saida`` (F1)."""
    return {
        "etapa": numero,
        "subagente": subagente,
        "tipo": tipo,
        "status": status,
        "duracao_ms": max(0, int(duracao_ms)),
        "motivo": motivo,
    }


def _etapa_s5(s5: ResultadoMensagem, duracao_ms: int) -> dict[str, Any]:
    if s5.status_etapa == "pulado":
        return etapa(
            "S5", "redator_mensagem", "ia", duracao_ms, status="pulado",
            motivo=MOTIVO_OFERTA_INDISPONIVEL,
        )  # fmt: skip
    if s5.status_etapa == "degradado":
        motivo = s5.motivo if s5.motivo in _MOTIVOS_DE_DEGRADACAO else _MOTIVO_PADRAO_DE_DEGRADACAO
        return etapa("S5", "redator_mensagem", "ia", duracao_ms, status="degradado", motivo=motivo)
    return etapa("S5", "redator_mensagem", "ia", duracao_ms)


def _etapa_s6(validacao: ResultadoValidacaoMensagem | None, duracao_ms: int) -> dict[str, Any]:
    if validacao is None:
        return etapa(
            "S6", "validador_mensagem", "regra", duracao_ms, status="pulado",
            motivo=MOTIVO_OFERTA_INDISPONIVEL,
        )  # fmt: skip
    return etapa("S6", "validador_mensagem", "regra", duracao_ms)


def decisoes(
    s1: ResultadoElegibilidade,
    s2: ResultadoSegmentacao,
    s3: ResultadoAgendador,
    oferta: ResultadoOferta,
    *,
    amostra_minima: int,
    frequencia_mensal_max: int,
) -> list[dict[str, Any]]:
    """Itens ``{regra, valor, limiar, resultado}`` de S1 a S4, na ordem do pipeline (Req 48.3)."""
    inicio_k = janela(s3.k, s2.inicio_dias, s2.fim_dias)[0]
    return [
        {
            "regra": "elegibilidade",
            "valor": None,
            "limiar": None,
            "resultado": "elegivel" if s1.elegivel else str(s1.motivo_exclusao),
        },
        {
            "regra": "cohort_minima",
            "valor": s2.n_coorte,
            "limiar": amostra_minima,
            "resultado": "cohort_insuficiente" if s2.cohort_insuficiente else "cohort_suficiente",
        },
        {
            "regra": "janela_reativacao",
            "valor": s2.recencia_dias,
            "limiar": inicio_k,
            "resultado": s3.estado,
        },
        {
            "regra": "limite_mensal",
            "valor": s3.enviadas_no_mes,
            "limiar": frequencia_mensal_max,
            "resultado": "ja_enviado_no_mes"
            if s3.motivo == "ja_enviado_no_mes"
            else "abaixo_do_limite",
        },
        *oferta.decisoes(),
    ]


def _segmento(s2: ResultadoSegmentacao) -> dict[str, Any]:
    return {
        "cluster_rfm": s2.cluster_rfm,
        "categoria_principal": s2.categoria_principal,
        "score_propensao": s2.score_propensao,
        "janela": {"inicio_dias": s2.inicio_dias, "fim_dias": s2.fim_dias},
    }


def corpo_do_card(
    *,
    mensagem_id: str,
    s2: ResultadoSegmentacao,
    oferta: ResultadoOferta,
    s5: ResultadoMensagem,
    validacao: ResultadoValidacaoMensagem | None,
    estado_gravado: str | None = None,
    texto_gravado: str | None = None,
) -> dict[str, Any]:
    """Corpo do Card. ``validacao`` é ``None`` só com a oferta indisponível."""
    corpo: dict[str, Any] = {
        "mensagem_id": mensagem_id,
        "cliente_pseudo": s2.cliente_pseudo,
        "status": STATUS_INDISPONIVEL,
        "segmento": _segmento(s2),
        "oferta": oferta.como_dict(),
    }
    if oferta.tipo == TIPO_INDISPONIVEL or validacao is None or s5.mensagem is None:
        return corpo
    texto = texto_gravado if texto_gravado else s5.mensagem
    corpo["status"] = estado_gravado if estado_gravado in ESTADOS_GRAVADOS else STATUS_SUGERIDA
    corpo["mensagem"] = {
        "versao": 1,
        "texto": texto,
        "caracteres": len(texto),
        "limite": LIMITE_CARACTERES,
    }
    corpo["validacao"] = validacao.validacao_do_card()
    return corpo


def campos_do_card(
    *,
    card_id: str,
    mensagem_id: str,
    data_referencia: date,
    s1: ResultadoElegibilidade,
    s2: ResultadoSegmentacao,
    s3: ResultadoAgendador,
    oferta: ResultadoOferta,
    s5: ResultadoMensagem,
    validacao: ResultadoValidacaoMensagem | None,
    duracoes_ms: Mapping[str, int],
    amostra_minima: int,
    frequencia_mensal_max: int,
    estado_gravado: str | None = None,
    texto_gravado: str | None = None,
) -> dict[str, Any]:
    """Item no formato do Mercado: ``card_id``, ``data_referencia`` e ``campos`` (argumentos de
    ``EntradaCard`` que não dependem da execução)."""
    etapas = [
        *(etapa(n, s, t, duracoes_ms.get(n, 0)) for n, s, t in _ETAPAS_DA_ANALISE),
        etapa("S4", "oferta", "sql", duracoes_ms.get("S4", 0)),
        _etapa_s5(s5, duracoes_ms.get("S5", 0)),
        _etapa_s6(validacao, duracoes_ms.get("S6", 0)),
    ]
    corpo = corpo_do_card(
        mensagem_id=mensagem_id,
        s2=s2,
        oferta=oferta,
        s5=s5,
        validacao=validacao,
        estado_gravado=estado_gravado,
        texto_gravado=texto_gravado,
    )
    com_mensagem = "mensagem" in corpo
    return {
        "card_id": card_id,
        "data_referencia": data_referencia.isoformat(),
        "campos": {
            "confianca": CONFIANCA_COORTE_INSUFICIENTE
            if s2.cohort_insuficiente
            else CONFIANCA_PADRAO,
            "n": s2.n_coorte,
            "dados_insuficientes": s2.cohort_insuficiente,
            "usa_llm": com_mensagem and s5.status_etapa == "ok" and not s5.texto_padrao,
            "perfil_usado": s5.perfil_usado if com_mensagem else None,
            "fallback": com_mensagem and s5.fallback,
            "texto_padrao": com_mensagem and s5.texto_padrao,
            "corpo": corpo,
            "etapas": etapas,
            "decisoes": decisoes(
                s1,
                s2,
                s3,
                oferta,
                amostra_minima=amostra_minima,
                frequencia_mensal_max=frequencia_mensal_max,
            ),
        },
    }


__all__ = [
    "ESTADOS_GRAVADOS",
    "TIPO_CARD",
    "campos_do_card",
    "corpo_do_card",
    "decisoes",
    "etapa",
]
