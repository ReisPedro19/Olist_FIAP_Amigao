"""Reativação S1 Elegibilidade (tarefa 19.1; Req 18.1 a 18.8, 18.13, 20.5, 20.14, 21.3, 21.4).

Exemplos sobre um banco da Carga_CSV com CSVs mínimos (visões reais da Reativação e
``v_politica_contato`` com o Estado em arquivo temporário), um exemplo por motivo e pela
precedência, e testes de propriedade da precedência (Property 24) e da categoria principal. A
Data_Referencia é argumento: nada lê a data atual nem o relógio. Sem rede, sem credenciais.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from olist.agentes.reativacao import s1_elegibilidade as s1
from olist.dados.carga_csv import carregar
from olist.dados.estado import (
    ArmazemCasoReview,
    LinhaCasoReview,
    conectar,
    criar_politica_contato,
)
from olist.dados.politica_contato import registrar_opt_out
from olist.dados.pseudonimo import chave_id, pseudonimo
from olist.dados.repositorio import CONSULTAS_POR_AGENTE, ErroAcessoVisao, RepositorioDuckDB
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from olist.dados.visoes import ler_sql
from tests.dados.csv_util import escrever_csv, origem_vazia

RAIZ = Path(__file__).resolve().parents[2]
COMUM = json.loads((RAIZ / "contratos/comum.json").read_text("utf-8"))
ESQUEMA = json.loads(
    (RAIZ / "contratos/subagentes/reativacao_s1_elegibilidade.json").read_text("utf-8")
)
REGISTRO: Registry[Any] = Registry().with_resource(COMUM["$id"], Resource.from_contents(COMUM))
VALIDADOR = Draft202012Validator(ESQUEMA, registry=REGISTRO)
SQL = RAIZ / "src/olist/dados/sql/reativacao_elegibilidade.sql"

REF = date(2018, 8, 20)
CHAVE = b"k" * 32
CHAVE_ID = chave_id(CHAVE)
TS = datetime(2018, 8, 1, 9, 0, 0)
VALIDADE_OK = date(2019, 1, 1)
PARAMETROS = s1.ParametrosElegibilidade(30)


def _p(unico: str) -> str:
    return pseudonimo(unico, CHAVE)


def _validar(saida: Mapping[str, Any]) -> None:
    erros = sorted(VALIDADOR.iter_errors(saida), key=str)
    assert not erros, [e.message for e in erros]


# Cenário: (customer_id, customer_unique_id, order_id, compra, [(produto, preço)]).
# p1 beleza_saude, p2 moveis_decoracao, p3 sem categoria, p4 esporte_lazer.
# "rep" recompra: a primeira compra tem beleza_saude e esporte_lazer, que ganham Janela_Tipica.
PEDIDOS: tuple[tuple[str, str, str, str, tuple[tuple[str, str], ...]], ...] = (
    ("c_rep1", "rep", "o_rep1", "2018-03-01 10:00:00", (("p1", "10.00"), ("p4", "5.00"))),
    ("c_rep2", "rep", "o_rep2", "2018-04-01 10:00:00", (("p2", "10.00"),)),
    ("c_eleg", "eleg", "o_eleg", "2018-07-01 10:00:00", (("p1", "20.00"),)),
    # segunda compra depois da Data_Referencia: não conta (nenhum dado futuro)
    ("c_eleg2", "eleg", "o_eleg2", "2018-08-21 00:00:00", (("p2", "99.00"),)),
    ("c_semlinha", "semlinha", "o_semlinha", "2018-07-01 10:00:00", (("p1", "20.00"),)),
    ("c_optfalso", "optfalso", "o_optfalso", "2018-07-01 10:00:00", (("p1", "20.00"),)),
    ("c_optout", "optout", "o_optout", "2018-07-01 10:00:00", (("p1", "20.00"),)),
    ("c_expirado", "expirado", "o_expirado", "2018-07-01 10:00:00", (("p1", "20.00"),)),
    ("c_nodia", "nodia", "o_nodia", "2018-07-01 10:00:00", (("p1", "20.00"),)),
    ("c_reclamacao", "reclamacao", "o_reclamacao", "2018-07-01 10:00:00", (("p1", "20.00"),)),
    ("c_semjanela", "semjanela", "o_semjanela", "2018-07-01 10:00:00", (("p2", "20.00"),)),
    ("c_semcat", "semcat", "o_semcat", "2018-07-01 10:00:00", (("p3", "20.00"),)),
    ("c_sinal", "sinal", "o_sinal", "2018-07-01 10:00:00", (("p1", "20.00"),)),
    ("c_multi", "multi", "o_multi", "2018-07-01 10:00:00", (("p1", "10.00"), ("p4", "30.00"))),
    ("c_empate", "empate", "o_empate", "2018-07-01 10:00:00", (("p4", "15.00"), ("p1", "15.00"))),
    ("c_antigo", "antigo", "o_antigo", "2017-01-02 10:00:00", (("p4", "20.00"),)),
    # dois expirados e com reclamação: precedência
    ("c_dupla", "dupla", "o_dupla", "2018-07-01 10:00:00", (("p2", "20.00"),)),
)
OPT_IN: dict[str, tuple[bool, date | None]] = {
    "rep": (True, VALIDADE_OK),
    "eleg": (True, VALIDADE_OK),
    "optfalso": (False, VALIDADE_OK),
    "optout": (True, VALIDADE_OK),
    "expirado": (True, REF - timedelta(days=1)),
    "nodia": (True, REF),
    "reclamacao": (True, VALIDADE_OK),
    "semjanela": (True, VALIDADE_OK),
    "semcat": (True, VALIDADE_OK),
    "sinal": (True, VALIDADE_OK),
    "multi": (True, VALIDADE_OK),
    "empate": (True, VALIDADE_OK),
    "antigo": (True, VALIDADE_OK),
    "dupla": (True, REF - timedelta(days=10)),
}
ESPERADO: dict[str, tuple[str | None, str | None]] = {
    "rep": ("ja_comprou_mais_de_uma_vez", "beleza_saude"),
    "eleg": (None, "beleza_saude"),
    "semlinha": ("sem_opt_in", "beleza_saude"),
    "optfalso": ("sem_opt_in", "beleza_saude"),
    "optout": ("sem_opt_in", "beleza_saude"),
    "expirado": ("opt_in_expirado", "beleza_saude"),
    "nodia": (None, "beleza_saude"),
    "reclamacao": ("reclamacao_em_aberto", "beleza_saude"),
    "semjanela": ("categoria_sem_janela", "moveis_decoracao"),
    "semcat": ("categoria_sem_janela", None),
    "sinal": ("atendimento_recentemente_aberto", "beleza_saude"),
    "multi": (None, "esporte_lazer"),
    "empate": (None, "beleza_saude"),
    "antigo": (None, "esporte_lazer"),
    "dupla": ("opt_in_expirado", "moveis_decoracao"),
}


def _sinal(unico: str, gerado: date) -> dict[str, Any]:
    return {
        "tipo": "atendimento_recentemente_aberto",
        "origem": "reviews_alertas",
        "destino": "reativacao",
        "payload": {
            "cliente_pseudo": _p(unico),
            "motivo": "termo_critico",
            "caso_id": "caso-atraso-a1b2c3d4e5f60718293a4b5c6d7e8f90",
        },
        "data_referencia": gerado.isoformat(),
        "versao_config": 1,
        "correlacao": "c-teste",
    }


def _montar(tmp_path: Path, notas: Mapping[str, int] | None = None) -> tuple[Path, Path]:
    (tmp_path / "csv").mkdir(parents=True)
    o = origem_vazia(tmp_path / "csv")
    escrever_csv(o, "customers", *(f"{c},{u},01000,cidade,SP" for c, u, *_ in PEDIDOS))
    escrever_csv(o, "sellers", "s1,01000,sp,SP")
    escrever_csv(
        o,
        "products",
        "p1,beleza_saude,10,20,1,100,10,10,10",
        "p2,moveis_decoracao,10,20,1,100,10,10,10",
        "p3,,10,20,1,100,10,10,10",
        "p4,esporte_lazer,10,20,1,100,10,10,10",
    )
    escrever_csv(
        o,
        "orders",
        *(f"{oid},{c},delivered,{compra},,,," for c, _, oid, compra, _ in PEDIDOS),
    )
    escrever_csv(
        o,
        "order_items",
        *(
            f"{oid},{n},{prod},s1,2018-08-05 00:00:00,{preco},1.00"
            for _, _, oid, _, itens in PEDIDOS
            for n, (prod, preco) in enumerate(itens, start=1)
        ),
    )
    notas = notas or {}
    escrever_csv(
        o,
        "order_reviews",
        *(
            f"r_{oid},{oid},{notas.get(u, 5)},titulo,comentario,2018-08-10 00:00:00,"
            for _, u, oid, *_ in PEDIDOS
        ),
    )
    banco = tmp_path / "o.duckdb"
    carregar(o, banco=banco)
    carregar_sinteticos(banco, ler_config(RAIZ / "config" / "sinteticos.yaml"), CHAVE, REF)
    con = duckdb.connect(str(banco))
    try:
        con.execute("DELETE FROM sinteticos_optin")
        for unico, (opt_in, validade) in OPT_IN.items():
            con.execute(
                "INSERT INTO sinteticos_optin VALUES (?, ?, ?, 'sintetico')",
                [_p(unico), opt_in, validade],
            )
    finally:
        con.close()
    estado = tmp_path / "estado" / "olist_estado.duckdb"
    estado.parent.mkdir(parents=True)
    con = conectar(banco, estado, "demo")
    try:
        registrar_opt_out(con, _p("optout"), TS, "cliente", "seller_1", CHAVE_ID)
        for id_, unico in (("k1", "reclamacao"), ("k2", "dupla")):
            ArmazemCasoReview(con).gravar(
                LinhaCasoReview(
                    id=id_,
                    order_id=None,
                    cliente_pseudo=_p(unico),
                    chave_id=CHAVE_ID,
                    estado="aberto",
                    severidade="media",
                    status="aberto",
                    aberto_em=TS,
                    primeira_resposta_em=None,
                    modo="reativo",
                    tipo="avaliacao",
                    rascunho_versao=None,
                )
            )
    finally:
        con.close()
    return banco, estado


@pytest.fixture(scope="module")
def cenario(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    return _montar(tmp_path_factory.mktemp("reativacao_s1"))


def _avaliar(cenario: tuple[Path, Path], **kw: Any) -> dict[str, s1.ResultadoElegibilidade]:
    banco, estado = cenario
    argumentos: dict[str, Any] = {
        "data_referencia": REF,
        "parametros": PARAMETROS,
        "sinais": [_sinal("sinal", REF - timedelta(days=5))],
    }
    argumentos.update(kw)
    with RepositorioDuckDB("reativacao", banco, estado=estado) as fonte:
        resultados = s1.avaliar(fonte, **argumentos)
    for r in resultados:
        _validar(r.como_dict())
    return {r.cliente_pseudo: r for r in resultados}


# ------------------------------------------------------------------ exemplos por motivo


def test_cada_motivo_e_a_precedencia(cenario: tuple[Path, Path]) -> None:
    """Req 18.2 a 18.8, 21.3: um cliente por motivo, mais os casos de fronteira e precedência."""
    saida = _avaliar(cenario)
    assert set(saida) == {_p(u) for u in ESPERADO}
    for unico, (motivo, categoria) in ESPERADO.items():
        r = saida[_p(unico)]
        assert (r.motivo_exclusao, r.categoria_principal) == (motivo, categoria), unico
        assert r.elegivel is (motivo is None)


def test_opt_out_cai_em_sem_opt_in_com_detalhe(cenario: tuple[Path, Path]) -> None:
    """Design: o opt-out revoga o Opt_In (regra 2) e o detalhe opt_out vai ao log (21.4)."""
    saida = _avaliar(cenario)
    assert saida[_p("optout")].detalhe == "opt_out"
    assert saida[_p("semlinha")].detalhe == "sem_linha_politica"
    assert saida[_p("optfalso")].detalhe == "opt_in_falso"
    assert saida[_p("optout")].como_dict().keys() == {
        "cliente_pseudo",
        "elegivel",
        "motivo_exclusao",
        "categoria_principal",
    }


def test_opt_in_vencido_e_no_dia(cenario: tuple[Path, Path]) -> None:
    """Req 18.4: validade na véspera expira; validade no dia da Data_Referencia ainda vale. Com
    a Data_Referencia um dia depois, o "no dia" também expira (nenhuma data atual)."""
    saida = _avaliar(cenario)
    assert saida[_p("expirado")].motivo_exclusao == "opt_in_expirado"
    assert saida[_p("nodia")].elegivel is True
    depois = _avaliar(cenario, data_referencia=REF + timedelta(days=1))
    assert depois[_p("nodia")].motivo_exclusao == "opt_in_expirado"


def test_sem_linha_na_politica_bloqueia(cenario: tuple[Path, Path]) -> None:
    """Req 21.3 e R-08: ausência de linha em v_politica_contato é sem Opt_In (falha fechada)."""
    banco, estado = cenario
    with RepositorioDuckDB("reativacao", banco, estado=estado) as fonte:
        politica = {r["cliente_pseudo"] for r in fonte.ler("v_politica_contato")}
    assert _p("semlinha") not in politica
    assert _avaliar(cenario)[_p("semlinha")].motivo_exclusao == "sem_opt_in"


def test_sem_estado_a_politica_bloqueia_todos(cenario: tuple[Path, Path], tmp_path: Path) -> None:
    """ADR-007: sem Estado, opt_in falso para todos; ninguém fica elegível."""
    banco, _ = cenario
    con = duckdb.connect(":memory:")
    con.execute(f"ATTACH '{banco}' AS carga (READ_ONLY)")
    con.execute("USE carga")
    criar_politica_contato(con, "demo")
    try:
        fonte = RepositorioDuckDB("reativacao", con)
        resultados = s1.avaliar(fonte, data_referencia=REF, parametros=PARAMETROS, sinais=())
    finally:
        con.close()
    assert resultados
    assert not any(r.elegivel for r in resultados)


def test_sinal_dentro_e_fora_da_validade(cenario: tuple[Path, Path]) -> None:
    """Req 18.7, 20.5, 20.14: o sinal gerado há 30 dias ainda vale; há 31 dias, expirou. Sinal
    gerado depois da Data_Referencia não vale."""
    alvo = _p("sinal")
    for gerado, ativo in (
        (REF, True),
        (REF - timedelta(days=30), True),
        (REF - timedelta(days=31), False),
        (REF + timedelta(days=1), False),
    ):
        r = _avaliar(cenario, sinais=[_sinal("sinal", gerado)])[alvo]
        assert (r.motivo_exclusao == "atendimento_recentemente_aberto") is ativo, gerado
        assert r.elegivel is not ativo


def test_validade_do_sinal_vem_do_parametro(cenario: tuple[Path, Path]) -> None:
    """Req 48.2: subir a validade na configuração muda o resultado sem mudar o código."""
    sinais = [_sinal("sinal", REF - timedelta(days=31))]
    alvo = _p("sinal")
    assert _avaliar(cenario, sinais=sinais)[alvo].elegivel is True
    r = _avaliar(cenario, sinais=sinais, parametros=s1.ParametrosElegibilidade(31))[alvo]
    assert r.motivo_exclusao == "atendimento_recentemente_aberto"


def test_sinal_de_outro_tipo_e_ignorado(cenario: tuple[Path, Path]) -> None:
    outro = {**_sinal("sinal", REF), "tipo": "log_de_jornada"}
    assert _avaliar(cenario, sinais=[outro])[_p("sinal")].elegivel is True


def test_sinal_fora_do_contrato_falha(cenario: tuple[Path, Path]) -> None:
    """Sinal do tipo sem pseudônimo válido ou sem data não libera o cliente: levanta."""
    sem_pseudo = _sinal("sinal", REF)
    sem_pseudo["payload"] = {"cliente_pseudo": "u1"}
    sem_data = {**_sinal("sinal", REF), "data_referencia": "ontem"}
    for sinal in (sem_pseudo, sem_data, {**_sinal("sinal", REF), "destino": "amigao"}):
        with pytest.raises(s1.ErroElegibilidade) as erro:
            _avaliar(cenario, sinais=[sinal])
        assert "cp1_" not in str(erro.value)


def test_um_cliente_pelo_gatilho_pedido_entregue(cenario: tuple[Path, Path]) -> None:
    """Req 18.1: o filtro por cliente_pseudo avalia só aquele cliente."""
    saida = _avaliar(cenario, cliente_pseudo=_p("eleg"))
    assert list(saida) == [_p("eleg")]
    assert _avaliar(cenario, cliente_pseudo="cp1_" + "0" * 32) == {}
    with pytest.raises(ValueError, match="cliente_pseudo"):
        _avaliar(cenario, cliente_pseudo="x' OR '1'='1")


def test_data_referencia_anterior_muda_a_contagem(cenario: tuple[Path, Path]) -> None:
    """Nenhuma data atual: com a Data_Referencia antes da segunda compra do "rep", ele ainda é
    de primeira compra, e as categorias perdem a Janela_Tipica (sem recompra até lá)."""
    saida = _avaliar(cenario, data_referencia=date(2018, 3, 15), sinais=[])
    rep = saida[_p("rep")]
    assert rep.motivo_exclusao == "categoria_sem_janela"
    assert rep.categoria_principal == "beleza_saude"
    assert _p("eleg") not in saida  # primeira compra depois desta Data_Referencia


def test_nota_de_avaliacao_nao_altera_nada(tmp_path: Path) -> None:
    """Req 18.13, exemplo de apoio à Property 58:
    trocar todas as notas não muda nenhuma saída do S1."""
    alto = _montar(tmp_path / "a", {u: 5 for _, u, *_ in PEDIDOS})
    baixo = _montar(tmp_path / "b", {u: 1 for _, u, *_ in PEDIDOS})
    a = {p: r.como_dict() for p, r in _avaliar(alto).items()}
    b = {p: r.como_dict() for p, r in _avaliar(baixo).items()}
    assert a == b


def test_saida_sem_pii(cenario: tuple[Path, Path]) -> None:
    """Req 21.7, R-09: a saída só tem cliente_pseudo, nunca customer_id ou customer_unique_id."""
    texto = json.dumps([r.como_dict() for r in _avaliar(cenario).values()])
    for c, u, *_ in PEDIDOS:
        assert f'"{c}"' not in texto
        assert f'"{u}"' not in texto


def test_contagem_por_motivo(cenario: tuple[Path, Path]) -> None:
    contagem = s1.contagem_por_motivo(_avaliar(cenario).values())
    assert list(contagem) == ["elegivel", *s1.PRECEDENCIA]
    assert contagem == {
        "elegivel": 5,
        "ja_comprou_mais_de_uma_vez": 1,
        "sem_opt_in": 3,
        "opt_in_expirado": 2,
        "reclamacao_em_aberto": 1,
        "categoria_sem_janela": 2,
        "atendimento_recentemente_aberto": 1,
    }


# ------------------------------------------------------------------ acesso, SQL e parâmetros


def test_consulta_e_so_da_reativacao(cenario: tuple[Path, Path]) -> None:
    banco, estado = cenario
    assert CONSULTAS_POR_AGENTE["reativacao"][s1.CONSULTA] == "reativacao_elegibilidade.sql"
    for outro in ("amigao", "reviews_alertas", "mercado"):
        with (
            RepositorioDuckDB(outro, banco, estado=estado) as fonte,
            pytest.raises(ErroAcessoVisao),
        ):
            fonte.consultar(s1.CONSULTA, {"data_referencia": REF, "cliente_pseudo": None})


def test_sql_le_so_visoes_da_reativacao_sem_avaliacao_nem_data_atual() -> None:
    """Req 18.13, 21.5, 26.9: só v_reativacao_* e v_politica_contato; nada de review nem now()."""
    texto = SQL.read_text("utf-8").lower()
    codigo = "\n".join(linha.split("--")[0] for linha in texto.splitlines())
    for proibido in ("review", "now()", "current_date", "current_timestamp", "today()"):
        assert proibido not in codigo, proibido
    origens = {
        palavra.strip("(),;")
        for antes, palavra in zip(codigo.split(), codigo.split()[1:], strict=False)
        if antes in {"from", "join"}
    } - {""}
    assert origens <= {
        "v_reativacao_pedido",
        "v_reativacao_item",
        "v_politica_contato",
        "pedidos",
        "clientes",
        "gasto",
        "principal",
        "ordenados",
        "primeiras_com_recompra",
        "categorias_com_janela",
        "politica",
        "par",
    }, origens


def test_parametros() -> None:
    for invalido in (0, -1, True):
        with pytest.raises(ValueError, match="validade_atendimento_dias"):
            s1.ParametrosElegibilidade(invalido)
    for valores in (
        {},
        {"sinais": {}},
        {"sinais": {"validade_atendimento_recentemente_aberto_dias": "30"}},
    ):
        with pytest.raises(s1.ErroElegibilidade):
            s1.ParametrosElegibilidade.de_valores(valores)


def test_validade_padrao_vem_da_configuracao_do_amigao() -> None:
    """D-O2, Req 20.14: padrão 30 dias, lido da configuração efetiva (nenhum literal no código)."""
    from olist.nucleo.configuracao.carregador import carregar_conjunto
    from olist.nucleo.configuracao.heranca import resolver

    efetiva = resolver(carregar_conjunto(RAIZ / "config", RAIZ / "contratos"), "amigao")
    assert s1.ParametrosElegibilidade.de_valores(efetiva.valores).validade_atendimento_dias == 30


def test_sem_data_referencia_recusa() -> None:
    class FonteQueFalha:
        def consultar(self, nome: str, parametros: Mapping[str, object]) -> list[dict[str, Any]]:
            raise AssertionError("não deveria consultar")

    with pytest.raises(ValueError, match="data_referencia"):
        s1.avaliar(FonteQueFalha(), data_referencia=None, parametros=PARAMETROS, sinais=())  # type: ignore[arg-type]


def test_linha_invalida_do_sql_falha() -> None:
    class FonteRuim:
        def consultar(self, nome: str, parametros: Mapping[str, object]) -> list[dict[str, Any]]:
            return [{"cliente_pseudo": "cp1_" + "0" * 32}]

    with pytest.raises(s1.ErroElegibilidade):
        s1.avaliar(FonteRuim(), data_referencia=REF, parametros=PARAMETROS, sinais=())  # type: ignore[arg-type]


# --------------------------------------------------------- precedência como propriedade

PSEUDOS = st.text("0123456789abcdef", min_size=32, max_size=32).map(lambda h: "cp1_" + h)
DATAS = st.dates(min_value=date(2016, 1, 1), max_value=date(2020, 12, 31))
FATOS = st.builds(
    s1.FatosCliente,
    cliente_pseudo=PSEUDOS,
    n_pedidos=st.integers(min_value=1, max_value=5),
    categoria_principal=st.one_of(st.none(), st.sampled_from(["beleza_saude", "esporte_lazer"])),
    categoria_tem_janela=st.booleans(),
    tem_politica=st.booleans(),
    opt_in=st.booleans(),
    opt_in_validade=st.one_of(st.none(), DATAS),
    opt_out=st.booleans(),
    reclamacao_em_aberto=st.booleans(),
)


def _regras(f: s1.FatosCliente, ref: date, ativo: bool) -> dict[str, bool]:
    """Referência independente: cada regra do Req 18 avaliada isoladamente."""
    opt_in_valido = f.tem_politica and f.opt_in and not f.opt_out and f.opt_in_validade is not None
    return {
        "ja_comprou_mais_de_uma_vez": f.n_pedidos > 1,
        "sem_opt_in": not opt_in_valido,
        "opt_in_expirado": f.opt_in_validade is not None and f.opt_in_validade < ref,
        "reclamacao_em_aberto": f.reclamacao_em_aberto,
        "categoria_sem_janela": f.categoria_principal is None or not f.categoria_tem_janela,
        "atendimento_recentemente_aberto": ativo,
    }


# Apoio à Property 24 (teste em propriedades/test_reativacao_deterministico.py).
# Para qualquer cliente e conjunto de dados, o
# Modulo_Reativacao devolve elegível ou um único motivo de exclusão, igual à primeira regra que
# casa na ordem ja_comprou_mais_de_uma_vez, sem_opt_in, opt_in_expirado, reclamacao_em_aberto,
# categoria_sem_janela, atendimento_recentemente_aberto (Req 18.2 a 18.7, 21.3).
def _reclamacao(categoria: str | None, tem_janela: bool) -> s1.FatosCliente:
    """Cliente de uma compra, com Opt_In válido em 2018-08-20 e reclamação em aberto."""
    return s1.FatosCliente(
        cliente_pseudo="cp1_" + "a" * 32,
        n_pedidos=1,
        categoria_principal=categoria,
        categoria_tem_janela=tem_janela,
        tem_politica=True,
        opt_in=True,
        opt_in_validade=date(2019, 1, 1),
        opt_out=False,
        reclamacao_em_aberto=True,
    )


REF_RECLAMACAO = date(2018, 8, 20)


@settings(max_examples=300)
@given(fatos=FATOS, ref=DATAS, ativo=st.booleans())
# D-19.6-1: a reclamação com e sem Janela_Tipica é rara no sorteio, então entra sempre.
@example(fatos=_reclamacao("beleza_saude", True), ref=REF_RECLAMACAO, ativo=False)
@example(fatos=_reclamacao("beleza_saude", False), ref=REF_RECLAMACAO, ativo=False)
@example(fatos=_reclamacao(None, True), ref=REF_RECLAMACAO, ativo=False)
def test_propriedade_precedencia_dos_motivos(
    fatos: s1.FatosCliente, ref: date, ativo: bool
) -> None:
    r = s1.decidir(fatos, data_referencia=ref, atendimento_ativo=ativo)
    _validar(r.como_dict())
    regras = _regras(fatos, ref, ativo)
    assert list(regras) == list(s1.PRECEDENCIA)
    esperado = next((m for m, casa in regras.items() if casa), None)
    assert r.motivo_exclusao == esperado
    assert r.elegivel is (esperado is None)
    assert r.categoria_principal == fatos.categoria_principal
    assert r.cliente_pseudo == fatos.cliente_pseudo
    assert (r.detalhe == "opt_out") is (
        esperado == "sem_opt_in" and fatos.opt_out and fatos.tem_politica
    )
    # D-19.6-1: só há Segunda_Janela para a reclamação quando a categoria tem Janela_Tipica.
    assert r.reavaliar_na_segunda_janela is (
        esperado == "reclamacao_em_aberto" and not regras["categoria_sem_janela"]
    )


# Apoio à Property 24 (teste em propriedades/test_reativacao_deterministico.py).
# (Req 18.7, 20.5, 20.14): um sinal
# atendimento_recentemente_aberto gerado em d exclui o cliente exatamente quando
# d <= Data_Referencia <= d + validade, e só o cliente do sinal.
@settings(max_examples=200)
@given(
    gerados=st.lists(st.tuples(PSEUDOS, DATAS), max_size=6),
    ref=DATAS,
    validade=st.integers(min_value=1, max_value=120),
)
def test_propriedade_validade_do_sinal(
    gerados: list[tuple[str, date]], ref: date, validade: int
) -> None:
    sinais = [
        {
            "tipo": "atendimento_recentemente_aberto",
            "destino": "reativacao",
            "payload": {"cliente_pseudo": p},
            "data_referencia": d.isoformat(),
        }
        for p, d in gerados
    ]
    ativos = s1.atendimentos_ativos(sinais, data_referencia=ref, validade_dias=validade)
    esperado = {p for p, d in gerados if 0 <= (ref - d).days <= validade}
    assert ativos == esperado


class _FonteMemoria:
    """FonteConsulta sobre DuckDB em memória com tabelas no formato das visões da Reativação."""

    def __init__(self, con: duckdb.DuckDBPyConnection) -> None:
        self.con = con

    def consultar(self, nome: str, parametros: Mapping[str, object]) -> list[dict[str, Any]]:
        cursor = self.con.execute(ler_sql(CONSULTAS_POR_AGENTE["reativacao"][nome]), parametros)
        colunas = [d[0] for d in cursor.description]
        return [dict(zip(colunas, linha, strict=True)) for linha in cursor.fetchall()]


def _memoria(
    compras: Sequence[tuple[int, date, Sequence[tuple[str, Decimal]]]],
) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:")
    con.execute(
        "CREATE TABLE v_reativacao_pedido (order_id VARCHAR, cliente_pseudo VARCHAR, "
        "order_status VARCHAR, order_purchase_timestamp TIMESTAMP)"
    )
    con.execute(
        "CREATE TABLE v_reativacao_item (order_id VARCHAR, seller_id VARCHAR, "
        "categoria_canonica VARCHAR, price DECIMAL(18,2))"
    )
    con.execute(
        "CREATE TABLE v_politica_contato (cliente_pseudo VARCHAR, opt_in BOOLEAN, "
        "opt_in_validade DATE, opt_out BOOLEAN, reclamacao_em_aberto BOOLEAN, "
        "reclamacao_desde DATE)"
    )
    for n, (cliente, dia, itens) in enumerate(compras):
        oid = f"o{n}"
        con.execute(
            "INSERT INTO v_reativacao_pedido VALUES (?, ?, 'delivered', ?)",
            [oid, f"cp1_{cliente:032x}", datetime(dia.year, dia.month, dia.day, 12)],
        )
        for cat, preco in itens:
            con.execute("INSERT INTO v_reativacao_item VALUES (?, 's1', ?, ?)", [oid, cat, preco])
    return con


CATEGORIAS = st.sampled_from(["a_cat", "b_cat", "c_cat"])
PRECOS = st.integers(min_value=1, max_value=50).map(lambda v: Decimal(v))


# Apoio à Property 24 (teste em propriedades/test_reativacao_deterministico.py).
# (Req 18.8): para clientes com várias
# categorias, a categoria principal é a de maior gasto nos últimos 12 meses (empate pela ordem
# alfabética; sem gasto na janela, o maior gasto do histórico até a Data_Referencia, premissa P3).
@settings(max_examples=100, deadline=None)
@given(
    compras=st.lists(
        st.tuples(
            st.integers(min_value=0, max_value=2),
            st.dates(min_value=date(2016, 1, 1), max_value=date(2018, 12, 31)),
            st.lists(st.tuples(CATEGORIAS, PRECOS), min_size=1, max_size=3),
        ),
        min_size=1,
        max_size=6,
    ),
)
def test_propriedade_categoria_principal(
    compras: list[tuple[int, date, list[tuple[str, Decimal]]]],
) -> None:
    con = _memoria(compras)
    try:
        resultados = s1.avaliar(
            _FonteMemoria(con), data_referencia=REF, parametros=PARAMETROS, sinais=()
        )
    finally:
        con.close()
    inicio = date(REF.year - 1, REF.month, REF.day)
    esperado: dict[str, str] = {}
    for cliente in {c for c, _, _ in compras}:
        validas = [(d, i) for c, d, i in compras if c == cliente and d <= REF]
        if not validas:
            continue
        janela: dict[str, Decimal] = {}
        total: dict[str, Decimal] = {}
        for d, itens in validas:
            for cat, preco in itens:
                total[cat] = total.get(cat, Decimal(0)) + preco
                if d >= inicio:
                    janela[cat] = janela.get(cat, Decimal(0)) + preco
        base = janela or total
        esperado[f"cp1_{cliente:032x}"] = min(base, key=lambda c: (-base[c], c))
    assert {r.cliente_pseudo: r.categoria_principal for r in resultados} == esperado
    for r in resultados:
        _validar(r.como_dict())
        assert r.motivo_exclusao is not None  # sem linha na política: nunca elegível


# Viés para a linha segura: o defeito de falha aberta só aparece quando todas as linhas são
# seguras menos um campo NULL, combinação rara num gerador uniforme.
VALIDADES = st.one_of(
    st.dates(min_value=date(2018, 8, 20), max_value=date(2019, 12, 31)),
    st.dates(min_value=date(2018, 1, 1), max_value=date(2018, 8, 19)),
    st.none(),
)
LINHA_POLITICA = st.tuples(
    st.sampled_from([True, True, True, False, None]),
    VALIDADES,
    st.sampled_from([False, False, False, True, None]),
    st.sampled_from([False, False, False, True, None]),
)
_SEGURA = (True, date(2019, 1, 1), False, False)


# Feature: olist-ai-agents-marketplace, Property 50 (Req 21.3, 21.4; premissa P9): com várias
# linhas de política para o mesmo cliente, ele só é elegível se TODAS as linhas têm Opt_In
# verdadeiro, validade não nula e >= Data_Referencia, sem opt-out e sem reclamação em aberto.
# NULL em qualquer linha conta como bloqueio (falha fechada, revisão de seguranca-lgpd do #386).
@settings(max_examples=300, deadline=None)
@given(linhas=st.lists(LINHA_POLITICA, min_size=1, max_size=4))
@example(linhas=[_SEGURA, (None, date(2019, 1, 1), False, False)])
@example(linhas=[_SEGURA, (True, date(2019, 1, 1), None, False)])
@example(linhas=[_SEGURA, (True, date(2019, 1, 1), False, None)])
@example(linhas=[_SEGURA, (True, None, False, False)])
@example(linhas=[_SEGURA])
def test_propriedade_politica_com_varias_linhas_e_falha_fechada(
    linhas: list[tuple[bool | None, date | None, bool | None, bool | None]],
) -> None:
    alvo = 0
    # O cliente 1 compra duas vezes na mesma categoria: dá Janela_Tipica à categoria do alvo.
    compras = [
        (alvo, REF - timedelta(days=40), [("a_cat", Decimal(10))]),
        (1, REF - timedelta(days=200), [("a_cat", Decimal(10))]),
        (1, REF - timedelta(days=100), [("a_cat", Decimal(10))]),
    ]
    con = _memoria(compras)
    pseudo = f"cp1_{alvo:032x}"
    for opt_in, validade, opt_out, reclamacao in linhas:
        con.execute(
            "INSERT INTO v_politica_contato VALUES (?, ?, ?, ?, ?, NULL)",
            [pseudo, opt_in, validade, opt_out, reclamacao],
        )
    try:
        resultados = s1.avaliar(
            _FonteMemoria(con), data_referencia=REF, parametros=PARAMETROS, sinais=()
        )
    finally:
        con.close()
    resultado = {r.cliente_pseudo: r for r in resultados}[pseudo]
    seguro = all(
        opt_in is True
        and validade is not None
        and validade >= REF
        and opt_out is False
        and reclamacao is False
        for opt_in, validade, opt_out, reclamacao in linhas
    )
    assert (resultado.motivo_exclusao is None) == seguro, (linhas, resultado.motivo_exclusao)
    _validar(resultado.como_dict())


@pytest.mark.parametrize(
    ("categoria", "tem_janela", "reavalia"),
    [
        ("beleza_saude", True, True),
        ("beleza_saude", False, False),
        (None, False, False),
        (None, True, False),
    ],
    ids=["com_janela", "categoria_sem_janela", "sem_categoria", "sem_categoria_com_marca"],
)
def test_reclamacao_so_reavalia_com_janela_tipica(
    categoria: str | None, tem_janela: bool, reavalia: bool
) -> None:
    """D-19.6-1 (Req 18.5, 18.6): a precedência não muda (o motivo continua
    ``reclamacao_em_aberto``), mas só a categoria com Janela_Tipica tem Segunda_Janela."""
    r = s1.decidir(
        _reclamacao(categoria, tem_janela), data_referencia=REF_RECLAMACAO, atendimento_ativo=False
    )
    assert r.motivo_exclusao == "reclamacao_em_aberto" and not r.elegivel
    assert r.categoria_tem_janela is reavalia
    assert r.reavaliar_na_segunda_janela is reavalia
    assert "categoria_tem_janela" not in r.como_dict()


def test_sem_categoria_tem_janela_nao_reavalia() -> None:
    """Falha fechada (D-19.6-1): resultado montado sem ``categoria_tem_janela`` não reavalia."""
    r = s1.ResultadoElegibilidade("cp1_" + "a" * 32, False, "reclamacao_em_aberto", "beleza_saude")
    assert not r.categoria_tem_janela
    assert not r.reavaliar_na_segunda_janela


def test_data_referencia_com_hora_e_recusada() -> None:
    """B2 da revisão do #386: ``datetime`` é recusado com o erro padronizado, sem ``TypeError``."""
    with pytest.raises(ValueError, match="sem hora"):
        s1.avaliar(
            _FonteMemoria(duckdb.connect(":memory:")),
            data_referencia=datetime(2018, 10, 17, 12),
            parametros=PARAMETROS,
            sinais=(),
        )
