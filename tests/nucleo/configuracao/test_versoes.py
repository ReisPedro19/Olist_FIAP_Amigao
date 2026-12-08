"""Versionamento, comparação e rollback da configuração (tarefa 7.4).

Requisitos: 30.1, 30.2, 30.4, 30.5, 30.6, 22.5 e 7.8.
"""

from __future__ import annotations

import copy
import threading
from dataclasses import FrozenInstanceError
from datetime import UTC, datetime
from typing import Any

import pytest

from olist.nucleo.configuracao.modelos import ConjuntoConfiguracao, ErroConfiguracao
from olist.nucleo.configuracao.versoes import (
    RepositorioVersoesEmMemoria,
    ServicoVersoes,
    VersaoConfiguracao,
    calcular_hash,
    diferencas,
)
from tests.nucleo.configuracao.conftest import conjunto_basico
from tests.relogio import RelogioInjetado

PERFIL_LOCAL: dict[str, Any] = {
    "id": "ollama-local",
    "provedor": "ollama",
    "modelo": "modelo-a-definir",
    "endpoint": "http://localhost:11434",
    "segredo_ref": None,
    "local": True,
}


class Ambiente:
    def __init__(self) -> None:
        self.relogio = RelogioInjetado()
        self.repo = RepositorioVersoesEmMemoria()
        self.servico = ServicoVersoes(self.repo, self.agora)

    def agora(self) -> datetime:
        return self.relogio.agora().replace(tzinfo=UTC)


def _conjunto() -> ConjuntoConfiguracao:
    conjunto = conjunto_basico(
        amigao={"agente": "amigao", "tipo": "agente", "limites": {"max_frases": 3}},
        mercado={"agente": "mercado", "tipo": "agente"},
    )
    conjunto.perfis.append(dict(PERFIL_LOCAL))
    return conjunto


@pytest.fixture
def amb() -> Ambiente:
    ambiente = Ambiente()
    ambiente.servico.registrar_inicial(_conjunto(), "carga-inicial")
    return ambiente


def _amigao(amb: Ambiente, **mudancas: Any) -> dict[str, Any]:
    conjunto = amb.servico.conjunto_em()
    assert conjunto is not None
    doc: dict[str, Any] = copy.deepcopy(conjunto.agentes["amigao"])
    doc.update(mudancas)
    return doc


# ------------------------------------------------------------------------ registro (30.1)


def test_carga_inicial_grava_a_versao_1_de_todos_os_itens(amb: Ambiente) -> None:
    linhas = amb.repo.listar()
    assert {(v.agente_id, v.versao) for v in linhas} == {
        ("global", 1),
        ("perfis", 1),
        ("amigao", 1),
        ("mercado", 1),
    }
    assert amb.servico.versao_atual() == 1
    assert amb.servico.conjunto_em() == _conjunto()


def test_carga_inicial_repetida_nao_grava_de_novo(amb: Ambiente) -> None:
    assert amb.servico.registrar_inicial(_conjunto(), "outro") == 1
    assert len(amb.repo.listar()) == 4


def test_carga_inicial_invalida_nao_grava_nada() -> None:
    amb = Ambiente()
    conjunto = _conjunto()
    conjunto.global_["limites"]["amostra_minima"] = 0
    with pytest.raises(ErroConfiguracao) as e:
        amb.servico.registrar_inicial(conjunto, "carga-inicial")
    assert {(v.campo, v.motivo) for v in e.value.violacoes} == {
        ("limites.amostra_minima", "limiar_invalido")
    }
    assert amb.repo.listar() == () and amb.servico.versao_atual() == 0
    assert amb.servico.conjunto_em() is None


def test_alteracao_cria_versao_sequencial_com_data_hora_e_responsavel(amb: Ambiente) -> None:
    amb.relogio.avancar(hours=2)
    nova = amb.servico.aplicar("amigao", _amigao(amb, limites={"max_frases": 2}), "ana.admin")
    assert (nova.agente_id, nova.versao, nova.responsavel) == ("amigao", 2, "ana.admin")
    assert nova.ts == datetime(2018, 8, 29, 14, 0, tzinfo=UTC)
    assert nova.hash == calcular_hash(nova.conteudo) and len(nova.hash) == 64
    amb.relogio.avancar(minutes=5)
    outra = amb.servico.aplicar(
        "mercado", {"agente": "mercado", "tipo": "agente", "habilitado": False}, "bia"
    )
    assert (outra.versao, outra.ts) == (3, datetime(2018, 8, 29, 14, 5, tzinfo=UTC))
    assert amb.servico.versao_atual() == 3
    assert len(amb.repo.listar()) == 6  # só o item alterado ganha linha


