"""Teste de conexão de Perfil_LLM (tarefa 23.2; Req 34.5, 34.6, 32.1, 32.4, 32.6, 36.1).

Exemplos com as respostas gravadas da tarefa 23.1 (``tests/fixtures/provedores_llm``) e um
transporte falso: nada sai da máquina e nenhuma credencial real é usada. Os casos de SSRF usam o
``TransporteHTTP`` de verdade com um resolvedor de DNS falso, e a conexão é interceptada antes de
abrir o socket.
"""

from __future__ import annotations

import json
import socket
from typing import Any

import pytest

from olist.composicao.console_admin import montar_teste_conexao
from olist.composicao.llm import montar_adaptadores_llm
from olist.llm.adaptadores import transporte as modulo_transporte
from olist.llm.adaptadores.transporte import FalhaTransporte, RespostaHTTP, TransporteHTTP
from olist.llm.cofre import CofreAmbiente, CofreLLM
from olist.llm.teste_conexao import (
    MAX_TOKENS_TESTE,
    MOTIVOS_TESTE,
    PROMPT_SISTEMA_TESTE,
    PROMPT_USUARIO_TESTE,
    TIMEOUT_TESTE_MS,
    ResultadoTesteConexao,
    VerificadorConexao,
    requisicao_de_teste,
)
from olist.nucleo.configuracao.console_admin import ResultadoConexao
from tests.llm.apoio_provedores import (
    PROVEDORES_REAIS,
    SEGREDO_FICTICIO,
    RelogioPasso,
    TransporteGravado,
    ambiente_de,
    cenarios,
    falha,
    gravacao,
    resposta_http,
)


def _teste(
    respostas: list[RespostaHTTP | BaseException] | None = None,
    *,
    ambiente: dict[str, str] | None = None,
    relogio: RelogioPasso | None = None,
    transporte: Any = None,
    timeout_ms: int = TIMEOUT_TESTE_MS,
) -> tuple[VerificadorConexao, TransporteGravado]:
    gravado = TransporteGravado(list(respostas or []))
    cofre = CofreLLM(CofreAmbiente(ambiente or {}))
    teste = VerificadorConexao(
        lambda rede: montar_adaptadores_llm(cofre=cofre, transporte=rede),
        transporte=transporte if transporte is not None else gravado,
        cofre=cofre,
        timeout_ms=timeout_ms,
        relogio=relogio or RelogioPasso(passo_s=0.01),
    )
    return teste, gravado


def _esperado(provedor: str, nome: str) -> str | None:
    """Motivo do teste para cada resposta gravada. ``None``: o teste passa."""
    cenario = gravacao(provedor)["cenarios"][nome]
    esperado = cenario["esperado"]
    if "erro" in esperado:
        if esperado["erro"] == "erro":
            return "resposta_invalida" if cenario["resposta"]["status"] == 200 else "erro_provedor"
        return str(esperado["erro"])
    return None if esperado["motivo_termino"] in ("stop", "length") else "resposta_invalida"


@pytest.mark.parametrize(("provedor", "nome"), cenarios())
def test_cada_resposta_gravada_vira_ok_ou_motivo_da_lista_fechada(provedor: str, nome: str) -> None:
    """Req 34.5: sucesso ou falha, latência e motivo."""
    resposta = resposta_http(gravacao(provedor)["cenarios"][nome]["resposta"])
    teste, transporte = _teste([resposta], ambiente=ambiente_de(provedor))
    resultado = teste.testar(gravacao(provedor)["perfil"])
    esperado = _esperado(provedor, nome)
    assert resultado.ok is (esperado is None)
    assert resultado.motivo == esperado
    assert resultado.motivo is None or resultado.motivo in MOTIVOS_TESTE
    assert resultado.latencia_ms is not None and resultado.latencia_ms >= 0
    assert len(transporte.pedidos) == 1, "uma tentativa só, sem retentativa"


