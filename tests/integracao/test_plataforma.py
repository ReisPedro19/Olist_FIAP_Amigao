"""Integração final da plataforma (tarefa 23.6, issue #142; Req 1.1, 1.7, 15.1, 18.1, 29.7, 30.3,
34.5, 46.2, 46.3, com 2.6, 9.1, 21.2, 26.1, 36.1, 36.4, 36.7, 39.6 e 44.11).

Uma só aplicação real (``app_do_ambiente`` em ``demo``), pela API_Painel em processo
(``ClienteAsgi``), sobre a Carga_CSV pequena de ``test_cenario_integrado.py`` com uma avaliação de
1 estrela a mais. O que já tem teste ponta a ponta em ``tests/integracao`` não se repete aqui: os
sinais entre agentes (``test_cenario_integrado.py``), o ciclo do caso
(``test_ciclo_do_caso_ligado``), o order_id (``test_order_id_ponta_a_ponta``), o chat com dublês
(``test_chat.py``) e o PDCA entre duas subidas (``test_pdca.py``). Este módulo confere o Painel
com os quatro agentes ao mesmo tempo: Cards, ações, SSE, chat, Console_Admin, Log/Auditoria,
métricas, indicadores, PDCA e RBAC.

- **Data_Referencia fixa.** 2018-08-20, passada à Carga_CSV (Req 27.9) e igual em toda resposta.
- **Relógio injetado.** O fixture ``cenario`` fixa ``agora_utc`` em ``INSTANTE`` e confere, no fim
  de cada teste, que todo registro do log tem esse instante.
- **Modo_Simulado sem rede.** ``tests/conftest.py`` bloqueia sockets externos. Aqui, além disso, o
  ``TransporteHTTP`` dos adaptadores reais é trocado por um espião: nenhum pedido sai sem o teste
  pôr uma resposta gravada na fila, e os testes contam os pedidos.
- **Sem PII ao Gateway_LLM.** O ``AdaptadorSimulado`` real é envolvido por um espião que guarda tudo
  o que o modelo recebe.
- **Pendências como ``xfail(strict=True)``.** Seis critérios ainda não são atendidos pela app
  real: ``caso.novo`` e ``config.versao_mudou`` no SSE (Req 46.3), o caminho reativo do Reviews
  (Req 15.1), a própria ação no log do seller (Req 22.14), o ``card_id`` inteiro no log (Req
  22.8) e o perfil do subagente do Amigão (Req 29.11). Cada um tem a
  causa com arquivo e linha. Quando o dono corrigir, o teste passa e o ``strict`` obriga a tirar a
  marca.
"""

from __future__ import annotations

import asyncio
import json
import math
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

import pytest

from olist.llm.adaptador import PerfilLLM, RequisicaoAdaptador, RespostaNormalizada
from olist.llm.adaptadores.simulado import AdaptadorSimulado
from olist.llm.adaptadores.transporte import PedidoHTTP, RespostaHTTP, TransporteHTTP
from tests.api.apoio_admin import PERFIL_REAL, SEGREDO
from tests.api.apoio_amigao import formulario
from tests.api.cliente_asgi import ClienteAsgi, Resposta
from tests.api.contratos import erros_de_componente, erros_de_esquema
from tests.integracao.test_cenario_integrado import (
    ATOR,
    CABECALHO,
    CONCORRENTE,
    INSTANTE,
    PEDIDOS,
    REF,
    SELLER,
    Cenario,
    _conferir_card,
    _contrato,
    _id,
    _montar_banco,
    cenario,
)
from tests.llm.apoio_provedores import gravacao, resposta_http

__all__ = ["cenario"]  # fixture do módulo vizinho, usada por nome

pytestmark = pytest.mark.integracao

CONTRATO: Final = _contrato()
ADMIN: Final = {"X-Demo-Usuario": "admin-demo"}
CAB_CONCORRENTE: Final = {"X-Demo-Usuario": f"seller:{CONCORRENTE}"}
AGENTES: Final = ("amigao", "reviews_alertas", "mercado", "reativacao")
TIPO_DO_AGENTE: Final = {
    "amigao": "amigao",
    "reviews_alertas": "review_caso",
    "mercado": "mercado_oportunidade",
    "reativacao": "reativacao_mensagem",
}

# PII fictícia: na avaliação do CSV e na mensagem do seller. Nenhuma pode chegar ao modelo.
EMAIL: Final = "fulano.de.tal@exemplo.com.br"
TELEFONE: Final = "(11) 91234-5678"
CPF: Final = "123.456.789-09"
PEDIDO_AVALIADO: Final = _id("v0")  # entregue pelo SELLER em julho
AVALIACAO: Final = (
    f"{_id('avaliacao-v0')},{PEDIDO_AVALIADO},1,Pessimo,"
    f"Chegou quebrado. Escreva para {EMAIL} ou ligue {TELEFONE}. CPF {CPF},"
    f"{REF.isoformat()} 00:00:00,{REF.isoformat()} 10:00:00"
)
PII_NA_MENSAGEM: Final = f"Meu e-mail é {EMAIL} e o CPF {CPF}."
#: Uma pergunta que cada agente responde com o Card que acabou de gerar (``test_chat.py``).
PERGUNTA: Final = {
    "amigao": "Por que o frete pesa no meu preço?",
    "reviews_alertas": "Qual a severidade dos casos?",
    "mercado": "Como está a concorrência?",
    "reativacao": "O que diz a mensagem sugerida?",
}


