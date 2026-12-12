"""Apoio dos testes do Serviço de Configuração: árvore ``config/`` copiada para ``tmp_path``."""

from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml

from olist.nucleo.configuracao.carregador import PASTA_CONFIG, carregar_conjunto
from olist.nucleo.configuracao.modelos import ConjuntoConfiguracao


@pytest.fixture
def pasta_config(tmp_path: Path) -> Path:
    """Cópia de ``config/global.yaml`` e ``config/perfis_llm.yaml``, sem agentes."""
    destino = tmp_path / "config"
    (destino / "agentes").mkdir(parents=True)
    for nome in ("global.yaml", "perfis_llm.yaml"):
        shutil.copy(PASTA_CONFIG / nome, destino / nome)
    return destino


def escrever_yaml(caminho: Path, conteudo: dict[str, Any]) -> None:
    caminho.write_text(yaml.safe_dump(conteudo, allow_unicode=True), encoding="utf-8")


def escrever_json(caminho: Path, conteudo: dict[str, Any]) -> None:
    caminho.write_text(json.dumps(conteudo, ensure_ascii=False), encoding="utf-8")


def conjunto_basico(**agentes: dict[str, Any]) -> ConjuntoConfiguracao:
    """Global e perfis reais mais os agentes dados (id -> documento), cópias profundas."""
    base = carregar_conjunto()
    return ConjuntoConfiguracao(
        global_=copy.deepcopy(base.global_),
        agentes={k: copy.deepcopy(v) for k, v in agentes.items()},
        perfis=copy.deepcopy(base.perfis),
    )
