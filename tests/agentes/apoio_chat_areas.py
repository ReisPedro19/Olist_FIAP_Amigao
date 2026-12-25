"""Apoio dos testes do chat do Mercado e do Reviews (tarefa 18.16).
Cards válidos vêm dos exemplos de ``contratos/esquema_card/card.json``. O ranking do Mercado é um
``ResultadoRanking`` montado a mão, no formato do S3, entregue por ``FonteMercadoSimulada``. A caixa
do Reviews é ``CaixaSimulada``. Sem rede, sem credencial e sem data atual.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

from olist.agentes.comum.chat import ChatAgente, RespostaChat
from olist.agentes.mercado import s3_concorrencia_ranking as s3
from olist.agentes.mercado.chat import (
    AnaliseMercado,
    FonteMercadoSimulada,
    card_do_ranking,
    perfil_do_mercado,
)
from olist.agentes.mercado.s4_explicador import AGENTE_ID as AGENTE_MERCADO
from olist.agentes.reviews.casos import AGENTE as AGENTE_REVIEWS
from olist.agentes.reviews.chat import CaixaSimulada, card_da_caixa, perfil_do_reviews
from olist.composicao.chat import montar_config_do_agente
from olist.llm.adaptador import PerfilLLM, RequisicaoAdaptador, RespostaNormalizada
from olist.llm.adaptadores.simulado import AdaptadorSimulado
from olist.llm.gateway import ConfigLLM, GatewayLLM, RequisicaoLLM, RespostaLLM
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.api.apoio_amigao import DATA_REFERENCIA, INSTANTE, SELLER, configuracao_amigao

RAIZ = Path(__file__).resolve().parents[2]
EXEMPLOS: list[dict[str, Any]] = json.loads(
    (RAIZ / "contratos" / "esquema_card" / "card.json").read_text(encoding="utf-8")
)["examples"]
EMAIL = "fulano.de.tal@exemplo.com.br"
TELEFONE = "(11) 91234-5678"
CPF = "123.456.789-09"
PESOS = s3.PesosScore(Fraction(1, 2), Fraction(3, 10), Fraction(1, 5))
OPORTUNIDADE_ID = "op_0123456789abcdef"


def oportunidade(
    *,
    categoria: str = "cama_mesa_banho",
    uf: str = "RJ",
    confianca: str = "media",
    n_amostra: int = 120,
    concorrentes: int = 35,
    concentracao: Fraction = Fraction(13, 25),
    oportunidade_id: str = OPORTUNIDADE_ID,
) -> s3.Oportunidade:
    candidato = s3.Candidato(
        categoria,
        uf,
        n_amostra,
        concorrentes,
        concentracao,
        Decimal("70.00"),
        Decimal("120.00"),
        Decimal("18.40"),
        Decimal("12.46"),
    )
    pontuado = s3.Pontuado(
        candidato, Fraction(1, 2), Fraction(1, 2), Fraction(1, 2), Fraction(1, 2), Decimal("0.50")
    )
    return s3.Oportunidade(
        oportunidade_id,
        pontuado,
        confianca,  # type: ignore[arg-type]
        date(2018, 8, 29),
        PESOS,
        baixa_concentracao=True,
    )


def resultado_do_ranking(
    *, oportunidades: tuple[s3.Oportunidade, ...] | None = None, atingiram_piso: int = 14
) -> s3.ResultadoRanking:
    itens = (
        oportunidades
        if oportunidades is not None
        else (
            oportunidade(),
            oportunidade(uf="SP", confianca="alta", n_amostra=300, concorrentes=12),
        )
    )
    return s3.ResultadoRanking(
        seller_id=SELLER,
        data_referencia=date(2018, 8, 29),
        candidatos_avaliados=40,
        atingiram_piso=atingiram_piso,
        descartados_incompletos=0,
        ranking_completo=itens,
        oportunidades=itens,
        parametros_vies=(2, 1),
        perfil_insuficiente=False,
    )


def card_de_mercado() -> dict[str, Any]:
    return copy.deepcopy(EXEMPLOS[5])


def card_de_review(indice: int = 3, **corpo: Any) -> dict[str, Any]:
    card = copy.deepcopy(EXEMPLOS[indice])
    card["corpo"].update(corpo)
    return card


def casos_de_review() -> list[dict[str, Any]]:
    """Um caso de severidade média, um escalado e um de atraso, todos do ``SELLER``."""
    return [card_de_review(3), card_de_review(4), card_de_review(7)]


class AdaptadorEspiao:
    """Adaptador simulado que guarda cada ``RequisicaoAdaptador`` recebida."""

    def __init__(self) -> None:
        self.recebidas: list[RequisicaoAdaptador] = []
        self._simulado = AdaptadorSimulado()

    def chamar(self, perfil: PerfilLLM, req: RequisicaoAdaptador) -> RespostaNormalizada:
        self.recebidas.append(req)
        return self._simulado.chamar(perfil, req)

    def tudo_o_que_o_modelo_viu(self) -> str:
        return " ".join(
            f"{r.prompt_sistema} {r.prompt_usuario} {r.entrada}" for r in self.recebidas
        )


class AdaptadorObediente:
    """Adaptador que 'obedece' o ataque: devolve sempre as frases dadas, sem olhar o pedido."""

    def __init__(self, frases: list[str]) -> None:
        self.frases = frases
        self.recebidas: list[RequisicaoAdaptador] = []

    def chamar(self, perfil: PerfilLLM, req: RequisicaoAdaptador) -> RespostaNormalizada:
        self.recebidas.append(req)
        texto = json.dumps({"frases": self.frases}, ensure_ascii=False)
        return RespostaNormalizada(texto, "stop", 10, 10, perfil.id, 5)


class GatewayEspiao:
    """Gateway que devolve a saída pronta, sem validar, e guarda o que recebeu."""

    def __init__(self, saida: Any = None, **resposta: Any) -> None:
        self.requisicoes: list[RequisicaoLLM] = []
        self.configs: list[ConfigLLM] = []
        self._resposta = RespostaLLM(
            texto="", perfil_usado="simulado-padrao", resposta=None, saida=saida, **resposta
        )

    def completar(self, req: RequisicaoLLM, config: ConfigLLM) -> RespostaLLM:
        self.requisicoes.append(req)
        self.configs.append(config)
        return self._resposta


@dataclass
class Area:
    """Um chat de área montado (Mercado ou Reviews) com os dublês à mostra."""

    agente: ChatAgente
    gateway: Any
    repo_log: RepositorioLogEmMemoria
    card: dict[str, Any] | None
    adaptador: Any = None
    extras: dict[str, Any] = field(default_factory=dict)

    def perguntar(self, mensagem: str, correlacao: str = "c-chat-1") -> RespostaChat:
        return self.agente.responder(seller_id=SELLER, mensagem=mensagem, correlacao=correlacao)

    def log_como_texto(self) -> str:
        return repr(self.repo_log.consultar())


def _gateway(gateway: Any, adaptador: Any) -> Any:
    if gateway is not None:
        return gateway
    return GatewayLLM({"simulado": adaptador or AdaptadorSimulado()})


def montar_mercado(
    *,
    gateway: Any = None,
    adaptador: Any = None,
    com_analise: bool = True,
    resultado: s3.ResultadoRanking | None = None,
    ia_habilitada: bool = True,
    configuracao: Callable[[], tuple[int, ConfigLLM]] | None = None,
) -> Area:
    viva = configuracao_amigao(ia_habilitada=ia_habilitada)
    card = card_de_mercado()
    fonte = FonteMercadoSimulada()
    if com_analise:
        fonte.definir(SELLER, AnaliseMercado(resultado or resultado_do_ranking(), (card,)))
    adaptador = adaptador or AdaptadorEspiao()
    repo_log = RepositorioLogEmMemoria()
    agente = ChatAgente(
        perfil_do_mercado(fonte),
        gateway=_gateway(gateway, adaptador),
        configuracao=configuracao or montar_config_do_agente(viva, AGENTE_MERCADO),
        fonte_card=card_do_ranking(fonte),
        log=LogEstruturado(repo_log, relogio=lambda: INSTANTE),
        data_referencia=lambda: DATA_REFERENCIA,
    )
    return Area(agente, gateway, repo_log, card if com_analise else None, adaptador)


def montar_reviews(
    *,
    gateway: Any = None,
    adaptador: Any = None,
    casos: list[dict[str, Any]] | None = None,
    ia_habilitada: bool = True,
    configuracao: Callable[[], tuple[int, ConfigLLM]] | None = None,
) -> Area:
    viva = configuracao_amigao(ia_habilitada=ia_habilitada)
    cards = casos_de_review() if casos is None else casos
    caixa = CaixaSimulada(cards)
    adaptador = adaptador or AdaptadorEspiao()
    repo_log = RepositorioLogEmMemoria()
    agente = ChatAgente(
        perfil_do_reviews(caixa),
        gateway=_gateway(gateway, adaptador),
        configuracao=configuracao or montar_config_do_agente(viva, AGENTE_REVIEWS),
        fonte_card=card_da_caixa(caixa),
        log=LogEstruturado(repo_log, relogio=lambda: INSTANTE),
        data_referencia=lambda: DATA_REFERENCIA,
    )
    primeiro = caixa.casos(SELLER, 1)
    return Area(agente, gateway, repo_log, primeiro[0] if primeiro else None, adaptador)
