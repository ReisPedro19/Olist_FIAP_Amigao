"""Exemplos do Console_Admin e dos segredos na aplicação real (tarefa 22.4).

Requisitos: 44.1 a 44.10, 32.1, 32.6, 32.7, 34.4, 34.6, 36.4 e 29.7.

Tudo passa pela raiz de composição (``app_do_ambiente``) em ``demo``, sobre a Base_Carga pequena
do Amigão de ``tests/api/test_app_do_ambiente.py`` e o Estado em ``tmp_path``. As versões da
configuração ficam no ``config_versao`` do Estado, como em produção. O Cofre_Segredos é o da raiz
(``CofreLLM`` sobre as variáveis de ambiente), e cada teste põe ou tira as variáveis.

Sem rede (o ``conftest`` bloqueia os sockets) e sem credenciais reais: o valor dos segredos é
fictício. Os três relógios da raiz são trocados por um instante fixo: o das versões
(``composicao.agora_utc``), o do Log_Estruturado e o do teste de conexão. Nenhuma rota do
Console_Admin faz cálculo temporal de negócio (ADM-P18), e a Data_Referencia vem de
``qualidade_carga``.

O testador de conexão da raiz é o sem rede (ADM-P7): só o perfil ``simulado`` passa. Esse é o
caminho da ativação impedida e do Modo_Simulado que não desliga. Só os dois testes que precisam de
um perfil real aprovado trocam o testador, e nada mais da raiz.

O que já é coberto em outro lugar e não se repete aqui: as rotas uma a uma sobre ``criar_app``
(``tests/api/test_admin_console.py``), a tela e a confirmação do rollback no Painel
(``tests/frontend/config.test.js``), as camadas do ``CofreLLM``
(``tests/llm/test_rede_bloqueada.py``) e as Properties 34, 35, 36 e 44.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any, Final

import pytest
import yaml

import olist.composicao as composicao
import olist.composicao.app as composicao_app
from olist.api.app import CONTRATO_OPENAPI, Aplicacao
from olist.composicao import app_do_ambiente
from olist.composicao.console_admin import montar_console_admin
from olist.dados.metricas_llm import EVENTO_CHAMADA_LLM
from olist.llm.cofre import CofreLLM
from olist.nucleo.configuracao.console_admin import ResultadoConexao, ServicoConsoleAdmin
from olist.nucleo.configuracao.console_admin import testar_sem_rede as conexao_sem_rede
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.observabilidade.log_estruturado import EntradaLog, LogEstruturado
from tests.api.apoio_amigao import formulario
from tests.api.cliente_asgi import ClienteAsgi, Resposta
from tests.api.contratos import erros_de_componente, erros_de_esquema
from tests.api.test_app_do_ambiente import ambiente, ambiente_amigao  # noqa: F401  (fixtures)

CONTRATO = yaml.safe_load(CONTRATO_OPENAPI.read_text(encoding="utf-8"))

INSTANTE: Final = datetime(2018, 8, 29, 12, tzinfo=UTC)
SELLER: Final = "seller_001"
CAB_ADMIN: Final = {"X-Demo-Usuario": "admin-demo"}
CAB_SELLER: Final = {"X-Demo-Usuario": f"seller:{SELLER}"}

#: Valor fictício com o formato de chave de API do contrato, e um valor opaco sem formato de chave.
#: O opaco prova que a omissão não depende de reconhecer o padrão: o valor nunca é lido.
SEGREDO: Final = "sk-" + "Qw7Er6Ty5Ui4Op3As2Df1Gh0"
SEGREDO_OPACO: Final = "valor-opaco-" + "0f9e8d7c6b5a"

#: Nomes que o ``CofreLLM`` aceita. O teste começa sem nenhum deles no ambiente.
NOMES_LLM: Final = (
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "AZURE_OPENAI_API_KEY",
    "AWS_BEARER_TOKEN_BEDROCK",
    "OLIST_LLM_ANTHROPIC",
)

PERFIS: Final = "/v1/admin/perfis-llm"
MODO: Final = "/v1/admin/modo-simulado"
ANALISE: Final = "/v1/agentes/amigao/analises"
ORCAMENTO: Final = "/v1/admin/orcamento-llm"

PERFIL_OPENAI: Final[dict[str, Any]] = {
    "id": "openai-gpt",
    "provedor": "openai",
    "modelo": "modelo-a-definir",
    "endpoint": "https://api.openai.com/v1",
    "segredo_ref": "OPENAI_API_KEY",
    "local": False,
    "regiao_processamento": "sa-east-1",
}
PERFIL_ANTHROPIC: Final[dict[str, Any]] = {
    "id": "anthropic-claude",
    "provedor": "anthropic",
    "modelo": "modelo-a-definir",
    "segredo_ref": "OLIST_LLM_ANTHROPIC",
    "local": False,
    "regiao_processamento": "sa-east-1",
}


def _config(item: str) -> str:
    return f"/v1/admin/agentes/{item}/config"


def _relogio() -> datetime:
    return INSTANTE


class Aprovador:
    """Teste de conexão aprovado e sem rede. Só substitui o ``testar_sem_rede`` da raiz."""

    def __init__(self) -> None:
        self.chamadas: list[str] = []

    def __call__(self, perfil: Mapping[str, Any]) -> ResultadoConexao:
        self.chamadas.append(str(perfil["id"]))
        return ResultadoConexao(True, 95, None)


class Raiz:
    """A aplicação de ``app_do_ambiente`` e um cliente que guarda o corpo de toda resposta."""

    def __init__(self, app: Aplicacao) -> None:
        self.app = app
        self.cliente = ClienteAsgi(app)
        self.respostas: list[Resposta] = []

    def pedir(
        self,
        metodo: str,
        caminho: str,
        corpo: Any = None,
        cabecalhos: Mapping[str, str] = CAB_ADMIN,
    ) -> Resposta:
        if corpo is None:
            r = self.cliente.requisitar(metodo, caminho, cabecalhos=dict(cabecalhos))
        else:
            r = self.cliente.requisitar(
                metodo,
                caminho,
                cabecalhos={**cabecalhos, "Content-Type": "application/json"},
                corpo=json.dumps(corpo).encode("utf-8"),
            )
        self.respostas.append(r)
        return r

    def analisar(self, n: int) -> Resposta:
        """Análise do Amigão com um ``id_formulario`` novo, para não cair no Card já guardado."""
        corpo = formulario(id_formulario=f"0b6c4c3e-1d2a-4f8b-9c3d-5e6f7a8b9c{n:02d}")
        return self.pedir("POST", ANALISE, corpo, cabecalhos=CAB_SELLER)

    @property
    def viva(self) -> ConfiguracaoViva:
        viva: ConfiguracaoViva = self.app.state.configuracao
        return viva

    def conteudo(self, item: str) -> dict[str, Any]:
        conjunto = self.viva.vigente().conjunto()
        return conjunto.global_ if item == "global" else conjunto.agentes[item]

    def eventos(self, nome: str) -> list[EntradaLog]:
        return [e for e in self.app.state.log.consultar() if e.evento == nome]

    def log_em_texto(self) -> str:
        return repr(list(self.app.state.log.consultar()))

    def respostas_em_texto(self) -> str:
        return "\n".join(r.corpo.decode("utf-8") for r in self.respostas)


@pytest.fixture
def raiz_limpa(ambiente_amigao: Path, monkeypatch: pytest.MonkeyPatch) -> Path:  # noqa: F811
    """Ambiente da raiz com os relógios fixos e nenhum segredo de LLM nas variáveis."""
    for nome in NOMES_LLM:
        monkeypatch.delenv(nome, raising=False)
    log_original = LogEstruturado
    monkeypatch.setattr(composicao, "agora_utc", _relogio)
    monkeypatch.setattr(
        composicao, "LogEstruturado", lambda repo, **kw: log_original(repo, relogio=_relogio, **kw)
    )
    monkeypatch.setattr(
        composicao_app, "montar_console_admin", partial(montar_console_admin, relogio=_relogio)
    )
    return ambiente_amigao


@pytest.fixture
def subir(raiz_limpa: Path) -> Callable[[], Raiz]:
    return lambda: Raiz(app_do_ambiente([SELLER]))


@pytest.fixture
def raiz(subir: Callable[[], Raiz]) -> Raiz:
    return subir()


@pytest.fixture
def aprovador(raiz_limpa: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Aprovador]:
    """Troca só o testador de conexão da raiz por um aprovado. O cofre continua o ``CofreLLM``."""
    testador = Aprovador()

    def montar(
        *,
        ambiente: str,  # noqa: F811  (nome do argumento de ``montar_console_admin``)
        configuracao: ConfiguracaoViva,
        lgpd_md: Path | None,
    ) -> ServicoConsoleAdmin:
        return ServicoConsoleAdmin.para_ambiente(
            ambiente,
            configuracao,
            segredo_presente=CofreLLM().presente,
            relogio=_relogio,
            lgpd_md=lgpd_md,
            testador=testador,
        )

    monkeypatch.setattr(composicao_app, "montar_console_admin", montar)
    yield testador


# --------------------------------------------------------------------------- acesso negado


ROTAS_DO_CONSOLE: Final[list[tuple[str, str, Any]]] = [
    ("GET", _config("amigao"), None),
    ("PUT", _config("amigao"), {"habilitado": False}),
    ("GET", _config("explicador_amigao") + "/efetiva", None),
    ("GET", "/v1/admin/agentes/amigao/versoes", None),
    ("POST", "/v1/admin/agentes/amigao/rollback", {"versao": 1}),
    ("GET", PERFIS, None),
    ("POST", PERFIS, PERFIL_OPENAI),
    ("PUT", f"{PERFIS}/simulado-padrao", {"id": "simulado-padrao", "provedor": "simulado"}),
    ("POST", f"{PERFIS}/simulado-padrao/testar", None),
    ("PUT", MODO, {"modo_simulado": False}),
    ("GET", ORCAMENTO, None),
    ("GET", "/v1/metricas", None),
]


def test_seller_e_anonimo_nao_entram_no_console_e_cada_tentativa_vai_ao_log(raiz: Raiz) -> None:
    """Req 44.9: o seller recebe 403 em cada operação do Console_Admin e a tentativa fica no
    Log_Estruturado com o usuário. Sem identidade, 401. Nenhuma tentativa cria versão."""
    versao = raiz.viva.vigente().versao
    for metodo, caminho, corpo in ROTAS_DO_CONSOLE:
        negado = raiz.pedir(metodo, caminho, corpo, cabecalhos=CAB_SELLER)
        assert (negado.status, negado.json()["codigo"]) == (403, "ACESSO_NEGADO"), caminho
        anonimo = raiz.pedir(metodo, caminho, corpo, cabecalhos={})
        assert anonimo.status == 401, caminho
    assert raiz.viva.vigente().versao == versao
    negados = [e for e in raiz.eventos("api_erro") if e.resultado["status"] == 403]
    assert len(negados) == len(ROTAS_DO_CONSOLE)
    assert {e.detalhes["usuario_id"] for e in negados} == {f"seller:{SELLER}"}
    assert {e.ts for e in negados} == {INSTANTE}, "o log usa o relógio injetado"
    assert raiz.eventos("config_alterada") == []


# --------------------------------------------------------------------------- edição e validação


def test_edicao_invalida_mostra_cada_campo_e_motivo_e_nao_muda_a_versao(raiz: Raiz) -> None:
    """Req 44.8, 44.12 e 32.3: todas as violações voltam juntas, cada uma com campo e motivo, e o
    valor com formato de chave não volta na resposta nem vai ao log."""
    antes = raiz.viva.vigente().versao
    conteudo = raiz.conteudo("amigao")
    conteudo["limites"] = {**conteudo.get("limites", {}), "amostra_minima": 0}
    conteudo["texto_padrao"] = f"Fale com a equipe {SEGREDO}"
    conteudo["subagentes"]["benchmark_preco"]["llm"] = {"perfil": "simulado-padrao"}
    r = raiz.pedir("PUT", _config("amigao"), conteudo)
    corpo = r.json()
    # Com violação de LLM em subagente SQL, o código é LLM_NAO_PERMITIDO (contrato Erro422Config).
    assert (r.status, corpo["codigo"]) == (422, "LLM_NAO_PERMITIDO")
    assert erros_de_esquema("erro.json", corpo) == []
    motivos = {(d["campo"], d["motivo"]) for d in corpo["detalhes"]}
    assert ("limites.amostra_minima", "limiar_invalido") in motivos
    assert ("texto_padrao", "segredo_em_configuracao") in motivos
    assert any(m == "llm_nao_permitido" for _, m in motivos)
    assert SEGREDO not in r.corpo.decode() and SEGREDO not in raiz.log_em_texto()
    assert raiz.viva.vigente().versao == antes and raiz.eventos("config_alterada") == []


def test_troca_de_perfil_llm_do_agente_ponta_a_ponta_sem_chamar_o_provedor(
    aprovador: Aprovador, subir: Callable[[], Raiz], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Req 44.2, 44.3, 44.10 e 36.1: o Administrador cadastra e ativa um perfil real, o põe como
    modelo de IA do Amigão com o simulado de reserva, e a configuração efetiva mostra a origem.
    Com o Modo_Simulado ligado, a análise do seller continua saindo do simulado, sem rede, mesmo
    com o perfil real ativo na cadeia (AR-P16)."""
    monkeypatch.setenv("OPENAI_API_KEY", SEGREDO)
    raiz = subir()
    assert raiz.pedir("POST", PERFIS, PERFIL_OPENAI).status == 201
    ativado = raiz.pedir("PUT", f"{PERFIS}/openai-gpt", {**PERFIL_OPENAI, "ativo": True})
    assert ativado.status == 200 and aprovador.chamadas == ["openai-gpt"]
    perfil_inexistente = raiz.conteudo("amigao")
    perfil_inexistente["llm"] = {"perfil": "nao-cadastrado"}
    r = raiz.pedir("PUT", _config("amigao"), perfil_inexistente)
    assert r.status == 422
    assert {"campo": "llm.perfil", "motivo": "perfil_inexistente"} in [
        {"campo": d["campo"], "motivo": d["motivo"]} for d in r.json()["detalhes"]
    ]

    antes = raiz.viva.vigente().versao
    conteudo = raiz.conteudo("amigao")
    conteudo["llm"] = {**conteudo.get("llm", {}), "perfil": "openai-gpt"}
    conteudo["llm"]["fallback"] = ["simulado-padrao"]
    r = raiz.pedir("PUT", _config("amigao"), conteudo)
    assert r.status == 200, r.corpo
    assert r.json()["versao"] == antes + 1 and r.json()["conteudo"]["llm"]["perfil"] == "openai-gpt"
    alteracao = raiz.eventos("config_alterada")[-1]
    assert alteracao.detalhes["item"] == "amigao" and alteracao.detalhes["origem"] == "edicao"
    assert {"campo": "llm.perfil", "anterior": None, "novo": "openai-gpt"} in alteracao.detalhes[
        "alteracoes"
    ]

    efetiva = raiz.pedir("GET", _config("explicador_amigao") + "/efetiva").json()
    origem = {c["caminho"]: (c["valor"], c["origem"]) for c in efetiva["campos"]}
    assert origem["llm.perfil"] == ("openai-gpt", "agente")
    assert origem["llm.fallback"] == (["simulado-padrao"], "agente")

    analise = raiz.analisar(1)
    assert analise.status == 200, analise.corpo
    assert analise.json()["modo_simulado"] is True
    chamadas = raiz.eventos(EVENTO_CHAMADA_LLM)
    assert chamadas, "a análise do Amigão passa pelo Gateway_LLM"
    assert {e.detalhes["perfil"] for e in chamadas} == {"simulado-padrao"}
    # Sem tentativa no perfil real: uma tentativa bloqueada pela rede viraria ``llm_fallback``.
    assert all(e.detalhes["fallback"] is False for e in chamadas)
    assert raiz.eventos("llm_fallback") == []


