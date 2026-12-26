"""Limiares de decisão como Parametros_Calibraveis nos YAML dos agentes (tarefa 7.8).

Requisitos: 48.2, 22.12, 16.14, 16.15, 19.14, 10.3, 13.9, 20.14, 47.3, 47.6 e 47.7.
"""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from olist.nucleo.configuracao.carregador import PASTA_CONTRATOS, RAIZ_REPO, carregar_conjunto
from olist.nucleo.configuracao.heranca import resolver, resolver_global, validar_efetivas
from olist.nucleo.configuracao.modelos import ConjuntoConfiguracao
from olist.nucleo.configuracao.parametros import PARAMETROS_CALIBRAVEIS, parametros_efetivos
from olist.nucleo.configuracao.regras import validar_conjunto
from olist.nucleo.configuracao.versoes import validar_completo

DOC = RAIZ_REPO / "docs" / "governanca" / "parametros-calibraveis.md"
CODIGO = RAIZ_REPO / "src" / "olist" / "nucleo" / "configuracao"
LINHA = re.compile(r"^\| (?P<config>\w+) \| `(?P<caminho>[^`]+)` \| `(?P<padrao>[^`]+)` \|")


@pytest.fixture(scope="module")
def conjunto() -> ConjuntoConfiguracao:
    return carregar_conjunto()


def _valor(conjunto: ConjuntoConfiguracao, config_id: str, caminho: str) -> Any:
    efetiva = resolver_global(conjunto) if config_id == "global" else resolver(conjunto, config_id)
    atual: Any = efetiva.valores
    for parte in caminho.split("."):
        atual = atual[parte]
    return atual


# Valores que a tarefa 7.8 pede, tirados dos requisitos e da Matriz_Decisao (decisoes-agentes.md).
ESPERADO: dict[tuple[str, str], Any] = {
    ("amigao", "risco.prob_atraso_media"): 0.05,
    ("amigao", "risco.prob_atraso_alta"): 0.15,
    ("amigao", "frete.sinal_pesa_pct"): 20,
    ("amigao", "confianca.n_alta"): 30,
    ("amigao", "confianca.n_media"): 10,
    ("amigao", "confianca.rota_alta"): 200,
    ("amigao", "confianca.rota_media"): 30,
    ("amigao", "sinais.validade_risco_logistico_alto_dias"): 90,
    ("amigao", "sinais.validade_atendimento_recentemente_aberto_dias"): 30,
    ("reviews_alertas", "severidade.limite_baixa_dias"): 3,
    ("reviews_alertas", "severidade.limite_media_dias"): 7,
    ("reviews_alertas", "severidade.categorias_criticas"): [],
    ("reviews_alertas", "roteamento.score_limiar"): 2,
    ("reviews_alertas", "roteamento.limiar_duvida_confianca"): 0.6,
    ("mercado", "ranking.pesos.demanda"): 0.5,
    ("mercado", "ranking.pesos.espaco"): 0.3,
    ("mercado", "ranking.pesos.concorrencia"): 0.2,
    ("mercado", "ranking.limiar_concentracao"): 0.675,
    ("mercado", "ranking.corte_por_categoria"): 2,
    ("mercado", "ranking.exposicao_minima"): 1,
    ("mercado", "ranking.confianca_n_alta"): 200,
    ("mercado", "sazonalidade.limiar_media"): 0.2,
    ("mercado", "sazonalidade.limiar_alta"): 0.4,
    ("reativacao", "frequencia_mensal_max"): 1,
    ("reativacao", "grupo_controle.proporcao_controle"): 0.1,
    ("global", "limites.amostra_minima"): 30,
    ("global", "ia_habilitada"): True,
    ("global", "retencao_dias.log_estruturado"): None,
    ("global", "retencao_dias.caso_review"): None,
    ("global", "retencao_dias.grupo_reativacao"): None,
    ("global", "retencao_dias.reativacao_mensagem"): None,
    ("global", "retencao_dias.opt_out"): None,
    ("global", "rate_limit.requisicoes_por_minuto"): None,
}


def test_um_arquivo_por_agente_e_a_configuracao_inteira_e_valida(
    conjunto: ConjuntoConfiguracao,
) -> None:
    """28.1: os quatro agentes, e esquema, regras e efetiva sem violação."""
    assert sorted(conjunto.agentes) == ["amigao", "mercado", "reativacao", "reviews_alertas"]
    assert sorted(p.name for p in (RAIZ_REPO / "config" / "agentes").glob("*.yaml")) == [
        "amigao.yaml",
        "mercado.yaml",
        "reativacao.yaml",
        "reviews_alertas.yaml",
    ]
    assert validar_completo(conjunto) == []
    assert validar_conjunto(conjunto) == [] and validar_efetivas(conjunto) == []


def test_todo_subagente_ia_tem_configuracao_propria(conjunto: ConjuntoConfiguracao) -> None:
    """28.1: uma Configuracao_Agente para cada Subagente_IA, com a efetiva já resolvida."""
    ia = {
        n: s["tipo"]
        for doc in conjunto.agentes.values()
        for n, s in doc["subagentes"].items()
        if s["tipo"] == "subagente_ia"
    }
    assert sorted(ia) == [
        "classificador",
        "explicador_amigao",
        "explicador_mercado",
        "redator_mensagem",
        "redator_review",
    ]
    for nome in ia:
        efetiva = next(
            resolver(conjunto, a, nome)
            for a, doc in conjunto.agentes.items()
            if nome in doc["subagentes"]
        )
        assert efetiva.usa_llm and efetiva.valores["idioma"] == "pt-BR"


