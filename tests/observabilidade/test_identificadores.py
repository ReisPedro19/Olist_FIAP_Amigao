"""Identificadores da Plataforma inteiros no log, isentos por chave e formato (Req 22.8, 22.14;
pendências P5 e P6 da tarefa 23.6).

O ``seller_id`` do Olist tem 32 hexadecimais (formato de chave de API para a omissão) e o
``card_id``/``id_acao`` gerados por ``uuid4`` podem ter dígitos seguidos (formato de CPF ou
telefone para a rota do log). Os testes de propriedade cobrem os formatos inteiros, e os exemplos
cobrem o que continua omitido.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

from hypothesis import given, settings
from hypothesis import strategies as st

from olist.api.rotas.log import serializar
from olist.observabilidade.identificadores import IDS_DA_PLATAFORMA, eh_id_da_plataforma
from olist.observabilidade.log_estruturado import (
    VALOR_OMITIDO,
    LogEstruturado,
    RepositorioLogEmMemoria,
    omitir_segredos,
)

HEX = "0123456789abcdef"
seller_ids = st.text(alphabet=HEX, min_size=32, max_size=32)
card_ids = st.one_of(
    st.text(alphabet=HEX, min_size=16, max_size=16).map(lambda h: f"card-amigao-{h}"),
    st.text(alphabet=HEX, min_size=16, max_size=16).map(lambda h: f"card-reativacao-{h}"),
    st.text(alphabet=HEX, min_size=16, max_size=16).map(lambda h: f"card-mercado-op_{h}"),
    st.tuples(st.sampled_from(["atraso", "iminente", "avaliacao", "mensagem"]), seller_ids).map(
        lambda t: f"card-caso-{t[0]}-{t[1]}"
    ),
)
ids_acao = st.uuids(version=4).map(str)


def _log() -> LogEstruturado:
    return LogEstruturado(
        RepositorioLogEmMemoria(), relogio=lambda: datetime(2018, 8, 20, 15, tzinfo=UTC)
    )


# Feature: olist-ai-agents-marketplace, Req 22.8 e 22.14: identificador da Plataforma no formato
# dela sai inteiro do Log_Estruturado e da rota GET /v1/log.
@settings(max_examples=200)
@given(seller=seller_ids, card_id=card_ids, id_acao=ids_acao)
def test_ids_da_plataforma_saem_inteiros_do_log_e_da_rota(
    seller: str, card_id: str, id_acao: str
) -> None:
    entrada = _log().registrar(
        correlacao="c-1",
        evento="acao_registrada",
        decisao_humana={"usuario_id": f"seller:{seller}", "papel": "seller"},
        acao={"tipo": "aprovar", "id_acao": id_acao, "card_id": card_id},
        detalhes={"seller_id": seller},
        formatos_isentos=IDS_DA_PLATAFORMA,
    )
    assert entrada.detalhes["seller_id"] == seller
    for mascarar in (True, False):
        saida = serializar(entrada, mascarar_pseudonimo=mascarar)
        assert json.loads(saida["decisao_humana"])["usuario_id"] == f"seller:{seller}"
        acao = json.loads(saida["acao"])
        assert (acao["card_id"], acao["id_acao"]) == (card_id, id_acao)


@settings(max_examples=200)
@given(seller=seller_ids)
def test_o_mesmo_valor_sob_outra_chave_continua_omitido(seller: str) -> None:
    saida = omitir_segredos(
        {"seller_id": seller, "texto": f"id {seller}", "card_id": seller},
        formatos_isentos=IDS_DA_PLATAFORMA,
    )
    assert saida["seller_id"] == seller
    assert seller not in saida["texto"]
    assert saida["card_id"] == VALOR_OMITIDO  # 32 hex não é card_id


def test_valor_fora_do_formato_sob_chave_de_id_passa_pelas_limpezas() -> None:
    cpf = "123.456.789-09"
    entrada = _log().registrar(
        correlacao="c-1",
        evento="acao_registrada",
        acao={"card_id": f"card-amigao-{cpf}", "id_acao": f"x {cpf}"},
        formatos_isentos=IDS_DA_PLATAFORMA,
    )
    texto = serializar(entrada, mascarar_pseudonimo=True)["acao"] or ""
    assert cpf not in texto and "<mascarado>" in texto


def test_sem_formatos_isentos_o_log_omite_como_antes() -> None:
    seller = "ab" * 16
    entrada = _log().registrar(
        correlacao="c-1", evento="x", detalhes={"seller_id": seller}, acao={"seller_id": seller}
    )
    assert entrada.detalhes["seller_id"] == VALOR_OMITIDO
    assert entrada.acao == {"seller_id": VALOR_OMITIDO}


def test_chave_de_segredo_vence_a_isencao() -> None:
    assert omitir_segredos({"token": "ab" * 16}, formatos_isentos=IDS_DA_PLATAFORMA) == {
        "token": VALOR_OMITIDO
    }
    assert not eh_id_da_plataforma("usuario_id", "admin-demo")
    assert not eh_id_da_plataforma("seller_id", 42)
