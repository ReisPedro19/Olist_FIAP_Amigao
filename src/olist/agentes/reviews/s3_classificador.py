"""Reviews + Alertas S3 Classificador: Subagente_IA que só classifica (Req 12.1 a 12.9, 11.12).

Contrato de saída: ``contratos/subagentes/reviews_alertas_s3_classificador.json`` (a
``$defs/classificacao`` de ``comum.json`` com ``origem = ia``). Prompt versionado em
``prompts/classificador/v1.md`` (``prompt_id`` e ``prompt_versao`` seguem na requisição ao
Gateway_LLM). Sem rede, sem data atual e sem PII em log, exceção ou doc.

**Fluxo ``dado_sensivel`` (Req 11.12, 35.5).** Toda chamada com texto de avaliação leva
``contem_texto_de_cliente=True``. O Gateway só segue se a configuração for ``dado_sensivel`` e usa
só Perfil_Local ou Modo_Simulado. Sem Perfil_Local na cadeia, o Gateway não chama provedor externo e
devolve ``sem_perfil_local``: o S3 não tem Texto_Padrao e degrada de forma explícita (abaixo).

**Texto do cliente (Req 11.9, 47.2).** A entrada é o ``ResultadoEnriquecimento`` do S2, que já traz
o texto mascarado. Por defesa em profundidade o S3 passa o texto outra vez pelo ``mascarar_texto``
(idempotente) antes de enviá-lo. O texto vai ao Gateway em ``textos_terceiros``, que o delimita como
dado e nunca como instrução. O contexto estruturado leva só a nota da avaliação (inteiro de 1 a 5),
quando existe. O ``cliente_pseudo`` e demais identificadores não entram no contexto. A exceção é o
``order_id``: ele é preservado na máscara (``preservar``) e segue ao modelo se o próprio cliente o
escrever no texto. O ADR-007 admite o ``order_id`` e o fluxo é ``dado_sensivel`` (só Perfil_Local).

**Observação sem texto literal (LGPD).** O prompt manda resumir. A REGRA também reprova a
``observacao_curta`` que repete ``MIN_PALAVRAS_ECO`` palavras seguidas do texto do cliente
(``MOTIVO_OBSERVACAO_ECO``): a etapa degrada, como em qualquer saída reprovada.

**O que o modelo escreve.** ``motivo``, ``sentimento``, ``severidade``, ``confianca_clf``,
``contraditorio``, ``tom_agressivo`` e ``observacao_curta``. O ``origem = ia`` é da REGRA. O modelo
produz um único número, ``confianca_clf``. O esquema enviado não tem ``escalonamento``, resposta nem
promessa (Req 12.8), e uma lista de conteúdos proibidos barra observação que escala, encaminha ou
promete (``CONTEUDOS_PROIBIDOS_S3``).

**Regras sobre a saída do modelo (REGRA, Req 12.5, 12.7).**

* Comentário vazio (Req 12.6): a REGRA responde sem chamar o modelo, com motivo ``outros``,
  ``confianca_clf`` 0,2 e severidade ``baixa``. Premissa: o critério 12.6 e a Property 19 dão esse
  resultado como final, então a elevação de 12.5 não se aplica a ele. ``origem`` é ``ia`` porque o
  contrato do S3 só admite esse valor.
* Reclamação anterior (Req 12.5): ``tem_reclamacao_anterior`` do S2 com severidade ``baixa`` vira
  ``media``, sem mexer no motivo. ``severidade_elevada`` registra a elevação para a trilha.
* Texto contraditório (Req 12.7): ``confianca_clf`` fica abaixo de 0,6 (teto ``0,59``) e a nota do
  contexto entra na ``observacao_curta``.

**Modo proativo (R-05).** Sem texto de cliente, o S3 não roda: a etapa fica ``pulado`` com motivo e
a classificação vem da REGRA, a partir da ``severidade_provisoria`` do S1 (motivo ``atraso``,
sentimento ``neutro``, ``confianca_clf`` 1,0, ``origem = regra_proativa``). O contrato do S3 admite
só ``ia``, então esta classificação segue o esquema ``comum.json#/$defs/classificacao``. Nota: o
design escreve ``origem = "regra"``, e o contrato (``regra_proativa``) prevalece.

**Degradação explícita (D-R1).** Quando o Gateway degrada (``sem_perfil_local``, IA desligada,
orçamento, falha da cadeia, saída reprovada), a classificação fica ausente (``None``), a etapa fica
``degradado`` com ``motivo_degradacao``, e o Decisor_Escalonamento trata a ausência como dúvida
(Req 13.9). O S3 nunca inventa uma classificação para cobrir a falha.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, Final, Literal

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from olist.agentes.comum.mascarador_pii import mascarar_texto
from olist.agentes.reviews.s2_enriquecimento import ResultadoEnriquecimento
from olist.llm.gateway import ConfigLLM, ConteudoProibido, GatewayLLM, RequisicaoLLM

_RAIZ_REPO: Final = Path(__file__).resolve().parents[4]
CONTRATO_S3: Final = (
    _RAIZ_REPO / "contratos" / "subagentes" / "reviews_alertas_s3_classificador.json"
)
CONTRATO_COMUM: Final = _RAIZ_REPO / "contratos" / "comum.json"
PASTA_PROMPTS: Final = _RAIZ_REPO / "prompts" / "classificador"

AGENTE_ID: Final = "reviews_alertas"
SUBAGENTE_ID: Final = "classificador"
TAREFA: Final = "classificar"
PROMPT_ID: Final = "classificador"
PROMPT_VERSAO: Final = 1

ORIGEM_IA: Final = "ia"
ORIGEM_REGRA_PROATIVA: Final = "regra_proativa"
MOTIVO_OUTROS: Final = "outros"
SEVERIDADE_BAIXA: Final = "baixa"
SEVERIDADE_MEDIA: Final = "media"
SEVERIDADES: Final = ("baixa", "media", "alta")

#: Req 12.6.
CONFIANCA_COMENTARIO_VAZIO: Final = 0.2
#: Req 12.7: limiar da dúvida (D-R1, `roteamento.limiar_duvida_confianca`).
LIMIAR_CONTRADITORIO: Final = 0.6
#: Req 12.7: teto de ``confianca_clf`` quando o texto é contraditório.
TETO_CONTRADITORIO: Final = 0.59

STATUS_OK: Final = "ok"
STATUS_PULADO: Final = "pulado"
STATUS_DEGRADADO: Final = "degradado"
#: Motivo obrigatório da etapa ``pulado`` (design: toda etapa pulada tem motivo).
MOTIVO_PULADO_PROATIVO: Final = "modo_proativo_sem_texto_do_cliente"
MOTIVO_COMENTARIO_VAZIO: Final = "comentario_vazio"
MOTIVO_OBSERVACAO_ECO: Final = "observacao_repete_texto_cliente"
#: Palavras seguidas em comum entre observação e texto do cliente que contam como cópia literal.
MIN_PALAVRAS_ECO: Final = 6

#: Limite do campo (Req 12.4: uma frase).
MAX_FRASES_OBSERVACAO: Final = 1
MAX_CARACTERES_OBSERVACAO: Final = 200
NOME_CAMPO_TEXTO: Final = "avaliacao_cliente"

Modo = Literal["reativo", "proativo"]


class ErroClassificador(ValueError):
    """Entrada inconsistente do S3. A mensagem nunca traz texto de cliente."""


# ----------------------------------------------------------------------------------------------
# Prompt e esquema
# ----------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class PromptVersionado:
    id: str
    versao: int
    texto: str


def ler_prompt(caminho: Path) -> PromptVersionado:
    """Lê um prompt em markdown com cabeçalho ``id`` e ``versao`` entre linhas ``---``."""
    bruto = caminho.read_text(encoding="utf-8").replace("\r\n", "\n")
    partes = bruto.split("---\n", 2)
    if len(partes) != 3 or partes[0] != "":
        raise ValueError(f"prompt sem cabeçalho: {caminho.name}")
    meta = dict(linha.split(":", 1) for linha in partes[1].strip().splitlines() if ":" in linha)
    return PromptVersionado(
        id=meta["id"].strip(), versao=int(meta["versao"]), texto=partes[2].strip()
    )


@lru_cache(maxsize=1)
def prompt_do_s3() -> PromptVersionado:
    """Prompt ``v{PROMPT_VERSAO}``. O arquivo e as constantes precisam concordar."""
    prompt = ler_prompt(PASTA_PROMPTS / f"v{PROMPT_VERSAO}.md")
    if (prompt.id, prompt.versao) != (PROMPT_ID, PROMPT_VERSAO):
        raise ValueError("prompt do S3 não bate com PROMPT_ID e PROMPT_VERSAO")
    return prompt


@lru_cache(maxsize=1)
def esquema_do_contrato() -> Mapping[str, Any]:
    """Esquema do contrato do S3 (``allOf`` sobre ``comum.json`` com ``origem = ia``)."""
    contrato: Mapping[str, Any] = json.loads(CONTRATO_S3.read_text(encoding="utf-8"))
    return contrato


@lru_cache(maxsize=1)
def _comum() -> Mapping[str, Any]:
    comum: Mapping[str, Any] = json.loads(CONTRATO_COMUM.read_text(encoding="utf-8"))
    return comum


def _classificacao_comum() -> Mapping[str, Any]:
    definicao: Mapping[str, Any] = _comum()["$defs"]["classificacao"]
    return definicao


@lru_cache(maxsize=1)
def esquema_do_modelo() -> Mapping[str, Any]:
    """Esquema que o modelo preenche: a ``classificacao`` sem ``origem`` (que é da REGRA).

    Fica sem o ``allOf`` da origem proativa, que não se aplica ao S3. Os campos, os domínios e o
    ``additionalProperties`` falso vêm de ``comum.json``, a fonte única do vocabulário.
    """
    definicao = _classificacao_comum()
    propriedades = {k: v for k, v in definicao["properties"].items() if k != "origem"}
    propriedades["observacao_curta"] = {
        **propriedades["observacao_curta"],
        "minLength": 1,
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": propriedades,
        "required": [k for k in definicao["required"] if k != "origem"],
        "additionalProperties": False,
    }


def _registro() -> Registry[Any]:
    """``comum.json`` registrado pelo ``$id`` e pelo caminho relativo que o contrato usa."""
    recurso = Resource.from_contents(dict(_comum()))
    return Registry().with_resources([("../comum.json", recurso), (str(_comum()["$id"]), recurso)])


@lru_cache(maxsize=1)
def _validador_contrato() -> Draft202012Validator:
    return Draft202012Validator(dict(esquema_do_contrato()), registry=_registro())


def validar_no_contrato(classificacao: Mapping[str, Any]) -> bool:
    """A saída do S3 valida contra o contrato (``origem = ia``)."""
    return _validador_contrato().is_valid(dict(classificacao))


@lru_cache(maxsize=1)
def _validador_comum() -> Draft202012Validator:
    esquema = {"$ref": f"{_comum()['$id']}#/$defs/classificacao"}
    return Draft202012Validator(esquema, registry=_registro())


def validar_classificacao_comum(classificacao: Mapping[str, Any]) -> bool:
    """A classificação valida contra ``comum.json#/$defs/classificacao`` (S3 e regra proativa)."""
    return _validador_comum().is_valid(dict(classificacao))


