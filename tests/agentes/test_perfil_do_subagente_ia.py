"""O ``ConfigLLM`` de cada Subagente_IA vem da config efetiva do subagente (Req 29.2, 29.8, 29.11).

Pendência P4 da integração final (tarefa 23.6): o S6 do Amigão montava o ``ConfigLLM`` com os
valores do agente, e o ``llm.perfil`` que o Console_Admin mostra no ``explicador_amigao`` não
chegava ao Gateway_LLM. O mesmo valia para o Reviews (S3 e S6), o Mercado (S4) e a Reativação
(S5). Os chats não têm subagente declarado e usam a config do agente, que é a que o Console mostra.

Os testes passam pelas funções de composição reais, sobre a ``config/`` do repositório, sem rede.
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from functools import cache
from typing import Any, Final

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from olist.composicao.mercado import _parametros_da_versao as parametros_mercado
from olist.composicao.reativacao import montar_parametros_da_reativacao
from olist.llm.gateway import ConfigLLM
from olist.nucleo.composicao_amigao import parametros_da_versao as parametros_amigao
from olist.nucleo.composicao_reviews import parametros_da_versao as parametros_reviews
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.modelos import ConjuntoConfiguracao
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes

INSTANTE: Final = datetime(2018, 8, 31, 12, 0, tzinfo=UTC)
PERFIS_EXTRAS: Final = ("simulado-agente", "simulado-sub")
#: Perfis que um nível pode definir. ``None`` é o nível sem ``llm.perfil`` (herda).
PERFIS: Final = ("simulado-padrao", *PERFIS_EXTRAS)


def _config_llm_amigao(viva: ConfiguracaoViva) -> dict[str, ConfigLLM]:
    return {"explicador_amigao": parametros_amigao(viva)(viva.vigente().versao).config_llm}


def _config_llm_reviews(viva: ConfiguracaoViva) -> dict[str, ConfigLLM]:
    p = parametros_reviews(viva)(viva.vigente().versao)
    return {"classificador": p.config_llm, "redator_review": p.config_llm_redator}


def _config_llm_mercado(viva: ConfiguracaoViva) -> dict[str, ConfigLLM]:
    return {"explicador_mercado": parametros_mercado(viva, (), viva.vigente().versao).config_llm}


def _config_llm_reativacao(viva: ConfiguracaoViva) -> dict[str, ConfigLLM]:
    p = montar_parametros_da_reativacao(viva)(viva.vigente().versao)
    return {"redator_mensagem": p.config_llm}


#: Agente -> (Subagentes_IA declarados, leitura do ``ConfigLLM`` de cada um pela composição).
AGENTES: Final[dict[str, tuple[tuple[str, ...], Callable[[ConfiguracaoViva], dict[str, Any]]]]] = {
    "amigao": (("explicador_amigao",), _config_llm_amigao),
    "reviews_alertas": (("classificador", "redator_review"), _config_llm_reviews),
    "mercado": (("explicador_mercado",), _config_llm_mercado),
    "reativacao": (("redator_mensagem",), _config_llm_reativacao),
}


@cache
def _base() -> ConjuntoConfiguracao:
    conjunto = carregar_conjunto()
    conjunto.perfis.extend(
        {"id": pid, "provedor": "simulado", "local": True} for pid in PERFIS_EXTRAS
    )
    return conjunto


def _viva(
    agente: str, perfil_agente: str | None, por_sub: Mapping[str, str | None]
) -> ConfiguracaoViva:
    conjunto = copy.deepcopy(_base())
    doc = conjunto.agentes[agente]
    if perfil_agente is not None:
        doc["llm"] = {**(doc.get("llm") or {}), "perfil": perfil_agente}
    for sub, perfil in por_sub.items():
        if perfil is not None:
            doc["subagentes"][sub] = {**doc["subagentes"][sub], "llm": {"perfil": perfil}}
    viva = ConfiguracaoViva(ServicoVersoes(RepositorioVersoesEmMemoria(), lambda: INSTANTE))
    viva.iniciar(conjunto, "teste")
    return viva


@pytest.mark.parametrize("agente", sorted(AGENTES))
def test_perfil_do_subagente_chega_ao_config_llm(agente: str) -> None:
    """Req 29.8 e 29.11: o perfil que a config efetiva do subagente mostra é o que o Gateway usa.
    Os outros campos de ``llm`` continuam herdados do agente e da Global (Req 29.2)."""
    subagentes, ler = AGENTES[agente]
    viva = _viva(agente, None, dict.fromkeys(subagentes, "simulado-sub"))
    configs = ler(viva)
    for sub in subagentes:
        efetiva = viva.vigente().efetiva(sub)
        assert efetiva.valores["llm"]["perfil"] == "simulado-sub"
        assert configs[sub].perfil == "simulado-sub", sub
        assert configs[sub].timeout_ms == int(efetiva.valores["llm"]["timeout_ms"])


def test_reviews_separa_o_perfil_do_classificador_e_do_redator() -> None:
    """Cada Subagente_IA do Reviews tem o próprio ``ConfigLLM`` (S3 e S6)."""
    viva = _viva(
        "reviews_alertas",
        None,
        {"classificador": "simulado-sub", "redator_review": "simulado-agente"},
    )
    configs = _config_llm_reviews(viva)
    assert configs["classificador"].perfil == "simulado-sub"
    assert configs["redator_review"].perfil == "simulado-agente"


nivel = st.one_of(st.none(), st.sampled_from(PERFIS))


@settings(max_examples=120, deadline=None)
@given(agente=st.sampled_from(sorted(AGENTES)), perfil_agente=nivel, data=st.data())
def test_config_llm_do_subagente_segue_a_heranca(
    agente: str, perfil_agente: str | None, data: st.DataObject
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 35: Herança de configuração. O
    ``llm.perfil`` do ``ConfigLLM`` de cada Subagente_IA é o do nível mais específico que o
    define (subagente, depois agente, depois Global) e é igual ao da config efetiva mostrada no
    Console_Admin."""
    subagentes, ler = AGENTES[agente]
    por_sub = {sub: data.draw(nivel, label=sub) for sub in subagentes}
    viva = _viva(agente, perfil_agente, por_sub)
    configs = ler(viva)
    global_ = _base().global_["llm"]["perfil"]
    for sub in subagentes:
        esperado = (
            por_sub[sub]
            or perfil_agente
            or _base().agentes[agente].get("llm", {}).get("perfil", global_)
        )
        assert configs[sub].perfil == esperado
        assert configs[sub].perfil == viva.vigente().efetiva(sub).valores["llm"]["perfil"]
