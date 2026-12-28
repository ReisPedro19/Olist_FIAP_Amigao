"""Propriedade do bloqueio de contato pelo ciclo do caso do Reviews (issue #405; Req 18.5, 18.7,
20.14, 21.1; Property 50 e Property 24).

Cada exemplo monta um Estado novo (DuckDB em memória, migrações 001 a 009), abre um caso pelo
``AbridorDeCasos``, aplica uma sequência de ações com a máquina de estados do Card
(``nucleo.estados_card.proximo_estado``) e o sincronizador do Reviews, e lê ``v_politica_contato``
como a Reativação lê. O modelo de referência é a decisão provisória de
``docs/decisoes/ciclo-do-caso-review.md``: ``aberto``, ``em_tratamento`` e ``escalado`` bloqueiam
até ``última mudança + validade`` (inclusive), ``resolvido`` não bloqueia, e sem data o bloqueio não
vence. Sem rede, sem credenciais, relógio injetado e Data_Referencia como argumento.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import partial
from typing import Any, cast

import duckdb
from hypothesis import given, settings
from hypothesis import strategies as st

from olist.agentes.reativacao import acoes as acoes_reativacao
from olist.agentes.reativacao import s1_elegibilidade as s1
from olist.agentes.reviews.acoes import criar_sincronizador_do_caso
from olist.agentes.reviews.casos import AbridorDeCasos, ArmazemCasos
from olist.agentes.reviews.s1_detector_atraso import PedidoMarcado
from olist.dados.estado import (
    ALIAS_ESTADO,
    ArmazemCasoReview,
    criar_politica_contato,
    preparar_estado,
)
from olist.dados.repositorio import RepositorioDuckDB
from olist.nucleo.estados_card import TIPO_REVIEW, proximo_estado
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria

PSEUDO = "cp1_" + "9f2c4b7a1d3e5f60a8b9c0d1e2f30415"
ORDER = "0" * 31 + "1"
SELLER = "a" * 32
CHAVE_ID = "0123456789ab"
INSTANTE = datetime(2018, 8, 20, 9, 0, tzinfo=UTC)
ABERTURA = date(2018, 8, 20)
VALIDADE_OPT_IN = date(2019, 12, 31)
BLOQUEIAM = frozenset({"aberto", "em_tratamento", "escalado"})
#: Ações do seller sobre o ``review_caso`` (mais o feedback, que não muda o estado).
ACOES = (
    "editar",
    "rejeitar",
    "gerar_rascunho",
    "aprovar",
    "escalar",
    "registrar_pedido_opt_out",
    "feedback_util",
)


@dataclass(frozen=True)
class Historia:
    escalado_na_abertura: bool
    abertura_sem_data: bool
    passos: tuple[tuple[str, int], ...]
    dias_ate_avaliar: int
    validade: int


historias = st.builds(
    Historia,
    escalado_na_abertura=st.booleans(),
    abertura_sem_data=st.booleans(),
    passos=st.lists(
        st.tuples(st.sampled_from(ACOES), st.integers(min_value=0, max_value=20)), max_size=6
    ).map(tuple),
    dias_ate_avaliar=st.integers(min_value=0, max_value=60),
    validade=st.integers(min_value=1, max_value=60),
)


class _Contexto:
    def __init__(self, card: Mapping[str, Any], acao: str) -> None:
        self.card = card
        self.acao = acao
        self.seller_id = SELLER
        self.correlacao = "c-405"


def _estado() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:")
    preparar_estado(con, None, "demo")
    con.execute(
        "CREATE TABLE carga_meta (carga_id VARCHAR, data_referencia DATE, chave_id VARCHAR)"
    )
    con.execute("INSERT INTO carga_meta VALUES ('carga-1', ?, ?)", [ABERTURA, CHAVE_ID])
    con.execute(
        "CREATE TABLE sinteticos_optin (cliente_pseudo VARCHAR, opt_in BOOLEAN, validade DATE, "
        "origem VARCHAR)"
    )
    con.execute(
        "INSERT INTO sinteticos_optin VALUES (?, true, ?, 'sintetico')", [PSEUDO, VALIDADE_OPT_IN]
    )
    return con


def _marcado() -> PedidoMarcado:
    return PedidoMarcado(
        order_id=ORDER,
        estado="atrasado",
        dias_diff=5,
        severidade_provisoria="media",
        prazo_previsto_dias=10.0,
        p95_prazo_rota_dias=None,
        n_rota=50,
        aviso=None,
        data_referencia=ABERTURA,
    )


# Feature: olist-ai-agents-marketplace, Property 50: Contato bloqueado sem Opt_In ou com opt-out
# (para qualquer sequência de eventos do caso, o contato só é liberado sem reclamação vigente; a
# reclamação vence 30 dias, Parametro_Calibravel, depois da última mudança de estado, Req 20.14)
@settings(max_examples=100, deadline=None)
@given(historia=historias)
def test_property_50_bloqueio_do_caso_segue_o_ciclo_e_vence_pela_data_referencia(
    historia: Historia,
) -> None:
    con = _estado()
    try:
        log = LogEstruturado(RepositorioLogEmMemoria(), relogio=lambda: INSTANTE)
        abridor = AbridorDeCasos(
            armazem=cast(ArmazemCasos, ArmazemCasoReview(con)),
            relogio=lambda: INSTANTE,
            chave_id=lambda: CHAVE_ID,
            construtor_card=lambda caso: {"tipo": TIPO_REVIEW},
            publicar=lambda evento: None,
            log=log,
        )
        caso = abridor.abrir_proativo(
            _marcado(),
            cliente_pseudo=PSEUDO,
            seller_id=SELLER,
            correlacao="c",
            data_referencia=None if historia.abertura_sem_data else ABERTURA,
            escalado=historia.escalado_na_abertura,
        ).caso
        estado = caso.status
        ultima_mudanca = None if historia.abertura_sem_data else ABERTURA
        dia = ABERTURA

        def hoje() -> date:
            return dia

        sincronizar = criar_sincronizador_do_caso(
            casos=abridor,
            destino_do_caso=partial(proximo_estado, TIPO_REVIEW),
            data_referencia=hoje,
        )
        for acao, intervalo in historia.passos:
            dia += timedelta(days=intervalo)
            destino = proximo_estado(TIPO_REVIEW, estado, acao)
            if destino is None:
                continue  # o Serviço de Ações responde 422 e nenhum efeito roda
            card = {"tipo": TIPO_REVIEW, "estado": estado, "corpo": {"caso_id": caso.caso_id}}
            sincronizar(_Contexto(card, acao))
            if destino != estado:
                ultima_mudanca = dia
            estado = destino
        referencia = dia + timedelta(days=historia.dias_ate_avaliar)

        # caso_review acompanha o Card.
        gravado = con.execute(
            f"SELECT estado, status, estado_desde FROM {ALIAS_ESTADO}.caso_review WHERE id = ?",
            [caso.caso_id],
        ).fetchone()
        assert gravado == (estado, estado, ultima_mudanca)

        # A visão marca a reclamação pelo estado e expõe a data da última mudança.
        criar_politica_contato(con, "demo")
        (linha,) = RepositorioDuckDB("reativacao", con).ler(
            "v_politica_contato", filtros={"cliente_pseudo": PSEUDO}
        )
        bloqueia_pelo_estado = estado in BLOQUEIAM
        assert linha["reclamacao_em_aberto"] is bloqueia_pelo_estado
        assert linha["reclamacao_desde"] == (ultima_mudanca if bloqueia_pelo_estado else None)

        # Modelo: bloqueia pelo estado e dentro da validade (sem data, sem prazo).
        esperado = bloqueia_pelo_estado and (
            ultima_mudanca is None
            or referencia <= ultima_mudanca + timedelta(days=historia.validade)
        )
        bloqueio = acoes_reativacao.bloqueio_de_contato([linha], referencia, historia.validade)
        assert bloqueio == ("reclamacao_em_aberto" if esperado else None)

        # S1 (Property 24): a reclamação vigente vem antes do sinal; vencida, o sinal aparece.
        fatos = s1.FatosCliente(
            cliente_pseudo=PSEUDO,
            n_pedidos=1,
            categoria_principal="beleza_saude",
            categoria_tem_janela=True,
            tem_politica=True,
            opt_in=bool(linha["opt_in"]),
            opt_in_validade=linha["opt_in_validade"],
            opt_out=bool(linha["opt_out"]),
            reclamacao_em_aberto=bool(linha["reclamacao_em_aberto"]),
            reclamacao_desde=linha["reclamacao_desde"],
        )
        resultado = s1.decidir(
            fatos,
            data_referencia=referencia,
            atendimento_ativo=True,
            validade_reclamacao_dias=historia.validade,
        )
        assert resultado.motivo_exclusao == (
            "reclamacao_em_aberto" if esperado else "atendimento_recentemente_aberto"
        )
    finally:
        con.close()
