"""Apoio dos testes das ações da Reativação (tarefa 20.3): portas em memória com as mesmas regras
das tabelas ``reativacao_mensagem``, ``opt_out``, ``grupo_reativacao`` e da visão
``v_politica_contato``, e os Cards de partida.

``MensagensEmMemoria`` repete o armazém de ``dados.estado``: recusa cliente do Grupo_Controle,
recusa Card de outro seller ou cliente, guarda o primeiro ``texto_aprovado`` (anulado quando a
linha vai a ``rejeitada``) e a primeira ``aprovada_em`` e exige ``aprovada_em`` nos estados que
contam no limite mensal (CHECK da 008). ``ContaminacaoEmMemoria`` guarda os eventos
``grupo_controle_contaminado``.
``PoliticaEmMemoria`` lê o opt-out gravado pelo efeito, como a visão lê ``estado.opt_out``.
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from olist.agentes.reativacao import acoes as ac
from olist.composicao.acoes import (
    montar_config_validador_mensagem,
    montar_efeitos_reativacao,
)
from olist.composicao.reviews import montar_sinteticos
from olist.nucleo.acoes import EfeitoAcao
from tests.nucleo.apoio_acoes import REATIVACAO, exemplo, recalcular

#: Configuração real do S6 (termos de ``config/sinteticos.yaml`` e nomes de categoria).
CONFIG_S6 = montar_config_validador_mensagem(montar_sinteticos().termos)
DATA_DA_ACAO = date(2018, 8, 21)
SELLER = "seller_001"
ESTADOS_QUE_CONTAM = frozenset({"aprovada", "contato_confirmado"})


def pseudo(n: int) -> str:
    return f"cp1_{n:032x}"


def _primeiro(gravado: Any, novo: Any) -> Any:
    """``coalesce(gravado, novo)`` do armazém."""
    return gravado if gravado is not None else novo


class ErroTabelaFalsa(RuntimeError):
    """O que o armazém real levantaria (CHECK ou cliente do controle)."""


@dataclass
class MensagensEmMemoria:
    controle: set[str] = field(default_factory=set)
    linhas: dict[str, dict[str, Any]] = field(default_factory=dict)

    def registrar(self, **linha: Any) -> None:
        if linha["cliente_pseudo"] in self.controle:
            raise ErroTabelaFalsa("Grupo_Controle não tem mensagem")
        atual = self.linhas.get(linha["card_id"])
        if atual is not None:
            if (atual["seller_id"], atual["cliente_pseudo"]) != (
                linha["seller_id"],
                linha["cliente_pseudo"],
            ):
                raise ErroTabelaFalsa("Card de outro seller ou cliente")
            linha = {
                **atual,
                "estado": linha["estado"],
                # ``rejeitada`` anula o texto (minimização, X3 da revisão de segurança).
                "texto_aprovado": None
                if linha["estado"] == "rejeitada"
                else _primeiro(atual["texto_aprovado"], linha["texto_aprovado"]),
                "aprovada_em": _primeiro(atual["aprovada_em"], linha["aprovada_em"]),
            }
        if linha["estado"] in ESTADOS_QUE_CONTAM and linha["aprovada_em"] is None:
            raise ErroTabelaFalsa("CHECK: aprovada sem aprovada_em")
        self.linhas[linha["card_id"]] = dict(linha)

    def aprovadas_entre(
        self, clientes: Sequence[str], *, inicio: date, fim: date
    ) -> list[tuple[str, str, date | None]]:
        return [
            (r["cliente_pseudo"], r["estado"], r["aprovada_em"])
            for _, r in sorted(self.linhas.items())
            if r["cliente_pseudo"] in clientes
            and r["aprovada_em"] is not None
            and inicio <= r["aprovada_em"] <= fim
        ]


@dataclass
class OptOutEmMemoria:
    linhas: list[dict[str, Any]] = field(default_factory=list)

    def registrar(
        self, *, cliente_pseudo: str, ts: datetime, origem: str, responsavel: str
    ) -> None:
        linha = {
            "cliente_pseudo": cliente_pseudo,
            "ts": ts,
            "origem": origem,
            "responsavel": responsavel,
        }
        if linha not in self.linhas:  # INSERT OR IGNORE pela chave primária
            self.linhas.append(linha)

    @property
    def clientes(self) -> set[str]:
        return {str(r["cliente_pseudo"]) for r in self.linhas}


@dataclass
class GrupoEmMemoria:
    controle: set[str] = field(default_factory=set)

    def tem_controle(self, cliente_pseudo: str) -> bool:
        return cliente_pseudo in self.controle


@dataclass
class PoliticaEmMemoria:
    """``v_politica_contato``: uma linha por cliente conhecido. O opt-out gravado vence."""

    opt_out: OptOutEmMemoria
    linhas: dict[str, dict[str, Any]] = field(default_factory=dict)
    leituras: list[str] = field(default_factory=list)

    def ler(
        self,
        visao: str,
        colunas: Sequence[str] | None = None,
        filtros: Mapping[str, object] | None = None,
    ) -> list[dict[str, Any]]:
        assert visao == ac.VISAO_POLITICA
        alvo = str((filtros or {}).get("cliente_pseudo"))
        self.leituras.append(alvo)
        linha = self.linhas.get(alvo)
        if linha is None and alvo not in self.opt_out.clientes:
            return []
        base = dict(linha or {"opt_in": False, "opt_in_validade": None})
        base.setdefault("reclamacao_em_aberto", False)
        base["opt_out"] = bool(base.get("opt_out")) or alvo in self.opt_out.clientes
        if base["opt_out"]:
            base["opt_in"] = False
        return [{"cliente_pseudo": alvo, **base}]

    def liberar(self, cliente: str, validade: date = date(2019, 1, 1)) -> None:
        self.linhas[cliente] = {"opt_in": True, "opt_in_validade": validade}


@dataclass
class ReviewsEmMemoria:
    entradas: list[dict[str, str]] = field(default_factory=list)

    def reativacao_confirmada(self, **entrada: str) -> None:
        self.entradas.append(dict(entrada))


@dataclass
class ContaminacaoEmMemoria:
    entradas: list[dict[str, Any]] = field(default_factory=list)

    def grupo_controle_contaminado(self, **entrada: Any) -> None:
        self.entradas.append(dict(entrada))


class EfeitosDaReativacaoEmMemoria:
    """Efeitos reais da Reativação sobre portas em memória, prontos para ``ServicoAcoes``."""

    def __init__(
        self,
        instante: datetime,
        *,
        liberados: Iterable[str] = (),
        controle: Iterable[str] = (),
        data_referencia: Callable[[], date] = lambda: DATA_DA_ACAO,
    ) -> None:
        self.grupo = GrupoEmMemoria(set(controle))
        self.mensagens = MensagensEmMemoria(controle=self.grupo.controle)
        self.opt_out = OptOutEmMemoria()
        self.politica = PoliticaEmMemoria(self.opt_out)
        for cliente in liberados:
            self.politica.liberar(cliente)
        self.reviews = ReviewsEmMemoria()
        self.contaminacao = ContaminacaoEmMemoria()
        self.dependencias = ac.DependenciasDasAcoes(
            mensagens=self.mensagens,
            opt_out=self.opt_out,
            grupo=self.grupo,
            fonte=self.politica,
            reviews=self.reviews,
            contaminacao=self.contaminacao,
            config_validador=CONFIG_S6,
            instante=lambda: instante,
            data_referencia=data_referencia,
            validade_reclamacao_dias=lambda: 30,
        )
        self.efeitos: Mapping[str, EfeitoAcao] = montar_efeitos_reativacao(
            ac.criar_efeitos(self.dependencias)
        )


def card_da_reativacao(
    card_id: str,
    cliente: str,
    *,
    estado: str = "sugerida",
    piso: float = 10,
    versao_card: int = 3,
) -> dict[str, Any]:
    """Card ``reativacao_mensagem`` do exemplo do Esquema_Card 1.1, com o cliente, o estado e a
    Alçada pedidos. Com ``piso`` 10 o texto do exemplo passa no S6 (D-A2). Com ``piso`` 5 ele
    reprova (``cupom_divergente``), como o exemplo publicado."""
    card = exemplo(REATIVACAO)
    card["card_id"] = card_id
    card["versao_card"] = versao_card
    corpo = card["corpo"]
    corpo["cliente_pseudo"] = cliente
    corpo["mensagem_id"] = "msg-" + card_id
    corpo["status"] = estado
    corpo["oferta"]["cupom"].update({"valor_pct": 10, "piso": piso})
    return recalcular(copy.deepcopy(card))
