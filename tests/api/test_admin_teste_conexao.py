"""Teste de conexão real no Console_Admin (tarefa 23.2; Req 34.5, 34.6, 34.8, 32.4, 44.3).

A aplicação usa o testador da composição (``montar_teste_conexao``) sobre os adaptadores reais,
com respostas gravadas no transporte, ou o ``TransporteHTTP`` com resolvedor falso nos casos de
SSRF. Nada sai da máquina, e o segredo é fictício.
"""

from __future__ import annotations

import json
import threading
from typing import Any

import pytest
import yaml

from olist.api.app import CONTRATO_OPENAPI
from olist.composicao.console_admin import montar_console_admin, montar_teste_conexao
from olist.llm.adaptadores.transporte import PedidoHTTP, RespostaHTTP, TransporteHTTP
from olist.llm.cofre import CofreAmbiente
from olist.llm.teste_conexao import MOTIVOS_TESTE
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.console_admin import ResultadoTeste
from olist.nucleo.configuracao.modelos import modo_simulado_do_global
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from tests.api.apoio_admin import INSTANTE, PERFIL_REAL, SEGREDO, MontagemAdmin
from tests.api.contratos import erros_de_componente
from tests.llm.apoio_provedores import TransporteGravado, gravacao, resposta_http

CONTRATO = yaml.safe_load(CONTRATO_OPENAPI.read_text(encoding="utf-8"))
PERFIS = "/v1/admin/perfis-llm"
PERFIL = f"{PERFIS}/{PERFIL_REAL['id']}"


def _gravada(nome: str) -> RespostaHTTP:
    return resposta_http(gravacao("openai")["cenarios"][nome]["resposta"])


def _montagem(transporte: Any) -> MontagemAdmin:
    segredos = {"OPENAI_API_KEY": SEGREDO}
    testador = montar_teste_conexao(cofre=CofreAmbiente(segredos), transporte=transporte)
    m = MontagemAdmin(segredos=segredos, testador=testador)
    assert m.pedir("POST", PERFIS, PERFIL_REAL).status == 201
    return m


def _perfil(m: MontagemAdmin) -> dict[str, Any]:
    return next(p for p in m.pedir("GET", PERFIS).json()["itens"] if p["id"] == PERFIL_REAL["id"])


@pytest.mark.parametrize(
    ("nome", "motivo"),
    [
        ("nao_autorizado_401", "nao_autorizado"),
        ("proibido_403", "nao_autorizado"),
        ("limite_taxa_429", "limite_taxa"),
        ("erro_interno_500", "erro_provedor"),
        ("gateway_timeout_504", "timeout"),
        ("json_truncado", "resposta_invalida"),
    ],
)
def test_teste_falho_fica_em_ultimo_teste_e_impede_a_ativacao(nome: str, motivo: str) -> None:
    """Req 34.5 e 34.6: falha é resultado (200), e a ativação seguinte dá 422."""
    transporte = TransporteGravado([_gravada(nome), _gravada(nome)])
    m = _montagem(transporte)
    r = m.pedir("POST", f"{PERFIL}/testar")
    corpo = r.json()
    assert r.status == 200
    assert erros_de_componente(CONTRATO, "ResultadoTeste", corpo) == []
    assert (corpo["ok"], corpo["motivo"]) == (False, motivo)
    assert corpo["latencia_ms"] is not None and corpo["latencia_ms"] >= 0
    assert _perfil(m)["ultimo_teste"]["motivo"] == motivo

    r = m.pedir("PUT", PERFIL, {**PERFIL_REAL, "ativo": True})
    assert (r.status, r.json()["detalhes"]) == (
        422,
        [{"campo": "ativo", "motivo": "teste_conexao_falhou"}],
    )
    perfil = _perfil(m)
    assert perfil["ativo"] is False and perfil["ultimo_teste"]["motivo"] == motivo
    assert m.console.perfil_ativo(PERFIL_REAL["id"]) is False
    assert m.eventos("perfil_llm_ativacao_alterada") == []
    assert len(transporte.pedidos) == 2, "o teste e a ativação chamam uma vez cada"