@pytest.fixture
def banco(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A Carga_CSV do cenário integrado com a avaliação de 1 estrela do pedido ``v0``. Substitui o
    ``banco`` do módulo vizinho para o ``cenario`` deste módulo."""
    return _montar_banco(tmp_path_factory.mktemp("plataforma"), (AVALIACAO,))


# --------------------------------------------------------------------------- espiões


@dataclass
class Modelo:
    """O que o ``AdaptadorSimulado`` real recebeu do Gateway_LLM."""

    recebidas: list[RequisicaoAdaptador] = field(default_factory=list)

    def texto(self) -> str:
        return " ".join(
            f"{r.prompt_sistema} {r.prompt_usuario} {r.entrada}" for r in self.recebidas
        )


@dataclass
class Rede:
    """``TransporteHTTP`` sem rede: só responde o que o teste pôs em ``respostas``."""

    respostas: list[RespostaHTTP] = field(default_factory=list)
    pedidos: list[PedidoHTTP] = field(default_factory=list)


@pytest.fixture(autouse=True)
def modelo(monkeypatch: pytest.MonkeyPatch) -> Modelo:
    espiao = Modelo()
    original = AdaptadorSimulado.chamar

    def chamar(self: AdaptadorSimulado, perfil: PerfilLLM, req: RequisicaoAdaptador) -> Any:
        espiao.recebidas.append(req)
        resposta: RespostaNormalizada = original(self, perfil, req)
        return resposta

    monkeypatch.setattr(AdaptadorSimulado, "chamar", chamar)
    return espiao


@pytest.fixture(autouse=True)
def rede(monkeypatch: pytest.MonkeyPatch) -> Iterator[Rede]:
    espiao = Rede()

    def requisitar(self: TransporteHTTP, pedido: PedidoHTTP) -> RespostaHTTP:
        espiao.pedidos.append(pedido)
        if not espiao.respostas:
            raise AssertionError(f"pedido de rede sem resposta gravada: {pedido.url}")
        return espiao.respostas.pop(0)

    monkeypatch.setattr(TransporteHTTP, "requisitar", requisitar)
    yield espiao
    assert espiao.respostas == [], "resposta gravada que nenhum pedido consumiu"


# --------------------------------------------------------------------------- apoio


def _ok(resposta: Resposta, status: int = 200) -> Any:
    assert resposta.status == status, resposta.corpo[:400]
    return resposta.json()


def _analisar(cenario: Cenario, **campos: Any) -> dict[str, Any]:
    corpo = formulario(seller_id=SELLER, **campos)
    card: dict[str, Any] = _ok(
        cenario.cliente.post("/v1/agentes/amigao/analises", json_corpo=corpo, cabecalhos=CABECALHO)
    )
    return card


def _acao(cenario: Cenario, card: dict[str, Any], tipo: str, id_acao: str) -> Resposta:
    return cenario.cliente.post(
        "/v1/acoes",
        json_corpo={
            "id_acao": id_acao,
            "tipo": tipo,
            "card_id": card["card_id"],
            "versao_card": card["versao_card"],
            "payload": {},
            "ator": ATOR,
        },
        cabecalhos=CABECALHO,
    )


def _enviar(cliente: ClienteAsgi, metodo: str, caminho: str, corpo: Any) -> Resposta:
    return cliente.requisitar(
        metodo,
        caminho,
        cabecalhos={**ADMIN, "Content-Type": "application/json"},
        corpo=json.dumps(corpo).encode("utf-8"),
    )


def _quatro_agentes(cenario: Cenario) -> dict[str, dict[str, Any]]:
    """Roda cada agente uma vez, como o Painel faz, e devolve um Card de cada."""
    amigao = _analisar(cenario)
    assert cenario.app.state.servico_reviews.varrer_dia(REF).falhas == 0
    (caso, *_) = cenario.ok("/v1/reviews/casos")["itens"]
    (mercado, *_) = cenario.ok("/v1/mercado/oportunidades")["itens"]
    (elegivel, *_) = cenario.fila("elegivel")
    mensagem = cenario.ok(f"/v1/reativacao/mensagens/{elegivel['cliente_pseudo']}")
    return {
        "amigao": amigao,
        "reviews_alertas": caso,
        "mercado": mercado,
        "reativacao": mensagem,
    }


def _quadros(corpo: bytes) -> list[tuple[str, dict[str, Any]]]:
    achados: list[tuple[str, dict[str, Any]]] = []
    for quadro in corpo.decode("utf-8").split("\n\n"):
        campos = dict(linha.partition(": ")[::2] for linha in quadro.split("\n") if ": " in linha)
        if "event" in campos:
            achados.append((campos["event"], json.loads(campos["data"])))
    return achados


def _conversar(cenario: Cenario, agente: str, mensagem: str) -> tuple[int, dict[str, str], bytes]:
    async def caso() -> tuple[int, dict[str, str], bytes]:
        async with cenario.cliente.transmitir(
            f"/v1/agentes/{agente}/chat",
            cabecalhos=CABECALHO,
            metodo="POST",
            json_corpo={"seller_id": SELLER, "mensagem": mensagem},
        ) as fluxo:
            return fluxo.status, dict(fluxo.cabecalhos), await fluxo.ler_corpo_ate_o_fim()

    return asyncio.run(caso())


def _contexto(cenario: Cenario) -> dict[str, Any]:
    contexto: dict[str, Any] = cenario.ok(f"/v1/contexto?seller_id={SELLER}")
    assert erros_de_componente(CONTRATO, "Contexto", contexto) == []
    return contexto


# --------------------------------------------------------------------------- Req 1.1, 1.7, 18.1


def test_o_painel_mostra_os_cards_dos_quatro_agentes_com_a_data_referencia_fixa(
    cenario: Cenario,
) -> None:
    """Req 1.1 e 1.7: cada agente devolve a saída ao Painel, e ``GET /v1/cards`` lista os Cards
    dos quatro, cada um no Esquema_Card 1.1, só do seller, com a Data_Referencia da carga."""
    gerados = _quatro_agentes(cenario)

    lista = cenario.ok(f"/v1/cards?seller_id={SELLER}&limite=100")
    assert erros_de_componente(CONTRATO, "ListaCards", lista) == []
    assert lista["proximo_cursor"] is None
    for card in lista["itens"]:
        _conferir_card(card)
        assert cenario.ok(f"/v1/cards/{card['card_id']}") == card
    assert {c["tipo"] for c in lista["itens"]} == set(TIPO_DO_AGENTE.values())
    ids = {c["card_id"] for c in lista["itens"]}
    assert {c["card_id"] for c in gerados.values()} <= ids

    for agente, tipo in TIPO_DO_AGENTE.items():
        filtrada = cenario.ok(f"/v1/cards?seller_id={SELLER}&agente={agente}&limite=100")
        assert {c["tipo"] for c in filtrada["itens"]} == {tipo}

    contexto = _contexto(cenario)
    assert contexto["data_referencia"] == REF.isoformat() and contexto["modo_simulado"] is True
    assert contexto["agentes"] == [{"agente": a, "habilitado": True} for a in AGENTES]

    # A tela Início conta o que está na lista de Cards: os números não vêm de outro lugar.
    inicio = cenario.ok(f"/v1/inicio?seller_id={SELLER}")
    assert erros_de_componente(CONTRATO, "Inicio", inicio) == []
    assert inicio["data_referencia"] == REF.isoformat()
    assert {a["agente"] for a in inicio["agentes"]} == set(AGENTES)
    valores = {i["id"]: i["valor"] for i in inicio["indicadores"]}
    casos = [c for c in lista["itens"] if c["tipo"] == "review_caso"]
    assert valores["casos_em_aberto"] == sum(c["estado"] == "aberto" for c in casos)
    assert valores["oportunidades_novas"] == sum(
        c["tipo"] == "mercado_oportunidade" and c["estado"] == "nova" for c in lista["itens"]
    )
    assert all(i["origem"]["data_referencia"] == REF.isoformat() for i in inicio["indicadores"])

    # O concorrente, outro seller da mesma carga, não vê nenhum Card do SELLER.
    alheia = _ok(
        cenario.cliente.get(f"/v1/cards?seller_id={CONCORRENTE}", cabecalhos=CAB_CONCORRENTE)
    )
    assert ids.isdisjoint({c["card_id"] for c in alheia["itens"]})
    assert {c["seller_id"] for c in alheia["itens"]} <= {CONCORRENTE}


def test_a_fila_da_reativacao_so_tem_clientes_de_primeira_compra_do_seller(
    cenario: Cenario,
) -> None:
    """Req 18.1: o agendador diário avalia os Clientes Únicos de primeira compra do seller. Na
    carga, ``v0`` a ``v39``, ``z`` e ``q`` compraram uma vez do SELLER. O cliente ``r`` recomprou,
    e só do CONCORRENTE, então não entra na fila do SELLER."""
    clientes = [f"v{n}" for n in range(40)] + ["z", "q"]
    primeira_compra = {cenario.pseudo(c) for c in clientes}
    elegiveis = {i["cliente_pseudo"] for i in cenario.fila("elegivel")}
    excluidos = {i["cliente_pseudo"] for i in cenario.fila("excluido")}
    assert elegiveis and elegiveis | excluidos <= primeira_compra
    assert cenario.pseudo("r") not in elegiveis | excluidos


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Req 15.1 sem caminho na app real: src/olist/nucleo/servico_reviews.py:83 "
        "(avaliacoes_do_dia devolve ()) e src/olist/agentes/reviews/pipeline.py:16 (entrada "
        "reativa não ligada). Pendência do dev-backend."
    ),
)
def test_avaliacao_de_uma_estrela_vira_card_do_reviews_no_painel(cenario: Cenario) -> None:
    """Req 15.1: a avaliação de 1 estrela registrada na Data_Referencia vira Card no Painel."""
    assert cenario.app.state.servico_reviews.varrer_dia(REF).falhas == 0
    casos = cenario.ok("/v1/reviews/casos")["itens"]
    assert PEDIDO_AVALIADO in {c["corpo"].get("order_id") for c in casos}


# --------------------------------------------------------------------------- Req 9.1, 26.1


def test_p95_do_amigao_pela_api_fica_abaixo_de_3_s(cenario: Cenario) -> None:
    """Req 9.1 e 26.1 na app inteira (rota, Montador, Estado e log), sobre a Carga_CSV pequena. O
    p95 sobre o dataset real fica em ``test_amigao_p95_dataset.py``. ``perf_counter`` é relógio
    monotônico de duração, não data: nenhum cálculo de negócio o lê."""
    duracoes: list[float] = []
    for n in range(30):
        corpo = formulario(seller_id=SELLER, id_formulario=str(uuid.UUID(int=n + 1)), preco=80 + n)
        inicio = time.perf_counter()
        resposta = cenario.cliente.post(
            "/v1/agentes/amigao/analises", json_corpo=corpo, cabecalhos=CABECALHO
        )
        duracoes.append(time.perf_counter() - inicio)
        card = _ok(resposta)
        assert card["estado"] == "analisado" and card["data_referencia"] == REF.isoformat()
    p95 = sorted(duracoes)[math.ceil(0.95 * len(duracoes)) - 1]
    assert p95 < 3.0, f"p95 = {p95:.3f} s"
    lista = cenario.ok(f"/v1/cards?seller_id={SELLER}&agente=amigao&limite=100")
    assert len({c["card_id"] for c in lista["itens"]}) == 30, "um Card por formulário"


# --------------------------------------------------------------------------- ações


ID_ACAO: Final = "7a1c2d54-8a7e-4b0e-9d6a-1c2b3a4d5e01"
ID_ACAO_2: Final = "7a1c2d54-8a7e-4b0e-9d6a-1c2b3a4d5e02"


def test_acao_repetida_e_idempotente_e_versao_antiga_da_conflito(cenario: Cenario) -> None:
    """Req 2.6 e Properties F3 e F4 na app real: o mesmo ``id_acao`` devolve a mesma resposta
    sem repetir efeito nem log; ``versao_card`` antiga dá 409 e nada muda."""
    card = _analisar(cenario)
    primeira = _ok(_acao(cenario, card, "aplicar_preco_sugerido", ID_ACAO))
    assert erros_de_componente(CONTRATO, "AcaoResposta", primeira) == []
    assert primeira["card"]["versao_card"] == card["versao_card"] + 1
    _conferir_card(primeira["card"])

    repetida = _ok(_acao(cenario, card, "aplicar_preco_sugerido", ID_ACAO))
    assert repetida == primeira
    assert len(cenario.eventos("acao_registrada")) == 1

    conflito = _acao(cenario, card, "ignorar_recomendacao", ID_ACAO_2)
    assert (conflito.status, conflito.json()["codigo"]) == (409, "CONFLITO_VERSAO")
    assert erros_de_componente(CONTRATO, "Erro", conflito.json()) == []

    reutilizado = _acao(cenario, primeira["card"], "ignorar_recomendacao", ID_ACAO)
    assert (reutilizado.status, reutilizado.json()["codigo"]) == (422, "ACAO_NAO_PERMITIDA")
    assert "id_acao_reutilizado" in {d["motivo"] for d in reutilizado.json()["detalhes"]}

    atual = cenario.ok(f"/v1/cards/{card['card_id']}")
    assert atual == primeira["card"]
    assert len(cenario.eventos("acao_registrada")) == 1


# --------------------------------------------------------------------------- SSE (Req 46.3)


async def _proximo_evento(fluxo: Any, espera_s: float) -> tuple[str, dict[str, Any]]:
    bloco: bytes = await asyncio.wait_for(fluxo.ler_bloco(), timeout=espera_s)
    (evento,) = _quadros(bloco)
    return evento


def test_acao_publica_card_atualizado_no_sse_so_para_o_dono_do_card(cenario: Cenario) -> None:
    """Req 46.3 e 1.7: a ação aceita chega ao stream do seller como ``card.atualizado``, com o
    mesmo Card da resposta, e não chega ao stream de outro seller."""
    card = _analisar(cenario)

    async def caso() -> tuple[dict[str, Any], tuple[str, dict[str, Any]]]:
        async with (
            cenario.cliente.transmitir("/v1/stream/eventos", cabecalhos=CABECALHO) as dono,
            cenario.cliente.transmitir("/v1/stream/eventos", cabecalhos=CAB_CONCORRENTE) as outro,
        ):
            assert (dono.status, outro.status) == (200, 200)
            assert await dono.ler_bloco() == b"retry: 3000\n\n"
            assert await outro.ler_bloco() == b"retry: 3000\n\n"
            resposta = await cenario.cliente.requisitar_assincrono(
                "POST",
                "/v1/acoes",
                cabecalhos={**CABECALHO, "Content-Type": "application/json"},
                corpo=json.dumps(
                    {
                        "id_acao": ID_ACAO,
                        "tipo": "aplicar_preco_sugerido",
                        "card_id": card["card_id"],
                        "versao_card": card["versao_card"],
                        "payload": {},
                        "ator": ATOR,
                    }
                ).encode("utf-8"),
            )
            evento = await _proximo_evento(dono, 5.0)
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(outro.ler_bloco(), timeout=0.3)
            return _ok(resposta), evento

    resposta, (tipo, dados) = asyncio.run(caso())
    assert tipo == "card.atualizado"
    assert erros_de_componente(CONTRATO, "EventoCardAtualizado", dados) == []
    assert dados["card"] == resposta["card"]
    assert cenario.app.state.fonte_eventos.abertas == 0
    assert cenario.eventos("sse_descartado") == []


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Req 46.3 (novo caso): src/olist/composicao/reviews.py:176 liga o AbridorDeCasos ao "
        "PublicadorEventosDescartado, e o caso.novo vai ao log como sse_descartado em vez do "
        "canal SSE da app (composicao/app.py:130). Pendência do dev-backend."
    ),
)
def test_caso_novo_do_reviews_chega_ao_painel_pelo_sse(cenario: Cenario) -> None:
    async def caso() -> tuple[str, dict[str, Any]]:
        async with cenario.cliente.transmitir("/v1/stream/eventos", cabecalhos=CABECALHO) as dono:
            await dono.ler_bloco()  # retry
            resultado = await asyncio.to_thread(cenario.app.state.servico_reviews.varrer_dia, REF)
            assert resultado.falhas == 0
            return await _proximo_evento(dono, 2.0)

    tipo, dados = asyncio.run(caso())
    assert tipo == "caso.novo"
    _conferir_card(dados["card"])
    assert cenario.eventos("sse_descartado") == []


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Req 46.3 (mudança de Versao_Configuracao): nenhum código de src/ publica "
        "config.versao_mudou; o ConfiguracaoViva não tem porta para o canal SSE da app. "
        "Pendência do dev-backend."
    ),
)
def test_mudanca_de_versao_de_configuracao_chega_ao_administrador_pelo_sse(
    cenario: Cenario,
) -> None:
    caminho = "/v1/admin/agentes/amigao/config"
    conteudo = cenario.cliente.get(caminho, cabecalhos=ADMIN).json()["conteudo"]

    async def caso() -> tuple[str, dict[str, Any]]:
        async with cenario.cliente.transmitir("/v1/stream/eventos", cabecalhos=ADMIN) as admin:
            await admin.ler_bloco()  # retry
            resposta = await cenario.cliente.requisitar_assincrono(
                "PUT",
                caminho,
                cabecalhos={**ADMIN, "Content-Type": "application/json"},
                corpo=json.dumps({**conteudo, "habilitado": False}).encode("utf-8"),
            )
            assert resposta.status == 200
            return await _proximo_evento(admin, 2.0)

    tipo, dados = asyncio.run(caso())
    assert tipo == "config.versao_mudou"
    assert erros_de_componente(CONTRATO, "EventoConfigVersaoMudou", dados) == []


# --------------------------------------------------------------------------- chat (Req 46.2)


@pytest.mark.parametrize("agente", AGENTES)
def test_o_chat_de_cada_agente_responde_em_streaming_com_um_unico_fim(
    cenario: Cenario, agente: str
) -> None:
    """Req 46.2 e 39.6: eventos incrementais ``chat.delta`` e um só ``chat.fim`` no contrato, e
    o Card citado é o que o agente acabou de gerar para o seller."""
    gerado = _quatro_agentes(cenario)[agente]
    status, cabecalhos, corpo = _conversar(cenario, agente, PERGUNTA[agente])
    assert status == 200
    assert cabecalhos["content-type"] == "text/event-stream; charset=utf-8"
    eventos = _quadros(corpo)
    tipos = [t for t, _ in eventos]
    assert tipos[-1] == "chat.fim" and tipos.count("chat.fim") == 1
    assert set(tipos[:-1]) == {"chat.delta"}
    for _, dados in eventos[:-1]:
        assert erros_de_componente(CONTRATO, "EventoChatDelta", dados) == []
    fim = eventos[-1][1]
    assert erros_de_componente(CONTRATO, "EventoChatFim", fim) == []
    # Cada delta é uma frase já validada (R-14), e o texto final é a junção delas.
    frases = " ".join(d["texto"] for _, d in eventos[:-1])
    assert frases.split() == fim["texto_final"].split()
    for card in fim["cards"]:
        _conferir_card(card)
    assert gerado["card_id"] in {c["card_id"] for c in fim["cards"]}
    # A conversa não vai ao log em texto.
    assert PERGUNTA[agente] not in repr(cenario.app.state.log.consultar())


def test_nenhuma_pii_chega_ao_gateway_llm_nos_quatro_agentes_e_nos_chats(
    cenario: Cenario, modelo: Modelo
) -> None:
    """Req 11.9, 21.2 e 39.6: com a avaliação do CSV com e-mail, telefone e CPF, e a mesma PII na
    mensagem do seller, o modelo não recebe PII, pseudônimo nem identificador de cliente."""
    _quatro_agentes(cenario)
    assert modelo.recebidas, "os agentes precisam chamar o Gateway_LLM"
    for agente in AGENTES:
        antes = len(modelo.recebidas)
        mensagem = f"{PERGUNTA[agente]} {PII_NA_MENSAGEM}"
        assert _conversar(cenario, agente, mensagem)[0] == 200
        assert len(modelo.recebidas) > antes, f"o chat de {agente} precisa chamar o modelo"
    visto = modelo.texto()
    proibidos = {EMAIL, TELEFONE, CPF, "91234-5678", "123.456.789", "cp1_"}
    proibidos |= {f"c{_id(p.nome)}" for p in PEDIDOS}  # customer_id da carga
    assert sorted(p for p in proibidos if p in visto) == []
    # O texto do cliente também não vai ao log (Req 21.2). O log pode guardar o
    # ``cliente_pseudo`` para auditoria (``lgpd.md``, F-06), mas os eventos do Gateway_LLM não.
    registro = cenario.app.state.log.consultar()
    assert sorted(p for p in (EMAIL, TELEFONE, CPF) if p in repr(registro)) == []
    do_gateway = [e for e in registro if e.evento.startswith("llm_")]
    assert do_gateway and "cp1_" not in repr(do_gateway)


# --------------------------------------------------------------------------- Req 29.7, 30.3


def _rota_do_agente(cenario: Cenario, agente: str) -> Resposta:
    """A rota que o Painel chama para a tela do agente."""
    if agente == "amigao":
        return cenario.cliente.post(
            "/v1/agentes/amigao/analises",
            json_corpo=formulario(seller_id=SELLER),
            cabecalhos=CABECALHO,
        )
    if agente == "mercado":
        return cenario.get("/v1/mercado/oportunidades")
    if agente == "reativacao":
        return cenario.get("/v1/reativacao/fila?status=elegivel")
    return cenario.get("/v1/reviews/casos")


@pytest.mark.parametrize("agente", AGENTES)
def test_agente_desabilitado_por_recarga_quente_para_e_volta_sem_reiniciar(
    cenario: Cenario, agente: str
) -> None:
    """Req 29.7 e 30.3: o Administrador desabilita o agente, a versão nova vale na mesma app, o
    Painel recebe ``habilitado = false`` e o agente deixa de responder. O rollback o religa."""
    caminho = f"/v1/admin/agentes/{agente}/config"
    conteudo = _ok(cenario.cliente.get(caminho, cabecalhos=ADMIN))["conteudo"]
    antes = cenario.app.state.configuracao.vigente().versao

    desligado = _ok(_enviar(cenario.cliente, "PUT", caminho, {**conteudo, "habilitado": False}))
    assert desligado["versao"] == antes + 1
    assert {a["agente"]: a["habilitado"] for a in _contexto(cenario)["agentes"]} == {
        a: a != agente for a in AGENTES
    }
    chat = _conversar(cenario, agente, "Explique este resultado.")
    assert chat[0] == 409 and json.loads(chat[2])["codigo"] == "AGENTE_DESABILITADO"
    if agente == "reviews_alertas":
        # O Orquestrador não encaminha os eventos da varredura ao agente desabilitado.
        assert cenario.app.state.servico_reviews.varrer_dia(REF).falhas == 0
        assert cenario.ok("/v1/reviews/casos")["itens"] == []
    else:
        parado = _rota_do_agente(cenario, agente)
        assert (parado.status, parado.json()["codigo"]) == (409, "AGENTE_DESABILITADO")

    religado = _ok(
        _enviar(cenario.cliente, "POST", f"/v1/admin/agentes/{agente}/rollback", {"versao": antes})
    )
    assert religado["versao"] == antes + 2 and religado["conteudo"] == conteudo
    assert all(a["habilitado"] for a in _contexto(cenario)["agentes"])
    if agente == "reviews_alertas":
        assert cenario.app.state.servico_reviews.varrer_dia(REF).falhas == 0
        assert cenario.ok("/v1/reviews/casos")["itens"]
    else:
        assert _rota_do_agente(cenario, agente).status == 200

    # Recarga_Quente: a mesma app, subida uma vez, com as duas mudanças auditadas.
    assert len(cenario.eventos("api_subida")) == 1
    alteracoes = cenario.eventos("config_alterada")
    assert [(e.detalhes["item"], e.detalhes["origem"]) for e in alteracoes] == [
        (agente, "edicao"),
        (agente, "rollback"),
    ]
    assert {e.detalhes["responsavel"] for e in alteracoes} == {"admin-demo"}


# --------------------------------------------------------------------------- Console_Admin


def test_console_admin_troca_o_perfil_e_o_modo_simulado_sem_rede_nem_segredo_exposto(
    cenario: Cenario, rede: Rede, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Req 34.5, 36.1, 36.4 e 36.7. O teste de conexão do perfil simulado não usa rede. O do
    perfil real faz uma chamada de verificação, sem dado real, à resposta gravada. Com o
    Modo_Simulado ligado, nem a Global apontando para o perfil real ativo faz o Gateway sair da
    máquina. A troca do Modo_Simulado vale na hora, nos dois sentidos."""
    monkeypatch.setenv(PERFIL_REAL["segredo_ref"], SEGREDO)  # fictício, só do teste
    cliente = cenario.cliente
    perfis = "/v1/admin/perfis-llm"
    modo = "/v1/admin/modo-simulado"

    simulado = _ok(cliente.post(f"{perfis}/simulado-padrao/testar", cabecalhos=ADMIN))
    assert erros_de_componente(CONTRATO, "ResultadoTeste", simulado) == []
    assert (simulado["ok"], simulado["ts"]) == (True, "2018-08-20T15:00:00Z")
    sem_real = _enviar(cliente, "PUT", modo, {"modo_simulado": False})
    assert (sem_real.status, sem_real.json()["detalhes"]) == (
        422,
        [{"campo": "modo_simulado", "motivo": "sem_perfil_real_ativo"}],
    )
    assert rede.pedidos == []

    sucesso = resposta_http(gravacao("openai")["cenarios"]["sucesso"]["resposta"])
    rede.respostas = [sucesso, sucesso]  # o teste e a ativação
    _ok(_enviar(cliente, "POST", perfis, PERFIL_REAL), 201)
    teste = _ok(cliente.post(f"{perfis}/{PERFIL_REAL['id']}/testar", cabecalhos=ADMIN))
    assert (teste["ok"], teste["motivo"]) == (True, None)
    ativado = _ok(
        _enviar(cliente, "PUT", f"{perfis}/{PERFIL_REAL['id']}", {**PERFIL_REAL, "ativo": True})
    )
    assert ativado["ativo"] is True and ativado["segredo_presente"] is True
    assert len(rede.pedidos) == 2
    verificacao = b" ".join(p.corpo or b"" for p in rede.pedidos)
    assert SELLER.encode() not in verificacao and b"cp1_" not in verificacao

    # O Amigão passa a usar o perfil real, ainda com o Modo_Simulado ligado. A Global não pode
    # apontar para perfil externo: os subagentes do Reviews e da Reativação tratam dado de cliente
    # (perfil_externo_nao_permitido).
    caminho = "/v1/admin/agentes/amigao/config"
    amigao = _ok(cliente.get(caminho, cabecalhos=ADMIN))["conteudo"]
    _ok(_enviar(cliente, "PUT", caminho, {**amigao, "llm": {"perfil": PERFIL_REAL["id"]}}))
    card = _analisar(cenario)
    assert card["modo_simulado"] is True and card["perfil_usado"] == "simulado-padrao"
    assert len(rede.pedidos) == 2, "Modo_Simulado ligado não pode chamar o provedor real"

    # Modo_Simulado desligado: a análise seguinte vai ao perfil real, sem PII nem pseudônimo. A
    # resposta gravada não é o JSON do S6, então o Card sai com o Texto_Padrao (Req 33.5).
    assert _ok(_enviar(cliente, "PUT", modo, {"modo_simulado": False})) == {"modo_simulado": False}
    assert _contexto(cenario)["modo_simulado"] is False
    rede.respostas = [sucesso]
    real = _analisar(cenario, id_formulario=str(uuid.UUID(int=6)))
    assert real["modo_simulado"] is False and real["texto_padrao"] is True
    assert len(rede.pedidos) == 3 and rede.pedidos[2].url.startswith(PERFIL_REAL["endpoint"])
    enviado = rede.pedidos[2].corpo or b""
    assert SELLER.encode() not in enviado and b"cp1_" not in enviado
    assert rede.pedidos[2].cabecalhos["Authorization"] == f"Bearer {SEGREDO}"

    # Religado, nada mais sai da máquina (Req 36.1, 36.4).
    assert _ok(_enviar(cliente, "PUT", modo, {"modo_simulado": True})) == {"modo_simulado": True}
    assert _contexto(cenario)["modo_simulado"] is True
    novo = _analisar(cenario, id_formulario=str(uuid.UUID(int=7)))
    assert novo["modo_simulado"] is True and novo["perfil_usado"] == "simulado-padrao"
    assert len(rede.pedidos) == 3

    origens = [e.detalhes["origem"] for e in cenario.eventos("config_alterada")]
    assert origens.count("modo_simulado") == 2
    assert len(cenario.eventos("perfil_llm_ativacao_alterada")) == 1
    assert len(cenario.eventos("perfil_llm_testado")) == 2
    # O segredo só aparece no cabeçalho do pedido ao provedor: nem no log nem na API.
    assert SEGREDO not in repr(cenario.app.state.log.consultar())
    assert SEGREDO not in cliente.get(perfis, cabecalhos=ADMIN).corpo.decode("utf-8")


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Req 29.8 e 29.11: a config efetiva do explicador_amigao mostra llm.perfil com origem "
        "subagente, mas src/olist/agentes/amigao/pipeline.py:148 monta o ConfigLLM do S6 com "
        "os valores efetivos do agente, e o perfil do subagente não chega ao Gateway_LLM. "
        "Pendência do engenheiro-ia."
    ),
)
def test_perfil_do_subagente_do_amigao_vale_na_chamada_ao_gateway(
    cenario: Cenario, rede: Rede, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(PERFIL_REAL["segredo_ref"], SEGREDO)  # fictício, só do teste
    cliente = cenario.cliente
    perfis = "/v1/admin/perfis-llm"
    sucesso = resposta_http(gravacao("openai")["cenarios"]["sucesso"]["resposta"])
    rede.respostas = [sucesso]  # a ativação
    _ok(_enviar(cliente, "POST", perfis, PERFIL_REAL), 201)
    _ok(_enviar(cliente, "PUT", f"{perfis}/{PERFIL_REAL['id']}", {**PERFIL_REAL, "ativo": True}))
    caminho = "/v1/admin/agentes/amigao/config"
    amigao = _ok(cliente.get(caminho, cabecalhos=ADMIN))["conteudo"]
    amigao["subagentes"]["explicador_amigao"]["llm"] = {"perfil": PERFIL_REAL["id"]}
    _ok(_enviar(cliente, "PUT", caminho, amigao))
    efetiva = _ok(
        cliente.get("/v1/admin/agentes/explicador_amigao/config/efetiva", cabecalhos=ADMIN)
    )
    origem = {c["caminho"]: (c["valor"], c["origem"]) for c in efetiva["campos"]}
    assert origem["llm.perfil"] == (PERFIL_REAL["id"], "subagente")
    _ok(_enviar(cliente, "PUT", "/v1/admin/modo-simulado", {"modo_simulado": False}))
    rede.respostas = [sucesso]
    try:
        _analisar(cenario)
        assert len(rede.pedidos) == 2, "o S6 não chamou o perfil configurado no subagente"
    finally:
        rede.respostas = []


# --------------------------------------------------------------------------- Log/Auditoria


def test_log_e_auditoria_ligam_a_acao_a_correlacao_e_respeitam_o_seller(cenario: Cenario) -> None:
    """Req 2.9, 22.8 e 22.14: a ação aceita entra no log, antes do Card, com a correlação da
    resposta, e o Administrador reconstitui a decisão por ela. O outro seller não vê a entrada nem
    pode pedir o log de outro seller, e a auditoria da configuração fica no log. A visibilidade da
    própria ação para o seller está em ``test_o_seller_ve_no_log_a_propria_acao`` (xfail)."""
    card = _analisar(cenario)
    resposta = _acao(cenario, card, "aplicar_preco_sugerido", ID_ACAO)
    _ok(resposta)
    correlacao = resposta.cabecalhos["x-correlacao"]
    filtro = f"/v1/log?tipo_evento=acao_registrada&correlacao={correlacao}"

    admin = _ok(cenario.cliente.get(filtro, cabecalhos=ADMIN))
    (entrada,) = admin["itens"]
    assert erros_de_componente(CONTRATO, "EntradaLog", entrada) == []
    assert (entrada["agente"], entrada["ts"]) == ("amigao", INSTANTE.isoformat())
    assert '"tipo":"aplicar_preco_sugerido"' in (entrada["acao"] or "")
    alheio = _ok(cenario.cliente.get(filtro, cabecalhos=CAB_CONCORRENTE))
    assert alheio["itens"] == [] and alheio["total"] == 0
    # O concorrente não fez nenhuma requisição que grave log: o log dele fica vazio, mesmo com
    # entradas do SELLER sem ``seller_id`` em ``detalhes`` (``amigao_analise``, ``llm_chamada``).
    todo_alheio = _ok(cenario.cliente.get("/v1/log?limite=100", cabecalhos=CAB_CONCORRENTE))
    assert todo_alheio["itens"] == [] and todo_alheio["total"] == 0
    negado = cenario.get(f"/v1/log?seller_id={CONCORRENTE}")
    assert (negado.status, negado.json()["codigo"]) == (403, "ACESSO_NEGADO")

    caminho = "/v1/admin/agentes/mercado/config"
    conteudo = _ok(cenario.cliente.get(caminho, cabecalhos=ADMIN))["conteudo"]
    _ok(_enviar(cenario.cliente, "PUT", caminho, {**conteudo, "habilitado": False}))
    auditoria = _ok(cenario.cliente.get("/v1/log?tipo_evento=config_alterada", cabecalhos=ADMIN))
    assert [e["tipo_evento"] for e in auditoria["itens"]] == ["config_alterada"]

    # O seller não recebe pseudônimo nem PII pela rota, nem das entradas que vê.
    proprio = cenario.get("/v1/log?limite=100")
    assert proprio.status == 200 and "cp1_" not in proprio.corpo.decode("utf-8")


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Req 22.14: src/olist/nucleo/acoes.py:928 grava detalhes.seller_id sem chaves_isentas, "
        "e o seller_id de 32 hexadecimais do Olist vira [omitido] (também em "
        "decisao_humana.usuario_id). src/olist/api/rotas/log.py:100-102 então esconde do seller a "
        "própria ação. Pendência do dev-backend (isentar seller_id validado, como na RAPI-P17)."
    ),
)
def test_o_seller_ve_no_log_a_propria_acao(cenario: Cenario) -> None:
    card = _analisar(cenario)
    resposta = _acao(cenario, card, "aplicar_preco_sugerido", ID_ACAO)
    _ok(resposta)
    filtro = f"/v1/log?tipo_evento=acao_registrada&correlacao={resposta.cabecalhos['x-correlacao']}"
    (entrada,) = cenario.ok(filtro)["itens"]
    assert erros_de_componente(CONTRATO, "EntradaLog", entrada) == []
    assert f"seller:{SELLER}" in (entrada["decisao_humana"] or "")


