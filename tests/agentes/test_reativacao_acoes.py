"""Efeitos das ações da Reativação (tarefa 20.3; Req 19.11, 19.16, 19.17, 20.12, 21.3, 21.4,
21.8, 22.11, 43.10; R-13, R-16, R-17).

Exemplos de cada ação e estado sobre portas em memória (``tests/nucleo/apoio_reativacao.py``),
com o S6 real. Os testes pelo Serviço de Ações e sobre o DuckDB estão em
``tests/composicao/test_acoes_reativacao_app.py``; a propriedade, em
``tests/propriedades/test_reativacao_acoes.py``. Sem rede, sem credenciais e sem data atual.
"""

from __future__ import annotations

import inspect
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from typing import Any

import pytest

from olist.agentes.reativacao import acoes as ac
from olist.agentes.reativacao.s3_agendador import (
    ContadorMensagensPorFuncao,
    ErroAgendador,
    contar_no_mes,
)
from olist.nucleo.estados_card import TIPO_REATIVACAO, TRANSICOES, PayloadAcao
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.arquitetura.test_camadas import _classificar_nome
from tests.nucleo.apoio_reativacao import (
    DATA_DA_ACAO,
    SELLER,
    EfeitosDaReativacaoEmMemoria,
    card_da_reativacao,
    pseudo,
)

INSTANTE = datetime(2018, 8, 21, 15, 0, tzinfo=UTC)
SEM_TEXTO = PayloadAcao()
CLIENTE = pseudo(1)
TEXTO_LIMPO = "Olá, separamos uma sugestão de cama, mesa e banho para a sua próxima compra."


@dataclass(frozen=True)
class Contexto:
    card: dict[str, Any]
    acao: str
    payload: PayloadAcao = SEM_TEXTO
    seller_id: str = SELLER
    correlacao: str = "c-20-3"


def _efeitos(**kw: Any) -> EfeitosDaReativacaoEmMemoria:
    kw.setdefault("liberados", [CLIENTE])
    return EfeitosDaReativacaoEmMemoria(INSTANTE, **kw)


def _agir(
    efeitos: EfeitosDaReativacaoEmMemoria,
    card: dict[str, Any],
    acao: str,
    payload: PayloadAcao = SEM_TEXTO,
) -> ac.EfeitoDaReativacao:
    return ac.executar_acao(efeitos.dependencias, Contexto(card, acao, payload))


def _nada_gravado(efeitos: EfeitosDaReativacaoEmMemoria) -> None:
    assert efeitos.mensagens.linhas == {}
    assert efeitos.opt_out.linhas == []
    assert efeitos.reviews.entradas == []


# ------------------------------------------------------------------------- máquina de estados
def test_estado_depois_de_cada_acao_e_o_da_maquina_de_estados() -> None:
    """``ESTADO_DEPOIS`` repete ``TRANSICOES`` (design, "Mensagem (reativacao_mensagem)")."""
    da_maquina = {
        (estado, acao): destino
        for (tipo, estado, acao), destino in TRANSICOES.items()
        if tipo == TIPO_REATIVACAO
    }
    assert {acao for _, acao in da_maquina} == set(ac.ACOES_DA_REATIVACAO)
    for (_, acao), destino in da_maquina.items():
        assert ac.ESTADO_DEPOIS[acao] == destino


def test_criar_efeitos_cobre_as_cinco_acoes() -> None:
    efeitos = ac.criar_efeitos(_efeitos().dependencias)
    assert tuple(efeitos) == ac.ACOES_DA_REATIVACAO


