"""Reativação ligada na aplicação, sobre a Carga e o Estado DuckDB reais (tarefa 20.4; ADR-008;
Req 43.9, 43.11, 22.11; R-16, B4 do Grupo_Controle).

O banco vem da Carga_CSV com CSVs mínimos e dos Dados_Sinteticos (100% com Opt_In e 100% de
assinantes, para o cenário ser conhecido). Confere a consulta ``reativacao_carteira`` (dono do
cliente), a marca do Estado, a leitura por ``card_id`` e ``app_do_ambiente`` de ponta a ponta:
fila, resumo e mensagem pelo HTTP, com o Grupo_Controle gravado no Estado e a recusa do sal igual
à ``PSEUDONIMO_CHAVE`` na subida. Sem rede, sem credenciais reais e sem data atual.
"""

from __future__ import annotations

import dataclasses
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest

from olist.agentes.reativacao.grupo_controle import ErroGrupoControle
from olist.composicao import app_do_ambiente
from olist.dados.carga_csv import carregar
from olist.dados.estado import ArmazemReativacaoMensagem, marca_da_reativacao, preparar_estado
from olist.dados.repositorio import RepositorioDuckDB
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from tests.api.cliente_asgi import ClienteAsgi
from tests.api.contratos import erros_de_esquema
from tests.dados.csv_util import escrever_csv, origem_vazia
from tests.dados.estado_util import inserir_mensagem

RAIZ = Path(__file__).resolve().parents[2]
REF = date(2018, 8, 20)
CHAVE = b"k" * 32
SAL = "s" * 40
SELLER_A = "a" * 32
SELLER_B = "b" * 32
CATEGORIA = "cama_mesa_banho"

#: (cliente, pedido, momento, [(seller, preço)]). Os clientes ``r*`` compram duas vezes e criam a
#: Janela_Tipica de cama_mesa_banho; ``u*`` são de primeira compra.
PEDIDOS: tuple[tuple[str, str, str, tuple[tuple[str, str], ...]], ...] = (
    ("u1", "o_u1", "2018-07-30 10:00:00", ((SELLER_A, "40.00"),)),
    ("u2", "o_u2", "2018-07-30 10:00:00", ((SELLER_A, "30.00"), (SELLER_B, "50.00"))),
    ("u3", "o_u3", "2018-07-25 10:00:00", ((SELLER_A, "50.00"), (SELLER_B, "50.00"))),
    ("u4", "o_u4", "2018-08-21 10:00:00", ((SELLER_A, "40.00"),)),  # depois da Data_Referencia
    *(
        (f"r{n}", f"o_r{n}_1", f"2018-0{n + 1}-01 10:00:00", ((SELLER_B, "20.00"),))
        for n in range(1, 5)
    ),
    *(
        (f"r{n}", f"o_r{n}_2", f"2018-0{n + 1}-{10 + 10 * n:02d} 10:00:00", ((SELLER_B, "20.00"),))
        for n in range(1, 5)
    ),
)
# Mais 40 clientes de primeira compra do seller A, para o Grupo_Controle ter controle e tratamento.
PEDIDOS = PEDIDOS + tuple(
    (f"v{n}", f"o_v{n}", "2018-07-20 10:00:00", ((SELLER_A, "25.00"),)) for n in range(40)
)


def _montar(pasta: Path) -> Path:
    (pasta / "csv").mkdir(parents=True)
    o = origem_vazia(pasta / "csv")
    escrever_csv(o, "customers", *(f"c_{p[1]},{p[0]},01000,cidade,SP" for p in PEDIDOS))
    escrever_csv(o, "sellers", f"{SELLER_A},01000,sp,SP", f"{SELLER_B},01000,sp,SP")
    escrever_csv(o, "products", f"p1,{CATEGORIA},10,20,1,100,10,10,10")
    escrever_csv(o, "orders", *(f"{p[1]},c_{p[1]},delivered,{p[2]},,,," for p in PEDIDOS))
    escrever_csv(
        o,
        "order_items",
        *(
            f"{p[1]},{n},p1,{seller},2018-08-05 00:00:00,{preco},1.00"
            for p in PEDIDOS
            for n, (seller, preco) in enumerate(p[3], start=1)
        ),
    )
    banco = pasta / "carga.duckdb"
    carregar(o, banco=banco)
    config = dataclasses.replace(
        ler_config(RAIZ / "config" / "sinteticos.yaml"),
        percentual_optin=100,
        percentual_assinantes=100,
    )
    carregar_sinteticos(banco, config, CHAVE, REF)
    return banco


