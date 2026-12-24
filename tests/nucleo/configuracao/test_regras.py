"""Regras cruzadas da configuração (tarefa 7.2).

Requisitos: 29.4 a 29.6, 31.7, 32.3, 33.3 a 33.5, 35.5, 35.6, 4.10 e 13.11.
"""

from __future__ import annotations

import json
import re
from typing import Any

import pytest

from olist.nucleo.configuracao.carregador import PASTA_CONTRATOS, carregar_conjunto
from olist.nucleo.configuracao.modelos import ConjuntoConfiguracao, Violacao
from olist.nucleo.configuracao.regras import (
    ORCAMENTO_LATENCIA_AMIGAO_MS,
    SUBAGENTES_IA,
    validar_conjunto,
    validar_regras,
    varrer_segredos,
)
from tests.nucleo.configuracao.conftest import conjunto_basico

PERFIL_NUVEM: dict[str, Any] = {
    "id": "openai-gpt",
    "provedor": "openai",
    "modelo": "modelo-a-definir",
    "endpoint": "https://api.openai.com/v1",
    "segredo_ref": "OPENAI_API_KEY",
    "local": False,
    "regiao_processamento": "regiao-a-definir",
}
PERFIL_LOCAL: dict[str, Any] = {
    "id": "ollama-local",
    "provedor": "ollama",
    "modelo": "modelo-a-definir",
    "endpoint": "http://localhost:11434",
    "segredo_ref": None,
    "local": True,
}


def _agente(agente: str, **resto: Any) -> dict[str, Any]:
    return {"agente": agente, "tipo": "agente", **resto}


def _com_perfis(conjunto: ConjuntoConfiguracao) -> ConjuntoConfiguracao:
    conjunto.perfis.extend([dict(PERFIL_NUVEM), dict(PERFIL_LOCAL)])
    return conjunto


def _pares(violacoes: list[Violacao]) -> set[tuple[str, str]]:
    return {(v.campo, v.motivo) for v in violacoes}


def test_configuracao_do_repositorio_e_valida() -> None:
    assert validar_conjunto(carregar_conjunto()) == []


# ---- llm_nao_permitido (29.4, 29.5)


def test_subagente_sql_ou_regra_com_llm_vira_llm_nao_permitido() -> None:
    conjunto = conjunto_basico(
        amigao=_agente(
            "amigao",
            subagentes={
                "benchmark_preco": {
                    "tipo": "subagente_sql",
                    "llm": {"perfil": "simulado-padrao"},
                    "texto_padrao": "x",
                },
                "regras_confianca": {"tipo": "subagente_regra", "prompt": {"id": "a", "versao": 1}},
            },
        )
    )
    achados = validar_conjunto(conjunto)
    assert _pares(achados) == {
        ("subagentes.benchmark_preco.llm", "llm_nao_permitido"),
        ("subagentes.benchmark_preco.texto_padrao", "llm_nao_permitido"),
        ("subagentes.regras_confianca.prompt", "llm_nao_permitido"),
    }
    assert {v.arquivo for v in achados} == {"agentes/amigao"}


def test_arquivo_de_subagente_sql_com_llm_e_rejeitado() -> None:
    conjunto = conjunto_basico(x={"agente": "amigao", "tipo": "subagente_sql", "llm": {}})
    assert ("llm", "llm_nao_permitido") in _pares(validar_regras(conjunto))


@pytest.mark.parametrize(
    "nome", ["roteador_risco", "benchmark_preco", "validador_review", "decisor_escalonamento"]
)
def test_subagente_so_de_regra_ou_sql_nao_pode_ser_declarado_ia(nome: str) -> None:
    """4.10, 13.11: Benchmark_Preco e Roteador_Risco não usam LLM, nem declarados como IA."""
    agente = {"benchmark_preco": "amigao", "roteador_risco": "reviews_alertas"}.get(
        nome, "reviews_alertas"
    )
    conjunto = conjunto_basico(a=_agente(agente, subagentes={nome: {"tipo": "subagente_ia"}}))
    assert (f"subagentes.{nome}.tipo", "llm_nao_permitido") in _pares(validar_regras(conjunto))


