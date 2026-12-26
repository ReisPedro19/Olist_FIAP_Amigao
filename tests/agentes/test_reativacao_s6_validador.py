"""Reativação S6 Validador_Mensagem (tarefa 20.2; Req 19.8, 19.9, 43.10, 19.6, 19.7, 19.12; R-13).

Exemplos de cada check, da mensagem limpa aprovada (os seis templates reais preenchidos e a saída
do S5 em Modo_Simulado), do cupom divergente e da regra única para a mensagem do S5 e o texto
editado. A ligação com ``POST /v1/acoes`` está em ``tests/composicao/test_acoes_reativacao.py`` e
a propriedade em ``tests/propriedades/test_reativacao_s6_validador.py``. Sem rede, sem
credenciais e sem data atual.
"""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from olist.agentes.comum.templates import eh_de_reativacao
from olist.agentes.reativacao import s5_redator as s5
from olist.agentes.reativacao import s6_validador as s6
from olist.composicao.acoes import montar_config_validador_mensagem
from olist.composicao.reviews import montar_sinteticos
from olist.dados.categoria_canonica import ler_nomes
from olist.llm.adaptadores.simulado import AdaptadorSimulado
from olist.llm.gateway import GatewayLLM
from tests.geradores.redator_mensagem import (
    RAIZ,
    TEMPLATES_REAIS,
    config,
    oferta_cross_sell,
    oferta_cupom,
)

ESQUEMA_S6: dict[str, Any] = json.loads(
    (RAIZ / "contratos/subagentes/reativacao_s6_validador_mensagem.json").read_text("utf-8")
)
CONTRATO = Draft202012Validator(ESQUEMA_S6)
#: Termos ``proibido`` reais de ``config/sinteticos.yaml``.
CONFIG = montar_config_validador_mensagem(montar_sinteticos().termos)
#: Alçada sintética padrão (``sinteticos_cupom``): piso 10, teto 50, cupom no piso (D-A2).
CUPOM = s6.CupomDaAlcada(Decimal("10"), Decimal("10"), Decimal("50"))
LIMPA = (
    "Olá, você tem um cupom de 10% de desconto para usar na sua próxima compra de cama, mesa e "
    "banho."
)
TEMPLATES_DA_REATIVACAO = tuple(t for t in TEMPLATES_REAIS if eh_de_reativacao(t))
CROSS_SELL = "Olá, temos opções de utilidades domésticas que combinam com a sua última compra."


def _validar(texto: str, cupom: s6.CupomDaAlcada | None = CUPOM) -> s6.ResultadoValidacaoMensagem:
    resultado = s6.validar_mensagem(texto, cupom=cupom, config=CONFIG)
    assert CONTRATO.is_valid(resultado.como_dict())
    assert s6.validar_no_contrato(resultado.como_dict())
    return resultado


# ----------------------------------------------------------------------------- mensagem limpa
def test_mensagem_limpa_e_aprovada_sem_motivo() -> None:
    resultado = _validar(LIMPA)
    assert resultado.como_dict() == {
        "valida": True,
        "motivo": None,
        "mensagem": LIMPA,
        "caracteres": len(LIMPA),
        "checks": [],
    }
    assert resultado.validacao_do_card() == {"valida": True, "motivo": None}


def test_sao_seis_templates_da_reativacao_e_quatro_termos_proibidos() -> None:
    assert len(TEMPLATES_DA_REATIVACAO) == 6
    assert len(CONFIG.termos_proibidos) == 4


@pytest.mark.parametrize("template", TEMPLATES_DA_REATIVACAO, ids=lambda t: t.id)
def test_os_seis_templates_reais_preenchidos_passam(template: Any) -> None:
    texto = template.texto.replace("{categoria}", "cama, mesa e banho").replace("{cupom}", "10%")
    cupom = CUPOM if "_cupom_" in template.id else None
    assert _validar(texto, cupom).checks == ()


@pytest.mark.parametrize("canal", s5.CANAIS_REATIVACAO)
@pytest.mark.parametrize("oferta", [oferta_cross_sell(), oferta_cupom()], ids=["cross", "cupom"])
def test_a_saida_do_s5_em_modo_simulado_passa_no_s6(canal: str, oferta: Any) -> None:
    r5 = s5.redigir(
        GatewayLLM({"simulado": AdaptadorSimulado()}),
        config(),
        oferta=oferta,
        categoria_principal="cama_mesa_banho",
        canal=canal,
        templates=TEMPLATES_REAIS,
        nomes_categoria=ler_nomes(),
    )
    saida = r5.como_dict()
    assert saida is not None
    resultado = s6.validar_saida_do_s5(saida, oferta=oferta, config=CONFIG)
    assert (resultado.valida, resultado.checks) == (True, ())
    assert resultado.mensagem == saida["mensagem"]


