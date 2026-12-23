"""Reviews ligado à aplicação real: ``app_do_ambiente`` com tudo montado (tarefa 17.4; ADR-008;
Req 1.3, 14.9, 15.3, 20.6, 20.7, 41.9, 41.13, 48.2).

Modo_Simulado, sem rede e sem data atual: a Data_Referencia vem de ``qualidade_carga``, a varredura
é pedida por ela e o relógio dos Cards é o do log. A base é a de ``tests/api/apoio_reviews.py``.
"""

from __future__ import annotations

import copy
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

import olist.composicao as composicao
from olist.dados.politica_contato import registrar_opt_out
from olist.nucleo.acoes import RepositorioCardsEmMemoria
from olist.nucleo.servico_reviews import ServicoReviews
from tests.api.apoio_reviews import (
    CABECALHO_SELLER,
    CHAVE_ID,
    DATA_REFERENCIA,
    SELLER,
    criar_base_do_reviews,
    pseudo,
)
from tests.api.cliente_asgi import ClienteAsgi
from tests.api.contratos import erros_de_esquema

CASOS = "/v1/reviews/casos"
ATOR = {"usuario_id": f"seller:{SELLER}", "papel": "seller"}


class Ligado:
    """A aplicação real, a conexão única e o repositório de Cards que ela criou."""

    def __init__(self, app: Any, con: Any, cards: RepositorioCardsEmMemoria) -> None:
        self.app = app
        self.con = con
        self.cards = cards
        self.cliente = ClienteAsgi(app)

    @property
    def reviews(self) -> ServicoReviews:
        servico: ServicoReviews = self.app.state.servico_reviews
        return servico

    def casos(self, **params: str) -> Any:
        consulta = "&".join(f"{k}={v}" for k, v in params.items())
        return self.cliente.get(
            f"{CASOS}?{consulta}" if consulta else CASOS, cabecalhos=CABECALHO_SELLER
        )

    def agir(
        self, card: dict[str, Any], tipo: str, id_acao: str, payload: dict[str, Any] | None = None
    ) -> Any:
        return self.cliente.post(
            "/v1/acoes",
            json_corpo={
                "id_acao": id_acao,
                "tipo": tipo,
                "card_id": card["card_id"],
                "versao_card": card["versao_card"],
                "payload": payload or {},
                "ator": ATOR,
            },
            cabecalhos=CABECALHO_SELLER,
        )


