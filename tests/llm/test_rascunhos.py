"""Identificador e versão de rascunho (tarefa 8.8; Req 2.7)."""

from __future__ import annotations

import re

import pytest

from olist.llm.rascunhos import (
    FonteRascunhoAleatoria,
    FonteRascunhoSequencial,
    Rascunho,
    RascunhoIdInvalido,
    VersionadorRascunhos,
    validar_rascunho_id,
)


def _versionador() -> VersionadorRascunhos:
    return VersionadorRascunhos(FonteRascunhoSequencial())


def test_rascunho_novo_recebe_id_da_fonte_e_versao_1() -> None:
    assert _versionador().registrar() == Rascunho("rasc-000001", 1)


def test_id_existente_recebe_a_versao_seguinte_sem_gastar_a_fonte() -> None:
    v = _versionador()
    primeiro = v.registrar()
    assert v.registrar(primeiro.rascunho_id) == Rascunho("rasc-000001", 2)
    assert v.registrar(primeiro.rascunho_id) == Rascunho("rasc-000001", 3)
    assert v.registrar() == Rascunho("rasc-000002", 1)
    assert v.versao_atual("rasc-000001") == 3


def test_versoes_de_rascunhos_diferentes_sao_independentes() -> None:
    v = _versionador()
    a, b = v.registrar(), v.registrar()
    v.registrar(a.rascunho_id)
    assert (v.versao_atual(a.rascunho_id), v.versao_atual(b.rascunho_id)) == (2, 1)


def test_id_desconhecido_do_versionador_comeca_na_versao_1() -> None:
    assert _versionador().registrar("caso-77") == Rascunho("caso-77", 1)
    assert _versionador().versao_atual("nao-existe") == 0


def test_mesma_sequencia_de_chamadas_gera_os_mesmos_ids_e_versoes() -> None:
    def rodar() -> list[Rascunho]:
        v = _versionador()
        a = v.registrar()
        return [a, v.registrar(a.rascunho_id), v.registrar(), v.registrar(a.rascunho_id)]

    assert rodar() == rodar()


@pytest.mark.parametrize("invalido", ["", "com espaço", "a@b.com", "x" * 65, "linha\nnova", "é"])
def test_id_fora_do_formato_e_recusado(invalido: str) -> None:
    with pytest.raises(RascunhoIdInvalido):
        validar_rascunho_id(invalido)
    with pytest.raises(RascunhoIdInvalido):
        _versionador().registrar(invalido)


def test_validar_aceita_ausente_e_identificador() -> None:
    validar_rascunho_id(None)
    validar_rascunho_id("rasc-000001")


def test_fonte_aleatoria_gera_ids_distintos_que_o_log_nao_confunde_com_chave() -> None:
    fonte = FonteRascunhoAleatoria()
    ids = {fonte.novo() for _ in range(200)}
    assert len(ids) == 200
    assert all(re.fullmatch(r"rasc-[0-9a-f]{16}", i) for i in ids)


def test_fonte_sequencial_aceita_prefixo_e_inicio() -> None:
    assert FonteRascunhoSequencial("r", 7).novo() == "r-000007"
    with pytest.raises(ValueError):
        FonteRascunhoSequencial(inicio=-1)
