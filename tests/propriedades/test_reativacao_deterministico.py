"""Testes de propriedade da Reativação determinística (tarefa 19.6): Properties 24, 25, 27, 49, 51
e 58.

Requisitos: 18.2 a 18.8, 18.10 a 18.16, 19.1 a 19.5, 19.13, 21.3, 22.6, 22.9 a 22.11 e 23.3. Cada
Property é um único teste, com no mínimo 100 exemplos e o comentário ``Feature:`` com o texto do
design. Tudo roda em Modo_Simulado, sem rede (``tests/conftest.py`` bloqueia sockets), sem
credenciais (o sal do Grupo_Controle vem de um ``CofreAmbiente`` com ``Mapping``) e sem data atual:
a Data_Referencia é sorteada e o Log_Estruturado usa relógio injetado.

**Caminho real.** ``_executar`` roda o pipeline determinístico inteiro, na ordem do design:
S1 Elegibilidade → S2 Segmentacao → Grupo_Controle (com o armazém e o Log_Estruturado) → S3
Agendador → S4 Oferta. As consultas registradas da Reativação rodam de verdade no DuckDB: nas
Properties 24, 25, 27, 49 e 51, sobre tabelas em memória no formato das visões
(``tests/geradores/reativacao.py``); na Property 58, sobre a Carga_CSV de verdade, com as visões
``v_reativacao_*`` e a ``v_politica_contato`` do Estado, porque só ali existe ``review_score``. Os
parâmetros vêm da configuração efetiva real da Reativação e do Amigão, com os valores sorteados,
lidos pelos ``Parametros*.de_valores`` de cada subagente.

**Oráculo independente.** As funções ``_oraculo_*`` recalculam cada número em Python puro a partir
das compras sorteadas, sem importar nada da produção além dos tipos de entrada: precedência do
S1, combinação fechada da política, categoria principal nos 12 meses, Janela_Tipica pelos quantis
exatos (frações), coorte de 30 a 90 dias, score em fração exata com meio para cima, janelas k pelo
percurso uma a uma, mês civil do limite mensal, coocorrência posterior, gasto médio em centavos e
a Alçada. O balde do Grupo_Controle é recalculado pelo HMAC do design.

**Consolidação.** Os testes de propriedade das tarefas 19.1 a 19.5 ficam onde estão, como apoio
de cada peça (regra pura e SQL de cada subagente), com o comentário ``Apoio à Property N``.
"""

from __future__ import annotations

import calendar
import hashlib
import hmac
import random
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from math import floor
from pathlib import Path
from typing import Any

import duckdb
import pytest
from hypothesis import HealthCheck, event, example, given, settings
from hypothesis import strategies as st

from olist.agentes.reativacao import grupo_controle as gc
from olist.agentes.reativacao import s1_elegibilidade as s1
from olist.agentes.reativacao import s2_segmentacao as s2
from olist.agentes.reativacao import s3_agendador as s3
from olist.agentes.reativacao import s4_oferta as s4
from olist.dados.carga_csv import carregar
from olist.dados.estado import ArmazemGrupoReativacao, anexar_estado, migrar
from olist.dados.pseudonimo import pseudonimo
from olist.dados.repositorio import FonteConsulta, RepositorioDuckDB
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from olist.llm.cofre import CofreAmbiente
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.dados.csv_util import escrever_csv, origem_vazia
from tests.geradores.reativacao import (
    CATEGORIAS,
    SAL_PADRAO,
    SELLER,
    AlcadaGerada,
    CenarioReativacao,
    CenarioSegundaJanela,
    Compra,
    FonteMemoria,
    LinhaPolitica,
    MensagemGerada,
    banco_em_memoria,
    cenarios_reativacao,
    cenarios_segunda_janela,
    meia_noite,
    order_id,
    pseudo,
)

RAIZ = Path(__file__).resolve().parents[2]
SEM_LENTIDAO = [HealthCheck.too_slow, HealthCheck.data_too_large]
INSTANTE = datetime(2018, 10, 17, 12, tzinfo=UTC)
NOME_SAL = "REATIVACAO_SALT"
CHAVE_ID = "a1b2c3d4e5f6"


# =============================================================================== pipeline real
R1 = s1.ResultadoElegibilidade
R2 = s2.ResultadoSegmentacao
R3 = s3.ResultadoAgendador
R4 = s4.ResultadoOferta


@dataclass(frozen=True)
class Execucao:
    """Saída de cada etapa, por ``cliente_pseudo``."""

    s1: dict[str, R1]
    s2: dict[str, R2]
    grupo: gc.ResultadoGrupoControle
    s3: dict[str, R3]
    s4: dict[str, R4]


def _log() -> tuple[LogEstruturado, RepositorioLogEmMemoria]:
    repo = RepositorioLogEmMemoria()
    return LogEstruturado(repo, relogio=lambda: INSTANTE), repo


def _servico_gc(sal: str, armazem: Any = None) -> tuple[gc.GrupoControleReativacao, Any]:
    log, repo = _log()
    servico = gc.GrupoControleReativacao(
        armazem=armazem if armazem is not None else gc.ArmazemGrupoEmMemoria(),
        log=log,
        cofre=CofreAmbiente({NOME_SAL: sal}),
        chave_id=lambda: CHAVE_ID,
    )
    return servico, repo


def _executar(
    fonte: FonteConsulta,
    *,
    ref: date,
    valores: Mapping[str, Any],
    valores_amigao: Mapping[str, Any],
    sinais: Sequence[Mapping[str, Any]] = (),
    mensagens: Sequence[s3.MensagemReativacao] = (),
    servico: gc.GrupoControleReativacao,
    correlacao: str = "c-propriedade",
) -> Execucao:
    """S1 → S2 → Grupo_Controle → S3 → S4, com os contratos de ligação de cada etapa."""
    r1 = s1.avaliar(
        fonte,
        data_referencia=ref,
        parametros=s1.ParametrosElegibilidade.de_valores(valores_amigao),
        sinais=sinais,
    )
    por_s1 = {r.cliente_pseudo: r for r in r1}
    # Defeito D-19.6-1 (xfail abaixo): o S1 devolve ``reclamacao_em_aberto`` antes de
    # ``categoria_sem_janela``, e o S2 aceita esse cliente em ``segmentavel`` mas derruba o lote
    # inteiro quando a categoria não tem Janela_Tipica. Até a correção, o pipeline de teste só
    # encaminha o bloqueado por reclamação cuja categoria tem Janela_Tipica no próprio S2.
    com_janela = {c for c, e in s2.estatisticas_por_categoria(fonte, ref).items() if e.n_janela > 0}
    r2 = s2.segmentar(
        fonte,
        data_referencia=ref,
        parametros=s2.ParametrosSegmentacao.de_valores(valores),
        clientes=[
            r
            for r in r1
            if s2.segmentavel(r) and (r.elegivel or r.categoria_principal in com_janela)
        ],
    )
    por_s2 = {r.cliente_pseudo: r for r in r2}
    grupo = servico(
        list(por_s2),
        data_referencia=ref,
        parametros=gc.ParametrosGrupoControle.de_valores(valores),
        correlacao=correlacao,
    )
    r3 = s3.agendar(
        [s3.EntradaAgendador.de_etapas(por_s1[p], por_s2[p]) for p in grupo.tratamento],
        data_referencia=ref,
        parametros=s3.ParametrosAgendador.de_valores(valores),
        contador=s3.ContadorMensagensEmMemoria(list(mensagens)),
        grupo=grupo,
    )
    r4 = s4.ofertar(
        fonte,
        data_referencia=ref,
        parametros=s4.ParametrosOferta.de_valores(valores),
        entradas=[
            s4.EntradaOferta.de_etapas(por_s1[r.cliente_pseudo], r, seller_id=SELLER)
            for r in r3
            if r.prepara_mensagem
        ],
    )
    return Execucao(
        s1=por_s1,
        s2=por_s2,
        grupo=grupo,
        s3={r.cliente_pseudo: r for r in r3},
        s4={r.cliente_pseudo: r for r in r4},
    )


