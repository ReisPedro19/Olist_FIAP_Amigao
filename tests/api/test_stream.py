"""``GET /v1/stream/eventos`` (tarefa 10.4; Req 46.3, 1.7).

Sem rede, sem credenciais, sem espera real: a fonte de eventos é a falsa de
``tests/api/fonte_eventos_falsa.py``, o intervalo de keepalive e o relógio são injetados, e o
cliente ASGI de ``tests/api/cliente_asgi.py`` entrega os blocos à medida que chegam.
"""

from __future__ import annotations

import asyncio
import copy
import json
from collections.abc import Awaitable
from datetime import UTC, datetime
from typing import Any, TypeVar

import pytest
from starlette.types import Message

from olist.api.app import CONTRATO_OPENAPI, carregar_contrato, criar_app
from olist.api.rotas.stream import EventoSse
from olist.observabilidade.log_estruturado import (
    EntradaLog,
    LogEstruturado,
    RepositorioLogEmMemoria,
)
from tests.api.cliente_asgi import ClienteAsgi, escopo_http
from tests.api.contratos import RAIZ_CONTRATOS, erros_de_componente
from tests.api.fonte_eventos_falsa import FonteEventosFalsa

T = TypeVar("T")

ADMIN = {"X-Demo-Usuario": "admin-demo"}
SELLER_1 = {"X-Demo-Usuario": "seller:seller_001"}
SELLER_2 = {"X-Demo-Usuario": "seller:seller_002"}
CAMINHO = "/v1/stream/eventos"
INTERVALO_S = 10.0
SEGREDO = "sk-" + "a1B2c3D4e5F6g7H8i9J0k1L2"
PSEUDO = "cp1_" + "9f2c4b7a1d3e5f60a8b9c0d1e2f30415"
CARD_BASE: dict[str, Any] = json.loads(
    (RAIZ_CONTRATOS / "esquema_card" / "card.json").read_text(encoding="utf-8")
)["examples"][0]


def rodar(corotina: Awaitable[T]) -> T:
    async def principal() -> T:
        resultado = await corotina
        # Nenhuma tarefa da aplicação pode sobreviver ao teste.
        restantes = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
        assert restantes == []
        return resultado

    return asyncio.run(principal())


def card(*, seller_id: str = "seller_001", versao: int = 2) -> dict[str, Any]:
    c = copy.deepcopy(CARD_BASE)
    c["seller_id"] = seller_id
    c["versao_card"] = versao
    return c


def evento_card(
    id_: str, *, seller_id: str = "seller_001", versao: int = 2, tipo: str = "card.atualizado"
) -> EventoSse:
    return EventoSse(id_, tipo, {"card": card(seller_id=seller_id, versao=versao)}, seller_id)


def evento_config(id_: str, **extra: Any) -> EventoSse:
    dados = {
        "agente_id": "amigao",
        "versao": 13,
        "ts": "2018-08-20T12:00:00+00:00",
        "responsavel": "admin-demo",
        **extra,
    }
    return EventoSse(id_, "config.versao_mudou", dados)


class RelogioFalso:
    def __init__(self) -> None:
        self.agora = 0.0

    def __call__(self) -> float:
        return self.agora


@pytest.fixture
def repo() -> RepositorioLogEmMemoria:
    return RepositorioLogEmMemoria()


@pytest.fixture
def fonte() -> FonteEventosFalsa:
    return FonteEventosFalsa()


@pytest.fixture
def relogio() -> RelogioFalso:
    return RelogioFalso()


@pytest.fixture
def cliente(
    repo: RepositorioLogEmMemoria, fonte: FonteEventosFalsa, relogio: RelogioFalso
) -> ClienteAsgi:
    log = LogEstruturado(repo, relogio=lambda: datetime(2018, 8, 20, 12, 0, tzinfo=UTC))
    app = criar_app(
        ambiente="demo",
        auth_modo="simulado",
        log=log,
        sellers_demo=["seller_001", "seller_002"],
        fonte_eventos=fonte,
        intervalo_keepalive_s=INTERVALO_S,
        relogio_monotonico=relogio,
    )
    return ClienteAsgi(app)


