"""Testes de fumaça e de exemplo da Carga_CSV (Req 24.1, 24.8, 24.9, 27.1, 27.2, 27.6, 27.7,
27.9, 27.11, 27.14, 3.13).

A carga completa sobre ``Database_Olist`` usa o marker ``dataset`` e fica fora da suíte rápida.
Os demais exemplos usam CSVs mínimos e rodam sem rede, sem credenciais e sem relógio.
"""

from __future__ import annotations

import os
import tracemalloc
from datetime import date
from pathlib import Path

import duckdb
import pytest

from olist.dados.carga_csv import (
    ARQUIVOS,
    COLUNAS_ESPERADAS,
    ErroValidacaoCarga,
    RelatorioQualidade,
    carregar,
    ler_blocos,
)
from olist.dados.sinteticos import ORIGEM, TABELAS_SINTETICAS, carregar_sinteticos, ler_config
from tests.dados.csv_util import escrever_csv, origem_vazia

RAIZ = Path(__file__).resolve().parents[2]
CHAVE = b"k" * 32
COMPRA = "2018-01-10 12:00:00"
ENTREGA = "2018-01-20 00:00:00"
ESTIMADA = "2018-01-25 00:00:00"

#: linhas lidas e aceitas por arquivo no Dataset_Olist completo.
LINHAS_DATASET = {
    "customers": 99_441,
    "geolocation": 1_000_163,
    "order_items": 112_650,
    "order_payments": 103_886,
    "order_reviews": 99_224,
    "orders": 99_441,
    "products": 32_951,
    "sellers": 3_095,
}


def _origem_dataset() -> Path:
    pasta = os.environ.get("OLIST_DATA_DIR")
    return Path(pasta) if pasta else RAIZ / "Database_Olist"


@pytest.fixture(scope="module")
def dataset_completo(tmp_path_factory: pytest.TempPathFactory) -> tuple[RelatorioQualidade, Path]:
    origem = _origem_dataset()
    if not (origem / ARQUIVOS["orders"]).is_file():
        pytest.skip(f"Dataset_Olist não encontrado em {origem}")
    banco = tmp_path_factory.mktemp("dataset") / "olist.duckdb"
    return carregar(origem, banco=banco), banco


def _verificar_origem_sintetica(banco: Path) -> None:
    con = duckdb.connect(str(banco), read_only=True)
    try:
        for tabela in TABELAS_SINTETICAS:
            total = con.execute(f'SELECT count(*) FROM "{tabela}"').fetchone()
            fora = con.execute(
                f'SELECT count(*) FROM "{tabela}" WHERE origem IS DISTINCT FROM ?', [ORIGEM]
            ).fetchone()
            assert total is not None and fora is not None
            assert fora[0] == 0, tabela
            assert total[0] > 0, tabela
    finally:
        con.close()


# ------------------------------------------------------------------------ carga completa


@pytest.mark.dataset
def test_carga_completa_conta_as_linhas_dos_8_arquivos(
    dataset_completo: tuple[RelatorioQualidade, Path],
) -> None:
    """Req 24.1, 27.1, 27.7: as 8 tabelas entram completas, sem rejeição nem falha."""
    relatorio, banco = dataset_completo
    con = duckdb.connect(str(banco), read_only=True)
    try:
        for tabela, esperado in LINHAS_DATASET.items():
            resumo = relatorio.tabelas[tabela]
            assert (resumo.linhas_lidas, resumo.linhas_aceitas) == (esperado, esperado)
            assert resumo.linhas_rejeitadas == 0
            assert resumo.falhas_conversao == 0
            linha = con.execute(f'SELECT count(*) FROM "{tabela}"').fetchone()
            assert linha is not None and linha[0] == esperado
    finally:
        con.close()


@pytest.mark.dataset
def test_carga_completa_relatorio_de_qualidade(
    dataset_completo: tuple[RelatorioQualidade, Path],
) -> None:
    """Req 27.6, 27.7, 27.9: sem órfãos, nulos esperados e Data_Referencia no máximo de compra."""
    relatorio, _ = dataset_completo
    assert relatorio.qualidade is not None
    assert relatorio.qualidade.total_orfaos == 0
    assert relatorio.qualidade.pedidos_inconsistentes == ()
    assert relatorio.qualidade.pedidos_sem_entrega == 2_965
    assert relatorio.tabelas["products"].nulos_por_coluna["product_category_name"] == 610
    assert relatorio.tabelas["orders"].nulos_por_coluna["order_delivered_customer_date"] == 2_965
    assert relatorio.data_referencia is not None
    assert relatorio.data_referencia.valor == date(2018, 10, 17)
    assert relatorio.data_referencia.origem == "padrao"


