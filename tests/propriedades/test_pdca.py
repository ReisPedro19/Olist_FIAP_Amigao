"""Testes de propriedade do checkpoint PDCA mensal (tarefa 21.4; Req 22.4, 22.12, 7.8, 22.5).

O design não tem Property numerada para 22.4 e 22.12 (a matriz de testes as trata como exemplos).
Estes testes generalizam os exemplos de ``tests/observabilidade/test_pdca.py`` e cobrem os
aspectos das Properties 29 (round-trip) e 36 (versionamento) que o checkpoint toca. Cada teste
roda 100 exemplos ou mais, sem rede e sem data atual.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from olist.nucleo.configuracao.parametros import PARAMETROS_CALIBRAVEIS
from olist.observabilidade.pdca import (
    Checkpoint,
    ErroPdca,
    PedidoRevisao,
    RevisaoParametro,
    de_linha,
    id_do_checkpoint,
    mes_anterior,
    mes_do_checkpoint,
    para_linha,
    primeiro_dia_util,
    ultimo_dia,
)
from tests.observabilidade.apoio_pdca import ADMIN, ID, LIMIAR, REF, aplicar_valor, montar

CONFIGURACAO = settings(
    max_examples=100,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
NOMES = [p.nome for p in PARAMETROS_CALIBRAVEIS]
N_MEDIA = "amigao.confianca.n_media"
N_MEDIA_ORIGINAL = 10
DATAS = st.dates(min_value=date(2016, 1, 1), max_value=date(2030, 12, 31))
EMAILS = st.from_regex(r"[a-z]{3,8}@[a-z]{3,8}\.com\.br", fullmatch=True)


def _proximo_mes(mes: date) -> date:
    return ultimo_dia(mes) + timedelta(days=1)


# Feature: olist-ai-agents-marketplace, Req 22.4 (sem Property numerada no design): para qualquer
# Data_Referencia, o checkpoint devido é o do último mês M cujo primeiro dia útil de M + 1 já
# chegou. M + 1 nunca passa do mês da Data_Referencia e o corte (último dia de M) vem antes dela.
@CONFIGURACAO
@given(dia=DATAS)
def test_mes_do_checkpoint_e_o_ultimo_mes_vencido(dia: date) -> None:
    mes = mes_do_checkpoint(dia)
    assert mes.day == 1
    assert ultimo_dia(mes) < dia
    seguinte = _proximo_mes(mes)
    assert primeiro_dia_util(seguinte) <= dia
    # O mês depois de M ainda não venceu.
    depois = _proximo_mes(seguinte)
    assert depois > dia or primeiro_dia_util(depois) > dia
    assert primeiro_dia_util(seguinte).weekday() < 5
    assert seguinte <= dia.replace(day=1) <= _proximo_mes(seguinte)
    assert id_do_checkpoint(mes) == f"pdca-{mes:%Y-%m}"
    assert mes_anterior(seguinte) == mes


# Feature: olist-ai-agents-marketplace, Req 22.4 (sem Property numerada no design): para qualquer
# sequência de Data_Referencia, em qualquer ordem, cada mês devido é aberto uma única vez, o
# retrato só é montado na abertura e a chamada repetida devolve o checkpoint gravado.
@CONFIGURACAO
@given(dias=st.lists(st.dates(date(2017, 1, 1), date(2018, 12, 31)), min_size=1, max_size=8))
def test_abertura_e_idempotente_por_mes(dias: list[date]) -> None:
    m = montar()
    primeiros: dict[str, Checkpoint] = {}
    for dia in dias:
        c = m.servico.garantir(dia, correlacao="c")
        assert c.id == id_do_checkpoint(mes_do_checkpoint(dia))
        primeiros.setdefault(c.id, c)
        assert c == primeiros[c.id]
    assert {c.id for c in m.repo.listar()} == set(primeiros)
    assert len(m.retrato.chamadas) == len(primeiros)
    assert [c.mes for c in m.servico.listar()] == sorted(
        (c.mes for c in primeiros.values()), reverse=True
    )


_decisao = st.sampled_from(["mantido", "alterado"])


# Feature: olist-ai-agents-marketplace, Req 22.12 (sem Property numerada no design): para qualquer
# subconjunto de parâmetros registrados, o fechamento só acontece com todos registrados. Faltando
# algum, o erro cita exatamente os que faltam e nada é gravado. O checkpoint nunca muda a
# configuração (a versão vigente continua a 1).
@CONFIGURACAO
@given(registrados=st.sets(st.sampled_from(NOMES)), em_dois_passos=st.booleans())
def test_fecha_se_e_somente_se_todos_foram_registrados(
    registrados: set[str], em_dois_passos: bool
) -> None:
    m = montar()
    m.servico.garantir(REF, correlacao="c")
    revisoes = [PedidoRevisao(n, "mantido") for n in NOMES if n in registrados]
    if em_dois_passos:
        m.servico.registrar(
            ID, responsavel=ADMIN, data_referencia=REF, correlacao="c", revisoes=revisoes
        )
        revisoes = []
    antes = m.servico.obter(ID)
    faltando = [n for n in NOMES if n not in registrados]
    try:
        c = m.servico.registrar(
            ID,
            responsavel=ADMIN,
            data_referencia=REF,
            correlacao="c",
            revisoes=revisoes,
            fechar=True,
        )
    except ErroPdca as erro:
        assert faltando
        assert erro.violacoes == tuple((n, "parametro_sem_revisao") for n in faltando)
        assert m.servico.obter(ID) == antes
    else:
        assert not faltando
        assert c.fechado and c.responsavel == ADMIN and c.fechado_em == REF
    assert m.viva.vigente().versao == 1


# Feature: olist-ai-agents-marketplace, Property 36: Versionamento, rollback e falha de validação
# (aspecto do checkpoint, Req 22.5 e 7.8): para qualquer sequência de valores aplicados ao limiar
# depois da abertura, o registro nunca cria versão. O fechamento só aceita o alterado quando a
# vigente tem o novo valor, e ``versoes_aprovadas`` traz a primeira versão da sequência final em
# que o valor ficou igual ao novo.
@CONFIGURACAO
@given(
    valores=st.lists(
        st.one_of(st.sampled_from([0.6, 0.65, 0.7, 0.75]), st.sampled_from([11, 12])),
        min_size=0,
        max_size=6,
    ),
    novo=st.sampled_from([0.6, 0.65, 0.7, 0.75]),
)
def test_versao_aprovada_e_a_primeira_em_que_o_novo_valor_vale(
    valores: list[float | int], novo: float
) -> None:
    m = montar()
    m.servico.garantir(REF, correlacao="c")
    revisoes = [
        PedidoRevisao(n, "alterado", novo) if n == LIMIAR else PedidoRevisao(n, "mantido")
        for n in NOMES
    ]
    m.servico.registrar(
        ID, responsavel=ADMIN, data_referencia=REF, correlacao="c", revisoes=revisoes
    )
    assert m.viva.vigente().versao == 1
    # Inteiro troca outro parâmetro (``n_media``), que cria versão sem mexer no limiar. No fim,
    # ``n_media`` volta ao original para o mantido conferir.
    historico: list[tuple[int, float]] = [(1, 0.675)]
    for v in [*valores, N_MEDIA_ORIGINAL]:
        if isinstance(v, int):
            versao, limiar = aplicar_valor(m.viva, N_MEDIA, v), historico[-1][1]
        else:
            versao, limiar = aplicar_valor(m.viva, LIMIAR, v), v
        if versao != historico[-1][0]:
            historico.append((versao, limiar))
    try:
        c = m.servico.registrar(
            ID, responsavel=ADMIN, data_referencia=REF, correlacao="c", fechar=True
        )
    except ErroPdca as erro:
        assert historico[-1][1] != novo
        assert erro.violacoes == ((LIMIAR, "alteracao_nao_aplicada"),)
        return
    assert historico[-1][1] == novo
    esperada = historico[-1][0]
    for versao, valor in reversed(historico[1:]):
        if valor != novo:
            break
        esperada = versao
    assert c.versoes_aprovadas == (esperada,)
    assert m.viva.vigente().versao == historico[-1][0]


# Feature: olist-ai-agents-marketplace, Req 22.12 e 47.2 (sem Property numerada no design): para
# qualquer texto com e-mail em qualquer fase do PDCA, o registro é recusado com ``pii_no_texto``,
# o erro não repete o texto e nada é gravado.
@CONFIGURACAO
@given(
    fase=st.sampled_from(["plan", "do", "check", "act"]),
    antes=st.text(st.characters(categories=["L", "Zs"]), max_size=20),
    email=EMAILS,
)
def test_texto_com_pii_e_recusado(fase: str, antes: str, email: str) -> None:
    m = montar()
    inicial = m.servico.garantir(REF, correlacao="c")
    try:
        m.servico.registrar(
            ID,
            responsavel=ADMIN,
            data_referencia=REF,
            correlacao="c",
            decisoes={fase: f"{antes} {email}"},
        )
    except ErroPdca as erro:
        assert erro.violacoes == ((f"decisoes.{fase}", "pii_no_texto"),)
        assert email not in str(erro)
    else:
        raise AssertionError("texto com e-mail foi aceito")
    assert m.servico.obter(ID) == inicial


_valor: st.SearchStrategy[Any] = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(-(10**6), 10**6),
    st.floats(allow_nan=False, allow_infinity=False, width=32),
    st.text(max_size=12),
    st.lists(st.one_of(st.integers(0, 10**5), st.text(max_size=6)), max_size=4),
)
_texto_ou_nulo = st.one_of(st.none(), st.text(max_size=20))


@st.composite
def _checkpoints(draw: st.DrawFn) -> Checkpoint:
    mes = draw(st.dates(date(2016, 1, 1), date(2030, 12, 1))).replace(day=1)
    fechado = draw(st.booleans())
    parametros = tuple(
        RevisaoParametro(
            nome,
            draw(_valor),
            draw(st.sampled_from([None, "mantido", "alterado"])),
            draw(_valor),
            draw(st.one_of(st.none(), st.just(ADMIN))),
            draw(st.one_of(st.none(), DATAS)),
        )
        for nome in draw(st.lists(st.sampled_from(NOMES), unique=True, max_size=6))
    )
    return Checkpoint(
        id=id_do_checkpoint(mes),
        mes=f"{mes:%Y-%m}",
        data_referencia=draw(DATAS),
        versao_config=draw(st.integers(1, 500)),
        retrato=draw(
            st.dictionaries(
                st.text(max_size=8), st.one_of(st.integers(), st.text(max_size=8)), max_size=4
            )
        ),
        parametros=parametros,
        decisoes={f: draw(_texto_ou_nulo) for f in ("plan", "do", "check", "act")},
        versoes_aprovadas=tuple(sorted(draw(st.sets(st.integers(1, 500), max_size=3)))),
        fechado=fechado,
        responsavel=ADMIN if fechado else draw(st.one_of(st.none(), st.just(ADMIN))),
        fechado_em=draw(DATAS) if fechado else None,
    )


def _sem_tupla(valor: Any) -> Any:
    if isinstance(valor, list | tuple):
        return [_sem_tupla(v) for v in valor]
    return valor


# Feature: olist-ai-agents-marketplace, Property 29: Round-trip de JSON (aspecto do checkpoint):
# para qualquer checkpoint, gravar em primitivos (``para_linha``) e ler de volta (``de_linha``)
# produz um checkpoint igual, com os valores de configuração e as datas preservados.
@CONFIGURACAO
@given(c=_checkpoints())
def test_round_trip_da_linha_de_pdca_checkpoint(c: Checkpoint) -> None:
    volta = de_linha(para_linha(c))
    assert volta.id == c.id and volta.mes == c.mes
    assert (volta.data_referencia, volta.fechado_em) == (c.data_referencia, c.fechado_em)
    assert volta.retrato == c.retrato
    assert volta.decisoes == c.decisoes
    assert volta.versoes_aprovadas == c.versoes_aprovadas
    assert (volta.fechado, volta.responsavel, volta.versao_config) == (
        c.fechado,
        c.responsavel,
        c.versao_config,
    )
    for a, b in zip(volta.parametros, c.parametros, strict=True):
        assert (a.nome, a.decisao, a.responsavel, a.data_referencia) == (
            b.nome,
            b.decisao,
            b.responsavel,
            b.data_referencia,
        )
        assert a.valor_efetivo == _sem_tupla(b.valor_efetivo)
        assert a.novo_valor == _sem_tupla(b.novo_valor)
    assert para_linha(volta) == para_linha(c)