# --------------------------------------------------------------------------------- aprovar
def test_aprovar_sem_texto_revalida_no_s6_e_grava_a_mensagem_do_card() -> None:
    efeitos = _efeitos()
    card = card_da_reativacao("c1", CLIENTE)
    resultado = _agir(efeitos, card, "aprovar")
    assert resultado == ac.EfeitoDaReativacao(
        detalhes_log={"mensagem_id": "msg-c1", "estado_mensagem": "aprovada"}
    )
    assert efeitos.mensagens.linhas["c1"] == {
        "card_id": "c1",
        "mensagem_id": "msg-c1",
        "seller_id": SELLER,
        "cliente_pseudo": CLIENTE,
        "estado": "aprovada",
        "texto_aprovado": card["corpo"]["mensagem"]["texto"],
        "aprovada_em": DATA_DA_ACAO,
        "data_referencia": date(2018, 8, 20),
    }
    assert efeitos.politica.leituras == [CLIENTE]  # Opt_In conferido antes (Req 21.3)


def test_aprovar_com_texto_editado_grava_o_texto_sem_bordas() -> None:
    """O S6 do texto editado roda no Serviço (``ValidadorTexto``). O efeito não o repete."""
    efeitos = _efeitos()
    card = card_da_reativacao("c1", CLIENTE, piso=5)  # a mensagem do Card reprovaria
    resultado = _agir(efeitos, card, "aprovar", PayloadAcao(texto_editado=f"  {TEXTO_LIMPO}\n"))
    assert resultado.texto_reprovado == () and resultado.recusa is None
    assert efeitos.mensagens.linhas["c1"]["texto_aprovado"] == TEXTO_LIMPO


def test_aprovar_mensagem_que_reprova_no_s6_nao_grava_nada() -> None:
    """Req 19.16: o exemplo publicado tem cupom de 10% com piso 5 (D-A2: valor = piso)."""
    efeitos = _efeitos()
    resultado = _agir(efeitos, card_da_reativacao("c1", CLIENTE, piso=5), "aprovar")
    assert resultado.texto_reprovado == ("cupom_divergente",)
    assert resultado.recusa is None
    _nada_gravado(efeitos)


# ------------------------------------------------------------------- editar, rejeitar, confirmar
def test_editar_grava_a_mensagem_sugerida_sem_texto_aprovado() -> None:
    efeitos = _efeitos()
    _agir(efeitos, card_da_reativacao("c1", CLIENTE), "editar", PayloadAcao(TEXTO_LIMPO))
    linha = efeitos.mensagens.linhas["c1"]
    assert (linha["estado"], linha["texto_aprovado"], linha["aprovada_em"]) == (
        "sugerida",
        None,
        None,
    )


def test_rejeitar_grava_rejeitada_e_nao_confere_o_contato() -> None:
    efeitos = _efeitos(liberados=[])
    _agir(efeitos, card_da_reativacao("c1", CLIENTE), "rejeitar")
    assert efeitos.mensagens.linhas["c1"]["estado"] == "rejeitada"
    assert efeitos.politica.leituras == []


def test_confirmar_mantem_a_aprovacao_e_registra_no_log_do_reviews() -> None:
    """Req 20.12: a reativação confirmada vai ao log do Reviews + Alertas."""
    efeitos = _efeitos()
    card = card_da_reativacao("c1", CLIENTE)
    _agir(efeitos, card, "aprovar")
    aprovado = card_da_reativacao("c1", CLIENTE, estado="aprovada")
    depois = ac.executar_acao(
        replace(efeitos.dependencias, data_referencia=lambda: date(2018, 9, 2)),
        Contexto(aprovado, "confirmar_reativacao"),
    )
    assert depois.detalhes_log == {
        "mensagem_id": "msg-c1",
        "estado_mensagem": "contato_confirmado",
        "contato_apos_opt_out": False,
    }
    linha = efeitos.mensagens.linhas["c1"]
    # A data da aprovação decide o mês (S3-P6): confirmar em setembro não muda o agosto.
    assert (linha["estado"], linha["aprovada_em"]) == ("contato_confirmado", DATA_DA_ACAO)
    assert linha["texto_aprovado"] == card["corpo"]["mensagem"]["texto"]
    assert efeitos.reviews.entradas == [
        {
            "cliente_pseudo": CLIENTE,
            "mensagem_id": "msg-c1",
            "card_id": "c1",
            "seller_id": SELLER,
            "correlacao": "c-20-3",
        }
    ]


