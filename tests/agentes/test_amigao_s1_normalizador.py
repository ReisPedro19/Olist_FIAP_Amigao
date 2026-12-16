"""Testes de exemplo do Amigão S1 Normalizador (tarefa 12.1; Req 3.1 a 3.14).

As Properties 5 a 13 e 59 são da tarefa 12.6 (qa-testes) e não entram aqui.
"""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from olist.agentes.amigao.s1_normalizador import (
    CAMPOS_DATASET_PARA_CADASTRO,
    CAMPOS_OBRIGATORIOS,
    NOMES_DATASET_COM_GRAFIA_ORIGINAL,
    UFS_VALIDAS,
    ErroFormulario,
    Normalizador,
    normalizar,
    normalizar_produto_dataset,
)
from olist.dados.categoria_canonica import ConstrutorCategorias
from olist.dados.tipos import COLUNAS_TIPADAS
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.heranca import resolver

RAIZ = Path(__file__).resolve().parents[2]
ESQUEMA = json.loads((RAIZ / "contratos/subagentes/amigao_s1_normalizador.json").read_text("utf-8"))
VALIDADOR = Draft202012Validator(ESQUEMA)

_CONSTRUTOR = ConstrutorCategorias()
_COLUNAS = [n for n, _ in COLUNAS_TIPADAS["products"]]
_LINHA: list[Any] = [None] * len(_COLUNAS)
_LINHA[_COLUNAS.index("product_category_name")] = "cama_mesa_banho"
_CONSTRUTOR.observar([tuple(_LINHA)])
TABELA = _CONSTRUTOR.resultado()
FATOR = 6000.0


def _mapear(c: str | None) -> str | None:
    return TABELA.mapear(c)


def _form(**mudancas: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id_formulario": "0b9f2a6e-7a53-4a4b-9a43-3b1f5f0a6c11",
        "seller_id": "s1",
        "categoria": "Cama, mesa, banho",
        "preco": 89.9,
        "peso_g": 1200,
        "altura_cm": 10,
        "largura_cm": 20,
        "comprimento_cm": 30,
        "uf_vendedor": "SP",
        "rascunho_cadastro_id": None,
    }
    base.update(mudancas)
    return base


def _rodar(**mudancas: Any) -> dict[str, Any]:
    r = normalizar(_form(**mudancas), fator_cubagem=FATOR, mapear=_mapear).como_dict()
    assert list(VALIDADOR.iter_errors(r)) == []
    return r


def test_valido_padroniza_e_calcula_cubagem() -> None:
    r = _rodar()
    assert r["status"] == "valido"
    assert r["motivo_invalido"] is None
    assert r["erros"] == []
    assert r["categoria_canonica"] == "cama_mesa_banho"
    assert r["preco_brl"] == "89.90"
    assert r["peso_g"] == 1200
    assert r["dimensoes_cm"] == {"a": 10, "l": 20, "c": 30}
    assert r["volume_cm3"] == pytest.approx(10 * 20 * 30 / 6000)
    assert r["avisos"] == []


@pytest.mark.parametrize(
    ("preco", "esperado"),
    [(89.9, "89.90"), (10, "10.00"), (0.005, "0.01"), (1234567.891, "1234567.89"), (1e-9, "0.00")],
)
def test_preco_com_duas_casas(preco: float, esperado: str) -> None:
    assert _rodar(preco=preco)["preco_brl"] in {esperado, "0.00"}
    assert _rodar(preco=preco)["preco_brl"] == esperado


@pytest.mark.parametrize("preco", [0, -1, -0.01, float("nan"), float("-inf")])
def test_preco_nao_positivo(preco: float) -> None:
    r = _rodar(preco=preco)
    assert r["status"] == "invalido"
    assert r["motivo_invalido"] == "preco_nao_positivo"
    assert r["erros"] == [{"campo": "preco", "motivo": "preco_nao_positivo"}]
    assert r["volume_cm3"] is None
    assert r["avisos"] == []


def test_preco_zero_mantem_preco_brl_do_contrato() -> None:
    assert _rodar(preco=0)["preco_brl"] == "0.00"


@pytest.mark.parametrize("uf", ["XX", "", "S", "sp1", "Sao Paulo"])
def test_uf_invalida(uf: str) -> None:
    r = _rodar(uf_vendedor=uf)
    assert r["status"] == "invalido"
    assert r["motivo_invalido"] == "uf_invalida"
    assert r["erros"] == [{"campo": "uf_vendedor", "motivo": "uf_invalida"}]


def test_27_ufs_validas() -> None:
    assert len(UFS_VALIDAS) == 27
    for uf in sorted(UFS_VALIDAS):
        assert _rodar(uf_vendedor=uf)["status"] == "valido"


