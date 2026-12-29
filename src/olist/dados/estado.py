"""Estado da Plataforma: arquivo, migrações e armazéns por tabela (ADR-006, ADR-007; tarefa 3.12).

O Estado é o único dado que não se regenera. Vive em ``estado/olist_estado.duckdb``, fora de
``data/``, e entra na conexão do processo por ``ATTACH ... (READ_WRITE)`` com o alias ``estado``.
A Carga_CSV nunca o cria nem o altera (achados M3 e M5). Reiniciar a demonstração é apagar a
pasta ``estado/``.

- **Migrações.** ``migracoes/NNN_nome.sql``, aplicadas em ordem por ``migrar`` e registradas em
  ``estado_migracao(versao, nome)``, sem timestamp (``dados`` não lê relógio, ADR-003). Rodar
  de novo não muda nada. O DDL das tabelas de estado só existe nesses arquivos.
- **Armazéns.** Um por tabela, falando só em tipos primitivos (ADR-006). Quem é dono do tipo de
  negócio faz a conversão (``nucleo.configuracao.RepositorioVersoesSql``). Todo SQL é
  parametrizado e toda escrita em mais de uma linha roda numa transação.
- **Ambientes.** ``preparar_estado`` aplica a regra do ADR-007 (D3): em ``demo`` e ``sandbox`` o
  arquivo nasce na primeira subida, com aviso. Em ``piloto``, ``expansao`` ou ambiente
  desconhecido ele precisa existir e a decisão D9 precisa estar registrada em
  ``docs/governanca/lgpd.md`` (falha fechada). O arquivo nasce só pelo comando explícito
  ``python -m olist.dados.estado --criar``.
- **Chave.** Toda gravação de pseudônimo leva o ``chave_id`` da carga (``carga_meta``). Com
  ``chave_id`` diferente nas linhas do Estado, ``verificar_chave`` recusa (a publicação da 3.13
  a chama) e ``v_politica_contato`` bloqueia o contato de todos.

Segredo nenhum passa por aqui: o módulo só vê o ``chave_id`` (12 hexadecimais), nunca a chave.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Final, NamedTuple

import duckdb

from olist.dados.visoes import SQL_POLITICA_COM_ESTADO, SQL_POLITICA_SEM_ESTADO, ler_sql
from olist.observabilidade.variaveis_ambiente import ler_variavel

ALIAS_ESTADO: Final = "estado"
#: Alias da carga anexada quando não há arquivo de Estado, e o catálogo padrão da instância.
ALIAS_CARGA: Final = "carga"
ALIAS_MEMORIA: Final = "memory"
NOME_ARQUIVO: Final = "olist_estado.duckdb"
VARIAVEL_PASTA: Final = "OLIST_ESTADO_DIR"
PASTA_PADRAO: Final = "estado"
PASTA_MIGRACOES: Final = Path(__file__).resolve().parent / "migracoes"
AMBIENTES_COM_CRIACAO: Final = frozenset({"demo", "sandbox"})
#: Marcador da decisão D9 em ``docs/governanca/lgpd.md`` (ADR-007, D5, gatilho 1). Uma linha
#: ``Registro D9: <referência>`` escrita pelo ``seguranca-lgpd`` depois da decisão com a Olist.
REGISTRO_D9: Final = re.compile(r"^\s*(?:[-*]\s*)?\**Registro D9\**\s*:\s*\S", re.MULTILINE)
_MIGRACAO: Final = re.compile(r"^(\d{3})_([a-z0-9_]+)\.sql$")


class ErroEstado(RuntimeError):
    """O Estado não pode ser usado. As mensagens nunca trazem pseudônimo nem chave."""


class ErroEstadoAusente(ErroEstado):
    """O arquivo do Estado não existe e o ambiente não permite criá-lo."""


class ErroChaveDivergente(ErroEstado):
    """O Estado tem pseudônimos gravados com outra ``PSEUDONIMO_CHAVE``."""


class ErroRegistroD9(ErroEstado):
    """``piloto`` ou ``expansao`` sem o registro da decisão D9."""


class LinhaConfigVersao(NamedTuple):
    """Linha de ``config_versao`` em primitivos (ADR-006). ``ts`` com fuso vira UTC ao gravar."""

    agente_id: str
    versao: int
    ts: datetime
    responsavel: str
    conteudo_json: str
    hash: str
    origem_rollback: int | None


class LinhaCasoReview(NamedTuple):
    """Linha de ``caso_review`` em primitivos. ``order_id`` guarda o valor do dataset (D5).

    ``estado_desde`` (migração 009, #405) é a Data_Referencia da última mudança de ``estado``.
    Nulo só nas linhas anteriores à migração (ou de quem não informa a data): sem data, o bloqueio
    de contato do caso não vence (falha fechada).
    """

    id: str
    order_id: str | None
    cliente_pseudo: str
    chave_id: str
    estado: str
    severidade: str
    status: str
    aberto_em: datetime
    primeira_resposta_em: datetime | None
    modo: str
    tipo: str
    rascunho_versao: int | None
    estado_desde: date | None = None


#: Estados de ``caso_review`` (CHECK da migração 001), na ordem do ciclo de vida do caso.
ESTADOS_CASO: Final = ("aberto", "em_tratamento", "escalado", "resolvido")


# ------------------------------------------------------------------------- arquivo e migrações
def pasta_do_ambiente(raiz: Path, ambiente_env: Mapping[str, str] | None = None) -> Path:
    """Pasta do Estado: ``OLIST_ESTADO_DIR`` (padrão ``estado``), relativa à ``raiz``."""
    valor = ler_variavel(VARIAVEL_PASTA, ambiente=ambiente_env, padrao="")
    pasta = Path(valor or PASTA_PADRAO)
    return pasta if pasta.is_absolute() else raiz / pasta


def arquivo_do_estado(pasta: Path) -> Path:
    return pasta / NOME_ARQUIVO


def _literal(caminho: Path) -> str:
    return "'" + str(caminho).replace("'", "''") + "'"


def _identificador(nome: str) -> str:
    return '"' + nome.replace('"', '""') + '"'


def _espelhar_carga(con: duckdb.DuckDBPyConnection) -> None:
    """Cria no catálogo em memória uma visão por tabela ou visão da carga e uma macro por macro.

    Sem arquivo de Estado, a conexão é em memória e a carga entra anexada como ``carga``. O
    ``USE carga`` vale só para ``con``: um ``con.cursor()`` novo volta ao catálogo em memória
    (o ``search_path`` do DuckDB não aceita ``SET GLOBAL``) e não acharia ``v_mercado_assinatura``
    nem as outras visões. Com o espelho, todo cursor resolve os mesmos nomes sem qualificar
    (correção do defeito achado na 18.11). A carga é somente leitura, então o conjunto de objetos
    não muda enquanto a conexão vive, e escrever por uma visão do espelho continua recusado.
    """
    q = _identificador
    objetos = con.execute(
        "SELECT schema_name, table_name FROM duckdb_tables() "
        "WHERE database_name = ? AND NOT internal "
        "UNION ALL SELECT schema_name, view_name FROM duckdb_views() "
        "WHERE database_name = ? AND NOT internal ORDER BY ALL",
        [ALIAS_CARGA, ALIAS_CARGA],
    ).fetchall()
    macros = con.execute(
        "SELECT DISTINCT schema_name, function_name, function_type, parameters "
        "FROM duckdb_functions() WHERE database_name = ? AND NOT internal "
        "AND function_type IN ('macro', 'table_macro') ORDER BY ALL",
        [ALIAS_CARGA],
    ).fetchall()
    for esquema in sorted({str(e) for e, _ in objetos} | {str(m[0]) for m in macros}):
        con.execute(f"CREATE SCHEMA IF NOT EXISTS {ALIAS_MEMORIA}.{q(esquema)}")
    for esquema, nome in objetos:
        alvo = f"{q(esquema)}.{q(nome)}"
        con.execute(
            f"CREATE VIEW {ALIAS_MEMORIA}.{alvo} AS SELECT * FROM {ALIAS_CARGA}.{alvo}"  # nosec B608
        )
    for esquema, nome, tipo, parametros in macros:
        alvo = f"{q(esquema)}.{q(nome)}"
        argumentos = ", ".join(q(str(p)) for p in parametros)
        chamada = f"{ALIAS_CARGA}.{alvo}({argumentos})"
        # Nomes vêm do catálogo do DuckDB e passam por _identificador (aspas escapadas).
        corpo = (
            f"TABLE SELECT * FROM {chamada}"  # nosec B608
            if tipo == "table_macro"
            else chamada
        )
        con.execute(f"CREATE MACRO {ALIAS_MEMORIA}.{alvo}({argumentos}) AS {corpo}")  # nosec B608


def anexar_estado(con: duckdb.DuckDBPyConnection, arquivo: Path | None, *, criar: bool) -> bool:
    """``ATTACH`` do Estado como ``estado``. ``arquivo=None`` anexa um Estado em memória.

    Devolve ``True`` se o arquivo foi criado agora. Sem ``criar`` e sem o arquivo, levanta
    ``ErroEstadoAusente`` (o ``ATTACH`` do DuckDB criaria um arquivo vazio em silêncio).
    O caminho vem da configuração do servidor, nunca de requisição.
    """
    if tem_catalogo_estado(con):
        return False
    if arquivo is None:
        con.execute(f"ATTACH ':memory:' AS {ALIAS_ESTADO}")
        return True
    existia = arquivo.exists()
    if not existia:
        if not criar:
            raise ErroEstadoAusente("o arquivo do Estado não existe")
        arquivo.parent.mkdir(parents=True, exist_ok=True)
    con.execute(f"ATTACH {_literal(arquivo)} AS {ALIAS_ESTADO} (READ_WRITE)")
    return not existia


def tem_catalogo_estado(con: duckdb.DuckDBPyConnection) -> bool:
    linha = con.execute(
        "SELECT count(*) FROM duckdb_databases() WHERE database_name = ?", [ALIAS_ESTADO]
    ).fetchone()
    return bool(linha and linha[0])


def tem_tabela(con: duckdb.DuckDBPyConnection, tabela: str, catalogo: str | None = None) -> bool:
    """``True`` se ``tabela`` existe no ``catalogo`` (padrão: o catálogo principal)."""
    linha = con.execute(
        "SELECT count(*) FROM information_schema.tables "
        "WHERE table_catalog = coalesce(?, current_database()) AND table_schema = 'main' "
        "AND table_name = ?",
        [catalogo, tabela],
    ).fetchone()
    return bool(linha and linha[0])


def migracoes_disponiveis(pasta: Path = PASTA_MIGRACOES) -> list[tuple[int, str, Path]]:
    """``(versao, nome, arquivo)`` em ordem. Versão repetida ou nome fora do padrão é erro."""
    achadas: list[tuple[int, str, Path]] = []
    for arquivo in sorted(pasta.glob("*.sql")):
        m = _MIGRACAO.fullmatch(arquivo.name)
        if m is None:
            raise ErroEstado(f"nome de migração fora do padrão NNN_nome.sql: {arquivo.name}")
        achadas.append((int(m.group(1)), m.group(2), arquivo))
    versoes = [v for v, _, _ in achadas]
    if len(set(versoes)) != len(versoes):
        raise ErroEstado("duas migrações com a mesma versão")
    return achadas


def migracoes_aplicadas(con: duckdb.DuckDBPyConnection) -> list[tuple[int, str]]:
    if not tem_tabela(con, "estado_migracao", ALIAS_ESTADO):
        return []
    linhas = con.execute(
        f"SELECT versao, nome FROM {ALIAS_ESTADO}.estado_migracao ORDER BY versao"  # nosec B608
    ).fetchall()
    return [(int(v), str(n)) for v, n in linhas]


def migrar(con: duckdb.DuckDBPyConnection, pasta: Path = PASTA_MIGRACOES) -> list[int]:
    """Aplica as migrações pendentes no catálogo ``estado``. Devolve as versões aplicadas agora.

    Cada migração e o seu registro em ``estado_migracao`` rodam na mesma transação. Idempotente.
    Roda num cursor próprio com ``USE estado``, para não mudar o catálogo padrão de ``con``.
    """
    if not tem_catalogo_estado(con):
        raise ErroEstado("o Estado não está anexado à conexão")
    aplicadas = {v for v, _ in migracoes_aplicadas(con)}
    novas: list[int] = []
    cursor = con.cursor()
    try:
        cursor.execute(f"USE {ALIAS_ESTADO}")
        for versao, nome, arquivo in migracoes_disponiveis(pasta):
            if versao in aplicadas:
                continue
            cursor.begin()
            try:
                cursor.execute(arquivo.read_text(encoding="utf-8"))
                cursor.execute("INSERT INTO estado_migracao VALUES (?, ?)", [versao, nome])
                cursor.commit()
            except Exception:
                cursor.rollback()
                raise
            novas.append(versao)
    finally:
        cursor.close()
    return novas


def conferir_migracoes(con: duckdb.DuckDBPyConnection) -> None:
    """Falha se o Estado não tem exatamente as migrações do código (``piloto``, ``expansao``)."""
    esperadas = [(v, n) for v, n, _ in migracoes_disponiveis()]
    if migracoes_aplicadas(con) != esperadas:
        raise ErroEstado("as migrações do Estado não conferem com as do código")


def registro_d9_existe(lgpd_md: Path | None) -> bool:
    if lgpd_md is None or not lgpd_md.is_file():
        return False
    return REGISTRO_D9.search(lgpd_md.read_text(encoding="utf-8")) is not None


def preparar_estado(
    con: duckdb.DuckDBPyConnection,
    arquivo: Path | None,
    ambiente: str,
    *,
    lgpd_md: Path | None = None,
    avisar: Callable[[str], None] = lambda _msg: None,
) -> None:
    """Anexa o Estado e o migra, conforme o ambiente (ADR-007, seção 2 e D3).

    ``demo`` e ``sandbox`` criam o arquivo se faltar e chamam ``avisar``. Os demais ambientes
    exigem o arquivo existente e o registro D9 em ``lgpd_md``, e conferem as migrações.
    ``arquivo=None`` usa um Estado em memória (testes), só em ``demo`` e ``sandbox``.
    """
    if ambiente in AMBIENTES_COM_CRIACAO:
        criado = anexar_estado(con, arquivo, criar=True)
        if criado and arquivo is not None:
            avisar("Estado criado do zero: nenhum opt-out anterior existe nesta instalação.")
        migrar(con)
        return
    if arquivo is None:
        raise ErroEstadoAusente("o Estado em memória só vale em demo e sandbox")
    if not registro_d9_existe(lgpd_md):
        raise ErroRegistroD9(
            f"ambiente {ambiente!r} exige o registro da decisão D9 em docs/governanca/lgpd.md"
        )
    anexar_estado(con, arquivo, criar=False)
    migrar(con)
    conferir_migracoes(con)


def conectar(
    banco: Path | None,
    arquivo: Path | None,
    ambiente: str,
    *,
    lgpd_md: Path | None = None,
    avisar: Callable[[str], None] = lambda _msg: None,
) -> duckdb.DuckDBPyConnection:
    """Abre a instância única do processo: ``banco`` somente leitura (ou memória) + Estado.

    Um processo não abre o mesmo arquivo DuckDB duas vezes (ADR-007, verificação 1), então a
    API e os repositórios compartilham esta conexão.
    """
    if banco is None:
        con = duckdb.connect(":memory:")
    elif arquivo is None:
        # O DuckDB não anexa um Estado em memória a um arquivo aberto como somente leitura. Sem
        # arquivo de Estado (demo e testes), a conexão é em memória e a carga entra anexada como
        # READ_ONLY, o que mantém a escrita nela impossível.
        con = duckdb.connect(":memory:")
        con.execute(f"ATTACH {_literal(banco)} AS {ALIAS_CARGA} (READ_ONLY)")
        _espelhar_carga(con)
        con.execute(f"USE {ALIAS_CARGA}")
    else:
        con = duckdb.connect(str(banco), read_only=True)
    try:
        preparar_estado(con, arquivo, ambiente, lgpd_md=lgpd_md, avisar=avisar)
    except Exception:
        con.close()
        raise
    return con


def criar_estado(arquivo: Path) -> list[int]:
    """Cria o arquivo e aplica as migrações. É o comando explícito de ``piloto`` e ``expansao``."""
    con = duckdb.connect(":memory:")
    try:
        anexar_estado(con, arquivo, criar=True)
        return migrar(con)
    finally:
        con.close()


# ------------------------------------------------------------------- v_politica_contato
TABELAS_META: Final = ("carga_meta", "pseudonimo_meta")
_TABELAS_DA_POLITICA: Final = ("opt_out", "bloqueio_contato", "caso_review")


def criar_politica_contato(
    con: duckdb.DuckDBPyConnection,
    ambiente: str,
    *,
    lgpd_md: Path | None = None,
    avisar: Callable[[str], None] = lambda _msg: None,
) -> bool:
    """Cria a ``TEMP VIEW v_politica_contato`` desta conexão (ADR-007, seção 4).

    Devolve ``True`` se usou a variante com Estado e ``False`` se usou a sem Estado (falha
    fechada: ``opt_in = false`` para todos). Em ``demo`` e ``sandbox`` a falta do Estado, ou de
    ``carga_meta``/``pseudonimo_meta`` na conexão, cai na variante sem Estado e chama ``avisar``.
    Nos demais ambientes a falta do Estado ou o registro D9 ausente impede a subida.
    A tabela de ``chave_id`` da carga é ``carga_meta`` (Vitrine) ou, na Base_Carga,
    ``pseudonimo_meta``. A visão é temporária, então precisa ser criada em cada conexão.
    """
    tem_estado = tem_catalogo_estado(con) and all(
        tem_tabela(con, t, ALIAS_ESTADO) for t in _TABELAS_DA_POLITICA
    )
    meta = next((t for t in TABELAS_META if tem_tabela(con, t)), None)
    if ambiente not in AMBIENTES_COM_CRIACAO:
        if not tem_estado or meta is None:
            raise ErroEstadoAusente(
                f"ambiente {ambiente!r} exige o Estado e o chave_id da carga (política de contato)"
            )
        if not registro_d9_existe(lgpd_md):
            raise ErroRegistroD9(
                f"ambiente {ambiente!r} exige o registro da decisão D9 em docs/governanca/lgpd.md"
            )
    if tem_estado and meta is not None:
        # ``meta`` vem da lista fechada TABELAS_META, nunca de requisição
        con.execute(ler_sql(SQL_POLITICA_COM_ESTADO).replace("{meta}", meta))
        return True
    avisar(
        "Sem o Estado da Plataforma: v_politica_contato bloqueia o contato de todos os clientes."
    )
    con.execute(ler_sql(SQL_POLITICA_SEM_ESTADO))
    return False


# ------------------------------------------------------------------------------- chave
def chaves_do_estado(con: duckdb.DuckDBPyConnection) -> set[str]:
    """``chave_id`` das linhas de pseudônimo real (``cp1_``) e dos bloqueios do Estado."""
    achados: set[str] = set()
    real = "WHERE starts_with(cliente_pseudo, 'cp1_')"
    consultas = (
        f"SELECT DISTINCT chave_id FROM {ALIAS_ESTADO}.opt_out {real}",  # nosec B608
        f"SELECT DISTINCT chave_id FROM {ALIAS_ESTADO}.caso_review {real}",  # nosec B608
        f"SELECT DISTINCT chave_id FROM {ALIAS_ESTADO}.bloqueio_contato",  # nosec B608
        f"SELECT DISTINCT chave_id FROM {ALIAS_ESTADO}.grupo_reativacao {real}",  # nosec B608
        f"SELECT DISTINCT chave_id FROM {ALIAS_ESTADO}.reativacao_mensagem {real}",  # nosec B608
    )
    for sql in consultas:
        achados |= {str(r[0]) for r in con.execute(sql).fetchall()}
    return achados


def verificar_chave(con: duckdb.DuckDBPyConnection, chave_id_carga: str) -> None:
    """Recusa se alguma linha do Estado foi gravada com outra chave (ADR-007, D2-ii).

    A publicação da Vitrine (3.13) chama esta função e não troca a Vitrine anterior se ela
    falhar. Não existe opção para forçar: quem quer descartar o Estado apaga ``estado/``.
    """
    divergentes = chaves_do_estado(con) - {chave_id_carga}
    if divergentes:
        raise ErroChaveDivergente(
            "o Estado tem registros de outra PSEUDONIMO_CHAVE: faça o re-chaveamento ou "
            "apague estado/ antes de publicar"
        )


# ----------------------------------------------------------------------------- armazéns
def _utc_ingenuo(ts: datetime) -> datetime:
    return ts.astimezone(UTC).replace(tzinfo=None) if ts.tzinfo is not None else ts


class ArmazemConfigVersao:
    """``config_versao`` (ADR-006). Mantém as linhas em memória depois da primeira leitura.

    O ``ServicoVersoes`` é o único escritor, então o cache não precisa de invalidação. Satisfaz
    o ``Protocol`` ``ArmazemLinhas`` do núcleo sem importá-lo.
    """

    def __init__(self, con: duckdb.DuckDBPyConnection) -> None:
        self._con = con
        self._cache: list[LinhaConfigVersao] | None = None

    def listar(self) -> list[LinhaConfigVersao]:
        if self._cache is None:
            linhas = self._con.execute(
                "SELECT agente_id, versao, ts, responsavel, conteudo, hash, origem_rollback "  # nosec B608
                f"FROM {ALIAS_ESTADO}.config_versao ORDER BY versao, agente_id"
            ).fetchall()
            self._cache = [
                LinhaConfigVersao(
                    str(a),
                    int(v),
                    t.replace(tzinfo=UTC),
                    str(r),
                    str(c),
                    str(h),
                    None if o is None else int(o),
                )
                for a, v, t, r, c, h, o in linhas
            ]
        return list(self._cache)

    def gravar(
        self, linhas: Sequence[tuple[str, int, datetime, str, str, str, int | None]]
    ) -> None:
        """Grava as linhas de uma versão de uma vez (tudo ou nada). Aceita tuplas simples,
        como o ``Protocol`` do núcleo, e ``LinhaConfigVersao`` é uma delas."""
        atuais = self.listar()
        novas = [LinhaConfigVersao(*li) for li in linhas]
        self._con.begin()
        try:
            self._con.executemany(
                f"INSERT INTO {ALIAS_ESTADO}.config_versao VALUES (?, ?, ?, ?, ?, ?, ?)",  # nosec B608
                [
                    [
                        li.agente_id,
                        li.versao,
                        _utc_ingenuo(li.ts),
                        li.responsavel,
                        li.conteudo_json,
                        li.hash,
                        li.origem_rollback,
                    ]
                    for li in novas
                ],
            )
            self._con.commit()
        except Exception:
            self._con.rollback()
            raise
        self._cache = [*atuais, *novas]


class ArmazemOptOut:
    """``opt_out``. Repetir o mesmo pedido não duplica a linha (chave primária)."""

    def __init__(self, con: duckdb.DuckDBPyConnection) -> None:
        self._con = con

    def registrar(
        self, *, cliente_pseudo: str, chave_id: str, ts: datetime, origem: str, responsavel: str
    ) -> None:
        self._con.execute(
            f"INSERT OR IGNORE INTO {ALIAS_ESTADO}.opt_out VALUES (?, ?, ?, ?, ?)",
            [cliente_pseudo, chave_id, _utc_ingenuo(ts), origem, responsavel],
        )

    def contar(self) -> int:
        linha = self._con.execute(f"SELECT count(*) FROM {ALIAS_ESTADO}.opt_out").fetchone()  # nosec B608
        return int(linha[0]) if linha else 0


class ArmazemBloqueio:
    """``bloqueio_contato``: só o hash do pseudônimo e a versão da chave."""

    def __init__(self, con: duckdb.DuckDBPyConnection) -> None:
        self._con = con

    def bloquear(self, *, hash_pseudo: str, chave_id: str) -> None:
        self._con.execute(
            f"INSERT OR IGNORE INTO {ALIAS_ESTADO}.bloqueio_contato VALUES (?, ?)",
            [hash_pseudo, chave_id],
        )


class ArmazemInteresseMercado:
    """``interesse_mercado`` (Req 17.6, 17.10). Repetir o mesmo ``id`` não duplica a linha."""

    def __init__(self, con: duckdb.DuckDBPyConnection) -> None:
        self._con = con

    def registrar(
        self,
        *,
        id_: str,
        seller_id: str,
        categoria: str,
        uf: str,
        acao: str,
        data_referencia: date,
        ts: datetime,
    ) -> None:
        self._con.execute(
            f"INSERT OR IGNORE INTO {ALIAS_ESTADO}.interesse_mercado VALUES (?, ?, ?, ?, ?, ?, ?)",
            [id_, seller_id, categoria, uf, acao, data_referencia, _utc_ingenuo(ts)],
        )

    def remover(self, *, id_: str, seller_id: str) -> None:
        """Apaga a linha ``id_`` do seller (reversão de ``ignorar``, 18.15). Um comando só, então
        é atômico no DuckDB. Id inexistente ou de outro seller não apaga nada."""
        self._con.execute(
            f"DELETE FROM {ALIAS_ESTADO}.interesse_mercado WHERE id = ? AND seller_id = ?",  # nosec B608
            [id_, seller_id],
        )

    def listar(self, seller_id: str) -> list[dict[str, object]]:
        """Linhas do seller, da mais antiga para a mais nova."""
        cursor = self._con.execute(
            "SELECT id, seller_id, categoria, uf, acao, data_referencia, ts "  # nosec B608
            f"FROM {ALIAS_ESTADO}.interesse_mercado WHERE seller_id = ? ORDER BY ts, id",
            [seller_id],
        )
        colunas = [c[0] for c in cursor.description]
        return [dict(zip(colunas, linha, strict=True)) for linha in cursor.fetchall()]


class ArmazemRascunhoCadastro:
    """``rascunho_cadastro`` (Req 20.11). Repetir o mesmo ``id`` não duplica a linha."""

    def __init__(self, con: duckdb.DuckDBPyConnection) -> None:
        self._con = con

    def gravar(
        self,
        *,
        id_: str,
        seller_id: str,
        oportunidade_id: str,
        campos: str,
        criado_em: datetime,
    ) -> None:
        self._con.execute(
            f"INSERT OR IGNORE INTO {ALIAS_ESTADO}.rascunho_cadastro VALUES (?, ?, ?, ?, ?)",
            [id_, seller_id, oportunidade_id, campos, _utc_ingenuo(criado_em)],
        )

    def obter(self, id_: str) -> dict[str, object] | None:
        cursor = self._con.execute(
            "SELECT id, seller_id, oportunidade_id, campos, criado_em "  # nosec B608
            f"FROM {ALIAS_ESTADO}.rascunho_cadastro WHERE id = ?",
            [id_],
        )
        linha = cursor.fetchone()
        if linha is None:
            return None
        return dict(zip([c[0] for c in cursor.description], linha, strict=True))


class ArmazemAnaliseRiscoAmigao:
    """``analise_risco_amigao`` (tarefa 13.10, R-10). Repetir o mesmo ``card_id`` não duplica.

    Recebe a conexão do processo e abre um cursor por operação, fechado ao fim: o serviço do
    Amigão roda em threads e um cursor do DuckDB não se divide entre elas.
    """

    _COLUNAS: Final = (
        "card_id, id_formulario, seller_id, categoria_canonica, uf_origem, classe, data_referencia"
    )

    def __init__(self, con: duckdb.DuckDBPyConnection) -> None:
        self._con = con

    def registrar(
        self,
        *,
        card_id: str,
        id_formulario: str,
        seller_id: str,
        categoria_canonica: str,
        uf_origem: str,
        classe: str,
        data_referencia: date,
    ) -> bool:
        """Grava a linha e devolve se ela é nova (``False``: o ``card_id`` já estava gravado)."""
        with self._con.cursor() as cursor:
            linhas = cursor.execute(
                f"INSERT INTO {ALIAS_ESTADO}.analise_risco_amigao ({self._COLUNAS}) "  # nosec B608
                "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING RETURNING card_id",
                [
                    card_id,
                    id_formulario,
                    seller_id,
                    categoria_canonica,
                    uf_origem,
                    classe,
                    data_referencia,
                ],
            ).fetchall()
        return bool(linhas)

    def da_chave(self, *, seller_id: str, categoria_canonica: str) -> list[dict[str, object]]:
        """Linhas de ``(seller_id, categoria_canonica)``, de qualquer UF, por data e ``card_id``."""
        with self._con.cursor() as cursor:
            resultado = cursor.execute(
                f"SELECT {self._COLUNAS} FROM {ALIAS_ESTADO}.analise_risco_amigao "  # nosec B608
                "WHERE seller_id = ? AND categoria_canonica = ? "
                "ORDER BY data_referencia, card_id",
                [seller_id, categoria_canonica],
            )
            colunas = [c[0] for c in resultado.description]
            return [dict(zip(colunas, linha, strict=True)) for linha in resultado.fetchall()]


class ArmazemCasoReview:
    """``caso_review``. Quem grava passa o ``chave_id`` lido de ``carga_meta``."""

    def __init__(self, con: duckdb.DuckDBPyConnection) -> None:
        self._con = con

    def gravar(self, linha: LinhaCasoReview) -> None:
        valores = [
            linha.id,
            linha.order_id,
            linha.cliente_pseudo,
            linha.chave_id,
            linha.estado,
            linha.severidade,
            linha.status,
            _utc_ingenuo(linha.aberto_em),
            None
            if linha.primeira_resposta_em is None
            else _utc_ingenuo(linha.primeira_resposta_em),
            linha.modo,
            linha.tipo,
            linha.rascunho_versao,
            linha.estado_desde,
        ]
        self._con.execute(
            f"INSERT INTO {ALIAS_ESTADO}.caso_review (id, order_id, cliente_pseudo, chave_id, "  # nosec B608
            "estado, severidade, status, aberto_em, primeira_resposta_em, modo, tipo, "
            "rascunho_versao, estado_desde) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            valores,
        )

    def mudar_estado(self, id_: str, estado: str, desde: date) -> bool:
        """Leva o caso a ``estado`` e grava ``estado_desde = desde`` (a Data_Referencia da mudança).

        ``status`` acompanha ``estado`` (as duas colunas têm o mesmo domínio). Só grava se o estado
        muda: repetir o estado atual não reinicia a validade do bloqueio (#405). Devolve ``False``
        se o caso não existe ou já estava em ``estado``.
        """
        if estado not in ESTADOS_CASO:
            raise ErroEstado("estado de caso fora do ciclo de vida")
        if isinstance(desde, datetime) or not isinstance(desde, date):
            raise ErroEstado("estado_desde deve ser uma data (Data_Referencia), sem hora")
        linhas = self._con.execute(
            f"UPDATE {ALIAS_ESTADO}.caso_review SET estado = ?, status = ?, estado_desde = ? "  # nosec B608
            "WHERE id = ? AND estado <> ? RETURNING id",
            [estado, estado, desde, id_, estado],
        ).fetchall()
        return len(linhas) == 1

    def registrar_primeira_resposta(self, id_: str, ts: datetime) -> bool:
        """Grava ``primeira_resposta_em`` só se ainda for nula (Req 15.7). ``False`` se já havia."""
        linhas = self._con.execute(
            f"UPDATE {ALIAS_ESTADO}.caso_review SET primeira_resposta_em = ? "  # nosec B608
            "WHERE id = ? AND primeira_resposta_em IS NULL RETURNING id",
            [_utc_ingenuo(ts), id_],
        ).fetchall()
        return len(linhas) == 1

    def obter(self, id_: str) -> LinhaCasoReview | None:
        linha = self._con.execute(
            "SELECT id, order_id, cliente_pseudo, chave_id, estado, severidade, status, "  # nosec B608
            "aberto_em, primeira_resposta_em, modo, tipo, rascunho_versao, estado_desde "
            f"FROM {ALIAS_ESTADO}.caso_review WHERE id = ?",
            [id_],
        ).fetchone()
        return None if linha is None else LinhaCasoReview(*linha)


class LinhaRelatorioSemanal(NamedTuple):
    """Linha de ``relatorio_semanal`` em primitivos. ``ranking``, ``dados_log`` e ``conteudo`` são
    JSON em texto, montados por quem é dono do tipo (``agentes.mercado.relatorio_semanal``)."""

    seller_id: str
    data_referencia: date
    versao_config: int
    perfil_insuficiente: bool
    ranking: str
    dados_log: str
    conteudo: str
    gerado_em: datetime


_COLUNAS_RELATORIO: Final = (
    "seller_id, data_referencia, versao_config, perfil_insuficiente, ranking, dados_log, "
    "conteudo, gerado_em"
)


class ArmazemRelatorioSemanal:
    """``relatorio_semanal`` (tarefa 18.6). Sem PII, então não leva ``chave_id``."""

    def __init__(self, con: duckdb.DuckDBPyConnection) -> None:
        self._con = con

    def gravar(self, linha: LinhaRelatorioSemanal) -> None:
        """Insere ou substitui a linha da chave ``(seller_id, data_referencia, versao_config)``.
        Reexecutar a mesma chave deixa uma única linha (Property 48)."""
        self._con.execute(
            f"INSERT OR REPLACE INTO {ALIAS_ESTADO}.relatorio_semanal ({_COLUNAS_RELATORIO}) "  # nosec B608
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [*linha[:7], _utc_ingenuo(linha.gerado_em)],
        )

    def obter(
        self, seller_id: str, data_referencia: date, versao_config: int
    ) -> LinhaRelatorioSemanal | None:
        linha = self._con.execute(
            f"SELECT {_COLUNAS_RELATORIO} FROM {ALIAS_ESTADO}.relatorio_semanal "  # nosec B608
            "WHERE seller_id = ? AND data_referencia = ? AND versao_config = ?",
            [seller_id, data_referencia, versao_config],
        ).fetchone()
        return None if linha is None else LinhaRelatorioSemanal(*linha)

    def mais_recente(self, seller_id: str) -> LinhaRelatorioSemanal | None:
        """Relatório da maior ``data_referencia`` do seller (e, nela, da maior versão)."""
        linha = self._con.execute(
            f"SELECT {_COLUNAS_RELATORIO} FROM {ALIAS_ESTADO}.relatorio_semanal "  # nosec B608
            "WHERE seller_id = ? ORDER BY data_referencia DESC, versao_config DESC LIMIT 1",
            [seller_id],
        ).fetchone()
        return None if linha is None else LinhaRelatorioSemanal(*linha)


class ArmazemGrupoReativacao:
    """``grupo_reativacao`` (tarefa 19.3; R-16, Req 22.6, 22.9 a 22.11). Só ``cliente_pseudo``,
    grupo, período (versão da regra, proporção e ``segredo_id``) e Data_Referencia: sem PII e sem
    o sal. A chave primária inclui o período, então regravar o mesmo cliente no mesmo período não
    duplica a linha e mantém o grupo e a data da primeira atribuição.

    Abre um cursor por operação, como ``ArmazemAnaliseRiscoAmigao``. Os nomes de tabela e coluna
    nas f-strings são constantes deste módulo; todo valor vai como parâmetro.
    """

    def __init__(self, con: duckdb.DuckDBPyConnection) -> None:
        self._con = con

    def registrar(
        self,
        *,
        atribuicoes: Sequence[tuple[str, str]],
        chave_id: str,
        versao_regra: str,
        proporcao_controle: Decimal,
        segredo_id: str,
        data_referencia: date,
    ) -> dict[str, str]:
        """Grava ``(cliente_pseudo, grupo)`` no período e devolve o grupo GRAVADO de cada
        cliente (o da primeira atribuição, se ele já estava no período). Um comando só para o
        lote inteiro, então a gravação é atômica."""
        if not atribuicoes:
            return {}
        pseudos = [p for p, _ in atribuicoes]
        grupos = [g for _, g in atribuicoes]
        periodo = [versao_regra, proporcao_controle, segredo_id]
        with self._con.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {ALIAS_ESTADO}.grupo_reativacao "  # nosec B608
                "(cliente_pseudo, chave_id, grupo, versao_regra, proporcao_controle, segredo_id, "
                "data_referencia) "
                "SELECT unnest(CAST(? AS VARCHAR[])), ?, unnest(CAST(? AS VARCHAR[])), ?, "
                "CAST(? AS DECIMAL(5, 4)), ?, ? ON CONFLICT DO NOTHING",
                [pseudos, chave_id, grupos, *periodo, data_referencia],
            )
            linhas = cursor.execute(
                f"SELECT cliente_pseudo, grupo FROM {ALIAS_ESTADO}.grupo_reativacao "  # nosec B608
                "WHERE versao_regra = ? AND proporcao_controle = CAST(? AS DECIMAL(5, 4)) "
                "AND segredo_id = ? AND cliente_pseudo IN (SELECT unnest(CAST(? AS VARCHAR[])))",
                [*periodo, pseudos],
            ).fetchall()
        return {str(p): str(g) for p, g in linhas}

    def contar(
        self, *, versao_regra: str, proporcao_controle: Decimal, segredo_id: str
    ) -> dict[str, int]:
        """Clientes por grupo no período, para o resumo da API (R-16: só quantidades)."""
        with self._con.cursor() as cursor:
            linhas = cursor.execute(
                f"SELECT grupo, count(*) FROM {ALIAS_ESTADO}.grupo_reativacao "  # nosec B608
                "WHERE versao_regra = ? AND proporcao_controle = CAST(? AS DECIMAL(5, 4)) "
                "AND segredo_id = ? GROUP BY grupo",
                [versao_regra, proporcao_controle, segredo_id],
            ).fetchall()
        contagem = {"tratamento": 0, "controle": 0}
        contagem.update({str(g): int(n) for g, n in linhas})
        return contagem

    def tem_controle(self, cliente_pseudo: str) -> bool:
        """``True`` se o cliente foi ao controle em algum período gravado (tarefa 20.3). As ações da
        Reativação recusam esse cliente: o Grupo_Controle nunca recebe mensagem (Req 22.11)."""
        with self._con.cursor() as cursor:
            linha = cursor.execute(
                f"SELECT count(*) FROM {ALIAS_ESTADO}.grupo_reativacao "  # nosec B608
                "WHERE cliente_pseudo = ? AND grupo = 'controle'",
                [cliente_pseudo],
            ).fetchone()
        return bool(linha and linha[0])


class ErroMensagemReativacao(ErroEstado):
    """A linha de ``reativacao_mensagem`` não foi gravada: cliente do Grupo_Controle, ou Card já
    gravado com outro seller ou cliente. A mensagem não traz pseudônimo."""


_COLUNAS_MENSAGEM: Final = (
    "card_id, mensagem_id, seller_id, cliente_pseudo, chave_id, estado, texto_aprovado, "
    "aprovada_em, data_referencia"
)


class ArmazemReativacaoMensagem:
    """``reativacao_mensagem`` (tarefa 20.3; Req 19.11, 19.13, 19.17; R-17). Uma linha por Card.

    Usa a conexão (ou o cursor) recebida sem abrir outra, para a gravação entrar na transação de
    quem chama (``dados.transacao.em_transacao``). Os nomes nas f-strings são constantes deste
    módulo; todo valor vai como parâmetro.
    """

    def __init__(self, con: duckdb.DuckDBPyConnection) -> None:
        self._con = con

    def registrar(
        self,
        *,
        card_id: str,
        mensagem_id: str,
        seller_id: str,
        cliente_pseudo: str,
        chave_id: str,
        estado: str,
        texto_aprovado: str | None,
        aprovada_em: date | None,
        data_referencia: date,
    ) -> None:
        """Insere ou atualiza a linha do Card. Em ``texto_aprovado`` e ``aprovada_em`` vale o
        primeiro valor gravado: confirmar o contato num mês seguinte não muda o mês da aprovação
        (S3-P6). A linha que vai a ``rejeitada`` (opt-out de mensagem aprovada) perde o
        ``texto_aprovado``: o texto não tem mais uso (minimização, Req 21.4). Levanta
        ``ErroMensagemReativacao`` (nada muda) se o cliente está no Grupo_Controle ou se o
        ``card_id`` já tem outro seller ou outro cliente."""
        linhas = self._con.execute(
            f"INSERT INTO {ALIAS_ESTADO}.reativacao_mensagem ({_COLUNAS_MENSAGEM}) "  # nosec B608
            "SELECT ?, ?, ?, ?, ?, ?, ?, ?, ? WHERE NOT EXISTS ("
            f"SELECT 1 FROM {ALIAS_ESTADO}.grupo_reativacao "
            "WHERE cliente_pseudo = ? AND grupo = 'controle') "
            "ON CONFLICT (card_id) DO UPDATE SET estado = excluded.estado, "
            "texto_aprovado = CASE WHEN excluded.estado = 'rejeitada' THEN NULL "
            "ELSE coalesce(texto_aprovado, excluded.texto_aprovado) END, "
            "aprovada_em = coalesce(aprovada_em, excluded.aprovada_em) "
            "WHERE seller_id = excluded.seller_id AND cliente_pseudo = excluded.cliente_pseudo "
            "RETURNING card_id",
            [
                card_id,
                mensagem_id,
                seller_id,
                cliente_pseudo,
                chave_id,
                estado,
                texto_aprovado,
                aprovada_em,
                data_referencia,
                cliente_pseudo,
            ],
        ).fetchall()
        if not linhas:
            raise ErroMensagemReativacao(
                "mensagem de reativação não gravada: cliente do Grupo_Controle ou Card de outro "
                "seller ou cliente"
            )

    def obter(self, card_id: str) -> dict[str, object] | None:
        cursor = self._con.execute(
            f"SELECT {_COLUNAS_MENSAGEM} FROM {ALIAS_ESTADO}.reativacao_mensagem "  # nosec B608
            "WHERE card_id = ?",
            [card_id],
        )
        linha = cursor.fetchone()
        if linha is None:
            return None
        return dict(zip([c[0] for c in cursor.description], linha, strict=True))

    def aprovadas_entre(
        self, clientes: Sequence[str], *, inicio: date, fim: date
    ) -> list[tuple[str, str, date | None]]:
        """``(cliente_pseudo, estado, aprovada_em)`` dos ``clientes`` com ``aprovada_em`` entre
        ``inicio`` e ``fim`` (inclusive), na ordem de ``card_id``. Porta do limite mensal do S3:
        quem filtra estado e mês de novo é a REGRA ``contar_no_mes``."""
        if not clientes:
            return []
        linhas = self._con.execute(
            "SELECT cliente_pseudo, estado, aprovada_em "  # nosec B608
            f"FROM {ALIAS_ESTADO}.reativacao_mensagem "
            "WHERE cliente_pseudo IN (SELECT unnest(CAST(? AS VARCHAR[]))) "
            "AND aprovada_em BETWEEN ? AND ? ORDER BY card_id",
            [list(clientes), inicio, fim],
        ).fetchall()
        return [(str(p), str(e), a) for p, e, a in linhas]

    def por_card(self, card_ids: Sequence[str]) -> dict[str, dict[str, object]]:
        """Linhas dos ``card_ids`` pedidos, por ``card_id`` (tarefa 20.4). A API da Reativação lê
        numa consulta só o estado e o texto aprovado das mensagens da fila (Req 43.9)."""
        if not card_ids:
            return {}
        cursor = self._con.execute(
            f"SELECT {_COLUNAS_MENSAGEM} FROM {ALIAS_ESTADO}.reativacao_mensagem "  # nosec B608
            "WHERE card_id IN (SELECT unnest(CAST(? AS VARCHAR[])))",
            [list(card_ids)],
        )
        nomes = [c[0] for c in cursor.description]
        return {str(linha[0]): dict(zip(nomes, linha, strict=True)) for linha in cursor.fetchall()}


def marca_da_reativacao(con: duckdb.DuckDBPyConnection) -> tuple[int, ...]:
    """Marca do Estado que muda a elegibilidade ou o limite mensal da Reativação (tarefa 20.4):
    ``opt_out``, ``bloqueio_contato``, o estado de cada ``caso_review`` (reclamação em aberto, com
    a data da última mudança, que define a validade do bloqueio, #405) e o
    estado de cada ``reativacao_mensagem``. A API guarda a análise do seller pela Data_Referencia,
    pela ``versao_config`` e por esta marca: qualquer opt-out, reclamação ou ação nova invalida o
    guardado. ``grupo_reativacao`` fica fora: a própria análise grava a atribuição, e o grupo de
    um cliente não muda no período (22.10). Só contagens e somas de ``hash``, sem pseudônimo."""
    linha = con.execute(
        f"SELECT (SELECT count(*) FROM {ALIAS_ESTADO}.opt_out), "  # nosec B608
        f"(SELECT count(*) FROM {ALIAS_ESTADO}.bloqueio_contato), "
        "(SELECT coalesce(sum(hash(id, estado, estado_desde)), 0) "
        f"FROM {ALIAS_ESTADO}.caso_review), "
        "(SELECT coalesce(sum(hash(card_id, estado, aprovada_em)), 0) "
        f"FROM {ALIAS_ESTADO}.reativacao_mensagem)"
    ).fetchone()
    return () if linha is None else tuple(int(v) for v in linha)


# ------------------------------------------------------------------------ eliminação
def data_referencia_da_carga(con: duckdb.DuckDBPyConnection) -> date | None:
    """Data_Referencia da carga aberta nesta conexão, ou ``None`` se não houver.

    A Vitrine (caminho de produção dos agentes e da API, ADR-007 seção 6) a guarda em
    ``carga_meta``; a Base_Carga, em ``qualidade_carga``. Lê a Vitrine primeiro: sem isso a
    eliminação de Titular sobre a Vitrine não acha a Data_Referencia e não acontece (Req 47.4).
    """
    for tabela in ("carga_meta", "qualidade_carga"):
        if tem_tabela(con, tabela):
            # ``tabela`` vem da tupla fechada acima, nunca de requisição
            linha = con.execute(f"SELECT max(data_referencia) FROM {tabela}").fetchone()  # nosec B608
            if linha is not None and linha[0] is not None:
                return linha[0] if isinstance(linha[0], date) else date.fromisoformat(str(linha[0]))
    return None


def carga_id_da_carga(con: duckdb.DuckDBPyConnection) -> str | None:
    """``carga_id`` da Carga_CSV publicada na conexão (``carga_meta`` da Vitrine), ou ``None``.

    O Mercado usa como "última carga concluída" no S1 (Req 16.1). A Base_Carga não tem
    ``carga_meta``, então sem Vitrine o S1 responde ``sem_carga``.
    """
    if not tem_tabela(con, "carga_meta"):
        return None
    linha = con.execute(
        "SELECT carga_id FROM carga_meta ORDER BY data_referencia DESC, carga_id DESC LIMIT 1"
    ).fetchone()
    return None if linha is None or linha[0] is None else str(linha[0])


def main(argv: Sequence[str] | None = None) -> int:
    """``python -m olist.dados.estado --criar [--pasta estado]``: cria o Estado e migra."""
    analisador = argparse.ArgumentParser(prog="python -m olist.dados.estado")
    analisador.add_argument("--criar", action="store_true", required=True)
    analisador.add_argument("--pasta", type=Path, default=None)
    args = analisador.parse_args(argv)
    pasta: Path = args.pasta or pasta_do_ambiente(Path.cwd())
    aplicadas = criar_estado(arquivo_do_estado(pasta))
    print(f"Estado pronto em {arquivo_do_estado(pasta)} (migrações aplicadas agora: {aplicadas})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
