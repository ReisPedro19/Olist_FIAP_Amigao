"""Apoio dos testes da API do Mercado (tarefa 18.8).
Monta o ``ServicoMercado`` em Modo_Simulado: configuração viva com o ``mercado.yaml`` real, pipeline
S1 a S4 reais sobre um banco da Carga_CSV com CSVs mínimos (as mesmas fixtures do S3), o Estado em
memória migrado de verdade (``interesse_mercado`` e ``relatorio_semanal``), o Montador de Card e o
``RepositorioCardsEmMemoria``. A Data_Referencia, a versão e os relógios são injetados: nada lê a
data atual, e nada usa rede ou credencial.
``AnalisadorFixo`` devolve análises prontas, para os testes de contrato não repetirem o SQL.
"""

from __future__ import annotations

import copy
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import astuple, dataclass, field, replace
from datetime import UTC, date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

import duckdb

from olist.agentes.mercado.pipeline import AGENTE_ID, AnaliseMercado, PipelineMercado
from olist.agentes.mercado.relatorio_semanal import montar_linha
from olist.agentes.mercado.s1_atualidade import ResultadoPortao
from olist.api.rotas.mercado import ServicoMercado
from olist.composicao.mercado import (
    montar_agente_mercado,
    montar_orquestrador_mercado,
    montar_parametros_do_mercado,
    montar_pipeline_mercado,
    montar_servico_mercado,
    montar_servico_relatorio_semanal,
)
from olist.dados.estado import ArmazemInteresseMercado, LinhaRelatorioSemanal, preparar_estado
from olist.dados.repositorio import RepositorioDuckDB
from olist.nucleo.acoes import RepositorioCardsEmMemoria
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.agentes.test_mercado_relatorio_semanal import _assinatura, _com_piso
from tests.agentes.test_mercado_s3_concorrencia_ranking import _banco, _cenario

REF = date(2018, 8, 20)
QUINTA = date(2018, 8, 23)
CARGA = "carga-2018-08-20"
INSTANTE = datetime(2018, 8, 23, 12, 0, tzinfo=UTC)
MINIMA = 2
#: Sellers do banco de exemplo. s1 e s2 assinam, s5 assina sem pedido (perfil incompleto), s4 tem
#: assinatura vencida e s3 nunca assinou.
ASSINANTE = "s2"
ASSINANTE_SEM_PEDIDO = "s5"
NAO_ASSINANTE = "s3"
ASSINATURAS = (
    ("s1", "plus", "2018-01-01", None),
    ("s2", "plus", "2018-01-01", "2018-12-31"),
    ("s4", "plus", "2018-01-01", "2018-08-01"),
    ("s5", "plus", "2018-08-01", None),
)


@lru_cache(maxsize=1)
def banco_de_exemplo() -> Path:
    """Banco da Carga_CSV compartilhado pela sessão de testes (só leitura)."""
    pasta = Path(tempfile.mkdtemp(prefix="olist-mercado-"))
    caminho = _banco(pasta, _cenario())
    _assinatura(caminho, *ASSINATURAS)
    return caminho


def configuracao_viva(*, habilitado: bool = True) -> ConfiguracaoViva:
    """Configuração viva com o ``config/agentes/mercado.yaml`` real."""
    conjunto = carregar_conjunto()
    mercado = copy.deepcopy(conjunto.agentes["mercado"])
    mercado["habilitado"] = habilitado
    conjunto.agentes["mercado"] = mercado
    viva = ConfiguracaoViva(ServicoVersoes(RepositorioVersoesEmMemoria(), lambda: INSTANTE))
    viva.iniciar(conjunto, "carga-inicial")
    return viva


@dataclass
class Montagem:
    servico: ServicoMercado
    pipeline: PipelineMercado
    cards: RepositorioCardsEmMemoria
    estado: duckdb.DuckDBPyConnection
    log: LogEstruturado
    repositorio_log: RepositorioLogEmMemoria
    configuracao: ConfiguracaoViva
    data: list[date | None] = field(default_factory=lambda: [REF])

    def eventos(self, tipo: str) -> list[Any]:
        return [e for e in self.repositorio_log.consultar() if e.evento == tipo]

    def registrar_interesse(
        self, seller: str, categoria: str, uf: str, acao: str, ref: date = REF
    ) -> None:
        ArmazemInteresseMercado(self.estado.cursor()).registrar(
            id_=f"{seller}|{categoria}|{uf}|{acao}",
            seller_id=seller,
            categoria=categoria,
            uf=uf,
            acao=acao,
            data_referencia=ref,
            ts=INSTANTE,
        )