#: ``card_id`` que o gerador do Amigão (``uuid4``, ``api/rotas/amigao.py:128``) produziu numa
#: execução da suíte e que a rota do log mutilou: a sequência de dígitos casa com um padrão de PII.
HEX_COM_DIGITOS: Final = "19e8162188364217"


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Req 22.8: src/olist/api/rotas/log.py:106 (_limpar) aplica os padrões de PII a todo "
        "texto de acao, inclusive ao card_id. Um card_id cujo hexadecimal tem uma sequência longa "
        "de dígitos sai como card-amigao-19e<mascarado>, e a decisão não se reconstitui pelo log. "
        "Com uuid4 isso acontece ao acaso (achado como falha intermitente). Pendência do "
        "dev-backend, com seguranca-lgpd."
    ),
)
def test_o_log_mostra_o_card_id_da_acao_inteiro(
    cenario: Cenario, monkeypatch: pytest.MonkeyPatch
) -> None:
    import olist.api.rotas.amigao as rota_amigao

    monkeypatch.setattr(
        rota_amigao.uuid, "uuid4", lambda: uuid.UUID(hex=HEX_COM_DIGITOS + "0" * 16)
    )
    card = _analisar(cenario)
    assert card["card_id"] == f"card-amigao-{HEX_COM_DIGITOS}"
    resposta = _acao(cenario, card, "aplicar_preco_sugerido", ID_ACAO)
    _ok(resposta)
    filtro = f"/v1/log?tipo_evento=acao_registrada&correlacao={resposta.cabecalhos['x-correlacao']}"
    (entrada,) = _ok(cenario.cliente.get(filtro, cabecalhos=ADMIN))["itens"]
    assert card["card_id"] in (entrada["acao"] or "")


