"""Cache em memória com TTL e relógio injetado (Req 5.7, 6.7, 26.6; ADR-003, regra 8).
Usado pelos Subagentes_SQL do Amigão: 24 h no S3 (frete) e 12 h no S4 (risco). O cache guarda
resultados agregados, nunca linhas de cliente: a chave é composta de categoria, UF, faixa e
Data_Referencia, e o valor é a estatística calculada. Nenhum dado pessoal entra aqui.
**Relógio.** ``relogio`` é um ``Callable[[], datetime]`` obrigatório, injetado por quem monta a
aplicação (ADR-003, regra 8). Este módulo nunca consulta a hora do sistema. Os testes passam um
relógio controlado e a expiração é verificada sem ``sleep``. O relógio não tem relação com a
Data_Referencia: ela faz parte da chave, e uma Data_Referencia nova nunca reaproveita um valor
calculado para outra.
**Expiração.** Uma entrada vale enquanto ``agora - gravada_em < ttl``. No instante exato do TTL
ela já expirou. Uma leitura depois do TTL recalcula e regrava.
**Tamanho.** No máximo ``max_entradas``. Ao entrar uma chave nova com o cache cheio, saem primeiro
as entradas expiradas e, se ainda não houver espaço, a mais antiga. Falha no cálculo não grava nada.
**Concorrência.** Um ``Lock`` protege o dicionário. O cálculo roda fora do lock, então duas
chamadas simultâneas da mesma chave podem calcular duas vezes (o resultado é o mesmo, pois o
cálculo é determinístico), mas nunca corrompem o cache.
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Callable, Hashable
from datetime import datetime, timedelta
from typing import TypeVar, cast

T = TypeVar("T")
Relogio = Callable[[], datetime]


class CacheTTL:
    """Cache chave → valor com validade fixa, limitado e determinístico dado o relógio."""

    def __init__(self, *, ttl: timedelta, relogio: Relogio, max_entradas: int = 1024) -> None:
        if ttl <= timedelta(0):
            raise ValueError("ttl deve ser positivo")
        if max_entradas < 1:
            raise ValueError("max_entradas deve ser maior que zero")
        self._ttl = ttl
        self._relogio = relogio
        self._max = max_entradas
        self._itens: OrderedDict[Hashable, tuple[datetime, object]] = OrderedDict()
        self._lock = threading.Lock()
        self.acertos = 0
        self.falhas = 0

    @property
    def ttl(self) -> timedelta:
        return self._ttl

    def __len__(self) -> int:
        with self._lock:
            return len(self._itens)

    def obter_ou_calcular(self, chave: Hashable, calcular: Callable[[], T]) -> T:
        """Devolve o valor guardado se ainda vale, ou roda ``calcular`` e guarda o resultado."""
        agora = self._relogio()
        with self._lock:
            item = self._itens.get(chave)
            if item is not None and agora - item[0] < self._ttl:
                self.acertos += 1
                return cast(T, item[1])
            self.falhas += 1
        valor = calcular()
        with self._lock:
            self._guardar(chave, valor, agora)
        return valor

    def invalidar(self, chave: Hashable | None = None) -> None:
        """Remove uma chave, ou tudo quando ``chave`` é ``None``."""
        with self._lock:
            if chave is None:
                self._itens.clear()
            else:
                self._itens.pop(chave, None)

    def _guardar(self, chave: Hashable, valor: object, agora: datetime) -> None:
        self._itens.pop(chave, None)
        if len(self._itens) >= self._max:
            vencidas = [k for k, (t, _) in self._itens.items() if agora - t >= self._ttl]
            for k in vencidas:
                del self._itens[k]
        while len(self._itens) >= self._max:
            self._itens.popitem(last=False)
        self._itens[chave] = (agora, valor)
