"""Bloqueantes B1 e B2 da revisão do PR #421 (tarefa 23.1), sem rede e com transporte gravado.

B1 (Req 36.1, 36.5, 36.7, 34.6, 47.10): com o Modo_Simulado ligado ou com o perfil inativo no
Console_Admin, o Gateway_LLM de produção não chama adaptador real, mesmo com um perfil real em
``llm.perfil`` e o segredo presente. A ligação segue a de ``composicao/app.py``: o modo vem da
Configuracao_Global vigente e o estado ``ativo`` vem do ``ServicoConsoleAdmin``.

B2 (Req 32.1, Property 3, Property 44): um Perfil_LLM não lê segredo da Plataforma. Com
``segredo_ref = PSEUDONIMO_CHAVE`` num perfil ``openai_compativel`` de endpoint externo, o valor
não sai no ``Authorization``: o contrato recusa o perfil no Console_Admin e, mesmo que ele
chegasse ao adaptador, o ``CofreLLM`` não o leria.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any, Final

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from olist.composicao.llm import montar_gateway_llm
from olist.llm.adaptador import ErroProvedor, PerfilLLM
from olist.llm.adaptadores.openai import AdaptadorOpenAICompativel
from olist.llm.cofre import (
    PADRAO_NOME_SEGREDO_LLM,
    CofreAmbiente,
    CofreLLM,
    Segredo,
    SegredoAusente,
    nome_segredo_llm_valido,
    nome_segredo_valido,
    perfis_disponiveis,
    segredo_do_perfil,
    situacao_do_perfil,
)
from olist.llm.gateway import ConfigLLM, RequisicaoLLM
from olist.nucleo.configuracao.carregador import PASTA_CONTRATOS, carregar_conjunto
from olist.nucleo.configuracao.console_admin import ResultadoConexao, ServicoConsoleAdmin
from olist.nucleo.configuracao.modelos import ErroConfiguracao
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from tests.api.apoio_admin import INSTANTE, PERFIL_REAL
from tests.llm.apoio_provedores import (
    SEGREDO_FICTICIO,
    TransporteGravado,
    gravacao,
    requisicao,
    resposta_http,
)

#: Valor do segredo da Plataforma que não pode sair do processo.
VALOR_PLATAFORMA: Final = "sal-da-plataforma-NAO-PODE-SAIR-7f3a"
SEGREDOS_DA_PLATAFORMA: Final = ("PSEUDONIMO_CHAVE", "REATIVACAO_SALT")
SIMULADO: Final[dict[str, Any]] = {"id": "simulado-padrao", "provedor": "simulado", "local": True}


def _req() -> RequisicaoLLM:
    return RequisicaoLLM(
        "amigao", "explicador_amigao", "explicar", {"n": 1}, date(2018, 8, 31), correlacao="c-b1"
    )


def _sucesso_openai(n: int = 1) -> TransporteGravado:
    sucesso = gravacao("openai")["cenarios"]["sucesso"]["resposta"]
    return TransporteGravado([resposta_http(sucesso) for _ in range(n)])


# ---------------------------------------------------------------------------------------------
# B1: Modo_Simulado e perfil inativo
# ---------------------------------------------------------------------------------------------


class _Montagem:
    """Configuração viva e Console_Admin reais, ligados ao Gateway como em ``montar_app``."""

    def __init__(self, transporte: TransporteGravado) -> None:
        self.viva = ConfiguracaoViva(
            ServicoVersoes(RepositorioVersoesEmMemoria(), lambda: INSTANTE)
        )
        self.viva.iniciar(carregar_conjunto(), "carga-inicial")
        segredos = {"OPENAI_API_KEY": SEGREDO_FICTICIO}
        self.console = ServicoConsoleAdmin(
            self.viva,
            segredo_presente=CofreLLM(CofreAmbiente(segredos)).presente,
            relogio=lambda: INSTANTE,
            testador=lambda _perfil: ResultadoConexao(True, 10, None),
            exige_ripd=False,
        )
        self.console.criar({**PERFIL_REAL, "ativo": True}, "admin-demo")
        self.transporte = transporte
        viva = self.viva
        self.gateway = montar_gateway_llm(
            modo_simulado=lambda: viva.vigente().modo_simulado(),
            perfil_ativo=self.console.perfil_ativo,
            cofre=CofreAmbiente(segredos),
            transporte=transporte,
        )

    def config(self, fallback: list[str]) -> ConfigLLM:
        perfis = {str(p["id"]): p for p in self.viva.vigente().perfis()}
        return ConfigLLM.de_valores(
            {"llm": {"perfil": PERFIL_REAL["id"], "fallback": fallback}}, perfis
        )


def test_b1_modo_simulado_ligado_nao_chama_o_perfil_real_da_cadeia() -> None:
    m = _Montagem(_sucesso_openai())
    assert m.viva.vigente().modo_simulado() is True
    assert m.console.perfil_ativo(PERFIL_REAL["id"]) is True

    resposta = m.gateway.completar(_req(), m.config(["simulado-padrao"]))

    assert m.transporte.pedidos == []
    assert resposta.perfil_usado == "simulado-padrao" and not resposta.degradado


def test_b1_modo_simulado_usa_o_simulado_do_catalogo_quando_a_cadeia_so_tem_real() -> None:
    m = _Montagem(_sucesso_openai())

    resposta = m.gateway.completar(_req(), m.config([]))

    assert m.transporte.pedidos == []
    assert resposta.perfil_usado == "simulado-padrao" and not resposta.degradado


def test_b1_desligar_o_modo_libera_o_perfil_real_ativo_e_inativar_bloqueia_de_novo() -> None:
    m = _Montagem(_sucesso_openai())
    m.console.alternar_modo_simulado(False, "admin-demo")

    ligado = m.gateway.completar(_req(), m.config(["simulado-padrao"]))
    assert ligado.perfil_usado == PERFIL_REAL["id"]
    assert len(m.transporte.pedidos) == 1

    m.console.atualizar(PERFIL_REAL["id"], {**PERFIL_REAL, "ativo": False}, "admin-demo")
    inativo = m.gateway.completar(_req(), m.config(["simulado-padrao"]))

    assert len(m.transporte.pedidos) == 1  # nenhuma chamada nova
    assert inativo.perfil_usado == "simulado-padrao"


def test_b1_perfil_inativo_sozinho_na_cadeia_degrada_sem_chamada() -> None:
    m = _Montagem(_sucesso_openai())
    m.console.alternar_modo_simulado(False, "admin-demo")
    m.console.atualizar(PERFIL_REAL["id"], {**PERFIL_REAL, "ativo": False}, "admin-demo")

    resposta = m.gateway.completar(_req(), m.config([]))

    assert m.transporte.pedidos == []
    assert resposta.degradado and resposta.texto_padrao


def test_b1_modo_ligado_sem_simulado_no_catalogo_degrada_sem_chamada() -> None:
    transporte = _sucesso_openai()
    gateway = montar_gateway_llm(
        modo_simulado=lambda: True,
        perfil_ativo=lambda _pid: True,
        cofre=CofreAmbiente({"OPENAI_API_KEY": SEGREDO_FICTICIO}),
        transporte=transporte,
    )
    config = ConfigLLM.de_valores(
        {"llm": {"perfil": PERFIL_REAL["id"], "fallback": []}}, {PERFIL_REAL["id"]: PERFIL_REAL}
    )

    resposta = gateway.completar(_req(), config)

    assert transporte.pedidos == []
    assert resposta.degradado


def test_b1_raiz_de_composicao_exige_modo_e_estado_ativo() -> None:
    with pytest.raises(TypeError):
        montar_gateway_llm()  # type: ignore[call-arg]


def test_b1_perfil_fora_da_configuracao_conta_como_inativo() -> None:
    m = _Montagem(_sucesso_openai())
    assert m.console.perfil_ativo("nao-existe") is False
    assert m.console.perfil_ativo("simulado-padrao") is True


_perfis_reais = st.lists(
    st.sampled_from(["openai", "anthropic", "gemini", "azure_openai", "bedrock"]),
    min_size=1,
    max_size=4,
)


@settings(max_examples=100, deadline=None)
@given(provedores=_perfis_reais, com_simulado=st.booleans(), ativos=st.booleans())
def test_property_43_modo_simulado_nao_chama_rede_com_perfis_reais_na_cadeia(
    provedores: list[str], com_simulado: bool, ativos: bool
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 43: Determinismo e esquema do Modo_Simulado.

    Com o Modo_Simulado ligado, qualquer cadeia de perfis reais, com segredo presente e ativos ou
    não, recebe zero chamadas de rede (Req 36.1).
    """
    docs = {gravacao(p)["perfil"]["id"]: gravacao(p)["perfil"] for p in provedores}
    ambiente = {str(d["segredo_ref"]): SEGREDO_FICTICIO for d in docs.values()}
    ids = list(docs)
    if com_simulado:
        docs[SIMULADO["id"]] = SIMULADO
    transporte = TransporteGravado([])
    gateway = montar_gateway_llm(
        modo_simulado=lambda: True,
        perfil_ativo=lambda _pid: ativos,
        cofre=CofreAmbiente(ambiente),
        transporte=transporte,
    )
    config = ConfigLLM.de_valores({"llm": {"perfil": ids[0], "fallback": ids[1:]}}, docs)

    resposta = gateway.completar(_req(), config)

    assert transporte.pedidos == []
    if com_simulado and ativos:
        assert resposta.perfil_usado == SIMULADO["id"]
    else:
        assert resposta.degradado