# --------------------------------------------------------------------------- métricas e PDCA


def test_metricas_indicadores_e_pdca_contam_o_que_o_painel_mostra(cenario: Cenario) -> None:
    """Req 22.1, 22.4, 25.x e 34.1: as métricas contam os Cards e as ações da app, os indicadores
    e o checkpoint PDCA saem com a Data_Referencia fixa, e a revisão do PDCA não muda a
    configuração."""
    _quatro_agentes(cenario)
    card = _analisar(cenario, id_formulario=str(uuid.UUID(int=9)))
    _ok(_acao(cenario, card, "aplicar_preco_sugerido", ID_ACAO))
    cards = cenario.ok(f"/v1/cards?seller_id={SELLER}&limite=100")["itens"]

    metricas = _ok(cenario.cliente.get("/v1/metricas?periodo=2018-08", cabecalhos=ADMIN))
    assert erros_de_componente(CONTRATO, "Metricas", metricas) == []
    por_agente = {m["agente"]: m for m in metricas["agentes"]}
    assert set(AGENTES) <= set(por_agente)
    for agente, tipo in TIPO_DO_AGENTE.items():
        do_agente = [c for c in cards if c["tipo"] == tipo]
        confianca = por_agente[agente]["confianca"]
        assert sum(confianca[n] for n in ("alta", "media", "baixa")) == len(do_agente), agente
    amigao = [c for c in cards if c["tipo"] == "amigao"]
    assert por_agente["amigao"]["adocao"]["valor"] == pytest.approx(1 / len(amigao))
    assert all(p["perfil"] == "simulado-padrao" for p in por_agente["amigao"]["llm"])

    indicadores = _ok(cenario.cliente.get("/v1/indicadores?periodo=2018-08", cabecalhos=ADMIN))
    assert erros_de_componente(CONTRATO, "Indicadores", indicadores) == []
    assert {i["data_referencia"] for i in indicadores["itens"]} == {REF.isoformat()}

    versao = cenario.app.state.configuracao.vigente().versao
    (checkpoint,) = _ok(cenario.cliente.get("/v1/admin/pdca", cabecalhos=ADMIN))["itens"]
    assert erros_de_componente(CONTRATO, "CheckpointPdca", checkpoint) == []
    assert checkpoint["id"] == "pdca-2018-07"
    assert checkpoint["retrato_metricas"]["data_referencia"] == REF.isoformat()
    revisoes = [
        {"nome": p["nome"], "decisao": "mantido"} for p in checkpoint["parametros_calibraveis"]
    ]
    revisado = _ok(
        cenario.cliente.post(
            "/v1/admin/pdca",
            json_corpo={"checkpoint_id": checkpoint["id"], "parametros_calibraveis": revisoes},
            cabecalhos=ADMIN,
        )
    )
    assert erros_de_componente(CONTRATO, "CheckpointPdca", revisado) == []
    assert cenario.app.state.configuracao.vigente().versao == versao


