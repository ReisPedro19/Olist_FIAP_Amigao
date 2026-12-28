"""Repositório de leitura dos agentes (Req 24.3, 21.5, 21.6, 9.3).

Os agentes leem dados só por aqui, e só das visões do seu agente (``VISOES_POR_AGENTE``). A
interface ``FonteLeitura`` permite trocar o DuckDB por uma fonte da Olist sem mudar os agentes.

Segurança: o nome da visão e das colunas é conferido contra listas fechadas (a visão contra
``VISOES_POR_AGENTE``, as colunas contra o esquema real da visão). Os valores dos filtros vão
sempre como parâmetros da consulta, nunca concatenados no SQL.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any, Protocol

import duckdb

from olist.dados.estado import (
    AMBIENTES_COM_CRIACAO,
    conectar,
    criar_politica_contato,
    tem_tabela,
)
from olist.dados.publicacao import PROIBIDAS
from olist.dados.visoes import VISOES_POR_AGENTE, ler_sql

Registro = dict[str, Any]
#: Colunas de texto livre por visão. Ficam fora da leitura padrão: o agente precisa pedi-las pelo
#: nome, o que torna explícito o ponto em que o texto bruto entra (só o Mascarador_PII, Req 11.9,
#: 11.12). Ler sem ``colunas`` devolve a visão sem elas.
COLUNAS_TEXTO_LIVRE: Mapping[str, frozenset[str]] = {
    "v_reviews_avaliacao": frozenset({"review_comment_title", "review_comment_message"}),
}


#: Consultas nomeadas que cada agente pode pedir (script em ``olist/dados/sql``). Cada script lê só
#: as visões do próprio agente (``tests/dados/test_repositorio_consultas.py`` confere).
CONSULTAS_POR_AGENTE: Mapping[str, Mapping[str, str]] = {
    "amigao": {
        "amigao_benchmark": "amigao_benchmark.sql",
        "amigao_frete": "amigao_frete.sql",
        "amigao_risco_logistico": "amigao_risco_logistico.sql",
    },
    "mercado": {
        "mercado_atualidade": "mercado_atualidade.sql",
        "mercado_perfil_ticket": "mercado_perfil_ticket.sql",
        "mercado_perfil_volume": "mercado_perfil_volume.sql",
        "mercado_perfil_mix": "mercado_perfil_mix.sql",
        "mercado_perfil_sazonalidade": "mercado_perfil_sazonalidade.sql",
        "mercado_concorrencia_ranking": "mercado_concorrencia_ranking.sql",
    },
    "reativacao": {
        "reativacao_carteira": "reativacao_carteira.sql",
        "reativacao_elegibilidade": "reativacao_elegibilidade.sql",
        "reativacao_segmentacao_categoria": "reativacao_segmentacao_categoria.sql",
        "reativacao_segmentacao_cliente": "reativacao_segmentacao_cliente.sql",
        "reativacao_oferta_coocorrencia": "reativacao_oferta_coocorrencia.sql",
    },
    "reviews_alertas": {
        "reviews_detector_atraso": "reviews_detector_atraso.sql",
        "reviews_pedidos_por_dimensao": "reviews_pedidos_por_dimensao.sql",
        "reviews_prazos_vencidos": "reviews_prazos_vencidos.sql",
        "reviews_avaliacoes_do_dia": "reviews_avaliacoes_do_dia.sql",
    },
}


class ErroAcessoVisao(PermissionError):
    """O agente pediu uma visão que não é dele, ou uma coluna que a visão não tem."""


class FonteLeitura(Protocol):
    """Leitura somente das visões do agente. Implementações: ``RepositorioDuckDB``."""

    def ler(
        self,
        visao: str,
        colunas: Sequence[str] | None = None,
        filtros: Mapping[str, object] | None = None,
    ) -> list[Registro]: ...


class FonteConsulta(FonteLeitura, Protocol):
    """``FonteLeitura`` que também roda as consultas nomeadas do agente (agregações em SQL)."""

    def consultar(self, nome: str, parametros: Mapping[str, object]) -> list[Registro]: ...


class RepositorioDuckDB:
    """``FonteLeitura`` sobre o arquivo DuckDB da carga, aberto em modo somente leitura."""

    def __init__(
        self,
        agente: str,
        banco: Path | duckdb.DuckDBPyConnection,
        *,
        estado: Path | None = None,
        ambiente: str = "demo",
        vitrine: bool = False,
    ) -> None:
        """``banco`` pode ser o caminho da carga ou uma conexão já preparada pelo chamador.

        Com um caminho, o repositório abre a carga em somente leitura, anexa o Estado
        (``estado``, ou um Estado vazio em memória em ``demo`` e ``sandbox``) e cria a
        ``TEMP VIEW v_politica_contato`` desta conexão (ADR-007, seções 2 e 4). Com uma conexão, a
        montagem é do chamador (a API usa uma instância única por processo).

        ``vitrine=True`` é o caminho de produção: ``banco`` é a Vitrine publicada pela 3.13
        (``data/olist_agentes.duckdb``), aberta em somente leitura. O repositório confere que o
        arquivo é uma Vitrine (tem ``carga_meta``, não tem a ponte nem tabelas brutas de cliente)
        e recusa a Base_Carga, para que um agente nunca leia a ponte cliente ↔ pseudônimo.
        """
        if agente not in VISOES_POR_AGENTE:
            raise ErroAcessoVisao(f"agente desconhecido: {agente!r}")
        self.agente = agente
        self._visoes = frozenset(VISOES_POR_AGENTE[agente])
        if isinstance(banco, Path):
            self._con = conectar(banco, estado, ambiente)
            try:
                if vitrine:
                    exigir_vitrine(self._con)
                criar_politica_contato(self._con, ambiente)
            except Exception:
                self._con.close()
                raise
        elif vitrine:
            raise ErroAcessoVisao("vitrine=True exige o caminho da Vitrine, não uma conexão")
        else:
            self._con = banco
        self._proprio = isinstance(banco, Path)
        self._colunas: dict[str, tuple[str, ...]] = {}

    def close(self) -> None:
        if self._proprio:
            self._con.close()

    def __enter__(self) -> RepositorioDuckDB:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    @property
    def visoes(self) -> frozenset[str]:
        return self._visoes

    def colunas(self, visao: str) -> tuple[str, ...]:
        """Colunas da visão, na ordem do esquema."""
        self._autorizar(visao)
        if visao not in self._colunas:
            # o nome já passou pela lista fechada do agente; DESCRIBE não aceita parâmetro
            linhas = self._con.execute(f'DESCRIBE "{visao}"').fetchall()
            self._colunas[visao] = tuple(str(r[0]) for r in linhas)
        return self._colunas[visao]

    def ler(
        self,
        visao: str,
        colunas: Sequence[str] | None = None,
        filtros: Mapping[str, object] | None = None,
    ) -> list[Registro]:
        """Linhas da ``visao`` com as ``colunas`` pedidas, filtradas por igualdade em ``filtros``
        (valor ``None`` filtra por ``IS NULL``). Sem ``colunas``, devolve todas, menos as de texto
        livre (``COLUNAS_TEXTO_LIVRE``), que só saem quando pedidas pelo nome."""
        conhecidas = self.colunas(visao)
        texto_livre = COLUNAS_TEXTO_LIVRE.get(visao, frozenset())
        escolhidas = (
            tuple(colunas) if colunas else tuple(c for c in conhecidas if c not in texto_livre)
        )
        filtros = dict(filtros or {})
        desconhecidas = [c for c in (*escolhidas, *filtros) if c not in conhecidas]
        if desconhecidas:
            raise ErroAcessoVisao(f"colunas fora de {visao}: {', '.join(desconhecidas)}")
        sql = f'SELECT {", ".join(_ident(c) for c in escolhidas)} FROM "{visao}"'  # nosec B608
        condicoes, parametros = [], []
        for coluna, valor in filtros.items():
            if valor is None:
                condicoes.append(f"{_ident(coluna)} IS NULL")
            else:
                condicoes.append(f"{_ident(coluna)} = ?")
                parametros.append(valor)
        if condicoes:
            sql += " WHERE " + " AND ".join(condicoes)
        sql += " ORDER BY ALL"  # saída determinística
        linhas = self._con.execute(sql, parametros).fetchall()
        return [dict(zip(escolhidas, linha, strict=True)) for linha in linhas]

    def consultar(self, nome: str, parametros: Mapping[str, object]) -> list[Registro]:
        """Roda a consulta nomeada ``nome`` do agente, com ``parametros`` nomeados (``$nome``).

        O nome vem de ``CONSULTAS_POR_AGENTE`` (lista fechada) e os valores vão sempre como
        parâmetros, nunca no texto do SQL."""
        arquivo = CONSULTAS_POR_AGENTE.get(self.agente, {}).get(nome)
        if arquivo is None:
            raise ErroAcessoVisao(f"consulta {nome!r} não pertence ao agente {self.agente!r}")
        cursor = self._con.execute(ler_sql(arquivo), dict(parametros))
        colunas = [d[0] for d in cursor.description]
        return [dict(zip(colunas, linha, strict=True)) for linha in cursor.fetchall()]

    def pedidos_por_dimensao(
        self, data_referencia: date | None, janela_dias: int
    ) -> dict[tuple[str, str], int]:
        """Denominador do ``padrao_recorrente`` (15.8, Req 20.3): pedidos por ``(dimensao, valor)``
        com prazo previsto em ``(Data_Referencia - janela_dias, Data_Referencia]``. Só o agente
        ``reviews_alertas`` pode pedir. A chave é a que ``avaliar_padroes`` espera. Sem PII."""
        return pedidos_por_dimensao(self, data_referencia, janela_dias)

    def prazos_vencidos(
        self, data_referencia: date | None, janela_dias: int
    ) -> list[tuple[str, str]]:
        """Pares ``(seller_id, order_id)`` do ``prazo_vencido`` da Data_Referencia (tarefa 17.4;
        Req 1.3): pedidos não cancelados com prazo previsto em
        ``(Data_Referencia - janela_dias, Data_Referencia + 1 dia]``. Só o agente
        ``reviews_alertas`` pode pedir. Sem PII."""
        return prazos_vencidos(self, data_referencia, janela_dias)

    def _autorizar(self, visao: str) -> None:
        if visao not in self._visoes:
            raise ErroAcessoVisao(f"visão {visao!r} não pertence ao agente {self.agente!r}")


def pedidos_por_dimensao(
    fonte: FonteConsulta, data_referencia: date | None, janela_dias: int
) -> dict[tuple[str, str], int]:
    """Pedidos por ``(dimensao, valor)`` com prazo previsto em
    ``(Data_Referencia - janela_dias, Data_Referencia]``, com todos os status (15.8, Req 20.3).
    Sem ``data_referencia``, vale a Data_Referencia do dataset. Nenhuma data atual é usada."""
    if isinstance(janela_dias, bool) or janela_dias < 1:
        raise ValueError("janela_dias deve ser inteiro maior ou igual a 1")
    linhas = fonte.consultar(
        "reviews_pedidos_por_dimensao",
        {"data_referencia": data_referencia, "janela_dias": janela_dias},
    )
    return {(str(r["dimensao"]), str(r["valor"])): int(r["pedidos"]) for r in linhas}


def prazos_vencidos(
    fonte: FonteConsulta, data_referencia: date | None, janela_dias: int
) -> list[tuple[str, str]]:
    """Pares ``(seller_id, order_id)`` com prazo previsto em
    ``(Data_Referencia - janela_dias, Data_Referencia + 1 dia]`` (17.4, Req 1.3), em ordem.
    Sem ``data_referencia``, vale a Data_Referencia do dataset. Nenhuma data atual é usada."""
    if isinstance(janela_dias, bool) or janela_dias < 1:
        raise ValueError("janela_dias deve ser inteiro maior ou igual a 1")
    linhas = fonte.consultar(
        "reviews_prazos_vencidos",
        {"data_referencia": data_referencia, "janela_dias": janela_dias},
    )
    return [(str(r["seller_id"]), str(r["order_id"])) for r in linhas]


def avaliacoes_do_dia(
    fonte: FonteConsulta, data_referencia: date | None
) -> list[tuple[str, str, str]]:
    """Trincas ``(seller_id, review_id, order_id)`` das avaliações com ``review_creation_date`` no
    dia da Data_Referencia (Req 1.3, 15.1), em ordem. Sem nota, sem texto e sem PII. Sem
    ``data_referencia``, vale a Data_Referencia do dataset. Nenhuma data atual é usada."""
    linhas = fonte.consultar("reviews_avaliacoes_do_dia", {"data_referencia": data_referencia})
    return [(str(r["seller_id"]), str(r["review_id"]), str(r["order_id"])) for r in linhas]


def exigir_vitrine(con: duckdb.DuckDBPyConnection) -> None:
    """Recusa um arquivo que não é a Vitrine (ADR-007, seção 6)."""
    if not tem_tabela(con, "carga_meta"):
        raise ErroAcessoVisao("o arquivo não é a Vitrine: falta carga_meta")
    achadas = sorted(t for t in PROIBIDAS if tem_tabela(con, t))
    if achadas:
        raise ErroAcessoVisao(f"o arquivo não é a Vitrine: tem {', '.join(achadas)}")


def conferir_banco_do_ambiente(
    con: duckdb.DuckDBPyConnection, ambiente: str, *, com_banco: bool
) -> None:
    """Fora de ``demo`` e ``sandbox`` a API só sobe sobre a Vitrine (ADR-007, seções 1 e 5).

    A Base_Carga tem a ponte ``cliente_pseudonimo`` e as tabelas brutas de cliente: apontar
    ``OLIST_BANCO`` para ela em ``piloto`` ou ``expansao`` deixaria essa ponte no processo da API.
    Em ``demo`` e ``sandbox`` a Base_Carga continua aceita, para desenvolvimento.
    """
    if ambiente in AMBIENTES_COM_CRIACAO:
        return
    if not com_banco:
        raise ErroAcessoVisao(f"ambiente {ambiente!r} exige OLIST_BANCO apontando para a Vitrine")
    exigir_vitrine(con)


def _ident(nome: str) -> str:
    """Identificador entre aspas. Só recebe nomes já conferidos contra o esquema."""
    return '"' + nome.replace('"', '""') + '"'