def test_teste_aprovado_libera_a_ativacao() -> None:
    transporte = TransporteGravado([_gravada("sucesso"), _gravada("sucesso")])
    m = _montagem(transporte)
    r = m.pedir("POST", f"{PERFIL}/testar")
    assert r.status == 200 and r.json()["ok"] is True and r.json()["motivo"] is None
    r = m.pedir("PUT", PERFIL, {**PERFIL_REAL, "ativo": True})
    assert r.status == 200 and r.json()["ativo"] is True
    assert r.json()["ultimo_teste"]["ok"] is True
    assert m.console.perfil_ativo(PERFIL_REAL["id"]) is True
    (teste,) = m.eventos("perfil_llm_testado")
    assert teste.resultado == {"ok": True, "motivo": None}


def test_segredo_ecoado_pelo_provedor_nao_sai_na_resposta_nem_no_log() -> None:
    """Property 44 no caminho da API: o provedor devolve a chave no corpo do 401."""
    eco = json.dumps({"error": {"message": f"Incorrect API key provided: {SEGREDO}."}}).encode()
    transporte = TransporteGravado([RespostaHTTP(401, eco), RespostaHTTP(401, eco)])
    m = _montagem(transporte)
    r = m.pedir("POST", f"{PERFIL}/testar")
    assert r.json()["motivo"] == "nao_autorizado"
    r_ativar = m.pedir("PUT", PERFIL, {**PERFIL_REAL, "ativo": True})
    assert r_ativar.status == 422
    assert transporte.pedidos[0].cabecalhos["Authorization"] == f"Bearer {SEGREDO}"
    for texto in (r.corpo.decode(), r_ativar.corpo.decode(), m.pedir("GET", PERFIS).corpo.decode()):
        assert SEGREDO not in texto
    assert SEGREDO not in m.log_em_texto()


@pytest.mark.parametrize(
    ("endpoint", "consultas_esperadas"),
    [
        ("https://169.254.169.254/v1", []),
        ("https://10.0.0.8/v1", []),
        ("https://192.168.1.20/v1", []),
        ("https://interno.exemplo.com/v1", ["interno.exemplo.com"]),
    ],
)
def test_endpoint_para_rede_interna_e_recusado_sem_conexao(
    endpoint: str, consultas_esperadas: list[str]
) -> None:
    """SSRF (achado médio da seguranca-lgpd): o teste recusa antes de abrir conexão."""
    consultas: list[str] = []

    def resolvedor(host: str, _porta: int) -> list[str]:
        consultas.append(host)
        return ["10.0.0.8"]

    m = _montagem(TransporteHTTP(resolvedor=resolvedor))
    perfil = {**PERFIL_REAL, "endpoint": endpoint}
    assert m.pedir("PUT", PERFIL, perfil).status == 200
    r = m.pedir("POST", f"{PERFIL}/testar")
    assert r.json() == {**r.json(), "ok": False, "motivo": "endpoint_recusado", "latencia_ms": None}
    r = m.pedir("PUT", PERFIL, {**perfil, "ativo": True})
    assert r.status == 422 and _perfil(m)["ativo"] is False
    assert consultas == consultas_esperadas * 2, "o teste e a ativação resolvem uma vez cada"


def test_motivos_do_contrato_cobrem_a_lista_fechada() -> None:
    """A descrição do ``ResultadoTeste`` lista cada motivo que o servidor pode gravar."""
    descricao = CONTRATO["components"]["schemas"]["ResultadoTeste"]["properties"]["motivo"]
    texto = descricao["description"]
    for motivo in (*MOTIVOS_TESTE, "teste_indisponivel", "falha_desconhecida"):
        assert f"`{motivo}`" in texto, motivo


