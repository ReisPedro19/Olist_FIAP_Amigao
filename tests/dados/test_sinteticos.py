"""Dados_Sinteticos (Req 24.9, 27.14, 11.4, 19.15, 13.6, 14.5, 21.3; R-07, R-12)."""

from __future__ import annotations

import copy
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml

from olist.dados.carga_csv import carregar
from olist.dados.pseudonimo import (
    PADRAO,
    ErroChavePseudonimo,
    chave_do_ambiente,
    pseudonimo,
)
from olist.dados.sinteticos import (
    CAMINHO_PADRAO,
    TABELAS_SINTETICAS,
    ErroSinteticos,
    balde,
    canal_do_balde,
    carregar_sinteticos,
    interpretar_config,
    ler_config,
    main,
)
from tests.dados.csv_util import escrever_csv, origem_vazia

CHAVE = b"k" * 32
RAIZ = Path(__file__).resolve().parents[2]
COMPRA = "2018-01-10 12:00:00"


def _bruto() -> dict[str, Any]:
    return yaml.safe_load((RAIZ / CAMINHO_PADRAO).read_text(encoding="utf-8"))  # type: ignore[no-any-return]


@pytest.fixture
def banco(tmp_path: Path) -> Path:
    """Banco com 40 clientes, 40 sellers e 40 pedidos entregues, vindo da Carga_CSV real."""
    pasta = tmp_path / "csv"
    pasta.mkdir()
    o = origem_vazia(pasta)
    escrever_csv(o, "customers", *(f"c{i},u{i},01000,sp,SP" for i in range(40)))
    escrever_csv(o, "sellers", *(f"s{i},01000,sp,SP" for i in range(40)))
    escrever_csv(
        o,
        "orders",
        *(
            f"o{i},c{i},delivered,{COMPRA},,,2018-01-20 00:00:00,2018-01-25 00:00:00"
            for i in range(40)
        ),
    )
    destino = tmp_path / "olist.duckdb"
    carregar(o, banco=destino)
    return destino


def _con(banco: Path) -> duckdb.DuckDBPyConnection:
    return duckdb.connect(str(banco), read_only=True)


def test_yaml_do_repositorio_e_valido() -> None:
    config = ler_config(RAIZ / CAMINHO_PADRAO)
    assert {t for t, _ in config.termos} == {"critico", "proibido", "agressivo"}
    assert sum(p for _, p in config.canais) == 100


def test_grava_todas_as_tabelas_com_origem_sintetico(banco: Path) -> None:
    resumo = carregar_sinteticos(banco, ler_config(RAIZ / CAMINHO_PADRAO), CHAVE)
    assert resumo.data_referencia == date(2018, 1, 10)  # máximo de compra, da qualidade_carga
    con = _con(banco)
    for tabela in TABELAS_SINTETICAS:
        n, distintas = con.execute(
            f"SELECT count(*), count(DISTINCT origem) FROM {tabela} WHERE origem = 'sintetico'"
        ).fetchone()  # type: ignore[misc]
        total = con.execute(f"SELECT count(*) FROM {tabela}").fetchone()[0]  # type: ignore[index]
        assert n == total > 0, tabela
        assert distintas == 1


def test_origem_so_aceita_sintetico(banco: Path) -> None:
    carregar_sinteticos(banco, ler_config(RAIZ / CAMINHO_PADRAO), CHAVE)
    con = duckdb.connect(str(banco))
    with pytest.raises(duckdb.ConstraintException):
        con.execute("INSERT INTO sinteticos_termos VALUES ('critico', 'x', 'dataset')")
    con.close()


def test_tabelas_de_cliente_usam_cliente_pseudo_e_nao_o_id_real(banco: Path) -> None:
    carregar_sinteticos(banco, ler_config(RAIZ / CAMINHO_PADRAO), CHAVE)
    con = _con(banco)
    for tabela in ("sinteticos_optin", "sinteticos_canal"):
        colunas = {r[0] for r in con.execute(f"DESCRIBE {tabela}").fetchall()}
        assert "customer_unique_id" not in colunas
        valores = [r[0] for r in con.execute(f"SELECT cliente_pseudo FROM {tabela}").fetchall()]
        assert len(valores) == 40
        assert all(PADRAO.fullmatch(v) for v in valores)
    esperado = pseudonimo("u7", CHAVE)
    assert con.execute(
        "SELECT cliente_pseudo FROM cliente_pseudonimo WHERE customer_unique_id = 'u7'"
    ).fetchone() == (esperado,)