@pytest.mark.dataset
def test_carga_completa_mantem_grafia_original_das_colunas(
    dataset_completo: tuple[RelatorioQualidade, Path],
) -> None:
    """Req 3.13: ``lenght`` fica como no Dataset_Olist."""
    _, banco = dataset_completo
    con = duckdb.connect(str(banco), read_only=True)
    try:
        colunas = {r[0] for r in con.execute("DESCRIBE products").fetchall()}
    finally:
        con.close()
    assert {"product_name_lenght", "product_description_lenght"} <= colunas
    assert "product_name_length" not in colunas


@pytest.mark.dataset
def test_carga_completa_aceita_dados_sinteticos_marcados(
    dataset_completo: tuple[RelatorioQualidade, Path], tmp_path: Path
) -> None:
    """Req 24.9, 27.14: sobre a carga real, toda linha sintética tem origem 'sintetico'."""
    _, banco = dataset_completo
    copia = tmp_path / "copia.duckdb"
    copia.write_bytes(banco.read_bytes())
    carregar_sinteticos(copia, ler_config(RAIZ / "config" / "sinteticos.yaml"), CHAVE)
    _verificar_origem_sintetica(copia)


# ------------------------------------------------------------------------ exemplos pequenos


def test_arquivo_ausente_interrompe_a_carga_sem_gravar(tmp_path: Path) -> None:
    """Req 27.2: arquivo ausente lista o problema e não cria o banco."""
    origem = origem_vazia(tmp_path)
    (origem / ARQUIVOS["sellers"]).unlink()
    banco = tmp_path / "o.duckdb"
    with pytest.raises(ErroValidacaoCarga) as erro:
        carregar(origem, banco=banco)
    assert [p.arquivo for p in erro.value.problemas] == [ARQUIVOS["sellers"]]
    assert erro.value.problemas[0].ausente
    assert not banco.exists()


def test_coluna_faltante_e_informada_por_arquivo(tmp_path: Path) -> None:
    """Req 27.2, 24.1: o erro cita o arquivo e a coluna que falta."""
    origem = origem_vazia(tmp_path)
    cabecalho = [c for c in COLUNAS_ESPERADAS["sellers"] if c != "seller_city"]
    (origem / ARQUIVOS["sellers"]).write_text(",".join(cabecalho) + "\n", encoding="utf-8")
    with pytest.raises(ErroValidacaoCarga) as erro:
        carregar(origem)
    assert erro.value.problemas[0].colunas_faltantes == ("seller_city",)


def test_orfaos_aparecem_no_relatorio(tmp_path: Path) -> None:
    """Req 27.6, 27.7: pedidos com cliente inexistente e item com seller e produto inexistentes."""
    o = origem_vazia(tmp_path)
    escrever_csv(o, "customers", "c1,u1,01000,sp,SP")
    escrever_csv(o, "sellers", "s1,01000,sp,SP")
    escrever_csv(
        o,
        "orders",
        f"o1,c1,delivered,{COMPRA},,,,",
        f"o2,cX,delivered,{COMPRA},,,,",
        f"o3,cY,delivered,{COMPRA},,,,",
    )
    escrever_csv(o, "order_items", "o1,1,p1,sZ,2018-01-12 00:00:00,10.00,1.00")
    qualidade = carregar(o).qualidade
    assert qualidade is not None
    por_filha = {(x.relacao.filha, x.relacao.coluna_filha): x for x in qualidade.orfaos}
    assert por_filha[("orders", "customer_id")].linhas == 2
    assert por_filha[("orders", "customer_id")].exemplos == ("cX", "cY")
    assert por_filha[("order_items", "seller_id")].linhas == 1
    assert por_filha[("order_items", "product_id")].linhas == 1
    assert qualidade.total_orfaos == 4


