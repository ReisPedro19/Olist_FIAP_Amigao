"""Conversão de tipos e leitura em blocos da Carga_CSV (Req 27.3, 27.4, 27.5, 24.8, 3.13).

Property 30: Conversão de tipos na Carga_CSV.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from olist.dados.carga_csv import (
    ARQUIVOS,
    COLUNAS_ESPERADAS,
    ErroValidacaoCarga,
    RelatorioQualidade,
    carregar,
    ler_blocos,
    main,
)
from olist.dados.tipos import COLUNAS_TIPADAS, ErroConversao, Tipo, converter


def _csv(origem: Path, tabela: str, *linhas: str) -> Path:
    caminho = origem / ARQUIVOS[tabela]
    cab = ",".join(COLUNAS_ESPERADAS[tabela])
    caminho.write_text("\n".join([cab, *linhas]) + "\n", encoding="utf-8", newline="\n")
    return caminho


def _origem_minima(origem: Path) -> Path:
    for tabela in ARQUIVOS:
        _csv(origem, tabela)
    return origem


# ---------------------------------------------------------------- conversores


def test_data_valida_vira_timestamp() -> None:
    assert converter("2017-10-02 10:56:33", Tipo.TIMESTAMP) == datetime(2017, 10, 2, 10, 56, 33)


@pytest.mark.parametrize("tipo", list(Tipo))
@pytest.mark.parametrize("texto", ["", "   "])
def test_vazio_vira_nulo_em_qualquer_tipo(tipo: Tipo, texto: str) -> None:
    assert converter(texto, tipo) is None


@pytest.mark.parametrize("texto", ["2017-13-02 10:00:00", "02/10/2017", "2017-10-02", "abc"])
def test_data_invalida_levanta_erro(texto: str) -> None:
    with pytest.raises(ErroConversao):
        converter(texto, Tipo.TIMESTAMP)


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [("58.90", "58.90"), ("13", "13.00"), ("0.1", "0.10"), ("-1.5", "-1.50"), ("1.005", "1.01")],
)
def test_decimal_com_duas_casas(texto: str, esperado: str) -> None:
    valor = converter(texto, Tipo.DECIMAL)
    assert isinstance(valor, Decimal)
    assert valor == Decimal(esperado)
    assert valor.as_tuple().exponent == -2


@pytest.mark.parametrize("texto", ["abc", "1,5", "1_000", "NaN", "Infinity", "1e3", "99999999999"])
def test_decimal_invalido_ou_fora_de_faixa(texto: str) -> None:
    with pytest.raises(ErroConversao):
        converter(texto, Tipo.DECIMAL)


def test_inteiro_e_double() -> None:
    assert converter("40", Tipo.INTEIRO) == 40
    assert converter("-23.54562128115268", Tipo.DOUBLE) == -23.54562128115268
    for texto in ("4.0", "1_0", "x"):
        with pytest.raises(ErroConversao):
            converter(texto, Tipo.INTEIRO)
    with pytest.raises(ErroConversao):
        converter("inf", Tipo.DOUBLE)


def test_texto_preserva_zeros_a_esquerda() -> None:
    assert converter("01037", Tipo.TEXTO) == "01037"


@given(st.decimals(min_value=-(10**9), max_value=10**9, allow_nan=False, allow_infinity=False))
def test_property_30_decimal_valido_e_convertido(valor: Decimal) -> None:
    """Feature: olist-ai-agents-marketplace, Property 30: valor válido vira DECIMAL(12,2)."""
    texto = format(valor, "f")
    convertido = converter(texto, Tipo.DECIMAL)
    assert isinstance(convertido, Decimal)
    assert convertido == valor.quantize(Decimal("0.01"), rounding="ROUND_HALF_UP")


@given(st.datetimes(min_value=datetime(1900, 1, 1), max_value=datetime(2100, 1, 1)))
def test_property_30_data_valida_e_convertida(momento: datetime) -> None:
    """Feature: olist-ai-agents-marketplace, Property 30: data válida vira TIMESTAMP."""
    texto = momento.strftime("%Y-%m-%d %H:%M:%S")
    assert converter(texto, Tipo.TIMESTAMP) == momento.replace(microsecond=0)


@given(st.text(max_size=20).filter(lambda t: t.strip() != ""))
def test_property_30_texto_nao_numerico_nunca_vira_valor_errado(texto: str) -> None:
    """Feature: olist-ai-agents-marketplace, Property 30: o valor é convertido ou rejeitado."""
    for tipo in (Tipo.DECIMAL, Tipo.TIMESTAMP, Tipo.INTEIRO):
        try:
            resultado = converter(texto, tipo)
        except ErroConversao:
            continue
        assert resultado is not None


# ------------------------------------------------------------ tipos por tabela


def test_tipos_dos_campos_exigidos_pelo_req_27() -> None:
    tipos = {n: t for cols in COLUNAS_TIPADAS.values() for n, t in cols}
    for data in (
        "order_purchase_timestamp",
        "order_approved_at",
        "order_delivered_carrier_date",
        "order_delivered_customer_date",
        "order_estimated_delivery_date",
        "shipping_limit_date",
        "review_creation_date",
        "review_answer_timestamp",
    ):
        assert tipos[data] is Tipo.TIMESTAMP
    for valor in ("price", "freight_value", "payment_value"):
        assert tipos[valor] is Tipo.DECIMAL
    assert Tipo.DECIMAL.sql == "DECIMAL(12,2)"
    assert Tipo.TIMESTAMP.sql == "TIMESTAMP"


def test_grafia_lenght_mantida_nos_tipos() -> None:
    nomes = [n for n, _ in COLUNAS_TIPADAS["products"]]
    assert "product_name_lenght" in nomes
    assert "product_description_lenght" in nomes


# -------------------------------------------------------------- leitura em blocos


def test_leitura_converte_valores_e_conta_nulos(tmp_path: Path) -> None:
    caminho = _csv(
        tmp_path,
        "order_items",
        '"o1",1,"p1","s1",2017-09-19 09:45:35,58.90,13.29',
        '"o2",2,"p2","s2",,10,',
    )
    rel = RelatorioQualidade()
    (bloco,) = list(ler_blocos(caminho, "order_items", rel))
    assert bloco[0] == (
        "o1",
        1,
        "p1",
        "s1",
        datetime(2017, 9, 19, 9, 45, 35),
        Decimal("58.90"),
        Decimal("13.29"),
    )
    assert bloco[1][4] is None
    assert bloco[1][5] == Decimal("10.00")
    assert bloco[1][6] is None
    resumo = rel.tabelas["order_items"]
    assert (resumo.linhas_lidas, resumo.linhas_aceitas, resumo.linhas_rejeitadas) == (2, 2, 0)
    assert resumo.nulos_por_coluna["shipping_limit_date"] == 1
    assert resumo.nulos_por_coluna["freight_value"] == 1
    assert resumo.nulos_por_coluna["price"] == 0
    assert rel.falhas == []


def test_falha_de_conversao_grava_nulo_e_registra_no_relatorio(tmp_path: Path) -> None:
    caminho = _csv(
        tmp_path,
        "order_items",
        '"o1",1,"p1","s1",ontem,abc,13.29',
        '"o2",2,"p2","s2",2017-09-19 09:45:35,10.00,13.29',
    )
    rel = RelatorioQualidade()
    (bloco,) = list(ler_blocos(caminho, "order_items", rel))
    assert bloco[0][4] is None
    assert bloco[0][5] is None
    assert bloco[0][6] == Decimal("13.29")
    assert len(bloco) == 2  # a linha com falha continua aceita
    assert {(f.linha_arquivo, f.coluna, f.valor) for f in rel.falhas} == {
        (2, "shipping_limit_date", "ontem"),
        (2, "price", "abc"),
    }
    resumo = rel.tabelas["order_items"]
    assert resumo.falhas_conversao == 2
    assert resumo.linhas_aceitas == 2


def test_linha_com_numero_de_campos_errado_e_rejeitada(tmp_path: Path) -> None:
    caminho = _csv(tmp_path, "sellers", "s1,01037,campinas,SP", "s2,13023,campinas", "s3,1,x,SP")
    rel = RelatorioQualidade()
    linhas = [ln for b in ler_blocos(caminho, "sellers", rel) for ln in b]
    assert [ln[0] for ln in linhas] == ["s1", "s3"]
    resumo = rel.tabelas["sellers"]
    assert (resumo.linhas_lidas, resumo.linhas_aceitas, resumo.linhas_rejeitadas) == (3, 2, 1)
    assert resumo.linhas_rejeitadas_numeros == [3]


def test_leitura_em_blocos_respeita_o_tamanho(tmp_path: Path) -> None:
    caminho = _csv(tmp_path, "sellers", *[f"s{i},01037,sp,SP" for i in range(25)])
    rel = RelatorioQualidade()
    tamanhos = [len(b) for b in ler_blocos(caminho, "sellers", rel, tamanho_bloco=10)]
    assert tamanhos == [10, 10, 5]
    assert rel.tabelas["sellers"].linhas_aceitas == 25


def test_bloco_invalido_levanta_erro(tmp_path: Path) -> None:
    caminho = _csv(tmp_path, "sellers")
    with pytest.raises(ValueError, match="tamanho_bloco"):
        next(ler_blocos(caminho, "sellers", RelatorioQualidade(), tamanho_bloco=0))


def test_zero_a_esquerda_e_campo_com_quebra_de_linha(tmp_path: Path) -> None:
    caminho = _csv(
        tmp_path,
        "order_reviews",
        '"r1","o1",4,,"Ótimo\nproduto",2018-01-18 00:00:00,2018-01-18 21:46:59',
        '"r2","o2",x,,,2018-01-18 00:00:00,',
    )
    rel = RelatorioQualidade()
    (bloco,) = list(ler_blocos(caminho, "order_reviews", rel))
    assert bloco[0][3] is None  # título vazio vira NULL
    assert bloco[0][4] == "Ótimo\nproduto"
    assert bloco[1][2] is None  # review_score inválido
    assert rel.falhas[0].coluna == "review_score"
    assert rel.falhas[0].linha_arquivo == 4  # a linha física considera a quebra de linha


def test_cabecalho_em_outra_ordem_e_localizado_pelo_nome(tmp_path: Path) -> None:
    caminho = tmp_path / ARQUIVOS["sellers"]
    caminho.write_text(
        "seller_state,seller_city,seller_zip_code_prefix,seller_id\nSP,campinas,13023,s1\n",
        encoding="utf-8",
        newline="\n",
    )
    (bloco,) = list(ler_blocos(caminho, "sellers", RelatorioQualidade()))
    assert bloco[0] == ("s1", "13023", "campinas", "SP")


def test_carregar_valida_antes_de_ler(tmp_path: Path) -> None:
    _origem_minima(tmp_path)
    (tmp_path / ARQUIVOS["orders"]).unlink()
    with pytest.raises(ErroValidacaoCarga):
        carregar(tmp_path)


def test_carregar_conta_as_oito_tabelas(tmp_path: Path) -> None:
    _origem_minima(tmp_path)
    _csv(tmp_path, "sellers", "s1,01037,campinas,SP", "s2,13023,campinas,SP")
    rel = carregar(tmp_path, tamanho_bloco=1)
    assert set(rel.tabelas) == set(ARQUIVOS)
    assert rel.tabelas["sellers"].linhas_aceitas == 2
    assert rel.tabelas["customers"].linhas_aceitas == 0


def test_comando_imprime_contagens(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _origem_minima(tmp_path)
    _csv(tmp_path, "sellers", "s1,01037,campinas,SP")
    assert main(["--origem", str(tmp_path)]) == 0
    saida = capsys.readouterr().out
    assert "sellers" in saida
    assert "Total de linhas aceitas: 1" in saida


def test_comando_informa_arquivo_ausente(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--origem", str(tmp_path)]) == 1
    erro = capsys.readouterr().err
    assert "olist_customers_dataset.csv: arquivo ausente" in erro
