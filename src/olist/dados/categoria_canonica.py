"""Categoria_Canonica e tabela de sinonímia (Req 27.10, 27.11, 3.3, 3.12).

A tabela é derivada dos valores distintos de ``product_category_name`` (Req 27.10). Cada
valor do dataset vira uma linha ``(categoria_canonica, product_category_name, traducao_en,
origem)`` e a Categoria_Canonica é a forma normalizada do valor: sem acento, em minúsculas,
com qualquer sequência de caracteres não alfanuméricos trocada por ``_``. Valores que só
diferem por caixa, acento, espaço ou separador são sinônimos e caem na mesma
Categoria_Canonica. A função é pura e idempotente, então o mapeamento é estável: o mesmo
valor gera sempre a mesma Categoria_Canonica, em qualquer carga.

O arquivo ``product_category_name_translation.csv`` é opcional (Req 27.11). Quando existe,
associa a tradução em inglês a cada Categoria_Canonica. Quando não existe, ``traducao_en``
fica nula.

O nome de exibição (gate 6.6, A-07) é só apresentação: a Categoria_Canonica continua sendo a
chave. A fonte única é ``config/categorias_nome.yaml``. Código sem nome no arquivo cai no
fallback determinístico de ``nome_exibicao_padrao``.

``mapear`` é a consulta do Normalizador (Req 3.3): devolve a Categoria_Canonica de uma
categoria informada, ou ``None`` quando não há mapeamento (``categoria_nao_mapeada``, Req 3.4).
"""

from __future__ import annotations

import csv
import re
import threading
import unicodedata
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

import yaml

from olist.dados.tipos import COLUNAS_TIPADAS, Valor

ARQUIVO_TRADUCAO: Final = "product_category_name_translation.csv"
COLUNA_PT: Final = "product_category_name"
COLUNA_EN: Final = "product_category_name_english"
ORIGEM_DATASET: Final = "dataset_olist"

CAMINHO_NOMES: Final = Path("config/categorias_nome.yaml")

_RE_SEPARADOR: Final = re.compile(r"[^a-z0-9]+")
_INDICE_CATEGORIA: Final = [n for n, _ in COLUNAS_TIPADAS["products"]].index(COLUNA_PT)


class ErroTraducao(ValueError):
    """O arquivo de tradução foi fornecido, mas não tem as colunas esperadas."""


class ErroNomes(ValueError):
    """``categorias_nome.yaml`` existe, mas não tem o formato esperado."""


def nome_exibicao_padrao(categoria_canonica: str) -> str:
    """Fallback determinístico: ``_`` vira espaço e a primeira letra fica maiúscula.

    >>> nome_exibicao_padrao("cama_mesa_banho")
    'Cama mesa banho'
    """
    texto = " ".join(p for p in categoria_canonica.replace("_", " ").split())
    return texto[:1].upper() + texto[1:]


def ler_nomes(caminho: Path | None = None) -> dict[str, str]:
    """Lê ``categoria_canonica -> nome de exibição``. Sem arquivo, devolve ``{}``.

    Nome vazio ou que não seja texto reprova o arquivo, para o seller nunca ver um nome em branco.
    """
    caminho = CAMINHO_NOMES if caminho is None else caminho
    if not caminho.is_file():
        return {}
    bruto = yaml.safe_load(caminho.read_text(encoding="utf-8"))
    nomes = bruto.get("nomes") if isinstance(bruto, dict) else None
    if not isinstance(nomes, dict):
        raise ErroNomes(f"{caminho.name}: falta o mapa `nomes`")
    saida: dict[str, str] = {}
    for codigo, nome in nomes.items():
        if not isinstance(codigo, str) or not isinstance(nome, str) or not nome.strip():
            raise ErroNomes(f"{caminho.name}: nome inválido para {codigo!r}")
        saida[codigo] = nome.strip()
    return saida


def nome_exibicao(categoria_canonica: str, nomes: Mapping[str, str] | None = None) -> str:
    """Nome de exibição da Categoria_Canonica: o do dicionário ou o fallback (A-07)."""
    nome = (nomes or {}).get(categoria_canonica, "").strip()
    return nome or nome_exibicao_padrao(categoria_canonica)


def normalizar_categoria(texto: str | None) -> str | None:
    """Forma canônica de um nome de categoria, ou ``None`` se não sobra nenhum caractere útil.

    >>> normalizar_categoria("  Cama, Mesa & Banho ")
    'cama_mesa_banho'
    """
    if texto is None:
        return None
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    forma = _RE_SEPARADOR.sub("_", sem_acento.lower()).strip("_")
    return forma or None


@dataclass(frozen=True)
class EntradaCategoria:
    """Uma linha da tabela ``categoria_canonica`` (design, "Tabelas derivadas")."""

    categoria_canonica: str
    product_category_name: str  # valor original do dataset, que é o sinônimo
    traducao_en: str | None
    origem: str = ORIGEM_DATASET
    nome_exibicao: str = ""  # vazio vira o fallback em __post_init__ (A-07)

    def __post_init__(self) -> None:
        if not self.nome_exibicao.strip():
            object.__setattr__(self, "nome_exibicao", nome_exibicao_padrao(self.categoria_canonica))