def montar(
    estado: duckdb.DuckDBPyConnection,
    *,
    minima: int = MINIMA,
    carga_id: str | None = CARGA,
    data: date | None = REF,
    banco: Path | None = None,
    configuracao: ConfiguracaoViva | None = None,
) -> Montagem:
    """Serviço do Mercado sobre o banco de exemplo e um Estado em memória já migrado."""
    viva = configuracao if configuracao is not None else configuracao_viva()
    carga = duckdb.connect(str(banco or banco_de_exemplo()), read_only=True)
    repositorio_log = RepositorioLogEmMemoria()
    log = LogEstruturado(repositorio_log, lambda: INSTANTE)
    pipeline = montar_pipeline_mercado(
        configuracao=viva,
        fabrica_fonte=lambda: RepositorioDuckDB(AGENTE_ID, carga.cursor()),
        carga_id=lambda: carga_id,
        parametros_da_versao=_com_piso(montar_parametros_do_mercado(viva), minima),
    )
    cards = RepositorioCardsEmMemoria()
    agente = montar_agente_mercado(
        relatorio=montar_servico_relatorio_semanal(
            pipeline=pipeline, log=log, con=estado, relogio=lambda: INSTANTE
        ),
        log=log,
    )
    referencia: list[date | None] = [data]
    servico = montar_servico_mercado(
        configuracao=viva,
        log=log,
        repositorio_cards=cards,
        pipeline=pipeline,
        con=estado,
        nomes_categoria={"cama_mesa_banho": "Cama, mesa e banho"},
        orquestrador=montar_orquestrador_mercado(
            configuracao=viva, log=log, agente=agente, relogio=lambda: INSTANTE
        ),
        data_referencia=lambda: referencia[0],
    )
    return Montagem(servico, pipeline, cards, estado, log, repositorio_log, viva, referencia)


def estado_em_memoria() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:")
    preparar_estado(con, None, "demo")
    return con


class AnalisadorFixo:
    """Pipeline falso: análises prontas por seller, sem SQL. Seller sem análise não assina."""

    def __init__(
        self,
        analises: Mapping[str, AnaliseMercado],
        *,
        falha: Callable[[], Exception] | None = None,
    ) -> None:
        self._analises = dict(analises)
        self._falha = falha
        self.chamadas = 0

    def assinante(self, seller_id: str, data_referencia: date | None) -> bool:
        return seller_id in self._analises and self._analises[seller_id].assinante

    def analisar(
        self,
        seller_id: str,
        data_referencia: date | None,
        versao_config: int,
        *,
        correlacao: str | None = None,
    ) -> AnaliseMercado:
        self.chamadas += 1
        if self._falha is not None:
            raise self._falha()
        analise = self._analises.get(seller_id)
        if analise is None:
            return AnaliseMercado(
                seller_id,
                data_referencia,
                versao_config,
                ResultadoPortao(seller_id, False, None),
            )
        return replace(analise, versao_config=versao_config)


def analise_de_exemplo(seller: str = ASSINANTE) -> AnaliseMercado:
    """Análise real (S1 a S4) do seller de exemplo, calculada uma vez por seller."""
    return _analise_cacheada(seller)


@lru_cache(maxsize=8)
def _analise_cacheada(seller: str) -> AnaliseMercado:
    estado = estado_em_memoria()
    try:
        montagem = montar(estado)
        return montagem.pipeline.analisar(seller, REF, 1, correlacao="c-apoio")
    finally:
        estado.close()


def servico_de_contrato(
    seller: str, *, habilitado: bool = True, com_relatorio: bool = True
) -> tuple[ServicoMercado, duckdb.DuckDBPyConnection]:
    """Serviço do Mercado para o teste de contrato: o ``seller`` assina e tem relatório, e
    qualquer outro seller não assina. Sem SQL: a análise é a do pipeline real, calculada uma vez."""
    estado = estado_em_memoria()
    montagem = montar(estado, configuracao=configuracao_viva(habilitado=habilitado))
    analise = replace(analise_de_exemplo(), seller_id=seller)
    linha = montar_linha(replace(analise, data_referencia=QUINTA), INSTANTE)
    return (
        replace(
            montagem.servico,
            analisador=AnalisadorFixo({seller: analise}),
            ler_relatorio=lambda quem: (
                LinhaRelatorioSemanal(*astuple(linha)) if com_relatorio and quem == seller else None
            ),
        ),
        estado,
    )