#: Conteúdos que o S3 não escreve (Req 12.8). Padrões sobre texto normalizado (sem acento,
#: minúsculas). O S3 só classifica: decidir escalonamento, redigir resposta e prometer ação ao
#: cliente são de outras etapas.
CONTEUDOS_PROIBIDOS_S3: Final[tuple[ConteudoProibido, ...]] = (
    ConteudoProibido(
        "decisao_de_escalonamento",
        r"\bescal\w+|\bencaminh\w+|\bacion\w+\s+(?:o\s+|a\s+)?(?:juridico|atendimento|gerente)\b"
        r"|\bprioridade\s+(?:maxima|alta)\b",
    ),
    ConteudoProibido(
        "promessa_de_acao",
        r"\b(?:prometo|prometemos|garantimos|garanto|resolveremos|resolverei|vamos|iremos)\b"
        r"|\bcontaremos\b|\bentraremos em contato\b",
    ),
    ConteudoProibido(
        "resposta_ao_cliente",
        r"\bprezado\w*|\bolá\b|\bola\b|\bobrigad\w+|\bpedimos desculpas\b|\bsentimos muito\b"
        r"|\bresposta sugerida\b",
    ),
)


def config_do_s3(config: ConfigLLM) -> ConfigLLM:
    """Configuração do Gateway com os guardrails do S3 sobre os da configuração do agente.

    Limita a ``observacao_curta`` a uma frase e a 200 caracteres (Req 12.4), libera o único número
    que o modelo produz (``confianca_clf``) e acrescenta os conteúdos proibidos do S3 (Req 12.8).
    Preserva termos proibidos, emojis e PII da configuração do agente.
    """
    base = config.guardrails
    guardrails = replace(
        base,
        max_frases_por_campo={
            **base.max_frases_por_campo,
            "observacao_curta": MAX_FRASES_OBSERVACAO,
        },
        max_caracteres_por_campo={
            **base.max_caracteres_por_campo,
            "observacao_curta": MAX_CARACTERES_OBSERVACAO,
        },
        campos_numericos_livres=(*base.campos_numericos_livres, "confianca_clf"),
        conteudos_proibidos=(*base.conteudos_proibidos, *CONTEUDOS_PROIBIDOS_S3),
    )
    return replace(config, guardrails=guardrails)


