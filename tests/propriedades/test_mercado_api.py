"""Propriedades da API do Mercado (tarefas 18.8 e 18.10): o trecho do Mercado da Property 66.
Requisitos: 48.2, 48.3 e 48.10. O ranking vem do S3 real (``pontuar`` sobre universos sorteados),
o texto vem do Texto_Padrao do S4 e o Card sai do ``ServicoMercado`` com o Montador de Card de
verdade, sem banco, sem rede e sem credenciais, com no mínimo 100 exemplos. A Property 66 aqui
cobre o Card do Mercado, com ``decisoes`` calculadas pelo S3 (REGRA, A4 de
``docs/decisoes/mercado-api.md``) e conferidas contra uma referência em frações exatas;
``tests/propriedades/test_api_cards.py`` cobre o Amigão pelas ``RegraDecisao`` do Montador.
A Property 23 (origem do card de mercado) foi para ``tests/propriedades/test_mercado.py`` na
tarefa 18.10, que reaproveita ``_analise`` e ``_servico`` daqui.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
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
from olist.api.erros import CodigoErro, ErroApi
from olist.api.montador_card import MontadorCard
from olist.api.rotas.mercado import ServicoMercado
from olist.nucleo.acoes import RepositorioCardsEmMemoria
from olist.nucleo.configuracao.heranca import resolver
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.agentes.test_mercado_s3_concorrencia_ranking import universos
from tests.api.apoio_mercado import AnalisadorFixo
from tests.api.contratos import erros_de_esquema
from tests.geradores.decisoes import SaidaDeLlm, saidas_de_llm
from tests.geradores.mercado import CONJUNTO_BASE, pesos_de_configuracao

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
    universo: list[s3.Candidato],
    pesos: s3.PesosScore,
    mostrar: int,
    extra_piso: int,
    *,
    referencia: date = REF,
    seller: str = SELLER,
    versao: int = 1,
    parametros: s3.ParametrosRanking | None = None,
) -> AnaliseMercado:
    """Análise do assinante com as ``mostrar`` melhores do universo e o texto padrão do S4.
    ``referencia``, ``seller``, ``versao`` e ``parametros`` têm os padrões da 18.8; a 18.10 os
    varia (Properties 23, 48 e 66 em ``test_mercado.py`` e abaixo)."""
    parametros = replace(parametros or PARAMETROS, pesos=pesos)
    pontuados = s3.pontuar(universo, pesos)
    todas = tuple(
        s3.Oportunidade(
            oportunidade_id=s3.identificador_oportunidade(
                seller, referencia, p.candidato.categoria, p.candidato.uf
            ),
            pontuado=p,
            confianca=s3.classificar_confianca(p.candidato.n_amostra, parametros),
            data_referencia=referencia,
            pesos=pesos,
        )
        for p in pontuados
    )
    topo = todas[:mostrar]
    atingiram = len(universo) + extra_piso
    resultado = s3.ResultadoRanking(
        seller_id=seller,
        data_referencia=referencia,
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
        aviso_lista=aviso_da_lista(len(itens), atingiram, omitidas_por_corte=0),
        aviso_perfil=None,
        atingiram_piso=atingiram,
    )
    return AnaliseMercado(
        seller,
        referencia,
        versao,
        ResultadoPortao(seller, True, "plus"),
        atualidade=ResultadoAtualidade(True, referencia, "carga-1", len(universo), None),
        ranking=resultado,
        explicacao=explicacao,
    )


def _servico(analise: AnaliseMercado) -> ServicoMercado:
    """Serviço da API sobre a análise, na Data_Referencia e na ``versao_config`` dela."""
    log = LogEstruturado(RepositorioLogEmMemoria(), lambda: INSTANTE)
    referencia, versao = analise.data_referencia, analise.versao_config
    return ServicoMercado(
        analisador=AnalisadorFixo({analise.seller_id: analise}),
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
        data_referencia=lambda: referencia,
        versao_config=lambda: versao,
        agente_habilitado=lambda: True,
        modo_simulado=lambda: True,
        conteudo_do_relatorio=conteudo_de_leitura,
    )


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


#: Fator do ``score_comb`` de cada regra de ``decisoes`` e a chave dele em ``ranking.pesos``.
FATOR_DA_REGRA = {
    "score_demanda": "demanda",
    "score_espaco": "espaco",
    "score_concorrencia": "concorrencia",
}


def _servico_de_versoes() -> ServicoVersoes:
    servico = ServicoVersoes(RepositorioVersoesEmMemoria(), lambda: INSTANTE)
    servico.registrar_inicial(copy.deepcopy(CONJUNTO_BASE), "qa-testes")
    return servico


@st.composite
def rankings_versionados(draw: st.DrawFn) -> tuple[AnaliseMercado, Mapping[str, Any]]:
    """Histórico de 0 a 3 edições de ``ranking.pesos`` gravadas pelo Serviço de Configuração (que
    as valida de verdade), uma ``versao_config`` qualquer desse histórico e a análise do seller
    com os pesos efetivos dela. Devolve também os valores efetivos dessa versão."""
    servico = _servico_de_versoes()
    for _ in range(draw(st.integers(0, 3))):
        documento = copy.deepcopy(dict(servico.conjunto_em().agentes["mercado"]))  # type: ignore[union-attr]
        documento["ranking"] = {**documento["ranking"], "pesos": draw(pesos_de_configuracao())}
        servico.aplicar("mercado", documento, "qa-testes")
    versao = draw(st.integers(1, servico.versao_atual()))
    valores = resolver(servico.conjunto_em(versao), "mercado").valores  # type: ignore[arg-type]
    parametros = s3.ParametrosRanking.de_valores(valores)
    universo = draw(universos())
    cheio = min(5, len(universo))
    analise = _analise(
        universo,
        parametros.pesos,
        draw(st.one_of(st.just(cheio), st.integers(min(1, cheio), cheio))),
        draw(st.integers(0, 6)),
        versao=versao,
        parametros=parametros,
    )
    event(f"versao_antiga={versao != servico.versao_atual()}")
    return analise, valores


def _com_texto(analise: AnaliseMercado, frases: Sequence[str], bullets: Sequence[str]) -> Any:
    """A mesma análise com o texto da etapa IA (S4) trocado em todas as oportunidades."""
    assert analise.explicacao is not None
    itens = tuple(
        replace(i, frases=tuple(frases), bullets=tuple(bullets), texto_padrao=False)
        for i in analise.explicacao.itens
    )
    return replace(analise, explicacao=replace(analise.explicacao, itens=itens))


# Feature: olist-ai-agents-marketplace, Property 66: Decisões explicadas no Card
@settings(max_examples=100, deadline=None, suppress_health_check=SEM_LENTIDAO)
@given(caso=rankings_versionados(), llm=saidas_de_llm())
def test_property_66_decisoes_do_card_de_mercado(
    caso: tuple[AnaliseMercado, Mapping[str, Any]], llm: SaidaDeLlm
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 66: Decisões explicadas no Card.
    Para qualquer Card gerado, cada item de ``decisoes`` tem ``resultado`` coerente com o
    ``valor`` e o ``limiar`` da regra, calculado por uma implementação de referência da própria
    regra, o ``limiar`` é igual ao valor efetivo da Configuracao_Agente da ``versao_config`` do
    Card, e o ``valor`` é igual ao valor presente na saída do Subagente_SQL ou do Subagente_Regra
    correspondente. Com o LLM trocado por qualquer saída (inclusive adversarial), a lista
    ``decisoes`` do Card não muda. (Req 48.2, 48.3, 48.10.)
    No Mercado: os três fatores do ``score_comb`` do S3, com o peso de ``ranking.pesos`` da versão
    do Card (não a vigente) e a contribuição do fator em 4 casas."""
    analise, valores = caso
    assert analise.ranking is not None
    resposta = _servico(analise).oportunidades(analise.seller_id, correlacao="c-prop")
    pesos = valores["ranking"]["pesos"]
    for card, o in zip(resposta["itens"], analise.ranking.oportunidades, strict=True):
        assert card["versao_config"] == analise.versao_config
        assert erros_de_esquema("esquema_card/decisoes.json", card["decisoes"]) == []
        assert card["decisoes"] == _referencia(o, o.pesos)
        for d in card["decisoes"]:
            assert d["limiar"] == float(
                _arredondar(Fraction(str(pesos[FATOR_DA_REGRA[d["regra"]]])))
            )
        assert [d["valor"] for d in card["decisoes"]] == [
            float(_arredondar(f))
            for f in (o.pontuado.demanda, o.pontuado.espaco, o.pontuado.concorrencia)
        ]
    base = {c["corpo"]["oportunidade_id"]: c["decisoes"] for c in resposta["itens"]}
    try:
        outra = _servico(_com_texto(analise, llm.frases, llm.bullets)).oportunidades(
            analise.seller_id, correlacao="c-prop"
        )
    except ErroApi as erro:  # texto com PII: o Card é descartado, nunca sai com outra decisão
        assert erro.codigo is CodigoErro.CARD_INVALIDO
        event("texto_do_llm=card_descartado")
        return
    event("texto_do_llm=card_entregue")
    for card in outra["itens"]:
        assert card["decisoes"] == base[card["corpo"]["oportunidade_id"]]
