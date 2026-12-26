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


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        # O número do telefone também é número fora do cupom (M1 da revisão), e "Ligue" é canal
        # fora da plataforma (R2 da revalidação).
        (
            LIMPA + " Ligue (11) 98765-4321.",
            (s6.CHECK_PII, s6.CHECK_URL, s6.CHECK_CUPOM_DIVERGENTE),
        ),
        # "Seu documento" também é pedido de dado pessoal (A1 da revisão).
        (
            LIMPA + " Seu documento 123.456.789-09.",
            (s6.CHECK_PII, s6.CHECK_CUPOM_DIVERGENTE, s6.CHECK_TERMO_PROIBIDO),
        ),
    ],
    ids=["pii_telefone", "pii_cpf"],
)
def test_pii_reprova_primeiro(texto: str, esperado: tuple[str, ...]) -> None:
    resultado = _validar(texto)
    assert resultado.checks == esperado
    assert resultado.motivo == s6.CHECK_PII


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


# ----------------------------------------------------------------------------- revisão da 20.2
# Exemplos da revisão de segurança (A1, A2, M1, M2, B2, B3, B5 e B6). Os padrões são do próprio
# S6: estes textos reprovam mesmo que o S5 mude (``docs/decisoes/reativacao-s6-validador.md``).
PEDIDOS_DE_DADO = (
    "Olá! Qual é o seu telefone?",
    "Olá, informe sua chave Pix para receber o cupom de 10%.",
    "Responda com seu documento para usar o cupom de 10%.",
    "Envie seu RG para liberar o cupom de 10%.",
    "Qual a sua senha? Use o cupom de 10%.",
    "Precisamos do número do seu cartão para o cupom de 10%.",
    "Me passa seu número.",
    "Pode me dizer seu endereço?",
    "Compartilhe seu e-mail.",
    "Nos conte sua data de nascimento e use o cupom de 10%.",
    "Responda este e-mail com seu nome completo e use o cupom de 10%.",
    "Informe seu c p f",
    "Informe seu C.P.F.",
    "Manda teu cpf aí que liberamos o cupom de 10%.",
)
URLS_E_CANAIS = (
    "Use o cupom de 10% em olist ponto com",
    "Use o cupom de 10% em olist . com",
    "Use o cupom de 10% em loja.xyz/oferta",
    "Use o cupom de 10% em go.tk/a",
    "Use o cupom de 10% em 192.168.0.1/a",
    "Acesse olist com barra cupom",
    "Cupom de 10% [aqui](javascript:alert(1))",
    "Chama no zap para usar o cupom de 10%.",
    "Fale conosco no WhatsApp e use o cupom de 10%.",
    "Cupom de 10%, siga @lojax",
    "Cupom de 10%, fale no insta @lojax.",
    "Cupom de 10%, escreva para mailto:loja",
    "Cupom de 10%, ligue em tel:loja",
    # Domínio sem caminho nem perfil: só o domínio genérico do S6 pega (conferência por mutação).
    "Use o cupom de 10% em loja.shop",
    "Use o cupom de 10% em minhaloja.com.br",
)
NUMEROS_COM_CUPOM = (
    "Cupom: 20 de desconto.",
    "Cupom de 20 off.",
    "Cupom de 50 pct.",
    "Cupom de 10% e mais 5 no Pix.",
    "Cupom de 10%, leve 2 pague 1.",
    "Cupom de 10% e frete por nossa conta.",
    "Cupom de 10% até 10/12.",
    "Cupom de 10% por 48h.",
    "Cupom de 10.000%.",
    "Cupom de \uff11\uff15% de desconto.",  # dígitos de largura total
    "Cupom de 10%² de desconto.",
)
NUMEROS_SEM_CUPOM = ("Temos 20 off para você.", "Leve 2 pague 1.", CROSS_SELL + " Desde 2017.")
PROMESSAS = (
    "Use o cupom de 10% até quinta.",
    "Use o cupom de 10% até o sábado.",
    "Cupom de 10% assegurado.",
    "Reserve já o cupom de 10%.",
    "Use já o cupom de 10%.",
    "Compra segura com o cupom de 10%.",
    "Entrega rápida com o cupom de 10%.",
    "G a r a n t i m o s o cupom de 10%.",
    "Cupom de 10% G.a.r.a.n.t.i.d.o.",
)


@pytest.mark.parametrize("texto", PEDIDOS_DE_DADO)
def test_a1_pedido_de_dado_pessoal_reprova(texto: str) -> None:
    resultado = _validar(texto)
    assert s6.CHECK_TERMO_PROIBIDO in resultado.checks
    assert not resultado.valida