@pytest.fixture(scope="module")
def banco(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _montar(tmp_path_factory.mktemp("reativacao_api"))


def _pseudos(banco: Path) -> dict[str, str]:
    """``cliente`` do CSV -> ``cliente_pseudo``, pela visão (o pedido identifica o cliente)."""
    con = duckdb.connect(str(banco), read_only=True)
    try:
        linhas = con.execute("SELECT order_id, cliente_pseudo FROM v_reativacao_pedido").fetchall()
    finally:
        con.close()
    por_pedido = dict(linhas)
    return {p[0]: str(por_pedido[p[1]]) for p in PEDIDOS}


def _carteira(banco: Path, seller: str, ref: date = REF) -> set[str]:
    with RepositorioDuckDB("reativacao", banco) as fonte:
        linhas = fonte.consultar(
            "reativacao_carteira", {"data_referencia": ref, "seller_id": seller}
        )
    return {str(linha["cliente_pseudo"]) for linha in linhas}


def test_carteira_e_do_seller_de_maior_gasto_com_desempate_pelo_menor_id(banco: Path) -> None:
    """RAPI-P2: u2 gastou mais com B; u3 empatou e fica com A (menor ``seller_id``); u4 comprou
    depois da Data_Referencia e não entra; cada cliente tem um dono só."""
    p = _pseudos(banco)
    carteira_a, carteira_b = _carteira(banco, SELLER_A), _carteira(banco, SELLER_B)
    assert {p["u1"], p["u3"]} <= carteira_a and p["u2"] not in carteira_a
    assert p["u2"] in carteira_b and {p[f"r{n}"] for n in range(1, 5)} <= carteira_b
    assert p["u4"] not in carteira_a | carteira_b
    assert carteira_a.isdisjoint(carteira_b)
    assert _carteira(banco, SELLER_A, date(2018, 7, 1)) == set()  # nada antes das compras
    assert _carteira(banco, "seller-que-nao-existe") == set()


def test_marca_do_estado_e_leitura_por_card() -> None:
    con = duckdb.connect(":memory:")
    preparar_estado(con, None, "demo")
    antes = marca_da_reativacao(con)
    inserir_mensagem(con, "card-1", "cp1_" + "1" * 32, REF, estado="sugerida", texto_aprovado=None)
    depois = marca_da_reativacao(con)
    assert antes != depois
    linhas = ArmazemReativacaoMensagem(con).por_card(["card-1", "card-2"])
    assert set(linhas) == {"card-1"} and linhas["card-1"]["estado"] == "sugerida"
    assert ArmazemReativacaoMensagem(con).por_card([]) == {}
    con.execute("UPDATE estado.reativacao_mensagem SET estado = 'rejeitada'")
    assert marca_da_reativacao(con) != depois
    con.close()


@pytest.fixture
def ambiente(banco: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OLIST_BANCO", str(banco))
    monkeypatch.setenv("OLIST_ESTADO_DIR", str(tmp_path / "estado"))
    monkeypatch.setenv("OLIST_AMBIENTE", "demo")
    monkeypatch.setenv("OLIST_AUTH_MODO", "simulado")
    monkeypatch.setenv("REATIVACAO_SALT", SAL)
    monkeypatch.setenv("PSEUDONIMO_CHAVE", "p" * 40)
    return tmp_path


def _get(cliente: ClienteAsgi, caminho: str, seller: str = SELLER_A) -> Any:
    resposta = cliente.get(caminho, cabecalhos={"X-Demo-Usuario": f"seller:{seller}"})
    assert resposta.status == 200, resposta.corpo
    return resposta.json()


def test_app_do_ambiente_liga_a_api_da_reativacao(ambiente: Path, banco: Path) -> None:
    """Ponta a ponta: a fila sai do SQL real, o controle fica no Estado e fora da fila, o resumo
    fecha a conta e a mensagem vira Card do Esquema_Card no ``RepositorioCards``."""
    app = app_do_ambiente([SELLER_A, SELLER_B])
    cliente = ClienteAsgi(app)
    fila = _get(cliente, "/v1/reativacao/fila?limite=100")
    resumo = _get(cliente, "/v1/reativacao/resumo")
    # A Data_Referencia é a da carga (o maior ``order_purchase_timestamp``, 2018-08-21), nunca a
    # data atual: u4 entra na carteira nessa data.
    assert resumo["data_referencia"] == fila["data_referencia"] == "2018-08-21"
    carteira = _carteira(banco, SELLER_A, date(2018, 8, 21))
    assert _pseudos(banco)["u4"] in carteira
    assert resumo["assinante"] is True
    assert resumo["elegiveis"] + resumo["excluidos"] + resumo["controle"] == len(carteira)
    assert resumo["controle"] > 0 and fila["total"] == resumo["elegiveis"] > 0
    con = app.state.servico_reativacao.ler_mensagens.args[0]
    grupos = dict(
        con.execute("SELECT cliente_pseudo, grupo FROM estado.grupo_reativacao").fetchall()
    )
    no_controle = {p for p, g in grupos.items() if g == "controle"}
    assert no_controle and no_controle.isdisjoint(i["cliente_pseudo"] for i in fila["itens"])
    chaves = [
        (i["abertura_janela"], -i["score_propensao"], i["cliente_pseudo"]) for i in fila["itens"]
    ]
    assert chaves == sorted(chaves)
    primeiro = fila["itens"][0]["cliente_pseudo"]
    card = _get(cliente, f"/v1/reativacao/mensagens/{primeiro}")
    assert erros_de_esquema("esquema_card/card.json", card) == []
    assert card["seller_id"] == SELLER_A and card["estado"] in ("sugerida", "indisponivel")
    controle = sorted(no_controle)[0]
    negado = cliente.get(
        f"/v1/reativacao/mensagens/{controle}", cabecalhos={"X-Demo-Usuario": f"seller:{SELLER_A}"}
    )
    assert negado.status == 404
    eventos = {e.evento for e in app.state.log.consultar()}
    assert {
        "grupo_controle",
        "reativacao_fila_calculada",
        "reativacao_mensagem_preparada",
    } <= eventos


def test_app_do_ambiente_recusa_o_sal_igual_a_chave_dos_pseudonimos(
    ambiente: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B4 do Grupo_Controle: com ``REATIVACAO_SALT`` igual à ``PSEUDONIMO_CHAVE``, a subida falha
    e a mensagem cita só os nomes, nunca o valor."""
    monkeypatch.setenv("PSEUDONIMO_CHAVE", SAL)
    with pytest.raises(ErroGrupoControle) as erro:
        app_do_ambiente([SELLER_A])
    assert "PSEUDONIMO_CHAVE" in str(erro.value) and SAL not in str(erro.value)


def test_app_do_ambiente_recusa_o_sal_que_e_a_chave_da_carga(
    ambiente: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """M1 e RAPI-P15: o sal igual à chave que pseudonimizou a carga é recusado na subida mesmo
    com outra ``PSEUDONIMO_CHAVE`` no ambiente, pelo ``chave_id`` da carga."""
    monkeypatch.setenv("REATIVACAO_SALT", CHAVE.decode("utf-8"))
    with pytest.raises(ErroGrupoControle) as erro:
        app_do_ambiente([SELLER_A])
    assert "PSEUDONIMO_CHAVE" in str(erro.value) and CHAVE.decode("utf-8") not in str(erro.value)
