"""Reviews + Alertas S6 Redator_Review: Subagente_IA que redige o rascunho (Req 14.1 a 14.6, 11.12).

Contrato de saída: ``contratos/subagentes/reviews_alertas_s6_redator_review.json`` (``resumo``,
``resposta`` e ``tom``). Prompt versionado em ``prompts/redator_review/v1.md``. O S7 (tarefa 16.3)
valida esta saída: o S6 não faz o papel dele e nunca envia nada (Req 14.6). Sem rede, sem data
atual e sem PII em log, exceção ou doc.

**Só caso não escalado (Req 14.1).** Com ``escalar = True`` o S6 não roda: a etapa fica ``pulado``
com motivo ``caso_escalado`` e o Card omite o rascunho (Req 41.8).

**Fluxo ``dado_sensivel`` (Req 11.12, 35.5).** A chamada leva ``contem_texto_de_cliente=True``.
O Gateway só segue se a configuração for ``dado_sensivel`` e usa só Perfil_Local ou Modo_Simulado.
Sem Perfil_Local na cadeia, o Gateway não chama provedor externo e a etapa degrada com
``sem_perfil_local``.

**Texto do cliente (Req 11.9, 47.2).** O texto do S2 passa outra vez pelo ``mascarar_texto``
(idempotente) e segue ao Gateway em ``textos_terceiros``, que o delimita como dado e nunca como
instrução. O contexto estruturado leva canal, tom, classificação, nota e o template, sem
``cliente_pseudo`` e sem ``order_id``.

**Template aprovado (Req 14.5).** O modelo não escreve a resposta inteira. A REGRA escolhe um
template de ``sinteticos_template`` do canal, preenche as variáveis com valores do pedido
(``numero_pedido`` e ``data_prevista``) e monta ``resposta = template preenchido + complemento``.
O modelo escreve só o ``resumo`` e o ``complemento``, que continua o template com as frases que
sobram até o limite de 4 (Req 14.1). Nenhuma variável sem valor é inventada: sem valor, a etapa
degrada. Premissa: não existe campo de "tipo" no template. Os templates de agradecimento são os
de ``id`` que contém ``elogio``. O comentário positivo usa um deles, do canal ou, na falta, de
outro canal (Req 14.3).

**Tom por canal (Req 14.2, D18).** A tabela vem da configuração
(``redator_review.tom_por_canal`` em ``config/agentes/reviews_alertas.yaml``, decisão D18) e entra
por argumento: o código não guarda constante de produção. O tom vem da REGRA, não do modelo.
Comentário positivo usa ``neutro``, qualquer que seja o canal (Req 14.3).

**Rascunho versionado (Req 2.7).** A saída aceita recebe ``rascunho_id`` e versão do Gateway. Com
``rascunho_id`` na chamada, a saída é a versão seguinte do mesmo rascunho (``gerar_rascunho``,
R-19).

**Degradação explícita.** Quando o Gateway degrada (``sem_perfil_local``, IA desligada, orçamento,
falha da cadeia, saída reprovada) ou a REGRA reprova a saída, não há rascunho: ``status_etapa``
fica ``degradado`` com ``motivo_degradacao`` e ``texto_padrao`` traz o Texto_Padrao da
configuração (Req 33.8). O S6 nunca inventa um rascunho para cobrir a falha.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

from jsonschema import Draft202012Validator

from olist.agentes.comum.mascarador_pii import mascarar_texto
from olist.agentes.comum.templates import CANAIS_TEMPLATE, TemplateAprovado, eh_de_reativacao
from olist.agentes.reviews.s2_enriquecimento import ResultadoEnriquecimento
from olist.agentes.reviews.s3_classificador import (
    PromptVersionado,
    ler_prompt,
    repete_texto_do_cliente,
)
from olist.agentes.reviews.s5_decisor_escalonamento import ResultadoEscalonamento
from olist.llm.gateway import (
    ConfigLLM,
    ConteudoProibido,
    GatewayLLM,
    RequisicaoLLM,
    contar_frases,
)

_RAIZ_REPO: Final = Path(__file__).resolve().parents[4]
CONTRATO_S6: Final = (
    _RAIZ_REPO / "contratos" / "subagentes" / "reviews_alertas_s6_redator_review.json"
)
PASTA_PROMPTS: Final = _RAIZ_REPO / "prompts" / "redator_review"

AGENTE_ID: Final = "reviews_alertas"
SUBAGENTE_ID: Final = "redator_review"
TAREFA: Final = "redigir"
PROMPT_ID: Final = "redator_review"
PROMPT_VERSAO: Final = 1

#: Req 14.1.
MAX_FRASES_RESUMO: Final = 2
MAX_FRASES_RESPOSTA: Final = 4
#: Tamanho do rascunho no Painel; limita o consumo de tokens do modelo.
MAX_CARACTERES_RESUMO: Final = 300
MAX_CARACTERES_COMPLEMENTO: Final = 400

TOM_EMPATICO: Final = "empatico"
TOM_NEUTRO: Final = "neutro"
TOM_FORMAL: Final = "formal"
SENTIMENTO_POSITIVO: Final = "positivo"
#: Marca, no ``id`` do template, os de agradecimento (premissa: o template não tem campo de tipo).
MARCA_ELOGIO: Final = "elogio"
#: Canal do comentário público: o texto não mostra o ``order_id`` (issue #307).
CANAL_COMENTARIO_PUBLICO: Final = "comentario_publico"

STATUS_OK: Final = "ok"
STATUS_PULADO: Final = "pulado"
STATUS_DEGRADADO: Final = "degradado"
MOTIVO_CASO_ESCALADO: Final = "caso_escalado"
MOTIVO_SEM_TEMPLATE: Final = "sem_template_aprovado"
MOTIVO_VARIAVEL_SEM_VALOR: Final = "variavel_do_template_sem_valor"
MOTIVO_TEMPLATE_GRANDE: Final = "template_excede_limite_de_frases"
MOTIVO_TEXTO_DO_CLIENTE: Final = "rascunho_repete_texto_cliente"
MOTIVO_RESPOSTA_LONGA: Final = "resposta_excede_limite_de_frases"
MOTIVO_FORA_DO_CONTRATO: Final = "saida_fora_do_contrato"

NOME_CAMPO_TEXTO: Final = "avaliacao_cliente"


class ErroRedator(ValueError):
    """Entrada inconsistente do S6. A mensagem nunca traz texto de cliente."""


# ----------------------------------------------------------------------------------------------
# Prompt, esquemas e contrato
# ----------------------------------------------------------------------------------------------


@lru_cache(maxsize=1)
def prompt_do_s6() -> PromptVersionado:
    """Prompt ``v{PROMPT_VERSAO}``. O arquivo e as constantes precisam concordar."""
    prompt = ler_prompt(PASTA_PROMPTS / f"v{PROMPT_VERSAO}.md")
    if (prompt.id, prompt.versao) != (PROMPT_ID, PROMPT_VERSAO):
        raise ValueError("prompt do S6 não bate com PROMPT_ID e PROMPT_VERSAO")
    return prompt


@lru_cache(maxsize=1)
def esquema_do_contrato() -> Mapping[str, Any]:
    """Esquema de saída do S6: ``resumo``, ``resposta`` e ``tom`` (o que o S7 valida)."""
    contrato: Mapping[str, Any] = json.loads(CONTRATO_S6.read_text(encoding="utf-8"))
    return contrato


@lru_cache(maxsize=1)
def _validador_contrato() -> Draft202012Validator:
    return Draft202012Validator(dict(esquema_do_contrato()))


def validar_no_contrato(rascunho: Mapping[str, Any]) -> bool:
    """A saída do S6 valida contra o contrato (``resumo``, ``resposta`` e ``tom``)."""
    return _validador_contrato().is_valid(dict(rascunho))


def esquema_do_modelo(max_frases_complemento: int) -> Mapping[str, Any]:
    """Esquema que o modelo preenche: ``resumo`` e ``complemento``.

    A ``resposta`` e o ``tom`` são da REGRA. Sem espaço para complemento, o campo só admite
    texto vazio.
    """
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": {
            "resumo": {"type": "string", "minLength": 1, "maxLength": MAX_CARACTERES_RESUMO},
            "complemento": {
                "type": "string",
                "maxLength": MAX_CARACTERES_COMPLEMENTO if max_frases_complemento > 0 else 0,
            },
        },
        "required": ["resumo", "complemento"],
        "additionalProperties": False,
    }


_NUMEROS_POR_EXTENSO = (
    r"(?:um|uma|dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez|onze|doze|treze|quatorze"
    r"|quinze|vinte|trinta)"
)
_VENDEDOR = r"(?:vendedor\w*|seller\w*|loja\w*|lojista\w*)"
_DIA_DA_SEMANA = r"(?:segunda|terca|quarta|quinta|sexta|sabado|domingo)"
_DINHEIRO = r"(?:dinheiro|valor|quantia|pagamento|montante)"
_VOLTA = r"(?:volta|de volta|retorna|devolvido|estornado)"

#: Conteúdos que o S6 não escreve (Req 14.4 e o glossário). Padrões sobre texto normalizado (sem
#: acento, minúsculas). Sem ``negavel``: nem a negação de uma promessa entra num rascunho ao
#: cliente.
#:
#: ``promessa_de_compensacao`` (desconto, cupom, crédito, indenização, compensação, reembolso
#: parcial) é premissa provisória do orquestrador: é mais restritiva que o Req 14.4, que lista só
#: reembolso, troca, prazo, decisão final e culpa. A decisão final é do usuário.
#:
#: ``exclamacao`` e ``caixa_alta`` vêm do glossário (sem "!" e sem texto em caixa alta). Não há
#: lista de siglas permitidas no glossário, então toda palavra de 3 letras ou mais em caixa alta
#: reprova.
CONTEUDOS_PROIBIDOS_S6: Final[tuple[ConteudoProibido, ...]] = (
    ConteudoProibido(
        "promessa_de_reembolso",
        # ``devolv\w+`` cobre devolver/devolve/devolvemos/devolveremos/devolvera/devolvido; o
        # ``\w+`` de reembols, estorn e ressarc cobre presente, futuro e "vamos <infinitivo>".
        r"\breembols\w+|\bestorn\w+|\bressarc\w+|\bdinheiro de volta\b"
        r"|\bdevolv\w+|\bdevolucao d[oa]\s+(?:valor|dinheiro)\b"
        # Dinheiro "volta/retorna/devolvido/estornado", até 4 palavras no meio, qualquer ordem.
        rf"|\b{_DINHEIRO}\b(?:\s+\w+){{0,4}}?\s+{_VOLTA}\b|\b{_VOLTA}\b(?:\s+\w+){{0,4}}?\s+{_DINHEIRO}\b",
    ),
    ConteudoProibido(
        "promessa_de_troca",
        r"\btroc\w+|\bsubstitu\w+|\breenvi\w+|\bdevolucao\b"
        r"|\b(?:enviaremos|mandaremos|enviamos|mandamos|vamos enviar|vamos mandar)\s+"
        r"(?:outro|outra|um novo|uma nova)\b"
        r"|\b(?:outro|novo)\s+produto\b|\b(?:nova|outra)\s+unidade\b",
    ),
    ConteudoProibido(
        "promessa_de_prazo",
        r"\bprazo\b|\bem breve\b|\bhoje mesmo\b|\bamanha\b|\bimediatamente\b|\bnos proximos dias\b"
        r"|\bate (?:o fim d\w+|a proxima)\b"
        rf"|\bate\s+(?:(?:o|a|este|esta|proxim[oa])\s+)*{_DIA_DA_SEMANA}\b"
        r"|\bdentro de\b|\bem ate\b|\bnas proximas\b"
        rf"|\b(?:\d+|{_NUMEROS_POR_EXTENSO})\s+(?:dias?|semanas?|horas?|meses|mes)\b"
        r"|\bsemana que vem\b|\bproxima semana\b|\bproximo mes\b|\bmes que vem\b"
        r"|\bdias uteis\b|\blogo mais\b|\bsem demora\b|\bainda hoje\b"
        r"|\b\d+\s*(?:h|hs|min|mins)\b"
        rf"|\bproxim[oa]\s+{_DIA_DA_SEMANA}\b",
    ),
    ConteudoProibido(
        "decisao_final",
        r"\bdecisao final\b|\bcaso (?:encerrado|resolvido|fechado)\b|\bautorizamos\b"
        r"|\baprovamos\b|\bnegamos\b|\bindeferi\w+|\bdeferi\w+|\bnao havera\b"
        r"|\bnao sera possivel\b|\bpedido (?:aprovado|negado|recusado)\b",
    ),
    ConteudoProibido(
        "atribuicao_de_culpa",
        r"\bculpa\b|\bculpad[oa]s?\b|\bseu erro\b|\bvoce (?:errou|deveria ter|nao leu)\b"
        r"|\bo erro foi\b"
        # Ordem invertida: "erro seu", "falha sua", "foi voce que". Só o pronome do cliente
        # (seu/sua), nunca "nosso/nossa".
        r"|\b(?:erro|falha|engano|descuido)\s+(?:foi\s+|e\s+)?(?:seu|sua)\b"
        r"|\bfoi\s+(?:voce|o senhor|a senhora)\s+que\b"
        r"|\bfalha d[oa]\s+(?:cliente|transportadora|correios?)\b"
        r"|\b(?:a|o)\s+(?:transportadora|correios?)\s+(?:errou|falhou|atrasou)\b"
        r"|\bresponsabilidade d[oa]\s+(?:cliente|transportadora|correios?)\b"
        rf"|\b(?:falha|erro|culpa|problema)\s+(?:foi\s+)?d[oa]s?\s+{_VENDEDOR}"
        rf"|\b{_VENDEDOR}\s+(?:errou|falhou|esqueceu|atrasou|cometeu)\b"
        # "responsável pelo/por" só reprova junto de falha, atraso, erro ou problema.
        r"|\bresponsave(?:l|is)\s+(?:pel[oa]s?|por)\s+(?:\w+\s+){0,3}?"
        r"(?:atras\w+|erro\w*|falh\w+|problem\w+|demora\w*|dano\w*|extravi\w+)\b"
        r"|\berro\s+(?:e|foi|era)\s+d[oa]s?\b"
        # Admissão em primeira pessoa: "falha nossa", "nosso erro", "a culpa é nossa".
        r"|\b(?:falha|erro|culpa|engano)\s+(?:e\s+|foi\s+)?(?:nossa|nosso|nossos|nossas)\b"
        r"|\b(?:nossa|nosso)\s+(?:falha|erro|culpa|engano)\b",
    ),
    ConteudoProibido(
        "promessa_de_compensacao",
        r"\bdescont\w+|\bcupo(?:m|ns)\b|\bcreditos?\b|\bindeniz\w+|\bcompensa\w*"
        r"|\breembolso parcial\b|\bvale[- ]compras?\b|\babatiment\w+|\bvouchers?\b|\bbonus\b"
        r"|\bpag(?:amos|aremos|ar)\s+(?:o\s+)?prejuizo\b|\bbrindes?\b",
    ),
    ConteudoProibido(
        "promessa_generica",
        r"\b(?:prometo|prometemos|garanto|garantimos|asseguramos)\b|\bcom certeza\b|\bsem falta\b",
    ),
    ConteudoProibido("exclamacao", r"!", caixa_original=True),
    ConteudoProibido("caixa_alta", r"\b[A-ZÁÀÂÃÉÊÍÓÔÕÚÇ]{3,}\b", caixa_original=True),
)


def config_do_s6(config: ConfigLLM, *, max_frases_complemento: int) -> ConfigLLM:
    """Configuração do Gateway com os guardrails do S6 sobre os da configuração do agente.

    Limita o ``resumo`` a 2 frases e o ``complemento`` ao que sobra do limite de 4 da resposta
    (Req 14.1), e acrescenta os conteúdos proibidos do S6 (Req 14.4). Preserva termos proibidos,
    emojis e PII da configuração do agente. O S6 não libera número livre: todo número da saída
    precisa estar no contexto.
    """
    base = config.guardrails
    guardrails = replace(
        base,
        max_frases_por_campo={
            **base.max_frases_por_campo,
            "resumo": MAX_FRASES_RESUMO,
            "complemento": max_frases_complemento,
        },
        conteudos_proibidos=(*base.conteudos_proibidos, *CONTEUDOS_PROIBIDOS_S6),
    )
    return replace(config, guardrails=guardrails)


# ----------------------------------------------------------------------------------------------
# Resultado
# ----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ResultadoRedacao:
    """Saída do S6 e o estado da etapa na Trilha_Pipeline.

    ``rascunho`` é ``None`` quando a etapa foi pulada (caso escalado) ou degradou. Com
    ``degradado``, ``texto_padrao`` traz o Texto_Padrao da configuração. ``rascunho`` tem as
    chaves do contrato (``resumo``, ``resposta``, ``tom``) e vai ao S7.
    """

    rascunho: Mapping[str, Any] | None
    status_etapa: str
    motivo: str | None = None
    rascunho_id: str | None = None
    versao: int | None = None
    canal: str | None = None
    template_id: str | None = None
    texto_padrao: str | None = None
    perfil_usado: str | None = None
    fallback: bool = False
    #: Eventos do Gateway (fallback, degradação, chamada) para a Trilha_Pipeline e o log.
    eventos: tuple[Any, ...] = field(default=(), repr=False)

    @property
    def ausente(self) -> bool:
        return self.rascunho is None

    def como_dict(self) -> dict[str, Any] | None:
        """Rascunho no formato do contrato, ou ``None`` quando ausente."""
        return None if self.rascunho is None else dict(self.rascunho)

    def como_rascunho_do_card(self) -> dict[str, Any] | None:
        """``rascunho`` do corpo do Card, com ``rascunho_id`` e ``versao`` (Req 2.7).

        Os ``checks`` e o ``status`` finais são do S7 e da ação do seller: este método só
        entrega o estado ``proposto``, sem checks.
        """
        if self.rascunho is None:
            return None
        return {
            "rascunho_id": self.rascunho_id,
            "versao": self.versao,
            **self.rascunho,
            "checks": [],
            "status": "proposto",
        }


# ----------------------------------------------------------------------------------------------
# Regras
# ----------------------------------------------------------------------------------------------


def tom_do_canal(canal: str, *, tabela: Mapping[str, str], positivo: bool = False) -> str:
    """Tom pelo canal (Req 14.2, D18). Comentário positivo usa ``neutro`` (Req 14.3)."""
    if canal not in CANAIS_TEMPLATE:
        raise ErroRedator("canal desconhecido")
    if positivo:
        return TOM_NEUTRO
    tom = tabela.get(canal)
    if tom not in (TOM_EMPATICO, TOM_NEUTRO, TOM_FORMAL):
        raise ErroRedator("canal sem tom na tabela")
    return tom


def _eh_elogio(template: TemplateAprovado) -> bool:
    return MARCA_ELOGIO in template.id


def escolher_template(
    templates: Sequence[TemplateAprovado], canal: str, *, positivo: bool
) -> TemplateAprovado | None:
    """Template aprovado do canal (Req 14.5), na ordem em que vieram, ou ``None``.

    O comentário positivo usa um template de agradecimento: o do canal ou, na falta, o primeiro
    de outro canal. Os demais casos usam um template do canal que não seja de agradecimento.
    Templates de reativação (``PREFIXO_REATIVACAO``, tarefa 20.1) nunca servem de resposta.
    """
    proprios = [t for t in templates if not eh_de_reativacao(t)]
    do_canal = [t for t in proprios if t.canal == canal]
    if positivo:
        return next(
            (t for t in [*do_canal, *proprios] if _eh_elogio(t)),
            None,
        )
    return next((t for t in do_canal if not _eh_elogio(t)), None)


def _data_br(valor: object) -> str | None:
    if isinstance(valor, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", valor.strip()):
        try:
            return date.fromisoformat(valor.strip()[:10]).strftime("%d/%m/%Y")
        except ValueError:
            return None
    return None


def variaveis_do_pedido(pedido: Mapping[str, Any], canal: str | None = None) -> dict[str, str]:
    """Valores que a REGRA entrega às variáveis do template. Só o que existe no pedido.

    No comentário público a REGRA não entrega ``numero_pedido``: o texto público não mostra o
    ``order_id``, nem completo nem parcial (issue #307). Template público com essa variável
    degrada com ``variavel_sem_valor``.
    """
    valores: dict[str, str] = {}
    order_id = pedido.get("order_id")
    if isinstance(order_id, str) and order_id and canal != CANAL_COMENTARIO_PUBLICO:
        valores["numero_pedido"] = order_id
    data = _data_br(pedido.get("order_estimated_delivery_date"))
    if data is not None:
        valores["data_prevista"] = data
    return valores


def preencher_template(template: TemplateAprovado, valores: Mapping[str, str]) -> str | None:
    """Texto do template com as variáveis preenchidas, ou ``None`` se faltar algum valor."""
    if any(v not in valores for v in template.variaveis):
        return None
    texto = template.texto
    for nome in template.variaveis:
        texto = texto.replace("{" + nome + "}", valores[nome])
    return texto


def montar_resposta(template_preenchido: str, complemento: str) -> str:
    """``resposta = template aprovado + complemento`` (Req 14.5)."""
    return f"{template_preenchido.strip()} {complemento.strip()}".strip()


# ----------------------------------------------------------------------------------------------
# Execução
# ----------------------------------------------------------------------------------------------


def _texto_sem_identificadores(enriquecimento: ResultadoEnriquecimento) -> str:
    """Texto do S2 mascarado outra vez (idempotente): nada de cliente segue sem passar por aqui."""
    return mascarar_texto(
        enriquecimento.texto,
        preservar=[],
        pseudonimos=[enriquecimento.cliente_pseudo],
    )


def _degradado(motivo: str | None, texto_padrao: str, **extra: Any) -> ResultadoRedacao:
    return ResultadoRedacao(
        rascunho=None,
        status_etapa=STATUS_DEGRADADO,
        motivo=motivo,
        texto_padrao=texto_padrao,
        **extra,
    )


def redigir(
    gateway: GatewayLLM,
    config: ConfigLLM,
    *,
    enriquecimento: ResultadoEnriquecimento,
    escalonamento: ResultadoEscalonamento,
    classificacao: Mapping[str, Any] | None,
    templates: Sequence[TemplateAprovado],
    canal: str | None = None,
    nota: int | None = None,
    tom_por_canal: Mapping[str, str],
    rascunho_id: str | None = None,
    data_referencia: date,
    correlacao: str | None = None,
) -> ResultadoRedacao:
    """Executa o S6 sobre a saída do S2, a classificação do S3 e a decisão do S5.

    ``tom_por_canal`` é a tabela da configuração (D18).
    ``canal`` é o canal da resposta (padrão: ``canal_preferido`` do S2; comentário público vem
    do chamador). ``classificacao`` é a do S3, ou ``None`` quando o S3 degradou (então o caso
    não é tratado como positivo). ``rascunho_id`` pede uma nova versão de um rascunho existente
    (R-19). Nunca levanta por falha do LLM e nunca envia mensagem (Req 14.6).
    """
    if escalonamento.escalar:
        return ResultadoRedacao(
            rascunho=None, status_etapa=STATUS_PULADO, motivo=MOTIVO_CASO_ESCALADO
        )
    if nota is not None and (isinstance(nota, bool) or not 1 <= nota <= 5):
        raise ErroRedator("nota fora de 1 a 5")
    canal_final = canal if canal is not None else enriquecimento.canal_preferido
    positivo = classificacao is not None and classificacao.get("sentimento") == SENTIMENTO_POSITIVO
    tom = tom_do_canal(canal_final, positivo=positivo, tabela=tom_por_canal)

    template = escolher_template(templates, canal_final, positivo=positivo)
    if template is None:
        return _degradado(MOTIVO_SEM_TEMPLATE, config.texto_padrao, canal=canal_final)
    preenchido = preencher_template(
        template, variaveis_do_pedido(enriquecimento.pedido, canal_final)
    )
    if preenchido is None:
        return _degradado(
            MOTIVO_VARIAVEL_SEM_VALOR,
            config.texto_padrao,
            canal=canal_final,
            template_id=template.id,
        )
    frases_livres = MAX_FRASES_RESPOSTA - contar_frases(preenchido)
    if frases_livres < 0:
        return _degradado(
            MOTIVO_TEMPLATE_GRANDE, config.texto_padrao, canal=canal_final, template_id=template.id
        )

    texto = _texto_sem_identificadores(enriquecimento)
    prompt = prompt_do_s6()
    contexto: dict[str, Any] = {
        "canal": canal_final,
        "tom": tom,
        "texto_base": template.texto,
        "max_frases_complemento": frases_livres,
    }
    if classificacao is not None:
        for chave in ("motivo", "sentimento", "severidade"):
            if chave in classificacao:
                contexto[chave] = classificacao[chave]
    if nota is not None:
        contexto["nota"] = nota
    requisicao = RequisicaoLLM(
        agente_id=AGENTE_ID,
        subagente_id=SUBAGENTE_ID,
        tarefa=TAREFA,
        contexto=contexto,
        data_referencia=data_referencia,
        esquema_saida=esquema_do_modelo(frases_livres),
        textos_terceiros={NOME_CAMPO_TEXTO: texto} if texto.strip() else {},
        correlacao=correlacao,
        rascunho_id=rascunho_id,
        contem_texto_de_cliente=True,
        prompt_id=prompt.id,
        prompt_versao=prompt.versao,
        instrucoes=prompt.texto,
    )
    resposta = gateway.completar(
        requisicao, config_do_s6(config, max_frases_complemento=frases_livres)
    )
    if resposta.degradado:
        return _degradado(
            resposta.motivo_degradacao,
            resposta.texto,
            canal=canal_final,
            template_id=template.id,
            eventos=resposta.eventos,
        )

    resumo = str(resposta.saida["resumo"]).strip()
    complemento = str(resposta.saida["complemento"]).strip()
    if repete_texto_do_cliente(f"{resumo} {complemento}", texto):
        return _degradado(
            MOTIVO_TEXTO_DO_CLIENTE,
            config.texto_padrao,
            canal=canal_final,
            template_id=template.id,
            eventos=resposta.eventos,
        )
    texto_resposta = montar_resposta(preenchido, complemento)
    if contar_frases(texto_resposta) > MAX_FRASES_RESPOSTA:
        return _degradado(
            MOTIVO_RESPOSTA_LONGA,
            config.texto_padrao,
            canal=canal_final,
            template_id=template.id,
            eventos=resposta.eventos,
        )
    rascunho = {"resumo": resumo, "resposta": texto_resposta, "tom": tom}
    if resposta.rascunho is None or not validar_no_contrato(rascunho):
        return _degradado(
            MOTIVO_FORA_DO_CONTRATO,
            config.texto_padrao,
            canal=canal_final,
            template_id=template.id,
            eventos=resposta.eventos,
        )
    return ResultadoRedacao(
        rascunho=rascunho,
        status_etapa=STATUS_OK,
        rascunho_id=resposta.rascunho.rascunho_id,
        versao=resposta.rascunho.versao,
        canal=canal_final,
        template_id=template.id,
        perfil_usado=resposta.perfil_usado,
        fallback=resposta.fallback,
        eventos=resposta.eventos,
    )