def test_montagem_de_producao_liga_o_teste_real_ao_console() -> None:
    """P1 da 22.1: a composição troca ``testar_sem_rede`` pelo teste real (Req 34.5)."""
    viva = ConfiguracaoViva(ServicoVersoes(RepositorioVersoesEmMemoria(), lambda: INSTANTE))
    viva.iniciar(carregar_conjunto(), "carga-inicial")
    transporte = TransporteGravado([_gravada("nao_autorizado_401"), _gravada("sucesso")])
    console = montar_console_admin(
        ambiente="demo",
        configuracao=viva,
        lgpd_md=None,
        relogio=lambda: INSTANTE,
        cofre=CofreAmbiente({"OPENAI_API_KEY": SEGREDO}),
        transporte=transporte,
    )
    console.criar(PERFIL_REAL, "admin")
    falho = console.testar(PERFIL_REAL["id"])
    assert (falho.ok, falho.motivo, falho.ts) == (False, "nao_autorizado", INSTANTE)
    assert console.testar(PERFIL_REAL["id"]).ok is True
    assert len(transporte.pedidos) == 2


class _TransporteLento:
    """Segura o pedido até o teste liberar: simula um provedor que demora a responder."""

    def __init__(self, resposta: RespostaHTTP) -> None:
        self.resposta = resposta
        self.entrou = threading.Event()
        self.liberar = threading.Event()

    def requisitar(self, pedido: PedidoHTTP) -> RespostaHTTP:
        self.entrou.set()
        assert self.liberar.wait(5), "o teste não liberou o transporte"
        return self.resposta


def _testar_em_thread(m: MontagemAdmin) -> tuple[threading.Thread, list[ResultadoTeste]]:
    saida: list[ResultadoTeste] = []
    fio = threading.Thread(target=lambda: saida.append(m.console.testar(PERFIL_REAL["id"])))
    fio.start()
    return fio, saida


def _sem_esperar(funcao: Any) -> Any:
    """Roda ``funcao`` em outra thread e falha se ela não volta em 1 s (trava presa)."""
    saida: list[Any] = []
    fio = threading.Thread(target=lambda: saida.append(funcao()), daemon=True)
    fio.start()
    fio.join(1)
    assert not fio.is_alive(), "a chamada esperou o teste de conexão terminar"
    return saida[0]


def test_teste_lento_nao_segura_perfil_ativo_do_gateway() -> None:
    """Bloqueante 2 da revisão: o teste roda fora da trava que o ``perfil_ativo`` usa."""
    transporte = _TransporteLento(_gravada("sucesso"))
    m = _montagem(transporte)
    fio, saida = _testar_em_thread(m)
    try:
        assert transporte.entrou.wait(5)
        assert _sem_esperar(lambda: m.console.perfil_ativo(PERFIL_REAL["id"])) is False
        assert _sem_esperar(m.console.listar)
    finally:
        transporte.liberar.set()
        fio.join(5)
    assert saida[0].ok is True
    assert _perfil(m)["ultimo_teste"]["ok"] is True, "perfil igual: o resultado é gravado"


def test_resultado_do_teste_nao_e_gravado_se_o_perfil_mudou_no_meio() -> None:
    transporte = _TransporteLento(_gravada("sucesso"))
    m = _montagem(transporte)
    fio, saida = _testar_em_thread(m)
    try:
        assert transporte.entrou.wait(5)
        editado = {**PERFIL_REAL, "modelo": "outro-modelo"}
        _sem_esperar(lambda: m.console.atualizar(PERFIL_REAL["id"], editado, "admin"))
    finally:
        transporte.liberar.set()
        fio.join(5)
    assert saida[0].ok is True, "quem pediu recebe o resultado"
    perfil = _perfil(m)
    assert perfil["modelo"] == "outro-modelo" and perfil["ultimo_teste"] is None


def test_teste_de_perfil_real_abre_conexao_com_o_modo_simulado_ligado() -> None:
    """TC-P7: o teste é ação explícita do Administrador e vale com o Modo_Simulado ligado."""
    transporte = TransporteGravado([_gravada("sucesso")])
    m = _montagem(transporte)
    assert modo_simulado_do_global(m.viva.vigente().conjunto().global_) is True
    r = m.pedir("POST", f"{PERFIL}/testar")
    assert r.status == 200 and r.json()["ok"] is True
    assert len(transporte.pedidos) == 1, "o teste chamou o provedor"
    (evento,) = m.eventos("perfil_llm_testado")
    assert evento.detalhes["modo_simulado"] is True
