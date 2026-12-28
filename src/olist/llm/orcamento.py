"""Orcamento_LLM por agente e período, com alerta em 80% (Req 34.2, 34.3, 34.4).
O orçamento vem da configuração efetiva (``orcamento_llm``: unidade, limite, período e
``alerta_pct``). O consumo é contado por agente e por período. O período é calculado pela
Data_Referencia: ``diario`` usa o dia e ``mensal`` usa o mês civil. Nada aqui lê a data atual.
Quando o consumo chega ao limite, o Gateway_LLM para de chamar o LLM do agente e aplica a
Degradacao_Graciosa com o motivo ``orcamento_atingido`` (Req 34.3, ``ExecutorCadeia.degradar``).
A chamada que ultrapassa o limite termina normalmente, porque o gasto só é conhecido depois dela.
Ao chegar a ``alerta_pct`` o orçamento emite o evento ``llm_orcamento_alerta`` uma vez por
agente e período, para o Console_Admin notificar o Administrador (Req 34.4, 34.9). O evento usa a
porta ``RegistroEventos`` do módulo ``fallback``, ligada ao Log_Estruturado por
``olist.llm.registro_log`` (tarefa 8.8). O Gateway_LLM verifica o orçamento no passo 2 e soma os
tokens de cada resposta no passo 8.
O consumo fica num ``ArmazemConsumo``. A implementação padrão é em memória. A persistência entra
quando a plataforma ligar o estado (ADR-006).
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any, Final, Literal, Protocol

from olist.llm.adaptador import PerfilLLM
from olist.llm.fallback import EventoLLM, RegistroEventos, RegistroNulo

EVENTO_ALERTA_ORCAMENTO: Final = "llm_orcamento_alerta"
ALERTA_PCT_PADRAO: Final = 80

Unidade = Literal["tokens", "custo"]
Periodo = Literal["diario", "mensal"]
UNIDADES: Final = ("tokens", "custo")
PERIODOS: Final = ("diario", "mensal")


@dataclass(frozen=True)
class ConfigOrcamento:
    """Bloco ``orcamento_llm`` da configuração efetiva (contratos/configuracao/comum.json)."""

    unidade: Unidade
    limite: float
    periodo: Periodo
    alerta_pct: int = ALERTA_PCT_PADRAO

    def __post_init__(self) -> None:
        if self.unidade not in UNIDADES:
            raise ValueError(f"unidade de orçamento desconhecida: {self.unidade!r}")
        if self.periodo not in PERIODOS:
            raise ValueError(f"período de orçamento desconhecido: {self.periodo!r}")
        if not self.limite > 0:
            raise ValueError("o limite do orçamento precisa ser maior que zero")
        if not 1 <= self.alerta_pct <= 100:
            raise ValueError("alerta_pct precisa estar entre 1 e 100")

    @classmethod
    def de_valores(cls, valores: Mapping[str, Any]) -> ConfigOrcamento | None:
        """Lê ``orcamento_llm`` de ``ConfiguracaoEfetiva.valores``. Sem o bloco devolve ``None``."""
        bloco = valores.get("orcamento_llm")
        if not bloco:
            return None
        return cls(
            unidade=bloco["unidade"],
            limite=float(bloco["limite"]),
            periodo=bloco["periodo"],
            alerta_pct=int(bloco.get("alerta_pct", ALERTA_PCT_PADRAO)),
        )


def chave_do_periodo(periodo: Periodo, data_referencia: date) -> str:
    """Identifica o período do consumo: ``2018-08-29`` (diário) ou ``2018-08`` (mensal)."""
    if periodo == "diario":
        return data_referencia.isoformat()
    if periodo == "mensal":
        return f"{data_referencia.year:04d}-{data_referencia.month:02d}"
    raise ValueError(f"período de orçamento desconhecido: {periodo!r}")


def custo_da_chamada(perfil: PerfilLLM, tokens_entrada: int, tokens_saida: int) -> float:
    """Custo estimado: (tokens totais / 1000) * preço por mil tokens do perfil (design, 34.7).
    Perfil sem ``preco_mil_tokens`` (simulado, local) custa zero.
    """
    preco = perfil.preco_mil_tokens or 0.0
    return (tokens_entrada + tokens_saida) / 1000 * preco


@dataclass(frozen=True)
class EstadoOrcamento:
    """Situação do orçamento de um agente num período (forma de ``OrcamentoLlm`` da API)."""

    agente: str
    periodo_chave: str
    unidade: Unidade
    limite: float
    periodo: Periodo
    consumo: float
    alerta_pct: int

    @property
    def consumo_pct(self) -> float:
        return self.consumo / self.limite * 100

    @property
    def atingido(self) -> bool:
        """Consumo no limite ou acima: novas chamadas ao LLM do agente ficam bloqueadas."""
        return self.consumo >= self.limite

    @property
    def alerta(self) -> bool:
        """Consumo em ``alerta_pct`` ou acima. Comparação sem divisão, para não errar o 80%."""
        return self.consumo * 100 >= self.alerta_pct * self.limite


class ArmazemConsumo(Protocol):
    """Contador de consumo por agente e período."""

    def consumo(self, agente: str, periodo_chave: str) -> float: ...

    def somar(self, agente: str, periodo_chave: str, quantidade: float) -> float:
        """Acrescenta ``quantidade`` e devolve o consumo novo."""
        ...


class ArmazemEmMemoria:
    """Armazém em memória, seguro entre threads."""

    def __init__(self) -> None:
        self._valores: dict[tuple[str, str], float] = {}
        self._trava = threading.Lock()

    def consumo(self, agente: str, periodo_chave: str) -> float:
        with self._trava:
            return self._valores.get((agente, periodo_chave), 0.0)

    def somar(self, agente: str, periodo_chave: str, quantidade: float) -> float:
        with self._trava:
            novo = self._valores.get((agente, periodo_chave), 0.0) + quantidade
            self._valores[(agente, periodo_chave)] = novo
            return novo


def _estado_de(agente: str, config: ConfigOrcamento, chave: str, consumo: float) -> EstadoOrcamento:
    """``EstadoOrcamento`` do agente com o consumo já lido para a chave do período."""
    return EstadoOrcamento(
        agente=agente,
        periodo_chave=chave,
        unidade=config.unidade,
        limite=config.limite,
        periodo=config.periodo,
        consumo=consumo,
        alerta_pct=config.alerta_pct,
    )


def estados_por_agente(
    orcamento: OrcamentoLLM,
    agentes: Iterable[str],
    valores: Callable[[str], Mapping[str, Any]],
    data_referencia: date | None,
) -> list[EstadoOrcamento]:
    """Situação do Orcamento_LLM de cada agente com ``orcamento_llm`` configurado (Req 34.4, 34.8).

    ``valores(agente)`` devolve os valores efetivos do agente, os mesmos que o Gateway lê. Agente
    sem orçamento fica de fora. Sem Data_Referencia não houve chamada ao LLM no período, então o
    consumo é zero e ``periodo_chave`` fica vazio. Leitura de ``GET /v1/admin/orcamento-llm``.
    """
    estados: list[EstadoOrcamento] = []
    for agente in agentes:
        config = ConfigOrcamento.de_valores(valores(agente))
        if config is None:
            continue
        if data_referencia is None:
            estados.append(_estado_de(agente, config, "", 0.0))
        else:
            estados.append(orcamento.estado(agente, config, data_referencia))
    return estados


class OrcamentoLLM:
    """Controla o consumo do Orcamento_LLM de cada agente (Req 34.2, 34.3, 34.4)."""

    def __init__(
        self,
        armazem: ArmazemConsumo | None = None,
        registro: RegistroEventos | None = None,
    ) -> None:
        self._armazem: ArmazemConsumo = armazem or ArmazemEmMemoria()
        self._registro: RegistroEventos = registro or RegistroNulo()
        self._alertados: set[tuple[str, str]] = set()
        self._trava = threading.Lock()

    def estado(
        self, agente: str, config: ConfigOrcamento, data_referencia: date
    ) -> EstadoOrcamento:
        chave = chave_do_periodo(config.periodo, data_referencia)
        return _estado_de(agente, config, chave, self._armazem.consumo(agente, chave))

    def atingido(self, agente: str, config: ConfigOrcamento | None, data_referencia: date) -> bool:
        """Passo 2 do ``completar``: ``True`` manda aplicar a Degradacao_Graciosa (Req 34.3).
        Sem orçamento configurado o agente não tem limite.
        """
        if config is None:
            return False
        return self.estado(agente, config, data_referencia).atingido

    def registrar_consumo(
        self,
        agente: str,
        config: ConfigOrcamento | None,
        data_referencia: date,
        *,
        perfil: PerfilLLM,
        tokens_entrada: int,
        tokens_saida: int,
        subagente: str | None = None,
        correlacao: str | None = None,
    ) -> EstadoOrcamento | None:
        """Soma o gasto de uma chamada concluída e avisa ao cruzar ``alerta_pct`` (Req 34.4)."""
        if config is None:
            return None
        if tokens_entrada < 0 or tokens_saida < 0:
            raise ValueError("tokens não podem ser negativos")
        quantidade = (
            float(tokens_entrada + tokens_saida)
            if config.unidade == "tokens"
            else custo_da_chamada(perfil, tokens_entrada, tokens_saida)
        )
        chave = chave_do_periodo(config.periodo, data_referencia)
        novo = self._armazem.somar(agente, chave, quantidade)
        estado = _estado_de(agente, config, chave, novo)
        if estado.alerta and self._primeiro_alerta(agente, chave):
            self._registro.anexar(
                EventoLLM(
                    EVENTO_ALERTA_ORCAMENTO,
                    agente,
                    subagente,
                    correlacao,
                    {
                        "unidade": estado.unidade,
                        "periodo": estado.periodo,
                        "periodo_chave": chave,
                        "limite": estado.limite,
                        "consumo": estado.consumo,
                        "consumo_pct": round(estado.consumo_pct, 1),
                        "alerta_pct": estado.alerta_pct,
                        "atingido": estado.atingido,
                    },
                )
            )
        return estado

    def _primeiro_alerta(self, agente: str, chave: str) -> bool:
        with self._trava:
            if (agente, chave) in self._alertados:
                return False
            self._alertados.add((agente, chave))
            return True
