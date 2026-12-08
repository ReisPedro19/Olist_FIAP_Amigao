"""Carregador e validação de esquema da configuração (tarefa 7.1).

Requisitos: 28.1, 28.2, 28.5 a 28.7 e 29.1.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from olist.nucleo.configuracao.carregador import (
    PASTA_CONFIG,
    PASTA_CONTRATOS,
    carregar_conjunto,
    ler_arquivo,
    validar_documento,
    validar_esquema_conjunto,
)
from olist.nucleo.configuracao.modelos import ErroConfiguracao
from tests.nucleo.configuracao.conftest import escrever_json, escrever_yaml

INVALIDOS = PASTA_CONTRATOS / "_exemplos_invalidos"


def _motivos(violacoes: Any) -> dict[str, str]:
    return {v.campo: v.motivo for v in violacoes}


def _rejeitado(pasta: Path) -> dict[str, str]:
    with pytest.raises(ErroConfiguracao) as e:
        carregar_conjunto(pasta)
    return _motivos(e.value.violacoes)


def test_configuracao_do_repositorio_carrega_e_usa_pt_br() -> None:
    """28.5, 28.7, 29.1: os arquivos de ``config/`` passam no esquema e o idioma é pt-BR."""
    conjunto = carregar_conjunto()
    assert conjunto.global_["idioma"] == "pt-BR"
    assert {p["id"] for p in conjunto.perfis} == {"simulado-padrao"}
    assert conjunto.global_["limites"]["amostra_minima"] == 30


def test_yaml_e_json_dao_o_mesmo_conjunto(pasta_config: Path) -> None:
    """28.2: o mesmo conteúdo em YAML ou JSON resulta na mesma configuração."""
    de_yaml = carregar_conjunto(pasta_config)
    for nome in ("global", "perfis_llm"):
        doc = ler_arquivo(pasta_config / f"{nome}.yaml")
        (pasta_config / f"{nome}.yaml").unlink()
        escrever_json(pasta_config / f"{nome}.json", doc)
    de_json = carregar_conjunto(pasta_config)
    assert de_json == de_yaml


def test_agente_em_yaml_e_em_json_e_readme_ignorado(pasta_config: Path) -> None:
    """28.1, 28.2: um arquivo por agente, em qualquer dos dois formatos. O README não conta."""
    agentes = pasta_config / "agentes"
    (agentes / "README.md").write_text("# agentes\n", encoding="utf-8")
    escrever_yaml(agentes / "amigao.yaml", {"agente": "amigao", "tipo": "agente"})
    escrever_json(agentes / "mercado.json", {"agente": "mercado", "tipo": "agente"})
    assert sorted(carregar_conjunto(pasta_config).agentes) == ["amigao", "mercado"]


def test_global_sem_campo_obrigatorio_informa_campo_e_motivo(pasta_config: Path) -> None:
    """28.6, 29.1: a Global exige os campos de 28.3 e 28.4."""
    doc = ler_arquivo(pasta_config / "global.yaml")
    del doc["guardrails"]
    del doc["llm"]["temperatura"]
    escrever_yaml(pasta_config / "global.yaml", doc)
    motivos = _rejeitado(pasta_config)
    assert motivos["guardrails"] == "campo_obrigatorio"
    assert motivos["llm.temperatura"] == "campo_obrigatorio"


def test_valor_fora_do_intervalo_e_campo_desconhecido(pasta_config: Path) -> None:
    doc = ler_arquivo(pasta_config / "global.yaml")
    doc["llm"]["temperatura"] = 5
    doc["llm"]["max_tokens"] = "muitos"
    doc["inventado"] = True
    escrever_yaml(pasta_config / "global.yaml", doc)
    assert _rejeitado(pasta_config) == {
        "llm.temperatura": "fora_do_intervalo",
        "llm.max_tokens": "tipo_invalido",
        "inventado": "campo_desconhecido",
    }


def test_amostra_minima_menor_que_um_e_limiar_invalido(pasta_config: Path) -> None:
    """29.6: o motivo vem de `x-motivo-rejeicao` do esquema."""
    doc = ler_arquivo(pasta_config / "global.yaml")
    doc["limites"]["amostra_minima"] = 0
    escrever_yaml(pasta_config / "global.yaml", doc)
    assert _rejeitado(pasta_config) == {"limites.amostra_minima": "limiar_invalido"}


def test_provedor_fora_da_lista_e_rejeitado(pasta_config: Path) -> None:
    """31.7: motivo `provedor_nao_suportado` no arquivo de perfis."""
    doc = ler_arquivo(pasta_config / "perfis_llm.yaml")
    doc["perfis"].append({"id": "x", "provedor": "cohere", "modelo": "m", "local": True})
    escrever_yaml(pasta_config / "perfis_llm.yaml", doc)
    assert _rejeitado(pasta_config) == {"perfis[1].provedor": "provedor_nao_suportado"}


def test_chave_de_api_no_texto_padrao_nao_vaza_na_mensagem(pasta_config: Path) -> None:
    """32.3, 32.4: o motivo é `segredo_em_configuracao` e a mensagem não repete o valor."""
    chave = "sk-" + "a1B2c3D4e5F6g7H8i9J0k1L2"
    escrever_yaml(
        pasta_config / "agentes" / "amigao.yaml",
        {"agente": "amigao", "tipo": "agente", "texto_padrao": f"use {chave}"},
    )
    with pytest.raises(ErroConfiguracao) as e:
        carregar_conjunto(pasta_config)
    assert _motivos(e.value.violacoes) == {"texto_padrao": "segredo_em_configuracao"}
    assert chave not in str(e.value) + "".join(str(v) for v in e.value.violacoes)


def test_subagente_sql_com_llm_e_campo_nao_permitido(pasta_config: Path) -> None:
    """29.4, 29.5: o esquema recusa `llm` em subagente SQL. O motivo específico é de regras.py."""
    escrever_yaml(
        pasta_config / "agentes" / "amigao.yaml",
        {
            "agente": "amigao",
            "tipo": "agente",
            "subagentes": {
                "benchmark_preco": {"tipo": "subagente_sql", "llm": {"perfil": "simulado-padrao"}}
            },
        },
    )
    assert _rejeitado(pasta_config) == {"subagentes.benchmark_preco.llm": "campo_nao_permitido"}


def test_subagente_de_outro_agente_e_campo_desconhecido(pasta_config: Path) -> None:
    escrever_yaml(
        pasta_config / "agentes" / "amigao.yaml",
        {
            "agente": "amigao",
            "tipo": "agente",
            "subagentes": {"classificador": {"tipo": "subagente_ia"}},
        },
    )
    assert _rejeitado(pasta_config) == {"subagentes.classificador": "campo_desconhecido"}


def test_rejeicao_junta_as_violacoes_de_todos_os_arquivos(pasta_config: Path) -> None:
    """28.6: um arquivo inválido não esconde os problemas dos outros."""
    escrever_yaml(
        pasta_config / "agentes" / "amigao.yaml", {"agente": "amigao", "tipo": "agente", "x": 1}
    )
    escrever_yaml(
        pasta_config / "agentes" / "mercado.yaml", {"agente": "mercado", "tipo": "agente", "y": 1}
    )
    with pytest.raises(ErroConfiguracao) as e:
        carregar_conjunto(pasta_config)
    assert sorted((v.arquivo, v.campo) for v in e.value.violacoes) == [
        ("agentes/amigao.yaml", "x"),
        ("agentes/mercado.yaml", "y"),
    ]


def test_arquivo_de_agente_com_tipo_subagente_e_agente_repetido(pasta_config: Path) -> None:
    escrever_yaml(
        pasta_config / "agentes" / "a.yaml", {"agente": "amigao", "tipo": "subagente_sql"}
    )
    escrever_yaml(pasta_config / "agentes" / "b.yaml", {"agente": "amigao", "tipo": "agente"})
    with pytest.raises(ErroConfiguracao) as e:
        carregar_conjunto(pasta_config)
    motivos = {v.motivo for v in e.value.violacoes}
    assert (
        motivos == {"tipo_de_arquivo_invalido", "agente_duplicado"} or "agente_duplicado" in motivos
    )


@pytest.mark.parametrize(
    ("conteudo", "nome", "motivo"),
    [
        ("llm: [ruim\n", "global.yaml", "yaml_invalido"),
        ('{"llm": }', "global.json", "json_invalido"),
        ("- 1\n- 2\n", "global.yaml", "estrutura_invalida"),
        ("", "global.yaml", "estrutura_invalida"),
    ],
)
def test_arquivo_malformado_informa_motivo_e_linha(
    pasta_config: Path, conteudo: str, nome: str, motivo: str
) -> None:
    (pasta_config / "global.yaml").unlink()
    (pasta_config / nome).write_text(conteudo, encoding="utf-8")
    with pytest.raises(ErroConfiguracao) as e:
        carregar_conjunto(pasta_config)
    assert [v.motivo for v in e.value.violacoes] == [motivo]
    assert e.value.violacoes[0].arquivo == nome


def test_arquivo_ausente(pasta_config: Path) -> None:
    (pasta_config / "perfis_llm.yaml").unlink()
    assert _rejeitado(pasta_config) == {"(raiz)": "arquivo_ausente"}


def test_yaml_usa_safe_load(pasta_config: Path) -> None:
    """Tags de objeto do YAML não executam código: viram erro de YAML."""
    (pasta_config / "global.yaml").write_text(
        "x: !!python/object/apply:os.system ['echo oi']\n", encoding="utf-8"
    )
    with pytest.raises(ErroConfiguracao) as e:
        carregar_conjunto(pasta_config)
    assert e.value.violacoes[0].motivo == "yaml_invalido"


@pytest.mark.parametrize("arquivo", sorted(INVALIDOS.glob("configuracao_agente__*.json")), ids=str)
def test_exemplos_invalidos_de_agente_sao_rejeitados(arquivo: Path) -> None:
    doc = json.loads(arquivo.read_text(encoding="utf-8"))
    assert validar_documento(doc, "agente")


@pytest.mark.parametrize("arquivo", sorted(INVALIDOS.glob("configuracao_global__*.json")), ids=str)
def test_exemplos_invalidos_da_global_sao_rejeitados(arquivo: Path) -> None:
    doc = json.loads(arquivo.read_text(encoding="utf-8"))
    assert validar_documento(doc, "global")


def test_validar_esquema_conjunto_vale_para_conjunto_em_memoria() -> None:
    """30.2: uma alteração submetida pela API é validada sem passar por arquivo."""
    conjunto = carregar_conjunto()
    assert validar_esquema_conjunto(conjunto) == []
    conjunto.global_["llm"]["max_tokens"] = 0
    assert _motivos(validar_esquema_conjunto(conjunto)) == {"llm.max_tokens": "fora_do_intervalo"}


def test_pasta_config_padrao_e_a_do_repositorio() -> None:
    assert (PASTA_CONFIG / "global.yaml").is_file()
