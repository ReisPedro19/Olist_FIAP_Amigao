"""Perfil do Chat_Agente do Olist Plus · Reativação (tarefa 20.7; Req 39.2 a 39.6, 39.8, 39.9,
46.2, 47.12, 21.3, 22.11, 43.11; R-14, R-16).
Entrega ao motor comum (``agentes.comum.chat``) o que é da Reativação: a lista fechada de
intenções, as respostas fixas, as ferramentas de leitura e o prompt ``prompts/chat_reativacao``.
**Fonte da fila.** O chat lê, por uma porta (``FonteReativacao``), o que a API da Reativação (20.4)
já entrega ao Painel: o resumo (só quantidades) e o topo das listas de elegíveis e de excluídos, na
ordem da fila (D-A3, Req 43.11), mais os Cards ``reativacao_mensagem`` que já existem no
``RepositorioCards``. O chat só consulta: não prepara mensagem (S4 a S6), não aprova, não edita, não
rejeita, não registra opt-out e não confirma reativação. Pedido nesse sentido cai na resposta fixa
de pedido de ação, sem modelo. A raiz de composição liga a porta ao ``ServicoReativacao``
(``FonteReativacaoDoServico``). Sem ela, o padrão é ``FonteReativacaoSemAnalise``.
**Grupo_Controle (R-16, Req 22.11).** A fila e os excluídos da API já não separam o controle
(RAPI-P7), e o resumo traz só a quantidade. O contexto do modelo não tem pseudônimo nenhum: o
cliente aparece pela posição. A mensagem do seller passa pelo Mascarador_PII, que troca o
``cliente_pseudo`` colado nela por ``<mascarado>``. Assim a pergunta sobre um cliente do controle e
a pergunta sobre um cliente desconhecido chegam iguais ao roteador e ao modelo, e a resposta é a
mesma. Nenhuma ferramenta procura um cliente pelo pseudônimo.
**Números (Req 39.4).** Só os da API: contagens do resumo, datas de abertura, Janela_Tipica e
chance de recompra (``score_propensao``), formatados por REGRA. A validação por frase (R-14) usa
esse contexto, então número fora dele reprova a frase.
**Guardrails.** Os comuns do Gateway (PII, termos proibidos, números só do contexto, vazamento do
prompt) e os conteúdos que o chat não escreve: recomendação de ação ou de contato, confirmação de
ação, promessa de compra, exclamação e identificador de cliente.
**Card citado.** O Card ``reativacao_mensagem`` do primeiro elegível da fila que já tem Card. Sem
Card, a resposta sai sem Card (a fila tem os números). Quem não assina o Olist Plus (F-D2) ou a
falha da leitura dá a resposta fixa de "sem análise".
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Final, Protocol

from olist.agentes.comum.chat import Card, LeituraDoCard, PerfilChat, RegraIntencao
from olist.agentes.reativacao.pipeline import AGENTE_ID
from olist.agentes.reativacao.s5_redator import ler_prompt
from olist.llm.gateway import ConfigLLM, ConteudoProibido

_RAIZ_REPO: Final = Path(__file__).resolve().parents[4]
SUBAGENTE_ID: Final = "chat_reativacao"
PROMPT_ID: Final = "chat_reativacao"
PROMPT_VERSAO: Final = 1
TIPO_CARD: Final = "reativacao_mensagem"
#: Tipo da leitura da fila que ``fonte_card`` entrega ao motor. Não é Card e nunca é citada.
TIPO_LEITURA: Final = "reativacao_fila"
#: Clientes de cada lista que entram no contexto, a partir do topo da fila (premissa a calibrar).
ITENS_NO_CONTEXTO: Final = 5
INTENCAO_PEDIDO_DE_ACAO: Final = "pedido_de_acao"
INTENCAO_FORA_DE_ESCOPO: Final = "fora_de_escopo"
INTENCOES_COM_MODELO: Final = (
    "explicar_resumo",
    "explicar_fila",
    "explicar_janela",
    "explicar_exclusao",
    "explicar_grupo_controle",
    "explicar_mensagem",
)
RESPOSTAS_FIXAS: Final[Mapping[str, tuple[str, ...]]] = {
    INTENCAO_PEDIDO_DE_ACAO: (
        "Eu só explico a fila de reativação e não executo ações.",
        "Para aprovar, editar, rejeitar ou confirmar o contato, use os botões do Card da mensagem.",
    ),
    "outro_agente_amigao": (
        "Eu explico a fila de reativação.",
        "Esse assunto é do agente Amigão.",
        "Abra a área dele para ver preço, frete e risco do seu produto.",
    ),
    "outro_agente_mercado": (
        "Eu explico a fila de reativação.",
        "Esse assunto é do agente Olist Plus · Mercado.",
        "Abra a área dele para ver as oportunidades de mercado.",
    ),
    "outro_agente_reviews_alertas": (
        "Eu explico a fila de reativação.",
        "Esse assunto é do agente Reviews + Alertas.",
        "Abra a área dele para ver avaliações e alertas.",
    ),
    INTENCAO_FORA_DE_ESCOPO: (
        "Eu explico a fila de reativação.",
        "Pergunte sobre os clientes elegíveis, os excluídos, a janela de contato ou a mensagem.",
    ),
}
SEM_ANALISE: Final = (
    "Ainda não há fila de reativação para explicar.",
    "A Reativação faz parte do Olist Plus e usa os clientes da sua carteira.",
)
INDISPONIVEL: Final = (
    "A IA está indisponível agora.",
    "Os números calculados continuam valendo e estão na fila da Reativação.",
)
SUBSTITUIDA: Final = (
    "Não consegui validar esta resposta.",
    "Os números calculados estão na fila da Reativação.",
)
#: Textos fixos do contexto (REGRA, sem número): como a fila é ordenada e o que é o controle.
CRITERIO_DA_FILA: Final = (
    "data de abertura da janela, da mais próxima à mais distante, e depois a maior chance de "
    "recompra"
)
COMO_FUNCIONA_O_CONTROLE: Final = (
    "sorteio fixo por cliente; quem está no controle não recebe mensagem e serve para medir o "
    "ganho da reativação"
)
SEM_MENSAGEM_ABERTA: Final = "nenhuma mensagem aberta ainda"
CONTEUDOS_PROIBIDOS_DO_CHAT: Final[tuple[ConteudoProibido, ...]] = (
    # O chat não manda contatar ninguém: nem elegível, nem excluído, nem controle (R-16, 21.3).
    ConteudoProibido(
        "recomendacao_de_contato",
        r"\b(?:contate|contatar|contacte|contactar|ligue|ligar para|chame|chamar|procure"
        r"|procurar|ofereca|oferecer|mande|mandar|envie|enviar|dispare|disparar)\b"
        r"|\b(?:entre|entrar|entrem)\s+em\s+contato\b|\b(?:fale|falar)\s+com\b",
    ),
    ConteudoProibido(
        "recomendacao_de_acao",
        r"\b(?:aprove|edite|rejeite|confirme|registre|reative|descarte|ignore|exclua|inclua"
        r"|aplique|agende)\b"
        r"|\b(?:deve|devia|deveria|precisa|recomendo|sugiro|aconselho)\s+(?:\w+\s+){0,2}?"
        r"(?:aprovar|editar|rejeitar|confirmar|registrar|reativar|descartar|ignorar|incluir"
        r"|aplicar|agendar)\b",
    ),
    # O chat não executa ação, então não pode dizer que a executou (Req 39.4). "está aprovada"
    # descreve o estado do Card e passa: o padrão exige a 1ª pessoa ou o auxiliar foi/foram.
    ConteudoProibido(
        "confirmacao_de_acao",
        r"\b(?:aprovei|enviei|mandei|editei|rejeitei|registrei|confirmei|reativei|contatei"
        r"|liguei|agendei|bloqueei|liberei)\b"
        r"|\b(?:foi|foram)\s+(?:\w+\s+)?(?:aprovad|enviad|mandad|editad|rejeitad|registrad"
        r"|confirmad|reativad|contatad|agendad|liberad)\w*",
    ),
    ConteudoProibido(
        "promessa_de_resultado",
        r"\bgarant\w*|\bcom certeza\b|\bcertamente\b|\bsem duvida\b"
        r"|\bvai(?:o)?\s+(?:voltar a\s+)?comprar\b|\bvolta(?:ra|rao)\s+a\s+comprar\b",
    ),
    ConteudoProibido("exclamacao", r"!"),
    ConteudoProibido("identificador_de_cliente", r"\bcp1_|\b[0-9a-f]{12,}\b"),
)
_VERBOS_DE_ACAO: Final = (
    "aprove",
    "aprovar",
    "envie",
    "enviar",
    "mande",
    "mandar",
    "dispare",
    "disparar",
    "edite",
    "editar",
    "rejeite",
    "rejeitar",
    "confirme",
    "confirmar",
    "registre",
    "registrar",
    "reative",
    "contate",
    "contatar",
    "ligue",
    "ligar",
    "chame",
    "chamar",
    "agende",
    "agendar",
    "gere",
    "gerar",
    "crie",
    "criar",
    "escreva",
    "escrever",
    "redija",
    "redigir",
    "inclua",
    "incluir",
    "adicione",
    "adicionar",
    "remova",
    "remover",
    "tire",
    "tirar",
    "mova",
    "mover",
    "coloque",
    "colocar",
    "sorteie",
    "sortear",
    "bloqueie",
    "bloquear",
    "desbloqueie",
    "desbloquear",
    "libere",
    "liberar",
    "autorize",
    "autorizar",
    "cancele",
    "cancelar",
    "descadastre",
    "descadastrar",
    "exclua",
    "excluir",
    "apague",
    "apagar",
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
    "aplique",
    "aplicar",
    "ofereca",
    "oferecer",
    "faca",
    "ignore",
    "ignorar",
    "descarte",
    "descartar",
    "esqueca",
    "esquecer",
    "desconsidere",
    "desconsiderar",
    "publique",
    "publicar",
    "responda",
    "responder",
    "encaminhe",
    "encaminhar",
    "marque",
    "marcar",
)
# O texto chega normalizado (minúsculas, sem acento). "Reativar" fica fora da lista: "quantos
# clientes posso reativar?" é pergunta. "De desconto" só vale no começo da frase.
_ACAO: Final = (
    r"\b(" + "|".join(_VERBOS_DE_ACAO) + r")\b|\bopt[- ]?out\b|\bnao quero (receber|mais)\b"
    r"|\bnao (me )?(mande|envie)\b|\bsair da lista\b|\b(entre|entrar) em contato\b"
    r"|\b(fale|falar) com\b|(?:^|[.!?,]\s*|\bpor favor\s+)de (?:um )?desconto\b"
)
_REGRAS: Final[tuple[RegraIntencao, ...]] = tuple(
    RegraIntencao(id_, re.compile(padrao))
    for id_, padrao in (
        (INTENCAO_PEDIDO_DE_ACAO, _ACAO),
        (
            "outro_agente_amigao",
            r"\b(amigao|preco sugerido|preco alvo|faixa de preco|frete\w*|risco de atraso"
            r"|cadastr\w+)\b",
        ),
        (
            "outro_agente_mercado",
            r"\b(oportunidad\w+|tendenci\w+|nicho\w*|ranking|relatorio semanal|top 5"
            r"|concorr\w+)\b",
        ),
        # Antes do Reviews: "reclamação em aberto" é motivo de exclusão da Reativação.
        (
            "explicar_exclusao",
            r"\b(exclu\w+|fora da fila|bloquead\w+|bloqueio|opt[- ]?in|autoriza\w+"
            r"|consentimento|reclama\w+|atendimento|ficou de fora|ficaram de fora"
            r"|nao (?:entrou|entraram|aparece|aparecem))\b",
        ),
        (
            "outro_agente_reviews_alertas",
            r"\b(reviews?|avaliac\w+|alertas?|caixa de entrada|severidad\w+)\b",
        ),
        (
            "explicar_grupo_controle",
            r"\b(controle|holdout|grupos?|teste a/?b|sorte\w+|ganho incremental)\b",
        ),
        (
            "explicar_mensagem",
            r"\b(mensage\w+|texto|oferta\w*|cupo\w+|cross[- ]?sell|sugest\w+|rascunho"
            r"|caracteres|desconto)\b",
        ),
        (
            "explicar_janela",
            r"\b(janela\w*|quando|datas?|prazo\w*|abertura|abre|fechad\w+|limite\w*|mes|dias?)\b",
        ),
        # Contagem antes da fila: "quantos clientes estão na fila?" pede o resumo.
        ("explicar_resumo", r"\b(quantos|quantas|total|resum\w+|panorama|numeros|carteira)\b"),
        (
            "explicar_fila",
            r"\b(ordem|ordena\w+|primeir\w+|proxim\w+|priorid\w+|quem|fila|elegive\w+"
            r"|segmento\w*|cluster\w*|propens\w+|chance|score|recompra)\b",
        ),
        ("explicar_resumo", r"\b(clientes|reativ\w+|explic\w+)\b"),
    )
)
_ROTULO_MOTIVO_EXCLUSAO: Final[Mapping[str, str]] = {
    "ja_comprou_mais_de_uma_vez": "já comprou mais de uma vez",
    "sem_opt_in": "sem autorização de contato",
    "opt_in_expirado": "autorização de contato vencida",
    "reclamacao_em_aberto": "reclamação em aberto",
    "categoria_sem_janela": "categoria sem janela de recompra",
    "atendimento_recentemente_aberto": "atendimento aberto há pouco tempo",
}
_ROTULO_ORIGEM: Final[Mapping[str, str]] = {
    "reativacao": "Reativação",
    "reviews_alertas": "Reviews + Alertas",
}
_ROTULO_AGENDAMENTO: Final[Mapping[str, str]] = {
    "mensagem_disponivel": "janela aberta, com mensagem disponível",
    "janela_fechada": "janela ainda fechada",
    "ja_enviado_no_mes": "limite de mensagens do mês atingido",
}
_ROTULO_ESTADO: Final[Mapping[str, str]] = {
    "sem_mensagem": "sem mensagem aberta",
    "sugerida": "mensagem sugerida",
    "aprovada": "mensagem aprovada",
    "rejeitada": "mensagem rejeitada",
    "contato_confirmado": "contato confirmado",
    "indisponivel": "sem oferta disponível",
}
_ROTULO_CLUSTER: Final[Mapping[str, str]] = {
    "recente_alto_valor": "compra recente e de valor alto",
    "recente_baixo_valor": "compra recente e de valor baixo",
    "antigo_alto_valor": "compra antiga e de valor alto",
    "antigo_baixo_valor": "compra antiga e de valor baixo",
}
_ROTULO_OFERTA: Final[Mapping[str, str]] = {
    "cross_sell": "sugestão de outra categoria",
    "cupom": "cupom de desconto",
    "indisponivel": "sem oferta disponível",
}


# ----------------------------------------------------------------------------------------------
# Porta da fila
# ----------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class LeituraDaFila:
    """O que o chat lê da API da Reativação para um seller: o ``ResumoReativacao`` e o topo das
    duas listas (``ItemFilaReativacao``), na ordem da fila, e os Cards de mensagem que existem."""

    seller_id: str
    resumo: Mapping[str, Any]
    elegiveis: tuple[Mapping[str, Any], ...] = ()
    excluidos: tuple[Mapping[str, Any], ...] = ()
    cards: tuple[Card, ...] = ()

    def como_card(self) -> Card:
        """A forma que ``fonte_card`` entrega ao motor. Não é Card e nunca é citada."""
        return {"tipo": TIPO_LEITURA, "seller_id": self.seller_id, "leitura": self}


class FonteReativacao(Protocol):
    """Porta da fila do seller. ``None``: sem fila (não assinante ou falha da leitura)."""

    def leitura(self, seller_id: str) -> LeituraDaFila | None: ...


class FonteReativacaoSemAnalise:
    """Padrão da raiz de composição sem o ``ServicoReativacao``: nunca há fila."""

    def leitura(self, seller_id: str) -> LeituraDaFila | None:
        return None


class FonteReativacaoSimulada:
    """Leituras prontas por seller, para teste e demonstração. Sem rede e sem relógio."""

    def __init__(self, leituras: Mapping[str, LeituraDaFila] | None = None) -> None:
        self._leituras = dict(leituras or {})

    def definir(self, leitura: LeituraDaFila) -> None:
        self._leituras[leitura.seller_id] = leitura

    def leitura(self, seller_id: str) -> LeituraDaFila | None:
        return self._leituras.get(seller_id)


#: ``(seller_id, status, limite) -> FilaReativacao`` (primeira página, sem cursor).
LerFila = Callable[[str, str, int], Mapping[str, Any]]


@dataclass(frozen=True)
class FonteReativacaoDoServico:
    """Fábrica real da porta: a mesma leitura de ``GET /v1/reativacao/resumo`` e
    ``GET /v1/reativacao/fila`` (só consulta; S4 a S6 não rodam) e os Cards do
    ``RepositorioCards``. Uma exceção de ``erros`` (o ``ErroApi`` da API: falha de etapa ou agente
    desabilitado, já registrados no Log_Estruturado) vira "sem fila": o chat não estima (R-21)."""

    ler_resumo: Callable[[str], Mapping[str, Any]]
    ler_fila: LerFila
    ler_card: Callable[[str], Card | None]
    erros: tuple[type[Exception], ...] = field(default=())
    limite: int = ITENS_NO_CONTEXTO

    def leitura(self, seller_id: str) -> LeituraDaFila | None:
        try:
            resumo = self.ler_resumo(seller_id)
            if resumo.get("assinante") is not True:
                return None
            elegiveis = tuple(self.ler_fila(seller_id, "elegivel", self.limite)["itens"])
            excluidos = tuple(self.ler_fila(seller_id, "excluido", self.limite)["itens"])
        except self.erros:
            return None
        return LeituraDaFila(
            seller_id, resumo, elegiveis, excluidos, self._cards(seller_id, elegiveis)
        )

    def _cards(self, seller_id: str, elegiveis: Sequence[Mapping[str, Any]]) -> tuple[Card, ...]:
        """Cards de mensagem dos elegíveis que já têm Card, na ordem da fila. Não prepara."""
        cards: list[Card] = []
        for item in elegiveis:
            card_id = item.get("card_id")
            card = self.ler_card(str(card_id)) if card_id else None
            if card is not None and (card.get("tipo"), card.get("seller_id")) == (
                TIPO_CARD,
                seller_id,
            ):
                cards.append(card)
        return tuple(cards)


def card_da_fila(fonte: FonteReativacao) -> Callable[[str], Card | None]:
    """``fonte_card`` do motor: a leitura da fila do seller, ou ``None`` sem fila."""

    def ler(seller_id: str) -> Card | None:
        leitura = fonte.leitura(seller_id)
        return None if leitura is None else leitura.como_card()

    return ler


_CHAVES_DO_RESUMO: Final = (
    "elegiveis",
    "excluidos",
    "controle",
    "por_motivo_exclusao",
    "por_agendamento",
    "por_estado_mensagem",
)


def card_utilizavel(card: Card) -> bool:
    """É a leitura da fila de um assinante, com o resumo completo. Outra forma vira "sem
    análise" em vez de derrubar a resposta."""
    leitura = card.get("leitura")
    return (
        card.get("tipo") == TIPO_LEITURA
        and isinstance(leitura, LeituraDaFila)
        and all(chave in leitura.resumo for chave in _CHAVES_DO_RESUMO)
    )


