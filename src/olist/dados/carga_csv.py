"""Carga_CSV: validação, leitura, conversão e gravação (Req 27.1 a 27.7, 27.12, 24.1, 24.8).

Validação (Req 27.2): a carga só começa se os oito arquivos existem e têm todas as colunas
esperadas. Se algo faltar, ``validar_arquivos`` levanta ``ErroValidacaoCarga`` com todos os
problemas encontrados (arquivo e colunas), e nada é lido ou gravado.

Leitura (Req 24.8, 27.3 a 27.5): ``ler_blocos`` lê o CSV em blocos de linhas, sem carregar o
arquivo inteiro (o geolocation tem cerca de 58 MB), converte os tipos com ``olist.dados.tipos``
e anota no ``RelatorioQualidade`` as linhas lidas, aceitas e rejeitadas, os nulos por campo e
cada falha de conversão. Falha de conversão grava NULL e a linha continua aceita. Linha com
número de campos diferente do cabeçalho é rejeitada.

Gravação (Req 27.1, 27.12): com ``banco`` informado, ``carregar`` grava no DuckDB, em uma única
transação, as 8 tabelas originais (nomes de coluna originais), a ``categoria_canonica`` e as
tabelas do Relatorio_Qualidade. Cada tabela é descartada e recriada, e as linhas entram na
ordem do arquivo. Rodar de novo sobre os mesmos arquivos deixa o mesmo conteúdo, e uma falha no
meio da carga desfaz tudo e mantém o banco anterior. O conteúdo não guarda hora de execução.
``impressao_digital`` resume o conteúdo gravado e serve para comparar duas cargas.

Os nomes de coluna são os originais do Dataset_Olist, inclusive a grafia
``lenght`` de ``product_name_lenght`` e ``product_description_lenght`` (Req 3.13).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
from collections.abc import Iterator, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Final

import duckdb

from olist.dados.categoria_canonica import (
    ConstrutorCategorias,
    ErroTraducao,
    TabelaCategorias,
    formatar_categorias,
    ler_nomes,
    ler_traducao,
    localizar_traducao,
)
from olist.dados.data_referencia import (
    DataReferencia,
    ErroDataReferencia,
    MaximaCompra,
    parse_data_referencia,
    resolver_data_referencia,
)
from olist.dados.linhas_base import LinhaBase, formatar_linhas_base, registrar_linhas_base
from olist.dados.qualidade import ResultadoQualidade, VerificadorQualidade, formatar_qualidade
from olist.dados.tipos import COLUNAS_TIPADAS, ErroConversao, Tipo, Valor, converter
from olist.dados.visoes import criar_derivadas

ENCODING: Final = "utf-8-sig"

#: tabela -> nome do arquivo em ``Database_Olist/``.
ARQUIVOS: Final[Mapping[str, str]] = {
    "customers": "olist_customers_dataset.csv",
    "geolocation": "olist_geolocation_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "order_payments": "olist_order_payments_dataset.csv",
    "order_reviews": "olist_order_reviews_dataset.csv",
    "orders": "olist_orders_dataset.csv",
    "products": "olist_products_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
}

#: tabela -> colunas esperadas, com os nomes originais (Req 24.1, 27.1). Vêm de ``tipos``,
#: fonte única, e mantêm a grafia ``lenght`` (Req 3.13).
COLUNAS_ESPERADAS: Final[Mapping[str, tuple[str, ...]]] = {
    tabela: tuple(nome for nome, _ in colunas) for tabela, colunas in COLUNAS_TIPADAS.items()
}


@dataclass(frozen=True)
class ProblemaArquivo:
    """Um arquivo ausente (``ausente=True``) ou com colunas faltando."""

    tabela: str
    arquivo: str
    ausente: bool = False
    colunas_faltantes: tuple[str, ...] = ()

    def descricao(self) -> str:
        if self.ausente:
            return f"{self.arquivo}: arquivo ausente"
        return f"{self.arquivo}: colunas faltantes: {', '.join(self.colunas_faltantes)}"


class ErroValidacaoCarga(Exception):
    """A carga foi interrompida porque falta arquivo ou coluna (Req 27.2)."""

    def __init__(self, problemas: tuple[ProblemaArquivo, ...]) -> None:
        self.problemas = problemas
        linhas = "\n".join(f"- {p.descricao()}" for p in problemas)
        super().__init__(f"Carga interrompida. Verifique os arquivos de entrada:\n{linhas}")


def ler_cabecalho(caminho: Path) -> tuple[str, ...]:
    """Primeira linha do CSV. Arquivo vazio devolve tupla vazia."""
    with caminho.open("r", encoding=ENCODING, newline="") as f:
        return tuple(next(csv.reader(f), ()))


def validar_arquivos(origem: Path) -> dict[str, Path]:
    """Confere os 8 arquivos e as colunas em ``origem`` (Req 27.2).

    Devolve ``tabela -> caminho`` quando tudo está presente. Caso contrário,
    levanta ``ErroValidacaoCarga`` listando cada arquivo ausente e cada coluna
    faltante. Colunas extras são toleradas; a carga usa só as esperadas.
    """
    caminhos: dict[str, Path] = {}
    problemas: list[ProblemaArquivo] = []
    for tabela, nome in ARQUIVOS.items():
        caminho = origem / nome
        if not caminho.is_file():
            problemas.append(ProblemaArquivo(tabela, nome, ausente=True))
            continue
        presentes = set(ler_cabecalho(caminho))
        faltantes = tuple(c for c in COLUNAS_ESPERADAS[tabela] if c not in presentes)
        if faltantes:
            problemas.append(ProblemaArquivo(tabela, nome, colunas_faltantes=faltantes))
            continue
        caminhos[tabela] = caminho
    if problemas:
        raise ErroValidacaoCarga(tuple(problemas))
    return caminhos


# ---------------------------------------------------------------------------
# Leitura em blocos e conversão de tipos (tarefa 4.2)
# ---------------------------------------------------------------------------

#: linhas por bloco. Mantém a memória baixa mesmo no geolocation (Req 24.8).
TAMANHO_BLOCO_PADRAO: Final = 50_000

Linha = tuple[Valor, ...]
Bloco = list[Linha]


@dataclass(frozen=True)
class FalhaConversao:
    """Valor que não pôde ser convertido e foi gravado como NULL (Req 27.5)."""

    tabela: str
    linha_arquivo: int  # número da linha física no CSV; o cabeçalho é a linha 1
    coluna: str
    valor: str
    tipo: Tipo


@dataclass
class ResumoTabela:
    """Contagens de uma tabela no Relatorio_Qualidade (Req 27.7)."""

    tabela: str
    linhas_lidas: int = 0
    linhas_aceitas: int = 0
    linhas_rejeitadas: int = 0
    linhas_rejeitadas_numeros: list[int] = field(default_factory=list)
    nulos_por_coluna: dict[str, int] = field(default_factory=dict)
    falhas_conversao: int = 0
    #: campos de texto livre em que ``\r\n`` ou ``\r`` virou ``\n`` (issue #308). Só o relatório
    #: em memória e o texto de ``formatar_relatorio`` trazem a contagem: ela depende de como o
    #: checkout entregou os CSVs (CRLF no Windows), e o banco gravado fica igual nos dois casos.
    campos_normalizados: int = 0


@dataclass
class RelatorioQualidade:
    """Relatorio_Qualidade da carga (Req 27.5 a 27.10).

    Reúne as contagens por tabela, as falhas de conversão, a integridade (órfãos,
    duplicidades, pedidos inconsistentes e datas nulas), a Categoria_Canonica e a
    Data_Referencia.
    """

    tabelas: dict[str, ResumoTabela] = field(default_factory=dict)
    falhas: list[FalhaConversao] = field(default_factory=list)
    #: órfãos, pedidos inconsistentes e datas nulas (Req 27.6, 27.8, 6.9)
    qualidade: ResultadoQualidade | None = None
    #: sinonímia da Categoria_Canonica e produtos sem categoria (Req 27.10, 27.11)
    categorias: TabelaCategorias | None = None
    #: parâmetro ou máximo de order_purchase_timestamp; None se não há nem um nem outro (Req 27.9)
    data_referencia: DataReferencia | None = None
    #: linhas de base recalculadas ao fim da carga gravada; vazio sem ``banco`` (Req 25.19)
    linhas_base: tuple[LinhaBase, ...] = ()

    def resumo(self, tabela: str) -> ResumoTabela:
        if tabela not in self.tabelas:
            self.tabelas[tabela] = ResumoTabela(tabela)
        return self.tabelas[tabela]


#: Colunas de texto livre, onde a quebra de linha é conteúdo do campo. Nelas a carga troca ``\r\n``
#: e ``\r`` por ``\n``, para que o mesmo CSV gere o mesmo texto com checkout LF (Linux) e CRLF
#: (Windows). As demais colunas não têm quebra de linha no dataset e ficam como estão.
COLUNAS_TEXTO_LIVRE_CARGA: Final[Mapping[str, frozenset[str]]] = {
    "order_reviews": frozenset({"review_comment_title", "review_comment_message"}),
}


def normalizar_quebras_de_linha(texto: str) -> str:
    r"""``\r\n`` e ``\r`` isolado viram ``\n``. Outros separadores de linha (``\x85``, ``\u2028``)
    não mudam."""
    return texto.replace("\r\n", "\n").replace("\r", "\n")


def ler_blocos(
    caminho: Path,
    tabela: str,
    relatorio: RelatorioQualidade,
    tamanho_bloco: int = TAMANHO_BLOCO_PADRAO,
) -> Iterator[Bloco]:
    """Lê ``caminho`` em blocos de até ``tamanho_bloco`` linhas já convertidas.

    As colunas saem na ordem de ``COLUNAS_ESPERADAS[tabela]``, localizadas pelo nome no
    cabeçalho. O ``relatorio`` é atualizado conforme os blocos são consumidos.
    """
    if tamanho_bloco < 1:
        raise ValueError("tamanho_bloco deve ser maior que zero")
    colunas = COLUNAS_TIPADAS[tabela]
    resumo = relatorio.resumo(tabela)
    nulos = resumo.nulos_por_coluna
    for nome, _ in colunas:
        nulos.setdefault(nome, 0)
    texto_livre = COLUNAS_TEXTO_LIVRE_CARGA.get(tabela, frozenset())
    with caminho.open("r", encoding=ENCODING, newline="") as f:
        leitor = csv.reader(f)
        cabecalho = next(leitor, [])
        posicao = {nome: i for i, nome in enumerate(cabecalho)}
        ausentes = tuple(nome for nome, _ in colunas if nome not in posicao)
        if ausentes:
            raise ErroValidacaoCarga((ProblemaArquivo(tabela, caminho.name, False, ausentes),))
        indices = [posicao[nome] for nome, _ in colunas]
        bloco: Bloco = []
        for campos in leitor:
            if not campos:  # linha em branco
                continue
            resumo.linhas_lidas += 1
            if len(campos) != len(cabecalho):
                resumo.linhas_rejeitadas += 1
                resumo.linhas_rejeitadas_numeros.append(leitor.line_num)
                continue
            valores: list[Valor] = []
            for (nome, tipo), i in zip(colunas, indices, strict=True):
                texto = campos[i]
                if nome in texto_livre and "\r" in texto:
                    texto = normalizar_quebras_de_linha(texto)
                    resumo.campos_normalizados += 1
                try:
                    valor = converter(texto, tipo)
                except ErroConversao:
                    valor = None
                    resumo.falhas_conversao += 1
                    relatorio.falhas.append(
                        FalhaConversao(tabela, leitor.line_num, nome, texto, tipo)
                    )
                if valor is None:
                    nulos[nome] += 1
                valores.append(valor)
            resumo.linhas_aceitas += 1
            bloco.append(tuple(valores))
            if len(bloco) >= tamanho_bloco:
                yield bloco
                bloco = []
        if bloco:
            yield bloco


# ---------------------------------------------------------------------------
# Gravação no DuckDB (tarefa 4.6)
# ---------------------------------------------------------------------------

#: tabelas do Relatorio_Qualidade e da Categoria_Canonica, com o DDL (design, "Data Models").
#: ``nulos_por_campo`` e ``exemplos`` são texto JSON com chaves ordenadas.
DDL_DERIVADAS: Final[Mapping[str, str]] = {
    "categoria_canonica": (
        "categoria_canonica VARCHAR, product_category_name VARCHAR, "
        "traducao_en VARCHAR, origem VARCHAR, nome_exibicao VARCHAR"
    ),
    "qualidade_relatorio": (
        "arquivo VARCHAR, linhas_lidas BIGINT, aceitas BIGINT, rejeitadas BIGINT, "
        "nulos_por_campo VARCHAR, duplicidades BIGINT, orfaos BIGINT, inconsistentes BIGINT"
    ),
    "qualidade_falha_conversao": (
        "arquivo VARCHAR, linha_arquivo BIGINT, coluna VARCHAR, valor VARCHAR, tipo VARCHAR"
    ),
    "qualidade_orfao": (
        "relacao VARCHAR, tabela_filha VARCHAR, coluna_filha VARCHAR, tabela_pai VARCHAR, "
        "coluna_pai VARCHAR, linhas BIGINT, valores_distintos BIGINT, exemplos VARCHAR"
    ),
    "qualidade_pedido_inconsistente": "order_id VARCHAR",
    "qualidade_carga": (
        "data_referencia DATE, origem_data_referencia VARCHAR, "
        "produtos_categoria_nula BIGINT, pedidos_sem_entrega BIGINT, "
        "pedidos_sem_estimativa BIGINT, pedidos_excluidos_do_risco BIGINT, "
        "traducao_fornecida BOOLEAN"
    ),
}

#: todas as tabelas que a carga recria, em ordem fixa.
TABELAS_GRAVADAS: Final[tuple[str, ...]] = (*ARQUIVOS, *DDL_DERIVADAS)


def _ddl_original(tabela: str) -> str:
    colunas = ", ".join(f'"{nome}" {tipo.sql}' for nome, tipo in COLUNAS_TIPADAS[tabela])
    return colunas


def _recriar(con: duckdb.DuckDBPyConnection, tabela: str, colunas: str) -> None:
    """Descarta e recria a tabela. Os nomes vêm das constantes deste módulo, nunca da entrada."""
    con.execute(f'DROP TABLE IF EXISTS "{tabela}"')
    con.execute(f'CREATE TABLE "{tabela}" ({colunas})')


def _inserir(
    con: duckdb.DuckDBPyConnection, tabela: str, linhas: Sequence[tuple[object, ...]]
) -> None:
    if linhas:
        appender = con.appender(tabela)
        appender.append_rows(list(linhas))
        appender.flush()


def _json(valor: object) -> str:
    return json.dumps(valor, sort_keys=True, ensure_ascii=False)


def _gravar_relatorio(con: duckdb.DuckDBPyConnection, relatorio: RelatorioQualidade) -> None:
    """Grava a categoria_canonica e o Relatorio_Qualidade (Req 27.7, 27.10)."""
    q, cat = relatorio.qualidade, relatorio.categorias
    if q is None or cat is None:
        raise ValueError("relatório incompleto: faltam a qualidade ou as categorias")
    for tabela, colunas in DDL_DERIVADAS.items():
        _recriar(con, tabela, colunas)
    _inserir(
        con,
        "categoria_canonica",
        [
            (
                e.categoria_canonica,
                e.product_category_name,
                e.traducao_en,
                e.origem,
                e.nome_exibicao,
            )
            for e in cat.entradas
        ],
    )
    orfaos_por_tabela: dict[str, int] = {}
    for o in q.orfaos:
        orfaos_por_tabela[o.relacao.filha] = orfaos_por_tabela.get(o.relacao.filha, 0) + o.linhas
    _inserir(
        con,
        "qualidade_relatorio",
        [
            (
                ARQUIVOS[tabela],
                r.linhas_lidas,
                r.linhas_aceitas,
                r.linhas_rejeitadas,
                _json(r.nulos_por_coluna),
                q.duplicidades.get(tabela),
                orfaos_por_tabela.get(tabela, 0),
                len(q.pedidos_inconsistentes) if tabela == "orders" else 0,
            )
            for tabela, r in relatorio.tabelas.items()
        ],
    )
    _inserir(
        con,
        "qualidade_falha_conversao",
        [
            (ARQUIVOS[f.tabela], f.linha_arquivo, f.coluna, f.valor, f.tipo.sql)
            for f in relatorio.falhas
        ],
    )
    _inserir(
        con,
        "qualidade_orfao",
        [
            (
                o.relacao.nome,
                o.relacao.filha,
                o.relacao.coluna_filha,
                o.relacao.pai,
                o.relacao.coluna_pai,
                o.linhas,
                o.valores_distintos,
                _json(list(o.exemplos)),
            )
            for o in q.orfaos
        ],
    )
    _inserir(con, "qualidade_pedido_inconsistente", [(i,) for i in q.pedidos_inconsistentes])
    dr = relatorio.data_referencia
    _inserir(
        con,
        "qualidade_carga",
        [
            (
                None if dr is None else dr.valor,
                None if dr is None else dr.origem,
                cat.produtos_categoria_nula,
                q.pedidos_sem_entrega,
                q.pedidos_sem_estimativa,
                q.pedidos_excluidos_do_risco,
                cat.traducao_fornecida,
            )
        ],
    )


def impressao_digital(con: duckdb.DuckDBPyConnection) -> str:
    """Resumo SHA-256 do conteúdo das tabelas gravadas (contagem e soma de hashes das linhas).

    Não depende da ordem física das linhas. Duas cargas dos mesmos arquivos geram a mesma
    impressão digital (Req 27.12).
    """
    resumo = hashlib.sha256()
    for tabela in TABELAS_GRAVADAS:
        linha = con.execute(
            f'SELECT count(*), coalesce(sum(hash(t)::HUGEINT), 0) FROM "{tabela}" AS t'  # nosec B608
        ).fetchone()
        assert linha is not None
        resumo.update(f"{tabela}|{linha[0]}|{linha[1]}\n".encode())
    return resumo.hexdigest()


def impressao_digital_arquivo(banco: Path) -> str:
    """``impressao_digital`` de um arquivo DuckDB, aberto só para leitura."""
    con = duckdb.connect(str(banco), read_only=True)
    try:
        return impressao_digital(con)
    finally:
        con.close()


def carregar(
    origem: Path,
    tamanho_bloco: int = TAMANHO_BLOCO_PADRAO,
    arquivo_traducao: Path | None = None,
    data_referencia: date | str | None = None,
    banco: Path | None = None,
) -> RelatorioQualidade:
    """Valida e lê os 8 arquivos de ``origem`` em blocos, convertendo os tipos.

    Levanta ``ErroValidacaoCarga`` antes de ler qualquer linha se faltar arquivo ou coluna.
    O arquivo de tradução das categorias é opcional (Req 27.11): vale ``arquivo_traducao`` ou,
    se omitido, o ``product_category_name_translation.csv`` de ``origem``, quando existir.
    ``data_referencia`` é o parâmetro de configuração (Req 27.9). Sem ele, vale a data máxima
    de ``order_purchase_timestamp``. Um parâmetro inválido interrompe a carga antes da leitura.
    Com ``banco``, grava o resultado no DuckDB de forma idempotente e atômica (Req 27.12).
    Devolve o Relatorio_Qualidade.
    """
    if isinstance(data_referencia, str):
        data_referencia = parse_data_referencia(data_referencia)
    caminhos = validar_arquivos(origem)
    traducao = ler_traducao(arquivo_traducao or localizar_traducao(origem))
    con: duckdb.DuckDBPyConnection | None = None
    if banco is not None:
        banco.parent.mkdir(parents=True, exist_ok=True)
        con = duckdb.connect(str(banco))
    try:
        if con is not None:
            con.execute("BEGIN TRANSACTION")
        relatorio = _ler_e_gravar(caminhos, tamanho_bloco, traducao, data_referencia, con)
        if con is not None:
            _gravar_relatorio(con, relatorio)
            criar_derivadas(con)  # rota_pedido e visões (Req 6.1, 10.4)
            relatorio.linhas_base = registrar_linhas_base(con)  # Req 25.19
            con.execute("COMMIT")
    except BaseException:
        if con is not None:
            with suppress(duckdb.Error):
                con.execute("ROLLBACK")
        raise
    finally:
        if con is not None:
            con.close()
    return relatorio


def _ler_e_gravar(
    caminhos: Mapping[str, Path],
    tamanho_bloco: int,
    traducao: Mapping[str, str],
    data_referencia: date | None,
    con: duckdb.DuckDBPyConnection | None,
) -> RelatorioQualidade:
    relatorio = RelatorioQualidade()
    maxima = MaximaCompra()
    verificador = VerificadorQualidade()
    construtor = ConstrutorCategorias()
    for tabela, caminho in caminhos.items():
        appender = None
        if con is not None:
            _recriar(con, tabela, _ddl_original(tabela))
            appender = con.appender(tabela)
        for bloco in ler_blocos(caminho, tabela, relatorio, tamanho_bloco):
            verificador.observar(tabela, bloco)
            if tabela == "products":
                construtor.observar(bloco)
            elif tabela == "orders":
                maxima.observar(bloco)
            if appender is not None:
                appender.append_rows(bloco)
        if appender is not None:
            appender.flush()
    relatorio.qualidade = verificador.resultado()
    relatorio.categorias = construtor.resultado(traducao, ler_nomes())
    relatorio.data_referencia = resolver_data_referencia(data_referencia, maxima.valor)
    return relatorio


def formatar_relatorio(relatorio: RelatorioQualidade) -> str:
    """Texto pt-BR com as contagens por tabela."""
    linhas = [f"{'tabela':<16}{'lidas':>10}{'aceitas':>10}{'rejeitadas':>12}{'falhas':>8}"]
    for r in relatorio.tabelas.values():
        linhas.append(
            f"{r.tabela:<16}{r.linhas_lidas:>10}{r.linhas_aceitas:>10}"
            f"{r.linhas_rejeitadas:>12}{r.falhas_conversao:>8}"
        )
    total = sum(r.linhas_aceitas for r in relatorio.tabelas.values())
    linhas.append(f"Total de linhas aceitas: {total}")
    normalizados = [r for r in relatorio.tabelas.values() if r.campos_normalizados]
    if normalizados:
        detalhe = ", ".join(f"{r.tabela}: {r.campos_normalizados}" for r in normalizados)
        linhas.append(f"Quebras de linha normalizadas para LF em texto livre (campos): {detalhe}")
    if relatorio.falhas:
        linhas.append(f"Falhas de conversão (valores gravados como NULL): {len(relatorio.falhas)}")
    dr = relatorio.data_referencia
    if dr is None:
        linhas.append("Data_Referencia: não definida (sem parâmetro e sem pedidos)")
    else:
        regra = "parâmetro" if dr.origem == "parametro" else "máximo de order_purchase_timestamp"
        linhas.append(f"Data_Referencia: {dr} ({regra})")
    nulos = [
        f"  {r.tabela}.{coluna}: {n}"
        for r in relatorio.tabelas.values()
        for coluna, n in r.nulos_por_coluna.items()
        if n
    ]
    linhas.append("Nulos por campo (só colunas com ao menos um nulo):")
    linhas.extend(nulos or ["  nenhum"])
    if relatorio.qualidade is not None:
        linhas.extend(formatar_qualidade(relatorio.qualidade))
    if relatorio.categorias is not None:
        linhas.extend(formatar_categorias(relatorio.categorias))
    if relatorio.linhas_base:
        linhas.extend(formatar_linhas_base(relatorio.linhas_base))
    return "\n".join(linhas)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m olist.dados.carga_csv",
        description=(
            "Valida e lê os 8 CSVs do Dataset_Olist, mostra o Relatorio_Qualidade e, com "
            "--banco, grava no DuckDB."
        ),
    )
    parser.add_argument("--origem", type=Path, default=Path("Database_Olist"))
    parser.add_argument("--bloco", type=int, default=TAMANHO_BLOCO_PADRAO, help="linhas por bloco")
    parser.add_argument(
        "--traducao",
        type=Path,
        default=None,
        help="CSV de tradução das categorias (padrão: o da pasta de origem, se existir)",
    )
    parser.add_argument(
        "--data-referencia",
        default=None,
        metavar="AAAA-MM-DD",
        help="Data_Referencia (padrão: máximo de order_purchase_timestamp)",
    )
    parser.add_argument(
        "--banco",
        type=Path,
        default=None,
        help="arquivo DuckDB onde gravar (padrão: só lê e mostra o relatório)",
    )
    args = parser.parse_args(argv)
    for fluxo in (sys.stdout, sys.stderr):
        if isinstance(fluxo, io.TextIOWrapper):  # saída em UTF-8 também no PowerShell
            fluxo.reconfigure(encoding="utf-8")
    try:
        relatorio = carregar(
            args.origem, args.bloco, args.traducao, args.data_referencia, args.banco
        )
    except (ErroValidacaoCarga, ErroTraducao, ErroDataReferencia) as e:
        print(e, file=sys.stderr)
        return 1
    print(formatar_relatorio(relatorio))
    if args.banco is not None:
        print(f"Banco gravado: {args.banco}")
        print(f"Impressão digital do conteúdo: {impressao_digital_arquivo(args.banco)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