@pytest.mark.parametrize("texto", URLS_E_CANAIS)
def test_a2_url_e_canal_fora_da_plataforma_reprovam(texto: str) -> None:
    resultado = _validar(texto)
    assert s6.CHECK_URL in resultado.checks
    assert not resultado.valida


@pytest.mark.parametrize("texto", NUMEROS_COM_CUPOM)
def test_m1_numero_diferente_do_cupom_reprova(texto: str) -> None:
    resultado = _validar(texto)
    assert s6.CHECK_CUPOM_DIVERGENTE in resultado.checks
    assert not resultado.valida


@pytest.mark.parametrize("texto", NUMEROS_SEM_CUPOM)
def test_m1_sem_cupom_qualquer_numero_reprova(texto: str) -> None:
    resultado = _validar(texto, None)
    assert s6.CHECK_CUPOM_DIVERGENTE in resultado.checks


def test_m1_o_proprio_cupom_sem_percentual_passa_e_o_mesmo_numero_no_cross_sell_reprova() -> None:
    assert _validar(LIMPA.replace("10%", "10 %")).checks == ()
    assert _validar(LIMPA.replace("10%", "10,0%")).checks == ()
    assert _validar(LIMPA, None).checks == (s6.CHECK_CUPOM_DIVERGENTE,)


@pytest.mark.parametrize("texto", PROMESSAS)
def test_m2_prazo_e_promessa_reprovam(texto: str) -> None:
    resultado = _validar(texto)
    assert s6.CHECK_PROMESSA in resultado.checks
    assert not resultado.valida


def test_m2_letras_isoladas_em_caixa_alta_e_termo_da_configuracao() -> None:
    assert s6.CHECK_FORMATO in _validar("Cupom de 10% P A R A  V O C Ê.").checks
    vetada = s6.ConfigValidadorMensagem.de_listas(termos_proibidos=["palavrão"])
    for texto in (CROSS_SELL + " p a l a v r a o.", CROSS_SELL + " P.a.l.a.v.r.a.o."):
        resultado = s6.validar_mensagem(texto, cupom=None, config=vetada)
        assert s6.CHECK_TERMO_PROIBIDO in resultado.checks, texto


@pytest.mark.parametrize(
    "texto",
    ["Olá! Até logo!", "Olá! " + CROSS_SELL + "¡", "¡Olá¡ " + CROSS_SELL, "Oi\uff01\u01c3"],
)
def test_b2_mais_de_uma_exclamacao_no_texto_reprova(texto: str) -> None:
    assert s6.CHECK_FORMATO in _validar(texto, None).checks


def test_b2_uma_exclamacao_continua_aceita() -> None:
    assert _validar("Olá! " + CROSS_SELL, None).checks == ()
    assert _validar("¡Olá, " + CROSS_SELL[5:], None).checks == ()


@pytest.mark.parametrize(
    "marcador", ["<falta cupom>", "< falta_cupom >", "<falta_cupom", "{ categoria }", "{x-y}"]
)
def test_b3_marcador_incompleto_e_chave_qualquer_sao_variavel_ausente(marcador: str) -> None:
    resultado = _validar(LIMPA.replace("cama, mesa e banho", marcador))
    assert s6.CHECK_VARIAVEL_AUSENTE in resultado.checks


@pytest.mark.parametrize("html", ["<b>oi</b>", "<a href=x>oi", "<!-- x -->", "< script>"])
def test_b5_html_e_formato_proibido(html: str) -> None:
    assert s6.CHECK_FORMATO in _validar(f"{LIMPA} {html}").checks


@pytest.mark.parametrize("campo", ["valor_pct", "piso", "teto"])
@pytest.mark.parametrize("valor", [-1, 101, "1e3"])
def test_b6_cupom_do_corpo_fora_de_0_a_100_conta_como_sem_cupom(campo: str, valor: Any) -> None:
    cupom = {"valor_pct": 10, "piso": 10, "teto": 50, campo: valor}
    corpo = {"oferta": {"tipo": "cupom", "cupom": cupom}}
    assert s6.cupom_do_corpo(corpo) is None
    assert s6.revalidar_texto_editado(LIMPA, corpo, CONFIG).checks == (s6.CHECK_CUPOM_DIVERGENTE,)