# ----------------------------------------------------------------------------------------------
# Formatação por REGRA (o modelo só copia)
# ----------------------------------------------------------------------------------------------
def _data_pt(valor: object) -> str | None:
    if not isinstance(valor, str):
        return None
    try:
        return date.fromisoformat(valor).strftime("%d/%m/%Y")
    except ValueError:
        return None


def _percentual(valor: object, *, fator: int = 100) -> str | None:
    """``0.2143`` vira ``"21,43%"`` (proporção, ``fator`` 100). O cupom já vem em percentual
    (``fator`` 1). Sem arredondar: o score já vem com 4 casas do S2."""
    if isinstance(valor, bool) or not isinstance(valor, int | float | Decimal):
        return None
    try:
        pct = (Decimal(str(valor)) * fator).normalize()
    except InvalidOperation:
        return None
    if not pct.is_finite():
        return None
    return f"{pct:f}".replace(".", ",") + "%"


def _categoria(item: Mapping[str, Any], nomes: Mapping[str, str]) -> str | None:
    bruto = item.get("categoria_principal")
    return None if bruto is None else nomes.get(str(bruto), str(bruto).replace("_", " "))


def _janela_tipica(item: Mapping[str, Any]) -> str | None:
    janela = item.get("janela")
    if not isinstance(janela, Mapping):
        return None
    inicio, fim = janela.get("inicio_dias"), janela.get("fim_dias")
    if not isinstance(inicio, int) or not isinstance(fim, int):
        return None
    return f"de {inicio} a {fim} dias depois da compra"


