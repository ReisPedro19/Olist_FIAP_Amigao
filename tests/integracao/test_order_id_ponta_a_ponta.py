"""``order_id`` do dataset ponta a ponta (ADR-007, D5; achados 4, 26 e 36 da revisão de segurança).

Decisão do usuário: ``order_id`` e ``pedido_ref`` são o mesmo número. O ``order_id`` mantém o valor
do dataset em todas as camadas, sem identificador derivado. Este teste escolhe, na própria Carga_CSV
de ``Database_Olist/``, um pedido entregue com atraso (Atraso_KPI) e com avaliação, e segue o MESMO
``order_id`` de 32 hexadecimais pelas visões, pelo Card, pelo SSE, por ``POST /v1/acoes``, pelo
Log_Estruturado, pelo Mascarador_PII e pela eliminação do Titular.

Sem rede, sem credenciais, sem data atual (o relógio é injetado e a Data_Referencia vem da carga).
Nenhum texto de cliente é impresso: as asserções comparam identificadores, nunca o texto lido do
dataset. Pontos em que o ``order_id`` NÃO sobrevive, ou em que a decisão cria risco, estão
registrados como ``xfail(strict=True)`` com arquivo, linha e causa. Quando o dono corrigir, o
``strict`` quebra a suíte e o marcador sai.
"""

from __future__ import annotations

import csv
import dataclasses
import json
import os
import re
import shutil
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Final

import duckdb
import pytest
import yaml

from olist.agentes.comum.mascarador_pii import MASCARA, mascarar_registro_cliente, mascarar_texto
from olist.api.app import CONTRATO_OPENAPI, criar_app
from olist.api.montador_card import EntradaCard, MontadorCard, violacoes_do_card
from olist.api.rotas.acoes import PublicadorCardSse
from olist.api.rotas.stream import EventoSse
from olist.dados.carga_csv import ARQUIVOS, carregar
from olist.dados.estado import conectar
from olist.dados.pseudonimo import chave_id
from olist.dados.retencao import eliminar_titular, hash_bloqueio, tabelas_duckdb
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from olist.dados.visoes import VISOES_POR_AGENTE
from olist.observabilidade.log_estruturado import (
    VALOR_OMITIDO,
    LogEstruturado,
    RepositorioLogEmMemoria,
)
from tests.api.cliente_asgi import ClienteAsgi
from tests.api.contratos import erros_de_componente, erros_de_esquema
from tests.api.fonte_eventos_falsa import FonteEventosFalsa
from tests.nucleo.apoio_acoes import REVIEW, UUIDS, exemplo, montar

pytestmark = [pytest.mark.dataset, pytest.mark.integracao]

RAIZ = Path(__file__).resolve().parents[2]
HEX32: Final = re.compile(r"^[0-9a-f]{32}$")
INSTANTE: Final = datetime(2018, 8, 20, 15, 30, tzinfo=UTC)
CHAVE_PSEUDONIMO: Final = b"k" * 32  # só para a ponte de teste; nunca uma chave real
# Chave de API de mentira, só para provar a omissão. Não é credencial de ninguém.
CHAVE_DE_API: Final = "sk-" + "Ab1Cd2Ef3Gh4" * 3
ATOR: Final = {"usuario_id": "", "papel": "seller"}  # preenchido com o seller do pedido
LEITORES_COM_PAR: Final = frozenset({"v_reviews_pedido", "v_reativacao_pedido"})  # ADR-007


# --------------------------------------------------------------------------- pedido escolhido
@dataclass(frozen=True)
class Pedido:
    """O pedido escolhido na carga e os identificadores que o acompanham."""

    banco: Path
    order_id: str
    seller_id: str
    cliente_pseudo: str
    customer_id: str
    registro_cliente: dict[str, Any]  # os quatro campos PII de cliente, para o Mascarador
    data_referencia: date
    origem: Path


def _consulta(banco: Path, sql: str, parametros: list[Any] | None = None) -> list[tuple[Any, ...]]:
    con = duckdb.connect(str(banco), read_only=True)
    try:
        return con.execute(sql, parametros or []).fetchall()
    finally:
        con.close()


