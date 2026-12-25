"""Propriedades da API do Mercado (tarefa 18.8): Property 23 e o trecho do Mercado da Property 66.
Requisitos: 17.3, 17.4, 42.1, 42.4, 42.8 (Property 23) e 48.3 (Property 66). O ranking vem do S3
real (``pontuar``` sobre universos sorteados), o texto vem do Texto_Padrao do S4 e o Card sai do
``ServicoMercado`` com o Montador de Card de verdade, sem banco, sem rede e sem credenciais. Cada
propriedade é um único teste com no mínimo 100 exemplos. A Property 66 aqui cobre o Card do
Mercado, com ``decisoes`` calculadas pelo S3 (REGRA) e conferidas contra uma referência em frações
exatas; ``tests/propriedades/test_api_cards.py`` cobre o Amigão e o Reviews.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from typing import Any

from hypothesis import HealthCheck, event, given, settings
from hypothesis import strategies as st

from olist.agentes.mercado import s3_concorrencia_ranking as s3
from olist.agentes.mercado.cards import campos_dos_cards, explicacoes_do_s4, ranking_guardado
from olist.agentes.mercado.pipeline import AnaliseMercado
from olist.agentes.mercado.relatorio_semanal import conteudo_de_leitura
from olist.agentes.mercado.s1_atualidade import ResultadoAtualidade, ResultadoPortao
from olist.agentes.mercado.s4_explicador import (
    ExplicacaoMercado,
    ExplicacaoRanking,
    aviso_da_lista,
    montar_visao,
    texto_padrao,
)
from olist.api.montador_card import MontadorCard, violacoes_do_card
from olist.api.rotas.mercado import ServicoMercado
from olist.nucleo.acoes import RepositorioCardsEmMemoria
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.agentes.test_mercado_s3_concorrencia_ranking import pesos_validos, universos
from tests.api.apoio_mercado import AnalisadorFixo
from tests.api.contratos import erros_de_esquema

SEM_LENTIDAO = [HealthCheck.too_slow, HealthCheck.data_too_large, HealthCheck.filter_too_much]
REF = date(2018, 8, 20)
SELLER = "seller_prop"
INSTANTE = datetime(2018, 8, 20, 12, tzinfo=UTC)
NOMES = {"a": "Categoria A"}
PARAMETROS = s3.ParametrosRanking(
    amostra_minima=30,
    pesos=s3.PesosScore(Fraction(1, 2), Fraction(3, 10), Fraction(1, 5)),
    corte_por_categoria=2,
    exposicao_minima=1,
    limiar_concentracao=Fraction(27, 40),
)


def _analise(
    universo: list[s3.Candidato], pesos: s3.PesosScore, mostrar: int, extra_piso: int
) -> AnaliseMercado:
    """Análise do assinante com as ``mostrar`` melhores do universo e o texto padrão do S4."""
    parametros = replace(PARAMETROS, pesos=pesos)
    pontuados = s3.pontuar(universo, pesos)
    todas = tuple(
        s3.Oportunidade(
            oportunidade_id=s3.identificador_oportunidade(
                SELLER, REF, p.candidato.categoria, p.candidato.uf
            ),
            pontuado=p,
            confianca=s3.classificar_confianca(p.candidato.n_amostra, parametros),
            data_referencia=REF,
            pesos=pesos,
        )
        for p in pontuados
    )
    topo = todas[:mostrar]
    atingiram = len(universo) + extra_piso
    resultado = s3.ResultadoRanking(
        seller_id=SELLER,
        data_referencia=REF,
        candidatos_avaliados=atingiram,
        atingiram_piso=atingiram,
        descartados_incompletos=0,
        ranking_completo=todas,
        oportunidades=topo,
        parametros_vies=(2, 1),
        perfil_insuficiente=False,
    )
    itens = []
    for o in topo:
        visao = montar_visao(o, None, NOMES)
        frases, bullets = texto_padrao(visao)
        itens.append(
            ExplicacaoMercado(
                oportunidade_id=o.oportunidade_id,
                titulo=visao.titulo,
                dado_chave=visao.dado_chave,
                frases=frases,
                bullets=bullets,
                proximo_passo=visao.proximo_passo,
                texto_padrao=True,
                motivo_degradacao="ia_desabilitada",
            )
        )
    explicacao = ExplicacaoRanking(
        itens=tuple(itens),
        aviso_lista=aviso_da_lista(len(itens), atingiram),
        aviso_perfil=None,
        atingiram_piso=atingiram,
    )
    return AnaliseMercado(
        SELLER,
        REF,
        1,
        ResultadoPortao(SELLER, True, "plus"),
        atualidade=ResultadoAtualidade(True, REF, "carga-1", len(universo), None),
        ranking=resultado,
        explicacao=explicacao,
    )


def _servico(analise: AnaliseMercado) -> ServicoMercado:
    log = LogEstruturado(RepositorioLogEmMemoria(), lambda: INSTANTE)
    return ServicoMercado(
        analisador=AnalisadorFixo({SELLER: analise}),
        montador=MontadorCard(log),
        log=log,
        repositorio_cards=RepositorioCardsEmMemoria(),
        ranking_da_analise=ranking_guardado,
        explicacoes_da_analise=explicacoes_do_s4,
        campos_dos_cards=campos_dos_cards,
        aviso_da_lista=aviso_da_lista,
        nomes_categoria=NOMES,
        ler_interesses=lambda _seller: [],
        ler_relatorio=lambda _seller: None,
        data_referencia=lambda: REF,
        versao_config=lambda: 1,
        agente_habilitado=lambda: True,
        modo_simulado=lambda: True,
        conteudo_do_relatorio=conteudo_de_leitura,
    )


@st.composite
def rankings(draw: st.DrawFn) -> tuple[AnaliseMercado, s3.PesosScore]:
    universo = draw(universos())
    pesos = draw(pesos_validos())
    mostrar = draw(st.integers(min(1, len(universo)), min(5, len(universo))))
    extra = draw(st.integers(0, 6))
    return _analise(universo, pesos, mostrar, extra), pesos


# --------------------------------------------------------------------------- Property 23
@settings(max_examples=100, deadline=None, suppress_health_check=SEM_LENTIDAO)
@given(caso=rankings())
def test_property_23_origem_e_piso_do_card_de_mercado(
    caso: tuple[AnaliseMercado, s3.PesosScore],
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 23: Origem do card de mercado.
    Todo Card apresentado traz ``data_referencia`` e ``n_amostra`` na origem, vindos da
    oportunidade do S3. A resposta tem até 5 Cards, na ordem do ranking, e com menos de 5 informa
    quantos pares atingiram o piso (na resposta e em cada Card)."""
    analise, _ = caso
    assert analise.ranking is not None
    resposta = _servico(analise).oportunidades(SELLER, correlacao="c-prop")
    cards = resposta["itens"]
    oportunidades = analise.ranking.oportunidades
    event(f"cards={len(cards)}")
    assert len(cards) == len(oportunidades) <= 5
    assert [c["corpo"]["posicao_ranking"] for c in cards] == list(range(1, len(cards) + 1))
    for card, o in zip(cards, oportunidades, strict=True):
        assert violacoes_do_card(card) == []
        assert card["corpo"]["oportunidade_id"] == o.oportunidade_id
        assert card["corpo"]["origem"] == {
            "data_referencia": REF.isoformat(),
            "n_amostra": o.pontuado.candidato.n_amostra,
        }
        assert card["n"] == o.pontuado.candidato.n_amostra
    if oportunidades:
        assert resposta["atingiram_piso"] == analise.ranking.atingiram_piso
        assert resposta["atingiram_piso"] >= len(cards)
        assert {c["corpo"]["ranking"]["atingiram_piso"] for c in cards} == {
            analise.ranking.atingiram_piso
        }
        assert resposta["motivo_lista_vazia"] is None
        assert resposta["aviso_lista"] == aviso_da_lista(len(cards), analise.ranking.atingiram_piso)
        assert (resposta["aviso_lista"] is None) == (len(cards) == 5)
    else:
        assert resposta["motivo_lista_vazia"] == "amostra_insuficiente"
        assert resposta["aviso_lista"] is None
    assert resposta["ocultas_por_ignorar"] == 0