def entradas(repo: RepositorioLogEmMemoria, evento: str) -> list[EntradaLog]:
    return [e for e in repo.consultar() if e.evento == evento]


def quadro(bloco: bytes) -> dict[str, str]:
    """Campos de um quadro SSE: ``{"id": ..., "event": ..., "data": ...}``."""
    texto = bloco.decode("utf-8")
    assert texto.endswith("\n\n")
    campos: dict[str, str] = {}
    for linha in texto.removesuffix("\n\n").split("\n"):
        nome, _, valor = linha.partition(": ")
        campos[nome] = valor
    return campos


# ---------------------------------------------------------------- formato do stream


def test_abre_o_stream_com_retry_e_os_cabecalhos_de_sse(cliente: ClienteAsgi) -> None:
    async def caso() -> None:
        async with cliente.transmitir(CAMINHO, cabecalhos=SELLER_1) as fluxo:
            assert fluxo.status == 200
            assert fluxo.cabecalhos["content-type"].startswith("text/event-stream")
            assert fluxo.cabecalhos["cache-control"] == "no-cache"
            assert fluxo.cabecalhos["x-correlacao"].startswith("c-")
            assert await fluxo.ler_bloco() == b"retry: 3000\n\n"

    rodar(caso())


def test_card_atualizado_sai_com_id_event_e_data_json_do_contrato(
    cliente: ClienteAsgi, fonte: FonteEventosFalsa
) -> None:
    async def caso() -> None:
        async with cliente.transmitir(CAMINHO, cabecalhos=SELLER_1) as fluxo:
            await fluxo.ler_bloco()
            fonte.publicar(evento_card("e-1", versao=3))
            bloco = await fluxo.ler_bloco()
            assert bloco.count(b"\n\n") == 1 and bloco.endswith(b"\n\n")
            campos = quadro(bloco)
            assert list(campos) == ["id", "event", "data"]
            assert campos["id"] == "e-1"
            assert campos["event"] == "card.atualizado"
            dados = json.loads(campos["data"])
            assert list(dados) == ["card"]
            assert dados["card"]["versao_card"] == 3
            contrato = carregar_contrato(CONTRATO_OPENAPI)
            assert erros_de_componente(contrato, "EventoCardAtualizado", dados) == []

    rodar(caso())


def test_caso_novo_tambem_leva_o_card_inteiro(
    cliente: ClienteAsgi, fonte: FonteEventosFalsa
) -> None:
    async def caso() -> None:
        async with cliente.transmitir(CAMINHO, cabecalhos=SELLER_1) as fluxo:
            await fluxo.ler_bloco()
            fonte.publicar(evento_card("e-1", tipo="caso.novo"))
            assert quadro(await fluxo.ler_bloco())["event"] == "caso.novo"

    rodar(caso())


# ---------------------------------------------------------------- keepalive


def test_intervalo_sem_evento_escreve_keepalive_e_a_fonte_recebe_o_intervalo_injetado(
    cliente: ClienteAsgi, fonte: FonteEventosFalsa
) -> None:
    async def caso() -> None:
        async with cliente.transmitir(CAMINHO, cabecalhos=SELLER_1) as fluxo:
            await fluxo.ler_bloco()
            fonte.estourar_intervalo()
            assert await fluxo.ler_bloco() == b": keepalive\n\n"
            fonte.estourar_intervalo()
            assert await fluxo.ler_bloco() == b": keepalive\n\n"
        assert fonte.assinaturas[0].esperas[0] == INTERVALO_S

    rodar(caso())


def test_evento_de_outro_seller_nao_adia_o_keepalive(
    cliente: ClienteAsgi, fonte: FonteEventosFalsa, relogio: RelogioFalso
) -> None:
    async def caso() -> None:
        async with cliente.transmitir(CAMINHO, cabecalhos=SELLER_1) as fluxo:
            await fluxo.ler_bloco()
            relogio.agora = INTERVALO_S + 1  # o intervalo passa enquanto o evento alheio chega
            fonte.publicar(evento_card("e-1", seller_id="seller_002"))
            assert await fluxo.ler_bloco() == b": keepalive\n\n"

    rodar(caso())


