"""Ações do Amigão sobre o Card: aplicar, ajustar, ignorar e o "Cancelar" do modal (tarefa 13.4).

Requisitos: 9.2, 9.4, 9.7, 9.8, 40.13, 20.3, 20.10 e 23.4.

O Serviço de Ações (``nucleo.acoes``) é quem recebe ``POST /v1/acoes`` e garante a idempotência por
``id_acao``, a versão do Card, o dono, ``acoes_permitidas`` e a transição ``analisado`` para
``decidido`` (``contratos/esquema_card/ciclo_de_vida.json``). Este módulo traz o que é próprio do
Amigão, como efeitos que o Serviço chama depois de todas essas validações e antes de gravar o Card.
Cada efeito confere se o Card e o pedido fazem sentido para a ação e devolve os campos que o
Serviço junta à entrada ``acao_registrada`` do Log_Estruturado (Req 9.4, 9.8). Eles não mudam o
Card: quem grava ``corpo.decisao`` é a máquina de estados (``estados_card.aplicar_acao``).

**Camadas (ADR-003).** ``agentes`` não importa ``nucleo``, então o contexto do efeito é descrito por
``Protocol`` (o ``ContextoEfeito`` do Serviço o satisfaz) e o resultado é um tipo daqui. A raiz de
composição liga os efeitos à porta ``EfeitoAcao`` (``composicao.acoes``).

**Nomes (N3).** O verificador de ``test_camadas.py`` barra função com verbo de escrita e alvo
preço (``aplicar`` e ``preco``). Os efeitos se chamam ``registrar_*`` porque só registram a decisão
do seller: nenhum preço é aplicado em lugar nenhum. O tipo da ação segue ``aplicar_preco_sugerido``
(contrato, só como texto).

**O que cada ação faz.**

- ``aplicar_preco_sugerido``: o preço final é o Preco_Alvo do Card, nunca um valor do pedido. O
  Painel só envia a ação depois de o seller confirmar no modal (Req 9.2, 40.4, 40.5), e o efeito
  recusa pedido com ``payload.preco`` ou sem Preco_Alvo. Nada é gravado no cadastro: o Card só
  registra a decisão e o Painel preenche o campo, que continua editável (Req 9.7).
- ``ajustar_preco``: o preço é o que o seller informou (positivo, com duas casas). Ele vira
  ``decisao.preco_final`` e **nunca** o Preco_Alvo, que continua sendo o do SQL do S2. Fora da
  faixa p25 a p75, o Amigão só registra isso, sem insistir (Req 23.4).
- ``ignorar_recomendacao``: registra a decisão sem preço.
- ``cancelar_preco_sugerido`` (função abaixo): é só o "Cancelar" do modal (ADR-005). Não é tipo
  público de ``POST /v1/acoes``. Registra o cancelamento no log (Req 40.13) e devolve o Card
  como está, sem mudar estado nem ``versao_card``, e o preço do seller fica como estava (Req 40.6).

**Independência do Preco_Alvo (Req 20.3, 20.10).** Nenhum sinal entra aqui nem no pipeline: o
``log_de_jornada`` só vira log e o ``padrao_recorrente`` vai à Fila de Análise Humana. O Preco_Alvo
só vem de ``corpo.preco_alvo``, calculado pelo S2 em SQL.

**N3 (Req 48.9).** Nada é enviado ao cliente, e nenhum preço é aplicado em sistema externo. Os
campos do log são valores sem texto livre do seller e sem PII.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Final, Protocol

from olist.observabilidade.log_estruturado import LogEstruturado

TIPO_CARD: Final = "amigao"
ESTADO_ANALISADO: Final = "analisado"
EVENTO_CANCELAMENTO: Final = "preco_sugerido_cancelado"
ACAO_APLICAR: Final = "aplicar_preco_sugerido"
ACAO_AJUSTAR: Final = "ajustar_preco"
ACAO_IGNORAR: Final = "ignorar_recomendacao"
ACAO_CANCELAR: Final = "cancelar_preco_sugerido"
_PADRAO_DECIMAL: Final = re.compile(r"^\d+\.\d{2}$")

Card = dict[str, Any]


class ErroAcaoAmigao(Exception):
    """Defeito de quem chamou: o Serviço de Ações já valida estado, dono e payload antes do efeito,
    então chegar aqui com um Card ou pedido incoerente é erro de programa, não do seller. Sobe como
    erro interno (``ERRO_INTERNO``) e o Card não muda."""


class PayloadDoEfeito(Protocol):
    @property
    def preco(self) -> str | None: ...


class ContextoDoEfeito(Protocol):
    """O que o efeito enxerga. O ``ContextoEfeito`` do Serviço de Ações satisfaz este formato."""

    @property
    def card(self) -> Mapping[str, Any]: ...

    @property
    def payload(self) -> PayloadDoEfeito: ...


@dataclass(frozen=True)
class EfeitoDoAmigao:
    """``detalhes_log``: campos que entram em ``acao_registrada``, só valores sem texto livre."""

    detalhes_log: Mapping[str, Any]


EfeitoAmigao = Callable[[ContextoDoEfeito], EfeitoDoAmigao]


def _corpo_analisado(card: Mapping[str, Any]) -> Mapping[str, Any]:
    corpo = card.get("corpo")
    if (
        card.get("tipo") != TIPO_CARD
        or not isinstance(corpo, Mapping)
        or corpo.get("estado") != ESTADO_ANALISADO
    ):
        raise ErroAcaoAmigao("a ação do Amigão pede um Card amigao em analisado")
    return corpo


def _decimal(valor: object) -> Decimal | None:
    if isinstance(valor, bool) or not isinstance(valor, str | int | float | Decimal):
        return None
    try:
        return Decimal(str(valor))
    except InvalidOperation:
        return None


def _fora_da_faixa(card: Mapping[str, Any], preco: Decimal) -> bool | None:
    """Preço fora de p25 a p75 dos últimos 90 dias. ``None`` sem faixa (dados insuficientes)."""
    faixa = card["corpo"].get("faixa")
    if card.get("dados_insuficientes") or not isinstance(faixa, Mapping):
        return None
    p25, p75 = _decimal(faixa.get("p25")), _decimal(faixa.get("p75"))
    if p25 is None or p75 is None:
        return None
    return preco < p25 or preco > p75


def _preco_alvo(corpo: Mapping[str, Any]) -> str | None:
    valor = corpo.get("preco_alvo")
    return valor if isinstance(valor, str) else None


def registrar_aceite_do_preco_sugerido(contexto: ContextoDoEfeito) -> EfeitoDoAmigao:
    """O preço final é o Preco_Alvo do Card (Req 9.2, 9.7). Recusa pedido com preço próprio."""
    corpo = _corpo_analisado(contexto.card)
    alvo = _preco_alvo(corpo)
    if alvo is None or contexto.card.get("dados_insuficientes"):
        raise ErroAcaoAmigao("sem Preco_Alvo para aplicar")
    if contexto.payload.preco is not None:
        raise ErroAcaoAmigao("o preço aplicado é o Preco_Alvo do Card, nunca o do pedido")
    return EfeitoDoAmigao({"preco_final": alvo, "preco_alvo": alvo, "confirmado_pelo_seller": True})


def registrar_ajuste_de_preco(contexto: ContextoDoEfeito) -> EfeitoDoAmigao:
    """O preço é o do seller e nunca vira Preco_Alvo (Req 9.4, 23.4)."""
    corpo = _corpo_analisado(contexto.card)
    informado = contexto.payload.preco
    if informado is None or not _PADRAO_DECIMAL.fullmatch(informado):
        raise ErroAcaoAmigao("o ajuste pede um preço com duas casas")
    preco = Decimal(informado)
    if preco <= 0:
        raise ErroAcaoAmigao("o ajuste pede um preço positivo")
    return EfeitoDoAmigao(
        {
            "preco_final": informado,
            "preco_alvo": _preco_alvo(corpo),
            "fora_da_faixa": _fora_da_faixa(contexto.card, preco),
        }
    )


def registrar_recomendacao_ignorada(contexto: ContextoDoEfeito) -> EfeitoDoAmigao:
    """Registra a decisão de ignorar, sem preço (Req 9.4)."""
    corpo = _corpo_analisado(contexto.card)
    if contexto.payload.preco is not None:
        raise ErroAcaoAmigao("ignorar a recomendação não leva preço")
    return EfeitoDoAmigao({"preco_final": None, "preco_alvo": _preco_alvo(corpo)})


#: Efeito de cada ação do Amigão que muda o Card. A raiz de composição os liga ao Serviço.
EFEITOS: Final[Mapping[str, EfeitoAmigao]] = {
    ACAO_APLICAR: registrar_aceite_do_preco_sugerido,
    ACAO_AJUSTAR: registrar_ajuste_de_preco,
    ACAO_IGNORAR: registrar_recomendacao_ignorada,
}


def cancelar_preco_sugerido(
    *,
    card: Mapping[str, Any],
    usuario_id: str,
    seller_id: str,
    correlacao: str,
    log: LogEstruturado,
) -> Card:
    """Botão "Cancelar" do modal de confirmação (Req 40.6, 40.13; ADR-005).

    Registra o cancelamento no Log_Estruturado e devolve uma cópia do Card **igual** ao recebido:
    sem mudar o estado, a ``versao_card`` nem as ``acoes_permitidas``, e sem gravar nada no Card.
    Só vale enquanto ``aplicar_preco_sugerido`` está em ``acoes_permitidas``, e só para o dono do
    Card. Não tem ``id_acao`` nem idempotência: cancelar duas vezes é registrar duas vezes, e o
    Card segue igual.
    """
    if card.get("seller_id") != seller_id:
        raise ErroAcaoAmigao("o Card é de outro seller")
    _corpo_analisado(card)
    if ACAO_APLICAR not in (card.get("acoes_permitidas") or ()):
        raise ErroAcaoAmigao("sem preço sugerido para cancelar")
    log.registrar(
        correlacao=correlacao,
        evento=EVENTO_CANCELAMENTO,
        agente=card.get("agente"),
        versao_config=card.get("versao_config"),
        decisao_humana={"usuario_id": usuario_id, "papel": "seller"},
        acao={
            "tipo": ACAO_CANCELAR,
            "card_id": card.get("card_id"),
            "versao_card": card.get("versao_card"),
            "estado": card.get("estado"),
        },
        resultado={"aceita": True, "muda_o_card": False},
        detalhes={"seller_id": seller_id, "tipo_card": TIPO_CARD},
    )
    return copy.deepcopy(dict(card))


__all__ = [
    "ACAO_AJUSTAR",
    "ACAO_APLICAR",
    "ACAO_CANCELAR",
    "ACAO_IGNORAR",
    "EFEITOS",
    "EVENTO_CANCELAMENTO",
    "ContextoDoEfeito",
    "EfeitoDoAmigao",
    "ErroAcaoAmigao",
    "cancelar_preco_sugerido",
    "registrar_aceite_do_preco_sugerido",
    "registrar_ajuste_de_preco",
    "registrar_recomendacao_ignorada",
]
