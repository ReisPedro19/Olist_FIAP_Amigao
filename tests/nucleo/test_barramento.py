"""Barramento de Sinais e Fila de Análise Humana (tarefa 9.2; Req 20.1, 20.6, 20.7, 20.8)."""

from __future__ import annotations

import copy
import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from olist.nucleo.analise_humana import (
    DecisaoInvalida,
    FilaAnaliseHumana,
    ItemInexistente,
    ItemJaDecidido,
    RepositorioAnaliseHumanaEmMemoria,
)
from olist.nucleo.barramento import TIPOS_AUTORIZADOS, Barramento
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from olist.nucleo.orquestrador import Envelope
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria

AGORA = datetime(2018, 8, 20, 12, 0, tzinfo=UTC)
SINAIS = Path(__file__).resolve().parents[2] / "contratos" / "sinais"


def _exemplos() -> dict[str, dict[str, Any]]:
    exemplos = json.loads((SINAIS / "sinal.json").read_text(encoding="utf-8"))["examples"]
    return {e["tipo"]: e for e in exemplos}


def _montar() -> tuple[Barramento, ConfiguracaoViva, LogEstruturado, FilaAnaliseHumana]:
    viva = ConfiguracaoViva(ServicoVersoes(RepositorioVersoesEmMemoria(), lambda: AGORA))
    viva.iniciar(carregar_conjunto(), "teste")
    log = LogEstruturado(RepositorioLogEmMemoria(), lambda: AGORA)
    fila = FilaAnaliseHumana(RepositorioAnaliseHumanaEmMemoria(), log, lambda: AGORA)
    return Barramento(viva, log, fila), viva, log, fila


def test_o_conjunto_de_tipos_e_fixo() -> None:
    assert set(TIPOS_AUTORIZADOS) == set(_exemplos())


@pytest.mark.parametrize(
    "tipo", ["risco_logistico_alto", "log_de_jornada", "atendimento_recentemente_aberto"]
)
def test_sinal_valido_chega_ao_consumidor_do_destino(tipo: str) -> None:
    barramento, _, log, _ = _montar()
    sinal = _exemplos()[tipo]
    recebidos: list[Any] = []
    barramento.registrar_consumidor(sinal["destino"], recebidos.append)
    resultado = barramento.emitir(sinal)
    assert resultado.status == "entregue"
    assert recebidos == [sinal]
    assert [e.evento for e in log.reconstituir(sinal["correlacao"])] == ["sinal_entregue"]


def test_tipo_nao_autorizado_e_rejeitado_e_registrado() -> None:
    barramento, _, log, _ = _montar()
    sinal = {**_exemplos()["log_de_jornada"], "tipo": "oferta_de_preco"}
    resultado = barramento.emitir(sinal)
    assert (resultado.status, resultado.motivo) == ("rejeitado", "tipo_nao_autorizado")
    entrada = log.reconstituir(sinal["correlacao"])[0]
    assert entrada.evento == "sinal_rejeitado"


def test_destino_divergente_e_rejeitado() -> None:
    barramento, _, _, _ = _montar()
    sinal = {**_exemplos()["log_de_jornada"], "destino": "reativacao"}
    assert barramento.emitir(sinal).motivo == "sinal_fora_do_contrato"


@pytest.mark.parametrize(
    "pseudo",
    [
        "9f2c4b7a1d3e5f60a8b9c0d1e2f30415",
        "cp1_9F2C4B7A1D3E5F60A8B9C0D1E2F30415",
        "cp1_abc",
        "a@b.com",
    ],
)
def test_cliente_fora_do_formato_cliente_pseudo_e_rejeitado_sem_vazar_no_log(pseudo: str) -> None:
    barramento, _, log, _ = _montar()
    sinal = copy.deepcopy(_exemplos()["atendimento_recentemente_aberto"])
    sinal["payload"]["cliente_pseudo"] = pseudo
    assert barramento.emitir(sinal).status == "rejeitado"
    assert pseudo not in json.dumps([e.detalhes for e in log.reconstituir(sinal["correlacao"])])


def test_campo_de_pii_no_payload_e_rejeitado() -> None:
    barramento, _, _, _ = _montar()
    sinal = copy.deepcopy(_exemplos()["atendimento_recentemente_aberto"])
    sinal["payload"]["customer_unique_id"] = "0" * 32
    assert barramento.emitir(sinal).status == "rejeitado"


def test_padrao_recorrente_vai_a_fila_e_nao_aciona_agente() -> None:
    barramento, _, _, fila = _montar()
    chamadas: list[Any] = []
    for destino in ("amigao", "reativacao", "detector_atraso"):
        barramento.registrar_consumidor(destino, chamadas.append)
    resultado = barramento.emitir(_exemplos()["padrao_recorrente"])
    assert resultado.status == "fila_analise_humana"
    assert chamadas == []
    assert [i.id for i in fila.listar("pendente")] == [resultado.item_id]


