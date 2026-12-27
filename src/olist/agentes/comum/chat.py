"""Chat_Agente: motor comum do chat dos agentes (tarefa 14.3; Req 39.2 a 39.6, 39.8, 39.9, 47.2,
47.12; R-14).

O motor não conhece o assunto de um agente. Cada agente entrega um ``PerfilChat``
(``agentes/<agente>/chat_<agente>.py``) com a lista fechada de intenções, as respostas fixas, as
ferramentas de leitura e o prompt versionado. A cadeia de uma mensagem é esta:

1. **Mascarador_PII** (Req 39.6, 47.12). A mensagem é texto de terceiro: passa pelo mascarador com
   limite de tamanho (achado 1 da revisão de segurança da Sprint 2) antes de tudo. A mensagem
   original não é guardada nem aparece no log, em exceção ou na resposta.
2. **Roteador de intenção por REGRA**, sem LLM (Req 39.2, 39.5). Padrões sobre o texto mascarado,
   sem acento e em minúsculas, em ordem: o primeiro que casa vale. Pedido de ação, assunto de outro
   agente e assunto desconhecido têm resposta fixa em pt-BR, com o escopo do agente e o agente
   adequado, e o modelo não é chamado.
3. **Ferramentas de leitura.** Só leem o Card já calculado (``fonte_card``). O chat não executa
   ação, não calcula número de negócio e não muda o Preco_Alvo (Req 39.4). Sem análise, a resposta
   é fixa. Quando a análise do agente não é um Card (a fila da Reativação), ``fonte_card`` devolve
   a leitura da análise, e a ferramenta diz em ``LeituraDoCard.cards`` quais Cards citar.
4. **Gateway_LLM** com ``tarefa = explicar``. A mensagem vai ao prompt só em ``textos_terceiros``
   (bloco delimitado e marcado como dado) e a requisição leva ``contem_texto_de_cliente=True``.
   **Classificação do fluxo: ``dado_sensivel``, sempre.** O Gateway degrada
   ``contem_texto_de_cliente`` sem ``dado_sensivel`` (achado 13), e a configuração do Amigão é
   ``normal``. O chat então força ``dado_sensivel`` sobre a configuração do agente: só
   Perfis_Locais atendem, e a mensagem nunca vai a modelo externo. É a opção mais restritiva e a
   que não depende de aviso na tela. A decisão D9 do encarregado (achados 11 e 14) segue pendente:
   se ele aceitar perfil externo com aviso, a mudança é trocar ``CLASSIFICACAO_DO_CHAT``
   (``docs/governanca/decisoes-agentes.md``, seção 8.2).
5. **Validação por frase (R-14).** O Gateway devolve a saída já validada por inteiro. Mesmo assim
   cada frase passa de novo pelos guardrails do agente (os comuns e os do perfil, como a guarda do
   Preco_Alvo do Amigão) **antes** de ser entregue. A primeira reprovada encerra a resposta: as
   frases anteriores, já aprovadas, saem em ``chat.delta`` e o fim traz ``substituido = True`` com
   o texto padrão do perfil, que vale no lugar da bolha. A frase reprovada nunca sai.
6. **Degradação (Req 39.8).** Gateway degradado (IA desligada, orçamento, cadeia esgotada, sem
   perfil local) vira a mensagem de indisponibilidade, com o Card de números calculados junto.

**Log (Req 39.9).** Cada mensagem e cada resposta geram um evento no Log_Estruturado só com
metadados: intenção, tamanho, se havia PII mascarada, frases enviadas e reprovadas, nomes das
regras reprovadas, perfil e Cards. O texto da mensagem e o da resposta ficam de fora, de propósito.

Sem rede, sem data atual (a Data_Referencia vem de ``data_referencia``) e sem dependência nova.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any, Final, Protocol

from olist.agentes.comum.mascarador_pii import MASCARA, mascarar_texto
from olist.llm.gateway import (
    CLASSIFICACAO_SENSIVEL,
    MOTIVO_SAIDA_INVALIDA,
    ConfigLLM,
    RequisicaoLLM,
    RespostaLLM,
    validar_texto,
)
from olist.observabilidade.log_estruturado import LogEstruturado

#: Tamanho máximo da mensagem, em caracteres. Premissa a calibrar (achado 1: sem limite, o
#: Mascarador seria um ponto de DoS). Acima disso a rota responde 400 e o mascarador, por defesa em
#: profundidade, devolve só a máscara.
MAX_MENSAGEM: Final = 1000
#: Fluxo do chat (ver o docstring do módulo, item 4).
CLASSIFICACAO_DO_CHAT: Final = CLASSIFICACAO_SENSIVEL
TAREFA: Final = "explicar"
CAMPO_MENSAGEM: Final = "mensagem_do_seller"
EVENTO_MENSAGEM: Final = "chat_mensagem"
EVENTO_RESPOSTA: Final = "chat_resposta"
#: Evento de fallback do Gateway (``olist.llm.fallback.EVENTO_FALLBACK``; um teste confere).
EVENTO_FALLBACK_DO_GATEWAY: Final = "llm_fallback"
DESTINO_TEXTO_PADRAO: Final = "texto_padrao"
_FIM_DE_FRASE: Final = re.compile(r"(?<=[.!?])\s+")
Card = Mapping[str, Any]


class GatewayDoChat(Protocol):
    """O que o chat usa do ``GatewayLLM``."""

    def completar(self, req: RequisicaoLLM, config: ConfigLLM) -> RespostaLLM: ...


def normalizar_mensagem(texto: str) -> str:
    """Minúsculas e sem acento, para o roteador casar "preço" com ``preco``."""
    base = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(c for c in base if not unicodedata.combining(c))


def dividir_em_frases(texto: str) -> list[str]:
    """Frases do texto, cortadas depois de ``.``, ``!`` ou ``?`` seguidos de espaço. Um número como
    ``1.234,50`` não tem espaço depois do ponto e fica inteiro."""
    return [f for f in (p.strip() for p in _FIM_DE_FRASE.split(texto.strip())) if f]


@dataclass(frozen=True)
class RegraIntencao:
    """Uma intenção da lista fechada e o padrão que a reconhece (texto normalizado)."""

    id: str
    padrao: re.Pattern[str]


@dataclass(frozen=True)
class LeituraDoCard:
    """Resultado de uma ferramenta de leitura: o contexto estruturado para o Gateway e a função que
    acrescenta à configuração os guardrails do agente para este Card (guarda do Preco_Alvo etc.)."""

    contexto: Mapping[str, Any]
    guardrails: Callable[[ConfigLLM], ConfigLLM]
    #: Texto de terceiro que a ferramenta lê do Card (a mensagem de um cliente, por exemplo), por
    #: nome de campo. O motor o mascara de novo e o entrega ao Gateway só como dado delimitado
    #: (Req 21.7, 47.2). Nunca vai ao ``contexto``. Nome igual ao da mensagem do seller é erro.
    textos_terceiros: Mapping[str, str] = field(default_factory=dict)
    #: Cards citados junto à resposta. ``None`` cita o Card lido (Amigão, Mercado, Reviews). A
    #: Reativação lê a fila, que não é Card, e cita o Card de mensagem que já existe (tarefa 20.7).
    cards: tuple[Card, ...] | None = None


Ferramenta = Callable[[Card], LeituraDoCard]


@dataclass(frozen=True)
class PerfilChat:
    """O que o motor precisa saber de um agente."""

    agente_id: str
    subagente_id: str
    #: Regras em ordem de prioridade. O primeiro padrão que casa decide a intenção.
    regras: tuple[RegraIntencao, ...]
    #: Intenção sem regra casada. Precisa ter resposta fixa.
    intencao_padrao: str
    #: Intenção sem modelo: frases fixas em pt-BR.
    respostas_fixas: Mapping[str, tuple[str, ...]]
    #: Intenção com modelo: ferramenta de leitura do Card.
    ferramentas: Mapping[str, Ferramenta]
    card_utilizavel: Callable[[Card], bool]
    sem_analise: tuple[str, ...]
    indisponivel: tuple[str, ...]
    substituida: tuple[str, ...]
    prompt_id: str
    prompt_versao: int
    prompt_texto: str = field(repr=False)
    esquema_saida: Mapping[str, Any] = field(repr=False)

    def __post_init__(self) -> None:
        if self.intencao_padrao not in self.respostas_fixas:
            raise ValueError("a intenção padrão precisa ter resposta fixa")
        ids = [r.id for r in self.regras]
        conhecidas = set(self.respostas_fixas) | set(self.ferramentas)
        if set(self.respostas_fixas) & set(self.ferramentas):
            raise ValueError("intenção com resposta fixa e com ferramenta ao mesmo tempo")
        if not set(ids) <= conhecidas:
            raise ValueError("regra para intenção sem resposta fixa nem ferramenta")


@dataclass(frozen=True)
class FallbackOcorrido:
    """Passo da Cadeia_Fallback, para o evento ``fallback.ocorrido``. ``destino`` é ``None`` quando
    a cadeia se esgotou e entrou o Texto_Padrao."""

    origem: str
    destino: str | None
    motivo: str


@dataclass(frozen=True)
class RespostaChat:
    """Resposta pronta para virar eventos: ``frases`` em ``chat.delta``, o resto em ``chat.fim``."""

    correlacao: str
    intencao: str
    frases: tuple[str, ...]
    texto_final: str
    substituido: bool = False
    cards: tuple[Card, ...] = ()
    perfil: str | None = None
    fallback: bool = False
    fallbacks: tuple[FallbackOcorrido, ...] = ()


def _fallbacks_de(resposta: RespostaLLM) -> tuple[FallbackOcorrido, ...]:
    passos: list[FallbackOcorrido] = []
    for evento in resposta.eventos:
        if evento.evento != EVENTO_FALLBACK_DO_GATEWAY:
            continue
        destino = evento.detalhes.get("destino")
        passos.append(
            FallbackOcorrido(
                str(evento.detalhes.get("origem", "")),
                None if destino in (None, DESTINO_TEXTO_PADRAO) else str(destino),
                str(evento.detalhes.get("motivo", "")),
            )
        )
    return tuple(passos)


class ChatAgente:
    """Responde a uma mensagem do seller sobre o resultado do agente (Req 39)."""

    #: Limite de caracteres da mensagem, que a rota confere antes de abrir o stream.
    max_mensagem: int = MAX_MENSAGEM

    def __init__(
        self,
        perfil: PerfilChat,
        *,
        gateway: GatewayDoChat,
        configuracao: Callable[[], tuple[int, ConfigLLM]],
        fonte_card: Callable[[str], Card | None],
        log: LogEstruturado,
        data_referencia: Callable[[], date],
    ) -> None:
        """``configuracao`` devolve ``(versao_config, ConfigLLM)`` do agente, lidos uma vez por
        mensagem (Req 30.7). ``fonte_card`` devolve o Card atual do seller, ou ``None``."""
        self._perfil = perfil
        self._gateway = gateway
        self._configuracao = configuracao
        self._fonte_card = fonte_card
        self._log = log
        self._data_referencia = data_referencia

    # ------------------------------------------------------------------ roteador
    def rotear(self, mensagem_mascarada: str) -> str:
        """Intenção da mensagem, por REGRA (Req 39.2, 39.5). Sem modelo."""
        texto = normalizar_mensagem(mensagem_mascarada)
        for regra in self._perfil.regras:
            if regra.padrao.search(texto):
                return regra.id
        return self._perfil.intencao_padrao

    # ------------------------------------------------------------------ resposta
    def responder(self, *, seller_id: str, mensagem: str, correlacao: str) -> RespostaChat:
        """Resposta à ``mensagem`` de ``seller_id``. Nunca levanta por falha do modelo."""
        perfil = self._perfil
        mascarada = mascarar_texto(mensagem, max_caracteres=MAX_MENSAGEM)
        intencao = self.rotear(mascarada)
        versao_config, config = self._configuracao()
        self._log.registrar(
            correlacao=correlacao,
            evento=EVENTO_MENSAGEM,
            agente=perfil.agente_id,
            versao_config=versao_config,
            detalhes={
                "intencao": intencao,
                "caracteres": len(mascarada),
                "pii_mascarada": MASCARA in mascarada,
            },
        )
        resposta = self._montar(seller_id, mascarada, intencao, config, correlacao=correlacao)
        self._log.registrar(
            correlacao=correlacao,
            evento=EVENTO_RESPOSTA,
            agente=perfil.agente_id,
            versao_config=versao_config,
            resultado={
                "intencao": intencao,
                "frases_enviadas": len(resposta.frases),
                "substituido": resposta.substituido,
                "perfil": resposta.perfil,
                "fallback": resposta.fallback,
                "cards": [str(c.get("card_id")) for c in resposta.cards],
                "caracteres": len(resposta.texto_final),
            },
        )
        return resposta

    def _fixa(
        self,
        correlacao: str,
        intencao: str,
        frases: tuple[str, ...],
        *,
        cards: tuple[Card, ...] = (),
    ) -> RespostaChat:
        return RespostaChat(correlacao, intencao, frases, " ".join(frases), cards=cards)

    def _montar(
        self,
        seller_id: str,
        mascarada: str,
        intencao: str,
        config: ConfigLLM,
        *,
        correlacao: str,
    ) -> RespostaChat:
        perfil = self._perfil
        fixa = perfil.respostas_fixas.get(intencao)
        if fixa is not None:
            return self._fixa(correlacao, intencao, fixa)
        card = self._fonte_card(seller_id)
        if card is None or not perfil.card_utilizavel(card):
            return self._fixa(correlacao, intencao, perfil.sem_analise)
        leitura = perfil.ferramentas[intencao](card)
        citados = (card,) if leitura.cards is None else leitura.cards
        # Texto de terceiro: o fluxo é sempre dado_sensivel (ver o docstring do módulo).
        configurada = leitura.guardrails(replace(config, classificacao_dado=CLASSIFICACAO_DO_CHAT))
        requisicao = RequisicaoLLM(
            agente_id=perfil.agente_id,
            subagente_id=perfil.subagente_id,
            tarefa=TAREFA,
            contexto={**leitura.contexto, "intencao": intencao},
            data_referencia=self._data_referencia(),
            esquema_saida=perfil.esquema_saida,
            textos_terceiros={
                **{
                    nome: mascarar_texto(texto, max_caracteres=MAX_MENSAGEM)
                    for nome, texto in leitura.textos_terceiros.items()
                    if nome != CAMPO_MENSAGEM
                },
                CAMPO_MENSAGEM: mascarada,
            },
            correlacao=correlacao,
            contem_texto_de_cliente=True,
            prompt_id=perfil.prompt_id,
            prompt_versao=perfil.prompt_versao,
            instrucoes=perfil.prompt_texto,
        )
        gateway = self._gateway.completar(requisicao, configurada)
        if gateway.degradado and gateway.motivo_degradacao == MOTIVO_SAIDA_INVALIDA:
            # A saída do modelo reprovou na validação do Gateway: não é falta de IA (Req 39.4).
            return replace(
                self._fixa(correlacao, intencao, perfil.substituida, cards=citados),
                substituido=True,
                fallbacks=_fallbacks_de(gateway),
            )
        if gateway.degradado:
            return replace(
                self._fixa(correlacao, intencao, perfil.indisponivel, cards=citados),
                fallbacks=_fallbacks_de(gateway),
            )
        return self._validar_por_frase(
            correlacao, intencao, citados, gateway, requisicao.contexto, configurada
        )

    def _validar_por_frase(
        self,
        correlacao: str,
        intencao: str,
        citados: tuple[Card, ...],
        gateway: RespostaLLM,
        contexto: Mapping[str, Any],
        config: ConfigLLM,
    ) -> RespostaChat:
        """R-14: cada frase passa pelos guardrails antes de sair. A primeira reprovada encerra."""
        perfil = self._perfil
        guardrails = replace(config.guardrails, instrucoes_protegidas=perfil.prompt_texto)
        frases = self._frases_do_modelo(gateway.saida)
        aprovadas: list[str] = []
        reprovada = frases is None
        regras: tuple[str, ...] = ("saida_fora_do_formato",) if frases is None else ()
        for frase in frases or ():
            resultado = validar_texto(frase, contexto, guardrails, campo="frases")
            if not resultado.aprovado:
                reprovada = True
                regras = resultado.regras
                break
            aprovadas.append(frase)
        fallbacks = _fallbacks_de(gateway)
        if reprovada or not aprovadas:
            self._log.registrar(
                correlacao=correlacao,
                evento="chat_frase_reprovada",
                agente=perfil.agente_id,
                resultado={
                    "intencao": intencao,
                    "regras": list(regras),
                    "frases_aprovadas_antes": len(aprovadas),
                },
            )
            return RespostaChat(
                correlacao,
                intencao,
                tuple(aprovadas),
                " ".join(perfil.substituida),
                substituido=True,
                cards=citados,
                perfil=gateway.perfil_usado,
                fallback=gateway.fallback,
                fallbacks=fallbacks,
            )
        return RespostaChat(
            correlacao,
            intencao,
            tuple(aprovadas),
            " ".join(aprovadas),
            cards=citados,
            perfil=gateway.perfil_usado,
            fallback=gateway.fallback,
            fallbacks=fallbacks,
        )

    @staticmethod
    def _frases_do_modelo(saida: Any) -> list[str] | None:
        """Frases da saída do modelo (``{"frases": [...]}``), ou ``None`` em outro formato."""
        bruto = saida.get("frases") if isinstance(saida, Mapping) else None
        if not isinstance(bruto, list) or not all(isinstance(t, str) for t in bruto):
            return None
        return [frase for texto in bruto for frase in dividir_em_frases(texto)]
