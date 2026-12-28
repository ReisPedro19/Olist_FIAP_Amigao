"""Aviso de versão nova da Recarga_Quente, que a composição liga ao ``config.versao_mudou`` (Req
46.3, 30.3; pendência P3 da tarefa 23.6)."""

from __future__ import annotations

import pytest

from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import VersaoConfiguracao
from tests.nucleo.configuracao.test_recarga import _amigao, _conjunto, _viva


@pytest.fixture
def viva() -> ConfiguracaoViva:
    configuracao, _ = _viva()
    configuracao.iniciar(_conjunto(), "carga-inicial")
    return configuracao


def test_cada_versao_nova_avisa_quem_observa_depois_da_troca(viva: ConfiguracaoViva) -> None:
    vistos: list[tuple[int, int]] = []

    def observar(versao: VersaoConfiguracao) -> None:
        vistos.append((versao.versao, viva.vigente().versao))  # o ponteiro já trocou

    viva.observar(observar)
    nova = viva.aplicar("amigao", _amigao(viva, 2), "ana")
    revertida = viva.reverter("amigao", 1, "ana")
    assert vistos == [(nova.versao, 2), (revertida.versao, 3)]


def test_conteudo_igual_ao_ativo_e_alteracao_invalida_nao_avisam(viva: ConfiguracaoViva) -> None:
    vistos: list[int] = []
    viva.observar(lambda v: vistos.append(v.versao))
    viva.aplicar("amigao", viva.vigente().conjunto().agentes["amigao"], "ana")
    invalida = _amigao(viva, 2)
    invalida["llm"] = {"temperatura": 7}
    with pytest.raises(ValueError):
        viva.aplicar("amigao", invalida, "ana")
    assert vistos == [] and viva.vigente().versao == 1


def test_falha_de_quem_observa_nao_desfaz_a_versao_nem_cala_os_demais(
    viva: ConfiguracaoViva,
) -> None:
    vistos: list[int] = []

    def quebrar(versao: VersaoConfiguracao) -> None:
        raise RuntimeError("canal fora")

    viva.observar(quebrar)
    viva.observar(lambda v: vistos.append(v.versao))
    nova = viva.aplicar("amigao", _amigao(viva, 2), "ana")
    assert viva.vigente().versao == nova.versao == 2
    assert vistos == [2]
