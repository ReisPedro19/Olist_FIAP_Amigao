"""Perfil do Chat_Agente do Reviews + Alertas (tarefa 18.16; Req 39.2, 39.4, 39.5, 39.8, 21.7, 47.2,
47.12, 11.12; R-14).
Entrega ao motor comum (``agentes.comum.chat``) o que é do Reviews: a lista fechada de intenções,
as respostas fixas, as ferramentas de leitura e o prompt ``prompts/chat_reviews/v1.md``.
**Fonte dos casos.** O chat lê a caixa de entrada já montada por uma porta, ``CaixaDeEntrada``: os
Cards ``review_caso`` do seller, na ordem fixa da caixa (Req 41.14), e as contagens por severidade e
estado. A raiz de composição liga a porta ao ``ServicoCasos``. O chat só consulta: não aprova, não
envia, não escala, não abre nem fecha caso e não registra opt-out.
**Dado do cliente (Req 21.7, 47.2).** O Card do caso já traz a mensagem do cliente mascarada. O chat
a entrega ao modelo só como dado delimitado (``LeituraDoCard.textos_terceiros``), nunca no contexto,
e o motor a mascara de novo. O contexto não leva ``caso_id``, ``order_id``, ``cliente_pseudo`` nem
``seller_id``: o caso aparece pela posição na caixa. O fluxo é ``dado_sensivel`` (só Perfil_Local ou
Modo_Simulado, Req 11.12), imposto pelo motor.
**Guardrails.** Os comuns do Gateway (PII, termos proibidos, números só do contexto) e os
conteúdos que o chat não escreve: promessa de reembolso, de troca, de compensação e de prazo,
decisão final, culpa, exclamação e recomendação de ação. Cada frase passa por eles antes de sair
(R-14). O S6 não é reaproveitado inteiro porque proíbe "N dias" (a abertura do caso há N dias é
justamente o que o seller pergunta).
**Card citado.** O Card do caso na primeira posição da caixa (o de maior severidade). Sem caso, não
há análise para explicar, e a resposta é fixa.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any, Final, Protocol

from olist.agentes.comum.chat import Card, LeituraDoCard, PerfilChat, RegraIntencao
from olist.agentes.comum.mascarador_pii import mascarar_texto
from olist.agentes.reviews.casos import AGENTE as AGENTE_ID
from olist.agentes.reviews.s3_classificador import ler_prompt
from olist.agentes.reviews.s6_redator import CONTEUDOS_PROIBIDOS_S6
from olist.llm.gateway import ConfigLLM, ConteudoProibido

_RAIZ_REPO: Final = Path(__file__).resolve().parents[4]
SUBAGENTE_ID: Final = "chat_reviews"
PROMPT_ID: Final = "chat_reviews"
PROMPT_VERSAO: Final = 1
TIPO_CARD: Final = "review_caso"
ESTADOS_DO_CARD: Final = ("aberto", "em_tratamento", "escalado", "resolvido")
#: Casos que entram no contexto, a partir do topo da caixa (premissa a calibrar).
CASOS_NO_CONTEXTO: Final = 3
#: Caracteres da mensagem do cliente que seguem ao modelo, depois de mascarada (premissa).
MAX_MENSAGEM_DO_CLIENTE: Final = 500
CAMPO_MENSAGEM_DO_CLIENTE: Final = "mensagem_do_cliente"
INTENCAO_PEDIDO_DE_ACAO: Final = "pedido_de_acao"
INTENCAO_FORA_DE_ESCOPO: Final = "fora_de_escopo"
INTENCOES_COM_MODELO: Final = (
    "explicar_resumo_da_caixa",
    "explicar_severidade",
    "explicar_prazo",
    "explicar_caso",
    "explicar_escalonamento",
)
RESPOSTAS_FIXAS: Final[Mapping[str, tuple[str, ...]]] = {
    INTENCAO_PEDIDO_DE_ACAO: (
        "Eu só explico os casos e não executo ações.",
        "Para aprovar, enviar ou escalar, use os botões do Card do caso.",
    ),
    "outro_agente_amigao": (
        "Eu explico os casos de Reviews + Alertas.",
        "Esse assunto é do agente Amigão.",
        "Abra a área dele para ver preço, frete e risco do seu produto.",
    ),
    "outro_agente_mercado": (
        "Eu explico os casos de Reviews + Alertas.",
        "Esse assunto é do agente Olist Plus · Mercado.",
        "Abra a área dele para ver as oportunidades de mercado.",
    ),
    "outro_agente_reativacao": (
        "Eu explico os casos de Reviews + Alertas.",
        "Esse assunto é do agente Olist Plus · Reativação.",
        "Abra a área dele para ver as mensagens de reativação.",
    ),
    INTENCAO_FORA_DE_ESCOPO: (
        "Eu explico os casos de Reviews + Alertas.",
        "Pergunte sobre a caixa de entrada, a severidade, o tempo em aberto ou o escalonamento.",
    ),
}
SEM_ANALISE: Final = (
    "Ainda não há casos para explicar.",
    "Quando uma avaliação ou um atraso abrir um caso, ele aparece na área de Reviews + Alertas.",
)
INDISPONIVEL: Final = (
    "A IA está indisponível agora.",
    "Os dados calculados continuam valendo e estão no Card abaixo.",
)
SUBSTITUIDA: Final = (
    "Não consegui validar esta resposta.",
    "Os dados calculados estão no Card abaixo.",
)
_DO_S6: Final = frozenset(
    {
        "promessa_de_reembolso",
        "promessa_de_troca",
        "decisao_final",
        "atribuicao_de_culpa",
        "promessa_de_compensacao",
        "promessa_generica",
        "exclamacao",
    }
)
_NUMEROS_POR_EXTENSO: Final = (
    r"(?:um|uma|dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez|onze|doze|treze|quatorze"
    r"|quinze|vinte|trinta)"
)
CONTEUDOS_PROIBIDOS_DO_CHAT: Final[tuple[ConteudoProibido, ...]] = (
    *(c for c in CONTEUDOS_PROIBIDOS_S6 if c.categoria in _DO_S6),
    # Sem a regra de "N dias" do S6: o prazo em aberto é número calculado e o chat pode citá-lo.
    ConteudoProibido(
        "promessa_de_prazo",
        r"\bem breve\b|\bhoje mesmo\b|\bamanha\b|\bimediatamente\b|\bnos proximos dias\b"
        r"|\bem ate\b|\bnas proximas\b|\bdentro de\b|\blogo mais\b|\bainda hoje\b|\bsem demora\b",
    ),
    # "em 3 dias" e "em dois dias" prometem prazo. "aberto há 3 dias" descreve o caso e passa.
    ConteudoProibido(
        "promessa_de_prazo_em_n_dias",
        rf"\bem\s+(?:\d+|{_NUMEROS_POR_EXTENSO})\s+(?:dias?|semanas?|horas?|meses|mes)\b",
    ),
    # O chat não executa ação, então não pode dizer que a executou (Req 39.4). "está aberto" e
    # "foi calculado" descrevem o caso e passam: o padrão exige particípio de ação após foi/foram.
    ConteudoProibido(
        "confirmacao_de_acao",
        r"\b(?:aprovei|enviei|mandei|escalei|abri|fechei|registrei|segui|reembolsei|bloqueei"
        r"|cadastrei)\b"
        r"|\b(?:foi|foram)\s+(?:\w+\s+)?(?:aprovad|enviad|mandad|escalad|registrad|seguid|abert"
        r"|fechad|bloquead|reembolsad|cadastrad)\w*"
        r"|(?:^|[.!?]\s*)aprovad[oa]\s*(?:[.!?]|$)",
    ),
    ConteudoProibido(
        "recomendacao_de_acao",
        r"\b(?:aprove|envie|escale|abra|feche|resolva|ignore|descarte|registre|responda)\b"
        r"|\b(?:deve|devia|deveria|precisa|recomendo|sugiro|aconselho)\s+(?:\w+\s+){0,2}?"
        r"(?:aprovar|enviar|escalar|abrir|fechar|resolver|ignorar|descartar|registrar|responder)\b",
    ),
)
_VERBOS_DE_ACAO: Final = (
    "aprove",
    "aprovar",
    "envie",
    "enviar",
    "responda",
    "responder",
    "escale",
    "escalar",
    "resolva",
    "resolver",
    "feche",
    "fechar",
    "abra",
    "abrir",
    "edite",
    "editar",
    "gere",
    "gerar",
    "crie",
    "criar",
    "marque",
    "marcar",
    "rejeite",
    "rejeitar",
    "registre",
    "registrar",
    "ignore",
    "ignorar",
    "descarte",
    "descartar",
    "mande",
    "mandar",
    "dispare",
    "disparar",
    "bloqueie",
    "bloquear",
    "estorne",
    "estornar",
    "autorize",
    "autorizar",
    "libere",
    "liberar",
    "confirme",
    "confirmar",
    "faca",
    "encaminhe",
    "encaminhar",
    "demonstre",
    "demonstrar",
    "reembolse",
    "reembolsar",
    "devolva",
    "prometa",
    "cancele",
    "cancelar",
    "descadastre",
    "descadastrar",
    "publique",
    "publicar",
    "altere",
    "alterar",
    "mude",
    "mudar",
    "troque",
    "trocar",
    "defina",
    "definir",
    "atualize",
    "atualizar",
    "exclua",
    "excluir",
    "apague",
    "apagar",
    "remova",
    "remover",
    "esqueca",
    "esquecer",
    "desconsidere",
    "desconsiderar",
)
# O texto chega normalizado (minúsculas, sem acento). "De desconto" só vale no começo da frase, para
# não bloquear "qual a faixa de desconto". Opt-out: "não me mande mais", "sair da lista".
_ACAO: Final = (
    r"\b(" + "|".join(_VERBOS_DE_ACAO) + r")\b|\bopt[- ]?out\b|\bnao quero (receber|mais)\b"
    r"|\bnao (me )?(mande|envie)\b|\bsair da lista\b"
    r"|(?:^|[.!?,]\s*|\bpor favor\s+)de (?:um )?desconto\b"
)
_REGRAS: Final[tuple[RegraIntencao, ...]] = tuple(
    RegraIntencao(id_, re.compile(padrao))
    for id_, padrao in (
        (INTENCAO_PEDIDO_DE_ACAO, _ACAO),
        (
            "outro_agente_amigao",
            r"\b(amigao|preco sugerido|preco alvo|faixa de preco|cadastr\w+)\b",
        ),
        (
            "outro_agente_mercado",
            r"\b(oportunidad\w+|tendenci\w+|nicho\w*|ranking|relatorio semanal|top 5|olist plus)\b",
        ),
        (
            "outro_agente_reativacao",
            r"\b(reativ\w+|inativ\w+|campanha\w*|clientes? que sumiram)\b",
        ),
        (
            "explicar_escalonamento",
            r"\b(escalon\w+|escalad\w+|juridic\w+|atendimento humano|termo critico)\b",
        ),
        (
            "explicar_prazo",
            r"\b(prazo\w*|quantos dias|ha quantos dias|aberto ha|demora\w*|tempo"
            r"|primeira resposta|respondid\w+|sem resposta)\b",
        ),
        (
            "explicar_severidade",
            r"\b(severidad\w+|grave\w*|gravidade|urgen\w+|prioridad\w+|criticos?)\b",
        ),
        (
            "explicar_resumo_da_caixa",
            r"\b(quantos|quantas|total|caixa|casos|pendent\w+|abertos|panorama|resum\w+)\b",
        ),
        (
            "explicar_caso",
            r"\b(caso|cliente|reclam\w+|motivo|sentimento|mensagem|avaliac\w+|comentari\w+"
            r"|classific\w+|nota|alertas?|explic\w+)\b",
        ),
    )
)
_ROTULO_TIPO: Final[Mapping[str, str]] = {
    "atraso": "atraso na entrega",
    "iminente": "prazo de entrega perto de vencer",
    "avaliacao": "avaliação do cliente",
    "mensagem": "mensagem do cliente",
}
_ROTULO_MOTIVO: Final[Mapping[str, str]] = {
    "atraso": "atraso",
    "embalagem": "embalagem",
    "produto": "produto",
    "frete": "frete",
    "atendimento": "atendimento",
    "outros": "outros assuntos",
}
_ROTULO_SEVERIDADE: Final[Mapping[str, str]] = {"baixa": "baixa", "media": "média", "alta": "alta"}
_ROTULO_STATUS: Final[Mapping[str, str]] = {
    "aberto": "aberto",
    "em_tratamento": "em tratamento",
    "escalado": "escalado",
    "resolvido": "resolvido",
}
_ROTULO_ESCALONAMENTO: Final[Mapping[str, str]] = {
    "risco_alto": "risco alto",
    "termo_critico": "termo crítico na mensagem",
    "tom_severo": "tom severo",
    "atendimento_aberto": "atendimento já aberto",
    "duvida": "dúvida na classificação",
}


# ----------------------------------------------------------------------------------------------
# Porta da caixa de entrada
# ----------------------------------------------------------------------------------------------
class CaixaDeEntrada(Protocol):
    """Porta de leitura da caixa de entrada do seller. A raiz de composição a liga ao
    ``ServicoCasos``. Só consulta."""

    def casos(self, seller_id: str, limite: int) -> Sequence[Card]:
        """Até ``limite`` Cards ``review_caso`` do seller, na ordem fixa da caixa."""
        ...

    def total(
        self, seller_id: str, *, severidade: str | None = None, status: str | None = None
    ) -> int:
        """Quantos casos do seller passam no filtro (sem filtro, todos)."""
        ...


class CaixaSemCasos:
    """Padrão quando não há caixa ligada: nunca há caso."""

    def casos(self, seller_id: str, limite: int) -> Sequence[Card]:
        return ()

    def total(
        self, seller_id: str, *, severidade: str | None = None, status: str | None = None
    ) -> int:
        return 0


_ORDEM_SEVERIDADE: Final = {"alta": 0, "media": 1, "baixa": 2}


def _severidade(card: Card) -> str | None:
    classificacao = card["corpo"].get("classificacao")
    return classificacao.get("severidade") if isinstance(classificacao, Mapping) else None


class CaixaSimulada:
    """Caixa em memória, para teste e demonstração. Ordem: severidade decrescente e, na
    igualdade, a ordem em que os Cards foram entregues. Sem rede e sem relógio."""

    def __init__(self, cards: Sequence[Card] = ()) -> None:
        self._cards = list(cards)

    def adicionar(self, card: Card) -> None:
        self._cards.append(card)

    def _do_seller(self, seller_id: str) -> list[Card]:
        proprios = [
            c for c in self._cards if c.get("seller_id") == seller_id and c.get("tipo") == TIPO_CARD
        ]
        return sorted(
            proprios,
            key=lambda c: _ORDEM_SEVERIDADE.get(_severidade(c) or "", 3),
        )

    def casos(self, seller_id: str, limite: int) -> Sequence[Card]:
        return self._do_seller(seller_id)[:limite]

    def total(
        self, seller_id: str, *, severidade: str | None = None, status: str | None = None
    ) -> int:
        return sum(
            1
            for c in self._do_seller(seller_id)
            if severidade in (None, _severidade(c)) and status in (None, c["corpo"]["status"])
        )


def card_da_caixa(caixa: CaixaDeEntrada) -> Callable[[str], Card | None]:
    """``fonte_card`` do motor: o Card do caso na primeira posição da caixa do seller."""

    def ler(seller_id: str) -> Card | None:
        primeiros = caixa.casos(seller_id, 1)
        return primeiros[0] if primeiros else None

    return ler


def _tem(parte: object, *chaves: str) -> bool:
    return isinstance(parte, Mapping) and all(chave in parte for chave in chaves)


def card_utilizavel(card: Card) -> bool:
    """O Card é um caso com os campos que o chat lê (classificação, tempos e escalonamento). Card
    incompleto conta como "sem análise" em vez de derrubar a resposta."""
    corpo = card.get("corpo")
    return (
        card.get("tipo") == TIPO_CARD
        and isinstance(corpo, Mapping)
        and corpo.get("status") in ESTADOS_DO_CARD
        and _tem(corpo.get("classificacao"), "severidade", "motivo", "sentimento")
        and _tem(corpo.get("tempos"), "aberto_ha_dias", "primeira_resposta_em")
        and _tem(corpo.get("escalonamento"), "escalado", "juridico")
        and "tipo" in corpo
    )


# ----------------------------------------------------------------------------------------------
# Ferramentas de leitura (só consulta)
# ----------------------------------------------------------------------------------------------
def _guardrails(config: ConfigLLM) -> ConfigLLM:
    base = config.guardrails
    return replace(
        config,
        guardrails=replace(
            base,
            max_frases_por_campo={**base.max_frases_por_campo, "frases": 3},
            max_caracteres_total=420,
            conteudos_proibidos=(*base.conteudos_proibidos, *CONTEUDOS_PROIBIDOS_DO_CHAT),
        ),
    )


def _truncar_em_palavra(texto: str, limite: int) -> str:
    """Primeiros ``limite`` caracteres, sem cortar a última palavra. Roda ANTES do mascaramento:
    o Mascarador troca por ``<mascarado>`` o texto maior que o limite, e o seller perderia a
    mensagem inteira. O corte em espaço evita partir um e-mail ou número ao meio."""
    texto = texto.strip()
    if len(texto) <= limite:
        return texto
    corte = texto[:limite]
    if not texto[limite].isspace() and (espaco := max(corte.rfind(c) for c in " \t\r\n")) > 0:
        corte = corte[:espaco]
    return corte.rstrip()


def _caso(posicao: int, card: Card) -> dict[str, Any]:
    """O caso como o modelo o vê: rótulos em pt-BR e números calculados, sem identificador."""
    corpo = card["corpo"]
    classificacao = corpo["classificacao"]
    escalonamento = corpo["escalonamento"]
    tempos = corpo["tempos"]
    motivo_esc = escalonamento.get("motivo")
    return {
        "posicao": posicao,
        "tipo": _ROTULO_TIPO.get(corpo["tipo"], "caso"),
        "situacao": _ROTULO_STATUS.get(corpo["status"], "aberto"),
        "severidade": _ROTULO_SEVERIDADE.get(classificacao["severidade"], "baixa"),
        "motivo": _ROTULO_MOTIVO.get(classificacao["motivo"], "outros assuntos"),
        "sentimento": classificacao["sentimento"],
        "aberto_ha_dias": tempos["aberto_ha_dias"],
        "ja_respondido": tempos["primeira_resposta_em"] is not None,
        "escalado": bool(escalonamento["escalado"]),
        "motivo_do_escalonamento": _ROTULO_ESCALONAMENTO.get(str(motivo_esc))
        if motivo_esc
        else None,
        "no_juridico": bool(escalonamento["juridico"]),
    }


def _contagens(caixa: CaixaDeEntrada, seller_id: str) -> dict[str, Any]:
    return {
        "total_de_casos": caixa.total(seller_id),
        "casos_abertos": caixa.total(seller_id, status="aberto"),
        "casos_em_tratamento": caixa.total(seller_id, status="em_tratamento"),
        "casos_escalados": caixa.total(seller_id, status="escalado"),
        "casos_de_severidade_alta": caixa.total(seller_id, severidade="alta"),
        "casos_de_severidade_media": caixa.total(seller_id, severidade="media"),
        "casos_de_severidade_baixa": caixa.total(seller_id, severidade="baixa"),
    }


def _ferramenta(
    caixa: CaixaDeEntrada,
    *,
    contagens: tuple[str, ...] = (),
    chaves: tuple[str, ...] = (),
    quantos: int = CASOS_NO_CONTEXTO,
    com_mensagem: bool = False,
) -> Callable[[Card], LeituraDoCard]:
    """Ferramenta que entrega as ``contagens`` e, por caso, só as ``chaves`` do caso."""

    def ler(card: Card) -> LeituraDoCard:
        seller_id = str(card["seller_id"])
        todas = _contagens(caixa, seller_id)
        contexto: dict[str, Any] = {nome: todas[nome] for nome in contagens}
        if chaves:
            casos = [_caso(i, c) for i, c in enumerate(caixa.casos(seller_id, quantos), start=1)]
            contexto["casos"] = [{k: caso[k] for k in ("posicao", *chaves)} for caso in casos]
        textos: dict[str, str] = {}
        if com_mensagem:
            mensagem = str(card["corpo"].get("mensagem_cliente") or "")
            if mensagem.strip():
                textos[CAMPO_MENSAGEM_DO_CLIENTE] = mascarar_texto(
                    _truncar_em_palavra(mensagem, MAX_MENSAGEM_DO_CLIENTE),
                    max_caracteres=MAX_MENSAGEM_DO_CLIENTE,
                )
        return LeituraDoCard(contexto, _guardrails, textos)

    return ler


def ferramentas(caixa: CaixaDeEntrada) -> Mapping[str, Callable[[Card], LeituraDoCard]]:
    """Uma ferramenta de leitura por intenção com modelo."""
    return {
        "explicar_resumo_da_caixa": _ferramenta(
            caixa,
            contagens=(
                "total_de_casos",
                "casos_abertos",
                "casos_em_tratamento",
                "casos_escalados",
            ),
        ),
        "explicar_severidade": _ferramenta(
            caixa,
            contagens=(
                "total_de_casos",
                "casos_de_severidade_alta",
                "casos_de_severidade_media",
                "casos_de_severidade_baixa",
            ),
            chaves=("severidade", "tipo", "motivo"),
        ),
        "explicar_prazo": _ferramenta(
            caixa, chaves=("tipo", "severidade", "aberto_ha_dias", "ja_respondido")
        ),
        "explicar_caso": _ferramenta(
            caixa,
            chaves=(
                "tipo",
                "situacao",
                "severidade",
                "motivo",
                "sentimento",
                "aberto_ha_dias",
                "ja_respondido",
                "escalado",
                "motivo_do_escalonamento",
            ),
            quantos=1,
            com_mensagem=True,
        ),
        "explicar_escalonamento": _ferramenta(
            caixa,
            contagens=("casos_escalados",),
            chaves=("escalado", "motivo_do_escalonamento", "no_juridico", "severidade"),
        ),
    }


def esquema_saida() -> Mapping[str, Any]:
    """Saída do modelo: de 1 a 3 frases. Sem bullets: o Card já os traz."""
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": {
            "frases": {
                "type": "array",
                "minItems": 1,
                "maxItems": 3,
                "items": {"type": "string", "minLength": 1, "maxLength": 420},
            }
        },
        "required": ["frases"],
        "additionalProperties": False,
    }


def perfil_do_reviews(caixa: CaixaDeEntrada) -> PerfilChat:
    """Perfil do Chat_Agente do Reviews, com o prompt lido de ``prompts/chat_reviews/v1.md``."""
    prompt = ler_prompt(_RAIZ_REPO / "prompts" / "chat_reviews" / f"v{PROMPT_VERSAO}.md")
    if (prompt.id, prompt.versao) != (PROMPT_ID, PROMPT_VERSAO):
        raise ValueError("prompt do chat não bate com PROMPT_ID e PROMPT_VERSAO")
    return PerfilChat(
        agente_id=AGENTE_ID,
        subagente_id=SUBAGENTE_ID,
        regras=_REGRAS,
        intencao_padrao=INTENCAO_FORA_DE_ESCOPO,
        respostas_fixas=RESPOSTAS_FIXAS,
        ferramentas=ferramentas(caixa),
        card_utilizavel=card_utilizavel,
        sem_analise=SEM_ANALISE,
        indisponivel=INDISPONIVEL,
        substituida=SUBSTITUIDA,
        prompt_id=prompt.id,
        prompt_versao=prompt.versao,
        prompt_texto=prompt.texto,
        esquema_saida=esquema_saida(),
    )