def test_reviews_trata_texto_de_cliente_como_dado_sensivel(conjunto: ConjuntoConfiguracao) -> None:
    """35.5: o perfil do Reviews e o de seus subagentes de IA precisam ser locais."""
    agente = resolver(conjunto, "reviews_alertas")
    assert agente.valores["llm"]["classificacao_dado"] == "dado_sensivel"
    for nome in ("classificador", "redator_review"):
        efetiva = resolver(conjunto, "reviews_alertas", nome)
        assert efetiva.valores["llm"]["classificacao_dado"] == "dado_sensivel"


@pytest.mark.parametrize(("chave", "esperado"), sorted(ESPERADO.items()), ids=str)
def test_valor_padrao_de_cada_limiar(
    conjunto: ConjuntoConfiguracao, chave: tuple[str, str], esperado: Any
) -> None:
    config_id, caminho = chave
    assert _valor(conjunto, config_id, caminho) == esperado


def test_cada_limiar_esta_no_catalogo_e_no_yaml(conjunto: ConjuntoConfiguracao) -> None:
    """48.2: cada chave de ESPERADO é um Parametro_Calibravel do catálogo, e o contrário."""
    catalogo = {(p.config_id, p.caminho) for p in PARAMETROS_CALIBRAVEIS}
    assert set(ESPERADO) <= catalogo
    assert len(catalogo) == len(PARAMETROS_CALIBRAVEIS)
    achados = {(p.parametro.config_id, p.parametro.caminho) for p in parametros_efetivos(conjunto)}
    assert achados == catalogo


def test_origem_de_cada_parametro_e_o_arquivo_certo(conjunto: ConjuntoConfiguracao) -> None:
    origens = {
        (p.parametro.config_id, p.parametro.caminho): p.origem
        for p in parametros_efetivos(conjunto)
    }
    assert origens[("amigao", "risco.prob_atraso_alta")] == "agente"
    assert origens[("amigao", "limites.amostra_minima")] == "global"
    assert origens[("mercado", "limites.amostra_minima")] == "global"
    assert origens[("reviews_alertas", "limites.max_frases")] == "agente"
    assert origens[("global", "ia_habilitada")] == "global"


def test_valores_do_yaml_coincidem_com_o_padrao_do_esquema(conjunto: ConjuntoConfiguracao) -> None:
    """O padrão publicado no contrato e o valor dos arquivos de config não divergem."""
    esquema = json.loads(
        (PASTA_CONTRATOS / "configuracao" / "configuracao_agente.json").read_text()
    )
    defs = esquema["$defs"]
    comparados = 0
    for p in PARAMETROS_CALIBRAVEIS:
        bloco, _, resto = p.caminho.partition(".")
        propriedade = defs.get(bloco, {}).get("properties", {}).get(resto, {})
        if p.config_id == "global" or "." in resto or "default" not in propriedade:
            continue
        assert _valor(conjunto, p.config_id, p.caminho) == propriedade["default"], p
        comparados += 1
    assert comparados >= 20


def test_tabela_do_documento_coincide_com_o_catalogo_e_com_os_yaml(
    conjunto: ConjuntoConfiguracao,
) -> None:
    """22.12: o que o PDCA vai revisar (o documento) é o que o código e os arquivos têm."""
    linhas = [m for m in map(LINHA.match, DOC.read_text(encoding="utf-8").splitlines()) if m]
    no_documento = {(m["config"], m["caminho"]): yaml.safe_load(m["padrao"]) for m in linhas}
    assert len(no_documento) == len(linhas)
    assert set(no_documento) == {(p.config_id, p.caminho) for p in PARAMETROS_CALIBRAVEIS}
    for (config_id, caminho), padrao in no_documento.items():
        assert _valor(conjunto, config_id, caminho) == padrao, (config_id, caminho)


# ----- nenhum limiar literal no código (Req 48.2) -----

# Constantes numéricas aceitas no pacote: índices, tamanhos de cache e de resumo, o orçamento de 3 s
# do Requisito 9 (regras.py) e a tolerância da soma de pesos. Todo limiar de decisão vem da
# configuração.
NUMEROS_ACEITOS = {0, 1, 4, 5, 16, 3000, 1e-9}


def _numeros_do_codigo(arquivo: Path) -> list[tuple[int, Any]]:
    arvore = ast.parse(arquivo.read_text(encoding="utf-8"))
    return [
        (no.lineno, no.value)
        for no in ast.walk(arvore)
        if isinstance(no, ast.Constant)
        and isinstance(no.value, int | float)
        and not isinstance(no.value, bool)
    ]


@pytest.mark.parametrize("arquivo", sorted(CODIGO.glob("*.py")), ids=lambda p: p.name)
def test_codigo_do_servico_nao_tem_limiar_literal(arquivo: Path) -> None:
    fora = [(n, v) for n, v in _numeros_do_codigo(arquivo) if v not in NUMEROS_ACEITOS]
    assert fora == [], f"número literal fora da lista aceita em {arquivo.name}: {fora}"


def test_catalogo_nao_guarda_valor() -> None:
    """O catálogo identifica os parâmetros e não repete os valores (Req 48.2)."""
    assert all(set(vars(p)) == {"config_id", "caminho"} for p in PARAMETROS_CALIBRAVEIS)
