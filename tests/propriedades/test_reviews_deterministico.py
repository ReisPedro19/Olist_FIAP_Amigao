"""Properties 16, 17, 18 e 47: Reviews determinístico (tarefa 15.6).

Requisitos: 10.1 a 10.6, 10.9 e 13.1 a 13.10. Cada Property tem um teste de propriedade com
oráculo próprio, escrito da definição do design, sem reaproveitar a lógica do código. Tudo roda em
Modo_Simulado: sem rede, sem LLM e sem relógio. A Data_Referencia é argumento. Os identificadores
são hexadecimais sintéticos.

Os exemplos de borda e os testes por requisito ficam em `tests/agentes/test_reviews_*.py`.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from fractions import Fraction
from typing import Any

import duckdb
from hypothesis import assume, event, given, settings
from hypothesis import strategies as st

from olist.agentes.reviews import s1_detector_atraso as s1
from olist.agentes.reviews.s4_roteador_risco import LimiaresRoteamento, rotear_risco
from olist.agentes.reviews.s5_decisor_escalonamento import (
    TermosReviews,
    aplicar_escalonamento,
    decidir_escalonamento,
)
from olist.dados.repositorio import CONSULTAS_POR_AGENTE
from olist.dados.visoes import ler_sql
from tests.geradores.datas import datas_referencia
from tests.geradores.reviews import (
    TERMOS_AGRESSIVOS,
    TERMOS_CRITICOS,
    classificacoes_ou_ausente,
    ids_de_pedido,
    pseudonimos,
    textos_de_review,
)

CONFIG = settings(max_examples=100, deadline=None)
#: Ordem de precedência do motivo, escrita da definição (Req 13.5 a 13.9), sem importar do código.
ORDEM_ESPERADA = ("risco_alto", "termo_critico", "tom_severo", "atendimento_aberto", "duvida")
#: Motivos que geram o sinal atendimento_recentemente_aberto (Req 20.4).
MOTIVOS_DO_SINAL = frozenset({"termo_critico", "tom_severo", "atendimento_aberto"})
CATEGORIAS = ("beleza_saude", "brinquedos", "esporte_lazer")
LIMIARES = LimiaresRoteamento.de_configuracao(
    score_limiar=2, confianca_zera_score=0.4, limiar_duvida_confianca=0.6
)
TERMOS = TermosReviews.de_listas(critico=TERMOS_CRITICOS, agressivo=TERMOS_AGRESSIVOS)


def _meia_noite(dia: date) -> datetime:
    return datetime.combine(dia, time())


# ---------------------------------------------------------------------------------------------
# Property 16: detecção e severidade de atraso (lote, pela REGRA do S1)
# ---------------------------------------------------------------------------------------------


@st.composite
def _pedidos_do_lote(draw: st.DrawFn, ref: date) -> list[s1.LinhaPedido]:
    ids = draw(st.lists(ids_de_pedido, min_size=1, max_size=8, unique=True))
    linhas: list[s1.LinhaPedido] = []
    for order_id in ids:
        tem_estimativa = draw(st.booleans()) if draw(st.integers(0, 5)) == 0 else True
        entregue = draw(st.booleans())
        status = draw(
            st.sampled_from(("delivered", "shipped", "canceled", "unavailable", "invoiced"))
        )
        deslocamento = draw(st.integers(min_value=-6, max_value=40))
        segundos = draw(st.integers(min_value=0, max_value=86_399))
        estimada = _meia_noite(ref - timedelta(days=deslocamento)) + timedelta(seconds=segundos)
        compra = estimada - timedelta(days=draw(st.integers(min_value=0, max_value=40)))
        atraso_entrega = draw(st.integers(min_value=-5, max_value=20))
        entregue_em = (
            max(compra, estimada + timedelta(days=atraso_entrega, hours=1)) if entregue else None
        )
        categorias = tuple(draw(st.lists(st.sampled_from(CATEGORIAS), max_size=3, unique=True)))
        linhas.append(
            s1.LinhaPedido(
                order_id=order_id,
                order_status=status,
                compra=compra,
                estimada=estimada if tem_estimativa else None,
                entregue_em=entregue_em,
                categorias=categorias,
                n_rota=draw(st.integers(min_value=0, max_value=100)),
                p95_prazo_rota_dias=None,
            )
        )
    return linhas


@CONFIG
@given(
    ref=datas_referencia,
    limites=st.integers(min_value=1, max_value=15).flatmap(
        lambda b: st.tuples(st.just(b), st.integers(min_value=b + 1, max_value=30))
    ),
    criticas=st.sets(st.sampled_from(CATEGORIAS)),
    dados=st.data(),
)
def test_property_16_deteccao_e_severidade_de_atraso(
    ref: date,
    limites: tuple[int, int],
    criticas: set[str],
    dados: st.DataObject,
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 16: Detecção e severidade de atraso."""
    linhas = dados.draw(_pedidos_do_lote(ref))
    parametros = s1.ParametrosDetector.de_configuracao(
        limite_baixa_dias=limites[0],
        limite_media_dias=limites[1],
        categorias_criticas=sorted(criticas),
        amostra_minima=30,
    )
    r = s1.detectar(
        linhas, [linha.order_id for linha in linhas], data_referencia=ref, parametros=parametros
    )

    esperados: dict[str, tuple[int, str]] = {}
    for linha in linhas:
        if linha.estimada is None:
            continue  # Req 10.6
        if linha.entregue_em is None and linha.order_status in {
            "delivered",
            "canceled",
            "unavailable",
        }:
            continue  # Req 10.5
        fim = linha.entregue_em.date() if linha.entregue_em is not None else ref  # Req 10.1, 10.9
        dias = (fim - linha.estimada.date()).days
        if dias < 1:
            continue  # no prazo ou entregue no prazo (sem p95 nunca é iminente)
        if any(c in criticas for c in linha.categorias) or dias > limites[1]:
            severidade = "alta"
        elif dias > limites[0]:
            severidade = "media"
        else:
            severidade = "baixa"
        esperados[linha.order_id] = (dias, severidade)

    assert {p.order_id for p in r.marcados} == set(esperados)
    for p in r.marcados:
        assert p.estado == "atrasado"
        assert (p.dias_diff, p.severidade_provisoria) == esperados[p.order_id]
        assert p.severidade_provisoria in {"baixa", "media", "alta"}
        assert p.data_referencia == ref
    # Todo pedido do lote termina marcado ou descartado, uma só vez.
    todos = [p.order_id for p in r.marcados] + [d.order_id for d in r.descartados]
    assert sorted(todos) == sorted(linha.order_id for linha in linhas)
    assert [p.order_id for p in r.marcados] == sorted(p.order_id for p in r.marcados)


