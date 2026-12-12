"""Recarga_Quente, troca atômica e versão fixa por requisição (tarefa 7.5).

Requisitos: 30.3, 30.4, 30.7 e 30.8.
"""

from __future__ import annotations

import copy
import threading
from datetime import UTC, datetime
from typing import Any

import pytest

from olist.nucleo.configuracao.modelos import (
    ConjuntoConfiguracao,
    ErroConfiguracao,
    ia_habilitada_do_global,
)
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from tests.nucleo.configuracao.conftest import conjunto_basico
from tests.relogio import RelogioInjetado


def _conjunto() -> ConjuntoConfiguracao:
    return conjunto_basico(
        amigao={"agente": "amigao", "tipo": "agente", "limites": {"max_frases": 3}},
        reviews_alertas={
            "agente": "reviews_alertas",
            "tipo": "agente",
            "llm": {"classificacao_dado": "dado_sensivel"},
            "subagentes": {"classificador": {"tipo": "subagente_ia"}},
        },
    )


def _viva() -> tuple[ConfiguracaoViva, RepositorioVersoesEmMemoria]:
    relogio = RelogioInjetado()
    repo = RepositorioVersoesEmMemoria()
    viva = ConfiguracaoViva(ServicoVersoes(repo, lambda: relogio.agora().replace(tzinfo=UTC)))
    return viva, repo


def _amigao(viva: ConfiguracaoViva, max_frases: int) -> dict[str, Any]:
    doc: dict[str, Any] = viva.vigente().conjunto().agentes["amigao"]
    doc["limites"] = {"max_frases": max_frases}
    return doc


@pytest.fixture
def viva() -> ConfiguracaoViva:
    configuracao, _ = _viva()
    configuracao.iniciar(_conjunto(), "carga-inicial")
    return configuracao


def test_sem_iniciar_nao_ha_configuracao_vigente() -> None:
    nao_iniciada, _ = _viva()
    with pytest.raises(RuntimeError, match="não iniciada"):
        nao_iniciada.vigente()


def test_iniciar_publica_a_versao_1_com_a_efetiva_de_cada_item(viva: ConfiguracaoViva) -> None:
    atual = viva.vigente()
    assert atual.versao == 1
    assert atual.ids() == ["amigao", "classificador", "global", "reviews_alertas"]
    assert atual.efetiva("amigao").valores["limites"]["max_frases"] == 3
    assert atual.efetiva("classificador").origem_de("llm.perfil") == "global"
    assert {p["id"] for p in atual.perfis()} == {"simulado-padrao"}
    with pytest.raises(KeyError):
        atual.efetiva("mercado")


def test_iniciar_de_novo_nao_troca_a_fotografia_nem_muda_a_versao(viva: ConfiguracaoViva) -> None:
    antes = viva.vigente()
    outro = _conjunto()
    outro.agentes["amigao"]["limites"] = {"max_frases": 1}
    assert viva.iniciar(outro, "reinicio") is antes
    assert viva.vigente().efetiva("amigao").valores["limites"]["max_frases"] == 3


def test_recarga_a_quente_aplica_sem_reiniciar(viva: ConfiguracaoViva) -> None:
    """30.3: a próxima leitura já vê a versão nova, no mesmo objeto e no mesmo processo."""
    versao = viva.aplicar("amigao", _amigao(viva, 2), "ana")
    assert versao.versao == 2
    atual = viva.vigente()
    assert atual.versao == 2
    assert atual.efetiva("amigao").valores["limites"]["max_frases"] == 2
    assert atual.efetiva("reviews_alertas").valores["limites"]["max_frases"] == 3


def test_requisicao_em_andamento_termina_com_a_versao_do_inicio(viva: ConfiguracaoViva) -> None:
    """30.7, 30.8: a fotografia pega no início não muda, e `versao` é a que vai ao log."""
    na_requisicao = viva.vigente()
    viva.aplicar("amigao", _amigao(viva, 2), "ana")
    viva.aplicar("global", {**viva.vigente().conjunto().global_, "habilitado": False}, "ana")
    assert na_requisicao.versao == 1
    assert na_requisicao.efetiva("amigao").valores["limites"]["max_frases"] == 3
    assert na_requisicao.efetiva("amigao").valores["habilitado"] is True
    nova_requisicao = viva.vigente()
    assert nova_requisicao.versao == 3
    assert nova_requisicao.efetiva("amigao").valores["habilitado"] is False
    assert nova_requisicao is not na_requisicao


def test_alteracao_invalida_nao_troca_o_ponteiro(viva: ConfiguracaoViva) -> None:
    """30.4: a versão anterior continua ativa e é o mesmo objeto."""
    antes = viva.vigente()
    invalida = _amigao(viva, 2)
    invalida["llm"] = {"temperatura": 7}
    with pytest.raises(ErroConfiguracao) as e:
        viva.aplicar("amigao", invalida, "ana")
    assert [(v.campo, v.motivo) for v in e.value.violacoes] == [
        ("llm.temperatura", "fora_do_intervalo")
    ]
    assert viva.vigente() is antes and antes.versao == 1


def test_rollback_troca_a_fotografia_com_versao_nova(viva: ConfiguracaoViva) -> None:
    viva.aplicar("amigao", _amigao(viva, 2), "ana")
    volta = viva.reverter("amigao", 1, "diana")
    assert volta.versao == 3 and volta.origem_rollback == 1
    atual = viva.vigente()
    assert atual.versao == 3 and atual.efetiva("amigao").valores["limites"]["max_frases"] == 3