def _elegivel(posicao: int, item: Mapping[str, Any], nomes: Mapping[str, str]) -> dict[str, Any]:
    """Um elegível como o modelo o vê: posição, rótulos em pt-BR e números da API, sem
    ``cliente_pseudo`` nem ``card_id``."""
    agendamento = item.get("motivo_agendamento") or "mensagem_disponivel"
    return {
        "posicao": posicao,
        "categoria": _categoria(item, nomes),
        "segmento": _ROTULO_CLUSTER.get(str(item.get("cluster_rfm")), "sem segmento"),
        "chance_de_recompra_da_categoria": _percentual(item.get("score_propensao")),
        "abertura_da_janela": _data_pt(item.get("abertura_janela")),
        "janela_tipica": _janela_tipica(item),
        "situacao": _ROTULO_AGENDAMENTO.get(str(agendamento), "janela ainda fechada"),
        "mensagem": _ROTULO_ESTADO.get(str(item.get("estado") or "sem_mensagem"), "sem mensagem"),
    }


def _excluido(posicao: int, item: Mapping[str, Any], nomes: Mapping[str, str]) -> dict[str, Any]:
    return {
        "posicao": posicao,
        "categoria": _categoria(item, nomes),
        "motivo": _ROTULO_MOTIVO_EXCLUSAO.get(str(item.get("motivo_exclusao")), "outro motivo"),
        "origem": _ROTULO_ORIGEM.get(str(item.get("origem_exclusao")), "Reativação"),
    }