@pytest.fixture(scope="module")
def pedido(tmp_path_factory: pytest.TempPathFactory) -> Pedido:
    pasta = os.environ.get("OLIST_DATA_DIR")
    origem = Path(pasta) if pasta else RAIZ / "Database_Olist"
    if not (origem / ARQUIVOS["orders"]).is_file():
        pytest.skip(f"Dataset_Olist não encontrado em {origem}")
    banco = tmp_path_factory.mktemp("order_id") / "olist.duckdb"
    carregar(origem, banco=banco)
    carregar_sinteticos(banco, ler_config(RAIZ / "config" / "sinteticos.yaml"), CHAVE_PSEUDONIMO)
    # Atraso_KPI (Req 25.13): entregue e entrega posterior à estimativa por timestamp. Um item, um
    # seller, uma avaliação com comentário: o menor order_id que cumpre tudo (determinístico).
    linhas = _consulta(
        banco,
        "SELECT o.order_id, i.seller_id, v.cliente_pseudo, c.customer_id, c.customer_unique_id, "
        "c.customer_zip_code_prefix, c.customer_city "
        "FROM rota_pedido AS p "
        "JOIN orders AS o ON o.order_id = p.order_id "
        "JOIN customers AS c ON c.customer_id = o.customer_id "
        "JOIN v_reviews_pedido AS v ON v.order_id = o.order_id "
        "JOIN (SELECT order_id, min(seller_id) AS seller_id FROM order_items "
        "      GROUP BY 1 HAVING count(*) = 1) AS i ON i.order_id = o.order_id "
        "JOIN (SELECT order_id FROM order_reviews GROUP BY 1 HAVING count(*) = 1 "
        "      AND count(review_comment_message) = 1) AS r ON r.order_id = o.order_id "
        "WHERE p.atraso_kpi AND o.order_status = 'delivered' ORDER BY o.order_id LIMIT 1",
    )
    assert linhas, "nenhum pedido atrasado, avaliado e de um item no dataset"
    order_id, seller_id, cliente_pseudo, customer_id, unico, cep, cidade = linhas[0]
    ref = _consulta(banco, "SELECT max(CAST(order_purchase_timestamp AS DATE)) FROM orders")[0][0]
    return Pedido(
        banco=banco,
        order_id=order_id,
        seller_id=seller_id,
        cliente_pseudo=cliente_pseudo,
        customer_id=customer_id,
        registro_cliente={
            "customer_id": customer_id,
            "customer_unique_id": unico,
            "customer_zip_code_prefix": cep,
            "customer_city": cidade,
        },
        data_referencia=ref,
        origem=origem,
    )


def _linhas_do_csv(origem: Path, tabela: str, order_id: str) -> list[dict[str, str]]:
    """Linhas do CSV bruto (leitura de texto, sem a Carga_CSV) cujo ``order_id`` é o dado."""
    with (origem / ARQUIVOS[tabela]).open(encoding="utf-8", newline="") as arquivo:
        return [linha for linha in csv.DictReader(arquivo) if linha["order_id"] == order_id]


# --------------------------------------------------------------------------- Card
def _card_de_reviews(pedido: Pedido, *, resumo: str | None = None) -> dict[str, Any]:
    """Card de Reviews montado pelo Montador para o pedido real. Parte do exemplo do contrato."""
    base = exemplo(REVIEW)
    corpo = dict(base["corpo"])
    corpo["order_id"] = pedido.order_id
    corpo["cliente_pseudo"] = pedido.cliente_pseudo
    if resumo is not None:
        corpo["rascunho"] = {**corpo["rascunho"], "resumo": resumo}
    etapas = [{**e, "saida": {}} for e in base["trilha"]]
    entrada = EntradaCard(
        tipo=base["tipo"],
        card_id=base["card_id"],
        versao_card=base["versao_card"],
        seller_id=pedido.seller_id,
        correlacao=base["correlacao"],
        versao_config=base["versao_config"],
        data_referencia=pedido.data_referencia,
        confianca=base["confianca"],
        n=base["n"],
        dados_insuficientes=base["dados_insuficientes"],
        usa_llm=base["usa_llm"],
        perfil_usado=base["perfil_usado"],
        fallback=base["fallback"],
        texto_padrao=base["texto_padrao"],
        modo_simulado=base["modo_simulado"],
        corpo=corpo,
        etapas=etapas,
        sinais_contexto=base["sinais_contexto"],
        dado_sensivel=base["dado_sensivel"],
    )
    log = LogEstruturado(RepositorioLogEmMemoria(), relogio=lambda: INSTANTE)
    return MontadorCard(log).montar(entrada)