def test_confirmar_sem_linha_anterior_conta_no_mes_da_acao() -> None:
    """Card aprovado sem linha gravada: conta no mês da Data_Referencia da ação (premissa
    RA-P5, falha para o lado de não preparar outra mensagem)."""
    efeitos = _efeitos(liberados=[])
    _agir(efeitos, card_da_reativacao("c1", CLIENTE, estado="aprovada"), "confirmar_reativacao")
    assert efeitos.mensagens.linhas["c1"]["aprovada_em"] == DATA_DA_ACAO
    # RA-P4: confirmar lê a política só para marcar o log; sem Opt_In, não recusa.
    assert efeitos.politica.leituras == [CLIENTE]


def test_confirmar_depois_do_opt_out_marca_o_log_e_nao_recusa() -> None:
    """X4 da revisão de segurança: o contato confirmado depois de um opt-out fica marcado em
    ``acao_registrada`` (``contato_apos_opt_out``). A confirmação continua aceita (RA-P4)."""
    efeitos = _efeitos()
    _agir(efeitos, card_da_reativacao("c1", CLIENTE), "aprovar")
    _agir(efeitos, card_da_reativacao("c2", CLIENTE), "registrar_pedido_opt_out")
    resultado = _agir(
        efeitos, card_da_reativacao("c1", CLIENTE, estado="aprovada"), "confirmar_reativacao"
    )
    assert resultado.recusa is None
    assert resultado.detalhes_log["contato_apos_opt_out"] is True
    assert efeitos.mensagens.linhas["c1"]["estado"] == "contato_confirmado"
    assert [e["mensagem_id"] for e in efeitos.reviews.entradas] == ["msg-c1"]


# -------------------------------------------------------------------------------- opt-out
def test_pedido_de_opt_out_grava_origem_cliente_e_rejeita_a_mensagem() -> None:
    """Req 21.4, 21.8: grava ``opt_out`` com ``origem = cliente`` e o seller como responsável."""
    efeitos = _efeitos()
    resultado = _agir(efeitos, card_da_reativacao("c1", CLIENTE), "registrar_pedido_opt_out")
    assert resultado.detalhes_log == {"mensagem_id": "msg-c1", "opt_out_origem": "cliente"}
    assert efeitos.opt_out.linhas == [
        {"cliente_pseudo": CLIENTE, "ts": INSTANTE, "origem": "cliente", "responsavel": SELLER}
    ]
    assert efeitos.mensagens.linhas["c1"]["estado"] == "rejeitada"


def test_opt_out_de_mensagem_aprovada_anula_o_texto_aprovado() -> None:
    """X3 da revisão de segurança (minimização): a linha que vai a ``rejeitada`` perde o texto."""
    efeitos = _efeitos()
    _agir(efeitos, card_da_reativacao("c1", CLIENTE), "aprovar")
    assert efeitos.mensagens.linhas["c1"]["texto_aprovado"] is not None
    aprovado = card_da_reativacao("c1", CLIENTE, estado="aprovada")
    _agir(efeitos, aprovado, "registrar_pedido_opt_out")
    linha = efeitos.mensagens.linhas["c1"]
    assert (linha["estado"], linha["texto_aprovado"]) == ("rejeitada", None)


def test_depois_do_opt_out_outra_mensagem_do_cliente_e_recusada() -> None:
    """O opt-out revoga o Opt_In: nenhuma sugestão nova é aprovada nem editada."""
    efeitos = _efeitos()
    _agir(efeitos, card_da_reativacao("c1", CLIENTE), "registrar_pedido_opt_out")
    for acao, payload in (("aprovar", PayloadAcao()), ("editar", PayloadAcao(TEXTO_LIMPO))):
        resultado = _agir(efeitos, card_da_reativacao("c2", CLIENTE), acao, payload)
        assert resultado.recusa == "contato_bloqueado"
        assert resultado.detalhes_log["contato_bloqueio"] == "opt_out"
    assert "c2" not in efeitos.mensagens.linhas


