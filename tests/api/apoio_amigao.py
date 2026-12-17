"""Apoio dos testes do pipeline e da rota do Amigão (tarefa 13.3).

Monta a pilha inteira em Modo_Simulado: configuração viva com o ``amigao.yaml`` real, Orquestrador,
``AgenteAmigao``, Gateway_LLM com o adaptador simulado, Montador de Card e ``ServicoAmigao``. A
fonte de dados é falsa (linhas de SQL prontas, com contagem de chamadas e barreira para provar o
paralelismo). Sem rede, sem credenciais e sem data atual: os relógios são injetados.
"""

from __future__ import annotations

import copy
import itertools
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from olist.agentes.amigao import s3_estimador_frete as s3
from olist.agentes.amigao import s4_risco_logistico as s4
from olist.agentes.amigao.pipeline import AgenteAmigao, PipelineAmigao
from olist.api.montador_card import MontadorCard
from olist.api.rotas.amigao import ServicoAmigao
from olist.dados.cache import CacheTTL
from olist.dados.repositorio import Registro
from olist.llm.adaptadores.simulado import AdaptadorSimulado
from olist.llm.gateway import GatewayLLM
from olist.nucleo.acoes import RepositorioCardsEmMemoria
from olist.nucleo.composicao_amigao import parametros_da_versao
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from olist.nucleo.orquestrador import Orquestrador
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria

DATA_REFERENCIA = date(2018, 8, 20)
INSTANTE = datetime(2018, 8, 20, 12, tzinfo=UTC)
SELLER = "seller_001"
ID_FORMULARIO = "0b6c4c3e-1d2a-4f8b-9c3d-5e6f7a8b9c0d"
CATEGORIA = "cama_mesa_banho"
NOME_EXIBICAO = "Cama, mesa e banho"


def formulario(**campos: Any) -> dict[str, Any]:
    """O formulário do exemplo do OpenAPI (cama_mesa_banho, R$ 95, SP), com os campos trocados."""
    base: dict[str, Any] = {
        "id_formulario": ID_FORMULARIO,
        "seller_id": SELLER,
        "categoria": CATEGORIA,
        "preco": 95,
        "peso_g": 1200,
        "altura_cm": 10,
        "largura_cm": 30,
        "comprimento_cm": 40,
        "uf_vendedor": "SP",
        "rascunho_cadastro_id": None,
    }
    base.update(campos)
    return base


def mapear_categoria(valor: str | None) -> str | None:
    """Mapeador de categoria do S1 para o teste: só conhece as categorias da fonte falsa."""
    return valor if valor in {CATEGORIA, "moveis_escritorio"} else None


# ------------------------------------------------------------------------------------ relógios
class RelogioMonotonico:
    """Relógio de intervalos que só avança quando o teste manda (``avancar``)."""

    def __init__(self) -> None:
        self._t = 1000.0
        self._trava = threading.Lock()

    def __call__(self) -> float:
        with self._trava:
            return self._t

    def avancar(self, segundos: float) -> None:
        with self._trava:
            self._t += segundos


# ------------------------------------------------------------------------------------ fonte falsa
def linha_benchmark(**mudancas: Any) -> Registro:
    base: Registro = {
        "categoria_existe": True,
        "n": 45,
        "preco_min": Decimal("10.00"),
        "p25": Decimal("70.00"),
        "p50": Decimal("89.90"),
        "p75": Decimal("120.00"),
        "preco_max": Decimal("500.00"),
        "preco_alvo": Decimal("89.90"),
        "n_ate_preco": 25,
    }
    return {**base, **mudancas}


def linha_frete(**mudancas: Any) -> Registro:
    base: Registro = {
        "categoria_existe": True,
        "n": 40,
        "soma_frete": Decimal("736.00"),  # média 18,40
        "frete_p75": Decimal("22.00"),
        "mediana_categoria": Decimal("17.00"),
    }
    return {**base, **mudancas}


def linhas_risco(atrasados_em_sp: int = 15) -> list[Registro]:
    """Três destinos com amostra de sobra. SP com 5% de atraso é ``baixa`` com o padrão."""
    return [
        {
            "uf_destino": uf,
            "n": 300,
            "atrasados": atrasados,
            "prazo_medio_dias": 12.0,
            "pedidos_categoria": 300,
        }
        for uf, atrasados in (("SP", atrasados_em_sp), ("RJ", 15), ("MG", 15))
    ]