@pytest.fixture(scope="module")
def card(pedido: Pedido) -> dict[str, Any]:
    return _card_de_reviews(pedido)


def _log_como_texto(repo: RepositorioLogEmMemoria) -> str:
    """O log inteiro em JSON, só para procurar valores. Não é impresso."""
    return json.dumps(
        [dataclasses.asdict(e) for e in repo.consultar()], default=str, ensure_ascii=False
    )


# --------------------------------------------------------------------------- 0. a escolha
def test_pedido_escolhido_e_real_atrasado_avaliado_e_tem_32_hexadecimais(pedido: Pedido) -> None:
    assert HEX32.fullmatch(pedido.order_id)
    assert HEX32.fullmatch(pedido.seller_id)
    assert re.fullmatch(r"cp1_[0-9a-f]{32}", pedido.cliente_pseudo)
    orders = _linhas_do_csv(pedido.origem, "orders", pedido.order_id)
    assert len(orders) == 1 and orders[0]["order_status"] == "delivered"
    assert orders[0]["order_delivered_customer_date"] > orders[0]["order_estimated_delivery_date"]
    assert len(_linhas_do_csv(pedido.origem, "order_reviews", pedido.order_id)) == 1


# --------------------------------------------------------------------------- 1. visões
def test_visoes_devolvem_o_order_id_do_csv_sem_prefixo_nem_transformacao(pedido: Pedido) -> None:
    csv_orders = _linhas_do_csv(pedido.origem, "orders", pedido.order_id)
    csv_itens = _linhas_do_csv(pedido.origem, "order_items", pedido.order_id)
    csv_reviews = _linhas_do_csv(pedido.origem, "order_reviews", pedido.order_id)
    assert (len(csv_orders), len(csv_itens), len(csv_reviews)) == (1, 1, 1)
    esperado = csv_orders[0]["order_id"]
    assert esperado == pedido.order_id
    visoes_com_order_id = [
        v
        for (v,) in _consulta(
            pedido.banco,
            "SELECT DISTINCT table_name FROM information_schema.columns "
            "WHERE column_name = 'order_id' AND table_name LIKE 'v\\_%' ESCAPE '\\' ORDER BY 1",
        )
    ]
    assert {
        "v_amigao_vendas",
        "v_mercado_demanda",
        "v_reativacao_item",
        "v_reativacao_pedido",
        "v_reviews_avaliacao",
        "v_reviews_item",
        "v_reviews_pedido",
    } <= set(visoes_com_order_id)
    for visao in visoes_com_order_id:
        achados = _consulta(
            pedido.banco, f"SELECT DISTINCT order_id FROM {visao} WHERE order_id = ?", [esperado]
        )
        assert achados == [(esperado,)], visao
        # Nenhuma linha traz o valor com prefixo, sufixo, caixa diferente ou outro formato.
        parecidos = _consulta(
            pedido.banco,
            f"SELECT count(*) FROM {visao} WHERE lower(order_id) LIKE ? AND order_id <> ?",
            [f"%{esperado}%", esperado],
        )
        assert parecidos == [(0,)], visao
        assert _consulta(
            pedido.banco,
            f"SELECT count(*) FROM {visao} WHERE NOT regexp_matches(order_id, '^[0-9a-f]{{32}}$')",
        ) == [(0,)], visao
    item = _consulta(
        pedido.banco, "SELECT seller_id FROM v_reviews_item WHERE order_id = ?", [esperado]
    )
    assert item == [(csv_itens[0]["seller_id"],)]
    par = _consulta(
        pedido.banco,
        "SELECT cliente_pseudo FROM v_reviews_pedido WHERE order_id = ? "
        "UNION ALL SELECT cliente_pseudo FROM v_reativacao_pedido WHERE order_id = ?",
        [esperado, esperado],
    )
    assert par == [(pedido.cliente_pseudo,)] * 2
    nota = _consulta(
        pedido.banco, "SELECT review_score FROM v_reviews_avaliacao WHERE order_id = ?", [esperado]
    )
    assert nota == [(int(csv_reviews[0]["review_score"]),)]