def test_subagente_ia_declarado_pode_ter_llm_proprio() -> None:
    conjunto = _com_perfis(
        conjunto_basico(
            amigao=_agente(
                "amigao",
                subagentes={
                    "explicador_amigao": {
                        "tipo": "subagente_ia",
                        "llm": {
                            "perfil": "openai-gpt",
                            "timeout_ms": 800,
                            "timeout_total_ms": 1200,
                        },
                        "texto_padrao": "Resumo em texto padrão, sem IA.",
                    },
                    "benchmark_preco": {"tipo": "subagente_sql"},
                },
            )
        )
    )
    assert validar_conjunto(conjunto) == []


def test_lista_de_subagentes_ia_confere_com_os_contratos() -> None:
    """A lista de IA é a dos esquemas de saída que se descrevem como Subagente_IA."""
    nomes: set[str] = set()
    for arquivo in (PASTA_CONTRATOS / "subagentes").glob("*.json"):
        doc = json.loads(arquivo.read_text(encoding="utf-8"))
        if "Subagente_IA" in doc.get("description", ""):
            achado = re.fullmatch(r"[a-z_]+?_s\d_(?P<nome>[a-z_]+)", arquivo.stem)
            assert achado is not None
            nomes.add(achado["nome"])
    assert nomes == SUBAGENTES_IA


# ---- faixas de cubagem do S3 (tarefa 13.3; Req 5.1)
@pytest.mark.parametrize(
    ("faixas", "invalido"),
    [
        ([4000, 12837], False),
        ([], False),
        ([4000], False),
        ([12837, 4000], True),
        ([4000, 4000], True),
    ],
)
def test_faixas_de_cubagem_precisam_crescer(faixas: list[float], invalido: bool) -> None:
    conjunto = conjunto_basico(
        amigao=_agente("amigao", parametros_amigao={"faixas_cubagem": faixas})
    )
    achados = _pares(validar_regras(conjunto))
    assert (("parametros_amigao.faixas_cubagem", "limiar_invalido") in achados) is invalido


# ---- limiar_invalido (29.6, 10.3, 16.15)


def test_amostra_minima_menor_que_um_em_qualquer_nivel() -> None:
    conjunto = conjunto_basico(
        mercado=_agente(
            "mercado",
            limites={"amostra_minima": 0},
            subagentes={
                "concorrencia_ranking": {"tipo": "subagente_sql", "limites": {"amostra_minima": -3}}
            },
        )
    )
    conjunto.global_["limites"]["amostra_minima"] = 0
    assert _pares(validar_regras(conjunto)) == {
        ("limites.amostra_minima", "limiar_invalido"),
        ("subagentes.concorrencia_ranking.limites.amostra_minima", "limiar_invalido"),
    }


@pytest.mark.parametrize(
    "pesos",
    [
        {"demanda": 0.5, "espaco": 0.3, "concorrencia": 0.1},
        {"demanda": 0.6, "espaco": 0.3, "concorrencia": 0.2},
        {"demanda": 1.2, "espaco": -0.2, "concorrencia": 0.0},
    ],
)
def test_pesos_do_score_comb_precisam_somar_um(pesos: dict[str, float]) -> None:
    conjunto = conjunto_basico(mercado=_agente("mercado", ranking={"pesos": pesos}))
    assert ("ranking.pesos", "limiar_invalido") in _pares(validar_regras(conjunto))


def test_pesos_padrao_do_design_somam_um() -> None:
    pesos = {"demanda": 0.5, "espaco": 0.3, "concorrencia": 0.2}
    conjunto = conjunto_basico(mercado=_agente("mercado", ranking={"pesos": pesos}))
    assert validar_regras(conjunto) == []


