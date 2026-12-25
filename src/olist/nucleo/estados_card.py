"""Máquinas de estado dos Cards e ações permitidas por estado (tarefa 10.5; R-15, R-18;
Req 2.5, 23.5, 38.7; Property F2).
Este módulo é a fonte única de duas tabelas que o resto do sistema só consulta:
- ``acoes_permitidas``: as ações que o estado do Card admite, na mesma tabela de
  ``contratos/esquema_card/ciclo_de_vida.json``. O Montador de Card chama esta função, e o
  Serviço de Ações confere a ação pedida contra ela (``feedback_util`` e ``feedback_nao_util``
  sempre presentes).
- ``TRANSICOES``: o estado de destino de cada ação em cada estado, nos diagramas do design de
  front-end (ciclo de vida do caso, da oportunidade e da mensagem). Ação sem entrada na tabela
  não existe para aquele estado. O ``ciclo_de_vida.json`` não valida a ordem das transições
  (``esquema_card/transicoes.json`` ficou para esta tarefa), então um teste cruza as duas tabelas.
``aplicar_acao`` é pura: recebe o Card e devolve outro, sem relógio, sem I/O e sem alterar o
original. O instante vem do chamador. A função só registra a **decisão** do seller no Card (por
exemplo, ``decisao`` no Amigão). Nenhuma ação grava preço no cadastro, envia mensagem ao cliente ou
altera estoque (Req 48.9, N3).
**Versão do Card (A2).** Toda ação que muda estado ou conteúdo sobe ``versao_card`` em 1.
``feedback_util`` e ``feedback_nao_util`` não mudam o Card e não sobem a versão, para que um
feedback concorrente não gere 409 em quem aprova.
**Premissas** (os diagramas do design não cobrem estes casos, ver a entrega da tarefa 10.5):
- ``gerar_rascunho`` em ``aberto`` leva a ``em_tratamento``, como as demais ações do seller sobre
  o rascunho.
- ``escalar`` num caso sem motivo de escalonamento registra o motivo ``duvida`` (o enum do
  contrato não tem um valor para o pedido do seller).
- ``registrar_pedido_opt_out`` em ``reativacao_mensagem`` leva a ``rejeitada``: o Card não tem
  campo de contato, e uma mensagem para quem pediu para não ser contatado não pode seguir.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final

TIPO_AMIGAO: Final = "amigao"
TIPO_REVIEW: Final = "review_caso"
TIPO_MERCADO: Final = "mercado_oportunidade"
TIPO_REATIVACAO: Final = "reativacao_mensagem"
TIPOS_DE_CARD: Final = (TIPO_AMIGAO, TIPO_REVIEW, TIPO_MERCADO, TIPO_REATIVACAO)

FEEDBACK: Final = ("feedback_util", "feedback_nao_util")
#: Tipos aceitos por ``POST /v1/acoes`` (``acoes_permitidas.json#/$defs/tipo_acao``). O
#: ``cancelar_preco_sugerido`` não é ação pública: é só o "Cancelar" do modal de confirmação.
TIPOS_DE_ACAO: Final = (
    "aplicar_preco_sugerido",
    "ajustar_preco",
    "ignorar_recomendacao",
    "aprovar",
    "editar",
    "rejeitar",
    "escalar",
    "gerar_rascunho",
    "seguir",
    "ignorar",
    "registrar_interesse",
    "confirmar_reativacao",
    "registrar_pedido_opt_out",
    *FEEDBACK,
)
ACOES_QUE_MUDAM_O_CARD: Final = frozenset(TIPOS_DE_ACAO) - frozenset(FEEDBACK)
#: Ações que podem levar ``payload.texto_editado``, e os tipos de Card em que o texto existe.
ACOES_COM_TEXTO: Final = frozenset({"editar", "aprovar"})
TIPOS_COM_TEXTO: Final = frozenset({TIPO_REVIEW, TIPO_REATIVACAO})

_PADRAO_DECIMAL: Final = re.compile(r"^\d+\.\d{2}$")

Detalhe = dict[str, str]


# --------------------------------------------------------------------------- estado e ações
def estado_do_corpo(tipo: str, corpo: Mapping[str, Any]) -> str | None:
    """Estado do Card: ``corpo.estado`` no Amigão e ``corpo.status`` nos demais tipos."""
    valor = corpo.get("estado" if tipo == TIPO_AMIGAO else "status")
    return valor if isinstance(valor, str) else None


def _bloqueio(corpo: Mapping[str, Any]) -> str | None:
    contato = corpo.get("contato")
    if not isinstance(contato, Mapping):
        return None
    motivo = contato.get("bloqueio")
    return motivo if isinstance(motivo, str) else None


def _bloqueado(corpo: Mapping[str, Any]) -> bool:
    return _bloqueio(corpo) is not None


def _rascunho_ativo(corpo: Mapping[str, Any]) -> bool:
    rascunho = corpo.get("rascunho")
    return isinstance(rascunho, Mapping) and rascunho.get("status") in {"proposto", "editado"}


def _acoes_do_amigao(estado: str, corpo: Mapping[str, Any], dados_insuficientes: bool) -> list[str]:
    if estado != "analisado":
        return []
    com_preco = not dados_insuficientes and isinstance(corpo.get("preco_alvo"), str)
    return [
        *(["aplicar_preco_sugerido"] if com_preco else []),
        "ajustar_preco",
        "ignorar_recomendacao",
    ]


def _acoes_do_review(estado: str, corpo: Mapping[str, Any]) -> list[str]:
    if estado not in {"aberto", "em_tratamento"}:
        return []
    bloqueado = _bloqueado(corpo)
    # O opt-out já registrado não se repete. Com `sem_opt_in` o pedido continua possível (#331).
    opt_out = [] if _bloqueio(corpo) == "opt_out" else ["registrar_pedido_opt_out"]
    if _rascunho_ativo(corpo):
        if bloqueado:
            return ["editar", "rejeitar", "escalar", *opt_out]
        return ["aprovar", "editar", "rejeitar", "escalar", *opt_out]
    return ["escalar", *opt_out] if bloqueado else ["gerar_rascunho", "escalar", *opt_out]


_ACOES_DO_MERCADO: Final[Mapping[str, tuple[str, ...]]] = {
    "nova": ("seguir", "ignorar", "registrar_interesse"),
    "interesse": ("seguir", "ignorar"),
}
_ACOES_DA_REATIVACAO: Final[Mapping[str, tuple[str, ...]]] = {
    "sugerida": ("aprovar", "editar", "rejeitar", "registrar_pedido_opt_out"),
    "aprovada": ("confirmar_reativacao", "registrar_pedido_opt_out"),
}


def acoes_permitidas(
    tipo: str, estado: str | None, corpo: Mapping[str, Any], *, dados_insuficientes: bool
) -> list[str]:
    """Ações que o estado do Card admite, na tabela de ``ciclo_de_vida.json`` (R-18).
    Todo Card traz ``feedback_util`` e ``feedback_nao_util``. Estado desconhecido só traz o
    feedback, e o esquema reprova o Card pelo ``estado``. Nenhuma ação envia nada ao cliente.
    """
    especificas: list[str] = []
    if estado is not None:
        if tipo == TIPO_AMIGAO:
            especificas = _acoes_do_amigao(estado, corpo, dados_insuficientes)
        elif tipo == TIPO_REVIEW:
            especificas = _acoes_do_review(estado, corpo)
        elif tipo == TIPO_MERCADO:
            especificas = list(_ACOES_DO_MERCADO.get(estado, ()))
        elif tipo == TIPO_REATIVACAO:
            especificas = list(_ACOES_DA_REATIVACAO.get(estado, ()))
    return [*especificas, *FEEDBACK]


def _tabela_de_transicoes() -> dict[tuple[str, str, str], str]:
    tabela: dict[tuple[str, str, str], str] = {}
    for acao in ("aplicar_preco_sugerido", "ajustar_preco", "ignorar_recomendacao"):
        tabela[(TIPO_AMIGAO, "analisado", acao)] = "decidido"
    for estado in ("aberto", "em_tratamento"):
        for acao in ("editar", "rejeitar", "gerar_rascunho"):
            tabela[(TIPO_REVIEW, estado, acao)] = "em_tratamento"
        tabela[(TIPO_REVIEW, estado, "aprovar")] = "resolvido"
        tabela[(TIPO_REVIEW, estado, "escalar")] = "escalado"
        tabela[(TIPO_REVIEW, estado, "registrar_pedido_opt_out")] = estado
    for estado in ("nova", "interesse"):
        tabela[(TIPO_MERCADO, estado, "seguir")] = "seguida"
        tabela[(TIPO_MERCADO, estado, "ignorar")] = "ignorada"
    tabela[(TIPO_MERCADO, "nova", "registrar_interesse")] = "interesse"
    tabela[(TIPO_REATIVACAO, "sugerida", "aprovar")] = "aprovada"
    tabela[(TIPO_REATIVACAO, "sugerida", "editar")] = "sugerida"
    tabela[(TIPO_REATIVACAO, "sugerida", "rejeitar")] = "rejeitada"
    tabela[(TIPO_REATIVACAO, "aprovada", "confirmar_reativacao")] = "contato_confirmado"
    for estado in ("sugerida", "aprovada"):
        tabela[(TIPO_REATIVACAO, estado, "registrar_pedido_opt_out")] = "rejeitada"
    return tabela


#: ``(tipo de Card, estado, ação) -> estado de destino``. Só as ações que mudam o Card entram.
TRANSICOES: Final[Mapping[tuple[str, str, str], str]] = _tabela_de_transicoes()


def proximo_estado(tipo: str, estado: str, acao: str) -> str | None:
    """Estado depois de ``acao``, ou ``None`` se a máquina de estados não a prevê ali.
    O feedback não muda o estado.
    """
    if acao in FEEDBACK:
        return estado
    return TRANSICOES.get((tipo, estado, acao))


#: Ações que o "desfazer" reverte, por tipo de Card (gate 6.6, A-02; Req 46.15). Fora da tabela de
#: transições: a reversão restaura o estado que o Serviço guardou. No Mercado só ``ignorar`` reverte
#: (18.15, A-02): ``seguir`` gera o ``rascunho_cadastro`` e ``registrar_interesse`` guarda o
#: interesse, e nenhum dos dois é "desfazer" do gate 6.6.
REVERSIVEIS: Final[Mapping[str, frozenset[str]]] = {
    TIPO_AMIGAO: frozenset({"aplicar_preco_sugerido", "ajustar_preco", "ignorar_recomendacao"}),
    TIPO_MERCADO: frozenset({"ignorar"}),
}
ACOES_REVERSIVEIS: Final = frozenset().union(*REVERSIVEIS.values())


# --------------------------------------------------------------------------- payload
@dataclass(frozen=True)
class PayloadAcao:
    """``payload`` de ``POST /v1/acoes``. Campo ausente e nulo são a mesma coisa."""

    texto_editado: str | None = None
    preco: str | None = None


def problemas_do_payload(acao: str, payload: PayloadAcao) -> list[Detalhe]:
    """Campos do ``payload`` que não servem à ação, como ``{campo, motivo}`` (vazio se serve).
    Nunca repete o valor recebido: o texto do seller pode ter PII.
    """
    achados: list[Detalhe] = []
    texto = payload.texto_editado
    if acao in ACOES_COM_TEXTO:
        if texto is not None and not texto.strip():
            achados.append({"campo": "payload.texto_editado", "motivo": "vazio"})
        if acao == "editar" and texto is None:
            achados.append({"campo": "payload.texto_editado", "motivo": "obrigatorio"})
    elif texto is not None:
        achados.append({"campo": "payload.texto_editado", "motivo": "campo_nao_aplicavel"})
    preco = payload.preco
    if acao == "ajustar_preco":
        if preco is None:
            achados.append({"campo": "payload.preco", "motivo": "obrigatorio"})
        elif not _PADRAO_DECIMAL.fullmatch(preco):
            achados.append({"campo": "payload.preco", "motivo": "formato_invalido"})
        elif float(preco) <= 0:
            achados.append({"campo": "payload.preco", "motivo": "preco_nao_positivo"})
    elif preco is not None:
        achados.append({"campo": "payload.preco", "motivo": "campo_nao_aplicavel"})
    return achados


# --------------------------------------------------------------------------- transição
class TransicaoInvalida(ValueError):
    """A máquina de estados não prevê a ação naquele estado, ou faltou dado para aplicá-la."""


def _decidir_amigao(corpo: dict[str, Any], acao: str, payload: PayloadAcao) -> None:
    """Registra a decisão do seller. O preço só fica no Card, nunca no cadastro (N3)."""
    if acao == "aplicar_preco_sugerido":
        preco_final = corpo.get("preco_alvo")
        if not isinstance(preco_final, str):
            raise TransicaoInvalida("sem preço sugerido para registrar")
    elif acao == "ajustar_preco":
        preco_final = payload.preco
        if preco_final is None:
            raise TransicaoInvalida("ajuste sem preço")
    else:
        preco_final = None
    corpo["decisao"] = {"acao": acao, "preco_final": preco_final}


def _rascunho(corpo: dict[str, Any]) -> dict[str, Any]:
    rascunho = corpo.get("rascunho")
    if not isinstance(rascunho, dict):
        raise TransicaoInvalida("caso sem rascunho")
    return rascunho


def _novo_rascunho_editado(corpo: dict[str, Any], texto: str) -> None:
    rascunho = _rascunho(corpo)
    rascunho["resposta"] = texto
    rascunho["status"] = "editado"
    rascunho["versao"] = int(rascunho.get("versao", 0)) + 1
    rascunho["checks"] = []


def _decidir_review(
    corpo: dict[str, Any],
    acao: str,
    payload: PayloadAcao,
    instante: datetime,
    rascunho_novo: Mapping[str, Any] | None,
) -> None:
    texto = payload.texto_editado.strip() if payload.texto_editado is not None else None
    if acao in ACOES_COM_TEXTO and texto is not None:
        _novo_rascunho_editado(corpo, texto)
    if acao == "aprovar":
        _rascunho(corpo)["status"] = "aprovado"
        tempos = corpo.get("tempos")
        if isinstance(tempos, dict) and tempos.get("primeira_resposta_em") is None:
            tempos["primeira_resposta_em"] = instante.isoformat()
    elif acao == "rejeitar":
        _rascunho(corpo)["status"] = "rejeitado"
    elif acao == "escalar":
        corpo.pop("rascunho", None)  # o caso escalado não tem rascunho (41.8)
        escalonamento = corpo.setdefault("escalonamento", {"juridico": False})
        escalonamento["escalado"] = True
        if escalonamento.get("motivo") is None:
            escalonamento["motivo"] = "duvida"
        escalonamento.setdefault("juridico", False)
    elif acao == "gerar_rascunho":
        if rascunho_novo is None:
            raise TransicaoInvalida("sem rascunho novo para gravar")
        corpo["rascunho"] = copy.deepcopy(dict(rascunho_novo))
    elif acao == "registrar_pedido_opt_out":
        corpo["contato"] = {"opt_in": False, "bloqueio": "opt_out"}


def _decidir_reativacao(corpo: dict[str, Any], acao: str, payload: PayloadAcao) -> None:
    texto = payload.texto_editado.strip() if payload.texto_editado is not None else None
    if acao in ACOES_COM_TEXTO and texto is not None:
        mensagem = corpo.get("mensagem")
        if not isinstance(mensagem, dict):
            raise TransicaoInvalida("mensagem ausente")
        mensagem["texto"] = texto
        mensagem["versao"] = int(mensagem.get("versao", 0)) + 1
        mensagem["caracteres"] = len(texto)
        corpo["validacao"] = {"valida": True, "motivo": None}


def aplicar_acao(
    card: Mapping[str, Any],
    acao: str,
    payload: PayloadAcao,
    *,
    instante: datetime,
    rascunho_novo: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Card depois de ``acao``, sem alterar ``card``. O texto editado já deve ter sido validado.
    ``instante`` (com fuso) grava ``tempos.primeira_resposta_em`` na primeira aprovação.
    ``rascunho_novo`` só vale em ``gerar_rascunho`` (vem do gerador de rascunhos do Reviews).
    ``feedback_util`` e ``feedback_nao_util`` devolvem uma cópia igual, sem subir a versão.
    Levanta ``TransicaoInvalida`` se o estado atual não admite a ação.
    """
    tipo = str(card.get("tipo"))
    estado = card.get("estado")
    if not isinstance(estado, str):
        raise TransicaoInvalida("Card sem estado")
    destino = proximo_estado(tipo, estado, acao)
    if destino is None:
        raise TransicaoInvalida(f"{tipo}: {acao} não parte de {estado}")
    novo = copy.deepcopy(dict(card))
    if acao in FEEDBACK:
        return novo
    if instante.tzinfo is None:
        raise TransicaoInvalida("instante sem fuso")
    if rascunho_novo is not None and acao != "gerar_rascunho":
        raise TransicaoInvalida("rascunho novo só vale em gerar_rascunho")
    corpo = novo["corpo"]
    if tipo == TIPO_AMIGAO:
        _decidir_amigao(corpo, acao, payload)
    elif tipo == TIPO_REVIEW:
        _decidir_review(corpo, acao, payload, instante, rascunho_novo)
    elif tipo == TIPO_REATIVACAO:
        _decidir_reativacao(corpo, acao, payload)
    # O Mercado só muda de estado: o registro do interesse e o cadastro guiado são do agente.
    corpo["estado" if tipo == TIPO_AMIGAO else "status"] = destino
    novo["estado"] = destino
    novo["versao_card"] = int(novo["versao_card"]) + 1
    novo["acoes_permitidas"] = acoes_permitidas(
        tipo, destino, corpo, dados_insuficientes=bool(novo.get("dados_insuficientes"))
    )
    return novo


