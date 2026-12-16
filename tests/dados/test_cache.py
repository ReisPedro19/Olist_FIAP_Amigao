"""Testes de exemplo do CacheTTL (tarefa 12.3; Req 5.7, 26.6). A Property 11 é do qa-testes (12.6).
O relógio é injetado: nenhuma espera real.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from olist.dados.cache import CacheTTL
from tests.relogio import RelogioInjetado

TTL = timedelta(hours=24)


def _cache(max_entradas: int = 1024) -> tuple[CacheTTL, RelogioInjetado]:
    relogio = RelogioInjetado()
    return CacheTTL(ttl=TTL, relogio=relogio.agora, max_entradas=max_entradas), relogio


class Contador:
    def __init__(self) -> None:
        self.chamadas = 0

    def __call__(self) -> int:
        self.chamadas += 1
        return self.chamadas


def test_miss_calcula_e_hit_devolve_o_valor_guardado() -> None:
    cache, _ = _cache()
    calcular = Contador()
    assert cache.obter_ou_calcular("k", calcular) == 1
    assert cache.obter_ou_calcular("k", calcular) == 1
    assert calcular.chamadas == 1
    assert (cache.acertos, cache.falhas) == (1, 1)


@pytest.mark.parametrize(
    ("depois", "vale"),
    [
        (timedelta(0), True),
        (timedelta(hours=23, minutes=59), True),
        (TTL - timedelta(microseconds=1), True),
        (TTL, False),  # no instante do TTL já expirou
        (timedelta(hours=24, minutes=1), False),
        (timedelta(days=30), False),
    ],
)
def test_expiracao_com_relogio_injetado(depois: timedelta, vale: bool) -> None:
    cache, relogio = _cache()
    calcular = Contador()
    cache.obter_ou_calcular("k", calcular)
    relogio.avancar(seconds=depois.total_seconds())
    cache.obter_ou_calcular("k", calcular)
    assert calcular.chamadas == (1 if vale else 2)


def test_recalculo_reinicia_o_prazo() -> None:
    cache, relogio = _cache()
    calcular = Contador()
    cache.obter_ou_calcular("k", calcular)
    relogio.avancar(hours=25)
    assert cache.obter_ou_calcular("k", calcular) == 2
    relogio.avancar(hours=23)
    assert cache.obter_ou_calcular("k", calcular) == 2
    assert calcular.chamadas == 2


def test_cada_chave_tem_o_proprio_prazo() -> None:
    cache, relogio = _cache()
    cache.obter_ou_calcular("a", lambda: "a1")
    relogio.avancar(hours=20)
    cache.obter_ou_calcular("b", lambda: "b1")
    relogio.avancar(hours=5)  # a tem 25 h, b tem 5 h
    assert cache.obter_ou_calcular("a", lambda: "a2") == "a2"
    assert cache.obter_ou_calcular("b", lambda: "b2") == "b1"


def test_chaves_compostas_nao_se_misturam() -> None:
    cache, _ = _cache()
    assert cache.obter_ou_calcular(("cat", "SP", 1), lambda: 1) == 1
    assert cache.obter_ou_calcular(("cat", "SP", 2), lambda: 2) == 2
    assert cache.obter_ou_calcular(("cat", "RJ", 1), lambda: 3) == 3
    assert cache.obter_ou_calcular(("cat", "SP", 1), lambda: 99) == 1


def test_falha_no_calculo_nao_grava_nada() -> None:
    cache, _ = _cache()

    def falha() -> int:
        raise RuntimeError("banco indisponível")

    with pytest.raises(RuntimeError):
        cache.obter_ou_calcular("k", falha)
    assert len(cache) == 0
    assert cache.obter_ou_calcular("k", lambda: 7) == 7


def test_valor_nulo_tambem_e_guardado() -> None:
    cache, _ = _cache()
    calcular = Contador()
    cache.obter_ou_calcular("k", lambda: calcular() and None)
    cache.obter_ou_calcular("k", lambda: calcular() and None)
    assert calcular.chamadas == 1


def test_tamanho_limitado_remove_a_entrada_mais_antiga() -> None:
    cache, _ = _cache(max_entradas=3)
    for i in range(5):
        cache.obter_ou_calcular(i, lambda i=i: i)  # type: ignore[misc]
    assert len(cache) == 3
    calcular = Contador()
    cache.obter_ou_calcular(4, calcular)  # a mais nova segue lá
    assert calcular.chamadas == 0
    cache.obter_ou_calcular(0, calcular)  # a mais antiga saiu
    assert calcular.chamadas == 1


def test_cache_cheio_prefere_descartar_entradas_vencidas() -> None:
    cache, relogio = _cache(max_entradas=2)
    cache.obter_ou_calcular("velha", lambda: 1)
    relogio.avancar(hours=10)
    cache.obter_ou_calcular("meio", lambda: 2)
    relogio.avancar(hours=15)  # velha: 25 h (vencida), meio: 15 h
    cache.obter_ou_calcular("nova", lambda: 3)
    calcular = Contador()
    cache.obter_ou_calcular("meio", calcular)
    assert calcular.chamadas == 0  # só a vencida saiu
    assert len(cache) == 2


def test_invalidar_uma_chave_ou_tudo() -> None:
    cache, _ = _cache()
    cache.obter_ou_calcular("a", lambda: 1)
    cache.obter_ou_calcular("b", lambda: 2)
    cache.invalidar("a")
    assert len(cache) == 1
    cache.invalidar("inexistente")
    cache.invalidar()
    assert len(cache) == 0


def test_o_cache_so_usa_o_relogio_injetado() -> None:
    chamadas: list[datetime] = []

    def relogio() -> datetime:
        chamadas.append(datetime(2018, 8, 29))
        return chamadas[-1]

    cache = CacheTTL(ttl=TTL, relogio=relogio)
    cache.obter_ou_calcular("k", lambda: 1)
    assert chamadas


@pytest.mark.parametrize("ttl", [timedelta(0), timedelta(seconds=-1)])
def test_ttl_invalido(ttl: timedelta) -> None:
    with pytest.raises(ValueError, match="ttl"):
        CacheTTL(ttl=ttl, relogio=RelogioInjetado().agora)


def test_max_entradas_invalido() -> None:
    with pytest.raises(ValueError, match="max_entradas"):
        CacheTTL(ttl=TTL, relogio=RelogioInjetado().agora, max_entradas=0)
