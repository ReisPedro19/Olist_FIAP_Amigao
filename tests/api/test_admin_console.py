"""Testes de exemplo da API administrativa (tarefa 22.1).

Requisitos: 44.10, 44.11, 44.12, 30.9, 29.11 e 36.4.

Também cobrem 32.6 e 32.7 (nome e presença do segredo, perfil indisponível), 34.5 e 34.6 (teste
de conexão e ativação impedida), 47.8 e 47.10 (transferência internacional e RIPD) e 30.5 e 30.6
(rollback e histórico). Modo_Simulado, sem rede, sem credenciais e com relógio injetado.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from olist.api.app import CONTRATO_OPENAPI
from olist.nucleo.configuracao.auditoria import diff_sem_segredos
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.console_admin import (
    ResultadoConexao,
    ripd_aprovado,
    transferencia_internacional,
)
from olist.nucleo.configuracao.console_admin import testar_sem_rede as conexao_sem_rede
from olist.nucleo.configuracao.versoes import Diferenca, VersaoConfiguracao
from tests.api.apoio_admin import (
    INSTANTE,
    PERFIL_REAL,
    SEGREDO,
    SELLER,
    FalsoTestador,
    MontagemAdmin,
)
from tests.api.contratos import erros_de_componente

CONTRATO = yaml.safe_load(CONTRATO_OPENAPI.read_text(encoding="utf-8"))
PERFIS = "/v1/admin/perfis-llm"
PERFIL = f"{PERFIS}/{PERFIL_REAL['id']}"
MODO = "/v1/admin/modo-simulado"


def _config(agente: str) -> str:
    return f"/v1/admin/agentes/{agente}/config"


# --------------------------------------------------------------------------- RBAC (44.9, 44.11)

ROTAS_ADMIN: list[tuple[str, str, Any]] = [
    ("GET", _config("amigao"), None),
    ("PUT", _config("amigao"), {"habilitado": False}),
    ("GET", _config("amigao") + "/efetiva", None),
    ("GET", "/v1/admin/agentes/amigao/versoes", None),
    ("POST", "/v1/admin/agentes/amigao/rollback", {"versao": 1}),
    ("GET", PERFIS, None),
    ("POST", PERFIS, PERFIL_REAL),
    ("PUT", PERFIL, PERFIL_REAL),
    ("POST", PERFIL + "/testar", None),
    ("PUT", MODO, {"modo_simulado": False}),
]


@pytest.mark.parametrize(("metodo", "caminho", "corpo"), ROTAS_ADMIN)
def test_seller_recebe_acesso_negado_em_toda_rota_e_a_tentativa_vai_ao_log(
    metodo: str, caminho: str, corpo: Any
) -> None:
    m = MontagemAdmin()
    versao = m.viva.vigente().versao
    r = m.pedir(metodo, caminho, corpo, cabecalhos=SELLER)
    assert (r.status, r.json()["codigo"]) == (403, "ACESSO_NEGADO")
    assert m.viva.vigente().versao == versao, "o seller não pode criar versão"
    (negado,) = m.eventos("api_erro")
    assert negado.detalhes["usuario_id"] == "seller:loja_1"
    assert negado.resultado == {"status": 403, "codigo": "ACESSO_NEGADO"}


# --------------------------------------------------------------------------- configuração


def test_get_config_devolve_a_versao_ativa_do_agente_no_esquema() -> None:
    m = MontagemAdmin()
    r = m.pedir("GET", _config("amigao"))
    corpo = r.json()
    assert r.status == 200
    assert erros_de_componente(CONTRATO, "ConfigVersao", corpo) == []
    assert corpo["agente_id"] == "amigao" and corpo["conteudo"] == m.conteudo("amigao")


def test_get_config_omite_segredo_mesmo_em_linha_gravada_sem_validacao() -> None:
    """Defesa em profundidade (Req 32.5): uma linha antiga ou corrompida de ``config_versao`` com
    segredo não sai na resposta, mesmo sem ter passado pela validação."""
    m = MontagemAdmin()
    proxima = m.viva.vigente().versao + 1
    conteudo = {**m.conteudo("amigao"), "llm": {"api_key": "valor-cru"}, "texto_padrao": SEGREDO}
    m.repo_versoes.gravar(
        [VersaoConfiguracao.criar("amigao", proxima, INSTANTE, "legado", conteudo)]
    )
    m.viva.iniciar(carregar_conjunto(), "carga-inicial")  # publica a linha gravada por fora
    r = m.pedir("GET", _config("amigao"))
    assert r.status == 200 and r.json()["versao"] == proxima
    assert "valor-cru" not in r.corpo.decode() and SEGREDO not in r.corpo.decode()


@pytest.mark.parametrize("item", ["perfis", "explicador_amigao", "nao_existe"])
def test_get_config_de_perfis_subagente_ou_inexistente_da_404(item: str) -> None:
    r = MontagemAdmin().pedir("GET", _config(item))
    assert (r.status, r.json()["codigo"]) == (404, "RECURSO_NAO_ENCONTRADO")


def test_desabilitar_agente_cria_versao_recarrega_e_registra_campo_anterior_e_novo() -> None:
    """Req 44.4, 29.7, 30.3 e 44.10."""
    m = MontagemAdmin()
    antes = m.viva.vigente().versao
    conteudo = {**m.conteudo("amigao"), "habilitado": False}
    r = m.pedir("PUT", _config("amigao"), conteudo)
    assert r.status == 200 and r.json()["versao"] == antes + 1
    assert m.viva.vigente().esta_habilitado("amigao") is False
    (alteracao,) = m.eventos("config_alterada")
    assert alteracao.versao_config == antes + 1
    assert alteracao.correlacao == r.cabecalhos["x-correlacao"]
    assert alteracao.detalhes["responsavel"] == "admin-demo"
    assert alteracao.detalhes["item"] == "amigao" and alteracao.detalhes["origem"] == "edicao"
    assert alteracao.detalhes["alteracoes"] == [
        {"campo": "habilitado", "anterior": None, "novo": False}
    ]


def test_put_igual_ao_ativo_nao_cria_versao_nem_registro() -> None:
    m = MontagemAdmin()
    antes = m.viva.vigente().versao
    r = m.pedir("PUT", _config("amigao"), m.conteudo("amigao"))
    assert r.status == 200 and r.json()["versao"] <= antes
    assert m.viva.vigente().versao == antes and m.eventos("config_alterada") == []


def test_config_invalida_traz_campo_e_motivo_sem_eco_do_valor_e_mantem_a_versao() -> None:
    """Req 44.12, 30.4, 32.3."""
    m = MontagemAdmin()
    antes = m.viva.vigente().versao
    conteudo = {**m.conteudo("amigao"), "texto_padrao": f"Chave {SEGREDO}"}
    r = m.pedir("PUT", _config("amigao"), conteudo)
    corpo = r.json()
    assert (r.status, corpo["codigo"]) == (422, "CONFIG_INVALIDA")
    assert {"campo": "texto_padrao", "motivo": "segredo_em_configuracao"} in corpo["detalhes"]
    assert SEGREDO not in r.corpo.decode() and SEGREDO not in m.log_em_texto()
    assert m.viva.vigente().versao == antes


def test_llm_em_subagente_sql_da_llm_nao_permitido() -> None:
    m = MontagemAdmin()
    conteudo = m.conteudo("amigao")
    conteudo["subagentes"]["benchmark_preco"]["llm"] = {"perfil": "simulado-padrao"}
    r = m.pedir("PUT", _config("amigao"), conteudo)
    assert (r.status, r.json()["codigo"]) == (422, "LLM_NAO_PERMITIDO")


def test_config_efetiva_do_subagente_traz_a_origem_de_cada_valor() -> None:
    """Req 29.11, 29.8: o S6 herda o perfil da Global e o limiar sobreposto pelo agente."""
    m = MontagemAdmin()
    conteudo = m.conteudo("amigao")
    conteudo["limites"] = {**conteudo.get("limites", {}), "amostra_minima": 12}
    conteudo["subagentes"]["explicador_amigao"]["llm"] = {"temperatura": 0.5}
    assert m.pedir("PUT", _config("amigao"), conteudo).status == 200
    r = m.pedir("GET", _config("explicador_amigao") + "/efetiva")
    corpo = r.json()
    assert r.status == 200
    assert erros_de_componente(CONTRATO, "ConfigEfetiva", corpo) == []
    origem = {c["caminho"]: (c["valor"], c["origem"]) for c in corpo["campos"]}
    assert origem["llm.temperatura"] == (0.5, "subagente")
    assert origem["limites.amostra_minima"] == (12, "agente")
    assert origem["llm.perfil"] == ("simulado-padrao", "global")
    assert corpo["versao"] == m.viva.vigente().versao


def test_config_efetiva_de_subagente_sql_nao_traz_campos_de_llm() -> None:
    corpo = MontagemAdmin().pedir("GET", _config("benchmark_preco") + "/efetiva").json()
    assert not any(c["caminho"].startswith("llm.") for c in corpo["campos"])


# --------------------------------------------------------------------------- versões e rollback


def test_historico_tem_data_responsavel_hash_e_diff_e_rollback_cria_versao_nova() -> None:
    """Req 30.5, 30.6, 30.9, 44.6."""
    m = MontagemAdmin()
    v1 = m.viva.vigente().versao
    original = m.conteudo("amigao")
    assert m.pedir("PUT", _config("amigao"), {**original, "habilitado": False}).status == 200
    historico = m.pedir("GET", "/v1/admin/agentes/amigao/versoes").json()
    assert [v["versao"] for v in historico["versoes"]] == [v1 + 1, v1]
    assert historico["versoes"][0]["diff"] == [
        {"caminho": "habilitado", "anterior": None, "novo": False}
    ]
    assert historico["versoes"][0]["responsavel"] == "admin-demo"
    r = m.pedir("POST", "/v1/admin/agentes/amigao/rollback", {"versao": v1})
    assert r.status == 200 and r.json()["versao"] == v1 + 2
    assert r.json()["conteudo"] == original and m.viva.vigente().esta_habilitado("amigao")
    rollback = m.eventos("config_alterada")[-1]
    assert rollback.detalhes["origem"] == "rollback" and rollback.detalhes["rollback_de"] == v1
    assert len(m.pedir("GET", "/v1/admin/agentes/amigao/versoes").json()["versoes"]) == 3


def test_rollback_repetido_e_idempotente() -> None:
    m = MontagemAdmin()
    v1 = m.viva.vigente().versao
    m.pedir("PUT", _config("amigao"), {**m.conteudo("amigao"), "habilitado": False})
    primeiro = m.pedir("POST", "/v1/admin/agentes/amigao/rollback", {"versao": v1}).json()
    segundo = m.pedir("POST", "/v1/admin/agentes/amigao/rollback", {"versao": v1}).json()
    assert primeiro == segundo and m.viva.vigente().versao == v1 + 2
    assert len(m.eventos("config_alterada")) == 2


def test_rollback_da_global_registra_a_volta_do_interruptor_da_ia() -> None:
    """Req 47.7: todo caminho que cria versão da Global grava ``ia_habilitada_alterada``."""
    m = MontagemAdmin()
    v1 = m.viva.vigente().versao
    m.pedir("PUT", _config("global"), {**m.conteudo("global"), "ia_habilitada": False})
    m.pedir("POST", "/v1/admin/agentes/global/rollback", {"versao": v1})
    valores = [e.detalhes["valor_novo"] for e in m.eventos("ia_habilitada_alterada")]
    assert valores == [False, True] and m.viva.vigente().ia_habilitada() is True


@pytest.mark.parametrize("corpo", [{"versao": "1"}, {"versao": 1.0}, {}, {"versao": 1, "x": 1}])
def test_rollback_com_corpo_fora_da_forma_da_400(corpo: dict[str, Any]) -> None:
    r = MontagemAdmin().pedir("POST", "/v1/admin/agentes/amigao/rollback", corpo)
    assert (r.status, r.json()["codigo"]) == (400, "REQUISICAO_INVALIDA")


# --------------------------------------------------------------------------- Perfis_LLM


def test_lista_de_perfis_mostra_nome_e_presenca_do_segredo_nunca_o_valor() -> None:
    """Req 32.7, 44.3."""
    m = MontagemAdmin(segredos={"OPENAI_API_KEY": SEGREDO})
    assert m.pedir("POST", PERFIS, PERFIL_REAL).status == 201
    r = m.pedir("GET", PERFIS)
    corpo = r.json()
    assert r.status == 200
    perfil = next(p for p in corpo["itens"] if p["id"] == "openai-gpt")
    assert erros_de_componente(CONTRATO, "PerfilLlm", perfil) == []
    assert (perfil["segredo_ref"], perfil["segredo_presente"]) == ("OPENAI_API_KEY", True)
    assert perfil["disponibilidade"] == "disponivel" and perfil["ativo"] is False
    assert SEGREDO not in r.corpo.decode() and SEGREDO not in m.log_em_texto()
    simulado = next(p for p in corpo["itens"] if p["id"] == "simulado-padrao")
    assert simulado["ativo"] is True and simulado["transferencia_internacional"] is False


def test_segredo_ausente_marca_o_perfil_indisponivel_e_impede_a_ativacao() -> None:
    """Req 32.6: 422 PERFIL_INDISPONIVEL com o nome do segredo, sem chamar o teste."""
    testador = FalsoTestador()
    m = MontagemAdmin(testador=testador)
    m.pedir("POST", PERFIS, PERFIL_REAL)
    assert m.pedir("GET", PERFIS).json()["itens"][-1]["disponibilidade"] == "indisponivel"
    r = m.pedir("PUT", PERFIL, {**PERFIL_REAL, "ativo": True})
    corpo = r.json()
    assert (r.status, corpo["codigo"]) == (422, "PERFIL_INDISPONIVEL")
    assert corpo["detalhes"] == [{"campo": "segredo_ref", "motivo": "segredo_ausente"}]
    assert "OPENAI_API_KEY" in corpo["mensagem"] and testador.chamadas == []


def test_ativacao_com_teste_falho_e_impedida_e_o_console_ve_a_falha() -> None:
    """Req 34.6: o teste roda na hora da ativação."""
    m = MontagemAdmin(segredos={"OPENAI_API_KEY": SEGREDO}, testador=FalsoTestador(ok=False))
    m.pedir("POST", PERFIS, PERFIL_REAL)
    r = m.pedir("PUT", PERFIL, {**PERFIL_REAL, "ativo": True})
    assert (r.status, r.json()["detalhes"][0]["motivo"]) == (422, "teste_conexao_falhou")
    perfil = m.pedir("GET", PERFIS).json()["itens"][-1]
    assert perfil["ativo"] is False
    assert perfil["ultimo_teste"]["ok"] is False and perfil["ultimo_teste"]["motivo"] == "timeout"
    assert m.eventos("perfil_llm_ativacao_alterada") == []


def test_ativacao_aprovada_registra_responsavel_e_valores_e_nao_cria_versao() -> None:
    m = MontagemAdmin(segredos={"OPENAI_API_KEY": SEGREDO})
    m.pedir("POST", PERFIS, PERFIL_REAL)
    versao = m.viva.vigente().versao
    r = m.pedir("PUT", PERFIL, {**PERFIL_REAL, "ativo": True})
    assert r.status == 200 and r.json()["ativo"] is True
    assert r.json()["ultimo_teste"]["ok"] is True
    assert m.viva.vigente().versao == versao, "ativar não muda o conteúdo do perfil"
    (evento,) = m.eventos("perfil_llm_ativacao_alterada")
    assert dict(evento.detalhes) == {
        "responsavel": "admin-demo",
        "perfil_id": "openai-gpt",
        "valor_anterior": False,
        "valor_novo": True,
    }


def test_reativar_perfil_ja_ativo_nao_testa_nem_registra_ativacao() -> None:
    testador = FalsoTestador()
    m = MontagemAdmin(testador=testador)
    simulado = {"id": "simulado-padrao", "provedor": "simulado", "local": True, "ativo": True}
    r = m.pedir("PUT", f"{PERFIS}/simulado-padrao", simulado)
    assert r.status == 200 and r.json()["ativo"] is True
    assert testador.chamadas == [] and m.eventos("perfil_llm_ativacao_alterada") == []


def test_editar_o_perfil_cria_versao_registra_o_diff_e_apaga_o_ultimo_teste() -> None:
    m = MontagemAdmin(segredos={"OPENAI_API_KEY": SEGREDO})
    m.pedir("POST", PERFIS, PERFIL_REAL)
    m.pedir("POST", PERFIL + "/testar")
    r = m.pedir("PUT", PERFIL, {**PERFIL_REAL, "modelo": "gpt-x"})
    assert r.status == 200 and r.json()["ultimo_teste"] is None
    alteracao = m.eventos("config_alterada")[-1]
    assert alteracao.detalhes["item"] == "perfis"
    assert alteracao.detalhes["alteracoes"] == [
        {"campo": "perfis[openai-gpt].modelo", "anterior": "modelo-a-definir", "novo": "gpt-x"}
    ]


def test_cadastro_repetido_e_idempotente_e_conteudo_diferente_e_duplicado() -> None:
    m = MontagemAdmin()
    primeiro = m.pedir("POST", PERFIS, PERFIL_REAL)
    versao = m.viva.vigente().versao
    segundo = m.pedir("POST", PERFIS, PERFIL_REAL)
    assert (primeiro.status, segundo.status) == (201, 201)
    assert primeiro.json() == segundo.json() and m.viva.vigente().versao == versao
    r = m.pedir("POST", PERFIS, {**PERFIL_REAL, "modelo": "outro"})
    assert (r.status, r.json()["detalhes"]) == (
        422,
        [{"campo": "id", "motivo": "perfil_duplicado"}],
    )


@pytest.mark.parametrize(
    ("troca", "motivo"),
    [
        ({"provedor": "provedor_x"}, "provedor_nao_suportado"),
        ({"endpoint": f"https://api.exemplo.com/{SEGREDO}"}, "segredo_em_configuracao"),
        ({"regiao_processamento": None}, "campo_obrigatorio"),
        # 23.1 (B2): ``nome_segredo_llm`` restringe o nome. O motivo passou a ser o do padrão.
        ({"segredo_ref": "nome minusculo"}, "formato_invalido"),
        # Segredo da Plataforma não pode ser segredo_ref de Perfil_LLM (Req 32.1, Property 44).
        ({"segredo_ref": "PSEUDONIMO_CHAVE"}, "formato_invalido"),
        ({"segredo_ref": "REATIVACAO_SALT"}, "formato_invalido"),
    ],
)
def test_cadastro_invalido_da_422_com_campo_e_motivo(troca: dict[str, Any], motivo: str) -> None:
    m = MontagemAdmin()
    versao = m.viva.vigente().versao
    r = m.pedir("POST", PERFIS, {**PERFIL_REAL, **troca})
    assert (r.status, r.json()["codigo"]) == (422, "CONFIG_INVALIDA")
    assert motivo in {d["motivo"] for d in r.json()["detalhes"]}
    assert SEGREDO not in r.corpo.decode() and m.viva.vigente().versao == versao


def test_campo_extra_com_chave_de_api_e_recusado_sem_eco() -> None:
    m = MontagemAdmin()
    r = m.pedir("POST", PERFIS, {**PERFIL_REAL, "api_key": SEGREDO})
    assert (r.status, r.json()["codigo"]) == (400, "REQUISICAO_INVALIDA")
    assert SEGREDO not in r.corpo.decode() and SEGREDO not in m.log_em_texto()


def test_teste_de_conexao_devolve_resultado_e_grava_no_log() -> None:
    """Req 34.5: teste falho é resultado (200, ``ok = false``), não erro de rota."""
    m = MontagemAdmin(segredos={"OPENAI_API_KEY": SEGREDO}, testador=FalsoTestador(ok=False))
    m.pedir("POST", PERFIS, PERFIL_REAL)
    r = m.pedir("POST", PERFIL + "/testar")
    assert r.status == 200
    assert erros_de_componente(CONTRATO, "ResultadoTeste", r.json()) == []
    assert r.json() == {
        "ok": False,
        "latencia_ms": 1500,
        "motivo": "timeout",
        "ts": "2018-08-29T12:00:00Z",
    }
    (evento,) = m.eventos("perfil_llm_testado")
    assert evento.resultado == {"ok": False, "motivo": "timeout"}


def test_teste_com_segredo_ausente_nao_chama_o_provedor() -> None:
    testador = FalsoTestador()
    m = MontagemAdmin(testador=testador)
    m.pedir("POST", PERFIS, PERFIL_REAL)
    corpo = m.pedir("POST", PERFIL + "/testar").json()
    assert (corpo["ok"], corpo["motivo"]) == (False, "segredo_ausente")
    assert testador.chamadas == []


def test_ripd_ausente_impede_ativar_perfil_nao_local_fora_da_demo() -> None:
    """Req 47.10."""
    m = MontagemAdmin(segredos={"OPENAI_API_KEY": SEGREDO}, exige_ripd=True)
    m.pedir("POST", PERFIS, PERFIL_REAL)
    r = m.pedir("PUT", PERFIL, {**PERFIL_REAL, "ativo": True})
    assert (r.status, r.json()["detalhes"]) == (422, [{"campo": "ativo", "motivo": "ripd_ausente"}])
    coberto = MontagemAdmin(
        segredos={"OPENAI_API_KEY": SEGREDO}, exige_ripd=True, ripd_cobre=frozenset({"openai-gpt"})
    )
    coberto.pedir("POST", PERFIS, PERFIL_REAL)
    assert coberto.pedir("PUT", PERFIL, {**PERFIL_REAL, "ativo": True}).status == 200


# --------------------------------------------------------------------------- Modo_Simulado


def test_desligar_o_modo_simulado_sem_perfil_real_ativo_da_422_e_nada_muda() -> None:
    m = MontagemAdmin()
    versao = m.viva.vigente().versao
    ligado = m.pedir("PUT", MODO, {"modo_simulado": True})
    assert (ligado.status, ligado.json()) == (200, {"modo_simulado": True})
    assert m.viva.vigente().versao == versao, "pedir o estado atual não cria versão"
    r = m.pedir("PUT", MODO, {"modo_simulado": False})
    assert (r.status, r.json()["detalhes"]) == (
        422,
        [{"campo": "modo_simulado", "motivo": "sem_perfil_real_ativo"}],
    )
    assert m.viva.vigente().modo_simulado() is True and m.viva.vigente().versao == versao


def test_alternar_o_modo_simulado_recarrega_a_quente_e_registra() -> None:
    """Req 36.4, 44.5, 44.10."""
    m = MontagemAdmin(segredos={"OPENAI_API_KEY": SEGREDO})
    m.pedir("POST", PERFIS, PERFIL_REAL)
    m.pedir("PUT", PERFIL, {**PERFIL_REAL, "ativo": True})
    antes = m.viva.vigente()
    r = m.pedir("PUT", MODO, {"modo_simulado": False})
    assert (r.status, r.json()) == (200, {"modo_simulado": False})
    assert m.viva.vigente().modo_simulado() is False and antes.modo_simulado() is True
    assert m.viva.vigente().versao == antes.versao + 1
    alteracao = m.eventos("config_alterada")[-1]
    assert alteracao.detalhes["origem"] == "modo_simulado"
    assert alteracao.detalhes["alteracoes"] == [
        {"campo": "modo_simulado", "anterior": None, "novo": False}
    ]
    repetido = m.pedir("PUT", MODO, {"modo_simulado": False})
    assert repetido.status == 200 and m.viva.vigente().versao == antes.versao + 1
    assert m.pedir("PUT", MODO, {"modo_simulado": True}).status == 200
    assert m.viva.vigente().modo_simulado() is True


@pytest.mark.parametrize("valor", ["true", 1, None])
def test_modo_simulado_so_aceita_booleano(valor: Any) -> None:
    r = MontagemAdmin().pedir("PUT", MODO, {"modo_simulado": valor})
    assert (r.status, r.json()["codigo"]) == (400, "REQUISICAO_INVALIDA")


def test_modo_simulado_no_agente_e_recusado() -> None:
    m = MontagemAdmin()
    r = m.pedir("PUT", _config("amigao"), {**m.conteudo("amigao"), "modo_simulado": False})
    assert (r.status, r.json()["codigo"]) == (422, "CONFIG_INVALIDA")


# --------------------------------------------------------------------------- funções puras


@pytest.mark.parametrize("campo", ["llm.api_key", "credenciais.token", "x[0].senha"])
def test_diff_omite_valor_de_campo_com_nome_de_segredo(campo: str) -> None:
    """Req 44.10: mesmo que um segredo passasse pela validação, o diff não o mostraria."""
    (item,) = diff_sem_segredos([Diferenca(campo, "valor-antigo", "valor-novo")])
    assert (item["anterior"], item["novo"]) == ("[omitido]", "[omitido]")


def test_diff_mantem_o_nome_do_segredo_e_omite_texto_com_formato_de_chave() -> None:
    nome, texto = diff_sem_segredos(
        [
            Diferenca("perfis[x].segredo_ref", None, "OPENAI_API_KEY"),
            Diferenca("texto_padrao", None, f"a {SEGREDO} b"),
        ]
    )
    assert nome["novo"] == "OPENAI_API_KEY"
    assert SEGREDO not in texto["novo"]


def test_testador_sem_rede_so_aprova_o_simulado() -> None:
    assert conexao_sem_rede({"provedor": "simulado"}) == ResultadoConexao(True, 0, None)
    assert conexao_sem_rede(PERFIL_REAL) == ResultadoConexao(False, None, "teste_indisponivel")


@pytest.mark.parametrize(
    ("perfil", "esperado"),
    [
        ({"local": True}, False),
        ({"local": False, "regiao_processamento": "sa-east-1"}, False),
        ({"local": False, "regiao_processamento": "us-east-1"}, True),
        ({"local": False, "regiao_processamento": "regiao-a-definir"}, True),
        ({"local": False}, True),
    ],
)
def test_transferencia_internacional_e_conservadora(perfil: dict[str, Any], esperado: bool) -> None:
    assert transferencia_internacional(perfil) is esperado


def test_ripd_aprovado_le_o_bloco_e_falha_fechado(tmp_path: Path) -> None:
    arquivo = tmp_path / "lgpd.md"
    assert ripd_aprovado(None, "x") is False and ripd_aprovado(arquivo, "x") is False
    arquivo.write_text(
        "# x\n```yaml\nripd:\n  status: aprovado\n  perfis_cobertos: [openai-gpt]\n```\n",
        encoding="utf-8",
    )
    assert ripd_aprovado(arquivo, "openai-gpt") is True
    assert ripd_aprovado(arquivo, "outro") is False
    arquivo.write_text("```yaml\nripd:\n  status: em_revisao\n  perfis_cobertos: [openai-gpt]\n```")
    assert ripd_aprovado(arquivo, "openai-gpt") is False
    arquivo.write_text("```yaml\nripd: [\n```")
    assert ripd_aprovado(arquivo, "openai-gpt") is False


def test_lgpd_md_real_ainda_nao_aprova_nenhum_perfil() -> None:
    lgpd = Path(__file__).resolve().parents[2] / "docs" / "governanca" / "lgpd.md"
    assert ripd_aprovado(lgpd, "openai-gpt") is False
