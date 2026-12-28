"""Apoio dos testes de ``GET /v1/indicadores`` e ``GET /v1/inicio`` (tarefa 21.3).

Os Cards vêm de ``Prototipo/dados/exemplo.json`` (Esquema_Card 1.1, sem PII: aliases por ordinal),
com Data_Referencia 2018-10-17. As linhas de indicador são fixas e cobrem número, texto,
``sem_base`` e ``amostra_baixa``. Nada lê a data atual.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Iterable, Mapping
from datetime import date
from pathlib import Path
from typing import Any, Final

from olist.api.rotas.indicadores import ServicoIndicadores
from olist.dados.indicadores import LinhaIndicador
from olist.nucleo.acoes import RepositorioCardsEmMemoria

RAIZ: Final = Path(__file__).resolve().parents[2]
EXEMPLO: Final = RAIZ / "Prototipo" / "dados" / "exemplo.json"
REF: Final = date(2018, 10, 17)
SELLER: Final = "seller_001"
OUTRO_SELLER: Final = "seller_002"
SELLERS: Final = frozenset({SELLER, OUTRO_SELLER})
TODOS: Final = ("amigao", "reviews_alertas", "mercado", "reativacao")


def cards_de_exemplo() -> list[dict[str, Any]]:
    """Cópia dos Cards do exemplo do protótipo, na ordem do arquivo."""
    dados = json.loads(EXEMPLO.read_text(encoding="utf-8"))
    return copy.deepcopy(list(dados["cards"]))


MES: Final = REF.replace(day=1)


def linhas_de_exemplo(mes: date = MES) -> list[LinhaIndicador]:
    periodo = f"{mes.year:04d}-{mes.month:02d}"
    return [
        LinhaIndicador(periodo, "recompra", None, "taxa", 96096, 0.0312, None, 0.0312, 0.12, REF),
        LinhaIndicador(
            periodo,
            "nota_media_atrasados",
            None,
            "nota",
            7661,
            2.5665,
            None,
            2.5665,
            "a definir",
            REF,
        ),
        LinhaIndicador(
            periodo,
            "avaliacoes_baixas_sem_tratamento",
            "reviews_alertas",
            "taxa",
            0,
            None,
            "sem_base",
            0.14,
            "a definir",
            REF,
        ),
        LinhaIndicador(
            periodo,
            "recompra_coorte_30",
            "reativacao",
            "taxa",
            4,
            None,
            "amostra_baixa",
            "a calcular",
            "a definir",
            REF,
        ),
    ]


def servico_de_contrato(
    *,
    cards: Iterable[Mapping[str, Any]] | None = None,
    habilitados: Mapping[str, bool] | None = None,
    assinante: bool = True,
    data_referencia: date | None = REF,
) -> ServicoIndicadores:
    """``ServicoIndicadores`` com os Cards do exemplo e as linhas fixas."""
    repositorio = RepositorioCardsEmMemoria(cards_de_exemplo() if cards is None else list(cards))
    estado = dict.fromkeys(TODOS, True) if habilitados is None else dict(habilitados)
    return ServicoIndicadores(
        data_referencia=lambda: data_referencia,
        indicadores=lambda _dia, mes: linhas_de_exemplo(mes),
        repositorio_cards=repositorio,
        seller_existe=lambda seller_id: seller_id in SELLERS,
        assinante=lambda _seller, _dia: assinante,
        habilitados=lambda: estado,
    )
