"""Validação de presença e colunas dos 8 arquivos (Req 27.1, 27.2, 24.1, 3.13)."""

from __future__ import annotations

from pathlib import Path

import pytest

from olist.dados.carga_csv import (
    ARQUIVOS,
    COLUNAS_ESPERADAS,
    ErroValidacaoCarga,
    validar_arquivos,
)


def _escrever(origem: Path, tabela: str, colunas: tuple[str, ...] | None = None) -> None:
    cols = colunas if colunas is not None else COLUNAS_ESPERADAS[tabela]
    (origem / ARQUIVOS[tabela]).write_text(",".join(f'"{c}"' for c in cols) + "\n", "utf-8")


@pytest.fixture
def origem(tmp_path: Path) -> Path:
    for tabela in ARQUIVOS:
        _escrever(tmp_path, tabela)
    return tmp_path


def test_oito_arquivos_validos(origem: Path) -> None:
    caminhos = validar_arquivos(origem)
    assert set(caminhos) == set(ARQUIVOS)
    assert len(caminhos) == 8


def test_arquivo_ausente_interrompe_e_informa_o_arquivo(origem: Path) -> None:
    (origem / ARQUIVOS["sellers"]).unlink()
    with pytest.raises(ErroValidacaoCarga) as exc:
        validar_arquivos(origem)
    (problema,) = exc.value.problemas
    assert problema.ausente
    assert problema.arquivo == "olist_sellers_dataset.csv"
    assert "olist_sellers_dataset.csv: arquivo ausente" in str(exc.value)


def test_coluna_faltante_informa_arquivo_e_colunas(origem: Path) -> None:
    cols = tuple(c for c in COLUNAS_ESPERADAS["orders"] if c != "order_status")
    _escrever(origem, "orders", cols)
    with pytest.raises(ErroValidacaoCarga) as exc:
        validar_arquivos(origem)
    (problema,) = exc.value.problemas
    assert problema.arquivo == "olist_orders_dataset.csv"
    assert problema.colunas_faltantes == ("order_status",)
    assert "colunas faltantes: order_status" in str(exc.value)


def test_informa_todos_os_problemas_de_uma_vez(origem: Path) -> None:
    (origem / ARQUIVOS["customers"]).unlink()
    _escrever(origem, "products", ("product_id",))
    (origem / ARQUIVOS["sellers"]).write_text("", "utf-8")  # sem cabeçalho
    with pytest.raises(ErroValidacaoCarga) as exc:
        validar_arquivos(origem)
    por_tabela = {p.tabela: p for p in exc.value.problemas}
    assert set(por_tabela) == {"customers", "products", "sellers"}
    assert por_tabela["customers"].ausente
    assert "product_name_lenght" in por_tabela["products"].colunas_faltantes
    assert por_tabela["sellers"].colunas_faltantes == COLUNAS_ESPERADAS["sellers"]


def test_pasta_vazia_lista_os_oito_arquivos(tmp_path: Path) -> None:
    with pytest.raises(ErroValidacaoCarga) as exc:
        validar_arquivos(tmp_path)
    assert {p.arquivo for p in exc.value.problemas} == set(ARQUIVOS.values())


def test_colunas_extras_sao_toleradas(origem: Path) -> None:
    _escrever(origem, "sellers", (*COLUNAS_ESPERADAS["sellers"], "coluna_extra"))
    assert "sellers" in validar_arquivos(origem)


def test_grafia_lenght_preservada() -> None:
    cols = COLUNAS_ESPERADAS["products"]
    assert "product_name_lenght" in cols
    assert "product_description_lenght" in cols
    assert not any("length" in c and c.startswith("product_name") for c in cols)


def test_bom_utf8_no_cabecalho(origem: Path) -> None:
    cabecalho = ",".join(COLUNAS_ESPERADAS["sellers"]) + "\n"
    (origem / ARQUIVOS["sellers"]).write_text(cabecalho, "utf-8-sig")
    assert "sellers" in validar_arquivos(origem)