# --------------------------------------------------------------------------- Property 66
def _arredondar(valor: Fraction) -> Decimal:
    """Referência: meio para cima em 4 casas, em decimal exato (sem ``float``)."""
    exato = Decimal(valor.numerator) / Decimal(valor.denominator)
    return exato.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def _referencia(o: s3.Oportunidade, pesos: s3.PesosScore) -> list[dict[str, Any]]:
    p = o.pontuado
    fatores = (
        ("score_demanda", p.demanda, pesos.demanda),
        ("score_espaco", p.espaco, pesos.espaco),
        ("score_concorrencia", p.concorrencia, pesos.concorrencia),
    )
    return [
        {
            "regra": regra,
            "valor": float(_arredondar(fator)),
            "limiar": float(_arredondar(peso)),
            "resultado": f"{_arredondar(fator * peso):.4f}",
        }
        for regra, fator, peso in fatores
    ]


textos_do_llm = st.text(alphabet="abcdefghij klmnopqrstuvwxyz", min_size=1, max_size=40).map(
    lambda t: t.strip() or "texto"
)


@settings(max_examples=100, deadline=None, suppress_health_check=SEM_LENTIDAO)
@given(caso=rankings(), texto=textos_do_llm)
def test_property_66_decisoes_do_card_de_mercado(
    caso: tuple[AnaliseMercado, s3.PesosScore], texto: str
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 66: Decisões explicadas no Card.
    No Mercado, cada Card tem os três itens do ``score_comb`` (regra, valor, limiar, resultado)
    no formato de ``decisoes.json``. O ``valor`` é o fator do S3, o ``limiar`` é o peso efetivo e
    o ``resultado`` é a contribuição do fator, iguais a uma referência em frações exatas. Trocar o
    texto da etapa IA (S4) por qualquer outro não muda ``decisoes``."""
    analise, pesos = caso
    assert analise.ranking is not None and analise.explicacao is not None
    resposta = _servico(analise).oportunidades(SELLER, correlacao="c-prop")
    for card, o in zip(resposta["itens"], analise.ranking.oportunidades, strict=True):
        assert erros_de_esquema("esquema_card/decisoes.json", card["decisoes"]) == []
        assert card["decisoes"] == _referencia(o, pesos)
    trocada = replace(
        analise,
        explicacao=replace(
            analise.explicacao,
            itens=tuple(
                replace(i, frases=(texto,), bullets=(texto,)) for i in analise.explicacao.itens
            ),
        ),
    )
    outra = _servico(trocada).oportunidades(SELLER, correlacao="c-prop")
    assert [c["decisoes"] for c in outra["itens"]] == [c["decisoes"] for c in resposta["itens"]]