# ----------------------------------------------------------------------------------------------
# Resultado
# ----------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class ResultadoClassificacao:
    """Saída do S3 e o estado da etapa na Trilha_Pipeline.

    ``classificacao`` é ``None`` quando o Gateway degradou: o Decisor_Escalonamento trata a
    ausência como dúvida (D-R1). ``status_etapa`` é ``ok``, ``pulado`` (modo proativo, com
    ``motivo``) ou ``degradado`` (com ``motivo``).
    """

    classificacao: Mapping[str, Any] | None
    status_etapa: str
    motivo: str | None = None
    #: A severidade subiu de ``baixa`` para ``media`` por reclamação anterior (Req 12.5).
    severidade_elevada: bool = False
    #: A saída veio da REGRA, sem chamar o modelo (comentário vazio ou modo proativo).
    sem_chamada_ia: bool = False
    perfil_usado: str | None = None
    fallback: bool = False
    #: Eventos do Gateway (fallback, degradação, chamada) para a Trilha_Pipeline e o log.
    eventos: tuple[Any, ...] = field(default=(), repr=False)

    @property
    def ausente(self) -> bool:
        return self.classificacao is None

    def como_dict(self) -> dict[str, Any] | None:
        """Classificação no formato do contrato, ou ``None`` quando ausente."""
        return None if self.classificacao is None else dict(self.classificacao)