@pytest.mark.parametrize("provedor", PROVEDORES_REAIS)
def test_chamada_de_verificacao_leva_so_o_prompt_minimo_fixo(provedor: str) -> None:
    """Req 34.5: sem dado real. O corpo só tem o prompt fixo, o modelo e os limites."""
    sucesso = resposta_http(gravacao(provedor)["cenarios"]["sucesso"]["resposta"])
    teste, transporte = _teste([sucesso], ambiente=ambiente_de(provedor))
    assert teste.testar(gravacao(provedor)["perfil"]).ok
    (pedido,) = transporte.pedidos
    corpo = json.loads(pedido.corpo)
    texto = json.dumps(corpo, ensure_ascii=False)
    assert PROMPT_SISTEMA_TESTE in texto and PROMPT_USUARIO_TESTE in texto
    gravado = json.dumps(gravacao(provedor)["requisicao"]["corpo"], ensure_ascii=False)
    for trecho in ("Instrução de sistema.", "Dados do pedido."):
        assert trecho in gravado and trecho not in texto
    assert pedido.timeout_s == TIMEOUT_TESTE_MS / 1000
    assert str(MAX_TOKENS_TESTE) in texto
    assert pedido.local is gravacao(provedor)["perfil"]["local"]


def test_requisicao_de_teste_nao_tem_contexto_nem_esquema() -> None:
    req = requisicao_de_teste()
    assert req.contexto == {} and req.esquema_saida is None and req.recursos_esquema == {}
    assert (req.prompt_sistema, req.prompt_usuario) == (PROMPT_SISTEMA_TESTE, PROMPT_USUARIO_TESTE)
    assert req.tarefa in ("resumir", "classificar", "redigir", "explicar")
    assert req.timeout_ms == TIMEOUT_TESTE_MS


@pytest.mark.parametrize(
    ("falha_transporte", "motivo", "com_latencia"),
    [
        (falha("timeout"), "timeout", True),
        (falha("conexao"), "sem_conexao", True),
        (falha("url_recusada"), "endpoint_recusado", False),
        (falha("destino_recusado"), "endpoint_recusado", False),
        (falha("corpo_excedido"), "resposta_invalida", True),
        (RuntimeError(f"bug com {SEGREDO_FICTICIO}"), "erro_provedor", True),
    ],
)
def test_falha_de_transporte_vira_motivo_do_teste(
    falha_transporte: BaseException, motivo: str, com_latencia: bool
) -> None:
    teste, _ = _teste([falha_transporte], ambiente=ambiente_de("openai"))
    resultado = teste.testar(gravacao("openai")["perfil"])
    assert (resultado.ok, resultado.motivo) == (False, motivo)
    assert (resultado.latencia_ms is not None) is com_latencia
    assert SEGREDO_FICTICIO not in repr(resultado)


def test_resposta_lenta_acima_do_timeout_curto_e_timeout() -> None:
    sucesso = resposta_http(gravacao("openai")["cenarios"]["sucesso"]["resposta"])
    teste, _ = _teste(
        [sucesso], ambiente=ambiente_de("openai"), relogio=RelogioPasso(passo_s=1.0), timeout_ms=500
    )
    resultado = teste.testar(gravacao("openai")["perfil"])
    assert (resultado.ok, resultado.motivo) == (False, "timeout")
    assert resultado.latencia_ms is not None and resultado.latencia_ms > 500


def test_segredo_ausente_nao_chama_o_provedor() -> None:
    teste, transporte = _teste([], ambiente={})
    resultado = teste.testar(gravacao("openai")["perfil"])
    assert resultado == ResultadoTesteConexao(False, None, "segredo_ausente")
    assert transporte.pedidos == []


def test_segredo_da_plataforma_conta_como_ausente() -> None:
    """Req 32.1 (AR-P17): ``segredo_ref`` fora de ``nome_segredo_llm`` nem é lido."""
    perfil = {**gravacao("openai")["perfil"], "segredo_ref": "PSEUDONIMO_CHAVE"}
    teste, transporte = _teste([], ambiente={"PSEUDONIMO_CHAVE": SEGREDO_FICTICIO})
    assert teste.testar(perfil).motivo == "segredo_ausente"
    assert transporte.pedidos == []


@pytest.mark.parametrize(
    ("perfil", "motivo"),
    [
        ({"provedor": "openai", "local": False}, "configuracao_invalida"),  # sem id
        ({**gravacao("openai")["perfil"], "modelo": None}, "configuracao_invalida"),
        ({**gravacao("bedrock")["perfil"], "regiao_processamento": "regiao-a-definir"},
         "configuracao_invalida"),
        ({**gravacao("openai")["perfil"], "provedor": "outro"}, "provedor_nao_suportado"),
    ],
)  # fmt: skip
def test_perfil_que_o_adaptador_recusa_nao_abre_conexao(
    perfil: dict[str, Any], motivo: str
) -> None:
    ambiente = {**ambiente_de("openai"), **ambiente_de("bedrock")}
    teste, transporte = _teste([], ambiente=ambiente)
    assert teste.testar(perfil) == ResultadoTesteConexao(False, None, motivo)  # type: ignore[arg-type]
    assert transporte.pedidos == []


