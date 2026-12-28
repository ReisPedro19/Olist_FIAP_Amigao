"""Properties 34, 35, 36 e 44 pela API administrativa (tarefa 22.1).

Requisitos: 44.10, 44.11, 44.12, 30.9, 29.11 e 36.4 (com 28.6, 29.8, 30.1, 30.4 a 30.6, 32.4,
32.5 e 32.7). As Properties 34 a 37 já têm testes no Serviço de Configuração (tarefa 7.6). Aqui
elas valem na fronteira HTTP, onde o Console_Admin as consome: o oráculo é um modelo próprio do
histórico, da herança e dos motivos, independente do código de produção. Tudo roda na aplicação
real em Modo_Simulado, sem rede, sem credenciais e com relógio injetado.
"""

from __future__ import annotations

import copy
from typing import Any

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from tests.api.apoio_admin import PERFIL_REAL, SELLER, FalsoTestador, MontagemAdmin

CONFIG = "/v1/admin/agentes/amigao/config"
VERSOES = "/v1/admin/agentes/amigao/versoes"
ROLLBACK = "/v1/admin/agentes/amigao/rollback"
EFETIVA_S6 = "/v1/admin/agentes/explicador_amigao/config/efetiva"
PERFIS = "/v1/admin/perfis-llm"
CONFIGURACAO = settings(
    max_examples=100,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)

# =========================================================================== Property 34 e 36

#: Mutação inválida conhecida e o (campo, motivo) que ela precisa provocar (Property 34).
INVALIDAS: list[tuple[str, Any, tuple[str, str]]] = [
    ("llm.temperatura", 99, ("llm.temperatura", "fora_do_intervalo")),
    ("llm.max_tokens", 0, ("llm.max_tokens", "fora_do_intervalo")),
    ("limites.amostra_minima", 0, ("limites.amostra_minima", "limiar_invalido")),
    (
        "texto_padrao",
        "Use sk-" + "Ab12Cd34Ef56Gh78Ij90Kl",
        ("texto_padrao", "segredo_em_configuracao"),
    ),
    ("modo_simulado", False, ("modo_simulado", "campo_desconhecido")),
]


def _com(conteudo: dict[str, Any], caminho: str, valor: Any) -> dict[str, Any]:
    novo = copy.deepcopy(conteudo)
    alvo = novo
    *blocos, folha = caminho.split(".")
    for bloco in blocos:
        alvo = alvo.setdefault(bloco, {})
    alvo[folha] = valor
    return novo


edicoes = st.tuples(
    st.just("editar"),
    st.booleans(),
    st.sampled_from([0.0, 0.1, 0.2, 0.5, 1.0]),
    st.integers(min_value=1, max_value=5),
)
invalidas = st.tuples(st.just("invalida"), st.integers(0, len(INVALIDAS) - 1))
rollbacks = st.tuples(st.just("rollback"), st.integers(min_value=0, max_value=20))


