"""Apoio dos testes das ações do Mercado (tarefa 18.7): gravadores em memória e fonte de UF só
de leitura, com a mesma chave primária das tabelas ``interesse_mercado`` e ``rascunho_cadastro``."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from olist.agentes.mercado import acoes as ac
from olist.composicao.acoes import montar_efeitos_mercado, montar_efeitos_reversao_mercado
from olist.nucleo.acoes import EfeitoAcao, EfeitoReversao


class GravadorInteresseFalso:
    """Guarda o que o efeito grava. Repetir o ``id_`` mantém a primeira linha, como a tabela."""

    def __init__(self) -> None:
        self.linhas: dict[str, dict[str, Any]] = {}

    def registrar(self, **linha: Any) -> None:
        self.linhas.setdefault(linha["id_"], linha)

    def remover(self, *, id_: str, seller_id: str) -> None:
        """Como o ``DELETE`` da tabela: só apaga a linha do seller, e id ausente não é erro."""
        if self.linhas.get(id_, {}).get("seller_id") == seller_id:
            del self.linhas[id_]


class GravadorRascunhoFalso:
    def __init__(self) -> None:
        self.linhas: dict[str, dict[str, Any]] = {}

    def gravar(self, **linha: Any) -> None:
        self.linhas.setdefault(linha["id_"], linha)


class FonteSomenteLeitura:
    """``FonteLeitura`` só com ``ler``: não há como escrever em cadastro ou preço por ela."""

    def __init__(self, uf: str | None = "SP") -> None:
        self.uf = uf
        self.leituras: list[tuple[str, Sequence[str] | None, Mapping[str, object] | None]] = []

    def ler(
        self,
        visao: str,
        colunas: Sequence[str] | None = None,
        filtros: Mapping[str, object] | None = None,
    ) -> list[dict[str, Any]]:
        self.leituras.append((visao, colunas, filtros))
        if self.uf is None:
            return []
        return [{"seller_id": (filtros or {}).get("seller_id"), "seller_state": self.uf}]


class EfeitosDoMercadoEmMemoria:
    """Efeitos reais do Mercado sobre gravadores em memória, prontos para ``ServicoAcoes``."""

    def __init__(self, instante: datetime, uf: str | None = "SP") -> None:
        self.interesse = GravadorInteresseFalso()
        self.rascunhos = GravadorRascunhoFalso()
        self.fonte = FonteSomenteLeitura(uf)
        self.efeitos: Mapping[str, EfeitoAcao] = montar_efeitos_mercado(
            ac.criar_efeitos(
                gravador=self.interesse,
                gravador_rascunho=self.rascunhos,
                fonte=self.fonte,
                instante=lambda: instante,
            )
        )
        self.efeitos_reversao: Mapping[str, EfeitoReversao] = montar_efeitos_reversao_mercado(
            ac.criar_efeitos_reversao(removedor=self.interesse)
        )
