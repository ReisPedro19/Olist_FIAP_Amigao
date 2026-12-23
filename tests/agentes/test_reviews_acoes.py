"""Reviews: Opt_In do contato, ``registrar_pedido_opt_out`` e tratamento do caso (tarefa 16.5).

Exemplos sobre ``agentes.reviews.acoes`` (Req 15.3, 15.4, 21.3, 21.4, 21.8, 23.1) com o Serviço de
Ações real. A Property 50 (100 iterações ou mais) é do qa-testes, na tarefa 16.6. Sem rede, sem
credenciais e sem data atual.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb
import pytest

from olist.agentes.reviews import acoes as ac
from olist.agentes.reviews.casos import CasoAberto
from olist.dados.carga_csv import carregar
from olist.dados.estado import conectar
from olist.dados.politica_contato import registrar_opt_out
from olist.dados.pseudonimo import chave_id
from olist.dados.repositorio import RepositorioDuckDB
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from olist.nucleo.acoes import (
    CodigoErroAcao,
    ContextoEfeito,
    EfeitoAcao,
    ErroAcao,
    PedidoAcao,
    ResultadoEfeito,
)
from olist.nucleo.estados_card import PayloadAcao
from tests.dados.csv_util import escrever_csv, origem_vazia
from tests.nucleo.apoio_acoes import (
    INSTANTE,
    REATIVACAO,
    REVIEW,
    SELLER,
    USUARIO,
    UUIDS,
    exemplo,
    montar,
    recalcular,
)

RAIZ = Path(__file__).resolve().parents[2]
REF = date(2018, 8, 20)
PSEUDO = "cp1_9f2c4b7a1d3e5f60a8b9c0d1e2f30415"
CORRELACAO = "c-teste-0165"
CHAVE = b"k" * 32
TEXTO_DO_CLIENTE = "meu pedido nunca chegou e ninguem responde"


# ------------------------------------------------------------------------------ avaliar o contato
def _linha(opt_in: bool = True, validade: object = REF, opt_out: bool = False) -> dict[str, object]:
    return {
        "cliente_pseudo": PSEUDO,
        "opt_in": opt_in,
        "opt_in_validade": validade,
        "opt_out": opt_out,
    }


@pytest.mark.parametrize(
    ("linhas", "esperado"),
    [
        ([_linha()], ac.LIBERADO),  # validade no próprio dia vale
        ([_linha(validade=date(2018, 9, 30))], ac.LIBERADO),
        ([_linha(validade="2018-08-20")], ac.LIBERADO),
        ([_linha(validade=datetime(2018, 8, 20, 23, 0))], ac.LIBERADO),
        ([_linha(validade=date(2018, 8, 19))], ac.SEM_OPT_IN),  # vencido ontem
        ([_linha(validade=None)], ac.SEM_OPT_IN),
        ([_linha(validade="ontem")], ac.SEM_OPT_IN),
        ([_linha(opt_in=False)], ac.SEM_OPT_IN),
        ([_linha(opt_in=False, validade=date(2019, 1, 1))], ac.SEM_OPT_IN),
        ([], ac.SEM_OPT_IN),  # sem linha na visão é sem Opt_In
        ([_linha(opt_out=True)], ac.COM_OPT_OUT),
        ([_linha(opt_in=False, opt_out=True)], ac.COM_OPT_OUT),
        ([_linha(), _linha(opt_out=True)], ac.COM_OPT_OUT),  # opt-out vence o Opt_In
    ],
)
def test_contato_so_e_liberado_com_opt_in_valido_e_sem_opt_out(
    linhas: list[dict[str, object]], esperado: ac.ContatoReview
) -> None:
    """Req 15.3, 21.3: Opt_In explícito, em dia na Data_Referencia, e sem opt-out."""
    assert ac.avaliar_contato(linhas, REF) == esperado


def test_a_data_referencia_decide_a_validade_e_nao_o_relogio_do_sistema() -> None:
    linhas = [_linha(validade=date(2018, 8, 20))]
    assert ac.avaliar_contato(linhas, date(2018, 8, 20)).liberado
    assert not ac.avaliar_contato(linhas, date(2018, 8, 21)).liberado


def test_contato_como_corpo_segue_o_esquema_do_card() -> None:
    assert ac.LIBERADO.como_corpo() == {"opt_in": True, "bloqueio": None}
    assert ac.SEM_OPT_IN.como_corpo() == {"opt_in": False, "bloqueio": "sem_opt_in"}
    assert ac.COM_OPT_OUT.como_corpo() == {"opt_in": False, "bloqueio": "opt_out"}
    assert ac.LIBERADO.liberado and not ac.SEM_OPT_IN.liberado and not ac.COM_OPT_OUT.liberado


class FonteFalsa:
    def __init__(self, linhas: Sequence[Mapping[str, object]]) -> None:
        self.linhas = list(linhas)
        self.chamadas: list[tuple[str, Sequence[str] | None, Mapping[str, object] | None]] = []

    def ler(
        self,
        visao: str,
        colunas: Sequence[str] | None = None,
        filtros: Mapping[str, object] | None = None,
    ) -> list[dict[str, Any]]:
        self.chamadas.append((visao, colunas, filtros))
        return [dict(linha) for linha in self.linhas]


def test_verificar_contato_le_so_a_politica_do_cliente() -> None:
    fonte = FonteFalsa([_linha()])
    assert ac.verificar_contato(fonte, PSEUDO, REF) == ac.LIBERADO
    assert fonte.chamadas == [
        (
            "v_politica_contato",
            ("cliente_pseudo", "opt_in", "opt_in_validade", "opt_out"),
            {"cliente_pseudo": PSEUDO},
        )
    ]


@pytest.mark.parametrize("pseudo", ["", "maria@exemplo.com", "cp1_curto", "cp1_" + "a" * 32 + "\n"])
def test_pseudonimo_fora_do_formato_falha_fechado_sem_consultar(pseudo: str) -> None:
    fonte = FonteFalsa([_linha()])
    assert ac.verificar_contato(fonte, pseudo, REF) == ac.SEM_OPT_IN
    assert fonte.chamadas == []


# ------------------------------------------------------------------- Card: bloqueio e `aprovar`
def _card_com(contato: ac.ContatoReview) -> dict[str, Any]:
    card = exemplo(REVIEW)
    card["corpo"]["contato"] = contato.como_corpo()
    return recalcular(card)  # confere o Card no Esquema_Card 1.1


def test_contato_liberado_mantem_aprovar_e_o_pedido_de_opt_out() -> None:
    acoes = _card_com(ac.LIBERADO)["acoes_permitidas"]
    assert "aprovar" in acoes and ac.ACAO_OPT_OUT in acoes


@pytest.mark.parametrize("bloqueio", [ac.SEM_OPT_IN, ac.COM_OPT_OUT])
def test_com_bloqueio_o_card_mostra_o_motivo_e_aprovar_sai(bloqueio: ac.ContatoReview) -> None:
    """Req 15.3, 21.3: sem Opt_In válido ou com opt-out, `aprovar` não é liberado.

    #331: o pedido de opt-out só sai quando o opt-out já está registrado.
    """
    card = _card_com(bloqueio)
    assert card["corpo"]["contato"]["bloqueio"] == bloqueio.bloqueio
    assert "aprovar" not in card["acoes_permitidas"]
    assert "gerar_rascunho" not in card["acoes_permitidas"]
    assert {"editar", "rejeitar", "escalar"} <= set(card["acoes_permitidas"])
    assert (ac.ACAO_OPT_OUT in card["acoes_permitidas"]) is (bloqueio is ac.SEM_OPT_IN)


def test_aprovar_com_bloqueio_e_recusado_pelo_servico() -> None:
    m = montar(cards=[_card_com(ac.SEM_OPT_IN)])
    with pytest.raises(ErroAcao) as erro:
        m.servico.registrar(_pedido("aprovar"))
    assert erro.value.codigo is CodigoErroAcao.ACAO_NAO_PERMITIDA
    assert m.card(REVIEW)["versao_card"] == 3 and m.entradas() == []


# --------------------------------------------------------------------------- pedido de opt-out
class GravadorFalso:
    def __init__(self) -> None:
        self.gravacoes: list[dict[str, Any]] = []

    def registrar(
        self, *, cliente_pseudo: str, ts: datetime, origem: str, responsavel: str
    ) -> None:
        self.gravacoes.append(
            {"cliente_pseudo": cliente_pseudo, "ts": ts, "origem": origem, "r": responsavel}
        )


class CasosFalsos:
    def __init__(self, existe: bool = True) -> None:
        self.existe = existe
        self.chamadas: list[tuple[str, str, str, str]] = []

    def registrar_acao(
        self, caso_id: str, acao: str, *, seller_id: str, correlacao: str
    ) -> CasoAberto | None:
        self.chamadas.append((caso_id, acao, seller_id, correlacao))
        if not self.existe:
            return None
        return CasoAberto(
            caso_id=caso_id,
            order_id=None,
            cliente_pseudo=PSEUDO,
            seller_id=seller_id,
            modo="reativo",
            tipo="avaliacao",
            status="em_tratamento",
            severidade="alta",
            aberto_em=INSTANTE,
        )


def _ligar(efeito: ac.EfeitoReview) -> EfeitoAcao:
    """O adaptador da raiz de composição: troca o resultado do agente pelo do Serviço."""

    def ligado(contexto: ContextoEfeito) -> ResultadoEfeito:
        resultado = efeito(contexto)
        return ResultadoEfeito(detalhes_log=resultado.detalhes_log, recusa=resultado.recusa)

    return ligado


def _pedido(
    tipo: str, card_id: str = REVIEW, *, n: int = 0, texto: str | None = None
) -> PedidoAcao:
    return PedidoAcao(
        id_acao=UUIDS[n],
        tipo=tipo,
        card_id=card_id,
        versao_card=3,
        payload=PayloadAcao(texto_editado=texto, preco=None),
        usuario_id=USUARIO,
        seller_id=SELLER,
        correlacao=CORRELACAO,
    )


def _efeitos(
    gravador: GravadorFalso,
    casos: CasosFalsos | None = None,
    linhas: Sequence[Mapping[str, object]] | None = None,
) -> dict[str, EfeitoAcao]:
    efeitos = ac.criar_efeitos(
        gravador=gravador,
        casos=casos or CasosFalsos(),
        instante=lambda: INSTANTE,
        fonte=FonteFalsa([_linha()] if linhas is None else linhas),
        data_referencia=lambda: REF,
    )
    return {tipo: _ligar(e) for tipo, e in efeitos.items()}


def test_pedido_de_opt_out_grava_origem_cliente_com_o_seller_como_responsavel() -> None:
    """Req 21.4, 21.8: o pedido do cliente recebido fora da Plataforma vira `opt_out`."""
    gravador = GravadorFalso()
    m = montar(efeitos=_efeitos(gravador))
    resposta = m.servico.registrar(_pedido(ac.ACAO_OPT_OUT))
    assert gravador.gravacoes == [
        {"cliente_pseudo": PSEUDO, "ts": INSTANTE, "origem": "cliente", "r": SELLER}
    ]
    card = resposta["card"]
    assert card["corpo"]["contato"] == {"opt_in": False, "bloqueio": "opt_out"}
    assert "aprovar" not in card["acoes_permitidas"]
    assert ac.ACAO_OPT_OUT not in card["acoes_permitidas"]
    assert card["versao_card"] == 4 and m.card(REVIEW) == card


def test_pedido_de_opt_out_vai_ao_log_com_o_ator_o_id_acao_e_as_versoes() -> None:
    m = montar(efeitos=_efeitos(GravadorFalso()))
    m.servico.registrar(_pedido(ac.ACAO_OPT_OUT))
    (entrada,) = m.entradas()
    assert entrada.decisao_humana == {"usuario_id": USUARIO, "papel": "seller"}
    assert entrada.acao["tipo"] == ac.ACAO_OPT_OUT
    assert entrada.acao["id_acao"] == UUIDS[0]
    assert (entrada.acao["versao_card_anterior"], entrada.acao["versao_card_nova"]) == (3, 4)
    assert entrada.acao["opt_out_origem"] == "cliente"


def test_repetir_o_pedido_com_o_mesmo_id_acao_grava_uma_vez_so() -> None:
    gravador = GravadorFalso()
    m = montar(efeitos=_efeitos(gravador))
    primeira = m.servico.registrar(_pedido(ac.ACAO_OPT_OUT))
    assert m.servico.registrar(_pedido(ac.ACAO_OPT_OUT)) == primeira
    assert len(gravador.gravacoes) == 1 and len(m.entradas()) == 1


def test_pedido_de_opt_out_com_card_bloqueado_nao_grava_nada() -> None:
    """Com o contato já bloqueado a ação nem existe: o Serviço recusa antes do efeito."""
    gravador = GravadorFalso()
    m = montar(cards=[_card_com(ac.COM_OPT_OUT)], efeitos=_efeitos(gravador))
    with pytest.raises(ErroAcao) as erro:
        m.servico.registrar(_pedido(ac.ACAO_OPT_OUT))
    assert erro.value.codigo is CodigoErroAcao.ACAO_NAO_PERMITIDA
    assert gravador.gravacoes == []


def test_falha_do_gravador_nao_muda_o_card_nem_grava_log() -> None:
    class Quebrado:
        def registrar(self, **_: object) -> None:
            raise RuntimeError("estado indisponivel")

    m = montar(efeitos=_efeitos(Quebrado()))  # type: ignore[arg-type]
    with pytest.raises(RuntimeError):
        m.servico.registrar(_pedido(ac.ACAO_OPT_OUT))
    assert m.card(REVIEW)["versao_card"] == 3 and m.entradas() == []


def test_pedido_de_opt_out_em_card_da_reativacao_falha_fechado() -> None:
    """A Reativação tem o seu efeito na 20.3: aqui nada é gravado e o Card não muda."""
    gravador = GravadorFalso()
    m = montar(efeitos=_efeitos(gravador))
    with pytest.raises(ac.ErroAcaoReview):
        m.servico.registrar(_pedido(ac.ACAO_OPT_OUT, REATIVACAO))
    assert gravador.gravacoes == [] and m.card(REATIVACAO)["versao_card"] == 3


def test_pedido_de_opt_out_exige_pseudonimo_no_formato() -> None:
    card = exemplo(REVIEW)
    card["corpo"]["cliente_pseudo"] = "cp1_" + "a" * 32 + "\n"
    efeito = ac.criar_efeito_pedido_opt_out(gravador=GravadorFalso(), instante=lambda: INSTANTE)
    contexto = ContextoEfeito(
        card=card,
        acao=ac.ACAO_OPT_OUT,
        payload=PayloadAcao(texto_editado=None, preco=None),
        usuario_id=USUARIO,
        seller_id=SELLER,
        correlacao=CORRELACAO,
    )
    with pytest.raises(ac.ErroAcaoReview) as erro:
        efeito(contexto)
    assert "cp1_" not in str(erro.value)


# ------------------------------------------------------------------------ tratamento do caso
@pytest.mark.parametrize("acao", ["aprovar", "editar", "rejeitar", "escalar"])
def test_acoes_de_tratamento_registram_a_acao_no_caso(acao: str) -> None:
    casos = CasosFalsos()
    m = montar(efeitos=_efeitos(GravadorFalso(), casos))
    texto = "Olá. Já estamos cuidando do seu pedido." if acao == "editar" else None
    m.servico.registrar(_pedido(acao, texto=texto))
    assert casos.chamadas == [("caso-0001", acao, SELLER, CORRELACAO)]
    assert m.entradas()[0].acao["tratamento"] == "registrado"


def test_edicao_e_rejeicao_vao_ao_log_sem_o_texto_do_seller_nem_do_cliente() -> None:
    m = montar(efeitos=_efeitos(GravadorFalso()))
    m.servico.registrar(_pedido("editar", n=0, texto="Olá. Já estamos cuidando do seu pedido."))
    m.servico.registrar(
        PedidoAcao(
            id_acao=UUIDS[1],
            tipo="rejeitar",
            card_id=REVIEW,
            versao_card=4,
            payload=PayloadAcao(texto_editado=None, preco=None),
            usuario_id=USUARIO,
            seller_id=SELLER,
            correlacao=CORRELACAO,
        )
    )
    log = json.dumps([e.__dict__ for e in m.repo_log.consultar()], default=str, ensure_ascii=False)
    assert "estamos cuidando" not in log and TEXTO_DO_CLIENTE not in log and PSEUDO not in log
    editar, rejeitar = m.entradas()
    assert editar.acao["texto_editado"] is True and rejeitar.acao["tipo"] == "rejeitar"


def test_aprovar_na_reativacao_nao_toca_o_caso_do_reviews() -> None:
    casos = CasosFalsos()
    m = montar(efeitos=_efeitos(GravadorFalso(), casos))
    resposta = m.servico.registrar(_pedido("aprovar", REATIVACAO))
    assert resposta["aceita"] is True and casos.chamadas == []


def test_caso_inexistente_falha_fechado_e_o_card_nao_muda() -> None:
    m = montar(efeitos=_efeitos(GravadorFalso(), CasosFalsos(existe=False)))
    with pytest.raises(ac.ErroAcaoReview):
        m.servico.registrar(_pedido("aprovar"))
    assert m.card(REVIEW)["versao_card"] == 3 and m.entradas() == []


def test_efeitos_cobrem_o_pedido_de_opt_out_e_as_quatro_acoes_de_tratamento() -> None:
    efeitos = ac.criar_efeitos(
        gravador=GravadorFalso(),
        casos=CasosFalsos(),
        instante=lambda: INSTANTE,
        fonte=FonteFalsa([_linha()]),
        data_referencia=lambda: REF,
    )
    assert set(efeitos) == {ac.ACAO_OPT_OUT, "aprovar", "editar", "rejeitar", "escalar"}


# ---------------------------------------------------- contato bloqueado depois do Card (#324)
@pytest.mark.parametrize("acao", ["aprovar", "editar"])
@pytest.mark.parametrize(
    "linhas",
    [[_linha(opt_out=True)], [], [_linha(validade=date(2018, 8, 19))]],
    ids=["opt_out", "sem_linha", "opt_in_vencido"],
)
def test_aprovar_e_editar_recusam_contato_bloqueado_sem_registrar_nada(
    acao: str, linhas: list[dict[str, object]]
) -> None:
    """#324: o Card ainda mostra o contato liberado, mas a política já bloqueia."""
    casos = CasosFalsos()
    m = montar(efeitos=_efeitos(GravadorFalso(), casos, linhas))
    texto = "Olá. Já estamos cuidando do seu pedido." if acao == "editar" else None
    with pytest.raises(ErroAcao) as erro:
        m.servico.registrar(_pedido(acao, texto=texto))
    assert erro.value.codigo is CodigoErroAcao.ACAO_NAO_PERMITIDA
    assert erro.value.detalhes[0]["motivo"] == "contato_bloqueado"
    assert casos.chamadas == [] and m.entradas() == []
    assert m.card(REVIEW)["versao_card"] == 3