def test_relatorio_no_banco_traz_contagens_nulos_e_data_referencia(tmp_path: Path) -> None:
    """Req 27.7, 27.9: lidas, aceitas, rejeitadas, nulos e Data_Referencia ficam gravados."""
    o = origem_vazia(tmp_path)
    escrever_csv(o, "customers", "c1,u1,01000,sp,SP", "c2,u2,01000")  # a segunda é rejeitada
    escrever_csv(
        o, "orders", f"o1,c1,delivered,{COMPRA},,,,", "o2,c1,shipped,2018-02-01 08:00:00,,,,"
    )
    banco = tmp_path / "o.duckdb"
    carregar(o, banco=banco)
    con = duckdb.connect(str(banco), read_only=True)
    try:
        linhas = {
            r[0]: tuple(r[1:])
            for r in con.execute(
                "SELECT arquivo, linhas_lidas, aceitas, rejeitadas FROM qualidade_relatorio"
            ).fetchall()
        }
        carga = con.execute("SELECT data_referencia FROM qualidade_carga").fetchone()
        nulos = con.execute(
            "SELECT nulos_por_campo FROM qualidade_relatorio WHERE arquivo = ?",
            [ARQUIVOS["orders"]],
        ).fetchone()
    finally:
        con.close()
    assert linhas[ARQUIVOS["customers"]] == (2, 1, 1)
    assert linhas[ARQUIVOS["orders"]] == (2, 2, 0)
    assert carga is not None and carga[0] == date(2018, 2, 1)
    assert nulos is not None and '"order_delivered_customer_date": 2' in nulos[0]


def test_data_referencia_por_parametro_prevalece(tmp_path: Path) -> None:
    """Req 27.9: o parâmetro vence o máximo de compra."""
    o = origem_vazia(tmp_path)
    escrever_csv(o, "orders", f"o1,c1,delivered,{COMPRA},,,,")
    relatorio = carregar(o, data_referencia="2018-03-01")
    assert relatorio.data_referencia is not None
    assert relatorio.data_referencia.valor == date(2018, 3, 1)
    assert relatorio.data_referencia.origem == "parametro"


def test_traducao_opcional_ausente_nao_interrompe(tmp_path: Path) -> None:
    """Req 27.11: sem arquivo de tradução, a carga segue e a tradução fica vazia."""
    o = origem_vazia(tmp_path)
    escrever_csv(o, "products", "p1,beleza_saude,10,20,1,100,10,10,10")
    relatorio = carregar(o, banco=tmp_path / "o.duckdb")
    assert relatorio.categorias is not None
    assert [e.traducao_en for e in relatorio.categorias.entradas] == [None]


def test_geolocation_e_lido_em_blocos_com_memoria_limitada(tmp_path: Path) -> None:
    """Req 24.8: o arquivo grande é lido em blocos e o pico de memória não segue o tamanho dele."""
    linhas = 60_000
    caminho = tmp_path / ARQUIVOS["geolocation"]
    with caminho.open("w", encoding="utf-8") as f:
        f.write(",".join(COLUNAS_ESPERADAS["geolocation"]) + "\n")
        for i in range(linhas):
            f.write(f"{i % 99999:05d},-23.5{i % 10},-46.6{i % 10},sao paulo,SP\n")
    relatorio = RelatorioQualidade()
    maior_bloco = 0
    total = 0
    tracemalloc.start()
    try:
        for bloco in ler_blocos(caminho, "geolocation", relatorio, tamanho_bloco=500):
            maior_bloco = max(maior_bloco, len(bloco))
            total += len(bloco)
        _, pico = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert total == linhas
    assert maior_bloco == 500
    assert relatorio.tabelas["geolocation"].linhas_aceitas == linhas
    assert pico < 2_000_000  # as 60 mil linhas juntas passariam de 10 MB


def test_dados_sinteticos_carregados_sao_marcados_como_sinteticos(tmp_path: Path) -> None:
    """Req 24.9, 27.14: toda linha ``sinteticos_*`` tem origem 'sintetico', e as tabelas do
    dataset original não têm essa coluna."""
    o = origem_vazia(tmp_path)
    escrever_csv(o, "customers", *(f"c{i},u{i},01000,sp,SP" for i in range(20)))
    escrever_csv(o, "sellers", *(f"s{i},01000,sp,SP" for i in range(20)))
    escrever_csv(
        o,
        "orders",
        *(f"o{i},c{i},delivered,{COMPRA},,,{ENTREGA},{ESTIMADA}" for i in range(20)),
    )
    banco = tmp_path / "o.duckdb"
    carregar(o, banco=banco)
    carregar_sinteticos(banco, ler_config(RAIZ / "config" / "sinteticos.yaml"), CHAVE)
    _verificar_origem_sintetica(banco)
    con = duckdb.connect(str(banco), read_only=True)
    try:
        for tabela in ARQUIVOS:
            colunas = {r[0] for r in con.execute(f'DESCRIBE "{tabela}"').fetchall()}
            assert "origem" not in colunas
    finally:
        con.close()
