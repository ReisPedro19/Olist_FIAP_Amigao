"""Testes de propriedade da Carga_CSV: Properties 30, 31, 32 e 33 (Req 27.3, 27.4, 27.5, 27.8,
27.10, 27.12, 27.13, 3.3).

Property 30: os testes de ``converter`` (valor isolado) ficam em
``tests/dados/test_conversao_tipos.py`` (tarefa 4.2). Aqui a propriedade sobe para a
leitura de arquivos inteiros, com ``ler_blocos``, em todas as colunas das oito tabelas, e
confere as nulidades e o Relatorio_Qualidade.

Tudo roda em arquivos temporários, sem rede e sem relógio.
"""

from __future__ import annotations

import tempfile
from collections import Counter
from pathlib import Path

import duckdb
from hypothesis import example, given, settings
from hypothesis import strategies as st

from olist.dados.carga_csv import (
    ARQUIVOS,
    COLUNAS_TEXTO_LIVRE_CARGA,
    TABELAS_GRAVADAS,
    RelatorioQualidade,
    carregar,
    impressao_digital_arquivo,
    ler_blocos,
    normalizar_quebras_de_linha,
)
from olist.dados.categoria_canonica import normalizar_categoria
from olist.dados.tipos import COLUNAS_TIPADAS, Tipo, Valor
from tests.geradores.carga_csv import (
    Celula,
    celula_valida,
    escrever_origem,
    linhas_brutas,
    linhas_validas,
    nomes_categoria,
    renderizar_csv,
)

_TABELAS = tuple(ARQUIVOS)
_INVALIDOS = (
    "abc",
    "1,5",
    "2017-13-45 00:00:00",
    "NaN",
    "12abc",
)  # inválidos em todo tipo não textual


def _ler_tabelas(banco: Path, tabelas: tuple[str, ...]) -> dict[str, list[tuple[object, ...]]]:
    con = duckdb.connect(str(banco), read_only=True)
    try:
        return {t: con.execute(f'SELECT * FROM "{t}"').fetchall() for t in tabelas}
    finally:
        con.close()


def _ordenadas(linhas: list[tuple[object, ...]]) -> list[tuple[object, ...]]:
    return sorted(linhas, key=repr)


# ----------------------------------------------------------------------------- Property 30


@st.composite
def _tabela_com_invalidos(draw: st.DrawFn) -> tuple[str, list[tuple[tuple[str, Valor, bool], ...]]]:
    """Tabela, e linhas de células (texto, valor esperado, é_inválida), misturando os três casos."""
    tabela = draw(st.sampled_from(_TABELAS))
    celulas = []
    for _, tipo in COLUNAS_TIPADAS[tabela]:
        valida = celula_valida(tipo, sem_quebra_de_linha=True).map(lambda c: (c[0], c[1], False))
        if tipo is Tipo.TEXTO:
            celulas.append(valida)  # texto nunca é inválido
        else:
            invalida = st.sampled_from(_INVALIDOS).map(lambda t: (t, None, True))
            celulas.append(st.one_of(valida, valida, invalida))
    linhas = draw(st.lists(st.tuples(*celulas), max_size=6))
    return tabela, linhas