def test_uf_com_caixa_e_espaco_e_aceita_e_original_fica_intacto() -> None:
    r = _rodar(uf_vendedor=" sp ")
    assert r["status"] == "valido"
    assert r["original"]["uf_vendedor"] == " sp "


def test_preco_e_uf_invalidos_listam_os_dois_erros() -> None:
    r = _rodar(preco=0, uf_vendedor="ZZ")
    assert r["motivo_invalido"] == "preco_nao_positivo"
    assert [e["campo"] for e in r["erros"]] == ["preco", "uf_vendedor"]


def test_categoria_sem_mapeamento_interrompe_a_cadeia() -> None:
    r = _rodar(categoria="Brinquedos de outro planeta")
    assert r["status"] == "categoria_nao_mapeada"
    assert r["motivo_invalido"] is None
    assert r["categoria_canonica"] is None
    assert r["erros"] == [{"campo": "categoria", "motivo": "categoria_nao_mapeada"}]
    assert r["volume_cm3"] is None


def test_invalido_vem_antes_de_categoria_nao_mapeada() -> None:
    r = _rodar(categoria="xyz", preco=-5)
    assert r["status"] == "invalido"
    assert [e["campo"] for e in r["erros"]] == ["categoria", "preco"]


def test_sinonimo_de_categoria_cai_na_mesma_canonica() -> None:
    assert _rodar(categoria="  CAMA mesa-banho ")["categoria_canonica"] == "cama_mesa_banho"


@pytest.mark.parametrize("campo", ["peso_g", "altura_cm", "largura_cm", "comprimento_cm"])
def test_dimensao_ausente_vira_aviso_e_nao_falha(campo: str) -> None:
    r = _rodar(**{campo: None})
    assert r["status"] == "com_avisos"
    assert r["avisos"] == ["dimensao_ausente"]
    assert r["erros"] == []
    if campo != "peso_g":
        assert r["volume_cm3"] is None
    else:
        assert r["peso_g"] is None
        assert r["volume_cm3"] is not None
    assert r["original"][campo] is None


def test_dimensao_negativa_conta_como_ausente_sem_alterar_o_original() -> None:
    r = _rodar(altura_cm=-3)
    assert r["avisos"] == ["dimensao_ausente"]
    assert r["dimensoes_cm"]["a"] is None
    assert r["original"]["altura_cm"] == -3


@pytest.mark.parametrize("fator", [None, 0, 0.0, -1.0, float("nan")])
def test_cubagem_indefinida(fator: float | None) -> None:
    r = normalizar(_form(), fator_cubagem=fator, mapear=_mapear).como_dict()
    assert r["status"] == "com_avisos"
    assert r["avisos"] == ["cubagem_indefinida"]
    assert r["volume_cm3"] is None
    assert list(VALIDADOR.iter_errors(r)) == []


def test_os_dois_avisos_juntos() -> None:
    r = normalizar(_form(altura_cm=None), fator_cubagem=0, mapear=_mapear).como_dict()
    assert r["avisos"] == ["dimensao_ausente", "cubagem_indefinida"]


@pytest.mark.parametrize("campo", CAMPOS_OBRIGATORIOS)
def test_campo_ausente_levanta_erro_de_formulario(campo: str) -> None:
    f = _form()
    del f[campo]
    with pytest.raises(ErroFormulario) as e:
        normalizar(f, fator_cubagem=FATOR, mapear=_mapear)
    assert e.value.erros == [{"campo": campo, "motivo": "campo_ausente"}]


@pytest.mark.parametrize(
    ("campo", "valor"),
    [
        ("preco", "89,90"),
        ("preco", True),
        ("peso_g", "1200"),
        ("altura_cm", [10]),
        ("categoria", 7),
        ("categoria", "  "),
        ("uf_vendedor", None),
        ("uf_vendedor", 12),
        ("id_formulario", 1),
        ("rascunho_cadastro_id", 3),
    ],
)
def test_tipo_errado_levanta_erro_de_formulario_sem_vazar_o_valor(campo: str, valor: Any) -> None:
    with pytest.raises(ErroFormulario) as e:
        normalizar(_form(**{campo: valor}), fator_cubagem=FATOR, mapear=_mapear)
    assert e.value.erros == [{"campo": campo, "motivo": "tipo_invalido"}]
    assert str(valor) not in str(e.value) or str(valor) in campo


def test_original_nao_e_alterado() -> None:
    f = _form(preco=89.9, categoria="  Cama, mesa, banho ")
    antes = deepcopy(f)
    r = normalizar(f, fator_cubagem=FATOR, mapear=_mapear)
    assert f == antes
    assert dict(r.original) == antes


