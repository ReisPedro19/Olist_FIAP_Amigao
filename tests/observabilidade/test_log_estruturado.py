"""Log_Estruturado (tarefa 9.4; Req 22.1, 22.8, 30.8, 32.4)."""

from __future__ import annotations

from datetime import UTC, date

import pytest

from olist.observabilidade.log_estruturado import (
    VALOR_OMITIDO,
    EntradaLog,
    FiltroLog,
    LogEstruturado,
    RepositorioLogEmMemoria,
    hash_entrada,
    omitir_segredos,
)
from tests.relogio import RelogioInjetado

CHAVE = "sk-" + "a1B2c3D4e5F6g7H8i9J0k1L2"
PSEUDO = "cp1_" + "9f2c4b7a1d3e5f60a8b9c0d1e2f30415"


@pytest.fixture
def relogio() -> RelogioInjetado:
    return RelogioInjetado()


@pytest.fixture
def log(relogio: RelogioInjetado) -> LogEstruturado:
    return LogEstruturado(
        RepositorioLogEmMemoria(), relogio=lambda: relogio.agora().replace(tzinfo=UTC)
    )


def test_registra_os_campos_do_criterio_22_1_com_versao_e_hora(log: LogEstruturado) -> None:
    e = log.registrar(
        correlacao="c-1",
        evento="decisao",
        agente="amigao",
        subagente="regras_confianca",
        versao_config=12,
        entrada={"preco": 10},
        prompt="p",
        resposta="r",
        modelo="simulado",
        decisao_humana={"tipo": "aprovar"},
        acao={"tipo": "aprovar"},
        resultado={"ok": True},
    )
    assert (e.versao_config, e.modelo, e.ts.year, e.id) == (12, "simulado", 2018, 1)
    assert e.entrada_hash == hash_entrada({"preco": 10})
    assert e.decisao_humana == {"tipo": "aprovar"}


def test_reconstitui_so_a_correlacao_na_ordem_de_gravacao(log: LogEstruturado) -> None:
    for corr, ev in [("c-1", "a"), ("c-2", "x"), ("c-1", "b"), ("c-1", "c")]:
        log.registrar(correlacao=corr, evento=ev)
    assert [e.evento for e in log.reconstituir("c-1")] == ["a", "b", "c"]
    assert log.reconstituir("inexistente") == []


def test_filtra_por_agente_evento_e_periodo(log: LogEstruturado, relogio: RelogioInjetado) -> None:
    log.registrar(correlacao="c", evento="e1", agente="amigao")
    relogio.avancar(days=1)
    log.registrar(correlacao="c", evento="e2", agente="mercado")
    assert [e.evento for e in log.consultar(FiltroLog(agente="mercado"))] == ["e2"]
    assert [e.evento for e in log.consultar(FiltroLog(evento="e1"))] == ["e1"]
    assert [e.evento for e in log.consultar(FiltroLog(desde=date(2018, 8, 30)))] == ["e2"]
    assert [e.evento for e in log.consultar(FiltroLog(ate=date(2018, 8, 29)))] == ["e1"]


def test_omite_segredos_por_padrao_de_chave_e_por_nome_do_campo(log: LogEstruturado) -> None:
    e = log.registrar(
        correlacao="c",
        evento="config",
        prompt=f"use a chave {CHAVE} agora",
        acao={"api_key": "valor-qualquer", "segredo_ref": "OPENAI_API_KEY", "tokens_entrada": 7},
        resultado=[{"Authorization": "Bearer abcdefghijklmnop12345"}],
        detalhes={"anterior": {"senha": "x"}, "usa_token": True},
    )
    texto = repr(log.reconstituir("c"))
    assert CHAVE not in texto and "valor-qualquer" not in texto and "abcdefghijklmnop" not in texto
    assert e.acao == {
        "api_key": VALOR_OMITIDO,
        "segredo_ref": "OPENAI_API_KEY",
        "tokens_entrada": 7,
    }
    assert e.detalhes["anterior"] == {"senha": VALOR_OMITIDO}
    assert e.detalhes["usa_token"] is True


def test_cliente_pseudo_continua_legivel() -> None:
    assert omitir_segredos({"c": PSEUDO, "t": f"cliente {PSEUDO} ok"}) == {
        "c": PSEUDO,
        "t": f"cliente {PSEUDO} ok",
    }


def test_hash_da_entrada_ignora_o_valor_de_segredo() -> None:
    assert hash_entrada({"token": "a"}) == hash_entrada({"token": "b"})
    assert hash_entrada({"preco": 1}) != hash_entrada({"preco": 2})


def test_repositorio_expoe_so_anexar_e_consultar_e_devolve_copias() -> None:
    repo = RepositorioLogEmMemoria()
    publicos = {n for n in dir(repo) if not n.startswith("_")}
    assert publicos == {"anexar", "consultar"}
    LogEstruturado(repo).registrar(correlacao="c", evento="e", detalhes={"a": [1]})
    copia = repo.consultar()[0]
    assert isinstance(copia, EntradaLog)
    copia.detalhes["a"].append(2)
    assert repo.consultar()[0].detalhes == {"a": [1]}


def test_omitir_segredos_sem_padroes_em_texto_mantem_identificador_de_32_hex() -> None:
    """O ``order_id`` do Olist tem 32 hexadecimais, o mesmo formato de uma chave de API.

    O Card do SSE já foi validado no esquema e na checagem de PII, então não passa pela busca
    por padrão em texto. A omissão por nome de chave continua valendo.
    """
    order_id = "e481f51cbdc54678b7cc49136f2d6af7"
    documento = {"order_id": order_id, "detalhes": [{"token": "abc", "api_key": "xyz"}]}

    com_padroes = omitir_segredos(documento)
    assert com_padroes["order_id"] == "[omitido]"

    sem_padroes = omitir_segredos(documento, padroes_em_texto=False)
    assert sem_padroes["order_id"] == order_id
    assert sem_padroes["detalhes"] == [{"token": "[omitido]", "api_key": "[omitido]"}]
    assert documento["order_id"] == order_id  # o original não muda


def test_chaves_isentas_do_resultado_valem_so_para_o_resultado(log: LogEstruturado) -> None:
    """Tarefa 18.8 (revisão do #378, B6): ``chaves_isentas_resultado`` poupa o identificador já
    validado em ``resultado``. Sem ele, e em qualquer outro campo, a omissão continua."""
    seller = "3442f8959a84dea7ee197c632cb2df15"
    entrada = log.registrar(
        correlacao="c-1",
        evento="mercado_s3_ranking",
        resultado={"itens": [{"seller_id": seller, "nota": seller}]},
        acao={"seller_id": seller},
        chaves_isentas_resultado=frozenset({"seller_id"}),
    )
    assert entrada.resultado == {"itens": [{"seller_id": seller, "nota": VALOR_OMITIDO}]}
    assert entrada.acao == {"seller_id": VALOR_OMITIDO}
    padrao = log.registrar(correlacao="c-2", evento="x", resultado={"seller_id": seller})
    assert padrao.resultado == {"seller_id": VALOR_OMITIDO}
