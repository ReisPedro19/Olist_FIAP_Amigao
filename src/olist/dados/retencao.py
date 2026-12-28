"""Retenção, expurgo e anonimização por ``cliente_pseudo`` (tarefa 9.7; Req 47.3 a 47.5, 47.11).

Três operações, todas registradas no Log_Estruturado:

- ``executar_expurgo``: remove os registros vencidos por ``retencao_dias``. O prazo conta da
  Data_Referencia, nunca da data atual (Req 47.3): um registro vence quando
  ``data do registro < Data_Referencia - retencao_dias``. Prazo nulo (``<definir>``) não expurga
  e gera um aviso no log (LGPD 4.3). Registro sem data nunca vence.
- ``eliminar_titular``: anonimiza os registros de um ``cliente_pseudo`` em todas as tabelas
  recebidas, trocando-o por um valor aleatório descartável (Req 47.4). Repetir é seguro: a
  segunda chamada acha zero registros. O log nunca recebe o pseudônimo em claro.
- ``verificar_prazos``: trava de subida. Em ``piloto`` e ``expansao`` o processo não sobe com prazo
  nulo (LGPD 4.3, falha fechada).

Bloqueio de contato sem identificação (LGPD 4.4). Tanto o expurgo quanto a eliminação de
``opt_out`` gravam antes, em ``bloqueio_contato``, só o SHA-256 do pseudônimo anterior. A eliminação
grava o hash sempre que o Titular existe em alguma tabela (``caso_review``, ``grupo_reativacao``,
``reativacao_mensagem``, ``opt_out`` ou ``sinteticos_optin``), por ``TabelaBloqueio``. O expurgo
ignora pseudônimos ``anon_...``. A visão ``v_politica_contato`` consulta essa tabela, então o
cliente não volta à fila da Reativação.

Camadas (ADR-003): este módulo só importa ``observabilidade``. O log chega por duas portas,
``RegistroLog`` (anexar a operação) e ``ManutencaoLog`` (reescrever o próprio log, Req 47.5),
e cada tabela é uma ``TabelaRetencao`` que fala em tipos primitivos (ADR-006). A API recebe o
serviço pronto por injeção e não importa este módulo.

``grupo_reativacao`` (migração 007, tarefa 19.3) entra pela coluna ``data_referencia`` (DATE, a
Data_Referencia da primeira atribuição): o corte compara datas, então o dia do corte não vence.
A anonimização troca o pseudônimo por ``anon_<32 hex>``, que o CHECK da tabela aceita. O mesmo
descartável vale para todas as linhas do Titular, e a chave primária continua única porque cada
linha dele é de um período diferente (versão da regra, proporção e ``segredo_id``).
``reativacao_mensagem`` (migração 008, tarefa 20.3) segue a mesma regra pela ``data_referencia`` do
Card. A eliminação troca o pseudônimo por ``anon_<32 hex>`` e anula ``texto_aprovado``: o texto já
passou pelo S6 sem PII, mas foi escrito para aquele cliente. A chave primária é o ``card_id``.
Fora do escopo desta entrega, por não terem DDL ainda: ``feedback``, ``card_estado`` e
``acao_registrada`` (LGPD PEND-3). Eles entram como mais uma ``EspecTabela`` ou outra
``TabelaRetencao`` quando existirem. A eliminação do
Titular anula ``caso_review.order_id`` (achado 26): o ``order_id`` é público no dataset e leva ao
cliente. Ela também reescreve ``caso_review.id`` (``caso-<tipo>-<order_id>``) para
``caso-<tipo>-eliminado-<n>``, na mesma transação (PEND-4). Nas demais camadas ele mantém o
valor do dataset (decisão do usuário).

``caso_review.estado_desde`` (migração 009, #405) é a Data_Referencia da última mudança de estado e
não identifica o Titular: o expurgo remove a linha inteira (prazo contado de ``aberto_em``, como
antes) e a eliminação mantém a data. A linha anonimizada sai de ``v_politica_contato``.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Final, Protocol

import duckdb

from olist.dados.estado import ALIAS_ESTADO, TABELAS_META, tem_catalogo_estado, tem_tabela
from olist.dados.pseudonimo import PADRAO
from olist.observabilidade.log_estruturado import (
    ManutencaoLog,
    ManutencaoLogEmMemoria,
    RepositorioLogEmMemoria,
)

TABELA_LOG: Final = "log_estruturado"
PREFIXO_BLOQUEIO: Final = "olist.bloqueio.v1:"
PREFIXO_DESCARTAVEL: Final = "anon_"
AMBIENTES_SEM_PRAZO_NULO: Final = frozenset({"piloto", "expansao"})
AMBIENTES_COM_AVISO: Final = frozenset({"demo", "sandbox"})
# Tabelas com prazo no contrato (contratos/configuracao/comum.json, ``retencao_dias``).
TABELAS_COM_PRAZO: Final = (
    "log_estruturado",
    "caso_review",
    "grupo_reativacao",
    "reativacao_mensagem",
    "opt_out",
)

EVENTO_EXPURGO: Final = "retencao_expurgo"
EVENTO_AVISO_PRAZO_NULO: Final = "retencao_prazo_nulo"
EVENTO_ELIMINACAO: Final = "eliminacao_titular"
EVENTO_ELIMINACAO_FALHA: Final = "eliminacao_titular_falha"

_IDENTIFICADOR_SQL: Final = re.compile(r"^[a-z][a-z0-9_]*$")


class ErroRetencao(ValueError):
    """Entrada inválida na rotina de retenção. A mensagem nunca traz o pseudônimo."""


class ErroPrazoRetencaoAusente(ErroRetencao):
    """Ambiente ``piloto`` ou ``expansao`` com prazo de retenção nulo (falha fechada)."""


def hash_bloqueio(cliente_pseudo: str) -> str:
    """SHA-256 (hexadecimal) do pseudônimo, igual ao ``sha256(...)`` de ``v_politica_contato``."""
    return hashlib.sha256((PREFIXO_BLOQUEIO + cliente_pseudo).encode("utf-8")).hexdigest()


def descartavel_aleatorio() -> str:
    """Valor aleatório que não segue o formato ``cp1_``, para não passar por pseudônimo real."""
    return PREFIXO_DESCARTAVEL + secrets.token_hex(16)


class TabelaRetencao(Protocol):
    """Uma tabela (ou o log) sob retenção. Fala só em tipos primitivos (ADR-006)."""

    @property
    def nome(self) -> str: ...

    def expurgar_antes_de(self, corte: date) -> int:
        """Remove o que tem data anterior a ``corte``. Devolve quantos registros."""
        ...

    def anonimizar(self, cliente_pseudo: str, descartavel: str) -> int:
        """Troca ``cliente_pseudo`` por ``descartavel``. Devolve quantos registros mudaram."""
        ...


class RegistroLog(Protocol):
    """Porta de gravação no Log_Estruturado. ``LogEstruturado`` a satisfaz."""

    def registrar(
        self,
        *,
        correlacao: str,
        evento: str,
        acao: Any = None,
        resultado: Any = None,
        detalhes: Mapping[str, Any] | None = None,
    ) -> object: ...


@dataclass(frozen=True)
class EspecTabela:
    """Como a rotina enxerga uma tabela DuckDB. Os nomes vêm do código, nunca de requisição."""

    nome: str
    coluna_data: str
    coluna_pseudo: str
    preserva_bloqueio: bool = False
    colunas_a_anular: tuple[str, ...] = ()
    # Chave `caso-<tipo>-<order_id>`: na eliminacao vira `caso-<tipo>-eliminado-<n>` (ADR-007 7).
    reescreve_id_por_tipo: bool = False

    @property
    def qualificado(self) -> str:
        """Nome no Estado (``estado.<tabela>``): a Carga_CSV não cria estas tabelas (ADR-007)."""
        return f"{ALIAS_ESTADO}.{self.nome}"

    def __post_init__(self) -> None:
        for valor in (self.nome, self.coluna_data, self.coluna_pseudo, *self.colunas_a_anular):
            if not _IDENTIFICADOR_SQL.fullmatch(valor):
                raise ErroRetencao(f"identificador SQL inválido: {valor!r}")


ESPECIFICACOES: Final = (
    EspecTabela(
        "caso_review",
        coluna_data="aberto_em",
        coluna_pseudo="cliente_pseudo",
        colunas_a_anular=("order_id",),
        reescreve_id_por_tipo=True,
    ),
    EspecTabela("grupo_reativacao", coluna_data="data_referencia", coluna_pseudo="cliente_pseudo"),
    EspecTabela(
        "reativacao_mensagem",
        coluna_data="data_referencia",
        coluna_pseudo="cliente_pseudo",
        colunas_a_anular=("texto_aprovado",),
    ),
    EspecTabela(
        "opt_out", coluna_data="ts", coluna_pseudo="cliente_pseudo", preserva_bloqueio=True
    ),
)


class TabelaDuckDB:
    """Adaptador DuckDB de uma ``EspecTabela``. Cada operação roda em uma transação."""

    def __init__(self, con: duckdb.DuckDBPyConnection, espec: EspecTabela) -> None:
        self._con = con
        self._espec = espec

    @property
    def nome(self) -> str:
        return self._espec.nome

    def expurgar_antes_de(self, corte: date) -> int:
        e = self._espec
        vencidos = f"CAST({e.coluna_data} AS DATE) < ?"
        self._con.begin()
        try:
            if e.preserva_bloqueio:
                # um hash por pseudônimo real vencido, sem repetir bloqueio já gravado
                self._con.execute(
                    f"INSERT INTO {ALIAS_ESTADO}.bloqueio_contato "  # nosec B608
                    f"SELECT v.hash_pseudo, min(v.chave_id) FROM ("
                    f"SELECT sha256(? || {e.coluna_pseudo}) AS hash_pseudo, chave_id "
                    f"FROM {e.qualificado} "
                    f"WHERE {e.coluna_pseudo} IS NOT NULL AND {vencidos} "
                    f"AND NOT starts_with({e.coluna_pseudo}, ?)) AS v "
                    f"WHERE NOT EXISTS (SELECT 1 FROM {ALIAS_ESTADO}.bloqueio_contato AS b "
                    f"WHERE b.hash_pseudo = v.hash_pseudo) "
                    f"GROUP BY v.hash_pseudo",
                    [PREFIXO_BLOQUEIO, corte, PREFIXO_DESCARTAVEL],
                )
            linha = self._con.execute(
                f"SELECT count(*) FROM {e.qualificado} WHERE {vencidos}",  # nosec B608
                [corte],
            ).fetchone()
            self._con.execute(f"DELETE FROM {e.qualificado} WHERE {vencidos}", [corte])  # nosec B608
            self._con.commit()
        except Exception:
            self._con.rollback()
            raise
        return int(linha[0]) if linha else 0

    def anonimizar(self, cliente_pseudo: str, descartavel: str) -> int:
        e = self._espec
        self._con.begin()
        try:
            linha = self._con.execute(
                f"SELECT count(*) FROM {e.qualificado} WHERE {e.coluna_pseudo} = ?",  # nosec B608
                [cliente_pseudo],
            ).fetchone()
            achados = int(linha[0]) if linha else 0
            if achados and e.preserva_bloqueio:
                self._con.execute(
                    f"INSERT INTO {ALIAS_ESTADO}.bloqueio_contato "  # nosec B608
                    f"SELECT ?, min(chave_id) FROM {e.qualificado} WHERE {e.coluna_pseudo} = ? "
                    f"AND NOT EXISTS (SELECT 1 FROM {ALIAS_ESTADO}.bloqueio_contato "
                    "WHERE hash_pseudo = ?) HAVING count(*) > 0",
                    [hash_bloqueio(cliente_pseudo), cliente_pseudo, hash_bloqueio(cliente_pseudo)],
                )
            anulacoes = "".join(f", {c} = NULL" for c in e.colunas_a_anular)
            if e.reescreve_id_por_tipo:
                self._reescrever_ids(cliente_pseudo, descartavel, anulacoes)
            else:
                self._con.execute(
                    f"UPDATE {e.qualificado} SET {e.coluna_pseudo} = ?{anulacoes} "  # nosec B608
                    f"WHERE {e.coluna_pseudo} = ?",
                    [descartavel, cliente_pseudo],
                )
            self._con.commit()
        except Exception:
            self._con.rollback()
            raise
        return achados

    def _reescrever_ids(self, cliente_pseudo: str, descartavel: str, anulacoes: str) -> None:
        """Troca o ``id`` por ``caso-<tipo>-eliminado-<n>``, sem ``order_id`` e sem relogio.

        O ``n`` segue o maior ja usado no mesmo tipo, na ordem do ``id`` antigo. Roda na transacao
        aberta por ``anonimizar``. Nenhuma outra tabela do Estado guarda o ``id`` do caso hoje; as
        que vierem (``acao_registrada``, ``card_estado``, ``juridico_fila``) reescrevem a referencia
        na mesma transacao, quando entrarem como ``EspecTabela`` (LGPD PEND-3).
        """
        e = self._espec
        antigos = self._con.execute(
            f"SELECT id, tipo FROM {e.qualificado} WHERE {e.coluna_pseudo} = ? ORDER BY id",  # nosec B608
            [cliente_pseudo],
        ).fetchall()
        proximo: dict[str, int] = {}
        for id_antigo, tipo in antigos:
            if tipo not in proximo:
                prefixo = f"caso-{tipo}-eliminado-"
                linha = self._con.execute(
                    f"SELECT max(CAST(substr(id, ?) AS BIGINT)) FROM {e.qualificado} "  # nosec B608
                    f"WHERE starts_with(id, ?) AND regexp_full_match(substr(id, ?), '[0-9]+')",
                    [len(prefixo) + 1, prefixo, len(prefixo) + 1],
                ).fetchone()
                proximo[tipo] = 1 if linha is None or linha[0] is None else int(linha[0]) + 1
            novo = f"caso-{tipo}-eliminado-{proximo[tipo]}"
            proximo[tipo] += 1
            self._con.execute(
                f"UPDATE {e.qualificado} SET id = ?, {e.coluna_pseudo} = ?{anulacoes} WHERE id = ?",  # nosec B608
                [novo, descartavel, id_antigo],
            )


class TabelaBloqueio:
    """Grava o hash de bloqueio de um Titular existente, antes das demais tabelas (achado 27).

    Não é tabela sob retenção (``sob_retencao`` falso): o expurgo a ignora e a eliminação não a
    conta. O Titular existe se o pseudônimo aparece em alguma das fontes. O ``chave_id`` do
    bloqueio é o das linhas do Estado onde o Titular aparece; se ele só existe em
    ``sinteticos_optin``, é o ``chave_id`` atual da carga (``chave_atual``).
    """

    nome = "bloqueio_contato"
    sob_retencao = False

    def __init__(
        self,
        con: duckdb.DuckDBPyConnection,
        fontes_estado: Sequence[str],
        fontes_extras: Sequence[str] = (),
        chave_atual: str | None = None,
    ) -> None:
        for fonte in (*fontes_estado, *fontes_extras):
            if not _IDENTIFICADOR_SQL.fullmatch(fonte):
                raise ErroRetencao(f"identificador SQL inválido: {fonte!r}")
        self._con = con
        self._estado = tuple(f"{ALIAS_ESTADO}.{f}" for f in fontes_estado)
        self._extras = tuple(fontes_extras)
        self._chave_atual = chave_atual

    def expurgar_antes_de(self, corte: date) -> int:
        return 0

    def anonimizar(self, cliente_pseudo: str, descartavel: str) -> int:
        fontes = (*self._estado, *self._extras)
        existe = " OR ".join(f"EXISTS (SELECT 1 FROM {f} WHERE cliente_pseudo = ?)" for f in fontes)  # nosec B608
        if not existe:
            return 0
        chaves = [f"(SELECT min(chave_id) FROM {f} WHERE cliente_pseudo = ?)" for f in self._estado]  # nosec B608
        chave_sql = "coalesce(" + ", ".join([*chaves, "CAST(? AS VARCHAR)"]) + ")"
        hash_ = hash_bloqueio(cliente_pseudo)
        self._con.begin()
        try:
            self._con.execute(
                f"INSERT INTO {ALIAS_ESTADO}.bloqueio_contato "  # nosec B608
                f"SELECT ?, {chave_sql} "
                f"WHERE ({existe}) "
                f"AND NOT EXISTS (SELECT 1 FROM {ALIAS_ESTADO}.bloqueio_contato "
                "WHERE hash_pseudo = ?)",
                [
                    hash_,
                    *([cliente_pseudo] * len(self._estado)),
                    self._chave_atual,
                    *([cliente_pseudo] * len(fontes)),
                    hash_,
                ],
            )
            self._con.commit()
        except Exception:
            self._con.rollback()
            raise
        return 0


def chave_atual_da_carga(con: duckdb.DuckDBPyConnection) -> str | None:
    """``chave_id`` de ``carga_meta`` (ou ``pseudonimo_meta``), ou ``None`` se não houver."""
    for tabela in TABELAS_META:
        if tem_tabela(con, tabela):
            linha = con.execute(f"SELECT min(chave_id) FROM main.{tabela}").fetchone()  # nosec B608
            return None if linha is None or linha[0] is None else str(linha[0])
    return None


def tabelas_duckdb(con: duckdb.DuckDBPyConnection) -> list[TabelaRetencao]:
    """Adaptadores das tabelas de ``ESPECIFICACOES`` que existem no Estado, mais o bloqueio.

    O Estado precisa estar anexado como ``estado`` (ADR-007). Sem ele a lista é vazia.
    """
    if not tem_catalogo_estado(con):
        return []
    presentes = [e for e in ESPECIFICACOES if tem_tabela(con, e.nome, ALIAS_ESTADO)]
    tabelas: list[TabelaRetencao] = [TabelaDuckDB(con, e) for e in presentes]
    if tem_tabela(con, "bloqueio_contato", ALIAS_ESTADO):
        extras = ["sinteticos_optin"] if tem_tabela(con, "sinteticos_optin") else []
        tabelas.append(
            TabelaBloqueio(
                con, [e.nome for e in presentes], extras, chave_atual=chave_atual_da_carga(con)
            )
        )
    return tabelas


class TabelaLog:
    """O Log_Estruturado como tabela sob retenção, pela porta ``ManutencaoLog`` (Req 47.5)."""

    nome = TABELA_LOG

    def __init__(self, manutencao: ManutencaoLog) -> None:
        self._manutencao = manutencao

    @classmethod
    def em_memoria(cls, repositorio: RepositorioLogEmMemoria) -> TabelaLog:
        """O log em memória da demonstração. Só este módulo cita a ``ManutencaoLog``."""
        return cls(ManutencaoLogEmMemoria(repositorio))

    def expurgar_antes_de(self, corte: date) -> int:
        return self._manutencao.remover_antes_de(corte)

    def anonimizar(self, cliente_pseudo: str, descartavel: str) -> int:
        return self._manutencao.anonimizar_titular(cliente_pseudo, descartavel)


def verificar_prazos(ambiente: str, prazos: Mapping[str, int | None]) -> None:
    """Falha fechada: em ``piloto``, ``expansao`` ou ambiente desconhecido, prazo nulo reprova.

    Em ``demo`` e ``sandbox`` passa, e a rotina de expurgo avisa no log (LGPD 4.3).
    """
    if ambiente in AMBIENTES_COM_AVISO:
        return
    ausentes = [t for t in TABELAS_COM_PRAZO if prazos.get(t) is None]
    if ausentes:
        raise ErroPrazoRetencaoAusente(
            f"ambiente {ambiente!r} exige prazo de retencao_dias em: {', '.join(ausentes)}"
        )


@dataclass(frozen=True)
class ResultadoExpurgo:
    data_referencia: date
    removidos: Mapping[str, int]
    sem_prazo: tuple[str, ...]


def _sob_retencao(tabela: TabelaRetencao) -> bool:
    return bool(getattr(tabela, "sob_retencao", True))


def executar_expurgo(
    *,
    tabelas: Sequence[TabelaRetencao],
    prazos: Mapping[str, int | None],
    data_referencia: date,
    registro: RegistroLog,
    correlacao: str,
) -> ResultadoExpurgo:
    """Expurga os registros vencidos e registra no log tabela, quantidade e Data_Referencia.

    O log é expurgado como qualquer outra tabela. Os registros da própria rodada são gravados
    depois dos expurgos, então não entram na conta.
    """
    removidos: dict[str, int] = {}
    sem_prazo: list[str] = []
    for tabela in tabelas:
        if not _sob_retencao(tabela):
            continue
        dias = prazos.get(tabela.nome)
        if dias is None:
            sem_prazo.append(tabela.nome)
            continue
        if dias < 1:
            raise ErroRetencao(f"retencao_dias de {tabela.nome} deve ser maior que zero")
        corte = data_referencia - timedelta(days=dias)
        removidos[tabela.nome] = tabela.expurgar_antes_de(corte)
    for nome in sem_prazo:
        registro.registrar(
            correlacao=correlacao,
            evento=EVENTO_AVISO_PRAZO_NULO,
            detalhes={"tabela": nome, "data_referencia": data_referencia.isoformat()},
        )
    for nome, quantidade in removidos.items():
        registro.registrar(
            correlacao=correlacao,
            evento=EVENTO_EXPURGO,
            acao={"tipo": "expurgo"},
            resultado={"removidos": quantidade},
            detalhes={
                "tabela": nome,
                "removidos": quantidade,
                "retencao_dias": prazos[nome],
                "data_referencia": data_referencia.isoformat(),
            },
        )
    return ResultadoExpurgo(data_referencia, removidos, tuple(sem_prazo))


@dataclass(frozen=True)
class ResultadoEliminacao:
    """Contagens por tabela. Não repete o pseudônimo."""

    data_referencia: date
    anonimizados: Mapping[str, int]

    @property
    def total(self) -> int:
        return sum(self.anonimizados.values())


def eliminar_titular(
    *,
    cliente_pseudo: str,
    tabelas: Sequence[TabelaRetencao],
    data_referencia: date,
    registro: RegistroLog,
    correlacao: str,
    ator: str,
    gerar_descartavel: Callable[[], str] = descartavel_aleatorio,
) -> ResultadoEliminacao:
    """Anonimiza os registros do Titular em ``tabelas`` e registra a operação no log.

    O log registra quem pediu (``ator``), quando (Data_Referencia) e quantos registros mudaram
    por tabela, sem o pseudônimo. O log do Titular é anonimizado antes dessa gravação, e a
    tabela do log vai por último para não deixar rastro das demais. Se uma tabela falha, as
    anteriores já foram anonimizadas. Repetir o pedido termina o trabalho, porque o que sobrou
    ainda tem o pseudônimo.
    """
    if not PADRAO.fullmatch(cliente_pseudo):
        raise ErroRetencao("cliente_pseudo fora do formato cp1_<32 hex>")
    descartavel = gerar_descartavel()
    # O bloqueio vai primeiro, porque depois da troca do pseudônimo o Titular não é mais achado.
    ordenadas = sorted(tabelas, key=lambda t: (_sob_retencao(t), t.nome == TABELA_LOG))
    anonimizados: dict[str, int] = {}
    try:
        for tabela in ordenadas:
            achados = tabela.anonimizar(cliente_pseudo, descartavel)
            if _sob_retencao(tabela):
                anonimizados[tabela.nome] = achados
    except Exception as erro:
        registro.registrar(
            correlacao=correlacao,
            evento=EVENTO_ELIMINACAO_FALHA,
            acao={"tipo": "eliminacao_titular"},
            detalhes={
                "ator": ator,
                "data_referencia": data_referencia.isoformat(),
                "anonimizados_ate_a_falha": anonimizados,
                "erro": type(erro).__name__,
            },
        )
        raise
    resultado = ResultadoEliminacao(data_referencia, anonimizados)
    registro.registrar(
        correlacao=correlacao,
        evento=EVENTO_ELIMINACAO,
        acao={"tipo": "eliminacao_titular"},
        resultado={"total": resultado.total},
        detalhes={
            "ator": ator,
            "data_referencia": data_referencia.isoformat(),
            "anonimizados": anonimizados,
            "total": resultado.total,
        },
    )
    return resultado