def test_o_par_order_id_e_cliente_pseudo_so_existe_nas_visoes_da_lista_do_adr_007(
    pedido: Pedido,
) -> None:
    """Risco M6 c: quem vê o par recupera o cliente real por ``orders.csv`` + ``customers.csv``.
    O ADR-007 aceita o par em ``v_reviews_pedido`` e ``v_reativacao_pedido`` (e ``caso_review``).
    Qualquer outra visão, de qualquer agente, com o par ou com ``order_id`` ao lado de um
    identificador bruto de cliente, é risco novo e reprova."""
    colunas = _consulta(
        pedido.banco,
        "SELECT table_name, column_name FROM information_schema.columns "
        "WHERE table_name LIKE 'v\\_%' ESCAPE '\\'",
    )
    por_visao: dict[str, set[str]] = {}
    for visao, coluna in colunas:
        por_visao.setdefault(visao, set()).add(coluna)
    identificadores_de_cliente = {"cliente_pseudo", "customer_id", "customer_unique_id"}
    com_par = {
        v
        for v, cols in por_visao.items()
        if "order_id" in cols and cols & identificadores_de_cliente
    }
    assert com_par == LEITORES_COM_PAR
    # Os agentes só leem as visões de ``VISOES_POR_AGENTE``. O par fica com Reviews e Reativação.
    leem_o_par = {
        agente for agente, visoes in VISOES_POR_AGENTE.items() if any(v in com_par for v in visoes)
    }
    assert leem_o_par == {"reviews_alertas", "reativacao"}
    # A ponte e as colunas brutas não saem em nenhuma visão.
    assert not any(
        {"customer_unique_id", "customer_id"} & cols or "customer_zip_code_prefix" in cols
        for cols in por_visao.values()
    )


# --------------------------------------------------------------------------- 2. Card
def test_card_de_reviews_valida_no_esquema_1_1_com_o_order_id_inalterado(
    pedido: Pedido, card: dict[str, Any]
) -> None:
    assert card["versao_esquema"] == "1.1"
    assert card["corpo"]["order_id"] == pedido.order_id
    assert card["seller_id"] == pedido.seller_id
    assert card["corpo"]["cliente_pseudo"] == pedido.cliente_pseudo
    assert violacoes_do_card(card) == []
    assert erros_de_esquema("esquema_card/card.json", card) == []


# --------------------------------------------------------------------------- 3. SSE
def _ler_evento(
    cliente: ClienteAsgi, fonte: FonteEventosFalsa, evento: EventoSse, seller: str
) -> Any:
    import asyncio

    async def caso() -> dict[str, Any]:
        async with cliente.transmitir(
            "/v1/stream/eventos", cabecalhos={"X-Demo-Usuario": f"seller:{seller}"}
        ) as fluxo:
            await fluxo.ler_bloco()  # retry
            fonte.publicar(evento)
            bloco = (await fluxo.ler_bloco()).decode("utf-8")
            assert bloco.endswith("\n\n")
            campos = dict(linha.partition(": ")[::2] for linha in bloco.rstrip("\n").split("\n"))
            assert campos["event"] == "card.atualizado"
            return {"campos": campos, "dados": json.loads(campos["data"])}

    return asyncio.run(caso())


def _app_com_fonte(pedido: Pedido, fonte: FonteEventosFalsa, repo: RepositorioLogEmMemoria) -> Any:
    return ClienteAsgi(
        criar_app(
            ambiente="demo",
            auth_modo="simulado",
            log=LogEstruturado(repo, relogio=lambda: INSTANTE),
            sellers_demo=[pedido.seller_id],
            fonte_eventos=fonte,
        )
    )