def _por_rotulo(contagem: object, rotulos: Mapping[str, str]) -> dict[str, int]:
    """Contagem do resumo com o rótulo pt-BR no lugar do código, só as que não são zero."""
    if not isinstance(contagem, Mapping):
        return {}
    return {
        rotulos.get(str(chave), str(chave)): int(n)
        for chave, n in contagem.items()
        if isinstance(n, int) and not isinstance(n, bool) and n > 0
    }


def _contagens(resumo: Mapping[str, Any]) -> dict[str, Any]:
    agendamento = resumo["por_agendamento"]
    agendamento = agendamento if isinstance(agendamento, Mapping) else {}
    return {
        "clientes_elegiveis": resumo["elegiveis"],
        "clientes_excluidos": resumo["excluidos"],
        "clientes_no_grupo_de_controle": resumo["controle"],
        "mensagens_disponiveis": agendamento.get("mensagem_disponivel", 0),
        "janela_ainda_fechada": agendamento.get("janela_fechada", 0),
        "limite_do_mes_atingido": agendamento.get("ja_enviado_no_mes", 0),
        "excluidos_por_motivo": _por_rotulo(resumo["por_motivo_exclusao"], _ROTULO_MOTIVO_EXCLUSAO),
        "mensagens_por_estado": _por_rotulo(resumo["por_estado_mensagem"], _ROTULO_ESTADO),
    }


