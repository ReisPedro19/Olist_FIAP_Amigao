"""Nome de exibição da Categoria_Canonica (gate 6.6, A-07; Req 46.16, 27.10, 20.13).

Exemplos sobre fixtures pequenas e, com o marker ``dataset``, sobre as Categorias_Canonicas
reais do Dataset_Olist. O nome é só apresentação: o código segue como chave.
"""

from __future__ import annotations

import csv
import os
from pathlib import Path

import duckdb
import pytest

from olist.dados.carga_csv import ARQUIVOS, carregar
from olist.dados.categoria_canonica import (
    COLUNA_PT,
    ConstrutorCategorias,
    ErroNomes,
    ler_nomes,
    nome_exibicao,
    nome_exibicao_padrao,
    normalizar_categoria,
)
from tests.dados.csv_util import escrever_csv, origem_vazia

RAIZ = Path(__file__).resolve().parents[2]
ARQUIVO_NOMES = RAIZ / "config" / "categorias_nome.yaml"


def test_exemplo_do_gate() -> None:
    assert nome_exibicao("cama_mesa_banho", ler_nomes(ARQUIVO_NOMES)) == "Cama, mesa e banho"


@pytest.mark.parametrize(
    ("codigo", "esperado"),
    [
        ("cama_mesa_banho", "Cama mesa banho"),
        ("pet_shop", "Pet shop"),
        ("pcs", "Pcs"),
        ("a__b_", "A b"),
        ("", ""),
    ],
)
def test_fallback_deterministico(codigo: str, esperado: str) -> None:
    assert nome_exibicao_padrao(codigo) == esperado
    assert nome_exibicao_padrao(codigo) == nome_exibicao_padrao(codigo)


def test_categoria_sem_nome_no_dicionario_usa_o_fallback() -> None:
    assert nome_exibicao("categoria_nova", {"outra": "Outra"}) == "Categoria nova"
    assert nome_exibicao("categoria_nova", None) == "Categoria nova"
    assert nome_exibicao("x", {"x": "   "}) == "X"  # nome em branco nunca chega ao seller


def test_dicionario_vence_o_fallback() -> None:
    assert nome_exibicao("beleza_saude", {"beleza_saude": "Beleza e saúde"}) == "Beleza e saúde"


def test_sem_arquivo_devolve_vazio(tmp_path: Path) -> None:
    assert ler_nomes(tmp_path / "nao_existe.yaml") == {}


@pytest.mark.parametrize(
    "texto",
    ["nomes: []\n", "outro: 1\n", "nomes:\n  a: ''\n", "nomes:\n  a: 3\n", "- a\n"],
)
def test_arquivo_malformado_e_rejeitado(tmp_path: Path, texto: str) -> None:
    arquivo = tmp_path / "n.yaml"
    arquivo.write_text(texto, encoding="utf-8")
    with pytest.raises(ErroNomes):
        ler_nomes(arquivo)


def test_construtor_grava_o_nome_e_o_fallback() -> None:
    construtor = ConstrutorCategorias()
    construtor.observar([("p1", "Beleza Saude", None, None, None, None, None, None, None)])
    construtor.observar([("p2", "cama_mesa_banho", None, None, None, None, None, None, None)])
    entradas = construtor.resultado(nomes={"beleza_saude": "Beleza e saúde"}).entradas
    assert {e.categoria_canonica: e.nome_exibicao for e in entradas} == {
        "beleza_saude": "Beleza e saúde",
        "cama_mesa_banho": "Cama mesa banho",
    }


def test_carga_grava_nome_na_tabela_e_nas_visoes(tmp_path: Path) -> None:
    o = origem_vazia(tmp_path)
    escrever_csv(o, "customers", "c1,u1,01000,sao paulo,RJ")
    escrever_csv(o, "sellers", "s1,01000,sp,SP")
    escrever_csv(
        o,
        "products",
        "p1,beleza_saude,10,20,1,100,10,10,10",
        "p2,categoria_nova,10,20,1,100,10,10,10",
    )
    escrever_csv(o, "orders", "o1,c1,delivered,2018-01-10 12:00:00,,,,2018-01-20 00:00:00")
    escrever_csv(
        o,
        "order_items",
        "o1,1,p1,s1,2018-01-12 00:00:00,10.00,1.00",
        "o1,2,p2,s1,2018-01-12 00:00:00,20.00,2.00",
    )
    banco = tmp_path / "o.duckdb"
    carregar(o, banco=banco)
    esperado = [("beleza_saude", "Beleza e saúde"), ("categoria_nova", "Categoria nova")]
    consultas = [
        "SELECT DISTINCT categoria_canonica, nome_exibicao FROM categoria_canonica",
        "SELECT DISTINCT categoria_canonica, nome_exibicao FROM v_amigao_vendas",
        "SELECT DISTINCT categoria_canonica, nome_exibicao FROM v_amigao_produto",
        "SELECT DISTINCT categoria_canonica, nome_exibicao FROM v_mercado_demanda",
    ]
    con = duckdb.connect(str(banco), read_only=True)
    try:
        for sql in consultas:
            assert sorted(con.execute(sql).fetchall()) == esperado, sql
    finally:
        con.close()


# ---------------------------------------------------------------------------
# Arquivo versionado e Dataset_Olist real
# ---------------------------------------------------------------------------


def test_arquivo_versionado_so_tem_nomes_validos_e_sem_colisao() -> None:
    nomes = ler_nomes(ARQUIVO_NOMES)
    assert nomes
    chaves: dict[str, str] = {}
    for codigo, nome in nomes.items():
        assert codigo == normalizar_categoria(codigo), f"{codigo} não é canônico"
        assert nome == nome.strip() and nome, codigo
        # Dois códigos nunca mostram o mesmo nome (sem diferença de caixa ou acento).
        chave = normalizar_categoria(nome)
        assert chave is not None
        assert chave not in chaves, f"{codigo} e {chaves[chave]} colidem em {nome!r}"
        chaves[chave] = codigo


def _canonicas_do_dataset() -> set[str]:
    pasta = os.environ.get("OLIST_DATA_DIR")
    origem = Path(pasta) if pasta else RAIZ / "Database_Olist"
    arquivo = origem / ARQUIVOS["products"]
    if not arquivo.is_file():
        pytest.skip(f"Dataset_Olist não encontrado em {origem}")
    saida: set[str] = set()
    with arquivo.open("r", encoding="utf-8-sig", newline="") as f:
        for linha in csv.DictReader(f):
            canonica = normalizar_categoria(linha[COLUNA_PT])
            if canonica is not None:
                saida.add(canonica)
    return saida


@pytest.mark.dataset
def test_todas_as_categorias_do_dataset_tem_nome_no_dicionario() -> None:
    canonicas = _canonicas_do_dataset()
    nomes = ler_nomes(ARQUIVO_NOMES)
    assert canonicas, "nenhuma categoria lida"
    assert canonicas - set(nomes) == set(), "categoria do dataset sem nome de exibição"
    assert set(nomes) - canonicas == set(), "nome de exibição de categoria que não existe"
    exibicao = {c: nome_exibicao(c, nomes) for c in canonicas}
    assert all(n.strip() for n in exibicao.values())
    assert len({normalizar_categoria(n) for n in exibicao.values()}) == len(canonicas)
    # Determinístico: segunda leitura devolve o mesmo mapeamento.
    assert exibicao == {c: nome_exibicao(c, ler_nomes(ARQUIVO_NOMES)) for c in canonicas}