def test_espera_restante_diminui_com_o_tempo_desde_a_ultima_escrita(
    cliente: ClienteAsgi, fonte: FonteEventosFalsa, relogio: RelogioFalso
) -> None:
    async def caso() -> None:
        async with cliente.transmitir(CAMINHO, cabecalhos=SELLER_1) as fluxo:
            await fluxo.ler_bloco()
            relogio.agora = 4.0
            fonte.publicar(evento_card("e-1", seller_id="seller_002"))  # descartado, 4 s depois
            await asyncio.sleep(0)  # cede o laço para a rota consumir o evento descartado
            fonte.estourar_intervalo()
            await fluxo.ler_bloco()
        assert fonte.assinaturas[0].esperas[:2] == [INTERVALO_S, INTERVALO_S - 4.0]

    rodar(caso())


# ---------------------------------------------------------------- quem vê o quê


def test_seller_recebe_so_os_eventos_do_proprio_seller(
    cliente: ClienteAsgi, fonte: FonteEventosFalsa
) -> None:
    async def caso() -> None:
        async with cliente.transmitir(CAMINHO, cabecalhos=SELLER_1) as fluxo:
            await fluxo.ler_bloco()
            fonte.publicar(evento_card("e-1", seller_id="seller_002"))
            fonte.publicar(evento_config("e-2"))
            fonte.publicar(EventoSse("e-3", "analise_humana.nova", {"item": {}}))
            fonte.publicar(evento_card("e-4", seller_id="seller_001"))
            assert quadro(await fluxo.ler_bloco())["id"] == "e-4"

    rodar(caso())


def test_administrador_sem_seller_id_recebe_so_os_eventos_globais(
    cliente: ClienteAsgi, fonte: FonteEventosFalsa
) -> None:
    async def caso() -> None:
        async with cliente.transmitir(CAMINHO, cabecalhos=ADMIN) as fluxo:
            await fluxo.ler_bloco()
            fonte.publicar(evento_card("e-1"))
            fonte.publicar(evento_config("e-2"))
            campos = quadro(await fluxo.ler_bloco())
            assert (campos["id"], campos["event"]) == ("e-2", "config.versao_mudou")

    rodar(caso())


def test_administrador_com_seller_id_recebe_os_do_seller_e_os_globais(
    cliente: ClienteAsgi, fonte: FonteEventosFalsa
) -> None:
    async def caso() -> None:
        async with cliente.transmitir(f"{CAMINHO}?seller_id=seller_001", cabecalhos=ADMIN) as f:
            await f.ler_bloco()
            fonte.publicar(evento_card("e-1", seller_id="seller_002"))
            fonte.publicar(evento_card("e-2"))
            fonte.publicar(evento_config("e-3"))
            assert [quadro(await f.ler_bloco())["id"] for _ in range(2)] == ["e-2", "e-3"]

    rodar(caso())


def test_evento_global_com_seller_id_no_envelope_nao_sai(
    cliente: ClienteAsgi, fonte: FonteEventosFalsa
) -> None:
    async def caso() -> None:
        async with cliente.transmitir(CAMINHO, cabecalhos=ADMIN) as fluxo:
            await fluxo.ler_bloco()
            fonte.publicar(EventoSse("e-1", "config.versao_mudou", {}, "seller_001"))
            fonte.publicar(EventoSse("e-2", "tipo.desconhecido", {}, "seller_001"))
            fonte.publicar(evento_config("e-3"))
            assert quadro(await fluxo.ler_bloco())["id"] == "e-3"

    rodar(caso())


def test_seller_nao_assina_o_stream_de_outro_seller(
    cliente: ClienteAsgi, fonte: FonteEventosFalsa, repo: RepositorioLogEmMemoria
) -> None:
    resposta = cliente.get(f"{CAMINHO}?seller_id=seller_002", cabecalhos=SELLER_1)
    assert resposta.status == 403
    assert resposta.json()["codigo"] == "ACESSO_NEGADO"
    assert "seller_002" not in resposta.corpo.decode()
    assert fonte.assinaturas == []
    (negada,) = entradas(repo, "api_erro")
    assert negada.detalhes["papel"] == "seller"
    assert negada.detalhes["rota"] == CAMINHO