def test_estado_em_cada_versao_pode_ser_reconstituido(amb: Ambiente) -> None:
    """30.8: o `versao_config` de um Card identifica a configuração completa."""
    amb.servico.aplicar("amigao", _amigao(amb, limites={"max_frases": 2}), "ana")
    amb.servico.aplicar(
        "mercado", {"agente": "mercado", "tipo": "agente", "habilitado": False}, "ana"
    )
    v1, v2, v3 = (amb.servico.conjunto_em(n) for n in (1, 2, 3))
    assert v1 is not None and v2 is not None and v3 is not None
    assert v1.agentes["amigao"]["limites"]["max_frases"] == 3
    assert v2.agentes["amigao"]["limites"]["max_frases"] == 2
    assert "habilitado" not in v2.agentes["mercado"]
    assert v3.agentes["mercado"]["habilitado"] is False
    assert v3.agentes["amigao"] == v2.agentes["amigao"]
    assert amb.servico.conjunto_em() == v3
    assert amb.servico.conjunto_em(0) is None


def test_responsavel_em_branco_e_relogio_sem_fuso_sao_recusados(amb: Ambiente) -> None:
    with pytest.raises(ErroConfiguracao) as e:
        amb.servico.aplicar("amigao", _amigao(amb, habilitado=False), "  ")
    assert [v.motivo for v in e.value.violacoes] == ["responsavel_obrigatorio"]
    sem_fuso = ServicoVersoes(amb.repo, amb.relogio.agora)
    with pytest.raises(ValueError, match="fuso"):
        sem_fuso.aplicar("amigao", _amigao(amb, habilitado=False), "ana")
    assert amb.servico.versao_atual() == 1


def test_conteudo_igual_ao_da_versao_ativa_nao_cria_versao(amb: Ambiente) -> None:
    ativa = amb.servico.aplicar("amigao", _amigao(amb), "ana")
    assert ativa.versao == 1 and amb.servico.versao_atual() == 1
    assert len(amb.repo.listar()) == 4


def test_item_desconhecido(amb: Ambiente) -> None:
    for chamada in (
        lambda: amb.servico.aplicar(
            "reativacao", {"agente": "reativacao", "tipo": "agente"}, "ana"
        ),
        lambda: amb.servico.historico("reativacao"),
        lambda: amb.servico.comparar("reativacao", 1, 2),
        lambda: amb.servico.reverter("reativacao", 1, "ana"),
    ):
        with pytest.raises(KeyError):
            chamada()


# ---- validação antes de aplicar (30.2, 30.4)


def test_alteracao_invalida_mantem_a_versao_ativa(amb: Ambiente) -> None:
    antes = list(amb.repo.listar())
    ativa = amb.servico.conjunto_em()
    invalida = _amigao(amb, llm={"temperatura": 9}, inventado=1)
    with pytest.raises(ErroConfiguracao) as e:
        amb.servico.aplicar("amigao", invalida, "ana")
    assert {(v.campo, v.motivo) for v in e.value.violacoes} == {
        ("llm.temperatura", "fora_do_intervalo"),
        ("inventado", "campo_desconhecido"),
    }
    assert list(amb.repo.listar()) == antes
    assert amb.servico.versao_atual() == 1 and amb.servico.conjunto_em() == ativa


def test_regra_cruzada_com_outro_item_rejeita(amb: Ambiente) -> None:
    """Remover o perfil que a Global usa deixa a configuração inválida: nada é gravado."""
    with pytest.raises(ErroConfiguracao) as e:
        amb.servico.aplicar("perfis", {"perfis": [dict(PERFIL_LOCAL)]}, "ana")
    assert ("llm.perfil", "perfil_inexistente") in {(v.campo, v.motivo) for v in e.value.violacoes}
    assert amb.servico.versao_atual() == 1


def test_llm_em_subagente_sql_e_segredo_sao_rejeitados_sem_gravar(amb: Ambiente) -> None:
    chave = "sk-" + "Qq1Ww2Ee3Rr4Tt5Yy6Uu7Ii8"
    sql_com_llm = _amigao(
        amb, subagentes={"benchmark_preco": {"tipo": "subagente_sql", "llm": {"perfil": "x"}}}
    )
    with pytest.raises(ErroConfiguracao) as e:
        amb.servico.aplicar("amigao", sql_com_llm, "ana")
    assert [v.motivo for v in e.value.violacoes] == ["llm_nao_permitido"]
    com_segredo = _amigao(amb, texto_padrao=chave)
    with pytest.raises(ErroConfiguracao) as e2:
        amb.servico.aplicar("amigao", com_segredo, "ana")
    assert [v.motivo for v in e2.value.violacoes] == ["segredo_em_configuracao"]
    assert chave not in str(e2.value)
    assert all(chave not in v.conteudo_json for v in amb.repo.listar())
    assert amb.servico.versao_atual() == 1