@pytest.mark.parametrize(
    ("n_alta", "amostra", "invalido"),
    [(29, 30, True), (30, 30, False), (200, 30, False), (1, 1, False), (99, 100, True)],
)
def test_confianca_n_alta_nao_pode_ficar_abaixo_da_amostra_minima(
    n_alta: int, amostra: int, invalido: bool
) -> None:
    """Req 16.20: ``ranking.confianca_n_alta`` menor que ``limites.amostra_minima`` é rejeitado."""
    mercado = _agente(
        "mercado", limites={"amostra_minima": amostra}, ranking={"confianca_n_alta": n_alta}
    )
    achados = _pares(validar_regras(conjunto_basico(mercado=mercado)))
    assert (("ranking.confianca_n_alta", "limiar_invalido") in achados) is invalido


def test_confianca_n_alta_compara_com_a_amostra_minima_herdada_da_global() -> None:
    """Sem ``limites`` no agente vale a Global. Chave ausente vale o padrão 200 do esquema."""
    conjunto = conjunto_basico(mercado=_agente("mercado", ranking={"confianca_n_alta": 50}))
    conjunto.global_["limites"]["amostra_minima"] = 60
    assert ("ranking.confianca_n_alta", "limiar_invalido") in _pares(validar_regras(conjunto))
    ausente = conjunto_basico(mercado=_agente("mercado", ranking={"corte_por_categoria": 2}))
    ausente.global_["limites"]["amostra_minima"] = 250
    assert ("ranking.confianca_n_alta", "limiar_invalido") in _pares(validar_regras(ausente))
    ausente.global_["limites"]["amostra_minima"] = 200
    assert validar_regras(ausente) == []


def test_confianca_n_alta_compara_com_a_amostra_minima_do_subagente() -> None:
    """Req 16.20: vale a configuração efetiva do S3. Subagente com amostra_minima 300 e
    confianca_n_alta 200 (agente) é rejeitado, e o detalhe cita o nível de origem."""
    mercado = _agente(
        "mercado",
        ranking={"confianca_n_alta": 200},
        subagentes={
            "concorrencia_ranking": {"tipo": "subagente_sql", "limites": {"amostra_minima": 300}}
        },
    )
    violacoes = validar_regras(conjunto_basico(mercado=mercado))
    achada = [v for v in violacoes if v.motivo == "limiar_invalido"]
    assert [v.campo for v in achada] == ["ranking.confianca_n_alta"]
    assert "ranking.confianca_n_alta" in achada[0].mensagem
    assert "do nível agente" in achada[0].mensagem
    assert "300" in achada[0].mensagem and "do nível subagente" in achada[0].mensagem
    ok = _agente(
        "mercado",
        ranking={"confianca_n_alta": 200},
        subagentes={
            "concorrencia_ranking": {"tipo": "subagente_sql", "limites": {"amostra_minima": 200}}
        },
    )
    assert validar_regras(conjunto_basico(mercado=ok)) == []


def test_confianca_n_alta_do_subagente_vence_a_do_agente() -> None:
    mercado = _agente(
        "mercado",
        ranking={"confianca_n_alta": 500},
        limites={"amostra_minima": 100},
        subagentes={
            "concorrencia_ranking": {"tipo": "subagente_sql", "ranking": {"confianca_n_alta": 50}}
        },
    )
    violacoes = validar_regras(conjunto_basico(mercado=mercado))
    assert _pares(violacoes) == {
        ("subagentes.concorrencia_ranking.ranking.confianca_n_alta", "limiar_invalido")
    }


def test_confianca_n_alta_com_amostra_minima_so_na_global_diz_o_nivel() -> None:
    mercado = _agente("mercado", ranking={"confianca_n_alta": 40})
    conjunto = conjunto_basico(mercado=mercado)
    conjunto.global_["limites"]["amostra_minima"] = 90
    [v] = [x for x in validar_regras(conjunto) if x.motivo == "limiar_invalido"]
    assert "do nível global" in v.mensagem and "definir ranking.confianca_n_alta" in v.mensagem


