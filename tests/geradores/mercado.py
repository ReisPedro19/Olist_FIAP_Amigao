"""Geradores do Modulo_Mercado (tarefa 18.10): configuração efetiva, linhas do SQL do S3 e perfil.

Cobrem as linhas "configuração", "datas" e "indicadores" da tabela "Geradores principais" do
design para o Mercado. Servem às Properties 22, 52 e 66 (``tests/propriedades/test_mercado.py`` e
``tests/propriedades/test_mercado_api.py``). Nenhum gerador lê a data atual nem abre rede, e nenhum
deles chama a produção para decidir o que sorteia: o oráculo fica no teste.

- ``valores_do_mercado``: a configuração efetiva real do Mercado (``config/agentes/mercado.yaml``
  sobre a Global), com piso, pesos, ``confianca_n_alta``, viés e limiares de sazonalidade
  sorteados, sempre dentro do domínio válido (pesos não negativos, com duas casas e soma 1). Os
  padrões (30; 0,5, 0,3 e 0,2; 200; 0,675, 2 e 1; 0,2 e 0,4) aparecem com peso maior.
- ``linhas_do_s3``: linhas da consulta ``mercado_concorrencia_ranking`` como o DuckDB as devolve
  (receitas em ``Decimal``). Os valores vêm de conjuntos pequenos, para empates de score, volume
  e concentração aparecerem com frequência (desempate alfabético do Req 16.7), e incluem
  ``n_amostra`` em volta do piso, concentração exatamente no limiar 27/40 e pares com métrica
  ausente (Req 16.21).
- ``cenarios_s3``: linhas, perfil do S2 (com mix sorteado, inclusive pares que não estão nas
  linhas) e configuração, numa Data_Referencia de ``datas_referencia``.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from fractions import Fraction
from typing import Any, Final

from hypothesis import strategies as st

from olist.agentes.mercado import s2_perfil_assinante as s2
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.heranca import resolver
from tests.geradores.datas import datas_referencia

#: Configuração efetiva real do Mercado, lida uma vez (sem rede, só arquivos do repositório).
CONJUNTO_BASE: Final = carregar_conjunto()
VALORES_MERCADO: Final[Mapping[str, Any]] = copy.deepcopy(
    dict(resolver(CONJUNTO_BASE, "mercado").valores)
)

CATEGORIAS: Final = ("beleza_saude", "cama_mesa_banho", "esporte_lazer", "moveis_decoracao")
UFS: Final = ("MG", "RJ", "SP")
#: Concentrações do topo 10%: 0, 1, a fronteira 27/40 (0,675) e os vizinhos 0,6749 e 0,6751.
CONCENTRACOES: Final = (
    Fraction(0),
    Fraction(1, 4),
    Fraction(1, 2),
    Fraction(6749, 10000),
    Fraction(27, 40),
    Fraction(6751, 10000),
    Fraction(3, 4),
    Fraction(1),
)
#: Com o limiar padrão, 3 em cada 4 pares sorteados não são ``baixa_concentracao``: assim o top 5
#: muitas vezes fica sem nenhum e a exposição mínima (Req 16.13) tem o que trocar.
_CONCENTRACOES_PONDERADAS: Final = (*CONCENTRACOES[:4], *CONCENTRACOES[4:] * 3)
#: Foco no viés: 1 em 5 abaixo do limiar padrão, quase sempre logo abaixo (0,6749 e 0,5).
_CONCENTRACOES_DO_VIES: Final = (
    Fraction(6749, 10000),
    Fraction(1, 2),
    *[c for c in CONCENTRACOES if c >= Fraction(27, 40)] * 2,
)
#: Campos de métrica do par. Um deles nulo tira o par do universo e do min-max (Req 16.21).
CAMPOS_DE_METRICA: Final = (
    "preco_p25",
    "preco_p75",
    "frete_total",
    "prazo_medio",
    "receita_topo",
    "receita_total",
)


@st.composite
def pesos_de_configuracao(draw: st.DrawFn) -> dict[str, float]:
    """``ranking.pesos`` válidos como o YAML os escreve: duas casas, não negativos, soma 1. Um
    terço das vezes o padrão, um terço sem peso no espaço (o par ``baixa_concentracao`` perde a
    vantagem no score e a exposição mínima precisa trocar) e um terço livre."""
    modo = draw(st.sampled_from(["padrao", "sem_espaco", "livre"]))
    if modo == "padrao":
        return {"demanda": 0.5, "espaco": 0.3, "concorrencia": 0.2}
    demanda = draw(st.integers(0, 100))
    espaco = 0 if modo == "sem_espaco" else draw(st.integers(0, 100 - demanda))
    return {
        "demanda": demanda / 100,
        "espaco": espaco / 100,
        "concorrencia": (100 - demanda - espaco) / 100,
    }


@st.composite
def valores_do_mercado(draw: st.DrawFn, *, foco_no_vies: bool = False) -> dict[str, Any]:
    """Configuração efetiva do Mercado com os Parametros_Calibraveis do S2 e do S3 sorteados.
    Com ``foco_no_vies``, limiar padrão e exposição mínima de 1 a 3 (a troca precisa acontecer)."""
    valores = copy.deepcopy(dict(VALORES_MERCADO))
    amostra = draw(st.sampled_from([30, 30, 30, 1, 60]))
    corte, exposicao = draw(
        st.tuples(st.integers(1, 3), st.integers(1, 3))
        if foco_no_vies
        else st.one_of(
            st.just((2, 1)),
            st.just((5, 0)),  # sem viés: o top 5 é o ranking puro
            st.tuples(st.integers(1, 5), st.integers(0, 5)),
        )
    )
    limiares = [0.675] if foco_no_vies else [0.675, 0.675, 0.0, 0.5, 0.75, 1.0]
    media, alta = draw(st.sampled_from([(0.2, 0.4), (0.2, 0.4), (0.1, 0.3), (0.25, 0.5)]))
    valores["limites"] = {**valores["limites"], "amostra_minima": amostra}
    valores["ranking"] = {
        **valores["ranking"],
        "pesos": draw(pesos_de_configuracao()),
        "confianca_n_alta": max(amostra, draw(st.sampled_from([200, 200, 31, 60, 100, 400]))),
        "limiar_concentracao": draw(st.sampled_from(limiares)),
        "corte_por_categoria": corte,
        "exposicao_minima": exposicao,
    }
    valores["sazonalidade"] = {"limiar_media": media, "limiar_alta": alta}
    return valores


@st.composite
def linhas_do_s3(draw: st.DrawFn, *, foco_no_vies: bool = False) -> list[dict[str, Any]]:
    """Linhas do SQL do S3, um par (categoria, UF) por linha, em ordem qualquer. Metade das
    vezes a lista passa de 5 pares (para o corte e a exposição terem o que trocar), e uma linha
    pode repetir as métricas de outra (empate total, resolvido por categoria e UF). Com
    ``foco_no_vies``, de 8 a 12 pares, quase todos acima do limiar padrão."""
    todos = [(c, u) for c in CATEGORIAS for u in UFS]
    quantos = draw(
        st.integers(8, len(todos))
        if foco_no_vies
        else st.one_of(st.integers(0, 5), st.integers(6, len(todos)))
    )
    concentracoes = _CONCENTRACOES_DO_VIES if foco_no_vies else _CONCENTRACOES_PONDERADAS
    pares = draw(st.permutations(todos))[:quantos]
    linhas: list[dict[str, Any]] = []
    for categoria, uf in pares:
        if linhas and draw(st.integers(0, 3)) == 0:
            linhas.append({**draw(st.sampled_from(linhas)), "categoria": categoria, "uf": uf})
            continue
        concentracao = draw(st.sampled_from(concentracoes))
        escala = draw(st.integers(1, 50))
        total = Decimal(concentracao.denominator * escala) / 100
        linha: dict[str, Any] = {
            "categoria": categoria,
            "uf": uf,
            "n_amostra": draw(
                st.one_of(
                    st.sampled_from([0, 1, 29, 30, 31, 59, 60, 199, 200, 201]),
                    st.integers(30, 400),
                    st.integers(0, 400),
                )
            ),
            "concorrentes": draw(st.sampled_from([1, 2, 3, 5, 40])),
            "preco_p25": Decimal("10.000000"),
            "preco_p75": Decimal("20.000000"),
            "frete_total": Decimal("30.000000"),
            "frete_n": 3,
            "prazo_medio": 7.5,
            "receita_topo": Decimal(concentracao.numerator * escala) / 100,
            "receita_total": total,
        }
        # Cerca de 1 em 6 pares sem alguma métrica (Req 16.21).
        falha = draw(st.sampled_from([None] * 40 + ["frete_n", "receita_zero", *CAMPOS_DE_METRICA]))
        if falha == "frete_n":
            linha["frete_n"] = 0
        elif falha == "receita_zero":
            linha["receita_topo"] = linha["receita_total"] = Decimal("0.00")
        elif falha is not None:
            linha[falha] = None
        linhas.append(linha)
    return linhas


@dataclass(frozen=True)
class CenarioS3:
    """Entrada completa do S3: linhas do SQL, perfil do S2 e configuração efetiva."""

    data_referencia: date
    linhas: list[dict[str, Any]]
    perfil: s2.ResultadoPerfil
    valores: dict[str, Any]


@st.composite
def cenarios_s3(draw: st.DrawFn, *, foco_no_vies: bool = False) -> CenarioS3:
    """Cenário do S3 com mix do assinante sorteado (pares das linhas e de fora delas) e perfil
    completo ou incompleto (``perfil_insuficiente`` não desliga a exclusão, D-M4)."""
    referencia = draw(datas_referencia)
    linhas = draw(linhas_do_s3(foco_no_vies=foco_no_vies))
    todos = [(c, u) for c in CATEGORIAS for u in UFS]
    mix = draw(st.lists(st.sampled_from(todos), unique=True, max_size=4))
    n_pedidos = draw(st.sampled_from([0, 1, 12]))
    perfil = s2.ResultadoPerfil(
        seller_id="seller_prop",
        data_referencia=referencia,
        volume_por_categoria=(),
        ticket_medio=None,
        ticket_p75=None,
        sazonalidade=None,
        amplitude_relativa=None,
        mix=tuple((c, u, 0.5) for c, u in mix),
        n_pedidos=n_pedidos,
        n_pedidos_janela=min(n_pedidos, draw(st.sampled_from([0, 1, 12]))),
    )
    return CenarioS3(
        referencia, linhas, perfil, draw(valores_do_mercado(foco_no_vies=foco_no_vies))
    )
