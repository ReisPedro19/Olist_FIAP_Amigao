"""Adaptador EventoLLM para EntradaLog (tarefa 8.8; Req 34.1, 2.7, 32.4)."""

from __future__ import annotations

from datetime import UTC, datetime

from olist.llm.fallback import EventoLLM
from olist.llm.registro_log import (
    CORRELACAO_AUSENTE,
    RegistroLogEstruturado,
    SequenciaIds,
    entrada_log_de_evento,
)
from olist.observabilidade.log_estruturado import (
    VALOR_OMITIDO,
    FiltroLog,
    LogEstruturado,
    RepositorioLogEmMemoria,
)
from tests.relogio import RelogioInjetado

CHAVE = "sk-" + "a1B2c3D4e5F6g7H8i9J0k1L2"


def _registro(
    relogio: RelogioInjetado,
) -> tuple[RegistroLogEstruturado, RepositorioLogEmMemoria]:
    repo = RepositorioLogEmMemoria()
    registro = RegistroLogEstruturado(
        repo, relogio=lambda: relogio.agora().replace(tzinfo=UTC), proximo_id=SequenciaIds()
    )
    return registro, repo


def test_converte_os_campos_do_evento_na_entrada_de_log() -> None:
    evento = EventoLLM(
        "llm_chamada",
        "amigao",
        "explicador_amigao",
        "c-1",
        {"perfil": "p1", "tokens_entrada": 10, "tokens_saida": 4},
        modelo="modelo-x",
        prompt_ref={"id": "instrucao_sistema", "versao": 1},
    )
    ts = datetime(2018, 8, 29, 12, 0, tzinfo=UTC)
    e = entrada_log_de_evento(evento, id_entrada=5, ts=ts)
    assert (e.id, e.ts, e.correlacao, e.evento) == (5, ts, "c-1", "llm_chamada")
    assert (e.agente, e.subagente, e.modelo) == ("amigao", "explicador_amigao", "modelo-x")
    assert e.prompt == {"id": "instrucao_sistema", "versao": 1}
    assert e.detalhes == {"perfil": "p1", "tokens_entrada": 10, "tokens_saida": 4}
    assert e.resposta is None and e.entrada_hash is None


def test_hora_sem_fuso_vira_utc_e_correlacao_ausente_tem_valor_fixo() -> None:
    e = entrada_log_de_evento(EventoLLM("x"), id_entrada=1, ts=datetime(2018, 8, 29, 12, 0))
    assert e.ts.tzinfo is UTC and e.correlacao == CORRELACAO_AUSENTE
    assert e.prompt is None and e.modelo is None


def test_segredos_no_evento_nao_chegam_ao_log_e_o_evento_nao_muda() -> None:
    detalhes = {"api_key": CHAVE, "nota": f"erro com {CHAVE}", "segredo_ref": "OPENAI_API_KEY"}
    evento = EventoLLM("llm_fallback", detalhes=detalhes, prompt_ref={"token": CHAVE})
    e = entrada_log_de_evento(evento, id_entrada=1, ts=datetime(2018, 8, 29, tzinfo=UTC))
    assert e.detalhes["api_key"] == VALOR_OMITIDO
    assert CHAVE not in str(e.detalhes) and CHAVE not in str(e.prompt)
    assert e.detalhes["segredo_ref"] == "OPENAI_API_KEY"
    assert detalhes["api_key"] == CHAVE


def test_anexar_usa_relogio_e_sequencia_injetados_e_o_log_consulta_por_evento() -> None:
    relogio = RelogioInjetado()
    registro, repo = _registro(relogio)
    registro.anexar(EventoLLM("llm_chamada", "amigao", correlacao="c-1"))
    relogio.avancar(seconds=3)
    registro.anexar(EventoLLM("llm_fallback", "amigao", correlacao="c-1"))
    registro.anexar(EventoLLM("llm_chamada", "reviews_alertas", correlacao="c-2"))
    entradas = repo.consultar()
    assert [e.id for e in entradas] == [1, 2, 3]
    assert entradas[0].ts.year == 2018
    assert (entradas[1].ts - entradas[0].ts).total_seconds() == 3
    log = LogEstruturado(repo)
    assert [e.evento for e in log.reconstituir("c-1")] == ["llm_chamada", "llm_fallback"]
    assert len(log.consultar(FiltroLog(evento="llm_chamada"))) == 2
    assert len(log.consultar(FiltroLog(agente="reviews_alertas"))) == 1


def test_sequencia_de_ids_comeca_onde_mandam() -> None:
    proximo = SequenciaIds(10)
    assert [proximo(), proximo(), proximo()] == [10, 11, 12]
