"""Amigão: histórico de análises de risco e limiar de ``padrao_recorrente`` (tarefa 13.10).

Requisitos: 20.3, 20.6, 20.9, 20.10 e 48.2 (R-10, F-D3). Este módulo é REGRA: não chama LLM, não
abre DuckDB e não lê o relógio. Toda data vem da Data_Referencia do envelope.

**O que é guardado.** Depois que o Montador emite um Card ``estado = analisado``, o serviço do
Amigão entrega o Card a ``HistoricoPadraoAmigao``. Ele grava só ``card_id``, ``id_formulario``,
``seller_id``, Categoria_Canonica, UF de origem (``cadastro.uf_vendedor``), a classe do agregado
de risco do S4 e a Data_Referencia, pela porta ``ArmazemHistorico`` (no Estado da Plataforma,
tabela ``analise_risco_amigao``, migração 006). Sem texto livre, sem preço e sem dado de cliente.
A escolha entre tabela própria e leitura dos Cards está em
``docs/decisoes/amigao-padrao-recorrente.md``.

**Regra (design, "Regra de padrão recorrente", F-D3).** Para a chave da análise,
``(seller_id, categoria_canonica)``, conta os formulários distintos com
``classe = "alta"`` e Data_Referencia em ``(Data_Referencia - janela_dias, Data_Referencia]``. O
padrão existe com ``contagem >= limiar_analises_risco_alto``. Os dois limiares vêm do bloco
``padrao_recorrente`` da configuração do Amigão (``LimiaresPadraoAmigao.de_configuracao``), lidos
na ``versao_config`` do envelope. Nenhum valor da regra mora aqui (Req 48.2).

**Idempotência.** ``card_id`` é a chave da gravação: o mesmo Card gravado de novo não muda nada
e não reavalia. Uma reanálise do mesmo formulário (novo ``card_id``, mesmo ``id_formulario``) é
gravada, mas conta uma vez, porque a contagem é por ``id_formulario`` distinto.

**Sinal.** ``padrao_recorrente`` com ``origem = amigao``, ``destino = humano``, ``dimensao =
seller``, ``valor = seller_id``, ``contagem``, ``janela_dias``, ``limiar`` e ``evidencias`` (os
``id_formulario`` em ordem). O contrato só admite uma dimensão por sinal, então a categoria vai
ao log, não ao payload. A UF de origem é gravada e vai ao log só para auditoria: ela não entra
na chave da contagem. O Barramento completa o envelope e manda o sinal à
Fila de Análise Humana, sem acionar agente (Req 20.7). Antes de emitir, ``padrao_pendente``
consulta a Fila: com item pendente do mesmo padrão, não há emissão (R-10).

**Log (Req 48.10, 20.3).** Cada análise de risco alto gravada gera ``padrao_recorrente_avaliado``
com ``decisoes``. A emissão gera ``padrao_recorrente_emitido`` e, com o item criado na Fila,
``log_de_jornada_amigao``: a entrada do log do Amigão com o ``item_id``, a chave e a contagem. O
``seller_id`` vai isento da omissão de 32 hexadecimais, e por isso todo campo é validado antes:
fora do formato, nada é gravado nem emitido e o log registra só o motivo.

**Preço (Req 9.2, 20.9, 20.10).** O histórico roda depois do Card pronto e não devolve nada ao
pipeline. O Preco_Alvo e a faixa não dependem dele nem do sinal.

Uma falha aqui (Estado indisponível, Barramento com defeito) não derruba o Card já emitido: o log
registra ``amigao_historico_falhou`` só com o nome da exceção.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Final, Literal, Protocol

from olist.agentes.amigao.pipeline import AGENTE_ID, EmitirSinal, EnvelopeDeExecucao
from olist.agentes.amigao.s4_risco_logistico import UFS_DESTINO
from olist.observabilidade.log_estruturado import LogEstruturado

TIPO_PADRAO: Final = "padrao_recorrente"
DESTINO_PADRAO: Final = "humano"
DIMENSAO: Final = "seller"
CLASSE_CONTADA: Final = "alta"
ESTADO_ANALISADO: Final = "analisado"
CLASSES: Final = frozenset({"baixa", "media", "alta"})

REGRA_ANALISES: Final = "padrao_recorrente_analises_risco_alto"
RESULTADO_ATINGIDO: Final = "atingido"
RESULTADO_NAO_ATINGIDO: Final = "nao_atingido"

EVENTO_AVALIADO: Final = "padrao_recorrente_avaliado"
EVENTO_EMITIDO: Final = "padrao_recorrente_emitido"
EVENTO_SUPRIMIDO: Final = "padrao_recorrente_suprimido"
EVENTO_JORNADA: Final = "log_de_jornada_amigao"
EVENTO_RECUSADO: Final = "amigao_historico_recusado"
EVENTO_FALHOU: Final = "amigao_historico_falhou"

#: Status do ``ResultadoSinal`` do Barramento em que o sinal não chegou à Fila.
STATUS_SEM_ENTREGA: Final = frozenset({"rejeitado", "falhou"})

_CHAVES_ISENTAS: Final = frozenset({"seller_id"})

#: As 27 UFs (as mesmas do S4).
UFS: Final = frozenset(UFS_DESTINO)
#: Formato do ``card_id`` gerado pelo Amigão (``composicao/amigao.py``, ``api/rotas/amigao.py``).
_RE_CARD_ID: Final = re.compile(r"card-amigao-[0-9a-f]{16}")
_RE_SELLER: Final = re.compile(r"[0-9a-f]{32}")
_RE_CATEGORIA: Final = re.compile(r"[a-z0-9]+(_[a-z0-9]+)*")
_RE_UUID: Final = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_CATEGORIA_MAX: Final = 64

StatusHistorico = Literal[
    "ignorado",
    "recusado",
    "repetido",
    "sem_risco_alto",
    "abaixo_limiar",
    "suprimido",
    "emitido",
    "nao_entregue",
    "falhou",
]

PadraoPendente = Callable[[str, str, str], bool]
"""``(origem, dimensao, valor) -> True`` quando a Fila tem item pendente desse padrão."""

FabricaEmissor = Callable[[Any], EmitirSinal]
"""Emissor do envelope (``Barramento.emissor_para``), o mesmo que o Orquestrador usa."""


@dataclass(frozen=True)
class LimiaresPadraoAmigao:
    """``amigao.padrao_recorrente`` da Configuracao_Agente (R-10, F-D3)."""

    janela_dias: int
    limiar_analises_risco_alto: int

    def __post_init__(self) -> None:
        for nome in ("janela_dias", "limiar_analises_risco_alto"):
            valor = getattr(self, nome)
            if isinstance(valor, bool) or not isinstance(valor, int) or valor < 1:
                raise ValueError(f"{nome} deve ser inteiro maior ou igual a 1")

    @classmethod
    def de_configuracao(cls, bloco: Mapping[str, Any]) -> LimiaresPadraoAmigao:
        """Bloco ``padrao_recorrente`` dos valores efetivos do Amigão."""
        return cls(
            janela_dias=bloco["janela_dias"],
            limiar_analises_risco_alto=bloco["limiar_analises_risco_alto"],
        )


@dataclass(frozen=True)
class AnaliseRisco:
    """Uma linha do histórico. Só identificadores, categoria, UF de origem, classe e data."""

    card_id: str
    id_formulario: str
    seller_id: str
    categoria_canonica: str
    uf_origem: str
    classe: str
    data_referencia: date

    @classmethod
    def de_linha(cls, linha: Mapping[str, object]) -> AnaliseRisco:
        dia = linha["data_referencia"]
        if not isinstance(dia, date):
            raise TypeError("data_referencia do histórico não é data")
        return cls(
            card_id=str(linha["card_id"]),
            id_formulario=str(linha["id_formulario"]),
            seller_id=str(linha["seller_id"]),
            categoria_canonica=str(linha["categoria_canonica"]),
            uf_origem=str(linha["uf_origem"]),
            classe=str(linha["classe"]),
            data_referencia=dia,
        )

    def como_linha(self) -> dict[str, Any]:
        return {
            "card_id": self.card_id,
            "id_formulario": self.id_formulario,
            "seller_id": self.seller_id,
            "categoria_canonica": self.categoria_canonica,
            "uf_origem": self.uf_origem,
            "classe": self.classe,
            "data_referencia": self.data_referencia,
        }


def analise_do_card(
    card: Mapping[str, Any], *, id_formulario: str, data_referencia: date
) -> AnaliseRisco | None:
    """A linha do histórico de um Card do Amigão, ou ``None`` se o Card não é ``analisado``."""
    corpo = card.get("corpo")
    if not isinstance(corpo, Mapping) or corpo.get("estado") != ESTADO_ANALISADO:
        return None
    cadastro = corpo.get("cadastro") or {}
    risco = corpo.get("risco") or {}
    return AnaliseRisco(
        card_id=str(card.get("card_id", "")),
        id_formulario=id_formulario,
        seller_id=str(card.get("seller_id", "")),
        categoria_canonica=str(cadastro.get("categoria_canonica", "")),
        uf_origem=str(cadastro.get("uf_vendedor", "")),
        classe=str(risco.get("classe", "")),
        data_referencia=data_referencia,
    )


def motivo_recusa(analise: AnaliseRisco) -> str | None:
    """Motivo (sem o valor) quando um campo da linha foge do formato do contrato."""
    if _RE_CARD_ID.fullmatch(analise.card_id) is None:
        return "card_id_formato_invalido"
    if _RE_UUID.fullmatch(analise.id_formulario) is None:
        return "id_formulario_formato_invalido"
    if _RE_SELLER.fullmatch(analise.seller_id) is None:
        return "seller_formato_invalido"
    if (
        len(analise.categoria_canonica) > _CATEGORIA_MAX
        or _RE_CATEGORIA.fullmatch(analise.categoria_canonica) is None
    ):
        return "categoria_formato_invalido"
    if analise.uf_origem not in UFS:
        return "uf_formato_invalido"
    if analise.classe not in CLASSES:
        return "classe_fora_do_vocabulario"
    return None


def na_janela(dia: date, data_referencia: date, janela_dias: int) -> bool:
    """``(Data_Referencia - janela_dias, Data_Referencia]``, como no detector do Reviews."""
    return data_referencia - timedelta(days=janela_dias) < dia <= data_referencia


@dataclass(frozen=True)
class AvaliacaoPadraoAmigao:
    """Resultado da regra para uma chave ``(seller_id, categoria_canonica)``."""

    seller_id: str
    contagem: int
    evidencias: tuple[str, ...]
    limiares: LimiaresPadraoAmigao

    @property
    def detectado(self) -> bool:
        return self.contagem >= self.limiares.limiar_analises_risco_alto

    def decisoes(self) -> list[dict[str, Any]]:
        """Item ``{regra, valor, limiar, resultado}`` (Req 48.3, 48.10)."""
        return [
            {
                "regra": REGRA_ANALISES,
                "valor": self.contagem,
                "limiar": self.limiares.limiar_analises_risco_alto,
                "resultado": RESULTADO_ATINGIDO if self.detectado else RESULTADO_NAO_ATINGIDO,
            }
        ]

    def payload(self) -> dict[str, Any]:
        """Payload de ``padrao_recorrente``. Só campos do contrato, sem PII nem preço."""
        return {
            "origem": AGENTE_ID,
            "dimensao": DIMENSAO,
            "valor": self.seller_id,
            "contagem": self.contagem,
            "janela_dias": self.limiares.janela_dias,
            "limiar": self.limiares.limiar_analises_risco_alto,
            "evidencias": list(self.evidencias),
        }


def avaliar(
    analises: Sequence[AnaliseRisco],
    *,
    seller_id: str,
    limiares: LimiaresPadraoAmigao,
    data_referencia: date,
) -> AvaliacaoPadraoAmigao:
    """Conta os formulários distintos de risco alto da chave na janela. Função pura."""
    formularios = sorted(
        {
            a.id_formulario
            for a in analises
            if a.classe == CLASSE_CONTADA
            and na_janela(a.data_referencia, data_referencia, limiares.janela_dias)
        }
    )
    return AvaliacaoPadraoAmigao(seller_id, len(formularios), tuple(formularios), limiares)


class ArmazemHistorico(Protocol):
    """Porta de ``analise_risco_amigao`` (``olist.dados.estado.ArmazemAnaliseRiscoAmigao``)."""

    def registrar(
        self,
        *,
        card_id: str,
        id_formulario: str,
        seller_id: str,
        categoria_canonica: str,
        uf_origem: str,
        classe: str,
        data_referencia: date,
    ) -> bool:
        """Grava e devolve se a linha é nova (``False`` com o ``card_id`` já gravado)."""
        ...

    def da_chave(
        self, *, seller_id: str, categoria_canonica: str
    ) -> Sequence[Mapping[str, object]]:
        """As linhas de ``(seller_id, categoria_canonica)``, de qualquer UF de origem."""
        ...


class ArmazemHistoricoEmMemoria:
    """O histórico em memória, para testes e para a demonstração sem Estado."""

    def __init__(self) -> None:
        self._linhas: dict[str, dict[str, object]] = {}
        self._trava = threading.Lock()

    def registrar(
        self,
        *,
        card_id: str,
        id_formulario: str,
        seller_id: str,
        categoria_canonica: str,
        uf_origem: str,
        classe: str,
        data_referencia: date,
    ) -> bool:
        with self._trava:
            if card_id in self._linhas:
                return False
            self._linhas[card_id] = {
                "card_id": card_id,
                "id_formulario": id_formulario,
                "seller_id": seller_id,
                "categoria_canonica": categoria_canonica,
                "uf_origem": uf_origem,
                "classe": classe,
                "data_referencia": data_referencia,
            }
            return True

    def da_chave(self, *, seller_id: str, categoria_canonica: str) -> list[dict[str, object]]:
        with self._trava:
            linhas = [
                dict(linha)
                for linha in self._linhas.values()
                if (linha["seller_id"], linha["categoria_canonica"])
                == (seller_id, categoria_canonica)
            ]
        return sorted(
            linhas, key=lambda linha: (str(linha["data_referencia"]), str(linha["card_id"]))
        )

    def __len__(self) -> int:
        with self._trava:
            return len(self._linhas)


@dataclass(frozen=True)
class ResultadoHistorico:
    """O que o histórico fez com um Card. ``item_id`` é o item da Fila, quando houve emissão."""

    status: StatusHistorico
    contagem: int = 0
    item_id: str | None = None
    motivo: str | None = None


class HistoricoPadraoAmigao:
    """Grava a análise e, no limiar, emite ``padrao_recorrente`` para a Fila (R-10, F-D3)."""

    def __init__(
        self,
        *,
        armazem: ArmazemHistorico,
        log: LogEstruturado,
        padrao_pendente: PadraoPendente,
        limiares_da_versao: Callable[[int], LimiaresPadraoAmigao],
        fabrica_emissor: FabricaEmissor,
    ) -> None:
        self._armazem = armazem
        self._log = log
        self._pendente = padrao_pendente
        self._limiares = limiares_da_versao
        self._emissor = fabrica_emissor

    def __call__(
        self, card: Mapping[str, Any], *, id_formulario: str, envelope: EnvelopeDeExecucao
    ) -> ResultadoHistorico:
        try:
            return self._processar(card, id_formulario, envelope)
        except Exception as erro:  # o Card já saiu: a falha só vai ao log, sem a mensagem
            self._log.registrar(
                correlacao=envelope.correlacao,
                evento=EVENTO_FALHOU,
                agente=AGENTE_ID,
                versao_config=envelope.versao_config,
                resultado={"erro": type(erro).__name__},
            )
            return ResultadoHistorico("falhou", motivo=type(erro).__name__)

    def _processar(
        self, card: Mapping[str, Any], id_formulario: str, envelope: EnvelopeDeExecucao
    ) -> ResultadoHistorico:
        analise = analise_do_card(
            card, id_formulario=id_formulario, data_referencia=envelope.data_referencia
        )
        if analise is None:
            return ResultadoHistorico("ignorado")
        motivo = motivo_recusa(analise)
        if motivo is not None:
            self._log.registrar(
                correlacao=envelope.correlacao,
                evento=EVENTO_RECUSADO,
                agente=AGENTE_ID,
                versao_config=envelope.versao_config,
                resultado={"motivo": motivo},
            )
            return ResultadoHistorico("recusado", motivo=motivo)
        if not self._armazem.registrar(**analise.como_linha()):
            return ResultadoHistorico("repetido")
        if analise.classe != CLASSE_CONTADA:
            return ResultadoHistorico("sem_risco_alto")

        limiares = self._limiares(envelope.versao_config)
        linhas = self._armazem.da_chave(
            seller_id=analise.seller_id, categoria_canonica=analise.categoria_canonica
        )
        avaliacao = avaliar(
            [AnaliseRisco.de_linha(linha) for linha in linhas],
            seller_id=analise.seller_id,
            limiares=limiares,
            data_referencia=envelope.data_referencia,
        )
        self._registrar(envelope, EVENTO_AVALIADO, analise, avaliacao)
        if not avaliacao.detectado:
            return ResultadoHistorico("abaixo_limiar", avaliacao.contagem)
        if self._pendente(AGENTE_ID, DIMENSAO, analise.seller_id):
            self._registrar(envelope, EVENTO_SUPRIMIDO, analise, avaliacao)
            return ResultadoHistorico("suprimido", avaliacao.contagem)

        retorno = self._emissor(envelope)(
            {
                "tipo": TIPO_PADRAO,
                "origem": AGENTE_ID,
                "destino": DESTINO_PADRAO,
                "payload": avaliacao.payload(),
            }
        )
        status = getattr(retorno, "status", None)
        item_id = getattr(retorno, "item_id", None)
        if getattr(retorno, "duplicado", False):
            self._registrar(envelope, EVENTO_SUPRIMIDO, analise, avaliacao, status=status)
            return ResultadoHistorico("suprimido", avaliacao.contagem, item_id)
        self._registrar(envelope, EVENTO_EMITIDO, analise, avaliacao, status=status)
        if status in STATUS_SEM_ENTREGA or item_id is None:
            return ResultadoHistorico(
                "nao_entregue", avaliacao.contagem, motivo=getattr(retorno, "motivo", None)
            )
        self._registrar(envelope, EVENTO_JORNADA, analise, avaliacao, item_id=str(item_id))
        return ResultadoHistorico("emitido", avaliacao.contagem, str(item_id))

    def _registrar(
        self,
        envelope: EnvelopeDeExecucao,
        evento: str,
        analise: AnaliseRisco,
        avaliacao: AvaliacaoPadraoAmigao,
        *,
        status: Any = None,
        item_id: str | None = None,
    ) -> None:
        resultado: dict[str, Any] = {"contagem": avaliacao.contagem}
        if status is not None:
            resultado["status_barramento"] = str(status)
        detalhes: dict[str, Any] = {
            "dimensao": DIMENSAO,
            "seller_id": analise.seller_id,
            "categoria_canonica": analise.categoria_canonica,
            "uf_origem": analise.uf_origem,
            "janela_dias": avaliacao.limiares.janela_dias,
            "n_evidencias": len(avaliacao.evidencias),
            "decisoes": avaliacao.decisoes(),
        }
        if item_id is not None:
            detalhes["item_id"] = item_id
        self._log.registrar(
            correlacao=envelope.correlacao,
            evento=evento,
            agente=AGENTE_ID,
            versao_config=envelope.versao_config,
            resultado=resultado,
            detalhes=detalhes,
            chaves_isentas=_CHAVES_ISENTAS,
        )


__all__ = [
    "AnaliseRisco",
    "ArmazemHistorico",
    "ArmazemHistoricoEmMemoria",
    "AvaliacaoPadraoAmigao",
    "HistoricoPadraoAmigao",
    "LimiaresPadraoAmigao",
    "ResultadoHistorico",
    "analise_do_card",
    "avaliar",
    "motivo_recusa",
    "na_janela",
]
