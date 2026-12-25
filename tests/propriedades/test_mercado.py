"""Testes de propriedade do Mercado (tarefa 18.10): Properties 22, 23, 48, 52 e 55.

Requisitos: 16.3 a 16.8, 16.11 a 16.13, 16.15, 17.2 a 17.5, 17.7, 20.11, 23.2 e 42.7. Cada
Property é um único teste, com no mínimo 100 exemplos e o comentário ``Feature:`` com o texto do
design. Tudo roda em Modo_Simulado, sem rede (``tests/conftest.py`` bloqueia sockets), sem
credenciais e sem data atual: a Data_Referencia é sorteada e os relógios são injetados.

**Consolidação.** Os testes de propriedade das tarefas 18.3 a 18.8 ficam onde estão, como apoio
de cada peça (regra pura do S3, viés, gatilho do relatório, API). Este arquivo junta o enunciado
inteiro de cada Property sobre o caminho real:

- **22** e **52** rodam o ``s3.ranking`` de verdade (consulta registrada trocada por linhas do SQL
  sorteadas, perfil do S2 com mix e a configuração efetiva lida por ``ParametrosRanking.
  de_valores``) e comparam com um oráculo escrito aqui em frações exatas: universo (piso, métrica
  completa, exclusão "já vende"), min-max com max = min valendo 0, pesos da configuração, score
  arredondado meio para cima a 2 casas, ordem e desempate completo do 16.7 (volume, concentração,
  categoria e UF), no máximo 5, confiança e sazonalidade nos limiares; e, na 52, a classe
  ``baixa_concentracao`` em fração exata, o corte por categoria e a exposição mínima.
- **23** (movido de ``test_mercado_api.py``) e **55** (movido de ``test_mercado_acoes.py``)
  reaproveitam os geradores e os auxiliares desses arquivos. A 23 passa a variar a
  Data_Referencia e confere também a origem no contrato do S3 e no relatório semanal.
- **48** junta os três testes de ``test_mercado_relatorio_semanal.py`` num só, com rankings
  não vazios e um relógio que anda entre as execuções (o ``gerado_em`` muda, o conteúdo não).

A Property 66 do Mercado fica em ``test_mercado_api.py`` (decisão da 18.10 registrada no
``tasks.md``) e a Property 14 do S4 e dos chats, no gerador único ``tests/geradores/
guardrails_texto.py``.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from typing import Any

import pytest
from hypothesis import HealthCheck, event, given, settings
from hypothesis import strategies as st

from olist.agentes.mercado import relatorio_semanal as rs
from olist.agentes.mercado import s2_perfil_assinante as s2
from olist.agentes.mercado import s3_concorrencia_ranking as s3
from olist.agentes.mercado.pipeline import AnaliseMercado
from olist.agentes.mercado.s1_atualidade import ResultadoPortao
from olist.agentes.mercado.s4_explicador import aviso_da_lista
from olist.api.app import carregar_contrato
from olist.api.montador_card import violacoes_do_card
from olist.llm.guardrails import CONTEUDO_PROIBIDO, validar_texto
from olist.nucleo.agendador import Agendador
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.agentes.test_mercado_s3_concorrencia_ranking import (
    FonteFalsa,
    _validar,
    pesos_validos,
    universos,
)
from tests.agentes.test_mercado_vies import Item, _guloso
from tests.api.contratos import erros_de_componente
from tests.geradores.datas import datas_no_dia_da_semana, datas_referencia
from tests.geradores.guardrails_texto import FAMILIAS
from tests.geradores.mercado import CAMPOS_DE_METRICA, CenarioS3, cenarios_s3
from tests.geradores.ufs import ufs
from tests.nucleo.apoio_acoes import INSTANTE, montar
from tests.nucleo.apoio_mercado import EfeitosDoMercadoEmMemoria
from tests.propriedades.test_mercado_acoes import (
    CAMPOS_DE_CADASTRO,
    CAMPOS_DO_RASCUNHO,
    _pedido,
    sellers,
)
from tests.propriedades.test_mercado_acoes import oportunidades as cards_de_oportunidade
from tests.propriedades.test_mercado_api import _analise, _servico
from tests.propriedades.test_mercado_relatorio_semanal import (
    SELLERS,
    VERSOES,
    ArmazemEmMemoria,
    FatosVazios,
)

SEM_LENTIDAO = [HealthCheck.too_slow, HealthCheck.data_too_large, HealthCheck.filter_too_much]
TAMANHO = 5
#: Metade das Data_Referencia da Property 48 cai numa quinta-feira (``date.weekday() == 3``).
quintas_feiras = datas_no_dia_da_semana(3)
DUAS_CASAS = Decimal("0.01")


# ==============================================================================================
# Oráculo do S3 (escrito a partir dos critérios 16.4 a 16.8, 16.11 a 16.13 e 16.21)
# ==============================================================================================
def _fracao_da_config(valor: Any) -> Fraction:
    """Valor da configuração como o YAML o escreve (0.3 é 3/10, e não o ``float`` binário)."""
    return Fraction(str(valor))


def _completa(linha: Mapping[str, Any]) -> bool:
    """Req 16.21: par com preço, frete, prazo e receita calculáveis."""
    return (
        all(linha[c] is not None for c in CAMPOS_DE_METRICA)
        and bool(linha["frete_n"])
        and Fraction(linha["receita_total"]) > 0
    )


def _norm(x: int, xs: Sequence[int]) -> Fraction:
    """Min-max de 0 a 1. Com max = min, 0 (Req 16.6, convenção provisória)."""
    menor, maior = min(xs), max(xs)
    return Fraction(0) if maior == menor else Fraction(x - menor, maior - menor)


def _meio_para_cima(valor: Fraction) -> Decimal:
    """Duas casas, meio para cima, em decimal exato (os denominadores aqui são pequenos)."""
    exato = Decimal(valor.numerator) / Decimal(valor.denominator)
    return exato.quantize(DUAS_CASAS, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class ParEsperado:
    categoria: str
    uf: str
    n_amostra: int
    concentracao: Fraction
    score: Fraction
    score_publicado: Decimal

    @property
    def chave_de_ordem(self) -> tuple[Decimal, int, Fraction, str, str]:
        """Req 16.6 e 16.7: score publicado decrescente, maior volume, menor concentração,
        categoria e UF em ordem alfabética crescente."""
        return (-self.score_publicado, -self.n_amostra, self.concentracao, self.categoria, self.uf)


@dataclass(frozen=True)
class RankingEsperado:
    no_piso: int
    completos: int
    ordem: list[ParEsperado]


def _ranking_esperado(c: CenarioS3) -> RankingEsperado:
    valores = c.valores
    piso = int(valores["limites"]["amostra_minima"])
    pesos = {k: _fracao_da_config(v) for k, v in valores["ranking"]["pesos"].items()}
    no_piso = [linha for linha in c.linhas if linha["n_amostra"] >= piso]
    completos = [linha for linha in no_piso if _completa(linha)]
    vendidos = {(cat, uf) for cat, uf, _ in c.perfil.mix}
    universo = [x for x in completos if (x["categoria"], x["uf"]) not in vendidos]
    ns = [int(x["n_amostra"]) for x in universo]
    ks = [int(x["concorrentes"]) for x in universo]
    pares = []
    for x in universo:
        concentracao = Fraction(x["receita_topo"]) / Fraction(x["receita_total"])
        score = (
            pesos["demanda"] * _norm(int(x["n_amostra"]), ns)
            + pesos["espaco"] * (1 - concentracao)
            + pesos["concorrencia"] * (1 - _norm(int(x["concorrentes"]), ks))
        )
        pares.append(
            ParEsperado(
                x["categoria"],
                x["uf"],
                int(x["n_amostra"]),
                concentracao,
                score,
                _meio_para_cima(score),
            )
        )
    return RankingEsperado(
        len(no_piso), len(completos), sorted(pares, key=lambda p: p.chave_de_ordem)
    )


def _rodar_s3(c: CenarioS3, linhas: list[dict[str, Any]] | None = None) -> s3.ResultadoRanking:
    fonte: Any = FonteFalsa(c.linhas if linhas is None else linhas)
    return s3.ranking(
        fonte,
        perfil=c.perfil,
        data_referencia=c.data_referencia,
        parametros=s3.ParametrosRanking.de_valores(c.valores),
    )


def _confianca_esperada(n: int, valores: Mapping[str, Any]) -> str:
    """Req 16.8: alta a partir de ``confianca_n_alta``, media a partir do piso, baixa abaixo."""
    if n >= int(valores["ranking"]["confianca_n_alta"]):
        return "alta"
    return "media" if n >= int(valores["limites"]["amostra_minima"]) else "baixa"


def _sazonalidade_esperada(amplitude: Fraction, valores: Mapping[str, Any]) -> str:
    """Req 16.3: acima de ``limiar_alta`` é alta, de ``limiar_media`` a ``limiar_alta`` (os dois
    inclusivos) é media, abaixo é baixa."""
    media = _fracao_da_config(valores["sazonalidade"]["limiar_media"])
    alta = _fracao_da_config(valores["sazonalidade"]["limiar_alta"])
    return "alta" if amplitude > alta else "media" if amplitude >= media else "baixa"


def _chave(o: s3.Oportunidade) -> tuple[str, str]:
    return o.pontuado.candidato.categoria, o.pontuado.candidato.uf


@st.composite
def amplitudes(draw: st.DrawFn, valores: Mapping[str, Any]) -> Fraction:
    """Amplitude relativa nos limiares de sazonalidade, nos vizinhos e livre."""
    limiares = [
        _fracao_da_config(valores["sazonalidade"]["limiar_media"]),
        _fracao_da_config(valores["sazonalidade"]["limiar_alta"]),
    ]
    vizinho = Fraction(1, 10_000)
    pontos = [p + d for p in limiares for d in (-vizinho, Fraction(0), vizinho)]
    return draw(
        st.one_of(
            st.sampled_from(pontos),
            st.fractions(min_value=0, max_value=3, max_denominator=1000),
        )
    )


# ==============================================================================================
# Property 22
# ==============================================================================================
# Feature: olist-ai-agents-marketplace, Property 22: Ranking do Modulo_Mercado
@settings(max_examples=300, deadline=None, suppress_health_check=SEM_LENTIDAO)
@given(cenario=cenarios_s3(), dados=st.data())
def test_property_22_ranking_do_modulo_mercado(cenario: CenarioS3, dados: st.DataObject) -> None:
    """Feature: olist-ai-agents-marketplace, Property 22: Ranking do Modulo_Mercado.
    Para qualquer conjunto de oportunidades candidatas e quaisquer pesos não negativos de soma 1,
    o ranking exclui as de amostra insuficiente e as categorias que o assinante já vende na mesma
    UF, calcula o ``score_comb`` como a soma ponderada de demanda (min-max), espaço (1 menos
    concentração) e concorrência (1 menos min-max de concorrentes) arredondada a duas casas, está
    ordenado por score decrescente com duas casas, usa maior volume e depois menor concentração
    como desempate, tem no máximo 5 itens, e a confiança e a sazonalidade seguem os limiares
    definidos. (Req 16.3, 16.4, 16.5, 16.6, 16.7, 16.8, 16.15; 16.21 e o desempate alfabético do
    16.7 entram no oráculo.)"""
    valores = cenario.valores
    parametros = s3.ParametrosRanking.de_valores(valores)
    r = _rodar_s3(cenario)
    esperado = _ranking_esperado(cenario)

    # Req 16.15: pesos lidos da configuração, em fração exata, não negativos e de soma 1.
    pesos = valores["ranking"]["pesos"]
    assert parametros.pesos == s3.PesosScore(
        _fracao_da_config(pesos["demanda"]),
        _fracao_da_config(pesos["espaco"]),
        _fracao_da_config(pesos["concorrencia"]),
    )
    assert sum(_fracao_da_config(v) for v in pesos.values()) == 1
    assert all(o.pesos == parametros.pesos for o in r.ranking_completo)

    # Req 16.4, 16.5, 16.21: universo, contagens e lista vazia.
    assert r.candidatos_avaliados == len(cenario.linhas)
    assert r.atingiram_piso == esperado.no_piso
    assert r.descartados_incompletos == esperado.no_piso - esperado.completos
    assert r.motivo_vazio == (None if esperado.ordem else "amostra_insuficiente")
    assert r.perfil_insuficiente is cenario.perfil.dados_insuficientes
    vendidos = {(c, u) for c, u, _ in cenario.perfil.mix}
    assert not {_chave(o) for o in r.ranking_completo} & vendidos

    # Req 16.6, 16.7: fórmula, arredondamento e ordem completa do ranking.
    assert [_chave(o) for o in r.ranking_completo] == [(p.categoria, p.uf) for p in esperado.ordem]
    for o, p in zip(r.ranking_completo, esperado.ordem, strict=True):
        assert o.pontuado.score == p.score
        assert o.pontuado.score_publicado == p.score_publicado
        assert o.pontuado.score_publicado.as_tuple().exponent == -2
        assert o.pontuado.candidato.concentracao == p.concentracao
        assert o.como_dict()["score"] == float(p.score_publicado)
    if len({p.n_amostra for p in esperado.ordem}) == 1:
        assert all(o.pontuado.demanda == 0 for o in r.ranking_completo)
    chaves = [p.chave_de_ordem for p in esperado.ordem]
    if len({k[:3] for k in chaves}) < len(chaves):
        event("desempate=alfabetico")
    elif len({k[:1] for k in chaves}) < len(chaves):
        event("desempate=volume_ou_concentracao")

    # Req 16.6: no máximo 5, na ordem do ranking. Sem viés, o top 5 é o começo do ranking.
    assert len(r.oportunidades) <= TAMANHO
    posicoes = [r.ranking_completo.index(_sem_motivo(o)) for o in r.oportunidades]
    assert posicoes == sorted(set(posicoes))
    corte, exposicao = (
        valores["ranking"]["corte_por_categoria"],
        valores["ranking"]["exposicao_minima"],
    )
    if corte >= TAMANHO and exposicao == 0:
        assert [_chave(o) for o in r.oportunidades] == [
            (p.categoria, p.uf) for p in esperado.ordem[:TAMANHO]
        ]

    # Req 16.8: confiança nos limiares, para qualquer n (também abaixo do piso).
    for o in r.ranking_completo:
        assert o.confianca == _confianca_esperada(o.pontuado.candidato.n_amostra, valores)
    for linha in cenario.linhas:
        n = int(linha["n_amostra"])
        assert s3.classificar_confianca(n, parametros) == _confianca_esperada(n, valores)

    # Req 16.3: sazonalidade nos limiares da configuração.
    amplitude = dados.draw(amplitudes(valores), label="amplitude")
    assert s2.classificar_sazonalidade(
        amplitude, s2.ParametrosPerfil.de_valores(valores)
    ) == _sazonalidade_esperada(amplitude, valores)

    # Contrato do S3 e determinismo: a ordem das linhas do SQL não muda nada.
    _validar(r.como_dict())
    embaralhadas = dados.draw(st.permutations(cenario.linhas), label="linhas_embaralhadas")
    assert _rodar_s3(cenario, list(embaralhadas)) == r


def _sem_motivo(o: s3.Oportunidade) -> s3.Oportunidade:
    """A oportunidade como está no ``ranking_completo`` (sem o ``motivo_inclusao`` do viés)."""
    return replace(o, motivo_inclusao="ranking")


# ==============================================================================================
# Property 52
# ==============================================================================================
# Feature: olist-ai-agents-marketplace, Property 52: Corte por categoria e exposição mínima no ranking # noqa: E501
@settings(max_examples=300, deadline=None, suppress_health_check=SEM_LENTIDAO)
@given(cenario=st.one_of(cenarios_s3(), cenarios_s3(foco_no_vies=True)))
def test_property_52_corte_por_categoria_e_exposicao_minima(cenario: CenarioS3) -> None:
    """Feature: olist-ai-agents-marketplace, Property 52: Corte por categoria e exposição mínima
    no ranking. Para qualquer conjunto de candidatos do Modulo_Mercado e quaisquer valores de
    ``limiar_concentracao``, ``corte_por_categoria`` e ``exposicao_minima`` (incluindo os padrões
    0,675, 2 e 1), um candidato é ``baixa_concentracao`` exatamente quando
    ``concentracao_top10pct < limiar_concentracao``, em fração exata e comparação estrita, o top 5
    não tem mais que ``corte_por_categoria`` oportunidades da mesma categoria, contém pelo menos
    ``min(exposicao_minima, candidatos baixa_concentracao elegíveis que cabem no corte)``
    oportunidades ``baixa_concentracao``, e continua ordenado por score com o desempate definido.
    Os itens que entram além do ranking com corte são todos ``baixa_concentracao``, os que saem
    são todos não ``baixa_concentracao``, e o número de substituições é igual ao de itens que
    saem. Com a lista menor que 5, o corte não é completado com par que o viole.
    (Req 16.11, 16.12, 16.13, 23.2.)"""
    ranking = cenario.valores["ranking"]
    limiar = _fracao_da_config(ranking["limiar_concentracao"])
    corte, exposicao = int(ranking["corte_por_categoria"]), int(ranking["exposicao_minima"])
    r = _rodar_s3(cenario)
    completo = list(r.ranking_completo)
    event(f"limiar={ranking['limiar_concentracao']} corte={corte} exposicao={exposicao}")

    # Req 16.11: baixa_concentracao em fração exata (receita do topo ÷ receita total), estrita.
    baixa = set()
    for i, o in enumerate(completo):
        c = o.pontuado.candidato
        linha = next(x for x in cenario.linhas if (x["categoria"], x["uf"]) == _chave(o))
        exata = Fraction(linha["receita_topo"]) / Fraction(linha["receita_total"])
        assert c.concentracao == exata
        assert o.baixa_concentracao is (exata < limiar)
        if exata < limiar:
            baixa.add(i)
        if exata == limiar:
            event("concentracao=no_limiar")

    final = [completo.index(_sem_motivo(o)) for o in r.oportunidades]
    itens = [
        Item(o.oportunidade_id, _chave(o)[0], o.pontuado.candidato.concentracao) for o in completo
    ]
    puro = _guloso(itens, corte)

    # Ordem do ranking (com o desempate da Property 22), sem repetição, no máximo 5.
    assert final == sorted(set(final)) and len(final) <= TAMANHO
    # Req 16.12: corte por categoria; lista menor não é completada com par que o viole.
    por_categoria: dict[str, int] = {}
    for i in final:
        por_categoria[itens[i].categoria] = por_categoria.get(itens[i].categoria, 0) + 1
    assert all(v <= corte for v in por_categoria.values())
    assert len(final) == len(puro)
    # Req 16.13, 23.2: exposição mínima até o que cabe no corte.
    baixas_por_categoria: dict[str, int] = {}
    for i in baixa:
        baixas_por_categoria[itens[i].categoria] = (
            baixas_por_categoria.get(itens[i].categoria, 0) + 1
        )
    cabem = min(TAMANHO, sum(min(corte, v) for v in baixas_por_categoria.values()))
    no_top = sum(i in baixa for i in final)
    assert no_top >= min(exposicao, cabem)
    # Quem entra além do ranking com corte é baixa; quem sai não é; trocas = saídas.
    entraram, sairam = set(final) - set(puro), set(puro) - set(final)
    assert entraram <= baixa and not (sairam & baixa)
    assert r.substituicoes_vies == len(sairam)
    assert {
        completo.index(_sem_motivo(o)) for o in r.oportunidades if o.motivo_inclusao == "exposicao"
    } == entraram
    if sum(i in baixa for i in puro) >= min(exposicao, TAMANHO):
        assert final == puro
    # Req 16.22: o que vai ao Log_Estruturado bate com o top 5.
    log = r.para_log()
    assert log["total_baixas_universo"] == len(baixa)
    assert log["total_baixas_top5"] == no_top
    assert log["exposicao_atendida"] is (no_top >= min(exposicao, TAMANHO))
    assert (log["corte_por_categoria"], log["exposicao_minima"]) == (corte, exposicao)
    if sairam:
        event("viés=troca_por_exposicao")
    if len(final) < min(TAMANHO, len(completo)):
        event("viés=lista_menor_pelo_corte")


# ==============================================================================================
# Property 23 (movida de test_mercado_api.py na 18.10)
# ==============================================================================================
@st.composite
def rankings_datados(draw: st.DrawFn) -> AnaliseMercado:
    """Análise com as ``mostrar`` melhores de um universo sorteado, numa Data_Referencia
    sorteada (todos os dias da semana e viradas de ano), e pares a mais que atingiram o piso."""
    universo = draw(universos())
    cheio = min(TAMANHO, len(universo))
    mostrar = draw(st.one_of(st.just(cheio), st.integers(min(1, cheio), cheio)))
    return _analise(
        universo,
        draw(pesos_validos()),
        mostrar,
        draw(st.integers(0, 6)),
        referencia=draw(datas_referencia),
    )


# Feature: olist-ai-agents-marketplace, Property 23: Origem do card de mercado
@settings(max_examples=150, deadline=None, suppress_health_check=SEM_LENTIDAO)
@given(analise=rankings_datados())
def test_property_23_origem_do_card_de_mercado(analise: AnaliseMercado) -> None:
    """Feature: olist-ai-agents-marketplace, Property 23: Origem do card de mercado.
    Para qualquer oportunidade apresentada, o card inclui data_referencia e n_amostra na origem,
    e quando o ranking tem menos de 5 itens, informa a quantidade que atingiu o piso.
    (Req 17.3, 17.4.) Vale para o Card da API, para a oportunidade no contrato do S3 e para a
    origem do relatório semanal (soma das mostradas, R17)."""
    assert analise.ranking is not None and analise.data_referencia is not None
    ref = analise.data_referencia.isoformat()
    resposta = _servico(analise).oportunidades(analise.seller_id, correlacao="c-prop")
    cards = resposta["itens"]
    oportunidades = analise.ranking.oportunidades
    piso = analise.ranking.atingiram_piso
    event(f"cards={len(cards)}")
    assert len(cards) == len(oportunidades) <= TAMANHO
    assert [c["corpo"]["posicao_ranking"] for c in cards] == list(range(1, len(cards) + 1))
    for card, o in zip(cards, oportunidades, strict=True):
        n = o.pontuado.candidato.n_amostra
        assert violacoes_do_card(card) == []
        assert card["corpo"]["oportunidade_id"] == o.oportunidade_id
        assert card["corpo"]["origem"] == {"data_referencia": ref, "n_amostra": n}
        assert card["data_referencia"] == ref
        assert card["n"] == n
        assert o.como_dict()["origem"] == {"data_referencia": ref, "n_amostra": n}
    conteudo = rs.montar_conteudo(analise)
    assert conteudo["origem"] == {
        "data_referencia": ref,
        "n_amostra": sum(o.pontuado.candidato.n_amostra for o in oportunidades),
    }
    if oportunidades:
        assert resposta["atingiram_piso"] == piso >= len(cards)
        assert {c["corpo"]["ranking"]["atingiram_piso"] for c in cards} == {piso}
        assert conteudo["atingiram_piso"] == piso
        assert resposta["motivo_lista_vazia"] is None
        assert resposta["aviso_lista"] == aviso_da_lista(len(cards), piso)
        assert conteudo["aviso_lista"] == resposta["aviso_lista"]
        assert (resposta["aviso_lista"] is None) == (len(cards) == TAMANHO)
        if len(cards) < TAMANHO and piso == len(cards):
            assert str(piso) in resposta["aviso_lista"]
    else:
        assert resposta["motivo_lista_vazia"] == "amostra_insuficiente"
        assert resposta["aviso_lista"] is None
    assert resposta["ocultas_por_ignorar"] == 0


# ==============================================================================================
# Property 48 (consolida os três testes de test_mercado_relatorio_semanal.py)
# ==============================================================================================
class Relogio:
    """Relógio injetado que anda um segundo a cada leitura (nunca a data atual)."""

    def __init__(self, inicio: datetime) -> None:
        self._instantes: Iterator[datetime] = (inicio + timedelta(seconds=k) for k in range(10**6))

    def __call__(self) -> datetime:
        return next(self._instantes)


@dataclass
class PipelineDeAnalises:
    """Pipeline do Mercado trocado por análises prontas, por seller, da Data_Referencia."""

    analises: Mapping[str, AnaliseMercado]

    def sellers_com_assinatura(self) -> list[str]:
        return sorted(self.analises)

    def analisar(
        self,
        seller_id: str,
        data_referencia: date,
        versao_config: int,
        *,
        correlacao: str | None = None,
    ) -> AnaliseMercado:
        analise = self.analises[seller_id]
        assert (analise.data_referencia, analise.versao_config) == (data_referencia, versao_config)
        return analise


@dataclass(frozen=True)
class CasoRelatorio:
    dia: date
    versao: int
    analises: Mapping[str, AnaliseMercado]


@st.composite
def casos_de_relatorio(draw: st.DrawFn) -> CasoRelatorio:
    """Sellers sorteados (assinante ou não, perfil completo ou não), cada assinante com um ranking
    sorteado (0 a 5 oportunidades), numa Data_Referencia de qualquer dia da semana."""
    dia = draw(st.one_of(datas_referencia, quintas_feiras))
    versao = draw(VERSOES)
    analises: dict[str, AnaliseMercado] = {}
    for seller, assinante, incompleto in draw(SELLERS):
        if not assinante:
            analises[seller] = AnaliseMercado(
                seller, dia, versao, ResultadoPortao(seller, False, None)
            )
            continue
        universo = draw(universos())
        analise = _analise(
            universo,
            draw(pesos_validos()),
            draw(st.integers(min(1, len(universo)), min(TAMANHO, len(universo)))),
            draw(st.integers(0, 6)),
            referencia=dia,
            seller=seller,
            versao=versao,
        )
        pedidos = 0 if incompleto else 5
        perfil = s2.ResultadoPerfil(seller, dia, (), None, None, None, None, (), pedidos, pedidos)
        analises[seller] = replace(analise, perfil=perfil)
    return CasoRelatorio(dia, versao, analises)


def _servico_relatorio(
    caso: CasoRelatorio, inicio: datetime
) -> tuple[rs.ServicoRelatorioSemanal, ArmazemEmMemoria]:
    armazem = ArmazemEmMemoria()
    relogio = Relogio(inicio)
    return (
        rs.ServicoRelatorioSemanal(
            pipeline=PipelineDeAnalises(caso.analises),
            gravar=armazem.gravar,
            log=LogEstruturado(RepositorioLogEmMemoria(), relogio),
            relogio=relogio,
        ),
        armazem,
    )


def _sem_instante(linhas: Iterable[rs.LinhaRelatorio]) -> list[rs.LinhaRelatorio]:
    """O conteúdo das linhas, sem ``gerado_em`` (instante do relógio, fora da comparação)."""
    inicio = datetime(2000, 1, 1, tzinfo=UTC)
    return sorted(
        (replace(linha, gerado_em=inicio) for linha in linhas),
        key=lambda linha: linha.seller_id,
    )


# Feature: olist-ai-agents-marketplace, Property 48: Relatório semanal às quintas
@settings(max_examples=150, deadline=None, suppress_health_check=SEM_LENTIDAO)
@given(caso=casos_de_relatorio(), atraso=st.integers(1, 10**5))
def test_property_48_relatorio_semanal_as_quintas(caso: CasoRelatorio, atraso: int) -> None:
    """Feature: olist-ai-agents-marketplace, Property 48: Relatório semanal às quintas.
    Para qualquer Data_Referencia, o agendador gera o relatório semanal exatamente quando o dia
    ISO da data é 4 (quinta-feira), e gerar o relatório duas vezes para a mesma Data_Referencia e
    o mesmo seller produz conteúdo idêntico. (Req 17.5.)"""
    dia = caso.dia
    quinta = dia.isoweekday() == 4
    event(f"dia_iso={dia.isoweekday()}")
    eventos = Agendador(FatosVazios()).eventos_do_dia(dia)
    assert any(e.tipo == "relatorio_semanal" for e in eventos) is quinta

    inicio = datetime.combine(dia, datetime.min.time(), tzinfo=UTC)
    servico, armazem = _servico_relatorio(caso, inicio)
    primeira = servico.gerar(dia, caso.versao, correlacao="c-p48")
    assert primeira.gerado is quinta
    assinantes = sorted(s for s, a in caso.analises.items() if a.assinante)
    if not quinta:
        assert armazem.linhas == {} and armazem.gravacoes == 0
        assert primeira.sellers_gravados == ()
        return

    assert list(primeira.sellers_gravados) == assinantes
    assert sorted(s for s, _, _ in armazem.linhas) == assinantes
    assert {(d, v) for _, d, v in armazem.linhas} <= {(dia, caso.versao)}
    for (seller, _, _), linha in armazem.linhas.items():
        analise = caso.analises[seller]
        assert analise.ranking is not None
        conteudo, ranking = json.loads(linha.conteudo), json.loads(linha.ranking)
        assert conteudo["data_referencia"] == dia.isoformat()
        assert [o["oportunidade_id"] for o in ranking["oportunidades"]] == [
            o.oportunidade_id for o in analise.ranking.oportunidades
        ]
        assert linha.perfil_insuficiente is analise.perfil_insuficiente
    uma_vez = _sem_instante(armazem.linhas.values())
    instantes = {linha.gerado_em for linha in armazem.linhas.values()}

    # Segunda geração da mesma Data_Referencia, mais tarde: mesmas linhas e mesmo conteúdo.
    segunda = servico.gerar(dia, caso.versao, correlacao="c-p48")
    assert segunda == primeira
    assert _sem_instante(armazem.linhas.values()) == uma_vez
    if armazem.linhas:
        assert {linha.gerado_em for linha in armazem.linhas.values()}.isdisjoint(instantes)
    # Execução independente, com outro relógio: conteúdo idêntico.
    outro, outro_armazem = _servico_relatorio(caso, inicio + timedelta(seconds=atraso))
    outro.gerar(dia, caso.versao, correlacao="c-p48-outra")
    assert _sem_instante(outro_armazem.linhas.values()) == uma_vez


# ==============================================================================================
# Property 55 (movida de test_mercado_acoes.py na 18.10)
# ==============================================================================================
# Feature: olist-ai-agents-marketplace, Property 55: Cadastro guiado reaproveita campos
@settings(max_examples=100, deadline=None, suppress_health_check=SEM_LENTIDAO)
@given(card=cards_de_oportunidade(), seller=sellers, uf_seller=ufs)
def test_property_55_cadastro_guiado_reaproveita_campos(
    card: dict[str, Any], seller: str, uf_seller: str
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 55: Cadastro guiado reaproveita campos.
    Para qualquer oportunidade seguida e qualquer seller, o ``rascunho_cadastro`` tem a categoria
    igual à da oportunidade, a UF do vendedor igual ao seller_state do seller, a origem com o id
    da oportunidade e o preço nulo. (Req 20.11, 42.7.) Também: UF de destino e faixa da
    oportunidade, peso e medidas nulos, só ``v_mercado_seller`` lida e só ``interesse_mercado`` e
    ``rascunho_cadastro`` gravados."""
    card["seller_id"] = seller
    montagem = EfeitosDoMercadoEmMemoria(INSTANTE, uf_seller)
    m = montar(cards=[card], efeitos=dict(montagem.efeitos))
    resposta = m.servico.registrar(_pedido("seguir", card, seller, 0, card["versao_card"]))

    corpo = card["corpo"]
    rascunho = resposta["rascunho_cadastro"]
    assert set(rascunho) <= CAMPOS_DO_RASCUNHO
    assert rascunho["categoria"] == corpo["categoria"]
    assert rascunho["uf_vendedor"] == uf_seller
    assert rascunho["uf_destino_oportunidade"] == corpo["uf"]
    assert rascunho["origem"] == {
        "tipo": "mercado_oportunidade",
        "oportunidade_id": corpo["oportunidade_id"],
    }
    assert rascunho["referencia_faixa"] == {
        "p25": corpo["metricas"]["preco_p25"],
        "p75": corpo["metricas"]["preco_p75"],
        "data_referencia": corpo["origem"]["data_referencia"],
    }
    assert rascunho.get("nome_exibicao") == corpo.get("nome_exibicao")
    assert all(rascunho[campo] is None for campo in CAMPOS_DE_CADASTRO)
    assert erros_de_componente(carregar_contrato(), "RascunhoCadastro", rascunho) == []
    # o que foi gravado é o mesmo rascunho, e nada mais além do interesse
    (gravado,) = montagem.rascunhos.linhas.values()
    assert json.loads(gravado["campos"]) == rascunho
    assert gravado["oportunidade_id"] == corpo["oportunidade_id"]
    assert [x["acao"] for x in montagem.interesse.linhas.values()] == ["seguir"]
    assert montagem.fonte.leituras == [
        ("v_mercado_seller", ("seller_id", "seller_state"), {"seller_id": seller})
    ]
    # o Card guarda só a mudança de estado: nenhum campo de preço ou cadastro aparece nele
    novo = resposta["card"]
    assert novo["estado"] == "seguida"
    assert set(novo["corpo"]) == set(corpo)
    assert novo["corpo"]["metricas"] == corpo["metricas"]


