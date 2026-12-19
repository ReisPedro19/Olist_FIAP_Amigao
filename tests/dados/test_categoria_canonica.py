"""Categoria_Canonica, sinonímia e tradução opcional (Req 27.10, 27.11, 3.3, 3.12).

Property 33 (parte da Categoria_Canonica) fica com a tarefa 4.8. Aqui as funções ficam
testáveis por exemplo e por propriedade simples (estabilidade e idempotência).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from olist.dados.carga_csv import carregar, formatar_relatorio, main
from olist.dados.categoria_canonica import (
    ARQUIVO_TRADUCAO,
    ConstrutorCategorias,
    ErroTraducao,
    ler_traducao,
    localizar_traducao,
    mapeador_preguicoso,
    normalizar_categoria,
)
from olist.dados.tipos import COLUNAS_TIPADAS, Valor
from tests.dados.csv_util import escrever_csv, origem_vazia


def _produto(categoria: Valor) -> tuple[Valor, ...]:
    valores = {nome: None for nome, _ in COLUNAS_TIPADAS["products"]}
    valores["product_id"] = "p"
    valores["product_category_name"] = categoria
    return tuple(valores.values())


def _tabela(*categorias: Valor, traducao: dict[str, str] | None = None):
    c = ConstrutorCategorias()
    c.observar([_produto(x) for x in categorias])
    return c.resultado(traducao)


# --- normalização -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ("cama_mesa_banho", "cama_mesa_banho"),
        ("  Cama, Mesa & Banho ", "cama_mesa_banho"),
        ("CAMA-MESA-BANHO", "cama_mesa_banho"),
        ("Eletrodomésticos", "eletrodomesticos"),
        ("eletrodomesticos_2", "eletrodomesticos_2"),
        ("__a__b__", "a_b"),
        ("", None),
        ("   ", None),
        ("---", None),
        (None, None),
    ],
)
def test_normalizar_categoria(entrada: str | None, esperado: str | None) -> None:
    assert normalizar_categoria(entrada) == esperado


@given(st.text(max_size=40))
def test_normalizacao_e_idempotente(texto: str) -> None:
    n = normalizar_categoria(texto)
    if n is not None:
        assert normalizar_categoria(n) == n
        assert n == n.strip("_")
        assert all(c.isascii() and (c.isalnum() or c == "_") for c in n)


# --- tabela de sinonímia ------------------------------------------------------------------


def test_cada_valor_distinto_vira_uma_entrada_ordenada() -> None:
    t = _tabela("moveis_decoracao", "cama_mesa_banho", "moveis_decoracao", "beleza_saude")
    assert [e.product_category_name for e in t.entradas] == [
        "beleza_saude",
        "cama_mesa_banho",
        "moveis_decoracao",
    ]
    assert all(e.origem == "dataset_olist" for e in t.entradas)
    assert t.categorias == ("beleza_saude", "cama_mesa_banho", "moveis_decoracao")


def test_variantes_viram_sinonimos_da_mesma_categoria() -> None:
    t = _tabela("cama_mesa_banho", "Cama Mesa Banho", "CAMA-MESA-BANHO")
    assert t.categorias == ("cama_mesa_banho",)
    assert len(t.entradas) == 3
    assert {e.categoria_canonica for e in t.entradas} == {"cama_mesa_banho"}


def test_categoria_nula_e_contada_e_nao_entra_na_tabela() -> None:
    t = _tabela("beleza_saude", None, "", "---", None)
    assert t.produtos_categoria_nula == 4
    assert t.categorias == ("beleza_saude",)


def test_resultado_nao_depende_da_ordem_nem_do_bloco() -> None:
    a = ConstrutorCategorias()
    a.observar([_produto("b"), _produto("a")])
    b = ConstrutorCategorias()
    b.observar([_produto("a")])
    b.observar([_produto("b"), _produto("a")])
    assert a.resultado() == b.resultado()


# --- mapeamento da categoria informada (Req 3.3) -----------------------------------------


def test_mapear_categoria_informada_para_a_canonica() -> None:
    t = _tabela("cama_mesa_banho", "informatica_acessorios")
    assert t.mapear("cama_mesa_banho") == "cama_mesa_banho"
    assert t.mapear("Cama Mesa Banho") == "cama_mesa_banho"
    assert t.mapear("  INFORMÁTICA acessórios ") == "informatica_acessorios"


def test_categoria_sem_mapeamento_devolve_none() -> None:
    t = _tabela("cama_mesa_banho")
    assert t.mapear("brinquedos") is None
    assert t.mapear("") is None
    assert t.mapear(None) is None


def test_mapeamento_e_estavel() -> None:
    t = _tabela("Cama Mesa Banho", "cama_mesa_banho")
    assert t.mapear("cama mesa banho") == t.mapear("cama mesa banho") == "cama_mesa_banho"


# --- tradução opcional (Req 27.11) --------------------------------------------------------


def test_sem_traducao_o_campo_fica_nulo() -> None:
    t = _tabela("cama_mesa_banho")
    assert t.entradas[0].traducao_en is None
    assert not t.traducao_fornecida
    assert t.com_traducao == 0


def test_com_traducao_associa_o_nome_em_ingles() -> None:
    t = _tabela("cama_mesa_banho", "beleza_saude", traducao={"cama_mesa_banho": "bed_bath_table"})
    por_nome = {e.categoria_canonica: e.traducao_en for e in t.entradas}
    assert por_nome == {"beleza_saude": None, "cama_mesa_banho": "bed_bath_table"}
    assert t.traducao_fornecida
    assert t.com_traducao == 1


def test_nome_em_ingles_tambem_mapeia_para_a_canonica() -> None:
    t = _tabela("cama_mesa_banho", traducao={"cama_mesa_banho": "bed_bath_table"})
    assert t.mapear("bed bath table") == "cama_mesa_banho"


def test_portugues_vence_traducao_em_conflito() -> None:
    t = _tabela("a", "b", traducao={"a": "b"})
    assert t.mapear("b") == "b"


def test_ler_traducao_do_arquivo(tmp_path: Path) -> None:
    arq = tmp_path / ARQUIVO_TRADUCAO
    arq.write_text(
        "product_category_name,product_category_name_english\n"
        "Cama Mesa Banho,bed_bath_table\n"
        "beleza_saude,health_beauty\n"
        "beleza_saude,duplicada\n"
        "vazia,\n",
        encoding="utf-8",
    )
    assert ler_traducao(arq) == {
        "cama_mesa_banho": "bed_bath_table",
        "beleza_saude": "health_beauty",
    }


def test_ler_traducao_sem_arquivo_devolve_vazio() -> None:
    assert ler_traducao(None) == {}


def test_traducao_sem_as_colunas_esperadas_e_erro(tmp_path: Path) -> None:
    arq = tmp_path / ARQUIVO_TRADUCAO
    arq.write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(ErroTraducao, match="product_category_name"):
        ler_traducao(arq)


def test_localizar_traducao(tmp_path: Path) -> None:
    assert localizar_traducao(tmp_path) is None
    (tmp_path / ARQUIVO_TRADUCAO).write_text("x\n", encoding="utf-8")
    assert localizar_traducao(tmp_path) == tmp_path / ARQUIVO_TRADUCAO


# --- integração com a carga ---------------------------------------------------------------

_PRODUTOS = (
    "p1,cama_mesa_banho,10,20,1,100,10,10,10",
    "p2,Cama Mesa Banho,10,20,1,100,10,10,10",
    "p3,,10,20,1,100,10,10,10",
    "p4,beleza_saude,10,20,1,100,10,10,10",
)


def test_carregar_deriva_a_tabela_e_conta_nulas(tmp_path: Path) -> None:
    origem = origem_vazia(tmp_path)
    escrever_csv(origem, "products", *_PRODUTOS)
    c = carregar(origem).categorias
    assert c is not None
    assert c.categorias == ("beleza_saude", "cama_mesa_banho")
    assert c.produtos_categoria_nula == 1
    assert not c.traducao_fornecida


def test_carregar_usa_a_traducao_da_pasta_de_origem(tmp_path: Path) -> None:
    origem = origem_vazia(tmp_path)
    escrever_csv(origem, "products", *_PRODUTOS)
    (origem / ARQUIVO_TRADUCAO).write_text(
        "product_category_name,product_category_name_english\nbeleza_saude,health_beauty\n",
        encoding="utf-8",
    )
    c = carregar(origem).categorias
    assert c is not None
    assert c.traducao_fornecida
    assert {e.categoria_canonica: e.traducao_en for e in c.entradas}["beleza_saude"] == (
        "health_beauty"
    )


def test_carregar_aceita_traducao_em_outro_caminho(tmp_path: Path) -> None:
    origem = origem_vazia(tmp_path)
    escrever_csv(origem, "products", *_PRODUTOS)
    fora = tmp_path / "fora.csv"
    fora.write_text(
        "product_category_name,product_category_name_english\ncama_mesa_banho,bed_bath_table\n",
        encoding="utf-8",
    )
    c = carregar(origem, arquivo_traducao=fora).categorias
    assert c is not None
    assert c.mapear("bed_bath_table") == "cama_mesa_banho"


def test_texto_do_relatorio_traz_categorias(tmp_path: Path) -> None:
    origem = origem_vazia(tmp_path)
    escrever_csv(origem, "products", *_PRODUTOS)
    texto = formatar_relatorio(carregar(origem))
    assert (
        "Categorias: 3 valores distintos de product_category_name, 2 Categorias_Canonicas" in texto
    )
    assert "Produtos com categoria nula: 1" in texto
    assert "Tradução para inglês: arquivo não fornecido" in texto


def test_cli_informa_traducao_invalida(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    origem = origem_vazia(tmp_path)
    ruim = tmp_path / "t.csv"
    ruim.write_text("a,b\n", encoding="utf-8")
    assert main(["--origem", str(origem), "--traducao", str(ruim)]) == 1
    assert "colunas faltantes" in capsys.readouterr().err


def test_mapeador_preguicoso_carrega_uma_vez_e_so_na_primeira_chamada() -> None:
    chamadas: list[int] = []

    def carregar_categorias() -> list[str | None]:
        chamadas.append(1)
        return ["cama_mesa_banho", None, ""]

    mapear = mapeador_preguicoso(carregar_categorias)
    assert chamadas == []
    assert mapear("Cama, Mesa & Banho") == "cama_mesa_banho"
    assert mapear("cama_mesa_banho") == "cama_mesa_banho"
    assert mapear("categoria_inexistente") is None
    assert mapear(None) is None
    assert mapear("   ") is None
    assert chamadas == [1]


def test_mapeador_preguicoso_nao_memoriza_a_falha_do_carregamento() -> None:
    estado = {"falha": True}

    def carregar_categorias() -> list[str]:
        if estado["falha"]:
            raise RuntimeError("banco indisponível")
        return ["moveis_escritorio"]

    mapear = mapeador_preguicoso(carregar_categorias)
    with pytest.raises(RuntimeError):
        mapear("moveis_escritorio")
    estado["falha"] = False
    assert mapear("moveis_escritorio") == "moveis_escritorio"
