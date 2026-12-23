"""Mercado: portão de assinatura (R-12) e S1 Atualidade (tarefa 18.1; Req 16.1, 16.9, 42.5).

Exemplos sobre um banco da Carga_CSV com CSVs mínimos (as visões reais do Mercado e a tabela
``sinteticos_assinatura``) e um teste de propriedade da precedência dos motivos. A Data_Referencia
é argumento: nada lê a data atual. Sem rede, sem credenciais.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from olist.agentes.mercado import s1_atualidade as s1
from olist.dados.carga_csv import carregar
from olist.dados.repositorio import CONSULTAS_POR_AGENTE, ErroAcessoVisao, RepositorioDuckDB
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from olist.dados.visoes import VISOES_POR_AGENTE
from tests.dados.csv_util import escrever_csv, origem_vazia

RAIZ = Path(__file__).resolve().parents[2]
COMUM = json.loads((RAIZ / "contratos/comum.json").read_text("utf-8"))
ESQUEMA = json.loads((RAIZ / "contratos/subagentes/mercado_s1_atualidade.json").read_text("utf-8"))
REGISTRO: Registry[Any] = Registry().with_resource(COMUM["$id"], Resource.from_contents(COMUM))
VALIDADOR = Draft202012Validator(ESQUEMA, registry=REGISTRO)

REF = date(2018, 8, 20)
CARGA = "carga-2018-08-20"
MINIMA = 3
PARAMETROS = s1.ParametrosAtualidade(MINIMA)
CHAVE = b"k" * 32


def _validar(saida: Mapping[str, Any]) -> None:
    erros = sorted(VALIDADOR.iter_errors(saida), key=str)
    assert not erros, [e.message for e in erros]


def _pedido(n: int, status: str = "delivered", compra: str = "2018-08-01 10:00:00") -> str:
    return f"o{n},c{n},{status},{compra},,,2018-08-10 00:00:00,2018-08-15 00:00:00"


def _banco(tmp_path: Path, pedidos: Sequence[str], itens: Sequence[str]) -> Path:
    o = origem_vazia(tmp_path)
    escrever_csv(
        o,
        "customers",
        *(f"c{n},u{n},01000,cidade,{'SP' if n < 100 else 'RJ'}" for n in range(1, 130)),
    )
    escrever_csv(o, "sellers", "s1,01000,sp,SP", "s2,01000,sp,SP", "s3,01000,sp,SP")
    escrever_csv(o, "products", "p1,beleza_saude,10,20,1,100,10,10,10")
    escrever_csv(o, "orders", *pedidos)
    escrever_csv(o, "order_items", *itens)
    destino = tmp_path / "o.duckdb"
    carregar(o, banco=destino)
    carregar_sinteticos(destino, ler_config(RAIZ / "config" / "sinteticos.yaml"), CHAVE, REF)
    return destino


def _itens(*numeros: int) -> list[str]:
    return [f"o{n},1,p1,s1,2018-08-05 00:00:00,10.00,1.00" for n in numeros]


def _assinaturas(banco: Path, *linhas: tuple[str, str, str, str | None]) -> None:
    con = duckdb.connect(str(banco))
    try:
        con.execute("DELETE FROM sinteticos_assinatura")
        for linha in linhas:
            con.execute(
                "INSERT INTO sinteticos_assinatura VALUES (?, ?, ?, ?, 'sintetico')", list(linha)
            )
    finally:
        con.close()


def _atualidade(banco: Path, **kw: Any) -> dict[str, Any]:
    argumentos: dict[str, Any] = {
        "data_referencia": REF,
        "ultima_carga_id": CARGA,
        "parametros": PARAMETROS,
    }
    argumentos.update(kw)
    with RepositorioDuckDB("mercado", banco) as fonte:
        saida = s1.atualidade(fonte, **argumentos).como_dict()
    _validar(saida)
    return saida


@pytest.fixture
def banco_com_amostra(tmp_path: Path) -> Path:
    """Um par (beleza_saude, SP) com exatamente ``MINIMA`` pedidos delivered na janela."""
    numeros = range(1, MINIMA + 1)
    return _banco(tmp_path, [_pedido(n) for n in numeros], _itens(*numeros))


# ------------------------------------------------------------------ S1: caminho feliz e limites


def test_apto_quando_um_par_atinge_a_amostra_minima(banco_com_amostra: Path) -> None:
    """Req 16.1: com data, carga e um par no piso, o S1 libera a análise."""
    assert _atualidade(banco_com_amostra) == {
        "apto": True,
        "data_referencia": "2018-08-20",
        "ultima_carga_id": CARGA,
        "candidatos_com_amostra": 1,
        "motivo": None,
    }


def test_um_pedido_a_menos_que_o_piso_e_amostra_insuficiente(tmp_path: Path) -> None:
    """Req 16.9: n abaixo da amostra mínima não é candidato (n = mínimo - 1)."""
    numeros = range(1, MINIMA)
    banco = _banco(tmp_path, [_pedido(n) for n in numeros], _itens(*numeros))
    assert _atualidade(banco) == {
        "apto": False,
        "data_referencia": "2018-08-20",
        "ultima_carga_id": CARGA,
        "candidatos_com_amostra": 0,
        "motivo": "amostra_insuficiente",
    }


def test_amostra_minima_vem_do_parametro(banco_com_amostra: Path) -> None:
    """Req 48.2: subir o piso na configuração muda o resultado, sem mudar o código."""
    saida = _atualidade(banco_com_amostra, parametros=s1.ParametrosAtualidade(MINIMA + 1))
    assert saida["motivo"] == "amostra_insuficiente"


def test_pedido_com_varias_linhas_conta_uma_vez(tmp_path: Path) -> None:
    """O n do par conta pedidos distintos, não linhas de item."""
    itens = [*_itens(1, 2), "o1,2,p1,s2,2018-08-05 00:00:00,10.00,1.00", *_itens(1)]
    banco = _banco(tmp_path, [_pedido(1), _pedido(2)], itens)
    assert _atualidade(banco, parametros=s1.ParametrosAtualidade(3))["apto"] is False


def test_so_conta_delivered_dentro_da_janela_de_90_dias(tmp_path: Path) -> None:
    """Cancelado, futuro e anterior à janela ficam fora. O dia da Data_Referencia entra."""
    pedidos = [
        _pedido(1),
        _pedido(2, compra="2018-08-20 23:59:59"),  # último dia: entra
        _pedido(3, compra="2018-05-22 00:00:00"),  # ref - 90 dias: entra
        _pedido(4, compra="2018-05-21 23:59:59"),  # antes da janela
        _pedido(5, compra="2018-08-21 00:00:00"),  # depois da Data_Referencia
        _pedido(6, status="canceled"),
    ]
    banco = _banco(tmp_path, pedidos, _itens(1, 2, 3, 4, 5, 6))
    assert _atualidade(banco)["apto"] is True
    assert _atualidade(banco, parametros=s1.ParametrosAtualidade(4))["apto"] is False


def test_conta_pares_por_categoria_e_uf(tmp_path: Path) -> None:
    """Dois pares (mesma categoria, UF SP e RJ) no piso dão candidatos_com_amostra = 2."""
    pedidos = [_pedido(n) for n in (1, 2, 3, 100, 101, 102)]
    banco = _banco(tmp_path, pedidos, _itens(1, 2, 3, 100, 101, 102))
    assert _atualidade(banco)["candidatos_com_amostra"] == 2


def test_resultado_nao_depende_da_data_atual(banco_com_amostra: Path) -> None:
    """Req 26.9: mesma entrada, mesma saída, e a data vem do argumento."""
    primeira = _atualidade(banco_com_amostra)
    assert primeira == _atualidade(banco_com_amostra)
    assert _atualidade(banco_com_amostra, data_referencia=date(2019, 8, 20))["motivo"] == (
        "amostra_insuficiente"
    )


# ------------------------------------------------------------------ S1: motivos e precedência


def test_sem_data_referencia_vem_antes_de_sem_carga(banco_com_amostra: Path) -> None:
    """Req 42.5: sem data e sem carga, vale ``sem_data_referencia``."""
    saida = _atualidade(banco_com_amostra, data_referencia=None, ultima_carga_id=None)
    assert saida == {
        "apto": False,
        "data_referencia": None,
        "ultima_carga_id": None,
        "candidatos_com_amostra": 0,
        "motivo": "sem_data_referencia",
    }


def test_sem_carga_vem_antes_de_amostra_insuficiente(tmp_path: Path) -> None:
    """Req 42.5: mesmo sem nenhum par, a falta de carga é o motivo."""
    banco = _banco(tmp_path, [], [])
    assert _atualidade(banco, ultima_carga_id=None)["motivo"] == "sem_carga"
    assert _atualidade(banco, ultima_carga_id="   ")["motivo"] == "sem_carga"
    assert _atualidade(banco)["motivo"] == "amostra_insuficiente"


def test_sem_data_referencia_nao_roda_o_sql(banco_com_amostra: Path) -> None:
    """Sem data não há janela: o S1 nem consulta."""

    class FonteQueFalha:
        def consultar(self, nome: str, parametros: Mapping[str, object]) -> list[dict[str, Any]]:
            raise AssertionError("não deveria consultar")

    for kw in ({"data_referencia": None}, {"ultima_carga_id": None}):
        argumentos: dict[str, Any] = {
            "data_referencia": REF,
            "ultima_carga_id": CARGA,
            "parametros": PARAMETROS,
            **kw,
        }
        saida = s1.atualidade(FonteQueFalha(), **argumentos)  # type: ignore[arg-type]
        assert saida.apto is False


# --------------------------------------------------------- precedência como propriedade (Req 42.5)


class _FonteFalsa:
    """FonteConsulta mínima: devolve ``pares`` e conta as chamadas."""

    def __init__(self, pares: int) -> None:
        self.pares = pares
        self.chamadas: list[Mapping[str, object]] = []

    def consultar(self, nome: str, parametros: Mapping[str, object]) -> list[dict[str, Any]]:
        assert nome == s1.CONSULTA
        self.chamadas.append(parametros)
        return [{"candidatos_com_amostra": self.pares}]


# Feature: olist-ai-agents-marketplace, Req 42.5 e 16.9: precedência sem_data_referencia,
# sem_carga e amostra_insuficiente (tarefa 18.1, sem número de Property atribuído).
@settings(max_examples=200)
@given(
    data=st.one_of(st.none(), st.dates(min_value=date(2000, 1, 1), max_value=date(2100, 1, 1))),
    carga=st.one_of(st.none(), st.just(""), st.just("  "), st.text(min_size=1, max_size=12)),
    pares=st.integers(min_value=0, max_value=500),
    minima=st.integers(min_value=1, max_value=100),
)
def test_precedencia_dos_motivos(
    data: date | None, carga: str | None, pares: int, minima: int
) -> None:
    fonte = _FonteFalsa(pares)
    saida = s1.atualidade(
        fonte,  # type: ignore[arg-type]
        data_referencia=data,
        ultima_carga_id=carga,
        parametros=s1.ParametrosAtualidade(minima),
    ).como_dict()
    _validar(saida)
    tem_carga = carga is not None and carga.strip() != ""
    if data is None:
        esperado = "sem_data_referencia"
    elif not tem_carga:
        esperado = "sem_carga"
    else:
        esperado = "amostra_insuficiente" if pares < 1 else None
    assert saida["motivo"] == esperado
    assert saida["apto"] is (esperado is None)
    assert saida["candidatos_com_amostra"] == (pares if esperado is None else 0)
    assert len(fonte.chamadas) == (1 if data is not None and tem_carga else 0)
    for chamada in fonte.chamadas:
        assert chamada["amostra_minima"] == minima
        assert chamada["data_referencia"] == data


def test_parametros_invalidos_sao_recusados() -> None:
    for invalido in (0, -1, True):
        with pytest.raises(ValueError, match="amostra_minima"):
            s1.ParametrosAtualidade(invalido)
    with pytest.raises(s1.ErroAtualidade):
        s1.ParametrosAtualidade.de_valores({"limites": {}})
    assert (
        s1.ParametrosAtualidade.de_valores({"limites": {"amostra_minima": 30}}).amostra_minima == 30
    )


# ------------------------------------------------------------------------ portão de assinatura


def test_portao_assinante_vigente(banco_com_amostra: Path) -> None:
    """R-12: seller com assinatura vigente na Data_Referencia passa."""
    _assinaturas(banco_com_amostra, ("s1", "olist_plus", "2018-01-01", None))
    with RepositorioDuckDB("mercado", banco_com_amostra) as fonte:
        res = s1.verificar_assinatura(fonte, "s1", REF)
    assert res.como_dict() == {"seller_id": "s1", "assinante": True, "plano": "olist_plus"}


def test_portao_nao_assinante_e_vigencia(banco_com_amostra: Path) -> None:
    """R-12: sem linha, encerrada antes ou iniciada depois da Data_Referencia não passa."""
    _assinaturas(
        banco_com_amostra,
        ("s1", "olist_plus", "2018-01-01", "2018-08-19"),  # encerrou na véspera
        ("s2", "olist_plus", "2018-08-21", None),  # começa no dia seguinte
        ("s3", "olist_plus", "2018-08-20", "2018-08-20"),  # só no próprio dia: vale
    )
    with RepositorioDuckDB("mercado", banco_com_amostra) as fonte:
        assert s1.verificar_assinatura(fonte, "s1", REF).assinante is False
        assert s1.verificar_assinatura(fonte, "s2", REF).assinante is False
        assert s1.verificar_assinatura(fonte, "s3", REF).assinante is True
        assert s1.verificar_assinatura(fonte, "inexistente", REF).assinante is False


def test_portao_sem_data_referencia_so_exige_a_linha(banco_com_amostra: Path) -> None:
    _assinaturas(banco_com_amostra, ("s1", "olist_plus", "2018-01-01", None))
    with RepositorioDuckDB("mercado", banco_com_amostra) as fonte:
        assert s1.verificar_assinatura(fonte, "s1", None).assinante is True
        assert s1.verificar_assinatura(fonte, "s2", None).assinante is False


def test_portao_usa_a_configuracao_sintetica_padrao(banco_com_amostra: Path) -> None:
    """Sem sobrescrever a tabela, o portão segue o ``config/sinteticos.yaml``."""
    with RepositorioDuckDB("mercado", banco_com_amostra) as fonte:
        linhas = fonte.ler(s1.VISAO_ASSINATURA)
        esperados = {r["seller_id"] for r in linhas}
        for seller in ("s1", "s2", "s3"):
            res = s1.verificar_assinatura(fonte, seller, REF)
            assert res.assinante is (seller in esperados)


def test_portao_recusa_seller_vazio(banco_com_amostra: Path) -> None:
    with RepositorioDuckDB("mercado", banco_com_amostra) as fonte, pytest.raises(ValueError):
        s1.verificar_assinatura(fonte, "", REF)


def test_valor_malicioso_vai_como_parametro(banco_com_amostra: Path) -> None:
    """O seller_id é parâmetro da consulta, nunca texto do SQL."""
    with RepositorioDuckDB("mercado", banco_com_amostra) as fonte:
        res = s1.verificar_assinatura(fonte, "x' OR '1'='1", REF)
    assert res.assinante is False


# ------------------------------------------------------------------- visão e acesso do agente


def test_visao_de_assinatura_pertence_so_ao_mercado(banco_com_amostra: Path) -> None:
    """Req 21.5: a visão está na lista do Mercado, sem coluna de cliente, e os outros não a leem."""
    assert "v_mercado_assinatura" in VISOES_POR_AGENTE["mercado"]
    with RepositorioDuckDB("mercado", banco_com_amostra) as fonte:
        assert fonte.colunas("v_mercado_assinatura") == (
            "seller_id",
            "plano",
            "ativo_desde",
            "ativo_ate",
        )
    for outro in ("amigao", "reviews_alertas", "reativacao"):
        with RepositorioDuckDB(outro, banco_com_amostra) as fonte, pytest.raises(ErroAcessoVisao):
            fonte.ler("v_mercado_assinatura")


def test_consulta_de_atualidade_e_so_do_mercado(banco_com_amostra: Path) -> None:
    assert CONSULTAS_POR_AGENTE["mercado"][s1.CONSULTA] == "mercado_atualidade.sql"
    with RepositorioDuckDB("amigao", banco_com_amostra) as fonte, pytest.raises(ErroAcessoVisao):
        fonte.consultar(s1.CONSULTA, {})


def test_sql_de_atualidade_le_so_visoes_do_mercado() -> None:
    sql = (RAIZ / "src/olist/dados/sql" / "mercado_atualidade.sql").read_text("utf-8")
    assert "v_mercado_demanda" in sql
    for proibido in ("now()", "current_date", "current_timestamp", "FROM orders", "FROM order_"):
        assert proibido not in sql.lower().replace("from order_items", "")
