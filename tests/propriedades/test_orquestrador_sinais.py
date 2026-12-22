"""Testes de propriedade do núcleo: Properties 1, 28 e 68 (tarefa 9.5).

Requisitos: 1.2 a 1.5, 29.7, 20.1, 20.5, 48.6 e 48.11. Tudo roda em Modo_Simulado, sem rede e
com relógio injetado. O profile do Hypothesis (``ci`` ou ``padrao``) garante ao menos 100
exemplos por propriedade.

Limite conhecido das Properties 28 e 68: o Reativação real é da tarefa 19.1. Aqui o agente dele é
um dublê que aplica o critério 20.5 (registra ``motivo_exclusao`` e bloqueia cupom). O que a
tarefa 9.5 prova é que o sinal chega a ele, sem alteração, antes de ele avaliar o cliente. A
exclusão feita pelo subagente S1 real fica para o teste da 19.1.
"""

from __future__ import annotations

import copy
import hashlib
import random
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

import pytest
from hypothesis import event, example, given
from hypothesis import strategies as st

from olist.nucleo.agendador import Agendador, Fato
from olist.nucleo.analise_humana import FilaAnaliseHumana, RepositorioAnaliseHumanaEmMemoria
from olist.nucleo.barramento import TIPOS_AUTORIZADOS, Barramento
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from olist.nucleo.orquestrador import (
    AgenteNaoRegistrado,
    Envelope,
    Evento,
    EventoDesconhecido,
    Orquestrador,
    ResultadoEncaminhamento,
)
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.geradores.datas import datas_referencia
from tests.geradores.nucleo import (
    AGENTES,
    ORDEM_48_6,
    ROTA_DO_SINAL,
    ROTEAMENTO,
    TIPOS_DE_SINAL,
    TIPOS_FORA_DA_ORDEM,
    DiaDeEventos,
    dias_de_eventos,
    esquema_do_evento,
    esquema_do_sinal,
    eventos_validos,
    sinais_de_tipo_invalido,
    sinais_fora_do_contrato,
    sinais_validos,
    tipos_de_evento_invalidos,
)
from tests.relogio import DATA_REFERENCIA_PADRAO

AGORA = datetime(2018, 8, 29, 12, 0, tzinfo=UTC)
_CONJUNTO_BASE = carregar_conjunto()


# ==============================================================================================
# Montagem do núcleo, só com falsos em memória
# ==============================================================================================


def _configuracao(desabilitados: Iterable[str] = ()) -> ConfiguracaoViva:
    viva = ConfiguracaoViva(ServicoVersoes(RepositorioVersoesEmMemoria(), lambda: AGORA))
    viva.iniciar(copy.deepcopy(_CONJUNTO_BASE), "teste")
    for agente in desabilitados:
        doc = copy.deepcopy(viva.vigente().conjunto().agentes[agente])
        doc["habilitado"] = False
        viva.aplicar(agente, doc, "teste")
    return viva


@dataclass
class _AgenteRegistrador:
    """Guarda cada chamada e devolve um objeto único, para provar que a saída não é alterada."""

    chamadas: list[tuple[Envelope, Mapping[str, Any]]] = field(default_factory=list)
    saidas: list[object] = field(default_factory=list)

    def executar(self, envelope: Envelope, payload: Mapping[str, Any], emitir_sinal: Any) -> object:
        self.chamadas.append((envelope, payload))
        saida = object()
        self.saidas.append(saida)
        return saida


def _corpo_do_evento(evento: Evento) -> dict[str, Any]:
    """O evento no formato dos esquemas de ``contratos/eventos``."""
    return {
        "tipo": evento.tipo,
        "identificador": evento.identificador,
        "seller_id": evento.seller_id,
        "payload": dict(evento.payload),
    }


def _contador() -> Any:
    n = {"valor": 0}

    def proximo() -> str:
        n["valor"] += 1
        return f"c-{n['valor']}"

    return proximo


# ==============================================================================================
# Property 1: roteamento de eventos
# ==============================================================================================


@st.composite
def _eventos_do_roteamento(draw: st.DrawFn) -> list[Evento]:
    """Eventos válidos de qualquer tipo, mais alguns de tipo fora da tabela."""
    desconhecido = st.builds(
        Evento,
        tipo=tipos_de_evento_invalidos(),
        identificador=st.just("x"),
        seller_id=st.just("seller_001"),
    )
    return draw(st.lists(st.one_of(eventos_validos(), desconhecido), min_size=1, max_size=8))


