"""Data_Referencia por parâmetro, com padrão no máximo de compra (Req 27.9, 10.7, 26.9)."""

from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

import olist.dados
from olist.dados.carga_csv import carregar, formatar_relatorio, main
from olist.dados.data_referencia import (
    DataReferencia,
    ErroDataReferencia,
    MaximaCompra,
    parse_data_referencia,
    resolver_data_referencia,
)
from olist.dados.tipos import COLUNAS_TIPADAS, Valor
from tests.dados.csv_util import escrever_csv, origem_vazia

MAXIMA = datetime(2018, 10, 17, 17, 30, 18)


# --- regra do Req 27.9 --------------------------------------------------------------------


def test_sem_parametro_vale_o_dia_da_maior_compra() -> None:
    dr = resolver_data_referencia(None, MAXIMA)
    assert dr == DataReferencia(date(2018, 10, 17), "padrao")
    assert str(dr) == "2018-10-17"


def test_parametro_prevalece_sobre_o_padrao() -> None:
    dr = resolver_data_referencia(date(2018, 8, 29), MAXIMA)
    assert dr == DataReferencia(date(2018, 8, 29), "parametro")


def test_parametro_em_texto_e_aceito() -> None:
    assert resolver_data_referencia("2018-08-29", MAXIMA) == DataReferencia(
        date(2018, 8, 29), "parametro"
    )


def test_parametro_datetime_vira_o_dia() -> None:
    dr = resolver_data_referencia(datetime(2018, 8, 29, 23, 59), None)
    assert dr == DataReferencia(date(2018, 8, 29), "parametro")


def test_sem_parametro_e_sem_pedidos_devolve_none() -> None:
    assert resolver_data_referencia(None, None) is None


@given(
    st.datetimes(min_value=datetime(2016, 1, 1), max_value=datetime(2019, 12, 31)),
    st.one_of(st.none(), st.dates(min_value=date(2016, 1, 1), max_value=date(2019, 12, 31))),
)
def test_resolucao_depende_so_dos_argumentos(maxima: datetime, parametro: date | None) -> None:
    dr = resolver_data_referencia(parametro, maxima)
    assert dr is not None
    assert dr.valor == (parametro or maxima.date())
    assert dr == resolver_data_referencia(parametro, maxima)


# --- leitura do parâmetro -----------------------------------------------------------------


def test_parse_aceita_iso_com_espacos() -> None:
    assert parse_data_referencia(" 2018-08-29 ") == date(2018, 8, 29)


@pytest.mark.parametrize(
    "texto", ["", "29/08/2018", "2018-8-29", "2018-02-30", "2018-13-01", "ontem", "2018-08-29T00"]
)
def test_parse_rejeita_formato_e_datas_invalidas(texto: str) -> None:
    with pytest.raises(ErroDataReferencia, match="AAAA-MM-DD"):
        parse_data_referencia(texto)


# --- máximo de order_purchase_timestamp ---------------------------------------------------


def _pedido(compra: Valor) -> tuple[Valor, ...]:
    valores = {nome: None for nome, _ in COLUNAS_TIPADAS["orders"]}
    valores["order_id"] = "o"
    valores["order_purchase_timestamp"] = compra
    return tuple(valores.values())


def test_maxima_compra_ignora_nulos_e_junta_blocos() -> None:
    m = MaximaCompra()
    assert m.valor is None
    m.observar([_pedido(None), _pedido(datetime(2017, 1, 1))])
    m.observar([_pedido(MAXIMA), _pedido(datetime(2018, 1, 1))])
    m.observar([])
    assert m.valor == MAXIMA


# --- integração com a carga ---------------------------------------------------------------


def _origem_com_pedidos(tmp_path: Path) -> Path:
    origem = origem_vazia(tmp_path)
    escrever_csv(
        origem,
        "orders",
        "o1,c1,delivered,2017-03-01 10:00:00,,,,2017-04-01 00:00:00",
        "o2,c1,delivered,2018-10-17 17:30:18,,,,2018-11-01 00:00:00",
        "o3,c1,delivered,2018-08-01 08:00:00,,,,2018-09-01 00:00:00",
    )
    return origem


def test_carregar_usa_o_maximo_de_compra_como_padrao(tmp_path: Path) -> None:
    r = carregar(_origem_com_pedidos(tmp_path))
    assert r.data_referencia == DataReferencia(date(2018, 10, 17), "padrao")


def test_carregar_usa_o_parametro(tmp_path: Path) -> None:
    r = carregar(_origem_com_pedidos(tmp_path), data_referencia="2018-08-29")
    assert r.data_referencia == DataReferencia(date(2018, 8, 29), "parametro")


def test_carregar_sem_pedidos_e_sem_parametro_deixa_em_branco(tmp_path: Path) -> None:
    r = carregar(origem_vazia(tmp_path))
    assert r.data_referencia is None
    assert "Data_Referencia: não definida" in formatar_relatorio(r)


def test_parametro_invalido_interrompe_antes_de_ler(tmp_path: Path) -> None:
    with pytest.raises(ErroDataReferencia):
        carregar(tmp_path, data_referencia="29/08/2018")  # a pasta nem precisa ter os CSVs


def test_texto_do_relatorio_mostra_a_origem(tmp_path: Path) -> None:
    origem = _origem_com_pedidos(tmp_path)
    assert "Data_Referencia: 2018-10-17 (máximo de order_purchase_timestamp)" in (
        formatar_relatorio(carregar(origem))
    )
    assert "Data_Referencia: 2018-08-29 (parâmetro)" in formatar_relatorio(
        carregar(origem, data_referencia=date(2018, 8, 29))
    )


def test_cli_aceita_e_valida_a_data_referencia(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    origem = _origem_com_pedidos(tmp_path)
    assert main(["--origem", str(origem), "--data-referencia", "2018-08-29"]) == 0
    assert "Data_Referencia: 2018-08-29 (parâmetro)" in capsys.readouterr().out
    assert main(["--origem", str(origem), "--data-referencia", "hoje"]) == 1
    assert "AAAA-MM-DD" in capsys.readouterr().err


# --- nenhum cálculo usa a data atual (Req 26.9) -------------------------------------------

_PROIBIDO = re.compile(
    r"\b(now|today|utcnow|localtime|gmtime|monotonic|perf_counter)\s*\(|"
    r"\bcurrent_(date|timestamp|time)\b|\bget_current_time\b",
    re.IGNORECASE,
)


def test_camada_de_dados_nao_le_o_relogio_do_sistema() -> None:
    pasta = Path(olist.dados.__file__).parent
    achados = []
    for arquivo in sorted(pasta.rglob("*")):
        if arquivo.suffix not in {".py", ".sql"}:
            continue
        for n, linha in enumerate(arquivo.read_text(encoding="utf-8").splitlines(), 1):
            if _PROIBIDO.search(linha):
                achados.append(f"{arquivo.name}:{n}: {linha.strip()}")
    assert not achados, "\n".join(achados)
