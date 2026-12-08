"""Herança e configuração efetiva com origem (tarefa 7.3).

Requisitos: 29.2, 29.3, 29.4, 29.8, 28.8 e 31.5.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
import yaml

from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.heranca import (
    resolver,
    resolver_global,
    resolver_por_id,
    resolver_todas,
    validar_efetivas,
)
from olist.nucleo.configuracao.modelos import ConjuntoConfiguracao, buscar, niveis_do_agente
from tests.nucleo.configuracao.conftest import conjunto_basico


def _conjunto() -> ConjuntoConfiguracao:
    return conjunto_basico(
        reviews_alertas={
            "agente": "reviews_alertas",
            "tipo": "agente",
            "habilitado": False,
            "limites": {"max_frases": 4},
            "llm": {"temperatura": 0.5, "fallback": ["a", "b"]},
            "severidade": {"categorias_criticas": ["cama_mesa_banho"]},
            "subagentes": {
                "classificador": {
                    "tipo": "subagente_ia",
                    "llm": {"perfil": "ollama-local", "fallback": []},
                    "limites": {"amostra_minima": 50},
                },
                "redator_review": {"tipo": "subagente_ia", "habilitado": True},
                "roteador_risco": {"tipo": "subagente_regra"},
                "detector_atraso": {"tipo": "subagente_sql", "limites": {"max_frases": 9}},
            },
        }
    )


def _origens(efetiva: Any) -> dict[str, str]:
    return {c.caminho: c.origem for c in efetiva.campos}


def test_campo_ausente_usa_o_nivel_imediatamente_acima() -> None:
    """29.2, 29.3: sub > agente > global, e o nível acima é o imediato, não o global."""
    conjunto = _conjunto()
    sub = resolver(conjunto, "reviews_alertas", "redator_review")
    origens = _origens(sub)
    assert sub.valores["limites"]["max_frases"] == 4  # do agente, e não 3 da Global
    assert origens["limites.max_frases"] == "agente"
    assert origens["limites.amostra_minima"] == "global"
    assert sub.valores["habilitado"] is True and origens["habilitado"] == "subagente"
    assert sub.valores["llm"]["temperatura"] == 0.5 and origens["llm.temperatura"] == "agente"
    assert origens["llm.timeout_ms"] == "global"
    assert origens["idioma"] == "global"


def test_bloco_se_combina_por_chave_e_lista_e_substituida_inteira() -> None:
    conjunto = _conjunto()
    sub = resolver(conjunto, "reviews_alertas", "classificador")
    assert sub.valores["llm"]["perfil"] == "ollama-local"  # troca só o perfil (31.5)
    assert sub.valores["llm"]["temperatura"] == 0.5  # herdado do agente
    assert sub.valores["llm"]["max_tokens"] == conjunto.global_["llm"]["max_tokens"]
    assert sub.valores["llm"]["fallback"] == []  # lista vazia substitui ["a", "b"]
    assert sub.origem_de("llm.fallback") == "subagente"
    assert sub.origem_de("limites.amostra_minima") == "subagente"
    assert sub.origem_de("limites.max_frases") == "agente"
    agente = resolver(conjunto, "reviews_alertas")
    assert agente.valores["llm"]["fallback"] == ["a", "b"]


def test_agente_sem_subagente_mostra_origem_global_e_agente() -> None:
    efetiva = resolver(_conjunto(), "reviews_alertas")
    assert efetiva.tipo == "agente" and efetiva.usa_llm and efetiva.subagente is None
    origens = _origens(efetiva)
    assert origens["severidade.categorias_criticas"] == "agente"
    assert origens["habilitado"] == "agente" and efetiva.valores["habilitado"] is False
    assert origens["prompt.id"] == "global"
    assert "subagentes" not in efetiva.valores and "agente" not in efetiva.valores


def test_subagente_sql_ou_regra_nao_usa_llm_mesmo_com_llm_na_global() -> None:
    """29.4: nenhum bloco de LLM na efetiva, e `usa_llm` é falso."""
    conjunto = _conjunto()
    for nome, tipo in (("roteador_risco", "subagente_regra"), ("detector_atraso", "subagente_sql")):
        efetiva = resolver(conjunto, "reviews_alertas", nome)
        assert efetiva.tipo == tipo and efetiva.usa_llm is False
        for bloco in ("llm", "prompt", "guardrails", "orcamento_llm", "max_contexto_tokens"):
            assert bloco not in efetiva.valores
        assert not [c for c in efetiva.campos if c.caminho.split(".")[0] in {"llm", "prompt"}]
        assert efetiva.valores["limites"]["amostra_minima"] == 30
        assert efetiva.valores["severidade"]["categorias_criticas"] == ["cama_mesa_banho"]
    assert (
        resolver(conjunto, "reviews_alertas", "detector_atraso").valores["limites"]["max_frases"]
        == 9
    )


def test_parametros_so_globais_nao_descem_aos_agentes() -> None:
    conjunto = _conjunto()
    efetiva = resolver(conjunto, "reviews_alertas")
    for chave in ("ia_habilitada", "retencao_dias", "rate_limit", "versao_esquema"):
        assert chave not in efetiva.valores
    glob = resolver_global(conjunto)
    assert glob.valores["ia_habilitada"] is True
    assert glob.origem_de("retencao_dias.log_estruturado") == "global"
    assert glob.valores["retencao_dias"]["log_estruturado"] is None  # nulo é valor (<definir>)
    assert {c.origem for c in glob.campos} == {"global"}


def test_ids_da_api() -> None:
    conjunto = _conjunto()
    assert resolver_por_id(conjunto, "global").tipo == "global"
    assert resolver_por_id(conjunto, "reviews_alertas").tipo == "agente"
    sub = resolver_por_id(conjunto, "classificador")
    assert (sub.agente, sub.subagente, sub.agente_id) == (
        "reviews_alertas",
        "classificador",
        "classificador",
    )
    with pytest.raises(KeyError):
        resolver_por_id(conjunto, "nao_existe")
    with pytest.raises(KeyError):
        resolver(conjunto, "amigao")
    with pytest.raises(KeyError):
        resolver(conjunto, "reviews_alertas", "mascarador_pii")
    assert set(resolver_todas(conjunto)) == {
        "global",
        "reviews_alertas",
        "classificador",
        "redator_review",
        "roteador_risco",
        "detector_atraso",
    }


def test_origem_de_cada_campo_confere_com_a_busca_isolada() -> None:
    """A regra de `buscar` (usada pelas regras cruzadas) é a mesma da configuração efetiva."""
    conjunto = _conjunto()
    for nome, efetiva in resolver_todas(conjunto).items():
        if efetiva.agente is None:
            continue
        niveis = niveis_do_agente(conjunto, efetiva.agente, efetiva.subagente)
        for campo in efetiva.campos:
            if (
                campo.caminho.split(".")[0] in {"llm", "prompt", "guardrails"}
                and not efetiva.usa_llm
            ):
                continue
            if campo.caminho.split(".")[0] in {"ia_habilitada", "retencao_dias", "rate_limit"}:
                continue
            assert buscar(niveis, campo.caminho) == (campo.valor, campo.origem), (
                nome,
                campo.caminho,
            )


def test_efetiva_e_copia_e_nao_altera_o_conjunto() -> None:
    conjunto = _conjunto()
    efetiva = resolver(conjunto, "reviews_alertas", "classificador")
    efetiva.valores["llm"]["fallback"].append("x")
    efetiva.valores["limites"]["amostra_minima"] = 1
    campos_llm = [c for c in efetiva.campos if c.caminho == "llm.perfil"]
    assert campos_llm[0].valor == "ollama-local"
    assert conjunto.global_["limites"]["amostra_minima"] == 30
    assert (
        conjunto.agentes["reviews_alertas"]["subagentes"]["classificador"]["llm"]["fallback"] == []
    )
    assert (
        resolver(conjunto, "reviews_alertas", "classificador").valores["limites"]["amostra_minima"]
        == 50
    )


def test_campos_vem_ordenados_pelo_caminho() -> None:
    caminhos = [c.caminho for c in resolver(_conjunto(), "reviews_alertas").campos]
    assert caminhos == sorted(caminhos)
    assert "llm.temperatura" in caminhos and "guardrails.pii" in caminhos


def test_serializar_e_desserializar_da_configuracao_efetiva_e_equivalente() -> None:
    """28.8: JSON e YAML devolvem a mesma configuração."""
    valores = resolver(_conjunto(), "reviews_alertas", "classificador").valores
    assert json.loads(json.dumps(valores)) == valores
    assert yaml.safe_load(yaml.safe_dump(valores)) == valores


def test_efetivas_do_repositorio_e_do_exemplo_sao_validas() -> None:
    assert validar_efetivas(carregar_conjunto()) == []
    assert validar_efetivas(_conjunto()) == []


def test_validar_efetivas_acusa_campo_obrigatorio_que_a_heranca_nao_preencheu() -> None:
    conjunto = _conjunto()
    del conjunto.global_["guardrails"]
    del conjunto.global_["llm"]["max_tokens"]
    achados = validar_efetivas(conjunto)
    pares = {(v.campo, v.motivo, v.arquivo) for v in achados}
    assert ("guardrails", "campo_obrigatorio", "agentes/reviews_alertas") in pares
    assert ("llm.max_tokens", "campo_obrigatorio", "agentes/reviews_alertas") in pares
    assert (
        "subagentes.classificador.llm.max_tokens",
        "campo_obrigatorio",
        "agentes/reviews_alertas",
    ) in pares
    assert not [v for v in achados if "roteador_risco" in v.campo]  # SQL e REGRA ficam de fora