def test_uma_exclamacao_passa_e_repetida_reprova() -> None:
    """Req 19.6 e Property 26: só "!" repetido reprova (S6-P5)."""
    assert _validar("Olá! " + CROSS_SELL, None).valida
    assert _validar("Olá!! " + CROSS_SELL, None).checks == (s6.CHECK_FORMATO,)
    assert _validar("Olá! ! " + CROSS_SELL, None).checks == (s6.CHECK_FORMATO,)


# ----------------------------------------------------------------------------- cada check
@pytest.mark.parametrize(
    ("texto", "check"),
    [
        pytest.param("a" * 301, s6.CHECK_EXCEDE_300, id="excede_300"),
        pytest.param(LIMPA.replace("10%", "60%"), s6.CHECK_ACIMA_DO_TETO, id="acima_do_teto"),
        pytest.param(LIMPA + " Ligue (11) 98765-4321.", s6.CHECK_PII, id="pii_telefone"),
        pytest.param(LIMPA + " Seu documento 123.456.789-09.", s6.CHECK_PII, id="pii_cpf"),
        pytest.param(LIMPA + " Veja https://loja.exemplo.", s6.CHECK_URL, id="url_https"),
        pytest.param(LIMPA + " Veja www.loja.", s6.CHECK_URL, id="url_www"),
        pytest.param(LIMPA + " Veja loja.com.", s6.CHECK_URL, id="url_dominio"),
        pytest.param(LIMPA + " Veja bit.ly/abc.", s6.CHECK_URL, id="url_encurtador"),
        pytest.param(LIMPA + " Clique no link.", s6.CHECK_URL, id="chamada_para_link"),
        pytest.param(
            LIMPA.replace("cama, mesa e banho", "<falta_categoria>"),
            s6.CHECK_VARIAVEL_AUSENTE,
            id="falta_x",
        ),
        pytest.param(
            LIMPA.replace("cama, mesa e banho", "{categoria}"),
            s6.CHECK_VARIAVEL_AUSENTE,
            id="chave_aberta",
        ),
        pytest.param(LIMPA.replace("10%", "15%"), s6.CHECK_CUPOM_DIVERGENTE, id="cupom_15"),
        pytest.param(LIMPA.replace("10%", "9,5%"), s6.CHECK_CUPOM_DIVERGENTE, id="cupom_9_5"),
        pytest.param(LIMPA + " Leve um brinde.", s6.CHECK_CUPOM_DIVERGENTE, id="brinde"),
        pytest.param(LIMPA.replace("10%", "dez por cento"), s6.CHECK_CUPOM_DIVERGENTE, id="ext"),
        pytest.param(LIMPA + " E mais R$ 20 off.", s6.CHECK_CUPOM_DIVERGENTE, id="reais"),
        pytest.param(LIMPA + " Volte a comprar.", s6.CHECK_PROMESSA, id="recompra"),
        pytest.param(LIMPA + " Satisfação garantida.", s6.CHECK_PROMESSA, id="garantia"),
        pytest.param(LIMPA + " Vale até amanhã.", s6.CHECK_PROMESSA, id="prazo"),
        pytest.param(LIMPA + " Economize muito.", s6.CHECK_PROMESSA, id="ganho"),
        pytest.param(LIMPA + " Informe o seu telefone.", s6.CHECK_TERMO_PROIBIDO, id="dado"),
        pytest.param(LIMPA + " Seu score subiu.", s6.CHECK_TERMO_PROIBIDO, id="jargao"),
        pytest.param(LIMPA + " Até logo 😀", s6.CHECK_FORMATO, id="emoji"),
        pytest.param(LIMPA + " Até\u200blogo.", s6.CHECK_FORMATO, id="invisivel"),
        pytest.param(LIMPA + " Até LOGO.", s6.CHECK_FORMATO, id="caixa_alta"),
        pytest.param(LIMPA + " Até logo!!", s6.CHECK_FORMATO, id="exclamacao_repetida"),
        pytest.param("   ", s6.CHECK_MENSAGEM_VAZIA, id="vazia"),
    ],
)
def test_cada_check_reprova_sozinho(texto: str, check: str) -> None:
    resultado = _validar(texto)
    assert resultado.checks == (check,)
    assert resultado.motivo == check
    assert resultado.valida is False
    assert resultado.mensagem == texto  # não reescreve