# --------------------------------------------------------------------------- RBAC

#: (método, caminho, cabeçalhos, status, código). ``None`` nos cabeçalhos: sem identidade.
RBAC: Final[list[tuple[str, str, dict[str, str] | None, int, str]]] = [
    ("GET", f"/v1/cards?seller_id={SELLER}", None, 401, "NAO_AUTENTICADO"),
    ("GET", f"/v1/contexto?seller_id={SELLER}", None, 401, "NAO_AUTENTICADO"),
    ("GET", f"/v1/cards?seller_id={CONCORRENTE}", CABECALHO, 403, "ACESSO_NEGADO"),
    ("GET", f"/v1/contexto?seller_id={CONCORRENTE}", CABECALHO, 403, "ACESSO_NEGADO"),
    ("GET", f"/v1/inicio?seller_id={CONCORRENTE}", CABECALHO, 403, "ACESSO_NEGADO"),
    ("GET", f"/v1/stream/eventos?seller_id={CONCORRENTE}", CABECALHO, 403, "ACESSO_NEGADO"),
    ("GET", "/v1/metricas", CABECALHO, 403, "ACESSO_NEGADO"),
    ("GET", "/v1/indicadores", CABECALHO, 403, "ACESSO_NEGADO"),
    ("GET", "/v1/analise-humana", CABECALHO, 403, "ACESSO_NEGADO"),
    ("GET", "/v1/admin/pdca", CABECALHO, 403, "ACESSO_NEGADO"),
    ("GET", "/v1/admin/orcamento-llm", CABECALHO, 403, "ACESSO_NEGADO"),
    ("GET", "/v1/admin/perfis-llm", CABECALHO, 403, "ACESSO_NEGADO"),
    ("GET", "/v1/admin/agentes/amigao/config", CABECALHO, 403, "ACESSO_NEGADO"),
    ("PUT", "/v1/admin/modo-simulado", CABECALHO, 403, "ACESSO_NEGADO"),
    ("POST", "/v1/admin/titulares/cp1_x/eliminacao", CABECALHO, 403, "ACESSO_NEGADO"),
    ("POST", "/v1/agentes/amigao/analises", ADMIN, 403, "ACESSO_NEGADO"),
    ("POST", "/v1/agentes/amigao/chat", ADMIN, 403, "ACESSO_NEGADO"),
]