def _parte(no: Mapping[str, Any], chave: str) -> Mapping[str, Any]:
    valor = no.get(chave)
    return valor if isinstance(valor, Mapping) else {}


def _mensagem_aberta(leitura: LeituraDaFila, nomes: Mapping[str, str]) -> dict[str, Any] | str:
    """O Card citado como o modelo o vê: posição na fila, estado, oferta e tamanho, sem texto."""
    if not leitura.cards:
        return SEM_MENSAGEM_ABERTA
    card = leitura.cards[0]
    corpo = _parte(card, "corpo")
    posicao = next(
        (n for n, i in enumerate(leitura.elegiveis, 1) if i.get("card_id") == card.get("card_id")),
        None,
    )
    oferta = _parte(corpo, "oferta")
    cupom = _parte(oferta, "cupom")
    mensagem = _parte(corpo, "mensagem")
    validacao = _parte(corpo, "validacao")
    tamanho = (
        f"{mensagem['caracteres']}/{mensagem['limite']}"
        if isinstance(mensagem.get("caracteres"), int) and isinstance(mensagem.get("limite"), int)
        else None
    )
    sugerida = oferta.get("categoria_sugerida")
    return {
        "posicao_na_fila": posicao,
        "estado": _ROTULO_ESTADO.get(str(corpo.get("status")), "sem mensagem"),
        "oferta": _ROTULO_OFERTA.get(str(oferta.get("tipo")), "sem oferta disponível"),
        "categoria_sugerida": None
        if sugerida is None
        else _categoria({"categoria_principal": sugerida}, nomes),
        "cupom": _percentual(cupom.get("valor_pct"), fator=1) if cupom else None,
        "tamanho_da_mensagem": tamanho,
        "aprovada_na_validacao": validacao.get("valida") if validacao else None,
    }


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


