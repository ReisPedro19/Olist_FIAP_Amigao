"""Orquestrador: roteamento pela tabela, envelope, agente desabilitado e ordem (tarefa 9.1)."""

from __future__ import annotations

import copy
import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from olist.nucleo.ordem_eventos import ordenar_eventos
from olist.nucleo.orquestrador import (
    AGENTE_POR_EVENTO,
    AgenteNaoRegistrado,
    Envelope,
    Evento,
    EventoDesconhecido,
    FalhaNaExecucao,
    Orquestrador,
)
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria

DATA = date(2018, 8, 20)
CONTRATOS = Path(__file__).resolve().parents[2] / "contratos"
AGORA = datetime(2018, 8, 20, 12, 0, tzinfo=UTC)


class AgenteFalso:
    def __init__(self) -> None:
        self.chamadas: list[tuple[Envelope, dict[str, Any]]] = []

    def executar(self, envelope: Envelope, payload: Any, emitir_sinal: Any) -> str:
        self.chamadas.append((envelope, dict(payload)))
        return "saida-opaca"


class AgenteQueFalha:
    def executar(self, envelope: Envelope, payload: Any, emitir_sinal: Any) -> str:
        raise ValueError("segredo=abc")


def _viva() -> ConfiguracaoViva:
    viva = ConfiguracaoViva(ServicoVersoes(RepositorioVersoesEmMemoria(), lambda: AGORA))
    viva.iniciar(carregar_conjunto(), "teste")
    return viva


def _montar(
    agentes: dict[str, Any],
) -> tuple[Orquestrador, ConfiguracaoViva, LogEstruturado]:
    viva = _viva()
    log = LogEstruturado(RepositorioLogEmMemoria(), lambda: AGORA)
    orq = Orquestrador(viva, log, agentes, relogio=lambda: AGORA, gerar_correlacao=lambda: "c-1")
    return orq, viva, log


def _evento(tipo: str, ident: str = "x") -> Evento:
    return Evento(tipo=tipo, identificador=ident, seller_id="seller_001", payload={"k": 1})


def test_cada_evento_da_tabela_vai_ao_agente_dela() -> None:
    agentes = {a: AgenteFalso() for a in set(AGENTE_POR_EVENTO.values())}
    orq, _, _ = _montar(agentes)
    for tipo, agente in AGENTE_POR_EVENTO.items():
        resultado = orq.encaminhar(_evento(tipo), DATA)
        assert resultado.status == "encaminhado"
        assert resultado.agente == agente
        assert resultado.saida == "saida-opaca"


def test_evento_fora_da_tabela_e_rejeitado() -> None:
    orq, _, _ = _montar({})
    with pytest.raises(EventoDesconhecido):
        orq.encaminhar(_evento("evento_inventado"), DATA)


def test_envelope_cumpre_o_contrato_e_fixa_versao_e_data() -> None:
    agente = AgenteFalso()
    orq, viva, _ = _montar({"amigao": agente})
    resultado = orq.encaminhar(_evento("cadastro_editado"), DATA)
    envelope = resultado.envelope
    assert envelope is not None
    esquema = json.loads((CONTRATOS / "envelope.json").read_text(encoding="utf-8"))
    comum = json.loads((CONTRATOS / "comum.json").read_text(encoding="utf-8"))
    registro = Registry().with_resources(
        [
            (comum["$id"], Resource.from_contents(comum)),
            ("comum.json", Resource.from_contents(comum)),
        ]
    )
    Draft202012Validator(esquema, registry=registro).validate(envelope.como_dict())
    assert envelope.versao_config == viva.vigente().versao
    assert envelope.data_referencia == DATA
    assert envelope.iniciado_em == AGORA
    assert envelope.modo_simulado is True


def test_agente_desabilitado_nao_recebe_o_evento_e_a_decisao_vai_ao_log() -> None:
    agente = AgenteFalso()
    orq, viva, log = _montar({"amigao": agente})
    doc = copy.deepcopy(viva.vigente().conjunto().agentes["amigao"])
    doc["habilitado"] = False
    viva.aplicar("amigao", doc, "teste")
    resultado = orq.encaminhar(_evento("cadastro_aberto"), DATA)
    assert resultado.status == "agente_desabilitado"
    assert resultado.codigo == "agente_desabilitado"
    assert agente.chamadas == []
    eventos = [e.evento for e in log.reconstituir("c-1")]
    assert eventos == ["evento_ignorado"]


