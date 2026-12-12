"""Fluxos ``dado_sensivel`` só com Perfis_Locais e limite ``max_contexto_tokens`` (tarefa 8.7).

Req 35.1, 35.5, 35.6, 2.3 e 11.12. Todos os adaptadores são falsos: nenhum teste abre rede.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st

from olist.llm.adaptador import PerfilLLM, RequisicaoAdaptador, RespostaNormalizada
from olist.llm.cofre import CofreAmbiente
from olist.llm.fallback import (
    EVENTO_DEGRADACAO,
    MOTIVO_CONTEXTO_EXCEDIDO,
    MOTIVO_INDISPONIVEL,
    MOTIVO_SEM_PERFIL_LOCAL,
    ExecutorCadeia,
)
from olist.llm.gateway import (
    CLASSIFICACAO_SENSIVEL,
    ConfigLLM,
    GatewayLLM,
    RequisicaoLLM,
    estimar_tokens,
)
from tests.relogio import DATA_REFERENCIA_PADRAO

RAIZ = Path(__file__).resolve().parents[2]
PADRAO = "Os números foram calculados. Este resumo é um texto padrão, sem IA."

PERFIS: dict[str, dict[str, Any]] = {
    "simulado-padrao": {"id": "simulado-padrao", "provedor": "simulado", "local": True},
    "ollama-local": {"id": "ollama-local", "provedor": "ollama", "local": True},
    "openai-gpt": {
        "id": "openai-gpt",
        "provedor": "openai",
        "local": False,
        "segredo_ref": "OPENAI_API_KEY",
    },
}


class Falso:
    """Adaptador que responde "ok" e guarda as chamadas."""

    def __init__(self, texto: str = "Tudo certo.") -> None:
        self.texto = texto
        self.chamadas: list[tuple[PerfilLLM, RequisicaoAdaptador]] = []

    def chamar(self, perfil: PerfilLLM, req: RequisicaoAdaptador) -> RespostaNormalizada:
        self.chamadas.append((perfil, req))
        return RespostaNormalizada(self.texto, "stop", 3, 2, perfil.id, 10)


class Registro:
    def __init__(self) -> None:
        self.eventos: list[Any] = []

    def anexar(self, evento: Any) -> None:
        self.eventos.append(evento)


def _gateway(
    *, registro: Registro | None = None, ambiente: dict[str, str] | None = None
) -> tuple[GatewayLLM, dict[str, Falso]]:
    adaptadores = {"simulado": Falso(), "ollama": Falso(), "openai": Falso()}
    gateway = GatewayLLM(
        adaptadores,
        cofre=CofreAmbiente(ambiente if ambiente is not None else {"OPENAI_API_KEY": "valor"}),
        executor=ExecutorCadeia(registro),
    )
    return gateway, adaptadores


def _config(
    perfil: str = "simulado-padrao",
    fallback: list[str] | None = None,
    *,
    classificacao: str = "normal",
    limite: int | None = None,
    perfis: dict[str, dict[str, Any]] | None = None,
) -> ConfigLLM:
    valores: dict[str, Any] = {
        "llm": {
            "perfil": perfil,
            "fallback": fallback or [],
            "classificacao_dado": classificacao,
        },
    }
    if limite is not None:
        valores["max_contexto_tokens"] = limite
    return ConfigLLM.de_valores(valores, perfis or PERFIS)


def _req(contexto: dict[str, Any] | None = None) -> RequisicaoLLM:
    return RequisicaoLLM(
        "reviews_alertas",
        "classificador",
        "classificar",
        contexto if contexto is not None else {"n": 1},
        DATA_REFERENCIA_PADRAO,
    )


# ---------------------------------------------------------------------------------------------
# dado_sensivel: só Perfis_Locais (Req 35.5, 35.6, 11.12)
# ---------------------------------------------------------------------------------------------


def test_sensivel_com_perfil_ativo_externo_nunca_chama_o_provedor_externo() -> None:
    gateway, adaptadores = _gateway()
    config = _config("openai-gpt", ["ollama-local"], classificacao=CLASSIFICACAO_SENSIVEL)
    resposta = gateway.completar(_req(), config)
    assert adaptadores["openai"].chamadas == []
    assert resposta.perfil_usado == "ollama-local" and not resposta.degradado


def test_sensivel_ignora_perfil_externo_no_meio_da_cadeia_e_usa_o_local() -> None:
    gateway, adaptadores = _gateway()
    config = _config(
        "simulado-padrao", ["openai-gpt", "ollama-local"], classificacao=CLASSIFICACAO_SENSIVEL
    )
    resposta = gateway.completar(_req(), config)
    assert resposta.perfil_usado == "simulado-padrao"
    assert adaptadores["openai"].chamadas == []


def test_sensivel_com_perfil_local_falhando_nao_cai_no_externo() -> None:
    class Quebrado:
        def chamar(self, perfil: PerfilLLM, req: RequisicaoAdaptador) -> RespostaNormalizada:
            raise RuntimeError("falha")

    adaptadores = {"simulado": Quebrado(), "openai": Falso()}
    gateway = GatewayLLM(adaptadores, cofre=CofreAmbiente({"OPENAI_API_KEY": "v"}))
    config = _config("simulado-padrao", ["openai-gpt"], classificacao=CLASSIFICACAO_SENSIVEL)
    resposta = gateway.completar(_req(), config)
    assert resposta.degradado and resposta.texto == PADRAO
    assert adaptadores["openai"].chamadas == []


def test_sensivel_sem_perfil_local_degrada_sem_chamar_ninguem_e_registra() -> None:
    registro = Registro()
    gateway, adaptadores = _gateway(registro=registro)
    config = _config("openai-gpt", [], classificacao=CLASSIFICACAO_SENSIVEL)
    resposta = gateway.completar(_req(), config)
    assert resposta.degradado and resposta.texto == PADRAO
    assert resposta.texto_padrao and resposta.motivo_degradacao == MOTIVO_SEM_PERFIL_LOCAL
    assert resposta.perfil_usado is None and resposta.resposta is None
    assert all(a.chamadas == [] for a in adaptadores.values())
    (evento,) = registro.eventos
    assert evento.evento == EVENTO_DEGRADACAO
    assert evento.agente == "reviews_alertas" and evento.subagente == "classificador"
    assert evento.detalhes["motivo"] == MOTIVO_SEM_PERFIL_LOCAL
    assert evento.detalhes["destino"] == "texto_padrao"


def test_sensivel_com_adaptador_local_ausente_degrada_por_perfil_indisponivel() -> None:
    gateway = GatewayLLM({"openai": Falso()}, cofre=CofreAmbiente({"OPENAI_API_KEY": "v"}))
    config = _config("ollama-local", ["openai-gpt"], classificacao=CLASSIFICACAO_SENSIVEL)
    resposta = gateway.completar(_req(), config)
    assert resposta.degradado and resposta.motivo_degradacao == MOTIVO_INDISPONIVEL


def test_fluxo_normal_continua_com_a_cadeia_inteira_e_chega_ao_externo() -> None:
    class Falha:
        def chamar(self, perfil: PerfilLLM, req: RequisicaoAdaptador) -> RespostaNormalizada:
            raise RuntimeError("falha")

    externo = Falso()
    gateway = GatewayLLM(
        {"simulado": Falha(), "openai": externo}, cofre=CofreAmbiente({"OPENAI_API_KEY": "v"})
    )
    resposta = gateway.completar(_req(), _config("simulado-padrao", ["openai-gpt"]))
    assert resposta.perfil_usado == "openai-gpt" and resposta.fallback
    assert len(externo.chamadas) == 1


@pytest.mark.parametrize("provedor", ["simulado", "ollama"])
def test_perfis_locais_atendem_o_fluxo_sensivel(provedor: str) -> None:
    gateway, adaptadores = _gateway()
    perfil = "simulado-padrao" if provedor == "simulado" else "ollama-local"
    resposta = gateway.completar(_req(), _config(perfil, classificacao=CLASSIFICACAO_SENSIVEL))
    assert resposta.perfil_usado == perfil
    assert len(adaptadores[provedor].chamadas) == 1


@settings(max_examples=100, deadline=None)
@given(
    ativo=st.sampled_from(sorted(PERFIS)),
    fallback=st.lists(st.sampled_from(sorted(PERFIS)), max_size=4),
)
def test_sensivel_nunca_chama_provedor_nao_local_para_qualquer_cadeia(
    ativo: str, fallback: list[str]
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 41: fluxo dado_sensivel só usa locais."""
    gateway, adaptadores = _gateway()
    gateway.completar(_req(), _config(ativo, fallback, classificacao=CLASSIFICACAO_SENSIVEL))
    assert adaptadores["openai"].chamadas == []