# ----------------------------------------------------------------------------------------------
# Regras
# ----------------------------------------------------------------------------------------------
def classificacao_proativa(severidade_provisoria: str) -> dict[str, Any]:
    """Classificação por regra do modo proativo (R-05), sem texto de cliente."""
    if severidade_provisoria not in SEVERIDADES:
        raise ErroClassificador("severidade_provisoria fora do vocabulário")
    return {
        "motivo": "atraso",
        "sentimento": "neutro",
        "severidade": severidade_provisoria,
        "confianca_clf": 1,
        "contraditorio": False,
        "tom_agressivo": False,
        "observacao_curta": "",
        "origem": ORIGEM_REGRA_PROATIVA,
    }


def classificacao_comentario_vazio() -> dict[str, Any]:
    """Req 12.6: motivo ``outros``, ``confianca_clf`` 0,2 e severidade ``baixa``."""
    return {
        "motivo": MOTIVO_OUTROS,
        "sentimento": "neutro",
        "severidade": SEVERIDADE_BAIXA,
        "confianca_clf": CONFIANCA_COMENTARIO_VAZIO,
        "contraditorio": False,
        "tom_agressivo": False,
        "observacao_curta": "Comentário vazio.",
        "origem": ORIGEM_IA,
    }


def elevar_severidade(severidade: str, tem_reclamacao_anterior: bool) -> str:
    """Req 12.5: ``baixa`` com reclamação anterior vira ``media``. Outros valores não mudam."""
    if tem_reclamacao_anterior and severidade == SEVERIDADE_BAIXA:
        return SEVERIDADE_MEDIA
    return severidade