@pytest.mark.parametrize(
    ("severidade", "invalido"),
    [
        ({"limite_baixa_dias": 7, "limite_media_dias": 7}, True),
        ({"limite_baixa_dias": 8, "limite_media_dias": 3}, True),
        ({"limite_baixa_dias": 8}, True),  # media herda o padrão 7 do esquema
        ({"limite_media_dias": 2}, True),  # baixa herda o padrão 3
        ({"limite_baixa_dias": 3, "limite_media_dias": 7}, False),
        ({"limite_baixa_dias": 2}, False),
    ],
)
def test_limite_de_baixa_menor_que_o_de_media(severidade: dict[str, int], invalido: bool) -> None:
    conjunto = conjunto_basico(reviews_alertas=_agente("reviews_alertas", severidade=severidade))
    achados = _pares(validar_regras(conjunto))
    assert (("severidade.limite_baixa_dias", "limiar_invalido") in achados) is invalido


# ---- provedor e perfis (31.7, 33.1)


def test_provedor_fora_da_lista_e_id_de_perfil_repetido() -> None:
    conjunto = conjunto_basico()
    conjunto.perfis.append({"id": "cohere", "provedor": "cohere", "modelo": "m", "local": True})
    conjunto.perfis.append({"id": "simulado-padrao", "provedor": "simulado", "local": True})
    assert _pares(validar_conjunto(conjunto)) == {
        ("perfis[1].provedor", "provedor_nao_suportado"),
        ("perfis[2].id", "perfil_duplicado"),
    }


def test_perfil_ativo_e_fallback_precisam_existir_e_nao_repetir() -> None:
    conjunto = _com_perfis(conjunto_basico())
    conjunto.global_["llm"]["perfil"] = "nao-existe"
    conjunto.global_["llm"]["fallback"] = ["ollama-local", "outro-fantasma"]
    assert _pares(validar_conjunto(conjunto)) == {
        ("llm.perfil", "perfil_inexistente"),
        ("llm.fallback[1]", "perfil_inexistente"),
    }
    conjunto.global_["llm"]["perfil"] = "ollama-local"
    conjunto.global_["llm"]["fallback"] = ["ollama-local"]
    assert _pares(validar_conjunto(conjunto)) == {("llm.fallback[0]", "perfil_repetido_na_cadeia")}


def test_timeout_total_nao_pode_ser_menor_que_o_timeout_da_tentativa() -> None:
    """33.3."""
    conjunto = conjunto_basico(
        mercado=_agente("mercado", llm={"timeout_ms": 900, "timeout_total_ms": 800})
    )
    assert _pares(validar_conjunto(conjunto)) == {
        ("llm.timeout_total_ms", "timeout_total_menor_que_timeout")
    }


# ---- segredo_em_configuracao (32.3)


def _segredos() -> dict[str, str]:
    return {
        "sk": "sk-" + "Zz9Yy8Xx7Ww6Vv5Uu4Tt3Ss2",
        "aws": "AKIA" + "IOSFODNN7EXAMPLE",
        "bearer": "Bearer " + "abcdefghijklmnop1234",
        "jwt": "eyJhbGciOiJIUzI1NiJ9" + ".eyJzdWIiOiIxMjM0NTY3ODkwIn0" + ".abcdefghijklmnop",
        "pem": "-----BEGIN " + "PRIVATE KEY-----",
        "hex": "0123456789abcdef" * 2,
    }


@pytest.mark.parametrize("tipo", sorted(_segredos()))
def test_valor_com_padrao_de_chave_e_rejeitado_sem_ecoar_o_valor(tipo: str) -> None:
    valor = _segredos()[tipo]
    conjunto = conjunto_basico(
        amigao=_agente("amigao", prompt={"id": "padrao", "versao": 1}, texto_padrao=f"a {valor} b")
    )
    conjunto.global_["prompt"]["id"] = valor  # campo que o esquema não marca como texto livre
    achados = validar_conjunto(conjunto)
    assert _pares(achados) == {
        ("texto_padrao", "segredo_em_configuracao"),
        ("prompt.id", "segredo_em_configuracao"),
    }
    assert valor not in "".join(str(v) for v in achados)


