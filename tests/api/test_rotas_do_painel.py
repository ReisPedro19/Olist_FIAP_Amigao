"""Rotas de abertura do Painel ligadas no FUM-1 a FUM-3 (Req 37.3, 46.1, 46.3; FE Req 10.5;
ADR-004): ``GET /v1/sessao``, ``GET /v1/categorias``, o canal SSE em memória e as
Personas_Seller da carga. Sem rede, sem credenciais e sem data atual. O contrato inteiro é
conferido em ``tests/contrato/test_openapi.py``.
"""

from __future__ import annotations

import asyncio
import threading
from datetime import UTC, datetime
from typing import Any

import pytest

from olist.api.app import criar_app
from olist.api.eventos_memoria import CanalEventosEmMemoria
from olist.api.rotas.acoes import PublicadorCardSse
from olist.api.rotas.categorias import CatalogoCategorias
from olist.api.rotas.contexto import PersonasDaCarga
from olist.api.rotas.stream import EventoSse
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.api.cliente_asgi import ClienteAsgi
from tests.nucleo.apoio_acoes import AMIGAO, exemplo

SELLER = "seller_001"
CAB_SELLER = {"X-Demo-Usuario": f"seller:{SELLER}"}
ADMIN = {"X-Demo-Usuario": "admin-demo"}


def _cliente(**kwargs: Any) -> ClienteAsgi:
    log = LogEstruturado(
        RepositorioLogEmMemoria(), relogio=lambda: datetime(2018, 8, 20, 12, tzinfo=UTC)
    )
    app = criar_app(ambiente="demo", auth_modo="simulado", log=log, sellers_demo=[SELLER], **kwargs)
    return ClienteAsgi(app)


# ------------------------------------------------------------------ GET /v1/sessao (ADR-004)


def test_sessao_devolve_a_identidade_resolvida_pelo_servidor() -> None:
    cliente = _cliente()
    assert cliente.get("/v1/sessao", cabecalhos=CAB_SELLER).json() == {
        "usuario_id": f"seller:{SELLER}",
        "papel": "seller",
        "seller_id": SELLER,
        "modo_autenticacao": "simulado",
    }
    admin = cliente.get("/v1/sessao", cabecalhos=ADMIN).json()
    assert admin["papel"] == "administrador" and admin["seller_id"] is None


def test_sessao_ignora_papel_informado_pelo_cliente() -> None:
    """O papel vem só da identidade: parâmetro ou cabeçalho do cliente não o muda."""
    cliente = _cliente()
    r = cliente.get(
        "/v1/sessao?papel=administrador", cabecalhos={**CAB_SELLER, "X-Papel": "administrador"}
    )
    assert r.json()["papel"] == "seller"
    assert cliente.get("/v1/sessao", cabecalhos={"X-Demo-Usuario": "seller:outro"}).status == 401


# ------------------------------------------------------------------ GET /v1/categorias


def test_categorias_em_ordem_do_rotulo_sem_acento_e_sem_valor_invalido() -> None:
    leituras: list[int] = []

    def valores() -> list[str | None]:
        leituras.append(1)
        return ["informatica_acessorios", "audio", "automotivo", "audio", None, "Com Espaco"]

    rotulos = {
        "audio": "Áudio",
        "automotivo": "Automotivo",
        "informatica_acessorios": "Informática",
    }
    cliente = _cliente(catalogo_categorias=CatalogoCategorias(valores, rotulos.__getitem__))
    esperado = {
        "itens": [
            {"valor": "audio", "rotulo": "Áudio"},
            {"valor": "automotivo", "rotulo": "Automotivo"},
            {"valor": "informatica_acessorios", "rotulo": "Informática"},
        ]
    }
    assert cliente.get("/v1/categorias", cabecalhos=CAB_SELLER).json() == esperado
    assert cliente.get("/v1/categorias", cabecalhos=ADMIN).json() == esperado
    assert len(leituras) == 1  # a carga não muda com o processo no ar


