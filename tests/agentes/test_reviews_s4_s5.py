"""Reviews S4 Roteador_Risco e S5 Decisor_Escalonamento: exemplos do módulo (tarefa 15.3; Req 13.1
a 13.10, 20.4, 23.1, 48.3, 48.7, 48.10).

As Properties 16, 17, 18 e 47 são da tarefa 15.6 (qa-testes) e não são reivindicadas aqui. A suíte
roda em Modo_Simulado: sem rede, sem DuckDB, sem relógio de parede (o relógio do Barramento é
fixo) e com a Data_Referencia vinda do Envelope. Textos de cliente são fictícios.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from olist.agentes.reviews.s4_roteador_risco import (
    Classificacao,
    ErroRoteamento,
    LimiaresRoteamento,
    ResultadoRisco,
    rotear_risco,
)
from olist.agentes.reviews.s5_decisor_escalonamento import (
    ORDEM_MOTIVOS,
    TermosReviews,
    aplicar_escalonamento,
    decidir_escalonamento,
    normalizar,
)
from olist.nucleo.analise_humana import FilaAnaliseHumana, RepositorioAnaliseHumanaEmMemoria
from olist.nucleo.barramento import Barramento
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from olist.nucleo.orquestrador import Envelope
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria

RAIZ = Path(__file__).resolve().parents[2]
REF = date(2018, 8, 20)
AGORA = datetime(2018, 8, 20, 12, 0, tzinfo=UTC)
PSEUDO = "cp1_" + "ab12cd34" * 4
CASO = "caso-avaliacao-a1b2c3d4e5f60718293a4b5c6d7e8f90"


def _validador(arquivo: str) -> Draft202012Validator:
    esquema = json.loads((RAIZ / "contratos/subagentes" / arquivo).read_text("utf-8"))
    comum = json.loads((RAIZ / "contratos/comum.json").read_text("utf-8"))
    registro = Registry().with_resource("../comum.json", Resource.from_contents(comum))
    return Draft202012Validator(esquema, registry=registro)


V_S3 = _validador("reviews_alertas_s3_classificador.json")
V_S4 = _validador("reviews_alertas_s4_roteador_risco.json")
V_S5 = _validador("reviews_alertas_s5_decisor_escalonamento.json")


def _valido(validador: Draft202012Validator, saida: Mapping[str, Any]) -> None:
    erros = [e.message for e in validador.iter_errors(saida)]
    assert not erros, erros


def _config_roteamento() -> dict[str, Any]:
    texto = (RAIZ / "config/agentes/reviews_alertas.yaml").read_text("utf-8")
    return dict(yaml.safe_load(texto)["roteamento"])


def _config_termos() -> dict[str, list[str]]:
    texto = (RAIZ / "config/sinteticos.yaml").read_text("utf-8")
    return dict(yaml.safe_load(texto)["termos"])


def _limiares() -> LimiaresRoteamento:
    c = _config_roteamento()
    return LimiaresRoteamento.de_configuracao(
        score_limiar=c["score_limiar"],
        confianca_zera_score=c["confianca_zera_score"],
        limiar_duvida_confianca=c["limiar_duvida_confianca"],
    )


def _termos() -> TermosReviews:
    t = _config_termos()
    return TermosReviews.de_listas(critico=t["critico"], agressivo=t["agressivo"])


def _clf(**campos: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "motivo": "atraso",
        "sentimento": "negativo",
        "severidade": "media",
        "confianca_clf": 0.9,
        "contraditorio": False,
        "tom_agressivo": False,
        "observacao_curta": "Cliente reclama de atraso.",
        "origem": "ia",
    }
    base.update(campos)
    return base


def _risco(clf: Mapping[str, Any] | None, reclamacao: bool = False) -> ResultadoRisco:
    return rotear_risco(clf, reclamacao, _limiares())


def _decidir(
    clf: Mapping[str, Any] | None,
    texto: str = "O pedido não chegou.",
    *,
    reclamacao: bool = False,
    atendimento_aberto: bool = False,
) -> Any:
    return decidir_escalonamento(
        _risco(clf, reclamacao), texto, atendimento_aberto, _termos(), _limiares()
    )


# --- S4: score (Req 13.1 a 13.4) -------------------------------------------------------------


def test_limiares_vem_da_configuracao_e_nao_do_codigo() -> None:
    lim = _limiares()
    assert (lim.score_limiar, float(lim.confianca_zera_score)) == (2, 0.4)
    assert float(lim.limiar_duvida_confianca) == 0.6


@pytest.mark.parametrize(
    ("clf", "reclamacao", "score", "risco_alto"),
    [
        (_clf(severidade="alta"), False, 2, True),
        (_clf(motivo="atendimento", severidade="media"), False, 1, False),
        (_clf(motivo="atendimento", sentimento="neutro", severidade="media"), False, 0, False),
        (_clf(motivo="atendimento", severidade="media"), True, 2, True),
        (_clf(severidade="media"), True, 1, False),
        (_clf(severidade="alta"), True, 3, True),
        (_clf(motivo="atendimento", severidade="alta"), True, 4, True),
        (_clf(severidade="baixa"), False, 0, False),
    ],
)
def test_score_soma_as_regras_e_risco_alto_vale_com_dois_ou_mais(
    clf: dict[str, Any], reclamacao: bool, score: int, risco_alto: bool
) -> None:
    r = _risco(clf, reclamacao)
    assert (r.score, r.risco_alto) == (score, risco_alto)
    _valido(V_S4, r.como_dict())


def test_exemplo_do_requisito_baixa_elevada_com_reclamacao_soma_um_e_nao_atinge_o_limiar() -> None:
    """Req 13.1: o S3 eleva "baixa" a "media"; o ponto de reincidência soma 1."""
    r = _risco(_clf(severidade="media"), True)
    assert (r.score, r.risco_alto, r.pontos) == (1, False, ("reclamacao_anterior",))


def test_severidade_baixa_com_reclamacao_nao_conta_ponto_porque_a_final_e_baixa() -> None:
    r = _risco(_clf(severidade="baixa"), True)
    assert (r.score, r.pontos) == (0, ())


@pytest.mark.parametrize("confianca", [0.0, 0.2, 0.39, 0.3999])
def test_confianca_abaixo_de_0_4_mantem_o_score_em_zero(confianca: float) -> None:
    r = _risco(_clf(severidade="alta", confianca_clf=confianca), True)
    assert (r.score, r.risco_alto) == (0, False)
    assert r.pontos == ()
    assert r.pontos_anulados == ("severidade_alta", "reclamacao_anterior")


@pytest.mark.parametrize("confianca", [0.4, 0.41, 1.0])
def test_confianca_igual_ou_acima_do_limiar_conta_os_pontos(confianca: float) -> None:
    assert _risco(_clf(severidade="alta", confianca_clf=confianca)).score == 2


def test_classificacao_ausente_assume_severidade_baixa_e_score_zero() -> None:
    r = _risco(None, True)
    assert (r.score, r.risco_alto, r.severidade_final) == (0, False, "baixa")
    assert r.classificacao_ausente
    saida = r.como_dict()
    _valido(V_S4, saida)
    assert saida["classificacao"]["severidade"] == "baixa"


def test_o_limiar_do_score_e_lido_do_argumento() -> None:
    lim = LimiaresRoteamento.de_configuracao(
        score_limiar=3, confianca_zera_score=0.4, limiar_duvida_confianca=0.6
    )
    assert not rotear_risco(_clf(severidade="alta"), False, lim).risco_alto
    assert rotear_risco(_clf(severidade="alta"), True, lim).risco_alto


def test_decisao_do_score_traz_regra_valor_limiar_e_resultado() -> None:
    (item,) = _risco(_clf(severidade="alta")).decisoes
    assert item.como_dict() == {
        "regra": "score_risco",
        "valor": 2,
        "limiar": 2,
        "resultado": "risco_alto",
    }


def test_exemplos_do_contrato_do_s3_entram_no_s4_e_a_classificacao_e_repetida() -> None:
    exemplos = json.loads(
        (RAIZ / "contratos/subagentes/reviews_alertas_s3_classificador.json").read_text("utf-8")
    )["examples"]
    for exemplo in exemplos:
        _valido(V_S3, exemplo)
        r = rotear_risco(exemplo, False, _limiares())
        _valido(V_S4, r.como_dict())
        assert r.como_dict()["classificacao"] == exemplo


def test_classificacao_regra_proativa_nao_tem_duvida_nem_tom() -> None:
    clf = _clf(
        origem="regra_proativa",
        confianca_clf=1,
        severidade="alta",
        sentimento="neutro",
        observacao_curta="",
    )
    r = _decidir(clf, texto="")
    assert (r.escalar, r.motivo) == (True, "risco_alto")
    assert "duvida" not in r.causas


@pytest.mark.parametrize(
    "mudanca",
    [
        {"motivo": "outro"},
        {"severidade": "leve"},
        {"sentimento": "bravo"},
        {"confianca_clf": 1.5},
        {"confianca_clf": True},
        {"contraditorio": "nao"},
        {"origem": "humano"},
    ],
)
def test_classificacao_fora_do_contrato_levanta_erro(
    mudanca: dict[str, Any],
) -> None:
    with pytest.raises(ErroRoteamento):
        rotear_risco(_clf(**mudanca), False, _limiares())


def test_classificacao_com_campo_extra_ou_faltando_e_rejeitada() -> None:
    with pytest.raises(ErroRoteamento):
        Classificacao.de_mapeamento({**_clf(), "extra": 1})
    incompleta = _clf()
    del incompleta["tom_agressivo"]
    with pytest.raises(ErroRoteamento):
        Classificacao.de_mapeamento(incompleta)


# --- S5: escalonamento (Req 13.5 a 13.10) ----------------------------------------------------


def test_risco_alto_escala_com_motivo_risco_alto() -> None:
    r = _decidir(_clf(severidade="alta"))
    assert (r.escalar, r.motivo) == (True, "risco_alto")
    _valido(V_S5, r.como_dict())


def test_caso_sem_nenhuma_causa_nao_escala_e_motivo_e_nulo() -> None:
    r = _decidir(_clf(severidade="media"))
    assert r.como_dict() == {"escalar": False, "motivo": None, "encaminhar_juridico": False}
    assert r.causas == ()
    _valido(V_S5, r.como_dict())


@pytest.mark.parametrize("termo", ["fraude", "golpe", "procon", "advogado", "dano moral"])
def test_termo_critico_da_lista_escala_e_vai_ao_juridico(termo: str) -> None:
    r = _decidir(_clf(), f"Isso foi {termo}, pedido nunca chegou.")
    assert (r.escalar, r.motivo, r.encaminhar_juridico) == (True, "termo_critico", True)
    _valido(V_S5, r.como_dict())


def test_busca_de_termo_ignora_maiuscula_acento_e_espaco_repetido() -> None:
    assert _decidir(_clf(), "Vou acionar a JUSTICA").motivo == "termo_critico"
    assert _decidir(_clf(), "vou pedir  DANOS   MORAIS").motivo == "termo_critico"
    assert normalizar("  Ação\tJustiça ") == "acao justica"


def test_termo_so_casa_palavra_inteira() -> None:
    assert not _decidir(_clf(), "Os processos de entrega demoraram.").escalar
    assert not _decidir(_clf(), "Falaram em advogados.").escalar


def test_lista_de_termos_vem_do_argumento() -> None:
    termos = TermosReviews.de_listas(critico=["reembolso urgente"], agressivo=[])
    r = decidir_escalonamento(_risco(_clf()), "quero reembolso urgente", False, termos, _limiares())
    assert r.motivo == "termo_critico"
    r2 = decidir_escalonamento(_risco(_clf()), "fraude", False, termos, _limiares())
    assert not r2.escalar


def test_lista_com_termo_vazio_e_rejeitada() -> None:
    with pytest.raises(ValueError, match=r"termos\.critico"):
        TermosReviews.de_listas(critico=["  "], agressivo=[])


def test_atendimento_aberto_escala_com_motivo_atendimento_aberto() -> None:
    r = _decidir(_clf(), atendimento_aberto=True)
    assert (r.escalar, r.motivo) == (True, "atendimento_aberto")
    assert not r.encaminhar_juridico


# --- S5: dúvida (D-R1, Req 13.9, 48.7) -------------------------------------------------------


@pytest.mark.parametrize(
    ("clf", "duvida"),
    [
        (_clf(contraditorio=True, confianca_clf=0.59), True),
        (_clf(contraditorio=True, confianca_clf=0.9), True),
        (_clf(confianca_clf=0.59), True),
        (_clf(confianca_clf=0.3), True),
        (_clf(confianca_clf=0.6), False),
        (_clf(confianca_clf=0.61), False),
        (None, True),
    ],
)
def test_duvida_so_com_contraditorio_confianca_abaixo_de_0_6_ou_classificacao_ausente(
    clf: dict[str, Any] | None, duvida: bool
) -> None:
    r = _decidir(clf)
    assert ("duvida" in r.causas) is duvida
    assert r.escalar is duvida
    if duvida:
        assert r.motivo == "duvida"


def test_limiar_de_duvida_e_parametro_calibravel() -> None:
    lim = LimiaresRoteamento.de_configuracao(
        score_limiar=2, confianca_zera_score=0.4, limiar_duvida_confianca=0.8
    )
    r = decidir_escalonamento(
        rotear_risco(_clf(confianca_clf=0.7), False, lim), "ok", False, _termos(), lim
    )
    assert r.motivo == "duvida"


def test_decisao_de_duvida_traz_valor_e_limiar() -> None:
    itens = {i.regra: i for i in _decidir(_clf(confianca_clf=0.5)).decisoes}
    assert itens["duvida"].como_dict() == {
        "regra": "duvida",
        "valor": 0.5,
        "limiar": 0.6,
        "resultado": "duvida",
    }
    ausente = {i.regra: i for i in _decidir(None).decisoes}["duvida"]
    assert (ausente.valor, ausente.resultado) == (None, "classificacao_ausente")


# --- S5: tom severo e opt-out preventivo (D-R2, Req 13.7, 23.1) ------------------------------


def test_so_tom_agressivo_escala_com_tom_severo_e_nao_registra_opt_out() -> None:
    r = _decidir(_clf(tom_agressivo=True), "Quero uma resposta agora.")
    assert (r.escalar, r.motivo, r.opt_out_preventivo) == (True, "tom_severo", False)
    assert not r.encaminhar_juridico


def test_so_termo_agressivo_escala_com_tom_severo_e_nao_registra_opt_out() -> None:
    r = _decidir(_clf(tom_agressivo=False), "Isso é um absurdo.")
    assert (r.escalar, r.motivo, r.opt_out_preventivo) == (True, "tom_severo", False)


def test_tom_agressivo_e_termo_agressivo_juntos_registram_opt_out_e_vao_ao_juridico() -> None:
    r = _decidir(_clf(tom_agressivo=True), "Que vergonha, vocês são incompetentes.")
    assert (r.escalar, r.motivo) == (True, "tom_severo")
    assert r.opt_out_preventivo
    assert r.encaminhar_juridico
    _valido(V_S5, r.como_dict())


def test_nenhuma_das_duas_condicoes_nao_escala_por_tom() -> None:
    r = _decidir(_clf(tom_agressivo=False), "Gostaria de saber o status da entrega.")
    assert not r.escalar
    assert not r.opt_out_preventivo


def test_classificacao_ausente_com_termo_agressivo_escala_mas_nao_registra_opt_out() -> None:
    r = _decidir(None, "Que palhaçada")
    assert (r.motivo, r.opt_out_preventivo) == ("tom_severo", False)
    assert "duvida" in r.causas


# --- S5: precedência e Jurídico (Req 13.10) --------------------------------------------------


def test_com_varias_causas_o_motivo_segue_a_ordem_dos_criterios() -> None:
    r = _decidir(
        _clf(severidade="alta", tom_agressivo=True, confianca_clf=0.5),
        "fraude, que absurdo",
        atendimento_aberto=True,
    )
    assert r.causas == ORDEM_MOTIVOS
    assert r.motivo == "risco_alto"


@pytest.mark.parametrize(
    ("clf", "texto", "juridico"),
    [
        (_clf(severidade="alta"), "atrasou", True),
        (_clf(motivo="atendimento", severidade="media"), "sem resposta", False),
        (_clf(severidade="media"), "vou ao procon", True),
        (_clf(severidade="media", confianca_clf=0.5), "atrasou", False),
    ],
)
def test_reclamacao_grave_escalada_vai_ao_juridico(
    clf: dict[str, Any], texto: str, juridico: bool
) -> None:
    assert _decidir(clf, texto).encaminhar_juridico is juridico


def test_encaminhar_juridico_nunca_vale_sem_escalar() -> None:
    for clf in (_clf(), _clf(severidade="alta"), None):
        r = _decidir(clf, "texto qualquer")
        assert r.escalar or not r.encaminhar_juridico


def test_decisoes_registram_regra_valor_limiar_e_resultado_sem_repetir_o_texto() -> None:
    texto = "Que vergonha! Vou ao procon."
    r = _decidir(_clf(severidade="alta", tom_agressivo=True), texto)
    itens = [i.como_dict() for i in r.decisoes]
    assert {i["regra"] for i in itens} == {
        "score_risco",
        "duvida",
        "termo_critico",
        "tom_severo",
        "escalonamento",
        "opt_out_preventivo",
        "encaminhar_juridico",
    }
    for item in itens:
        assert set(item) == {"regra", "valor", "limiar", "resultado"}
    assert "vergonha" not in json.dumps(itens, ensure_ascii=False).lower()
    escalonamento = next(i for i in itens if i["regra"] == "escalonamento")
    assert escalonamento == {
        "regra": "escalonamento",
        "valor": "risco_alto",
        "limiar": None,
        "resultado": "escalar",
    }
    assert next(i for i in itens if i["regra"] == "score_risco")["valor"] == 2
    sem_causa = _decidir(_clf())
    assert next(i for i in sem_causa.decisoes if i.regra == "escalonamento").como_dict() == {
        "regra": "escalonamento",
        "valor": None,
        "limiar": None,
        "resultado": "nao_escalar",
    }


def test_confianca_baixa_registra_a_regra_que_zerou_o_score() -> None:
    r = _risco(_clf(severidade="alta", confianca_clf=0.3), True)
    assert [i.como_dict() for i in r.decisoes] == [
        {"regra": "confianca_zera_score", "valor": 0.3, "limiar": 0.4, "resultado": "score_zerado"},
        {"regra": "score_risco", "valor": 0, "limiar": 2, "resultado": "sem_risco_alto"},
    ]
    assert [i.regra for i in _risco(_clf(severidade="alta")).decisoes] == ["score_risco"]


def test_configuracao_real_do_roteamento_tem_as_tres_chaves_e_os_valores_padrao() -> None:
    c = _config_roteamento()
    assert set(c) == {"score_limiar", "confianca_zera_score", "limiar_duvida_confianca"}
    assert (c["score_limiar"], c["confianca_zera_score"], c["limiar_duvida_confianca"]) == (
        2,
        0.4,
        0.6,
    )


# --- Efeitos: sinal, Jurídico e opt-out (Req 13.10, 20.4, 23.1) ------------------------------


class FilaJuridicoFalsa:
    def __init__(self) -> None:
        self.itens: list[tuple[str, str]] = []

    def encaminhar(self, caso_id: str, motivo: str) -> None:
        self.itens.append((caso_id, motivo))


class OptOutFalso:
    def __init__(self) -> None:
        self.pseudonimos: list[str] = []

    def registrar(self, cliente_pseudo: str) -> None:
        self.pseudonimos.append(cliente_pseudo)


def _barramento() -> tuple[Barramento, LogEstruturado]:
    viva = ConfiguracaoViva(ServicoVersoes(RepositorioVersoesEmMemoria(), lambda: AGORA))
    viva.iniciar(carregar_conjunto(), "teste")
    log = LogEstruturado(RepositorioLogEmMemoria(), lambda: AGORA)
    fila = FilaAnaliseHumana(RepositorioAnaliseHumanaEmMemoria(), log, lambda: AGORA)
    return Barramento(viva, log, fila), log


def _envelope() -> Envelope:
    return Envelope(
        correlacao="c-s5-teste",
        evento="avaliacao_registrada",
        agente="reviews_alertas",
        seller_id="seller-1",
        data_referencia=REF,
        versao_config=1,
        modo_simulado=True,
        iniciado_em=AGORA,
    )


def _aplicar(
    resultado: Any,
) -> tuple[Any, list[dict[str, Any]], FilaJuridicoFalsa, OptOutFalso, Any]:
    barramento, log = _barramento()
    recebidos: list[dict[str, Any]] = []
    barramento.registrar_consumidor("reativacao", recebidos.append)
    fila, opt = FilaJuridicoFalsa(), OptOutFalso()
    efeitos = aplicar_escalonamento(
        resultado,
        cliente_pseudo=PSEUDO,
        caso_id=CASO,
        emitir_sinal=barramento.emissor_para(_envelope()),
        fila_juridico=fila,
        opt_out=opt,
    )
    return efeitos, recebidos, fila, opt, log


def test_escalonamento_emite_o_sinal_pelo_barramento_com_cliente_pseudo() -> None:
    resultado = _decidir(_clf(severidade="media"), "vou ao procon")
    efeitos, recebidos, fila, opt, _ = _aplicar(resultado)
    assert efeitos.sinal_emitido
    assert efeitos.resultado_sinal.status == "entregue"
    (sinal,) = recebidos
    assert sinal["tipo"] == "atendimento_recentemente_aberto"
    assert sinal["payload"] == {
        "cliente_pseudo": PSEUDO,
        "motivo": "termo_critico",
        "caso_id": CASO,
    }
    assert sinal["data_referencia"] == REF.isoformat()
    assert fila.itens == [(CASO, "termo_critico")]
    assert opt.pseudonimos == []


def test_caso_nao_escalado_nao_tem_nenhum_efeito() -> None:
    efeitos, recebidos, fila, opt, _ = _aplicar(_decidir(_clf(severidade="media")))
    assert not efeitos.sinal_emitido
    assert (recebidos, fila.itens, opt.pseudonimos) == ([], [], [])


def test_opt_out_preventivo_so_com_as_duas_condicoes() -> None:
    _, _, _, opt, _ = _aplicar(_decidir(_clf(tom_agressivo=True), "Isso é um absurdo"))
    assert opt.pseudonimos == [PSEUDO]
    for clf, texto in (
        (_clf(tom_agressivo=True), "pedido atrasado"),
        (_clf(), "Isso é um absurdo"),
    ):
        efeitos, recebidos, _, opt2, _ = _aplicar(_decidir(clf, texto))
        assert efeitos.sinal_emitido
        assert len(recebidos) == 1
        assert opt2.pseudonimos == []
        assert not efeitos.opt_out_registrado


@pytest.mark.parametrize(
    ("clf", "motivo_escalonamento"),
    [(_clf(severidade="alta"), "risco_alto"), (_clf(contraditorio=True), "duvida")],
)
def test_risco_alto_ou_duvida_escalam_mas_nao_emitem_o_sinal(
    clf: dict[str, Any], motivo_escalonamento: str
) -> None:
    """Req 20.4 cobre termo crítico, tom severo e atendimento aberto, só."""
    resultado = _decidir(clf)
    assert resultado.motivo == motivo_escalonamento
    efeitos, recebidos, _, _, _ = _aplicar(resultado)
    assert not efeitos.sinal_emitido
    assert efeitos.resultado_sinal is None
    assert recebidos == []


def test_com_risco_alto_e_causa_coberta_o_sinal_leva_o_motivo_coberto() -> None:
    resultado = _decidir(_clf(severidade="alta"), atendimento_aberto=True)
    assert resultado.motivo == "risco_alto"
    efeitos, recebidos, _, _, _ = _aplicar(resultado)
    assert efeitos.sinal_emitido
    assert recebidos[0]["payload"]["motivo"] == "atendimento_aberto"


def test_opt_out_continua_gravado_quando_o_sinal_levanta_excecao() -> None:
    def quebrado(_sinal: Mapping[str, Any]) -> Any:
        raise RuntimeError("falha simulada")

    opt = OptOutFalso()
    resultado = _decidir(_clf(tom_agressivo=True), "que vergonha")
    with pytest.raises(RuntimeError):
        aplicar_escalonamento(
            resultado,
            cliente_pseudo=PSEUDO,
            caso_id=CASO,
            emitir_sinal=quebrado,
            fila_juridico=FilaJuridicoFalsa(),
            opt_out=opt,
        )
    assert opt.pseudonimos == [PSEUDO]


def test_escalonamento_sem_juridico_nao_toca_a_fila_do_juridico() -> None:
    efeitos, _, fila, _, _ = _aplicar(_decidir(_clf(), atendimento_aberto=True))
    assert efeitos.sinal_emitido
    assert not efeitos.encaminhado_juridico
    assert fila.itens == []


def test_sinal_de_agente_desabilitado_ou_rejeitado_volta_no_resultado_sem_levantar() -> None:
    barramento, _ = _barramento()  # sem consumidor registrado
    resultado = _decidir(_clf(), atendimento_aberto=True)
    efeitos = aplicar_escalonamento(
        resultado,
        cliente_pseudo=PSEUDO,
        caso_id=CASO,
        emitir_sinal=barramento.emissor_para(_envelope()),
        fila_juridico=FilaJuridicoFalsa(),
        opt_out=OptOutFalso(),
    )
    assert efeitos.resultado_sinal.status == "sem_consumidor"


def test_pseudonimo_invalido_e_rejeitado_pelo_barramento_sem_vazar_no_log() -> None:
    barramento, log = _barramento()
    resultado = _decidir(_clf(), atendimento_aberto=True)
    efeitos = aplicar_escalonamento(
        resultado,
        cliente_pseudo="valor-sem-forma-de-pseudonimo",
        caso_id=CASO,
        emitir_sinal=barramento.emissor_para(_envelope()),
        fila_juridico=FilaJuridicoFalsa(),
        opt_out=OptOutFalso(),
    )
    assert efeitos.resultado_sinal.status == "rejeitado"
    assert "valor-sem-forma-de-pseudonimo" not in repr(log.reconstituir("c-s5-teste"))


def test_falha_do_opt_out_sobe_ao_chamador() -> None:
    class Quebrado:
        def registrar(self, cliente_pseudo: str) -> None:
            raise RuntimeError("falha simulada")

    resultado = _decidir(_clf(tom_agressivo=True), "que vergonha")
    with pytest.raises(RuntimeError):
        aplicar_escalonamento(
            resultado,
            cliente_pseudo=PSEUDO,
            caso_id=CASO,
            emitir_sinal=lambda _s: None,
            fila_juridico=FilaJuridicoFalsa(),
            opt_out=Quebrado(),
        )


def test_os_modulos_nao_usam_llm_relogio_nem_rede() -> None:
    for nome in ("s4_roteador_risco.py", "s5_decisor_escalonamento.py"):
        codigo = (RAIZ / "src/olist/agentes/reviews" / nome).read_text("utf-8")
        for proibido in ("olist.llm", "datetime.now", "date.today", "requests", "httpx", "socket"):
            assert proibido not in codigo, (nome, proibido)