def test_sse_entrega_order_id_e_seller_id_inteiros_e_omite_a_chave_de_api(
    pedido: Pedido,
) -> None:
    """O Card sai com ``order_id`` e ``seller_id`` de 32 hexadecimais (campos isentos por nome). Uma
    chave de API em texto livre do mesmo Card sai ``[omitido]``, e o ``customer_id`` solto no texto
    também (achado 36: a omissão em texto continua ligada no resto do Card)."""
    resumo = f"Cliente cita {CHAVE_DE_API} e o identificador {pedido.customer_id} no atraso."
    plantado = _card_de_reviews(pedido, resumo=resumo)
    assert CHAVE_DE_API in plantado["corpo"]["rascunho"]["resumo"]  # o Montador não a barra
    fonte, repo = FonteEventosFalsa(), RepositorioLogEmMemoria()
    cliente = _app_com_fonte(pedido, fonte, repo)
    evento = EventoSse("e-1", "card.atualizado", {"card": plantado}, pedido.seller_id)

    recebido = _ler_evento(cliente, fonte, evento, pedido.seller_id)

    card_sse = recebido["dados"]["card"]
    assert card_sse["corpo"]["order_id"] == pedido.order_id
    assert card_sse["seller_id"] == pedido.seller_id
    assert card_sse["corpo"]["cliente_pseudo"] == pedido.cliente_pseudo
    assert card_sse["card_id"] == plantado["card_id"]
    assert VALOR_OMITIDO not in (card_sse["corpo"]["order_id"], card_sse["seller_id"])
    resumo_sse = card_sse["corpo"]["rascunho"]["resumo"]
    assert CHAVE_DE_API not in recebido["campos"]["data"]
    assert pedido.customer_id not in recebido["campos"]["data"]
    assert resumo_sse.count(VALOR_OMITIDO) == 2
    assert [e for e in repo.consultar() if e.evento == "sse_evento_descartado"] == []
    contrato = yaml.safe_load(CONTRATO_OPENAPI.read_text(encoding="utf-8"))
    assert erros_de_componente(contrato, "EventoCardAtualizado", recebido["dados"]) == []


# --------------------------------------------------------------------------- 4 e 5. ações e log
class _Ambiente:
    """API + Serviço de Ações real sobre o Card do pedido real, SSE e log em memória."""

    def __init__(self, pedido: Pedido, card: dict[str, Any]) -> None:
        self.pedido = pedido
        self.fonte = FonteEventosFalsa()
        self.repo_log_api = RepositorioLogEmMemoria()
        self.montagem = montar(cards=[card], publicador_externo=PublicadorCardSse(self.fonte))
        self.cliente = ClienteAsgi(
            criar_app(
                ambiente="demo",
                auth_modo="simulado",
                log=LogEstruturado(self.repo_log_api, relogio=lambda: INSTANTE),
                sellers_demo=[pedido.seller_id],
                fonte_eventos=self.fonte,
                servico_acoes=self.montagem.servico,
            )
        )
        self.card_id = card["card_id"]

    def agir(self, tipo: str, versao: int) -> Any:
        corpo = {
            "id_acao": UUIDS[1],
            "tipo": tipo,
            "card_id": self.card_id,
            "versao_card": versao,
            "payload": {},
            "ator": {"usuario_id": f"seller:{self.pedido.seller_id}", "papel": "seller"},
        }
        return self.cliente.post(
            "/v1/acoes",
            json_corpo=corpo,
            cabecalhos={"X-Demo-Usuario": f"seller:{self.pedido.seller_id}"},
        )


@pytest.fixture(scope="module")
def acao(pedido: Pedido, card: dict[str, Any]) -> tuple[_Ambiente, Any]:
    ambiente = _Ambiente(pedido, card)
    return ambiente, ambiente.agir("rejeitar", card["versao_card"])


def test_post_acoes_devolve_o_card_novo_com_o_mesmo_order_id(
    pedido: Pedido, card: dict[str, Any], acao: tuple[_Ambiente, Any]
) -> None:
    ambiente, resposta = acao
    assert resposta.status == 200, resposta.corpo[:200]
    novo = resposta.json()["card"]
    assert novo["versao_card"] == card["versao_card"] + 1
    assert novo["corpo"]["order_id"] == pedido.order_id
    assert novo["seller_id"] == pedido.seller_id
    assert violacoes_do_card(novo) == []
    contrato = yaml.safe_load(CONTRATO_OPENAPI.read_text(encoding="utf-8"))
    assert erros_de_componente(contrato, "AcaoResposta", resposta.json()) == []
    # O Card guardado e o evento publicado levam o mesmo valor.
    assert ambiente.montagem.card(ambiente.card_id)["corpo"]["order_id"] == pedido.order_id
    publicados = [e for e in ambiente.fonte.historico if e.tipo == "card.atualizado"]
    assert [p.dados["card"]["corpo"]["order_id"] for p in publicados] == [pedido.order_id]