def test_alteracao_sem_mudanca_nao_gera_fotografia_nova(viva: ConfiguracaoViva) -> None:
    antes = viva.vigente()
    viva.aplicar("amigao", viva.vigente().conjunto().agentes["amigao"], "ana")
    assert viva.vigente() is antes


def test_fotografia_e_isolada_de_quem_a_le(viva: ConfiguracaoViva) -> None:
    """Mexer no que `efetiva`, `perfis` ou `conjunto` devolvem não altera a fotografia."""
    atual = viva.vigente()
    atual.efetiva("amigao").valores["limites"]["max_frases"] = 99
    atual.perfis().clear()
    atual.conjunto().agentes.clear()
    assert atual.efetiva("amigao").valores["limites"]["max_frases"] == 3
    assert len(atual.perfis()) == 1 and "amigao" in atual.conjunto().agentes


def test_fotografia_nao_muda_quando_o_conjunto_de_origem_muda() -> None:
    conjunto = _conjunto()
    viva, _ = _viva()
    viva.iniciar(copy.deepcopy(conjunto), "carga")
    snapshot = viva.vigente()
    conjunto.agentes["amigao"]["limites"]["max_frases"] = 50
    assert snapshot.efetiva("amigao").valores["limites"]["max_frases"] == 3


def test_leitores_nunca_veem_fotografia_mista_durante_a_troca() -> None:
    """30.3, 30.7: cada fotografia lida é coerente, com versão e conteúdo do mesmo instante.

    A cada versão `n` o `max_frases` do Amigão vale `n + 10`. Se a troca fosse parcial, um
    leitor veria uma versão com o valor de outra.
    """
    viva, _ = _viva()
    viva.iniciar(_conjunto(), "carga")
    viva.aplicar(
        "amigao", {"agente": "amigao", "tipo": "agente", "limites": {"max_frases": 12}}, "u"
    )
    parar = threading.Event()
    incoerentes: list[tuple[int, int]] = []
    leituras = [0]

    def ler() -> None:
        while not parar.is_set():
            foto = viva.vigente()
            valor = foto.efetiva("amigao").valores["limites"]["max_frases"]
            leituras[0] += 1
            if valor != foto.versao + 10:
                incoerentes.append((foto.versao, valor))

    leitores = [threading.Thread(target=ler) for _ in range(6)]
    for t in leitores:
        t.start()
    try:
        for versao in range(3, 40):
            viva.aplicar(
                "amigao",
                {"agente": "amigao", "tipo": "agente", "limites": {"max_frases": versao + 10}},
                "u",
            )
    finally:
        parar.set()
        for t in leitores:
            t.join()
    assert viva.vigente().versao == 39
    assert leituras[0] > 0
    assert incoerentes == []


def test_escritas_simultaneas_terminam_na_ultima_versao_gravada() -> None:
    viva, repo = _viva()
    viva.iniciar(_conjunto(), "carga")

    def escrever(n: int) -> None:
        viva.aplicar(
            "amigao",
            {"agente": "amigao", "tipo": "agente", "limites": {"max_frases": 10 + n}},
            f"u{n}",
        )

    fios = [threading.Thread(target=escrever, args=(n,)) for n in range(10)]
    for f in fios:
        f.start()
    for f in fios:
        f.join()
    final = viva.vigente()
    ultima = max(repo.listar(), key=lambda v: v.versao)
    assert final.versao == ultima.versao == 11
    assert (
        final.efetiva("amigao").valores["limites"]["max_frases"]
        == ultima.conteudo["limites"]["max_frases"]
    )


def test_timestamp_vem_do_relogio_injetado() -> None:
    relogio = RelogioInjetado()
    repo = RepositorioVersoesEmMemoria()
    viva = ConfiguracaoViva(ServicoVersoes(repo, lambda: relogio.agora().replace(tzinfo=UTC)))
    viva.iniciar(_conjunto(), "carga")
    relogio.avancar(days=3)
    versao = viva.aplicar("amigao", _amigao(viva, 2), "ana")
    assert versao.ts == datetime(2018, 9, 1, 12, 0, tzinfo=UTC)


# ---------------------------------------------------------------- interruptor e limite (10.9)
def test_ia_habilitada_ausente_vale_verdadeiro_e_valor_nao_booleano_e_erro() -> None:
    assert ia_habilitada_do_global({}) is True
    assert ia_habilitada_do_global({"ia_habilitada": False}) is False
    with pytest.raises(ValueError, match="ia_habilitada"):
        ia_habilitada_do_global({"ia_habilitada": "nao"})


def test_vigente_le_interruptor_e_limite_da_global_e_valores_llm_os_leva_ao_agente(
    viva: ConfiguracaoViva,
) -> None:
    atual = viva.vigente()
    assert atual.ia_habilitada() is True
    assert atual.limite_requisicoes_por_minuto() is None  # <definir> em config/global.yaml
    assert "ia_habilitada" not in atual.efetiva("amigao").valores
    assert atual.valores_llm("amigao")["ia_habilitada"] is True
    glob = viva.vigente().conjunto().global_
    glob.update(ia_habilitada=False, rate_limit={"requisicoes_por_minuto": 90})
    viva.aplicar("global", glob, "admin")
    novo = viva.vigente()
    assert novo.ia_habilitada() is False
    assert novo.limite_requisicoes_por_minuto() == 90
    assert novo.valores_llm("amigao")["ia_habilitada"] is False
    assert atual.ia_habilitada() is True  # a fotografia anterior não muda (Req 30.7)