def test_agente_do_destino_desabilitado_descarta_e_registra() -> None:
    barramento, viva, log, _ = _montar()
    chamadas: list[Any] = []
    barramento.registrar_consumidor("amigao", chamadas.append)
    doc = viva.vigente().conjunto().agentes["amigao"]
    doc["habilitado"] = False
    viva.aplicar("amigao", doc, "teste")
    sinal = _exemplos()["log_de_jornada"]
    assert barramento.emitir(sinal).status == "descartado"
    assert chamadas == []
    assert log.reconstituir(sinal["correlacao"])[0].evento == "sinal_descartado"


def test_destino_sem_consumidor_e_registrado() -> None:
    barramento, _, _, _ = _montar()
    assert barramento.emitir(_exemplos()["risco_logistico_alto"]).status == "sem_consumidor"


def test_emissor_do_agente_usa_o_envelope_e_rejeita_origem_alheia() -> None:
    barramento, _, _, _ = _montar()
    recebidos: list[Any] = []
    barramento.registrar_consumidor("amigao", recebidos.append)
    envelope = Envelope(
        "c-9", "avaliacao_registrada", "reviews_alertas", "s1", date(2018, 8, 20), 7, True, AGORA
    )
    base = _exemplos()["log_de_jornada"]
    parcial = {k: base[k] for k in ("tipo", "origem", "destino", "payload")}
    emitir = barramento.emissor_para(envelope)
    assert emitir(parcial).status == "entregue"
    assert (recebidos[0]["correlacao"], recebidos[0]["versao_config"]) == ("c-9", 7)
    assert emitir({**parcial, "origem": "amigao"}).motivo == "origem_divergente"


def test_mesmo_padrao_pendente_nao_e_reemitido_e_volta_a_valer_apos_decisao() -> None:
    _, _, _, fila = _montar()
    sinal = _exemplos()["padrao_recorrente"]
    primeiro = fila.registrar(sinal)
    assert fila.registrar(sinal).duplicado is True
    assert len(fila.listar()) == 1
    fila.decidir(primeiro.item.id, "revisao_pdca", "admin")
    assert fila.registrar(sinal).duplicado is False
    assert len(fila.listar()) == 2


def test_decisao_humana_e_registrada_e_nao_se_repete() -> None:
    _, _, log, fila = _montar()
    sinal = _exemplos()["padrao_recorrente"]
    item = fila.registrar(sinal).item
    decidido = fila.decidir(item.id, "piloto_mercado", "admin")
    assert (decidido.status, decidido.decisao, decidido.responsavel) == (
        "decidido",
        "piloto_mercado",
        "admin",
    )
    assert any(e.evento == "analise_humana_decidida" for e in log.reconstituir(sinal["correlacao"]))
    with pytest.raises(ItemJaDecidido):
        fila.decidir(item.id, "sem_acao", "admin")
    with pytest.raises(ItemInexistente):
        fila.decidir("ah-9999", "sem_acao", "admin")
    novo = fila.registrar({**sinal, "payload": {**sinal["payload"], "valor": "RJ"}}).item
    with pytest.raises(DecisaoInvalida):
        fila.decidir(novo.id, "enviar_mensagem", "admin")


def test_falha_do_consumidor_e_registrada_sem_conteudo_e_marcada_como_falha() -> None:
    barramento, _, log, _ = _montar()
    sinal = _exemplos()["log_de_jornada"]

    def consumidor(_s: Any) -> None:
        raise ValueError("segredo=abc " + sinal["payload"]["caso_id"])

    barramento.registrar_consumidor(sinal["destino"], consumidor)
    resultado = barramento.emitir(sinal)
    assert (resultado.status, resultado.motivo) == ("falhou", "falha_na_entrega")
    entradas = log.reconstituir(sinal["correlacao"])
    assert [e.evento for e in entradas] == ["sinal_falha_entrega"]
    texto = json.dumps([(e.resultado, e.detalhes) for e in entradas])
    assert "ValueError" in texto
    assert "segredo" not in texto and "caso-0001" not in texto


def test_tipo_desconhecido_nao_vai_ao_log_com_o_valor_enviado() -> None:
    barramento, _, log, _ = _montar()
    sinal = {**_exemplos()["log_de_jornada"], "tipo": "cp1_" + "a" * 32}
    barramento.emitir(sinal)
    entrada = log.reconstituir(sinal["correlacao"])[0]
    assert entrada.detalhes["tipo"] == "(desconhecido)"
    assert "cp1_" not in json.dumps(entrada.detalhes)