def test_agente_habilitado_sem_registro_e_erro() -> None:
    orq, _, _ = _montar({})
    with pytest.raises(AgenteNaoRegistrado):
        orq.encaminhar(_evento("cadastro_aberto"), DATA)


def test_falha_do_agente_vira_erro_e_o_log_nao_guarda_a_mensagem() -> None:
    orq, _, log = _montar({"amigao": AgenteQueFalha()})
    with pytest.raises(FalhaNaExecucao) as info:
        orq.encaminhar(_evento("cadastro_aberto"), DATA)
    assert info.value.correlacao == "c-1"
    assert "segredo" not in json.dumps([e.resultado for e in log.reconstituir("c-1")])


def test_log_registra_inicio_e_fim_com_a_versao_da_configuracao() -> None:
    orq, viva, log = _montar({"amigao": AgenteFalso()})
    orq.encaminhar(_evento("cadastro_aberto"), DATA)
    entradas = log.reconstituir("c-1")
    assert [e.evento for e in entradas] == ["execucao_iniciada", "execucao_concluida"]
    assert {e.versao_config for e in entradas} == {viva.vigente().versao}


def test_versao_nao_muda_se_a_recarga_ocorre_durante_a_execucao() -> None:
    _, viva, _ = _montar({})

    class Recarrega:
        def executar(self, envelope: Envelope, payload: Any, emitir_sinal: Any) -> int:
            doc = viva.vigente().conjunto().agentes["amigao"]
            doc["limites"] = {"max_frases": 3}
            viva.aplicar("amigao", doc, "t")
            return envelope.versao_config

    orq2 = Orquestrador(
        viva,
        LogEstruturado(RepositorioLogEmMemoria(), lambda: AGORA),
        {"amigao": Recarrega()},
        relogio=lambda: AGORA,
    )
    antes = viva.vigente().versao
    resultado = orq2.encaminhar(_evento("cadastro_aberto"), DATA)
    assert resultado.versao_config == antes
    assert resultado.saida == antes
    assert viva.vigente().versao > antes


def test_ordem_fixa_do_criterio_48_6_independe_da_permutacao() -> None:
    tipos = [
        "relatorio_semanal",
        "agendador_diario",
        "pedido_entregue",
        "mensagem_recebida",
        "avaliacao_registrada",
        "prazo_vencido",
    ]
    eventos = [_evento(t, i) for t in tipos for i in ("b", "a")]
    ordenados = ordenar_eventos(eventos)
    assert [e.tipo for e in ordenados[::2]] == list(reversed(tipos))
    assert [e.identificador for e in ordenados[:2]] == ["a", "b"]
    assert ordenar_eventos(reversed(eventos)) == ordenados


def test_processar_dia_usa_a_ordem_substituivel() -> None:
    agente = AgenteFalso()
    orq, _, _ = _montar({"reativacao": agente, "reviews_alertas": AgenteFalso()})
    resultados = orq.processar_dia([_evento("agendador_diario"), _evento("prazo_vencido")], DATA)
    assert [r.evento for r in resultados] == ["prazo_vencido", "agendador_diario"]


def test_falha_de_um_agente_nao_interrompe_o_resto_do_dia() -> None:
    """R-21: só o pipeline do agente que falhou para. A ordem é a do 48.6."""
    reativacao = AgenteFalso()
    orq, viva, log = _montar({"reviews_alertas": AgenteQueFalha(), "reativacao": reativacao})
    eventos = [
        _evento("agendador_diario"),
        _evento("prazo_vencido"),
        _evento("pedido_entregue"),
    ]
    resultados = orq.processar_dia(eventos, DATA)
    assert [r.evento for r in resultados] == [
        "prazo_vencido",
        "pedido_entregue",
        "agendador_diario",
    ]
    assert [r.status for r in resultados] == ["falhou", "encaminhado", "encaminhado"]
    assert resultados[0].codigo == "erro_interno"
    assert resultados[0].saida is None
    assert resultados[0].versao_config == viva.vigente().versao
    assert len(reativacao.chamadas) == 2
    falhas = [e for e in log.reconstituir("c-1") if e.evento == "execucao_falhou"]
    assert falhas and "segredo" not in json.dumps([e.resultado for e in falhas])


def test_agente_nao_registrado_e_registrado_no_log() -> None:
    orq, _, log = _montar({})
    with pytest.raises(AgenteNaoRegistrado):
        orq.encaminhar(_evento("cadastro_aberto"), DATA)
    entrada = log.reconstituir("c-1")[0]
    assert (entrada.evento, entrada.resultado) == (
        "evento_ignorado",
        {"motivo": "agente_nao_registrado"},
    )