def restaurar_estado(
    card: Mapping[str, Any], *, acao_desfeita: str, estado_anterior: str
) -> dict[str, Any]:
    """Card como estava antes de ``acao_desfeita``, com ``versao_card`` em +1 (A2).
    Pura, como ``aplicar_acao``, e fora de ``TRANSICOES``. O estado atual precisa ser o destino
    de ``acao_desfeita`` a partir de ``estado_anterior``. No Amigão, ``corpo.decisao`` volta a
    ``{acao: null, preco_final: null}``. Nada é gravado no cadastro nem enviado ao cliente.
    Levanta ``TransicaoInvalida`` se a ação não é reversível ou o estado não confere.
    """
    tipo = str(card.get("tipo"))
    estado = card.get("estado")
    if acao_desfeita not in REVERSIVEIS.get(tipo, frozenset()):
        raise TransicaoInvalida(f"{tipo}: {acao_desfeita} não é reversível")
    if TRANSICOES.get((tipo, estado_anterior, acao_desfeita)) != estado:
        raise TransicaoInvalida(f"{tipo}: {estado} não vem de {acao_desfeita} em {estado_anterior}")
    novo = copy.deepcopy(dict(card))
    corpo = novo["corpo"]
    if tipo == TIPO_AMIGAO:
        corpo["decisao"] = {"acao": None, "preco_final": None}
    corpo["estado" if tipo == TIPO_AMIGAO else "status"] = estado_anterior
    novo["estado"] = estado_anterior
    novo["versao_card"] = int(novo["versao_card"]) + 1
    novo["acoes_permitidas"] = acoes_permitidas(
        tipo, estado_anterior, corpo, dados_insuficientes=bool(novo.get("dados_insuficientes"))
    )
    return novo