# ---------------------------------------------------------------------------------------------
# Property 17: score e risco alto (S4)
# ---------------------------------------------------------------------------------------------


@CONFIG
@given(clf=classificacoes_ou_ausente, reclamacao=st.booleans())
def test_property_17_calculo_de_score_e_risco_alto(
    clf: Mapping[str, Any] | None, reclamacao: bool
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 17: Cálculo de score e risco alto."""
    r = rotear_risco(clf, reclamacao, LIMIARES)

    if clf is None:  # Req 13.4
        assert (r.score, r.risco_alto, r.severidade_final) == (0, False, "baixa")
        assert r.classificacao_ausente
        return

    pontos = 0
    if clf["severidade"] == "alta":
        pontos += 2
    if clf["motivo"] == "atendimento" and clf["sentimento"] == "negativo":
        pontos += 1
    if reclamacao and clf["severidade"] != "baixa":
        pontos += 1
    confianca_baixa = Fraction(str(clf["confianca_clf"])) < Fraction("0.4")  # Req 13.3
    esperado = 0 if confianca_baixa else pontos

    assert r.score == esperado  # Req 13.1, 13.3
    assert r.risco_alto == (esperado >= 2)  # Req 13.2
    assert r.severidade_final == clf["severidade"]
    if confianca_baixa:
        assert r.score == 0 and r.risco_alto is False
    assert r.como_dict()["score"] == r.score


# ---------------------------------------------------------------------------------------------
# Property 18: escalonamento conservador (S5)
# ---------------------------------------------------------------------------------------------


class _Registro:
    """Destinos internos falsos: gravam o que recebem. Nada sai da memória."""

    def __init__(self) -> None:
        self.sinais: list[Mapping[str, Any]] = []
        self.juridico: list[tuple[str, str]] = []
        self.opt_outs: list[str] = []
        self.chamadas: list[str] = []  # sequência única entre os três destinos

    def emitir(self, sinal: Mapping[str, Any]) -> str:
        self.sinais.append(sinal)
        self.chamadas.append("sinal")
        return "aceito"

    def encaminhar(self, caso_id: str, motivo: str) -> None:
        self.juridico.append((caso_id, motivo))
        self.chamadas.append("juridico")

    def registrar(self, cliente_pseudo: str) -> None:
        self.opt_outs.append(cliente_pseudo)
        self.chamadas.append("opt_out")


@CONFIG
@given(
    clf=classificacoes_ou_ausente,
    reclamacao=st.booleans(),
    texto=textos_de_review(),
    atendimento_aberto=st.booleans(),
    pseudo=pseudonimos,
    caso=ids_de_pedido,
)
def test_property_18_escalonamento_conservador(
    clf: Mapping[str, Any] | None,
    reclamacao: bool,
    texto: tuple[str, int, int],
    atendimento_aberto: bool,
    pseudo: str,
    caso: str,
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 18: Escalonamento conservador."""
    conteudo, n_criticos, n_agressivos = texto
    risco = rotear_risco(clf, reclamacao, LIMIARES)
    r = decidir_escalonamento(risco, conteudo, atendimento_aberto, TERMOS, LIMIARES)

    # Dúvida (D-R1, Req 13.9): contraditório, confiança < 0,6 ou classificação ausente.
    duvida = (
        clf is None or clf["contraditorio"] or Fraction(str(clf["confianca_clf"])) < Fraction("0.6")
    )
    tom_classificador = clf is not None and clf["tom_agressivo"]
    tom_severo = tom_classificador or n_agressivos > 0  # Req 13.7, D-R2
    termo_critico = n_criticos > 0  # Req 13.6
    ocorreu = {
        "risco_alto": risco.risco_alto,
        "termo_critico": termo_critico,
        "tom_severo": tom_severo,
        "atendimento_aberto": atendimento_aberto,
        "duvida": duvida,
    }
    causas = tuple(m for m in ORDEM_ESPERADA if ocorreu[m])

    assert r.escalar == any(ocorreu.values())  # Req 13.5 a 13.9: qualquer causa escala
    assert r.causas == causas
    assert r.motivo == (causas[0] if causas else None)
    if tom_severo:
        assert r.escalar and "tom_severo" in r.causas
    if duvida:
        assert r.escalar and "duvida" in r.causas

    # Jurídico (Req 13.10): reclamação grave escalada. Nunca sem escalar.
    grave = termo_critico or (risco.risco_alto and risco.severidade_final == "alta")
    opt_out = tom_classificador and n_agressivos > 0  # Req 23.1
    assert r.opt_out_preventivo == opt_out
    assert r.encaminhar_juridico == (r.escalar and (grave or opt_out))
    if grave:
        assert r.encaminhar_juridico

    # Efeitos internos: o sinal do Req 20.4 só sai com termo_critico, tom_severo ou
    # atendimento_aberto.
    destinos = _Registro()
    efeitos = aplicar_escalonamento(
        r,
        cliente_pseudo=pseudo,
        caso_id=caso,
        emitir_sinal=destinos.emitir,
        fila_juridico=destinos,
        opt_out=destinos,
    )
    coberta = next((m for m in ORDEM_ESPERADA if ocorreu[m] and m in MOTIVOS_DO_SINAL), None)
    assert efeitos.sinal_emitido == (coberta is not None)
    if coberta is None:
        assert destinos.sinais == []
    else:
        assert len(destinos.sinais) == 1
        payload = destinos.sinais[0]["payload"]
        assert payload == {"cliente_pseudo": pseudo, "motivo": coberta, "caso_id": caso}
    assert destinos.juridico == ([(caso, r.motivo)] if r.encaminhar_juridico else [])
    assert destinos.opt_outs == ([pseudo] if opt_out and r.escalar else [])
    # Ordem: o opt-out é gravado antes do sinal e do Jurídico.
    assert destinos.chamadas == (
        (["opt_out"] if opt_out and r.escalar else [])
        + (["sinal"] if coberta is not None else [])
        + (["juridico"] if r.encaminhar_juridico else [])
    )

    # Decisões (Req 48.3): o item de escalonamento leva o motivo e o resultado.
    itens = [d for d in r.decisoes if d.regra == "escalonamento"]
    assert len(itens) == 1
    assert itens[0].valor == (causas[0] if causas else None)
    assert itens[0].resultado == ("escalar" if causas else "nao_escalar")


# ---------------------------------------------------------------------------------------------
# Property 47: p95 da rota e estado iminente (SQL do S1 + REGRA)
# ---------------------------------------------------------------------------------------------

SELLER = "vend0001"
UFS_DESTINO = ("RJ", "MG")
#: A rota do alvo é quase sempre a do RJ, para a amostra mínima ser atingida com frequência.
_destinos = st.sampled_from(("RJ", "RJ", "RJ", "MG"))
_prazos = st.integers(min_value=3_600, max_value=40 * 86_400)


class _FonteMemoria:
    """``FonteConsulta`` sobre um DuckDB em memória que tem só as duas visões que a consulta lê."""

    def __init__(self, con: duckdb.DuckDBPyConnection) -> None:
        self._con = con

    def ler(
        self,
        visao: str,
        colunas: Sequence[str] | None = None,
        filtros: Mapping[str, object] | None = None,
    ) -> list[dict[str, Any]]:
        raise NotImplementedError("o S1 só usa consultas nomeadas")

    def consultar(self, nome: str, parametros: Mapping[str, object]) -> list[dict[str, Any]]:
        arquivo = CONSULTAS_POR_AGENTE["reviews_alertas"][nome]
        cursor = self._con.execute(ler_sql(arquivo), dict(parametros))
        colunas = [d[0] for d in cursor.description]
        return [dict(zip(colunas, linha, strict=True)) for linha in cursor.fetchall()]


@dataclass(frozen=True)
class _PedidoRota:
    destino: str
    compra: datetime
    prazo_s: int | None  # None: não entregue
    entrega_antes_da_compra: bool
    outro_seller: bool


def _doze_meses_antes(ref: date) -> date:
    ano = ref.year - 1
    ultimo = (date(ano + (ref.month == 12), ref.month % 12 + 1, 1) - timedelta(days=1)).day
    return date(ano, ref.month, min(ref.day, ultimo))


def _p95_referencia(valores: list[float]) -> float:
    """Percentil 95 com interpolação linear (a mesma definição do ``quantile_cont``)."""
    xs = sorted(valores)
    h = (len(xs) - 1) * 0.95
    lo = math.floor(h)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (h - lo) * (xs[hi] - xs[lo])


@st.composite
def _rota(draw: st.DrawFn, ref: date) -> list[_PedidoRota]:
    limite = (_doze_meses_antes(ref) - ref).days
    deslocamento = st.one_of(
        st.integers(min_value=-430, max_value=3),
        st.sampled_from([limite - 1, limite, limite + 1, 0, 1]),
    )
    pedido = st.builds(
        lambda destino, desloc, seg, prazo, invalido, outro: _PedidoRota(
            destino,
            _meia_noite(ref) + timedelta(days=desloc, seconds=seg),
            prazo,
            invalido,
            outro,
        ),
        st.sampled_from(UFS_DESTINO),
        deslocamento,
        st.integers(min_value=0, max_value=86_399),
        st.one_of(st.none(), _prazos, _prazos, _prazos),
        # Entrega antes da compra em cerca de 1 de cada 8 pedidos.
        st.tuples(st.booleans(), st.integers(0, 3)).map(lambda t: t[0] and t[1] == 0),
        st.booleans(),
    )
    return draw(st.lists(pedido, min_size=4, max_size=16))


def _banco(
    ref_pedidos: list[_PedidoRota], alvo: tuple[str, datetime, datetime]
) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:")
    con.execute(
        "CREATE TABLE v_reviews_pedido (order_id VARCHAR, order_status VARCHAR, "
        "order_purchase_timestamp TIMESTAMP, order_estimated_delivery_date TIMESTAMP, "
        "order_delivered_customer_date TIMESTAMP, uf_destino VARCHAR);"
        "CREATE TABLE v_reviews_item (order_id VARCHAR, seller_id VARCHAR, uf_origem VARCHAR, "
        "categoria_canonica VARCHAR);"
    )
    for i, p in enumerate(ref_pedidos):
        entrega = None
        if p.prazo_s is not None:
            entrega = (
                p.compra - timedelta(hours=1)
                if p.entrega_antes_da_compra
                else p.compra + timedelta(seconds=p.prazo_s)
            )
        order_id = f"rota{i:04x}"
        con.execute(
            "INSERT INTO v_reviews_pedido VALUES (?, ?, ?, ?, ?, ?)",
            [
                order_id,
                "delivered" if entrega else "shipped",
                p.compra,
                p.compra + timedelta(days=30),
                entrega,
                p.destino,
            ],
        )
        con.execute(
            "INSERT INTO v_reviews_item VALUES (?, ?, 'SP', 'beleza_saude')",
            [order_id, "outro0001" if p.outro_seller else SELLER],
        )
    destino, compra, estimada = alvo
    con.execute(
        "INSERT INTO v_reviews_pedido VALUES ('alvo0001', 'shipped', ?, ?, NULL, ?)",
        [compra, estimada, destino],
    )
    con.execute("INSERT INTO v_reviews_item VALUES ('alvo0001', ?, 'SP', 'beleza_saude')", [SELLER])
    return con


@CONFIG
@given(
    ref=datas_referencia,
    amostra_minima=st.integers(min_value=1, max_value=3),
    destino=st.sampled_from(UFS_DESTINO),
    dias_diff=st.integers(min_value=-3, max_value=3),
    segundos=st.integers(min_value=0, max_value=86_399),
    prazo_alvo_s=st.integers(min_value=3_600, max_value=40 * 86_400),
    critica=st.booleans(),
    dados=st.data(),
)
def test_property_47_p95_da_rota_e_estado_iminente(
    ref: date,
    amostra_minima: int,
    destino: str,
    dias_diff: int,
    segundos: int,
    prazo_alvo_s: int,
    critica: bool,
    dados: st.DataObject,
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 47: p95 da rota e estado iminente."""
    pedidos = dados.draw(_rota(ref))
    estimada = _meia_noite(ref - timedelta(days=dias_diff)) + timedelta(seconds=segundos)
    compra = estimada - timedelta(seconds=prazo_alvo_s)

    # Referência independente: pedidos válidos e entregues, com compra nos 12 meses até a ref.
    inicio = _meia_noite(_doze_meses_antes(ref))
    fim = _meia_noite(ref + timedelta(days=1))
    prazos = [
        p.prazo_s / 86_400
        for p in pedidos
        if p.destino == destino
        and p.prazo_s is not None
        and not p.entrega_antes_da_compra
        and inicio <= p.compra < fim
    ]
    n_ref = len(prazos)
    p95_ref = _p95_referencia(prazos) if n_ref >= amostra_minima else None
    previsto = prazo_alvo_s / 86_400
    if p95_ref is not None:
        assume(abs(p95_ref - previsto) > 1e-6)  # empate exato é arredondamento de ponto flutuante

    con = _banco(pedidos, (destino, compra, estimada))
    try:
        parametros = s1.ParametrosDetector.de_configuracao(
            limite_baixa_dias=3,
            limite_media_dias=7,
            categorias_criticas=("beleza_saude",) if critica else (),
            amostra_minima=amostra_minima,
        )
        r = s1.executar(
            _FonteMemoria(con),
            seller_id=SELLER,
            order_ids=["alvo0001"],
            parametros=parametros,
            data_referencia=ref,
        )
    finally:
        con.close()

    deve_ser_iminente = -1 <= dias_diff < 1 and p95_ref is not None and p95_ref > previsto
    event(f"iminente={deve_ser_iminente}")
    event(f"p95_nulo={p95_ref is None}")
    marcado = {p.order_id: p for p in r.marcados}.get("alvo0001")
    assert (marcado is not None and marcado.estado == "iminente") == deve_ser_iminente  # Req 10.4
    if marcado is not None:
        assert marcado.n_rota == n_ref
        if marcado.estado == "iminente":  # Req 10.3: alta em categoria crítica, baixa nas demais
            assert marcado.severidade_provisoria == ("alta" if critica else "baixa")
        if p95_ref is None:
            assert marcado.p95_prazo_rota_dias is None  # Req 26.4: nunca uma estimativa
        else:
            assert marcado.p95_prazo_rota_dias is not None
            assert abs(marcado.p95_prazo_rota_dias - p95_ref) <= 0.0051