def test_email_reprova_como_pii_antes_do_dominio() -> None:
    resultado = _validar(LIMPA + " Escreva para ana@exemplo.com.")
    assert resultado.checks == (s6.CHECK_PII, s6.CHECK_URL)
    assert resultado.motivo == s6.CHECK_PII


@pytest.mark.parametrize("termo", CONFIG.termos_proibidos)
def test_os_termos_proibidos_dos_dados_sinteticos_reprovam(termo: str) -> None:
    assert not _validar(f"{CROSS_SELL} {termo}.", None).valida


def test_borda_de_300_caracteres() -> None:
    assert _validar("a" * 300, None).checks == ()
    assert _validar("a" * 301, None).checks == (s6.CHECK_EXCEDE_300,)
    # Code points, não bytes: "ç" conta um.
    assert _validar("ç" * 300, None).checks == ()


def test_motivo_e_o_primeiro_check_na_ordem_do_enum() -> None:
    texto = LIMPA.replace("10%", "60%") + " Escreva para ana@exemplo.com. Volte a comprar!!"
    resultado = _validar(texto)
    assert resultado.checks == (
        s6.CHECK_ACIMA_DO_TETO,
        s6.CHECK_PII,
        s6.CHECK_URL,
        s6.CHECK_PROMESSA,
        s6.CHECK_FORMATO,
    )
    assert resultado.motivo == s6.CHECK_ACIMA_DO_TETO
    assert resultado.validacao_do_card() == {"valida": False, "motivo": "acima_do_teto"}


# ----------------------------------------------------------------------------- cupom e oferta
def test_cupom_diferente_do_piso_reprova_mesmo_dentro_do_teto() -> None:
    """D-A2: o número do texto tem de ser o cupom do S4, que é o piso da Alçada."""
    assert _validar(LIMPA.replace("10%", "20%")).checks == (s6.CHECK_CUPOM_DIVERGENTE,)
    assert _validar(LIMPA.replace("10%", "10,0%")).checks == ()
    assert _validar(LIMPA.replace("10%", "10 %")).checks == ()


def test_alcada_justa_com_piso_igual_ao_teto_aceita_o_piso() -> None:
    justa = s6.CupomDaAlcada(Decimal("10"), Decimal("10"), Decimal("10"))
    assert _validar(LIMPA, justa).checks == ()
    assert _validar(LIMPA.replace("10%", "10,5%"), justa).checks == (s6.CHECK_ACIMA_DO_TETO,)


def test_as_73_categorias_nos_seis_templates_passam() -> None:
    """Nenhum nome de categoria real dispara um check (achado: "relógios e presentes")."""
    nomes = ler_nomes()
    for categoria in nomes:
        nome = s5.nome_da_categoria(categoria, nomes)
        assert nome is not None
        for t in TEMPLATES_DA_REATIVACAO:
            texto = t.texto.replace("{categoria}", nome).replace("{cupom}", "10%")
            cupom = CUPOM if "_cupom_" in t.id else None
            assert _validar(texto, cupom).checks == (), (categoria, t.id)


def test_oferta_com_valor_diferente_do_piso_reprova_o_proprio_valor() -> None:
    """Card incoerente com a D-A2 (valor 10, piso 5): nem o valor nem o piso passam."""
    incoerente = s6.CupomDaAlcada(Decimal("10"), Decimal("5"), Decimal("15"))
    assert _validar(LIMPA, incoerente).checks == (s6.CHECK_CUPOM_DIVERGENTE,)
    assert _validar(LIMPA.replace("10%", "5%"), incoerente).checks == (s6.CHECK_CUPOM_DIVERGENTE,)


def test_cross_sell_nao_cita_cupom_nem_percentual() -> None:
    assert _validar(CROSS_SELL, None).checks == ()
    assert _validar(CROSS_SELL + " Use o cupom.", None).checks == (s6.CHECK_CUPOM_DIVERGENTE,)
    assert _validar(CROSS_SELL + " Leve 10% off.", None).checks == (s6.CHECK_CUPOM_DIVERGENTE,)


def test_cupom_sem_numero_no_texto_passa() -> None:
    """O seller pode tirar o número: "um cupom de desconto" não oferece nada fora da Alçada."""
    assert _validar(LIMPA.replace("10% de ", ""), CUPOM).checks == ()


