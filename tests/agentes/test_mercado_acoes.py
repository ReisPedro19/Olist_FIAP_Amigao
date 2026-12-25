"""Mercado: ações ``seguir``, ``ignorar`` e ``registrar_interesse`` e cadastro guiado (tarefa 18.7).
Exemplos sobre ``agentes.mercado.acoes`` (Req 17.6, 17.10, 20.11, 20.13) com o Serviço de Ações
real e, para a tabela, o Estado DuckDB real. A Property 55 está em
``tests/propriedades/test_mercado_acoes.py``. Sem rede, sem credenciais e sem data atual.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from olist.agentes.mercado import acoes as ac
from olist.api.app import carregar_contrato
from olist.api.montador_card import violacoes_do_card
from olist.composicao.acoes import montar_efeitos_mercado
from olist.dados.estado import (
    ArmazemInteresseMercado,
    ArmazemRascunhoCadastro,
    conectar,
    migracoes_aplicadas,
)
from olist.nucleo.acoes import CodigoErroAcao, ErroAcao, PedidoAcao
from olist.nucleo.estados_card import PayloadAcao
from tests.api.ambiente_acoes import AmbienteDeAcoes, PassoDeAcao
from tests.api.contratos import erros_de_componente
from tests.nucleo.apoio_acoes import (
    INSTANTE,
    MERCADO,
    REVIEW,
    SELLER,
    USUARIO,
    UUIDS,
    Montagem,
    exemplo,
    montar,
)
from tests.nucleo.apoio_mercado import (
    FonteSomenteLeitura,
    GravadorInteresseFalso,
    GravadorRascunhoFalso,
)

RAIZ = Path(__file__).resolve().parents[2]
CORRELACAO = "c-teste-0187"
OPORTUNIDADE = "op-cama_mesa_banho-RJ-2018-08-20"
SOBRE_PRECO_E_CADASTRO = ("preco", "peso_g", "altura_cm", "largura_cm", "comprimento_cm")


class Ambiente:
    def __init__(self, fonte: FonteSomenteLeitura | None = None) -> None:
        self.interesse = GravadorInteresseFalso()
        self.rascunhos = GravadorRascunhoFalso()
        self.fonte = fonte or FonteSomenteLeitura()
        efeitos = ac.criar_efeitos(
            gravador=self.interesse,
            gravador_rascunho=self.rascunhos,
            fonte=self.fonte,
            instante=lambda: INSTANTE,
        )
        self.m: Montagem = montar(efeitos=dict(montar_efeitos_mercado(efeitos)))


def pedido(
    tipo: str,
    card_id: str = MERCADO,
    *,
    n: int = 0,
    versao: int = 3,
    usuario: str = USUARIO,
) -> PedidoAcao:
    return PedidoAcao(
        id_acao=UUIDS[n],
        tipo=tipo,
        card_id=card_id,
        versao_card=versao,
        payload=PayloadAcao(),
        usuario_id=usuario,
        seller_id=SELLER,
        correlacao=CORRELACAO,
    )


def recusa(a: Ambiente, p: PedidoAcao) -> ErroAcao:
    with pytest.raises(ErroAcao) as erro:
        a.m.servico.registrar(p)
    return erro.value


# ------------------------------------------------------------------------------------- seguir
def test_seguir_devolve_o_rascunho_com_os_campos_da_oportunidade() -> None:
    a = Ambiente(FonteSomenteLeitura("SP"))
    resposta = a.m.servico.registrar(pedido("seguir"))
    card = exemplo(MERCADO)
    assert resposta["card"]["estado"] == "seguida"
    assert resposta["card"]["versao_card"] == 4
    rascunho = resposta["rascunho_cadastro"]
    assert rascunho == {
        "id": "rc-card-mercado-0001",
        "origem": {"tipo": "mercado_oportunidade", "oportunidade_id": OPORTUNIDADE},
        "categoria": card["corpo"]["categoria"],
        "uf_vendedor": "SP",
        "uf_destino_oportunidade": card["corpo"]["uf"],
        "referencia_faixa": {
            "p25": card["corpo"]["metricas"]["preco_p25"],
            "p75": card["corpo"]["metricas"]["preco_p75"],
            "data_referencia": card["corpo"]["origem"]["data_referencia"],
        },
        "preco": None,
        "peso_g": None,
        "altura_cm": None,
        "largura_cm": None,
        "comprimento_cm": None,
    }
    assert list(a.rascunhos.linhas) == ["rc-card-mercado-0001"]
    assert json.loads(a.rascunhos.linhas["rc-card-mercado-0001"]["campos"]) == rascunho


def test_o_rascunho_de_seguir_segue_o_schema_do_openapi() -> None:
    a = Ambiente()
    rascunho = a.m.servico.registrar(pedido("seguir"))["rascunho_cadastro"]
    assert erros_de_componente(carregar_contrato(), "RascunhoCadastro", rascunho) == []


def test_seguir_grava_o_interesse_com_os_dados_do_card_e_a_data_do_card() -> None:
    a = Ambiente()
    a.m.servico.registrar(pedido("seguir"))
    assert a.interesse.linhas == {
        "card-mercado-0001|seguir": {
            "id_": "card-mercado-0001|seguir",
            "seller_id": SELLER,
            "categoria": "cama_mesa_banho",
            "uf": "RJ",
            "acao": "seguir",
            "data_referencia": date(2018, 8, 20),
            "ts": INSTANTE,
        }
    }


def test_seguir_nao_escreve_em_preco_nem_no_cadastro() -> None:
    a = Ambiente()
    rascunho = a.m.servico.registrar(pedido("seguir"))["rascunho_cadastro"]
    assert all(rascunho[campo] is None for campo in SOBRE_PRECO_E_CADASTRO)
    # a única leitura é a UF do vendedor na visão do Mercado, sem porta de escrita na fonte
    assert a.fonte.leituras == [
        ("v_mercado_seller", ("seller_id", "seller_state"), {"seller_id": SELLER})
    ]
    assert not hasattr(a.fonte, "gravar")
    assert set(a.interesse.linhas) == {"card-mercado-0001|seguir"}


def test_seguir_pode_vir_de_interesse() -> None:
    a = Ambiente()
    a.m.servico.registrar(pedido("registrar_interesse"))
    resposta = a.m.servico.registrar(pedido("seguir", n=1, versao=4))
    assert resposta["card"]["estado"] == "seguida"
    assert set(a.interesse.linhas) == {
        "card-mercado-0001|registrar_interesse",
        "card-mercado-0001|seguir",
    }


def test_seguir_sem_uf_do_vendedor_falha_fechado_e_nao_grava_nada() -> None:
    a = Ambiente(FonteSomenteLeitura(None))
    with pytest.raises(ac.ErroAcaoMercado):
        a.m.servico.registrar(pedido("seguir"))
    assert a.interesse.linhas == {}
    assert a.rascunhos.linhas == {}
    assert a.m.card(MERCADO)["estado"] == "nova"
    assert a.m.entradas() == []


# ----------------------------------------------------------------------------- ignorar e interesse
def test_ignorar_grava_a_linha_e_a_entrada_do_log_com_o_ator() -> None:
    a = Ambiente()
    resposta = a.m.servico.registrar(pedido("ignorar"))
    assert resposta["card"]["estado"] == "ignorada"
    assert "rascunho_cadastro" not in resposta
    assert set(a.interesse.linhas) == {"card-mercado-0001|ignorar"}
    (entrada,) = a.m.entradas()
    assert entrada.acao["tipo"] == "ignorar"
    assert entrada.acao["oportunidade_id"] == OPORTUNIDADE
    assert entrada.acao["estado_anterior"] == "nova"
    assert entrada.acao["estado_novo"] == "ignorada"
    assert entrada.decisao_humana == {"usuario_id": USUARIO, "papel": "seller"}


def test_registrar_interesse_grava_uma_vez_e_leva_o_card_a_interesse() -> None:
    a = Ambiente()
    resposta = a.m.servico.registrar(pedido("registrar_interesse"))
    assert resposta["card"]["estado"] == "interesse"
    assert resposta["card"]["acoes_permitidas"][:2] == ["seguir", "ignorar"]
    assert list(a.interesse.linhas) == ["card-mercado-0001|registrar_interesse"]
    # reenvio do mesmo id_acao: devolve a resposta guardada e não grava de novo
    repetida = a.m.servico.registrar(pedido("registrar_interesse"))
    assert repetida == resposta
    assert len(a.interesse.linhas) == 1
    assert len(a.m.entradas()) == 1


def test_o_log_das_acoes_do_mercado_nao_traz_pii_nem_texto_livre() -> None:
    a = Ambiente()
    a.m.servico.registrar(pedido("seguir"))
    (entrada,) = a.m.entradas()
    texto = json.dumps(entrada.acao) + json.dumps(entrada.detalhes)
    assert "cp1_" not in texto
    assert "@" not in texto
    assert entrada.acao["rascunho_cadastro_id"] == "rc-card-mercado-0001"


# ----------------------------------------------------------------------- erros e máquina de estados
@pytest.mark.parametrize("estado", ["seguida", "ignorada"])
@pytest.mark.parametrize("tipo", ["seguir", "ignorar", "registrar_interesse"])
def test_acao_em_estado_final_e_recusada_com_422_e_nada_e_gravado(estado: str, tipo: str) -> None:
    card = exemplo(MERCADO)
    card["corpo"]["status"] = estado
    card["estado"] = estado
    card["acoes_permitidas"] = ["feedback_util", "feedback_nao_util"]
    assert violacoes_do_card(card) == []
    a = Ambiente()
    a.m.cards.salvar(card)
    erro = recusa(a, pedido(tipo))
    assert erro.codigo is CodigoErroAcao.ACAO_NAO_PERMITIDA
    assert a.interesse.linhas == {}
    assert a.rascunhos.linhas == {}


def test_registrar_interesse_em_interesse_e_recusado() -> None:
    a = Ambiente()
    a.m.servico.registrar(pedido("registrar_interesse"))
    erro = recusa(a, pedido("registrar_interesse", n=1, versao=4))
    assert erro.codigo is CodigoErroAcao.ACAO_NAO_PERMITIDA
    assert len(a.interesse.linhas) == 1


def test_versao_card_antiga_responde_conflito_de_versao_sem_gravar() -> None:
    a = Ambiente()
    erro = recusa(a, pedido("seguir", versao=2))
    assert erro.codigo is CodigoErroAcao.CONFLITO_VERSAO
    assert a.interesse.linhas == {}
    assert a.rascunhos.linhas == {}


def test_card_de_outro_tipo_no_efeito_e_defeito_e_nao_grava() -> None:
    a = Ambiente()
    efeito = ac.criar_efeito_interesse(gravador=a.interesse, instante=lambda: INSTANTE)

    class Contexto:
        card = exemplo(REVIEW)
        acao = "ignorar"
        seller_id = SELLER

    with pytest.raises(ac.ErroAcaoMercado):
        efeito(Contexto())
    assert a.interesse.linhas == {}


def test_o_mesmo_id_acao_com_outro_pedido_nao_e_reaproveitado() -> None:
    a = Ambiente()
    a.m.servico.registrar(pedido("registrar_interesse"))
    erro = recusa(a, pedido("ignorar", versao=4))
    assert erro.codigo is CodigoErroAcao.ACAO_NAO_PERMITIDA
    assert len(a.interesse.linhas) == 1


def test_as_ufs_do_modulo_sao_as_do_contrato() -> None:
    comum = json.loads((RAIZ / "contratos/esquema_card/comum.json").read_text(encoding="utf-8"))
    assert frozenset(comum["$defs"]["uf"]["enum"]) == ac.UFS


# ------------------------------------------------------------------------------ Estado DuckDB real
def test_as_migracoes_criam_as_tabelas_e_as_gravacoes_nao_duplicam(tmp_path: Path) -> None:
    arquivo = tmp_path / "estado" / "olist_estado.duckdb"
    arquivo.parent.mkdir()
    con = conectar(None, arquivo, "demo")
    try:
        nomes = {nome for _, nome in migracoes_aplicadas(con)}
        assert {"interesse_mercado", "rascunho_cadastro"} <= nomes
        interesse, rascunhos = ArmazemInteresseMercado(con), ArmazemRascunhoCadastro(con)
        efeitos = ac.criar_efeitos(
            gravador=interesse,
            gravador_rascunho=rascunhos,
            fonte=FonteSomenteLeitura("MG"),
            instante=lambda: datetime(2018, 8, 20, 15, 30, tzinfo=UTC),
        )
        m = montar(efeitos=dict(montar_efeitos_mercado(efeitos)))
        m.servico.registrar(pedido("seguir"))
        # a mesma ação em outro id_acao (pedido repetido sobre Card já seguido) é recusada: 1 linha
        assert len(interesse.listar(SELLER)) == 1
        linha = interesse.listar(SELLER)[0]
        assert linha["acao"] == "seguir"
        assert linha["uf"] == "RJ"
        assert linha["data_referencia"] == date(2018, 8, 20)
        efeito = efeitos["registrar_interesse"]

        class Contexto:
            card = exemplo(MERCADO)
            acao = "registrar_interesse"
            seller_id = SELLER

        efeito(Contexto())
        efeito(Contexto())
        assert {x["acao"] for x in interesse.listar(SELLER)} == {"seguir", "registrar_interesse"}
        assert len(interesse.listar(SELLER)) == 2
        guardado = rascunhos.obter("rc-card-mercado-0001")
        assert guardado is not None
        campos = json.loads(str(guardado["campos"]))
        assert campos["uf_vendedor"] == "MG"
        assert campos["preco"] is None
        assert guardado["oportunidade_id"] == OPORTUNIDADE
    finally:
        con.close()


def test_a_tabela_rejeita_acao_e_uf_fora_do_dominio(tmp_path: Path) -> None:
    import duckdb

    arquivo = tmp_path / "estado" / "olist_estado.duckdb"
    arquivo.parent.mkdir()
    con = conectar(None, arquivo, "demo")
    try:
        armazem = ArmazemInteresseMercado(con)
        base: dict[str, Any] = {
            "id_": "x|seguir",
            "seller_id": SELLER,
            "categoria": "c",
            "uf": "SP",
            "acao": "seguir",
            "data_referencia": date(2018, 8, 20),
            "ts": INSTANTE,
        }
        for ruim in ({"acao": "aprovar"}, {"uf": "sp"}):
            with pytest.raises(duckdb.ConstraintException):
                armazem.registrar(**{**base, **ruim})
    finally:
        con.close()


# ---------------------------------------------------------------------- POST /v1/acoes (HTTP)
def _http(uf: str | None = "SP") -> tuple[AmbienteDeAcoes, GravadorInteresseFalso]:
    interesse = GravadorInteresseFalso()
    efeitos = ac.criar_efeitos(
        gravador=interesse,
        gravador_rascunho=GravadorRascunhoFalso(),
        fonte=FonteSomenteLeitura(uf),
        instante=lambda: INSTANTE,
    )
    amb = AmbienteDeAcoes(
        [exemplo(MERCADO)], instante=INSTANTE, efeitos=montar_efeitos_mercado(efeitos)
    )
    return amb, interesse


def _passo(tipo: str, n: int = 0, versao: int = 3, **extra: Any) -> PassoDeAcao:
    return PassoDeAcao(tipo=tipo, card_id=MERCADO, id_acao=UUIDS[n], versao_card=versao, **extra)


def test_http_seguir_responde_200_com_o_rascunho_e_a_resposta_segue_o_contrato() -> None:
    amb, _ = _http("BA")
    r = amb.agir(_passo("seguir"))
    assert r.status == 200
    corpo = r.json()
    assert corpo["rascunho_cadastro"]["uf_vendedor"] == "BA"
    assert erros_de_componente(carregar_contrato(), "AcaoResposta", corpo) == []


@pytest.mark.parametrize("tipo", ["seguir", "ignorar", "registrar_interesse"])
def test_http_sem_ator_humano_responde_403_e_nada_e_gravado(tipo: str) -> None:
    amb, interesse = _http()
    r = amb.agir(_passo(tipo, ator=None))
    assert r.status == 403
    assert r.json()["codigo"] == "ACESSO_NEGADO"
    assert interesse.linhas == {}
    assert amb.card(MERCADO)["estado"] == "nova"


def test_http_versao_antiga_responde_409_conflito_de_versao() -> None:
    amb, interesse = _http()
    r = amb.agir(_passo("ignorar", versao=1))
    assert r.status == 409
    assert r.json()["codigo"] == "CONFLITO_VERSAO"
    assert interesse.linhas == {}


def test_http_acao_fora_do_estado_responde_422_acao_nao_permitida() -> None:
    amb, interesse = _http()
    assert amb.agir(_passo("ignorar")).status == 200
    r = amb.agir(_passo("seguir", n=1, versao=4))
    assert r.status == 422
    assert r.json()["codigo"] == "ACAO_NAO_PERMITIDA"
    assert set(interesse.linhas) == {"card-mercado-0001|ignorar"}


def test_http_oportunidade_id_no_payload_e_recusado_pelo_contrato() -> None:
    amb, interesse = _http()
    r = amb.agir(_passo("seguir", payload={"oportunidade_id": OPORTUNIDADE}))
    assert r.status == 400
    assert r.json()["codigo"] == "REQUISICAO_INVALIDA"
    assert interesse.linhas == {}


def test_http_reenvio_do_id_acao_devolve_a_mesma_resposta_sem_gravar_de_novo() -> None:
    amb, interesse = _http()
    primeira = amb.agir(_passo("registrar_interesse")).json()
    segunda = amb.agir(_passo("registrar_interesse"))
    assert segunda.status == 200
    assert segunda.json() == primeira
    assert len(interesse.linhas) == 1
    assert len(amb.entradas()) == 1


def test_http_seller_sem_uf_responde_erro_interno_sem_vazar_dado() -> None:
    amb, interesse = _http(None)
    r = amb.agir(_passo("seguir"))
    assert r.status == 500
    assert r.json()["codigo"] == "ERRO_INTERNO"
    assert SELLER not in r.corpo.decode()
    assert interesse.linhas == {}
    assert amb.card(MERCADO)["estado"] == "nova"