def test_log_das_acoes_nao_tem_texto_de_cliente_nem_cliente_pseudo_bruto(
    pedido: Pedido, acao: tuple[_Ambiente, Any]
) -> None:
    ambiente, resposta = acao
    assert resposta.status == 200
    entradas = ambiente.montagem.entradas()
    assert len(entradas) == 1
    texto = _log_como_texto(ambiente.montagem.repo_log) + _log_como_texto(ambiente.repo_log_api)
    texto_da_avaliacao = _consulta(
        pedido.banco,
        "SELECT review_comment_message FROM v_reviews_avaliacao WHERE order_id = ?",
        [pedido.order_id],
    )[0][0]
    assert pedido.cliente_pseudo not in texto
    assert pedido.cliente_pseudo.removeprefix("cp1_") not in texto
    assert pedido.customer_id not in texto
    assert texto_da_avaliacao.strip() and texto_da_avaliacao not in texto
    assert ambiente.card_id in texto  # o log liga a ação ao Card por ``card_id``


@pytest.mark.xfail(
    strict=True,
    reason=(
        "DEFEITO (rastreabilidade): o order_id não chega ao Log_Estruturado das ações. "
        "src/olist/nucleo/acoes.py:527-553 (_gravar) grava só card_id, versões e estados, e "
        "LogEstruturado.registrar (src/olist/observabilidade/log_estruturado.py:291-329, l.328) "
        "chama "
        "omitir_segredos sem chaves_isentas, então 32 hexadecimais sob a chave order_id "
        "viram [omitido]. A isenção por nome de campo existe só no SSE "
        "(api/rotas/stream.py:CHAVES_ISENTAS_DO_CARD). Dono: dev-backend."
    ),
)
def test_order_id_aparece_inteiro_no_log_das_acoes(
    pedido: Pedido, acao: tuple[_Ambiente, Any]
) -> None:
    ambiente, _ = acao
    assert pedido.order_id in _log_como_texto(ambiente.montagem.repo_log)


def test_log_omite_32_hexadecimais_mesmo_sob_a_chave_order_id(pedido: Pedido) -> None:
    """Fixa o comportamento atual que causa o defeito acima: a falha é fechada (nada vaza)."""
    repo = RepositorioLogEmMemoria()
    LogEstruturado(repo, relogio=lambda: INSTANTE).registrar(
        correlacao="c-1", evento="teste", detalhes={"order_id": pedido.order_id}
    )
    assert repo.consultar()[0].detalhes == {"order_id": VALOR_OMITIDO}


# --------------------------------------------------------------------------- 6. Mascarador
def test_mascarador_mascara_o_order_id_solto_e_so_o_preserva_quando_o_chamador_pede(
    pedido: Pedido,
) -> None:
    texto = f"Meu pedido {pedido.order_id} chegou tarde."
    assert pedido.order_id not in mascarar_texto(texto)
    assert MASCARA in mascarar_texto(texto)
    assert pedido.order_id in mascarar_texto(texto, preservar=[pedido.order_id])
    # ``preservar`` vale só para o valor passado: outro identificador de 32 hex segue mascarado.
    saida = mascarar_texto(f"{texto} Ref {pedido.customer_id}", preservar=[pedido.order_id])
    assert pedido.order_id in saida and pedido.customer_id not in saida
    # Valor de campo PII do registro nunca é preservado, mesmo se o chamador o pedir.
    saida = mascarar_texto(
        f"Ref {pedido.customer_id}",
        preservar=[pedido.customer_id],
        valores_pii=[pedido.customer_id],
    )
    assert pedido.customer_id not in saida


def test_mascarador_nunca_toca_o_order_id_do_registro_estruturado(pedido: Pedido) -> None:
    registro = {
        "order_id": pedido.order_id,
        "review_score": 1,
        **pedido.registro_cliente,
        "review_comment_title": "",
        "review_comment_message": f"Pedido {pedido.order_id} atrasado",
    }
    sem_preservar = mascarar_registro_cliente(registro, cliente_pseudo=pedido.cliente_pseudo)
    assert sem_preservar["order_id"] == pedido.order_id
    assert pedido.order_id not in sem_preservar["review_comment_message"]
    assert sem_preservar["cliente_pseudo"] == pedido.cliente_pseudo
    com_preservar = mascarar_registro_cliente(
        registro, cliente_pseudo=pedido.cliente_pseudo, preservar=[pedido.order_id]
    )
    assert com_preservar["order_id"] == pedido.order_id
    assert pedido.order_id in com_preservar["review_comment_message"]
    for saida in (sem_preservar, com_preservar):
        assert {saida[c] for c in pedido.registro_cliente} == {MASCARA}
        assert pedido.customer_id not in json.dumps(saida)


