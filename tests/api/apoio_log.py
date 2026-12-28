"""Apoio dos testes de ``GET /v1/log`` e da Fila de Análise Humana na API (tarefa 21.5).

Aplicação real em Modo_Simulado, sem rede e sem credenciais, com o Log_Estruturado em memória, o
``RegistroAutoria`` ligado ao log e à API, a Fila de Análise Humana e relógios injetados.
``registrar_como`` grava uma entrada como se viesse de uma requisição do autor dado: vincula a
correlação, registra e desvincula, o mesmo que a API faz numa requisição.
"""

from __future__ import annotations

import copy
import itertools
import json
from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Final

from olist.api.app import criar_app
from olist.nucleo.analise_humana import FilaAnaliseHumana, RepositorioAnaliseHumanaEmMemoria
from olist.observabilidade.log_estruturado import (
    Autoria,
    EntradaLog,
    LogEstruturado,
    RegistroAutoria,
    RepositorioLogEmMemoria,
)
from tests.api.apoio_configuracao import RelogioMonotonico
from tests.api.cliente_asgi import ClienteAsgi, Resposta

S1: Final = "seller_001"
S2: Final = "seller_002"
CAB_S1: Final = {"X-Demo-Usuario": f"seller:{S1}"}
CAB_S2: Final = {"X-Demo-Usuario": f"seller:{S2}"}
CAB_ADMIN: Final = {"X-Demo-Usuario": "admin-demo"}
DO_S1: Final = Autoria("seller", S1)
DO_S2: Final = Autoria("seller", S2)
DO_ADMIN: Final = Autoria("administrador", None)
INICIO: Final = datetime(2018, 8, 20, 12, tzinfo=UTC)
PSEUDO: Final = "cp1_" + "9f2c4b7a1d3e5f60a8b9c0d1e2f30415"
SEGREDO: Final = "sk-" + "Zx9Yw8Vu7Ts6Rq5Po4Nm3Lk2"
EMAIL: Final = "fulano@exemplo.com"

_SINAIS: Final = Path(__file__).resolve().parents[2] / "contratos" / "sinais" / "sinal.json"


class Relogio:
    """Relógio do log: cada leitura devolve o instante atual e avança ``passo``."""

    def __init__(self, inicio: datetime = INICIO, passo: timedelta = timedelta(minutes=1)) -> None:
        self.agora = inicio
        self.passo = passo

    def __call__(self) -> datetime:
        valor = self.agora
        self.agora += self.passo
        return valor


def sinal_padrao_uf() -> dict[str, Any]:
    """O exemplo ``padrao_recorrente`` de ``contratos/sinais/sinal.json`` (dimensão UF)."""
    exemplos = json.loads(_SINAIS.read_text(encoding="utf-8"))["examples"]
    return copy.deepcopy(next(e for e in exemplos if e["tipo"] == "padrao_recorrente"))


def sinal_padrao_seller() -> dict[str, Any]:
    """Padrão por seller, do Amigão: ``valor`` e evidência têm 32 hexadecimais."""
    sinal = sinal_padrao_uf()
    sinal["origem"] = "amigao"
    sinal["correlacao"] = "c-amigao-1"
    sinal["payload"] = {
        "origem": "amigao",
        "dimensao": "seller",
        "valor": "3442f8959a84dea7ee197c632cb2df15",
        "contagem": 4,
        "janela_dias": 30,
        "limiar": 3,
        "casos_minimos": 3,
        "evidencias": ["0b9d6c1e-5a4f-4e2b-9c3d-7f8e6a5b4c3d"],
    }
    return sinal


def fila_de_exemplo(log: LogEstruturado, relogio: Callable[[], datetime]) -> FilaAnaliseHumana:
    """Fila com ``ah-0001`` pendente (UF) e ``ah-0002`` já decidido (seller)."""
    fila = FilaAnaliseHumana(RepositorioAnaliseHumanaEmMemoria(), log, relogio)
    fila.registrar(sinal_padrao_uf())
    fila.registrar(sinal_padrao_seller())
    fila.decidir("ah-0002", "sem_acao", "admin-demo")
    return fila


class MontagemLog:
    """App com log, autoria e fila. ``sem_autoria`` monta a app sem o ``RegistroAutoria``."""

    def __init__(self, *, sem_autoria: bool = False, sem_fila: bool = False) -> None:
        self.repo = RepositorioLogEmMemoria()
        self.relogio = Relogio()
        self.autoria = RegistroAutoria()
        self.log = LogEstruturado(
            self.repo, relogio=self.relogio, autoria=None if sem_autoria else self.autoria
        )
        self.fila = fila_de_exemplo(self.log, self.relogio)
        contador = itertools.count(1)
        self.app = criar_app(
            ambiente="demo",
            auth_modo="simulado",
            log=self.log,
            sellers_demo=[S1, S2],
            gerar_correlacao=lambda: f"c-req-{next(contador):04d}",
            relogio_monotonico=RelogioMonotonico(),
            fila_analise_humana=None if sem_fila else self.fila,
            autoria=None if sem_autoria else self.autoria,
        )
        self.cliente = ClienteAsgi(self.app)
        self._correlacoes: Iterator[int] = itertools.count(1)

    def registrar_como(
        self, autoria: Autoria | None, *, correlacao: str | None = None, **campos: Any
    ) -> EntradaLog:
        """Grava uma entrada como se viesse de uma requisição de ``autoria`` (nulo = sem autor)."""
        correlacao = correlacao or f"c-teste-{next(self._correlacoes):04d}"
        if autoria is not None:
            self.autoria.vincular(correlacao, autoria)
        try:
            campos.setdefault("evento", "evento_de_teste")
            return self.log.registrar(correlacao=correlacao, **campos)
        finally:
            if autoria is not None:
                self.autoria.desvincular(correlacao)

    def get(self, caminho: str, cabecalhos: Mapping[str, str] = CAB_S1) -> Resposta:
        return self.cliente.requisitar("GET", caminho, cabecalhos=dict(cabecalhos))

    def post(self, caminho: str, corpo: Any, cabecalhos: Mapping[str, str] = CAB_ADMIN) -> Resposta:
        cab = {**cabecalhos, "Content-Type": "application/json"}
        bruto = corpo if isinstance(corpo, bytes) else json.dumps(corpo).encode("utf-8")
        return self.cliente.requisitar("POST", caminho, cabecalhos=cab, corpo=bruto)

    def todas_as_paginas(
        self, caminho: str, cabecalhos: Mapping[str, str] = CAB_S1, limite: int = 2
    ) -> list[dict[str, Any]]:
        """Segue o ``proximo_cursor`` até o fim e devolve os itens na ordem recebida."""
        separador = "&" if "?" in caminho else "?"
        itens: list[dict[str, Any]] = []
        cursor: str | None = None
        for _ in range(1000):
            alvo = f"{caminho}{separador}limite={limite}" + (f"&cursor={cursor}" if cursor else "")
            corpo = self.get(alvo, cabecalhos).json()
            itens.extend(corpo["itens"])
            cursor = corpo["proximo_cursor"]
            if cursor is None:
                return itens
        raise AssertionError("paginação sem fim")
