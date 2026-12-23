"""Apoio dos testes do Serviço de Ações (tarefa 10.5): Cards de exemplo, repositórios em memória,
publicador falso e um validador de texto montado sobre os guardrails reais de ``olist.llm``.
Os Cards vêm dos sete exemplos de ``contratos/esquema_card/card.json``, todos do ``seller_001`` na
versão 3. Sem rede, sem credenciais e sem data atual: o instante é fixo.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from olist.api.montador_card import violacoes_do_card
from olist.llm.guardrails import ConfigGuardrails, validar_texto
from olist.nucleo.acoes import (
    EfeitoAcao,
    PublicadorCard,
    RepositorioAcoesEmMemoria,
    RepositorioCardsEmMemoria,
    RepositorioFeedbackEmMemoria,
    ResultadoValidacaoTexto,
    ServicoAcoes,
    ValidadorTexto,
)
from olist.nucleo.estados_card import acoes_permitidas, estado_do_corpo
from olist.observabilidade.log_estruturado import (
    EntradaLog,
    LogEstruturado,
    RepositorioLogEmMemoria,
)

RAIZ = Path(__file__).resolve().parents[2]
EXEMPLOS: list[dict[str, Any]] = json.loads(
    (RAIZ / "contratos" / "esquema_card" / "card.json").read_text(encoding="utf-8")
)["examples"]
INSTANTE = datetime(2018, 8, 20, 15, 30, tzinfo=UTC)
SELLER = "seller_001"
USUARIO = "seller:seller_001"

AMIGAO = "card-amigao-0001"
AMIGAO_SEM_PRECO = "card-amigao-0002"
AMIGAO_INVALIDO = "card-amigao-0003"
REVIEW = "card-review-0001"
REVIEW_ESCALADO = "card-review-0002"
MERCADO = "card-mercado-0001"
REATIVACAO = "card-reativacao-0001"
CARDS_DE_EXEMPLO = (
    AMIGAO,
    AMIGAO_SEM_PRECO,
    AMIGAO_INVALIDO,
    REVIEW,
    REVIEW_ESCALADO,
    MERCADO,
    REATIVACAO,
)
EMAIL = "fulano@exemplo.com"
TEXTO_BOM = "Olá. Lamentamos o ocorrido e já estamos cuidando do seu pedido."
UUIDS = [f"3f1c2d54-8a7e-4b0e-9d6a-1c2b3a4d5e{n:02d}" for n in range(60)]

RASCUNHO_NOVO: dict[str, Any] = {
    "rascunho_id": "rasc-0002",
    "versao": 2,
    "resumo": "Pedido atrasado, cliente aguardando retorno.",
    "resposta": "Olá. Estamos acompanhando o seu pedido e retornamos em breve.",
    "tom": "empatico",
    "checks": [],
    "status": "proposto",
}


def exemplo(card_id: str) -> dict[str, Any]:
    """Cópia do Card de exemplo ``card_id``."""
    for c in EXEMPLOS:
        if c["card_id"] == card_id:
            return copy.deepcopy(c)
    raise KeyError(card_id)


def recalcular(card: dict[str, Any]) -> dict[str, Any]:
    """Atualiza ``estado`` e ``acoes_permitidas`` de um Card montado à mão pelo teste."""
    tipo = card["tipo"]
    estado = estado_do_corpo(tipo, card["corpo"])
    card["estado"] = estado
    card["acoes_permitidas"] = acoes_permitidas(
        tipo, estado, card["corpo"], dados_insuficientes=card["dados_insuficientes"]
    )
    assert violacoes_do_card(card) == []
    return card


def validador_guardrails(
    *, tipo_card: str, texto: str, card: Mapping[str, Any] | None = None
) -> ResultadoValidacaoTexto:
    """Validador de texto do teste: os guardrails reais, com o limite de cada Validador."""
    reativacao = tipo_card == "reativacao_mensagem"
    config = ConfigGuardrails(
        termos_proibidos=("golpe",),
        max_frases=2 if reativacao else 4,
        max_caracteres_por_campo={"texto": 300} if reativacao else {},
    )
    resultado = validar_texto(texto, config=config)
    return ResultadoValidacaoTexto(resultado.aprovado, resultado.regras)


@dataclass
class PublicadorCardFalso:
    """Guarda o que o Serviço publica. ``falhar`` simula o SSE fora do ar."""

    publicados: list[dict[str, Any]] = field(default_factory=list)
    falhar: bool = False

    def card_atualizado(self, card: Any) -> None:
        if self.falhar:
            raise RuntimeError("SSE fora do ar, dado sensível cp1_" + "c" * 32)
        self.publicados.append(dict(card))


@dataclass
class Montagem:
    servico: ServicoAcoes
    cards: RepositorioCardsEmMemoria
    acoes: RepositorioAcoesEmMemoria
    feedback: RepositorioFeedbackEmMemoria
    publicador: PublicadorCardFalso
    repo_log: RepositorioLogEmMemoria

    def entradas(self, evento: str = "acao_registrada") -> list[EntradaLog]:
        return [e for e in self.repo_log.consultar() if e.evento == evento]

    def card(self, card_id: str) -> dict[str, Any]:
        atual = self.cards.obter(card_id)
        assert atual is not None
        return atual


def montar(
    *,
    cards: list[dict[str, Any]] | None = None,
    validador_texto: ValidadorTexto | None = validador_guardrails,
    efeitos: dict[str, EfeitoAcao] | None = None,
    validar_card: Any = violacoes_do_card,
    publicador_externo: PublicadorCard | None = None,
    instante: Callable[[], datetime] | None = None,
    janela_reversao: Callable[[], timedelta] | None = None,
) -> Montagem:
    repo_log = RepositorioLogEmMemoria()
    repo_cards = RepositorioCardsEmMemoria(cards if cards is not None else EXEMPLOS)
    repo_acoes = RepositorioAcoesEmMemoria()
    repo_feedback = RepositorioFeedbackEmMemoria()
    publicador = PublicadorCardFalso()
    servico = ServicoAcoes(
        cards=repo_cards,
        acoes=repo_acoes,
        feedback=repo_feedback,
        validar_card=validar_card,
        publicador=publicador_externo or publicador,
        log=LogEstruturado(repo_log, relogio=lambda: INSTANTE),
        instante=instante or (lambda: INSTANTE),
        janela_reversao=janela_reversao,
        validador_texto=validador_texto,
        efeitos=efeitos,
    )
    return Montagem(servico, repo_cards, repo_acoes, repo_feedback, publicador, repo_log)
