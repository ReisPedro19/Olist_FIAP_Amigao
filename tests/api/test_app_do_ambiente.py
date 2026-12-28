"""``app_do_ambiente`` monta o serviço de eliminação sobre o Estado (achado 28; ADR-007).

Roda em ``tmp_path``, sem rede e sem data atual: a Data_Referencia vem de ``qualidade_carga``.
"""

from __future__ import annotations

import asyncio
import inspect
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import pytest

import olist.composicao as composicao
from olist.agentes.amigao.historico import HistoricoPadraoAmigao
from olist.api.app import criar_app
from olist.composicao import app_do_ambiente, montar_fabrica_emissor_descartado
from olist.dados.estado import ArmazemAnaliseRiscoAmigao, ErroEstadoAusente, ErroRegistroD9
from olist.nucleo.orquestrador import Envelope
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.api.apoio_amigao import formulario
from tests.api.cliente_asgi import ClienteAsgi
from tests.api.contratos import erros_de_esquema

PSEUDO = "cp1_" + "9f2c4b7a1d3e5f60a8b9c0d1e2f30415"
ADMIN = {"X-Demo-Usuario": "admin-demo"}


@pytest.fixture
def ambiente(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    banco = tmp_path / "carga.duckdb"
    con = duckdb.connect(str(banco))
    con.execute("CREATE TABLE qualidade_carga (data_referencia DATE)")
    con.execute("INSERT INTO qualidade_carga VALUES (?)", [date(2018, 8, 29)])
    con.execute(
        "CREATE TABLE sinteticos_optin (cliente_pseudo VARCHAR, opt_in BOOLEAN, validade DATE)"
    )
    con.execute("CREATE TABLE pseudonimo_meta (chave_id VARCHAR NOT NULL)")
    con.execute("INSERT INTO pseudonimo_meta VALUES ('0123456789ab')")
    con.close()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OLIST_BANCO", str(banco))
    monkeypatch.setenv("OLIST_ESTADO_DIR", str(tmp_path / "estado"))
    monkeypatch.setenv("OLIST_AMBIENTE", "demo")
    monkeypatch.setenv("OLIST_AUTH_MODO", "simulado")
    return tmp_path


def test_a_demo_cria_o_estado_e_a_eliminacao_responde_200(ambiente: Path) -> None:
    app = app_do_ambiente()
    assert (ambiente / "estado" / "olist_estado.duckdb").is_file()
    r = ClienteAsgi(app).post(f"/v1/admin/titulares/{PSEUDO}/eliminacao", cabecalhos=ADMIN)
    assert r.status == 200
    assert r.json()["data_referencia"] == "2018-08-29"
    assert PSEUDO not in r.corpo.decode()


def test_o_aviso_de_estado_novo_entra_no_log(ambiente: Path) -> None:
    app = app_do_ambiente()
    avisos = [e for e in app.state.log.consultar() if e.evento == "estado_aviso"]
    assert any("Estado criado do zero" in str(e.detalhes["mensagem"]) for e in avisos)


@pytest.mark.parametrize("amb", ["piloto", "expansao"])
def test_piloto_e_expansao_nao_sobem_sem_o_estado(
    ambiente: Path, monkeypatch: pytest.MonkeyPatch, amb: str
) -> None:
    monkeypatch.setenv("OLIST_AMBIENTE", amb)
    with pytest.raises((ErroEstadoAusente, ErroRegistroD9)):
        app_do_ambiente()
    assert not (ambiente / "estado").exists()


# ------------------------------------------------------------------ tudo ligado (ADR-008, regra 7)
#: Parâmetros de ``criar_app`` que a raiz ainda não liga, com o motivo. Quando a raiz ligar um
#: deles, o teste obriga a tirá-lo daqui. A 17.4 ligou ``servico_casos``, ``servico_rascunhos`` e
#: ``servico_reviews``. O FUM-1 a FUM-3 ligaram ``fontes_contexto``, ``fonte_eventos``,
#: ``servico_cards`` e ``catalogo_categorias``.
AINDA_NAO_LIGADOS: dict[str, str] = {}
#: Portas de ``criar_app`` fora dos prefixos ``servico_`` e ``fontes_`` que a raiz também liga.
OUTRAS_PORTAS = ("configuracao", "fonte_eventos", "catalogo_categorias")


def _exigidos_por_criar_app() -> list[str]:
    nomes = inspect.signature(criar_app).parameters
    return [n for n in nomes if n.startswith(("servico_", "fontes_")) or n in OUTRAS_PORTAS]


@pytest.fixture
def argumentos_de_criar_app(ambiente: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Sobe ``app_do_ambiente`` e devolve o que ela passou a ``criar_app``."""
    recebidos: dict[str, Any] = {}

    def espiar(**kwargs: Any) -> Any:
        recebidos.update(kwargs)
        return criar_app(**kwargs)

    monkeypatch.setattr(composicao, "criar_app", espiar)
    app_do_ambiente()
    return recebidos


def test_app_do_ambiente_liga_tudo_que_criar_app_aceita(
    argumentos_de_criar_app: dict[str, Any],
) -> None:
    """Um agente novo com ``servico_<agente>`` em ``criar_app`` e sem ligação na raiz derruba este
    teste: é a trava contra repetir o 500 do Amigão nas Sprints 4 a 6."""
    exigidos = _exigidos_por_criar_app()
    assert {
        "servico_eliminacao",
        "servico_amigao",
        "servico_acoes",
        "servico_casos",
        "servico_rascunhos",
        "servico_reviews",
        "servico_cards",
        "fontes_contexto",
        *OUTRAS_PORTAS,
    } <= set(exigidos)
    sem_valor = sorted(
        n for n in exigidos if n not in AINDA_NAO_LIGADOS and argumentos_de_criar_app.get(n) is None
    )
    assert not sem_valor, f"app_do_ambiente não liga: {sem_valor}"


def test_a_lista_de_pendencias_so_tem_o_que_ainda_nao_esta_ligado(
    argumentos_de_criar_app: dict[str, Any],
) -> None:
    exigidos = set(_exigidos_por_criar_app())
    assert set(AINDA_NAO_LIGADOS) <= exigidos, "parâmetro pendente que criar_app não aceita mais"
    ligados = sorted(n for n in AINDA_NAO_LIGADOS if argumentos_de_criar_app.get(n) is not None)
    assert not ligados, f"já ligados, tire de AINDA_NAO_LIGADOS: {ligados}"


# ------------------------------------------------------------------ rota do Amigão na app real
DATA_REFERENCIA = date(2018, 8, 29)
SELLER_DEMO = "seller_001"
CAB_SELLER = {"X-Demo-Usuario": f"seller:{SELLER_DEMO}"}
ANALISE = "/v1/agentes/amigao/analises"


def _criar_dados_do_amigao(banco: Path, *, atrasado: bool = False) -> None:
    """Base pequena com o formato da Base_Carga: tabelas de entrada e as visões ``v_amigao_*``.
    Com ``atrasado``, todo pedido tem atraso operacional e o risco do S4 sai ``alta``."""
    from olist.dados.visoes import ler_sql

    con = duckdb.connect(str(banco))
    con.execute("CREATE TABLE sellers (seller_id VARCHAR, seller_state VARCHAR)")
    con.execute("INSERT INTO sellers VALUES (?, 'SP')", [SELLER_DEMO])
    con.execute(
        "CREATE TABLE categoria_canonica "
        "(categoria_canonica VARCHAR, product_category_name VARCHAR, nome_exibicao VARCHAR)"
    )
    con.execute(
        "INSERT INTO categoria_canonica VALUES "
        "('cama_mesa_banho', 'cama_mesa_banho', 'Cama, mesa e banho')"
    )
    con.execute(
        "CREATE TABLE products (product_id VARCHAR, product_category_name VARCHAR, "
        "product_name_lenght INTEGER, product_description_lenght INTEGER, "
        "product_photos_qty INTEGER, product_weight_g INTEGER, product_length_cm INTEGER, "
        "product_height_cm INTEGER, product_width_cm INTEGER)"
    )
    con.execute(
        "CREATE TABLE orders (order_id VARCHAR, order_status VARCHAR, "
        "order_purchase_timestamp TIMESTAMP)"
    )
    con.execute(
        "CREATE TABLE order_items (order_id VARCHAR, order_item_id INTEGER, product_id VARCHAR, "
        "seller_id VARCHAR, price DECIMAL(10, 2), freight_value DECIMAL(10, 2))"
    )
    con.execute(
        "CREATE TABLE rota_pedido (order_id VARCHAR, seller_state VARCHAR, customer_state VARCHAR, "
        "order_status VARCHAR, order_purchase_timestamp TIMESTAMP, "
        "order_delivered_customer_date TIMESTAMP, order_estimated_delivery_date TIMESTAMP, "
        "prazo_dias DOUBLE, dias_diff INTEGER, atraso_operacional BOOLEAN, valido BOOLEAN)"
    )
    con.execute(
        "INSERT INTO products VALUES ('p1', 'cama_mesa_banho', 40, 300, 2, 1200, 40, 10, 30)"
    )
    inicio = datetime(2018, 8, 1, 10)
    for n in range(60):
        pedido = f"o{n:03d}"
        compra = inicio + timedelta(hours=11 * n)
        entrega = compra + timedelta(days=9)
        con.execute("INSERT INTO orders VALUES (?, 'delivered', ?)", [pedido, compra])
        con.execute(
            "INSERT INTO order_items VALUES (?, 1, 'p1', ?, ?, ?)",
            [pedido, SELLER_DEMO, 80 + n % 20, 15 + n % 7],
        )
        con.execute(
            "INSERT INTO rota_pedido VALUES (?, 'SP', ?, 'delivered', ?, ?, ?, 9.0, -3, ?, true)",
            [
                pedido,
                ("SP", "RJ", "MG")[n % 3],
                compra,
                entrega,
                entrega + timedelta(days=3),
                atrasado,
            ],
        )
    con.execute(ler_sql("visoes_amigao.sql"))
    con.close()


@pytest.fixture
def ambiente_amigao(ambiente: Path) -> Path:
    _criar_dados_do_amigao(ambiente / "carga.duckdb")
    return ambiente


def test_a_rota_do_amigao_responde_200_com_card_valido_na_app_real(ambiente_amigao: Path) -> None:
    """Antes do ADR-008 a rota respondia 500 ``ERRO_INTERNO`` em ``app_do_ambiente``."""
    app = app_do_ambiente([SELLER_DEMO])
    r = ClienteAsgi(app).post(ANALISE, json_corpo=formulario(), cabecalhos=CAB_SELLER)
    assert r.status == 200, r.corpo
    card = r.json()
    assert erros_de_esquema("esquema_card/card.json", card) == []
    assert card["tipo"] == "amigao"
    assert card["modo_simulado"] is True
    assert card["estado"] != "invalido"
    assert card["seller_id"] == SELLER_DEMO
    assert card["data_referencia"] == DATA_REFERENCIA.isoformat()


def test_a_app_real_grava_a_analise_no_historico_do_padrao_recorrente(
    ambiente_amigao: Path,
) -> None:
    """Tarefa 13.10: a raiz liga o histórico do Amigão ao Estado e à Fila do Reviews."""
    seller = "3442f8959a84dea7ee197c632cb2df15"
    app = app_do_ambiente([seller])
    r = ClienteAsgi(app).post(
        ANALISE,
        json_corpo=formulario(seller_id=seller),
        cabecalhos={"X-Demo-Usuario": f"seller:{seller}"},
    )
    assert r.status == 200, r.corpo
    card = r.json()
    historico = app.state.servico_amigao.historico
    assert isinstance(historico, HistoricoPadraoAmigao)
    # O armazém é o do Estado (migração 006), sobre a conexão única da app.
    armazem = historico._armazem
    assert isinstance(armazem, ArmazemAnaliseRiscoAmigao)
    (linha,) = armazem.da_chave(
        seller_id=seller, categoria_canonica=card["corpo"]["cadastro"]["categoria_canonica"]
    )
    assert linha["card_id"] == card["card_id"]
    assert linha["uf_origem"] == "SP"  # gravada para auditoria, fora da chave da contagem
    assert linha["classe"] == card["corpo"]["risco"]["classe"]
    assert linha["data_referencia"] == DATA_REFERENCIA


def test_reviews_e_amigao_usam_o_mesmo_barramento_e_a_mesma_fila(ambiente_amigao: Path) -> None:
    """Tarefa 13.10 (M2): a raiz monta a Fila de Análise Humana e o Barramento uma vez só."""
    app = app_do_ambiente([SELLER_DEMO])
    reviews = app.state.servico_reviews
    historico = app.state.servico_amigao.historico
    assert isinstance(historico, HistoricoPadraoAmigao)
    barramento = reviews._barramento
    assert historico._emissor.__self__ is barramento
    assert historico._pendente.__self__ is reviews.fila
    assert app.state.servico_amigao.orquestrador._fabrica_emissor.__self__ is barramento
    assert reviews._orquestrador._fabrica_emissor.__self__ is barramento
    assert barramento._fila is reviews.fila


def test_o_risco_logistico_alto_do_s4_chega_ao_barramento_sem_ser_rejeitado(
    ambiente: Path,
) -> None:
    """Com o Barramento único, o ``risco_logistico_alto`` do S4 passa pelo contrato e é entregue
    ao consumidor do Detector_Atraso ligado por ``montar_servico_reviews`` (FE Req 24.1, #406)."""
    _criar_dados_do_amigao(ambiente / "carga.duckdb", atrasado=True)
    seller = "3442f8959a84dea7ee197c632cb2df15"
    app = app_do_ambiente([seller])
    r = ClienteAsgi(app).post(
        ANALISE,
        json_corpo=formulario(seller_id=seller),
        cabecalhos={"X-Demo-Usuario": f"seller:{seller}"},
    )
    assert r.status == 200, r.corpo
    assert r.json()["corpo"]["risco"]["classe"] == "alta"
    eventos = app.state.log.consultar()
    entregues = [e for e in eventos if e.evento == "sinal_entregue"]
    assert [e.detalhes["tipo"] for e in entregues if e.detalhes] == ["risco_logistico_alto"]
    assert [e.agente for e in entregues] == ["reviews_alertas"]
    assert [e for e in eventos if e.evento == "sinal_sem_consumidor"] == []
    assert [e for e in eventos if e.evento == "sinal_rejeitado"] == []
    assert [e for e in eventos if e.evento == composicao.EVENTO_SINAL_DESCARTADO] == []


def test_os_sinais_sem_barramento_vao_ao_log_sem_o_payload() -> None:
    log = LogEstruturado(RepositorioLogEmMemoria())
    envelope = Envelope(
        correlacao="c-1",
        evento="cadastro_editado",
        agente="amigao",
        seller_id=SELLER_DEMO,
        data_referencia=DATA_REFERENCIA,
        versao_config=3,
        modo_simulado=True,
        iniciado_em=datetime(2018, 8, 29, 12),
    )
    emitir = montar_fabrica_emissor_descartado(log)(envelope)
    emitir({"tipo": "risco_logistico_alto", "payload": {"cliente_pseudo": "cp1_" + "a" * 32}})
    (entrada,) = log.consultar()
    assert entrada.evento == "sinal_descartado"
    assert entrada.correlacao == "c-1"
    assert entrada.detalhes == {"tipo": "risco_logistico_alto", "motivo": "barramento_nao_montado"}
    assert "cp1_" not in str(entrada)


# ------------------------------------------------------------------ análise e ação na app real
ACOES = "/v1/acoes"
ID_ACAO = "3f1c2d54-8a7e-4b0e-9d6a-1c2b3a4d5e01"


def test_analisa_e_aplica_o_preco_sugerido_na_app_real_em_demo(ambiente_amigao: Path) -> None:
    """Tarefa 13.4 (Req 9.2, 9.4, 9.7, 40.13): do ``POST`` da análise ao Card ``decidido``."""
    app = app_do_ambiente([SELLER_DEMO])
    cliente = ClienteAsgi(app)
    analise = cliente.post(ANALISE, json_corpo=formulario(), cabecalhos=CAB_SELLER)
    assert analise.status == 200, analise.corpo
    card = analise.json()
    assert "aplicar_preco_sugerido" in card["acoes_permitidas"]
    pedido = {
        "id_acao": ID_ACAO,
        "tipo": "aplicar_preco_sugerido",
        "card_id": card["card_id"],
        "versao_card": card["versao_card"],
        "payload": {},
        "ator": {"usuario_id": f"seller:{SELLER_DEMO}", "papel": "seller"},
    }
    resposta = cliente.post(ACOES, json_corpo=pedido, cabecalhos=CAB_SELLER)
    assert resposta.status == 200, resposta.corpo
    decidido = resposta.json()["card"]
    assert erros_de_esquema("esquema_card/card.json", decidido) == []
    assert decidido["estado"] == "decidido"
    assert decidido["versao_card"] == card["versao_card"] + 1
    assert decidido["corpo"]["decisao"]["acao"] == "aplicar_preco_sugerido"
    assert decidido["corpo"]["decisao"]["preco_final"] == card["corpo"]["preco_alvo"]
    eventos = {e.evento for e in app.state.log.consultar()}
    assert "acao_registrada" in eventos
    # FUM-3: o card.atualizado vai ao canal SSE da app, e não ao log como descartado.
    assert "sse_descartado" not in eventos
    assert decidido["card_id"] not in str([e.detalhes for e in app.state.log.consultar()])


def test_desfaz_o_preco_sugerido_na_app_real_e_o_card_volta_a_analisado(
    ambiente_amigao: Path,
) -> None:
    """Tarefa 13.8 (Req 46.15, 2.5): a raiz liga a reversão ao Serviço de Ações."""
    app = app_do_ambiente([SELLER_DEMO])
    cliente = ClienteAsgi(app)
    card = cliente.post(ANALISE, json_corpo=formulario(), cabecalhos=CAB_SELLER).json()
    ator = {"usuario_id": f"seller:{SELLER_DEMO}", "papel": "seller"}
    aplicar = {
        "id_acao": ID_ACAO,
        "tipo": "aplicar_preco_sugerido",
        "card_id": card["card_id"],
        "versao_card": card["versao_card"],
        "payload": {},
        "ator": ator,
    }
    decidida = cliente.post(ACOES, json_corpo=aplicar, cabecalhos=CAB_SELLER)
    assert decidida.status == 200, decidida.corpo
    assert "reversivel_ate" in decidida.json()["reversao"]
    desfazer = {
        "id_acao": "3f1c2d54-8a7e-4b0e-9d6a-1c2b3a4d5e02",
        "versao_card": card["versao_card"] + 1,
        "ator": ator,
    }
    r = cliente.post(f"{ACOES}/{ID_ACAO}/reversao", json_corpo=desfazer, cabecalhos=CAB_SELLER)
    assert r.status == 200, r.corpo
    restaurado = r.json()["card"]
    assert erros_de_esquema("esquema_card/card.json", restaurado) == []
    assert restaurado["estado"] == "analisado"
    assert restaurado["corpo"]["decisao"] == {"acao": None, "preco_final": None}
    assert restaurado["versao_card"] == card["versao_card"] + 2
    assert restaurado["acoes_permitidas"] == card["acoes_permitidas"]
    assert "reversao_registrada" in {e.evento for e in app.state.log.consultar()}


# ------------------------------------------------------------------ chat na app real (tarefa 14.3)
CHAT = "/v1/agentes/amigao/chat"


def _conversar(
    app: Any, mensagem: str, *, agente: str = "amigao", seller: str = SELLER_DEMO
) -> tuple[int, dict[str, str], bytes]:
    """Abre o SSE do chat, lê até ``chat.fim`` e fecha. ``post`` não serve: ele desconecta o
    cliente logo depois do corpo, e a resposta SSE para quando o cliente sai."""

    async def caso() -> tuple[int, dict[str, str], bytes]:
        async with ClienteAsgi(app).transmitir(
            f"/v1/agentes/{agente}/chat",
            cabecalhos={"X-Demo-Usuario": f"seller:{seller}"},
            metodo="POST",
            json_corpo={"seller_id": seller, "mensagem": mensagem},
        ) as fluxo:
            return fluxo.status, dict(fluxo.cabecalhos), await fluxo.ler_corpo_ate_o_fim()

    return asyncio.run(caso())


def _eventos(corpo: bytes) -> list[tuple[str, dict[str, Any]]]:
    achados: list[tuple[str, dict[str, Any]]] = []
    for quadro in corpo.decode().split("\n\n"):
        linhas = quadro.split("\n")
        if linhas[0].startswith("event: "):
            achados.append((linhas[0][7:], json.loads(linhas[1][6:])))
    return achados


def test_o_chat_responde_pelo_sse_na_app_real_em_demo_sem_analise(ambiente: Path) -> None:
    status, cabecalhos, corpo = _conversar(app_do_ambiente([SELLER_DEMO]), "Explique o frete")
    assert status == 200
    assert cabecalhos["content-type"] == "text/event-stream; charset=utf-8"
    eventos = _eventos(corpo)
    assert eventos[-1][0] == "chat.fim"
    assert "Ainda não há uma análise" in eventos[-1][1]["texto_final"]
    assert eventos[-1][1]["cards"] == []


def test_o_chat_explica_a_analise_que_o_seller_acabou_de_gerar_na_app_real(
    ambiente_amigao: Path,
) -> None:
    app = app_do_ambiente([SELLER_DEMO])
    analise = ClienteAsgi(app).post(ANALISE, json_corpo=formulario(), cabecalhos=CAB_SELLER)
    assert analise.status == 200, analise.corpo
    card = analise.json()
    status, _, corpo = _conversar(app, "Por que o frete pesa no meu preço?")
    assert status == 200
    eventos = _eventos(corpo)
    assert [t for t, _ in eventos][-1] == "chat.fim"
    assert {t for t, _ in eventos[:-1]} == {"chat.delta"}
    fim = eventos[-1][1]
    assert fim["substituido"] is False and fim["perfil"] == "simulado-padrao"
    assert [c["card_id"] for c in fim["cards"]] == [card["card_id"]]
    assert erros_de_esquema("esquema_card/card.json", fim["cards"][0]) == []
    registro = repr(app.state.log.consultar())
    assert "Por que o frete pesa" not in registro
    assert {"chat_mensagem", "chat_resposta"} <= {e.evento for e in app.state.log.consultar()}


# ------------------------------------------------------------------ Mercado ligado (tarefa 18.8)
SELLER_ASSINANTE = "s2"
CAB_ASSINANTE = {"X-Demo-Usuario": f"seller:{SELLER_ASSINANTE}"}
OPORTUNIDADES = "/v1/mercado/oportunidades"
CHAT_MERCADO = "/v1/agentes/mercado/chat"


@pytest.fixture
def ambiente_mercado(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Carga com as visões do Mercado (CSVs mínimos do S3) e um assinante, e o Estado novo."""
    from tests.agentes.test_mercado_relatorio_semanal import _assinatura
    from tests.agentes.test_mercado_s3_concorrencia_ranking import _banco, _cenario, _venda
    from tests.api.apoio_mercado import ASSINATURAS

    # O piso real é 30 pedidos por par: s3 vende 40 em cama x RJ, e s2 (assinante) não vende lá.
    vendas = _cenario() + [
        _venda(100 + n, "s3", "cRJ", "p2", "20.00", "3.00", "2018-07-20 10:00:00")
        for n in range(40)
    ]
    banco = _banco(tmp_path, vendas)
    _assinatura(banco, *ASSINATURAS)
    # A Vitrine publicada guarda ``carga_meta``: sem ela o S1 responde ``sem_carga``.
    con = duckdb.connect(str(banco))
    con.execute(
        "CREATE TABLE carga_meta (carga_id VARCHAR, data_referencia DATE, chave_id VARCHAR)"
    )
    con.execute("INSERT INTO carga_meta VALUES ('carga-1', ?, '0123456789ab')", [date(2018, 8, 21)])
    con.close()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OLIST_BANCO", str(banco))
    monkeypatch.setenv("OLIST_ESTADO_DIR", str(tmp_path / "estado"))
    monkeypatch.setenv("OLIST_AMBIENTE", "demo")
    monkeypatch.setenv("OLIST_AUTH_MODO", "simulado")
    return tmp_path


def test_a_rota_do_mercado_responde_na_app_real(ambiente_mercado: Path) -> None:
    """Antes da 18.8 a rota respondia 500 ``ERRO_INTERNO`` em ``app_do_ambiente``. O seller
    assinante recebe o ranking, e o não assinante, o estado "disponível para assinantes"."""
    app = app_do_ambiente([SELLER_ASSINANTE, "s3"])
    cliente = ClienteAsgi(app)
    r = cliente.get(OPORTUNIDADES, cabecalhos=CAB_ASSINANTE)
    assert r.status == 200, r.corpo
    corpo = r.json()
    assert corpo["assinante"] is True and corpo["data_referencia"] is not None
    nao = cliente.get(OPORTUNIDADES, cabecalhos={"X-Demo-Usuario": "seller:s3"}).json()
    assert nao["assinante"] is False and nao["itens"] == []


def test_seguir_na_app_real_grava_o_interesse_e_o_rascunho_na_mesma_transacao(
    ambiente_mercado: Path,
) -> None:
    """Req 17.6, 20.11: ``seguir`` grava ``interesse_mercado`` e ``rascunho_cadastro`` juntos, e a
    próxima leitura mostra o Card como ``seguida``."""
    app = app_do_ambiente([SELLER_ASSINANTE])
    cliente = ClienteAsgi(app)
    card = cliente.get(OPORTUNIDADES, cabecalhos=CAB_ASSINANTE).json()["itens"][0]
    corpo = {
        "id_acao": "0b6c4c3e-1d2a-4f8b-9c3d-5e6f7a8b9c0d",
        "tipo": "seguir",
        "card_id": card["card_id"],
        "versao_card": card["versao_card"],
        "payload": {},
        "ator": {"usuario_id": f"seller:{SELLER_ASSINANTE}", "papel": "seller"},
    }
    r = cliente.post("/v1/acoes", json_corpo=corpo, cabecalhos=CAB_ASSINANTE)
    assert r.status == 200, r.corpo
    assert (
        r.json()["rascunho_cadastro"]["origem"]["oportunidade_id"]
        == card["corpo"]["oportunidade_id"]
    )
    [linha] = app.state.servico_mercado.ler_interesses(SELLER_ASSINANTE)
    assert linha["acao"] == "seguir" and linha["categoria"] == card["corpo"]["categoria"]
    depois = cliente.get(OPORTUNIDADES, cabecalhos=CAB_ASSINANTE).json()["itens"][0]
    assert depois["estado"] == "seguida" and depois["versao_card"] == card["versao_card"] + 1


def test_o_chat_do_mercado_explica_o_ranking_na_app_real(ambiente_mercado: Path) -> None:
    """A fábrica real da ``FonteMercado`` (18.16) lê o ranking que a API guarda."""
    app = app_do_ambiente([SELLER_ASSINANTE])
    status, _, corpo = _conversar(
        app, "Quais são as oportunidades?", agente="mercado", seller=SELLER_ASSINANTE
    )
    assert status == 200
    fim = _eventos(corpo)[-1]
    assert fim[0] == "chat.fim"
    assert fim[1]["cards"] and fim[1]["cards"][0]["tipo"] == "mercado_oportunidade"