def test_agente_divergente_do_id_e_rejeitado(amb: Ambiente) -> None:
    with pytest.raises(ErroConfiguracao) as e:
        amb.servico.aplicar("amigao", {"agente": "mercado", "tipo": "agente"}, "ana")
    assert [v.motivo for v in e.value.violacoes] == ["agente_divergente"]


def test_orcamento_do_amigao_e_validado_na_alteracao(amb: Ambiente) -> None:
    doc = _amigao(amb, llm={"timeout_total_ms": 2500})
    with pytest.raises(ErroConfiguracao) as e:
        amb.servico.aplicar("amigao", doc, "ana")
    assert [v.motivo for v in e.value.violacoes] == ["orcamento_latencia_excedido"]


# --------------------------------------------------------------- histórico e comparação (30.6)


def test_historico_vem_do_mais_recente_com_diff_da_versao_anterior(amb: Ambiente) -> None:
    amb.servico.aplicar("amigao", _amigao(amb, limites={"max_frases": 2}), "ana")
    amb.servico.aplicar(
        "mercado", {"agente": "mercado", "tipo": "agente", "habilitado": False}, "bia"
    )
    amb.servico.aplicar("amigao", _amigao(amb, habilitado=False, limites={"max_frases": 2}), "caio")
    historico = amb.servico.historico("amigao")
    assert [h.versao.versao for h in historico] == [4, 2, 1]
    assert [h.versao.responsavel for h in historico] == ["caio", "ana", "carga-inicial"]
    assert [(d.caminho, d.anterior, d.novo) for d in historico[0].diff] == [
        ("habilitado", None, False)
    ]
    assert [(d.caminho, d.anterior, d.novo) for d in historico[1].diff] == [
        ("limites.max_frases", 3, 2)
    ]
    assert {d.caminho for d in historico[2].diff} == {"agente", "tipo", "limites.max_frases"}


def test_comparar_duas_versoes_do_mesmo_item(amb: Ambiente) -> None:
    amb.servico.aplicar("amigao", _amigao(amb, limites={"max_frases": 2}), "ana")
    amb.servico.aplicar("amigao", _amigao(amb, limites={"max_frases": 1}, habilitado=False), "ana")
    assert [(d.caminho, d.anterior, d.novo) for d in amb.servico.comparar("amigao", 1, 3)] == [
        ("habilitado", None, False),
        ("limites.max_frases", 3, 1),
    ]
    assert [(d.caminho, d.anterior, d.novo) for d in amb.servico.comparar("amigao", 3, 1)] == [
        ("habilitado", False, None),
        ("limites.max_frases", 1, 3),
    ]
    assert amb.servico.comparar("amigao", 2, 2) == []
    with pytest.raises(KeyError):
        amb.servico.comparar("amigao", 1, 99)
    with pytest.raises(KeyError):
        amb.servico.comparar("mercado", 1, 2)  # o mercado não teve versão 2


def test_diff_de_perfis_aponta_o_perfil_pelo_id() -> None:
    antes = {"perfis": [{"id": "a", "local": True}, {"id": "b", "modelo": "m1"}]}
    depois = {"perfis": [{"id": "b", "modelo": "m2"}, {"id": "c", "local": True}]}
    pares = [(d.caminho, d.anterior, d.novo) for d in diferencas(antes, depois)]
    assert pares == [
        ("perfis[a].id", "a", None),
        ("perfis[a].local", True, None),
        ("perfis[b].modelo", "m1", "m2"),
        ("perfis[c].id", None, "c"),
        ("perfis[c].local", None, True),
    ]


def test_diff_trata_lista_como_valor_unico() -> None:
    pares = [
        (d.caminho, d.anterior, d.novo) for d in diferencas({"x": {"l": [1, 2]}}, {"x": {"l": [2]}})
    ]
    assert pares == [("x.l", [1, 2], [2])]
    assert diferencas({"a": 1}, {"a": 1}) == []


# ------------------------------------------------------------------------- rollback (30.5)