@dataclass
class FonteFalsa:
    """``FonteConsulta`` com linhas prontas, contagem de chamadas e falha sob demanda.

    ``barreira``: cada consulta espera as três etapas SQL chegarem juntas. Em execução sequencial a
    barreira estoura o prazo, então o teste só passa se S2, S3 e S4 rodam ao mesmo tempo.
    ``antes_de``: função chamada no início de cada consulta (por exemplo, avançar um relógio).
    """

    benchmark: Registro = field(default_factory=linha_benchmark)
    frete: Registro = field(default_factory=linha_frete)
    risco: list[Registro] = field(default_factory=linhas_risco)
    nome_exibicao: str | None = NOME_EXIBICAO
    falhas: dict[str, Exception] = field(default_factory=dict)
    barreira: threading.Barrier | None = None
    antes_de: Callable[[str], None] | None = None
    chamadas: list[tuple[str, dict[str, object]]] = field(default_factory=list)
    simultaneas_max: int = 0
    _ativas: int = 0
    _trava: threading.Lock = field(default_factory=threading.Lock)

    def consultar(self, nome: str, parametros: Mapping[str, object]) -> list[Registro]:
        with self._trava:
            self.chamadas.append((nome, dict(parametros)))
            self._ativas += 1
            self.simultaneas_max = max(self.simultaneas_max, self._ativas)
        try:
            if self.antes_de is not None:
                self.antes_de(nome)
            if self.barreira is not None:
                self.barreira.wait()
            if nome in self.falhas:
                raise self.falhas[nome]
            if nome == s3.CONSULTA:
                return [dict(self.frete)]
            if nome == s4.CONSULTA:
                return [dict(r) for r in self.risco]
            return [dict(self.benchmark)]
        finally:
            with self._trava:
                self._ativas -= 1

    def ler(
        self,
        visao: str,
        colunas: Sequence[str] | None = None,
        filtros: Mapping[str, object] | None = None,
    ) -> list[Registro]:
        assert visao == "v_amigao_produto"
        return [] if self.nome_exibicao is None else [{"nome_exibicao": self.nome_exibicao}]

    def consultas(self, nome: str) -> list[dict[str, object]]:
        return [p for n, p in self.chamadas if n == nome]


# ------------------------------------------------------------------------------------ montagem
def configuracao_amigao(
    *, habilitado: bool = True, ia_habilitada: bool = True, **ajustes: Any
) -> ConfiguracaoViva:
    """Configuração viva com o ``config/agentes/amigao.yaml`` real e as chaves de ``ajustes``."""
    conjunto = carregar_conjunto()
    conjunto.global_["ia_habilitada"] = ia_habilitada
    amigao = copy.deepcopy(conjunto.agentes["amigao"])
    amigao["habilitado"] = habilitado
    amigao.update(copy.deepcopy(ajustes))
    conjunto.agentes["amigao"] = amigao
    viva = ConfiguracaoViva(ServicoVersoes(RepositorioVersoesEmMemoria(), lambda: INSTANTE))
    viva.iniciar(conjunto, "carga-inicial")
    return viva


@dataclass
class SinaisEmitidos:
    """``emitir_sinal`` do Orquestrador, substituído por um registro dos sinais pedidos."""

    sinais: list[Mapping[str, Any]] = field(default_factory=list)

    def __call__(self, sinal: Mapping[str, Any]) -> Any:
        self.sinais.append(sinal)
        return None


@dataclass
class Montagem:
    servico: ServicoAmigao
    pipeline: PipelineAmigao
    orquestrador: Orquestrador
    viva: ConfiguracaoViva
    fonte: FonteFalsa
    relogio: RelogioMonotonico
    repo_log: RepositorioLogEmMemoria
    cards: RepositorioCardsEmMemoria
    sinais: SinaisEmitidos


def montar_amigao(
    *,
    fonte: FonteFalsa | None = None,
    viva: ConfiguracaoViva | None = None,
    gateway: GatewayLLM | None = None,
    relogio: RelogioMonotonico | None = None,
    data_referencia: date = DATA_REFERENCIA,
) -> Montagem:
    fonte = fonte or FonteFalsa()
    viva = viva or configuracao_amigao()
    relogio = relogio or RelogioMonotonico()
    repo_log = RepositorioLogEmMemoria()
    log = LogEstruturado(repo_log, relogio=lambda: INSTANTE)
    sinais = SinaisEmitidos()
    # O relógio do cache é de data e hora, independente do relógio de intervalos do pipeline.
    cache_frete = CacheTTL(ttl=timedelta(hours=s3.TTL_CACHE_HORAS), relogio=lambda: INSTANTE)
    cache_risco = CacheTTL(ttl=timedelta(hours=s4.TTL_CACHE_HORAS), relogio=lambda: INSTANTE)
    pipeline = PipelineAmigao(
        mapear=mapear_categoria,
        fabrica_fonte=lambda: fonte,
        gateway=gateway or GatewayLLM({"simulado": AdaptadorSimulado()}),
        cache_frete=cache_frete,
        cache_risco=cache_risco,
        relogio_monotonico=relogio,
    )
    orquestrador = Orquestrador(
        viva,
        log,
        {"amigao": AgenteAmigao(pipeline, parametros_da_versao(viva))},
        relogio=lambda: INSTANTE,
        fabrica_emissor=lambda _envelope: sinais,
        modo_simulado=lambda: True,
    )
    cards = RepositorioCardsEmMemoria()
    contador = itertools.count(1)
    servico = ServicoAmigao(
        orquestrador=orquestrador,
        montador=MontadorCard(log),
        log=log,
        data_referencia=lambda: data_referencia,
        relogio_monotonico=relogio,
        gerar_card_id=lambda: f"card-amigao-{next(contador):04d}",
        repositorio_cards=cards,
    )
    return Montagem(servico, pipeline, orquestrador, viva, fonte, relogio, repo_log, cards, sinais)