def test_perfil_simulado_passa_sem_rede() -> None:
    """Req 36.1: o Modo_Simulado nunca abre conexão."""
    teste, transporte = _teste([])
    resultado = teste.testar({"id": "simulado-padrao", "provedor": "simulado", "local": True})
    assert resultado.ok and resultado.motivo is None
    assert transporte.pedidos == []


def test_composicao_entrega_o_resultado_no_formato_do_console() -> None:
    sucesso = resposta_http(gravacao("anthropic")["cenarios"]["sucesso"]["resposta"])
    testador = montar_teste_conexao(
        cofre=CofreAmbiente(ambiente_de("anthropic")), transporte=TransporteGravado([sucesso])
    )
    resultado = testador(gravacao("anthropic")["perfil"])
    assert isinstance(resultado, ResultadoConexao)
    assert resultado.ok and resultado.motivo is None and resultado.latencia_ms is not None


# ---------------------------------------------------------------------------------------------
# SSRF: o endpoint é conferido depois da resolução de DNS (achado da seguranca-lgpd)
# ---------------------------------------------------------------------------------------------


class _Resolvedor:
    def __init__(self, enderecos: list[str] | BaseException) -> None:
        self.enderecos = enderecos
        self.consultas: list[tuple[str, int]] = []

    def __call__(self, host: str, porta: int) -> list[str]:
        self.consultas.append((host, porta))
        if isinstance(self.enderecos, BaseException):
            raise self.enderecos
        return list(self.enderecos)


class _ConexaoInterceptada(Exception):
    pass


@pytest.fixture
def conexoes(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, int]]:
    """Intercepta o ``create_connection`` do transporte: guarda o destino e não abre socket."""
    destinos: list[tuple[str, int]] = []

    def falso(endereco: tuple[str, int], *_args: Any, **_kwargs: Any) -> socket.socket:
        destinos.append(endereco)
        raise _ConexaoInterceptada

    monkeypatch.setattr(modulo_transporte.socket, "create_connection", falso)
    return destinos


def _perfil_com_endpoint(endpoint: str, *, local: bool = False) -> dict[str, Any]:
    if local:
        return {"id": "ollama-x", "provedor": "ollama", "modelo": "m", "endpoint": endpoint,
                "local": True}  # fmt: skip
    return {**gravacao("openai_compativel")["perfil"], "id": "compativel-x", "local": False,
            "endpoint": endpoint, "segredo_ref": None, "regiao_processamento": "br"}  # fmt: skip


@pytest.mark.parametrize(
    "enderecos",
    [
        ["169.254.169.254"],  # metadados da nuvem
        ["10.0.0.7"],
        ["172.16.3.4"],
        ["192.168.0.10"],
        ["127.0.0.1"],
        ["100.64.0.1"],  # CGNAT
        ["0.0.0.0"],
        ["::1"],
        ["fd00::1"],  # ULA
        ["fe80::1"],  # link-local IPv6
        ["::ffff:169.254.169.254"],
        ["64:ff9b::a9fe:a9fe"],  # NAT64 para 169.254.169.254
        ["2002:a9fe:a9fe::1"],  # 6to4 de 169.254.169.254
        ["::a9fe:a9fe"],  # IPv4-compatível (::/96) de 169.254.169.254
        ["::808:808"],  # IPv4-compatível de um IPv4 público: a faixa toda é recusada
        ["fec0::1"],  # site-local (fec0::/10)
        ["2001:4860:4860::8888%eth0"],  # endereço público com zona
        ["8.8.8.8", "10.0.0.7"],  # um registro privado entre os públicos basta
    ],
)
def test_endpoint_nao_local_que_resolve_para_rede_interna_e_recusado(
    enderecos: list[str], conexoes: list[tuple[str, int]]
) -> None:
    resolvedor = _Resolvedor(enderecos)
    teste, _ = _teste(transporte=TransporteHTTP(resolvedor=resolvedor))
    resultado = teste.testar(_perfil_com_endpoint("https://llm.exemplo.com/v1"))
    assert resultado == ResultadoTesteConexao(False, None, "endpoint_recusado")
    assert resolvedor.consultas == [("llm.exemplo.com", 443)]
    assert conexoes == [], "nenhuma conexão aberta"


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://169.254.169.254/latest",
        "https://10.1.2.3/v1",
        "https://127.0.0.1:8443/v1",
        "https://[::1]:8443/v1",
        "https://[::ffff:a9fe:a9fe]/v1",
        "https://[::a9fe:a9fe]/v1",
        "https://[fec0::1]/v1",
        "https://[2001:4860:4860::8888%25eth0]/v1",  # zona no host literal
    ],
)
def test_endpoint_nao_local_com_ip_interno_literal_e_recusado(
    endpoint: str, conexoes: list[tuple[str, int]]
) -> None:
    resolvedor = _Resolvedor(AssertionError("IP literal não passa pelo DNS"))
    teste, _ = _teste(transporte=TransporteHTTP(resolvedor=resolvedor))
    assert teste.testar(_perfil_com_endpoint(endpoint)).motivo == "endpoint_recusado"
    assert resolvedor.consultas == [] and conexoes == []