def test_seller_pode_informar_o_proprio_seller_id(
    cliente: ClienteAsgi, fonte: FonteEventosFalsa
) -> None:
    async def caso() -> None:
        async with cliente.transmitir(f"{CAMINHO}?seller_id=seller_001", cabecalhos=SELLER_1) as f:
            assert f.status == 200

    rodar(caso())


def test_stream_exige_identidade(cliente: ClienteAsgi, fonte: FonteEventosFalsa) -> None:
    resposta = cliente.get(CAMINHO)
    assert resposta.status == 401
    assert resposta.json()["codigo"] == "NAO_AUTENTICADO"
    assert fonte.assinaturas == []


# ---------------------------------------------------------------- o que nunca sai


def test_card_invalido_ou_de_outro_seller_e_descartado_e_registrado_sem_o_conteudo(
    cliente: ClienteAsgi, fonte: FonteEventosFalsa, repo: RepositorioLogEmMemoria
) -> None:
    sem_versao = card()
    del sem_versao["versao_card"]
    com_pii = card()
    com_pii["texto_padrao"] = "Fale com fulano@exemplo.com"

    async def caso() -> None:
        async with cliente.transmitir(CAMINHO, cabecalhos=SELLER_1) as fluxo:
            await fluxo.ler_bloco()
            fonte.publicar(EventoSse("e-1", "card.atualizado", {"card": sem_versao}, "seller_001"))
            fonte.publicar(EventoSse("e-2", "card.atualizado", {"card": com_pii}, "seller_001"))
            fonte.publicar(EventoSse("e-3", "card.atualizado", {"cartao": card()}, "seller_001"))
            fonte.publicar(
                EventoSse(
                    "e-4", "card.atualizado", {"card": card(seller_id="seller_002")}, "seller_001"
                )
            )
            fonte.publicar(evento_card("e-5"))
            assert quadro(await fluxo.ler_bloco())["id"] == "e-5"

    rodar(caso())
    descartes = entradas(repo, "sse_evento_descartado")
    assert [e.detalhes["motivo"] for e in descartes] == [
        "card_invalido",
        "card_invalido",
        "card_invalido",
        "seller_divergente",
    ]
    assert all(set(e.detalhes) == {"tipo", "motivo"} for e in descartes)
    assert "fulano@exemplo.com" not in json.dumps([e.detalhes for e in repo.consultar()])


def test_segredo_no_payload_nao_chega_ao_painel(
    cliente: ClienteAsgi, fonte: FonteEventosFalsa
) -> None:
    async def caso() -> None:
        async with cliente.transmitir(CAMINHO, cabecalhos=ADMIN) as fluxo:
            await fluxo.ler_bloco()
            fonte.publicar(evento_config("e-1", api_key=SEGREDO, nota=f"chave {SEGREDO}"))
            bloco = await fluxo.ler_bloco()
            assert SEGREDO not in bloco.decode()
            assert json.loads(quadro(bloco)["data"])["api_key"] == "[omitido]"

    rodar(caso())


@pytest.mark.parametrize("id_", ["a\nevent: erro", "", "x" * 129, "com espaço"])
def test_evento_com_id_que_quebraria_o_quadro_e_descartado(
    cliente: ClienteAsgi, fonte: FonteEventosFalsa, repo: RepositorioLogEmMemoria, id_: str
) -> None:
    async def caso() -> None:
        async with cliente.transmitir(CAMINHO, cabecalhos=ADMIN) as fluxo:
            await fluxo.ler_bloco()
            fonte.publicar(evento_config(id_))
            fonte.publicar(evento_config("e-2"))
            assert quadro(await fluxo.ler_bloco())["id"] == "e-2"

    rodar(caso())
    assert [e.detalhes["motivo"] for e in entradas(repo, "sse_evento_descartado")] == [
        "id_invalido"
    ]