def test_rollback_cria_versao_nova_com_o_conteudo_da_escolhida(amb: Ambiente) -> None:
    amb.servico.aplicar("amigao", _amigao(amb, limites={"max_frases": 2}), "ana")
    amb.servico.aplicar("amigao", _amigao(amb, limites={"max_frases": 1}), "ana")
    amb.relogio.avancar(days=1)
    volta = amb.servico.reverter("amigao", 2, "diana")
    assert (volta.versao, volta.responsavel, volta.origem_rollback) == (4, "diana", 2)
    assert volta.ts == amb.agora()
    assert volta.conteudo == amb.servico.versao_do_item("amigao", 2).conteudo
    conjunto = amb.servico.conjunto_em()
    assert conjunto is not None and conjunto.agentes["amigao"]["limites"]["max_frases"] == 2
    # o histórico fica inteiro, e a versão revertida continua lá
    assert [h.versao.versao for h in amb.servico.historico("amigao")] == [4, 3, 2, 1]
    assert amb.servico.versao_do_item("amigao", 3).conteudo["limites"]["max_frases"] == 1


def test_rollback_para_a_versao_ativa_tambem_registra_nova_versao(amb: Ambiente) -> None:
    volta = amb.servico.reverter("amigao", 1, "diana")
    assert volta.versao == 2 and volta.origem_rollback == 1
    assert amb.servico.versao_atual() == 2


def test_rollback_de_versao_inexistente(amb: Ambiente) -> None:
    with pytest.raises(KeyError):
        amb.servico.reverter("amigao", 7, "diana")
    assert amb.servico.versao_atual() == 1


def test_rollback_revalida_contra_o_estado_atual(amb: Ambiente) -> None:
    """Um perfil usado pelo conteúdo antigo pode ter sumido: o rollback é recusado."""
    com_perfil = _amigao(amb, llm={"perfil": "ollama-local"})
    amb.servico.aplicar("amigao", com_perfil, "ana")  # v2 usa ollama-local
    amb.servico.aplicar("amigao", _amigao(amb, llm={"perfil": "simulado-padrao"}), "ana")  # v3
    conjunto = amb.servico.conjunto_em()
    assert conjunto is not None
    so_simulado = {"perfis": [p for p in conjunto.perfis if p["id"] == "simulado-padrao"]}
    amb.servico.aplicar("perfis", so_simulado, "ana")  # v4
    with pytest.raises(ErroConfiguracao) as e:
        amb.servico.reverter("amigao", 2, "diana")
    assert ("llm.perfil", "perfil_inexistente") in {(v.campo, v.motivo) for v in e.value.violacoes}
    assert amb.servico.versao_atual() == 4


# ------------------------------------------------------------------ imutabilidade e hash


def test_versao_e_imutavel_e_conteudo_e_copia(amb: Ambiente) -> None:
    linha = amb.servico.versao_do_item("amigao", 1)
    with pytest.raises(FrozenInstanceError):
        linha.responsavel = "outro"  # type: ignore[misc]
    copia = linha.conteudo
    copia["limites"]["max_frases"] = 99
    assert linha.conteudo["limites"]["max_frases"] == 3


def test_hash_nao_depende_da_ordem_das_chaves() -> None:
    assert calcular_hash({"a": 1, "b": {"c": 2, "d": 3}}) == calcular_hash(
        {"b": {"d": 3, "c": 2}, "a": 1}
    )
    assert calcular_hash({"a": 1}) != calcular_hash({"a": 2})
    assert (
        calcular_hash({"nome": "ação"})
        == VersaoConfiguracao.criar(
            "x", 1, datetime(2018, 1, 1, tzinfo=UTC), "ana", {"nome": "ação"}
        ).hash
    )


def test_repositorio_recusa_versao_repetida(amb: Ambiente) -> None:
    linha = amb.servico.versao_do_item("amigao", 1)
    with pytest.raises(ValueError, match="já existe"):
        amb.repo.gravar([linha])


def test_alteracoes_simultaneas_recebem_versoes_distintas(amb: Ambiente) -> None:
    erros: list[BaseException] = []

    def alterar(n: int) -> None:
        try:
            amb.servico.aplicar("amigao", _amigao(amb, limites={"max_frases": 10 + n}), f"u{n}")
        except BaseException as e:  # pragma: no cover - só aparece se houver corrida
            erros.append(e)

    fios = [threading.Thread(target=alterar, args=(n,)) for n in range(12)]
    for f in fios:
        f.start()
    for f in fios:
        f.join()
    assert not erros
    versoes = sorted(v.versao for v in amb.repo.listar() if v.agente_id == "amigao")
    assert versoes == list(range(1, 14))
