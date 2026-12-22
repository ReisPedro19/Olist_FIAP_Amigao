"""Quebras de linha em texto livre na Carga_CSV (issue #308, Req 24.8, 27.5 a 27.7; Property 31).

No Windows, o checkout dos CSVs chega com CRLF, inclusive dentro de campos entre aspas. A carga
troca ``\\r\\n`` e ``\\r`` por ``\\n`` nas colunas de texto livre, para o mesmo conteúdo gerar o
mesmo banco com checkout LF e CRLF. Os arquivos do dataset não são alterados.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import duckdb
from hypothesis import given, settings
from hypothesis import strategies as st

from olist.dados.carga_csv import (
    ARQUIVOS,
    COLUNAS_TEXTO_LIVRE_CARGA,
    RelatorioQualidade,
    carregar,
    formatar_relatorio,
    impressao_digital_arquivo,
    ler_blocos,
    normalizar_quebras_de_linha,
)
from olist.dados.tipos import COLUNAS_TIPADAS
from tests.dados.csv_util import origem_vazia

CABECALHO_REVIEWS = ",".join(n for n, _ in COLUNAS_TIPADAS["order_reviews"])
CABECALHO_CLIENTES = ",".join(n for n, _ in COLUNAS_TIPADAS["customers"])


def _escrever(origem: Path, tabela: str, cabecalho: str, linhas: list[str], *, crlf: bool) -> None:
    """Escreve o CSV em bytes, para o resultado não depender da plataforma do teste."""
    texto = "\n".join([cabecalho, *linhas]) + "\n"
    if crlf:
        texto = texto.replace("\n", "\r\n")  # como o autocrlf do Git faz, inclusive nos campos
    (origem / ARQUIVOS[tabela]).write_bytes(texto.encode("utf-8"))


def _origem(raiz: Path, nome: str, *, crlf: bool, cidade_com_quebra: bool = False) -> Path:
    origem = raiz / nome
    origem.mkdir()
    origem_vazia(origem)
    _escrever(
        origem,
        "order_reviews",
        CABECALHO_REVIEWS,
        [
            'r1,o1,1,"Atraso\nsério","Chegou tarde.\nNinguém respondeu.",2018-01-16,2018-01-17',
            'r2,o2,5,,"Tudo certo.\n\nObrigado",2018-01-16,2018-01-17',
            "r3,o3,4,,Sem quebra,2018-01-16,2018-01-17",
        ],
        crlf=crlf,
    )
    cidade = '"sao\npaulo"' if cidade_com_quebra else "sao paulo"
    _escrever(origem, "customers", CABECALHO_CLIENTES, [f"c1,u1,01000,{cidade},SP"], crlf=crlf)
    return origem


def _linhas(banco: Path, tabela: str) -> list[tuple[object, ...]]:
    con = duckdb.connect(str(banco), read_only=True)
    try:
        return con.execute(f'SELECT * FROM "{tabela}" ORDER BY ALL').fetchall()  # nosec B608
    finally:
        con.close()


def test_mesmo_banco_com_checkout_lf_e_crlf(tmp_path: Path) -> None:
    lf = _origem(tmp_path, "lf", crlf=False)
    crlf = _origem(tmp_path, "crlf", crlf=True)
    assert b"\r\n" in (crlf / ARQUIVOS["order_reviews"]).read_bytes()
    assert b"\r" not in (lf / ARQUIVOS["order_reviews"]).read_bytes()
    rel_lf = carregar(lf, banco=tmp_path / "lf.duckdb")
    rel_crlf = carregar(crlf, banco=tmp_path / "crlf.duckdb")
    reviews_lf = _linhas(tmp_path / "lf.duckdb", "order_reviews")
    reviews_crlf = _linhas(tmp_path / "crlf.duckdb", "order_reviews")
    assert reviews_lf == reviews_crlf
    mensagens = {r[4] for r in reviews_lf}
    assert "Chegou tarde.\nNinguém respondeu." in mensagens
    assert "Tudo certo.\n\nObrigado" in mensagens
    assert all("\r" not in str(c) for r in reviews_crlf for c in r)
    # o banco inteiro (incluindo o relatório gravado) é igual, só o relatório em memória difere
    assert impressao_digital_arquivo(tmp_path / "lf.duckdb") == impressao_digital_arquivo(
        tmp_path / "crlf.duckdb"
    )
    assert rel_lf.tabelas["order_reviews"].campos_normalizados == 0
    assert rel_crlf.tabelas["order_reviews"].campos_normalizados == 3  # título e 2 mensagens


def test_normalizacoes_entram_no_relatorio_em_texto(tmp_path: Path) -> None:
    rel_lf = carregar(_origem(tmp_path, "lf", crlf=False), banco=tmp_path / "lf.duckdb")
    rel_crlf = carregar(_origem(tmp_path, "crlf", crlf=True), banco=tmp_path / "crlf.duckdb")
    assert "Quebras de linha normalizadas" not in formatar_relatorio(rel_lf)
    assert "order_reviews: 3" in formatar_relatorio(rel_crlf)


def test_so_o_texto_livre_e_normalizado(tmp_path: Path) -> None:
    """Outras colunas (cidade do cliente) guardam a quebra como veio e não entram na contagem."""
    crlf = _origem(tmp_path, "crlf", crlf=True, cidade_com_quebra=True)
    rel = carregar(crlf, banco=tmp_path / "crlf.duckdb")
    assert _linhas(tmp_path / "crlf.duckdb", "customers")[0][3] == "sao\r\npaulo"
    assert rel.tabelas["customers"].campos_normalizados == 0
    assert set(COLUNAS_TEXTO_LIVRE_CARGA) == {"order_reviews"}
    assert COLUNAS_TEXTO_LIVRE_CARGA["order_reviews"] == {
        "review_comment_title",
        "review_comment_message",
    }


def test_cr_isolado_e_misto_viram_lf(tmp_path: Path) -> None:
    origem = tmp_path / "o"
    origem.mkdir()
    origem_vazia(origem)
    (origem / ARQUIVOS["order_reviews"]).write_bytes(
        (
            CABECALHO_REVIEWS + "\n"
            'r1,o1,3,,"a\rb\r\nc\nd",2018-01-16,2018-01-17\n'
            'r2,o2,3,,"fim\r",2018-01-16,2018-01-17\n'
        ).encode()
    )
    relatorio = RelatorioQualidade()
    linhas = [
        ln
        for bloco in ler_blocos(origem / ARQUIVOS["order_reviews"], "order_reviews", relatorio)
        for ln in bloco
    ]
    assert [ln[4] for ln in linhas] == ["a\nb\nc\nd", "fim\n"]
    assert relatorio.tabelas["order_reviews"].campos_normalizados == 2


def test_arquivos_de_origem_nao_sao_alterados(tmp_path: Path) -> None:
    crlf = _origem(tmp_path, "crlf", crlf=True)
    antes = {p.name: p.read_bytes() for p in crlf.iterdir()}
    carregar(crlf, banco=tmp_path / "crlf.duckdb")
    assert {p.name: p.read_bytes() for p in crlf.iterdir()} == antes


def test_funcao_de_normalizacao() -> None:
    assert normalizar_quebras_de_linha("a\r\nb\rc\nd") == "a\nb\nc\nd"
    assert normalizar_quebras_de_linha("a\r\r\nb") == "a\n\nb"
    assert normalizar_quebras_de_linha("a\x85b\u2028c") == "a\x85b\u2028c"
    assert normalizar_quebras_de_linha("sem quebra") == "sem quebra"


_ALFABETO = st.sampled_from(["a", "b", " ", "é", "\n", "\r", ",", '"'])
_TEXTOS = st.lists(_ALFABETO, min_size=1, max_size=20).map("".join).filter(lambda t: t.strip())


@settings(max_examples=100)
@given(mensagens=st.lists(_TEXTOS, min_size=1, max_size=5))
def test_property_31_texto_livre_igual_com_lf_e_crlf(mensagens: list[str]) -> None:
    """Feature: olist-ai-agents-marketplace, Property 31: o mesmo conteúdo, entregue com LF ou
    com CRLF nos campos de texto livre, gera as mesmas linhas depois da carga."""
    import csv
    import io

    def csv_de(textos: list[str]) -> bytes:
        saida = io.StringIO(newline="")
        escritor = csv.writer(saida, lineterminator="\n")
        escritor.writerow([n for n, _ in COLUNAS_TIPADAS["order_reviews"]])
        for i, texto in enumerate(textos):
            escritor.writerow([f"r{i}", f"o{i}", "3", "", texto, "2018-01-16", "2018-01-17"])
        return saida.getvalue().encode()

    em_lf = [normalizar_quebras_de_linha(m) for m in mensagens]
    em_crlf = [m.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n") for m in mensagens]
    with tempfile.TemporaryDirectory() as pasta:
        lidas = []
        for nome, textos in (("lf", em_lf), ("crlf", em_crlf), ("bruto", mensagens)):
            caminho = Path(pasta) / f"{nome}.csv"
            caminho.write_bytes(csv_de(textos))
            relatorio = RelatorioQualidade()
            lidas.append([ln for b in ler_blocos(caminho, "order_reviews", relatorio) for ln in b])
    assert lidas[0] == lidas[1] == lidas[2]
    assert all("\r" not in str(ln[4]) for ln in lidas[0])