def test_payload_que_nao_vira_json_e_descartado(
    cliente: ClienteAsgi, fonte: FonteEventosFalsa, repo: RepositorioLogEmMemoria
) -> None:
    async def caso() -> None:
        async with cliente.transmitir(CAMINHO, cabecalhos=ADMIN) as fluxo:
            await fluxo.ler_bloco()
            fonte.publicar(EventoSse("e-1", "config.versao_mudou", {"x": float("nan")}))
            fonte.publicar(EventoSse("e-2", "config.versao_mudou", {"x": object()}))
            fonte.publicar(evento_config("e-3"))
            assert quadro(await fluxo.ler_bloco())["id"] == "e-3"

    rodar(caso())
    assert len(entradas(repo, "sse_evento_descartado")) == 2


# ---------------------------------------------------------------- reconexão


def test_last_event_id_vai_a_fonte_e_so_o_que_ela_repete_chega(
    cliente: ClienteAsgi, fonte: FonteEventosFalsa
) -> None:
    fonte.publicar(evento_card("e-1", versao=1))
    fonte.publicar(evento_card("e-2", versao=2))
    fonte.publicar(evento_card("e-3", versao=3))

    async def caso() -> None:
        cabecalhos = {**SELLER_1, "Last-Event-ID": "e-1"}
        async with cliente.transmitir(CAMINHO, cabecalhos=cabecalhos) as fluxo:
            assert await fluxo.ler_bloco() == b"retry: 3000\n\n"
            assert [quadro(await fluxo.ler_bloco())["id"] for _ in range(2)] == ["e-2", "e-3"]

    rodar(caso())
    assert fonte.ultimos_ids == ["e-1"]


def test_sem_last_event_id_a_fonte_recebe_none(
    cliente: ClienteAsgi, fonte: FonteEventosFalsa
) -> None:
    async def caso() -> None:
        async with cliente.transmitir(CAMINHO, cabecalhos=SELLER_1) as fluxo:
            await fluxo.ler_bloco()

    rodar(caso())
    assert fonte.ultimos_ids == [None]


def test_last_event_id_malformado_da_400_sem_eco_do_valor(
    cliente: ClienteAsgi, fonte: FonteEventosFalsa
) -> None:
    resposta = cliente.get(CAMINHO, cabecalhos={**SELLER_1, "Last-Event-ID": "x" * 129})
    assert resposta.status == 400
    assert resposta.json()["codigo"] == "REQUISICAO_INVALIDA"
    assert "x" * 129 not in resposta.corpo.decode()
    assert fonte.assinaturas == []


# ---------------------------------------------------------------- fechamento e vazamento


def test_desconexao_do_cliente_fecha_a_assinatura_e_nao_deixa_tarefa(
    cliente: ClienteAsgi, fonte: FonteEventosFalsa
) -> None:
    async def caso() -> None:
        async with cliente.transmitir(CAMINHO, cabecalhos=SELLER_1) as fluxo:
            await fluxo.ler_bloco()
            await asyncio.sleep(0)  # a rota já assinou e espera o próximo evento
            assert fonte.abertas == 1
            await fluxo.desconectar()
            await fluxo.aguardar_fim()
            assert fonte.abertas == 0

    rodar(caso())
    assert fonte.assinaturas[0].fechada


def test_cada_conexao_tem_a_propria_assinatura_e_todas_fecham(
    cliente: ClienteAsgi, fonte: FonteEventosFalsa
) -> None:
    async def caso() -> None:
        async with (
            cliente.transmitir(CAMINHO, cabecalhos=SELLER_1) as um,
            cliente.transmitir(CAMINHO, cabecalhos=SELLER_2) as dois,
        ):
            await um.ler_bloco()
            await dois.ler_bloco()
            await asyncio.sleep(0)
            assert fonte.abertas == 2
            fonte.publicar(evento_card("e-1", seller_id="seller_002"))
            assert quadro(await dois.ler_bloco())["id"] == "e-1"
            await um.desconectar()
            await um.aguardar_fim()
            assert fonte.abertas == 1

    rodar(caso())
    assert fonte.abertas == 0