@pytest.mark.parametrize("acao", ["rejeitar", "escalar"])
def test_rejeitar_e_escalar_seguem_aceitos_com_contato_bloqueado(acao: str) -> None:
    casos = CasosFalsos()
    m = montar(efeitos=_efeitos(GravadorFalso(), casos, [_linha(opt_out=True)]))
    assert m.servico.registrar(_pedido(acao))["aceita"] is True
    assert len(casos.chamadas) == 1


def test_recusa_nao_consome_o_id_acao() -> None:
    linhas: list[dict[str, object]] = [_linha(opt_out=True)]
    fonte = FonteFalsa(linhas)
    efeitos = ac.criar_efeitos(
        gravador=GravadorFalso(),
        casos=CasosFalsos(),
        instante=lambda: INSTANTE,
        fonte=fonte,
        data_referencia=lambda: REF,
    )
    m = montar(efeitos={t: _ligar(e) for t, e in efeitos.items()})
    with pytest.raises(ErroAcao):
        m.servico.registrar(_pedido("aprovar"))
    fonte.linhas = [_linha()]  # o contato foi liberado: o mesmo id_acao vale
    assert m.servico.registrar(_pedido("aprovar"))["aceita"] is True


# ------------------------------------------------------------- Estado real (v_politica_contato)
class GravadorNoEstado:
    """Adaptador de composição de teste: acrescenta o ``chave_id`` e grava em ``estado.opt_out``."""

    def __init__(self, banco: Path, estado: Path) -> None:
        self.banco, self.estado = banco, estado

    def registrar(
        self, *, cliente_pseudo: str, ts: datetime, origem: str, responsavel: str
    ) -> None:
        self.estado.parent.mkdir(parents=True, exist_ok=True)
        con: duckdb.DuckDBPyConnection = conectar(self.banco, self.estado, "demo")
        try:
            registrar_opt_out(
                con,
                cliente_pseudo,
                ts.astimezone(UTC).replace(tzinfo=None),
                origem,  # type: ignore[arg-type]
                responsavel,
                chave_id(CHAVE),
            )
        finally:
            con.close()


