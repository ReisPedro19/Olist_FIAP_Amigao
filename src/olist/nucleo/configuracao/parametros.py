"""Catálogo dos Parametros_Calibraveis para a revisão mensal do PDCA (tarefa 7.8).

Requisitos: 48.2, 22.12 e 16.14. O checkpoint mensal (tarefa 21.4) exige, para cada parâmetro,
o valor mantido ou o novo valor, com responsável. Este módulo diz QUAIS são os parâmetros e lê o
valor efetivo e a origem de cada um na configuração. Os valores em si moram só nos arquivos de
``config/`` (Req 48.2): nenhum limiar aparece neste módulo.

Cada item é um par (id da configuração, caminho). O id é ``global`` ou o de um agente. Um
caminho pode ser herdado (por exemplo ``limites.amostra_minima`` em um agente vem da Global), e
``origem`` informa de onde veio. A lista legível está em
``docs/governanca/parametros-calibraveis.md``, e um teste confere que as duas coincidem.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final

from olist.nucleo.configuracao.heranca import ID_GLOBAL, CampoEfetivo, resolver, resolver_global
from olist.nucleo.configuracao.modelos import ConjuntoConfiguracao, Origem
from olist.nucleo.configuracao.recarga import ConfiguracaoViva


@dataclass(frozen=True)
class ParametroCalibravel:
    """Identifica um parâmetro: ``config_id`` (``global`` ou agente) e ``caminho`` no YAML."""

    config_id: str
    caminho: str

    @property
    def nome(self) -> str:
        """Nome completo ``<config>.<caminho>``, o ``nome`` do checkpoint PDCA (OpenAPI)."""
        return f"{self.config_id}.{self.caminho}"


@dataclass(frozen=True)
class ParametroEfetivo:
    """Um parâmetro com o valor efetivo e o nível de onde o valor veio."""

    parametro: ParametroCalibravel
    valor: Any
    origem: Origem


def _p(config_id: str, *caminhos: str) -> tuple[ParametroCalibravel, ...]:
    return tuple(ParametroCalibravel(config_id, c) for c in caminhos)


PARAMETROS_CALIBRAVEIS: Final[tuple[ParametroCalibravel, ...]] = (
    *_p(
        ID_GLOBAL,
        "limites.amostra_minima",
        "ia_habilitada",
        "retencao_dias.log_estruturado",
        "retencao_dias.caso_review",
        "retencao_dias.grupo_reativacao",
        "retencao_dias.reativacao_mensagem",
        "retencao_dias.opt_out",
        "rate_limit.requisicoes_por_minuto",
    ),
    *_p(
        "amigao",
        "limites.amostra_minima",
        "risco.prob_atraso_media",
        "risco.prob_atraso_alta",
        "frete.sinal_pesa_pct",
        "confianca.n_alta",
        "confianca.n_media",
        "confianca.rota_alta",
        "confianca.rota_media",
        "sinais.validade_risco_logistico_alto_dias",
        "sinais.validade_atendimento_recentemente_aberto_dias",
        "padrao_recorrente.janela_dias",
        "padrao_recorrente.limiar_analises_risco_alto",
        "parametros_amigao.fator_cubagem",
        "parametros_amigao.tempo_estimado_sql_regra_ms",
        "parametros_amigao.faixas_cubagem",
    ),
    *_p(
        "reviews_alertas",
        "limites.max_frases",
        "severidade.limite_baixa_dias",
        "severidade.limite_media_dias",
        "severidade.categorias_criticas",
        "roteamento.score_limiar",
        "roteamento.confianca_zera_score",
        "roteamento.limiar_duvida_confianca",
        "padrao_recorrente.janela_dias",
        "padrao_recorrente.limiar_casos",
        "padrao_recorrente.limiar_taxa_atraso",
    ),
    *_p(
        "mercado",
        "limites.amostra_minima",
        "ranking.limiar_concentracao",
        "ranking.corte_por_categoria",
        "ranking.exposicao_minima",
        "ranking.confianca_n_alta",
        "ranking.pesos.demanda",
        "ranking.pesos.espaco",
        "ranking.pesos.concorrencia",
        "sazonalidade.limiar_media",
        "sazonalidade.limiar_alta",
    ),
    *_p(
        "reativacao",
        "frequencia_mensal_max",
        "grupo_controle.proporcao_controle",
        "oferta.coocorrencia_minima",
        "oferta.cupom",
    ),
)


def parametros_efetivos(conjunto: ConjuntoConfiguracao) -> list[ParametroEfetivo]:
    """Valor efetivo e origem de cada Parametro_Calibravel presente na configuração (22.12).

    Parâmetro que nenhum nível define, ou de agente ausente do conjunto, fica de fora.
    """
    campos: dict[str, dict[str, CampoEfetivo]] = {}
    achados: list[ParametroEfetivo] = []
    for p in PARAMETROS_CALIBRAVEIS:
        if p.config_id not in campos:
            if p.config_id == ID_GLOBAL:
                efetiva = resolver_global(conjunto)
            elif p.config_id in conjunto.agentes:
                efetiva = resolver(conjunto, p.config_id)
            else:
                continue
            campos[p.config_id] = {c.caminho: c for c in efetiva.campos}
        campo = campos[p.config_id].get(p.caminho)
        if campo is not None:
            achados.append(ParametroEfetivo(p, campo.valor, campo.origem))
    return achados


def valores_por_nome(conjunto: ConjuntoConfiguracao) -> dict[str, Any]:
    """Valor efetivo de cada Parametro_Calibravel por nome completo, na ordem do catálogo."""
    return {p.parametro.nome: p.valor for p in parametros_efetivos(conjunto)}


def parametros_da_versao(
    configuracao: ConfiguracaoViva, versao: int | None = None
) -> tuple[int, dict[str, Any]]:
    """Número e valores dos Parametros_Calibraveis numa versão (``None``: a vigente). É a
    ``FonteParametros`` do checkpoint PDCA (tarefa 21.4)."""
    alvo = configuracao.vigente() if versao is None else configuracao.na_versao(versao)
    return alvo.versao, valores_por_nome(alvo.conjunto())