@pytest.mark.parametrize("enderecos", [["10.0.0.5"], ["8.8.8.8"], ["127.0.0.1", "10.0.0.5"]])
def test_perfil_local_so_fala_com_loopback(
    enderecos: list[str], conexoes: list[tuple[str, int]]
) -> None:
    """``localhost`` que resolve para fora do loopback não vale para Perfil_Local (T-09)."""
    teste, _ = _teste(transporte=TransporteHTTP(resolvedor=_Resolvedor(enderecos)))
    resultado = teste.testar(_perfil_com_endpoint("http://localhost:11434", local=True))
    assert resultado.motivo == "endpoint_recusado" and conexoes == []


def test_perfil_local_em_loopback_conecta_no_endereco_conferido(
    conexoes: list[tuple[str, int]],
) -> None:
    resolvedor = _Resolvedor(["127.0.0.1", "::1"])
    teste, _ = _teste(transporte=TransporteHTTP(resolvedor=resolvedor))
    resultado = teste.testar(_perfil_com_endpoint("http://localhost:11434", local=True))
    assert conexoes == [("127.0.0.1", 11434)]
    assert resultado.motivo == "sem_conexao"  # a conexão interceptada falha


def test_conexao_abre_no_ip_resolvido_e_nao_resolve_o_nome_de_novo(
    conexoes: list[tuple[str, int]],
) -> None:
    """DNS rebinding: a conexão usa o endereço conferido, sem uma segunda resolução."""
    resolvedor = _Resolvedor(["93.184.216.34"])
    teste, _ = _teste(
        transporte=TransporteHTTP(resolvedor=resolvedor), ambiente=ambiente_de("openai")
    )
    perfil = {**gravacao("openai")["perfil"], "endpoint": "https://llm.exemplo.com/v1"}
    resultado = teste.testar(perfil)
    assert conexoes == [("93.184.216.34", 443)]
    assert resolvedor.consultas == [("llm.exemplo.com", 443)]
    assert resultado.motivo == "sem_conexao"


def test_falha_de_dns_e_sem_conexao_sem_mensagem_do_resolvedor(
    conexoes: list[tuple[str, int]],
) -> None:
    resolvedor = _Resolvedor(socket.gaierror(f"nome {SEGREDO_FICTICIO} desconhecido"))
    teste, _ = _teste(transporte=TransporteHTTP(resolvedor=resolvedor))
    resultado = teste.testar(_perfil_com_endpoint("https://llm.exemplo.com/v1"))
    assert resultado.motivo == "sem_conexao" and conexoes == []
    assert SEGREDO_FICTICIO not in repr(resultado)


def test_falha_de_transporte_nao_leva_contexto(conexoes: list[tuple[str, int]]) -> None:
    destino = modulo_transporte.destino_da_url("https://llm.exemplo.com/v1")
    with pytest.raises(FalhaTransporte) as capturado:
        modulo_transporte.endereco_conferido(
            destino, local=False, resolvedor=_Resolvedor(OSError("x"))
        )
    assert capturado.value.motivo == "conexao"
    assert capturado.value.__context__ is None and capturado.value.__cause__ is None


def test_resolvedor_padrao_devolve_loopback_para_localhost() -> None:
    enderecos = modulo_transporte.resolver_dns("localhost", 80)
    assert enderecos and all(modulo_transporte.endereco_permitido(e, local=True) for e in enderecos)