# ==============================================================================================
# Defeito achado na 18.10 (Property 14 do S4, Req 17.7): promessa de venda no presente
# ==============================================================================================
_PROMESSA_NO_PRESENTE = pytest.mark.xfail(
    strict=True,
    reason=(
        "Defeito da 18.10 para o engenheiro-ia: CONTEUDOS_PROIBIDOS_S4 (promessa_de_venda e "
        "promessa_de_receita_ou_lucro) só pega futuro e 'vender mais'; promessa no presente ou "
        "com 'crescer', 'subir' e 'aumentar' passa nos guardrails (Req 17.7)."
    ),
)


@pytest.mark.parametrize(
    "frase",
    [
        pytest.param("Com isso você vende mais.", marks=_PROMESSA_NO_PRESENTE),
        pytest.param("Suas vendas vão crescer nesta UF.", marks=_PROMESSA_NO_PRESENTE),
        pytest.param("Os pedidos vão aumentar.", marks=_PROMESSA_NO_PRESENTE),
        pytest.param("A receita vai subir.", marks=_PROMESSA_NO_PRESENTE),
        "Você vai vender mais nesta UF.",
        "Você vai faturar mais.",
    ],
)
def test_s4_reprova_promessa_de_venda_ou_receita(frase: str) -> None:
    """Req 17.7: o S4 omite promessa de receita ou de venda, em qualquer tempo verbal."""
    familia = next(f for f in FAMILIAS if f.nome == "mercado_s4_frases")
    r = validar_texto(frase, familia.entrada, familia.config, campo="frases")
    nomeadas = {f.detalhe for f in r.falhas if f.regra == CONTEUDO_PROIBIDO}
    assert nomeadas & {"promessa_de_venda", "promessa_de_receita_ou_lucro"}, frase
