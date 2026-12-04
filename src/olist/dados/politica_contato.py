"""Registro de opt-out na tabela ``opt_out`` (Req 21.4, 23.1; R-08).

A leitura da política é pela visão ``v_politica_contato`` (somente leitura, via
``RepositorioLeitura``). A gravação fica aqui para o Serviço de Ações chamar: o seller registra
o pedido do cliente (``origem = 'cliente'``) e a regra do 23.1 registra ``tom_agressivo``.
Ausência de linha em ``v_politica_contato`` significa sem Opt_In (contato não autorizado). A
visão não aplica a validade: o consumidor compara ``opt_in_validade`` com a Data_Referencia
(nunca com o relógio do sistema) e só autoriza o contato com ``opt_in`` e validade em dia, sem
``opt_out`` e sem ``reclamacao_em_aberto``.
O horário vem de quem chama (relógio injetado). O registro no Log_Estruturado é do chamador.
"""

from __future__ import annotations

from datetime import datetime
from typing import Final, Literal

import duckdb

from olist.dados.pseudonimo import PADRAO

OrigemOptOut = Literal["cliente", "tom_agressivo"]
ORIGENS: Final = ("cliente", "tom_agressivo")


class ErroOptOut(ValueError):
    """Pedido de opt-out com campo inválido. A mensagem não traz o valor do pseudônimo."""


def registrar_opt_out(
    con: duckdb.DuckDBPyConnection,
    cliente_pseudo: str,
    ts: datetime,
    origem: OrigemOptOut,
    responsavel: str,
) -> None:
    """Grava um opt-out. Repetir o mesmo pedido não duplica a linha (idempotente)."""
    if not PADRAO.fullmatch(cliente_pseudo):
        raise ErroOptOut("cliente_pseudo fora do formato cp1_<32 hex>")
    if origem not in ORIGENS:
        raise ErroOptOut(f"origem inválida: {origem!r}")
    if not responsavel.strip():
        raise ErroOptOut("responsavel obrigatório")
    con.execute(
        "INSERT INTO opt_out "
        "SELECT ?, ?, ?, ? WHERE NOT EXISTS ("
        "SELECT 1 FROM opt_out WHERE cliente_pseudo = ? AND ts = ? AND origem = ? "
        "AND responsavel = ?)",
        [cliente_pseudo, ts, origem, responsavel] * 2,
    )
