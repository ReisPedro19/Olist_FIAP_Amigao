"""As partes da suíte rápida do CI cobrem todo arquivo de teste uma única vez.

Ver ``scripts/partes_testes.py`` e ``docs/decisoes/ci-suite-rapida-em-partes.md``.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

RAIZ = Path(__file__).resolve().parents[2]


def _modulo() -> ModuleType:
    caminho = RAIZ / "scripts" / "partes_testes.py"
    spec = importlib.util.spec_from_file_location("partes_testes", caminho)
    assert spec is not None and spec.loader is not None
    modulo = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("partes_testes", modulo)
    spec.loader.exec_module(modulo)
    return modulo


def test_configuracao_das_partes_sem_problemas() -> None:
    assert _modulo().problemas() == []


def test_todo_arquivo_cai_em_exatamente_uma_parte() -> None:
    partes = _modulo()
    arquivos = partes.arquivos_de_teste()
    divisao = partes.dividir(arquivos)
    contagem: dict[str, int] = {}
    for lista in divisao.values():
        for arquivo in lista:
            contagem[arquivo] = contagem.get(arquivo, 0) + 1
    assert set(contagem) == set(arquivos)
    assert all(vezes == 1 for vezes in contagem.values())
    assert "tests/arquitetura/test_partes_ci.py" in divisao[partes.RESTO]


def test_arquivo_novo_sem_parte_vai_para_o_resto() -> None:
    partes = _modulo()
    assert partes.parte_do_arquivo("tests/pasta_nova/test_x.py") == partes.RESTO
    assert partes.parte_do_arquivo("tests/propriedades/test_novo.py") == 2
    assert partes.parte_do_arquivo("tests/propriedades/test_carga_csv.py") == 3
