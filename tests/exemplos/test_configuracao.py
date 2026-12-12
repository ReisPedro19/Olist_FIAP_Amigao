"""Fumaça e exemplos da configuração (tarefa 7.7).

Requisitos: 28.1, 28.2, 28.4, 28.7 e 30.3. Cobre YAML e JSON, os padrões 30 e pt-BR, uma
configuração por agente e por Subagente_IA, e a Recarga_Quente sem reinício (integração).
Tudo em Modo_Simulado, sem rede, sobre a árvore ``config/`` do repositório.
"""

from __future__ import annotations

import copy
import json
import os
import shutil
import threading
from datetime import UTC
from pathlib import Path
from typing import Any

import pytest
import yaml

from olist.nucleo.configuracao.carregador import (
    PASTA_CONFIG,
    PASTA_CONTRATOS,
    carregar_conjunto,
)
from olist.nucleo.configuracao.heranca import resolver_todas
from olist.nucleo.configuracao.modelos import ErroConfiguracao
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import (
    RepositorioVersoesEmMemoria,
    ServicoVersoes,
    validar_completo,
)
from tests.relogio import RelogioInjetado

AGENTES = {"amigao", "reviews_alertas", "mercado", "reativacao"}
#: Os cinco Subagentes_IA do design (Req 2): os únicos que usam LLM.
SUBAGENTES_IA = {
    "amigao": {"explicador_amigao"},
    "reviews_alertas": {"classificador", "redator_review"},
    "mercado": {"explicador_mercado"},
    "reativacao": {"redator_mensagem"},
}
#: Campos que toda configuração efetiva de agente ou Subagente_IA traz (Req 28.3, 28.4).
CAMPOS_OBRIGATORIOS = (
    "habilitado",
    "idioma",
    "llm.perfil",
    "llm.temperatura",
    "llm.max_tokens",
    "llm.timeout_ms",
    "llm.retentativas",
    "prompt.id",
    "prompt.versao",
    "limites.amostra_minima",
    "limites.max_frases",
    "guardrails.pii",
    "guardrails.termos_proibidos",
    "guardrails.emojis",
    "guardrails.limite_frases",
)


def _converter_para_json(origem: Path, destino: Path) -> None:
    """Copia ``config/`` trocando todo YAML por JSON equivalente (mesmo nome, outro sufixo)."""
    for arquivo in origem.rglob("*.yaml"):
        alvo = destino / arquivo.relative_to(origem).with_suffix(".json")
        alvo.parent.mkdir(parents=True, exist_ok=True)
        conteudo = yaml.safe_load(arquivo.read_text(encoding="utf-8"))
        alvo.write_text(json.dumps(conteudo, ensure_ascii=False, indent=2), encoding="utf-8")


def _copiar_config(destino: Path) -> Path:
    shutil.copytree(PASTA_CONFIG, destino, ignore=shutil.ignore_patterns("sinteticos.yaml"))
    return destino


def _valor(doc: dict[str, Any], caminho: str) -> Any:
    atual: Any = doc
    for parte in caminho.split("."):
        atual = atual[parte]
    return atual


# ------------------------------------------------------------------ fumaça


def test_config_do_repositorio_carrega_e_passa_em_todas_as_validacoes() -> None:
    conjunto = carregar_conjunto()
    assert validar_completo(conjunto) == []


# ------------------------------------------------------------------ YAML e JSON (28.2)


def test_yaml_e_json_dao_a_mesma_configuracao(tmp_path: Path) -> None:
    em_yaml = carregar_conjunto()
    pasta_json = tmp_path / "config_json"
    _converter_para_json(PASTA_CONFIG, pasta_json)
    assert not list(pasta_json.rglob("*.yaml"))
    assert {p.name for p in (pasta_json / "agentes").glob("*.json")} == {
        f"{a}.json" for a in AGENTES
    }
    em_json = carregar_conjunto(pasta_json)
    assert em_json == em_yaml


def test_pasta_pode_misturar_yaml_e_json(tmp_path: Path) -> None:
    pasta = _copiar_config(tmp_path / "config")
    mercado = pasta / "agentes" / "mercado.yaml"
    conteudo = yaml.safe_load(mercado.read_text(encoding="utf-8"))
    mercado.unlink()
    (pasta / "agentes" / "mercado.json").write_text(json.dumps(conteudo), encoding="utf-8")
    assert carregar_conjunto(pasta) == carregar_conjunto()


def test_json_malformado_e_rejeitado_com_campo_e_motivo(tmp_path: Path) -> None:
    pasta = _copiar_config(tmp_path / "config")
    (pasta / "agentes" / "amigao.yaml").unlink()
    (pasta / "agentes" / "amigao.json").write_text('{"agente": "amigao",', encoding="utf-8")
    with pytest.raises(ErroConfiguracao) as erro:
        carregar_conjunto(pasta)
    assert [v.motivo for v in erro.value.violacoes] == ["json_invalido"]


# ------------------------------------------------------------------ padrões 30 e pt-BR (28.4, 28.7)


def test_padroes_do_esquema_sao_30_e_pt_br() -> None:
    defs = json.loads((PASTA_CONTRATOS / "configuracao" / "comum.json").read_text("utf-8"))["$defs"]
    assert defs["limites"]["properties"]["amostra_minima"]["default"] == 30
    assert defs["idioma"]["default"] == "pt-BR"


def test_configuracao_global_define_amostra_30_e_idioma_pt_br() -> None:
    global_ = carregar_conjunto().global_
    assert global_["limites"]["amostra_minima"] == 30
    assert global_["idioma"] == "pt-BR"