def test_queda_detectada_na_escrita_tambem_fecha_a_assinatura(
    cliente: ClienteAsgi, fonte: FonteEventosFalsa
) -> None:
    """Servidor ASGI 2.4+ sinaliza a queda como ``OSError`` em quem escreve."""

    async def caso() -> None:
        escritas = 0
        bloqueio = asyncio.Event()

        async def receber() -> Message:
            await bloqueio.wait()  # o cliente nunca avisa: só a escrita falha
            return {"type": "http.disconnect"}

        async def canal(mensagem: Message) -> None:
            nonlocal escritas
            escritas += 1
            if escritas == 4:  # início, retry, keepalive, e a escrita que falha
                raise OSError("cliente desconectou")

        escopo = escopo_http("GET", CAMINHO, SELLER_1)
        tarefa = asyncio.create_task(cliente._app(escopo, receber, canal))  # type: ignore[arg-type]
        await asyncio.sleep(0)
        while not fonte.assinaturas:
            await asyncio.sleep(0)
        fonte.estourar_intervalo()
        fonte.estourar_intervalo()
        await asyncio.wait_for(tarefa, 5)
        assert fonte.abertas == 0

    rodar(caso())


def test_falha_da_fonte_no_meio_do_stream_vira_evento_erro_e_fecha(
    cliente: ClienteAsgi, fonte: FonteEventosFalsa, repo: RepositorioLogEmMemoria
) -> None:
    async def caso() -> None:
        async with cliente.transmitir(CAMINHO, cabecalhos=SELLER_1) as fluxo:
            await fluxo.ler_bloco()
            await asyncio.sleep(0)
            fonte.falhar_proximo()
            fonte.estourar_intervalo()  # acorda a espera atual, que falha
            campos = quadro(await fluxo.ler_bloco())
            assert campos["event"] == "erro"
            assert "id" not in campos
            corpo = json.loads(campos["data"])
            assert corpo["codigo"] == "ERRO_INTERNO"
            assert corpo["correlacao"] == fluxo.cabecalhos["x-correlacao"]
            assert "cp1_" not in campos["data"]
            await fluxo.aguardar_fim()
            assert fonte.abertas == 0

    rodar(caso())
    (falha,) = entradas(repo, "sse_falha")
    assert falha.detalhes == {"excecao": "RuntimeError"}
    assert "cp1_" not in json.dumps([e.detalhes for e in repo.consultar()])


def test_falha_ao_assinar_vira_evento_erro_sem_vazar_a_mensagem(
    repo: RepositorioLogEmMemoria,
) -> None:
    fonte = FonteEventosFalsa(falha_ao_assinar=True)
    app = criar_app(
        ambiente="demo",
        auth_modo="simulado",
        log=LogEstruturado(repo),
        sellers_demo=["seller_001"],
        fonte_eventos=fonte,
    )

    async def caso() -> None:
        async with ClienteAsgi(app).transmitir(CAMINHO, cabecalhos=SELLER_1) as fluxo:
            texto = (await fluxo.ler_corpo_ate_o_fim()).decode()
            assert texto.startswith("retry: 3000\n\n")
            assert "event: erro" in texto
            assert "cp1_" not in texto

    rodar(caso())


# ---------------------------------------------------------------- configuração


def test_sem_fonte_configurada_a_rota_responde_erro_interno(repo: RepositorioLogEmMemoria) -> None:
    app = criar_app(
        ambiente="demo", auth_modo="simulado", log=LogEstruturado(repo), sellers_demo=["seller_001"]
    )
    resposta = ClienteAsgi(app).get(CAMINHO, cabecalhos=SELLER_1)
    assert resposta.status == 500
    assert resposta.json()["codigo"] == "ERRO_INTERNO"


@pytest.mark.parametrize("intervalo", [0, -1.0])
def test_intervalo_de_keepalive_precisa_ser_positivo(
    repo: RepositorioLogEmMemoria, intervalo: float
) -> None:
    with pytest.raises(ValueError, match="intervalo_keepalive_s"):
        criar_app(
            ambiente="demo",
            auth_modo="simulado",
            log=LogEstruturado(repo),
            intervalo_keepalive_s=intervalo,
        )


def test_rota_do_stream_e_a_do_contrato() -> None:
    contrato = carregar_contrato(CONTRATO_OPENAPI)
    operacao = contrato["paths"][CAMINHO]["get"]
    assert operacao["operationId"] == "assinar_eventos"
    assert "text/event-stream" in operacao["responses"]["200"]["content"]
