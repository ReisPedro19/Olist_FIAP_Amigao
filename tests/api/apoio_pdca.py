"""Apoio dos testes de ``/v1/admin/pdca`` (tarefa 21.4).

``servico_de_contrato`` monta o ``ServicoPdcaApi`` com a configuração real de ``config/``, o
retrato real (``montar_retrato``) sobre as linhas fixas de indicadores e métricas dos apoios da
21.2 e da 21.3, e um repositório em memória. ``Snapshots`` guarda cada pedido de gravação do
snapshot dos indicadores. Data_Referencia 2018-10-17: o checkpoint devido é ``pdca-2018-09``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from olist.api.rotas.pdca import ServicoPdcaApi, montar_retrato
from olist.dados.indicadores import LinhaIndicador
from olist.nucleo.barramento import TIPOS_AUTORIZADOS
from olist.nucleo.configuracao.parametros import parametros_da_versao
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.observabilidade.log_estruturado import (
    EntradaLog,
    LogEstruturado,
    RepositorioLogEmMemoria,
)
from olist.observabilidade.pdca import RepositorioPdcaEmMemoria, ServicoPdca
from tests.api.apoio_indicadores import linhas_de_exemplo
from tests.api.apoio_metricas import servico_de_contrato as metricas_de_contrato
from tests.observabilidade.apoio_pdca import CORTE, REF, viva_real


@dataclass
class Snapshots:
    """Fonte de indicadores que registra cada ``(corte, mes)`` gravado."""

    gravados: list[tuple[date, date]] = field(default_factory=list)

    def __call__(self, corte: date, mes: date) -> Sequence[LinhaIndicador]:
        self.gravados.append((corte, mes))
        return linhas_de_exemplo(mes)


@dataclass
class MontagemApi:
    servico: ServicoPdcaApi
    viva: ConfiguracaoViva
    snapshots: Snapshots
    repo_log: RepositorioLogEmMemoria


def montar_api(
    *,
    data_referencia: date | None = REF,
    viva: ConfiguracaoViva | None = None,
    entradas_log: Sequence[EntradaLog] = (),
) -> MontagemApi:
    viva = viva or viva_real()
    vivo = viva
    snapshots = Snapshots()
    repo_log = RepositorioLogEmMemoria()
    metricas = metricas_de_contrato(data_referencia=CORTE)

    def retrato(mes: date, corte: date) -> Mapping[str, Any]:
        return montar_retrato(
            mes,
            corte,
            indicadores=snapshots,
            metricas=metricas,
            entradas_log=lambda: entradas_log,
            caminhos_sinais=TIPOS_AUTORIZADOS,
        )

    def parametros(versao: int | None) -> tuple[int, Mapping[str, Any]]:
        return parametros_da_versao(vivo, versao)

    servico = ServicoPdcaApi(
        data_referencia=lambda: data_referencia,
        pdca=ServicoPdca(
            repositorio=RepositorioPdcaEmMemoria(),
            parametros=parametros,
            retrato=retrato,
            log=LogEstruturado(repo_log, relogio=lambda: datetime(2018, 10, 17, 12, tzinfo=UTC)),
        ),
    )
    return MontagemApi(servico, viva, snapshots, repo_log)


def servico_de_contrato() -> ServicoPdcaApi:
    """Serviço do teste de contrato: o checkpoint de 2018-09 já aberto, sem registro."""
    m = montar_api()
    m.servico.pdca.garantir(REF, correlacao="c-abertura")
    return m.servico
