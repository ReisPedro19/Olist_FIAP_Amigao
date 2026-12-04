"""Apoio dos testes da Carga_CSV: escreve CSVs mínimos no formato do Dataset_Olist."""

from __future__ import annotations

from pathlib import Path

from olist.dados.carga_csv import ARQUIVOS, COLUNAS_ESPERADAS


def escrever_csv(origem: Path, tabela: str, *linhas: str) -> Path:
    """Escreve ``tabela`` em ``origem`` com o cabeçalho esperado e as ``linhas`` dadas."""
    caminho = origem / ARQUIVOS[tabela]
    cabecalho = ",".join(COLUNAS_ESPERADAS[tabela])
    caminho.write_text("\n".join([cabecalho, *linhas]) + "\n", encoding="utf-8")
    return caminho


def origem_vazia(origem: Path) -> Path:
    """Os 8 arquivos só com cabeçalho."""
    for tabela in ARQUIVOS:
        escrever_csv(origem, tabela)
    return origem