# Feature: olist-ai-agents-marketplace, Property 1: Roteamento de eventos
@given(
    eventos=_eventos_do_roteamento(),
    habilitados=st.sets(st.sampled_from(AGENTES)),
    sem_registro=st.sets(st.sampled_from(AGENTES), max_size=2),
    data=datas_referencia,
)
@example(
    eventos=[
        Evento(
            "pedido_entregue",
            "o1",
            "seller_001",
            {"order_id": "o1", "cliente_pseudo": "cp1_" + "1" * 32},
        )
    ],
    habilitados=set(),
    sem_registro=set(),
    data=DATA_REFERENCIA_PADRAO,
)
def test_property_1_roteamento_de_eventos(
    eventos: list[Evento], habilitados: set[str], sem_registro: set[str], data: date
) -> None:
    viva = _configuracao(desabilitados=set(AGENTES) - habilitados)
    versao = viva.vigente().versao
    log = LogEstruturado(RepositorioLogEmMemoria(), lambda: AGORA)
    agentes = {a: _AgenteRegistrador() for a in AGENTES}
    registrados = {a: agentes[a] for a in AGENTES if a not in sem_registro}
    orquestrador = Orquestrador(
        viva, log, registrados, relogio=lambda: AGORA, gerar_correlacao=_contador()
    )

    esperadas: dict[str, list[tuple[str, Mapping[str, Any]]]] = defaultdict(list)
    numero = 0  # a correlação só é gerada para evento que está na tabela
    for evento in eventos:
        destino = ROTEAMENTO.get(evento.tipo)
        if destino is not None:
            numero += 1
        correlacao = f"c-{numero}"
        if destino is None:
            # Evento fora da tabela: não vai a agente nenhum.
            event("rota=desconhecido")
            with pytest.raises(EventoDesconhecido):
                orquestrador.encaminhar(evento, data)
            continue
        if destino not in habilitados:
            event("rota=agente_desabilitado")
            resultado = orquestrador.encaminhar(evento, data)
            assert resultado.status == "agente_desabilitado"
            assert resultado.codigo == "agente_desabilitado"
            assert resultado.agente == destino
            assert resultado.envelope is None and resultado.saida is None
            assert resultado.versao_config == versao
            entradas = log.reconstituir(correlacao)
            assert [(e.evento, e.resultado) for e in entradas] == [
                ("evento_ignorado", {"motivo": "agente_desabilitado"})
            ]
            continue
        if destino in sem_registro:
            event("rota=sem_registro")
            with pytest.raises(AgenteNaoRegistrado):
                orquestrador.encaminhar(evento, data)
            continue
        event("rota=encaminhado")
        resultado = orquestrador.encaminhar(evento, data)
        esperadas[destino].append((evento.tipo, evento.payload))
        assert resultado.status == "encaminhado" and resultado.agente == destino
        assert resultado.evento == evento.tipo
        # O Orquestrador entrega a saída do agente como veio (Req 1.6).
        assert resultado.saida is agentes[destino].saidas[-1]
        envelope, payload = agentes[destino].chamadas[-1]
        assert envelope == resultado.envelope
        assert (envelope.evento, envelope.agente, envelope.seller_id) == (
            evento.tipo,
            destino,
            evento.seller_id,
        )
        assert envelope.data_referencia == data and envelope.versao_config == versao
        assert envelope.correlacao == correlacao
        assert payload == evento.payload  # nenhum campo lido, nenhum alterado
        assert [e.evento for e in log.reconstituir(correlacao)] == [
            "execucao_iniciada",
            "execucao_concluida",
        ]

    # Cada agente recebeu exatamente os eventos da tabela dele, na ordem de chegada, e os
    # desabilitados ou sem registro não receberam nenhum.
    for agente in AGENTES:
        recebidos = [(e.evento, p) for e, p in agentes[agente].chamadas]
        assert recebidos == esperadas[agente]
        if agente not in habilitados:
            assert agentes[agente].chamadas == []
    # Evento válido de qualquer tipo cumpre o esquema do contrato.
    for evento in eventos:
        if evento.tipo in ROTEAMENTO:
            corpo = _corpo_do_evento(evento)
            assert list(esquema_do_evento(evento.tipo).iter_errors(corpo)) == []


# ==============================================================================================
# Property 28: sinais autorizados
# ==============================================================================================


