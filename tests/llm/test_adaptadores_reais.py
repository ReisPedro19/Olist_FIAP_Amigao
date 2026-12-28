"""Adaptadores reais com respostas gravadas (tarefa 23.1; Req 31.2, 31.3, 31.6, 32.1, 32.6, 33.2).

Sem rede: o transporte é trocado por ``TransporteGravado``. Cada provedor tem as suas respostas
gravadas em ``tests/fixtures/provedores_llm``, com sucesso, limite de saída, filtro, 401, 403,
429, 5xx, corpo malformado e campos ausentes. Os testes conferem o formato do pedido (URL,
cabeçalhos, corpo), a normalização da resposta e o mapeamento de cada erro para os motivos do
Gateway_LLM. A validação contra o provedor real fica para o piloto.
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date
from typing import Any

import pytest

from olist.composicao.llm import montar_adaptadores_llm, montar_gateway_llm
from olist.llm.adaptador import (
    PROVEDORES_SUPORTADOS,
    ErroProvedor,
    RespostaNormalizada,
)
from olist.llm.adaptadores.transporte import RespostaHTTP
from olist.llm.cofre import CofreAmbiente
from olist.llm.fallback import EVENTO_FALLBACK
from olist.llm.gateway import ConfigLLM, RequisicaoLLM
from tests.llm.apoio_provedores import (
    AUTENTICACAO,
    PROVEDORES_REAIS,
    REDE_LIBERADA,
    SEGREDO_FICTICIO,
    RelogioPasso,
    TransporteGravado,
    adaptador,
    cenarios,
    falha,
    gravacao,
    perfil_de,
    requisicao,
    resposta_http,
)


def _sem_rastro(erro: BaseException) -> None:
    """A exceção não leva outra junto: nada do corpo, da URL ou do cabeçalho viaja com ela."""
    assert erro.__cause__ is None
    assert erro.__context__ is None


# ---------------------------------------------------------------------------------------------
# Respostas gravadas: normalização e mapeamento de erros
# ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("provedor", "nome"), cenarios())
def test_resposta_gravada_vira_resposta_normalizada_ou_erro_do_gateway(
    provedor: str, nome: str
) -> None:
    cenario = gravacao(provedor)["cenarios"][nome]
    instancia, transporte = adaptador(provedor, [resposta_http(cenario["resposta"])])
    perfil = perfil_de(provedor)
    req = requisicao(provedor, esquema=bool(cenario.get("esquema")))
    esperado = cenario["esperado"]

    if "erro" in esperado:
        with pytest.raises(ErroProvedor) as capturado:
            instancia.chamar(perfil, req)
        assert capturado.value.motivo == esperado["erro"]
        assert capturado.value.duracao_ms > 0
        assert str(capturado.value) == f"Falha do provedor: {esperado['erro']}."
        _sem_rastro(capturado.value)
    else:
        resposta = instancia.chamar(perfil, req)
        assert resposta == RespostaNormalizada(
            texto=esperado["texto"],
            motivo_termino=esperado["motivo_termino"],
            tokens_entrada=esperado["tokens_entrada"],
            tokens_saida=esperado["tokens_saida"],
            perfil=perfil.id,
            latencia_ms=resposta.latencia_ms,
        )
    assert len(transporte.pedidos) == 1


def test_todo_provedor_tem_os_cenarios_obrigatorios_gravados() -> None:
    obrigatorios = {
        "sucesso",
        "limite_de_saida",
        "json_em_cerca",
        "sem_usage",
        "nao_autorizado_401",
        "proibido_403",
        "limite_taxa_429",
        "erro_interno_500",
        "indisponivel_503",
        "gateway_timeout_504",
        "corpo_nao_json",
        "json_truncado",
        "objeto_vazio",
    }
    for provedor in PROVEDORES_REAIS:
        gravado = gravacao(provedor)
        assert obrigatorios <= set(gravado["cenarios"]), provedor
        assert gravado["fonte"], provedor
        motivos = {c["esperado"].get("motivo_termino") for c in gravado["cenarios"].values()}
        if provedor != "ollama":  # o Ollama não tem filtro de conteúdo
            assert "filtro" in motivos, provedor


def test_fixtures_nao_trazem_autenticacao_chave_nem_token() -> None:
    proibidos = ("authorization", "bearer", "api-key", "x-api-key", "x-goog-api-key", "sk-")
    for provedor in PROVEDORES_REAIS:
        texto = json.dumps(gravacao(provedor)["cenarios"]).lower()
        texto += json.dumps(gravacao(provedor)["requisicao"]).lower()
        for proibido in proibidos:
            assert proibido not in texto, (provedor, proibido)


# ---------------------------------------------------------------------------------------------
# Formato do pedido
# ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("provedor", PROVEDORES_REAIS)
def test_pedido_segue_o_formato_documentado(provedor: str) -> None:
    gravado = gravacao(provedor)
    sucesso = gravado["cenarios"]["sucesso"]["resposta"]
    instancia, transporte = adaptador(provedor, [resposta_http(sucesso)])
    instancia.chamar(perfil_de(provedor), requisicao(provedor))

    (pedido,) = transporte.pedidos
    esperado = gravado["requisicao"]
    assert pedido.metodo == esperado["metodo"]
    assert pedido.url == esperado["url"]
    assert json.loads(pedido.corpo.decode("utf-8")) == esperado["corpo"]
    assert pedido.timeout_s == pytest.approx(1.5)
    autenticacao = AUTENTICACAO[provedor]
    cabecalhos = dict(pedido.cabecalhos)
    if autenticacao is not None:
        nome, prefixo = autenticacao
        assert cabecalhos.pop(nome) == f"{prefixo}{SEGREDO_FICTICIO}"
    assert cabecalhos == esperado["cabecalhos"]
    # A chave só viaja no cabeçalho de autenticação.
    assert SEGREDO_FICTICIO not in pedido.url
    assert SEGREDO_FICTICIO.encode() not in pedido.corpo
    assert SEGREDO_FICTICIO not in repr(pedido)


def test_pedido_sem_stream_porque_o_gateway_valida_a_resposta_inteira() -> None:
    instancia, transporte = adaptador(
        "ollama", [resposta_http(gravacao("ollama")["cenarios"]["sucesso"]["resposta"])]
    )
    instancia.chamar(perfil_de("ollama"), requisicao("ollama"))
    assert json.loads(transporte.pedidos[0].corpo)["stream"] is False
    for provedor in ("openai", "anthropic", "openai_compativel"):
        assert "stream" not in gravacao(provedor)["requisicao"]["corpo"]


def test_azure_nao_repete_o_sufixo_da_api_v1() -> None:
    sucesso = resposta_http(gravacao("azure_openai")["cenarios"]["sucesso"]["resposta"])
    instancia, transporte = adaptador("azure_openai", [sucesso])
    perfil = perfil_de(
        "azure_openai", endpoint="https://recurso-exemplo.openai.azure.com/openai/v1/"
    )
    instancia.chamar(perfil, requisicao("azure_openai"))
    assert transporte.pedidos[0].url == (
        "https://recurso-exemplo.openai.azure.com/openai/v1/chat/completions"
    )


def test_bedrock_usa_o_endpoint_do_perfil_quando_ha() -> None:
    sucesso = resposta_http(gravacao("bedrock")["cenarios"]["sucesso"]["resposta"])
    instancia, transporte = adaptador("bedrock", [sucesso])
    perfil = perfil_de("bedrock", endpoint="https://bedrock-runtime.us-east-1.amazonaws.com/")
    instancia.chamar(perfil, requisicao("bedrock"))
    assert transporte.pedidos[0].url.startswith(
        "https://bedrock-runtime.us-east-1.amazonaws.com/model/"
    )


@pytest.mark.parametrize(
    "regiao", ["regiao-a-definir", "sa-east-1.evil.com", "sa-east-1/x", "", "SA-EAST-1"]
)
def test_bedrock_recusa_regiao_que_mudaria_o_host(regiao: str) -> None:
    instancia, transporte = adaptador("bedrock", [])
    with pytest.raises(ErroProvedor) as capturado:
        instancia.chamar(perfil_de("bedrock", regiao_processamento=regiao), requisicao("bedrock"))
    assert capturado.value.motivo == "erro"
    assert transporte.pedidos == []


def test_gemini_codifica_o_modelo_no_caminho() -> None:
    sucesso = resposta_http(gravacao("gemini")["cenarios"]["sucesso"]["resposta"])
    instancia, transporte = adaptador("gemini", [sucesso])
    instancia.chamar(perfil_de("gemini", modelo="a/../b:c"), requisicao("gemini"))
    assert transporte.pedidos[0].url == (
        "https://generativelanguage.googleapis.com/v1beta/models/a%2F..%2Fb%3Ac:generateContent"
    )


def test_openai_compativel_manda_bearer_quando_o_perfil_tem_segredo() -> None:
    sucesso = resposta_http(gravacao("openai_compativel")["cenarios"]["sucesso"]["resposta"])
    instancia, transporte = adaptador(
        "openai_compativel", [sucesso], ambiente={"OLIST_LLM_CHAVE_LOCAL": SEGREDO_FICTICIO}
    )
    perfil = perfil_de("openai_compativel", segredo_ref="OLIST_LLM_CHAVE_LOCAL")
    instancia.chamar(perfil, requisicao("openai_compativel"))
    assert transporte.pedidos[0].cabecalhos["Authorization"] == f"Bearer {SEGREDO_FICTICIO}"


# ---------------------------------------------------------------------------------------------
# Falhas antes da resposta, segredo e perfil
# ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("provedor", PROVEDORES_REAIS)
@pytest.mark.parametrize(
    ("falha_transporte", "motivo"),
    [
        (falha("timeout"), "timeout"),
        (falha("conexao"), "erro"),
        (falha("url_recusada"), "erro"),
        (falha("corpo_excedido"), "erro"),
        (RuntimeError(f"bug com {SEGREDO_FICTICIO}"), "erro"),
    ],
)
def test_falha_de_transporte_vira_motivo_do_gateway(
    provedor: str, falha_transporte: BaseException, motivo: str
) -> None:
    instancia, _ = adaptador(provedor, [falha_transporte], relogio=RelogioPasso(passo_s=0.2))
    with pytest.raises(ErroProvedor) as capturado:
        instancia.chamar(perfil_de(provedor), requisicao(provedor))
    assert capturado.value.motivo == motivo
    assert capturado.value.duracao_ms == 200
    assert SEGREDO_FICTICIO not in repr(capturado.value)
    _sem_rastro(capturado.value)


@pytest.mark.parametrize("provedor", ["openai", "anthropic", "gemini", "azure_openai", "bedrock"])
def test_segredo_ausente_no_momento_da_chamada_nao_abre_conexao(provedor: str) -> None:
    instancia, transporte = adaptador(provedor, [], ambiente={})
    with pytest.raises(ErroProvedor) as capturado:
        instancia.chamar(perfil_de(provedor), requisicao(provedor))
    assert capturado.value.motivo == "erro"
    assert transporte.pedidos == []
    _sem_rastro(capturado.value)


@pytest.mark.parametrize("provedor", ["openai", "anthropic", "gemini", "azure_openai", "bedrock"])
def test_provedor_de_nuvem_sem_segredo_ref_nao_chama(provedor: str) -> None:
    instancia, transporte = adaptador(provedor, [])
    with pytest.raises(ErroProvedor):
        instancia.chamar(perfil_de(provedor, segredo_ref=None), requisicao(provedor))
    assert transporte.pedidos == []


@pytest.mark.parametrize("provedor", PROVEDORES_REAIS)
def test_perfil_sem_modelo_ou_de_outro_provedor_nao_chama(provedor: str) -> None:
    instancia, transporte = adaptador(provedor, [])
    outro = "simulado" if provedor != "simulado" else "openai"
    for perfil in (
        replace(perfil_de(provedor), modelo=None),
        replace(perfil_de(provedor), provedor=outro),
    ):
        with pytest.raises(ErroProvedor):
            instancia.chamar(perfil, requisicao(provedor))
    assert transporte.pedidos == []


@pytest.mark.parametrize("provedor", ["ollama", "openai_compativel", "azure_openai"])
def test_provedor_sem_endpoint_padrao_exige_endpoint(provedor: str) -> None:
    instancia, transporte = adaptador(provedor, [])
    with pytest.raises(ErroProvedor):
        instancia.chamar(perfil_de(provedor, endpoint=None), requisicao(provedor))
    assert transporte.pedidos == []


def test_latencia_vem_do_relogio_injetado() -> None:
    sucesso = resposta_http(gravacao("openai")["cenarios"]["sucesso"]["resposta"])
    instancia, _ = adaptador("openai", [sucesso], relogio=RelogioPasso(passo_s=0.321))
    assert instancia.chamar(perfil_de("openai"), requisicao("openai")).latencia_ms == 321


def test_cerca_so_sai_quando_ha_esquema_de_saida() -> None:
    cenario = gravacao("openai")["cenarios"]["json_em_cerca"]["resposta"]
    instancia, _ = adaptador("openai", [resposta_http(cenario)])
    resposta = instancia.chamar(perfil_de("openai"), requisicao("openai", esquema=False))
    assert resposta.texto.startswith("```json")


# ---------------------------------------------------------------------------------------------
# Raiz de composição e Gateway_LLM com os adaptadores reais
# ---------------------------------------------------------------------------------------------


def test_raiz_liga_um_adaptador_por_provedor_suportado() -> None:
    adaptadores = montar_adaptadores_llm(cofre=CofreAmbiente({}), transporte=TransporteGravado([]))
    assert set(adaptadores) == set(PROVEDORES_SUPORTADOS)


def _docs(*provedores: str) -> dict[str, dict[str, Any]]:
    return {gravacao(p)["perfil"]["id"]: gravacao(p)["perfil"] for p in provedores}


def _req() -> RequisicaoLLM:
    return RequisicaoLLM(
        "amigao", "explicador_amigao", "explicar", {"n": 1}, date(2018, 8, 31), correlacao="c-23"
    )


def test_gateway_passa_ao_fallback_quando_o_provedor_real_limita_a_taxa() -> None:
    limite = gravacao("openai")["cenarios"]["limite_taxa_429"]["resposta"]
    sucesso = gravacao("anthropic")["cenarios"]["sucesso"]["resposta"]
    transporte = TransporteGravado(
        [resposta_http(limite), resposta_http(limite), resposta_http(sucesso)]
    )
    cofre = CofreAmbiente(
        {
            "OLIST_LLM_CHAVE_TESTE_OPENAI": SEGREDO_FICTICIO,
            "OLIST_LLM_CHAVE_TESTE_ANTHROPIC": SEGREDO_FICTICIO,
        }
    )
    gateway = montar_gateway_llm(**REDE_LIBERADA, cofre=cofre, transporte=transporte)
    config = ConfigLLM.de_valores(
        {"llm": {"perfil": "openai-teste", "fallback": ["anthropic-teste"], "retentativas": 1,
                 "timeout_ms": 1500, "timeout_total_ms": 60000}},
        _docs("openai", "anthropic"),
    )  # fmt: skip
    resposta = gateway.completar(_req(), config)
    assert not resposta.degradado
    assert resposta.perfil_usado == "anthropic-teste"
    assert resposta.fallback is True
    assert resposta.texto == "O preço sugerido segue o mercado."
    assert [p.url.split("/")[2] for p in transporte.pedidos] == [
        "api.openai.com",
        "api.openai.com",
        "api.anthropic.com",
    ]
    (fallback,) = [e for e in resposta.eventos if e.evento == EVENTO_FALLBACK]
    assert fallback.detalhes == {
        "origem": "openai-teste",
        "destino": "anthropic-teste",
        "motivo": "limite_taxa",
    }


def test_gateway_nao_chama_perfil_real_sem_segredo_e_segue_para_o_simulado() -> None:
    transporte = TransporteGravado([])
    gateway = montar_gateway_llm(**REDE_LIBERADA, cofre=CofreAmbiente({}), transporte=transporte)
    docs = {**_docs("openai"), "simulado-padrao": {"id": "simulado-padrao", "provedor": "simulado",
                                                   "local": True}}  # fmt: skip
    config = ConfigLLM.de_valores(
        {"llm": {"perfil": "openai-teste", "fallback": ["simulado-padrao"]}}, docs
    )
    resposta = gateway.completar(_req(), config)
    assert resposta.perfil_usado == "simulado-padrao"
    assert transporte.pedidos == []
    (fallback,) = [e for e in resposta.eventos if e.evento == EVENTO_FALLBACK]
    assert fallback.detalhes["motivo"] == "perfil_indisponivel"


def test_gateway_descarta_saida_filtrada_sem_retentativa() -> None:
    filtro = gravacao("gemini")["cenarios"]["seguranca"]["resposta"]
    sucesso = gravacao("bedrock")["cenarios"]["sucesso"]["resposta"]
    transporte = TransporteGravado([resposta_http(filtro), resposta_http(sucesso)])
    cofre = CofreAmbiente(
        {
            "OLIST_LLM_CHAVE_TESTE_GEMINI": SEGREDO_FICTICIO,
            "OLIST_LLM_CHAVE_TESTE_BEDROCK": SEGREDO_FICTICIO,
        }
    )
    gateway = montar_gateway_llm(**REDE_LIBERADA, cofre=cofre, transporte=transporte)
    config = ConfigLLM.de_valores(
        {"llm": {"perfil": "gemini-teste", "fallback": ["bedrock-teste"], "retentativas": 2,
                 "timeout_total_ms": 60000}},
        _docs("gemini", "bedrock"),
    )  # fmt: skip
    resposta = gateway.completar(_req(), config)
    assert resposta.perfil_usado == "bedrock-teste"
    assert len(transporte.pedidos) == 2


def test_resposta_http_gravada_nao_mostra_o_corpo_no_repr() -> None:
    assert "segredo" not in repr(RespostaHTTP(200, b"segredo"))
