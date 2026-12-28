"""Ciclo do caso do Reviews e validade do bloqueio de contato (issue #405; Req 18.5, 18.7, 20.14).

Exemplos sobre o Estado real (DuckDB em memória, migrações 001 a 009) e, no fim, sobre a Carga_CSV
mínima do S1 da Reativação com o Estado em arquivo. Decisão provisória:
``docs/decisoes/ciclo-do-caso-review.md``. Modo_Simulado: sem rede, sem credenciais, relógio
injetado e Data_Referencia como argumento.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any, cast

import duckdb
import pytest

from olist.agentes.reativacao import acoes as acoes_reativacao
from olist.agentes.reativacao import s1_elegibilidade as s1
from olist.agentes.reviews.acoes import ErroAcaoReview, criar_sincronizador_do_caso
from olist.agentes.reviews.casos import (
    EVENTO_ESTADO_ALTERADO,
    AbridorDeCasos,
    ArmazemCasos,
    CasoAberto,
    ErroAberturaCaso,
)
from olist.agentes.reviews.rascunhos import GeradorRascunhos, RascunhoGerado
from olist.agentes.reviews.s1_detector_atraso import PedidoMarcado
from olist.composicao.rascunhos import montar_efeito_gerar_rascunho
from olist.dados.estado import (
    ALIAS_ESTADO,
    ArmazemCasoReview,
    ErroEstado,
    conectar,
    criar_politica_contato,
    marca_da_reativacao,
    migracoes_disponiveis,
    preparar_estado,
)
from olist.dados.repositorio import RepositorioDuckDB
from olist.dados.retencao import eliminar_titular, executar_expurgo, tabelas_duckdb
from olist.nucleo.acoes import ContextoEfeito
from olist.nucleo.estados_card import TIPO_REVIEW, PayloadAcao, proximo_estado
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria

PSEUDO = "cp1_" + "9f2c4b7a1d3e5f60a8b9c0d1e2f30415"
ORDER = "0" * 31 + "1"
SELLER = "a" * 32
CHAVE_ID = "0123456789ab"
INSTANTE = datetime(2018, 8, 20, 9, 0, tzinfo=UTC)
REF = date(2018, 8, 20)
VALIDADE = 30


# --------------------------------------------------------------------------- apoio


@pytest.fixture
def con() -> Iterator[duckdb.DuckDBPyConnection]:
    """Estado em memória com as migrações e o mínimo da carga para ``v_politica_contato``."""
    c = duckdb.connect(":memory:")
    preparar_estado(c, None, "demo")
    c.execute("CREATE TABLE carga_meta (carga_id VARCHAR, data_referencia DATE, chave_id VARCHAR)")
    c.execute("INSERT INTO carga_meta VALUES ('carga-1', ?, ?)", [REF, CHAVE_ID])
    c.execute(
        "CREATE TABLE sinteticos_optin (cliente_pseudo VARCHAR, opt_in BOOLEAN, validade DATE, "
        "origem VARCHAR)"
    )
    c.execute(
        "INSERT INTO sinteticos_optin VALUES (?, true, ?, 'sintetico')",
        [PSEUDO, date(2019, 12, 31)],
    )
    yield c
    c.close()


def _abridor(con: duckdb.DuckDBPyConnection, log: LogEstruturado) -> AbridorDeCasos:
    return AbridorDeCasos(
        armazem=cast(ArmazemCasos, ArmazemCasoReview(con)),
        relogio=lambda: INSTANTE,
        chave_id=lambda: CHAVE_ID,
        construtor_card=lambda caso: {"tipo": "review_caso"},
        publicar=lambda evento: None,
        log=log,
    )


def _log() -> tuple[LogEstruturado, RepositorioLogEmMemoria]:
    repo = RepositorioLogEmMemoria()
    return LogEstruturado(repo, relogio=lambda: INSTANTE), repo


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
        data_referencia=REF,
    )


def _linha(con: duckdb.DuckDBPyConnection, caso_id: str) -> tuple[Any, ...]:
    linha = con.execute(
        f"SELECT estado, status, estado_desde FROM {ALIAS_ESTADO}.caso_review WHERE id = ?",
        [caso_id],
    ).fetchone()
    assert linha is not None
    return tuple(linha)


def _politica(con: duckdb.DuckDBPyConnection) -> Mapping[str, Any]:
    criar_politica_contato(con, "demo")
    (linha,) = RepositorioDuckDB("reativacao", con).ler(
        "v_politica_contato", filtros={"cliente_pseudo": PSEUDO}
    )
    return linha


class _Contexto:
    """O que o efeito enxerga do ``ContextoEfeito`` do Serviço de Ações."""

    def __init__(self, card: Mapping[str, Any], acao: str) -> None:
        self.card = card
        self.acao = acao
        self.seller_id = SELLER
        self.correlacao = "c-405"


def _card(caso: CasoAberto, estado: str) -> dict[str, Any]:
    return {"tipo": TIPO_REVIEW, "estado": estado, "corpo": {"caso_id": caso.caso_id}}


# --------------------------------------------------------------------------- Estado (migração 009)


def test_migracao_009_acrescenta_estado_desde(con: duckdb.DuckDBPyConnection) -> None:
    """A migração nova vem depois da 008 e cria a coluna DATE em ``caso_review``."""
    versoes = [v for v, _, _ in migracoes_disponiveis()]
    # A 010 (indicador_snapshot, tarefa 21.3) veio depois: a 009 é a seguinte à 008.
    assert versoes.index(9) == versoes.index(8) + 1 and versoes == sorted(versoes)
    tipo = con.execute(
        "SELECT data_type FROM duckdb_columns() WHERE database_name = 'estado' "
        "AND table_name = 'caso_review' AND column_name = 'estado_desde'"
    ).fetchone()
    assert tipo == ("DATE",)


def test_armazem_muda_estado_e_so_grava_na_mudanca(con: duckdb.DuckDBPyConnection) -> None:
    """``status`` acompanha ``estado``. Repetir o estado não reinicia a data (CR-5)."""
    log, _ = _log()
    caso = _abridor(con, log).abrir_proativo(
        _marcado(), cliente_pseudo=PSEUDO, seller_id=SELLER, correlacao="c", data_referencia=REF
    )
    armazem = ArmazemCasoReview(con)
    assert _linha(con, caso.caso.caso_id) == ("aberto", "aberto", REF)
    dia = REF + timedelta(days=3)
    assert armazem.mudar_estado(caso.caso.caso_id, "em_tratamento", dia) is True
    assert armazem.mudar_estado(caso.caso.caso_id, "em_tratamento", dia + timedelta(1)) is False
    assert _linha(con, caso.caso.caso_id) == ("em_tratamento", "em_tratamento", dia)
    assert armazem.mudar_estado("caso-inexistente", "resolvido", dia) is False
    with pytest.raises(ErroEstado):
        armazem.mudar_estado(caso.caso.caso_id, "fechado", dia)
    with pytest.raises(ErroEstado):
        armazem.mudar_estado(caso.caso.caso_id, "resolvido", INSTANTE)  # type: ignore[arg-type]


def test_marca_da_reativacao_muda_com_a_data_do_estado(con: duckdb.DuckDBPyConnection) -> None:
    """A análise guardada da Reativação invalida quando o caso muda de estado (tarefa 20.4)."""
    log, _ = _log()
    caso = _abridor(con, log).abrir_proativo(
        _marcado(), cliente_pseudo=PSEUDO, seller_id=SELLER, correlacao="c", data_referencia=REF
    )
    antes = marca_da_reativacao(con)
    ArmazemCasoReview(con).mudar_estado(caso.caso.caso_id, "escalado", REF + timedelta(days=1))
    assert marca_da_reativacao(con) != antes


# --------------------------------------------------------------------------- abertura e transições


def test_caso_escalado_pelo_s5_nasce_escalado_com_a_data_referencia(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """Design, ciclo do caso: ``[*] --> escalado`` quando o S5 escala na abertura."""
    log, repo = _log()
    (aberto,) = _abridor(con, log).abrir_proativos(
        [_marcado()],
        cliente_do_pedido={ORDER: PSEUDO},
        seller_id=SELLER,
        correlacao="c",
        data_referencia=REF,
        escalados={ORDER},
    )
    assert aberto.caso.status == "escalado"
    assert _linha(con, aberto.caso.caso_id) == ("escalado", "escalado", REF)
    (evento,) = [e for e in repo.consultar() if e.evento == "caso_aberto"]
    assert evento.detalhes["estado"] == "escalado"


def test_abertura_sem_data_referencia_grava_sem_prazo(con: duckdb.DuckDBPyConnection) -> None:
    """CR-6: sem Data_Referencia, ``estado_desde`` fica nulo e o bloqueio não vence."""
    log, _ = _log()
    caso = _abridor(con, log).abrir_por_avaliacao(
        order_id=ORDER,
        nota=1,
        tem_comentario=False,
        severidade="alta",
        cliente_pseudo=PSEUDO,
        seller_id=SELLER,
        correlacao="c",
    )
    assert caso is not None
    assert _linha(con, caso.caso.caso_id) == ("aberto", "aberto", None)
    politica = _politica(con)
    assert (politica["reclamacao_em_aberto"], politica["reclamacao_desde"]) == (True, None)
    assert acoes_reativacao.bloqueio_de_contato(
        [politica], REF + timedelta(days=400), VALIDADE
    ) == ("reclamacao_em_aberto")


@pytest.mark.parametrize(
    ("estado", "acao", "destino"),
    [
        ("aberto", "editar", "em_tratamento"),
        ("aberto", "rejeitar", "em_tratamento"),
        ("aberto", "gerar_rascunho", "em_tratamento"),
        ("aberto", "aprovar", "resolvido"),
        ("aberto", "escalar", "escalado"),
        ("em_tratamento", "aprovar", "resolvido"),
        ("em_tratamento", "escalar", "escalado"),
    ],
)
def test_sincronizador_grava_o_destino_da_maquina_de_estados(
    con: duckdb.DuckDBPyConnection, estado: str, acao: str, destino: str
) -> None:
    """Cada transição do diagrama do design chega a ``caso_review`` com a Data_Referencia."""
    log, repo = _log()
    abridor = _abridor(con, log)
    caso = abridor.abrir_proativo(
        _marcado(), cliente_pseudo=PSEUDO, seller_id=SELLER, correlacao="c", data_referencia=REF
    ).caso
    dia = REF + timedelta(days=2)
    if estado != "aberto":
        abridor.mudar_estado(caso.caso_id, estado, data_referencia=REF, correlacao="c")
    sincronizar = criar_sincronizador_do_caso(
        casos=abridor,
        destino_do_caso=partial(proximo_estado, TIPO_REVIEW),
        data_referencia=lambda: dia,
    )
    sincronizar(_Contexto(_card(caso, estado), acao))
    assert _linha(con, caso.caso_id) == (destino, destino, dia)
    eventos = [e for e in repo.consultar() if e.evento == EVENTO_ESTADO_ALTERADO]
    assert eventos[-1].detalhes == {"caso_id": caso.caso_id, "estado": destino}


@pytest.mark.parametrize(
    ("estado", "acao"),
    [
        ("aberto", "registrar_pedido_opt_out"),
        ("em_tratamento", "editar"),
        ("em_tratamento", "gerar_rascunho"),
        ("escalado", "aprovar"),
        ("aberto", "feedback_util"),
    ],
)
def test_sincronizador_nao_grava_sem_mudanca(
    con: duckdb.DuckDBPyConnection, estado: str, acao: str
) -> None:
    """Ação que não muda o estado (ou que a máquina não prevê) não reinicia a validade."""
    log, _ = _log()
    abridor = _abridor(con, log)
    caso = abridor.abrir_proativo(
        _marcado(), cliente_pseudo=PSEUDO, seller_id=SELLER, correlacao="c", data_referencia=REF
    ).caso
    if estado != "aberto":
        abridor.mudar_estado(caso.caso_id, estado, data_referencia=REF, correlacao="c")
    sincronizar = criar_sincronizador_do_caso(
        casos=abridor,
        destino_do_caso=partial(proximo_estado, TIPO_REVIEW),
        data_referencia=lambda: REF + timedelta(days=9),
    )
    sincronizar(_Contexto(_card(caso, estado), acao))
    assert _linha(con, caso.caso_id) == (estado, estado, REF)


def test_sincronizador_ignora_card_de_outro_tipo_e_recusa_card_incoerente(
    con: duckdb.DuckDBPyConnection,
) -> None:
    log, _ = _log()
    abridor = _abridor(con, log)
    sincronizar = criar_sincronizador_do_caso(
        casos=abridor,
        destino_do_caso=partial(proximo_estado, TIPO_REVIEW),
        data_referencia=lambda: REF,
    )
    sincronizar(
        _Contexto({"tipo": "reativacao_mensagem", "estado": "sugerida", "corpo": {}}, "aprovar")
    )
    with pytest.raises(ErroAcaoReview):
        sincronizar(_Contexto({"tipo": TIPO_REVIEW, "corpo": {"caso_id": "x"}}, "aprovar"))


def test_mudar_estado_exige_data_e_estado_do_ciclo(con: duckdb.DuckDBPyConnection) -> None:
    log, _ = _log()
    abridor = _abridor(con, log)
    with pytest.raises(ErroAberturaCaso):
        abridor.mudar_estado("k", "fechado", data_referencia=REF, correlacao="c")
    with pytest.raises(ErroAberturaCaso):
        abridor.mudar_estado("k", "resolvido", data_referencia=None, correlacao="c")  # type: ignore[arg-type]


# --------------------------------------------------------------------------- política de contato


def test_politica_bloqueia_escalado_libera_resolvido_e_vence_em_30_dias(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """CR-2 e CR-3: escalado bloqueia até ``estado_desde + 30``, inclusive. resolvido libera."""
    log, _ = _log()
    abridor = _abridor(con, log)
    caso = abridor.abrir_proativo(
        _marcado(),
        cliente_pseudo=PSEUDO,
        seller_id=SELLER,
        correlacao="c",
        data_referencia=REF,
        escalado=True,
    ).caso
    politica = _politica(con)
    assert (politica["reclamacao_em_aberto"], politica["reclamacao_desde"]) == (True, REF)
    limite = REF + timedelta(days=VALIDADE)
    bloqueio = acoes_reativacao.bloqueio_de_contato
    assert bloqueio([politica], limite, VALIDADE) == "reclamacao_em_aberto"
    assert bloqueio([politica], limite + timedelta(days=1), VALIDADE) is None
    # Sem validade (chamador antigo), o bloqueio não vence: falha fechada.
    assert bloqueio([politica], limite + timedelta(days=1)) == "reclamacao_em_aberto"

    abridor.mudar_estado(caso.caso_id, "resolvido", data_referencia=REF, correlacao="c")
    politica = _politica(con)
    assert (politica["reclamacao_em_aberto"], politica["reclamacao_desde"]) == (False, None)
    assert bloqueio([politica], REF, VALIDADE) is None


def test_varios_casos_contam_pela_ultima_mudanca(con: duckdb.DuckDBPyConnection) -> None:
    """Com dois casos que bloqueiam, ``reclamacao_desde`` é a mudança mais recente."""
    log, _ = _log()
    abridor = _abridor(con, log)
    abridor.abrir_proativo(
        _marcado(), cliente_pseudo=PSEUDO, seller_id=SELLER, correlacao="c", data_referencia=REF
    )
    abridor.abrir_por_avaliacao(
        order_id=ORDER,
        nota=1,
        tem_comentario=False,
        severidade="alta",
        cliente_pseudo=PSEUDO,
        seller_id=SELLER,
        correlacao="c",
        data_referencia=REF + timedelta(days=12),
    )
    assert _politica(con)["reclamacao_desde"] == REF + timedelta(days=12)


def test_reclamacao_vigente_regra_pura() -> None:
    vigente = s1.reclamacao_vigente
    assert vigente(False, REF, data_referencia=REF, validade_dias=VALIDADE) is False
    assert vigente(True, None, data_referencia=REF + timedelta(999), validade_dias=VALIDADE)
    assert vigente(True, REF, data_referencia=REF + timedelta(999), validade_dias=None)
    assert vigente(True, REF, data_referencia=REF + timedelta(VALIDADE), validade_dias=VALIDADE)
    assert not vigente(
        True, REF, data_referencia=REF + timedelta(VALIDADE + 1), validade_dias=VALIDADE
    )
    # Mudança registrada depois da Data_Referencia não libera o contato.
    assert vigente(True, REF + timedelta(5), data_referencia=REF, validade_dias=VALIDADE)


# --------------------------------------------------------------------------- S1 pela cadeia real


def test_s1_libera_e_mostra_o_sinal_quando_o_bloqueio_do_caso_vence(tmp_path: Path) -> None:
    """Req 18.5, 18.7, 20.14 pela cadeia real (Estado, ``v_politica_contato``, SQL e REGRA do S1).

    ``eleg`` tem caso escalado há 31 dias e volta a ser elegível. ``sinal`` tem caso escalado há 31
    dias e sinal de 5 dias: com o bloqueio do caso vencido, o motivo é
    ``atendimento_recentemente_aberto``. O caso escalado há 30 dias ainda bloqueia.
    """
    from tests.agentes.test_reativacao_s1_elegibilidade import (
        CHAVE_ID as CHAVE_DA_CARGA,
    )
    from tests.agentes.test_reativacao_s1_elegibilidade import (
        PARAMETROS,
        _montar,
        _p,
        _sinal,
    )

    banco, estado = _montar(tmp_path)
    escrita = conectar(banco, estado, "demo")
    try:
        abridor = AbridorDeCasos(
            armazem=cast(ArmazemCasos, ArmazemCasoReview(escrita)),
            relogio=lambda: INSTANTE,
            chave_id=lambda: CHAVE_DA_CARGA,
            construtor_card=lambda caso: {"tipo": "review_caso"},
            publicar=lambda evento: None,
            log=_log()[0],
        )
        for n, (unico, dias) in enumerate((("eleg", 31), ("sinal", 31), ("multi", 30))):
            abridor.abrir_por_avaliacao(
                order_id=f"{n + 1:032x}",
                nota=1,
                tem_comentario=False,
                severidade="alta",
                cliente_pseudo=_p(unico),
                seller_id=SELLER,
                correlacao="c",
                data_referencia=REF - timedelta(days=dias),
                escalado=True,
            )
    finally:
        escrita.close()
    with RepositorioDuckDB("reativacao", banco, estado=estado) as fonte:
        saida = {
            r.cliente_pseudo: r.motivo_exclusao
            for r in s1.avaliar(
                fonte,
                data_referencia=REF,
                parametros=PARAMETROS,
                sinais=[_sinal("sinal", REF - timedelta(days=5))],
            )
        }
    assert saida[_p("eleg")] is None
    assert saida[_p("sinal")] == "atendimento_recentemente_aberto"
    assert saida[_p("multi")] == "reclamacao_em_aberto"
    # O caso gravado antes da migração 009 (sem data) continua bloqueando.
    assert saida[_p("reclamacao")] == "reclamacao_em_aberto"


# --------------------------------------------------------------------------- gerar_rascunho


class _Gerador:
    def __init__(self, gerado: RascunhoGerado) -> None:
        self.gerado = gerado

    def gerar_do_card(self, card: Mapping[str, Any], *, correlacao: str) -> RascunhoGerado:
        return self.gerado


@pytest.mark.parametrize(
    ("gerado", "sincroniza"),
    [
        (RascunhoGerado(rascunho={"id": "r1"}, detalhes_log={}), True),
        (RascunhoGerado(rascunho=None, detalhes_log={}), False),
        (RascunhoGerado(rascunho=None, detalhes_log={}, recusa="contato_bloqueado"), False),
    ],
)
def test_gerar_rascunho_sincroniza_so_com_rascunho_novo(
    gerado: RascunhoGerado, sincroniza: bool
) -> None:
    """``aberto -> em_tratamento`` pelo ``gerar_rascunho`` só quando a ação vai ser aplicada."""
    chamadas: list[str] = []
    efeito = montar_efeito_gerar_rascunho(
        cast(GeradorRascunhos, _Gerador(gerado)), lambda contexto: chamadas.append(contexto.acao)
    )
    efeito(
        ContextoEfeito(
            card={"tipo": TIPO_REVIEW, "estado": "aberto", "corpo": {"caso_id": "k"}},
            acao="gerar_rascunho",
            payload=PayloadAcao(),
            usuario_id=f"seller:{SELLER}",
            seller_id=SELLER,
            correlacao="c",
        )
    )
    assert chamadas == (["gerar_rascunho"] if sincroniza else [])


# --------------------------------------------------------------------------- ações da Reativação


@pytest.mark.parametrize(("dias", "recusa"), [(30, "contato_bloqueado"), (31, None)])
def test_aprovar_da_reativacao_respeita_a_validade_da_reclamacao(
    dias: int, recusa: str | None
) -> None:
    """``aprovar`` só recusa por ``reclamacao_em_aberto`` dentro da validade (Req 20.14)."""
    from tests.nucleo.apoio_reativacao import (
        DATA_DA_ACAO,
        EfeitosDaReativacaoEmMemoria,
        card_da_reativacao,
        pseudo,
    )

    cliente = pseudo(1)
    efeitos = EfeitosDaReativacaoEmMemoria(INSTANTE, liberados=[cliente])
    efeitos.politica.linhas[cliente].update(
        reclamacao_em_aberto=True, reclamacao_desde=DATA_DA_ACAO - timedelta(days=dias)
    )
    resultado = acoes_reativacao.executar_acao(
        efeitos.dependencias,
        cast(Any, _ContextoReativacao(card_da_reativacao("c1", cliente), "aprovar")),
    )
    assert resultado.recusa == recusa


class _ContextoReativacao(_Contexto):
    def __init__(self, card: Mapping[str, Any], acao: str) -> None:
        super().__init__(card, acao)
        self.payload = PayloadAcao()


# --------------------------------------------------------------------------- retenção e eliminação


def test_eliminacao_mantem_estado_desde_e_o_caso_sai_da_politica(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """Req 47.4: ``estado_desde`` não identifica o Titular. A linha anonimizada sai da visão, e o
    hash em ``bloqueio_contato`` mantém o contato bloqueado."""
    log, _ = _log()
    caso = _abridor(con, log).abrir_proativo(
        _marcado(),
        cliente_pseudo=PSEUDO,
        seller_id=SELLER,
        correlacao="c",
        data_referencia=REF,
        escalado=True,
    )
    descartavel = "anon_" + "0" * 32
    eliminar_titular(
        cliente_pseudo=PSEUDO,
        tabelas=tabelas_duckdb(con),
        data_referencia=REF + timedelta(days=1),
        registro=log,
        correlacao="c",
        ator="admin-demo",
        gerar_descartavel=lambda: descartavel,
    )
    linha = con.execute(
        f"SELECT cliente_pseudo, order_id, estado, estado_desde FROM {ALIAS_ESTADO}.caso_review"
    ).fetchall()
    assert linha == [(descartavel, None, "escalado", REF)]
    assert caso.caso.caso_id not in {
        r[0] for r in con.execute(f"SELECT id FROM {ALIAS_ESTADO}.caso_review").fetchall()
    }
    politica = _politica(con)
    assert (politica["opt_out"], politica["reclamacao_em_aberto"]) == (True, False)


def test_expurgo_remove_o_caso_com_a_data_do_estado(con: duckdb.DuckDBPyConnection) -> None:
    """Req 47.3: o prazo conta de ``aberto_em`` e a linha sai inteira, com ``estado_desde``."""
    log, _ = _log()
    _abridor(con, log).abrir_proativo(
        _marcado(), cliente_pseudo=PSEUDO, seller_id=SELLER, correlacao="c", data_referencia=REF
    )
    resultado = executar_expurgo(
        tabelas=[t for t in tabelas_duckdb(con) if t.nome == "caso_review"],
        prazos={"caso_review": 10},
        data_referencia=REF + timedelta(days=11),
        registro=log,
        correlacao="c",
    )
    assert dict(resultado.removidos) == {"caso_review": 1}
    assert con.execute(f"SELECT count(*) FROM {ALIAS_ESTADO}.caso_review").fetchone() == (0,)