@CONFIGURACAO
@given(passos=st.lists(st.one_of(edicoes, invalidas, rollbacks), min_size=1, max_size=6))
def test_versoes_rollback_e_invalidas_pela_api(passos: list[tuple[Any, ...]]) -> None:
    """Feature: olist-ai-agents-marketplace, Property 36: Versionamento, rollback e falha de
    validação. Também a Property 34 (Validação da configuração) na resposta 422.

    Cada alteração válida que muda o conteúdo cria a versão seguinte com o responsável e um
    ``config_alterada``. A inválida dá 422 com campo e motivo e mantém a versão ativa. O rollback
    cria versão nova com o conteúdo da escolhida, ou devolve a ativa se o conteúdo já é o ativo.
    O histórico da API é o do modelo, da mais recente para a mais antiga.
    """
    m = MontagemAdmin()
    atual = m.viva.vigente().versao
    modelo: list[tuple[int, dict[str, Any]]] = [(atual, m.conteudo("amigao"))]
    registros = 0
    for passo in passos:
        ativo = modelo[-1][1]
        if passo[0] == "editar":
            _, habilitado, temperatura, frases = passo
            novo = _com(_com(ativo, "llm.temperatura", temperatura), "limites.max_frases", frases)
            novo["habilitado"] = habilitado
            r = m.pedir("PUT", CONFIG, novo)
            assert r.status == 200
            esperado = novo
        elif passo[0] == "invalida":
            caminho, valor, violacao = INVALIDAS[passo[1]]
            r = m.pedir("PUT", CONFIG, _com(ativo, caminho, valor))
            corpo = r.json()
            assert (r.status, corpo["codigo"]) == (422, "CONFIG_INVALIDA")
            assert {"campo": violacao[0], "motivo": violacao[1]} in corpo["detalhes"]
            assert m.viva.vigente().versao == atual
            continue
        else:
            escolhida, conteudo = modelo[passo[1] % len(modelo)]
            r = m.pedir("POST", ROLLBACK, {"versao": escolhida})
            assert r.status == 200
            esperado = conteudo
        corpo = r.json()
        assert corpo["conteudo"] == esperado
        if esperado == ativo:
            assert corpo["versao"] == modelo[-1][0] and m.viva.vigente().versao == atual
        else:
            atual += 1
            registros += 1
            assert (corpo["versao"], corpo["responsavel"]) == (atual, "admin-demo")
            assert m.viva.vigente().versao == atual
            modelo.append((atual, copy.deepcopy(esperado)))
        assert len(m.eventos("config_alterada")) == registros
    historico = m.pedir("GET", VERSOES).json()["versoes"]
    assert [v["versao"] for v in historico] == [v for v, _ in reversed(modelo)]
    assert all(v["responsavel"] for v in historico)


# =========================================================================== Property 35

CAMPOS_HERDAVEIS: dict[str, st.SearchStrategy[Any]] = {
    "llm.temperatura": st.sampled_from([0.0, 0.3, 0.7, 1.5]),
    "llm.max_tokens": st.integers(min_value=1, max_value=800),
    "limites.amostra_minima": st.integers(min_value=1, max_value=60),
    "limites.max_frases": st.integers(min_value=1, max_value=5),
}


@st.composite
def niveis(draw: st.DrawFn) -> tuple[dict[str, Any], dict[str, Any]]:
    """Campos definidos no agente e no subagente (cada um, um subconjunto com valores)."""
    agente = {c: draw(e) for c, e in CAMPOS_HERDAVEIS.items() if draw(st.booleans())}
    sub = {c: draw(e) for c, e in CAMPOS_HERDAVEIS.items() if draw(st.booleans())}
    return agente, sub


def _ler(documento: dict[str, Any], caminho: str) -> Any:
    valor: Any = documento
    for parte in caminho.split("."):
        valor = valor[parte]
    return valor