def test_desligar_e_religar_o_agente_vale_na_hora_para_o_seller(raiz: Raiz) -> None:
    """Req 44.4, 29.7 e 30.3: desligar o Amigão no Console fecha a análise do seller com 409 na
    próxima requisição, sem reiniciar, e religar a reabre."""
    assert raiz.analisar(1).status == 200
    v1 = raiz.viva.vigente().versao
    desligado = raiz.pedir(
        "PUT", _config("amigao"), {**raiz.conteudo("amigao"), "habilitado": False}
    )
    assert desligado.status == 200 and desligado.json()["versao"] == v1 + 1
    r = raiz.analisar(2)
    assert (r.status, r.json()["codigo"]) == (409, "AGENTE_DESABILITADO")
    religado = raiz.pedir("PUT", _config("amigao"), {**raiz.conteudo("amigao"), "habilitado": True})
    assert religado.status == 200 and religado.json()["versao"] == v1 + 2
    assert raiz.analisar(3).status == 200
    assert [e.detalhes["alteracoes"] for e in raiz.eventos("config_alterada")] == [
        [{"campo": "habilitado", "anterior": None, "novo": False}],
        [{"campo": "habilitado", "anterior": False, "novo": True}],
    ]


# --------------------------------------------------------------------------- versões e rollback


