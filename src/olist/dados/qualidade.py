"""Qualidade dos dados da Carga_CSV (Req 27.6, 27.8, 6.9).

Quatro verificações, todas puras e sem relógio:

- integridade referencial (Req 27.6): conta as linhas órfãs de cada relação entre
  orders, customers, order_items, products, sellers, order_payments e order_reviews;
- pedidos inconsistentes (Req 27.8): ``order_delivered_customer_date`` anterior a
  ``order_purchase_timestamp``. O pedido é marcado e fica fora dos cálculos de prazo;
- duplicidades de chave por arquivo (Req 27.7): linhas cuja chave já apareceu antes no mesmo
  arquivo. A linha duplicada continua na tabela; só é contada no Relatorio_Qualidade;
- datas nulas (Req 6.9): pedido sem ``order_delivered_customer_date`` ou sem
  ``order_estimated_delivery_date`` fica fora do cálculo de ``prob_atraso`` e é contabilizado.

``VerificadorQualidade`` consome os blocos que ``ler_blocos`` produz, em qualquer ordem de
tabelas, e guarda só chaves (não as linhas). Os órfãos são resolvidos em ``resultado()``,
quando todos os pais já foram vistos. Este módulo não importa ``carga_csv``; a ligação com o
``RelatorioQualidade`` é feita por ``carga_csv.carregar``.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Final

from olist.dados.tipos import COLUNAS_TIPADAS, Valor

Linha = tuple[Valor, ...]

#: quantos valores órfãos distintos o relatório guarda como exemplo por relação.
MAX_EXEMPLOS: Final = 5


@dataclass(frozen=True)
class Relacao:
    """Chave estrangeira ``filha.coluna_filha`` -> ``pai.coluna_pai``."""

    filha: str
    coluna_filha: str
    pai: str
    coluna_pai: str

    @property
    def nome(self) -> str:
        return f"{self.filha}.{self.coluna_filha} -> {self.pai}.{self.coluna_pai}"


#: relações verificadas (Req 27.6). O geolocation não tem chave e fica de fora.
RELACOES: Final[tuple[Relacao, ...]] = (
    Relacao("orders", "customer_id", "customers", "customer_id"),
    Relacao("order_items", "order_id", "orders", "order_id"),
    Relacao("order_items", "product_id", "products", "product_id"),
    Relacao("order_items", "seller_id", "sellers", "seller_id"),
    Relacao("order_payments", "order_id", "orders", "order_id"),
    Relacao("order_reviews", "order_id", "orders", "order_id"),
)


#: tabela -> colunas da chave (Req 27.7). O geolocation não tem chave: o arquivo repete o
#: mesmo CEP de propósito (um ponto por coordenada), então não há duplicidade a medir.
#: Em order_reviews a chave é (review_id, order_id), porque o review_id se repete entre pedidos.
CHAVES: Final[Mapping[str, tuple[str, ...]]] = {
    "customers": ("customer_id",),
    "geolocation": (),
    "order_items": ("order_id", "order_item_id"),
    "order_payments": ("order_id", "payment_sequential"),
    "order_reviews": ("review_id", "order_id"),
    "orders": ("order_id",),
    "products": ("product_id",),
    "sellers": ("seller_id",),
}


def pedido_inconsistente(compra: datetime | None, entrega: datetime | None) -> bool:
    """Entrega anterior à compra (Req 27.8). Com data nula, não há como afirmar: False."""
    return compra is not None and entrega is not None and entrega < compra


def excluido_do_risco(entrega: datetime | None, estimada: datetime | None) -> bool:
    """Pedido sem entrega ou sem estimativa fica fora de ``prob_atraso`` (Req 6.9)."""
    return entrega is None or estimada is None


@dataclass(frozen=True)
class Orfaos:
    """Linhas órfãs de uma relação: o valor da chave estrangeira não existe no pai."""

    relacao: Relacao
    linhas: int  # linhas da tabela filha cujo valor não existe no pai
    valores_distintos: int
    exemplos: tuple[str, ...]  # até ``MAX_EXEMPLOS`` valores, em ordem alfabética


@dataclass(frozen=True)
class ResultadoQualidade:
    """Saída das verificações de integridade, inconsistência e datas nulas."""

    orfaos: tuple[Orfaos, ...]
    pedidos_inconsistentes: tuple[str, ...]  # order_id em ordem alfabética (Req 27.8)
    pedidos_sem_entrega: int  # order_delivered_customer_date nula (Req 6.9)
    pedidos_sem_estimativa: int  # order_estimated_delivery_date nula (Req 6.9)
    pedidos_excluidos_do_risco: int  # um ou outro, sem contar duas vezes (Req 6.9)
    #: tabela -> linhas com chave repetida (Req 27.7). ``None`` quando a tabela não tem chave.
    duplicidades: Mapping[str, int | None] = field(default_factory=dict)

    @property
    def total_orfaos(self) -> int:
        return sum(o.linhas for o in self.orfaos)


def _indice(tabela: str, coluna: str) -> int:
    return [nome for nome, _ in COLUNAS_TIPADAS[tabela]].index(coluna)


@dataclass
class VerificadorQualidade:
    """Acumula chaves bloco a bloco e produz o ``ResultadoQualidade``."""

    _pais: dict[tuple[str, str], set[str]] = field(default_factory=dict, init=False)
    _filhas: dict[Relacao, Counter[str]] = field(default_factory=dict, init=False)
    _inconsistentes: list[str] = field(default_factory=list, init=False)
    _sem_entrega: int = field(default=0, init=False)
    _sem_estimativa: int = field(default=0, init=False)
    _excluidos: int = field(default=0, init=False)
    _chaves_vistas: dict[str, set[tuple[Valor, ...]]] = field(default_factory=dict, init=False)
    _duplicadas: dict[str, int] = field(default_factory=dict, init=False)

    def __post_init__(self) -> None:
        for r in RELACOES:
            self._pais.setdefault((r.pai, r.coluna_pai), set())
            self._filhas[r] = Counter()

    def observar(self, tabela: str, bloco: Sequence[Linha]) -> None:
        """Registra um bloco da ``tabela``. Tabelas sem papel nas verificações são ignoradas."""
        for chave, valores in self._pais.items():
            if chave[0] == tabela:
                i = _indice(tabela, chave[1])
                valores.update(str(linha[i]) for linha in bloco if linha[i] is not None)
        for r, contagem in self._filhas.items():
            if r.filha == tabela:
                i = _indice(tabela, r.coluna_filha)
                contagem.update(str(linha[i]) for linha in bloco if linha[i] is not None)
        if CHAVES.get(tabela):
            self._observar_chaves(tabela, bloco)
        if tabela == "orders":
            self._observar_pedidos(bloco)

    def _observar_chaves(self, tabela: str, bloco: Sequence[Linha]) -> None:
        indices = [_indice(tabela, c) for c in CHAVES[tabela]]
        vistas = self._chaves_vistas.setdefault(tabela, set())
        duplicadas = self._duplicadas.get(tabela, 0)
        for linha in bloco:
            chave = tuple(linha[i] for i in indices)
            if None in chave:  # chave incompleta não conta como repetição
                continue
            if chave in vistas:
                duplicadas += 1
            else:
                vistas.add(chave)
        self._duplicadas[tabela] = duplicadas

    def _observar_pedidos(self, bloco: Sequence[Linha]) -> None:
        i_id = _indice("orders", "order_id")
        i_compra = _indice("orders", "order_purchase_timestamp")
        i_entrega = _indice("orders", "order_delivered_customer_date")
        i_estimada = _indice("orders", "order_estimated_delivery_date")
        for linha in bloco:
            compra, entrega, estimada = linha[i_compra], linha[i_entrega], linha[i_estimada]
            assert compra is None or isinstance(compra, datetime)
            assert entrega is None or isinstance(entrega, datetime)
            assert estimada is None or isinstance(estimada, datetime)
            if pedido_inconsistente(compra, entrega):
                self._inconsistentes.append(str(linha[i_id]))
            self._sem_entrega += entrega is None
            self._sem_estimativa += estimada is None
            self._excluidos += excluido_do_risco(entrega, estimada)

    def resultado(self) -> ResultadoQualidade:
        """Resolve os órfãos com os pais vistos até agora. Pode ser chamado mais de uma vez."""
        orfaos: list[Orfaos] = []
        for r, contagem in self._filhas.items():
            pais = self._pais[(r.pai, r.coluna_pai)]
            ausentes = sorted(v for v in contagem if v not in pais)
            orfaos.append(
                Orfaos(
                    relacao=r,
                    linhas=sum(contagem[v] for v in ausentes),
                    valores_distintos=len(ausentes),
                    exemplos=tuple(ausentes[:MAX_EXEMPLOS]),
                )
            )
        return ResultadoQualidade(
            orfaos=tuple(orfaos),
            pedidos_inconsistentes=tuple(sorted(self._inconsistentes)),
            pedidos_sem_entrega=self._sem_entrega,
            pedidos_sem_estimativa=self._sem_estimativa,
            pedidos_excluidos_do_risco=self._excluidos,
            duplicidades={
                t: (self._duplicadas.get(t, 0) if chave else None) for t, chave in CHAVES.items()
            },
        )


def formatar_qualidade(resultado: ResultadoQualidade) -> list[str]:
    """Linhas em pt-BR para o texto do Relatorio_Qualidade."""
    linhas = ["Duplicidades de chave (linhas com chave repetida):"]
    for tabela, n in resultado.duplicidades.items():
        linhas.append(f"  {tabela}: {'sem chave' if n is None else n}")
    linhas.append("Integridade referencial (linhas órfãs):")
    for o in resultado.orfaos:
        exemplo = f" (ex.: {', '.join(o.exemplos[:3])})" if o.exemplos else ""
        linhas.append(f"  {o.relacao.nome}: {o.linhas}{exemplo}")
    linhas.append(
        f"Pedidos inconsistentes (entrega antes da compra): {len(resultado.pedidos_inconsistentes)}"
    )
    linhas.append(
        "Pedidos fora do cálculo de risco por data nula: "
        f"{resultado.pedidos_excluidos_do_risco} "
        f"(sem entrega: {resultado.pedidos_sem_entrega}; "
        f"sem estimativa: {resultado.pedidos_sem_estimativa})"
    )
    return linhas
