"""Reativação S3 Agendador (tarefa 19.4; Req 18.12, 18.14, 18.15, 18.16, 19.4, 19.13, 19.14, 23.3;
R-17).

Exemplos com valores calculados à mão (cada estado da janela, bordas inclusivas, Segunda_Janela,
virada de mês, limite atingido e não atingido, Grupo_Controle) e testes de propriedade contra
referências independentes em Python (Properties 25, 27 e 51). A Data_Referencia é argumento:
nada lê a data atual nem o relógio. Sem rede, sem credenciais. As mensagens do mês vêm da porta
simulada ``ContadorMensagensEmMemoria`` (a tabela ``reativacao_mensagem`` é da 20.3).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from olist.agentes.reativacao import s3_agendador as s3
from olist.agentes.reativacao.grupo_controle import ResultadoGrupoControle
from olist.agentes.reativacao.s1_elegibilidade import ResultadoElegibilidade
from olist.agentes.reativacao.s2_segmentacao import ResultadoSegmentacao
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.heranca import resolver

RAIZ = Path(__file__).resolve().parents[2]
ESQUEMA = json.loads(
    (RAIZ / "contratos/subagentes/reativacao_s3_agendador.json").read_text("utf-8")
)
COMUM = json.loads((RAIZ / "contratos/comum.json").read_text("utf-8"))
REGISTRO: Registry[Any] = Registry().with_resource(COMUM["$id"], Resource.from_contents(COMUM))
VALIDADOR = Draft202012Validator(ESQUEMA, registry=REGISTRO)

REF = date(2018, 8, 20)
P1 = "cp1_" + "1" * 32
P2 = "cp1_" + "2" * 32
P_CONTROLE = "cp1_" + "c" * 32
UM = s3.ParametrosAgendador(1)
VAZIO = s3.ContadorMensagensVazio()


def _validar(saida: Mapping[str, Any]) -> None:
    erros = sorted(VALIDADOR.iter_errors(saida), key=str)
    assert not erros, [e.message for e in erros]


def _grupo(ref: date, tratamento: Sequence[str], controle: Sequence[str] = ()) -> Any:
    return ResultadoGrupoControle(
        ref, Decimal("0.1000"), "0" * 12, tuple(tratamento), tuple(controle)
    )


def _entrada(
    dias: int, inicio: int = 14, fim: int = 26, *, reclamacao: bool = False, pseudo: str = P1
) -> s3.EntradaAgendador:
    return s3.EntradaAgendador(pseudo, dias, inicio, fim, reclamacao)


def _um(
    entrada: s3.EntradaAgendador,
    ref: date = REF,
    *,
    mensagens: Sequence[s3.MensagemReativacao] = (),
    freq: int = 1,
) -> s3.ResultadoAgendador:
    (r,) = s3.agendar(
        [entrada],
        data_referencia=ref,
        parametros=s3.ParametrosAgendador(freq),
        contador=s3.ContadorMensagensEmMemoria(list(mensagens)),
        grupo=_grupo(ref, [entrada.cliente_pseudo]),
    )
    _validar(r.como_dict())
    return r


def _msg(status: Any, aprovada_em: date | None, pseudo: str = P1) -> s3.MensagemReativacao:
    return s3.MensagemReativacao(pseudo, status, aprovada_em)


# --- Janelas (18.14): exemplo do design, 14 e 26 ----------------------------------------------


def test_janelas_do_exemplo_do_design() -> None:
    assert s3.duracao_ciclo(14, 26) == 13
    assert [s3.janela(k, 14, 26) for k in (1, 2, 3)] == [(14, 26), (27, 39), (40, 52)]
    assert s3.janela(1, 5, 5) == (5, 5) and s3.janela(4, 5, 5) == (8, 8)


@pytest.mark.parametrize(
    ("dias", "k", "estado"),
    [
        (0, None, "futura"),
        (13, None, "futura"),
        (14, 1, "aberta"),  # borda inicial inclusiva
        (26, 1, "aberta"),  # borda final inclusiva
        (27, 2, "vencida"),  # Segunda_Janela abre no dia seguinte, sem lacuna
        (39, 2, "vencida"),
        (40, 3, "vencida"),
    ],
)
def test_janela_vigente_e_estado(dias: int, k: int | None, estado: str) -> None:
    assert s3.janela_vigente(dias, 14, 26) == k
    assert s3.estado_janela(dias, 14, 26) == estado


def test_janela_futura_agenda_abertura_sem_envio() -> None:
    # Última compra em 2018-08-07 (13 dias antes); a janela 1 abre em 2018-08-21 (Req 18.12).
    r = _um(_entrada(13))
    assert r.como_dict() == {
        "cliente_pseudo": P1,
        "janela_aberta": False,
        "k": 1,
        "proximo_disparo": "2018-08-21",
        "bloqueado_ate": None,
        "motivo": "janela_fechada",
    }
    assert r.estado == "futura" and not r.prepara_mensagem
    assert r.ultima_compra == date(2018, 8, 7)


@pytest.mark.parametrize("dias", [14, 26])
def test_janela_aberta_nas_bordas_segue(dias: int) -> None:
    r = _um(_entrada(dias))
    assert r.como_dict() == {
        "cliente_pseudo": P1,
        "janela_aberta": True,
        "k": 1,
        "proximo_disparo": None,
        "bloqueado_ate": None,
        "motivo": None,
    }
    assert r.estado == "aberta" and r.prepara_mensagem


def test_primeira_janela_vencida_esta_na_segunda_janela_aberta() -> None:
    r = _um(_entrada(27))
    assert (r.estado, r.janela_aberta, r.k, r.motivo) == ("vencida", True, 2, None)
    assert r.prepara_mensagem


def test_janela_tipica_que_abre_no_dia_da_compra() -> None:
    # inicio_dias = 0 é o caso comum no dataset (p25 = 0, S2).
    r = _um(_entrada(0, 0, 82))
    assert (r.estado, r.k, r.motivo) == ("aberta", 1, None)
    assert _um(_entrada(83, 0, 82)).k == 2


# --- Segunda_Janela (18.5, 18.15, 18.16, 23.3) -------------------------------------------------


def test_reclamacao_na_primeira_janela_bloqueia_ate_a_segunda() -> None:
    # Última compra 2018-07-31 (20 dias), janela 1 = [14, 26]. A janela 2 abre no dia 27
    # (2018-08-27).
    r = _um(_entrada(20, reclamacao=True))
    assert r.como_dict() == {
        "cliente_pseudo": P1,
        "janela_aberta": True,
        "k": 1,
        "proximo_disparo": "2018-08-27",
        "bloqueado_ate": "2018-08-27",
        "motivo": "reclamacao_em_aberto",
    }
    assert not r.prepara_mensagem


def test_segunda_janela_reavalia_resolvida_ou_mantem_bloqueio() -> None:
    ultima = date(2018, 7, 31)
    abertura_2 = ultima + timedelta(days=27)
    # 18.15: na abertura da Segunda_Janela, com a reclamação resolvida, o S1 libera e o S3 segue.
    resolvida = _um(_entrada(27), abertura_2)
    assert (resolvida.k, resolvida.motivo) == (2, None)
    # 18.16: ainda aberta, mantém o motivo e empurra para a janela 3 (dia 40, 2018-09-09).
    aberta = _um(_entrada(27, reclamacao=True), abertura_2)
    assert (aberta.k, aberta.motivo) == (2, "reclamacao_em_aberto")
    assert aberta.bloqueado_ate == aberta.proximo_disparo == date(2018, 9, 9)


def test_reclamacao_antes_da_janela_abrir_agenda_a_janela_1() -> None:
    r = _um(_entrada(5, reclamacao=True))
    assert (r.motivo, r.k, r.proximo_disparo, r.bloqueado_ate) == (
        "janela_fechada",
        1,
        REF + timedelta(days=9),
        None,
    )


def test_reclamacao_tem_precedencia_sobre_o_limite_mensal() -> None:
    r = _um(_entrada(20, reclamacao=True), mensagens=[_msg("aprovada", REF)])
    assert r.motivo == "reclamacao_em_aberto" and r.enviadas_no_mes == 1


# --- Limite mensal (19.4, 19.13, 19.14, R-17) ------------------------------------------------


def test_limite_atingido_e_nao_atingido() -> None:
    aprovada = [_msg("aprovada", date(2018, 8, 3))]
    bloqueado = _um(_entrada(20), mensagens=aprovada)
    assert bloqueado.como_dict() == {
        "cliente_pseudo": P1,
        "janela_aberta": True,
        "k": 1,
        "proximo_disparo": None,
        "bloqueado_ate": "2018-09-01",
        "motivo": "ja_enviado_no_mes",
    }
    assert _um(_entrada(20)).motivo is None
    # Com frequencia_mensal_max = 2, uma aprovada não bloqueia e duas bloqueiam.
    assert _um(_entrada(20), mensagens=aprovada, freq=2).motivo is None
    duas = [*aprovada, _msg("contato_confirmado", date(2018, 8, 10))]
    assert _um(_entrada(20), mensagens=duas, freq=2).motivo == "ja_enviado_no_mes"


@pytest.mark.parametrize(
    ("status", "conta"),
    [
        ("aprovada", True),
        ("contato_confirmado", True),
        ("sugerida", False),
        ("rejeitada", False),
        ("indisponivel", False),
    ],
)
def test_so_aprovada_e_contato_confirmado_contam(status: str, conta: bool) -> None:
    data = date(2018, 8, 1) if conta else None
    r = _um(_entrada(20), mensagens=[_msg(status, data)])
    assert (r.motivo == "ja_enviado_no_mes") is conta


def test_virada_de_mes_31_01_para_01_02() -> None:
    msg = [_msg("aprovada", date(2018, 1, 31))]
    em_31 = _um(_entrada(20), date(2018, 1, 31), mensagens=msg)
    assert (em_31.motivo, em_31.bloqueado_ate) == ("ja_enviado_no_mes", date(2018, 2, 1))
    em_01 = _um(_entrada(21), date(2018, 2, 1), mensagens=msg)
    assert (em_01.motivo, em_01.enviadas_no_mes) == (None, 0)


def test_virada_de_ano_e_fevereiro_bissexto() -> None:
    assert s3.inicio_do_mes_seguinte(date(2018, 12, 31)) == date(2019, 1, 1)
    assert s3.inicio_do_mes_seguinte(date(2016, 2, 29)) == date(2016, 3, 1)
    msg = [_msg("aprovada", date(2016, 2, 1))]
    assert _um(_entrada(20), date(2016, 2, 29), mensagens=msg).motivo == "ja_enviado_no_mes"


def test_mensagem_de_outro_mes_ano_ou_depois_da_data_referencia_nao_conta() -> None:
    mensagens = [
        _msg("aprovada", date(2018, 7, 31)),
        _msg("aprovada", date(2017, 8, 20)),
        _msg("aprovada", REF + timedelta(days=1)),
        _msg("aprovada", REF, pseudo=P2),
    ]
    assert _um(_entrada(20), mensagens=mensagens).enviadas_no_mes == 0
    assert _um(_entrada(20), mensagens=[_msg("aprovada", REF)]).motivo == "ja_enviado_no_mes"


def test_contar_no_mes_falha_fechada() -> None:
    with pytest.raises(s3.ErroAgendador, match="estado desconhecido") as e1:
        s3.contar_no_mes([_msg("enviada", REF)], data_referencia=REF)
    with pytest.raises(s3.ErroAgendador, match="sem data") as e2:
        s3.contar_no_mes([_msg("aprovada", None)], data_referencia=REF)
    assert P1 not in str(e1.value) and P1 not in str(e2.value)


def test_porta_vazia_e_padrao_sem_mensagens() -> None:
    assert VAZIO.mensagens([P1], inicio=REF.replace(day=1), fim=REF) == ()


# --- Parâmetros (19.14, 48.2) -----------------------------------------------------------------


def test_frequencia_mensal_max_vem_da_configuracao() -> None:
    conjunto = carregar_conjunto(RAIZ / "config", RAIZ / "contratos")
    valores = resolver(conjunto, "reativacao").valores
    assert s3.ParametrosAgendador.de_valores(valores) == s3.ParametrosAgendador(
        valores["frequencia_mensal_max"]
    )
    with pytest.raises(s3.ErroAgendador):
        s3.ParametrosAgendador.de_valores({})
    for invalido in (0, -1, True, 1.0, "1"):
        with pytest.raises(s3.ErroAgendador):
            s3.ParametrosAgendador(invalido)  # type: ignore[arg-type]


# --- Entrada, Grupo_Controle e contrato -------------------------------------------------------


def _s2(pseudo: str = P1) -> ResultadoSegmentacao:
    return ResultadoSegmentacao(
        cliente_pseudo=pseudo,
        categoria_principal="beleza_saude",
        data_referencia=REF,
        cluster_rfm="recente_alto_valor",
        recencia_dias=20,
        frequencia=1,
        valor=Decimal("10"),
        score_propensao=0.1,
        cohort_insuficiente=False,
        n_coorte=40,
        n_recompra=4,
        n_janela=10,
        inicio_dias=14,
        fim_dias=26,
    )


def test_entrada_de_etapas() -> None:
    eleg = ResultadoElegibilidade(P1, True, None, "beleza_saude")
    reclam = ResultadoElegibilidade(
        P1, False, "reclamacao_em_aberto", "beleza_saude", categoria_tem_janela=True
    )
    assert s3.EntradaAgendador.de_etapas(eleg, _s2()) == _entrada(20)
    assert s3.EntradaAgendador.de_etapas(reclam, _s2()) == _entrada(20, reclamacao=True)
    with pytest.raises(s3.ErroAgendador, match="excluído"):
        s3.EntradaAgendador.de_etapas(
            ResultadoElegibilidade(P1, False, "sem_opt_in", "beleza_saude"), _s2()
        )
    with pytest.raises(s3.ErroAgendador, match="diferentes"):
        s3.EntradaAgendador.de_etapas(eleg, _s2(P2))


def test_entrada_invalida() -> None:
    with pytest.raises(s3.ErroAgendador, match="pseudônimo"):
        s3.EntradaAgendador("cliente_bruto", 1, 1, 2, False)
    with pytest.raises(s3.ErroAgendador):
        s3.EntradaAgendador(P1, -1, 1, 2, False)
    with pytest.raises(s3.ErroAgendador):
        s3.EntradaAgendador(P1, 1, 5, 4, False)


def test_cliente_de_controle_nao_entra_no_s3() -> None:
    grupo = _grupo(REF, [P1], [P_CONTROLE])
    with pytest.raises(s3.ErroAgendador, match="fora do tratamento") as erro:
        s3.agendar(
            [_entrada(20), _entrada(20, pseudo=P_CONTROLE)],
            data_referencia=REF,
            parametros=UM,
            contador=VAZIO,
            grupo=grupo,
        )
    assert P_CONTROLE not in str(erro.value)
    (r,) = s3.agendar(
        [_entrada(20)], data_referencia=REF, parametros=UM, contador=VAZIO, grupo=grupo
    )
    assert r.cliente_pseudo == P1


def test_agendar_recusa_grupo_de_outra_data_repetido_e_data_com_hora() -> None:
    with pytest.raises(s3.ErroAgendador, match="outra Data_Referencia"):
        s3.agendar(
            [_entrada(20)],
            data_referencia=REF,
            parametros=UM,
            contador=VAZIO,
            grupo=_grupo(REF - timedelta(days=1), [P1]),
        )
    with pytest.raises(s3.ErroAgendador, match="duas vezes"):
        s3.agendar(
            [_entrada(20), _entrada(21)],
            data_referencia=REF,
            parametros=UM,
            contador=VAZIO,
            grupo=_grupo(REF, [P1]),
        )
    with pytest.raises(ValueError, match="sem hora"):
        s3.agendar(
            [],
            data_referencia=datetime(2018, 8, 20, 10),
            parametros=UM,
            contador=VAZIO,
            grupo=_grupo(REF, []),
        )
    assert (
        s3.agendar([], data_referencia=REF, parametros=UM, contador=VAZIO, grupo=_grupo(REF, []))
        == ()
    )


def test_ordem_por_pseudonimo_e_contagens() -> None:
    entradas = [_entrada(20, pseudo=P2), _entrada(5)]
    rs = s3.agendar(
        entradas,
        data_referencia=REF,
        parametros=UM,
        contador=VAZIO,
        grupo=_grupo(REF, [P1, P2]),
    )
    assert [r.cliente_pseudo for r in rs] == [P1, P2]
    assert s3.contagem_por_estado(rs) == {"futura": 1, "aberta": 1, "vencida": 0}
    assert s3.contagem_por_motivo(rs) == {
        "segue": 1,
        "janela_fechada": 1,
        "reclamacao_em_aberto": 0,
        "ja_enviado_no_mes": 0,
    }


def test_exemplos_do_contrato_saem_do_modulo() -> None:
    exemplos = ESQUEMA["examples"]
    pseudo = exemplos[0]["cliente_pseudo"]
    ref = date(2018, 8, 20)
    aberta = _um(_entrada(20, pseudo=pseudo), ref)
    # janela_fechada com proximo_disparo 2018-09-02: abertura 13 dias depois da Data_Referencia.
    fechada = _um(_entrada(1, 14, 26, pseudo=pseudo), ref)
    # reclamacao_em_aberto com bloqueio até 2018-09-02: última compra 2018-08-06 (14 dias), a
    # janela 2 abre no dia 27.
    reclam = _um(_entrada(14, reclamacao=True, pseudo=pseudo), ref)
    assert aberta.como_dict() == exemplos[0]
    assert fechada.como_dict() == exemplos[1]
    assert reclam.como_dict() == exemplos[2]
    for ex in exemplos:
        _validar(ex)


# --- Propriedades ------------------------------------------------------------------------------

DATAS = st.dates(min_value=date(2016, 1, 1), max_value=date(2019, 12, 31))
INICIOS = st.integers(min_value=0, max_value=200)
LARGURAS = st.integers(min_value=0, max_value=200)


def _k_ref(dias: int, inicio: int, fim: int) -> int | None:
    """Referência independente: percorre as janelas uma a uma."""
    if dias < inicio:
        return None
    k, a, b = 1, inicio, fim
    while not a <= dias <= b:
        k, a, b = k + 1, b + 1, b + 1 + (fim - inicio)
    return k


# Apoio à Property 25 (teste em propriedades/test_reativacao_deterministico.py).
# Para qualquer cliente elegível e
# Data_Referencia, se a Janela_Tipica ainda não abriu, o disparo é agendado para a abertura e não
# há envio imediato (Req 18.12). Junto, a parte de cálculo da Property 51 (Req 18.14): a janela k
# é [inicio + (k-1)·D, fim + (k-1)·D] com D = fim - inicio + 1, e as janelas consecutivas não se
# sobrepõem nem deixam lacuna.
@settings(max_examples=300, deadline=None)
@example(inicio=14, largura=12, dias=13, ref=REF)
@example(inicio=14, largura=12, dias=14, ref=REF)
@example(inicio=14, largura=12, dias=26, ref=REF)
@example(inicio=14, largura=12, dias=27, ref=REF)
@example(inicio=0, largura=0, dias=0, ref=REF)
@example(inicio=0, largura=0, dias=1, ref=REF)
@example(inicio=200, largura=0, dias=199, ref=date(2016, 1, 1))
@given(inicio=INICIOS, largura=LARGURAS, dias=st.integers(0, 3000), ref=DATAS)
def test_propriedade_agendamento_pela_janela(
    inicio: int, largura: int, dias: int, ref: date
) -> None:
    fim = inicio + largura
    d = fim - inicio + 1
    r = _um(_entrada(dias, inicio, fim), ref)
    ultima = ref - timedelta(days=dias)
    k_ref = _k_ref(dias, inicio, fim)
    assert r.ultima_compra == ultima
    if k_ref is None:
        assert (r.estado, r.janela_aberta, r.k, r.motivo) == ("futura", False, 1, "janela_fechada")
        assert r.proximo_disparo == ultima + timedelta(days=inicio)
        assert r.proximo_disparo > ref and not r.prepara_mensagem
    else:
        assert r.k == k_ref and r.janela_aberta
        assert r.estado == ("aberta" if k_ref == 1 else "vencida")
        a, b = s3.janela(r.k, inicio, fim)
        assert a <= dias <= b and b - a + 1 == d
        assert (a, b) == (inicio + (r.k - 1) * d, fim + (r.k - 1) * d)
        assert s3.janela(r.k + 1, inicio, fim)[0] == b + 1
        assert r.motivo is None and r.proximo_disparo is None


def _abertura(k: int, inicio: int, fim: int) -> int:
    return inicio + (k - 1) * (fim - inicio + 1)


# Apoio à Property 51 (teste em propriedades/test_reativacao_deterministico.py).
# Para qualquer Janela_Tipica com
# abre_em_dias <= encerra_em_dias, qualquer k >= 1 e qualquer sequência de estados da reclamação
# (aberta ou resolvida) na abertura de cada janela, nenhuma mensagem nem cupom é preparado em
# janela na qual a reclamação está aberta, e a primeira reavaliação de elegibilidade ocorre na
# abertura da primeira janela posterior à vigente na qual a reclamação está resolvida
# (Req 18.5, 18.14, 18.15, 18.16, 23.3).
@settings(max_examples=200, deadline=None)
@example(inicio=14, largura=12, estados=[True, False])
@example(inicio=14, largura=12, estados=[True, True, False])
@example(inicio=0, largura=0, estados=[True, True, True, False])
@example(inicio=3, largura=0, estados=[False, True])
@given(
    inicio=st.integers(0, 40),
    largura=st.integers(0, 30),
    estados=st.lists(st.booleans(), min_size=1, max_size=6),
)
def test_propriedade_bloqueio_ate_a_segunda_janela(
    inicio: int, largura: int, estados: list[bool]
) -> None:
    fim = inicio + largura
    n = len(estados)
    ultima = REF
    estados_ext = [*estados, False]  # a janela n + 1 fecha a sequência com reclamação resolvida

    def rodar(dias: int) -> s3.ResultadoAgendador:
        k = _k_ref(dias, inicio, fim)
        reclam = k is not None and estados_ext[k - 1]
        return _um(_entrada(dias, inicio, fim, reclamacao=reclam), ultima + timedelta(days=dias))

    for dias in range(_abertura(n + 1, inicio, fim)):
        r = rodar(dias)
        k = _k_ref(dias, inicio, fim)
        if k is None:
            assert r.motivo == "janela_fechada"
            continue
        if estados_ext[k - 1]:
            assert not r.prepara_mensagem and r.motivo == "reclamacao_em_aberto"
            assert r.bloqueado_ate == r.proximo_disparo
            assert r.proximo_disparo == ultima + timedelta(days=_abertura(k + 1, inicio, fim))
            # Seguir os agendamentos leva à abertura da primeira janela posterior resolvida.
            j = next(i for i in range(k + 1, n + 2) if not estados_ext[i - 1])
            atual = r
            while not atual.prepara_mensagem:
                assert atual.proximo_disparo is not None
                atual = rodar((atual.proximo_disparo - ultima).days)
            assert (atual.data_referencia - ultima).days == _abertura(j, inicio, fim)
        else:
            assert r.prepara_mensagem


def _enviadas_ref(mensagens: Sequence[s3.MensagemReativacao], pseudo: str, ref: date) -> int:
    return sum(
        1
        for m in mensagens
        if m.cliente_pseudo == pseudo
        and m.status in ("aprovada", "contato_confirmado")
        and m.aprovada_em is not None
        and (m.aprovada_em.year, m.aprovada_em.month) == (ref.year, ref.month)
        and m.aprovada_em <= ref
    )


@st.composite
def _mensagens(draw: st.DrawFn, ref: date) -> list[s3.MensagemReativacao]:
    saida = []
    for _ in range(draw(st.integers(0, 8))):
        status = draw(st.sampled_from(sorted(s3.STATUS_MENSAGEM)))
        pseudo = draw(st.sampled_from([P1, P2]))
        if status in ("aprovada", "contato_confirmado"):
            data: date | None = ref + timedelta(days=draw(st.integers(-70, 40)))
        else:
            data = draw(st.none() | st.just(ref))
        saida.append(s3.MensagemReativacao(pseudo, status, data))  # type: ignore[arg-type]
    return saida


@st.composite
def _cenario_limite(draw: st.DrawFn) -> tuple[date, int, list[s3.MensagemReativacao], bool]:
    ref = draw(DATAS)
    return ref, draw(st.integers(1, 4)), draw(_mensagens(ref)), draw(st.booleans())


# Apoio à Property 27 (teste em propriedades/test_reativacao_deterministico.py).
# (parte do limite mensal, Req 19.4, 19.13,
# 19.14; R-17): para qualquer cliente elegível com a janela aberta, qualquer histórico de
# mensagens aprovadas e qualquer frequencia_mensal_max >= 1, o cliente cuja contagem de mensagens
# em aprovada ou contato_confirmado no mês civil da Data_Referencia é maior ou igual a
# frequencia_mensal_max é bloqueado com "ja_enviado_no_mes" (mensagens de outros meses não
# contam), até o dia 1 do mês seguinte. A reclamação em aberto tem precedência sobre o limite
# (P2 com reclamação recebe ``reclamacao_em_aberto`` com qualquer contagem).
@settings(max_examples=300, deadline=None)
@example(
    cenario=(
        date(2018, 1, 31),
        1,
        [s3.MensagemReativacao(P1, "aprovada", date(2018, 1, 31))],
        False,
    )
)
@example(
    cenario=(date(2018, 2, 1), 1, [s3.MensagemReativacao(P1, "aprovada", date(2018, 1, 31))], False)
)
@example(
    cenario=(date(2018, 2, 1), 1, [s3.MensagemReativacao(P1, "aprovada", date(2018, 2, 1))], False)
)
@example(
    cenario=(date(2018, 2, 1), 1, [s3.MensagemReativacao(P1, "aprovada", date(2018, 2, 2))], False)
)
@example(
    cenario=(
        date(2018, 12, 31),
        2,
        [
            s3.MensagemReativacao(P1, "aprovada", date(2018, 12, 1)),
            s3.MensagemReativacao(P1, "contato_confirmado", date(2018, 12, 31)),
        ],
        False,
    )
)
@example(
    cenario=(date(2018, 8, 20), 1, [s3.MensagemReativacao(P2, "aprovada", date(2018, 8, 1))], True)
)
@example(
    cenario=(date(2019, 1, 1), 1, [s3.MensagemReativacao(P1, "aprovada", date(2018, 1, 1))], False)
)
@example(
    cenario=(
        date(2018, 8, 20),
        1,
        [s3.MensagemReativacao(P2, "aprovada", date(2018, 8, 20))],
        False,
    )
)
@given(cenario=_cenario_limite())
def test_propriedade_limite_mensal(
    cenario: tuple[date, int, list[s3.MensagemReativacao], bool],
) -> None:
    ref, freq, mensagens, reclamacao = cenario
    rs = s3.agendar(
        [_entrada(20, pseudo=P1), _entrada(20, pseudo=P2, reclamacao=reclamacao)],
        data_referencia=ref,
        parametros=s3.ParametrosAgendador(freq),
        contador=s3.ContadorMensagensEmMemoria(mensagens),
        grupo=_grupo(ref, [P1, P2]),
    )
    for r in rs:
        _validar(r.como_dict())
        esperado = _enviadas_ref(mensagens, r.cliente_pseudo, ref)
        assert r.enviadas_no_mes == esperado
        if r.cliente_pseudo == P2 and reclamacao:
            assert r.motivo == "reclamacao_em_aberto" and not r.prepara_mensagem
        elif esperado >= freq:
            assert r.motivo == "ja_enviado_no_mes" and not r.prepara_mensagem
            assert r.bloqueado_ate is not None and r.bloqueado_ate.day == 1
            assert r.bloqueado_ate > ref
            assert (r.bloqueado_ate - timedelta(days=1)).month == ref.month
        else:
            assert r.motivo is None and r.bloqueado_ate is None