def test_historico_tem_data_responsavel_e_diff_e_o_rollback_vale_depois_de_reiniciar(
    subir: Callable[[], Raiz],
) -> None:
    """Req 44.6, 44.7, 30.5 e 30.6. O rollback só acontece com a versão escolhida no corpo: sem
    ela, 400 e nada muda (a confirmação na tela é do ``config.test.js``). A versão restaurada fica
    no Estado e vale na próxima subida."""
    raiz = subir()
    v1 = raiz.viva.vigente().versao
    original = raiz.conteudo("amigao")
    editado = {**original, "limites": {**original.get("limites", {}), "amostra_minima": 40}}
    assert raiz.pedir("PUT", _config("amigao"), editado).status == 200

    historico = raiz.pedir("GET", "/v1/admin/agentes/amigao/versoes").json()
    assert all(erros_de_componente(CONTRATO, "VersaoConfig", v) == [] for v in historico["versoes"])
    nova, anterior = historico["versoes"][:2]
    assert (nova["versao"], anterior["versao"]) == (v1 + 1, v1)
    assert nova["responsavel"] == "admin-demo" and nova["ts"] == "2018-08-29T12:00:00Z"
    assert nova["diff"] == [{"caminho": "limites.amostra_minima", "anterior": None, "novo": 40}]
    assert nova["hash"] != anterior["hash"]

    sem_versao = raiz.pedir("POST", "/v1/admin/agentes/amigao/rollback", {})
    assert (sem_versao.status, sem_versao.json()["codigo"]) == (400, "REQUISICAO_INVALIDA")
    inexistente = raiz.pedir("POST", "/v1/admin/agentes/amigao/rollback", {"versao": 999})
    assert inexistente.status == 404
    assert raiz.viva.vigente().versao == v1 + 1

    r = raiz.pedir("POST", "/v1/admin/agentes/amigao/rollback", {"versao": v1})
    assert r.status == 200 and r.json()["versao"] == v1 + 2
    assert r.json()["conteudo"] == original
    rollback = raiz.eventos("config_alterada")[-1]
    assert (rollback.detalhes["origem"], rollback.detalhes["rollback_de"]) == ("rollback", v1)
    assert rollback.detalhes["alteracoes"] == [
        {"campo": "limites.amostra_minima", "anterior": 40, "novo": None}
    ]

    depois = subir()
    assert depois.viva.vigente().versao == v1 + 2
    assert depois.conteudo("amigao") == original
    versoes = depois.pedir("GET", "/v1/admin/agentes/amigao/versoes").json()["versoes"]
    assert [v["versao"] for v in versoes[:3]] == [v1 + 2, v1 + 1, v1]


