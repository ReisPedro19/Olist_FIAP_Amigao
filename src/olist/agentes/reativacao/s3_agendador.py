"""Reativação S3 Agendador, Subagente_Regra (tarefa 19.4; Req 18.12, 18.14 a 18.16, 19.4, 19.13,
19.14, 23.3; R-17).

Contrato de saída: ``contratos/subagentes/reativacao_s3_agendador.json``. Decisões e premissas:
``docs/decisoes/reativacao-s3-agendador.md``.

**Janelas (18.14, glossário "Segunda_Janela").** A Janela_Tipica da categoria principal vem do
S2 (``inicio_dias``, ``fim_dias``). O ciclo tem ``D = fim_dias - inicio_dias + 1`` dias e a janela
``k`` (k >= 1) é ``[inicio_dias + (k-1)·D, fim_dias + (k-1)·D]`` dias após a última compra, com as
duas bordas inclusivas. As janelas são contíguas: a janela ``k + 1`` abre no dia seguinte ao fim
da janela ``k``. ``dias`` é a recência do S2 (dias de calendário entre a última compra e a
Data_Referencia).

**Estado da Janela_Tipica na Data_Referencia** (``EstadoJanela``, fora do contrato):
- ``futura``: ``dias < inicio_dias``. Nenhuma janela abriu; o S3 grava ``proximo_disparo`` na
  abertura da janela 1 e não prepara mensagem (18.12, motivo ``janela_fechada``);
- ``aberta``: o cliente está na janela 1;
- ``vencida``: a janela 1 já fechou e o cliente está na Segunda_Janela (k = 2) ou em uma janela
  posterior. Como as janelas são contíguas, a janela vigente está aberta.

**Decisão, na ordem** (a primeira que casa define o ``motivo``):
1. ``janela_fechada`` (18.12): estado ``futura``;
2. ``reclamacao_em_aberto`` (18.5, 18.16, 23.3): reclamação em aberto na janela vigente ``k``.
   Mensagem e cupom ficam bloqueados até a abertura da janela ``k + 1`` (a Segunda_Janela em
   relação à vigente), que vai em ``proximo_disparo`` e em ``bloqueado_ate``. Nessa data o S1
   reavalia a elegibilidade completa (18.15). Se a reclamação continuar aberta, a mesma regra
   empurra o bloqueio para ``k + 2`` (18.16);
3. ``ja_enviado_no_mes`` (19.4, 19.13, R-17): a contagem de mensagens de reativação do cliente em
   ``aprovada`` ou ``contato_confirmado`` aprovadas no mês civil da Data_Referencia (do dia 1 até a
   própria Data_Referencia) é maior ou igual a ``frequencia_mensal_max``. O bloqueio vale até o
   dia 1 do mês seguinte (``bloqueado_ate``). O motivo existe só aqui (decisão #193-P1);
4. sem motivo: janela aberta, a mensagem segue para o S4.

**Limite mensal e a tabela de mensagens.** As mensagens chegam pela porta
``ContadorMensagensDoMes`` (injetável, ADR-008). Desde a tarefa 20.3, ``ContadorMensagensPorFuncao``
a liga à tabela ``reativacao_mensagem``, em que a ação ``aprovar`` grava ``aprovada_em`` (raiz de
composição: ``montar_contador_mensagens_reativacao``). A REGRA da contagem (status que contam, mês
civil, nada depois da Data_Referencia) é ``contar_no_mes``, aqui, e não depende de a porta filtrar.
``ContadorMensagensVazio`` continua para os testes sobre o dataset sem Estado.

**Grupo_Controle (R-16, 22.11).** O S3 vem depois do Grupo_Controle: ``agendar`` só aceita
clientes do ``tratamento`` e recusa qualquer outro, para que o controle nunca ganhe agendamento
nem mensagem.

**Sem data atual, sem PII.** A Data_Referencia é argumento obrigatório e o módulo não lê o
relógio. ``frequencia_mensal_max`` vem da configuração efetiva (Req 19.14, 48.2), sem valor literal
aqui. O cliente aparece só como ``cliente_pseudo``. O módulo não registra log, e nenhuma exceção
carrega pseudônimo.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Final, Literal, Protocol, cast

from olist.agentes.comum.pseudonimo import PADRAO
from olist.agentes.reativacao.grupo_controle import ResultadoGrupoControle
from olist.agentes.reativacao.s1_elegibilidade import ResultadoElegibilidade
from olist.agentes.reativacao.s2_segmentacao import ResultadoSegmentacao

EstadoJanela = Literal["futura", "aberta", "vencida"]
Motivo = Literal["janela_fechada", "reclamacao_em_aberto", "ja_enviado_no_mes"]
StatusMensagem = Literal["sugerida", "aprovada", "rejeitada", "contato_confirmado", "indisponivel"]

#: Ordem da decisão do S3. A primeira que casa define o motivo.
PRECEDENCIA: Final[tuple[Motivo, ...]] = (
    "janela_fechada",
    "reclamacao_em_aberto",
    "ja_enviado_no_mes",
)
ESTADOS_JANELA: Final[tuple[EstadoJanela, ...]] = ("futura", "aberta", "vencida")
#: Estados da máquina de ``reativacao_mensagem`` (design, "Mensagem").
STATUS_MENSAGEM: Final[frozenset[str]] = frozenset(
    {"sugerida", "aprovada", "rejeitada", "contato_confirmado", "indisponivel"}
)
#: R-17: a Plataforma não envia, então "já enviado" conta as aprovadas e as confirmadas.
STATUS_CONTAM: Final[frozenset[str]] = frozenset({"aprovada", "contato_confirmado"})


class ErroAgendador(RuntimeError):
    """Configuração, entrada ou mensagem fora do esperado. Sem dado de cliente na mensagem."""


def _data(valor: Any, nome: str) -> date:
    if not isinstance(valor, date) or isinstance(valor, datetime):
        raise ValueError(f"{nome} é obrigatória e deve ser uma data, sem hora")
    return valor


def _inteiro(valor: Any, nome: str, minimo: int) -> int:
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < minimo:
        raise ErroAgendador(f"{nome} deve ser inteiro maior ou igual a {minimo}.")
    return valor


# --- Funções puras das janelas (design, "Bloqueio até a Segunda_Janela") ----------------------


def duracao_ciclo(inicio_dias: int, fim_dias: int) -> int:
    """``D = fim_dias - inicio_dias + 1`` (18.14)."""
    _inteiro(inicio_dias, "inicio_dias", 0)
    _inteiro(fim_dias, "fim_dias", inicio_dias)
    return fim_dias - inicio_dias + 1


def janela(k: int, inicio_dias: int, fim_dias: int) -> tuple[int, int]:
    """Janela ``k`` em dias após a última compra, bordas inclusivas (18.14)."""
    _inteiro(k, "k", 1)
    d = duracao_ciclo(inicio_dias, fim_dias)
    return inicio_dias + (k - 1) * d, fim_dias + (k - 1) * d


def janela_vigente(dias: int, inicio_dias: int, fim_dias: int) -> int | None:
    """Índice ``k`` da janela que contém ``dias``; ``None`` antes da abertura da janela 1."""
    _inteiro(dias, "dias", 0)
    d = duracao_ciclo(inicio_dias, fim_dias)
    if dias < inicio_dias:
        return None
    return (dias - inicio_dias) // d + 1


def estado_janela(dias: int, inicio_dias: int, fim_dias: int) -> EstadoJanela:
    """Estado da Janela_Tipica (janela 1) na Data_Referencia."""
    k = janela_vigente(dias, inicio_dias, fim_dias)
    if k is None:
        return "futura"
    return "aberta" if k == 1 else "vencida"


def inicio_do_mes(data_referencia: date) -> date:
    """Dia 1 do mês civil da Data_Referencia."""
    return data_referencia.replace(day=1)


def inicio_do_mes_seguinte(data_referencia: date) -> date:
    """Dia 1 do mês civil seguinte ao da Data_Referencia."""
    ano, mes = divmod(data_referencia.year * 12 + data_referencia.month, 12)
    return date(ano, mes + 1, 1)


# --- Limite mensal (19.4, 19.13, 19.14, R-17) -------------------------------------------------


@dataclass(frozen=True)
class MensagemReativacao:
    """O que o limite mensal precisa de uma mensagem de ``reativacao_mensagem`` (tarefa 20.3).
    ``aprovada_em`` é a Data_Referencia da ação ``aprovar``; nula enquanto não foi aprovada."""

    cliente_pseudo: str
    status: StatusMensagem
    aprovada_em: date | None


class ContadorMensagensDoMes(Protocol):
    """Porta das mensagens de reativação já registradas (``ContadorMensagensPorFuncao`` sobre
    ``reativacao_mensagem``, 20.3). A porta pode devolver mensagens de outros meses ou estados: o
    filtro é da REGRA ``contar_no_mes``."""

    def mensagens(
        self, clientes: Collection[str], *, inicio: date, fim: date
    ) -> Iterable[MensagemReativacao]:
        """Mensagens dos ``clientes`` aprovadas entre ``inicio`` e ``fim`` (inclusive)."""
        ...


class ContadorMensagensVazio:
    """Nenhuma mensagem registrada (testes sobre o dataset, sem Estado)."""

    def mensagens(
        self, clientes: Collection[str], *, inicio: date, fim: date
    ) -> tuple[MensagemReativacao, ...]:
        return ()


#: ``(clientes, inicio=, fim=) -> [(cliente_pseudo, estado, aprovada_em)]``. A raiz de composição
#: liga a ``dados.estado.ArmazemReativacaoMensagem.aprovadas_entre`` (tarefa 20.3).
LerMensagens = Callable[..., Sequence[tuple[str, str, date | None]]]


class ContadorMensagensPorFuncao:
    """``ContadorMensagensDoMes`` sobre a tabela ``reativacao_mensagem`` (tarefa 20.3). Converte
    as linhas em ``MensagemReativacao`` sem filtrar: estado desconhecido chega à REGRA
    ``contar_no_mes``, que falha fechada."""

    def __init__(self, ler: LerMensagens) -> None:
        self._ler = ler

    def mensagens(
        self, clientes: Collection[str], *, inicio: date, fim: date
    ) -> tuple[MensagemReativacao, ...]:
        linhas = self._ler(sorted(clientes), inicio=inicio, fim=fim)
        return tuple(
            MensagemReativacao(cliente_pseudo=p, status=cast(StatusMensagem, e), aprovada_em=a)
            for p, e, a in linhas
        )


@dataclass
class ContadorMensagensEmMemoria:
    """Mensagens em memória, para testes e para a demonstração. Devolve todas as mensagens dos
    clientes pedidos, de qualquer mês e estado, para que o filtro da REGRA seja exercitado."""

    registradas: list[MensagemReativacao] = field(default_factory=list)

    def mensagens(
        self, clientes: Collection[str], *, inicio: date, fim: date
    ) -> tuple[MensagemReativacao, ...]:
        alvo = set(clientes)
        return tuple(m for m in self.registradas if m.cliente_pseudo in alvo)


def contar_no_mes(
    mensagens: Iterable[MensagemReativacao], *, data_referencia: date
) -> dict[str, int]:
    """REGRA R-17: por ``cliente_pseudo``, quantas mensagens em ``aprovada`` ou
    ``contato_confirmado`` foram aprovadas no mês civil da Data_Referencia, do dia 1 até a
    própria Data_Referencia. Mensagem aprovada depois da Data_Referencia não conta (replay
    determinístico, R-04). Estado desconhecido, ou aprovada sem data, levanta ``ErroAgendador``:
    o pipeline responde ``ERRO_INTERNO`` (R-21) em vez de liberar um envio a mais."""
    _data(data_referencia, "data_referencia")
    inicio = inicio_do_mes(data_referencia)
    contagem: dict[str, int] = {}
    for m in mensagens:
        if m.status not in STATUS_MENSAGEM:
            raise ErroAgendador("Mensagem de reativação com estado desconhecido.")
        if m.status not in STATUS_CONTAM:
            continue
        if m.aprovada_em is None:
            raise ErroAgendador("Mensagem aprovada sem data de aprovação.")
        aprovada_em = _data(m.aprovada_em, "aprovada_em")
        if inicio <= aprovada_em <= data_referencia:
            contagem[m.cliente_pseudo] = contagem.get(m.cliente_pseudo, 0) + 1
    return contagem


def limite_atingido(enviadas_no_mes: int, frequencia_mensal_max: int) -> bool:
    """``ja_enviado_no_mes`` quando a contagem é maior ou igual ao limite (19.13)."""
    return enviadas_no_mes >= frequencia_mensal_max


# --- Entrada, parâmetros e saída ---------------------------------------------------------------


@dataclass(frozen=True)
class ParametrosAgendador:
    """Parametro_Calibravel do S3: ``frequencia_mensal_max`` (padrão 1, Req 19.13, 19.14)."""

    frequencia_mensal_max: int

    def __post_init__(self) -> None:
        _inteiro(self.frequencia_mensal_max, "frequencia_mensal_max", 1)

    @classmethod
    def de_valores(cls, valores: Mapping[str, Any]) -> ParametrosAgendador:
        """Valores efetivos da Reativação (``ConfiguracaoEfetiva.valores``)."""
        try:
            return cls(valores["frequencia_mensal_max"])
        except (KeyError, TypeError) as erro:
            raise ErroAgendador("A configuração efetiva não tem frequencia_mensal_max.") from erro


@dataclass(frozen=True)
class EntradaAgendador:
    """O que o S3 precisa de um cliente: recência e Janela_Tipica do S2 e a reclamação do S1."""

    cliente_pseudo: str
    recencia_dias: int
    inicio_dias: int
    fim_dias: int
    reclamacao_em_aberto: bool

    def __post_init__(self) -> None:
        if not isinstance(self.cliente_pseudo, str) or not PADRAO.fullmatch(self.cliente_pseudo):
            raise ErroAgendador("O S3 recebeu um cliente sem pseudônimo.")
        _inteiro(self.recencia_dias, "recencia_dias", 0)
        duracao_ciclo(self.inicio_dias, self.fim_dias)

    @classmethod
    def de_etapas(cls, s1: ResultadoElegibilidade, s2: ResultadoSegmentacao) -> EntradaAgendador:
        """Junta o resultado do S1 e o do S2 do mesmo cliente. Só aceita quem o S2 segmenta:
        elegível ou bloqueado por ``reclamacao_em_aberto`` (P10 da 19.1, S2-P7)."""
        if s1.cliente_pseudo != s2.cliente_pseudo:
            raise ErroAgendador("S1 e S2 de clientes diferentes no S3.")
        if not (s1.elegivel or s1.reavaliar_na_segunda_janela):
            raise ErroAgendador("O S3 recebeu um cliente excluído pelo S1.")
        return cls(
            cliente_pseudo=s2.cliente_pseudo,
            recencia_dias=s2.recencia_dias,
            inicio_dias=s2.inicio_dias,
            fim_dias=s2.fim_dias,
            reclamacao_em_aberto=s1.reavaliar_na_segunda_janela,
        )


@dataclass(frozen=True)
class ResultadoAgendador:
    """Saída do S3. ``como_dict`` segue o contrato; ``estado``, ``ultima_compra`` e
    ``enviadas_no_mes`` vão só ao Log_Estruturado e à fila (tarefa 20.4)."""

    cliente_pseudo: str
    data_referencia: date
    estado: EstadoJanela
    janela_aberta: bool
    k: int
    proximo_disparo: date | None
    bloqueado_ate: date | None
    motivo: Motivo | None
    ultima_compra: date
    enviadas_no_mes: int

    @property
    def prepara_mensagem(self) -> bool:
        """Só sem motivo a mensagem segue para o S4 (18.12, 19.4, 23.3)."""
        return self.motivo is None

    def como_dict(self) -> dict[str, Any]:
        return {
            "cliente_pseudo": self.cliente_pseudo,
            "janela_aberta": self.janela_aberta,
            "k": self.k,
            "proximo_disparo": None
            if self.proximo_disparo is None
            else self.proximo_disparo.isoformat(),
            "bloqueado_ate": None if self.bloqueado_ate is None else self.bloqueado_ate.isoformat(),
            "motivo": self.motivo,
        }


def decidir(
    entrada: EntradaAgendador,
    *,
    data_referencia: date,
    enviadas_no_mes: int,
    frequencia_mensal_max: int,
) -> ResultadoAgendador:
    """REGRA pura do S3 para um cliente: aplica a ``PRECEDENCIA`` na Data_Referencia."""
    _data(data_referencia, "data_referencia")
    _inteiro(enviadas_no_mes, "enviadas_no_mes", 0)
    _inteiro(frequencia_mensal_max, "frequencia_mensal_max", 1)
    dias, inicio, fim = entrada.recencia_dias, entrada.inicio_dias, entrada.fim_dias
    ultima = data_referencia - timedelta(days=dias)
    estado = estado_janela(dias, inicio, fim)
    k_vigente = janela_vigente(dias, inicio, fim)

    motivo: Motivo | None
    proximo: date | None = None
    bloqueado: date | None = None
    if k_vigente is None:
        k, aberta, motivo = 1, False, "janela_fechada"
        proximo = ultima + timedelta(days=janela(1, inicio, fim)[0])
    else:
        k, aberta = k_vigente, True
        if entrada.reclamacao_em_aberto:
            motivo = "reclamacao_em_aberto"
            proximo = ultima + timedelta(days=janela(k + 1, inicio, fim)[0])
            bloqueado = proximo
        elif limite_atingido(enviadas_no_mes, frequencia_mensal_max):
            motivo = "ja_enviado_no_mes"
            bloqueado = inicio_do_mes_seguinte(data_referencia)
        else:
            motivo = None
    return ResultadoAgendador(
        cliente_pseudo=entrada.cliente_pseudo,
        data_referencia=data_referencia,
        estado=estado,
        janela_aberta=aberta,
        k=k,
        proximo_disparo=proximo,
        bloqueado_ate=bloqueado,
        motivo=motivo,
        ultima_compra=ultima,
        enviadas_no_mes=enviadas_no_mes,
    )


def agendar(
    entradas: Iterable[EntradaAgendador],
    *,
    data_referencia: date,
    parametros: ParametrosAgendador,
    contador: ContadorMensagensDoMes,
    grupo: ResultadoGrupoControle,
) -> tuple[ResultadoAgendador, ...]:
    """S3 Agendador dos clientes de ``tratamento`` (R-16), em ordem de ``cliente_pseudo``.
    Recusa cliente de controle, fora do Grupo_Controle desta Data_Referencia ou repetido."""
    _data(data_referencia, "data_referencia")
    if grupo.data_referencia != data_referencia:
        raise ErroAgendador("Grupo_Controle de outra Data_Referencia no S3.")
    tratamento = frozenset(grupo.tratamento)
    alvos: dict[str, EntradaAgendador] = {}
    for e in entradas:
        if e.cliente_pseudo not in tratamento:
            raise ErroAgendador("O S3 recebeu um cliente fora do tratamento.")
        if e.cliente_pseudo in alvos:
            raise ErroAgendador("O S3 recebeu o mesmo cliente duas vezes.")
        alvos[e.cliente_pseudo] = e
    if not alvos:
        return ()
    contagem = contar_no_mes(
        contador.mensagens(
            frozenset(alvos), inicio=inicio_do_mes(data_referencia), fim=data_referencia
        ),
        data_referencia=data_referencia,
    )
    return tuple(
        decidir(
            alvos[p],
            data_referencia=data_referencia,
            enviadas_no_mes=contagem.get(p, 0),
            frequencia_mensal_max=parametros.frequencia_mensal_max,
        )
        for p in sorted(alvos)
    )


def contagem_por_motivo(resultados: Iterable[ResultadoAgendador]) -> dict[str, int]:
    """Quantidade de clientes por motivo (``segue`` sem motivo), na ordem da ``PRECEDENCIA``.
    Só números: serve ao resumo e ao Log_Estruturado sem pseudônimo."""
    contagem: dict[str, int] = {"segue": 0, **dict.fromkeys(PRECEDENCIA, 0)}
    for r in resultados:
        contagem[r.motivo or "segue"] += 1
    return contagem


def contagem_por_estado(resultados: Iterable[ResultadoAgendador]) -> dict[str, int]:
    """Quantidade de clientes por estado da Janela_Tipica, na ordem de ``ESTADOS_JANELA``."""
    contagem: dict[str, int] = dict.fromkeys(ESTADOS_JANELA, 0)
    for r in resultados:
        contagem[r.estado] += 1
    return contagem