def test_segredo_em_lista_e_em_perfil_informa_posicao() -> None:
    conjunto = _com_perfis(conjunto_basico())
    conjunto.perfis[1]["segredo_ref"] = "A" * 40  # nome de segredo com cara de chave
    conjunto.global_["llm"]["fallback"] = ["sk-" + "q" * 30]
    assert _pares(varrer_segredos(conjunto)) == {
        ("perfis[1].segredo_ref", "segredo_em_configuracao"),
        ("llm.fallback[0]", "segredo_em_configuracao"),
    }


def test_nome_de_segredo_legitimo_passa() -> None:
    conjunto = _com_perfis(
        conjunto_basico(
            reativacao=_agente(
                "reativacao", grupo_controle={"segredo_experimento_ref": "REATIVACAO_SALT"}
            )
        )
    )
    assert varrer_segredos(conjunto) == []


# ---- perfil_externo_nao_permitido (35.5, 35.6)


def test_dado_sensivel_com_perfil_ou_fallback_nao_local() -> None:
    conjunto = _com_perfis(
        conjunto_basico(
            reviews_alertas=_agente(
                "reviews_alertas",
                llm={
                    "classificacao_dado": "dado_sensivel",
                    "perfil": "openai-gpt",
                    "fallback": ["ollama-local", "simulado-padrao"],
                },
            )
        )
    )
    assert _pares(validar_conjunto(conjunto)) == {("llm.perfil", "perfil_externo_nao_permitido")}


def test_dado_sensivel_herdado_do_agente_vale_para_o_subagente_ia() -> None:
    conjunto = _com_perfis(
        conjunto_basico(
            reviews_alertas=_agente(
                "reviews_alertas",
                llm={"classificacao_dado": "dado_sensivel", "perfil": "ollama-local"},
                subagentes={
                    "classificador": {"tipo": "subagente_ia", "llm": {"perfil": "openai-gpt"}},
                    "redator_review": {"tipo": "subagente_ia"},
                },
            )
        )
    )
    assert _pares(validar_conjunto(conjunto)) == {
        ("subagentes.classificador.llm.perfil", "perfil_externo_nao_permitido")
    }


def test_fluxo_normal_aceita_perfil_de_nuvem() -> None:
    conjunto = _com_perfis(conjunto_basico(amigao=_agente("amigao", llm={"perfil": "openai-gpt"})))
    assert validar_conjunto(conjunto) == []


def test_dado_sensivel_global_com_perfil_nao_local() -> None:
    conjunto = _com_perfis(conjunto_basico())
    conjunto.global_["llm"].update({"classificacao_dado": "dado_sensivel", "perfil": "openai-gpt"})
    achados = validar_conjunto(conjunto)
    assert _pares(achados) == {("llm.perfil", "perfil_externo_nao_permitido")}
    assert achados[0].arquivo == "global"


# ---- orcamento_latencia_excedido (33.4, 33.5)


def _amigao_com_s6(total: int | None, **extra: Any) -> ConjuntoConfiguracao:
    llm: dict[str, Any] = {"timeout_ms": 500}
    if total is not None:
        llm["timeout_total_ms"] = total
    return conjunto_basico(
        amigao=_agente(
            "amigao",
            subagentes={"explicador_amigao": {"tipo": "subagente_ia", "llm": llm}},
            **extra,
        )
    )


def test_orcamento_de_latencia_do_amigao_e_inclusivo_no_limite() -> None:
    assert ORCAMENTO_LATENCIA_AMIGAO_MS == 3000
    assert validar_conjunto(_amigao_com_s6(2000)) == []  # 2000 + 1000 = 3000
    achados = validar_conjunto(_amigao_com_s6(2001))
    assert _pares(achados) == {
        ("subagentes.explicador_amigao.llm.timeout_total_ms", "orcamento_latencia_excedido")
    }
    assert "2001" in achados[0].mensagem and "3000" in achados[0].mensagem