@settings(max_examples=100)
@given(dados=_tabela_com_invalidos(), tamanho_bloco=st.integers(min_value=1, max_value=4))
def test_property_30_conversao_de_tipos_na_leitura_do_arquivo(
    dados: tuple[str, list[tuple[tuple[str, Valor, bool], ...]]], tamanho_bloco: int
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 30: valores válidos viram o tipo certo,
    vazios viram nulos, e os não convertíveis viram nulos e entram no Relatorio_Qualidade.

    Complementa ``test_conversao_tipos.py`` (4.2), que testa ``converter`` valor a valor.
    """
    tabela, linhas = dados
    colunas = COLUNAS_TIPADAS[tabela]
    with tempfile.TemporaryDirectory() as pasta:
        caminho = Path(pasta) / ARQUIVOS[tabela]
        texto = renderizar_csv(
            tuple(n for n, _ in colunas), [tuple(c[0] for c in linha) for linha in linhas]
        )
        caminho.write_text(texto, encoding="utf-8", newline="")
        relatorio = RelatorioQualidade()
        lidas = [
            ln for bloco in ler_blocos(caminho, tabela, relatorio, tamanho_bloco) for ln in bloco
        ]

    assert lidas == [tuple(c[1] for c in linha) for linha in linhas]
    for linha, convertida in zip(linhas, lidas, strict=True):
        for (_, esperado, _), (_, tipo), valor in zip(linha, colunas, convertida, strict=True):
            if esperado is not None:
                assert type(valor) is type(esperado)  # o tipo certo, sem texto no lugar de número
            assert tipo is not Tipo.TEXTO or valor is None or isinstance(valor, str)

    esperadas = {
        (i + 2, colunas[j][0], linha[j][0])  # o cabeçalho é a linha 1
        for i, linha in enumerate(linhas)
        for j in range(len(colunas))
        if linha[j][2]
    }
    assert {(f.linha_arquivo, f.coluna, f.valor) for f in relatorio.falhas} == esperadas
    assert len(relatorio.falhas) == len(esperadas)
    resumo = relatorio.tabelas[tabela]
    assert (resumo.linhas_lidas, resumo.linhas_aceitas, resumo.linhas_rejeitadas) == (
        len(linhas),
        len(linhas),
        0,
    )
    assert resumo.falhas_conversao == len(esperadas)
    for j, (nome, _) in enumerate(colunas):
        assert resumo.nulos_por_coluna[nome] == sum(1 for ln in lidas if ln[j] is None)


# Regressões da Property 30 (Req 27.5): valor recusado pelo DuckDB vira NULL e não derruba a carga.
def test_property_30_inteiro_fora_do_int32_vira_nulo_e_falha_registrada(tmp_path: Path) -> None:
    """Feature: olist-ai-agents-marketplace, Property 30: valor não convertível vira nulo."""
    escrever_origem(tmp_path, {"order_payments": [("o1", "1", "boleto", "3000000000", "10.00")]})
    relatorio = carregar(tmp_path, banco=tmp_path / "o.duckdb")
    assert relatorio.tabelas["order_payments"].falhas_conversao == 1


def test_property_30_decimal_que_estoura_ao_arredondar_vira_nulo(tmp_path: Path) -> None:
    """Feature: olist-ai-agents-marketplace, Property 30: valor não convertível vira nulo."""
    escrever_origem(tmp_path, {"order_payments": [("o1", "1", "boleto", "1", "9999999999.995")]})
    relatorio = carregar(tmp_path, banco=tmp_path / "o.duckdb")
    assert relatorio.tabelas["order_payments"].falhas_conversao == 1


# ----------------------------------------------------------------------------- Property 31


@st.composite
def _arquivos_validos(draw: st.DrawFn) -> dict[str, list[tuple[Celula, ...]]]:
    return {t: draw(linhas_validas(t)) for t in _TABELAS}


@settings(max_examples=100)
@given(arquivos=_arquivos_validos())
def test_property_31_round_trip_csv_e_banco(arquivos: dict[str, list[tuple[Celula, ...]]]) -> None:
    """Feature: olist-ai-agents-marketplace, Property 31: ler o CSV, gravar no banco e reler
    produz valores equivalentes, nos oito arquivos."""
    with tempfile.TemporaryDirectory() as pasta:
        origem = Path(pasta)
        escrever_origem(
            origem, {t: [tuple(c[0] for c in ln) for ln in ls] for t, ls in arquivos.items()}
        )
        carregar(origem, banco=origem / "o.duckdb", tamanho_bloco=3)
        relidas = _ler_tabelas(origem / "o.duckdb", _TABELAS)
    for tabela, linhas in arquivos.items():
        livres = COLUNAS_TEXTO_LIVRE_CARGA.get(tabela, frozenset())
        nomes = [n for n, _ in COLUNAS_TIPADAS[tabela]]
        # Equivalente, não idêntico: no texto livre ``\r\n`` e ``\r`` voltam como ``\n`` (#308).
        esperadas = [
            tuple(
                normalizar_quebras_de_linha(c[1])
                if nome in livres and isinstance(c[1], str)
                else c[1]
                for nome, c in zip(nomes, ln, strict=True)
            )
            for ln in linhas
        ]
        assert relidas[tabela] == esperadas, tabela
        for linha in relidas[tabela]:  # o tipo lido é o tipo gravado, não só valor igual
            for valor, (_, tipo) in zip(linha, COLUNAS_TIPADAS[tabela], strict=True):
                assert valor is None or type(valor) is _TIPO_PYTHON[tipo]


_TIPO_PYTHON: dict[Tipo, type] = {
    Tipo.TEXTO: str,
    Tipo.INTEIRO: int,
    Tipo.DOUBLE: float,
    Tipo.DECIMAL: __import__("decimal").Decimal,
    Tipo.TIMESTAMP: __import__("datetime").datetime,
}


# ----------------------------------------------------------------------------- Property 32


@st.composite
def _conjunto_de_arquivos(draw: st.DrawFn) -> dict[str, list[tuple[str, ...]]]:
    return {t: draw(linhas_brutas(t)) for t in _TABELAS}


@settings(max_examples=100)
@given(
    arquivos=_conjunto_de_arquivos(),
    bloco_a=st.integers(min_value=1, max_value=3),
    bloco_b=st.integers(min_value=1, max_value=3),
    com_traducao=st.booleans(),
)
def test_property_32_carga_duas_vezes_da_o_mesmo_conteudo(
    arquivos: dict[str, list[tuple[str, ...]]], bloco_a: int, bloco_b: int, com_traducao: bool
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 32: executar a Carga_CSV duas vezes
    produz o mesmo conteúdo no schema (também em relação a um banco novo)."""
    with tempfile.TemporaryDirectory() as pasta:
        raiz = Path(pasta)
        origem = raiz / "csv"
        origem.mkdir()
        escrever_origem(origem, arquivos)
        traducao = None
        if com_traducao:
            traducao = raiz / "traducao.csv"
            traducao.write_text(
                "product_category_name,product_category_name_english\npcs,computers\n",
                encoding="utf-8",
            )
        banco = raiz / "duas.duckdb"
        carregar(origem, bloco_a, traducao, banco=banco)
        primeira = _ler_tabelas(banco, TABELAS_GRAVADAS)
        digital = impressao_digital_arquivo(banco)
        carregar(origem, bloco_b, traducao, banco=banco)
        segunda = _ler_tabelas(banco, TABELAS_GRAVADAS)
        carregar(origem, bloco_a, traducao, banco=raiz / "nova.duckdb")
        nova = _ler_tabelas(raiz / "nova.duckdb", TABELAS_GRAVADAS)
        assert (
            impressao_digital_arquivo(banco)
            == digital
            == impressao_digital_arquivo(raiz / "nova.duckdb")
        )
    for tabela in TABELAS_GRAVADAS:
        assert _ordenadas(segunda[tabela]) == _ordenadas(primeira[tabela]), tabela
        assert _ordenadas(nova[tabela]) == _ordenadas(primeira[tabela]), tabela
    for tabela in _TABELAS:  # a carga não acumula linhas: a contagem é a do arquivo
        assert len(segunda[tabela]) == len(arquivos[tabela])


# ----------------------------------------------------------------------------- Property 33

_PEDIDO = [n for n, _ in COLUNAS_TIPADAS["orders"]]
_momento = st.one_of(
    st.none(),
    st.datetimes(
        min_value=__import__("datetime").datetime(2018, 1, 1),
        max_value=__import__("datetime").datetime(2018, 1, 3),
    ).map(lambda d: d.replace(microsecond=0)),
)


@settings(max_examples=100)
@given(
    datas=st.lists(st.tuples(_momento, _momento), max_size=8),
    bloco=st.integers(min_value=1, max_value=3),
)
@example(datas=[(None, None)], bloco=1)
def test_property_33_pedido_com_entrega_antes_da_compra_e_marcado_inconsistente(
    datas: list[tuple[object, object]], bloco: int
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 33: todo pedido com entrega anterior à
    compra é marcado como inconsistente e fica fora dos cálculos de prazo."""
    fmt = "%Y-%m-%d %H:%M:%S"
    linhas = []
    esperados = []
    for i, (compra, entrega) in enumerate(datas):
        oid = f"o{i:02d}"
        texto = lambda d: "" if d is None else d.strftime(fmt)  # type: ignore[attr-defined]  # noqa: E731
        linhas.append((oid, "c1", "delivered", texto(compra), "", "", texto(entrega), ""))
        if compra is not None and entrega is not None and entrega < compra:  # type: ignore[operator]
            esperados.append(oid)
    with tempfile.TemporaryDirectory() as pasta:
        origem = Path(pasta)
        escrever_origem(origem, {"orders": linhas})
        relatorio = carregar(origem, bloco, banco=origem / "o.duckdb")
        con = duckdb.connect(str(origem / "o.duckdb"), read_only=True)
        try:
            marcados = [
                r[0]
                for r in con.execute(
                    "SELECT order_id FROM qualidade_pedido_inconsistente"
                ).fetchall()
            ]
            total = con.execute("SELECT count(*) FROM orders").fetchone()
            no_relatorio = con.execute(
                "SELECT inconsistentes FROM qualidade_relatorio WHERE arquivo = ?",
                [ARQUIVOS["orders"]],
            ).fetchone()
            # pedidos que entram no cálculo de prazo: os que não estão marcados
            prazo = con.execute(
                "SELECT order_id, order_purchase_timestamp, "
                "order_delivered_customer_date FROM orders "
                "WHERE order_delivered_customer_date IS NOT NULL "
                "AND order_id NOT IN (SELECT order_id FROM qualidade_pedido_inconsistente)"
            ).fetchall()
        finally:
            con.close()
    assert relatorio.qualidade is not None
    assert list(relatorio.qualidade.pedidos_inconsistentes) == sorted(esperados)
    assert sorted(marcados) == sorted(esperados)
    assert no_relatorio == (len(esperados),)
    assert total == (len(datas),)  # o pedido é marcado, e não apagado
    assert all(compra is None or entrega >= compra for _, compra, entrega in prazo)


@settings(max_examples=100)
@given(
    nomes=st.lists(nomes_categoria, max_size=8),
    ordem=st.randoms(use_true_random=False),
    bloco=st.integers(min_value=1, max_value=3),
)
@example(nomes=["Cama Mesa Banho", "cama_mesa_banho", "CAMA-MESA-BANHO"], ordem=None, bloco=1)
def test_property_33_categoria_canonica_e_estavel(
    nomes: list[str], ordem: object, bloco: int
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 33: para qualquer product_category_name,
    a sinonímia mapeia o valor para uma Categoria_Canonica estável."""

    def tabela_de(valores: list[str]):
        with tempfile.TemporaryDirectory() as pasta:
            origem = Path(pasta)
            produtos = [
                (f"p{i}", nome, "", "", "", "", "", "", "") for i, nome in enumerate(valores)
            ]
            escrever_origem(origem, {"products": produtos})
            relatorio = carregar(origem, bloco, banco=origem / "o.duckdb")
            banco = _ler_tabelas(origem / "o.duckdb", ("categoria_canonica",))["categoria_canonica"]
        assert relatorio.categorias is not None
        return relatorio.categorias, banco

    tabela, no_banco = tabela_de(nomes)
    embaralhados = list(nomes)
    if ordem is not None:
        ordem.shuffle(embaralhados)  # type: ignore[attr-defined]
    outra, _ = tabela_de(embaralhados)

    assert outra.entradas == tabela.entradas  # a ordem das linhas não muda o mapeamento
    assert _ordenadas(no_banco) == _ordenadas(
        [
            (
                e.categoria_canonica,
                e.product_category_name,
                e.traducao_en,
                e.origem,
                e.nome_exibicao,
            )
            for e in tabela.entradas
        ]
    )
    mapeadas = {e.product_category_name: e.categoria_canonica for e in tabela.entradas}
    assert len(mapeadas) == len(tabela.entradas)  # cada valor tem uma só Categoria_Canonica
    for valor in set(nomes):
        esperada = normalizar_categoria(valor)
        canonica = tabela.mapear(valor)
        assert canonica == esperada
        if esperada is None:
            continue
        assert mapeadas[valor] == canonica
        assert tabela.mapear(canonica) == canonica  # estável: a canônica mapeia para si mesma
        assert tabela.mapear(f"  {valor} ") == canonica  # espaços nas pontas
        assert tabela.mapear(valor.replace("_", "-")) == canonica  # separador
    nulas = [n for n in nomes if normalizar_categoria(n) is None]
    assert tabela.produtos_categoria_nula == len(nulas)
    assert Counter(e.product_category_name for e in tabela.entradas) == Counter(
        {n for n in nomes if normalizar_categoria(n) is not None}
    )
