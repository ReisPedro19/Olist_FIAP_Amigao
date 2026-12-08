"""Ordem fixa de processamento dos eventos de uma Data_Referencia (tarefa 9.6; Req 48.6, D-O1).

Ponto único usado pelo Orquestrador e pelo Agendador. Os seis tipos da lista vêm primeiro, nesta
ordem: ``prazo_vencido``, ``avaliacao_registrada``, ``mensagem_recebida``, ``pedido_entregue``,
``agendador_diario`` e ``relatorio_semanal``. Assim o bloqueio de contato do Reviews_Alertas já
existe quando a Reativação roda (Req 48.11). Dentro de um tipo, o desempate é pelo
``identificador`` crescente (comparação de texto, igual em qualquer máquina).

Fora da lista ficam ``base_atualizada`` e os eventos do Painel (``cadastro_aberto``,
``cadastro_editado`` e ``consulta_chat_assinante``). O critério 48.6 não os ordena. Eles vêm
depois dos seis, por nome do tipo e depois por identificador, para que o resultado não dependa da
ordem de chegada (Property 68). Os esquemas dos 10 eventos estão em ``contratos/eventos/``.

O módulo não importa o Orquestrador: qualquer objeto com ``tipo`` e ``identificador`` é ordenável.
Não usa data nem hora atuais (ADR-003, regra 8).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Final, Protocol, TypeVar

ORDEM_DE_PROCESSAMENTO: Final[tuple[str, ...]] = (
    "prazo_vencido",
    "avaliacao_registrada",
    "mensagem_recebida",
    "pedido_entregue",
    "agendador_diario",
    "relatorio_semanal",
)


class Ordenavel(Protocol):
    """O que a ordenação lê de um evento."""

    @property
    def tipo(self) -> str: ...

    @property
    def identificador(self) -> str: ...


Item = TypeVar("Item", bound=Ordenavel)


def chave_de_ordem(evento: Ordenavel) -> tuple[int, str, str]:
    """Chave do critério 48.6: posição do tipo, nome do tipo (só fora da lista) e identificador."""
    try:
        posicao = ORDEM_DE_PROCESSAMENTO.index(evento.tipo)
    except ValueError:
        return (len(ORDEM_DE_PROCESSAMENTO), evento.tipo, evento.identificador)
    return (posicao, "", evento.identificador)


def ordenar_eventos(eventos: Iterable[Item]) -> list[Item]:
    """Ordem determinística de processamento, igual para qualquer permutação da entrada."""
    return sorted(eventos, key=chave_de_ordem)
