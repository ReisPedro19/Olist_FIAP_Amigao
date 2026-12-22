"""Reviews: detecção de ``padrao_recorrente`` (F-D3) e gravação de ``log_de_jornada``.

Tarefa 15.5. Requisitos: 20.3, 20.6, 20.7, 20.9, 20.10 e 48.10 (R-10). Este módulo é REGRA: não
chama LLM, não abre DuckDB e não lê o relógio do sistema. Toda data vem da Data_Referencia.

**Regra de padrão recorrente (design, "Regra de padrão recorrente").** Na varredura diária, para
cada dimensão (``seller``, ``uf`` de destino e ``categoria``), conta os casos ``atraso`` distintos
na janela e compara com os pedidos da mesma dimensão na mesma janela. O padrão existe quando as
duas condições valem:

- ``contagem >= limiar_casos`` (padrão 5, F-D3, provisório);
- ``contagem / pedidos >= limiar_taxa_atraso`` (padrão 0,2, F-D3, provisório).

Os três limiares vêm de ``reviews_alertas.padrao_recorrente`` da Configuracao_Agente
(``LimiaresPadrao.de_configuracao``). Nenhum valor da regra mora aqui (Req 48.2). A taxa é
comparada com ``Fraction`` do texto decimal, para 0,2 ser exato.

**Janela.** ``(Data_Referencia - janela_dias, Data_Referencia]``: 30 dias que terminam na
Data_Referencia, inclusive. Caso com data depois da Data_Referencia não conta. Premissa: a data
do caso (``CasoAtraso.data_evento``) é a do evento no snapshot (o vencimento do prazo previsto),
fornecida por quem monta a entrada. Ela nunca é ``aberto_em``, que vem do relógio.

**Denominador.** ``pedidos_por_dimensao`` traz, por ``(dimensao, valor)``, os pedidos da mesma
janela. É número de negócio e vem de SQL (dono: engenheiro-dados). Sem denominador, ou com zero
pedidos, não há taxa e o padrão não é emitido (``sem_pedidos_na_dimensao``).

**Sem reemissão (R-10).** Antes de emitir, ``padrao_pendente(origem, dimensao, valor)`` consulta a
Fila de Análise Humana. Com item pendente do mesmo padrão, o sinal não é emitido e o log registra
``padrao_recorrente_suprimido``. A Fila continua com a própria proteção (``duplicado``).

**Sinal (contrato ``contratos/sinais/padrao_recorrente.json``).** ``origem = reviews_alertas``,
``destino = humano`` e o payload com ``dimensao``, ``valor``, ``contagem``, ``janela_dias``,
``limiar`` (= ``limiar_casos``), ``casos_minimos``, ``proporcao_minima`` e ``evidencias`` (os
``caso_id``, em ordem). O payload não tem ``cliente_pseudo``, texto do cliente nem
campo de preço (Req 20.9, F6). ``evidencias`` leva ``caso_id``, e o ``caso_id`` contém o
``order_id`` (ADR-007): é identificador de pedido, não de pessoa, e só vai à Fila e ao
Barramento depois da validação de formato. O Barramento completa ``data_referencia``,
``versao_config`` e ``correlacao`` pelo envelope e manda o sinal à Fila, sem acionar agente
(Req 20.7).

**``log_de_jornada`` (Req 20.3, 20.10).** ``registrar_jornada`` emite o sinal para o Amigão com a
chave (seller, categoria, UF de destino), o evento, a severidade e o ``caso_id``. É só log: o
Amigão não o usa como entrada do S2, então o Preco_Alvo e a faixa não mudam (Property 61).

**Decisões N1 (Req 48.10).** Cada dimensão que atinge ``limiar_casos`` gera uma entrada
``padrao_recorrente_avaliado`` no Log_Estruturado com ``decisoes`` (regra, valor, limiar,
resultado). A varredura fecha com ``padrao_recorrente_varredura`` (totais e janela). Os
identificadores (``valor_dimensao``, ``caso_id``) vão isentos da omissão de padrão de segredo,
porque o ``seller_id`` e o ``order_id`` do Olist têm 32 hexadecimais. Como a isenção pula toda a
omissão, o formato é validado antes de gravar e de emitir: ``seller_id`` com 32 hexadecimais,
``uf`` entre as 27 UFs, ``categoria`` em ``snake_case`` de até 64 caracteres e ``caso_id`` no
formato do ADR-007. Valor fora do formato não é emitido nem gravado: o log registra só a
recusa (``padrao_recorrente_recusado`` e ``log_de_jornada_recusado``), com o motivo e sem o
valor, e a varredura segue. ``evidencias`` vai ao log só como contagem; a lista completa fica
no item da Fila.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from fractions import Fraction
from typing import Any, Final, Literal, get_args

from olist.observabilidade.log_estruturado import LogEstruturado

AGENTE: Final = "reviews_alertas"
TIPO_PADRAO: Final = "padrao_recorrente"
TIPO_JORNADA: Final = "log_de_jornada"
DESTINO_PADRAO: Final = "humano"
DESTINO_JORNADA: Final = "amigao"

Dimensao = Literal["seller", "uf", "categoria"]
DIMENSOES: Final[tuple[Dimensao, ...]] = get_args(Dimensao)

ResultadoAvaliacao = Literal[
    "padrao_detectado",
    "abaixo_limiar_casos",
    "abaixo_limiar_taxa",
    "sem_pedidos_na_dimensao",
]
EventoJornada = Literal["atraso", "iminente", "avaliacao_baixa", "escalado", "resolvido"]
Severidade = Literal["baixa", "media", "alta"]

REGRA_CASOS: Final = "padrao_recorrente_casos"
REGRA_TAXA: Final = "padrao_recorrente_taxa_atraso"
RESULTADO_ATINGIDO: Final = "atingido"
RESULTADO_NAO_ATINGIDO: Final = "nao_atingido"
RESULTADO_SEM_PEDIDOS: Final = "sem_pedidos"

EVENTO_AVALIADO: Final = "padrao_recorrente_avaliado"
EVENTO_EMITIDO: Final = "padrao_recorrente_emitido"
EVENTO_SUPRIMIDO: Final = "padrao_recorrente_suprimido"
EVENTO_VARREDURA: Final = "padrao_recorrente_varredura"
EVENTO_JORNADA: Final = "log_de_jornada_gravado"

EVENTO_RECUSADO: Final = "padrao_recorrente_recusado"
EVENTO_JORNADA_RECUSADA: Final = "log_de_jornada_recusado"
# Nome específico: o ``valor`` numérico de ``decisoes`` não fica isento.
_CHAVES_ISENTAS: Final = frozenset({"valor_dimensao", "caso_id", "seller_id"})
UFS: Final = frozenset(
    [
        "AC",
        "AL",
        "AP",
        "AM",
        "BA",
        "CE",
        "DF",
        "ES",
        "GO",
        "MA",
        "MT",
        "MS",
        "MG",
        "PA",
        "PB",
        "PR",
        "PE",
        "PI",
        "RJ",
        "RN",
        "RS",
        "RO",
        "RR",
        "SC",
        "SP",
        "SE",
        "TO",
    ]
)
_RE_SELLER: Final = re.compile(r"[0-9a-f]{32}")
_RE_CATEGORIA: Final = re.compile(r"[a-z0-9]+(_[a-z0-9]+)*")
_RE_CASO_ID: Final = re.compile(
    r"caso-(atraso|iminente|avaliacao|mensagem)-([0-9a-f]{32}|eliminado-[1-9][0-9]*)"
)
_CATEGORIA_MAX: Final = 64


def formato_seller_valido(valor: object) -> bool:
    return isinstance(valor, str) and _RE_SELLER.fullmatch(valor) is not None


def formato_uf_valido(valor: object) -> bool:
    return isinstance(valor, str) and valor in UFS


def formato_categoria_valido(valor: object) -> bool:
    return (
        isinstance(valor, str)
        and len(valor) <= _CATEGORIA_MAX
        and _RE_CATEGORIA.fullmatch(valor) is not None
    )


def formato_caso_id_valido(valor: object) -> bool:
    return isinstance(valor, str) and _RE_CASO_ID.fullmatch(valor) is not None


_VALIDA_DIMENSAO: Final[dict[str, Callable[[object], bool]]] = {
    "seller": formato_seller_valido,
    "uf": formato_uf_valido,
    "categoria": formato_categoria_valido,
}
_EVENTOS_JORNADA: Final = frozenset(get_args(EventoJornada))
_SEVERIDADES: Final = frozenset(get_args(Severidade))

EmitirSinal = Callable[[Mapping[str, Any]], Any]
"""Função que o Orquestrador injeta (``olist.nucleo.orquestrador.EmitirSinal``, ADR-003)."""

PadraoPendente = Callable[[str, str, str], bool]
"""``(origem, dimensao, valor) -> True`` quando a Fila tem item pendente desse padrão."""


@dataclass(frozen=True)
class LimiaresPadrao:
    """``reviews_alertas.padrao_recorrente`` da Configuracao_Agente (R-10, F-D3)."""

    janela_dias: int
    limiar_casos: int
    limiar_taxa_atraso: Fraction

    def __post_init__(self) -> None:
        if isinstance(self.janela_dias, bool) or self.janela_dias < 1:
            raise ValueError("janela_dias deve ser inteiro maior ou igual a 1")
        if isinstance(self.limiar_casos, bool) or self.limiar_casos < 1:
            raise ValueError("limiar_casos deve ser inteiro maior ou igual a 1")
        if not 0 <= self.limiar_taxa_atraso <= 1:
            raise ValueError("limiar_taxa_atraso deve estar entre 0 e 1")

    @classmethod
    def de_configuracao(
        cls, *, janela_dias: int, limiar_casos: int, limiar_taxa_atraso: float
    ) -> LimiaresPadrao:
        return cls(
            janela_dias=janela_dias,
            limiar_casos=limiar_casos,
            limiar_taxa_atraso=Fraction(str(limiar_taxa_atraso)),
        )


@dataclass(frozen=True)
class CasoAtraso:
    """Caso ``atraso`` com a chave da jornada. Sem ``cliente_pseudo`` nem texto do cliente."""

    caso_id: str
    seller_id: str
    uf_destino: str
    categoria_canonica: str
    data_evento: date

    def valor(self, dimensao: Dimensao) -> str:
        if dimensao == "seller":
            return self.seller_id
        if dimensao == "uf":
            return self.uf_destino
        return self.categoria_canonica


@dataclass(frozen=True)
class AvaliacaoPadrao:
    """Resultado da regra para uma dimensão e um valor."""

    dimensao: Dimensao
    valor: str
    contagem: int
    pedidos: int | None
    evidencias: tuple[str, ...]
    resultado: ResultadoAvaliacao
    limiares: LimiaresPadrao

    @property
    def detectado(self) -> bool:
        return self.resultado == "padrao_detectado"

    @property
    def taxa(self) -> Fraction | None:
        if self.pedidos is None or self.pedidos <= 0:
            return None
        return Fraction(self.contagem, self.pedidos)

    def decisoes(self) -> list[dict[str, Any]]:
        """Itens ``{regra, valor, limiar, resultado}`` (Req 48.3, 48.10)."""
        casos_ok = self.contagem >= self.limiares.limiar_casos
        taxa = self.taxa
        if taxa is None:
            resultado_taxa = RESULTADO_SEM_PEDIDOS
        elif taxa >= self.limiares.limiar_taxa_atraso:
            resultado_taxa = RESULTADO_ATINGIDO
        else:
            resultado_taxa = RESULTADO_NAO_ATINGIDO
        return [
            {
                "regra": REGRA_CASOS,
                "valor": self.contagem,
                "limiar": self.limiares.limiar_casos,
                "resultado": RESULTADO_ATINGIDO if casos_ok else RESULTADO_NAO_ATINGIDO,
            },
            {
                "regra": REGRA_TAXA,
                "valor": None if taxa is None else float(taxa),
                "limiar": float(self.limiares.limiar_taxa_atraso),
                "resultado": resultado_taxa,
            },
        ]

    def payload(self) -> dict[str, Any]:
        """Payload de ``padrao_recorrente``. Só campos do contrato, sem PII."""
        return {
            "origem": AGENTE,
            "dimensao": self.dimensao,
            "valor": self.valor,
            "contagem": self.contagem,
            "janela_dias": self.limiares.janela_dias,
            "limiar": self.limiares.limiar_casos,
            "casos_minimos": self.limiares.limiar_casos,
            "proporcao_minima": float(self.limiares.limiar_taxa_atraso),
            "evidencias": list(self.evidencias),
        }


def na_janela(data_evento: date, data_referencia: date, janela_dias: int) -> bool:
    """``(Data_Referencia - janela_dias, Data_Referencia]``."""
    return data_referencia - timedelta(days=janela_dias) < data_evento <= data_referencia


def _ordem(caso: CasoAtraso) -> tuple[date, str, str, str]:
    return (caso.data_evento, caso.seller_id, caso.uf_destino, caso.categoria_canonica)


def avaliar_padroes(
    casos: Iterable[CasoAtraso],
    pedidos_por_dimensao: Mapping[tuple[str, str], int],
    limiares: LimiaresPadrao,
    data_referencia: date,
) -> tuple[AvaliacaoPadrao, ...]:
    """Aplica a regra a cada (dimensão, valor) com caso na janela. Função pura e determinística.

    Casos repetidos (mesmo ``caso_id``) contam uma vez. A saída vem ordenada por dimensão
    (``seller``, ``uf``, ``categoria``) e valor, para a mesma entrada dar a mesma saída.
    """
    unicos: dict[str, CasoAtraso] = {}
    for caso in casos:
        if not na_janela(caso.data_evento, data_referencia, limiares.janela_dias):
            continue
        atual = unicos.get(caso.caso_id)
        # Mesmo caso_id com dados divergentes: fica o menor registro, para a ordem não importar.
        if atual is None or _ordem(caso) < _ordem(atual):
            unicos[caso.caso_id] = caso
    grupos: dict[tuple[Dimensao, str], set[str]] = {}
    for caso in unicos.values():
        for dimensao in DIMENSOES:
            grupos.setdefault((dimensao, caso.valor(dimensao)), set()).add(caso.caso_id)
    avaliacoes: list[AvaliacaoPadrao] = []
    for dimensao, valor in sorted(grupos, key=lambda c: (DIMENSOES.index(c[0]), c[1])):
        ids = tuple(sorted(grupos[(dimensao, valor)]))
        pedidos = pedidos_por_dimensao.get((dimensao, valor))
        contagem = len(ids)
        resultado: ResultadoAvaliacao
        if contagem < limiares.limiar_casos:
            resultado = "abaixo_limiar_casos"
        elif pedidos is None or pedidos <= 0:
            resultado = "sem_pedidos_na_dimensao"
        elif Fraction(contagem, pedidos) < limiares.limiar_taxa_atraso:
            resultado = "abaixo_limiar_taxa"
        else:
            resultado = "padrao_detectado"
        avaliacoes.append(
            AvaliacaoPadrao(dimensao, valor, contagem, pedidos, ids, resultado, limiares)
        )
    return tuple(avaliacoes)


def _motivo_recusa(avaliacao: AvaliacaoPadrao) -> str | None:
    """Motivo (sem o valor) quando o valor da dimensão ou uma evidência foge do formato."""
    if not _VALIDA_DIMENSAO[avaliacao.dimensao](avaliacao.valor):
        return f"{avaliacao.dimensao}_formato_invalido"
    if not all(formato_caso_id_valido(e) for e in avaliacao.evidencias):
        return "caso_id_formato_invalido"
    return None


@dataclass(frozen=True)
class ResultadoVarredura:
    """O que a varredura fez. ``emitidos`` e ``suprimidos`` são pares (dimensão, valor).

    ``emitidos`` são os sinais entregues ao Barramento. ``suprimidos`` são os padrões com item
    pendente na Fila, barrados antes da emissão ou acusados como ``duplicado`` por ela.
    ``recusados`` são as dimensões cujo valor ou evidência está fora do formato: só a
    dimensão e o motivo ficam registrados, nunca o valor.
    """

    avaliacoes: tuple[AvaliacaoPadrao, ...]
    emitidos: tuple[tuple[str, str], ...]
    suprimidos: tuple[tuple[str, str], ...]
    recusados: tuple[tuple[str, str], ...] = ()


class DetectorPadraoRecorrente:
    """Varredura diária do Reviews_Alertas para ``padrao_recorrente`` (R-10)."""

    def __init__(
        self,
        limiares: LimiaresPadrao,
        log: LogEstruturado,
        padrao_pendente: PadraoPendente,
    ) -> None:
        self._limiares = limiares
        self._log = log
        self._pendente = padrao_pendente

    def varrer(
        self,
        *,
        casos: Iterable[CasoAtraso],
        pedidos_por_dimensao: Mapping[tuple[str, str], int],
        data_referencia: date,
        correlacao: str,
        versao_config: int,
        emitir_sinal: EmitirSinal,
    ) -> ResultadoVarredura:
        avaliacoes = avaliar_padroes(casos, pedidos_por_dimensao, self._limiares, data_referencia)
        emitidos: list[tuple[str, str]] = []
        suprimidos: list[tuple[str, str]] = []
        recusados: list[tuple[str, str]] = []
        for avaliacao in avaliacoes:
            if avaliacao.resultado == "abaixo_limiar_casos":
                continue
            motivo = _motivo_recusa(avaliacao)
            if motivo is not None:
                recusados.append((avaliacao.dimensao, motivo))
                self._log.registrar(
                    correlacao=correlacao,
                    evento=EVENTO_RECUSADO,
                    agente=AGENTE,
                    versao_config=versao_config,
                    resultado={"motivo": motivo},
                    detalhes={"dimensao": avaliacao.dimensao, "contagem": avaliacao.contagem},
                )
                continue
            self._registrar(correlacao, versao_config, EVENTO_AVALIADO, avaliacao)
            if not avaliacao.detectado:
                continue
            chave = (avaliacao.dimensao, avaliacao.valor)
            if self._pendente(AGENTE, avaliacao.dimensao, avaliacao.valor):
                suprimidos.append(chave)
                self._registrar(correlacao, versao_config, EVENTO_SUPRIMIDO, avaliacao)
                continue
            retorno = emitir_sinal(
                {
                    "tipo": TIPO_PADRAO,
                    "origem": AGENTE,
                    "destino": DESTINO_PADRAO,
                    "payload": avaliacao.payload(),
                }
            )
            # A Fila tem a mesma proteção: se ela acusar duplicado, o padrão conta como suprimido.
            (suprimidos if getattr(retorno, "duplicado", False) else emitidos).append(chave)
            self._registrar(
                correlacao,
                versao_config,
                EVENTO_EMITIDO,
                avaliacao,
                status_barramento=getattr(retorno, "status", None),
            )
        self._log.registrar(
            correlacao=correlacao,
            evento=EVENTO_VARREDURA,
            agente=AGENTE,
            versao_config=versao_config,
            resultado={
                "avaliados": len(avaliacoes),
                "emitidos": len(emitidos),
                "suprimidos": len(suprimidos),
                "recusados": len(recusados),
            },
            detalhes={
                "data_referencia": data_referencia.isoformat(),
                "janela_dias": self._limiares.janela_dias,
            },
        )
        return ResultadoVarredura(avaliacoes, tuple(emitidos), tuple(suprimidos), tuple(recusados))

    def _registrar(
        self,
        correlacao: str,
        versao_config: int,
        evento: str,
        avaliacao: AvaliacaoPadrao,
        *,
        status_barramento: Any = None,
    ) -> None:
        resultado: dict[str, Any] = {"resultado": avaliacao.resultado}
        if status_barramento is not None:
            resultado["status_barramento"] = str(status_barramento)
        self._log.registrar(
            correlacao=correlacao,
            evento=evento,
            agente=AGENTE,
            versao_config=versao_config,
            resultado=resultado,
            detalhes={
                "dimensao": avaliacao.dimensao,
                "valor_dimensao": avaliacao.valor,
                "pedidos": avaliacao.pedidos,
                "n_evidencias": len(avaliacao.evidencias),
                "decisoes": avaliacao.decisoes(),
            },
            chaves_isentas=_CHAVES_ISENTAS,
        )


def payload_jornada(
    *,
    seller_id: str,
    categoria_canonica: str,
    uf_destino: str,
    evento: EventoJornada,
    severidade: Severidade,
    caso_id: str,
) -> dict[str, Any]:
    """Payload de ``log_de_jornada`` (chave seller, categoria e UF de destino). Sem PII."""
    if evento not in _EVENTOS_JORNADA:
        raise ValueError("evento de jornada fora do contrato")
    if severidade not in _SEVERIDADES:
        raise ValueError("severidade fora do vocabulário baixa, media e alta")
    return {
        "seller_id": seller_id,
        "categoria_canonica": categoria_canonica,
        "uf_destino": uf_destino,
        "evento": evento,
        "severidade": severidade,
        "caso_id": caso_id,
    }


def registrar_jornada(
    *,
    seller_id: str,
    categoria_canonica: str,
    uf_destino: str,
    evento: EventoJornada,
    severidade: Severidade,
    caso_id: str,
    correlacao: str,
    versao_config: int,
    log: LogEstruturado,
    emitir_sinal: EmitirSinal,
) -> Any:
    """Emite ``log_de_jornada`` ao Amigão, só como log (Req 20.3), e registra a emissão.

    Devolve o retorno do Barramento, ou ``None`` quando um campo da chave foge do formato (o sinal
    não é emitido e o log registra só os nomes dos campos recusados). O sinal não carrega preço
    e o Amigão não o usa no cálculo
    (Req 20.9, 20.10).
    """
    campos = (
        ("seller_id", formato_seller_valido(seller_id)),
        ("uf_destino", formato_uf_valido(uf_destino)),
        ("categoria_canonica", formato_categoria_valido(categoria_canonica)),
        ("caso_id", formato_caso_id_valido(caso_id)),
    )
    invalidos = [nome for nome, ok in campos if not ok]
    if invalidos:
        # Só os nomes dos campos vão ao log, nunca os valores.
        log.registrar(
            correlacao=correlacao,
            evento=EVENTO_JORNADA_RECUSADA,
            agente=AGENTE,
            versao_config=versao_config,
            resultado={"motivo": "formato_invalido", "campos": invalidos},
        )
        return None
    payload = payload_jornada(
        seller_id=seller_id,
        categoria_canonica=categoria_canonica,
        uf_destino=uf_destino,
        evento=evento,
        severidade=severidade,
        caso_id=caso_id,
    )
    retorno = emitir_sinal(
        {"tipo": TIPO_JORNADA, "origem": AGENTE, "destino": DESTINO_JORNADA, "payload": payload}
    )
    status = getattr(retorno, "status", None)
    log.registrar(
        correlacao=correlacao,
        evento=EVENTO_JORNADA,
        agente=AGENTE,
        versao_config=versao_config,
        resultado={"status_barramento": None if status is None else str(status)},
        detalhes={"caso_id": caso_id, "evento": evento, "severidade": severidade},
        chaves_isentas=_CHAVES_ISENTAS,
    )
    return retorno