# ------------------------------------------------------------------------- contato bloqueado
@pytest.mark.parametrize(
    ("politica", "bloqueio"),
    [
        (None, "sem_opt_in"),
        ({"opt_in": True, "opt_in_validade": date(2018, 8, 20)}, "sem_opt_in"),
        ({"opt_in": True, "opt_in_validade": None}, "sem_opt_in"),
        ({"opt_in": False, "opt_in_validade": date(2019, 1, 1)}, "sem_opt_in"),
        ({"opt_in": False, "opt_in_validade": None, "opt_out": True}, "opt_out"),
        (
            {"opt_in": True, "opt_in_validade": date(2019, 1, 1), "reclamacao_em_aberto": True},
            "reclamacao_em_aberto",
        ),
    ],
)
@pytest.mark.parametrize("acao", ["aprovar", "editar"])
def test_contato_bloqueado_recusa_e_nao_grava(
    politica: dict[str, Any] | None, bloqueio: str, acao: str
) -> None:
    efeitos = _efeitos(liberados=[])
    if politica is not None:
        efeitos.politica.linhas[CLIENTE] = politica
    payload = PayloadAcao(TEXTO_LIMPO) if acao == "editar" else PayloadAcao()
    resultado = _agir(efeitos, card_da_reativacao("c1", CLIENTE), acao, payload)
    assert resultado.recusa == "contato_bloqueado"
    assert resultado.detalhes_log == {"mensagem_id": "msg-c1", "contato_bloqueio": bloqueio}
    _nada_gravado(efeitos)


def test_opt_in_valido_ate_o_proprio_dia() -> None:
    efeitos = _efeitos(liberados=[])
    efeitos.politica.liberar(CLIENTE, validade=DATA_DA_ACAO)
    assert _agir(efeitos, card_da_reativacao("c1", CLIENTE), "aprovar").recusa is None


def test_bloqueio_de_contato_regras_puras() -> None:
    validade = {"opt_in": True, "opt_in_validade": "2018-08-21T00:00:00"}
    assert ac.bloqueio_de_contato([validade], DATA_DA_ACAO) is None
    assert ac.bloqueio_de_contato([], DATA_DA_ACAO) == "sem_opt_in"
    assert ac.bloqueio_de_contato([{**validade, "opt_in_validade": "x"}], DATA_DA_ACAO) == (
        "sem_opt_in"
    )
    assert ac.bloqueio_de_contato([{**validade, "opt_out": True}], DATA_DA_ACAO) == "opt_out"
    assert ac.verificar_contato(_efeitos().politica, "maria@exemplo.com", DATA_DA_ACAO) == (
        "sem_opt_in"
    )


# --------------------------------------------------------------------------- Grupo_Controle
def _estado_de(acao: str) -> str:
    return "aprovada" if acao == "confirmar_reativacao" else "sugerida"


def _payload_de(acao: str) -> PayloadAcao:
    return PayloadAcao(TEXTO_LIMPO) if acao == "editar" else PayloadAcao()


@pytest.mark.parametrize("acao", ["aprovar", "editar", "rejeitar", "confirmar_reativacao"])
def test_controle_tem_o_mesmo_efeito_do_tratamento_sem_opt_in(acao: str) -> None:
    """R-16, Req 22.11, RA-P6 (X1 da revisão de segurança): a resposta não revela o grupo. O
    controle tem a mesma recusa, ou o mesmo aceite, do tratamento sem Opt_In, e nada é gravado
    para ele, nem linha de mensagem nem log do Reviews. Só o evento interno de contaminação."""
    card = card_da_reativacao("c1", CLIENTE, estado=_estado_de(acao))
    tratamento = _efeitos(liberados=[])
    no_tratamento = _agir(tratamento, card, acao, _payload_de(acao))
    controle = _efeitos(liberados=[], controle=[CLIENTE])
    no_controle = _agir(controle, card, acao, _payload_de(acao))
    assert (no_controle.recusa, no_controle.texto_reprovado) == (
        no_tratamento.recusa,
        no_tratamento.texto_reprovado,
    )
    recusada = acao in {"aprovar", "editar"}
    assert no_controle.recusa == ("contato_bloqueado" if recusada else None)
    if not recusada:
        assert no_controle.detalhes_log == no_tratamento.detalhes_log
    _nada_gravado(controle)
    assert controle.contaminacao.entradas == [
        {
            "cliente_pseudo": CLIENTE,
            "mensagem_id": "msg-c1",
            "card_id": "c1",
            "seller_id": SELLER,
            "acao": acao,
            "recusada": recusada,
            "correlacao": "c-20-3",
        }
    ]
    assert tratamento.contaminacao.entradas == []


