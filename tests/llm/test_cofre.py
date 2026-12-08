"""Cofre_Segredos por variáveis de ambiente e perfil indisponível (Req 32.1, 32.2, 32.6)."""

from __future__ import annotations

import copy
import pickle

import pytest

from olist.llm.adaptador import PerfilLLM
from olist.llm.cofre import (
    NOME_INVALIDO,
    CofreAmbiente,
    CofreSegredos,
    Segredo,
    SegredoAusente,
    nome_segredo_valido,
    perfis_disponiveis,
    segredo_do_perfil,
    situacao_do_perfil,
)

VALOR = "valor-ficticio-do-teste-123456"


def _nuvem(segredo_ref: str | None = "OPENAI_API_KEY") -> PerfilLLM:
    return PerfilLLM(
        id="openai-gpt",
        provedor="openai",
        local=False,
        modelo="modelo-a-definir",
        segredo_ref=segredo_ref,
        regiao_processamento="regiao-a-definir",
    )


SIMULADO = PerfilLLM(id="simulado-padrao", provedor="simulado", local=True)


def test_cofre_ambiente_cumpre_a_interface() -> None:
    assert isinstance(CofreAmbiente({}), CofreSegredos)


def test_le_o_valor_do_ambiente_so_na_chamada() -> None:
    ambiente = {"OPENAI_API_KEY": VALOR}
    cofre = CofreAmbiente(ambiente)
    assert cofre.obter("OPENAI_API_KEY").revelar() == VALOR
    ambiente["OPENAI_API_KEY"] = "outro-valor-ficticio-7890"
    assert cofre.obter("OPENAI_API_KEY").revelar() == "outro-valor-ficticio-7890"


def test_usa_os_environ_quando_nao_recebe_mapa(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", VALOR)
    assert CofreAmbiente().presente("OPENAI_API_KEY")
    monkeypatch.delenv("OPENAI_API_KEY")
    assert not CofreAmbiente().presente("OPENAI_API_KEY")


@pytest.mark.parametrize("valor", ["", "   ", "\n"])
def test_variavel_vazia_conta_como_ausente(valor: str) -> None:
    assert not CofreAmbiente({"OPENAI_API_KEY": valor}).presente("OPENAI_API_KEY")


def test_segredo_ausente_informa_so_o_nome() -> None:
    with pytest.raises(SegredoAusente) as erro:
        CofreAmbiente({}).obter("OPENAI_API_KEY")
    assert "OPENAI_API_KEY" in str(erro.value)
    assert erro.value.nome == "OPENAI_API_KEY"


def test_nome_invalido_nao_e_ecoado() -> None:
    chave_colada = "sk-abcdefghijklmnopqrstuvwxyz0123456789"
    with pytest.raises(SegredoAusente) as erro:
        CofreAmbiente({chave_colada: VALOR}).obter(chave_colada)
    assert chave_colada not in str(erro.value)
    assert NOME_INVALIDO in str(erro.value)


@pytest.mark.parametrize(
    ("nome", "valido"),
    [
        ("OPENAI_API_KEY", True),
        ("A1", True),
        ("openai_api_key", False),
        ("1CHAVE", False),
        ("A", False),
        ("A" * 32, False),
        ("AKIAABCDEFGHIJKLMNOP", False),
        (None, False),
    ],
)
def test_validade_do_nome(nome: object, valido: bool) -> None:
    assert nome_segredo_valido(nome) is valido


def test_segredo_nunca_aparece_em_repr_str_ou_format() -> None:
    segredo = Segredo(VALOR)
    for texto in (repr(segredo), str(segredo), f"{segredo}", f"{segredo!r}"):
        assert VALOR not in texto
    assert VALOR not in repr([segredo]) + repr({"k": segredo})


def test_segredo_nao_serializa() -> None:
    segredo = Segredo(VALOR)
    with pytest.raises(TypeError):
        pickle.dumps(segredo)
    with pytest.raises(TypeError):
        copy.deepcopy(segredo)


def test_perfil_sem_segredo_ref_fica_disponivel() -> None:
    situacao = situacao_do_perfil(SIMULADO, CofreAmbiente({}))
    assert situacao.disponivel
    assert situacao.estado == "disponivel"
    assert situacao.segredo_ausente is None
    assert segredo_do_perfil(SIMULADO, CofreAmbiente({})) is None


def test_perfil_com_segredo_presente_fica_disponivel() -> None:
    cofre = CofreAmbiente({"OPENAI_API_KEY": VALOR})
    situacao = situacao_do_perfil(_nuvem(), cofre)
    assert situacao.disponivel
    assert situacao.segredo_presente
    assert situacao.segredo_ref == "OPENAI_API_KEY"
    assert VALOR not in repr(situacao)


def test_perfil_com_segredo_ausente_fica_indisponivel_com_o_nome() -> None:
    situacao = situacao_do_perfil(_nuvem(), CofreAmbiente({}))
    assert not situacao.disponivel
    assert situacao.estado == "indisponivel"
    assert situacao.segredo_ausente == "OPENAI_API_KEY"
    assert not situacao.segredo_presente


def test_segredo_ref_invalido_marca_indisponivel_sem_ecoar() -> None:
    colado = "sk-abcdefghijklmnopqrstuvwxyz0123456789"
    situacao = situacao_do_perfil(_nuvem(colado), CofreAmbiente({colado: VALOR}))
    assert not situacao.disponivel
    assert colado not in repr(situacao)
    assert situacao.segredo_ausente == NOME_INVALIDO


def test_perfis_disponiveis_mantem_a_ordem_e_filtra() -> None:
    outro = PerfilLLM(
        id="anthropic-x",
        provedor="anthropic",
        local=False,
        modelo="m",
        segredo_ref="ANTHROPIC_API_KEY",
        regiao_processamento="r",
    )
    cofre = CofreAmbiente({"ANTHROPIC_API_KEY": VALOR})
    ordem = [_nuvem(), SIMULADO, outro]
    assert [p.id for p in perfis_disponiveis(ordem, cofre)] == ["simulado-padrao", "anthropic-x"]


def test_segredo_do_perfil_le_na_hora_da_chamada() -> None:
    ambiente: dict[str, str] = {}
    cofre = CofreAmbiente(ambiente)
    with pytest.raises(SegredoAusente):
        segredo_do_perfil(_nuvem(), cofre)
    ambiente["OPENAI_API_KEY"] = VALOR
    segredo = segredo_do_perfil(_nuvem(), cofre)
    assert segredo is not None
    assert segredo.revelar() == VALOR