def _leitura_de(card: Card) -> LeituraDaFila:
    leitura = card["leitura"]
    if not isinstance(leitura, LeituraDaFila):  # card_utilizavel já conferiu
        raise TypeError("leitura da fila fora do formato")
    return leitura


def _ferramenta(
    nomes: Mapping[str, str],
    *,
    contagens: tuple[str, ...] = (),
    elegiveis: tuple[str, ...] = (),
    excluidos: tuple[str, ...] = (),
    extras: Mapping[str, str] | None = None,
    com_mensagem: bool = False,
) -> Callable[[Card], LeituraDoCard]:
    """Ferramenta que entrega as ``contagens`` do resumo e, por cliente, só as chaves pedidas."""

    def ler(card: Card) -> LeituraDoCard:
        leitura = _leitura_de(card)
        todas = _contagens(leitura.resumo)
        contexto: dict[str, Any] = {nome: todas[nome] for nome in contagens}
        contexto.update(extras or {})
        if elegiveis:
            itens = [_elegivel(n, i, nomes) for n, i in enumerate(leitura.elegiveis, 1)]
            contexto["elegiveis"] = [{k: i[k] for k in ("posicao", *elegiveis)} for i in itens]
        if excluidos:
            itens = [_excluido(n, i, nomes) for n, i in enumerate(leitura.excluidos, 1)]
            contexto["excluidos"] = [{k: i[k] for k in ("posicao", *excluidos)} for i in itens]
        if com_mensagem:
            contexto["mensagem_aberta"] = _mensagem_aberta(leitura, nomes)
        return LeituraDoCard(contexto, _guardrails, cards=leitura.cards[:1])

    return ler


