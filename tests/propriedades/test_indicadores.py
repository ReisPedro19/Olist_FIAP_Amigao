"""Properties 53 e 54 consolidadas (tarefa 21.6): indicadores de negócio, linhas de base e
métricas por agente.

- Property 53 (Req 25.1, 25.2, 25.4, 25.6, 25.8 a 25.16, 25.18): um único teste mede, com peças
  reais, ``v_indicadores`` (``dados.indicadores.indicadores``, vindo da 21.3) e ``v_linhas_base``
  (``sql/linhas_base.sql`` e ``dados.linhas_base.calcular_linhas_base``) sobre as tabelas da
  Carga_CSV com os tipos de ``dados.tipos``. Oráculos em ``tests/geradores/indicadores.py``.
- Property 54 (Req 22.3, 22.7, 25.3, 25.5; e 25.4 e 34.7, que as mesmas visões medem): um único
  teste compara ``v_metricas_agente`` (``dados.metricas_agente``, com o Estado em memória migrado e
  ``linhas_de_acao`` real para as reversões) e ``v_metricas_llm`` (``dados.metricas_llm``, a partir
  de eventos ``llm_chamada`` do Log_Estruturado por ``linhas_de_chamada``) com oráculos em
  ``tests/geradores/metricas.py``.

Os testes de propriedade anteriores ficam como "Apoio à Property N". Sem rede, sem credenciais e
sem data atual: a Data_Referencia é sorteada e passada a cada consulta.
"""

from __future__ import annotations

from datetime import date, datetime

import pytest
from hypothesis import HealthCheck, example, given, settings
from hypothesis import strategies as st

from olist.dados.indicadores import indicadores
from olist.dados.linhas_base import calcular_linhas_base
from olist.dados.metricas_agente import linhas_de_acao, metricas_agente
from olist.dados.metricas_llm import linhas_de_chamada, metricas_llm, precos_dos_perfis
from tests.geradores.indicadores import (
    INICIO,
    Base,
    Cenario,
    Pedido,
    PedidoBruto,
    bases,
    cenarios,
    conexao_bruta,
    conexao_indicadores,
    corte_do_mes,
    iguais,
    oraculo_indicadores,
    oraculo_linhas_base,
    order_id,
    pseudo,
)
from tests.geradores.metricas import (
    CenarioLLM,
    CenarioMetricas,
    cenarios_llm,
    cenarios_metricas,
    conexao_metricas,
    oraculo_llm,
    oraculo_metricas,
    so_ate_a_referencia,
    so_ate_a_referencia_llm,
)

SEM_LENTIDAO = [HealthCheck.too_slow, HealthCheck.data_too_large]

#: Exemplos mínimos achados pelo Hypothesis na 21.6 (defeitos de ``v_linhas_base``, pendência para o
#: ``engenheiro-dados``). ``C_MINIMO`` é um período qualquer de ``v_indicadores``, que passa.
_DIA = datetime(2018, 1, 1)
C_MINIMO = Cenario(
    (Pedido(0, 0, _DIA, 0, _DIA, datetime(2018, 1, 2)),), (), (), date(2018, 4, 1), _DIA.date(), 1
)
#: 25.11: um cliente de compra única com pagamento. A soma dos recorrentes é zero, então a receita
#: recorrente é 0 p.p.; a visão devolvia nulo (``sum`` com ``FILTER`` vazio).
B_SEM_RECORRENTE = Base(
    (0,), (PedidoBruto(0, 0, "delivered", _DIA, None, None),), (), ((0, 1),), ()
)
#: Taxas em [0, 1]: todo o pagamento (R$ 0,69) é de cliente recorrente. 100 · 0,69 / 0,69 em DOUBLE
#: dava 100,00000000000001 p.p.
B_TUDO_RECORRENTE = Base(
    (0,),
    (
        PedidoBruto(0, 0, "delivered", _DIA, None, None),
        PedidoBruto(1, 0, "delivered", _DIA, None, None),
    ),
    (),
    ((0, 69),),
    (),
)