@dataclass
class _ReativacaoDeReferencia:
    """Dublê da Reativação: aplica o critério 20.5 ao receber ``atendimento_recentemente_aberto``.

    O S1 real (tarefa 19.1) tem o próprio teste. Aqui só importa o que chegou até ele.
    """

    recebidos: list[Mapping[str, Any]] = field(default_factory=list)
    motivo_exclusao: dict[str, str] = field(default_factory=dict)
    cupom_bloqueado: set[str] = field(default_factory=set)

    def receber(self, sinal: Mapping[str, Any]) -> None:
        self.recebidos.append(sinal)
        if sinal["tipo"] == "atendimento_recentemente_aberto":
            pseudo = sinal["payload"]["cliente_pseudo"]
            self.motivo_exclusao[pseudo] = "atendimento_recentemente_aberto"
            self.cupom_bloqueado.add(pseudo)

    def elegivel(self, pseudo: str) -> bool:
        return pseudo not in self.motivo_exclusao

    def cupom_permitido(self, pseudo: str) -> bool:
        return pseudo not in self.cupom_bloqueado


def _barramento() -> tuple[Barramento, ConfiguracaoViva, LogEstruturado, FilaAnaliseHumana]:
    viva = _configuracao()
    log = LogEstruturado(RepositorioLogEmMemoria(), lambda: AGORA)
    fila = FilaAnaliseHumana(RepositorioAnaliseHumanaEmMemoria(), log, lambda: AGORA)
    return Barramento(viva, log, fila), viva, log, fila


# Feature: olist-ai-agents-marketplace, Property 28: Sinais autorizados
@given(
    fluxo=st.lists(
        st.one_of(
            sinais_de_tipo_invalido().map(lambda s: ("tipo_invalido", s)),
            sinais_fora_do_contrato().map(lambda par: ("fora_do_contrato", par[0])),
            sinais_validos().map(lambda s: ("valido", s)),
        ),
        min_size=1,
        max_size=12,
    ),
    outro_agente=st.sampled_from(["amigao", "mercado", "reativacao"]),
)
def test_property_28_sinais_autorizados(
    fluxo: list[tuple[str, dict[str, Any]]], outro_agente: str
) -> None:
    assert set(TIPOS_AUTORIZADOS) == set(TIPOS_DE_SINAL)  # exatamente os quatro do Req 20.1
    barramento, _, log, fila = _barramento()
    entregues: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    reativacao = _ReativacaoDeReferencia()
    for destino in ("detector_atraso", "amigao"):
        barramento.registrar_consumidor(destino, entregues[destino].append)
    barramento.registrar_consumidor("reativacao", reativacao.receber)

    aceitos: list[dict[str, Any]] = []
    rejeitados = 0
    for numero, (rotulo, sinal) in enumerate(fluxo):
        sinal = copy.deepcopy(sinal)
        if isinstance(sinal.get("correlacao"), str):
            sinal["correlacao"] = f"{sinal['correlacao']}-{numero}"  # uma correlação por envio
        original = copy.deepcopy(sinal)
        tipo = sinal.get("tipo")
        em_conformidade = tipo in TIPOS_DE_SINAL and esquema_do_sinal(tipo).is_valid(sinal)
        event(f"envio={rotulo}")
        resultado = barramento.emitir(sinal)
        assert sinal == original  # o Barramento não altera o que recebe

        if tipo not in TIPOS_DE_SINAL:
            # Qualquer tipo fora dos quatro é rejeitado e registrado, sem entrega.
            assert (resultado.status, resultado.motivo) == ("rejeitado", "tipo_nao_autorizado")
            rejeitados += 1
            continue
        assert rotulo != "tipo_invalido"
        assert (rotulo == "valido") is em_conformidade  # o gerador rotula certo
        if not em_conformidade:
            assert (resultado.status, resultado.motivo) == ("rejeitado", "sinal_fora_do_contrato")
            rejeitados += 1
            continue
        aceitos.append(sinal)
        if tipo == "padrao_recorrente":
            # Vai à Fila de Análise Humana e não aciona agente (Req 20.7).
            assert resultado.status == "fila_analise_humana"
        else:
            assert resultado.status == "entregue"

    # Cada sinal aceito chegou ao destino da tabela, sem alteração, e a nenhum outro.
    esperados: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for sinal in aceitos:
        origem, destino = ROTA_DO_SINAL[sinal["tipo"]]
        origens = (
            ("amigao", "reviews_alertas") if sinal["tipo"] == "padrao_recorrente" else (origem,)
        )
        assert sinal["destino"] == destino and sinal["origem"] in origens
        if sinal["tipo"] != "padrao_recorrente":
            esperados[destino].append(sinal)
    assert entregues["detector_atraso"] == esperados["detector_atraso"]
    assert entregues["amigao"] == esperados["amigao"]
    assert reativacao.recebidos == esperados["reativacao"]
    assert {i.sinal["tipo"] for i in fila.listar()} <= {"padrao_recorrente"}
    n_padroes = sum(s["tipo"] == "padrao_recorrente" for s in aceitos)
    assert len({i.id for i in fila.listar()}) <= n_padroes
    assert (n_padroes == 0) == (fila.listar() == [])

    # Tudo o que foi rejeitado foi ao log, e o que foi aceito não.
    entradas_log = log.consultar()
    assert sum(e.evento == "sinal_rejeitado" for e in entradas_log) == rejeitados
    assert sum(e.evento == "sinal_entregue" for e in entradas_log) == sum(
        len(v) for v in esperados.values()
    )

    # Critério 20.5: quem recebeu atendimento_recentemente_aberto está excluído e sem cupom;
    # sinal de outro tipo não exclui ninguém.
    atendimentos = {
        s["payload"]["cliente_pseudo"]
        for s in aceitos
        if s["tipo"] == "atendimento_recentemente_aberto"
    }
    assert set(reativacao.motivo_exclusao) == atendimentos == reativacao.cupom_bloqueado
    for pseudo in atendimentos:
        assert not reativacao.elegivel(pseudo) and not reativacao.cupom_permitido(pseudo)

    # O emissor do agente completa o sinal com o envelope e rejeita origem alheia.
    envelope = Envelope(
        "c-env",
        "avaliacao_registrada",
        "reviews_alertas",
        "s1",
        DATA_REFERENCIA_PADRAO,
        7,
        True,
        AGORA,
    )
    emitir = barramento.emissor_para(envelope)
    parcial: dict[str, Any] = {
        "tipo": "atendimento_recentemente_aberto",
        "origem": outro_agente,
        "destino": "reativacao",
        "payload": {
            "cliente_pseudo": "cp1_" + "0" * 32,
            "motivo": "tom_severo",
            "caso_id": "caso-atraso-a1b2c3d4e5f60718293a4b5c6d7e8f90",
        },
    }
    antes = len(reativacao.recebidos)
    resultado = emitir(parcial)
    if outro_agente == "reviews_alertas":
        assert resultado.status == "entregue"
    else:
        assert (resultado.status, resultado.motivo) == ("rejeitado", "origem_divergente")
        assert len(reativacao.recebidos) == antes


