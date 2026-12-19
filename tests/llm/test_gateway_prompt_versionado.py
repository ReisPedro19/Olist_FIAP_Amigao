"""Prompt versionado na requisição ao Gateway (tarefa 13.1; Req 34.1, 36.2, 47.2)."""

from __future__ import annotations

import pytest

from olist.llm.adaptador import PerfilLLM, RequisicaoAdaptador, RespostaNormalizada
from olist.llm.delimitacao import INSTRUCAO_ID, INSTRUCAO_SISTEMA, INSTRUCAO_VERSAO, montar_prompt
from olist.llm.fallback import EventoLLM
from olist.llm.gateway import EVENTO_CHAMADA, ConfigLLM, GatewayLLM, RequisicaoLLM
from tests.relogio import DATA_REFERENCIA_PADRAO

PERFIL = {"id": "simulado-padrao", "provedor": "simulado", "local": True}


class Falso:
    def __init__(self) -> None:
        self.requisicoes: list[RequisicaoAdaptador] = []

    def chamar(self, perfil: PerfilLLM, req: RequisicaoAdaptador) -> RespostaNormalizada:
        self.requisicoes.append(req)
        return RespostaNormalizada("ok", "stop", 3, 1, perfil.id, 10)


def _config() -> ConfigLLM:
    return ConfigLLM.de_valores({"llm": {"perfil": "simulado-padrao"}}, {"simulado-padrao": PERFIL})


def _chamar(**campos: object) -> tuple[Falso, tuple[EventoLLM, ...]]:
    falso = Falso()
    req = RequisicaoLLM("amigao", "s", "explicar", {"n": 1}, DATA_REFERENCIA_PADRAO, **campos)  # type: ignore[arg-type]
    resposta = GatewayLLM({"simulado": falso}).completar(req, _config())
    return falso, resposta.eventos


def test_sem_prompt_do_subagente_vale_a_instrucao_de_sistema() -> None:
    falso, eventos = _chamar()
    (req,) = falso.requisicoes
    assert req.prompt_sistema == INSTRUCAO_SISTEMA
    assert (req.prompt_id, req.prompt_versao) == (INSTRUCAO_ID, INSTRUCAO_VERSAO)
    chamada = next(e for e in eventos if e.evento == EVENTO_CHAMADA)
    assert chamada.prompt_ref == {"id": INSTRUCAO_ID, "versao": INSTRUCAO_VERSAO}


def test_prompt_do_subagente_segue_a_instrucao_fixa_e_vai_ao_log() -> None:
    falso, eventos = _chamar(prompt_id="explicador_amigao", prompt_versao=1, instrucoes="Regra X.")
    (req,) = falso.requisicoes
    assert req.prompt_sistema == f"{INSTRUCAO_SISTEMA}\n\nRegra X."
    assert (req.prompt_id, req.prompt_versao) == ("explicador_amigao", 1)
    chamada = next(e for e in eventos if e.evento == EVENTO_CHAMADA)
    assert chamada.prompt_ref == {"id": "explicador_amigao", "versao": 1}
    assert "Regra X." not in str(chamada.detalhes)


def test_montar_prompt_sem_instrucoes_mantem_o_sistema_fixo() -> None:
    sistema, _ = montar_prompt(
        tarefa="explicar", contexto={}, textos_terceiros={}, identificador="a"
    )
    assert sistema == INSTRUCAO_SISTEMA


@pytest.mark.parametrize(
    "campos",
    [{"prompt_id": "x"}, {"prompt_versao": 1}, {"instrucoes": "texto"}],
)
def test_prompt_incompleto_e_recusado(campos: dict[str, object]) -> None:
    with pytest.raises(ValueError, match=r"prompt_id|instrucoes"):
        RequisicaoLLM("a", "s", "explicar", {}, DATA_REFERENCIA_PADRAO, **campos)  # type: ignore[arg-type]