def test_idempotencia_devolve_o_mesmo_objeto_sem_reprocessar() -> None:
    chamadas: list[str | None] = []

    def mapear(c: str | None) -> str | None:
        chamadas.append(c)
        return _mapear(c)

    n = Normalizador(mapear)
    primeiro = n.executar(_form(), fator_cubagem=FATOR)
    segundo = n.executar(_form(), fator_cubagem=FATOR)
    assert segundo is primeiro
    assert len(chamadas) == 1


def test_idempotencia_ignora_corpo_diferente_com_o_mesmo_id() -> None:
    n = Normalizador(_mapear)
    primeiro = n.executar(_form(), fator_cubagem=FATOR)
    assert n.executar(_form(preco=0), fator_cubagem=FATOR) is primeiro


def test_ids_diferentes_nao_se_misturam() -> None:
    n = Normalizador(_mapear)
    a = n.executar(_form(id_formulario="a"), fator_cubagem=FATOR)
    b = n.executar(_form(id_formulario="b", preco=0), fator_cubagem=FATOR)
    assert a.status == "valido"
    assert b.status == "invalido"


def test_cache_limitado_e_reprocesso_igual() -> None:
    n = Normalizador(_mapear, max_entradas=2)
    primeiro = n.executar(_form(id_formulario="a"), fator_cubagem=FATOR)
    n.executar(_form(id_formulario="b"), fator_cubagem=FATOR)
    n.executar(_form(id_formulario="c"), fator_cubagem=FATOR)
    de_novo = n.executar(_form(id_formulario="a"), fator_cubagem=FATOR)
    assert de_novo is not primeiro
    assert de_novo.como_dict() == primeiro.como_dict()


def test_formulario_invalido_nao_entra_no_cache() -> None:
    n = Normalizador(_mapear)
    with pytest.raises(ErroFormulario):
        n.executar(_form(preco="x"), fator_cubagem=FATOR)
    assert n.executar(_form(), fator_cubagem=FATOR).status == "valido"


def test_max_entradas_invalido() -> None:
    with pytest.raises(ValueError, match="positivo"):
        Normalizador(_mapear, max_entradas=0)


def test_mapeamento_de_campos_do_dataset() -> None:
    assert CAMPOS_DATASET_PARA_CADASTRO == {
        "product_weight_g": "peso_g",
        "product_length_cm": "comprimento_cm",
        "product_height_cm": "altura_cm",
        "product_width_cm": "largura_cm",
    }
    assert NOMES_DATASET_COM_GRAFIA_ORIGINAL == (
        "product_name_lenght",
        "product_description_lenght",
    )


def test_produto_do_dataset_completo_entra_na_faixa_de_cubagem() -> None:
    d = normalizar_produto_dataset(
        {
            "product_weight_g": 500,
            "product_length_cm": 30,
            "product_height_cm": 10,
            "product_width_cm": 20,
        },
        FATOR,
    )
    assert (d.peso_g, d.altura_cm, d.largura_cm, d.comprimento_cm) == (500, 10, 20, 30)
    assert d.volume_cm3 == pytest.approx(1.0)
    assert d.avisos == ()
    assert d.na_faixa_cubagem


@pytest.mark.parametrize(
    "nulo", ["product_weight_g", "product_length_cm", "product_height_cm", "product_width_cm"]
)
def test_produto_do_dataset_com_nulo_tem_aviso_e_fica_fora_da_faixa(nulo: str) -> None:
    linha: dict[str, Any] = {
        "product_weight_g": 500,
        "product_length_cm": 30,
        "product_height_cm": 10,
        "product_width_cm": 20,
    }
    linha[nulo] = None
    d = normalizar_produto_dataset(linha, FATOR)
    assert "dimensao_ausente" in d.avisos
    assert not d.na_faixa_cubagem
    assert d.volume_cm3 is None or nulo == "product_weight_g"


def test_produto_do_dataset_sem_coluna_conta_como_ausente() -> None:
    assert not normalizar_produto_dataset({}, FATOR).na_faixa_cubagem


def test_fator_de_cubagem_vem_da_configuracao_efetiva_do_amigao() -> None:
    efetiva = resolver(carregar_conjunto(), "amigao")
    fator = efetiva.valores["parametros_amigao"]["fator_cubagem"]
    assert fator == 6000
    r = normalizar(_form(), fator_cubagem=fator, mapear=_mapear)
    assert r.volume_cm3 == pytest.approx(1.0)


def test_mensagem_de_erro_em_pt_br_sem_texto_livre() -> None:
    with pytest.raises(ErroFormulario) as e:
        normalizar(_form(categoria=123), fator_cubagem=FATOR, mapear=_mapear)
    assert str(e.value) == "Formulário de cadastro inválido nos campos: categoria."
