"""Carga_CSV: validação, leitura em blocos e conversão de tipos (Req 27.1 a 27.5, 24.1, 24.8).

Validação (Req 27.2): a carga só começa se os oito arquivos existem e têm todas as colunas
esperadas. Se algo faltar, ``validar_arquivos`` levanta ``ErroValidacaoCarga`` com todos os
problemas encontrados (arquivo e colunas), e nada é lido ou gravado.

Leitura (Req 24.8, 27.3 a 27.5): ``ler_blocos`` lê o CSV em blocos de linhas, sem carregar o
arquivo inteiro (o geolocation tem cerca de 58 MB), converte os tipos com ``olist.dados.tipos``
e anota no ``RelatorioQualidade`` as linhas lidas, aceitas e rejeitadas, os nulos por campo e
cada falha de conversão. Falha de conversão grava NULL e a linha continua aceita. Linha com
número de campos diferente do cabeçalho é rejeitada. A gravação no banco é da tarefa 4.6.

Os nomes de coluna são os originais do Dataset_Olist, inclusive a grafia
``lenght`` de ``product_name_lenght`` e ``product_description_lenght`` (Req 3.13).
"""

from __future__ import annotations

import argparse
import csv
import io
import sys
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Final

from olist.dados.categoria_canonica import (
    ConstrutorCategorias,
    ErroTraducao,
    TabelaCategorias,
    formatar_categorias,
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
from olist.dados.qualidade import ResultadoQualidade, VerificadorQualidade, formatar_qualidade
from olist.dados.tipos import COLUNAS_TIPADAS, ErroConversao, Tipo, Valor, converter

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


@dataclass
class RelatorioQualidade:
    """Estrutura parcial do Relatorio_Qualidade. As tarefas 4.4 a 4.6 acrescentam o resto."""

    tabelas: dict[str, ResumoTabela] = field(default_factory=dict)
    falhas: list[FalhaConversao] = field(default_factory=list)
    #: órfãos, pedidos inconsistentes e datas nulas (Req 27.6, 27.8, 6.9)
    qualidade: ResultadoQualidade | None = None
    #: sinonímia da Categoria_Canonica e produtos sem categoria (Req 27.10, 27.11)
    categorias: TabelaCategorias | None = None
    #: parâmetro ou máximo de order_purchase_timestamp; None se não há nem um nem outro (Req 27.9)
    data_referencia: DataReferencia | None = None

    def resumo(self, tabela: str) -> ResumoTabela:
        if tabela not in self.tabelas:
            self.tabelas[tabela] = ResumoTabela(tabela)
        return self.tabelas[tabela]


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


def carregar(
    origem: Path,
    tamanho_bloco: int = TAMANHO_BLOCO_PADRAO,
    arquivo_traducao: Path | None = None,
    data_referencia: date | str | None = None,
) -> RelatorioQualidade:
    """Valida e lê os 8 arquivos de ``origem`` em blocos, convertendo os tipos.

    Levanta ``ErroValidacaoCarga`` antes de ler qualquer linha se faltar arquivo ou coluna.
    O arquivo de tradução das categorias é opcional (Req 27.11): vale ``arquivo_traducao`` ou,
    se omitido, o ``product_category_name_translation.csv`` de ``origem``, quando existir.
    ``data_referencia`` é o parâmetro de configuração (Req 27.9). Sem ele, vale a data máxima
    de ``order_purchase_timestamp``. Um parâmetro inválido interrompe a carga antes da leitura.
    Devolve o relatório com as contagens. Os blocos são descartados aqui; a gravação no
    banco é da tarefa 4.6.
    """
    if isinstance(data_referencia, str):
        data_referencia = parse_data_referencia(data_referencia)
    caminhos = validar_arquivos(origem)
    relatorio = RelatorioQualidade()
    maxima = MaximaCompra()
    verificador = VerificadorQualidade()
    construtor = ConstrutorCategorias()
    for tabela, caminho in caminhos.items():
        for bloco in ler_blocos(caminho, tabela, relatorio, tamanho_bloco):
            verificador.observar(tabela, bloco)
            if tabela == "products":
                construtor.observar(bloco)
            elif tabela == "orders":
                maxima.observar(bloco)
    relatorio.qualidade = verificador.resultado()
    traducao = ler_traducao(arquivo_traducao or localizar_traducao(origem))
    relatorio.categorias = construtor.resultado(traducao)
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
    if relatorio.falhas:
        linhas.append(f"Falhas de conversão (valores gravados como NULL): {len(relatorio.falhas)}")
    dr = relatorio.data_referencia
    if dr is None:
        linhas.append("Data_Referencia: não definida (sem parâmetro e sem pedidos)")
    else:
        regra = "parâmetro" if dr.origem == "parametro" else "máximo de order_purchase_timestamp"
        linhas.append(f"Data_Referencia: {dr} ({regra})")
    if relatorio.qualidade is not None:
        linhas.extend(formatar_qualidade(relatorio.qualidade))
    if relatorio.categorias is not None:
        linhas.extend(formatar_categorias(relatorio.categorias))
    return "\n".join(linhas)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m olist.dados.carga_csv",
        description="Valida e lê os 8 CSVs do Dataset_Olist e mostra as contagens por tabela.",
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
    args = parser.parse_args(argv)
    for fluxo in (sys.stdout, sys.stderr):
        if isinstance(fluxo, io.TextIOWrapper):  # saída em UTF-8 também no PowerShell
            fluxo.reconfigure(encoding="utf-8")
    try:
        relatorio = carregar(args.origem, args.bloco, args.traducao, args.data_referencia)
    except (ErroValidacaoCarga, ErroTraducao, ErroDataReferencia) as e:
        print(e, file=sys.stderr)
        return 1
    print(formatar_relatorio(relatorio))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