# ---------------------------------------------------------------------------------------------
# B2: segredo da Plataforma como segredo_ref
# ---------------------------------------------------------------------------------------------


def _perfil_vazador(nome: str) -> PerfilLLM:
    return PerfilLLM.de_documento(
        {
            "id": "compativel-externo",
            "provedor": "openai_compativel",
            "modelo": "modelo-teste",
            "endpoint": "https://externo.example.com/v1",
            "segredo_ref": nome,
            "local": False,
            "regiao_processamento": "br",
        }
    )


def _sem_valor(*textos: object) -> None:
    for texto in textos:
        assert VALOR_PLATAFORMA not in repr(texto) and VALOR_PLATAFORMA not in str(texto)


@pytest.mark.parametrize("nome", SEGREDOS_DA_PLATAFORMA)
def test_b2_adaptador_nao_envia_segredo_da_plataforma_no_authorization(nome: str) -> None:
    """Reprodução do B2 sem o contrato: o perfil chega ao adaptador e nada sai."""
    transporte = TransporteGravado([])
    adaptador = AdaptadorOpenAICompativel(
        cofre=CofreAmbiente({nome: VALOR_PLATAFORMA}), transporte=transporte
    )

    with pytest.raises(ErroProvedor) as erro:
        adaptador.chamar(_perfil_vazador(nome), requisicao("openai_compativel"))

    assert transporte.pedidos == []
    _sem_valor(erro.value, erro.value.args)


