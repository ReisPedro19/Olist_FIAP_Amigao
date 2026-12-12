"""``RepositorioVersoesSql`` sobre um ``ArmazemLinhas`` falso (tarefa 3.12; ADR-006).
Requisitos: 30.1, 30.5, 30.6.
"""

from __future__ import annotations

import copy
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import pytest

from olist.nucleo.configuracao.versoes import (
    LinhaPrimitiva,
    RepositorioVersoesSql,
    ServicoVersoes,
    VersaoConfiguracao,
)
from tests.nucleo.configuracao.conftest import conjunto_basico
from tests.relogio import RelogioInjetado


class ArmazemFalso:
    """Guarda tuplas puras e rejeita (agente_id, versao) repetido, como a chave primária."""

    def __init__(self) -> None:
        self.linhas: list[LinhaPrimitiva] = []
        self.gravacoes = 0

    def listar(self) -> Sequence[LinhaPrimitiva]:
        return list(self.linhas)

    def gravar(self, linhas: Sequence[LinhaPrimitiva]) -> None:
        chaves = [(li[0], li[1]) for li in linhas]
        existentes = {(li[0], li[1]) for li in self.linhas}
        if len(set(chaves)) != len(chaves) or existentes & set(chaves):
            raise ValueError("chave repetida")
        self.gravacoes += 1
        self.linhas.extend(linhas)


def _amigao(**limites: Any) -> dict[str, Any]:
    return {"agente": "amigao", "tipo": "agente", "limites": {"max_frases": 3, **limites}}


def _servico() -> tuple[ServicoVersoes, ArmazemFalso, RelogioInjetado]:
    relogio = RelogioInjetado()
    armazem = ArmazemFalso()
    servico = ServicoVersoes(
        RepositorioVersoesSql(armazem), lambda: relogio.agora().replace(tzinfo=UTC)
    )
    servico.registrar_inicial(conjunto_basico(amigao=_amigao()), "carga-inicial")
    return servico, armazem, relogio


def test_converte_de_e_para_tuplas_de_primitivos() -> None:
    armazem = ArmazemFalso()
    repo = RepositorioVersoesSql(armazem)
    ts = datetime(2018, 8, 29, 12, 0, tzinfo=UTC)
    v1 = VersaoConfiguracao.criar("global", 1, ts, "ana", {"a": 1})
    v2 = VersaoConfiguracao.criar("global", 2, ts, "ana", {"a": 2}, origem_rollback=1)
    repo.gravar([v1, v2])
    assert armazem.linhas == [
        ("global", 1, ts, "ana", '{"a":1}', v1.hash, None),
        ("global", 2, ts, "ana", '{"a":2}', v2.hash, 1),
    ]
    assert all(type(li) is tuple for li in armazem.linhas)
    assert repo.listar() == (v1, v2)


def test_listar_vazio_e_gravar_repetido_propaga_o_erro() -> None:
    armazem = ArmazemFalso()
    repo = RepositorioVersoesSql(armazem)
    assert repo.listar() == ()
    v = VersaoConfiguracao.criar("global", 1, datetime(2018, 8, 29, tzinfo=UTC), "ana", {})
    repo.gravar([v])
    with pytest.raises(ValueError, match="chave repetida"):
        repo.gravar([v])
    assert repo.listar() == (v,)


def test_servico_registra_aplica_compara_e_historiza_sobre_o_armazem() -> None:
    servico, armazem, relogio = _servico()
    assert servico.versao_atual() == 1 and len(armazem.linhas) == 3
    assert servico.registrar_inicial(conjunto_basico(amigao=_amigao()), "outro") == 1
    assert armazem.gravacoes == 1  # a carga repetida não grava
    relogio.avancar(hours=1)
    nova = servico.aplicar("amigao", _amigao(max_frases=2), "bia")
    assert nova.versao == 2 and servico.versao_atual() == 2
    assert [d.caminho for d in servico.comparar("amigao", 1, 2)] == ["limites.max_frases"]
    assert [r.versao.versao for r in servico.historico("amigao")] == [2, 1]
    conjunto = servico.conjunto_em(1)
    assert conjunto is not None and conjunto.agentes["amigao"]["limites"] == {"max_frases": 3}


def test_rollback_cria_versao_nova_com_origem_e_nao_apaga_o_historico() -> None:
    servico, armazem, _ = _servico()
    servico.aplicar("amigao", _amigao(max_frases=2), "bia")
    antes = copy.deepcopy(armazem.linhas)
    volta = servico.reverter("amigao", 1, "ana")
    assert (volta.versao, volta.origem_rollback) == (3, 1)
    assert armazem.linhas[: len(antes)] == antes
    assert armazem.linhas[-1][1] == 3 and armazem.linhas[-1][6] == 1
    conjunto = servico.conjunto_em()
    assert conjunto is not None and conjunto.agentes["amigao"]["limites"] == {"max_frases": 3}
    assert servico.versao_do_item("amigao", 3).origem_rollback == 1
