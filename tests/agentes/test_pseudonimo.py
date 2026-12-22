"""``cliente_pseudo`` por HMAC com a chave do Cofre_Segredos (Req 11.2, 11.10, 47.11).

A Property 3 (determinismo para qualquer ``customer_unique_id``) é da tarefa 11.3 (qa-testes).
Aqui ficam o formato, um vetor fixo, a falha fechada sem vazamento, a leitura do Cofre no momento
da chamada e a paridade com ``dados.pseudonimo`` (a mesma fórmula nos dois lugares).
"""

from __future__ import annotations

import re
import traceback

import pytest
from hypothesis import given
from hypothesis import strategies as st

from olist.agentes.comum.mascarador_pii import MASCARA, mascarar_registro_cliente
from olist.agentes.comum.pseudonimo import (
    PADRAO,
    VARIAVEL_CHAVE,
    ErroChavePseudonimo,
    chave_do_cofre,
    eh_pseudonimo,
    pseudonimo,
)
from olist.dados import pseudonimo as dados_pseudonimo
from olist.llm.cofre import CofreAmbiente

CHAVE = "k" * 32
OUTRA_CHAVE = "z" * 32
CUSTOMER_UNIQUE_ID = "7c396fd4830fd04220f754e42b4e5bff"
# Vetor fixo: HMAC-SHA256(chave="k"*32, "u1") em hexadecimal, 32 primeiros caracteres.
VETOR_U1 = "cp1_4b3cc1583c6d0617acde108c31b20bc7"
VETOR_ID = "cp1_6efe30ae9c0b2281f0ddcfab1af99d2a"


def _cofre(chave: str | None = CHAVE) -> CofreAmbiente:
    return CofreAmbiente({} if chave is None else {VARIAVEL_CHAVE: chave})


# ------------------------------------------------------------------------------- formato


def test_formato_do_contrato() -> None:
    valor = pseudonimo(CUSTOMER_UNIQUE_ID, _cofre())
    assert PADRAO.fullmatch(valor)
    assert valor.startswith("cp1_")
    assert len(valor) == 4 + 32
    assert valor == valor.lower()


def test_vetor_fixo() -> None:
    assert pseudonimo("u1", _cofre()) == VETOR_U1
    assert pseudonimo(CUSTOMER_UNIQUE_ID, _cofre()) == VETOR_ID


def test_padrao_e_o_do_contrato_e_o_de_dados() -> None:
    assert PADRAO.pattern == r"^cp1_[0-9a-f]{32}\Z"
    assert PADRAO.pattern == dados_pseudonimo.PADRAO.pattern


@pytest.mark.parametrize("padrao", [PADRAO, dados_pseudonimo.PADRAO])
@pytest.mark.parametrize("sufixo", ["\n", "\r\n", " ", "\n\n"])
def test_padrao_recusa_quebra_de_linha_final_em_qualquer_uso(
    padrao: re.Pattern[str], sufixo: str
) -> None:
    """Issue #312: ``$`` simples aceitava ``\\n`` final em ``match`` e ``search``."""
    valido = "cp1_" + "a" * 32
    assert padrao.match(valido) and padrao.search(valido) and padrao.fullmatch(valido)
    ruim = valido + sufixo
    assert padrao.match(ruim) is None
    assert padrao.search(ruim) is None
    assert padrao.fullmatch(ruim) is None


def test_eh_pseudonimo_recusa_quebra_de_linha_final() -> None:
    assert not eh_pseudonimo("cp1_" + "a" * 32 + "\n")


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        (VETOR_U1, True),
        ("cp1_" + "0" * 32, True),
        ("cp1_" + "A" * 32, False),
        ("cp1_" + "a" * 31, False),
        ("cp1_" + "a" * 33, False),
        ("cp1_" + "a" * 32 + "\n", False),
        ("CP1_" + "a" * 32, False),
        (CUSTOMER_UNIQUE_ID, False),
        ("<mascarado>", False),
        (None, False),
        (123, False),
    ],
)
def test_eh_pseudonimo(valor: object, esperado: bool) -> None:
    assert eh_pseudonimo(valor) is esperado


# ---------------------------------------------------------------------------- determinismo


def test_mesma_chave_e_entrada_dao_o_mesmo_valor() -> None:
    assert pseudonimo("u1", _cofre()) == pseudonimo("u1", _cofre())


def test_entradas_diferentes_dao_valores_diferentes() -> None:
    assert pseudonimo("u1", _cofre()) != pseudonimo("u2", _cofre())


def test_chave_diferente_muda_o_valor() -> None:
    assert pseudonimo("u1", _cofre(CHAVE)) != pseudonimo("u1", _cofre(OUTRA_CHAVE))


def test_identificador_nao_aparece_no_pseudonimo() -> None:
    assert CUSTOMER_UNIQUE_ID not in pseudonimo(CUSTOMER_UNIQUE_ID, _cofre())


# ------------------------------------------------------------------- Cofre no momento da chamada


def test_le_o_cofre_a_cada_chamada() -> None:
    ambiente = {VARIAVEL_CHAVE: CHAVE}
    cofre = CofreAmbiente(ambiente)
    antes = pseudonimo("u1", cofre)
    ambiente[VARIAVEL_CHAVE] = OUTRA_CHAVE
    depois = pseudonimo("u1", cofre)
    assert antes == VETOR_U1
    assert depois != antes
    del ambiente[VARIAVEL_CHAVE]
    with pytest.raises(ErroChavePseudonimo):
        pseudonimo("u1", cofre)