def test_tempo_de_sql_e_regra_vem_da_configuracao() -> None:
    folgado = _amigao_com_s6(2500, parametros_amigao={"tempo_estimado_sql_regra_ms": 500})
    assert validar_conjunto(folgado) == []
    apertado = _amigao_com_s6(2500, parametros_amigao={"tempo_estimado_sql_regra_ms": 501})
    assert (
        "subagentes.explicador_amigao.llm.timeout_total_ms",
        "orcamento_latencia_excedido",
    ) in _pares(validar_conjunto(apertado))


def test_sem_timeout_total_vale_o_pior_caso_da_cadeia() -> None:
    """500 ms x 2 tentativas (1 retentativa herdada da Global) x 3 perfis = 3000 ms."""
    conjunto = _com_perfis(_amigao_com_s6(None))
    s6 = conjunto.agentes["amigao"]["subagentes"]["explicador_amigao"]["llm"]
    s6["perfil"] = "openai-gpt"
    s6["fallback"] = ["ollama-local", "simulado-padrao"]
    conjunto.global_["llm"].pop("timeout_total_ms", None)
    achados = validar_conjunto(conjunto)
    assert _pares(achados) == {
        ("subagentes.explicador_amigao.llm.timeout_ms", "orcamento_latencia_excedido")
    }


def test_orcamento_so_vale_para_o_amigao() -> None:
    conjunto = conjunto_basico(
        mercado=_agente("mercado", llm={"timeout_ms": 5000, "timeout_total_ms": 9000})
    )
    assert validar_conjunto(conjunto) == []


def test_amigao_sem_subagente_s6_usa_o_llm_do_agente() -> None:
    conjunto = conjunto_basico(amigao=_agente("amigao", llm={"timeout_total_ms": 2500}))
    assert _pares(validar_conjunto(conjunto)) == {
        ("llm.timeout_total_ms", "orcamento_latencia_excedido")
    }


# ---- robustez


def test_documento_malformado_vira_violacao_sem_levantar_excecao() -> None:
    conjunto = conjunto_basico(
        amigao={"agente": "amigao", "tipo": "agente", "subagentes": ["x"], "llm": 5, "limites": "y"}
    )
    conjunto.perfis.append("nao-e-objeto")  # type: ignore[arg-type]
    achados = validar_conjunto(conjunto)
    assert {"tipo_invalido"} <= {v.motivo for v in achados}


def test_todas_as_violacoes_trazem_mensagem_em_pt_br_sem_valor() -> None:
    conjunto = conjunto_basico(
        amigao=_agente(
            "amigao", subagentes={"benchmark_preco": {"tipo": "subagente_sql", "llm": {}}}
        )
    )
    for v in validar_conjunto(conjunto):
        assert v.mensagem and v.mensagem[0].isupper() and v.mensagem.endswith(".")


# ---- limiares em ordem e blocos por agente (tarefa 7.8; Req 6.3, 6.4, 7.3)


@pytest.mark.parametrize(
    ("bloco", "valores", "campo"),
    [
        ("risco", {"prob_atraso_media": 0.2, "prob_atraso_alta": 0.15}, "risco.prob_atraso_media"),
        ("risco", {"prob_atraso_media": 0.15, "prob_atraso_alta": 0.15}, "risco.prob_atraso_media"),
        ("risco", {"prob_atraso_media": 0.2}, "risco.prob_atraso_media"),  # alta herda 0,15
        ("risco", {"prob_atraso_alta": 0.04}, "risco.prob_atraso_media"),  # media herda 0,05
        ("confianca", {"n_media": 30}, "confianca.n_media"),  # n_alta herda 30
        ("confianca", {"n_media": 40, "n_alta": 35}, "confianca.n_media"),
        ("confianca", {"rota_media": 200}, "confianca.rota_media"),  # rota_alta herda 200
    ],
)
def test_limiares_do_amigao_precisam_estar_em_ordem(
    bloco: str, valores: dict[str, float], campo: str
) -> None:
    conjunto = conjunto_basico(amigao=_agente("amigao", **{bloco: valores}))
    assert _pares(validar_conjunto(conjunto)) == {(campo, "limiar_invalido")}