# ---------------------------------------------------------------------------------------------
# Configuração
# ---------------------------------------------------------------------------------------------


def test_classificacao_desconhecida_e_recusada() -> None:
    with pytest.raises(ValueError, match="classificacao_dado"):
        _config(classificacao="sensivel")


def test_de_valores_le_classificacao_fallback_e_limite() -> None:
    config = _config("openai-gpt", ["ollama-local"], classificacao="dado_sensivel", limite=1500)
    assert config.dado_sensivel and config.fallback == ("ollama-local",)
    assert config.max_contexto_tokens == 1500
    assert not _config().dado_sensivel and _config().max_contexto_tokens is None


def test_limite_de_contexto_nao_positivo_e_recusado() -> None:
    with pytest.raises(ValueError, match="max_contexto_tokens"):
        _config(limite=0)


def test_reviews_s3_e_s6_sao_dado_sensivel_por_padrao_na_configuracao_do_repositorio() -> None:
    """Req 11.12: o YAML do agente classifica o fluxo e o global traz o limite de contexto."""
    agente = yaml.safe_load((RAIZ / "config/agentes/reviews_alertas.yaml").read_text("utf-8"))
    global_ = yaml.safe_load((RAIZ / "config/global.yaml").read_text("utf-8"))
    assert agente["llm"]["classificacao_dado"] == CLASSIFICACAO_SENSIVEL
    for sub in ("classificador", "redator_review"):
        assert agente["subagentes"][sub].get("llm", {}).get("classificacao_dado") is None
    valores = {
        **global_,
        "llm": {**global_["llm"], **agente["llm"], "fallback": ["ollama-local"]},
    }
    config = ConfigLLM.de_valores(valores, PERFIS)
    assert config.dado_sensivel and config.max_contexto_tokens == 1500
    assert not ConfigLLM.de_valores(global_, PERFIS).dado_sensivel