# ==============================================================================================
# Property 68: ordem fixa e determinística dos eventos do Orquestrador
# ==============================================================================================


def _caso_id(ident: str) -> str:
    """caso_id no formato do contrato, derivado do identificador do evento."""
    return "caso-avaliacao-" + hashlib.sha256(ident.encode()).hexdigest()[:32]


class _AgenteReviews:
    """Dublê do Reviews_Alertas: ao processar o evento escalado, emite o sinal de atendimento."""

    def __init__(self, escalonamentos: Mapping[tuple[str, str], str]) -> None:
        self._escalonamentos = escalonamentos

    def executar(self, envelope: Envelope, payload: Mapping[str, Any], emitir_sinal: Any) -> Any:
        chave_id = {"avaliacao_registrada": "review_id", "mensagem_recebida": "mensagem_id"}
        ident = payload.get(chave_id.get(envelope.evento, ""), "")
        pseudo = self._escalonamentos.get((envelope.evento, ident))
        if pseudo is None:
            return ("registrado", envelope.evento, ident)
        resultado = emitir_sinal(
            {
                "tipo": "atendimento_recentemente_aberto",
                "origem": "reviews_alertas",
                "destino": "reativacao",
                "payload": {
                    "cliente_pseudo": pseudo,
                    "motivo": "termo_critico",
                    "caso_id": _caso_id(ident),
                },
            }
        )
        return ("escalou", envelope.evento, ident, pseudo, resultado.status)