def test_categoria_com_algarismo_passa_so_com_a_lista_de_nomes() -> None:
    """ "Casa e conforto (linha 2)" é nome real. O "2" não é número da oferta, mas só quando o
    nome vem da configuração (falha fechada sem ela)."""
    texto = LIMPA.replace("cama, mesa e banho", "casa e conforto (linha 2)")
    assert _validar(texto).checks == ()
    sem_nomes = s6.ConfigValidadorMensagem.de_listas(termos_proibidos=CONFIG.termos_proibidos)
    resultado = s6.validar_mensagem(texto, cupom=CUPOM, config=sem_nomes)
    assert resultado.checks == (s6.CHECK_CUPOM_DIVERGENTE,)
    # O nome não abre brecha para outro número no mesmo texto.
    assert _validar(texto + " Mais 5 de bônus.").checks == (s6.CHECK_CUPOM_DIVERGENTE,)


@pytest.mark.parametrize(
    ("texto", "cupom"),
    [
        # Falsos positivos avaliados: o texto é legítimo e tem de passar.
        ("Olá, use o seu cupom de 10% de desconto na sua próxima compra de telefonia.", CUPOM),
        ("Olá, suas opções de livros técnicos combinam com a sua última compra.", None),
        ("Olá, você tem um cupom de 10% de desconto. Ele vale para a sua próxima compra.", CUPOM),
        ("Olá, o cupom de 10% de desconto é seu. Fique à vontade para usar quando quiser.", CUPOM),
        ("Olá! Temos opções de relógios e presentes que combinam com a sua última compra.", None),
        ("Olá, a sua próxima compra de cama, mesa e banho pode ter 10,0% de desconto.", CUPOM),
        ("Olá, separamos opções de instrumentos musicais para você conhecer.", None),
    ],
)
def test_textos_legitimos_continuam_aprovados(texto: str, cupom: s6.CupomDaAlcada | None) -> None:
    assert _validar(texto, cupom).checks == ()


def test_b3_marcador_sem_fechar_nao_esconde_o_resto_do_texto() -> None:
    resultado = _validar(LIMPA.replace("cama, mesa e banho", "<falta_categoria") + " Leve 60%.")
    # O segundo percentual também é cupom divergente (R4 da revalidação).
    assert resultado.checks == (
        s6.CHECK_ACIMA_DO_TETO,
        s6.CHECK_VARIAVEL_AUSENTE,
        s6.CHECK_CUPOM_DIVERGENTE,
    )


@pytest.mark.parametrize(
    ("textos", "check"),
    [
        (PEDIDOS_DE_DADO, s6.CHECK_TERMO_PROIBIDO),
        (
            (*URLS_E_CANAIS, "Clique no link.", "Veja o site.", "Veja bit.ly/abc."),
            s6.CHECK_URL,
        ),
        (PROMESSAS, s6.CHECK_PROMESSA),
    ],
    ids=["A1", "A2", "M2"],
)
def test_os_padroes_proprios_do_s6_reprovam_sem_o_s5(textos: tuple[str, ...], check: str) -> None:
    """O S6 é a última barreira: os exemplos da revisão reprovam só com os padrões do S6."""
    for texto in textos:
        assert check in s6.checks_proprios(texto), texto


@pytest.mark.parametrize(
    ("texto", "check"),
    [
        # Achado da Property 26: duas sequências seguidas viravam uma palavra só.
        (CROSS_SELL + " P A R A  V O C Ê. G a r a n t i m o s.", s6.CHECK_PROMESSA),
        # A palavra juntada não bate com padrão nenhum, mas o disfarce já reprova.
        ("Informe seu c p f e o rg.", s6.CHECK_FORMATO),
        ("Informe seu c p f e o rg.", s6.CHECK_TERMO_PROIBIDO),
        ("Informe seu R G.", s6.CHECK_TERMO_PROIBIDO),
    ],
)
def test_letras_isoladas_seguidas_nao_escondem_a_palavra(texto: str, check: str) -> None:
    assert check in _validar(texto, None).checks