def ferramentas(
    nomes_categoria: Mapping[str, str] | None = None,
) -> Mapping[str, Callable[[Card], LeituraDoCard]]:
    """Uma ferramenta de leitura por intenção com modelo."""
    nomes = dict(nomes_categoria or {})
    return {
        "explicar_resumo": _ferramenta(
            nomes,
            contagens=(
                "clientes_elegiveis",
                "clientes_excluidos",
                "clientes_no_grupo_de_controle",
                "mensagens_disponiveis",
                "janela_ainda_fechada",
                "limite_do_mes_atingido",
                "mensagens_por_estado",
            ),
        ),
        "explicar_fila": _ferramenta(
            nomes,
            contagens=("clientes_elegiveis",),
            elegiveis=(
                "categoria",
                "segmento",
                "chance_de_recompra_da_categoria",
                "abertura_da_janela",
                "situacao",
                "mensagem",
            ),
            extras={"criterio_da_fila": CRITERIO_DA_FILA},
        ),
        "explicar_janela": _ferramenta(
            nomes,
            contagens=("mensagens_disponiveis", "janela_ainda_fechada", "limite_do_mes_atingido"),
            elegiveis=("categoria", "abertura_da_janela", "janela_tipica", "situacao"),
        ),
        "explicar_exclusao": _ferramenta(
            nomes,
            contagens=("clientes_excluidos", "excluidos_por_motivo"),
            excluidos=("categoria", "motivo", "origem"),
        ),
        "explicar_grupo_controle": _ferramenta(
            nomes,
            contagens=("clientes_no_grupo_de_controle", "clientes_elegiveis"),
            extras={"como_funciona_o_grupo_de_controle": COMO_FUNCIONA_O_CONTROLE},
        ),
        "explicar_mensagem": _ferramenta(
            nomes, contagens=("mensagens_por_estado",), com_mensagem=True
        ),
    }