@CONFIGURACAO
@given(definidos=niveis())
def test_configuracao_efetiva_traz_valor_e_origem_do_nivel_mais_especifico(
    definidos: tuple[dict[str, Any], dict[str, Any]],
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 35: Herança de configuração.

    ``GET .../config/efetiva`` do Subagente_IA do Amigão devolve, para cada campo, o valor do
    nível mais específico que o define e esse nível como origem (Req 29.2, 29.3, 29.8, 29.11).
    """
    no_agente, no_sub = definidos
    m = MontagemAdmin()
    global_ = m.conteudo("global")
    conteudo = m.conteudo("amigao")
    for caminho, valor in no_agente.items():
        conteudo = _com(conteudo, caminho, valor)
    sub = conteudo["subagentes"]["explicador_amigao"]
    for caminho, valor in no_sub.items():
        sub.update(_com(sub, caminho, valor))
    r = m.pedir("PUT", CONFIG, conteudo)
    assert r.status == 200, r.json()
    campos = {
        c["caminho"]: (c["valor"], c["origem"]) for c in m.pedir("GET", EFETIVA_S6).json()["campos"]
    }
    for caminho in CAMPOS_HERDAVEIS:
        if caminho in no_sub:
            esperado = (no_sub[caminho], "subagente")
        elif caminho in no_agente:
            esperado = (no_agente[caminho], "agente")
        else:
            esperado = (_ler(global_, caminho), "global")
        assert campos[caminho] == esperado, caminho


# =========================================================================== Property 44

letras = st.characters(min_codepoint=33, max_codepoint=126, exclude_characters="\"\\'<>")
segredos = st.one_of(
    st.text(
        st.sampled_from("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"),
        min_size=20,
        max_size=40,
    ).map(lambda s: "sk-" + s),
    st.text(letras, min_size=16, max_size=48),
)
nomes_de_segredo = st.from_regex(r"OLIST_LLM_[A-Z0-9_]{2,20}", fullmatch=True).filter(
    lambda n: len(n) < 32
)


@CONFIGURACAO
@given(
    segredo=segredos,
    nome=nomes_de_segredo,
    provedor=st.sampled_from(["openai", "anthropic", "gemini", "bedrock"]),
    teste_ok=st.booleans(),
)
def test_valor_do_segredo_nunca_sai_na_resposta_nem_no_log(
    segredo: str, nome: str, provedor: str, teste_ok: bool
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 44: Segredos nunca vazam.

    Com o segredo no Cofre_Segredos, nenhuma operação do Console_Admin (cadastro, ativação,
    teste, listagem, Modo_Simulado, configuração, histórico e acesso negado) devolve ou registra o
    valor. O perfil mostra só o nome e a presença (Req 32.4, 32.5, 32.7, 44.10).
    """
    m = MontagemAdmin(segredos={nome: segredo}, testador=FalsoTestador(ok=teste_ok))
    perfil = {**PERFIL_REAL, "id": "perfil-real", "provedor": provedor, "segredo_ref": nome}
    if provedor == "bedrock":
        perfil.pop("endpoint")
    respostas = [
        m.pedir("POST", PERFIS, perfil),
        m.pedir("PUT", f"{PERFIS}/perfil-real", {**perfil, "ativo": True}),
        m.pedir("POST", f"{PERFIS}/perfil-real/testar"),
        m.pedir("GET", PERFIS),
        m.pedir("PUT", "/v1/admin/modo-simulado", {"modo_simulado": False}),
        m.pedir("GET", "/v1/admin/agentes/global/config"),
        m.pedir("GET", "/v1/admin/agentes/global/versoes"),
        m.pedir("GET", PERFIS, cabecalhos=SELLER),
    ]
    assert respostas[0].status == 201, respostas[0].json()
    assert respostas[1].status == (200 if teste_ok else 422)
    listado = next(p for p in respostas[3].json()["itens"] if p["id"] == "perfil-real")
    assert (listado["segredo_ref"], listado["segredo_presente"]) == (nome, True)
    for resposta in respostas:
        assert segredo not in resposta.corpo.decode("utf-8")
    assert segredo not in m.log_em_texto()


@CONFIGURACAO
@given(
    segredo=segredos.filter(lambda s: s.startswith("sk-")),
    campo=st.sampled_from(["texto_padrao", "idioma"]),
)
def test_segredo_colado_na_configuracao_e_recusado_sem_eco(segredo: str, campo: str) -> None:
    """Feature: olist-ai-agents-marketplace, Property 44: Segredos nunca vazam.

    Valor com formato de chave de API colado na configuração é recusado com campo e motivo, e o
    valor não aparece na resposta, no log nem na configuração gravada (Req 32.3, 32.4, 32.5).
    """
    m = MontagemAdmin()
    r = m.pedir("PUT", CONFIG, {**m.conteudo("amigao"), campo: segredo})
    assert r.status == 422
    assert segredo not in r.corpo.decode("utf-8")
    assert segredo not in m.log_em_texto()
    assert segredo not in repr(m.viva.vigente().conjunto())
