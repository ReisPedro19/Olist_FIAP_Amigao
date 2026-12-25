"""``RepositorioCardsEmMemoria.salvar_se_versao`` (tarefa 18.8, revisão do #378, M1).

A gravação condicionada à ``versao_card`` lida não sobrescreve um Card que outra escrita mudou no
meio (F4)."""

from __future__ import annotations

import threading
from typing import Any

from olist.nucleo.acoes import RepositorioCardsEmMemoria


def _card(versao: int, estado: str = "nova") -> dict[str, Any]:
    return {"card_id": "card-1", "versao_card": versao, "estado": estado}


def test_sem_card_guardado_so_grava_com_versao_lida_nula() -> None:
    cards = RepositorioCardsEmMemoria()
    assert cards.salvar_se_versao(_card(1), 1) is False
    assert cards.obter("card-1") is None
    assert cards.salvar_se_versao(_card(1), None) is True
    assert cards.obter("card-1") == _card(1)


def test_grava_so_se_a_versao_guardada_ainda_e_a_lida() -> None:
    cards = RepositorioCardsEmMemoria([_card(1)])
    cards.salvar(_card(2, "ignorada"))  # outra escrita chegou primeiro
    assert cards.salvar_se_versao(_card(2), 1) is False
    assert cards.obter("card-1") == _card(2, "ignorada")
    assert cards.salvar_se_versao(_card(3, "ignorada"), 2) is True
    assert cards.obter("card-1") == _card(3, "ignorada")


def test_duas_gravacoes_concorrentes_com_a_mesma_versao_lida_so_uma_vence() -> None:
    cards = RepositorioCardsEmMemoria([_card(1)])
    barreira = threading.Barrier(8)
    resultados: list[bool] = []

    def gravar(n: int) -> None:
        barreira.wait()
        resultados.append(cards.salvar_se_versao(_card(2, f"e{n}"), 1))

    threads = [threading.Thread(target=gravar, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(resultados) == [False] * 7 + [True]
