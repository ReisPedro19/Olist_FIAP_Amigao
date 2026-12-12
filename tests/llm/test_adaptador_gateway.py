"""Interface do Adaptador_LLM e restrição às tarefas de linguagem (Req 31.1, 31.6, 2.2)."""

from __future__ import annotations

import pytest

from olist.llm.adaptador import (
    TAREFAS_PERMITIDAS,
    AdaptadorLLM,
    ErroTimeout,
    PerfilLLM,
    RequisicaoAdaptador,
    RespostaNormalizada,
    TarefaNaoPermitida,
    validar_tarefa,
)
from olist.llm.gateway import ConfigLLM, GatewayLLM, PerfilNaoConfigurado, RequisicaoLLM
from tests.relogio import DATA_REFERENCIA_PADRAO

PERFIL = {"id": "simulado-padrao", "provedor": "simulado", "local": True}


class AdaptadorFalso:
    def __init__(self) -> None:
        self.chamadas: list[tuple[PerfilLLM, RequisicaoAdaptador]] = []

    def chamar(self, perfil: PerfilLLM, req: RequisicaoAdaptador) -> RespostaNormalizada:
        self.chamadas.append((perfil, req))
        return RespostaNormalizada("ok", "stop", 3, 1, perfil.id, 10)


def _req(tarefa: str) -> RequisicaoLLM:
    return RequisicaoLLM("amigao", "explicador_amigao", tarefa, {"n": 1}, DATA_REFERENCIA_PADRAO)


def _config(perfil: str = "simulado-padrao") -> ConfigLLM:
    valores = {"llm": {"perfil": perfil, "timeout_ms": 900}}
    return ConfigLLM.de_valores(valores, {"simulado-padrao": PERFIL})


@pytest.mark.parametrize("tarefa", TAREFAS_PERMITIDAS)
def test_as_quatro_tarefas_de_linguagem_passam(tarefa: str) -> None:
    assert validar_tarefa(tarefa) == tarefa


@pytest.mark.parametrize(
    "tarefa", ["calcular_preco", "executar", "", "RESUMIR", "resumir ", None, 3]
)
def test_outra_tarefa_e_rejeitada_com_codigo_llm_nao_permitido(tarefa: object) -> None:
    with pytest.raises(TarefaNaoPermitida) as erro:
        validar_tarefa(tarefa)
    assert erro.value.codigo == "LLM_NAO_PERMITIDO"


def test_gateway_rejeita_tarefa_fora_da_lista_sem_chamar_o_adaptador() -> None:
    adaptador = AdaptadorFalso()
    gateway = GatewayLLM({"simulado": adaptador})
    with pytest.raises(TarefaNaoPermitida):
        gateway.completar(_req("calcular_preco"), _config())
    assert adaptador.chamadas == []


def test_gateway_usa_o_perfil_da_configuracao_e_devolve_resposta_normalizada() -> None:
    adaptador = AdaptadorFalso()
    resposta = GatewayLLM({"simulado": adaptador}).completar(_req("explicar"), _config())
    assert resposta.perfil_usado == "simulado-padrao"
    assert resposta.resposta.motivo_termino == "stop"
    perfil, chamada = adaptador.chamadas[0]
    assert perfil.provedor == "simulado" and chamada.timeout_ms == 900


def test_perfil_inexistente_na_configuracao_e_erro_explicito() -> None:
    with pytest.raises(PerfilNaoConfigurado):
        GatewayLLM({"simulado": AdaptadorFalso()}).completar(_req("explicar"), _config("outro"))


def test_adaptador_falso_atende_o_protocolo() -> None:
    assert isinstance(AdaptadorFalso(), AdaptadorLLM)


def test_resposta_normalizada_recusa_motivo_e_contagens_invalidos() -> None:
    with pytest.raises(ValueError):
        RespostaNormalizada("x", "outro", 1, 1, "p", 1)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        RespostaNormalizada("x", "stop", -1, 1, "p", 1)


def test_erro_de_provedor_traz_motivo_e_duracao() -> None:
    erro = ErroTimeout(duracao_ms=1500)
    assert (erro.motivo, erro.duracao_ms) == ("timeout", 1500)
