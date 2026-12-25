"""Reversão de ``ignorar`` do Mercado sobre o estado DuckDB real (tarefa 18.15).
Requisitos: 46.15 e 17.6. Decisão: a reversão **apaga** a linha ``<card_id>|ignorar`` de
``interesse_mercado``, só do seller dono, e o histórico fica no Log_Estruturado. Sem migração nova.
Os exemplos pela API estão em ``tests/exemplos/test_reversao_acoes.py`` e a Property 56 em
``tests/propriedades/test_acoes.py``.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from olist.agentes.mercado import acoes as ac
from olist.composicao.acoes import montar_efeitos_mercado, montar_efeitos_reversao_mercado
from olist.dados.estado import ArmazemInteresseMercado, ArmazemRascunhoCadastro, conectar
from tests.api.ambiente_acoes import AmbienteDeAcoes, PassoDeAcao, PassoDeReversao
from tests.nucleo.apoio_acoes import MERCADO, SELLER, exemplo
from tests.nucleo.apoio_mercado import FonteSomenteLeitura

INSTANTE = datetime(2018, 8, 20, 12, 0, tzinfo=UTC)
ID_IGNORAR = "3f1c2d54-8a7e-4b0e-9d6a-1c2b3a4d5e00"
ID_REVERSAO = "3f1c2d54-8a7e-4b0e-9d6a-1c2b3a4d5e01"


@pytest.fixture
def armazem(tmp_path: Path) -> Iterator[ArmazemInteresseMercado]:
    arquivo = tmp_path / "estado" / "olist_estado.duckdb"
    arquivo.parent.mkdir()
    con = conectar(None, arquivo, "demo")
    try:
        yield ArmazemInteresseMercado(con)
    finally:
        con.close()


def _linha(id_: str, seller_id: str = SELLER, acao: str = "ignorar") -> dict[str, Any]:
    return {
        "id_": id_,
        "seller_id": seller_id,
        "categoria": "cama_mesa_banho",
        "uf": "SP",
        "acao": acao,
        "data_referencia": date(2018, 8, 20),
        "ts": INSTANTE,
    }


def test_remover_apaga_so_a_linha_do_seller_e_repetir_nao_e_erro(
    armazem: ArmazemInteresseMercado,
) -> None:
    armazem.registrar(**_linha("c1|ignorar"))
    armazem.registrar(**_linha("c1|registrar_interesse", acao="registrar_interesse"))
    armazem.remover(id_="c1|ignorar", seller_id="outro_seller")  # outro seller: nada muda
    assert len(armazem.listar(SELLER)) == 2
    armazem.remover(id_="c1|ignorar", seller_id=SELLER)
    armazem.remover(id_="c1|ignorar", seller_id=SELLER)  # repetir não muda nada
    assert [x["id"] for x in armazem.listar(SELLER)] == ["c1|registrar_interesse"]
    armazem.registrar(**_linha("c1|ignorar"))  # ignorar de novo grava a linha outra vez
    assert len(armazem.listar(SELLER)) == 2


def test_a_reversao_pelo_servico_apaga_a_linha_no_duckdb(armazem: ArmazemInteresseMercado) -> None:
    """Quem lê ``interesse_mercado`` não vê o interesse que o seller desfez."""
    efeitos = ac.criar_efeitos(
        gravador=armazem,
        gravador_rascunho=ArmazemRascunhoCadastro(armazem._con),
        fonte=FonteSomenteLeitura("SP"),
        instante=lambda: INSTANTE,
    )
    ambiente = AmbienteDeAcoes(
        [exemplo(MERCADO)],
        instante=INSTANTE,
        efeitos=dict(montar_efeitos_mercado(efeitos)),
        efeitos_reversao=dict(
            montar_efeitos_reversao_mercado(ac.criar_efeitos_reversao(removedor=armazem))
        ),
    )
    versao = ambiente.card(MERCADO)["versao_card"]
    assert ambiente.agir(PassoDeAcao("ignorar", MERCADO, ID_IGNORAR, versao, {})).status == 200
    assert [x["id"] for x in armazem.listar(SELLER)] == [f"{MERCADO}|ignorar"]
    resposta = ambiente.reverter(PassoDeReversao(ID_REVERSAO, ID_IGNORAR, versao + 1))
    assert resposta.status == 200, resposta.corpo
    assert armazem.listar(SELLER) == []
    assert ambiente.card(MERCADO)["estado"] == "nova"


def test_a_reversao_ligada_na_aplicacao_apaga_a_linha_numa_transacao(
    armazem: ArmazemInteresseMercado,
) -> None:
    """Req 46.15 e 17.6: a reversão que ``app_do_ambiente`` liga
    (``montar_efeitos_reversao_mercado_da_app``) apaga o interesse ignorado na conexão do processo,
    como o ``ignorar`` da aplicação o gravou."""
    from olist.agentes.mercado.acoes import ACOES_REVERSIVEIS_DO_MERCADO
    from olist.composicao.mercado_app import montar_efeitos_reversao_mercado_da_app

    con = armazem._con
    efeitos = ac.criar_efeitos(
        gravador=armazem,
        gravador_rascunho=ArmazemRascunhoCadastro(con),
        fonte=FonteSomenteLeitura("SP"),
        instante=lambda: INSTANTE,
    )
    reversoes = montar_efeitos_reversao_mercado_da_app(con=con)
    assert tuple(reversoes) == ACOES_REVERSIVEIS_DO_MERCADO == ("ignorar",)
    ambiente = AmbienteDeAcoes(
        [exemplo(MERCADO)],
        instante=INSTANTE,
        efeitos=dict(montar_efeitos_mercado(efeitos)),
        efeitos_reversao=dict(reversoes),
    )
    versao = ambiente.card(MERCADO)["versao_card"]
    assert ambiente.agir(PassoDeAcao("ignorar", MERCADO, ID_IGNORAR, versao, {})).status == 200
    assert [x["id"] for x in armazem.listar(SELLER)] == [f"{MERCADO}|ignorar"]
    resposta = ambiente.reverter(PassoDeReversao(ID_REVERSAO, ID_IGNORAR, versao + 1))
    assert resposta.status == 200, resposta.corpo
    assert armazem.listar(SELLER) == []