@pytest.mark.parametrize("nome", SEGREDOS_DA_PLATAFORMA)
def test_b2_gateway_marca_o_perfil_indisponivel_e_segue_para_o_simulado(nome: str) -> None:
    transporte = TransporteGravado([])
    gateway = montar_gateway_llm(
        modo_simulado=lambda: False,
        perfil_ativo=lambda _pid: True,
        cofre=CofreAmbiente({nome: VALOR_PLATAFORMA}),
        transporte=transporte,
    )
    perfil = _perfil_vazador(nome)
    docs = {
        perfil.id: {
            "id": perfil.id,
            "provedor": perfil.provedor,
            "modelo": "modelo-teste",
            "endpoint": "https://externo.example.com/v1",
            "segredo_ref": nome,
            "local": False,
            "regiao_processamento": "br",
        },
        SIMULADO["id"]: SIMULADO,
    }
    config = ConfigLLM.de_valores(
        {"llm": {"perfil": perfil.id, "fallback": [SIMULADO["id"]]}}, docs
    )

    resposta = gateway.completar(_req(), config)

    assert transporte.pedidos == []
    assert resposta.perfil_usado == SIMULADO["id"]
    _sem_valor(resposta, resposta.eventos)


@pytest.mark.parametrize("nome", SEGREDOS_DA_PLATAFORMA)
def test_b2_cada_camada_recusa_o_segredo_da_plataforma(nome: str) -> None:
    """Cada camada sozinha recusa o nome: a mutação de uma delas não basta para vazar."""
    cofre_plataforma = CofreAmbiente({nome: VALOR_PLATAFORMA})
    perfil = _perfil_vazador(nome)
    # Camada 1: CofreLLM não consulta o cofre de baixo.
    assert CofreLLM(cofre_plataforma).presente(nome) is False
    with pytest.raises(SegredoAusente) as erro:
        CofreLLM(cofre_plataforma).obter(nome)
    _sem_valor(erro.value)
    # Camada 2: leitura do segredo do perfil, mesmo sobre o cofre cru.
    with pytest.raises(SegredoAusente):
        segredo_do_perfil(perfil, cofre_plataforma)
    # Camada 3: disponibilidade do perfil, mesmo sobre o cofre cru.
    situacao = situacao_do_perfil(perfil, cofre_plataforma)
    assert situacao.estado == "indisponivel" and situacao.segredo_presente is False
    assert perfis_disponiveis([perfil], cofre_plataforma) == []