def test_falha_de_leitura_das_categorias_nao_fica_guardada() -> None:
    falhar = [True]

    def valores() -> list[str | None]:
        if falhar[0]:
            raise RuntimeError("falha de SQL")
        return ["cama_mesa_banho"]

    cliente = _cliente(catalogo_categorias=CatalogoCategorias(valores, str.upper))
    r = cliente.get("/v1/categorias", cabecalhos=CAB_SELLER)
    assert r.status == 500 and r.json()["codigo"] == "ERRO_INTERNO"
    assert "falha de SQL" not in r.corpo.decode()
    falhar[0] = False
    assert cliente.get("/v1/categorias", cabecalhos=CAB_SELLER).json()["itens"] == [
        {"valor": "cama_mesa_banho", "rotulo": "CAMA_MESA_BANHO"}
    ]


# ------------------------------------------------------------------ canal SSE em memória (FUM-3)


def test_o_canal_entrega_o_card_publicado_de_outra_thread_ao_stream_do_seller() -> None:
    """O Serviço de Ações publica fora do laço (``run_in_threadpool``)."""
    canal = CanalEventosEmMemoria()
    cliente = _cliente(fonte_eventos=canal, intervalo_keepalive_s=30.0)
    card = exemplo(AMIGAO)

    async def caso() -> bytes:
        async with cliente.transmitir("/v1/stream/eventos", cabecalhos=CAB_SELLER) as fluxo:
            assert await fluxo.ler_bloco() == b"retry: 3000\n\n"
            while canal.abertas == 0:
                await asyncio.sleep(0)
            publicador = PublicadorCardSse(canal)
            linha = threading.Thread(target=publicador.card_atualizado, args=(card,))
            linha.start()
            linha.join()
            return await fluxo.ler_bloco()

    quadro = asyncio.run(caso()).decode()
    assert "event: card.atualizado" in quadro
    assert f'"card_id":"{card["card_id"]}"' in quadro
    assert canal.abertas == 0


@pytest.mark.parametrize("espera", [0.0, 0.01])
def test_sem_evento_a_assinatura_devolve_none_no_prazo(espera: float) -> None:
    async def caso() -> EventoSse | None:
        assinatura = CanalEventosEmMemoria().assinar(ultimo_id="ignorado")
        try:
            return await assinatura.proximo(espera)
        finally:
            assinatura.fechar()

    assert asyncio.run(caso()) is None


def test_fila_cheia_descarta_so_para_aquela_conexao_e_fechar_e_idempotente() -> None:
    evento = EventoSse("e1", "card.atualizado", {}, SELLER)

    async def caso() -> tuple[EventoSse | None, EventoSse | None, int]:
        canal = CanalEventosEmMemoria(capacidade=1)
        lenta, rapida = canal.assinar(ultimo_id=None), canal.assinar(ultimo_id=None)
        canal.publicar(evento)
        await asyncio.sleep(0)
        primeiro = await rapida.proximo(0.1)
        canal.publicar(EventoSse("e2", "card.atualizado", {}, SELLER))
        await asyncio.sleep(0)
        de_lenta = await lenta.proximo(0.1)
        lenta.fechar()
        lenta.fechar()
        restantes = canal.abertas
        rapida.fechar()
        return primeiro, de_lenta, restantes

    primeiro, de_lenta, restantes = asyncio.run(caso())
    assert primeiro == evento and de_lenta == evento  # o e2 não coube na fila da lenta
    assert restantes == 1


def test_canal_recusa_capacidade_nao_positiva() -> None:
    with pytest.raises(ValueError, match="capacidade"):
        CanalEventosEmMemoria(capacidade=0)


# ------------------------------------------------------------------ Personas_Seller da carga


def test_personas_da_carga_tem_nome_sem_pii_e_o_portao_do_olist_plus() -> None:
    seller = "3442f8959a84dea7ee197c632cb2df15"
    fonte = PersonasDaCarga([(seller, "SP"), ("s2", "RJ")], assinante=lambda s: s == "s2")
    personas = fonte.listar()
    assert [(p.seller_id, p.nome_exibicao, p.uf, p.assinante_olist_plus) for p in personas] == [
        (seller, "Seller 3442f895 · SP", "SP", False),
        ("s2", "Seller s2 · RJ", "RJ", True),
    ]
