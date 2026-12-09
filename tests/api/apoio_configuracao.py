"""Apoio dos testes da API que dependem da configuração viva (tarefa 10.9)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from tests.nucleo.configuracao.conftest import conjunto_basico


class RelogioMonotonico:
    """Relógio de intervalos controlado pelo teste: só avança quando o teste manda."""

    def __init__(self, inicio: float = 1000.0) -> None:
        self.t = inicio

    def __call__(self) -> float:
        return self.t

    def avancar(self, segundos: float) -> None:
        self.t += segundos


def configuracao_viva(*, limite: int | None = None, ia_habilitada: bool = True) -> ConfiguracaoViva:
    """Configuração viva com a Global real, ``rate_limit`` e ``ia_habilitada`` dados."""
    conjunto = conjunto_basico(
        amigao={"agente": "amigao", "tipo": "agente", "limites": {"max_frases": 3}}
    )
    conjunto.global_["rate_limit"] = {"requisicoes_por_minuto": limite}
    conjunto.global_["ia_habilitada"] = ia_habilitada
    viva = ConfiguracaoViva(
        ServicoVersoes(RepositorioVersoesEmMemoria(), lambda: datetime(2018, 8, 29, 12, tzinfo=UTC))
    )
    viva.iniciar(conjunto, "carga-inicial")
    return viva


def global_com(viva: ConfiguracaoViva, **campos: Any) -> dict[str, Any]:
    """Cópia da Global vigente com os ``campos`` trocados."""
    documento: dict[str, Any] = viva.vigente().conjunto().global_
    documento.update(campos)
    return documento