def _verificar_linhas_base(b: Base) -> None:
    """25.8 a 25.16: ``v_linhas_base`` igual ao oráculo, com taxas em [0, 1] (p.p. em [0, 100]),
    notas em [1, 5], recompra + compra única = 100 p.p. e monotonia da recompra."""
    esperado = oraculo_linhas_base(b)
    with conexao_bruta(b) as con:
        obtidas = {x.linha_base: x for x in calcular_linhas_base(con)}
        assert set(obtidas) == set(esperado)
        for nome, e in esperado.items():
            x = obtidas[nome]
            assert (x.numerador, x.n) == (e.numerador, e.n), nome
            assert (x.valor_calculado is None) == (e.valor is None), nome
            if x.valor_calculado is None or e.valor is None:
                continue
            assert x.valor_calculado == pytest.approx(float(e.valor), rel=1e-9, abs=1e-9), nome
            if x.unidade == "nota":
                assert 1.0 <= x.valor_calculado <= 5.0, nome
            else:
                assert 0.0 <= x.valor_calculado / 100 <= 1.0, nome
        recompra = obtidas["recompra"].valor_calculado
        unica = obtidas["compra_unica"].valor_calculado
        assert (recompra is None) == (unica is None) == (not b.pedidos)
        if recompra is not None and unica is not None:
            assert recompra + unica == pytest.approx(100.0, abs=1e-9)
            assert obtidas["recompra"].numerador is not None
            assert obtidas["compra_unica"].numerador is not None
            assert obtidas["recompra"].numerador + obtidas["compra_unica"].numerador == (
                obtidas["recompra"].n
            )
        # Monotonia: um segundo pedido para um cliente de compra única não reduz a recompra.
        contagem: dict[int, int] = {}
        for p in b.pedidos:
            contagem[b.unico[p.customer]] = contagem.get(b.unico[p.customer], 0) + 1
        alvo = next((u for u, n in sorted(contagem.items()) if n == 1), None)
        if alvo is not None and recompra is not None:
            customer = b.unico.index(alvo)
            con.execute(
                "INSERT INTO orders (order_id, customer_id, order_status) "
                "VALUES (?, ?, 'canceled')",
                [order_id(10_000), f"c{customer}"],
            )
            depois = {x.linha_base: x for x in calcular_linhas_base(con)}
            novo = depois["recompra"].valor_calculado
            assert novo is not None and novo >= recompra
            assert depois["recompra"].n == obtidas["recompra"].n


def _verificar_indicadores(c: Cenario, outra_ref: date) -> None:
    """25.1, 25.2, 25.6, 25.8, 25.18: ``v_indicadores`` igual ao oráculo no período, a linha de base
    sem corte igual em qualquer Data_Referencia, limites e monotonia da recompra."""
    with conexao_indicadores(c) as con:
        linhas = {
            x.indicador: x for x in indicadores(con, c.ref, mes=c.mes, amostra_minima=c.minimo)
        }
        outra = {x.indicador: x for x in indicadores(con, outra_ref, amostra_minima=c.minimo)}
        corte = corte_do_mes(c)
        esperado = oraculo_indicadores(c, corte)
        base = oraculo_indicadores(c, None)
        for nome, (valor, motivo) in esperado.items():
            linha = linhas[nome]
            assert linha.data_referencia == corte
            assert iguais((linha.valor, linha.motivo), (valor, motivo)), nome
            if nome != "avaliacoes_baixas_sem_tratamento":  # a base de 25.18 é declarada
                base_valor = linha.base if isinstance(linha.base, float) else None
                assert (base_valor is None) == (base[nome][0] is None), nome
                if base_valor is not None:
                    assert base_valor == pytest.approx(base[nome][0], rel=1e-9, abs=1e-12), nome
                assert linha.base == outra[nome].base, nome
            if linha.valor is not None:
                limites = (1.0, 5.0) if linha.unidade == "nota" else (0.0, 1.0)
                assert limites[0] <= linha.valor <= limites[1], nome
        ate_o_corte: dict[int, int] = {}
        for p in c.pedidos:
            if p.comprado.date() <= corte:
                ate_o_corte[p.cliente] = ate_o_corte.get(p.cliente, 0) + 1
        unicos = sorted(k for k, n in ate_o_corte.items() if n == 1)
        if unicos and linhas["recompra"].valor is not None:
            novo = max(p.order for p in c.pedidos) + 1
            primeiro = next(p for p in c.pedidos if p.cliente == unicos[0])
            con.execute(
                "INSERT INTO v_reativacao_pedido VALUES (?, ?, 'delivered', ?)",
                [order_id(novo), pseudo(unicos[0]), primeiro.comprado],
            )
            depois = {
                x.indicador: x for x in indicadores(con, c.ref, mes=c.mes, amostra_minima=c.minimo)
            }
            assert depois["recompra"].valor is not None
            assert depois["recompra"].valor >= linhas["recompra"].valor


