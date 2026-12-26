"""Mercado S3 Concorrencia_Ranking (tarefa 18.3; Req 16.4 a 16.10, 16.15, 16.17 a 16.19, 48.3).

Exemplos sobre um banco da Carga_CSV com CSVs mínimos (as visões reais do Mercado, com o S2 real) e
testes de propriedade da regra pura (``pontuar``, ``minmax``, ``excluir_ja_vende``) contra uma
referência em frações exatas. A Data_Referencia é argumento: nada lê a data atual. Sem rede, sem
credenciais, sem LLM.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from olist.agentes.mercado import s2_perfil_assinante as s2
from olist.agentes.mercado import s3_concorrencia_ranking as s3
from olist.dados.carga_csv import carregar
from olist.dados.repositorio import CONSULTAS_POR_AGENTE, ErroAcessoVisao, RepositorioDuckDB
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from tests.dados.csv_util import escrever_csv, origem_vazia

RAIZ = Path(__file__).resolve().parents[2]
COMUM = json.loads((RAIZ / "contratos/comum.json").read_text("utf-8"))
ESQUEMA = json.loads(
    (RAIZ / "contratos/subagentes/mercado_s3_concorrencia_ranking.json").read_text("utf-8")
)
ESQUEMA_DECISOES = json.loads((RAIZ / "contratos/esquema_card/decisoes.json").read_text("utf-8"))
COMUM_CARD = json.loads((RAIZ / "contratos/esquema_card/comum.json").read_text("utf-8"))
REGISTRO: Registry[Any] = (
    Registry()
    .with_resource(COMUM["$id"], Resource.from_contents(COMUM))
    .with_resource(COMUM_CARD["$id"], Resource.from_contents(COMUM_CARD))
)
VALIDADOR = Draft202012Validator(ESQUEMA, registry=REGISTRO)
VALIDADOR_DECISOES = Draft202012Validator(ESQUEMA_DECISOES, registry=REGISTRO)

REF = date(2018, 8, 20)
CHAVE = b"k" * 32
PESOS = s3.PesosScore(Fraction(1, 2), Fraction(3, 10), Fraction(1, 5))
LIMIAR = Fraction(27, 40)
PARAMETROS = s3.ParametrosRanking(
    amostra_minima=2,
    pesos=PESOS,
    corte_por_categoria=2,
    exposicao_minima=1,
    limiar_concentracao=LIMIAR,
)
PARAMETROS_S2 = s2.ParametrosPerfil(Fraction(1, 5), Fraction(2, 5))

# Venda de teste: (numero, seller, cliente, status, compra, entrega, produto, preço, frete).
Venda = tuple[int, str, str, str, str, str, str, str, str]


def _validar(saida: Mapping[str, Any]) -> None:
    erros = sorted(VALIDADOR.iter_errors(saida), key=str)
    assert not erros, [e.message for e in erros]


def _venda(
    n: int,
    seller: str,
    cliente: str,
    produto: str,
    preco: str,
    frete: str,
    compra: str,
    dias: int = 5,
    status: str = "delivered",
) -> Venda:
    dia = date.fromisoformat(compra[:10]).toordinal() + dias
    entrega = f"{date.fromordinal(dia).isoformat()} {compra[11:]}"
    return (n, seller, cliente, status, compra, entrega, produto, preco, frete)


def _banco(tmp_path: Path, vendas: Sequence[Venda]) -> Path:
    o = origem_vazia(tmp_path)
    escrever_csv(o, "customers", "cSP,uSP,01000,cidade,SP", "cRJ,uRJ,01000,cidade,RJ")
    escrever_csv(
        o,
        "sellers",
        *(f"s{i},01000,sp,SP" for i in range(1, 6)),
    )
    escrever_csv(
        o,
        "products",
        "p1,beleza_saude,10,20,1,100,10,10,10",
        "p2,cama_mesa_banho,10,20,1,100,10,10,10",
        "p3,esporte_lazer,10,20,1,100,10,10,10",
    )
    escrever_csv(
        o,
        "orders",
        *(
            f"o{n},{cliente},{status},{compra},,,{entrega},2018-09-15 00:00:00"
            for n, _, cliente, status, compra, entrega, *_ in vendas
        ),
    )
    escrever_csv(
        o,
        "order_items",
        *(
            f"o{n},1,{produto},{seller},2018-09-01 00:00:00,{preco},{frete}"
            for n, seller, _, _, _, _, produto, preco, frete in vendas
        ),
    )
    destino = tmp_path / "o.duckdb"
    carregar(o, banco=destino)
    carregar_sinteticos(destino, ler_config(RAIZ / "config" / "sinteticos.yaml"), CHAVE, REF)
    return destino


def _cenario() -> list[Venda]:
    """Janela de 90 dias: de 2018-05-22 a 2018-08-20. Com ``amostra_minima`` 2:

    - A beleza x SP: 4 pedidos de s2, s2, s3 e s4. Já vendido por s1 (pedido de janeiro).
    - B beleza x RJ: 2 pedidos de s2 e s3 (10 e 10).
    - C cama x SP: 3 pedidos de s2 (10, 20 e 40), frete 5, 7 e 9, prazo 6, 8 e 10 dias.
    - D cama x RJ: 2 pedidos de s3 (20 e 20). Um cancelado e um depois da referência não contam.
    - E esporte x SP: 1 pedido, abaixo do piso.
    """
    return [
        _venda(1, "s2", "cSP", "p1", "100.00", "1.00", "2018-07-01 10:00:00"),
        _venda(2, "s2", "cSP", "p1", "100.00", "1.00", "2018-07-02 10:00:00"),
        _venda(3, "s3", "cSP", "p1", "50.00", "1.00", "2018-07-03 10:00:00"),
        _venda(4, "s4", "cSP", "p1", "50.00", "1.00", "2018-07-04 10:00:00"),
        _venda(5, "s2", "cRJ", "p1", "10.00", "2.00", "2018-07-05 10:00:00"),
        _venda(6, "s3", "cRJ", "p1", "10.00", "4.00", "2018-07-06 10:00:00"),
        _venda(7, "s2", "cSP", "p2", "10.00", "5.00", "2018-07-07 10:00:00", dias=6),
        _venda(8, "s2", "cSP", "p2", "20.00", "7.00", "2018-07-08 10:00:00", dias=8),
        _venda(9, "s2", "cSP", "p2", "40.00", "9.00", "2018-07-09 10:00:00", dias=10),
        _venda(10, "s3", "cRJ", "p2", "20.00", "3.00", "2018-07-10 10:00:00"),
        _venda(11, "s3", "cRJ", "p2", "20.00", "3.00", "2018-07-11 10:00:00"),
        _venda(12, "s2", "cSP", "p3", "5.00", "1.00", "2018-07-12 10:00:00"),
        _venda(13, "s1", "cSP", "p1", "30.00", "1.00", "2018-01-10 10:00:00"),
        _venda(14, "s4", "cRJ", "p2", "99.00", "1.00", "2018-07-13 10:00:00", status="canceled"),
        _venda(15, "s4", "cRJ", "p2", "99.00", "1.00", "2018-08-21 00:00:00"),
        _venda(16, "s4", "cRJ", "p2", "99.00", "1.00", "2018-05-21 23:59:59"),  # fora da janela
    ]


@pytest.fixture
def banco(tmp_path: Path) -> Path:
    return _banco(tmp_path, _cenario())


def _rodar(
    banco: Path,
    seller: str = "s1",
    parametros: s3.ParametrosRanking = PARAMETROS,
    ref: date = REF,
) -> s3.ResultadoRanking:
    with RepositorioDuckDB("mercado", banco) as fonte:
        perfil = s2.perfil(fonte, seller_id=seller, data_referencia=ref, parametros=PARAMETROS_S2)
        resultado = s3.ranking(fonte, perfil=perfil, data_referencia=ref, parametros=parametros)
    _validar(resultado.como_dict())
    return resultado


# ---------------------------------------------------------------------------------- exemplo


def test_ranking_do_exemplo(banco: Path) -> None:
    """Req 16.4, 16.6, 16.7, 16.8: universo B, C e D (A já vendido, E abaixo do piso).

    Demanda (2, 3, 2) vira (0, 1, 0). Concorrentes (2, 1, 1) viram (1, 0, 0), logo o fator de
    concorrência é (0, 1, 1). Espaço (1 - concentração) é (0,5, 0, 0).
    Scores: B 0,3 x 0,5 = 0,15; C 0,5 + 0,2 = 0,70; D 0,2."""
    r = _rodar(banco)
    saida = r.como_dict()
    assert saida["candidatos_avaliados"] == 5
    assert saida["atingiram_piso"] == 4
    assert saida["motivo_vazio"] is None
    assert saida["perfil_insuficiente"] is False
    assert saida["parametros_vies"] == {"corte_por_categoria": 2, "exposicao_minima": 1}
    assert [(o["categoria"], o["uf"], o["score"]) for o in saida["oportunidades"]] == [
        ("cama_mesa_banho", "SP", 0.7),
        ("cama_mesa_banho", "RJ", 0.2),
        ("beleza_saude", "RJ", 0.15),
    ]
    topo = saida["oportunidades"][0]
    assert topo["oportunidade_id"] == s3.identificador_oportunidade(
        "s1", REF, "cama_mesa_banho", "SP"
    )
    assert {k: v for k, v in topo.items() if k != "oportunidade_id"} == {
        "categoria": "cama_mesa_banho",
        "uf": "SP",
        "score": 0.7,
        "concorrentes": 1,
        "concentracao_top10": 1.0,
        "preco_p25": 15.0,  # preços 10, 20 e 40, por item
        "preco_p75": 30.0,
        "frete_medio": 7.0,  # (5 + 7 + 9) / 3
        "prazo_medio": 8.0,  # (6 + 8 + 10) / 3 dias, por pedido
        "confianca": "media",
        "origem": {"data_referencia": "2018-08-20", "n_amostra": 3},
    }
    b = saida["oportunidades"][2]
    assert (b["concentracao_top10"], b["concorrentes"]) == (0.5, 2)


def test_concentracao_do_top_10_por_cento_usa_teto_de_sellers(tmp_path: Path) -> None:
    """Req 16.4: com 5 sellers no par, o top 10% tem ceil(0,5) = 1 seller (mínimo 1)."""
    vendas = [
        _venda(i, f"s{(i - 1) % 5 + 1}", "cSP", "p1", f"{p}.00", "1.00", "2018-07-01 10:00:00")
        for i, p in enumerate([100, 50, 10, 10, 10], start=1)
    ]
    # Receita total 180, topo 100.
    r = _rodar(_banco(tmp_path, vendas), seller="s9")
    assert r.ranking_completo[0].pontuado.candidato.concentracao == Fraction(100, 180)
    assert r.ranking_completo[0].pontuado.candidato.concorrentes == 5


def test_exclusao_ja_vende_usa_o_historico_completo(banco: Path) -> None:
    """Req 16.4: s1 só vendeu beleza x SP em janeiro, fora da janela de 90 dias. O par A (n = 4,
    que passa o piso) sai do universo, mas entra em ``atingiram_piso`` (D-M3, opção A)."""
    com_s1 = _rodar(banco, seller="s1")
    sem_historico = _rodar(banco, seller="s5")
    assert ("beleza_saude", "SP") not in {
        (o.pontuado.candidato.categoria, o.pontuado.candidato.uf) for o in com_s1.ranking_completo
    }
    assert ("beleza_saude", "SP") in {
        (o.pontuado.candidato.categoria, o.pontuado.candidato.uf)
        for o in sem_historico.ranking_completo
    }
    assert com_s1.atingiram_piso == sem_historico.atingiram_piso == 4
    assert len(com_s1.ranking_completo) == 3
    assert len(sem_historico.ranking_completo) == 4


def test_min_max_depende_do_universo(banco: Path) -> None:
    """Mudar o universo muda a nota: sem o par A (n = 4) a demanda de C passa de 0,5 a 1."""
    com_a = _rodar(banco, seller="s5")
    sem_a = _rodar(banco, seller="s1")

    def demanda(r: s3.ResultadoRanking) -> Fraction:
        (par,) = [
            o
            for o in r.ranking_completo
            if o.pontuado.candidato.categoria == "cama_mesa_banho"
            and o.pontuado.candidato.uf == "SP"
        ]
        return par.pontuado.demanda

    assert demanda(com_a) == Fraction(1, 2)  # n = 3 entre 2 e 4
    assert demanda(sem_a) == 1  # n = 3 entre 2 e 3


def test_perfil_insuficiente_sem_historico_nao_exclui_e_avisa(banco: Path) -> None:
    """Req 16.19: seller sem pedido tem perfil incompleto e mix vazio: nada é excluído e o S3
    avisa com ``perfil_insuficiente``, sem esvaziar a lista."""
    r = _rodar(banco, seller="s9")
    assert r.perfil_insuficiente is True
    assert r.motivo_vazio is None
    assert len(r.ranking_completo) == 4


def test_perfil_insuficiente_com_mix_mantem_a_exclusao(tmp_path: Path) -> None:
    """D-M4, DB: pedido de beleza x SP só em 2016, fora da janela da sazonalidade. O perfil é
    incompleto (``perfil_insuficiente``), mas o mix existe e a exclusão "já vende" continua."""
    vendas = [*_cenario(), _venda(20, "s5", "cSP", "p1", "30.00", "1.00", "2016-12-10 10:00:00")]
    banco = _banco(tmp_path, vendas)
    with RepositorioDuckDB("mercado", banco) as fonte:
        perfil = s2.perfil(fonte, seller_id="s5", data_referencia=REF, parametros=PARAMETROS_S2)
    assert perfil.dados_insuficientes and perfil.mix
    r = _rodar(banco, seller="s5")
    assert r.perfil_insuficiente is True
    assert ("beleza_saude", "SP") not in {
        (o.pontuado.candidato.categoria, o.pontuado.candidato.uf) for o in r.ranking_completo
    }
    assert r.motivo_vazio is None


def test_sazonalidade_do_s2_nao_muda_o_ranking(banco: Path) -> None:
    """D-M4: a classe de sazonalidade é só informativa, nenhuma regra do ranking a usa."""
    with RepositorioDuckDB("mercado", banco) as fonte:
        perfil = s2.perfil(fonte, seller_id="s1", data_referencia=REF, parametros=PARAMETROS_S2)
        saidas = [
            s3.ranking(
                fonte,
                perfil=replace(perfil, sazonalidade=classe, amplitude_relativa=amplitude),
                data_referencia=REF,
                parametros=PARAMETROS,
            ).como_dict()
            for classe, amplitude in (("baixa", 0.1), ("media", 0.3), ("alta", 9.0))
        ]
    assert saidas[0] == saidas[1] == saidas[2]


def test_lista_vazia_por_amostra_insuficiente(banco: Path) -> None:
    """Req 16.9: piso acima de todo par, ou todo par excluído, dá ``amostra_insuficiente``."""
    alto = s3.ParametrosRanking(100, PESOS, 2, 1, LIMIAR)
    r = _rodar(banco, parametros=alto)
    assert r.como_dict()["oportunidades"] == []
    assert r.motivo_vazio == "amostra_insuficiente"
    assert r.atingiram_piso == 0
    assert r.candidatos_avaliados == 5


def test_amostra_insuficiente_depois_da_exclusao_com_s1_apto(tmp_path: Path) -> None:
    """D-M3, opção A: o único par que atinge o piso é o que o assinante já vende. O S1 diz ``apto``
    e o S3 devolve ``amostra_insuficiente``, sem perfil insuficiente por causa disso."""
    from olist.agentes.mercado import s1_atualidade as s1

    vendas = [
        _venda(1, "s2", "cSP", "p1", "10.00", "1.00", "2018-07-01 10:00:00"),
        _venda(2, "s3", "cSP", "p1", "10.00", "1.00", "2018-07-02 10:00:00"),
        _venda(3, "s1", "cSP", "p1", "10.00", "1.00", "2018-07-03 10:00:00"),
    ]
    banco = _banco(tmp_path, vendas)
    with RepositorioDuckDB("mercado", banco) as fonte:
        atual = s1.atualidade(
            fonte,
            data_referencia=REF,
            ultima_carga_id="c1",
            parametros=s1.ParametrosAtualidade(amostra_minima=3),
        )
    assert atual.apto and atual.candidatos_com_amostra == 1
    r = _rodar(banco, parametros=s3.ParametrosRanking(3, PESOS, 2, 1, LIMIAR))
    assert r.atingiram_piso == atual.candidatos_com_amostra == 1
    assert r.motivo_vazio == "amostra_insuficiente"
    assert r.perfil_insuficiente is False


def test_mesma_contagem_do_s1(banco: Path) -> None:
    """16.4a: ``atingiram_piso`` do S3 e ``candidatos_com_amostra`` do S1 são a mesma definição."""
    from olist.agentes.mercado import s1_atualidade as s1

    with RepositorioDuckDB("mercado", banco) as fonte:
        for piso in (1, 2, 3, 4, 5):
            atual = s1.atualidade(
                fonte,
                data_referencia=REF,
                ultima_carga_id="c1",
                parametros=s1.ParametrosAtualidade(amostra_minima=piso),
            )
            r = _rodar(banco, parametros=s3.ParametrosRanking(piso, PESOS, 2, 1, LIMIAR))
            assert r.atingiram_piso == atual.candidatos_com_amostra


def test_ref_anterior_muda_o_resultado(banco: Path) -> None:
    """Nada usa a data atual: outra Data_Referencia dá outro universo e outra origem."""
    antes = _rodar(
        banco, ref=date(2018, 7, 8), parametros=s3.ParametrosRanking(1, PESOS, 2, 1, LIMIAR)
    )
    depois = _rodar(banco, parametros=s3.ParametrosRanking(1, PESOS, 2, 1, LIMIAR))
    assert antes.como_dict() != depois.como_dict()
    assert {o.como_dict()["origem"]["data_referencia"] for o in antes.oportunidades} == {
        "2018-07-08"
    }


def test_decisoes_gravam_os_tres_fatores(banco: Path) -> None:
    """Ex 48.3 (parcial da Property 66): decisões explicadas no Card (Req 48.3).
    Regra, valor medido (fator) e limiar (peso da configuração) de cada fator."""
    topo = _rodar(banco).oportunidades[0]  # cama x SP: fatores 1, 0 e 1
    decisoes = topo.decisoes()
    assert not list(VALIDADOR_DECISOES.iter_errors(decisoes))
    assert decisoes == [
        {"regra": "score_demanda", "valor": 1.0, "limiar": 0.5, "resultado": "0.5000"},
        {"regra": "score_espaco", "valor": 0.0, "limiar": 0.3, "resultado": "0.0000"},
        {"regra": "score_concorrencia", "valor": 1.0, "limiar": 0.2, "resultado": "0.2000"},
    ]
    assert sum(Decimal(d["resultado"]) for d in decisoes) == Decimal(str(topo.como_dict()["score"]))


def test_par_incompleto_sai_do_universo_e_do_min_max_mas_conta_no_piso(tmp_path: Path) -> None:
    """Ex 16.21 (Req 16.21, 26.4): esporte x RJ tem 2 pedidos (no piso), sem preço, sem frete e
    sem entrega. Sai do universo e do min-max, fica em ``atingiram_piso`` e entra em
    ``descartados_incompletos``."""
    vendas = _cenario()
    for n, compra in ((20, "2018-07-14 10:00:00"), (21, "2018-07-15 10:00:00")):
        base = _venda(n, "s4", "cRJ", "p3", "", "", compra)
        vendas.append((*base[:5], "", *base[6:]))
    r = _rodar(_banco(tmp_path, vendas), seller="s5")
    (tmp_path / "base").mkdir()
    com_a = _rodar(_banco(tmp_path / "base", _cenario()), seller="s5")
    pares = {(o.pontuado.candidato.categoria, o.pontuado.candidato.uf) for o in r.ranking_completo}
    assert ("esporte_lazer", "RJ") not in pares
    assert r.descartados_incompletos == 1
    assert r.atingiram_piso == com_a.atingiram_piso + 1
    assert com_a.descartados_incompletos == 0
    # O min-max não muda: as notas do universo são as mesmas de antes do par incompleto.
    assert [o.como_dict() for o in r.ranking_completo] == [
        o.como_dict() for o in com_a.ranking_completo
    ]
    assert len(r.ranking_completo) == len(com_a.ranking_completo) == 4


def test_limite_de_cinco_oportunidades(tmp_path: Path) -> None:
    """Req 16.6: o ranking tem no máximo 5; ``ranking_completo`` guarda todos para a 18.4."""
    vendas = [
        _venda(i, f"s{i % 3 + 2}", uf, produto, "10.00", "1.00", "2018-07-01 10:00:00")
        for i, (uf, produto) in enumerate(
            [
                ("cSP", "p1"),
                ("cRJ", "p1"),
                ("cSP", "p2"),
                ("cRJ", "p2"),
                ("cSP", "p3"),
                ("cRJ", "p3"),
            ]
            * 2,
            start=1,
        )
    ]
    r = _rodar(_banco(tmp_path, vendas), parametros=s3.ParametrosRanking(2, PESOS, 2, 1, LIMIAR))
    assert len(r.ranking_completo) == 6
    assert len(r.oportunidades) == 5
    assert r.oportunidades == r.ranking_completo[:5]


def test_so_consulta_registrada_e_visoes_do_mercado(banco: Path) -> None:
    """Req 21.5: a consulta é do agente ``mercado`` e lê só a visão da demanda."""
    assert CONSULTAS_POR_AGENTE["mercado"][s3.CONSULTA] == "mercado_concorrencia_ranking.sql"
    sql = (RAIZ / "src/olist/dados/sql/mercado_concorrencia_ranking.sql").read_text("utf-8")
    assert "v_mercado_demanda" in sql
    for proibido in ("customer_id", "customer_unique_id", "now()", "current_date", "FROM orders"):
        assert proibido not in sql
    with RepositorioDuckDB("amigao", banco) as fonte, pytest.raises(ErroAcessoVisao):
        fonte.consultar(s3.CONSULTA, {})


# ----------------------------------------------------------------------------- configuração


VALORES: dict[str, Any] = {
    "limites": {"amostra_minima": 30},
    "ranking": {
        "limiar_concentracao": 0.675,
        "corte_por_categoria": 2,
        "exposicao_minima": 1,
        "confianca_n_alta": 200,
        "pesos": {"demanda": 0.5, "espaco": 0.3, "concorrencia": 0.2},
    },
}


def test_parametros_da_configuracao_do_mercado() -> None:
    """Req 16.15: pesos, piso e parâmetros de viés vêm da configuração efetiva."""
    p = s3.ParametrosRanking.de_valores(VALORES)
    assert p.amostra_minima == 30
    assert p.pesos == s3.PesosScore(Fraction(1, 2), Fraction(3, 10), Fraction(1, 5))
    assert (p.corte_por_categoria, p.exposicao_minima) == (2, 1)


def test_parametros_do_arquivo_de_configuracao() -> None:
    """O ``config/agentes/mercado.yaml`` real, herdando a Global, alimenta o S3."""
    from olist.nucleo.configuracao.carregador import carregar_conjunto
    from olist.nucleo.configuracao.heranca import resolver

    conjunto = carregar_conjunto(RAIZ / "config", RAIZ / "contratos")
    efetiva = resolver(conjunto, "mercado")
    p = s3.ParametrosRanking.de_valores(efetiva.valores)
    assert p.amostra_minima == 30
    assert sum([p.pesos.demanda, p.pesos.espaco, p.pesos.concorrencia]) == 1


@pytest.mark.parametrize(
    "pesos",
    [
        {"demanda": 0.6, "espaco": 0.3, "concorrencia": 0.2},  # soma 1,1
        {"demanda": 0.4, "espaco": 0.3, "concorrencia": 0.2},  # soma 0,9
        {"demanda": 1.2, "espaco": 0.0, "concorrencia": -0.2},  # soma 1, mas peso negativo
        {"demanda": -0.5, "espaco": 0.8, "concorrencia": 0.7},
    ],
)
def test_pesos_invalidos_sao_rejeitados_com_limiar_invalido(pesos: dict[str, float]) -> None:
    """Req 16.15: peso negativo ou soma diferente de 1."""
    valores = {**VALORES, "ranking": {**VALORES["ranking"], "pesos": pesos}}
    with pytest.raises(s3.LimiarInvalido) as erro:
        s3.ParametrosRanking.de_valores(valores)
    assert erro.value.motivo == "limiar_invalido"


def test_configuracao_incompleta() -> None:
    with pytest.raises(s3.ErroRanking):
        s3.ParametrosRanking.de_valores({"limites": {"amostra_minima": 30}})


def test_pesos_zero_sao_validos() -> None:
    """Peso 0 é válido (só negativo é rejeitado): o fator deixa de contar."""
    s3.PesosScore(Fraction(1), Fraction(0), Fraction(0))


def test_confianca_n_alta_padrao_e_configurado() -> None:
    """Req 16.8, 16.20: ``ranking.confianca_n_alta`` vem de ``de_valores``. Sem a chave vale 200."""
    assert s3.ParametrosRanking.de_valores(VALORES).n_confianca_alta == 200
    sem_chave = {
        **VALORES,
        "ranking": {k: v for k, v in VALORES["ranking"].items() if k != "confianca_n_alta"},
    }
    assert s3.ParametrosRanking.de_valores(sem_chave).n_confianca_alta == s3.PADRAO_N_CONFIANCA_ALTA
    configurado = {**VALORES, "ranking": {**VALORES["ranking"], "confianca_n_alta": 120}}
    p = s3.ParametrosRanking.de_valores(configurado)
    assert p.n_confianca_alta == 120
    assert s3.classificar_confianca(119, p) == "media"
    assert s3.classificar_confianca(120, p) == "alta"


def test_padrao_do_codigo_coincide_com_o_default_do_esquema_e_com_o_yaml() -> None:
    esquema = json.loads(
        (RAIZ / "contratos/configuracao/configuracao_agente.json").read_text("utf-8")
    )
    propriedades = esquema["$defs"]["ranking"]["properties"]
    assert propriedades["confianca_n_alta"]["default"] == s3.PADRAO_N_CONFIANCA_ALTA
    assert not hasattr(s3, "N_CONFIANCA_ALTA")
    from olist.nucleo.configuracao.carregador import carregar_conjunto
    from olist.nucleo.configuracao.heranca import resolver

    efetiva = resolver(carregar_conjunto(RAIZ / "config", RAIZ / "contratos"), "mercado")
    ranking = efetiva.valores["ranking"]
    assert ranking["confianca_n_alta"] == s3.PADRAO_N_CONFIANCA_ALTA
    p = s3.ParametrosRanking.de_valores(efetiva.valores)
    assert (p.limiar_concentracao, p.corte_por_categoria, p.exposicao_minima) == (
        Fraction(27, 40),
        2,
        1,
    )


@pytest.mark.parametrize(("n_alta", "amostra"), [(29, 30), (1, 2), (0, 30)])
def test_confianca_n_alta_menor_que_a_amostra_minima_e_limiar_invalido(
    n_alta: int, amostra: int
) -> None:
    """Req 16.20. A regra completa fica no Serviço de Configuração (``regras.py``)."""
    valores = {
        "limites": {"amostra_minima": amostra},
        "ranking": {**VALORES["ranking"], "confianca_n_alta": n_alta},
    }
    with pytest.raises((s3.LimiarInvalido, ValueError)):
        s3.ParametrosRanking.de_valores(valores)


def test_limiar_de_concentracao_fora_de_0_a_1_e_limiar_invalido() -> None:
    valores = {**VALORES, "ranking": {**VALORES["ranking"], "limiar_concentracao": 1.5}}
    with pytest.raises(s3.LimiarInvalido):
        s3.ParametrosRanking.de_valores(valores)


def test_ranking_aplica_corte_por_categoria_da_configuracao(banco: Path) -> None:
    """Req 16.12, 16.14: com corte 1, a segunda cama_mesa_banho (RJ) sai e a beleza_saude entra."""
    um = s3.ParametrosRanking(2, PESOS, 1, 1, LIMIAR)
    r = _rodar(banco, parametros=um)
    assert [(o.pontuado.candidato.categoria, o.pontuado.candidato.uf) for o in r.oportunidades] == [
        ("cama_mesa_banho", "SP"),
        ("beleza_saude", "RJ"),
    ]
    assert [o.pontuado.candidato.categoria for o in r.ranking_completo].count(
        "cama_mesa_banho"
    ) == 2
    assert r.como_dict()["parametros_vies"] == {"corte_por_categoria": 1, "exposicao_minima": 1}


def test_ranking_marca_baixa_concentracao_pelo_limiar_da_configuracao(banco: Path) -> None:
    """Req 16.11: o par beleza_saude x RJ tem concentração exata 1/2. Com limiar 1/2 ele não é
    baixa_concentracao (estrito). Com um pouco acima, é."""

    def baixas(limiar: Fraction) -> list[str]:
        p = s3.ParametrosRanking(2, PESOS, 2, 1, limiar)
        return [
            o.pontuado.candidato.categoria
            for o in _rodar(banco, parametros=p).ranking_completo
            if o.baixa_concentracao
        ]

    assert baixas(Fraction(1, 2)) == []
    assert baixas(Fraction(51, 100)) == ["beleza_saude"]
    r = _rodar(banco, parametros=s3.ParametrosRanking(2, PESOS, 2, 1, Fraction(1, 2)))
    assert r.exposicao_atendida is False


def test_ranking_final_tem_no_maximo_cinco_e_a_ordem_do_ranking_completo(tmp_path: Path) -> None:
    r = _rodar(
        _banco(tmp_path, _cenario()), parametros=s3.ParametrosRanking(2, PESOS, 5, 5, LIMIAR)
    )
    posicoes = [r.ranking_completo.index(o) for o in r.oportunidades]
    assert posicoes == sorted(posicoes)
    assert len(r.oportunidades) <= s3.TAMANHO_RANKING


# --------------------------------------------------------------------- fronteiras da regra


@pytest.mark.parametrize(
    ("n", "nivel"),
    [(199, "media"), (200, "alta"), (30, "media"), (29, "baixa"), (1000, "alta")],
)
def test_confianca_nas_fronteiras(n: int, nivel: str) -> None:
    """Req 16.8: 200 ou mais é alta, de 30 a 199 é media, abaixo de 30 é baixa."""
    padrao = s3.ParametrosRanking(30, PESOS, 2, 1, LIMIAR)
    assert s3.classificar_confianca(n, padrao) == nivel


def test_minmax_com_max_igual_a_min_vale_zero() -> None:
    """Req 16.6: convenção provisória."""
    assert s3.minmax([7, 7, 7]) == [0, 0, 0]
    assert s3.minmax([5]) == [0]
    assert s3.minmax([]) == []
    assert s3.minmax([1, 2, 3]) == [0, Fraction(1, 2), 1]


def test_arredondamento_do_score_meio_para_cima() -> None:
    assert s3.arredondar_score(Fraction(5, 1000)) == Decimal("0.01")
    assert s3.arredondar_score(Fraction(4, 1000)) == Decimal("0.00")
    assert s3.arredondar_score(Fraction(1)) == Decimal("1.00")


def _candidato(
    cat: str, uf: str, n: int, conc: int, concentracao: Fraction = Fraction(1, 2)
) -> s3.Candidato:
    return s3.Candidato(
        cat, uf, n, conc, concentracao, Decimal("1"), Decimal("2"), Decimal("3"), Decimal("4")
    )


def test_desempate_por_volume_e_depois_menor_concentracao() -> None:
    """Req 16.7: com o mesmo score publicado, maior volume vem antes; depois, menor concentração."""
    # Pesos só na concorrência: todos empatam em 1 (mesmo número de concorrentes, max = min).
    pesos = s3.PesosScore(Fraction(0), Fraction(0), Fraction(1))
    c = [
        _candidato("a", "SP", 50, 3, Fraction(1, 2)),
        _candidato("b", "SP", 90, 3, Fraction(9, 10)),
        _candidato("c", "SP", 90, 3, Fraction(1, 10)),
        _candidato("d", "RJ", 50, 3, Fraction(1, 2)),
    ]
    ordem = [p.candidato.categoria for p in s3.pontuar(c, pesos)]
    assert ordem == [
        "c",
        "b",
        "a",
        "d",
    ]  # 90 antes de 50; em 90, 0,1 antes de 0,9; depois alfabética


def test_ordenacao_pelo_score_com_duas_casas() -> None:
    """Req 16.6: scores que diferem só além da 2ª casa empatam e seguem o desempate."""
    pesos = s3.PesosScore(Fraction(0), Fraction(1), Fraction(0))
    c = [
        _candidato("a", "SP", 40, 1, Fraction(1, 2)),  # espaço 0,5000
        _candidato("b", "SP", 60, 1, Fraction(499, 1000)),  # espaço 0,5010 -> 0,50
        _candidato("c", "SP", 50, 1, Fraction(51, 100)),  # espaço 0,4900
    ]
    p = s3.pontuar(c, pesos)
    assert [x.candidato.categoria for x in p] == ["b", "a", "c"]  # a e b empatam em 0,50
    assert p[0].score_publicado == p[1].score_publicado == Decimal("0.50")


# ------------------------------------------------------------------ propriedades (Hypothesis)

ITERACOES = 150


@st.composite
def pesos_validos(draw: st.DrawFn) -> s3.PesosScore:
    a, b, c = (draw(st.integers(0, 20)) for _ in range(3))
    total = a + b + c
    if total == 0:
        a, total = 1, 1
    return s3.PesosScore(Fraction(a, total), Fraction(b, total), Fraction(c, total))


@st.composite
def universos(draw: st.DrawFn) -> list[s3.Candidato]:
    chaves = draw(
        st.lists(
            st.tuples(st.sampled_from(["a", "b", "c", "d"]), st.sampled_from(["SP", "RJ", "MG"])),
            min_size=0,
            max_size=12,
            unique=True,
        )
    )
    return [
        _candidato(
            cat,
            uf,
            draw(st.integers(30, 400)),
            draw(st.integers(1, 40)),
            Fraction(draw(st.integers(0, 1000)), 1000),
        )
        for cat, uf in chaves
    ]


def _referencia(
    universo: Sequence[s3.Candidato], pesos: s3.PesosScore
) -> dict[tuple[str, str], Fraction]:
    """Implementação de referência simples do score_comb, par a par."""
    ns = [c.n_amostra for c in universo]
    ks = [c.concorrentes for c in universo]

    def norm(x: int, xs: list[int]) -> Fraction:
        return Fraction(0) if max(xs) == min(xs) else Fraction(x - min(xs), max(xs) - min(xs))

    return {
        (c.categoria, c.uf): pesos.demanda * norm(c.n_amostra, ns)
        + pesos.espaco * (1 - c.concentracao)
        + pesos.concorrencia * (1 - norm(c.concorrentes, ks))
        for c in universo
    }


@settings(max_examples=ITERACOES, deadline=None)
@given(universo=universos(), pesos=pesos_validos())
def test_propriedade_score_ordem_e_formula(
    universo: list[s3.Candidato], pesos: s3.PesosScore
) -> None:
    """Apoio à Property 22 (teste em propriedades/test_mercado.py).
    ranking do Modulo_Mercado.
    Score em [0, 1], igual à soma ponderada de referência (arredondada a 2 casas), ordem por score
    decrescente com desempate por maior volume e menor concentração."""
    pontuados = s3.pontuar(universo, pesos)
    assert len(pontuados) == len(universo)
    esperado = _referencia(universo, pesos) if universo else {}
    for p in pontuados:
        chave = (p.candidato.categoria, p.candidato.uf)
        assert 0 <= p.score <= 1
        assert 0 <= p.score_publicado <= 1
        assert 0 <= p.demanda <= 1 and 0 <= p.espaco <= 1 and 0 <= p.concorrencia <= 1
        assert p.score == esperado[chave]
        assert p.score_publicado == s3.arredondar_score(esperado[chave])
        assert p.score_publicado == p.score_publicado.quantize(Decimal("0.01"))
    chaves = [
        (-p.score_publicado, -p.candidato.n_amostra, p.candidato.concentracao) for p in pontuados
    ]
    assert chaves == sorted(chaves)


@settings(max_examples=ITERACOES, deadline=None)
@given(universo=universos(), pesos=pesos_validos(), semente=st.randoms(use_true_random=False))
def test_propriedade_ordem_nao_depende_da_ordem_de_entrada(
    universo: list[s3.Candidato], pesos: s3.PesosScore, semente: Any
) -> None:
    """Apoio à Property 22 (teste em propriedades/test_mercado.py).
    ordenação estável e determinística."""
    embaralhado = list(universo)
    semente.shuffle(embaralhado)
    assert s3.pontuar(universo, pesos) == s3.pontuar(embaralhado, pesos)


@settings(max_examples=ITERACOES, deadline=None)
@given(universo=universos(), pesos=pesos_validos(), dados=st.data())
def test_propriedade_exclusao_ja_vende(
    universo: list[s3.Candidato], pesos: s3.PesosScore, dados: st.DataObject
) -> None:
    """Apoio à Property 22 (teste em propriedades/test_mercado.py).
    exclui as categorias que o assinante já
    vende na mesma UF. Mix vazio não exclui. O min-max só vê o universo que sobra."""
    pares = [(c.categoria, c.uf) for c in universo]
    mix = dados.draw(st.lists(st.sampled_from(pares), unique=True)) if pares else []
    restante = s3.excluir_ja_vende(universo, mix)
    assert {(c.categoria, c.uf) for c in restante}.isdisjoint(mix)
    assert len(restante) == len(universo) - len(set(mix) & set(pares))
    assert s3.excluir_ja_vende(universo, []) == universo
    pontuados = s3.pontuar(restante, pesos)
    esperado = _referencia(restante, pesos) if restante else {}
    assert {(p.candidato.categoria, p.candidato.uf): p.score for p in pontuados} == esperado


@settings(max_examples=ITERACOES, deadline=None)
@given(
    valores=st.lists(st.integers(0, 10_000), min_size=1, max_size=20),
    constante=st.integers(0, 10_000),
)
def test_propriedade_minmax(valores: list[int], constante: int) -> None:
    """Apoio à Property 22 (teste em propriedades/test_mercado.py).
    min-max em [0, 1], com mínimo 0 e máximo 1
    quando há amplitude, e tudo 0 quando max = min."""
    normal = s3.minmax(valores)
    assert all(0 <= v <= 1 for v in normal)
    if max(valores) == min(valores):
        assert all(v == 0 for v in normal)
    else:
        assert min(normal) == 0 and max(normal) == 1
    assert s3.minmax([constante] * len(valores)) == [0] * len(valores)


@settings(max_examples=ITERACOES, deadline=None)
@given(
    pesos=st.lists(
        st.fractions(min_value=Fraction(-1), max_value=Fraction(2), max_denominator=20),
        min_size=3,
        max_size=3,
    )
)
def test_propriedade_pesos_so_validos_com_soma_um_e_sem_negativos(pesos: list[Fraction]) -> None:
    """Apoio à Property 22 (teste em propriedades/test_mercado.py).
    pesos não negativos de soma 1 (16.15)."""
    valido = all(p >= 0 for p in pesos) and sum(pesos) == 1
    if valido:
        s3.PesosScore(*pesos)
    else:
        with pytest.raises(s3.LimiarInvalido):
            s3.PesosScore(*pesos)


@settings(max_examples=ITERACOES, deadline=None)
@given(n=st.integers(0, 2000), piso=st.integers(1, 100), extra=st.integers(0, 300))
def test_propriedade_confianca_monotona(n: int, piso: int, extra: int) -> None:
    """Apoio à Property 22 (teste em propriedades/test_mercado.py).
    a confiança nunca cai quando n sobe."""
    p = s3.ParametrosRanking(piso, PESOS, 2, 1, LIMIAR, n_confianca_alta=piso + extra)
    ordem = {"baixa": 0, "media": 1, "alta": 2}
    assert ordem[s3.classificar_confianca(n, p)] <= ordem[s3.classificar_confianca(n + 1, p)]
    assert s3.classificar_confianca(n, p) == (
        "alta" if n >= piso + extra else "media" if n >= piso else "baixa"
    )


# ------------------------------------------------- validação dos parâmetros do viés (Req 16.14)
def _com_ranking(**mudancas: Any) -> dict[str, Any]:
    return {**VALORES, "ranking": {**VALORES["ranking"], **mudancas}}


@pytest.mark.parametrize(
    ("chave", "valor"),
    [
        ("corte_por_categoria", 0),
        ("corte_por_categoria", -1),
        ("corte_por_categoria", 2.7),
        ("corte_por_categoria", True),
        ("corte_por_categoria", "2"),
        ("corte_por_categoria", None),
        ("exposicao_minima", -1),
        ("exposicao_minima", 1.5),
        ("exposicao_minima", False),
        ("exposicao_minima", True),
        ("exposicao_minima", "1"),
        ("confianca_n_alta", 0),
        ("confianca_n_alta", 200.5),
        ("confianca_n_alta", True),
        ("limiar_concentracao", -0.1),
        ("limiar_concentracao", 1.01),
        ("limiar_concentracao", True),
        ("limiar_concentracao", float("nan")),
        ("limiar_concentracao", "abc"),
    ],
)
def test_parametro_invalido_vira_limiar_invalido_sem_truncar(chave: str, valor: Any) -> None:
    """Req 16.14, 16.20: nenhum ValueError genérico escapa. 2.7 não vira 2 e bool não vira 1."""
    with pytest.raises(s3.LimiarInvalido) as erro:
        s3.ParametrosRanking.de_valores(_com_ranking(**{chave: valor}))
    assert erro.value.motivo == "limiar_invalido"


def test_amostra_minima_invalida_tambem_vira_limiar_invalido() -> None:
    for valor in (0, 29.5, True):
        valores = {**VALORES, "limites": {"amostra_minima": valor}}
        with pytest.raises(s3.LimiarInvalido):
            s3.ParametrosRanking.de_valores(valores)


@pytest.mark.parametrize(
    ("chave", "valor", "esperado"),
    [("corte_por_categoria", 3.0, 3), ("exposicao_minima", 0, 0), ("exposicao_minima", 5.0, 5)],
)
def test_inteiros_validos_incluindo_float_de_valor_inteiro(
    chave: str, valor: Any, esperado: int
) -> None:
    p = s3.ParametrosRanking.de_valores(_com_ranking(**{chave: valor}))
    atual = p.corte_por_categoria if chave == "corte_por_categoria" else p.exposicao_minima
    assert atual == esperado and isinstance(atual, int)


@pytest.mark.parametrize(
    "construir",
    [
        lambda: s3.ParametrosRanking(2, PESOS, 0, 1, LIMIAR),
        lambda: s3.ParametrosRanking(2, PESOS, 2, -1, LIMIAR),
        lambda: s3.ParametrosRanking(2, PESOS, 2, True, LIMIAR),
        lambda: s3.ParametrosRanking(2, PESOS, 2, 1, Fraction(3, 2)),
        lambda: s3.ParametrosRanking(0, PESOS, 2, 1, LIMIAR),
    ],
)
def test_construtor_direto_tambem_levanta_limiar_invalido(construir: Any) -> None:
    with pytest.raises(s3.LimiarInvalido):
        construir()


# ------------------------------------------- linhas Decimal e a fronteira exata 27/40 (Req 16.11)
class FonteFalsa:
    """FonteConsulta com linhas prontas do SQL (``receita_*`` em ``Decimal``, como o DuckDB)."""

    def __init__(self, linhas: list[dict[str, Any]]) -> None:
        self.linhas = linhas

    def consultar(self, nome: str, parametros: Mapping[str, object]) -> list[Any]:
        assert nome == s3.CONSULTA
        return self.linhas


def _linha(
    categoria: str, topo: Any, total: Any, n: int = 50, concorrentes: int = 5
) -> dict[str, Any]:
    return {
        "categoria": categoria,
        "uf": "SP",
        "n_amostra": n,
        "concorrentes": concorrentes,
        "preco_p25": Decimal("10.000000"),
        "preco_p75": Decimal("20.000000"),
        "frete_total": Decimal("30.000000"),
        "frete_n": 3,
        "prazo_medio": 7.5,
        "receita_topo": topo,
        "receita_total": total,
    }


def _perfil_vazio() -> s2.ResultadoPerfil:
    return s2.ResultadoPerfil("s1", REF, (), None, None, None, None, (), 0, 0)


def _rodar_falso(
    linhas: list[dict[str, Any]], parametros: s3.ParametrosRanking = PARAMETROS
) -> s3.ResultadoRanking:
    fonte: Any = FonteFalsa(linhas)
    return s3.ranking(fonte, perfil=_perfil_vazio(), data_referencia=REF, parametros=parametros)


@pytest.mark.parametrize(
    ("topo", "total", "baixa"),
    [
        (Decimal("27.000000"), Decimal("40.000000"), False),  # 0,675 exato
        (Decimal("26.999999"), Decimal("40.000000"), True),
        (Decimal("2700.00"), Decimal("4000.00"), False),
        (Decimal("6749.00"), Decimal("10000.00"), True),  # 0,6749
        (27, 40, False),
        (27.0, 40.0, False),
        (Decimal("0.027000"), Decimal("0.040000"), False),
    ],
)
def test_fronteira_exata_27_40_com_linhas_decimal(topo: Any, total: Any, baixa: bool) -> None:
    """Req 16.11: 0,675 exato não é baixa_concentracao e 0,6749 é, sem arredondar."""
    r = _rodar_falso([_linha("beleza_saude", topo, total)])
    [o] = r.ranking_completo
    assert o.baixa_concentracao is baixa
    assert o.pontuado.candidato.concentracao == Fraction(str(topo)) / Fraction(str(total))
    assert r.total_baixas_universo == int(baixa)


def test_concentracao_nao_e_arredondada_para_comparar() -> None:
    """0,67499 publica como 0,675 (4 casas), mas é baixa_concentracao pela fração exata."""
    r = _rodar_falso([_linha("beleza_saude", Decimal("67499"), Decimal("100000"))])
    [o] = r.ranking_completo
    assert o.como_dict()["concentracao_top10"] == 0.675
    assert o.baixa_concentracao is True


# -------------------------------------------------------- motivo_inclusao e registro de log
def _linhas_de_exposicao() -> list[dict[str, Any]]:
    """Cinco pares de concentração alta, com score decrescente, e um baixo que fica de fora."""
    altas = [
        _linha(f"c{k}", Decimal("90"), Decimal("100"), n=100 - k, concorrentes=5) for k in range(5)
    ]
    return [*altas, _linha("z_baixa", Decimal("10"), Decimal("100"), n=40, concorrentes=5)]


def test_motivo_inclusao_e_registro_do_log_na_troca_por_exposicao() -> None:
    r = _rodar_falso(_linhas_de_exposicao())
    assert len(r.ranking_completo) == 6
    assert [o.motivo_inclusao for o in r.oportunidades] == ["ranking"] * 4 + ["exposicao"]
    assert r.oportunidades[-1].pontuado.candidato.categoria == "z_baixa"
    assert all(o.motivo_inclusao == "ranking" for o in r.ranking_completo)
    log = r.para_log()
    assert {k: v for k, v in log.items() if k != "itens"} == {
        "limiar_concentracao": 0.675,
        "corte_por_categoria": 2,
        "exposicao_minima": 1,
        "total_baixas_universo": 1,
        "total_baixas_top5": 1,
        "substituicoes": 1,
        "omitidas_por_corte": 0,
        "exposicao_atendida": True,
    }
    assert [i["motivo_inclusao"] for i in log["itens"]] == ["ranking"] * 4 + ["exposicao"]
    # interno: o contrato do S3 não ganha campo novo
    saida = r.como_dict()
    assert "motivo_inclusao" not in json.dumps(saida) and "baixa_concentracao" not in saida


def test_sem_troca_todos_os_itens_sao_ranking() -> None:
    parametros = s3.ParametrosRanking(2, PESOS, 2, 0, LIMIAR)
    r = _rodar_falso(_linhas_de_exposicao(), parametros)
    assert [o.motivo_inclusao for o in r.oportunidades] == ["ranking"] * 5
    assert r.substituicoes_vies == 0 and r.para_log()["total_baixas_top5"] == 0


def test_omitidas_por_corte_e_lista_menor_sem_completar() -> None:
    """Req 16.12: três pares da mesma categoria com corte 2 deixam a lista com 2 e omitidas 1."""
    linhas = [
        {**_linha("a", Decimal("90"), Decimal("100"), n=100 - k), "uf": uf}
        for k, uf in enumerate(("SP", "RJ", "MG"))
    ]
    r = _rodar_falso(linhas, s3.ParametrosRanking(2, PESOS, 2, 0, LIMIAR))
    assert len(r.ranking_completo) == 3 and len(r.oportunidades) == 2
    assert r.omitidas_por_corte == 1 and r.para_log()["omitidas_por_corte"] == 1


def test_exposicao_nao_atendida_fica_registrada_no_log() -> None:
    linhas = [_linha(f"c{k}", Decimal("90"), Decimal("100"), n=100 - k) for k in range(6)]
    r = _rodar_falso(linhas)
    log = r.para_log()
    assert log["exposicao_atendida"] is False
    assert log["total_baixas_universo"] == 0 and log["total_baixas_top5"] == 0


def test_tipo_das_receitas_do_sql_e_decimal(banco: Path) -> None:
    """O SQL devolve ``receita_topo`` e ``receita_total`` como ``Decimal`` (DECIMAL do DuckDB), e a
    conversão para fração é exata. Premissa 15 de ``docs/decisoes/mercado-s3-ranking.md``."""
    with RepositorioDuckDB("mercado", banco) as fonte:
        linhas = fonte.consultar(
            s3.CONSULTA,
            {"data_referencia": REF, "janela_dias": 90, "fracao_topo_pct": s3.FRACAO_TOPO_PCT},
        )
    assert linhas
    for linha in linhas:
        assert isinstance(linha["receita_topo"], Decimal)
        assert isinstance(linha["receita_total"], Decimal)