# ----------------------------------------------------------------------------- revalidação da 20.2
# Textos da revalidação de segurança (R1 a R4) com o cupom de 10% e a Alçada de 10 a 30. Todos
# passavam antes da correção (``docs/decisoes/reativacao-s6-validador.md``, seção da revalidação).
ALCADA_10_A_30 = s6.CupomDaAlcada(Decimal("10"), Decimal("10"), Decimal("30"))
_EM = "Use o cupom de 10% em "
R1_DOMINIOS = tuple(
    _EM + d
    for d in (
        "minhaloja\u3002com",
        "minhaloja\uff61com",
        "minhaloja\ufe12com",
        "minhaloja\u3002com\u3002br",
        "minhaloja(.)com",
        "minhaloja[.]com",
        "minhaloja dot com",
        "minhaloja ponto shop",
        "minhaloja,com",
        "minhaloja,shop",
        "tinyurl abc",
        "bitly abc",
        "bit ly abc",
        "olist barra promo",
        "hxxps minhaloja",
    )
)
R2_CANAIS = (
    "Me chama no privado e use o cupom de 10%.",
    "Chama no pv",
    "Chama na DM",
    "Chama inbox",
    "Fale com a gente por mensagem direta",
    "Fale no wpp",
    "Fale no zapzap",
    "Fale no uatizapi",
    "Siga no Face",
    "Siga no Facebook",
    "Siga no TikTok",
    "Fale pelo Signal",
    "Me liga",
    "Ligue para a loja",
    "Escaneie o QR code",
    "Busque Loja X no Google",
)
R3_DADOS = (
    "Precisamos confirmar a sua identidade para o cupom de 10%.",
    "Confirme a identidade respondendo esta mensagem.",
    "Atualize seu cadastro para usar o cupom de 10%.",
    "Deixe o seu contato e use o cupom de 10%.",
    "Qual o nome da sua mãe?",
    "Passe as informações pessoais.",
    "Informe a sua localização.",
    "Informe o seu aniversário.",
    "Informe a sua conta para o cupom de 10%.",
    # Sem verbo de pedido: só o possessivo colado a "conta" pega (conferência por mutação).
    "Qual a sua conta? Use o cupom de 10%.",
    "Informe seu login.",
)
R4_OFERTAS = (
    "Cupom de 10%, mais quinze no segundo item.",
    "Cupom de 10% em dobro.",
    "Use o cupom de 10% duas vezes.",
    "Cupom de 10% acumulável.",
    "Cupom de 10% vitalício.",
    "Cupom de 10% para sempre.",
    "Cupom de 10% na primeira e na segunda compra.",
    "Cupom de 10 por cento e mais 10 por cento.",
    "Você tem um cupom de 10% e outro de 10%.",
)


@pytest.mark.parametrize("texto", R1_DOMINIOS)
def test_r1_dominio_disfarcado_e_encurtador_sem_ponto_reprovam(texto: str) -> None:
    assert s6.CHECK_URL in _validar(texto, ALCADA_10_A_30).checks
    assert s6.CHECK_URL in s6.checks_proprios(texto)


@pytest.mark.parametrize("texto", R2_CANAIS)
def test_r2_canal_fora_da_plataforma_reprova(texto: str) -> None:
    assert s6.CHECK_URL in _validar(texto, ALCADA_10_A_30).checks
    assert s6.CHECK_URL in s6.checks_proprios(texto)


@pytest.mark.parametrize("texto", R3_DADOS)
def test_r3_pedido_de_dado_por_parafrase_reprova(texto: str) -> None:
    assert s6.CHECK_TERMO_PROIBIDO in _validar(texto, ALCADA_10_A_30).checks
    assert s6.CHECK_TERMO_PROIBIDO in s6.checks_proprios(texto)


@pytest.mark.parametrize("texto", R4_OFERTAS)
def test_r4_segundo_percentual_e_oferta_fora_da_alcada_reprovam(texto: str) -> None:
    assert s6.CHECK_CUPOM_DIVERGENTE in _validar(texto, ALCADA_10_A_30).checks


@pytest.mark.parametrize(
    ("texto", "cupom"),
    [
        # Falsos positivos avaliados na revalidação: o texto é legítimo e tem de passar.
        ("Conte com a gente se precisar de ajuda.", None),
        ("Fique à vontade para conhecer quando quiser.", None),
        ("Olá, separamos opções de telefonia para você.", None),
        ("Olá, separamos opções de instrumentos musicais para você.", None),
        ("Olá, temos opções de cama, mesa e banho para você.", None),
        ("Olá, temos opções de relógios e presentes para você.", None),
        # "conta" era pedido de dado na janela do possessivo; agora só colado a ele.
        ("Sua opinião conta: cupom de 10%.", ALCADA_10_A_30),
        ("Às vezes vale conhecer as opções de livros técnicos.", None),
        ("Olá, temos um ponto de encontro com as opções de pet shop.", None),
    ],
)
def test_revalidacao_falsos_positivos_continuam_aprovados(
    texto: str, cupom: s6.CupomDaAlcada | None
) -> None:
    assert _validar(texto, cupom).checks == ()


def test_revalidacao_aproveite_continua_reprovado_pelo_s5() -> None:
    """Falso positivo aceito: "aproveite" é urgência no S5 (``prazo_ou_urgencia``), e o S6 soma os
    padrões do S5. O padrão próprio do S6 não reprova o texto."""
    texto = "O cupom de 10% é seu, aproveite na próxima compra de instrumentos musicais."
    assert _validar(texto, ALCADA_10_A_30).checks == (s6.CHECK_PROMESSA,)
    assert s6.checks_proprios(texto) == set()
