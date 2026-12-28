"""Exemplos da reversão de ações ("desfazer") do Amigão (13.9) e do Mercado (18.15).
Requisitos: 46.15, 2.5 e 17.6 (gate 6.6, A-02).
Contrato: ``POST /v1/acoes/{id_acao_revertida}/reversao`` em ``contratos/openapi.yaml`` 1.3.0.
A aplicação é a da raiz de composição (``app_do_ambiente`` em ``demo``), com a base pequena do
Amigão de ``tests/api/test_app_do_ambiente.py``. Cada teste faz o percurso do seller: analisar,
agir, reverter. O Card é conferido contra o Esquema_Card 1.1 em cada passo. O relógio do Serviço de
Ações é injetado, sem data atual, e a suíte roda sem rede (``EspiaoDeEnvio``) e sem credenciais.
O Amigão usa a aplicação real. O Mercado (18.15) usa o Serviço de Ações real, com os efeitos reais
de ``seguir``, ``ignorar``, ``registrar_interesse`` e de desfazer ``ignorar`` sobre gravadores em
memória com a chave da tabela ``interesse_mercado`` (seção "Mercado" no fim do arquivo). A
persistência no DuckDB está em ``tests/dados/test_estado.py``.
Aqui ficam os exemplos pedidos pela tarefa. As regras de cada erro estão em
``tests/nucleo/test_acoes_reversao.py`` e ``tests/api/test_acoes_reversao.py``, e as sequências
aleatórias na Property 56 (``tests/propriedades/test_acoes.py``).
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

import olist.composicao as composicao
from olist.composicao import app_do_ambiente
from olist.observabilidade.log_estruturado import EntradaLog
from tests.api.ambiente_acoes import (
    JANELA_REVERSAO,
    AmbienteDeAcoes,
    EspiaoDeEnvio,
    PassoDeAcao,
    PassoDeReversao,
)
from tests.api.apoio_amigao import formulario
from tests.api.cliente_asgi import ClienteAsgi, Resposta
from tests.api.contratos import erros_de_esquema
from tests.api.test_app_do_ambiente import ambiente, ambiente_amigao  # noqa: F401  (fixtures)
from tests.nucleo.apoio_acoes import MERCADO, exemplo
from tests.nucleo.apoio_mercado import EfeitosDoMercadoEmMemoria

SELLER = "seller_001"
OUTRO_SELLER = "seller_002"
CAB_SELLER = {"X-Demo-Usuario": f"seller:{SELLER}"}
CAB_OUTRO = {"X-Demo-Usuario": f"seller:{OUTRO_SELLER}"}
ATOR = {"usuario_id": f"seller:{SELLER}", "papel": "seller"}
ATOR_OUTRO = {"usuario_id": f"seller:{OUTRO_SELLER}", "papel": "seller"}
ANALISE = "/v1/agentes/amigao/analises"
ACOES = "/v1/acoes"
INICIO = datetime(2018, 8, 29, 12, 0, tzinfo=UTC)
JANELA = timedelta(minutes=15)  # padrão do contrato, e o que ``config/global.yaml`` traz
ESQUEMA_CARD = "esquema_card/card.json"


#: ``id_acao`` determinísticos: ``ID(n)``.
def ID(n: int) -> str:
    return f"3f1c2d54-8a7e-4b0e-9d6a-1c2b3a4d5e{n:02d}"


#: As três ações do Amigão que o "desfazer" reverte, com o payload de cada uma.
REVERSIVEIS = [
    pytest.param("aplicar_preco_sugerido", {}, id="aplicar_preco_sugerido"),
    pytest.param("ajustar_preco", {"preco": "123.45"}, id="ajustar_preco"),
    pytest.param("ignorar_recomendacao", {}, id="ignorar_recomendacao"),
]


class Relogio:
    """Relógio injetado no Serviço de Ações: só anda quando o teste manda."""

    def __init__(self) -> None:
        self.agora = INICIO

    def __call__(self) -> datetime:
        return self.agora


class Sessao:
    """O seller diante da aplicação real: analisa, age, reverte e lê o log."""

    def __init__(self, app: Any, relogio: Relogio) -> None:
        self.app = app
        self.relogio = relogio
        self.cliente = ClienteAsgi(app)

    def analisar(self) -> dict[str, Any]:
        r = self.cliente.post(ANALISE, json_corpo=formulario(), cabecalhos=CAB_SELLER)
        assert r.status == 200, r.corpo
        return confere_card(r.json())

    def agir(
        self,
        card: dict[str, Any],
        tipo: str,
        id_acao: str,
        payload: dict[str, str] | None = None,
        *,
        versao: int | None = None,
    ) -> Resposta:
        corpo = {
            "id_acao": id_acao,
            "tipo": tipo,
            "card_id": card["card_id"],
            "versao_card": card["versao_card"] if versao is None else versao,
            "payload": payload or {},
            "ator": ATOR,
        }
        return self.cliente.post(ACOES, json_corpo=corpo, cabecalhos=CAB_SELLER)

    def reverter(
        self,
        id_revertida: str,
        id_acao: str,
        versao: int,
        *,
        cabecalhos: dict[str, str] = CAB_SELLER,
        ator: dict[str, str] = ATOR,
    ) -> Resposta:
        corpo = {"id_acao": id_acao, "versao_card": versao, "ator": ator}
        return self.cliente.post(
            f"{ACOES}/{id_revertida}/reversao", json_corpo=corpo, cabecalhos=cabecalhos
        )

    def log(self, evento: str) -> list[EntradaLog]:
        return [e for e in self.app.state.log.consultar() if e.evento == evento]


def confere_card(card: dict[str, Any]) -> dict[str, Any]:
    assert erros_de_esquema(ESQUEMA_CARD, card) == []
    return card


def aceita(r: Resposta) -> dict[str, Any]:
    assert r.status == 200, r.corpo
    return r.json()  # type: ignore[no-any-return]


def recusada(r: Resposta, status: int, codigo: str, motivo: str | None = None) -> dict[str, Any]:
    assert r.status == status, r.corpo
    corpo: dict[str, Any] = r.json()
    assert corpo["codigo"] == codigo
    if motivo is not None:
        assert [d["motivo"] for d in corpo["detalhes"]] == [motivo]
    return corpo


@pytest.fixture
def relogio() -> Relogio:
    return Relogio()


@pytest.fixture
def sessao(
    ambiente_amigao: Path,  # noqa: F811
    relogio: Relogio,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[Sessao]:
    """``app_do_ambiente`` com o relógio do Serviço de Ações injetado e sem rede."""
    original = composicao.montar_servico_acoes

    def com_relogio(**kwargs: Any) -> Any:
        return original(**kwargs, instante=relogio)

    monkeypatch.setattr(composicao, "montar_servico_acoes", com_relogio)
    app = app_do_ambiente([SELLER, OUTRO_SELLER])
    with EspiaoDeEnvio().ativo() as espiao:
        yield Sessao(app, relogio)
    assert espiao.chamadas == []


@pytest.fixture
def decidida(
    sessao: Sessao,
) -> Callable[[str, dict[str, str]], tuple[dict[str, Any], dict[str, Any]]]:
    """Fábrica do percurso até a ação aceita: devolve o Card analisado e o decidido."""

    def decidir(tipo: str, payload: dict[str, str]) -> tuple[dict[str, Any], dict[str, Any]]:
        analisado = sessao.analisar()
        corpo = aceita(sessao.agir(analisado, tipo, ID(0), payload))
        return analisado, confere_card(corpo["card"])

    return decidir


# ------------------------------------------------------------------------- cada ação reversível
@pytest.mark.parametrize(("tipo", "payload"), REVERSIVEIS)
def test_reverte_cada_acao_reversivel_do_amigao_e_o_card_volta_a_analisado(
    sessao: Sessao, tipo: str, payload: dict[str, str]
) -> None:
    """Req 46.15: analisar, agir, reverter, com o Card válido no Esquema_Card 1.1 em cada passo."""
    analisado = sessao.analisar()
    assert analisado["estado"] == "analisado" and tipo in analisado["acoes_permitidas"]

    corpo = aceita(sessao.agir(analisado, tipo, ID(0), payload))
    decidido = confere_card(corpo["card"])
    assert decidido["estado"] == "decidido"
    assert decidido["corpo"]["decisao"]["acao"] == tipo
    assert decidido["versao_card"] == analisado["versao_card"] + 1
    # O "desfazer" é oferecido, até o fim da janela do relógio injetado.
    assert corpo["reversao"] == {"reversivel_ate": (INICIO + JANELA).isoformat()}

    r = aceita(sessao.reverter(ID(0), ID(1), decidido["versao_card"]))
    restaurado = confere_card(r["card"])
    assert r["aceita"] is True and r["id_acao"] == ID(1) and r["id_acao_revertida"] == ID(0)
    assert restaurado["estado"] == "analisado"
    assert restaurado["corpo"]["decisao"] == {"acao": None, "preco_final": None}
    assert restaurado["acoes_permitidas"] == analisado["acoes_permitidas"]
    # A versão nunca volta ao número antigo (A2): ação e reversão subiram uma cada.
    assert restaurado["versao_card"] == analisado["versao_card"] + 2
    # Fora ``versao_card``, o Card é o mesmo que o seller viu antes de agir.
    assert {**restaurado, "versao_card": analisado["versao_card"]} == analisado


@pytest.mark.parametrize(("tipo", "payload"), REVERSIVEIS)
def test_depois_de_reverter_o_seller_decide_de_novo(
    sessao: Sessao, tipo: str, payload: dict[str, str]
) -> None:
    analisado = sessao.analisar()
    aceita(sessao.agir(analisado, tipo, ID(0), payload))
    restaurado = aceita(sessao.reverter(ID(0), ID(1), analisado["versao_card"] + 1))["card"]
    de_novo = aceita(sessao.agir(restaurado, "ignorar_recomendacao", ID(2)))
    assert de_novo["card"]["estado"] == "decidido"
    assert de_novo["card"]["versao_card"] == analisado["versao_card"] + 3
    assert de_novo["reversao"]["reversivel_ate"] == (INICIO + JANELA).isoformat()


# ------------------------------------------------------------------------------ não reversível
def test_feedback_nao_e_reversivel_e_o_card_nao_muda(sessao: Sessao) -> None:
    """Req 46.15: o feedback fica de fora da lista de ações reversíveis."""
    analisado = sessao.analisar()
    util = aceita(sessao.agir(analisado, "feedback_util", ID(0)))
    assert "reversao" not in util
    r = sessao.reverter(ID(0), ID(1), analisado["versao_card"])
    recusada(r, 422, "ACAO_NAO_PERMITIDA", "acao_nao_reversivel")
    assert sessao.log("reversao_registrada") == []
    # O Card segue como estava, e a ação do seller continua possível.
    assert aceita(sessao.agir(analisado, "ignorar_recomendacao", ID(2)))["card"]["estado"] == (
        "decidido"
    )


def test_a_propria_reversao_nao_se_desfaz(
    sessao: Sessao, decidida: Callable[..., tuple[dict[str, Any], dict[str, Any]]]
) -> None:
    """Não existe "refazer": a reversão aceita não é reversível."""
    _, decidido = decidida("ignorar_recomendacao", {})
    restaurado = aceita(sessao.reverter(ID(0), ID(1), decidido["versao_card"]))["card"]
    r = sessao.reverter(ID(1), ID(2), restaurado["versao_card"])
    recusada(r, 422, "ACAO_NAO_PERMITIDA", "acao_nao_reversivel")
    assert len(sessao.log("reversao_registrada")) == 1


# ------------------------------------------------------------------------------ segunda reversão
def test_a_segunda_reversao_da_mesma_acao_e_recusada(
    sessao: Sessao, decidida: Callable[..., tuple[dict[str, Any], dict[str, Any]]]
) -> None:
    """Req 46.15: ação já desfeita dá 422 ``acao_ja_revertida``, com outro ``id_acao``."""
    _, decidido = decidida("aplicar_preco_sugerido", {})
    restaurado = aceita(sessao.reverter(ID(0), ID(1), decidido["versao_card"]))["card"]
    r = sessao.reverter(ID(0), ID(2), restaurado["versao_card"])
    recusada(r, 422, "ACAO_NAO_PERMITIDA", "acao_ja_revertida")
    assert len(sessao.log("reversao_registrada")) == 1
    # O Card segue como a primeira reversão o deixou.
    de_novo = sessao.agir(restaurado, "ignorar_recomendacao", ID(3))
    assert aceita(de_novo)["card"]["versao_card"] == restaurado["versao_card"] + 1


def test_a_acao_antiga_continua_ja_revertida_depois_de_uma_decisao_nova(
    sessao: Sessao, decidida: Callable[..., tuple[dict[str, Any], dict[str, Any]]]
) -> None:
    """Só a ação mais recente se desfaz, e a antiga já foi desfeita: o motivo é o da reversão."""
    _, decidido = decidida("ignorar_recomendacao", {})
    restaurado = aceita(sessao.reverter(ID(0), ID(1), decidido["versao_card"]))["card"]
    nova = aceita(sessao.agir(restaurado, "aplicar_preco_sugerido", ID(2)))["card"]
    r = sessao.reverter(ID(0), ID(3), nova["versao_card"])
    recusada(r, 422, "ACAO_NAO_PERMITIDA", "acao_ja_revertida")
    # A decisão nova, essa sim, se desfaz.
    volta = aceita(sessao.reverter(ID(2), ID(4), nova["versao_card"]))["card"]
    assert volta["estado"] == "analisado"


# ------------------------------------------------------------------------------ reenvio
def test_reenvio_com_o_mesmo_id_acao_devolve_a_mesma_resposta_sem_novo_efeito(
    sessao: Sessao, decidida: Callable[..., tuple[dict[str, Any], dict[str, Any]]]
) -> None:
    """Req 46.15: idempotência da reversão. Uma entrada no log, um só aumento de versão."""
    _, decidido = decidida("ajustar_preco", {"preco": "99.90"})
    primeira = aceita(sessao.reverter(ID(0), ID(1), decidido["versao_card"]))
    entradas = len(sessao.app.state.log.consultar())
    segunda = aceita(sessao.reverter(ID(0), ID(1), decidido["versao_card"]))
    assert segunda == primeira
    # Mesmo com a versão do Card já adiantada, o reenvio devolve o resultado original.
    de_novo = aceita(sessao.agir(primeira["card"], "ignorar_recomendacao", ID(2)))
    assert de_novo["card"]["versao_card"] == primeira["card"]["versao_card"] + 1
    terceira = aceita(sessao.reverter(ID(0), ID(1), primeira["card"]["versao_card"]))
    assert terceira == primeira
    assert len(sessao.log("reversao_registrada")) == 1
    assert (
        len(sessao.app.state.log.consultar()) == entradas + 1
    )  # só a ação nova (o SSE vai ao canal, FUM-3)


def test_id_acao_da_reversao_nao_serve_a_outra_coisa(
    sessao: Sessao, decidida: Callable[..., tuple[dict[str, Any], dict[str, Any]]]
) -> None:
    """O ``id_acao`` é um só espaço para ações e reversões: reaproveitá-lo é 422."""
    analisado, decidido = decidida("ignorar_recomendacao", {})
    restaurado = aceita(sessao.reverter(ID(0), ID(1), decidido["versao_card"]))["card"]
    # O id da reversão, usado numa ação nova.
    r = sessao.agir(restaurado, "ignorar_recomendacao", ID(1))
    recusada(r, 422, "ACAO_NAO_PERMITIDA", "id_acao_reutilizado")
    # O id da ação, usado numa reversão.
    r = sessao.reverter(ID(0), ID(0), restaurado["versao_card"])
    recusada(r, 422, "ACAO_NAO_PERMITIDA", "id_acao_reutilizado")
    # O id da reversão, usado para desfazer outra ação.
    r = sessao.reverter(ID(5), ID(1), restaurado["versao_card"])
    recusada(r, 422, "ACAO_NAO_PERMITIDA", "id_acao_reutilizado")
    assert len(sessao.log("reversao_registrada")) == 1
    assert analisado["versao_card"] + 2 == restaurado["versao_card"]


# ------------------------------------------------------------------------------ versão antiga
def test_versao_card_antiga_da_conflito_versao_com_o_card_atual_e_nada_muda(
    sessao: Sessao, decidida: Callable[..., tuple[dict[str, Any], dict[str, Any]]]
) -> None:
    """Req 46.15: a versão desatualizada vem antes de qualquer outra regra da reversão."""
    analisado, decidido = decidida("aplicar_preco_sugerido", {})
    r = sessao.reverter(ID(0), ID(1), analisado["versao_card"])  # a versão do Card antes da ação
    corpo = recusada(r, 409, "CONFLITO_VERSAO")
    assert corpo["detalhes"][0]["card_atual"] == decidido
    assert sessao.log("reversao_registrada") == []
    # O erro não consome o ``id_acao``: com a versão do ``card_atual`` o pedido vale.
    novo = aceita(sessao.reverter(ID(0), ID(1), corpo["detalhes"][0]["card_atual"]["versao_card"]))
    assert novo["card"]["estado"] == "analisado"
    assert len(sessao.log("reversao_registrada")) == 1


def test_versao_a_frente_do_card_tambem_da_conflito(
    sessao: Sessao, decidida: Callable[..., tuple[dict[str, Any], dict[str, Any]]]
) -> None:
    _, decidido = decidida("ignorar_recomendacao", {})
    r = sessao.reverter(ID(0), ID(1), decidido["versao_card"] + 1)
    recusada(r, 409, "CONFLITO_VERSAO")
    assert sessao.log("reversao_registrada") == []


# ------------------------------------------------------------------------------ janela
def test_a_reversao_vale_ate_o_fim_da_janela_e_nao_depois(
    sessao: Sessao,
    relogio: Relogio,
    decidida: Callable[..., tuple[dict[str, Any], dict[str, Any]]],
) -> None:
    """Req 46.15: ``reversivel_ate`` é o instante da ação mais a janela, no relógio injetado."""
    _, decidido = decidida("ignorar_recomendacao", {})
    relogio.agora = INICIO + JANELA + timedelta(seconds=1)
    r = sessao.reverter(ID(0), ID(1), decidido["versao_card"])
    recusada(r, 422, "ACAO_NAO_PERMITIDA", "janela_vencida")
    assert sessao.log("reversao_registrada") == []
    relogio.agora = INICIO + JANELA  # no limite ainda vale, e o erro não consumiu o id_acao
    assert aceita(sessao.reverter(ID(0), ID(1), decidido["versao_card"]))["card"]["estado"] == (
        "analisado"
    )


# ------------------------------------------------------------------------------ dono
def test_seller_nao_desfaz_a_acao_de_outro_seller(
    sessao: Sessao, decidida: Callable[..., tuple[dict[str, Any], dict[str, Any]]]
) -> None:
    """A resposta não revela que a ação existe: 403, e o Card fica como estava."""
    _, decidido = decidida("aplicar_preco_sugerido", {})
    r = sessao.reverter(
        ID(0), ID(1), decidido["versao_card"], cabecalhos=CAB_OUTRO, ator=ATOR_OUTRO
    )
    recusada(r, 403, "ACESSO_NEGADO")
    assert sessao.log("reversao_registrada") == []
    assert aceita(sessao.reverter(ID(0), ID(2), decidido["versao_card"]))["card"]["estado"] == (
        "analisado"
    )


def test_acao_inexistente_e_acesso_negado(sessao: Sessao) -> None:
    analisado = sessao.analisar()
    recusada(sessao.reverter(ID(9), ID(1), analisado["versao_card"]), 403, "ACESSO_NEGADO")


# ------------------------------------------------------------------------------ log
@pytest.mark.parametrize(("tipo", "payload"), REVERSIVEIS)
def test_a_acao_e_a_reversao_ficam_no_log_estruturado(
    sessao: Sessao, tipo: str, payload: dict[str, str]
) -> None:
    """Req 46.15, 2.5: uma entrada por ação e uma por reversão, sem alterar a da ação."""
    analisado = sessao.analisar()
    aceita(sessao.agir(analisado, tipo, ID(0), payload))
    (da_acao,) = sessao.log("acao_registrada")
    antes = (da_acao.ts, da_acao.acao, da_acao.resultado, da_acao.detalhes)

    decidido_versao = analisado["versao_card"] + 1
    restaurado = aceita(sessao.reverter(ID(0), ID(1), decidido_versao))["card"]

    (da_reversao,) = sessao.log("reversao_registrada")
    assert sessao.log("acao_registrada") == [da_acao]
    assert (da_acao.ts, da_acao.acao, da_acao.resultado, da_acao.detalhes) == antes
    assert da_reversao.decisao_humana == {"usuario_id": f"seller:{SELLER}", "papel": "seller"}
    assert da_reversao.agente == "amigao" and da_reversao.correlacao
    assert da_reversao.acao == {
        "tipo": "reversao",
        "id_acao": ID(1),
        "id_acao_revertida": ID(0),
        "tipo_desfeito": tipo,
        "card_id": analisado["card_id"],
        "versao_card_anterior": decidido_versao,
        "versao_card_nova": restaurado["versao_card"],
        "estado_anterior": "decidido",
        "estado_novo": "analisado",
    }
    assert da_reversao.resultado == {"aceita": True}
    # A reversão não repete o preço da decisão desfeita (a entrada da ação o registra).
    todo_o_log = str((da_reversao.acao, da_reversao.resultado, da_reversao.detalhes))
    for texto in (*payload.values(), analisado["corpo"]["preco_alvo"]):
        assert f"'{texto}'" not in todo_o_log


def test_reversao_recusada_nao_deixa_entrada_no_log(sessao: Sessao) -> None:
    """Req 2.9: só a reversão aceita é registrada."""
    analisado = sessao.analisar()
    aceita(sessao.agir(analisado, "feedback_nao_util", ID(0)))
    recusada(sessao.reverter(ID(0), ID(1), analisado["versao_card"]), 422, "ACAO_NAO_PERMITIDA")
    recusada(sessao.reverter(ID(0), ID(2), analisado["versao_card"] + 7), 409, "CONFLITO_VERSAO")
    recusada(sessao.reverter(ID(9), ID(3), analisado["versao_card"]), 403, "ACESSO_NEGADO")
    assert sessao.log("reversao_registrada") == []


# ------------------------------------------------------------------------------ Mercado (18.15)
class Mercado:
    """O seller diante do Mercado: Serviço real e tabela de interesse em memória."""

    def __init__(self, *, interesse_antes: bool = False) -> None:
        self.efeitos = EfeitosDoMercadoEmMemoria(INICIO)
        card = exemplo(MERCADO)
        if interesse_antes:
            card["corpo"]["status"] = "interesse"
            card["estado"] = "interesse"
            card["acoes_permitidas"] = ["seguir", "ignorar", "feedback_util", "feedback_nao_util"]
        self.ambiente = AmbienteDeAcoes(
            [card],
            instante=INICIO,
            efeitos=self.efeitos.efeitos,
            efeitos_reversao=self.efeitos.efeitos_reversao,
        )
        self.card_id: str = card["card_id"]

    @property
    def card(self) -> dict[str, Any]:
        return self.ambiente.card(self.card_id)

    @property
    def linhas(self) -> dict[str, dict[str, Any]]:
        return self.efeitos.interesse.linhas

    def agir(self, tipo: str, id_acao: str, *, versao: int | None = None) -> Resposta:
        versao_card = self.card["versao_card"] if versao is None else versao
        return self.ambiente.agir(PassoDeAcao(tipo, self.card_id, id_acao, versao_card, {}))

    def reverter(self, id_revertida: str, id_acao: str, versao: int | None = None) -> Resposta:
        versao_card = self.card["versao_card"] if versao is None else versao
        return self.ambiente.reverter(PassoDeReversao(id_acao, id_revertida, versao_card))


@pytest.fixture
def mercado() -> Mercado:
    return Mercado()


def test_reverter_ignorar_devolve_a_oportunidade_a_lista_no_estado_anterior(
    mercado: Mercado,
) -> None:
    """Req 46.15, 17.6: o Card volta a ``nova``, com as ``acoes_permitidas`` de antes."""
    antes = mercado.card
    assert antes["estado"] == "nova"
    corpo = aceita(mercado.agir("ignorar", ID(0)))
    assert corpo["card"]["estado"] == "ignorada"
    assert corpo["reversao"] == {"reversivel_ate": (INICIO + JANELA_REVERSAO).isoformat()}
    assert corpo["card"]["acoes_permitidas"] == ["feedback_util", "feedback_nao_util"]
    r = aceita(mercado.reverter(ID(0), ID(1)))
    restaurado = confere_card(r["card"])
    assert r["aceita"] is True and r["id_acao"] == ID(1) and r["id_acao_revertida"] == ID(0)
    assert restaurado["estado"] == "nova" and restaurado["corpo"]["status"] == "nova"
    assert restaurado["acoes_permitidas"] == antes["acoes_permitidas"]
    assert restaurado["versao_card"] == antes["versao_card"] + 2  # a versão nunca volta (A2)
    assert {**restaurado, "versao_card": antes["versao_card"]} == antes
    assert restaurado == mercado.card


def test_reverter_ignorar_de_uma_oportunidade_em_interesse_volta_a_interesse() -> None:
    """O estado anterior é o que o Serviço guardou: ``interesse`` volta a ``interesse``."""
    mercado = Mercado(interesse_antes=True)
    antes = mercado.card
    assert antes["estado"] == "interesse"
    aceita(mercado.agir("ignorar", ID(0)))
    restaurado = aceita(mercado.reverter(ID(0), ID(1)))["card"]
    assert restaurado["estado"] == "interesse"
    assert {**restaurado, "versao_card": antes["versao_card"]} == antes


def test_a_linha_de_interesse_do_ignorar_some_na_reversao_e_volta_se_ignorar_de_novo(
    mercado: Mercado,
) -> None:
    """Quem lê ``interesse_mercado`` não vê interesse que o seller desfez (premissa 3 da 18.7)."""
    aceita(mercado.agir("ignorar", ID(0)))
    chave = f"{mercado.card_id}|ignorar"
    assert set(mercado.linhas) == {chave}
    aceita(mercado.reverter(ID(0), ID(1)))
    assert mercado.linhas == {}
    aceita(mercado.agir("ignorar", ID(2)))
    assert set(mercado.linhas) == {chave}


def test_reverter_ignorar_nao_apaga_o_registrar_interesse_do_mesmo_card(mercado: Mercado) -> None:
    aceita(mercado.agir("registrar_interesse", ID(0)))
    aceita(mercado.agir("ignorar", ID(1)))
    chaves = {f"{mercado.card_id}|registrar_interesse", f"{mercado.card_id}|ignorar"}
    assert set(mercado.linhas) == chaves
    aceita(mercado.reverter(ID(1), ID(2)))
    assert set(mercado.linhas) == {f"{mercado.card_id}|registrar_interesse"}
    assert mercado.card["estado"] == "interesse"


@pytest.mark.parametrize("tipo", ["seguir", "registrar_interesse"])
def test_seguir_e_registrar_interesse_nao_sao_reversiveis(mercado: Mercado, tipo: str) -> None:
    """Contrato 13.7: no Mercado só ``ignorar`` reverte. Card e tabela ficam como estavam."""
    corpo = aceita(mercado.agir(tipo, ID(0)))
    assert "reversao" not in corpo
    card, linhas = mercado.card, dict(mercado.linhas)
    r = mercado.reverter(ID(0), ID(1))
    recusada(r, 422, "ACAO_NAO_PERMITIDA", "acao_nao_reversivel")
    assert mercado.card == card and mercado.linhas == linhas
    assert mercado.ambiente.entradas_de_reversao() == []


def test_a_segunda_reversao_do_ignorar_e_recusada_e_a_linha_nao_volta(mercado: Mercado) -> None:
    aceita(mercado.agir("ignorar", ID(0)))
    aceita(mercado.reverter(ID(0), ID(1)))
    card, versao = mercado.card, mercado.card["versao_card"]
    recusada(mercado.reverter(ID(0), ID(2), versao), 422, "ACAO_NAO_PERMITIDA", "acao_ja_revertida")
    assert mercado.card == card and mercado.linhas == {}
    assert len(mercado.ambiente.entradas_de_reversao()) == 1


def test_reenvio_da_reversao_com_o_mesmo_id_acao_devolve_a_mesma_resposta(
    mercado: Mercado,
) -> None:
    """F3: o reenvio não repete o efeito, nem o log, nem sobe a versão."""
    aceita(mercado.agir("ignorar", ID(0)))
    versao = mercado.card["versao_card"]
    primeira = aceita(mercado.reverter(ID(0), ID(1), versao))
    aceita(mercado.agir("ignorar", ID(2)))  # outra decisão depois; o reenvio segue idempotente
    assert mercado.linhas != {}
    repetida = aceita(mercado.reverter(ID(0), ID(1), versao))
    assert repetida == primeira
    assert len(mercado.ambiente.entradas_de_reversao()) == 1
    assert set(mercado.linhas) == {f"{mercado.card_id}|ignorar"}  # o reenvio não apagou a nova


def test_versao_card_antiga_na_reversao_da_conflito_e_nada_muda(mercado: Mercado) -> None:
    aceita(mercado.agir("ignorar", ID(0)))
    card, linhas = mercado.card, dict(mercado.linhas)
    corpo = recusada(
        mercado.reverter(ID(0), ID(1), card["versao_card"] - 1), 409, "CONFLITO_VERSAO"
    )
    assert corpo["detalhes"][0]["card_atual"] == card
    assert mercado.card == card and mercado.linhas == linhas
    assert mercado.ambiente.entradas_de_reversao() == []


def test_reversao_do_ignorar_vale_ate_o_fim_da_janela(mercado: Mercado) -> None:
    aceita(mercado.agir("ignorar", ID(0)))
    mercado.ambiente.avancar(JANELA_REVERSAO + timedelta(seconds=1))
    recusada(mercado.reverter(ID(0), ID(1)), 422, "ACAO_NAO_PERMITIDA", "janela_vencida")
    assert set(mercado.linhas) == {f"{mercado.card_id}|ignorar"}
    assert mercado.card["estado"] == "ignorada"


def test_a_reversao_do_ignorar_fica_no_log_sem_pii(mercado: Mercado) -> None:
    """Req 46.15, 2.5: uma entrada por reversão, com o ator, ids, categoria e UF e nada mais."""
    aceita(mercado.agir("ignorar", ID(0)))
    ignorada = mercado.card
    restaurado = aceita(mercado.reverter(ID(0), ID(1)))["card"]
    (da_acao,) = mercado.ambiente.entradas()
    (da_reversao,) = mercado.ambiente.entradas_de_reversao()
    assert da_acao.acao["tipo"] == "ignorar"
    corpo = ignorada["corpo"]
    assert da_reversao.decisao_humana == {"usuario_id": f"seller:{SELLER}", "papel": "seller"}
    assert da_reversao.agente == "mercado" and da_reversao.correlacao
    assert da_reversao.acao == {
        "oportunidade_id": corpo["oportunidade_id"],
        "categoria": corpo["categoria"],
        "uf": corpo["uf"],
        "tipo": "reversao",
        "id_acao": ID(1),
        "id_acao_revertida": ID(0),
        "tipo_desfeito": "ignorar",
        "card_id": mercado.card_id,
        "versao_card_anterior": ignorada["versao_card"],
        "versao_card_nova": restaurado["versao_card"],
        "estado_anterior": "ignorada",
        "estado_novo": "nova",
    }
    assert da_reversao.resultado == {"aceita": True}
    assert "cliente_pseudo" not in str((da_reversao.acao, da_reversao.detalhes))
