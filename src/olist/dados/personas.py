"""Personas_Seller da demonstração lidas da carga (FUM-2; Req 37.3, 37.11; ADR-004).

O seletor do cabeçalho e o ``X-Demo-Usuario`` só aceitam sellers que existem na carga, com a UF
da carga. A lista sai de ``v_mercado_seller`` (tabela na Vitrine, visão na Base_Carga):

- Com ``ids`` (``OLIST_SELLERS_DEMO``), os sellers pedidos, na ordem pedida. Um id fora da carga
  ou com UF fora das 27 recusa a subida (``PersonasInvalidas``): erro de configuração, não de dado.
- Sem ``ids``, os ``limite`` sellers com mais pedidos em ``v_mercado_demanda`` e, em empate, por
  ``seller_id`` crescente. A ordem não depende de relógio nem de ordem de leitura.
- Sem ``v_mercado_seller`` (carga vazia ou base de teste mínima), nenhuma persona.

Só ``seller_id`` e ``seller_state`` saem daqui: o Dataset_Olist não tem nome de seller, e nenhuma
coluna de cliente é lida.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Final

LIMITE_PADRAO: Final = 5
# As 27 UFs de ``esquema_card/comum.json``.
UFS: Final = frozenset(
    {
        *("AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA"),
        *("PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO"),
    }
)


class PersonasInvalidas(ValueError):
    """``OLIST_SELLERS_DEMO`` cita seller fora da carga ou sem UF válida."""


def _existe(con: Any, nome: str) -> bool:
    linha = con.execute(
        "SELECT 1 FROM information_schema.tables WHERE table_name = ? LIMIT 1", [nome]
    ).fetchone()
    return linha is not None


def ler_ids_demo(valor: str | None) -> tuple[str, ...] | None:
    """``OLIST_SELLERS_DEMO`` (ids separados por vírgula) em tupla sem repetição, ou ``None``."""
    if valor is None or not valor.strip():
        return None
    vistos: dict[str, None] = {}
    for parte in valor.split(","):
        if parte.strip():
            vistos.setdefault(parte.strip(), None)
    return tuple(vistos) or None


def personas_da_carga(
    con: Any, ids: Sequence[str] | None = None, *, limite: int = LIMITE_PADRAO
) -> list[tuple[str, str]]:
    """``(seller_id, uf)`` das Personas_Seller. ``con`` é um cursor da conexão do processo."""
    if limite < 1:
        raise ValueError("limite deve ser positivo")
    if not _existe(con, "v_mercado_seller"):
        if ids:
            raise PersonasInvalidas("OLIST_SELLERS_DEMO definido, mas a carga não tem sellers")
        return []
    if ids:
        return _pedidas(con, ids)
    if _existe(con, "v_mercado_demanda"):
        sql = (
            "SELECT s.seller_id, s.seller_state FROM v_mercado_seller AS s "
            "LEFT JOIN (SELECT seller_id, count(DISTINCT order_id) AS n FROM v_mercado_demanda "
            "GROUP BY seller_id) AS d ON d.seller_id = s.seller_id "
            "WHERE s.seller_state IN (SELECT unnest(?)) "
            "ORDER BY coalesce(d.n, 0) DESC, s.seller_id LIMIT ?"
        )
    else:
        sql = (
            "SELECT seller_id, seller_state FROM v_mercado_seller "
            "WHERE seller_state IN (SELECT unnest(?)) ORDER BY seller_id LIMIT ?"
        )
    linhas = con.execute(sql, [sorted(UFS), limite]).fetchall()
    return [(str(s), str(uf)) for s, uf in linhas]


def _pedidas(con: Any, ids: Sequence[str]) -> list[tuple[str, str]]:
    linhas = con.execute(
        "SELECT seller_id, seller_state FROM v_mercado_seller "
        "WHERE seller_id IN (SELECT unnest(?))",
        [list(ids)],
    ).fetchall()
    uf_de = {str(s): uf for s, uf in linhas}
    invalidos = [i for i in ids if uf_de.get(i) not in UFS]
    if invalidos:
        raise PersonasInvalidas(
            f"OLIST_SELLERS_DEMO cita {len(invalidos)} seller(s) fora da carga ou sem UF válida: "
            + ", ".join(invalidos[:5])
        )
    return [(i, str(uf_de[i])) for i in ids]


__all__ = ["LIMITE_PADRAO", "PersonasInvalidas", "ler_ids_demo", "personas_da_carga"]