def test_chave_do_cofre_le_a_variavel_de_ambiente(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(VARIAVEL_CHAVE, CHAVE)
    assert chave_do_cofre(CofreAmbiente()) == CHAVE.encode("utf-8")
    assert pseudonimo("u1", CofreAmbiente()) == VETOR_U1


def test_variavel_do_cofre_chama_pseudonimo_chave() -> None:
    assert VARIAVEL_CHAVE == "PSEUDONIMO_CHAVE"


# ---------------------------------------------------------------------- falha fechada (sem vazar)


def test_sem_chave_falha_fechada_e_cita_so_o_nome() -> None:
    with pytest.raises(ErroChavePseudonimo, match="PSEUDONIMO_CHAVE") as erro:
        pseudonimo(CUSTOMER_UNIQUE_ID, _cofre(None))
    assert CUSTOMER_UNIQUE_ID not in str(erro.value)


@pytest.mark.parametrize("valor", ["", "   ", "\n"])
def test_chave_vazia_ou_em_branco_falha_fechada(valor: str) -> None:
    with pytest.raises(ErroChavePseudonimo, match="PSEUDONIMO_CHAVE"):
        pseudonimo("u1", _cofre(valor))


@pytest.mark.parametrize("tamanho", [1, 16, 31])
def test_chave_curta_falha_fechada_sem_mostrar_a_chave(tamanho: int) -> None:
    chave = "Qx7#" * 8  # sem "Q" nem "#" em nenhum relato de erro
    chave = chave[:tamanho]
    assert chave
    with pytest.raises(ErroChavePseudonimo, match="curta") as erro:
        pseudonimo("u1", _cofre(chave))
    relato = "".join(traceback.format_exception(erro.value)) + repr(erro.value)
    assert chave not in relato
    assert str(tamanho) not in str(erro.value)


def test_chave_de_31_bytes_com_acento_conta_bytes_e_nao_caracteres() -> None:
    # 16 caracteres de 2 bytes dão 32 bytes: vale. 15 dão 30: não vale.
    assert pseudonimo("u1", _cofre("é" * 16)).startswith("cp1_")
    with pytest.raises(ErroChavePseudonimo):
        pseudonimo("u1", _cofre("é" * 15))


@pytest.mark.parametrize("vazio", ["", "  ", "\t\n"])
def test_identificador_vazio_e_recusado(vazio: str) -> None:
    with pytest.raises(ErroChavePseudonimo, match="customer_unique_id"):
        pseudonimo(vazio, _cofre())


def test_identificador_que_nao_e_texto_e_recusado() -> None:
    with pytest.raises(ErroChavePseudonimo):
        pseudonimo(None, _cofre())  # type: ignore[arg-type]


def test_erro_nao_traz_a_chave_nem_o_identificador_nem_a_cadeia_do_cofre() -> None:
    with pytest.raises(ErroChavePseudonimo) as erro:
        pseudonimo(CUSTOMER_UNIQUE_ID, _cofre(None))
    assert erro.value.__suppress_context__
    relato = "".join(traceback.format_exception(erro.value))
    assert CUSTOMER_UNIQUE_ID not in relato
    assert CHAVE not in relato


def test_erro_e_um_value_error() -> None:
    assert issubclass(ErroChavePseudonimo, ValueError)


# ---------------------------------------------------------------- paridade com dados.pseudonimo

_IDS = st.text(st.characters(blacklist_categories=("Cs",)), min_size=1, max_size=80).filter(
    lambda s: bool(s.strip())
)
_CHAVES = st.text(st.characters(blacklist_categories=("Cs",)), min_size=32, max_size=64).filter(
    lambda s: bool(s.strip())
)


@given(identificador=_IDS, chave=_CHAVES)
def test_mesmo_valor_que_dados_pseudonimo(identificador: str, chave: str) -> None:
    daqui = pseudonimo(identificador, _cofre(chave))
    de_dados = dados_pseudonimo.pseudonimo(identificador, chave.encode("utf-8"))
    assert daqui == de_dados


def test_paridade_com_a_chave_lida_do_ambiente_por_dados(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(VARIAVEL_CHAVE, CHAVE)
    assert pseudonimo(CUSTOMER_UNIQUE_ID, CofreAmbiente()) == dados_pseudonimo.pseudonimo(
        CUSTOMER_UNIQUE_ID, dados_pseudonimo.chave_do_ambiente()
    )


# ------------------------------------------------------------------- com o Mascarador_PII


def test_mascarador_aceita_o_pseudonimo_e_esconde_o_identificador() -> None:
    registro = {
        "order_id": "e481f51cbdc54678b7cc49136f2d6af7",
        "customer_id": "9ef432eb625129730ab6c1bb1a2d0e55",
        "customer_unique_id": CUSTOMER_UNIQUE_ID,
        "customer_zip_code_prefix": "01310",
        "customer_city": "sao paulo",
        "review_comment_message": "Atrasou.",
    }
    pseudo = pseudonimo(registro["customer_unique_id"], _cofre())
    saida = mascarar_registro_cliente(registro, cliente_pseudo=pseudo)
    assert saida["cliente_pseudo"] == pseudo
    assert saida["customer_unique_id"] == MASCARA
    assert CUSTOMER_UNIQUE_ID not in str(saida)
