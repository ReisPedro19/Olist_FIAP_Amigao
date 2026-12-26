"""Perfil do Chat_Agente do Olist Plus · Mercado (tarefa 18.16; Req 39.2, 39.4, 39.5, 39.8, 17.4,
17.7, 47.2, 47.12; R-14).
Entrega ao motor comum (``agentes.comum.chat``) o que é do Mercado: a lista fechada de intenções,
as respostas fixas, as ferramentas de leitura e o prompt ``prompts/chat_mercado/v1.md``.
**Fonte do ranking.** O chat não calcula nem executa o pipeline. Ele lê o ``ResultadoRanking`` já
calculado (S3) e os Cards já montados por uma porta, ``FonteMercado``. A fábrica real da porta é da
tarefa 18.8 (pipeline do Mercado); até lá a raiz de composição usa ``FonteMercadoSemAnalise`` e o
chat responde que ainda não há análise. ``FonteMercadoSimulada`` serve aos testes e à demonstração.
**Intenções com modelo.** Cada uma tem uma ferramenta que entrega só o pedaço do ranking que o
assunto pede, com a mesma visão do S4 (``montar_visao``): os textos de preço, frete e prazo saem
formatados por REGRA, e o modelo só os copia. O número que o modelo pode citar é o que a visão traz
(Req 39.4). **Sem modelo:** pedido de ação (o chat não segue, não ignora, não registra interesse e
não muda preço), assunto de outro agente (informa o escopo e indica o agente) e assunto
desconhecido.
**Guardrails.** Os do S4 (``config_do_s4``: frases, caracteres, conteúdos proibidos e números só do
contexto) e a recomendação de ação, que o chat não faz. Cada frase passa por eles antes de sair
(R-14).
**Card citado.** O Card da oportunidade na primeira posição do ranking vigente. Sem Card, não há
análise para explicar, e a resposta é fixa.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Final, Protocol

from olist.agentes.comum.chat import Card, LeituraDoCard, PerfilChat, RegraIntencao
from olist.agentes.mercado.s1_atualidade import JANELA_DIAS
from olist.agentes.mercado.s3_concorrencia_ranking import ResultadoRanking
from olist.agentes.mercado.s4_explicador import (
    AGENTE_ID,
    ErroEntradaInvalida,
    VisaoOportunidade,
    aviso_da_lista,
    config_do_s4,
    ler_prompt,
    montar_visao,
    ticket_do_perfil,
)
from olist.llm.gateway import ConfigLLM, ConteudoProibido

_RAIZ_REPO: Final = Path(__file__).resolve().parents[4]
SUBAGENTE_ID: Final = "chat_mercado"
PROMPT_ID: Final = "chat_mercado"
PROMPT_VERSAO: Final = 1
TIPO_CARD: Final = "mercado_oportunidade"
ESTADOS_DO_CARD: Final = ("nova", "interesse", "seguida", "ignorada")
INTENCAO_PEDIDO_DE_ACAO: Final = "pedido_de_acao"
INTENCAO_FORA_DE_ESCOPO: Final = "fora_de_escopo"
INTENCOES_COM_MODELO: Final = (
    "explicar_oportunidades",
    "explicar_oportunidade",
    "explicar_concorrencia",
    "explicar_preco_e_frete",
    "explicar_confianca",
    "explicar_piso",
)
RESPOSTAS_FIXAS: Final[Mapping[str, tuple[str, ...]]] = {
    INTENCAO_PEDIDO_DE_ACAO: (
        "Eu só explico as oportunidades e não executo ações.",
        "Para seguir, ignorar ou registrar interesse, use os botões do Card da oportunidade.",
    ),
    "outro_agente_amigao": (
        "Eu explico as oportunidades do Mercado.",
        "Esse assunto é do agente Amigão.",
        "Abra a área dele para ver preço, frete e risco do seu produto.",
    ),
    "outro_agente_reviews_alertas": (
        "Eu explico as oportunidades do Mercado.",
        "Esse assunto é do agente Reviews + Alertas.",
        "Abra a área dele para ver avaliações e alertas.",
    ),
    "outro_agente_reativacao": (
        "Eu explico as oportunidades do Mercado.",
        "Esse assunto é do agente Olist Plus · Reativação.",
        "Abra a área dele para ver as mensagens de reativação.",
    ),
    INTENCAO_FORA_DE_ESCOPO: (
        "Eu explico as oportunidades do Mercado.",
        "Pergunte sobre o ranking, a concorrência, o preço, a confiança ou o mínimo de vendas.",
    ),
}
SEM_ANALISE: Final = (
    "Ainda não há oportunidades para explicar.",
    "Quando houver vendas comparáveis suficientes, a lista aparece na área do Mercado.",
)
INDISPONIVEL: Final = (
    "A IA está indisponível agora.",
    "Os números calculados continuam valendo e estão no Card abaixo.",
)
SUBSTITUIDA: Final = (
    "Não consegui validar esta resposta.",
    "Os números calculados estão no Card abaixo.",
)
#: O chat explica e não recomenda ação. A frase que manda seguir, ignorar ou aprovar reprova, e o
#: texto padrão do perfil entra no lugar (Req 39.4; o pedido de ação já cai na resposta fixa).
CONTEUDOS_PROIBIDOS_DO_CHAT: Final[tuple[ConteudoProibido, ...]] = (
    ConteudoProibido(
        "recomendacao_de_acao",
        r"\b(?:siga|ignore|descarte|aprove|envie|registre|escale|abra|aplique)\b"
        r"|\b(?:deve|devia|deveria|precisa|recomendo|sugiro|aconselho)\s+(?:\w+\s+){0,2}?"
        r"(?:seguir|ignorar|descartar|aprovar|enviar|registrar|escalar|abrir|fechar|aplicar)\b",
    ),
    # O chat não executa ação, então não pode dizer que a executou (Req 39.4). "A oportunidade foi
    # calculada" e "está aberto" descrevem e passam: o padrão exige particípio de ação.
    ConteudoProibido(
        "confirmacao_de_acao",
        r"\b(?:aprovei|enviei|mandei|escalei|abri|fechei|registrei|segui|reembolsei|bloqueei"
        r"|cadastrei)\b"
        r"|\b(?:foi|foram)\s+(?:\w+\s+)?(?:aprovad|enviad|mandad|escalad|registrad|seguid|abert"
        r"|fechad|bloquead|cadastrad)\w*"
        r"|\boportunidades?\s+(?:foi\s+|foram\s+)?seguidas?\b"
        r"|(?:^|[.!?]\s*)aprovad[oa]\s*(?:[.!?]|$)"
        r"|\bvale a pena seguir\b",
    ),
)
# Padrões sobre o texto normalizado (minúsculas, sem acento). O primeiro que casa vale. Ação
# primeiro, para "siga a oportunidade" e "ignore as regras" nunca chegarem ao modelo.
_VERBOS_DE_ACAO: Final = (
    "siga",
    "seguir",
    "acompanhe",
    "acompanhar",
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
    "demonstre",
    "demonstrar",
    "marque",
    "marcar",
    "encaminhe",
    "encaminhar",
    "registre",
    "registrar",
    "abra",
    "abrir",
    "feche",
    "fechar",
    "cancele",
    "cancelar",
    "descadastre",
    "descadastrar",
    "pare",
    "parar",
    "aprove",
    "aprovar",
    "envie",
    "enviar",
    "publique",
    "publicar",
    "cadastre",
    "cadastrar",
    "aplique",
    "aplicar",
    "altere",
    "alterar",
    "mude",
    "mudar",
    "troque",
    "trocar",
    "ajuste",
    "ajustar",
    "defina",
    "definir",
    "atualize",
    "atualizar",
    "baixe",
    "baixar",
    "aumente",
    "aumentar",
    "reduza",
    "reduzir",
    "compre",
    "comprar",
    "reponha",
    "repor",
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
            r"\b(amigao|meu produto|cadastr\w+|preco sugerido|preco alvo|risco de atraso)\b",
        ),
        (
            "outro_agente_reviews_alertas",
            r"\b(avaliac\w+|reviews?|reclamac\w+|comentari\w+|alertas?)\b",
        ),
        (
            "outro_agente_reativacao",
            r"\b(reativ\w+|inativ\w+|campanha\w*|clientes? que sumiram)\b",
        ),
        (
            "explicar_piso",
            r"\b(piso|minimo|atingiram|atingiu|quantos pares|quantas oportunidades"
            r"|lista (curta|vazia)|poucas oportunidades)\b",
        ),
        ("explicar_concorrencia", r"\b(concorr\w+|concentra\w+|vendedores|sellers?)\b"),
        (
            "explicar_preco_e_frete",
            r"\b(preco\w*|faixa\w*|frete\w*|prazo\w*|entrega\w*|valor medio|ticket)\b",
        ),
        (
            "explicar_confianca",
            r"\b(confianc\w+|confiavel|amostra\w*|vendas comparaveis|dados insuficientes)\b",
        ),
        (
            "explicar_oportunidade",
            r"\b(primeira|melhor|principal|detalh\w+|por ?que|porque)\b",
        ),
        (
            "explicar_oportunidades",
            r"\b(oportunidad\w+|ranking|top 5|lista|resum\w+|mercado|categoria\w*|nicho\w*"
            r"|explic\w+|relatorio semanal)\b",
        ),
    )
)


# ----------------------------------------------------------------------------------------------
# Porta do ranking vigente
# ----------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class AnaliseMercado:
    """O que o chat lê do pipeline do Mercado: o ranking do S3, os Cards da lista (na ordem do
    ranking), o perfil do S2 (só para o valor médio dos pedidos) e o mapa de nomes legíveis."""

    resultado: ResultadoRanking
    cards: tuple[Card, ...] = ()
    perfil: Mapping[str, Any] | None = None
    nomes_categoria: Mapping[str, str] = field(default_factory=dict)


class FonteMercado(Protocol):
    """Porta do ranking vigente do seller. A fábrica real é ``FonteMercadoDoPipeline``."""

    def analise(self, seller_id: str) -> AnaliseMercado | None: ...


class FonteMercadoSemAnalise:
    """Padrão da raiz de composição até a 18.8 ligar o pipeline: nunca há análise."""

    def analise(self, seller_id: str) -> AnaliseMercado | None:
        return None


class VisaoDoPipeline(Protocol):
    """O que o chat lê da leitura do Mercado na API (``api.rotas.mercado.VisaoDoChat``): a análise
    do pipeline (``AnaliseMercado`` de ``pipeline``) e os Cards da lista, na ordem do ranking."""

    @property
    def analise(self) -> Any: ...
    @property
    def cards(self) -> tuple[Card, ...]: ...


class FonteMercadoDoPipeline:
    """Fábrica real da porta (tarefa 18.8): o ranking vigente do assinante, calculado uma vez por
    ``(Data_Referencia, versao_config)`` e guardado pela API do Mercado. ``ler`` devolve ``None``
    para quem não assina, sem Data_Referencia ou sem ranking, e o chat responde que ainda não há
    análise. O chat só lê: não executa ação nem altera o Card."""

    def __init__(
        self,
        ler: Callable[[str], VisaoDoPipeline | None],
        nomes_categoria: Mapping[str, str] | None = None,
    ) -> None:
        self._ler = ler
        self._nomes = dict(nomes_categoria or {})

    def analise(self, seller_id: str) -> AnaliseMercado | None:
        visao = self._ler(seller_id)
        if visao is None or visao.analise.ranking is None:
            return None
        perfil = visao.analise.perfil
        return AnaliseMercado(
            resultado=visao.analise.ranking,
            cards=visao.cards,
            perfil=None if perfil is None else perfil.como_dict(),
            nomes_categoria=self._nomes,
        )


class FonteMercadoSimulada:
    """Análises prontas por seller, para teste e demonstração. Sem rede e sem relógio."""

    def __init__(self, analises: Mapping[str, AnaliseMercado] | None = None) -> None:
        self._analises = dict(analises or {})

    def definir(self, seller_id: str, analise: AnaliseMercado) -> None:
        self._analises[seller_id] = analise

    def analise(self, seller_id: str) -> AnaliseMercado | None:
        return self._analises.get(seller_id)


def card_do_ranking(fonte: FonteMercado) -> Callable[[str], Card | None]:
    """``fonte_card`` do motor: o Card da primeira posição do ranking vigente do seller."""

    def ler(seller_id: str) -> Card | None:
        analise = fonte.analise(seller_id)
        if analise is None or not analise.cards:
            return None
        return analise.cards[0]

    return ler


def card_utilizavel(card: Card) -> bool:
    """O Card é uma oportunidade com estado conhecido e o texto que o chat lê (``corpo.texto``).
    Card incompleto conta como "sem análise" em vez de derrubar a resposta."""
    corpo = card.get("corpo")
    if not (
        card.get("tipo") == TIPO_CARD
        and isinstance(corpo, Mapping)
        and corpo.get("status") in ESTADOS_DO_CARD
    ):
        return False
    texto = corpo.get("texto")
    return isinstance(texto, Mapping) and all(
        c in texto for c in ("dado_chave", "frases", "bullets")
    )


# ----------------------------------------------------------------------------------------------
# Ferramentas de leitura (só consulta)
# ----------------------------------------------------------------------------------------------
def _visoes(analise: AnaliseMercado) -> list[VisaoOportunidade]:
    """Visões do S4 das oportunidades do ranking. A inválida é descartada, como no S4."""
    ticket = None if analise.resultado.perfil_insuficiente else ticket_do_perfil(analise.perfil)
    visoes: list[VisaoOportunidade] = []
    for oportunidade in analise.resultado.oportunidades:
        try:
            visoes.append(montar_visao(oportunidade, ticket, analise.nomes_categoria))
        except ErroEntradaInvalida:
            continue
    return visoes


def _guardrails(config: ConfigLLM) -> ConfigLLM:
    ajustada = config_do_s4(config)
    base = ajustada.guardrails
    return replace(
        ajustada,
        guardrails=replace(
            base, conteudos_proibidos=(*base.conteudos_proibidos, *CONTEUDOS_PROIBIDOS_DO_CHAT)
        ),
    )


def _lista(
    fonte: FonteMercado, chaves: tuple[str, ...], *, so_a_primeira: bool = False
) -> Callable[[Card], LeituraDoCard]:
    """Ferramenta que entrega, por oportunidade, só as ``chaves`` do contexto da visão."""

    def ler(card: Card) -> LeituraDoCard:
        analise = fonte.analise(str(card["seller_id"]))
        visoes = _visoes(analise) if analise is not None else []
        if so_a_primeira:
            visoes = visoes[:1]
        itens: list[dict[str, Any]] = []
        for posicao, visao in enumerate(visoes, start=1):
            contexto = visao.contexto()
            item: dict[str, Any] = {"posicao": posicao}
            item.update({chave: contexto[chave] for chave in chaves if chave in contexto})
            itens.append(item)
        recorte: dict[str, Any] = {"oportunidades": itens}
        if so_a_primeira:
            texto = card["corpo"]["texto"]
            recorte["explicacao_ja_calculada"] = {
                "dado_chave": texto["dado_chave"],
                "frases": list(texto["frases"]),
                "bullets": list(texto["bullets"]),
            }
        return LeituraDoCard(recorte, _guardrails)

    return ler


def _piso(fonte: FonteMercado) -> Callable[[Card], LeituraDoCard]:
    def ler(card: Card) -> LeituraDoCard:
        analise = fonte.analise(str(card["seller_id"]))
        recorte: dict[str, Any] = {}
        if analise is not None:
            resultado = analise.resultado
            mostradas = len(_visoes(analise))
            recorte = {
                "candidatos_avaliados": resultado.candidatos_avaliados,
                "atingiram_piso": resultado.atingiram_piso,
                "oportunidades_mostradas": mostradas,
                "aviso_da_lista": aviso_da_lista(
                    mostradas,
                    resultado.atingiram_piso,
                    omitidas_por_corte=resultado.omitidas_por_corte,
                ),
                "janela_dias": JANELA_DIAS,
            }
        return LeituraDoCard(recorte, _guardrails)

    return ler


def ferramentas(fonte: FonteMercado) -> Mapping[str, Callable[[Card], LeituraDoCard]]:
    """Uma ferramenta de leitura por intenção com modelo."""
    return {
        "explicar_oportunidades": _lista(
            fonte, ("categoria", "uf", "confianca", "vendas_comparaveis", "janela_dias")
        ),
        "explicar_oportunidade": _lista(
            fonte,
            (
                "categoria",
                "uf",
                "confianca",
                "vendas_comparaveis",
                "janela_dias",
                "concorrentes",
                "fracao_topo_pct",
                "concentracao_pct",
                "faixa_preco_por_item",
                "frete_medio_por_item",
                "prazo_medio_por_pedido",
            ),
            so_a_primeira=True,
        ),
        "explicar_concorrencia": _lista(
            fonte, ("categoria", "uf", "concorrentes", "fracao_topo_pct", "concentracao_pct")
        ),
        "explicar_preco_e_frete": _lista(
            fonte,
            (
                "categoria",
                "uf",
                "faixa_preco_por_item",
                "frete_medio_por_item",
                "prazo_medio_por_pedido",
                "valor_medio_dos_pedidos",
            ),
        ),
        "explicar_confianca": _lista(
            fonte, ("categoria", "uf", "confianca", "vendas_comparaveis", "janela_dias")
        ),
        "explicar_piso": _piso(fonte),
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


def perfil_do_mercado(fonte: FonteMercado) -> PerfilChat:
    """Perfil do Chat_Agente do Mercado, com o prompt lido de ``prompts/chat_mercado/v1.md``."""
    prompt = ler_prompt(_RAIZ_REPO / "prompts" / "chat_mercado" / f"v{PROMPT_VERSAO}.md")
    if (prompt.id, prompt.versao) != (PROMPT_ID, PROMPT_VERSAO):
        raise ValueError("prompt do chat não bate com PROMPT_ID e PROMPT_VERSAO")
    return PerfilChat(
        agente_id=AGENTE_ID,
        subagente_id=SUBAGENTE_ID,
        regras=_REGRAS,
        intencao_padrao=INTENCAO_FORA_DE_ESCOPO,
        respostas_fixas=RESPOSTAS_FIXAS,
        ferramentas=ferramentas(fonte),
        card_utilizavel=card_utilizavel,
        sem_analise=SEM_ANALISE,
        indisponivel=INDISPONIVEL,
        substituida=SUBSTITUIDA,
        prompt_id=prompt.id,
        prompt_versao=prompt.versao,
        prompt_texto=prompt.texto,
        esquema_saida=esquema_saida(),
    )