@dataclass(frozen=True)
class TabelaCategorias:
    """Sinonímia derivada do dataset, com a contagem de produtos sem categoria (Req 27.10)."""

    entradas: tuple[EntradaCategoria, ...]
    produtos_categoria_nula: int
    traducao_fornecida: bool = False
    _indice: Mapping[str, str] = field(default_factory=dict, repr=False, compare=False)

    def __post_init__(self) -> None:
        indice: dict[str, str] = {}
        for e in self.entradas:
            indice[e.categoria_canonica] = e.categoria_canonica
        for e in self.entradas:  # a tradução entra depois, para o português nunca perder
            chave = normalizar_categoria(e.traducao_en)
            if chave is not None:
                indice.setdefault(chave, e.categoria_canonica)
        object.__setattr__(self, "_indice", indice)

    @property
    def categorias(self) -> tuple[str, ...]:
        """Categorias_Canonicas distintas, em ordem alfabética."""
        return tuple(sorted({e.categoria_canonica for e in self.entradas}))

    @property
    def com_traducao(self) -> int:
        """Quantas Categorias_Canonicas têm tradução em inglês."""
        return len({e.categoria_canonica for e in self.entradas if e.traducao_en is not None})

    def mapear(self, informada: str | None) -> str | None:
        """Categoria_Canonica da categoria informada, ou ``None`` sem mapeamento (Req 3.3, 3.4)."""
        chave = normalizar_categoria(informada)
        return None if chave is None else self._indice.get(chave)


@dataclass
class ConstrutorCategorias:
    """Acumula os valores de ``product_category_name`` bloco a bloco."""

    _valores: set[str] = field(default_factory=set, init=False)
    _nulas: int = field(default=0, init=False)

    def observar(self, bloco: Sequence[tuple[Valor, ...]]) -> None:
        """Registra um bloco da tabela ``products``.

        Valor nulo, vazio ou sem nenhum caractere alfanumérico conta como categoria nula.
        """
        for linha in bloco:
            valor = linha[_INDICE_CATEGORIA]
            if isinstance(valor, str) and normalizar_categoria(valor) is not None:
                self._valores.add(valor)
            else:
                self._nulas += 1

    def resultado(
        self,
        traducao: Mapping[str, str] | None = None,
        nomes: Mapping[str, str] | None = None,
    ) -> TabelaCategorias:
        """Monta a tabela. ``traducao`` mapeia a categoria normalizada para o nome em inglês.

        ``nomes`` mapeia a Categoria_Canonica para o nome de exibição (A-07).
        """
        traducao = traducao or {}
        entradas: list[EntradaCategoria] = []
        for valor in sorted(self._valores):
            canonica = normalizar_categoria(valor)
            assert canonica is not None  # garantido por ``observar``
            entradas.append(
                EntradaCategoria(
                    canonica,
                    valor,
                    traducao.get(canonica),
                    nome_exibicao=nome_exibicao(canonica, nomes),
                )
            )
        entradas.sort(key=lambda e: (e.categoria_canonica, e.product_category_name))
        return TabelaCategorias(
            entradas=tuple(entradas),
            produtos_categoria_nula=self._nulas,
            traducao_fornecida=bool(traducao),
        )


def localizar_traducao(origem: Path) -> Path | None:
    """O arquivo de tradução em ``origem``, se existir (Req 27.11)."""
    caminho = origem / ARQUIVO_TRADUCAO
    return caminho if caminho.is_file() else None


def ler_traducao(caminho: Path | None) -> dict[str, str]:
    """Lê o arquivo de tradução e devolve ``categoria normalizada -> nome em inglês``.

    Sem arquivo (``None``), devolve um dicionário vazio. Se duas linhas normalizam para a
    mesma categoria, vale a primeira. Linhas sem um dos dois nomes são ignoradas.
    """
    if caminho is None:
        return {}
    with caminho.open("r", encoding="utf-8-sig", newline="") as f:
        leitor = csv.DictReader(f)
        faltantes = [c for c in (COLUNA_PT, COLUNA_EN) if c not in (leitor.fieldnames or ())]
        if faltantes:
            raise ErroTraducao(f"{caminho.name}: colunas faltantes: {', '.join(faltantes)}")
        traducao: dict[str, str] = {}
        for linha in leitor:
            chave = normalizar_categoria(linha[COLUNA_PT])
            ingles = (linha[COLUNA_EN] or "").strip()
            if chave is not None and ingles:
                traducao.setdefault(chave, ingles)
    return traducao


def formatar_categorias(tabela: TabelaCategorias) -> list[str]:
    """Linhas em pt-BR para o texto do Relatorio_Qualidade."""
    linhas = [
        f"Categorias: {len(tabela.entradas)} valores distintos de product_category_name, "
        f"{len(tabela.categorias)} Categorias_Canonicas",
        f"Produtos com categoria nula: {tabela.produtos_categoria_nula}",
    ]
    if tabela.traducao_fornecida:
        linhas.append(
            f"Tradução para inglês: {tabela.com_traducao} de {len(tabela.categorias)} categorias"
        )
    else:
        linhas.append("Tradução para inglês: arquivo não fornecido")
    return linhas


def mapeador_preguicoso(
    carregar: Callable[[], Iterable[str | None]],
) -> Callable[[str | None], str | None]:
    """Mapeador (``mapear``) sobre as Categorias_Canonicas que ``carregar`` devolve.

    ``carregar`` roda na primeira chamada, uma só vez, e a falha dele não é memorizada. É o que a
    raiz de composição usa: ela não consulta o banco na subida, e o conjunto vem da visão
    ``v_amigao_produto`` pela porta de leitura. A informada passa por ``normalizar_categoria`` e só
    mapeia se estiver no conjunto (Req 3.3, 3.4).
    """
    trava = threading.Lock()
    conhecidas: list[frozenset[str]] = []

    def mapear(informada: str | None) -> str | None:
        with trava:
            if not conhecidas:
                conhecidas.append(frozenset(c for c in carregar() if c))
        chave = normalizar_categoria(informada)
        return chave if chave is not None and chave in conhecidas[0] else None

    return mapear