def _mensagens(cenario: CenarioReativacao) -> list[s3.MensagemReativacao]:
    return [
        s3.MensagemReativacao(
            pseudo(m.cliente),
            m.status,  # type: ignore[arg-type]
            None if m.aprovada is None else cenario.ref + timedelta(days=m.aprovada),
        )
        for m in cenario.mensagens
    ]


def _executar_cenario(
    cenario: CenarioReativacao, servico: gc.GrupoControleReativacao | None = None
) -> Execucao:
    con = banco_em_memoria(cenario.ref, cenario.compras, cenario.politica, cenario.alcada)
    try:
        return _executar(
            FonteMemoria(con),
            ref=cenario.ref,
            valores=cenario.valores_reativacao(),
            valores_amigao=cenario.valores_amigao(),
            sinais=cenario.sinais_do_barramento(),
            mensagens=_mensagens(cenario),
            servico=servico or _servico_gc(cenario.sal)[0],
        )
    finally:
        con.close()


# ================================================================================== oráculo
@dataclass(frozen=True)
class PedidoRef:
    oid: str
    momento: datetime
    itens: tuple[tuple[str | None, Decimal | None], ...]
    pagamentos: tuple[Decimal, ...]

    @property
    def dia(self) -> date:
        return self.momento.date()

    def categorias(self) -> set[str]:
        return {c for c, _ in self.itens if c is not None}


def _pedidos_por_cliente(ref: date, compras: Sequence[Compra]) -> dict[str, list[PedidoRef]]:
    """Pedidos comprados até o fim do dia da Data_Referencia, em ordem (momento, order_id)."""
    limite = meia_noite(ref) + timedelta(days=1)
    saida: dict[str, list[PedidoRef]] = {}
    for n, c in enumerate(compras):
        m = c.momento(ref)
        if m < limite:
            saida.setdefault(pseudo(c.cliente), []).append(
                PedidoRef(order_id(n), m, c.itens, c.pagamentos)
            )
    for lista in saida.values():
        lista.sort(key=lambda p: (p.momento, p.oid))
    return saida


def _arredondar(valor: Fraction, casas: int) -> Fraction:
    """Meio para cima (valores não negativos), exato."""
    escala = 10**casas
    return Fraction(floor(valor * escala + Fraction(1, 2)), escala)