def test_agente_que_nao_define_herda_amostra_30_e_pt_br() -> None:
    conjunto = carregar_conjunto()
    conjunto.agentes["amigao"] = {"agente": "amigao", "tipo": "agente"}
    efetiva = resolver_todas(conjunto)["amigao"]
    assert efetiva.valores["limites"]["amostra_minima"] == 30
    assert efetiva.valores["idioma"] == "pt-BR"
    assert efetiva.origem_de("limites.amostra_minima") == "global"
    assert efetiva.origem_de("idioma") == "global"


def test_todas_as_configuracoes_efetivas_usam_amostra_30_e_pt_br() -> None:
    for id_config, efetiva in resolver_todas(carregar_conjunto()).items():
        assert efetiva.valores["idioma"] == "pt-BR", id_config
        if efetiva.usa_llm:
            assert efetiva.valores["limites"]["amostra_minima"] == 30, id_config


# --- uma por agente e Subagente_IA (28.1)


def test_ha_uma_configuracao_para_cada_agente() -> None:
    conjunto = carregar_conjunto()
    assert set(conjunto.agentes) == AGENTES
    todas = resolver_todas(conjunto)
    for agente in AGENTES:
        assert todas[agente].tipo == "agente" and todas[agente].agente == agente


def test_ha_uma_configuracao_para_cada_subagente_ia_com_os_campos_obrigatorios() -> None:
    todas = resolver_todas(carregar_conjunto())
    for agente, nomes in SUBAGENTES_IA.items():
        for nome in nomes:
            efetiva = todas[nome]
            assert efetiva.tipo == "subagente_ia" and efetiva.agente == agente
            assert efetiva.usa_llm
    for id_config in AGENTES | {n for ns in SUBAGENTES_IA.values() for n in ns}:
        for caminho in CAMPOS_OBRIGATORIOS:
            assert _valor(todas[id_config].valores, caminho) is not None, (id_config, caminho)
            assert todas[id_config].origem_de(caminho) is not None, (id_config, caminho)


def test_subagentes_sql_e_regra_nao_usam_llm() -> None:
    conjunto = carregar_conjunto()
    todas = resolver_todas(conjunto)
    ia = {n for ns in SUBAGENTES_IA.values() for n in ns}
    sem_llm = [
        n
        for doc in conjunto.agentes.values()
        for n, sub in doc["subagentes"].items()
        if sub["tipo"] in {"subagente_sql", "subagente_regra"}
    ]
    assert sem_llm and not set(sem_llm) & ia
    for nome in sem_llm:
        assert not todas[nome].usa_llm
        assert "llm" not in todas[nome].valores
    assert {n for n, e in todas.items() if e.tipo == "subagente_ia"} == ia


# --- Recarga_Quente sem reinício (30.3)


@pytest.mark.integracao
def test_recarga_quente_aplica_a_mudanca_de_arquivo_sem_reiniciar(tmp_path: Path) -> None:
    pasta = _copiar_config(tmp_path / "config")
    relogio = RelogioInjetado()
    viva = ConfiguracaoViva(
        ServicoVersoes(RepositorioVersoesEmMemoria(), lambda: relogio.agora().replace(tzinfo=UTC))
    )
    viva.iniciar(carregar_conjunto(pasta), "carga-inicial")
    pid, identidade = os.getpid(), id(viva)
    assert viva.vigente().versao == 1
    antes = viva.vigente().efetiva("explicador_amigao").valores["limites"]["max_frases"]

    # Um leitor (a "Plataforma") roda durante toda a troca e nunca para.
    parar = threading.Event()
    vistas: list[int] = []
    erros: list[BaseException] = []

    def servir() -> None:
        while not parar.is_set():
            try:
                vistas.append(viva.vigente().versao)
            except BaseException as e:
                erros.append(e)
                return

    leitor = threading.Thread(target=servir)
    leitor.start()
    try:
        # O administrador edita o YAML em disco e submete o arquivo novo.
        arquivo = pasta / "agentes" / "amigao.yaml"
        doc = yaml.safe_load(arquivo.read_text(encoding="utf-8"))
        doc["limites"] = {"max_frases": antes + 1}
        arquivo.write_text(yaml.safe_dump(doc, allow_unicode=True), encoding="utf-8")
        relogio.avancar(minutes=5)
        nova = viva.aplicar("amigao", carregar_conjunto(pasta).agentes["amigao"], "ana")
        assert nova.versao == 2

        # Arquivo inválido: o carregador rejeita e a versão 2 segue ativa.
        doc["llm"] = {"temperatura": 9}
        arquivo.write_text(yaml.safe_dump(doc, allow_unicode=True), encoding="utf-8")
        with pytest.raises(ErroConfiguracao):
            carregar_conjunto(pasta)
        invalida = copy.deepcopy(viva.vigente().conjunto().agentes["amigao"])
        invalida["llm"] = {"temperatura": 9}
        with pytest.raises(ErroConfiguracao):
            viva.aplicar("amigao", invalida, "ana")
    finally:
        parar.set()
        leitor.join(timeout=5)

    assert not leitor.is_alive() and erros == []
    assert os.getpid() == pid and id(viva) == identidade  # mesmo processo, mesma instância
    atual = viva.vigente()
    assert atual.versao == 2
    assert atual.efetiva("amigao").valores["limites"]["max_frases"] == antes + 1
    assert atual.efetiva("explicador_amigao").valores["limites"]["max_frases"] == antes + 1
    assert vistas and set(vistas) <= {1, 2} and vistas == sorted(vistas)
