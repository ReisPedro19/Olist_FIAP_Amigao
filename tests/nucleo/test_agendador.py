"""Agendador por Data_Referencia: eventos determinísticos e ordem fixa (tarefa 9.3; R-04)."""

from __future__ import annotations

import random
from collections.abc import Iterable
from datetime import UTC, date, datetime
from typing import Any

from olist.nucleo.agendador import SELLER_DA_PLATAFORMA, Agendador, Fato
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from olist.nucleo.orquestrador import AGENTE_POR_EVENTO, Envelope, Orquestrador
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria

QUINTA = date(2018, 8, 23)
SEGUNDA = date(2018, 8, 20)
AGORA = datetime(2018, 8, 20, 12, 0, tzinfo=UTC)


class FonteFalsa:
    def __init__(self, embaralhar: int | None = None, carga: str | None = "carga-1") -> None:
        self._rng = random.Random(embaralhar) if embaralhar is not None else None
        self._carga = carga

    def _saida(self, fatos: list[Fato]) -> Iterable[Fato]:
        if self._rng:
            self._rng.shuffle(fatos)
        return fatos

    def prazos_vencidos(self, data: date) -> Iterable[Fato]:
        return self._saida(
            [Fato(o, s, {"order_id": o}) for o, s in (("o3", "s2"), ("o1", "s1"), ("o2", "s1"))]
        )

    def avaliacoes_do_dia(self, data: date) -> Iterable[Fato]:
        return self._saida(
            [Fato(r, "s1", {"review_id": r, "order_id": "o1"}) for r in ("r2", "r1")]
        )

    def mensagens_do_dia(self, data: date) -> Iterable[Fato]:
        return self._saida([Fato("m1", "s1", {"mensagem_id": "m1", "order_id": "o1"})])

    def pedidos_entregues_no_dia(self, data: date) -> Iterable[Fato]:
        pseudo = "cp1_" + "a" * 32
        return self._saida([Fato("o9", "s2", {"order_id": "o9", "cliente_pseudo": pseudo})])

    def carga_concluida(self, data: date) -> str | None:
        return self._carga


def _tipos(agendador: Agendador, data: date) -> list[str]:
    return [e.tipo for e in agendador.eventos_do_dia(data)]


def test_mesma_data_gera_os_mesmos_eventos_com_qualquer_ordem_da_fonte() -> None:
    base = Agendador(FonteFalsa()).eventos_do_dia(QUINTA)
    for semente in range(5):
        assert Agendador(FonteFalsa(semente)).eventos_do_dia(QUINTA) == base
    assert Agendador(FonteFalsa()).eventos_do_dia(QUINTA) == base


def test_ordem_do_dia_segue_o_criterio_48_6() -> None:
    assert _tipos(Agendador(FonteFalsa()), QUINTA) == [
        "prazo_vencido",
        "prazo_vencido",
        "avaliacao_registrada",
        "avaliacao_registrada",
        "mensagem_recebida",
        "pedido_entregue",
        "agendador_diario",
        "relatorio_semanal",
        "base_atualizada",
    ]


def test_relatorio_semanal_so_na_quinta_feira() -> None:
    agendador = Agendador(FonteFalsa())
    quinta = date(2018, 8, 23)
    for dia in range(7):
        data = date(2018, 8, 20 + dia)
        assert ("relatorio_semanal" in _tipos(agendador, data)) == (data == quinta)


def test_agendador_diario_sai_uma_vez_e_base_atualizada_so_com_carga() -> None:
    tipos = _tipos(Agendador(FonteFalsa(carga=None)), SEGUNDA)
    assert tipos.count("agendador_diario") == 1
    assert "base_atualizada" not in tipos


def test_prazo_vencido_agrupa_pedidos_por_seller_em_ordem_crescente() -> None:
    eventos = [
        e for e in Agendador(FonteFalsa(3)).eventos_do_dia(SEGUNDA) if e.tipo == "prazo_vencido"
    ]
    assert [(e.seller_id, e.payload["order_ids"]) for e in eventos] == [
        ("s1", ["o1", "o2"]),
        ("s2", ["o3"]),
    ]
    assert eventos[0].payload["data_referencia"] == "2018-08-20"


def test_payloads_dos_eventos_da_plataforma() -> None:
    por_tipo: dict[str, Any] = {e.tipo: e for e in Agendador(FonteFalsa()).eventos_do_dia(QUINTA)}
    assert por_tipo["agendador_diario"].payload == {"data_referencia": "2018-08-23"}
    assert por_tipo["base_atualizada"].payload == {
        "carga_id": "carga-1",
        "data_referencia": "2018-08-23",
    }
    assert por_tipo["agendador_diario"].seller_id == SELLER_DA_PLATAFORMA


def test_executar_dia_entrega_ao_orquestrador_na_ordem_fixa() -> None:
    recebidos: list[tuple[str, str]] = []

    class Registrador:
        def executar(self, envelope: Envelope, payload: Any, emitir_sinal: Any) -> None:
            recebidos.append((envelope.evento, envelope.data_referencia.isoformat()))

    viva = ConfiguracaoViva(ServicoVersoes(RepositorioVersoesEmMemoria(), lambda: AGORA))
    viva.iniciar(carregar_conjunto(), "teste")
    log = LogEstruturado(RepositorioLogEmMemoria(), lambda: AGORA)
    orq = Orquestrador(
        viva,
        log,
        {a: Registrador() for a in set(AGENTE_POR_EVENTO.values())},
        relogio=lambda: AGORA,
    )
    resultados = Agendador(FonteFalsa(1)).executar_dia(orq, QUINTA)
    assert all(r.status == "encaminhado" for r in resultados)
    assert [e for e, _ in recebidos][:2] == ["prazo_vencido", "prazo_vencido"]
    assert {d for _, d in recebidos} == {"2018-08-23"}
    assert recebidos.index(("agendador_diario", "2018-08-23")) < recebidos.index(
        ("relatorio_semanal", "2018-08-23")
    )