@pytest.mark.parametrize("acao", ["aprovar", "editar", "rejeitar", "confirmar_reativacao"])
def test_controle_com_opt_in_valido_tambem_nao_ganha_mensagem(acao: str) -> None:
    """Com Opt_In válido o controle continua sem linha e sem log do Reviews (Req 22.11)."""
    efeitos = _efeitos(controle=[CLIENTE])
    card = card_da_reativacao("c1", CLIENTE, estado=_estado_de(acao))
    resultado = _agir(efeitos, card, acao, _payload_de(acao))
    assert resultado.recusa == ("contato_bloqueado" if acao in {"aprovar", "editar"} else None)
    _nada_gravado(efeitos)
    assert [e["acao"] for e in efeitos.contaminacao.entradas] == [acao]


def test_opt_out_do_cliente_do_controle_grava_so_o_opt_out() -> None:
    efeitos = _efeitos(controle=[CLIENTE])
    _agir(efeitos, card_da_reativacao("c1", CLIENTE), "registrar_pedido_opt_out")
    assert [r["cliente_pseudo"] for r in efeitos.opt_out.linhas] == [CLIENTE]
    assert efeitos.mensagens.linhas == {}
    assert efeitos.contaminacao.entradas == []  # o opt-out é direito do cliente, não contamina


def test_registro_de_contaminacao_no_log() -> None:
    repo = RepositorioLogEmMemoria()
    registro = ac.RegistroContaminacaoNoLog(LogEstruturado(repo, relogio=lambda: INSTANTE))
    registro.grupo_controle_contaminado(
        cliente_pseudo=CLIENTE,
        mensagem_id="a" * 32,
        card_id="card-reativacao-0001",
        seller_id=SELLER,
        acao="rejeitar",
        recusada=False,
        correlacao="c-1",
    )
    (entrada,) = repo.consultar()
    assert (entrada.agente, entrada.evento, entrada.correlacao) == (
        "reativacao",
        "grupo_controle_contaminado",
        "c-1",
    )
    assert entrada.detalhes == {
        "cliente_pseudo": CLIENTE,
        "mensagem_id": "a" * 32,
        "card_id": "card-reativacao-0001",
        "seller_id": SELLER,
        "acao": "rejeitar",
        "recusada": False,
    }


# -------------------------------------------------------------------------- Card incoerente
@pytest.mark.parametrize(
    "ajuste",
    [
        lambda c: c.update(tipo="review_caso"),
        lambda c: c["corpo"].update(cliente_pseudo="cliente@exemplo.com"),
        lambda c: c.update(data_referencia="20/08/2018"),
        lambda c: c["corpo"].pop("mensagem_id"),
    ],
)
def test_card_incoerente_falha_fechado_sem_vazar_dado(ajuste: Any) -> None:
    efeitos = _efeitos()
    card = card_da_reativacao("c1", CLIENTE)
    ajuste(card)
    with pytest.raises(ac.ErroAcaoReativacao) as erro:
        _agir(efeitos, card, "aprovar")
    assert "@" not in str(erro.value) and "20/08" not in str(erro.value)
    _nada_gravado(efeitos)