@pytest.mark.parametrize("nome", SEGREDOS_DA_PLATAFORMA)
def test_b2_console_admin_recusa_o_perfil_com_segredo_da_plataforma(nome: str) -> None:
    viva = ConfiguracaoViva(ServicoVersoes(RepositorioVersoesEmMemoria(), lambda: INSTANTE))
    viva.iniciar(carregar_conjunto(), "carga-inicial")
    console = ServicoConsoleAdmin(
        viva,
        segredo_presente=lambda _nome: True,
        relogio=lambda: INSTANTE,
        testador=lambda _perfil: ResultadoConexao(True, 10, None),
        exige_ripd=False,
    )
    versao = viva.vigente().versao

    with pytest.raises(ErroConfiguracao) as erro:
        console.criar({**PERFIL_REAL, "segredo_ref": nome, "ativo": True}, "admin-demo")

    assert [(v.campo, v.motivo) for v in erro.value.violacoes] == [
        ("perfis[1].segredo_ref", "formato_invalido")
    ]
    assert viva.vigente().versao == versao


def test_b2_padrao_do_cofre_e_o_do_contrato() -> None:
    comum = json.loads(
        (PASTA_CONTRATOS / "configuracao" / "comum.json").read_text(encoding="utf-8")
    )
    (_, restricao) = comum["$defs"]["nome_segredo_llm"]["allOf"]
    assert PADRAO_NOME_SEGREDO_LLM.pattern == restricao["pattern"]


@pytest.mark.parametrize(
    "nome",
    ["OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "AZURE_OPENAI_API_KEY",
     "AWS_BEARER_TOKEN_BEDROCK", "OLIST_LLM_OPENAI_PILOTO"],
)  # fmt: skip
def test_b2_nomes_de_llm_continuam_aceitos(nome: str) -> None:
    assert nome_segredo_llm_valido(nome)
    cofre = CofreLLM(CofreAmbiente({nome: SEGREDO_FICTICIO}))
    assert cofre.obter(nome) == Segredo(SEGREDO_FICTICIO)


_nomes_de_segredo = st.from_regex(r"[A-Z][A-Z0-9_]{1,30}", fullmatch=True).filter(
    nome_segredo_valido
)


@settings(max_examples=200, deadline=None)
@given(nome=st.one_of(_nomes_de_segredo, st.sampled_from(SEGREDOS_DA_PLATAFORMA)))
def test_property_44_so_nome_permitido_chega_ao_authorization(nome: str) -> None:
    """Feature: olist-ai-agents-marketplace, Property 44: Segredos nunca vazam.

    Para qualquer nome de segredo, o valor só vai ao provedor quando o nome está na lista de
    ``nome_segredo_llm``. Os segredos da Plataforma nunca estão nela (Req 32.1).
    """
    sucesso = gravacao("openai_compativel")["cenarios"]["sucesso"]["resposta"]
    transporte = TransporteGravado([resposta_http(sucesso)])
    adaptador = AdaptadorOpenAICompativel(
        cofre=CofreAmbiente({nome: VALOR_PLATAFORMA}), transporte=transporte
    )
    permitido = nome_segredo_llm_valido(nome)
    if nome in SEGREDOS_DA_PLATAFORMA:
        assert not permitido

    try:
        adaptador.chamar(_perfil_vazador(nome), requisicao("openai_compativel"))
    except ErroProvedor:
        assert not permitido

    if permitido:
        (pedido,) = transporte.pedidos
        assert pedido.cabecalhos.get("Authorization") == f"Bearer {VALOR_PLATAFORMA}"
    else:
        assert transporte.pedidos == []