def test_optin_valida_a_partir_da_data_referencia(banco: Path) -> None:
    carregar_sinteticos(banco, ler_config(RAIZ / CAMINHO_PADRAO), CHAVE)
    con = _con(banco)
    assert con.execute("SELECT DISTINCT validade FROM sinteticos_optin").fetchall() == [
        (date(2019, 1, 10),)
    ]
    com, sem = con.execute(
        "SELECT count(*) FILTER (WHERE opt_in), count(*) FILTER (WHERE NOT opt_in) "
        "FROM sinteticos_optin"
    ).fetchone()  # type: ignore[misc]
    assert com + sem == 40 and com > 0 and sem > 0


def test_percentuais_extremos_do_optin(banco: Path) -> None:
    for pct, esperado in ((0, 0), (100, 40)):
        bruto = _bruto()
        bruto["optin"]["percentual_com_optin"] = pct
        carregar_sinteticos(banco, interpretar_config(bruto), CHAVE)
        con = _con(banco)
        assert con.execute("SELECT count(*) FROM sinteticos_optin WHERE opt_in").fetchone() == (
            esperado,
        )
        con.close()


def test_canal_so_com_canais_do_cliente(banco: Path) -> None:
    carregar_sinteticos(banco, ler_config(RAIZ / CAMINHO_PADRAO), CHAVE)
    con = _con(banco)
    canais = {r[0] for r in con.execute("SELECT canal_preferido FROM sinteticos_canal").fetchall()}
    assert canais <= {"email", "chat", "marketplace"}


def test_canal_do_balde_cobre_os_100_baldes() -> None:
    canais = (("email", 50), ("chat", 30), ("marketplace", 20))
    contagem = {c: 0 for c, _ in canais}
    for b in range(100):
        contagem[canal_do_balde(canais, b)] += 1
    assert contagem == {"email": 50, "chat": 30, "marketplace": 20}


def test_cupom_padrao_e_excecao_por_seller(banco: Path) -> None:
    bruto = _bruto()
    bruto["cupom"]["por_seller"] = {"s3": {"piso": "5.00", "teto": "8.00", "disponiveis": 0}}
    carregar_sinteticos(banco, interpretar_config(bruto), CHAVE)
    con = _con(banco)
    assert con.execute("SELECT count(*) FROM sinteticos_cupom").fetchone() == (40,)
    assert con.execute(
        "SELECT piso, teto, disponiveis FROM sinteticos_cupom WHERE seller_id = 's3'"
    ).fetchone() == (Decimal("5.00"), Decimal("8.00"), 0)
    assert con.execute(
        "SELECT piso, teto, disponiveis FROM sinteticos_cupom WHERE seller_id = 's4'"
    ).fetchone() == (Decimal("10.00"), Decimal("50.00"), 5)


def test_termos_e_templates(banco: Path) -> None:
    carregar_sinteticos(banco, ler_config(RAIZ / CAMINHO_PADRAO), CHAVE)
    con = _con(banco)
    tipos = {r[0] for r in con.execute("SELECT DISTINCT tipo FROM sinteticos_termos").fetchall()}
    assert tipos == {"critico", "proibido", "agressivo"}
    assert con.execute(
        "SELECT canal, variaveis FROM sinteticos_template WHERE id = 'tpl_atraso_email'"
    ).fetchone() == ("email", '["numero_pedido", "data_prevista"]')


def test_mensagens_com_data_referencia_e_pedido_entregue(banco: Path) -> None:
    carregar_sinteticos(banco, ler_config(RAIZ / CAMINHO_PADRAO), CHAVE)
    con = _con(banco)
    linhas = con.execute("SELECT mensagem_id, order_id, data FROM sinteticos_mensagem").fetchall()
    assert len(linhas) == 20  # quantidade do YAML (há 40 pedidos entregues)
    assert {d for _, _, d in linhas} == {date(2018, 1, 10)}
    assert len({m for m, _, _ in linhas}) == 20
    assert con.execute(
        "SELECT count(*) FROM sinteticos_mensagem m JOIN orders o USING (order_id)"
    ).fetchone() == (20,)


def test_assinatura_por_percentual_e_excecao(banco: Path) -> None:
    bruto = _bruto()
    bruto["assinatura"]["percentual_assinantes"] = 0
    bruto["assinatura"]["por_seller"] = {"s1": {"ativo_ate": "2018-06-30"}}
    carregar_sinteticos(banco, interpretar_config(bruto), CHAVE)
    con = _con(banco)
    assert con.execute(
        "SELECT seller_id, plano, ativo_desde, ativo_ate FROM sinteticos_assinatura"
    ).fetchall() == [("s1", "olist_plus", date(2018, 1, 1), date(2018, 6, 30))]


