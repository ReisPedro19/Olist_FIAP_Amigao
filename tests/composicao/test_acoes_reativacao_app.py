"""Ações da Reativação ligadas na aplicação, sobre o Estado DuckDB (tarefa 20.3; ADR-008;
Req 19.11, 19.16, 19.17, 20.12, 21.4, 21.8, 22.11, 43.10; R-13, R-16, R-17).

O Serviço vem de ``montar_servico_acoes`` com ``montar_efeitos_reativacao_da_app`` (uma transação
por ação) e o validador de texto da aplicação (S6). A conexão é a de ``tests/dados/estado_util``:
``sinteticos_optin``, ``pseudonimo_meta`` e o Estado migrado em memória. ``app_do_ambiente`` é
exercitada no fim, com a Carga num arquivo e o Estado em disco. Sem rede, sem credenciais e com a
Data_Referencia e o instante injetados.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb
import pytest

from olist.agentes.reativacao.s3_agendador import contar_no_mes
from olist.agentes.reviews.s7_validador import ConfigValidadorReview
from olist.api.app import criar_app
from olist.composicao import app_do_ambiente
from olist.composicao.acoes import montar_servico_acoes, montar_validador_texto
from olist.composicao.reativacao_app import (
    montar_contador_mensagens_reativacao,
    montar_efeitos_reativacao_da_app,
)
from olist.dados.estado import ErroMensagemReativacao, chaves_do_estado
from olist.nucleo.acoes import ErroAcao, PedidoAcao, RepositorioCardsEmMemoria
from olist.nucleo.estados_card import PayloadAcao
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.api.ambiente_acoes import CAMINHO, EspiaoDeEnvio
from tests.api.cliente_asgi import ClienteAsgi
from tests.api.contratos import erros_de_esquema
from tests.dados.estado_util import CHAVE_ID, abrir, inserir_grupo, inserir_mensagem
from tests.nucleo.apoio_reativacao import CONFIG_S6, SELLER, card_da_reativacao, pseudo

INSTANTE = datetime(2018, 8, 21, 15, 0, tzinfo=UTC)
DATA = date(2018, 8, 21)
LIBERADO = pseudo(1)
OUTRO = pseudo(2)
CONTROLE = pseudo(3)
SEM_OPT_IN = pseudo(4)  # tratamento sem Opt_In: fora de ``sinteticos_optin``
TEXTO_LIMPO = "Olá, separamos uma sugestão de cama, mesa e banho para a sua próxima compra."
COM_PII = TEXTO_LIMPO + " Fale comigo em ana@exemplo.com."
ATOR = {"usuario_id": f"seller:{SELLER}", "papel": "seller"}
CABECALHOS = {"X-Demo-Usuario": f"seller:{SELLER}"}


@pytest.fixture
def con() -> Iterator[duckdb.DuckDBPyConnection]:
    c = abrir([LIBERADO, OUTRO, CONTROLE])
    inserir_grupo(c, CONTROLE, date(2018, 8, 1))
    yield c
    c.close()


class Mundo:
    def __init__(self, con: duckdb.DuckDBPyConnection, cards: list[dict[str, Any]]) -> None:
        self.con = con
        self.repo_log = RepositorioLogEmMemoria()
        log = LogEstruturado(self.repo_log, relogio=lambda: INSTANTE)
        self.cards = RepositorioCardsEmMemoria(cards)
        self.servico = montar_servico_acoes(
            log=log,
            repositorio_cards=self.cards,
            correlacao=lambda: "c-20-3",
            instante=lambda: INSTANTE,
            validador_texto=montar_validador_texto(ConfigValidadorReview(), CONFIG_S6),
            efeitos_reativacao=montar_efeitos_reativacao_da_app(
                con=con,
                log=log,
                config_validador=CONFIG_S6,
                validade_reclamacao_dias=lambda: 30,
                ambiente="demo",
                data_referencia=lambda: DATA,
                relogio=lambda: INSTANTE,
            ),
        )
        self._n = 0

    def agir(
        self, card_id: str, tipo: str, *, texto: str | None = None, versao: int | None = None,
        id_acao: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        atual = self.cards.obter(card_id)
        assert atual is not None
        self._n += 1
        pedido = PedidoAcao(
            id_acao=id_acao or f"3f1c2d54-8a7e-4b0e-9d6a-{self._n:012d}",
            tipo=tipo,
            card_id=card_id,
            versao_card=int(atual["versao_card"]) if versao is None else versao,
            payload=PayloadAcao(texto_editado=texto),
            usuario_id=f"seller:{SELLER}",
            seller_id=SELLER,
            correlacao="c-20-3",
        )
        return self.servico.registrar(pedido)

    def linhas(self) -> list[tuple[Any, ...]]:
        return [
            tuple(r)
            for r in self.con.execute(
                "SELECT card_id, cliente_pseudo, chave_id, estado, texto_aprovado, aprovada_em, "
                "data_referencia FROM estado.reativacao_mensagem ORDER BY card_id"
            ).fetchall()
        ]

    def opt_outs(self) -> list[tuple[Any, ...]]:
        return [
            tuple(r)
            for r in self.con.execute(
                "SELECT cliente_pseudo, chave_id, origem, responsavel FROM estado.opt_out"
            ).fetchall()
        ]

    def entradas(self, evento: str) -> list[Any]:
        return [e for e in self.repo_log.consultar() if e.evento == evento]


def _mundo(con: duckdb.DuckDBPyConnection, *cards: dict[str, Any]) -> Mundo:
    return Mundo(con, list(cards))


def _codigo(erro: pytest.ExceptionInfo[ErroAcao]) -> tuple[str, list[str]]:
    return erro.value.codigo.value, [str(d.get("motivo")) for d in erro.value.detalhes]


# --------------------------------------------------------------------------- caminho feliz
def test_aprovar_e_confirmar_gravam_a_mensagem_e_o_log_do_reviews(
    con: duckdb.DuckDBPyConnection,
) -> None:
    card = card_da_reativacao("r1", LIBERADO)
    mundo = _mundo(con, card)
    espiao = EspiaoDeEnvio()
    with espiao.ativo():
        resposta = mundo.agir("r1", "aprovar")
        assert resposta["card"]["estado"] == "aprovada"
        assert resposta["card"]["acoes_permitidas"][:2] == [
            "confirmar_reativacao",
            "registrar_pedido_opt_out",
        ]
        texto = card["corpo"]["mensagem"]["texto"]
        assert mundo.linhas() == [
            ("r1", LIBERADO, CHAVE_ID, "aprovada", texto, DATA, date(2018, 8, 20))
        ]
        mundo.agir("r1", "confirmar_reativacao")
    assert espiao.chamadas == []  # Req 19.11, 48.9: nada sai para o cliente
    assert mundo.linhas()[0][3] == "contato_confirmado"
    assert CHAVE_ID in chaves_do_estado(con)
    # Req 19.17, 43.6: a decisão vai ao Log_Estruturado com o ator e sem o texto.
    acoes = mundo.entradas("acao_registrada")
    assert [e.acao["tipo"] for e in acoes] == ["aprovar", "confirmar_reativacao"]
    assert acoes[0].acao["estado_mensagem"] == "aprovada"
    assert texto not in repr([e.acao for e in acoes])
    # Req 20.12: a reativação confirmada entra no log do Reviews + Alertas.
    (reviews,) = mundo.entradas("reativacao_confirmada")
    assert reviews.agente == "reviews_alertas"
    assert reviews.detalhes["cliente_pseudo"] == LIBERADO
    assert reviews.detalhes["mensagem_id"] == "msg-r1"


def test_editar_e_rejeitar(con: duckdb.DuckDBPyConnection) -> None:
    mundo = _mundo(con, card_da_reativacao("r1", LIBERADO), card_da_reativacao("r2", OUTRO))
    novo = mundo.agir("r1", "editar", texto=f"  {TEXTO_LIMPO} ")
    assert novo["card"]["corpo"]["mensagem"]["texto"] == TEXTO_LIMPO
    assert novo["card"]["estado"] == "sugerida"
    mundo.agir("r2", "rejeitar")
    assert [(r[0], r[3], r[4], r[5]) for r in mundo.linhas()] == [
        ("r1", "sugerida", None, None),
        ("r2", "rejeitada", None, None),
    ]
    # Aprovar depois de editar grava o texto editado, revalidado no S6.
    mundo.agir("r1", "aprovar")
    assert mundo.linhas()[0][3:6] == ("aprovada", TEXTO_LIMPO, DATA)


def test_o_s3_conta_a_mensagem_aprovada_no_mes_da_aprovacao(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """R-17: a porta do S3 lê ``reativacao_mensagem``. 31/ago conta; 01/set não."""
    mundo = _mundo(con, card_da_reativacao("r1", LIBERADO), card_da_reativacao("r2", OUTRO))
    mundo.agir("r1", "aprovar")
    mundo.agir("r2", "rejeitar")
    contador = montar_contador_mensagens_reativacao(con)
    em_agosto = contar_no_mes(
        contador.mensagens({LIBERADO, OUTRO}, inicio=date(2018, 8, 1), fim=date(2018, 8, 31)),
        data_referencia=date(2018, 8, 31),
    )
    em_setembro = contar_no_mes(
        contador.mensagens({LIBERADO, OUTRO}, inicio=date(2018, 9, 1), fim=date(2018, 9, 1)),
        data_referencia=date(2018, 9, 1),
    )
    assert (em_agosto, em_setembro) == ({LIBERADO: 1}, {})


# --------------------------------------------------------------------------------- opt-out
def test_opt_out_grava_revoga_o_opt_in_e_bloqueia_a_proxima_sugestao(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """Req 21.4, 21.8: ``opt_out`` com ``origem = cliente`` e ``v_politica_contato`` bloqueada."""
    mundo = _mundo(con, card_da_reativacao("r1", LIBERADO), card_da_reativacao("r2", LIBERADO))
    resposta = mundo.agir("r1", "registrar_pedido_opt_out")
    assert resposta["card"]["estado"] == "rejeitada"
    assert mundo.opt_outs() == [(LIBERADO, CHAVE_ID, "cliente", SELLER)]
    politica = con.execute(
        "SELECT opt_in, opt_out FROM v_politica_contato WHERE cliente_pseudo = ?", [LIBERADO]
    ).fetchone()
    assert politica == (False, True)
    assert mundo.entradas("acao_registrada")[0].acao["opt_out_origem"] == "cliente"
    antes = mundo.linhas()
    with pytest.raises(ErroAcao) as erro:
        mundo.agir("r2", "aprovar")
    assert _codigo(erro) == ("ACAO_NAO_PERMITIDA", ["contato_bloqueado"])
    assert mundo.linhas() == antes


def test_opt_out_de_mensagem_aprovada_anula_o_texto_e_a_confirmacao_e_marcada(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """X3 e X4 da revisão de segurança: o opt-out que leva a linha a ``rejeitada`` anula
    ``texto_aprovado`` no armazém. A confirmação de outro Card depois do opt-out é aceita e marcada
    com ``contato_apos_opt_out`` em ``acao_registrada``."""
    mundo = _mundo(
        con,
        card_da_reativacao("r1", LIBERADO),
        card_da_reativacao("r2", LIBERADO),
        card_da_reativacao("r3", OUTRO),
    )
    mundo.agir("r1", "aprovar")
    mundo.agir("r2", "aprovar")
    mundo.agir("r3", "aprovar")
    mundo.agir("r3", "confirmar_reativacao")
    mundo.agir("r1", "registrar_pedido_opt_out")
    mundo.agir("r2", "confirmar_reativacao")
    linhas = {r[0]: r for r in mundo.linhas()}
    assert linhas["r1"][3:6] == ("rejeitada", None, DATA)
    assert linhas["r2"][3] == "contato_confirmado" and linhas["r2"][4] is not None
    registradas = [e.acao for e in mundo.entradas("acao_registrada")]
    confirmacoes = [a for a in registradas if a["tipo"] == "confirmar_reativacao"]
    assert [(a["card_id"], a["contato_apos_opt_out"]) for a in confirmacoes] == [
        ("r3", False),
        ("r2", True),
    ]


def test_opt_out_e_mensagem_na_mesma_transacao(con: duckdb.DuckDBPyConnection) -> None:
    """Se a gravação da mensagem falha, o ``opt_out`` também não fica (``em_transacao``)."""
    inserir_mensagem(con, "r1", OUTRO, date(2018, 8, 20), estado="sugerida", texto_aprovado=None)
    mundo = _mundo(con, card_da_reativacao("r1", LIBERADO))  # Card r1 já é de outro cliente
    with pytest.raises(ErroMensagemReativacao):
        mundo.agir("r1", "registrar_pedido_opt_out")
    assert mundo.opt_outs() == []
    card = mundo.cards.obter("r1")
    assert card is not None and card["estado"] == "sugerida"
    assert mundo.entradas("acao_registrada") == []


# --------------------------------------------------------------------------- Grupo_Controle
def test_cliente_do_controle_e_recusado_e_o_opt_out_vale(con: duckdb.DuckDBPyConnection) -> None:
    """R-16, Req 22.11: nenhuma mensagem para o controle. O opt-out é direito do cliente."""
    mundo = _mundo(con, card_da_reativacao("r1", CONTROLE))
    with pytest.raises(ErroAcao) as erro:
        mundo.agir("r1", "aprovar")
    assert _codigo(erro) == ("ACAO_NAO_PERMITIDA", ["contato_bloqueado"])
    assert "controle" not in erro.value.mensagem.lower()  # o seller não vê o grupo
    mundo.agir("r1", "registrar_pedido_opt_out")
    assert mundo.linhas() == []
    assert [r[0] for r in mundo.opt_outs()] == [CONTROLE]


def _app(mundo: Mundo) -> ClienteAsgi:
    app = criar_app(
        ambiente="demo",
        auth_modo="simulado",
        log=LogEstruturado(RepositorioLogEmMemoria(), relogio=lambda: INSTANTE),
        sellers_demo=[SELLER],
    )
    app.state.servico_acoes = mundo.servico
    return ClienteAsgi(app)


def _post(cliente: ClienteAsgi, card_id: str, tipo: str, payload: dict[str, str]) -> Any:
    return cliente.post(
        CAMINHO,
        json_corpo={
            "id_acao": "3f1c2d54-8a7e-4b0e-9d6a-000000000001",
            "tipo": tipo,
            "card_id": card_id,
            "versao_card": 3,
            "payload": payload,
            "ator": dict(ATOR),
        },
        cabecalhos=CABECALHOS,
    )


def _sem_cliente(corpo: bytes, cliente_pseudo: str) -> Any:
    """Corpo da resposta com o pseudônimo trocado e sem a ``correlacao`` (única por requisição)."""
    documento = json.loads(corpo.decode("utf-8").replace(cliente_pseudo, "<cliente>"))
    if isinstance(documento, dict):
        documento.pop("correlacao", None)
    return documento


@pytest.mark.parametrize(
    ("tipo", "payload"),
    [
        ("aprovar", {}),
        ("editar", {"texto_editado": TEXTO_LIMPO}),
        ("rejeitar", {}),
        ("confirmar_reativacao", {}),
    ],
)
def test_controle_responde_pela_api_como_o_tratamento_sem_opt_in(
    con: duckdb.DuckDBPyConnection, tipo: str, payload: dict[str, str]
) -> None:
    """R-16, Req 22.11, RA-P6 (X1 da revisão de segurança): pela API, o controle (com Opt_In) e o
    tratamento sem Opt_In recebem o mesmo status e o mesmo corpo nas quatro ações. Nada é gravado
    para o controle (nem mensagem nem log do Reviews); só ``grupo_controle_contaminado``."""
    estado = "aprovada" if tipo == "confirmar_reativacao" else "sugerida"
    tratamento = _mundo(con, card_da_reativacao("rc", SEM_OPT_IN, estado=estado))
    controle = _mundo(con, card_da_reativacao("rc", CONTROLE, estado=estado))
    r_tratamento = _post(_app(tratamento), "rc", tipo, payload)
    linhas_do_tratamento = tratamento.linhas()
    r_controle = _post(_app(controle), "rc", tipo, payload)
    assert r_controle.status == r_tratamento.status
    assert r_controle.status == (422 if tipo in {"aprovar", "editar"} else 200)
    assert _sem_cliente(r_controle.corpo, CONTROLE) == _sem_cliente(r_tratamento.corpo, SEM_OPT_IN)
    if r_controle.status == 422:
        assert r_controle.json()["detalhes"] == [{"campo": "tipo", "motivo": "contato_bloqueado"}]
    assert "controle" not in r_controle.corpo.decode("utf-8").lower()
    # Nada do controle no Estado nem no log do Reviews.
    assert controle.linhas() == linhas_do_tratamento  # a ação do controle não gravou linha
    assert CONTROLE not in repr(controle.linhas())
    assert controle.entradas("reativacao_confirmada") == []
    assert len(tratamento.entradas("reativacao_confirmada")) == (tipo == "confirmar_reativacao")
    (contaminacao,) = controle.entradas("grupo_controle_contaminado")
    assert contaminacao.agente == "reativacao"
    assert contaminacao.detalhes["cliente_pseudo"] == CONTROLE
    assert contaminacao.detalhes["acao"] == tipo
    assert tratamento.entradas("grupo_controle_contaminado") == []
    # O ``acao_registrada`` do aceite é o mesmo nos dois grupos (o log não muda o Painel).
    assert [e.acao for e in controle.entradas("acao_registrada")] == [
        e.acao for e in tratamento.entradas("acao_registrada")
    ]


def test_o_armazem_recusa_o_controle_mesmo_sem_o_efeito(con: duckdb.DuckDBPyConnection) -> None:
    from olist.dados.estado import ArmazemReativacaoMensagem

    with pytest.raises(ErroMensagemReativacao) as erro:
        ArmazemReativacaoMensagem(con).registrar(
            card_id="r9",
            mensagem_id="m9",
            seller_id=SELLER,
            cliente_pseudo=CONTROLE,
            chave_id=CHAVE_ID,
            estado="sugerida",
            texto_aprovado=None,
            aprovada_em=None,
            data_referencia=DATA,
        )
    assert CONTROLE not in str(erro.value)
    assert _mundo(con).linhas() == []


# ------------------------------------------------------------------------ contrato de ações
def test_409_422_e_idempotencia(con: duckdb.DuckDBPyConnection) -> None:
    mundo = _mundo(con, card_da_reativacao("r1", LIBERADO))
    with pytest.raises(ErroAcao) as erro:
        mundo.agir("r1", "aprovar", versao=2)
    assert _codigo(erro) == ("CONFLITO_VERSAO", ["versao_desatualizada"])
    with pytest.raises(ErroAcao) as erro:
        mundo.agir("r1", "confirmar_reativacao")  # ``sugerida`` não confirma
    assert _codigo(erro) == ("ACAO_NAO_PERMITIDA", ["fora_de_acoes_permitidas"])
    assert mundo.linhas() == []
    id_acao = "3f1c2d54-8a7e-4b0e-9d6a-00000000aaaa"
    primeira = mundo.agir("r1", "registrar_pedido_opt_out", id_acao=id_acao)
    # Reenvio com a versão exibida antes: mesma resposta, sem novo efeito nem nova entrada.
    segunda = mundo.agir("r1", "registrar_pedido_opt_out", id_acao=id_acao, versao=3)
    assert segunda == primeira
    assert len(mundo.opt_outs()) == 1 and len(mundo.entradas("acao_registrada")) == 1
    with pytest.raises(ErroAcao) as erro:
        mundo.agir("r1", "rejeitar", id_acao=id_acao)
    assert _codigo(erro) == ("ACAO_NAO_PERMITIDA", ["id_acao_reutilizado"])


def test_texto_editado_reprovado_no_s6_da_422_e_nada_muda(con: duckdb.DuckDBPyConnection) -> None:
    """R-13, Req 43.10: ``editar`` e ``aprovar`` com texto passam pelo S6 antes do efeito."""
    card = card_da_reativacao("r1", LIBERADO)
    mundo = _mundo(con, card)
    for tipo in ("editar", "aprovar"):
        with pytest.raises(ErroAcao) as erro:
            mundo.agir("r1", tipo, texto=COM_PII)
        assert _codigo(erro) == ("VALIDACAO_TEXTO", ["pii", "url_nao_autorizada"])
        assert "ana@" not in repr(erro.value.detalhes)
    assert mundo.cards.obter("r1") == card
    assert mundo.linhas() == [] and mundo.entradas("acao_registrada") == []


def test_aprovar_mensagem_do_card_que_reprova_no_s6_da_422(con: duckdb.DuckDBPyConnection) -> None:
    """Req 19.16: o exemplo do contrato (cupom 10% com piso 5) reprova com ``cupom_divergente``."""
    card = card_da_reativacao("r1", LIBERADO, piso=5)
    mundo = _mundo(con, card)
    with pytest.raises(ErroAcao) as erro:
        mundo.agir("r1", "aprovar")
    assert _codigo(erro) == ("VALIDACAO_TEXTO", ["cupom_divergente"])
    assert mundo.cards.obter("r1") == card and mundo.linhas() == []


def test_post_acoes_aprovar_e_422_pela_api(con: duckdb.DuckDBPyConnection) -> None:
    mundo = _mundo(con, card_da_reativacao("r1", LIBERADO), card_da_reativacao("r2", OUTRO))
    app = criar_app(
        ambiente="demo",
        auth_modo="simulado",
        log=LogEstruturado(RepositorioLogEmMemoria(), relogio=lambda: INSTANTE),
        sellers_demo=[SELLER],
    )
    app.state.servico_acoes = mundo.servico
    cliente = ClienteAsgi(app)

    def post(card_id: str, tipo: str, n: int, payload: dict[str, str]) -> Any:
        return cliente.post(
            CAMINHO,
            json_corpo={
                "id_acao": f"3f1c2d54-8a7e-4b0e-9d6a-{n:012d}",
                "tipo": tipo,
                "card_id": card_id,
                "versao_card": 3,
                "payload": payload,
                "ator": dict(ATOR),
            },
            cabecalhos=CABECALHOS,
        )

    ok = post("r1", "aprovar", 1, {})
    assert ok.status == 200, ok.corpo
    assert erros_de_esquema("esquema_card/card.json", ok.json()["card"]) == []
    recusa = post("r2", "editar", 2, {"texto_editado": COM_PII})
    assert recusa.status == 422
    assert erros_de_esquema("erro.json", recusa.json()) == []
    assert recusa.json()["codigo"] == "VALIDACAO_TEXTO"
    assert "ana@" not in recusa.corpo.decode("utf-8")


# ------------------------------------------------------------------------ app_do_ambiente
@pytest.fixture
def ambiente(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    banco = tmp_path / "carga.duckdb"
    c = duckdb.connect(str(banco))
    c.execute("CREATE TABLE qualidade_carga (data_referencia DATE)")
    c.execute("INSERT INTO qualidade_carga VALUES (?)", [date(2018, 8, 29)])
    c.execute(
        "CREATE TABLE sinteticos_optin (cliente_pseudo VARCHAR, opt_in BOOLEAN, validade DATE)"
    )
    c.execute("INSERT INTO sinteticos_optin VALUES (?, true, ?)", [LIBERADO, date(2019, 1, 1)])
    c.execute("CREATE TABLE pseudonimo_meta (chave_id VARCHAR NOT NULL)")
    c.execute("INSERT INTO pseudonimo_meta VALUES (?)", [CHAVE_ID])
    c.close()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OLIST_BANCO", str(banco))
    monkeypatch.setenv("OLIST_ESTADO_DIR", str(tmp_path / "estado"))
    monkeypatch.setenv("OLIST_AMBIENTE", "demo")
    monkeypatch.setenv("OLIST_AUTH_MODO", "simulado")
    return tmp_path


def test_app_do_ambiente_liga_as_acoes_da_reativacao(
    ambiente: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A aplicação de produção grava a mensagem e o opt-out no Estado (lidos pela eliminação do
    Titular, a única rota que os conta) e registra a confirmação no log do Reviews."""
    import olist.composicao as composicao

    cards = RepositorioCardsEmMemoria(
        [card_da_reativacao("r1", LIBERADO), card_da_reativacao("r2", LIBERADO)]
    )
    monkeypatch.setattr(composicao, "RepositorioCardsEmMemoria", lambda: cards)
    app = app_do_ambiente([SELLER])
    cliente = ClienteAsgi(app)

    def post(card_id: str, tipo: str, n: int, versao: int) -> Any:
        return cliente.post(
            CAMINHO,
            json_corpo={
                "id_acao": f"3f1c2d54-8a7e-4b0e-9d6a-{n:012d}",
                "tipo": tipo,
                "card_id": card_id,
                "versao_card": versao,
                "payload": {},
                "ator": dict(ATOR),
            },
            cabecalhos=CABECALHOS,
        )

    espiao = EspiaoDeEnvio()
    with espiao.ativo():
        assert post("r1", "aprovar", 1, 3).status == 200
        assert post("r1", "confirmar_reativacao", 2, 4).status == 200
        assert post("r2", "registrar_pedido_opt_out", 3, 3).status == 200
        bloqueada = post("r1", "confirmar_reativacao", 4, 5)
    assert espiao.chamadas == []
    assert bloqueada.status == 422  # ``contato_confirmado`` é terminal
    (reviews,) = [e for e in app.state.log.consultar() if e.evento == "reativacao_confirmada"]
    assert reviews.detalhes["cliente_pseudo"] == LIBERADO
    eliminacao = cliente.post(
        f"/v1/admin/titulares/{LIBERADO}/eliminacao", cabecalhos={"X-Demo-Usuario": "admin-demo"}
    )
    assert eliminacao.status == 200
    anonimizados = eliminacao.json()["anonimizados"]
    assert (anonimizados["reativacao_mensagem"], anonimizados["opt_out"]) == (2, 1)