def test_cupom_do_s4_e_do_corpo() -> None:
    assert s6.cupom_do_s4(oferta_cross_sell()) is None
    assert s6.cupom_do_s4(oferta_cupom()) == CUPOM
    corpo = {"oferta": {"tipo": "cupom", "cupom": {"valor_pct": 10, "piso": 10.0, "teto": "50"}}}
    assert s6.cupom_do_corpo(corpo) == CUPOM


@pytest.mark.parametrize(
    "corpo",
    [
        None,
        {},
        {"oferta": None},
        {"oferta": {"tipo": "cross_sell", "cupom": None}},
        {"oferta": {"tipo": "cupom", "cupom": None}},
        {"oferta": {"tipo": "cupom", "cupom": {"valor_pct": 10, "piso": 10}}},
        {"oferta": {"tipo": "cupom", "cupom": {"valor_pct": True, "piso": 10, "teto": 50}}},
        {"oferta": {"tipo": "cupom", "cupom": {"valor_pct": "dez", "piso": 10, "teto": 50}}},
        {"oferta": {"tipo": "cupom", "cupom": {"valor_pct": "NaN", "piso": 10, "teto": 50}}},
    ],
)
def test_corpo_sem_cupom_legivel_falha_fechado(corpo: Any) -> None:
    assert s6.cupom_do_corpo(corpo) is None
    resultado = s6.revalidar_texto_editado(LIMPA, corpo, CONFIG)
    assert resultado.checks == (s6.CHECK_CUPOM_DIVERGENTE,)


# ----------------------------------------------------------------------------- regra única
@pytest.mark.parametrize(
    "texto",
    [LIMPA, LIMPA + " Volte a comprar.", LIMPA.replace("10%", "60%"), "a" * 301, CROSS_SELL],
)
def test_mensagem_do_s5_e_texto_editado_seguem_a_mesma_regra(texto: str) -> None:
    oferta = oferta_cupom()
    corpo = {"oferta": oferta.como_dict()}
    do_s5 = s6.validar_saida_do_s5(
        {"mensagem": texto, "faltantes": []}, oferta=oferta, config=CONFIG
    )
    editado = s6.revalidar_texto_editado(texto, corpo, CONFIG)
    assert do_s5 == editado


def test_faltantes_do_s5_reprovam_mesmo_sem_o_marcador_no_texto() -> None:
    saida = {"mensagem": LIMPA, "faltantes": ["<falta_categoria>"]}
    resultado = s6.validar_saida_do_s5(saida, oferta=oferta_cupom(), config=CONFIG)
    assert resultado.checks == (s6.CHECK_VARIAVEL_AUSENTE,)


def test_saida_do_s5_sem_mensagem_e_texto_que_nao_e_texto_levantam_sem_o_conteudo() -> None:
    with pytest.raises(s6.ErroValidadorMensagem):
        s6.validar_saida_do_s5({"faltantes": []}, oferta=oferta_cupom())
    with pytest.raises(s6.ErroValidadorMensagem) as erro:
        s6.validar_mensagem(123, cupom=None)  # type: ignore[arg-type]
    assert "123" not in str(erro.value)


def test_log_nao_leva_o_texto() -> None:
    texto = LIMPA + " Escreva para ana@exemplo.com."
    detalhes = _validar(texto).detalhes_log()
    assert detalhes == {
        "subagente": "validador_mensagem",
        "valida": False,
        "motivo": "pii",
        "checks": ["pii", "url_nao_autorizada"],
        "caracteres": len(texto),
    }
    assert "ana@" not in json.dumps(detalhes)


def test_termos_vem_da_configuracao_e_nao_do_modulo() -> None:
    texto = LIMPA + " Palavra vetada aqui."
    vetada = s6.ConfigValidadorMensagem.de_listas(termos_proibidos=["palavra vetada"])
    assert s6.validar_mensagem(texto, cupom=CUPOM).checks == ()
    assert s6.validar_mensagem(texto, cupom=CUPOM, config=vetada).checks == (
        s6.CHECK_TERMO_PROIBIDO,
    )


# ----------------------------------------------------------------------------- contrato
@pytest.mark.parametrize(
    "exemplo", ESQUEMA_S6["examples"], ids=lambda e: str(e["motivo"] or "valida")
)
def test_o_s6_reproduz_os_exemplos_do_contrato(exemplo: dict[str, Any]) -> None:
    cupom = CUPOM if "cupom" in exemplo["mensagem"] else None
    resultado = _validar(exemplo["mensagem"], cupom)
    esperado = {**exemplo, "checks": exemplo.get("checks", [])}
    assert resultado.como_dict() == esperado
