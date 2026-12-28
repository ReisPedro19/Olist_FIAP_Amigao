"""Geradores e oráculos da Property 54 (tarefa 21.6): métricas por agente e uso de LLM.

- ``cenarios_metricas``: Cards (``LinhaCard``) dos quatro agentes, feedbacks (inclusive de Card que
  não existe), ações registradas com reversões do mesmo usuário e de outro (resolvidas pela
  ``linhas_de_acao`` real), casos do Reviews_Alertas com e sem pedido e com primeira resposta antes
  e depois da Data_Referencia, notas, atribuições do Grupo_Controle em dois períodos de medição,
  pedidos, mensagens e opt-outs. Datas de maio a novembro de 2018, com a Data_Referencia sorteada
  entre elas: sempre há entrada depois da Data_Referencia para o corte recusar. ``amostra_minima``
  vai de 1 a 4, então grupos pequenos saem ``amostra_baixa``.
- ``cenarios_llm``: eventos ``llm_chamada`` do Log_Estruturado (mais eventos de outro tipo, sem
  agente e sem ``data_referencia``) e Perfis_LLM com preço, sem preço e ausentes.

``oraculo_metricas`` e ``oraculo_llm`` refazem, em Python puro e com ``Fraction``, as regras do
design ("Métricas, PDCA e Grupo_Controle") e dos critérios 22.3, 22.7, 25.3 a 25.5 e 34.7, sem
importar o SQL da produção. ``so_ate_a_referencia`` tira tudo o que acontece depois da
Data_Referencia, para a parte metamórfica do teste. Nenhum gerador lê a data atual nem abre rede.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from typing import Any, Final

import duckdb
from hypothesis import strategies as st

from olist.dados.estado import preparar_estado
from olist.dados.metricas_agente import LinhaCard, LinhaFeedback
from olist.observabilidade.log_estruturado import EntradaLog

CHAVE_ID: Final = "0123456789ab"
SEGREDO_ID: Final = "abcdef012345"
AGENTES: Final = ("amigao", "reviews_alertas", "mercado", "reativacao")
PRIMEIRO_DIA: Final = date(2018, 5, 15)
ULTIMO_DIA: Final = date(2018, 11, 30)
#: Tipos de ação: os quatro positivos do design e outros que não contam como adoção.
TIPOS_ACAO: Final = (
    "aplicar_preco_sugerido",
    "aprovar",
    "seguir",
    "registrar_interesse",
    "rejeitar",
    "editar",
    "ignorar",
)
POSITIVAS: Final = frozenset({"aplicar_preco_sugerido", "aprovar", "seguir", "registrar_interesse"})
JANELA_DIAS: Final = 90


def pseudo(i: int) -> str:
    return f"cp1_{i:032x}"


def _order(i: int) -> str:
    return f"{i:032x}"


def _mes(d: date) -> date:
    return d.replace(day=1)


dias = st.dates(min_value=PRIMEIRO_DIA, max_value=ULTIMO_DIA)
instantes = st.builds(
    lambda d, h, m: datetime.combine(d, datetime.min.time()) + timedelta(hours=h, minutes=m),
    dias,
    st.integers(0, 23),
    st.sampled_from([0, 0, 30, 59]),
)


@dataclass(frozen=True)
class AcaoReg:
    """Forma de ``AcaoRegistrada`` que ``linhas_de_acao`` lê."""

    usuario_id: str
    id_acao: str
    card_id: str
    tipo: str
    id_acao_revertida: str | None


@dataclass(frozen=True)
class CasoM:
    id_: str
    order: int | None
    estado: str
    severidade: str
    tipo: str
    aberto: datetime
    resposta: datetime | None


@dataclass(frozen=True)
class Atribuicao:
    pseudo: int
    grupo: str
    proporcao: str
    d0: date


@dataclass(frozen=True)
class Mensagem:
    card_id: str
    pseudo: int
    estado: str
    aprovada_em: date | None
    data_referencia: date


@dataclass(frozen=True)
class CenarioMetricas:
    ref: date
    minimo: int
    cards: tuple[LinhaCard, ...]
    feedbacks: tuple[LinhaFeedback, ...]
    acoes: tuple[AcaoReg, ...]
    casos: tuple[CasoM, ...]
    notas: tuple[tuple[int, int, datetime], ...]  # (order, nota, criada)
    grupos: tuple[Atribuicao, ...]
    pedidos: tuple[tuple[int, datetime], ...]  # (pseudo, comprado)
    mensagens: tuple[Mensagem, ...]
    opt_outs: tuple[tuple[int, datetime], ...]  # (pseudo, ts)


@st.composite
def cenarios_metricas(draw: st.DrawFn) -> CenarioMetricas:
    ref = draw(st.dates(min_value=date(2018, 7, 1), max_value=date(2018, 11, 15)))
    cards = []
    for i in range(draw(st.integers(0, 10))):
        agente = draw(st.sampled_from(AGENTES))
        cards.append(
            LinhaCard(
                f"card-{i}",
                agente,
                draw(dias),
                draw(st.sampled_from(["baixa", "media", "alta"])),
                draw(st.booleans()),
                draw(st.sampled_from([0, 1, 2, 3, 4, 30, 100])),
                agente == "amigao" and draw(st.booleans()),
                agente == "reativacao" and draw(st.booleans()),
            )
        )
    ids = [c.card_id for c in cards] + ["card-fantasma"]
    feedbacks = draw(
        st.lists(
            st.builds(
                LinhaFeedback,
                st.sampled_from(ids),
                st.sampled_from(["util", "nao_util", "interesse", "edicao", "rejeicao"]),
            ),
            max_size=10,
        )
    )
    acoes: list[AcaoReg] = []
    for i in range(draw(st.integers(0, 10))):
        acoes.append(
            AcaoReg(
                draw(st.sampled_from(["u1", "u2"])),
                f"a{i}",
                draw(st.sampled_from(ids)),
                draw(st.sampled_from(TIPOS_ACAO)),
                None,
            )
        )
    for j, alvo in enumerate(draw(st.lists(st.sampled_from(acoes), max_size=4)) if acoes else []):
        usuario = alvo.usuario_id if draw(st.booleans()) else "u3"  # u3 não desfaz a de u1 ou u2
        acoes.append(AcaoReg(usuario, f"r{j}", alvo.card_id, "reversao", alvo.id_acao))
    casos = []
    for i in range(draw(st.integers(0, 8))):
        aberto = draw(instantes)
        resposta = (
            None
            if draw(st.booleans())
            else aberto + timedelta(hours=draw(st.sampled_from([0, 1, 5, 30, 24 * 40, 24 * 80])))
        )
        estado = draw(st.sampled_from(["aberto", "em_tratamento", "escalado", "resolvido"]))
        casos.append(
            CasoM(
                f"k{i}",
                draw(st.none() | st.integers(0, 5)),
                estado,
                draw(st.sampled_from(["baixa", "media", "alta"])),
                draw(st.sampled_from(["atraso", "iminente", "avaliacao", "mensagem"])),
                aberto,
                resposta,
            )
        )
    notas = draw(st.lists(st.tuples(st.integers(0, 5), st.integers(1, 5), instantes), max_size=8))
    grupos = []
    for proporcao in ("0.1", "0.2"):
        for p in draw(st.lists(st.integers(0, 9), max_size=8, unique=True)):
            grupos.append(
                Atribuicao(
                    p, draw(st.sampled_from(["tratamento", "controle"])), proporcao, draw(dias)
                )
            )
    pedidos = draw(st.lists(st.tuples(st.integers(0, 9), instantes), max_size=10))
    mensagens = []
    for i in range(draw(st.integers(0, 6))):
        estado = draw(st.sampled_from(["sugerida", "aprovada", "rejeitada", "contato_confirmado"]))
        aprovada = (
            draw(dias) if estado in ("aprovada", "contato_confirmado") else draw(st.none() | dias)
        )
        mensagens.append(Mensagem(f"m{i}", draw(st.integers(0, 9)), estado, aprovada, draw(dias)))
    opt_outs = draw(
        st.lists(
            st.tuples(st.integers(0, 9), instantes), max_size=5, unique_by=lambda t: (t[0], t[1])
        )
    )
    return CenarioMetricas(
        ref,
        draw(st.integers(1, 4)),
        tuple(cards),
        tuple(feedbacks),
        tuple(acoes),
        tuple(casos),
        tuple(notas),
        tuple(grupos),
        tuple(pedidos),
        tuple(mensagens),
        tuple(opt_outs),
    )


@contextmanager
def conexao_metricas(m: CenarioMetricas | None) -> Iterator[duckdb.DuckDBPyConnection]:
    """Visões_Agente lidas pela macro (como tabelas) e o Estado em memória, migrado e preenchido."""
    con = duckdb.connect(":memory:")
    try:
        con.execute(
            "CREATE TABLE v_reviews_avaliacao (review_id VARCHAR, order_id VARCHAR, "
            "review_score INTEGER, review_creation_date TIMESTAMP)"
        )
        con.execute(
            "CREATE TABLE v_reativacao_pedido (order_id VARCHAR, cliente_pseudo VARCHAR, "
            "order_status VARCHAR, order_purchase_timestamp TIMESTAMP)"
        )
        preparar_estado(con, None, "demo")
        if m is not None:
            _preencher(con, m)
        yield con
    finally:
        con.close()


def _preencher(con: duckdb.DuckDBPyConnection, m: CenarioMetricas) -> None:
    for k in m.casos:
        con.execute(
            "INSERT INTO estado.caso_review VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'reativo', ?, NULL, "
            "NULL)",
            [
                k.id_,
                None if k.order is None else _order(k.order),
                pseudo(900),
                CHAVE_ID,
                k.estado,
                k.severidade,
                k.estado,
                k.aberto,
                k.resposta,
                k.tipo,
            ],
        )
    for i, (order, nota, criada) in enumerate(m.notas):
        con.execute(
            "INSERT INTO v_reviews_avaliacao VALUES (?, ?, ?, ?)",
            [f"r{i}", _order(order), nota, criada],
        )
    for g in m.grupos:
        con.execute(
            "INSERT INTO estado.grupo_reativacao "
            "VALUES (?, ?, ?, 'gc1', CAST(? AS DECIMAL(5, 4)), ?, ?)",
            [pseudo(g.pseudo), CHAVE_ID, g.grupo, g.proporcao, SEGREDO_ID, g.d0],
        )
    for i, (p, quando) in enumerate(m.pedidos):
        con.execute(
            "INSERT INTO v_reativacao_pedido VALUES (?, ?, 'delivered', ?)",
            [f"o{i}", pseudo(p), quando],
        )
    for msg in m.mensagens:
        con.execute(
            "INSERT INTO estado.reativacao_mensagem VALUES (?, ?, 's1', ?, ?, ?, NULL, ?, ?)",
            [
                msg.card_id,
                f"id-{msg.card_id}",
                pseudo(msg.pseudo),
                CHAVE_ID,
                msg.estado,
                msg.aprovada_em,
                msg.data_referencia,
            ],
        )
    for p, ts in m.opt_outs:
        con.execute(
            "INSERT INTO estado.opt_out VALUES (?, ?, ?, 'cliente', 'seller_1')",
            [pseudo(p), CHAVE_ID, ts],
        )


def so_ate_a_referencia(m: CenarioMetricas) -> CenarioMetricas:
    """O mesmo cenário sem nada que acontece depois da Data_Referencia."""
    ref = m.ref
    return replace(
        m,
        cards=tuple(c for c in m.cards if c.data_referencia <= ref),
        casos=tuple(
            replace(k, resposta=k.resposta if k.resposta and k.resposta.date() <= ref else None)
            for k in m.casos
            if k.aberto.date() <= ref
        ),
        notas=tuple(n for n in m.notas if n[2].date() <= ref),
        grupos=tuple(g for g in m.grupos if g.d0 <= ref),
        pedidos=tuple(p for p in m.pedidos if p[1].date() <= ref),
        mensagens=tuple(x for x in m.mensagens if x.aprovada_em is None or x.aprovada_em <= ref),
        opt_outs=tuple(o for o in m.opt_outs if o[1].date() <= ref),
    )


@dataclass(frozen=True)
class Esperada:
    unidade: str
    numerador: int | None
    denominador: int | None
    valor: float | None
    motivo: str | None


Chave = tuple[str, date, str | None, str | None, str]


def _taxa(num: int, den: int) -> Esperada:
    if den == 0:
        return Esperada("taxa", num, den, None, "sem_base")
    return Esperada("taxa", num, den, float(Fraction(num, den)), None)


def _periodo(proporcao: str) -> str:
    return f"gc1|{Decimal(proporcao).quantize(Decimal('0.0001'))}|{SEGREDO_ID}"


def oraculo_metricas(m: CenarioMetricas) -> dict[Chave, Esperada]:
    ref = m.ref
    saida: dict[Chave, Esperada] = {}

    # Cards (22.3, 25.3, 25.5)
    desfeitas = {(a.usuario_id, a.id_acao_revertida) for a in m.acoes if a.id_acao_revertida}
    validas = [
        a
        for a in m.acoes
        if a.id_acao_revertida is None and (a.usuario_id, a.id_acao) not in desfeitas
    ]
    por_celula: dict[tuple[str, date], list[LinhaCard]] = {}
    for c in m.cards:
        if c.data_referencia <= ref:
            por_celula.setdefault((c.agente, _mes(c.data_referencia)), []).append(c)
    for (agente, mes), cs in por_celula.items():

        def acao(card: LinhaCard, tipos: frozenset[str]) -> bool:
            return any(a.card_id == card.card_id and a.tipo in tipos for a in validas)

        com_feedback = [c for c in cs if any(f.card_id == c.card_id for f in m.feedbacks)]
        uteis = [
            c for c in cs if any(f.card_id == c.card_id and f.tipo == "util" for f in m.feedbacks)
        ]
        medidas = {
            "confianca_alta": (sum(c.confianca == "alta" for c in cs), len(cs)),
            "confianca_media": (sum(c.confianca == "media" for c in cs), len(cs)),
            "confianca_baixa": (sum(c.confianca == "baixa" for c in cs), len(cs)),
            "dados_insuficientes": (sum(c.dados_insuficientes for c in cs), len(cs)),
            "precisao": (len(uteis), len(com_feedback)),
            "adocao": (sum(acao(c, POSITIVAS) for c in cs), len(cs)),
        }
        if agente == "amigao":
            com_preco = [c for c in cs if c.preco_alvo_presente]
            medidas["amostra_suficiente"] = (sum(c.n >= m.minimo for c in cs), len(cs))
            medidas["aceitacao_preco"] = (
                sum(acao(c, frozenset({"aplicar_preco_sugerido"})) for c in com_preco),
                len(com_preco),
            )
        if agente == "reativacao":
            com_cupom = [c for c in cs if c.oferta_cupom]
            medidas["adesao_cupom"] = (
                sum(acao(c, frozenset({"aprovar"})) for c in com_cupom),
                len(com_cupom),
            )
        for metrica, (num, den) in medidas.items():
            saida[agente, mes, None, None, metrica] = _taxa(num, den)

    # Reviews_Alertas (22.3, 25.4)
    casos = [k for k in m.casos if k.aberto.date() <= ref]

    def resposta(k: CasoM) -> datetime | None:
        return k.resposta if k.resposta is not None and k.resposta.date() <= ref else None

    notas: dict[int, list[tuple[int, datetime]]] = {}
    for order, nota, criada in m.notas:
        if criada.date() <= ref:
            notas.setdefault(order, []).append((nota, criada))
    media = {o: Fraction(sum(n for n, _ in v), len(v)) for o, v in notas.items()}
    primeira = {o: min(t for _, t in v) for o, v in notas.items()}
    por_mes: dict[date, list[CasoM]] = {}
    for k in casos:
        por_mes.setdefault(_mes(k.aberto.date()), []).append(k)
    for mes, ks in por_mes.items():
        baixas = [k for k in ks if k.order is not None and k.order in media and media[k.order] <= 2]
        criticos = [k for k in ks if k.severidade == "alta"]
        respondidos = [k for k in ks if resposta(k) is not None]
        for metrica, (num, den) in {
            "escalonamento": (sum(k.estado == "escalado" for k in ks), len(ks)),
            "criticos_encaminhados": (sum(k.estado == "escalado" for k in criticos), len(criticos)),
            "avaliacoes_baixas_tratadas": (
                sum(resposta(k) is not None for k in baixas),
                len(baixas),
            ),
        }.items():
            saida["reviews_alertas", mes, None, None, metrica] = _taxa(num, den)
        horas = [
            Fraction(int((r - k.aberto).total_seconds()), 3600)
            for k in respondidos
            if (r := resposta(k)) is not None
        ]
        saida["reviews_alertas", mes, None, None, "tempo_primeira_resposta"] = Esperada(
            "horas",
            None,
            len(respondidos),
            float(sum(horas, Fraction(0)) / len(horas)) if horas else None,
            None if horas else "sem_base",
        )
    detectado: dict[int, datetime] = {}
    for k in casos:
        if k.tipo in ("atraso", "iminente") and k.order is not None:
            detectado[k.order] = min(detectado.get(k.order, k.aberto), k.aberto)
    atraso_mes: dict[date, list[int]] = {}
    for order, quando in detectado.items():
        atraso_mes.setdefault(_mes(quando.date()), []).append(order)
    for mes, orders in atraso_mes.items():
        antes = sum(1 for o in orders if o not in primeira or detectado[o] < primeira[o])
        saida["reviews_alertas", mes, None, None, "atrasados_antes_da_nota"] = _taxa(
            antes, len(orders)
        )

    # Reativação (22.6, 22.7, 25.5)
    celulas: dict[tuple[str, date], dict[str, list[dict[str, bool]]]] = {}
    for g in m.grupos:
        if g.d0 > ref:
            continue
        limite = g.d0 + timedelta(days=JANELA_DIAS)
        fim = min(limite, ref)
        desfecho = {
            "entrega": any(
                x.pseudo == g.pseudo
                and x.estado == "contato_confirmado"
                and x.aprovada_em is not None
                and g.d0 <= x.aprovada_em <= fim
                for x in m.mensagens
            ),
            "compra": any(p == g.pseudo and g.d0 < q.date() <= fim for p, q in m.pedidos),
            "opt_out": any(p == g.pseudo and g.d0 <= t.date() <= fim for p, t in m.opt_outs),
            "janela_aberta": limite > ref,
        }
        celula = celulas.setdefault(
            (_periodo(g.proporcao), _mes(g.d0)), {"tratamento": [], "controle": []}
        )
        celula[g.grupo].append(desfecho)
    for (periodo, mes), grupos in celulas.items():
        taxas: dict[str, Fraction | None] = {}
        for grupo, ds in grupos.items():
            clientes = len(ds)
            saida["reativacao", mes, periodo, grupo, "clientes"] = Esperada(
                "contagem", clientes, None, float(clientes), None
            )
            saida["reativacao", mes, periodo, grupo, "clique"] = Esperada(
                "taxa", None, clientes, None, "sem_fonte"
            )
            motivo = (
                "sem_base" if clientes == 0 else "amostra_baixa" if clientes < m.minimo else None
            )
            for metrica in ("entrega", "compra", "opt_out", "janela_aberta"):
                num = sum(d[metrica] for d in ds)
                if motivo is None:
                    saida["reativacao", mes, periodo, grupo, metrica] = _taxa(num, clientes)
                else:
                    saida["reativacao", mes, periodo, grupo, metrica] = Esperada(
                        "taxa", None, clientes, None, motivo
                    )
            taxas[grupo] = Fraction(sum(d["compra"] for d in ds), clientes) if clientes else None
        n_t, n_c = len(grupos["tratamento"]), len(grupos["controle"])
        if n_t == 0 or n_c == 0:
            ganho = Esperada("diferenca", None, None, None, "sem_base")
        elif min(n_t, n_c) < m.minimo:
            ganho = Esperada("diferenca", None, None, None, "amostra_baixa")
        else:
            t, c = taxas["tratamento"], taxas["controle"]
            assert t is not None and c is not None
            ganho = Esperada("diferenca", None, None, float(t - c), None)
        saida["reativacao", mes, periodo, None, "ganho_incremental"] = ganho
    return saida


# --------------------------------------------------------------------------- v_metricas_llm

PERFIS: Final = ("externo", "local", "simulado", "sem_config")
INSTANTE_LOG: Final = datetime(2018, 8, 25, tzinfo=UTC)


@dataclass(frozen=True)
class CenarioLLM:
    ref: date
    eventos: tuple[EntradaLog, ...]
    perfis: tuple[dict[str, Any], ...]


@st.composite
def cenarios_llm(draw: st.DrawFn) -> CenarioLLM:
    ref = draw(st.dates(min_value=date(2018, 7, 1), max_value=date(2018, 11, 15)))
    eventos = []
    for i in range(draw(st.integers(0, 12))):
        tipo = draw(
            st.sampled_from(["chamada", "chamada", "chamada", "outro", "sem_agente", "sem_dia"])
        )
        detalhes: dict[str, Any] = {
            "perfil": draw(st.sampled_from(PERFIS)),
            "tokens_entrada": draw(st.integers(0, 5_000)),
            "tokens_saida": draw(st.integers(0, 2_000)),
            "latencia_ms": float(draw(st.integers(0, 4_000)))
            + draw(st.sampled_from([0, 0.25, 0.5])),
            "fallback": draw(st.booleans()),
        }
        if tipo != "sem_dia":
            detalhes["data_referencia"] = draw(dias).isoformat()
        eventos.append(
            EntradaLog(
                id=i,
                ts=INSTANTE_LOG,
                correlacao=f"c{i}",
                evento="llm_chamada" if tipo != "outro" else "llm_falha",
                agente=None if tipo == "sem_agente" else draw(st.sampled_from(AGENTES)),
                detalhes=detalhes,
            )
        )
    perfis = (
        {"id": "externo", "preco_mil_tokens": draw(st.sampled_from([0.002, 0.01, 1.5]))},
        {"id": "local", "preco_mil_tokens": None},
        {"id": "simulado"},
    )
    return CenarioLLM(ref, tuple(eventos), perfis)


def so_ate_a_referencia_llm(c: CenarioLLM) -> CenarioLLM:
    return replace(
        c,
        eventos=tuple(
            e
            for e in c.eventos
            if "data_referencia" not in e.detalhes
            or date.fromisoformat(e.detalhes["data_referencia"]) <= c.ref
        ),
    )


@dataclass(frozen=True)
class EsperadaLLM:
    chamadas: int
    tokens_entrada: int
    tokens_saida: int
    chamadas_fallback: int
    taxa_fallback: Fraction
    custo: Fraction
    latencia_media: Fraction


def oraculo_llm(c: CenarioLLM) -> dict[tuple[str, date, str], EsperadaLLM]:
    precos = {
        p["id"]: Fraction(str(p["preco_mil_tokens"]))
        for p in c.perfis
        if p.get("preco_mil_tokens") is not None
    }
    grupos: dict[tuple[str, date, str], list[dict[str, Any]]] = {}
    for e in c.eventos:
        d = e.detalhes
        if e.evento != "llm_chamada" or not e.agente or "data_referencia" not in d:
            continue
        dia = date.fromisoformat(d["data_referencia"])
        if dia > c.ref:
            continue
        grupos.setdefault((e.agente, _mes(dia), d["perfil"]), []).append(d)
    saida = {}
    for (agente, mes, perfil), ds in grupos.items():
        entrada = sum(d["tokens_entrada"] for d in ds)
        saida_t = sum(d["tokens_saida"] for d in ds)
        fallback = sum(d["fallback"] for d in ds)
        saida[agente, mes, perfil] = EsperadaLLM(
            len(ds),
            entrada,
            saida_t,
            fallback,
            Fraction(fallback, len(ds)),
            Fraction(entrada + saida_t, 1000) * precos.get(perfil, Fraction(0)),
            Fraction(sum(Fraction(d["latencia_ms"]) for d in ds), len(ds)),
        )
    return saida