class _AgenteReativacao(_ReativacaoDeReferencia):
    """Dublê da Reativação: avalia o cliente ao processar o evento, com o bloqueio já registrado."""

    def __init__(self, candidatos: tuple[str, ...]) -> None:
        super().__init__()
        self._candidatos = candidatos

    def _decisao(self, pseudo: str) -> tuple[str, str]:
        if self.elegivel(pseudo) and self.cupom_permitido(pseudo):
            return (pseudo, "elegivel")
        return (pseudo, "excluido")

    def executar(self, envelope: Envelope, payload: Mapping[str, Any], emitir_sinal: Any) -> Any:
        if envelope.evento == "pedido_entregue":
            return ("pedido", payload["order_id"], *self._decisao(payload["cliente_pseudo"]))
        return ("diario", tuple(self._decisao(c) for c in self._candidatos))


class _AgenteComum:
    def executar(self, envelope: Envelope, payload: Mapping[str, Any], emitir_sinal: Any) -> Any:
        return ("processado", envelope.evento, tuple(sorted(payload)))


def _processar(
    dia: DiaDeEventos, chegada: Iterable[Evento]
) -> tuple[list[ResultadoEncaminhamento], _AgenteReativacao, list[tuple[Any, ...]]]:
    viva = _configuracao()
    log = LogEstruturado(RepositorioLogEmMemoria(), lambda: AGORA)
    fila = FilaAnaliseHumana(RepositorioAnaliseHumanaEmMemoria(), log, lambda: AGORA)
    barramento = Barramento(viva, log, fila)
    reativacao = _AgenteReativacao(dia.candidatos)
    barramento.registrar_consumidor("reativacao", reativacao.receber)
    orquestrador = Orquestrador(
        viva,
        log,
        {
            "reviews_alertas": _AgenteReviews(dia.escalonamentos),
            "reativacao": reativacao,
            "amigao": _AgenteComum(),
            "mercado": _AgenteComum(),
        },
        relogio=lambda: AGORA,
        fabrica_emissor=barramento.emissor_para,
        gerar_correlacao=_contador(),
    )
    resultados = orquestrador.processar_dia(list(chegada), dia.data)
    registro = [
        (e.correlacao, e.evento, e.agente, e.versao_config, dict(e.detalhes), e.resultado)
        for e in log.consultar()
    ]
    return resultados, reativacao, registro


def _ordem_esperada(eventos: Iterable[Evento]) -> list[tuple[str, str]]:
    """Critério 48.6 escrito à parte: seis tipos na ordem fixa, depois os demais, por id."""
    por_tipo: dict[str, list[str]] = defaultdict(list)
    for e in eventos:
        por_tipo[e.tipo].append(e.identificador)
    esperada = [(t, i) for t in ORDEM_48_6 for i in sorted(por_tipo[t])]
    esperada += [(t, i) for t in sorted(TIPOS_FORA_DA_ORDEM) for i in sorted(por_tipo[t])]
    return esperada


def _observavel(
    resultados: list[ResultadoEncaminhamento], reativacao: _AgenteReativacao, registro: list[Any]
) -> tuple[Any, ...]:
    return (
        [
            (r.status, r.evento, r.agente, r.correlacao, r.versao_config, r.saida)
            for r in resultados
        ],
        sorted(reativacao.motivo_exclusao.items()),
        sorted(reativacao.cupom_bloqueado),
        registro,
    )


class _FonteDoDia:
    """Fatos do dia, entregues em ordem embaralhada pelo ``random`` do Hypothesis."""

    def __init__(self, dia: DiaDeEventos, rng: random.Random, carga: str | None) -> None:
        self._dia, self._rng, self._carga = dia, rng, carga

    def _fatos(self, tipo: str) -> list[Fato]:
        fatos = [
            Fato(e.identificador, e.seller_id, dict(e.payload))
            for e in self._dia.eventos
            if e.tipo == tipo
        ]
        self._rng.shuffle(fatos)
        return fatos

    def prazos_vencidos(self, data: date) -> Iterable[Fato]:
        fatos = [
            Fato(o, e.seller_id, {"order_id": o})
            for e in self._dia.eventos
            if e.tipo == "prazo_vencido"
            for o in e.payload["order_ids"]
        ]
        self._rng.shuffle(fatos)
        return fatos

    def avaliacoes_do_dia(self, data: date) -> Iterable[Fato]:
        return self._fatos("avaliacao_registrada")

    def mensagens_do_dia(self, data: date) -> Iterable[Fato]:
        return self._fatos("mensagem_recebida")

    def pedidos_entregues_no_dia(self, data: date) -> Iterable[Fato]:
        return self._fatos("pedido_entregue")

    def carga_concluida(self, data: date) -> str | None:
        return self._carga