def test_acao_sem_efeito_na_reativacao_falha_fechado() -> None:
    with pytest.raises(ac.ErroAcaoReativacao):
        _agir(_efeitos(), card_da_reativacao("c1", CLIENTE), "seguir")


# --------------------------------------------------------------------------- log do Reviews
def test_registro_no_log_do_reviews() -> None:
    repo = RepositorioLogEmMemoria()
    registro = ac.RegistroNoLogDoReviews(LogEstruturado(repo, relogio=lambda: INSTANTE))
    registro.reativacao_confirmada(
        cliente_pseudo=CLIENTE,
        mensagem_id="a" * 32,
        card_id="card-reativacao-0001",
        seller_id=SELLER,
        correlacao="c-1",
    )
    (entrada,) = repo.consultar()
    assert (entrada.agente, entrada.evento, entrada.correlacao) == (
        "reviews_alertas",
        "reativacao_confirmada",
        "c-1",
    )
    assert entrada.detalhes == {
        "cliente_pseudo": CLIENTE,
        "mensagem_id": "a" * 32,  # identificador do contrato, não segredo
        "card_id": "card-reativacao-0001",
        "seller_id": SELLER,
        "origem": "reativacao_mensagem",
    }


# ----------------------------------------------------------------- limite mensal do S3 (R-17)
def test_contador_do_s3_sobre_a_tabela_conta_aprovada_e_confirmada_no_mes() -> None:
    """Ex 19.4 e 19.13: ``aprovada`` e ``contato_confirmado`` contam; 31/jan não bloqueia 01/fev."""
    efeitos = _efeitos(liberados=[pseudo(1), pseudo(2), pseudo(3)])
    datas = iter([date(2018, 1, 31), date(2018, 2, 1), date(2018, 2, 1), date(2018, 2, 1)])
    deps = replace(efeitos.dependencias, data_referencia=lambda: next(datas))
    ac.executar_acao(deps, Contexto(card_da_reativacao("c1", pseudo(1)), "aprovar"))
    ac.executar_acao(deps, Contexto(card_da_reativacao("c2", pseudo(2)), "aprovar"))
    ac.executar_acao(
        deps,
        Contexto(card_da_reativacao("c2", pseudo(2), estado="aprovada"), "confirmar_reativacao"),
    )
    ac.executar_acao(deps, Contexto(card_da_reativacao("c3", pseudo(3)), "rejeitar"))
    contador = ContadorMensagensPorFuncao(efeitos.mensagens.aprovadas_entre)
    clientes = {pseudo(1), pseudo(2), pseudo(3)}
    fevereiro = date(2018, 2, 1)
    assert contar_no_mes(
        contador.mensagens(clientes, inicio=fevereiro, fim=fevereiro), data_referencia=fevereiro
    ) == {pseudo(2): 1}
    janeiro = date(2018, 1, 31)
    assert contar_no_mes(
        contador.mensagens(clientes, inicio=janeiro.replace(day=1), fim=janeiro),
        data_referencia=janeiro,
    ) == {pseudo(1): 1}


def test_contador_por_funcao_nao_filtra_e_estado_desconhecido_falha_fechado() -> None:
    linhas = [(pseudo(1), "desconhecido", date(2018, 2, 1))]
    contador = ContadorMensagensPorFuncao(lambda clientes, *, inicio, fim: linhas)
    with pytest.raises(ErroAgendador):
        contar_no_mes(
            contador.mensagens({pseudo(1)}, inicio=date(2018, 2, 1), fim=date(2018, 2, 1)),
            data_referencia=date(2018, 2, 1),
        )


# -------------------------------------------------------------------------- sem envio (N3)
def test_o_modulo_nao_tem_caminho_de_envio_ao_cliente() -> None:
    """Req 19.11, 48.9: nenhum nome do módulo descreve envio, lote ou escrita de preço."""
    nomes = [n for n, _ in inspect.getmembers(ac)] + [
        n for _, c in inspect.getmembers(ac, inspect.isclass) for n in vars(c)
    ]
    assert [n for n in nomes if _classificar_nome(n)] == []