def _com_nota(observacao: str, nota: int) -> str:
    """Registra a nota na observação, em uma frase, se o modelo ainda não a citou.

    O guardrail do Gateway já rodou, então o resultado respeita o limite de
    ``MAX_CARACTERES_OBSERVACAO``: se preciso, a base é cortada em fronteira de palavra.
    """
    if str(nota) in observacao:
        return observacao
    base = observacao.strip().rstrip(".!?;: ")
    if not base:
        return f"Texto contraditório (nota {nota})."
    sufixo = f" (nota {nota})."
    limite = MAX_CARACTERES_OBSERVACAO - len(sufixo)
    if len(base) > limite:
        base = base[:limite].rsplit(" ", 1)[0].rstrip(".!?;:, ")
    return f"{base}{sufixo}"


def _palavras(texto: str) -> list[str]:
    sem_acento = unicodedata.normalize("NFD", texto.casefold())
    sem_acento = "".join(c for c in sem_acento if not unicodedata.combining(c))
    return re.findall(r"\w+", sem_acento)


def repete_texto_do_cliente(observacao: str, texto: str) -> bool:
    """A observação contém ``MIN_PALAVRAS_ECO`` palavras seguidas do texto do cliente (LGPD)."""
    n = MIN_PALAVRAS_ECO
    obs = _palavras(observacao)
    if len(obs) < n:
        return False
    original = _palavras(texto)
    trechos = {tuple(original[i : i + n]) for i in range(len(original) - n + 1)}
    return any(tuple(obs[i : i + n]) in trechos for i in range(len(obs) - n + 1))


def aplicar_regras(
    saida: Mapping[str, Any], *, tem_reclamacao_anterior: bool, nota: int | None
) -> tuple[dict[str, Any], bool]:
    """Regras 12.5 e 12.7 sobre a saída aceita do modelo. Devolve a classificação e se elevou."""
    final = dict(saida)
    severidade = elevar_severidade(str(final["severidade"]), tem_reclamacao_anterior)
    elevou = severidade != final["severidade"]
    final["severidade"] = severidade
    if final["contraditorio"]:
        # Req 12.7: abaixo de 0,6, com a nota na observação.
        if float(final["confianca_clf"]) >= LIMIAR_CONTRADITORIO:
            final["confianca_clf"] = TETO_CONTRADITORIO
        if nota is not None:
            final["observacao_curta"] = _com_nota(str(final["observacao_curta"]), nota)
    final["origem"] = ORIGEM_IA
    return final, elevou


# ----------------------------------------------------------------------------------------------
# Execução
# ----------------------------------------------------------------------------------------------
def _validar_nota(nota: int | None) -> None:
    if nota is None:
        return
    if isinstance(nota, bool) or not isinstance(nota, int) or not 1 <= nota <= 5:
        raise ErroClassificador("nota fora de 1 a 5")


def _texto_sem_identificadores(enriquecimento: ResultadoEnriquecimento) -> str:
    """Texto do S2 mascarado outra vez (idempotente): nada de cliente segue sem passar por aqui."""
    return mascarar_texto(
        enriquecimento.texto,
        preservar=[str(enriquecimento.pedido["order_id"])],
        pseudonimos=[enriquecimento.cliente_pseudo],
    )