def _decimal(valor: Fraction, casas: int) -> Decimal:
    return Decimal(valor.numerator * 10**casas // valor.denominator).scaleb(-casas)


def _quantil(valores: Sequence[int], q: Fraction) -> int:
    """``quantile_cont`` (interpolação linear) exato, arredondado meio para cima."""
    x = sorted(valores)
    pos = q * (len(x) - 1)
    baixo = floor(pos)
    alto = min(baixo + 1, len(x) - 1)
    return int(_arredondar(x[baixo] + (pos - baixo) * (x[alto] - x[baixo]), 0))


def _doze_meses_antes(ref: date) -> datetime:
    ano = ref.year - 1
    return datetime(ano, ref.month, min(ref.day, calendar.monthrange(ano, ref.month)[1]))


def _oraculo_s1(cenario: CenarioReativacao) -> dict[str, tuple[str | None, str | None]]:
    """(motivo, categoria_principal) de cada Cliente_Unico com pedido até a Data_Referencia."""
    ref = cenario.ref
    pedidos = _pedidos_por_cliente(ref, cenario.compras)
    com_janela = {
        cat for lista in pedidos.values() if len(lista) >= 2 for cat in lista[0].categorias()
    }
    inicio_12m = _doze_meses_antes(ref)
    saida: dict[str, tuple[str | None, str | None]] = {}
    for p, lista in pedidos.items():
        gasto_12m: dict[str, Decimal] = {}
        gasto_total: dict[str, Decimal] = {}
        for ped in lista:
            for cat, preco in ped.itens:
                if cat is None or preco is None:
                    continue
                gasto_total[cat] = gasto_total.get(cat, Decimal(0)) + preco
                if ped.momento >= inicio_12m:
                    gasto_12m[cat] = gasto_12m.get(cat, Decimal(0)) + preco
        base = gasto_12m or gasto_total
        principal = min(base, key=lambda c: (-base[c], c)) if base else None

        linhas = [li for li in cenario.politica if pseudo(li.cliente) == p]
        opt_in = bool(linhas) and all(li.opt_in is True for li in linhas)
        validades = [li.validade for li in linhas]
        validade = (
            None
            if not linhas or any(v is None for v in validades)
            else ref + timedelta(days=min(v for v in validades if v is not None))
        )
        opt_out = any(li.opt_out is not False for li in linhas)
        reclamacao = any(li.reclamacao is not False for li in linhas)
        sinal = any(pseudo(c) == p and 0 <= d <= cenario.validade_sinal for c, d in cenario.sinais)

        motivo: str | None
        if len(lista) > 1:
            motivo = "ja_comprou_mais_de_uma_vez"
        elif not linhas or opt_out or not opt_in or validade is None:
            motivo = "sem_opt_in"
        elif validade < ref:
            motivo = "opt_in_expirado"
        elif reclamacao:
            motivo = "reclamacao_em_aberto"
        elif principal is None or principal not in com_janela:
            motivo = "categoria_sem_janela"
        elif sinal:
            motivo = "atendimento_recentemente_aberto"
        else:
            motivo = None
        saida[p] = (motivo, principal)
    return saida


@dataclass(frozen=True)
class CategoriaRef:
    janela: tuple[int, int] | None
    n_coorte: int
    n_recompra: int


def _oraculo_categorias(ref: date, compras: Sequence[Compra]) -> dict[str, CategoriaRef]:
    """Janela_Tipica (p25 e p75 dos dias até a segunda compra) e coorte de 30 a 90 dias."""
    dias: dict[str, list[int]] = {}
    coorte: dict[str, list[bool]] = {}
    corte = ref - timedelta(days=90)
    for lista in _pedidos_por_cliente(ref, compras).values():
        primeira = lista[0]
        for cat in primeira.categorias():
            dias.setdefault(cat, [])
            if len(lista) >= 2:
                dias[cat].append((lista[1].dia - primeira.dia).days)
            if primeira.dia <= corte:
                coorte.setdefault(cat, []).append(
                    any(30 <= (o.dia - primeira.dia).days <= 90 for o in lista[1:])
                )
    return {
        cat: CategoriaRef(
            (_quantil(d, Fraction(1, 4)), _quantil(d, Fraction(3, 4))) if d else None,
            len(coorte.get(cat, [])),
            sum(coorte.get(cat, [])),
        )
        for cat, d in dias.items()
    }


def _oraculo_score(cat: CategoriaRef, amostra_minima: int) -> tuple[Decimal, bool]:
    insuficiente = cat.n_coorte < amostra_minima
    if insuficiente or cat.n_coorte == 0:
        return Decimal(0), insuficiente
    return _decimal(_arredondar(Fraction(cat.n_recompra, cat.n_coorte), 4), 4), False


def _k(dias: int, inicio: int, fim: int) -> int | None:
    """Janela vigente, percorrendo as janelas uma a uma (sem a fórmula)."""
    if dias < inicio:
        return None
    k, a, b = 1, inicio, fim
    while not a <= dias <= b:
        k, a, b = k + 1, b + 1, b + 1 + (fim - inicio)
    return k


def _abertura(k: int, inicio: int, fim: int) -> int:
    return inicio + (k - 1) * (fim - inicio + 1)


def _mes_seguinte(ref: date) -> date:
    return date(ref.year + 1, 1, 1) if ref.month == 12 else date(ref.year, ref.month + 1, 1)


def _enviadas(cenario: CenarioReativacao, p: str) -> int:
    ref = cenario.ref
    return sum(
        1
        for m in cenario.mensagens
        if pseudo(m.cliente) == p
        and m.status in ("aprovada", "contato_confirmado")
        and m.aprovada is not None
        and ref.replace(day=1) <= ref + timedelta(days=m.aprovada) <= ref
    )


def _oraculo_s3(
    cenario: CenarioReativacao, p: str, janela: tuple[int, int], reclamacao: bool
) -> tuple[str | None, int, bool, date | None, date | None]:
    """(motivo, k, janela_aberta, proximo_disparo, bloqueado_ate) do S3."""
    ref = cenario.ref
    ultima = max(o.dia for o in _pedidos_por_cliente(ref, cenario.compras)[p])
    dias = (ref - ultima).days
    inicio, fim = janela
    k = _k(dias, inicio, fim)
    if k is None:
        return "janela_fechada", 1, False, ultima + timedelta(days=inicio), None
    if reclamacao:
        abre = ultima + timedelta(days=_abertura(k + 1, inicio, fim))
        return "reclamacao_em_aberto", k, True, abre, abre
    if _enviadas(cenario, p) >= cenario.frequencia_mensal_max:
        return "ja_enviado_no_mes", k, True, None, _mes_seguinte(ref)
    return None, k, True, None, None


def _oraculo_oferta(
    cenario: CenarioReativacao, origem: str
) -> tuple[str, str | None, int, Decimal | None, str | None]:
    """(tipo, categoria_sugerida, coocorrencia_n, valor_pct, motivo) do S4."""
    pedidos = _pedidos_por_cliente(cenario.ref, cenario.compras)
    clientes_destino: dict[str, set[str]] = {}
    for p, lista in pedidos.items():
        cats = [o.categorias() for o in lista]
        primeira = next((i for i, cs in enumerate(cats) if origem in cs), None)
        if primeira is None:
            continue
        for cs in cats[primeira + 1 :]:
            for destino in cs - {origem}:
                clientes_destino.setdefault(destino, set()).add(p)
    todos = [o for lista in pedidos.values() for o in lista]

    def gasto_medio(cat: str) -> Fraction | None:
        precos = [pr for o in todos for c, pr in o.itens if c == cat and pr is not None]
        if not precos:
            return None
        n_pedidos = sum(1 for o in todos if cat in o.categorias())
        return _arredondar(Fraction(sum(precos, Decimal(0))) / n_pedidos, 2)

    elegiveis = [
        (len(cl), d) for d, cl in clientes_destino.items() if len(cl) >= cenario.coocorrencia_minima
    ]
    if elegiveis:
        maior = max(n for n, _ in elegiveis)
        empatados = sorted(d for n, d in elegiveis if n == maior)
        gastos = {d: gasto_medio(d) for d in empatados}
        com_gasto = [d for d in empatados if gastos[d] is not None]
        if com_gasto:
            topo = max(g for d in com_gasto if (g := gastos[d]) is not None)
            vencedor = min(d for d in com_gasto if gastos[d] == topo)
        else:
            vencedor = empatados[0]
        return "cross_sell", vencedor, maior, None, None
    a = cenario.alcada
    if a.piso > a.teto:
        return "indisponivel", None, 0, None, "acima_do_teto"
    if a.disponiveis == 0:
        return "indisponivel", None, 0, None, "cupom_zerado"
    return "cupom", None, 0, a.piso, None


def _balde(p: str, sal: str) -> int:
    resumo = hmac.new(sal.encode(), b"olist.grupo_controle.v1:" + p.encode(), hashlib.sha256)
    return int.from_bytes(resumo.digest()[:8], "big") % 10_000


def _limiar(proporcao: float) -> int:
    return int(_arredondar(Fraction(repr(proporcao)) * 10_000, 0))


def _oraculo_controle(p: str, cenario_sal: str, proporcao: float) -> bool:
    return _balde(p, cenario_sal) < _limiar(proporcao)


# =========================================================================== exemplos de borda
_REF = date(2018, 8, 20)
_OK = AlcadaGerada(Decimal(10), Decimal(50), 5)


def _cen(
    compras: Sequence[Compra],
    *,
    politica: Sequence[LinhaPolitica] | None = None,
    mensagens: Sequence[MensagemGerada] = (),
    sinais: Sequence[tuple[int, int]] = (),
    alcada: AlcadaGerada = _OK,
    amostra: int = 30,
    cooc: int = 30,
    freq: int = 1,
    proporcao: float = 0.0,
    ref: date = _REF,
) -> CenarioReativacao:
    clientes = tuple(sorted({c.cliente for c in compras}))
    return CenarioReativacao(
        ref=ref,
        compras=tuple(compras),
        politica=tuple(
            politica
            if politica is not None
            else [LinhaPolitica(c, True, 365, False, False) for c in clientes]
        ),
        sinais=tuple(sinais),
        validade_sinal=30,
        alcada=alcada,
        mensagens=tuple(mensagens),
        amostra_minima=amostra,
        coocorrencia_minima=cooc,
        frequencia_mensal_max=freq,
        proporcao_controle=proporcao,
        sal=SAL_PADRAO,
        clientes=clientes,
    )


def _c(cliente: int, dias: int, *cats: str | None, preco: str = "10", minuto: int = 720) -> Compra:
    return Compra(cliente, dias, minuto, tuple((c, Decimal(preco)) for c in cats), (Decimal(5),))


A, B, C = CATEGORIAS[:3]
# Repetidor (cliente 9) dá a A a Janela_Tipica [10, 10]; cliente 0 compra A uma vez.
_JANELA_A = [_c(9, 200, A), _c(9, 190, A)]
#: Cada motivo do S1 na ordem da precedência, e a categoria de maior gasto em 12 meses contra a
#: de maior gasto total (365 e 366 dias antes).
EXEMPLOS_24 = (
    _cen(
        [
            *_JANELA_A,
            _c(0, 20, A),
            _c(1, 20, A),
            _c(2, 20, A),
            _c(3, 20, A),
            _c(4, 20, C),
            _c(5, 20, A),
        ],
        politica=[
            LinhaPolitica(0, True, 365, False, False),
            LinhaPolitica(1, None, 365, False, False),
            LinhaPolitica(2, True, -1, False, False),
            LinhaPolitica(3, True, 0, False, True),
            LinhaPolitica(4, True, 365, False, False),
            LinhaPolitica(5, True, 365, False, False),
            LinhaPolitica(5, True, 365, None, False),
            LinhaPolitica(9, True, 365, False, False),
        ],
        sinais=[(0, 30), (3, 0)],
    ),
    _cen(
        [
            *_JANELA_A,
            _c(8, 300, B),
            _c(8, 299, B),
            Compra(0, 365, 0, ((B, Decimal(90)), (A, Decimal(1))), ()),
            Compra(1, 366, 1439, ((B, Decimal(90)), (A, Decimal(1))), ()),
        ],
        sinais=[(1, 31)],
    ),
)


def _com(exemplos: Sequence[CenarioReativacao]) -> Any:
    def decorar(f: Any) -> Any:
        for e in exemplos:
            f = example(cenario=e)(f)
        return f

    return decorar


# ================================================================================ Property 24
# Feature: olist-ai-agents-marketplace, Property 24: Elegibilidade da Reativação
@settings(max_examples=200, deadline=None, suppress_health_check=SEM_LENTIDAO)
@_com(EXEMPLOS_24)
@given(cenario=cenarios_reativacao())
def test_property_24_elegibilidade_da_reativacao(cenario: CenarioReativacao) -> None:
    """Feature: olist-ai-agents-marketplace, Property 24: Elegibilidade da Reativação.

    Para qualquer cliente e conjunto de dados, o Modulo_Reativacao devolve elegível ou um único
    motivo de exclusão, igual à primeira regra que casa na ordem ja_comprou_mais_de_uma_vez,
    sem_opt_in, opt_in_expirado, reclamacao_em_aberto, categoria_sem_janela,
    atendimento_recentemente_aberto, e para clientes com várias categorias a categoria principal
    é a de maior gasto nos últimos 12 meses. (Req 18.2 a 18.8, 21.3)
    """
    ex = _executar_cenario(cenario)
    esperado = _oraculo_s1(cenario)
    obtido = {p: (r.motivo_exclusao, r.categoria_principal) for p, r in ex.s1.items()}
    assert obtido == esperado
    for r in ex.s1.values():
        assert r.elegivel == (r.motivo_exclusao is None)
        assert r.como_dict()["motivo_exclusao"] in (None, *s1.PRECEDENCIA)
        event(f"motivo={r.motivo_exclusao}")
    # Só o elegível e o bloqueado por reclamação (com Janela_Tipica, D-19.6-1) seguem no
    # pipeline; nenhum excluído chega ao S4.
    janelas = {c for c, e in _oraculo_categorias(cenario.ref, cenario.compras).items() if e.janela}
    assert set(ex.s2) == {
        p
        for p, (m, cat) in esperado.items()
        if m is None or (m == "reclamacao_em_aberto" and cat in janelas)
    }
    assert all(esperado[p][0] is None for p in ex.s4)


# ================================================================================ Property 25
EXEMPLOS_25 = (
    # Cliente 0 a 9 dias da compra (janela [10, 10] ainda fechada) e a 10 dias (abre no dia).
    _cen([*_JANELA_A, _c(0, 9, A), _c(1, 10, A)], amostra=1),
    # Coorte de A com 2 clientes (primeira compra no corte de 90 dias), 1 recompra com 30 dias.
    _cen(
        [_c(7, 90, A), _c(7, 60, A), _c(6, 120, A), _c(6, 119, B), _c(0, 0, A)],
        amostra=2,
    ),
    _cen([_c(7, 90, A), _c(7, 60, A), _c(6, 91, A), _c(6, 0, B), _c(0, 0, A)], amostra=3),
    # Coorte de 32 com 1 recompra: 1/32 = 0,03125 vira 0,0313 (meio para cima, não 0,0312).
    _cen([_c(7, 120, A), _c(7, 80, A), *(_c(k, 120, A) for k in range(100, 131))]),
)


# Feature: olist-ai-agents-marketplace, Property 25: Agendamento pela janela
@settings(max_examples=200, deadline=None, suppress_health_check=SEM_LENTIDAO)
@_com(EXEMPLOS_25)
@given(cenario=cenarios_reativacao())
def test_property_25_agendamento_pela_janela(cenario: CenarioReativacao) -> None:
    """Feature: olist-ai-agents-marketplace, Property 25: Agendamento pela janela.

    Para qualquer cliente elegível e Data_Referencia, se a Janela_Tipica ainda não abriu, o
    disparo é agendado para a abertura e não há envio imediato. Coorte menor que 30 marca
    cohort_insuficiente, e ausência de coorte dá score 0. (Req 18.10, 18.11, 18.12)

    O 30 é ``limites.amostra_minima`` da configuração efetiva, sorteado em volta do padrão.
    """
    ex = _executar_cenario(cenario)
    cats = _oraculo_categorias(cenario.ref, cenario.compras)
    for seg in ex.s2.values():
        cat = cats[seg.categoria_principal]
        assert cat.janela is not None
        assert (seg.inicio_dias, seg.fim_dias) == cat.janela
        score, insuficiente = _oraculo_score(cat, cenario.amostra_minima)
        assert seg.cohort_insuficiente is insuficiente
        assert seg.cohort_insuficiente == (cat.n_coorte < cenario.amostra_minima)
        assert Decimal(str(seg.score_propensao)) == score
        if cat.n_coorte == 0:
            assert seg.score_propensao == 0
        event(
            f"coorte={'vazia' if cat.n_coorte == 0 else 'insuficiente' if insuficiente else 'ok'}"
        )
    for p, r in ex.s3.items():
        inicio = ex.s2[p].inicio_dias
        ultima = cenario.ref - timedelta(days=ex.s2[p].recencia_dias)
        if ex.s2[p].recencia_dias < inicio:
            event("janela ainda fechada")
            assert (r.motivo, r.janela_aberta, r.k, r.bloqueado_ate) == (
                "janela_fechada",
                False,
                1,
                None,
            )
            assert r.proximo_disparo == ultima + timedelta(days=inicio)
            assert r.proximo_disparo > cenario.ref
            assert not r.prepara_mensagem and p not in ex.s4
        else:
            assert r.janela_aberta and r.motivo != "janela_fechada"


# ================================================================================ Property 27
EXEMPLOS_27 = (
    # Cross-sell: B e C com n = 2; empate decidido pelo gasto médio (C, 30 contra 20).
    _cen(
        [
            *_JANELA_A,
            _c(0, 15, A),
            _c(5, 100, A),
            _c(5, 90, B, C, preco="20"),
            _c(6, 100, A),
            _c(6, 90, B),
            _c(6, 80, C, preco="40"),
        ],
        cooc=2,
    ),
    # Mesmo n e mesmo gasto: ordem alfabética.
    _cen([*_JANELA_A, _c(0, 15, A), _c(5, 100, A), _c(5, 90, B, C)], cooc=1),
    # Sem cross-sell: piso igual ao teto (cupom), piso acima do teto, sem cupons.
    _cen([*_JANELA_A, _c(0, 15, A)], alcada=AlcadaGerada(Decimal(15), Decimal(15), 1)),
    _cen([*_JANELA_A, _c(0, 15, A)], alcada=AlcadaGerada(Decimal("15.01"), Decimal(15), 0)),
    _cen([*_JANELA_A, _c(0, 15, A)], alcada=AlcadaGerada(Decimal(10), Decimal(50), 0)),
    # Limite mensal: 1 aprovada no mês (bloqueia), 1 no mês anterior e 1 depois da
    # Data_Referencia (não contam), na virada de ano.
    _cen(
        [*_JANELA_A, _c(0, 15, A), _c(1, 15, A)],
        mensagens=[
            MensagemGerada(0, "contato_confirmado", 0),
            MensagemGerada(1, "aprovada", -1),
            MensagemGerada(1, "aprovada", 1),
            MensagemGerada(1, "rejeitada", 0),
        ],
        ref=date(2019, 1, 1),
    ),
    _cen(
        [*_JANELA_A, _c(0, 15, A)],
        mensagens=[MensagemGerada(0, "aprovada", -30), MensagemGerada(0, "aprovada", 0)],
        freq=2,
        ref=date(2018, 12, 31),
    ),
)


# Feature: olist-ai-agents-marketplace, Property 27: Oferta, Alçada e limite mensal
@settings(max_examples=300, deadline=None, suppress_health_check=SEM_LENTIDAO)
@_com(EXEMPLOS_27)
@given(cenario=cenarios_reativacao())
def test_property_27_oferta_alcada_e_limite_mensal(cenario: CenarioReativacao) -> None:
    """Feature: olist-ai-agents-marketplace, Property 27: Oferta, Alçada e limite mensal.

    Para qualquer cliente elegível, qualquer histórico de mensagens aprovadas e qualquer
    `frequencia_mensal_max` >= 1, a oferta é cross-sell apenas quando a coocorrência é maior ou
    igual a 30 (com mais de um elegível, vence o de maior n e, em empate, o de maior gasto
    médio), caso contrário é cupom de valor igual ao piso da Alçada, piso acima do teto resulta
    em "indisponivel", cliente cuja contagem de mensagens no mês civil da Data_Referencia é maior
    ou igual a `frequencia_mensal_max` é bloqueado com "ja_enviado_no_mes" (mensagens de outros
    meses não contam), e sem cupons registra "cupom_zerado". (Req 19.1 a 19.5, 19.13)

    O 30 é ``oferta.coocorrencia_minima`` da configuração efetiva, sorteado em volta do padrão.
    """
    ex = _executar_cenario(cenario)
    cats = _oraculo_categorias(cenario.ref, cenario.compras)
    s1_ref = _oraculo_s1(cenario)
    liberados = set()
    for p, r in ex.s3.items():
        cat = s1_ref[p][1]
        assert cat is not None
        janela = cats[cat].janela
        assert janela is not None
        reclamacao = s1_ref[p][0] == "reclamacao_em_aberto"
        assert (r.motivo, r.k, r.janela_aberta, r.proximo_disparo, r.bloqueado_ate) == _oraculo_s3(
            cenario, p, janela, reclamacao
        )
        if not r.janela_aberta or reclamacao:
            assert p not in ex.s4
            continue
        enviadas = _enviadas(cenario, p)
        assert r.enviadas_no_mes == enviadas
        if enviadas >= cenario.frequencia_mensal_max:
            event("ja_enviado_no_mes")
            assert r.motivo == "ja_enviado_no_mes" and not r.prepara_mensagem
            assert r.bloqueado_ate == _mes_seguinte(cenario.ref)
            assert p not in ex.s4
        else:
            assert r.motivo is None and r.prepara_mensagem
            liberados.add(p)
    assert set(ex.s4) == liberados
    for p, o in ex.s4.items():
        categoria = ex.s1[p].categoria_principal
        assert categoria is not None
        tipo, sugerida, n, valor_pct, motivo = _oraculo_oferta(cenario, categoria)
        event(f"oferta={tipo}/{motivo}")
        assert (o.tipo, o.categoria_sugerida, o.coocorrencia_n, o.motivo) == (
            tipo,
            sugerida,
            n,
            motivo,
        )
        assert (None if o.cupom is None else o.cupom.valor_pct) == valor_pct
        if o.cupom is not None:
            assert o.cupom.piso == cenario.alcada.piso and o.cupom.teto == cenario.alcada.teto
        assert o.motivo != "ja_enviado_no_mes"


# ================================================================================ Property 49
@contextmanager
def _estado() -> Iterator[duckdb.DuckDBPyConnection]:
    con = duckdb.connect(":memory:")
    try:
        anexar_estado(con, None, criar=True)
        migrar(con)
        yield con
    finally:
        con.close()


def _populacao(semente: int, n: int) -> list[str]:
    return ["cp1_" + hashlib.sha256(f"{semente}:{i}".encode()).hexdigest()[:32] for i in range(n)]


@st.composite
def _cenarios_49(draw: st.DrawFn) -> tuple[CenarioReativacao, list[tuple[int, list[bool]]], int]:
    cenario = draw(cenarios_reativacao())
    execucoes = draw(
        st.lists(
            st.tuples(st.integers(0, 60), st.lists(st.booleans(), min_size=8, max_size=8)),
            min_size=1,
            max_size=3,
        )
    )
    return cenario, execucoes, draw(st.integers(0, 2**32))


# Feature: olist-ai-agents-marketplace, Property 49: Atribuição determinística do Grupo_Controle
@settings(max_examples=150, deadline=None, suppress_health_check=SEM_LENTIDAO)
@example(caso=(_cen([*_JANELA_A, _c(0, 15, A), _c(1, 15, A), _c(2, 15, A)], proporcao=0.5), [], 0))
# 0,12345 · 10.000 = 1.234,5 vira limiar 1.235 (meio para cima); com a semente 0 há cliente no
# balde 1.234, que fica no controle só com o arredondamento certo.
@example(caso=(_cen([*_JANELA_A, _c(0, 15, A)], proporcao=0.12345), [], 0))
@given(caso=_cenarios_49())
def test_property_49_atribuicao_deterministica_do_grupo_controle(
    caso: tuple[CenarioReativacao, list[tuple[int, list[bool]]], int],
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 49: Atribuição determinística do
    Grupo_Controle.

    Para qualquer customer_unique_id, qualquer proporção configurada e qualquer sequência de
    execuções no mesmo período de medição, a atribuição a tratamento ou controle é a mesma em
    toda execução, o grupo de controle não recebe mensagem preparada e cada cliente de controle
    gera uma entrada `grupo_controle` no Log_Estruturado, e para qualquer população de pelo menos
    10.000 clientes a fração atribuída ao controle fica a até 2 pontos percentuais da proporção
    configurada. (Req 22.6, 22.9, 22.10, 22.11)
    """
    cenario, execucoes, semente = caso
    proporcao, sal = cenario.proporcao_controle, cenario.sal
    with _estado() as estado:
        servico, repo = _servico_gc(sal, ArmazemGrupoReativacao(estado))
        ex = _executar_cenario(cenario, servico)
        segmentados = sorted(ex.s2)
        esperado = {p: _oraculo_controle(p, sal, proporcao) for p in segmentados}
        controle = {p for p, c in esperado.items() if c}
        # Primeira execução: o pipeline inteiro. O controle não chega ao S3 nem ao S4.
        assert set(ex.grupo.controle) == controle
        assert set(ex.grupo.tratamento) == set(segmentados) - controle
        assert set(ex.s3) == set(ex.grupo.tratamento)
        assert not controle & (set(ex.s3) | set(ex.s4))
        for p in controle:
            with pytest.raises(s3.ErroAgendador):
                s3.agendar(
                    [s3.EntradaAgendador.de_etapas(ex.s1[p], ex.s2[p])],
                    data_referencia=cenario.ref,
                    parametros=s3.ParametrosAgendador(1),
                    contador=s3.ContadorMensagensVazio(),
                    grupo=ex.grupo,
                )
        logados = [sorted(controle)]
        # Execuções seguintes do mesmo período: outro dia, outra ordem e outro subconjunto.
        parametros = gc.ParametrosGrupoControle.de_valores(cenario.valores_reativacao())
        for n, (atraso, escolha) in enumerate(execucoes):
            lote = [p for i, p in enumerate(segmentados) if escolha[i % len(escolha)]]
            random.Random(n).shuffle(lote)
            r = servico(
                lote,
                data_referencia=cenario.ref + timedelta(days=atraso),
                parametros=parametros,
                correlacao=f"c{n}",
            )
            assert set(r.controle) == {p for p in lote if esperado[p]}
            assert set(r.tratamento) == {p for p in lote if not esperado[p]}
            logados.append(sorted(r.controle))
        linhas = estado.execute(
            "SELECT cliente_pseudo, grupo, data_referencia FROM estado.grupo_reativacao"
        ).fetchall()
    assert sorted(linhas) == sorted(
        (p, "controle" if esperado[p] else "tratamento", cenario.ref) for p in segmentados
    )
    entradas = repo.consultar()
    assert [e.detalhes["cliente_pseudo"] for e in entradas] == [p for lote in logados for p in lote]
    for e in entradas:
        assert e.evento == "grupo_controle"
        assert e.resultado == {"grupo": "controle", "mensagem_preparada": False}
    # População de pelo menos 10.000 clientes.
    populacao = _populacao(semente, 10_000 + semente % 50)
    grande, _ = _servico_gc(sal)
    r = grande(populacao, data_referencia=cenario.ref, parametros=parametros, correlacao="pop")
    n_controle = sum(_oraculo_controle(p, sal, proporcao) for p in populacao)
    assert len(r.controle) == n_controle
    assert abs(Fraction(n_controle, len(populacao)) - Fraction(repr(proporcao))) <= Fraction(2, 100)


# ================================================================================ Property 51
def _banco_segunda_janela(c: CenarioSegundaJanela) -> duckdb.DuckDBPyConnection:
    """Cliente-alvo 0 com uma compra de A em ``ref_compra``; os clientes 1..n compraram A duas
    vezes, muito antes, com os ``gaps`` dias entre as compras (só A, então sem cross-sell)."""
    compras = [Compra(0, 0, 720, ((A, Decimal(10)),), ())]
    for j, gap in enumerate(c.gaps, start=1):
        compras += [
            Compra(j, 500, 720, ((A, Decimal(10)),), ()),
            Compra(j, 500 - gap, 720, ((A, Decimal(10)),), ()),
        ]
    politica = [LinhaPolitica(i, True, 5000, False, False) for i in range(len(c.gaps) + 1)]
    return banco_em_memoria(c.ref_compra, compras, politica, c.alcada)


# Feature: olist-ai-agents-marketplace, Property 51: Bloqueio até a Segunda_Janela
@settings(max_examples=150, deadline=None, suppress_health_check=SEM_LENTIDAO)
@example(caso=CenarioSegundaJanela(_REF, (14, 14, 26, 26), (True, False), _OK))
@example(caso=CenarioSegundaJanela(_REF, (14, 14, 26, 26), (True, True, False), _OK))
@example(caso=CenarioSegundaJanela(_REF, (0,), (True, True, True, False), _OK))
@example(caso=CenarioSegundaJanela(date(2018, 12, 31), (3,), (False, True), _OK))
@given(caso=cenarios_segunda_janela())
def test_property_51_bloqueio_ate_a_segunda_janela(caso: CenarioSegundaJanela) -> None:
    """Feature: olist-ai-agents-marketplace, Property 51: Bloqueio até a Segunda_Janela.

    Para qualquer Janela_Tipica com `abre_em_dias <= encerra_em_dias`, qualquer k >= 1 e qualquer
    sequência de estados da reclamação (aberta ou resolvida) na abertura de cada janela, a janela
    k é `[abre_em_dias + (k-1)·D, encerra_em_dias + (k-1)·D]` com
    `D = encerra_em_dias - abre_em_dias + 1`, as janelas consecutivas não se sobrepõem nem deixam
    lacuna, nenhuma mensagem nem cupom é preparado em janela na qual a reclamação está aberta, e a
    primeira reavaliação de elegibilidade ocorre na abertura da primeira janela posterior à
    vigente na qual a reclamação está resolvida. (Req 18.5, 18.14, 18.15, 18.16, 23.3)

    A Janela_Tipica sai do SQL do S2 (p25 e p75 dos ``gaps``) e o estado da reclamação, da
    ``v_politica_contato`` que o S1 lê, constante dentro de cada janela.
    """
    inicio = _quantil(caso.gaps, Fraction(1, 4))
    fim = _quantil(caso.gaps, Fraction(3, 4))
    d = fim - inicio + 1
    n = len(caso.estados)
    estados = (*caso.estados, False)  # a janela n + 1 fecha a sequência com reclamação resolvida
    alvo = pseudo(0)
    valores = _cen([]).valores_reativacao()
    amigao = _cen([]).valores_amigao()
    servico, _ = _servico_gc(SAL_PADRAO)
    con = _banco_segunda_janela(caso)
    vistos: dict[int, Execucao] = {}

    def rodar(dias: int) -> Execucao:
        if dias not in vistos:
            k = _k(dias, inicio, fim)
            con.execute(
                "UPDATE v_politica_contato SET reclamacao_em_aberto = ? WHERE cliente_pseudo = ?",
                [k is not None and estados[k - 1], alvo],
            )
            vistos[dias] = _executar(
                FonteMemoria(con),
                ref=caso.ref_compra + timedelta(days=dias),
                valores=valores,
                valores_amigao=amigao,
                servico=servico,
            )
        return vistos[dias]

    dias_avaliados = {0, max(inicio - 1, 0)}
    for k in range(1, n + 2):
        a = _abertura(k, inicio, fim)
        dias_avaliados |= {a, a + d // 2, a + d - 1}
    try:
        for dias in sorted(dias_avaliados):
            ex = rodar(dias)
            assert (ex.s2[alvo].inicio_dias, ex.s2[alvo].fim_dias) == (inicio, fim)
            r = ex.s3[alvo]
            k_ou_nada = _k(dias, inicio, fim)
            if k_ou_nada is None:
                assert r.motivo == "janela_fechada" and alvo not in ex.s4
                continue
            k = k_ou_nada
            a, b = _abertura(k, inicio, fim), _abertura(k, inicio, fim) + d - 1
            assert (a, b) == (inicio + (k - 1) * d, fim + (k - 1) * d)
            assert r.k == k and r.janela_aberta
            assert s3.janela(k, inicio, fim) == (a, b)
            assert s3.janela(k + 1, inicio, fim)[0] == b + 1  # sem sobreposição nem lacuna
            if estados[k - 1]:
                event("reclamação aberta na janela")
                assert ex.s1[alvo].motivo_exclusao == "reclamacao_em_aberto"
                assert r.motivo == "reclamacao_em_aberto" and not r.prepara_mensagem
                assert alvo not in ex.s4  # nem mensagem nem cupom
                proxima = caso.ref_compra + timedelta(days=_abertura(k + 1, inicio, fim))
                assert r.proximo_disparo == r.bloqueado_ate == proxima
                j = next(i for i in range(k + 1, n + 2) if not estados[i - 1])
                atual = r
                while not atual.prepara_mensagem:
                    assert atual.proximo_disparo is not None
                    seguinte = rodar((atual.proximo_disparo - caso.ref_compra).days)
                    atual = seguinte.s3[alvo]
                assert (atual.data_referencia - caso.ref_compra).days == _abertura(j, inicio, fim)
                assert seguinte.s4[alvo].tipo == "cupom"
            else:
                assert r.prepara_mensagem and ex.s4[alvo].tipo == "cupom"
    finally:
        con.close()


# ================================================================================ Property 58
CHAVE = b"k" * 32
_PRODUTOS = {cat: f"p_{cat}" for cat in CATEGORIAS[:3]}


@dataclass(frozen=True)
class CenarioNotas:
    ref: date
    compras: tuple[Compra, ...]
    opt_in: tuple[bool, ...]  # por cliente 0..17
    notas: tuple[tuple[int, int] | None, ...]  # por pedido: (nota A, nota B) ou sem avaliação


@st.composite
def _cenarios_notas(draw: st.DrawFn) -> CenarioNotas:
    """A população de ``cenarios_reativacao`` (preço nulo vira 0, que a Carga_CSV representa),
    com Opt_In sorteado por cliente e duas notas por pedido avaliado, quase sempre diferentes."""
    base = draw(cenarios_reativacao())
    compras = tuple(
        replace(c, itens=tuple((cat, Decimal(0) if p is None else p) for cat, p in c.itens))
        for c in base.compras
    )
    nota = st.tuples(st.integers(1, 5), st.integers(0, 4)).map(
        lambda t: (t[0], (t[0] - 1 + t[1]) % 5 + 1)
    )
    return CenarioNotas(
        ref=base.ref,
        compras=compras,
        opt_in=tuple(
            draw(st.lists(st.sampled_from((True, True, False)), min_size=18, max_size=18))
        ),
        notas=tuple(draw(st.lists(st.none() | nota, min_size=len(compras), max_size=len(compras)))),
    )


def _carga(pasta: Path, c: CenarioNotas) -> Path:
    o = origem_vazia(pasta)
    unicos = sorted({x.cliente for x in c.compras})
    oids = [order_id(n) for n in range(len(c.compras))]
    escrever_csv(
        o,
        "customers",
        *(f"c_{oid},u{x.cliente},01000,cidade,SP" for oid, x in zip(oids, c.compras, strict=True)),
    )
    escrever_csv(o, "sellers", f"{SELLER},01000,sp,SP")
    escrever_csv(
        o,
        "products",
        *(f"{p},{cat},10,20,1,100,10,10,10" for cat, p in _PRODUTOS.items()),
        "p_sem,,10,20,1,100,10,10,10",
    )
    escrever_csv(
        o,
        "orders",
        *(
            f"{oid},c_{oid},delivered,{x.momento(c.ref):%Y-%m-%d %H:%M:%S},,,,"
            for oid, x in zip(oids, c.compras, strict=True)
        ),
    )
    escrever_csv(
        o,
        "order_items",
        *(
            f"{oid},{i},{_PRODUTOS.get(cat or '', 'p_sem')},{SELLER},2018-08-05 00:00:00,"
            f"{preco},1.00"
            for oid, x in zip(oids, c.compras, strict=True)
            for i, (cat, preco) in enumerate(x.itens, start=1)
        ),
    )
    escrever_csv(
        o,
        "order_payments",
        *(
            f"{oid},{i},credit_card,1,{v}"
            for oid, x in zip(oids, c.compras, strict=True)
            for i, v in enumerate(x.pagamentos, start=1)
        ),
    )
    escrever_csv(
        o,
        "order_reviews",
        *(
            f"r_{oid},{oid},{nota[0]},titulo,comentario,2018-08-10 00:00:00,"
            for oid, nota in zip(oids, c.notas, strict=True)
            if nota is not None
        ),
    )
    banco = pasta / "olist.duckdb"
    carregar(o, banco=banco)
    carregar_sinteticos(banco, ler_config(RAIZ / "config" / "sinteticos.yaml"), CHAVE, c.ref)
    con = duckdb.connect(str(banco))
    try:
        con.execute("DELETE FROM sinteticos_optin")
        for u in unicos:
            con.execute(
                "INSERT INTO sinteticos_optin VALUES (?, ?, ?, 'sintetico')",
                [pseudonimo(f"u{u}", CHAVE), c.opt_in[u], c.ref + timedelta(days=365)],
            )
    finally:
        con.close()
    return banco


def _resumo(ex: Execucao) -> dict[str, Any]:
    return {
        "s1": {p: r.como_dict() for p, r in ex.s1.items()},
        "s2": {p: (r.como_dict(), r) for p, r in ex.s2.items()},
        "s3": {p: (r.como_dict(), r.estado) for p, r in ex.s3.items()},
        "s4": {p: r.como_dict() for p, r in ex.s4.items()},
    }


# Feature: olist-ai-agents-marketplace, Property 58: Nota de avaliação não influencia a reativação
@settings(max_examples=100, deadline=None, suppress_health_check=SEM_LENTIDAO)
@given(caso=_cenarios_notas())
def test_property_58_nota_de_avaliacao_nao_influencia_a_reativacao(caso: CenarioNotas) -> None:
    """Feature: olist-ai-agents-marketplace, Property 58: Nota de avaliação não influencia a
    reativação.

    Para qualquer conjunto de dados, alterar os valores de review_score não altera elegibilidade,
    cluster RFM, score de propensão nem Janela_Tipica calculados pelo Modulo_Reativacao.
    (Req 18.13)

    Roda sobre a Carga_CSV de verdade (visões ``v_reativacao_*`` e ``v_politica_contato`` com o
    Estado em memória). Entre as duas execuções, só ``order_reviews.review_score`` muda.
    """
    cen = _cen([], amostra=1, cooc=1, proporcao=0.0, ref=caso.ref)
    with tempfile.TemporaryDirectory() as pasta:
        banco = _carga(Path(pasta), caso)

        def rodar() -> dict[str, Any]:
            with RepositorioDuckDB("reativacao", banco) as fonte:
                return _resumo(
                    _executar(
                        fonte,
                        ref=caso.ref,
                        valores=cen.valores_reativacao(),
                        valores_amigao=cen.valores_amigao(),
                        servico=_servico_gc(SAL_PADRAO)[0],
                    )
                )

        antes = rodar()
        con = duckdb.connect(str(banco))
        try:
            for oid, nota in zip(
                (order_id(n) for n in range(len(caso.compras))), caso.notas, strict=True
            ):
                if nota is not None:
                    con.execute(
                        "UPDATE order_reviews SET review_score = ? WHERE order_id = ?",
                        [nota[1], oid],
                    )
        finally:
            con.close()
        depois = rodar()
    mudadas = sum(1 for nota in caso.notas if nota is not None and nota[0] != nota[1])
    event(f"notas mudadas={min(mudadas, 3)}; segmentados={min(len(antes['s2']), 2)}")
    assert depois == antes


# ======================================================================= defeito achado na 19.6
_SEM_JANELA = (
    # Cliente 0 com reclamação e categoria C, sem Janela_Tipica (ninguém recomprou C).
    [*_JANELA_A, _c(0, 15, C), _c(1, 15, A)],
    # Cliente 0 com reclamação e compra sem categoria (categoria principal nula).
    [*_JANELA_A, _c(0, 15, None), _c(1, 15, A)],
)


@pytest.mark.xfail(
    strict=True,
    raises=s2.ErroSegmentacao,
    reason=(
        "D-19.6-1: o S1 devolve reclamacao_em_aberto antes de categoria_sem_janela (precedência "
        "da Property 24) e s2.segmentavel aceita todo bloqueado por reclamação (S2-P7), mas "
        "s2.segmentar levanta ErroSegmentacao quando a categoria principal é nula ou não tem "
        "Janela_Tipica, o que derruba o lote inteiro do agendador_diario. Correção esperada "
        "(dev-backend e engenheiro-dados): o S1 expor se a categoria tem Janela_Tipica e "
        "reavaliar_na_segunda_janela exigir isso, ou o S2 pular esse cliente sem erro."
    ),
)
@pytest.mark.parametrize("compras", _SEM_JANELA, ids=["categoria_sem_janela", "sem_categoria"])
def test_reclamacao_sem_janela_tipica_nao_derruba_o_lote(compras: list[Compra]) -> None:
    """Req 18.5, 18.6, 18.14: o cliente bloqueado por reclamação cuja categoria não tem
    Janela_Tipica não tem Segunda_Janela para agendar, e os demais clientes do lote seguem."""
    politica = [
        LinhaPolitica(0, True, 365, False, True),
        *(LinhaPolitica(c, True, 365, False, False) for c in (1, 9)),
    ]
    cenario = _cen(compras, politica=politica)
    con = banco_em_memoria(cenario.ref, cenario.compras, cenario.politica, cenario.alcada)
    try:
        fonte = FonteMemoria(con)
        r1 = s1.avaliar(
            fonte,
            data_referencia=cenario.ref,
            parametros=s1.ParametrosElegibilidade(30),
            sinais=(),
        )
        assert {r.cliente_pseudo: r.motivo_exclusao for r in r1}[pseudo(0)] == (
            "reclamacao_em_aberto"
        )
        r2 = s2.segmentar(
            fonte,
            data_referencia=cenario.ref,
            parametros=s2.ParametrosSegmentacao(30),
            clientes=[r for r in r1 if s2.segmentavel(r)],
        )
    finally:
        con.close()
    assert [r.cliente_pseudo for r in r2] == [pseudo(1)]