# --------------------------------------------------------------------------- segredos


def test_segredo_ausente_mostra_o_nome_e_impede_a_ativacao_ate_entrar_no_cofre(
    raiz: Raiz, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Req 32.6, 32.7 e 34.6: o perfil fica indisponível com o nome do segredo ausente. Quando a
    variável entra no ambiente, a presença muda sem reiniciar."""
    assert raiz.pedir("POST", PERFIS, PERFIL_ANTHROPIC).status == 201
    perfil = next(
        p for p in raiz.pedir("GET", PERFIS).json()["itens"] if p["id"] == "anthropic-claude"
    )
    assert erros_de_componente(CONTRATO, "PerfilLlm", perfil) == []
    assert (perfil["segredo_ref"], perfil["segredo_presente"]) == ("OLIST_LLM_ANTHROPIC", False)
    assert perfil["disponibilidade"] == "indisponivel" and perfil["ativo"] is False

    r = raiz.pedir("PUT", f"{PERFIS}/anthropic-claude", {**PERFIL_ANTHROPIC, "ativo": True})
    assert (r.status, r.json()["codigo"]) == (422, "PERFIL_INDISPONIVEL")
    assert r.json()["detalhes"] == [{"campo": "segredo_ref", "motivo": "segredo_ausente"}]
    assert "OLIST_LLM_ANTHROPIC" in r.json()["mensagem"]
    teste = raiz.pedir("POST", f"{PERFIS}/anthropic-claude/testar").json()
    assert (teste["ok"], teste["motivo"]) == (False, "segredo_ausente")

    monkeypatch.setenv("OLIST_LLM_ANTHROPIC", SEGREDO_OPACO)
    perfil = next(
        p for p in raiz.pedir("GET", PERFIS).json()["itens"] if p["id"] == "anthropic-claude"
    )
    assert (perfil["segredo_presente"], perfil["disponibilidade"]) == (True, "disponivel")
    assert SEGREDO_OPACO not in raiz.respostas_em_texto()


@pytest.mark.parametrize("nome", ["PSEUDONIMO_CHAVE", "REATIVACAO_SALT"])
def test_segredo_da_plataforma_nao_vira_segredo_ref_de_perfil(
    raiz: Raiz, monkeypatch: pytest.MonkeyPatch, nome: str
) -> None:
    """Req 32.1 (AR-P17): mesmo presente no ambiente, um segredo da Plataforma é recusado como
    ``segredo_ref`` com ``formato_invalido``, nenhum perfil é gravado e o valor não sai."""
    monkeypatch.setenv(nome, SEGREDO_OPACO)
    versao = raiz.viva.vigente().versao
    corpo = {**PERFIL_OPENAI, "id": "openai-plataforma", "segredo_ref": nome}
    r = raiz.pedir("POST", PERFIS, corpo)
    assert (r.status, r.json()["codigo"]) == (422, "CONFIG_INVALIDA")
    assert {"campo": "perfis[1].segredo_ref", "motivo": "formato_invalido"} in [
        {"campo": d["campo"], "motivo": d["motivo"]} for d in r.json()["detalhes"]
    ]
    assert raiz.viva.vigente().versao == versao
    ids = [p["id"] for p in raiz.pedir("GET", PERFIS).json()["itens"]]
    assert ids == ["simulado-padrao"]
    assert SEGREDO_OPACO not in raiz.respostas_em_texto()
    assert SEGREDO_OPACO not in raiz.log_em_texto()


def test_nenhum_valor_de_segredo_sai_em_resposta_ou_log_no_ciclo_do_console(
    raiz: Raiz, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Req 32.4, 32.5, 32.7 e 44.10: com dois segredos no ambiente (um com formato de chave e um
    opaco), o Administrador percorre cadastro, edição, teste, ativação, configuração efetiva,
    histórico e rollback. Nenhuma resposta nem entrada do log traz o valor. O nome aparece."""
    monkeypatch.setenv("OPENAI_API_KEY", SEGREDO)
    monkeypatch.setenv("OLIST_LLM_ANTHROPIC", SEGREDO_OPACO)
    v1 = raiz.viva.vigente().versao
    raiz.pedir("POST", PERFIS, PERFIL_OPENAI)
    raiz.pedir("POST", PERFIS, PERFIL_ANTHROPIC)
    raiz.pedir("PUT", f"{PERFIS}/openai-gpt", {**PERFIL_OPENAI, "modelo": "gpt-x"})
    raiz.pedir("POST", f"{PERFIS}/openai-gpt/testar")
    raiz.pedir("PUT", f"{PERFIS}/anthropic-claude", {**PERFIL_ANTHROPIC, "ativo": True})
    raiz.pedir("POST", PERFIS, {**PERFIL_OPENAI, "id": "com-chave", "api_key": SEGREDO})
    conteudo = raiz.conteudo("amigao")
    conteudo["llm"] = {**conteudo.get("llm", {}), "perfil": "openai-gpt"}
    raiz.pedir("PUT", _config("amigao"), conteudo)
    raiz.pedir("GET", _config("amigao"))
    raiz.pedir("GET", _config("explicador_amigao") + "/efetiva")
    raiz.pedir("GET", "/v1/admin/agentes/perfis/versoes")
    raiz.pedir("GET", "/v1/admin/agentes/amigao/versoes")
    raiz.pedir("POST", "/v1/admin/agentes/amigao/rollback", {"versao": v1})
    raiz.pedir("PUT", MODO, {"modo_simulado": False})
    perfis = raiz.pedir("GET", PERFIS).json()["itens"]

    assert {(p["id"], p["segredo_ref"], p["segredo_presente"]) for p in perfis} >= {
        ("openai-gpt", "OPENAI_API_KEY", True),
        ("anthropic-claude", "OLIST_LLM_ANTHROPIC", True),
    }
    assert all(r.status < 500 for r in raiz.respostas), raiz.respostas_em_texto()
    respostas, log = raiz.respostas_em_texto(), raiz.log_em_texto()
    for valor in (SEGREDO, SEGREDO_OPACO):
        assert valor not in respostas
        assert valor not in log
    assert "OPENAI_API_KEY" in log, "o nome do segredo é visível no diff do perfil"


# --------------------------------------------------------------------------- orçamento


def test_alerta_de_80_por_cento_do_orcamento_chega_ao_console(raiz: Raiz) -> None:
    """Req 34.4 e 34.8: abaixo de 80% o Console recebe ``alerta = false``. Com o limite do Amigão
    reduzido para que o consumo já registrado passe de 80% sem chegar a 100%, recebe
    ``alerta = true`` com o percentual. O consumo vem das chamadas reais do Gateway da raiz."""
    assert raiz.analisar(1).status == 200
    antes = raiz.pedir("GET", f"{ORCAMENTO}?agente=amigao")
    assert antes.status == 200 and erros_de_componente(CONTRATO, "OrcamentoLlm", antes.json()) == []
    consumo = antes.json()["consumo"]
    assert consumo > 0 and antes.json()["alerta"] is False

    limite = math.ceil(consumo * 100 / 85)  # consumo entre 80% e 100% do limite
    conteudo = raiz.conteudo("amigao")
    conteudo["orcamento_llm"] = {
        "unidade": "tokens",
        "limite": limite,
        "periodo": "mensal",
        "alerta_pct": 80,
    }
    assert raiz.pedir("PUT", _config("amigao"), conteudo).status == 200
    depois = raiz.pedir("GET", ORCAMENTO).json()
    assert erros_de_componente(CONTRATO, "OrcamentoLlm", depois) == []
    assert (depois["agente"], depois["alerta"], depois["limite"]) == ("amigao", True, limite)
    assert 80 <= depois["consumo_pct"] < 100
    assert depois["consumo"] == consumo


# ------------------------------------------------------------------ ativação e Modo_Simulado


def test_na_raiz_o_teste_sem_rede_impede_ativar_perfil_real_e_o_modo_simulado_nao_desliga(
    raiz: Raiz, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Req 34.6 e 36.4 (ADM-P2, ADM-P7): com o segredo presente, o teste de conexão da raiz falha
    fechado para o provedor real. A ativação é impedida, a falha fica no ``ultimo_teste`` e o
    Modo_Simulado não desliga sem perfil real ativo."""
    monkeypatch.setenv("OPENAI_API_KEY", SEGREDO)
    raiz.pedir("POST", PERFIS, PERFIL_OPENAI)
    versao = raiz.viva.vigente().versao
    r = raiz.pedir("PUT", f"{PERFIS}/openai-gpt", {**PERFIL_OPENAI, "ativo": True})
    assert (r.status, r.json()["codigo"]) == (422, "CONFIG_INVALIDA")
    assert r.json()["detalhes"] == [{"campo": "ativo", "motivo": "teste_conexao_falhou"}]
    perfil = next(p for p in raiz.pedir("GET", PERFIS).json()["itens"] if p["id"] == "openai-gpt")
    assert perfil["ativo"] is False
    assert perfil["ultimo_teste"] == {
        "ok": False,
        "latencia_ms": None,
        "motivo": "teste_indisponivel",
        "ts": "2018-08-29T12:00:00Z",
    }
    assert raiz.eventos("perfil_llm_ativacao_alterada") == []
    assert conexao_sem_rede(PERFIL_OPENAI).motivo == "teste_indisponivel"

    modo = raiz.pedir("PUT", MODO, {"modo_simulado": False})
    assert (modo.status, modo.json()["detalhes"]) == (
        422,
        [{"campo": "modo_simulado", "motivo": "sem_perfil_real_ativo"}],
    )
    assert raiz.viva.vigente().modo_simulado() is True and raiz.viva.vigente().versao == versao
    assert raiz.analisar(1).json()["modo_simulado"] is True


def test_alternar_o_modo_simulado_muda_os_cards_por_recarga_quente(
    aprovador: Aprovador, subir: Callable[[], Raiz], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Req 36.4, 36.7, 44.3, 44.5 e 34.6: com um perfil real ativo (teste aprovado), o Modo_Simulado
    desliga e o próximo Card já sai com ``modo_simulado = false``, sem reiniciar. Religar volta a
    marcar os Cards. O Amigão aponta para um perfil real inativo, com o simulado de reserva: fora
    do Modo_Simulado o perfil inativo sai da cadeia sem tentativa (AR-P16), e nada sai pela rede."""
    monkeypatch.setenv("OPENAI_API_KEY", SEGREDO)
    monkeypatch.setenv("OLIST_LLM_ANTHROPIC", SEGREDO_OPACO)
    raiz = subir()
    assert raiz.pedir("POST", PERFIS, PERFIL_OPENAI).status == 201
    assert raiz.pedir("POST", PERFIS, PERFIL_ANTHROPIC).status == 201
    conteudo = raiz.conteudo("amigao")
    conteudo["llm"] = {**conteudo.get("llm", {}), "perfil": "anthropic-claude"}
    conteudo["llm"]["fallback"] = ["simulado-padrao"]
    assert raiz.pedir("PUT", _config("amigao"), conteudo).status == 200
    ativado = raiz.pedir("PUT", f"{PERFIS}/openai-gpt", {**PERFIL_OPENAI, "ativo": True})
    assert ativado.status == 200 and ativado.json()["ativo"] is True
    assert aprovador.chamadas == ["openai-gpt"]
    (ativacao,) = raiz.eventos("perfil_llm_ativacao_alterada")
    assert ativacao.detalhes["responsavel"] == "admin-demo"

    antes = raiz.viva.vigente().versao
    desligado = raiz.pedir("PUT", MODO, {"modo_simulado": False})
    assert (desligado.status, desligado.json()) == (200, {"modo_simulado": False})
    assert raiz.viva.vigente().versao == antes + 1
    card = raiz.analisar(1)
    assert card.status == 200 and card.json()["modo_simulado"] is False
    chamadas = raiz.eventos(EVENTO_CHAMADA_LLM)
    assert chamadas and {e.detalhes["perfil"] for e in chamadas} == {"simulado-padrao"}
    assert raiz.eventos("llm_fallback") == [], "o perfil inativo não recebe tentativa"

    assert raiz.pedir("PUT", MODO, {"modo_simulado": True}).json() == {"modo_simulado": True}
    assert raiz.analisar(2).json()["modo_simulado"] is True
    assert [e.detalhes["alteracoes"] for e in raiz.eventos("config_alterada")][-2:] == [
        [{"campo": "modo_simulado", "anterior": None, "novo": False}],
        [{"campo": "modo_simulado", "anterior": False, "novo": True}],
    ]
    for valor in (SEGREDO, SEGREDO_OPACO):
        assert valor not in raiz.respostas_em_texto() and valor not in raiz.log_em_texto()