@pytest.mark.parametrize(("metodo", "caminho", "cabecalhos", "status", "codigo"), RBAC)
def test_rbac_nega_fora_do_papel_e_registra_a_tentativa(
    cenario: Cenario,
    metodo: str,
    caminho: str,
    cabecalhos: dict[str, str] | None,
    status: int,
    codigo: str,
) -> None:
    """Req 44.11 e ADR-004: cada rota recusa quem não tem o papel ou não é dono do seller, com o
    corpo de erro do contrato, e nada muda na configuração."""
    versao = cenario.app.state.configuracao.vigente().versao
    corpo: dict[str, Any] = {"modo_simulado": False} if metodo == "PUT" else {}
    if caminho.endswith("/analises"):
        corpo = formulario(seller_id=SELLER)
    if caminho.endswith("/chat"):
        corpo = {"seller_id": SELLER, "mensagem": "Olá"}
    resposta = cenario.cliente.requisitar(
        metodo,
        caminho,
        cabecalhos={**(cabecalhos or {}), "Content-Type": "application/json"},
        corpo=json.dumps(corpo).encode("utf-8") if metodo != "GET" else None,
    )
    assert (resposta.status, resposta.json()["codigo"]) == (status, codigo)
    assert erros_de_componente(CONTRATO, "Erro", resposta.json()) == []
    assert cenario.app.state.configuracao.vigente().versao == versao
    assert [e.resultado for e in cenario.eventos("api_erro")] == [
        {"status": status, "codigo": codigo}
    ]


def test_o_card_de_outro_seller_responde_como_inexistente(cenario: Cenario) -> None:
    """ADR-004: o seller não descobre se um Card de outro seller existe, nem age sobre ele."""
    card = _analisar(cenario)
    assert (
        cenario.cliente.get(f"/v1/cards/{card['card_id']}", cabecalhos=CAB_CONCORRENTE).status
        == 404
    )
    resposta = cenario.cliente.post(
        "/v1/acoes",
        json_corpo={
            "id_acao": ID_ACAO,
            "tipo": "aplicar_preco_sugerido",
            "card_id": card["card_id"],
            "versao_card": card["versao_card"],
            "payload": {},
            "ator": {"usuario_id": f"seller:{CONCORRENTE}", "papel": "seller"},
        },
        cabecalhos=CAB_CONCORRENTE,
    )
    assert (resposta.status, resposta.json()["codigo"]) == (403, "ACESSO_NEGADO")
    assert cenario.ok(f"/v1/cards/{card['card_id']}") == card
    assert erros_de_esquema("esquema_card/card.json", card) == []