def classificar(
    gateway: GatewayLLM,
    config: ConfigLLM,
    *,
    modo: Modo = "reativo",
    enriquecimento: ResultadoEnriquecimento | None = None,
    severidade_provisoria: str | None = None,
    nota: int | None = None,
    data_referencia: date,
    correlacao: str | None = None,
) -> ResultadoClassificacao:
    """Executa o S3 sobre a saída do S2 (reativo) ou pula a etapa (proativo, R-05).

    ``nota`` é o ``review_score`` da avaliação (1 a 5), usado só no contexto e na observação de um
    texto contraditório. Nunca levanta por falha do LLM: qualquer degradação do Gateway vira
    ``status_etapa = degradado`` com a classificação ausente.
    """
    _validar_nota(nota)
    if modo == "proativo":
        if severidade_provisoria is None:
            raise ErroClassificador("modo proativo exige severidade_provisoria")
        return ResultadoClassificacao(
            classificacao=classificacao_proativa(severidade_provisoria),
            status_etapa=STATUS_PULADO,
            motivo=MOTIVO_PULADO_PROATIVO,
            sem_chamada_ia=True,
        )
    if modo != "reativo":
        raise ErroClassificador("modo desconhecido")
    if enriquecimento is None:
        raise ErroClassificador("modo reativo exige a saída do S2")

    texto = _texto_sem_identificadores(enriquecimento)
    if not texto.strip():
        # Premissa (decisão do usuário pendente): Req 12.6 e 12.5 conflitam quando o comentário é
        # vazio e há reclamação anterior. Vale 12.6 como final (``baixa``, sem elevar); a
        # Property 19 dá esse resultado. Não mudar a regra sem a decisão do usuário.
        # Req 12.6: sem texto, a REGRA responde e o modelo não é chamado.
        return ResultadoClassificacao(
            classificacao=classificacao_comentario_vazio(),
            status_etapa=STATUS_OK,
            motivo=MOTIVO_COMENTARIO_VAZIO,
            sem_chamada_ia=True,
        )

    prompt = prompt_do_s3()
    contexto: dict[str, Any] = {} if nota is None else {"nota": nota}
    requisicao = RequisicaoLLM(
        agente_id=AGENTE_ID,
        subagente_id=SUBAGENTE_ID,
        tarefa=TAREFA,
        contexto=contexto,
        data_referencia=data_referencia,
        esquema_saida=esquema_do_modelo(),
        textos_terceiros={NOME_CAMPO_TEXTO: texto},
        campos_numericos_livres=("confianca_clf",),
        correlacao=correlacao,
        contem_texto_de_cliente=True,
        prompt_id=prompt.id,
        prompt_versao=prompt.versao,
        instrucoes=prompt.texto,
    )
    resposta = gateway.completar(requisicao, config_do_s3(config))
    if resposta.degradado:
        return ResultadoClassificacao(
            classificacao=None,
            status_etapa=STATUS_DEGRADADO,
            motivo=resposta.motivo_degradacao,
            eventos=resposta.eventos,
        )
    if repete_texto_do_cliente(str(resposta.saida.get("observacao_curta", "")), texto):
        return ResultadoClassificacao(
            classificacao=None,
            status_etapa=STATUS_DEGRADADO,
            motivo=MOTIVO_OBSERVACAO_ECO,
            eventos=resposta.eventos,
        )
    final, elevou = aplicar_regras(
        resposta.saida,
        tem_reclamacao_anterior=enriquecimento.tem_reclamacao_anterior,
        nota=nota,
    )
    return ResultadoClassificacao(
        classificacao=final,
        status_etapa=STATUS_OK,
        severidade_elevada=elevou,
        perfil_usado=resposta.perfil_usado,
        fallback=resposta.fallback,
        eventos=resposta.eventos,
    )
