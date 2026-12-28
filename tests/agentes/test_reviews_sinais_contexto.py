"""Nota de sinal no Card do caso do Reviews (#406; FE Req 24.1; Req 20.2, 20.14; Esquema_Card 1.1).

Testes de exemplo da caixa do destino ``detector_atraso``, da REGRA que liga o
``risco_logistico_alto`` à rota do pedido, da leitura da rota pelas visões do Reviews e da
montagem do Card com ``sinais_contexto``. Sem rede, sem credenciais e sem relógio: as datas são a
Data_Referencia dos exemplos.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from olist.agentes.reviews.sinais_contexto import (
    RESUMO_RISCO,
    CaixaDeSinaisDetector,
    RotaDoPedido,
    notas_de_contexto,
    notas_do_caso,
    rota_do_pedido,
    sinal_vale_para,
)
from olist.api.card_review import montar_card_review
from olist.api.erros import CodigoErro, ErroApi
from olist.api.montador_card import MontadorCard, violacoes_do_card
from olist.composicao.reviews_app import montar_caixa_de_sinais_detector, montar_notas_do_caso
from olist.nucleo.acoes import RepositorioCardsEmMemoria
from olist.nucleo.analise_humana import FilaAnaliseHumana, RepositorioAnaliseHumanaEmMemoria
from olist.nucleo.barramento import Barramento
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria

RAIZ = Path(__file__).resolve().parents[2]
REF = date(2018, 8, 20)
AGORA = datetime(2018, 8, 20, 12, 0, tzinfo=UTC)
SELLER = "a" * 32
PEDIDO = "e481f51cbdc54678b7cc49136f2d6af7"
NOTA = {"tipo": "risco_logistico_alto", "origem": "amigao", "resumo": RESUMO_RISCO}
ROTA = RotaDoPedido(
    seller_id=SELLER,
    ufs_origem=frozenset({"SP"}),
    uf_destino="RJ",
    categorias=frozenset({"cama_mesa_banho", "esporte_lazer"}),
)


def sinal(**troca_payload: Any) -> dict[str, Any]:
    """``risco_logistico_alto`` completo, como o Barramento entrega (contrato do sinal)."""
    data_referencia = troca_payload.pop("data_referencia", REF.isoformat())
    payload = {
        "seller_id": SELLER,
        "categoria_canonica": "cama_mesa_banho",
        "uf_origem": "SP",
        "classe": "alta",
        "confianca_rota": "media",
        "destinos_alto_risco": ["RJ", "AM"],
        "id_formulario": "3f1c2b4a-5d6e-4f70-8a91-b2c3d4e5f607",
        "valido_ate": "2018-11-18",
        **troca_payload,
    }
    return {
        "tipo": "risco_logistico_alto",
        "origem": "amigao",
        "destino": "detector_atraso",
        "payload": payload,
        "data_referencia": data_referencia,
        "versao_config": 1,
        "correlacao": "c-7f3a",
    }


# ------------------------------------------------------------------------------- REGRA da rota


def test_sinal_da_rota_do_pedido_vira_uma_nota_com_o_texto_do_design() -> None:
    """Texto do design de front-end, o mesmo do exemplo de ``sinais_contexto.json``."""
    assert RESUMO_RISCO == "Amigão indicou risco logístico alto nesta rota."
    assert notas_de_contexto([sinal()], ROTA, REF) == [NOTA]


@pytest.mark.parametrize(
    ("troca", "motivo"),
    [
        ({"seller_id": "b" * 32}, "outro seller"),
        ({"categoria_canonica": "moveis_decoracao"}, "categoria fora do pedido"),
        ({"uf_origem": "MG"}, "outra UF de origem"),
        ({"destinos_alto_risco": ["AM"]}, "destino do pedido fora dos de risco"),
        ({"destinos_alto_risco": []}, "sem destino de risco"),
        ({"valido_ate": "2018-08-19"}, "vencido antes da Data_Referencia"),
        ({"data_referencia": "2018-08-21"}, "emitido depois da Data_Referencia do Card"),
        ({"valido_ate": "18/11/2018"}, "data fora do ISO 8601"),
    ],
)
def test_sinal_fora_da_chave_ou_da_validade_nao_vira_nota(
    troca: dict[str, Any], motivo: str
) -> None:
    assert notas_de_contexto([sinal(**troca)], ROTA, REF) == [], motivo


def test_validade_vale_nos_dois_extremos() -> None:
    """Req 20.14: válido da Data_Referencia de emissão até ``valido_ate``, inclusive."""
    s = sinal(valido_ate="2018-11-18")
    assert sinal_vale_para(s, ROTA, REF)
    assert sinal_vale_para(s, ROTA, date(2018, 11, 18))
    assert not sinal_vale_para(s, ROTA, date(2018, 11, 19))
    assert not sinal_vale_para(s, ROTA, date(2018, 8, 19))


def test_varios_sinais_da_mesma_rota_dao_uma_nota_so() -> None:
    sinais = [sinal(), sinal(categoria_canonica="esporte_lazer"), sinal(confianca_rota="alta")]
    assert notas_de_contexto(sinais, ROTA, REF) == [NOTA]


@pytest.mark.parametrize(
    "estranho",
    [
        {**sinal(), "tipo": "log_de_jornada"},
        {**sinal(), "destino": "amigao"},
        {**sinal(), "payload": None},
        {**sinal(), "data_referencia": None},
    ],
)
def test_sinal_de_outro_tipo_destino_ou_sem_payload_nao_vale(estranho: dict[str, Any]) -> None:
    assert not sinal_vale_para(estranho, ROTA, REF)


# --------------------------------------------------------------------------------------- caixa


def test_caixa_guarda_so_o_risco_do_detector_em_copia_e_na_ordem() -> None:
    caixa = CaixaDeSinaisDetector()
    primeiro, segundo = sinal(), sinal(uf_origem="MG")
    caixa.receber(primeiro)
    caixa.receber({**sinal(), "destino": "reativacao"})
    caixa.receber({**sinal(), "tipo": "padrao_recorrente"})
    caixa.receber(segundo)
    primeiro["origem"] = "mudado depois"
    assert [s["payload"]["uf_origem"] for s in caixa.sinais()] == ["SP", "MG"]
    assert caixa.sinais()[0]["origem"] == "amigao"


def _barramento(log: LogEstruturado) -> Barramento:
    configuracao = ConfiguracaoViva(ServicoVersoes(RepositorioVersoesEmMemoria(), lambda: AGORA))
    configuracao.iniciar(carregar_conjunto(), "teste")
    fila = FilaAnaliseHumana(RepositorioAnaliseHumanaEmMemoria(), log, lambda: AGORA)
    return Barramento(configuracao, log, fila)


def test_caixa_montada_na_raiz_e_o_consumidor_do_detector_atraso() -> None:
    """Req 20.2: o ``risco_logistico_alto`` passa a ser entregue (antes: ``sem_consumidor``)."""
    repositorio_log = RepositorioLogEmMemoria()
    barramento = _barramento(LogEstruturado(repositorio_log, relogio=lambda: AGORA))
    caixa = montar_caixa_de_sinais_detector(barramento)
    resultado = barramento.emitir(sinal())
    assert resultado.status == "entregue"
    assert [s["correlacao"] for s in caixa.sinais()] == ["c-7f3a"]
    eventos = [e.evento for e in repositorio_log.consultar()]
    assert "sinal_entregue" in eventos and "sinal_sem_consumidor" not in eventos


# ------------------------------------------------------------------------------ rota pela fonte


@dataclass
class FonteFalsa:
    """``FonteLeitura`` com ``v_reviews_pedido`` e ``v_reviews_item`` em memória."""

    pedidos: list[dict[str, Any]]
    itens: list[dict[str, Any]]
    leituras: list[tuple[str, tuple[str, ...]]] = field(default_factory=list)

    def ler(
        self,
        visao: str,
        colunas: Sequence[str] | None = None,
        filtros: Mapping[str, object] | None = None,
    ) -> list[dict[str, Any]]:
        assert colunas, "a rota pede as colunas pelo nome"
        self.leituras.append((visao, tuple(colunas)))
        linhas = self.pedidos if visao == "v_reviews_pedido" else self.itens
        filtros = filtros or {}
        return [
            {c: linha[c] for c in colunas}
            for linha in linhas
            if all(linha.get(k) == v for k, v in filtros.items())
        ]


def fonte_do_pedido() -> FonteFalsa:
    return FonteFalsa(
        pedidos=[{"order_id": PEDIDO, "uf_destino": "RJ", "cliente_pseudo": "cp1_" + "c" * 32}],
        itens=[
            {
                "order_id": PEDIDO,
                "seller_id": SELLER,
                "uf_origem": "SP",
                "categoria_canonica": "cama_mesa_banho",
            },
            {
                "order_id": PEDIDO,
                "seller_id": "b" * 32,
                "uf_origem": "MG",
                "categoria_canonica": "moveis_decoracao",
            },
            {
                "order_id": PEDIDO,
                "seller_id": SELLER,
                "uf_origem": None,
                "categoria_canonica": None,
            },
        ],
    )


def test_rota_le_so_as_colunas_da_rota_e_os_itens_do_seller() -> None:
    fonte = fonte_do_pedido()
    rota = rota_do_pedido(fonte, SELLER, PEDIDO)
    assert rota == RotaDoPedido(SELLER, frozenset({"SP"}), "RJ", frozenset({"cama_mesa_banho"}))
    colunas = {c for _, lidas in fonte.leituras for c in lidas}
    assert colunas == {"uf_destino", "uf_origem", "categoria_canonica"}  # sem cliente_pseudo


def test_pedido_sem_item_do_seller_ou_sem_destino_nao_tem_rota() -> None:
    assert rota_do_pedido(fonte_do_pedido(), "f" * 32, PEDIDO) is None
    sem_destino = fonte_do_pedido()
    sem_destino.pedidos[0]["uf_destino"] = None
    assert rota_do_pedido(sem_destino, SELLER, PEDIDO) is None


def test_notas_do_caso_sem_sinal_ou_sem_pedido_nao_le_a_fonte() -> None:
    fonte = fonte_do_pedido()

    def fabrica() -> FonteFalsa:
        return fonte

    assert notas_do_caso(lambda: (), fabrica, SELLER, PEDIDO, REF) == []
    assert notas_do_caso(lambda: (sinal(),), fabrica, SELLER, None, REF) == []
    assert fonte.leituras == []
    assert notas_do_caso(lambda: (sinal(),), fabrica, SELLER, PEDIDO, REF) == [NOTA]


# ------------------------------------------------------------------------------ Card do caso

EXEMPLO_REVIEW: dict[str, Any] = next(
    e
    for e in json.loads((RAIZ / "contratos/esquema_card/card.json").read_text("utf-8"))["examples"]
    if e["tipo"] == "review_caso" and e["corpo"]["order_id"] == PEDIDO
)


@dataclass(frozen=True)
class Caso:
    caso_id: str
    seller_id: str
    order_id: str | None


@dataclass(frozen=True)
class Analise:
    etapas: tuple[Mapping[str, Any], ...]
    corpo: Mapping[str, Any]
    confianca: str = "alta"
    usa_llm: bool = True
    perfil_usado: str | None = "simulado"
    fallback: bool = False
    texto_padrao: bool = False
    valores: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class EnvelopeFalso:
    correlacao: str = "c-406"
    data_referencia: date = date(2018, 9, 3)
    versao_config: int = 1
    modo_simulado: bool = True


def _card(notas: Any) -> Mapping[str, Any]:
    exemplo = copy.deepcopy(EXEMPLO_REVIEW)
    log = LogEstruturado(RepositorioLogEmMemoria(), relogio=lambda: AGORA)
    return montar_card_review(
        Caso(exemplo["corpo"]["caso_id"], exemplo["seller_id"], PEDIDO),
        Analise(etapas=tuple(exemplo["trilha"]), corpo=exemplo["corpo"]),
        EnvelopeFalso(),
        montador=MontadorCard(log, {}),
        repositorio=RepositorioCardsEmMemoria(),
        notas=notas,
    )


def test_card_do_caso_sai_com_a_nota_e_cumpre_o_esquema_card() -> None:
    chamadas: list[tuple[str, str | None, date]] = []

    def notas(seller_id: str, order_id: str | None, data_referencia: date) -> list[Any]:
        chamadas.append((seller_id, order_id, data_referencia))
        return [NOTA]

    card = _card(notas)
    assert card["sinais_contexto"] == [NOTA]
    assert violacoes_do_card(card) == []
    # A Data_Referencia é a do envelope, a mesma do Card.
    assert chamadas == [(EXEMPLO_REVIEW["seller_id"], PEDIDO, date(2018, 9, 3))]
    assert card["data_referencia"] == "2018-09-03"


def test_card_sem_porta_de_notas_sai_com_a_lista_vazia() -> None:
    assert _card(None)["sinais_contexto"] == []


def test_nota_fora_do_esquema_derruba_o_card_com_card_invalido() -> None:
    """Esquema_Card 1.1: ``risco_logistico_alto`` só com ``origem = amigao``."""
    with pytest.raises(ErroApi) as info:
        _card(lambda *_: [{**NOTA, "origem": "reviews_alertas"}])
    assert info.value.codigo is CodigoErro.CARD_INVALIDO


def test_porta_da_raiz_liga_a_caixa_e_a_fonte() -> None:
    caixa = montar_caixa_de_sinais_detector()
    notas = montar_notas_do_caso(caixa, fonte_do_pedido)
    assert notas(SELLER, PEDIDO, REF) == []
    caixa.receber(sinal())
    assert notas(SELLER, PEDIDO, REF) == [NOTA]
    assert notas(SELLER, PEDIDO, date(2018, 11, 19)) == []