@pytest.fixture
def banco(tmp_path: Path) -> Path:
    o = origem_vazia(tmp_path)
    escrever_csv(o, "customers", *(f"c{i},u{i},01000,sp,SP" for i in range(10)))
    escrever_csv(o, "orders", *(f"o{i},c{i},delivered,2018-01-10 12:00:00,,,," for i in range(10)))
    destino = tmp_path / "o.duckdb"
    carregar(o, banco=destino)
    carregar_sinteticos(destino, ler_config(RAIZ / "config" / "sinteticos.yaml"), CHAVE)
    return destino


def _contato(banco: Path, estado: Path, pseudo: str, ref: date) -> ac.ContatoReview:
    with RepositorioDuckDB("reviews_alertas", banco, estado=estado) as repo:
        return ac.verificar_contato(repo, pseudo, ref)


def test_pedido_de_opt_out_bloqueia_o_contato_na_politica_real(banco: Path, tmp_path: Path) -> None:
    """Req 21.4: depois do pedido, a visão mostra opt-out e o Reviews não libera mais o contato."""
    estado = tmp_path / "estado" / "olist_estado.duckdb"
    estado.parent.mkdir(parents=True)
    con = duckdb.connect(str(banco), read_only=True)
    try:
        ref, pseudo = con.execute(
            "SELECT validade, cliente_pseudo FROM sinteticos_optin WHERE opt_in ORDER BY 2 LIMIT 1"
        ).fetchone()  # type: ignore[misc]
    finally:
        con.close()
    conectar(banco, estado, "demo").close()  # cria o Estado com a política
    assert _contato(banco, estado, pseudo, ref) == ac.LIBERADO
    assert _contato(banco, estado, pseudo, date(ref.year + 1, 1, 1)) == ac.SEM_OPT_IN  # vencido

    card = exemplo(REVIEW)
    card["corpo"]["cliente_pseudo"] = pseudo
    m = montar(
        cards=[card],
        efeitos=_efeitos(GravadorNoEstado(banco, estado)),  # type: ignore[arg-type]
    )
    m.servico.registrar(_pedido(ac.ACAO_OPT_OUT))

    assert _contato(banco, estado, pseudo, ref) == ac.COM_OPT_OUT
    con = conectar(banco, estado, "demo")
    try:
        linhas = con.execute(
            "SELECT cliente_pseudo, origem, responsavel FROM estado.opt_out"
        ).fetchall()
    finally:
        con.close()
    assert linhas == [(pseudo, "cliente", SELLER)]
