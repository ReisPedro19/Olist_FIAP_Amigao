"""Ordem fixa do critério 48.6 e uso dela pelo Orquestrador e pelo Agendador (tarefa 9.6).

A Property 68 (permutação com resultado idêntico) é da tarefa 9.5. Aqui ficam os exemplos.
"""

from __future__ import annotations

import inspect
import itertools
import json
from dataclasses import dataclass
from pathlib import Path

from olist.nucleo import agendador, ordem_eventos, orquestrador
from olist.nucleo.ordem_eventos import ORDEM_DE_PROCESSAMENTO, chave_de_ordem, ordenar_eventos

CONTRATOS = Path(__file__).resolve().parents[2] / "contratos"


@dataclass(frozen=True)
class Ev:
    tipo: str
    identificador: str


def test_ordem_fixa_tem_os_seis_tipos_do_criterio_48_6() -> None:
    assert ORDEM_DE_PROCESSAMENTO == (
        "prazo_vencido",
        "avaliacao_registrada",
        "mensagem_recebida",
        "pedido_entregue",
        "agendador_diario",
        "relatorio_semanal",
    )


def test_desempate_por_identificador_crescente_dentro_do_tipo() -> None:
    eventos = [Ev("pedido_entregue", i) for i in ("ped_10", "ped_2", "ped_1")]
    assert [e.identificador for e in ordenar_eventos(eventos)] == ["ped_1", "ped_10", "ped_2"]


def test_eventos_fora_da_lista_vem_depois_por_nome_e_identificador() -> None:
    fora = [
        Ev("consulta_chat_assinante", "b"),
        Ev("base_atualizada", "carga-1"),
        Ev("cadastro_aberto", "z"),
        Ev("cadastro_aberto", "a"),
    ]
    dentro = [Ev("relatorio_semanal", "2018-08-23"), Ev("prazo_vencido", "seller_9")]
    esperado = [
        Ev("prazo_vencido", "seller_9"),
        Ev("relatorio_semanal", "2018-08-23"),
        Ev("base_atualizada", "carga-1"),
        Ev("cadastro_aberto", "a"),
        Ev("cadastro_aberto", "z"),
        Ev("consulta_chat_assinante", "b"),
    ]
    for permutacao in itertools.permutations([*fora, *dentro]):
        assert ordenar_eventos(permutacao) == esperado


def test_chave_de_ordem_nao_usa_o_nome_para_tipos_da_lista() -> None:
    assert chave_de_ordem(Ev("prazo_vencido", "x")) == (0, "", "x")


def test_orquestrador_e_agendador_usam_o_modulo_unico() -> None:
    assert agendador.ordenar_eventos is ordem_eventos.ordenar_eventos
    assert orquestrador.ordenar_eventos is ordem_eventos.ordenar_eventos
    padrao_orq = inspect.signature(orquestrador.Orquestrador).parameters["ordenar"].default
    padrao_age = inspect.signature(agendador.Agendador).parameters["ordenar"].default
    assert padrao_orq is ordem_eventos.ordenar_eventos
    assert padrao_age is ordem_eventos.ordenar_eventos


def test_tabela_de_roteamento_cobre_exatamente_os_eventos_com_esquema() -> None:
    com_esquema = {p.stem for p in (CONTRATOS / "eventos").glob("*.json")}
    assert set(orquestrador.AGENTE_POR_EVENTO) == com_esquema
    assert set(ORDEM_DE_PROCESSAMENTO) <= com_esquema


def test_exemplos_dos_esquemas_cabem_na_tabela_de_roteamento() -> None:
    for caminho in (CONTRATOS / "eventos").glob("*.json"):
        doc = json.loads(caminho.read_text(encoding="utf-8"))
        assert all(e["tipo"] in orquestrador.AGENTE_POR_EVENTO for e in doc["examples"])