def test_limiares_do_amigao_nos_padroes_do_requisito_sao_validos() -> None:
    blocos = {
        "risco": {"prob_atraso_media": 0.05, "prob_atraso_alta": 0.15},
        "confianca": {"n_alta": 30, "n_media": 10, "rota_alta": 200, "rota_media": 30},
        "frete": {"sinal_pesa_pct": 20},
        "sinais": {
            "validade_risco_logistico_alto_dias": 90,
            "validade_atendimento_recentemente_aberto_dias": 30,
        },
    }
    assert validar_conjunto(conjunto_basico(amigao=_agente("amigao", **blocos))) == []


@pytest.mark.parametrize(
    ("agente", "bloco", "valores"),
    [
        ("mercado", "risco", {"prob_atraso_alta": 0.15}),
        ("reviews_alertas", "frete", {"sinal_pesa_pct": 20}),
        ("reativacao", "confianca", {"n_alta": 30}),
        ("amigao", "roteamento", {"score_limiar": 2}),
        ("mercado", "roteamento", {"score_limiar": 2}),
        ("reviews_alertas", "sinais", {"validade_risco_logistico_alto_dias": 90}),
        ("amigao", "oferta", {"coocorrencia_minima": 30}),
        ("mercado", "oferta", {"coocorrencia_minima": 30}),
    ],
)
def test_bloco_de_limiar_so_vale_no_agente_dono(
    agente: str, bloco: str, valores: dict[str, Any]
) -> None:
    conjunto = conjunto_basico(a=_agente(agente, **{bloco: valores}))
    assert _pares(validar_conjunto(conjunto)) == {(bloco, "campo_nao_permitido")}


def _reviews(agente_llm: dict[str, Any] | None, **subs: dict[str, Any]) -> ConjuntoConfiguracao:
    doc = _agente(
        "reviews_alertas",
        subagentes={n: {"tipo": "subagente_ia", **s} for n, s in subs.items()},
    )
    if agente_llm is not None:
        doc["llm"] = agente_llm
    return _com_perfis(conjunto_basico(reviews_alertas=doc))


@pytest.mark.parametrize("subagente", ["classificador", "redator_review"])
def test_classificacao_normal_no_subagente_de_texto_de_cliente_e_rejeitada(subagente: str) -> None:
    """Req 11.12, 35.5: S3 e S6 do Reviews exigem dado_sensivel, mesmo com perfil local."""
    conjunto = _reviews(
        {"classificacao_dado": "dado_sensivel", "perfil": "ollama-local"},
        **{subagente: {"llm": {"classificacao_dado": "normal"}}},
    )
    achados = validar_conjunto(conjunto)
    assert _pares(achados) == {
        (f"subagentes.{subagente}.llm.classificacao_dado", "classificacao_dado_obrigatoria")
    }
    assert "normal" not in achados[0].mensagem.split()


def test_classificacao_normal_no_agente_reviews_e_rejeitada() -> None:
    conjunto = _reviews({"classificacao_dado": "normal"}, classificador={})
    assert ("llm.classificacao_dado", "classificacao_dado_obrigatoria") in _pares(
        validar_conjunto(conjunto)
    )


def test_classificacao_ausente_no_reviews_falha_fechada() -> None:
    """Sem valor explícito vale o padrão normal, que também é rejeitado."""
    conjunto = _reviews(None, redator_review={})
    assert {m for _, m in _pares(validar_conjunto(conjunto))} == {"classificacao_dado_obrigatoria"}


def test_dado_sensivel_no_reviews_e_aceito() -> None:
    conjunto = _reviews(
        {"classificacao_dado": "dado_sensivel", "perfil": "ollama-local"},
        classificador={},
        redator_review={"llm": {"classificacao_dado": "dado_sensivel"}},
    )
    assert validar_conjunto(conjunto) == []


def test_classificacao_normal_em_outro_agente_continua_aceita() -> None:
    conjunto = _com_perfis(conjunto_basico(amigao=_agente("amigao", llm={"perfil": "openai-gpt"})))
    assert validar_conjunto(conjunto) == []
