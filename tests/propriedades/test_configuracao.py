"""Properties 34 a 37: validação, herança, versionamento e recarga a quente da configuração.

Requisitos: 28.5, 28.6, 29.1 a 29.6, 29.8, 30.1, 30.4 a 30.8, 31.7 e 32.3. Tarefa 7.6.

Os oráculos são independentes do código de produção: a Property 34 diz qual violação esperar
de cada mutação conhecida, a 35 resolve a herança com um laço próprio, e a 36 e a 37 mantêm um
modelo simples do histórico de cada item. Tudo roda em memória, sem rede e com relógio injetado.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from datetime import UTC
from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from olist.nucleo.configuracao.heranca import resolver, resolver_global, resolver_por_id
from olist.nucleo.configuracao.modelos import ConjuntoConfiguracao, ErroConfiguracao
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import (
    RepositorioVersoesEmMemoria,
    ServicoVersoes,
    validar_completo,
)
from tests.geradores import configuracao as g
from tests.relogio import RelogioInjetado

# =========================================================================== Property 34

#: Valor aceito pelo esquema para cada bloco de LLM que um subagente SQL ou REGRA não pode ter.
_BLOCOS_DE_LLM: dict[str, Any] = {
    "llm": {"perfil": "simulado-padrao"},
    "prompt": {"id": "padrao", "versao": 1},
    "guardrails": {"pii": True},
    "orcamento_llm": {"unidade": "tokens", "limite": 1000, "periodo": "mensal", "alerta_pct": 80},
    "max_contexto_tokens": 1000,
    "texto_padrao": "Sem dados suficientes.",
}

Esperada = tuple[str, str, str]  # (arquivo, campo, motivo)


def _rotulo(agente: str) -> str:
    return f"agentes/{agente}"


@st.composite
def casos_da_validacao(draw: st.DrawFn) -> tuple[ConjuntoConfiguracao, list[Esperada]]:
    """Configuração real com uma mutação e as violações que ela precisa provocar.

    Lista vazia de violações esperadas significa mutação válida, que deve ser aceita.
    """
    c = g.copiar_conjunto()
    agente = draw(st.sampled_from(g.IDS_DE_AGENTE))
    tipo = draw(
        st.sampled_from(
            [
                "valida",
                "esquema_intervalo",
                "esquema_campo_desconhecido",
                "esquema_campo_obrigatorio",
                "llm_nao_permitido",
                "limiar_invalido",
                "provedor_nao_suportado",
                "segredo",
            ]
        )
    )
    if tipo == "valida":
        c.agentes[agente].setdefault("llm", {})["temperatura"] = draw(g.temperaturas_validas)
        c.global_["limites"]["amostra_minima"] = draw(g.amostras_minimas_validas)
        c.agentes[agente].setdefault("limites", {})["amostra_minima"] = draw(
            g.amostras_minimas_validas
        )
        return c, []
    if tipo == "esquema_intervalo":
        c.agentes[agente].setdefault("llm", {})["temperatura"] = draw(g.temperaturas_invalidas)
        return c, [(_rotulo(agente), "llm.temperatura", "fora_do_intervalo")]
    if tipo == "esquema_campo_desconhecido":
        chave = draw(g.chaves_desconhecidas)
        c.agentes[agente][chave] = 1
        return c, [(_rotulo(agente), chave, "campo_desconhecido")]
    if tipo == "esquema_campo_obrigatorio":
        campo = draw(st.sampled_from(g.CAMPOS_OBRIGATORIOS_GLOBAIS))
        del c.global_[campo]
        return c, [("global", campo, "campo_obrigatorio")]
    if tipo == "llm_nao_permitido":
        dono, sub = draw(st.sampled_from(g.subagentes_sem_llm()))
        bloco = draw(st.sampled_from(sorted(_BLOCOS_DE_LLM)))
        c.agentes[dono]["subagentes"][sub][bloco] = copy.deepcopy(_BLOCOS_DE_LLM[bloco])
        return c, [(_rotulo(dono), f"subagentes.{sub}.{bloco}", "llm_nao_permitido")]
    if tipo == "limiar_invalido":
        valor = draw(g.amostras_minimas_invalidas)
        onde = draw(st.sampled_from(["global", "agente", "subagente"]))
        if onde == "global":
            c.global_["limites"]["amostra_minima"] = valor
            return c, [("global", "limites.amostra_minima", "limiar_invalido")]
        if onde == "agente":
            c.agentes[agente].setdefault("limites", {})["amostra_minima"] = valor
            return c, [(_rotulo(agente), "limites.amostra_minima", "limiar_invalido")]
        dono, sub = draw(st.sampled_from(g.subagentes_ia()))
        c.agentes[dono]["subagentes"][sub].setdefault("limites", {})["amostra_minima"] = valor
        return c, [(_rotulo(dono), f"subagentes.{sub}.limites.amostra_minima", "limiar_invalido")]
    if tipo == "provedor_nao_suportado":
        provedor = draw(g.provedores_nao_suportados)
        c.perfis.append({"id": "perfil-extra", "provedor": provedor, "local": True})
        return c, [("perfis", f"perfis[{len(c.perfis) - 1}].provedor", "provedor_nao_suportado")]
    # segredo em configuração (32.3)
    chave = draw(g.chaves_de_api())
    onde = draw(st.sampled_from(["global", "agente", "perfil"]))
    if onde == "global":
        c.global_["prompt"]["id"] = chave
        return c, [("global", "prompt.id", "segredo_em_configuracao")]
    if onde == "agente":
        c.agentes[agente]["prompt"] = {"id": chave, "versao": 1}
        return c, [(_rotulo(agente), "prompt.id", "segredo_em_configuracao")]
    c.perfis[0]["modelo"] = chave
    return c, [("perfis", "perfis[0].modelo", "segredo_em_configuracao")]


# Feature: olist-ai-agents-marketplace, Property 34: Validação da configuração
@settings(max_examples=100)
@given(caso=casos_da_validacao())
def test_property_34_validacao_da_configuracao(
    caso: tuple[ConjuntoConfiguracao, list[Esperada]],
) -> None:
    conjunto, esperadas = caso
    achados = validar_completo(conjunto)
    if not esperadas:
        assert achados == []
        return
    obtidas = {(v.arquivo, v.campo, v.motivo) for v in achados}
    for esperada in esperadas:
        assert esperada in obtidas, f"faltou {esperada}; veio {sorted(obtidas, key=str)}"
    # Cada rejeição informa campo e motivo (28.6), e a mensagem nunca repete o valor (32.3).
    assert all(v.campo and v.motivo and v.mensagem for v in achados)
    segredos = _textos_de_segredo(conjunto)
    for v in achados:
        assert not any(s in str(v) for s in segredos)


def _textos_de_segredo(conjunto: ConjuntoConfiguracao) -> list[str]:
    """Os valores que o gerador de chaves pôs no conjunto (só eles têm 20 caracteres ou mais)."""
    achados: list[str] = []

    def varrer(no: Any) -> None:
        if isinstance(no, str) and len(no) >= 20:
            achados.append(no)
        elif isinstance(no, Mapping):
            for v in no.values():
                varrer(v)
        elif isinstance(no, list):
            for v in no:
                varrer(v)

    varrer(conjunto.global_)
    for doc in conjunto.agentes.values():
        varrer(doc)
    varrer(conjunto.perfis)
    return [s for s in achados if " " not in s or s.startswith("Bearer ")]


# =========================================================================== Property 35


def _mesclar(base: dict[str, Any], parcial: dict[str, Any]) -> dict[str, Any]:
    """Aplica ``parcial`` sobre ``base`` bloco a bloco (só para montar o nível Global do teste)."""
    saida = copy.deepcopy(base)
    for chave, valor in parcial.items():
        if isinstance(valor, dict) and isinstance(saida.get(chave), dict):
            saida[chave].update(valor)
        else:
            saida[chave] = valor
    return saida


def _valor_em(doc: Mapping[str, Any], caminho: str) -> tuple[bool, Any]:
    atual: Any = doc
    for parte in caminho.split("."):
        if not isinstance(atual, Mapping) or parte not in atual:
            return False, None
        atual = atual[parte]
    return True, atual


def _esperado(caminho: str, niveis: list[tuple[str, Mapping[str, Any]]]) -> tuple[Any, str]:
    """Oráculo: o valor vem do nível mais específico que o define, e a origem é esse nível."""
    for origem, doc in reversed(niveis):
        existe, valor = _valor_em(doc, caminho)
        if existe:
            return valor, origem
    raise AssertionError(f"nenhum nível define {caminho}")


# Feature: olist-ai-agents-marketplace, Property 35: Herança de configuração
@settings(max_examples=100)
@given(trio=g.trios_de_niveis)
def test_property_35_heranca_de_configuracao(trio: tuple[dict[str, Any], ...]) -> None:
    parcial_global, parcial_agente, parcial_sub = trio
    base = g.copiar_conjunto()
    doc_global = _mesclar(base.global_, parcial_global)
    doc_sub = {"tipo": "subagente_ia", **copy.deepcopy(parcial_sub)}
    doc_agente = {
        "agente": "amigao",
        "tipo": "agente",
        **copy.deepcopy(parcial_agente),
        "subagentes": {"explicador_amigao": doc_sub},
    }
    conjunto = ConjuntoConfiguracao(doc_global, {"amigao": doc_agente}, base.perfis)

    nivel_global = ("global", doc_global)
    nivel_agente = ("agente", parcial_agente)
    nivel_sub = ("subagente", parcial_sub)
    casos = [
        (resolver_global(conjunto), [nivel_global]),
        (resolver(conjunto, "amigao"), [nivel_global, nivel_agente]),
        (
            resolver(conjunto, "amigao", "explicador_amigao"),
            [nivel_global, nivel_agente, nivel_sub],
        ),
        (resolver_por_id(conjunto, "explicador_amigao"), [nivel_global, nivel_agente, nivel_sub]),
    ]
    for efetiva, niveis in casos:
        for caminho in g.CAMINHOS_DA_HERANCA:
            valor, origem = _esperado(caminho, niveis)  # type: ignore[arg-type]
            existe, obtido = _valor_em(efetiva.valores, caminho)
            assert existe and obtido == valor, (efetiva.agente_id, caminho)
            assert efetiva.origem_de(caminho) == origem, (efetiva.agente_id, caminho)


# =========================================================================== Property 36

_ITENS = ("global", "amigao", "reviews_alertas")

_operacoes_de_versao = st.one_of(
    st.tuples(st.just("alterar"), st.sampled_from(_ITENS), st.integers(1, 6)),
    st.tuples(st.just("reverter"), st.sampled_from(_ITENS), st.integers(0, 1000)),
    st.tuples(
        st.just("invalida"),
        st.sampled_from(_ITENS),
        st.sampled_from(["temperatura", "amostra_minima", "segredo"]),
    ),
)


def _servico() -> tuple[ServicoVersoes, RepositorioVersoesEmMemoria, RelogioInjetado]:
    relogio = RelogioInjetado()
    repo = RepositorioVersoesEmMemoria()
    servico = ServicoVersoes(repo, lambda: relogio.agora().replace(tzinfo=UTC))
    return servico, repo, relogio


def _com_max_frases(conteudo: dict[str, Any], valor: int) -> dict[str, Any]:
    novo = copy.deepcopy(conteudo)
    novo.setdefault("limites", {})["max_frases"] = valor
    return novo


def _invalido(conteudo: dict[str, Any], defeito: str) -> dict[str, Any]:
    novo = copy.deepcopy(conteudo)
    if defeito == "temperatura":
        novo.setdefault("llm", {})["temperatura"] = 9
    elif defeito == "amostra_minima":
        novo.setdefault("limites", {})["amostra_minima"] = 0
    else:
        novo["prompt"] = {"id": "sk-" + "a1B2c3D4" * 4, "versao": 1}
    return novo


# Feature: olist-ai-agents-marketplace, Property 36: Versionamento, rollback e falha de validação
@settings(max_examples=100)
@given(operacoes=st.lists(_operacoes_de_versao, max_size=14))
def test_property_36_versionamento_rollback_e_falha_de_validacao(
    operacoes: list[tuple[str, str, Any]],
) -> None:
    servico, repo, relogio = _servico()
    servico.registrar_inicial(g.conjunto_pequeno(), "carga-inicial")
    # Modelo: para cada item, a lista de (versão, conteúdo) em ordem.
    modelo: dict[str, list[tuple[int, dict[str, Any]]]] = {}
    for linha in repo.listar():
        modelo.setdefault(linha.agente_id, []).append((linha.versao, linha.conteudo))
    versao = 1
    assert servico.versao_atual() == 1

    for operacao, item, argumento in operacoes:
        relogio.avancar(minutes=1)
        antes_linhas = list(repo.listar())
        antes_conjunto = servico.conjunto_em()
        atual = modelo[item][-1][1]

        if operacao == "alterar":
            novo = _com_max_frases(atual, argumento)
            devolvida = servico.aplicar(item, novo, "ana")
            if novo == atual:  # não é alteração: a versão ativa continua
                assert servico.versao_atual() == versao
                assert list(repo.listar()) == antes_linhas
                continue
            versao += 1
            modelo[item].append((versao, novo))
            assert devolvida.versao == versao and devolvida.conteudo == novo
            assert devolvida.responsavel == "ana"
            assert devolvida.ts == relogio.agora().replace(tzinfo=UTC)
        elif operacao == "reverter":
            escolhida_versao, escolhido = modelo[item][argumento % len(modelo[item])]
            devolvida = servico.reverter(item, escolhida_versao, "diana")
            versao += 1
            modelo[item].append((versao, copy.deepcopy(escolhido)))
            assert devolvida.versao == versao
            assert devolvida.conteudo == escolhido
            assert devolvida.origem_rollback == escolhida_versao
            assert devolvida.responsavel == "diana"
        else:
            try:
                servico.aplicar(item, _invalido(atual, argumento), "ana")
            except ErroConfiguracao as erro:
                assert erro.violacoes and all(v.campo and v.motivo for v in erro.violacoes)
            else:
                raise AssertionError("a submissão inválida foi aceita")
            assert servico.versao_atual() == versao
            assert list(repo.listar()) == antes_linhas
            assert servico.conjunto_em() == antes_conjunto
            continue

        assert servico.versao_atual() == versao

    # Numeração sequencial, sem buracos, e o histórico guarda tudo o que foi aceito.
    assert {v.versao for v in repo.listar()} == set(range(1, versao + 1))
    for item, versoes in modelo.items():
        historico = servico.historico(item)
        assert [r.versao.versao for r in historico] == [n for n, _ in reversed(versoes)]
        assert [r.versao.conteudo for r in historico] == [c for _, c in reversed(versoes)]
    ativo = servico.conjunto_em()
    assert ativo is not None
    assert ativo.global_ == modelo["global"][-1][1]
    assert ativo.agentes["amigao"] == modelo["amigao"][-1][1]


# =========================================================================== Property 37

_operacoes_de_recarga = st.one_of(
    st.tuples(st.just("max_frases"), st.integers(1, 9)),
    st.tuples(st.just("habilitado"), st.booleans()),
    st.tuples(st.just("rollback_amigao"), st.integers(0, 1000)),
    st.tuples(st.just("invalida"), st.just(0)),
)


def _observado(foto: Any) -> tuple[int, int, bool]:
    """O que a requisição enxerga: versão, max_frases e habilitado do Amigão."""
    valores = foto.efetiva("amigao").valores
    return foto.versao, valores["limites"]["max_frases"], valores["habilitado"]  # type: ignore[no-any-return]


# Feature: olist-ai-agents-marketplace, Property 37: Recarga a quente preserva a requisição
@settings(max_examples=100)
@given(
    operacoes=st.lists(_operacoes_de_recarga, min_size=1, max_size=10),
    inicios=st.lists(st.integers(0, 10), min_size=1, max_size=4),
)
def test_property_37_recarga_a_quente_preserva_a_requisicao(
    operacoes: list[tuple[str, Any]], inicios: list[int]
) -> None:
    servico, _, relogio = _servico()
    viva = ConfiguracaoViva(servico)
    viva.iniciar(g.conjunto_pequeno(), "carga-inicial")
    amigao: list[tuple[int, dict[str, Any]]] = [(1, viva.vigente().conjunto().agentes["amigao"])]
    global_: dict[str, Any] = viva.vigente().conjunto().global_
    versao = 1
    log: list[tuple[int, str, int]] = []  # (requisição, momento, versao_config)
    em_andamento: dict[int, tuple[Any, tuple[int, int, bool]]] = {}

    def esperado() -> tuple[int, int, bool]:
        doc = amigao[-1][1]
        habilitado = doc.get("habilitado", global_["habilitado"])
        return versao, doc["limites"]["max_frases"], habilitado

    def iniciar_requisicoes(passo: int) -> None:
        for numero, inicio in enumerate(inicios):
            if inicio == passo:
                foto = viva.vigente()  # uma única leitura no início (30.7)
                log.append((numero, "inicio", foto.versao))
                assert _observado(foto) == esperado()
                em_andamento[numero] = (foto, esperado())

    def conferir_em_andamento() -> None:
        for foto, no_inicio in em_andamento.values():
            assert _observado(foto) == no_inicio

    for passo, (operacao, argumento) in enumerate(operacoes):
        iniciar_requisicoes(passo)
        relogio.avancar(seconds=1)
        if operacao == "max_frases":
            doc = _com_max_frases(amigao[-1][1], argumento)
            if doc != amigao[-1][1]:
                versao = viva.aplicar("amigao", doc, "ana").versao
                amigao.append((versao, doc))
        elif operacao == "habilitado":
            novo = {**global_, "habilitado": argumento}
            if novo != global_:
                versao = viva.aplicar("global", novo, "ana").versao
                global_ = novo
        elif operacao == "rollback_amigao":
            escolhida, conteudo = amigao[argumento % len(amigao)]
            versao = viva.reverter("amigao", escolhida, "diana").versao
            amigao.append((versao, conteudo))
        else:
            try:
                viva.aplicar("amigao", _invalido(amigao[-1][1], "temperatura"), "ana")
            except ErroConfiguracao:
                pass
            else:
                raise AssertionError("a submissão inválida foi aceita")
        assert viva.vigente().versao == versao  # a troca vale para quem começa depois
        conferir_em_andamento()
    iniciar_requisicoes(len(operacoes))

    # Fim das requisições: cada uma termina com a versão do início, e o log registra essa versão.
    for numero, (foto, no_inicio) in sorted(em_andamento.items()):
        assert _observado(foto) == no_inicio
        log.append((numero, "fim", foto.versao))
    for numero, (_foto, no_inicio) in em_andamento.items():
        registrada = {momento: v for n, momento, v in log if n == numero}
        assert registrada == {"inicio": no_inicio[0], "fim": no_inicio[0]}