# Feature: olist-ai-agents-marketplace, Property 53: Cálculo dos indicadores de negócio
@settings(max_examples=200, deadline=None, suppress_health_check=SEM_LENTIDAO)
@given(
    c=cenarios(),
    outra_ref=st.dates(min_value=INICIO, max_value=date(2018, 11, 30)),
    b=bases(),
)
@example(c=C_MINIMO, outra_ref=date(2018, 1, 1), b=B_SEM_RECORRENTE)
@example(c=C_MINIMO, outra_ref=date(2018, 1, 1), b=B_TUDO_RECORRENTE)
def test_property_53_indicadores_e_linhas_base_iguais_a_referencia(
    c: Cenario, outra_ref: date, b: Base
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 53: Cálculo dos indicadores de negócio.

    Para qualquer conjunto gerado de clientes, pedidos, itens, pagamentos, avaliações e casos do
    Reviews_Alertas, e para qualquer Data_Referencia, as linhas de base de recompra, compra única,
    receita recorrente, pedidos entregues, nota média dos atrasados (Atraso_KPI), nota média no
    prazo, avaliações baixas em atrasos e concentração do top 10% de sellers, e o percentual de
    avaliações baixas sem tratamento medido pelos ``caso_review`` sem primeira resposta, são iguais
    aos de uma implementação de referência simples, não mudam quando a Data_Referencia muda, as
    taxas ficam em [0, 1], as notas ficam em [1, 5], recompra e compra única somam 1, e acrescentar
    um segundo pedido a um cliente de compra única não reduz a taxa de recompra.
    """
    _verificar_indicadores(c, outra_ref)
    _verificar_linhas_base(b)


# Feature: olist-ai-agents-marketplace, Property 54: Métricas por agente
@settings(max_examples=150, deadline=None, suppress_health_check=SEM_LENTIDAO)
@given(m=cenarios_metricas(), llm=cenarios_llm())
def test_property_54_metricas_por_agente_iguais_a_referencia(
    m: CenarioMetricas, llm: CenarioLLM
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 54: Métricas por agente.

    Para qualquer conjunto de Cards, feedbacks, ações, casos e eventos dos grupos de reativação, as
    métricas de confiança, precisão, adoção, escalonamento e as taxas de entrega, clique, compra e
    opt-out por grupo são iguais às de uma implementação de referência, ficam em [0, 1] e são nulas
    com motivo ``sem_base`` quando o denominador é zero. O grupo abaixo de ``amostra_minima`` sai
    com ``amostra_baixa`` e numerador nulo, e nada depois da Data_Referencia entra. O uso de LLM
    por agente e perfil (``v_metricas_llm``) segue as mesmas regras.
    """
    # v_metricas_agente (22.3, 22.7, 25.3, 25.4, 25.5)
    esperado = oraculo_metricas(m)
    with conexao_metricas(m) as con:
        obtidas = metricas_agente(
            con,
            m.ref,
            cards=m.cards,
            feedbacks=m.feedbacks,
            acoes=linhas_de_acao(m.acoes),
            amostra_minima=m.minimo,
        )
    chaves = [(x.agente, x.mes, x.periodo, x.grupo, x.metrica) for x in obtidas]
    assert len(chaves) == len(set(chaves))
    assert set(chaves) == set(esperado)
    for x in obtidas:
        e = esperado[x.agente, x.mes, x.periodo, x.grupo, x.metrica]
        assert (x.unidade, x.numerador, x.denominador, x.motivo) == (
            e.unidade,
            e.numerador,
            e.denominador,
            e.motivo,
        ), x
        assert (x.valor is None) == (e.valor is None), x
        if x.valor is not None and e.valor is not None:
            assert x.valor == pytest.approx(e.valor, rel=1e-9, abs=1e-9), x
        assert x.mes <= m.ref
        if x.metrica == "clique":  # MA-P12: sem fonte, nulo com motivo próprio
            assert (x.numerador, x.valor, x.motivo) == (None, None, "sem_fonte"), x
        elif x.unidade == "taxa":
            if x.denominador == 0:
                assert (x.valor, x.motivo) == (None, "sem_base"), x
            if x.valor is not None:
                assert 0.0 <= x.valor <= 1.0, x
        elif x.unidade == "diferenca" and x.valor is not None:
            assert -1.0 <= x.valor <= 1.0, x
        if x.motivo == "amostra_baixa" and x.unidade == "taxa":
            assert x.numerador is None and x.denominador is not None
            assert 0 < x.denominador < m.minimo
    # Nada depois da Data_Referencia: tirar o que vem depois dela não muda nenhuma linha.
    cortado = so_ate_a_referencia(m)
    with conexao_metricas(cortado) as con:
        sem_futuro = metricas_agente(
            con,
            m.ref,
            cards=cortado.cards,
            feedbacks=cortado.feedbacks,
            acoes=linhas_de_acao(cortado.acoes),
            amostra_minima=m.minimo,
        )
    assert sem_futuro == obtidas

    # v_metricas_llm (34.7): uso de LLM por agente, mês e perfil.
    chamadas = linhas_de_chamada(llm.eventos)
    precos = precos_dos_perfis(llm.perfis)
    with conexao_metricas(None) as con:
        uso = metricas_llm(con, llm.ref, chamadas=chamadas, precos=precos)
        sem_futuro_llm = metricas_llm(
            con,
            llm.ref,
            chamadas=linhas_de_chamada(so_ate_a_referencia_llm(llm).eventos),
            precos=precos,
        )
    esperado_llm = oraculo_llm(llm)
    assert [(u.agente, u.mes, u.perfil) for u in uso] == sorted(esperado_llm)
    for u in uso:
        e = esperado_llm[u.agente, u.mes, u.perfil]
        assert (u.chamadas, u.tokens_entrada, u.tokens_saida, u.tokens, u.chamadas_fallback) == (
            e.chamadas,
            e.tokens_entrada,
            e.tokens_saida,
            e.tokens_entrada + e.tokens_saida,
            e.chamadas_fallback,
        ), u
        assert u.chamadas >= 1 and u.mes <= llm.ref
        assert 0.0 <= u.taxa_fallback <= 1.0
        assert u.taxa_fallback == pytest.approx(float(e.taxa_fallback), rel=1e-12)
        assert u.custo_estimado == pytest.approx(float(e.custo), abs=1e-6)
        assert u.latencia_media_ms == pytest.approx(float(e.latencia_media), abs=0.05 + 1e-9)
    assert sem_futuro_llm == uso
