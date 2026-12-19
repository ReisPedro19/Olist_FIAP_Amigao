"""Independência do Preco_Alvo (tarefa 13.4; Req 20.3, 20.10).

O ``log_de_jornada`` entregue ao Amigão e o ``padrao_recorrente`` (que vai à Fila de Análise
Humana) nunca mudam o Preco_Alvo: ele só vem do SQL do S2. Sem rede e sem data atual.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from olist.nucleo.analise_humana import FilaAnaliseHumana, RepositorioAnaliseHumanaEmMemoria
from olist.nucleo.barramento import Barramento
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.api.apoio_amigao import formulario, montar_amigao

AGORA = datetime(2018, 8, 20, 12, 0, tzinfo=UTC)
SINAIS = Path(__file__).resolve().parents[2] / "contratos" / "sinais" / "sinal.json"


def _exemplo(tipo: str) -> dict[str, Any]:
    exemplos = json.loads(SINAIS.read_text(encoding="utf-8"))["examples"]
    return next(e for e in exemplos if e["tipo"] == tipo)


def _campos_do_preco(card: dict[str, Any]) -> dict[str, Any]:
    corpo = card["corpo"]
    return {k: corpo[k] for k in ("preco_alvo", "motivo_preco_alvo", "base_preco_alvo", "faixa")}


def test_sinais_recebidos_nao_alteram_o_preco_alvo_que_vem_so_do_sql_do_s2() -> None:
    m = montar_amigao()
    antes = m.servico.analisar(formulario(), correlacao="c-antes")
    consumidos: list[dict[str, Any]] = []
    log = LogEstruturado(RepositorioLogEmMemoria(), lambda: AGORA)
    fila = FilaAnaliseHumana(RepositorioAnaliseHumanaEmMemoria(), log, lambda: AGORA)
    barramento = Barramento(m.viva, log, fila)
    barramento.registrar_consumidor("amigao", consumidos.append)

    jornada = barramento.emitir(_exemplo("log_de_jornada"))
    recorrente = barramento.emitir(_exemplo("padrao_recorrente"))
    assert (jornada.status, recorrente.status) == ("entregue", "fila_analise_humana")
    assert len(consumidos) == 1

    depois = m.servico.analisar(formulario(), correlacao="c-depois")
    assert antes["corpo"]["preco_alvo"] == "89.90"
    assert _campos_do_preco(depois) == _campos_do_preco(antes)
    assert depois["acoes_permitidas"] == antes["acoes_permitidas"]
    assert depois["decisoes"] == antes["decisoes"]