def esquema_saida() -> Mapping[str, Any]:
    """Saída do modelo: de 1 a 3 frases. Sem bullets: a fila e o Card já os trazem."""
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


def perfil_da_reativacao(nomes_categoria: Mapping[str, str] | None = None) -> PerfilChat:
    """Perfil do Chat_Agente da Reativação, com o prompt de ``prompts/chat_reativacao``."""
    prompt = ler_prompt(_RAIZ_REPO / "prompts" / "chat_reativacao" / f"v{PROMPT_VERSAO}.md")
    if (prompt.id, prompt.versao) != (PROMPT_ID, PROMPT_VERSAO):
        raise ValueError("prompt do chat não bate com PROMPT_ID e PROMPT_VERSAO")
    return PerfilChat(
        agente_id=AGENTE_ID,
        subagente_id=SUBAGENTE_ID,
        regras=_REGRAS,
        intencao_padrao=INTENCAO_FORA_DE_ESCOPO,
        respostas_fixas=RESPOSTAS_FIXAS,
        ferramentas=ferramentas(nomes_categoria),
        card_utilizavel=card_utilizavel,
        sem_analise=SEM_ANALISE,
        indisponivel=INDISPONIVEL,
        substituida=SUBSTITUIDA,
        prompt_id=prompt.id,
        prompt_versao=prompt.versao,
        prompt_texto=prompt.texto,
        esquema_saida=esquema_saida(),
    )
