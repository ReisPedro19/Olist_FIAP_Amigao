"""Abertura de caso do Reviews (tarefa 15.4; Req 10.8, 15.1, 15.2, 15.5, 15.7).

Modo_Simulado: Estado DuckDB em memória, relógio injetado, publicador e Card de teste.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime, timedelta
from typing import Any, cast

import duckdb
import pytest

from olist.agentes.reviews.casos import (
    CHAVES_ISENTAS_DO_LOG,
    EVENTO_CASO_NAO_ABERTO,
    EVENTO_CASO_NOVO_NAO_PUBLICADO,
    AbridorDeCasos,
    ArmazemCasos,
    CasoAberto,
    ErroAberturaCaso,
    EventoCasoNovo,
    deve_abrir_por_avaliacao,
    id_do_caso,
)
from olist.agentes.reviews.s1_detector_atraso import PedidoMarcado
from olist.api.rotas.stream import EventoSse, _quadro_evento
from olist.dados.estado import ALIAS_ESTADO, ArmazemCasoReview, preparar_estado
from olist.observabilidade.log_estruturado import (
    VALOR_OMITIDO,
    LogEstruturado,
    RepositorioLogEmMemoria,
)
from tests.api.contratos import RAIZ_CONTRATOS

PSEUDO = "cp1_" + "9f2c4b7a1d3e5f60a8b9c0d1e2f30415"
OUTRO_PSEUDO = "cp1_" + "1a2b3c4d5e6f708192a3b4c5d6e7f801"
ORDER = "0" * 31 + "1"
OUTRO_ORDER = "0" * 31 + "2"
SELLER = "a" * 32
CHAVE_ID = "0123456789ab"
INICIO = datetime(2018, 8, 20, 9, 0, tzinfo=UTC)
DATA_REF = date(2018, 8, 23)


class Relogio:
    def __init__(self, agora: datetime) -> None:
        self.agora = agora

    def __call__(self) -> datetime:
        return self.agora


class Publicador:
    def __init__(self, falha: Exception | None = None) -> None:
        self.eventos: list[EventoSse] = []
        self.falha = falha

    def publicar(self, evento: EventoCasoNovo) -> None:
        """Faz o que a composição faz: converte para o ``EventoSse`` do SSE."""
        if self.falha is not None:
            raise self.falha
        self.eventos.append(EventoSse(evento.id, evento.tipo, evento.dados, evento.seller_id))


def construtor(caso: CasoAberto) -> Mapping[str, Any]:
    return {"card_id": f"card-{caso.caso_id}", "seller_id": caso.seller_id, "tipo": "review_caso"}


def marcado(order_id: str = ORDER, estado: str = "atrasado", sev: str = "media") -> PedidoMarcado:
    return PedidoMarcado(
        order_id=order_id,
        estado=estado,  # type: ignore[arg-type]
        dias_diff=5,
        severidade_provisoria=sev,  # type: ignore[arg-type]
        prazo_previsto_dias=10.0,
        p95_prazo_rota_dias=None,
        n_rota=50,
        aviso=None,
        data_referencia=DATA_REF,
    )


@pytest.fixture
def con() -> Iterator[duckdb.DuckDBPyConnection]:
    c = duckdb.connect(":memory:")
    preparar_estado(c, None, "demo")
    yield c
    c.close()


class Ambiente:
    def __init__(self, con: duckdb.DuckDBPyConnection) -> None:
        self.con = con
        self.armazem = ArmazemCasoReview(con)
        self.ligado = cast(ArmazemCasos, self.armazem)  # a composição liga os dois por estrutura
        self.relogio = Relogio(INICIO)
        self.publicador = Publicador()
        self.repo_log = RepositorioLogEmMemoria()
        self.log = LogEstruturado(self.repo_log, relogio=self.relogio)
        self.abridor = self.novo()

    def novo(self, publicador: Publicador | None = None, **kw: Any) -> AbridorDeCasos:
        return AbridorDeCasos(
            armazem=self.ligado,
            relogio=self.relogio,
            chave_id=lambda: CHAVE_ID,
            construtor_card=construtor,
            publicar=(publicador or self.publicador).publicar,
            log=self.log,
            **kw,
        )

    def proativo(self, m: PedidoMarcado | None = None, cliente: str = PSEUDO) -> Any:
        return self.abridor.abrir_proativo(
            m or marcado(), cliente_pseudo=cliente, seller_id=SELLER, correlacao="c-1"
        )

    def eventos_do_log(self, nome: str) -> list[Any]:
        return [e for e in self.repo_log.consultar() if e.evento == nome]


@pytest.fixture
def amb(con: duckdb.DuckDBPyConnection) -> Ambiente:
    return Ambiente(con)


def test_atrasado_abre_caso_proativo_de_atraso_com_a_severidade_do_s1(amb: Ambiente) -> None:
    r = amb.proativo(marcado(estado="atrasado", sev="alta"))  # Req 10.8
    assert r.criado
    linha = amb.armazem.obter(r.caso.caso_id)
    assert linha is not None
    assert (linha.modo, linha.tipo, linha.status, linha.estado) == (
        "proativo",
        "atraso",
        "aberto",
        "aberto",
    )
    assert (linha.severidade, linha.cliente_pseudo, linha.order_id) == ("alta", PSEUDO, ORDER)
    assert linha.chave_id == CHAVE_ID
    assert linha.primeira_resposta_em is None
    assert linha.aberto_em == INICIO.replace(tzinfo=None)


def test_iminente_abre_caso_do_tipo_iminente(amb: Ambiente) -> None:
    r = amb.proativo(marcado(estado="iminente", sev="baixa"))
    assert (r.caso.modo, r.caso.tipo, r.caso.severidade) == ("proativo", "iminente", "baixa")


def test_abrir_duas_vezes_devolve_o_mesmo_caso_sem_novo_evento(amb: Ambiente) -> None:
    primeira = amb.proativo()
    segunda = amb.proativo()
    assert (primeira.criado, segunda.criado) == (True, False)
    assert segunda.caso.caso_id == primeira.caso.caso_id
    assert len(amb.publicador.eventos) == 1
    total = amb.con.execute(f"SELECT count(*) FROM {ALIAS_ESTADO}.caso_review").fetchone()
    assert total is not None and total[0] == 1


def test_tipos_diferentes_do_mesmo_pedido_sao_casos_distintos() -> None:
    assert id_do_caso("atraso", ORDER) != id_do_caso("iminente", ORDER)
    assert id_do_caso("atraso", ORDER) == id_do_caso("atraso", ORDER)
    assert id_do_caso("atraso", ORDER) == f"caso-atraso-{ORDER}"


def test_caso_novo_leva_o_card_ao_seller_do_caso(amb: Ambiente) -> None:
    r = amb.proativo()
    assert r.evento_publicado
    (evento,) = amb.publicador.eventos
    assert evento.tipo == "caso.novo"  # Req 15.5
    assert evento.seller_id == SELLER
    assert evento.dados == {"card": construtor(r.caso)}
    assert evento.id == f"caso-novo.{r.caso.caso_id}"


def test_falha_do_publicador_mantem_o_caso_e_registra_so_o_tipo_da_falha(amb: Ambiente) -> None:
    quebrado = Publicador(RuntimeError(f"falhou com {PSEUDO}"))
    abridor = amb.novo(quebrado)
    r = abridor.abrir_proativo(marcado(), cliente_pseudo=PSEUDO, seller_id=SELLER, correlacao="c-2")
    assert r.criado and not r.evento_publicado
    assert amb.armazem.obter(r.caso.caso_id) is not None
    (registro,) = amb.eventos_do_log(EVENTO_CASO_NOVO_NAO_PUBLICADO)
    # `caso_id` e campo de identificador isento por nome (ADR-007 7): sai inteiro no log.
    assert registro.detalhes == {"caso_id": f"caso-atraso-{ORDER}", "falha": "RuntimeError"}


def test_caso_aberto_registra_o_caso_id_inteiro_e_texto_livre_com_order_id_segue_omitido(
    amb: Ambiente,
) -> None:
    r = amb.proativo()
    (aberto,) = amb.eventos_do_log("caso_aberto")
    assert aberto.detalhes["caso_id"] == r.caso.caso_id == f"caso-atraso-{ORDER}"
    # A isencao nao se generaliza: 32 hex em texto livre saem omitidos, mesmo com as chaves isentas.
    entrada = amb.log.registrar(
        correlacao="c-1",
        evento="teste",
        detalhes={"observacao": f"pedido {ORDER}", "caso_id": f"caso-atraso-{ORDER}"},
        chaves_isentas=CHAVES_ISENTAS_DO_LOG,
    )
    assert ORDER not in entrada.detalhes["observacao"]
    assert VALOR_OMITIDO in entrada.detalhes["observacao"]
    assert entrada.detalhes["caso_id"] == f"caso-atraso-{ORDER}"
    # Sem a isencao (o padrao do log), o proprio order_id some.
    sem = amb.log.registrar(correlacao="c-1", evento="teste", detalhes={"order_id": ORDER})
    assert sem.detalhes == {"order_id": VALOR_OMITIDO}


def test_id_do_evento_sse_leva_o_caso_id_inteiro_e_o_card_id_nao_e_omitido(
    amb: Ambiente,
) -> None:
    """O ``id`` do quadro nao passa pela omissao (so ``data`` passa); ``card_id`` e isento."""
    r = amb.proativo()
    (evento,) = amb.publicador.eventos
    assert evento.id == f"caso-novo.caso-atraso-{ORDER}"
    card = copy.deepcopy(
        json.loads((RAIZ_CONTRATOS / "esquema_card" / "card.json").read_text(encoding="utf-8"))[
            "examples"
        ][0]
    )
    card["card_id"] = f"card-{r.caso.caso_id}"
    card["seller_id"] = SELLER
    descartes: list[tuple[str, str]] = []
    bloco = _quadro_evento(
        EventoSse(evento.id, evento.tipo, {"card": card}, SELLER),
        lambda tipo, motivo: descartes.append((tipo, motivo)),
    )
    assert descartes == [] and bloco is not None
    texto = bloco.decode("utf-8")
    assert texto.startswith(f"id: caso-novo.caso-atraso-{ORDER}\nevent: caso.novo\n")
    assert json.loads(texto.split("data: ", 1)[1])["card"]["card_id"] == f"card-caso-atraso-{ORDER}"
    assert VALOR_OMITIDO not in texto


def test_cliente_fora_do_formato_pseudo_e_recusado_sem_ecoar_o_valor(amb: Ambiente) -> None:
    with pytest.raises(ErroAberturaCaso) as erro:
        amb.proativo(cliente="maria@example.com")
    assert "maria" not in str(erro.value)
    assert amb.publicador.eventos == []


def test_estado_do_s1_que_nao_abre_caso_e_recusado(amb: Ambiente) -> None:
    with pytest.raises(ErroAberturaCaso):
        amb.proativo(marcado(estado="no_prazo"))


def test_lote_pula_pedido_sem_cliente_e_registra_o_motivo(amb: Ambiente) -> None:
    resultados = amb.abridor.abrir_proativos(
        [marcado(ORDER), marcado(OUTRO_ORDER, "iminente", "baixa")],
        cliente_do_pedido={OUTRO_ORDER: OUTRO_PSEUDO},
        seller_id=SELLER,
        correlacao="c-3",
    )
    assert [r.caso.order_id for r in resultados] == [OUTRO_ORDER]
    (registro,) = amb.eventos_do_log(EVENTO_CASO_NAO_ABERTO)
    assert registro.detalhes == {"motivo": "cliente_nao_resolvido", "tipo": "atrasado"}


@pytest.mark.parametrize(
    ("nota", "comentario", "abre"),
    [
        (1, False, True),
        (2, False, True),
        (3, False, False),
        (4, False, False),
        (5, False, False),
        (3, True, True),  # F-D1: qualquer nota com comentário
        (5, True, True),
    ],
)
def test_regra_f_d1_de_abertura_por_avaliacao(nota: int, comentario: bool, abre: bool) -> None:
    assert deve_abrir_por_avaliacao(nota, tem_comentario=comentario) is abre


@pytest.mark.parametrize("nota", [0, 6, -1, True])
def test_nota_fora_de_1_a_5_e_recusada(nota: Any) -> None:
    with pytest.raises(ErroAberturaCaso):
        deve_abrir_por_avaliacao(nota, tem_comentario=False)


def test_avaliacao_baixa_abre_caso_reativo_e_emite_evento(amb: Ambiente) -> None:
    r = amb.abridor.abrir_por_avaliacao(
        order_id=ORDER,
        nota=1,
        tem_comentario=True,
        severidade="alta",
        cliente_pseudo=PSEUDO,
        seller_id=SELLER,
        correlacao="c-4",
    )
    assert r is not None
    assert (r.caso.modo, r.caso.tipo, r.caso.severidade) == ("reativo", "avaliacao", "alta")
    assert [e.tipo for e in amb.publicador.eventos] == ["caso.novo"]  # Req 15.1, 15.5


def test_avaliacao_que_nao_cumpre_f_d1_nao_abre_caso(amb: Ambiente) -> None:
    r = amb.abridor.abrir_por_avaliacao(
        order_id=ORDER,
        nota=4,
        tem_comentario=False,
        severidade="baixa",
        cliente_pseudo=PSEUDO,
        seller_id=SELLER,
        correlacao="c-5",
    )
    assert r is None
    assert amb.publicador.eventos == []


def test_primeira_acao_aprovar_grava_a_hora_e_mede_o_tempo_no_relogio_injetado(
    amb: Ambiente,
) -> None:
    caso = amb.proativo().caso
    assert caso.tempo_ate_primeira_resposta() is None
    amb.relogio.agora = INICIO + timedelta(hours=2, minutes=30)
    atualizado = amb.abridor.registrar_acao(
        caso.caso_id, "aprovar", seller_id=SELLER, correlacao="c-6"
    )
    assert atualizado is not None
    assert atualizado.primeira_resposta_em == amb.relogio.agora  # Req 15.7
    assert atualizado.tempo_ate_primeira_resposta() == timedelta(hours=2, minutes=30)  # Req 15.2
    linha = amb.armazem.obter(caso.caso_id)
    assert linha is not None
    assert linha.primeira_resposta_em == amb.relogio.agora.replace(tzinfo=None)


def test_a_segunda_acao_nao_muda_a_primeira_resposta(amb: Ambiente) -> None:
    caso = amb.proativo().caso
    amb.relogio.agora = INICIO + timedelta(hours=1)
    amb.abridor.registrar_acao(caso.caso_id, "aprovar", seller_id=SELLER, correlacao="c-7")
    amb.relogio.agora = INICIO + timedelta(days=2)
    de_novo = amb.abridor.registrar_acao(
        caso.caso_id, "aprovar", seller_id=SELLER, correlacao="c-8"
    )
    assert de_novo is not None
    assert de_novo.tempo_ate_primeira_resposta() == timedelta(hours=1)


def test_acao_que_nao_conta_nao_grava_a_primeira_resposta(amb: Ambiente) -> None:
    caso = amb.proativo().caso
    amb.relogio.agora = INICIO + timedelta(hours=1)
    r = amb.abridor.registrar_acao(caso.caso_id, "editar", seller_id=SELLER, correlacao="c-9")
    assert r is not None and r.primeira_resposta_em is None


def test_conjunto_de_acoes_que_contam_e_configuravel(amb: Ambiente) -> None:
    abridor = amb.novo(acoes_primeira_resposta={"aprovar", "editar"})
    caso = abridor.abrir_proativo(
        marcado(), cliente_pseudo=PSEUDO, seller_id=SELLER, correlacao="c-10"
    ).caso
    amb.relogio.agora = INICIO + timedelta(minutes=5)
    r = abridor.registrar_acao(caso.caso_id, "editar", seller_id=SELLER, correlacao="c-11")
    assert r is not None and r.tempo_ate_primeira_resposta() == timedelta(minutes=5)


def test_acao_em_caso_inexistente_devolve_none(amb: Ambiente) -> None:
    assert (
        amb.abridor.registrar_acao("caso-nao-existe", "aprovar", seller_id=SELLER, correlacao="c")
        is None
    )


def test_aberto_ha_dias_usa_a_data_referencia_e_nunca_fica_negativo(amb: Ambiente) -> None:
    caso = amb.proativo().caso
    assert caso.aberto_ha_dias(DATA_REF) == 3
    assert caso.aberto_ha_dias(date(2018, 8, 1)) == 0


def test_log_nao_traz_pseudonimo_nem_order_id(amb: Ambiente) -> None:
    caso = amb.proativo().caso
    amb.relogio.agora = INICIO + timedelta(hours=1)
    amb.abridor.registrar_acao(caso.caso_id, "aprovar", seller_id=SELLER, correlacao="c-12")
    entradas = amb.repo_log.consultar()
    assert PSEUDO not in repr(entradas)
    # O order_id so aparece dentro do caso_id (campo isento, ADR-007 7), nunca em outro campo.
    for e in entradas:
        resto = {k: v for k, v in e.detalhes.items() if k != "caso_id"}
        assert ORDER not in repr(resto)