@pytest.fixture
def montar(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    def fabrica(**base: Any) -> Ligado:
        banco = tmp_path / "carga.duckdb"
        criar_base_do_reviews(banco, **base)
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("OLIST_BANCO", str(banco))
        monkeypatch.setenv("OLIST_ESTADO_DIR", str(tmp_path / "estado"))
        monkeypatch.setenv("OLIST_AMBIENTE", "demo")
        monkeypatch.setenv("OLIST_AUTH_MODO", "simulado")
        cards = RepositorioCardsEmMemoria()
        conexoes: list[Any] = []
        conectar_real = composicao.conectar

        def conectar_espiando(*args: Any, **kwargs: Any) -> Any:
            conexoes.append(conectar_real(*args, **kwargs))
            return conexoes[-1]

        monkeypatch.setattr(composicao, "conectar", conectar_espiando)
        monkeypatch.setattr(composicao, "RepositorioCardsEmMemoria", lambda: cards)
        app = composicao.app_do_ambiente([SELLER])
        return Ligado(app, conexoes[0], cards)

    return fabrica


def _alterar_limiar(ligado: Ligado, limiar_casos: int) -> None:
    viva = ligado.app.state.configuracao
    conteudo = viva.vigente().conjunto().agentes["reviews_alertas"]
    conteudo = copy.deepcopy(conteudo)
    conteudo["padrao_recorrente"]["limiar_casos"] = limiar_casos
    viva.aplicar("reviews_alertas", conteudo, "teste")


# ------------------------------------------------------------------------------- varredura
def test_a_varredura_abre_os_casos_e_eles_aparecem_na_caixa_de_entrada(montar: Any) -> None:
    ligado = montar()
    antes = ligado.casos()
    assert antes.status == 200 and antes.json()["total"] == 0
    resultado = ligado.reviews.varrer_dia(DATA_REFERENCIA)
    assert (resultado.eventos, resultado.falhas) == (1, 0)
    lista = ligado.casos()
    assert lista.status == 200, lista.corpo
    corpo = lista.json()
    assert corpo["total"] == 6
    assert len(corpo["itens"]) == 6
    for card in corpo["itens"]:
        assert erros_de_esquema("esquema_card/card.json", card) == []
        assert card["tipo"] == "review_caso" and card["seller_id"] == SELLER
        assert card["data_referencia"] == DATA_REFERENCIA.isoformat()
        assert card["modo_simulado"] is True
        assert [e["etapa"] for e in card["trilha"]] == ["S1", "S2", "S3", "S4", "S5", "S6", "S7"]
        assert card["corpo"]["tipo"] == "atraso" and card["corpo"]["modo"] == "proativo"
        assert card["corpo"]["rascunho"]["status"] == "proposto"
        assert card["corpo"]["contato"] == {"opt_in": True, "bloqueio": None}
        assert "aprovar" in card["acoes_permitidas"]
        assert card["corpo"]["tempos"]["aberto_ha_dias"] == 0


def test_uma_segunda_varredura_da_mesma_data_nao_abre_caso_de_novo(montar: Any) -> None:
    ligado = montar()
    ligado.reviews.varrer_dia(DATA_REFERENCIA)
    ids = sorted(c["card_id"] for c in ligado.casos().json()["itens"])
    ligado.reviews.varrer_dia(DATA_REFERENCIA)
    assert sorted(c["card_id"] for c in ligado.casos().json()["itens"]) == ids


def test_o_caso_aberto_traz_o_detalhe_e_o_log_nao_leva_o_pseudonimo(montar: Any) -> None:
    ligado = montar()
    ligado.reviews.varrer_dia(DATA_REFERENCIA)
    caso_id = ligado.casos().json()["itens"][0]["corpo"]["caso_id"]
    detalhe = ligado.cliente.get(f"{CASOS}/{caso_id}", cabecalhos=CABECALHO_SELLER)
    assert detalhe.status == 200 and detalhe.json()["corpo"]["caso_id"] == caso_id
    registro = repr(ligado.app.state.log.consultar())
    assert "cp1_" not in registro
    assert {"caso_aberto", "execucao_concluida"} <= {
        e.evento for e in ligado.app.state.log.consultar()
    }


def test_os_filtros_da_caixa_funcionam_sobre_os_casos_abertos(montar: Any) -> None:
    ligado = montar()
    ligado.reviews.varrer_dia(DATA_REFERENCIA)
    assert ligado.casos(severidade="baixa").json()["total"] == 6
    assert ligado.casos(severidade="alta").json()["total"] == 0
    assert ligado.casos(status="escalado").json()["total"] == 0
    assert ligado.casos(tipo="atraso", status="aberto").json()["total"] == 6


# ------------------------------------------------------------------------------- padrão
def test_o_padrao_recorrente_gera_item_na_fila_de_analise_humana(montar: Any) -> None:
    ligado = montar()
    resultado = ligado.reviews.varrer_dia(DATA_REFERENCIA)
    assert resultado.padroes_emitidos == 3  # seller, uf e categoria
    itens = ligado.reviews.fila.listar("pendente")
    assert sorted(i.sinal["payload"]["dimensao"] for i in itens) == ["categoria", "seller", "uf"]
    assert all(i.sinal["payload"]["contagem"] == 6 for i in itens)
    assert all("cliente_pseudo" not in i.sinal["payload"] for i in itens)
    # Req 20.7: o padrão só vai à Fila, e a varredura de novo não o reemite (R-10).
    de_novo = ligado.reviews.varrer_dia(DATA_REFERENCIA)
    assert (de_novo.padroes_emitidos, de_novo.padroes_suprimidos) == (0, 3)
    assert len(ligado.reviews.fila.listar("pendente")) == 3


def test_o_limiar_do_padrao_muda_com_a_configuracao_sem_reiniciar(montar: Any) -> None:
    ligado = montar()
    _alterar_limiar(ligado, 7)
    sem_padrao = ligado.reviews.varrer_dia(DATA_REFERENCIA)
    assert sem_padrao.padroes_emitidos == 0
    assert ligado.reviews.fila.listar() == []
    _alterar_limiar(ligado, 5)  # Recarga_Quente: o ponteiro troca e a próxima varredura lê o novo
    com_padrao = ligado.reviews.varrer_dia(DATA_REFERENCIA)
    assert com_padrao.padroes_emitidos == 3
    assert len(ligado.reviews.fila.listar("pendente")) == 3


def test_poucos_casos_nao_geram_padrao(montar: Any) -> None:
    ligado = montar(atrasados=4, no_prazo=6)
    resultado = ligado.reviews.varrer_dia(DATA_REFERENCIA)
    assert resultado.padroes_emitidos == 0 and ligado.reviews.fila.listar() == []
    assert ligado.casos().json()["total"] == 4


# ------------------------------------------------------------------------------- ações
def _primeiro_card(ligado: Ligado) -> dict[str, Any]:
    ligado.reviews.varrer_dia(DATA_REFERENCIA)
    card: dict[str, Any] = ligado.casos().json()["itens"][0]
    return card


def test_editar_com_termo_agressivo_reprova_com_422_tom_agressivo(montar: Any) -> None:
    ligado = montar()
    card = _primeiro_card(ligado)
    r = ligado.agir(
        card,
        "editar",
        "7a0c0001-0000-4000-8000-000000000001",
        {"texto_editado": "Isso é um absurdo, mas vamos resolver o seu pedido."},
    )
    assert r.status == 422, r.corpo
    erro = r.json()
    assert erro["codigo"] == "VALIDACAO_TEXTO"
    assert "tom_agressivo" in {d["motivo"] for d in erro["detalhes"]}
    assert "absurdo" not in r.corpo.decode()
    assert ligado.casos().json()["itens"][0]["versao_card"] == card["versao_card"]


def test_editar_com_texto_valido_e_aceito_e_o_card_vira_editado(montar: Any) -> None:
    ligado = montar()
    card = _primeiro_card(ligado)
    r = ligado.agir(
        card,
        "editar",
        "7a0c0001-0000-4000-8000-000000000002",
        {
            "texto_editado": (
                "Olá, estamos acompanhando o seu pedido com atenção e agradecemos a paciência."
            )
        },
    )
    assert r.status == 200, r.corpo
    novo = r.json()["card"]
    assert erros_de_esquema("esquema_card/card.json", novo) == []
    assert novo["corpo"]["rascunho"]["status"] == "editado"


def test_aprovar_depois_de_um_opt_out_gravado_fora_do_card_da_422_contato_bloqueado(
    montar: Any,
) -> None:
    ligado = montar()
    card = _primeiro_card(ligado)
    assert "aprovar" in card["acoes_permitidas"]  # o Card ainda não sabe do opt-out
    registrar_opt_out(
        ligado.con.cursor(),
        card["corpo"]["cliente_pseudo"],
        datetime(2018, 8, 29, 13, tzinfo=UTC),
        "cliente",
        "teste",
        CHAVE_ID,
    )
    r = ligado.agir(card, "aprovar", "7a0c0001-0000-4000-8000-000000000003")
    assert r.status == 422, r.corpo
    erro = r.json()
    assert erro["codigo"] == "ACAO_NAO_PERMITIDA"
    assert {d["motivo"] for d in erro["detalhes"]} == {"contato_bloqueado"}
    depois = ligado.cliente.get(f"{CASOS}/{card['corpo']['caso_id']}", cabecalhos=CABECALHO_SELLER)
    assert depois.json()["versao_card"] == card["versao_card"]
    assert depois.json()["corpo"]["tempos"]["primeira_resposta_em"] is None


def test_aprovar_com_contato_liberado_registra_a_primeira_resposta(montar: Any) -> None:
    ligado = montar()
    card = _primeiro_card(ligado)
    r = ligado.agir(card, "aprovar", "7a0c0001-0000-4000-8000-000000000004")
    assert r.status == 200, r.corpo
    assert r.json()["card"]["corpo"]["rascunho"]["status"] == "aprovado"
    linha = (
        ligado.con.cursor()
        .execute(
            "SELECT primeira_resposta_em FROM estado.caso_review WHERE id = ?",
            [card["corpo"]["caso_id"]],
        )
        .fetchone()
    )
    assert linha is not None and linha[0] is not None


def test_o_pedido_de_opt_out_grava_em_opt_out_e_bloqueia_o_contato(montar: Any) -> None:
    ligado = montar()
    card = _primeiro_card(ligado)
    r = ligado.agir(card, "registrar_pedido_opt_out", "7a0c0001-0000-4000-8000-000000000005")
    assert r.status == 200, r.corpo
    assert r.json()["card"]["corpo"]["contato"]["bloqueio"] == "opt_out"
    total = ligado.con.cursor().execute("SELECT count(*) FROM estado.opt_out").fetchone()
    assert total is not None and total[0] == 1


def test_gerar_rascunho_depois_de_rejeitar_cria_a_versao_2(montar: Any) -> None:
    ligado = montar()
    card = _primeiro_card(ligado)
    rejeitado = ligado.agir(card, "rejeitar", "7a0c0001-0000-4000-8000-000000000006")
    assert rejeitado.status == 200, rejeitado.corpo
    caso_id = card["corpo"]["caso_id"]
    r = ligado.cliente.post(f"{CASOS}/{caso_id}/rascunhos", cabecalhos=CABECALHO_SELLER)
    assert r.status == 201, r.corpo
    rascunho = r.json()["corpo"]["rascunho"]
    assert rascunho["versao"] == 2 and rascunho["status"] == "proposto"
    assert erros_de_esquema("esquema_card/card.json", r.json()) == []


def test_gerar_rascunho_com_opt_out_gravado_fora_do_card_e_recusado(montar: Any) -> None:
    ligado = montar()
    card = _primeiro_card(ligado)
    ligado.agir(card, "rejeitar", "7a0c0001-0000-4000-8000-000000000007")
    registrar_opt_out(
        ligado.con.cursor(),
        card["corpo"]["cliente_pseudo"],
        datetime(2018, 8, 29, 13, tzinfo=UTC),
        "cliente",
        "teste",
        CHAVE_ID,
    )
    r = ligado.cliente.post(
        f"{CASOS}/{card['corpo']['caso_id']}/rascunhos", cabecalhos=CABECALHO_SELLER
    )
    assert r.status == 422, r.corpo
    assert {d["motivo"] for d in r.json()["detalhes"]} == {"contato_bloqueado"}


# ------------------------------------------------------------------------------- contato
def test_sem_opt_in_o_caso_abre_sem_rascunho_e_sem_aprovar(montar: Any) -> None:
    ligado = montar(com_optin=False)
    ligado.reviews.varrer_dia(DATA_REFERENCIA)
    card = ligado.casos().json()["itens"][0]
    assert card["corpo"]["contato"] == {"opt_in": False, "bloqueio": "sem_opt_in"}
    assert "rascunho" not in card["corpo"]
    assert "aprovar" not in card["acoes_permitidas"]
    por_etapa = {e["etapa"]: e for e in card["trilha"]}
    assert (por_etapa["S6"]["status"], por_etapa["S6"]["motivo"]) == ("pulado", "contato_bloqueado")
    assert erros_de_esquema("esquema_card/card.json", card) == []


# ------------------------------------------------------------------------------- privacidade
def test_card_com_email_no_texto_nao_sai_pela_caixa_de_entrada(montar: Any) -> None:
    """Achado de seguranca-lgpd: a caixa valida esquema e PII antes de entregar o Card."""
    ligado = montar()
    ligado.reviews.varrer_dia(DATA_REFERENCIA)
    card = ligado.cards.listar(tipo="review_caso")[0]
    card["corpo"]["mensagem_cliente"] = "Falem com maria@example.com sobre o pedido."
    ligado.cards.salvar(card)
    lista = ligado.casos()
    assert lista.status == 200
    assert len(lista.json()["itens"]) == 5 and lista.json()["total"] == 6
    assert "maria@example.com" not in lista.corpo.decode()
    detalhe = ligado.cliente.get(f"{CASOS}/{card['corpo']['caso_id']}", cabecalhos=CABECALHO_SELLER)
    assert detalhe.status == 500 and detalhe.json()["codigo"] == "CARD_INVALIDO"
    assert "maria@example.com" not in detalhe.corpo.decode()


def test_o_seller_nao_ve_o_caso_de_outro_seller(montar: Any) -> None:
    ligado = montar()
    ligado.reviews.varrer_dia(DATA_REFERENCIA)
    caso_id = ligado.casos().json()["itens"][0]["corpo"]["caso_id"]
    r = ClienteAsgi(
        composicao.criar_app(
            ambiente="demo",
            auth_modo="simulado",
            log=ligado.app.state.log,
            sellers_demo=["outro"],
            servico_casos=ligado.reviews.casos,
        )
    ).get(f"{CASOS}/{caso_id}", cabecalhos={"X-Demo-Usuario": "seller:outro"})
    assert r.status == 404


def test_o_pseudonimo_do_caso_e_o_da_visao_e_nao_aparece_fora_do_card(montar: Any) -> None:
    ligado = montar()
    ligado.reviews.varrer_dia(DATA_REFERENCIA)
    pseudonimos = {c["corpo"]["cliente_pseudo"] for c in ligado.casos().json()["itens"]}
    assert pseudonimos == {pseudo(n) for n in range(6)}
    assert not any(p in repr(ligado.reviews.fila.listar()) for p in pseudonimos)


def test_a_data_do_dia_e_a_data_referencia_e_nao_o_relogio(montar: Any) -> None:
    ligado = montar()
    resultado = ligado.reviews.varrer_dia(DATA_REFERENCIA)
    assert resultado.data_referencia == DATA_REFERENCIA == date(2018, 8, 29)
