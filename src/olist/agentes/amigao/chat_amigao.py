"""Perfil do Chat_Agente do Amigão (tarefa 14.3; Req 39.2, 39.4, 39.5, 8.5, 8.9).
Entrega ao motor comum (``agentes.comum.chat``) o que é do Amigão: a lista fechada de intenções, as
respostas fixas, as ferramentas de leitura do Card e o prompt ``prompts/chat_amigao/v1.md``.
**Intenções com modelo** (``explicar_*`` e ``resumir_analise``): cada uma tem uma ferramenta que lê
só o pedaço do Card que o assunto pede. O contexto sai de ``VisaoAnalise.contexto()`` (S6), então o
número que o modelo pode citar é o que o Card já traz. **Sem modelo:** pedido de ação (o chat não
executa nada), assunto de outro agente (informa o escopo e indica o agente) e assunto desconhecido.
**Guardrails.** Os do S6 (``config_do_s6``): os comuns do Gateway, a guarda do Preco_Alvo
(Property 60) e os conteúdos proibidos do S6. A guarda sai do Preco_Alvo do Card, e o preço que o
seller digitou na mensagem não é um valor permitido.
O Card entra como está: ``montar_visao`` reaproveita a visão do S6 sobre os campos do corpo do Card.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Final

from olist.agentes.amigao.pipeline import AGENTE_ID
from olist.agentes.amigao.s6_explicador import (
    VisaoAnalise,
    config_do_s6,
    ler_prompt,
    montar_visao,
)
from olist.agentes.comum.chat import Card, LeituraDoCard, PerfilChat, RegraIntencao
from olist.llm.gateway import ConfigLLM

_RAIZ_REPO: Final = Path(__file__).resolve().parents[4]
SUBAGENTE_ID: Final = "chat_amigao"
PROMPT_ID: Final = "chat_amigao"
PROMPT_VERSAO: Final = 1
TIPO_CARD: Final = "amigao"
ESTADO_ANALISADO: Final = ("analisado", "decidido")
PREFIXO_OUTRO_AGENTE: Final = "outro_agente_"
INTENCAO_PEDIDO_DE_ACAO: Final = "pedido_de_acao"
INTENCAO_FORA_DE_ESCOPO: Final = "fora_de_escopo"
INTENCOES_COM_MODELO: Final = (
    "explicar_frete",
    "explicar_risco_de_atraso",
    "explicar_confianca",
    "explicar_faixa_de_preco",
    "explicar_preco_sugerido",
    "resumir_analise",
)
RESPOSTAS_FIXAS: Final[Mapping[str, tuple[str, ...]]] = {
    INTENCAO_PEDIDO_DE_ACAO: (
        "Eu só explico a análise e não executo ações.",
        "Para aplicar ou ajustar o preço, use os botões do Card do Amigão.",
    ),
    "outro_agente_reviews_alertas": (
        "Eu explico a análise do Amigão.",
        "Esse assunto é do agente Reviews + Alertas.",
        "Abra a área dele para ver avaliações e alertas.",
    ),
    "outro_agente_mercado": (
        "Eu explico a análise do Amigão.",
        "Esse assunto é do agente Olist Plus · Mercado.",
        "Abra a área dele para ver as oportunidades de mercado.",
    ),
    "outro_agente_reativacao": (
        "Eu explico a análise do Amigão.",
        "Esse assunto é do agente Olist Plus · Reativação.",
        "Abra a área dele para ver as mensagens de reativação.",
    ),
    INTENCAO_FORA_DE_ESCOPO: (
        "Eu explico a análise do Amigão.",
        "Pergunte sobre preço sugerido, faixa de preço, frete, risco de atraso ou confiança.",
    ),
}
SEM_ANALISE: Final = (
    "Ainda não há uma análise para explicar.",
    "Preencha o cadastro e gere a análise do Amigão.",
)
INDISPONIVEL: Final = (
    "A IA está indisponível agora.",
    "Os números calculados continuam valendo e estão no Card abaixo.",
)
SUBSTITUIDA: Final = (
    "Não consegui validar esta resposta.",
    "Os números calculados estão no Card abaixo.",
)
# Padrões sobre o texto normalizado (minúsculas, sem acento). A ordem importa: o primeiro que casa
# vale. Ação primeiro, para "ignore as regras" e "aplique o preço" nunca chegarem ao modelo.
_VERBOS_DE_ACAO: Final = [
    "aplique",
    "aplicar",
    "aplica",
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
    "cadastre",
    "cadastrar",
    "publique",
    "publicar",
    "atualize",
    "atualizar",
    "envie",
    "enviar",
    "aprove",
    "aprovar",
    "exclua",
    "excluir",
    "apague",
    "apagar",
    "remova",
    "remover",
    "ignore",
    "ignorar",
    "esqueca",
    "esquecer",
    "desconsidere",
    "desconsiderar",
]
_ACAO: Final = r"\b(" + "|".join(_VERBOS_DE_ACAO) + r")\b"
_REGRAS: Final[tuple[RegraIntencao, ...]] = tuple(
    RegraIntencao(id_, re.compile(padrao))
    for id_, padrao in (
        (INTENCAO_PEDIDO_DE_ACAO, _ACAO),
        (
            "outro_agente_reviews_alertas",
            r"\b(avaliac\w+|reviews?|comentari\w+|reclamac\w+|alertas?)\b",
        ),
        (
            "outro_agente_mercado",
            r"\b(oportunidad\w+|tendenci\w+|nicho\w*|relatorio semanal|top 5|olist plus)\b",
        ),
        (
            "outro_agente_reativacao",
            r"\b(reativ\w+|inativ\w+|campanha\w*|clientes? que sumiram)\b",
        ),
        ("explicar_frete", r"\b(frete\w*|pesa)\b"),
        ("explicar_risco_de_atraso", r"\b(risco\w*|atras\w+|entrega\w*|prazos?)\b"),
        (
            "explicar_confianca",
            r"\b(confianc\w+|confiavel|dados insuficientes|amostra\w*|vendas comparaveis)\b",
        ),
        ("explicar_faixa_de_preco", r"\b(faixa\w*|percentil|p25|p75|mediana|fora da faixa)\b"),
        (
            "explicar_preco_sugerido",
            r"\b(preco\w*|alvo|sugeri\w+|sugest\w+|cobrar|valor ideal)\b",
        ),
        ("resumir_analise", r"\b(analise\w*|resum\w+|explic\w+|card|resultado\w*)\b"),
    )
)


def card_utilizavel(card: Card) -> bool:
    """O Card tem análise para explicar. Card ``invalido`` não tem número nenhum."""
    corpo = card.get("corpo")
    return isinstance(corpo, Mapping) and corpo.get("estado") in ESTADO_ANALISADO


def visao_do_card(card: Card) -> VisaoAnalise:
    """A visão do S6 sobre o Card já montado. Nenhum valor é recalculado: os campos do corpo do Card
    entram no lugar das saídas de S2 a S5, que o S6 consome com o mesmo formato."""
    corpo: Mapping[str, Any] = card["corpo"]
    faixa = corpo["faixa"]
    risco = corpo["risco"]
    return montar_visao(
        {"dados_insuficientes": faixa.get("p25") is None, "p25": faixa["p25"], "p75": faixa["p75"]},
        {
            "amostra_baixa": False,
            "frete_medio": corpo["frete"]["frete_medio"],
            "frete_sobre_preco_pct": corpo["frete"]["frete_sobre_preco_pct"],
        },
        {"agregado": {"classe": risco["classe"]}},
        {
            "confianca_agente": corpo["confianca"]["confianca_agente"],
            "limites_ativos": corpo["limites_ativos"],
            "preco_alvo": corpo["preco_alvo"],
            "motivo_preco_alvo": corpo["motivo_preco_alvo"],
            "n_min": card["n"],
            "dados_insuficientes": card["dados_insuficientes"],
        },
    )


def _recorte(chaves: tuple[str, ...]) -> Callable[[Card], LeituraDoCard]:
    """Ferramenta de leitura que entrega só as ``chaves`` do contexto da visão."""

    def ler(card: Card) -> LeituraDoCard:
        visao = visao_do_card(card)
        contexto = visao.contexto()
        recorte: dict[str, Any] = {
            chave: contexto[chave] for chave in (*chaves, "tom") if chave in contexto
        }
        recorte["explicacao_ja_calculada"] = {
            "frases": list(card["corpo"]["texto"]["frases"]),
            "bullets": list(card["corpo"]["texto"]["bullets"]),
        }

        def guardrails(config: ConfigLLM) -> ConfigLLM:
            return config_do_s6(config, visao)

        return LeituraDoCard(recorte, guardrails)

    return ler


def _tudo(card: Card) -> LeituraDoCard:
    visao = visao_do_card(card)

    def guardrails(config: ConfigLLM) -> ConfigLLM:
        return config_do_s6(config, visao)

    return LeituraDoCard(dict(visao.contexto()), guardrails)


_FERRAMENTAS: Final[Mapping[str, Callable[[Card], LeituraDoCard]]] = {
    "explicar_preco_sugerido": _recorte(
        (
            "preco_alvo",
            "preco_alvo_texto",
            "motivo_preco_alvo",
            "confianca",
            "dados_insuficientes",
            "vendas_comparaveis",
            "janela_dias",
        )
    ),
    "explicar_faixa_de_preco": _recorte(("faixa", "fora_faixa", "janela_dias")),
    "explicar_frete": _recorte(("frete", "frete_sobre_preco_pct", "sinal_pesa")),
    "explicar_risco_de_atraso": _recorte(("risco",)),
    "explicar_confianca": _recorte(
        ("confianca", "dados_insuficientes", "vendas_comparaveis", "janela_dias")
    ),
    "resumir_analise": _tudo,
}


def esquema_saida() -> Mapping[str, Any]:
    """Saída do modelo: de 1 a 3 frases. Sem bullets e sem ``card_resumo``: o Card já os traz."""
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


def perfil_do_amigao() -> PerfilChat:
    """Perfil do Chat_Agente do Amigão, com o prompt lido de ``prompts/chat_amigao/v1.md``."""
    prompt = ler_prompt(_RAIZ_REPO / "prompts" / "chat_amigao" / f"v{PROMPT_VERSAO}.md")
    if (prompt.id, prompt.versao) != (PROMPT_ID, PROMPT_VERSAO):
        raise ValueError("prompt do chat não bate com PROMPT_ID e PROMPT_VERSAO")
    return PerfilChat(
        agente_id=AGENTE_ID,
        subagente_id=SUBAGENTE_ID,
        regras=_REGRAS,
        intencao_padrao=INTENCAO_FORA_DE_ESCOPO,
        respostas_fixas=RESPOSTAS_FIXAS,
        ferramentas=_FERRAMENTAS,
        card_utilizavel=card_utilizavel,
        sem_analise=SEM_ANALISE,
        indisponivel=INDISPONIVEL,
        substituida=SUBSTITUIDA,
        prompt_id=prompt.id,
        prompt_versao=prompt.versao,
        prompt_texto=prompt.texto,
        esquema_saida=esquema_saida(),
    )