def test_mascarador_com_pii_incompleta_mascara_o_texto_e_mantem_o_order_id(pedido: Pedido) -> None:
    registro = {
        "order_id": pedido.order_id,
        "customer_id": pedido.customer_id,
        "review_comment_message": f"Pedido {pedido.order_id} atrasado",
    }
    saida = mascarar_registro_cliente(registro, preservar=[pedido.order_id])
    assert saida["order_id"] == pedido.order_id
    assert saida["review_comment_message"] == MASCARA  # falha fechada (Req 11.6)


# --------------------------------------------------------------------------- 7. eliminação
def test_eliminar_titular_anula_o_order_id_do_caso_e_nao_mexe_na_base_carga(
    pedido: Pedido, tmp_path: Path
) -> None:
    banco = tmp_path / "copia.duckdb"
    shutil.copy(pedido.banco, banco)
    # Base_Carga só para leitura e Estado em arquivo próprio (ADR-007).
    con = conectar(banco, tmp_path / "estado" / "olist_estado.duckdb", "demo")
    try:
        con.execute(
            "INSERT INTO estado.caso_review VALUES ('caso-0001', ?, ?, ?, 'aberto', 'media', "
            "'aberto', ?, NULL, 'proativo', 'atraso', 1, NULL)",
            [
                pedido.order_id,
                pedido.cliente_pseudo,
                chave_id(CHAVE_PSEUDONIMO),
                datetime(2018, 8, 20, 9, 0),
            ],
        )
        antes = {
            t: con.execute(
                f"SELECT count(*) FROM {t} WHERE order_id = ?", [pedido.order_id]
            ).fetchone()
            for t in ("orders", "order_reviews", "order_items")
        }
        repo = RepositorioLogEmMemoria()
        resultado = eliminar_titular(
            cliente_pseudo=pedido.cliente_pseudo,
            tabelas=tabelas_duckdb(con),
            data_referencia=pedido.data_referencia,
            registro=LogEstruturado(repo, relogio=lambda: INSTANTE),
            correlacao="c-eliminacao",
            ator="admin-demo",
            gerar_descartavel=lambda: "anon_" + "0" * 32,
        )

        assert resultado.anonimizados["caso_review"] == 1
        caso = con.execute("SELECT id, order_id, cliente_pseudo FROM estado.caso_review").fetchall()
        # O id `caso-<tipo>-<order_id>` tambem perde o order_id (ADR-007 7, PEND-4).
        assert caso == [("caso-atraso-eliminado-1", None, "anon_" + "0" * 32)]
        bloqueio = con.execute(
            "SELECT count(*) FROM estado.bloqueio_contato WHERE hash_pseudo = ?",
            [hash_bloqueio(pedido.cliente_pseudo)],
        ).fetchone()
        assert bloqueio == (1,)
        # Base_Carga intacta: o order_id segue com o valor do dataset (ADR-007).
        depois = {
            t: con.execute(
                f"SELECT count(*) FROM {t} WHERE order_id = ?", [pedido.order_id]
            ).fetchone()
            for t in antes
        }
        assert depois == antes and antes["orders"] == (1,) and antes["order_reviews"] == (1,)
        assert con.execute(
            "SELECT order_id FROM orders WHERE order_id = ?", [pedido.order_id]
        ).fetchone() == (pedido.order_id,)
        # O log da eliminação não leva o pseudônimo nem o order_id.
        texto = _log_como_texto(repo)
        assert pedido.cliente_pseudo not in texto and pedido.order_id not in texto
    finally:
        con.close()