# ---------------------------------------------------------------------------------------------
# max_contexto_tokens (Req 35.1)
# ---------------------------------------------------------------------------------------------


def test_contexto_acima_do_limite_degrada_sem_chamar_provedor() -> None:
    registro = Registro()
    gateway, adaptadores = _gateway(registro=registro)
    contexto = {"texto": "a" * 4000}
    resposta = gateway.completar(_req(contexto), _config(limite=500))
    assert resposta.degradado and resposta.motivo_degradacao == MOTIVO_CONTEXTO_EXCEDIDO
    assert resposta.texto == PADRAO
    assert all(a.chamadas == [] for a in adaptadores.values())
    assert registro.eventos[0].detalhes["motivo"] == MOTIVO_CONTEXTO_EXCEDIDO


def test_contexto_exatamente_no_limite_passa_e_um_token_a_mais_degrada() -> None:
    gateway, adaptadores = _gateway()
    from olist.llm.gateway import entrada_canonica

    req = _req({"x": "a" * 100})
    tokens = estimar_tokens(entrada_canonica(req))
    assert not gateway.completar(req, _config(limite=tokens)).degradado
    assert gateway.completar(req, _config(limite=tokens - 1)).degradado
    assert len(adaptadores["simulado"].chamadas) == 1


def test_sem_limite_configurado_contexto_grande_passa() -> None:
    gateway, _ = _gateway()
    assert not gateway.completar(_req({"x": "a" * 100_000}), _config()).degradado


def test_contexto_enviado_ao_adaptador_nao_e_cortado() -> None:
    gateway, adaptadores = _gateway()
    contexto = {"preco": 89.9, "itens": list(range(20))}
    gateway.completar(_req(contexto), _config(limite=1500))
    enviado = adaptadores["simulado"].chamadas[0][1]
    assert dict(enviado.contexto) == contexto


@settings(max_examples=100, deadline=None)
@given(tamanho=st.integers(0, 3000), limite=st.integers(1, 800))
def test_degrada_se_e_somente_se_a_estimativa_passa_do_limite(tamanho: int, limite: int) -> None:
    from olist.llm.gateway import entrada_canonica

    gateway, adaptadores = _gateway()
    req = _req({"t": "a" * tamanho})
    esperado = estimar_tokens(entrada_canonica(req)) > limite
    resposta = gateway.completar(req, _config(limite=limite))
    assert resposta.degradado is esperado
    assert bool(adaptadores["simulado"].chamadas) is (not esperado)


def test_estimativa_de_tokens_e_um_a_cada_quatro_caracteres_arredondado_para_cima() -> None:
    assert [estimar_tokens(t) for t in ("", "a", "abcd", "abcde")] == [0, 1, 1, 2]