# Feature: olist-ai-agents-marketplace, Property 68: Ordem fixa e determinística dos eventos do Orquestrador  # noqa: E501
@given(
    dia=dias_de_eventos(),
    rng=st.randoms(use_true_random=False),
    carga=st.one_of(st.none(), st.text("abc123-", min_size=1, max_size=8)),
)
def test_property_68_ordem_fixa_e_resultado_identico(
    dia: DiaDeEventos, rng: random.Random, carga: str | None
) -> None:
    event(f"escalonamentos={'sim' if dia.escalonamentos else 'nao'}")
    event(f"eventos={min(len(dia.eventos), 10)}")
    for e in dia.eventos:
        assert list(esquema_do_evento(e.tipo).iter_errors(_corpo_do_evento(e))) == []

    # 1. Qualquer permutação de chegada dá o mesmo processamento, na ordem fixa do 48.6.
    outra = list(dia.eventos)
    rng.shuffle(outra)
    por_chave = {(e.tipo, e.identificador): e for e in dia.eventos}
    canonica = [por_chave[chave] for chave in _ordem_esperada(dia.eventos)]
    primeira = _processar(dia, dia.eventos)
    segunda = _processar(dia, outra)
    terceira = _processar(dia, canonica)
    assert _observavel(*primeira) == _observavel(*segunda) == _observavel(*terceira)

    resultados, reativacao, registro = primeira
    ordem_log = [
        (d["tipo_evento"], d["identificador"])
        for _, ev, _, _, d, _ in registro
        if ev == "execucao_iniciada"
    ]
    esperada = _ordem_esperada(dia.eventos)
    assert ordem_log == esperada
    assert [r.evento for r in resultados] == [t for t, _ in esperada]
    assert all(r.status == "encaminhado" for r in resultados)
    assert [r.agente for r in resultados] == [ROTEAMENTO[t] for t, _ in esperada]
    assert [r.correlacao for r in resultados] == [f"c-{n}" for n in range(1, len(resultados) + 1)]

    # 2. O bloqueio do Reviews_Alertas já existe quando a Reativação avalia o mesmo cliente no
    #    mesmo dia (Req 48.11, 20.5), qualquer que seja a ordem de chegada.
    bloqueados = set(dia.escalonamentos.values())
    assert set(reativacao.motivo_exclusao) == bloqueados == reativacao.cupom_bloqueado
    decisoes = {
        r.saida[1]: r.saida[2:]
        for r in resultados
        if r.agente == "reativacao" and r.saida[0] == "pedido"
    }
    for e in dia.eventos:
        if e.tipo == "pedido_entregue":
            pseudo = e.payload["cliente_pseudo"]
            assert decisoes[e.identificador] == (
                pseudo,
                "excluido" if pseudo in bloqueados else "elegivel",
            )
    for r in resultados:
        if r.agente == "reativacao" and r.saida[0] == "diario":
            assert r.saida[1] == tuple(
                (c, "excluido" if c in bloqueados else "elegivel") for c in dia.candidatos
            )
    sinais_emitidos = [r.saida for r in resultados if r.saida[0] == "escalou"]
    assert all(s[4] == "entregue" for s in sinais_emitidos)
    assert len(sinais_emitidos) == len(dia.escalonamentos)

    # 3. O Agendador, com os fatos do dia em outra ordem, gera os mesmos eventos na mesma ordem.
    gerados = [
        Agendador(_FonteDoDia(dia, random.Random(semente), carga)).eventos_do_dia(dia.data)
        for semente in (rng.random(), rng.random())
    ]
    assert gerados[0] == gerados[1]
    # Os eventos por fato do Agendador são os do dia, e só eles (os demais vêm da data).
    for tipo in ("prazo_vencido", "avaliacao_registrada", "mensagem_recebida", "pedido_entregue"):
        assert {(e.tipo, e.identificador) for e in gerados[0] if e.tipo == tipo} == {
            (e.tipo, e.identificador) for e in dia.eventos if e.tipo == tipo
        }
    assert [(e.tipo, e.identificador) for e in gerados[0]] == _ordem_esperada(gerados[0])
    tipos_gerados = [e.tipo for e in gerados[0]]
    assert tipos_gerados.count("agendador_diario") == 1
    assert tipos_gerados.count("relatorio_semanal") == (1 if dia.data.isoweekday() == 4 else 0)
    assert tipos_gerados.count("base_atualizada") == (0 if carga is None else 1)