def test_idempotente_mesmo_conteudo(banco: Path) -> None:
    config = ler_config(RAIZ / CAMINHO_PADRAO)
    carregar_sinteticos(banco, config, CHAVE)
    con = _con(banco)
    antes = {
        t: con.execute(f"SELECT * FROM {t} ORDER BY ALL").fetchall() for t in TABELAS_SINTETICAS
    }
    con.close()
    carregar_sinteticos(banco, config, CHAVE)
    con = _con(banco)
    depois = {
        t: con.execute(f"SELECT * FROM {t} ORDER BY ALL").fetchall() for t in TABELAS_SINTETICAS
    }
    assert antes == depois


def test_chave_diferente_muda_o_pseudonimo(banco: Path) -> None:
    assert pseudonimo("u1", CHAVE) != pseudonimo("u1", b"z" * 32)
    assert pseudonimo("u1", CHAVE) == pseudonimo("u1", CHAVE)


def test_data_referencia_explicita_tem_prioridade(banco: Path) -> None:
    carregar_sinteticos(banco, ler_config(RAIZ / CAMINHO_PADRAO), CHAVE, date(2018, 3, 1))
    con = _con(banco)
    assert con.execute("SELECT DISTINCT data FROM sinteticos_mensagem").fetchall() == [
        (date(2018, 3, 1),)
    ]


def test_sem_carga_do_dataset_falha_com_mensagem_clara(tmp_path: Path) -> None:
    with pytest.raises(ErroSinteticos, match="Carga_CSV"):
        carregar_sinteticos(tmp_path / "vazio.duckdb", ler_config(RAIZ / CAMINHO_PADRAO), CHAVE)


def test_falha_no_meio_desfaz_tudo(banco: Path) -> None:
    config = ler_config(RAIZ / CAMINHO_PADRAO)
    carregar_sinteticos(banco, config, CHAVE)
    with pytest.raises(ErroChavePseudonimo):
        carregar_sinteticos(banco, config, b"curta")
    con = _con(banco)
    assert con.execute("SELECT count(*) FROM sinteticos_optin").fetchone() == (40,)


@pytest.mark.parametrize(
    ("mutar", "trecho"),
    [
        (lambda b: b.update(versao_esquema=2), "versao_esquema"),
        (lambda b: b["optin"].update(percentual_com_optin=101), "optin.percentual"),
        (lambda b: b["canal"]["distribuicao"].update(email=10), "somar 100"),
        (lambda b: b["canal"]["distribuicao"].update(sms=0), "canal desconhecido"),
        (lambda b: b["cupom"]["padrao"].update(piso=10), "entre aspas"),
        (lambda b: b["cupom"]["padrao"].update(piso="10.001"), "2 casas"),
        (lambda b: b["termos"].update(outro=[]), "tipo desconhecido"),
        (lambda b: b["templates"][0].update(variaveis=["x"]), "variaveis"),
        (lambda b: b["templates"][0].update(canal="sms"), "canal desconhecido"),
        (lambda b: b["templates"].append(copy.deepcopy(b["templates"][0])), "id repetido"),
        (lambda b: b["mensagem"].update(textos=[]), "ao menos um texto"),
        (lambda b: b["assinatura"].update(ativo_ate="2017-01-01"), "anterior"),
    ],
)
def test_config_invalida_e_rejeitada(mutar: Any, trecho: str) -> None:
    bruto = _bruto()
    mutar(bruto)
    with pytest.raises(ErroSinteticos, match=trecho):
        interpretar_config(bruto)


def test_yaml_ausente_e_invalido(tmp_path: Path) -> None:
    with pytest.raises(ErroSinteticos, match="não foi possível ler"):
        ler_config(tmp_path / "nao_existe.yaml")
    ruim = tmp_path / "ruim.yaml"
    ruim.write_text("a: [", encoding="utf-8")
    with pytest.raises(ErroSinteticos, match="YAML inválido"):
        ler_config(ruim)


def test_balde_e_estavel_e_fica_entre_0_e_99() -> None:
    assert balde("optin", "cp1_x") == balde("optin", "cp1_x")
    assert all(0 <= balde("s", str(i)) < 100 for i in range(500))


def test_chave_do_ambiente(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PSEUDONIMO_CHAVE", raising=False)
    with pytest.raises(ErroChavePseudonimo, match="PSEUDONIMO_CHAVE"):
        chave_do_ambiente()
    monkeypatch.setenv("PSEUDONIMO_CHAVE", "a" * 64)
    assert chave_do_ambiente() == b"a" * 64


def test_cli(
    banco: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("PSEUDONIMO_CHAVE", "b" * 64)
    assert main(["--banco", str(banco), "--config", str(RAIZ / CAMINHO_PADRAO)]) == 0
    saida = capsys.readouterr().out
    assert "sinteticos_optin: 40" in saida and "origem = 'sintetico'" in saida
    monkeypatch.delenv("PSEUDONIMO_CHAVE")
    assert main(["--banco", str(banco)]) == 1