@pytest.mark.xfail(
    strict=True,
    reason=(
        "RISCO (M6 c, achado 26): depois de eliminar_titular, a Base_Carga ainda liga o order_id "
        "ao "
        "MESMO cliente_pseudo original em v_reviews_pedido e v_reativacao_pedido "
        "(src/olist/dados/sql/visoes_reviews.sql:4-15 e visoes_reativacao.sql:5-13), porque a "
        "ponte cliente_pseudonimo vem de customer_unique_id e a eliminação só atua em caso_review "
        "e opt_out (src/olist/dados/retencao.py:124-136 e 176-190). A anulação do order_id no caso "
        "não "
        "desliga o Titular dos pedidos. É o desenho aceito no ADR-007 (o dataset é público e o "
        "bloqueio de contato vale por hash), então fica registrado para o encarregado, não como "
        "erro de código. Dono da decisão: seguranca-lgpd."
    ),
)
def test_titular_eliminado_nao_segue_ligado_ao_order_id_nas_visoes(
    pedido: Pedido, tmp_path: Path
) -> None:
    banco = tmp_path / "copia.duckdb"
    shutil.copy(pedido.banco, banco)
    # Base_Carga só para leitura e Estado em arquivo próprio (ADR-007).
    con = conectar(banco, tmp_path / "estado" / "olist_estado.duckdb", "demo")
    try:
        con.execute(
            "INSERT INTO estado.caso_review VALUES ('caso-0001', ?, ?, ?, 'aberto', 'media', "
            "'aberto', ?, NULL, 'proativo', 'atraso', 1, NULL)",
            [
                pedido.order_id,
                pedido.cliente_pseudo,
                chave_id(CHAVE_PSEUDONIMO),
                datetime(2018, 8, 20, 9, 0),
            ],
        )
        eliminar_titular(
            cliente_pseudo=pedido.cliente_pseudo,
            tabelas=tabelas_duckdb(con),
            data_referencia=pedido.data_referencia,
            registro=LogEstruturado(RepositorioLogEmMemoria(), relogio=lambda: INSTANTE),
            correlacao="c-eliminacao",
            ator="admin-demo",
        )
        restante = con.execute(
            "SELECT count(*) FROM v_reviews_pedido WHERE order_id = ? AND cliente_pseudo = ?",
            [pedido.order_id, pedido.cliente_pseudo],
        ).fetchone()
        assert restante == (0,)
    finally:
        con.close()


# --------------------------------------------------------------------------- 8. sem derivado
TERMOS_DERIVADOS: Final = ("pedido_ref", "ped1_", "pedido_pseudo", "order_ref", "order_pseudo")
SUFIXOS: Final = {".py", ".json", ".yaml", ".yml", ".js", ".mjs", ".html", ".css", ".sql", ".md"}
IGNORAR: Final = {"node_modules", "__pycache__", ".venv", ".git"}
# Hash na mesma linha do order_id: criaria um identificador derivado.
DERIVACAO: Final = re.compile(
    r"(hmac|sha256|sha1|md5|blake2|hashlib).{0,80}order_id|order_id.{0,80}(hmac|sha256|hashlib|blake2)",
    re.IGNORECASE,
)
# Exceções explicadas: arquivo (relativo à raiz) -> motivo. Nenhuma hoje.
EXCECOES: Final[dict[str, str]] = {}


def _arquivos_de_texto() -> list[Path]:
    achados: list[Path] = []
    for pasta in ("src", "contratos", "config", "Prototipo"):
        for caminho in (RAIZ / pasta).rglob("*"):
            if (
                caminho.is_file()
                and caminho.suffix in SUFIXOS
                and not IGNORAR & set(caminho.relative_to(RAIZ).parts)
            ):
                achados.append(caminho)
    return achados


def test_nao_existe_pedido_ref_nem_valor_derivado_do_order_id_no_codigo() -> None:
    arquivos = _arquivos_de_texto()
    assert len(arquivos) > 100  # a varredura de fato leu o repositório
    violacoes: list[str] = []
    for caminho in arquivos:
        relativo = caminho.relative_to(RAIZ).as_posix()
        if relativo in EXCECOES:
            continue
        for numero, linha in enumerate(caminho.read_text(encoding="utf-8").splitlines(), 1):
            achou = [t for t in TERMOS_DERIVADOS if t in linha] or (
                ["hash do order_id"] if DERIVACAO.search(linha) else []
            )
            if achou:
                violacoes.append(f"{relativo}:{numero}: {achou[0]}")
    assert violacoes == []


def test_contratos_tratam_order_id_como_o_valor_do_dataset() -> None:
    """O Esquema_Card guarda ``order_id`` como identificador (texto), sem ``pedido_ref``."""
    corpo = json.loads(
        (RAIZ / "contratos" / "esquema_card" / "corpo_review_caso.json").read_text(encoding="utf-8")
    )
    assert "order_id" in corpo["properties"] and "pedido_ref" not in corpo["properties"]
    assert "order_id" in corpo["required"]
