"""Apoio dos testes do checkpoint PDCA (tarefa 21.4).

A configuração é a real de ``config/`` (todos os agentes), numa ``ConfiguracaoViva`` em memória
com relógio fixo. O retrato é falso e conta as chamadas: o teste confere que ele só roda na
abertura. A Data_Referencia padrão é 2018-10-17, cujo checkpoint é o de 2018-09. Nada lê a data
atual e nada usa rede.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any, Final

from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.parametros import parametros_da_versao
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from olist.observabilidade.pdca import (
    PedidoRevisao,
    RepositorioPdca,
    RepositorioPdcaEmMemoria,
    ServicoPdca,
)

REF: Final = date(2018, 10, 17)
MES: Final = date(2018, 9, 1)
CORTE: Final = date(2018, 9, 30)
ID: Final = "pdca-2018-09"
ADMIN: Final = "admin-demo"
LIMIAR: Final = "mercado.ranking.limiar_concentracao"
PROPORCAO: Final = "reativacao.grupo_controle.proporcao_controle"
IA: Final = "global.ia_habilitada"


def viva_real() -> ConfiguracaoViva:
    """A configuração de ``config/`` como versão 1."""
    viva = ConfiguracaoViva(
        ServicoVersoes(RepositorioVersoesEmMemoria(), lambda: datetime(2018, 10, 17, tzinfo=UTC))
    )
    viva.iniciar(carregar_conjunto(), "carga-inicial")
    return viva


def aplicar_valor(viva: ConfiguracaoViva, nome: str, valor: Any, responsavel: str = ADMIN) -> int:
    """Troca um Parametro_Calibravel no documento do próprio nível (``PUT .../config``) e devolve
    a versão vigente depois da troca (a mesma, se o valor não mudou). Só para os testes: o
    checkpoint nunca chama isto."""
    config_id, caminho = nome.split(".", 1)
    conjunto = viva.vigente().conjunto()
    documento = copy.deepcopy(
        conjunto.global_ if config_id == "global" else conjunto.agentes[config_id]
    )
    *pais, folha = caminho.split(".")
    alvo = documento
    for chave in pais:
        alvo = alvo.setdefault(chave, {})
    alvo[folha] = valor
    viva.aplicar(config_id, documento, responsavel)
    return viva.vigente().versao


@dataclass
class RetratoFalso:
    """``FonteRetrato`` que só devolve agregados e guarda os pedidos."""

    chamadas: list[tuple[date, date]] = field(default_factory=list)

    def __call__(self, mes: date, corte: date) -> Mapping[str, Any]:
        self.chamadas.append((mes, corte))
        return {
            "indicadores": [{"indicador": "recompra", "valor": 0.0312, "motivo": None}],
            "metricas": [{"agente": "mercado"}],
            "vies_concentracao": {"execucoes_s3": 0},
            "caminhos_sinais": ["risco_logistico_alto"],
        }


@dataclass
class Montagem:
    servico: ServicoPdca
    viva: ConfiguracaoViva
    repo: RepositorioPdca
    repo_log: RepositorioLogEmMemoria
    retrato: RetratoFalso


def montar(
    *, viva: ConfiguracaoViva | None = None, repo: RepositorioPdca | None = None
) -> Montagem:
    viva = viva or viva_real()
    repo = repo or RepositorioPdcaEmMemoria()
    repo_log = RepositorioLogEmMemoria()
    retrato = RetratoFalso()
    vivo = viva

    def parametros(versao: int | None) -> tuple[int, Mapping[str, Any]]:
        return parametros_da_versao(vivo, versao)

    servico = ServicoPdca(
        repositorio=repo,
        parametros=parametros,
        retrato=retrato,
        log=LogEstruturado(repo_log, relogio=lambda: datetime(2018, 10, 17, 12, tzinfo=UTC)),
    )
    return Montagem(servico, viva, repo, repo_log, retrato)


def todos_mantidos(m: Montagem, checkpoint_id: str = ID) -> list[PedidoRevisao]:
    return [PedidoRevisao(p.nome, "mantido") for p in m.servico.obter(checkpoint_id).parametros]
