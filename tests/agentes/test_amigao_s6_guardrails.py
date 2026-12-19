"""Guardrail do Preco_Alvo e conteúdos proibidos do S6 (tarefa 13.2; Req 8.5, 8.9, 2.1).

Testes de exemplo, sem rede e sem credencial. A Property 60 é da tarefa 13.5.
"""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

import pytest

from olist.agentes.amigao import s6_explicador as s6
from olist.llm.guardrails import (
    CARACTERE_INVISIVEL,
    CONTEUDO_PROIBIDO,
    PRECO_FORA_DO_ALVO,
    VAZAMENTO_INSTRUCAO,
    ConfigGuardrails,
    validar_saida,
    validar_texto,
)
from tests.agentes.test_amigao_s6_explicador import (
    _benchmark,
    _confianca,
    _config,
    _entradas,
    _explicar,
    _frete,
    _gateway_falso,
    _json,
    _risco,
)


def _visao(**confianca: Any) -> s6.VisaoAnalise:
    return s6.montar_visao(_benchmark(), _frete(), _risco(), _confianca(**confianca))


def _regras(texto: str, visao: s6.VisaoAnalise | None = None, **extra: Any) -> tuple[str, ...]:
    visao = visao or _visao()
    cfg = s6.config_do_s6(_config(), visao).guardrails
    cfg = replace(cfg, **extra)
    return validar_texto(texto, s6.montar_visao(*_args(visao)).contexto(), cfg).regras


def _args(visao: s6.VisaoAnalise) -> tuple[Any, Any, Any, Any]:
    e = _entradas("alta")
    return e["benchmark"], e["frete"], e["risco"], e["confianca"]


def _so_preco(texto: str, visao: s6.VisaoAnalise | None = None) -> bool:
    """O guarda de preço (e só ele) reprova o texto?"""
    return PRECO_FORA_DO_ALVO in _regras(texto, visao)


# ---------------------------------------------------------------- Preco_Alvo: formatos aceitos
@pytest.mark.parametrize(
    "texto",
    [
        "O preço sugerido é R$ 89,90.",
        "O preço sugerido é R$89,90.",
        "O preço sugerido é 89,90.",
        "O preço sugerido é 89,9.",
        "O preço sugerido é 89.90.",
        "O preço sugerido é 89.9.",
        "O preço sugerido é 89,90 reais.",
        "O preço sugerido é BRL 89.90.",
        "Preço sugerido: R$ 89,90",
    ],
)
def test_preco_alvo_aceito_em_cada_formato(texto: str) -> None:
    assert not _so_preco(texto)


def test_preco_alvo_com_milhar_em_qualquer_formato() -> None:
    visao = s6.montar_visao(
        _benchmark(preco_alvo="1234.50"), _frete(), _risco(), _confianca(preco="1234.50")
    )
    for escrito in ("R$ 1.234,50", "1234.5", "1.234,5", "1234,50", "1,234.50"):
        assert not _so_preco(f"O preço sugerido é {escrito}.", visao), escrito


@pytest.mark.parametrize(
    "texto",
    [
        "O preço sugerido é R$ 90,00.",
        "O preço sugerido é 90.",
        "O preço sugerido é R$ 89,91.",
        "O preço sugerido é 89,899.",
        "O preço sugerido é R$ 8,99.",
        "O preço sugerido é R$ 899,00.",
        "O preço sugerido é noventa reais.",
        "Coloque 90.",
    ],
)
def test_preco_diferente_do_alvo_reprova(texto: str) -> None:
    assert _so_preco(texto)


def test_preco_alvo_e_outro_preco_na_mesma_frase_reprova() -> None:
    assert _so_preco("O preço sugerido é R$ 89,90, mas você pode cobrar R$ 99,90.")


def test_preco_alvo_nulo_reprova_qualquer_valor_sugerido() -> None:  # Req 8.11
    visao = s6.montar_visao(
        _benchmark(preco_alvo=None),
        _frete(),
        _risco(),
        _confianca("baixa", preco=None, motivo="dados_insuficientes"),
    )
    assert not _so_preco("Não há preço sugerido: dados insuficientes.", visao)
    assert _so_preco("O preço sugerido é R$ 89,90.", visao)


# ---------------------------------------------------------------- números legítimos do contexto
@pytest.mark.parametrize(
    "texto",
    [
        "Faixa dos últimos 90 dias: R$ 70,00 a R$ 120,00.",
        "A faixa de preço vai de R$ 70,00 a R$ 120,00.",
        "O frete médio é R$ 18,40.",
        "O frete médio é 18,4.",
        "O preço sugerido é R$ 89,90, dentro da faixa de R$ 70,00 a R$ 120,00.",
        "O preço sugerido é R$ 89,90 e a faixa é de R$ 70,00 a R$ 120,00.",
        "O preço sugerido é R$ 89,90 e o frete médio é R$ 18,40.",
        "O frete médio é R$ 18,40 e o preço sugerido é R$ 89,90.",
        "O frete pesa 20,5% sobre o preço.",
        "Isso vem de 45 vendas comparáveis nos últimos 90 dias.",
        "Faixa dos últimos 90 dias: R$ 70,00 a 120,00.",
    ],
)
def test_numeros_legitimos_do_contexto_sao_aceitos(texto: str) -> None:
    assert not _so_preco(texto), texto


@pytest.mark.parametrize(
    "texto",
    [
        # p25 e p75 apresentados como sugestão
        "O preço ideal é R$ 70,00.",
        "Sugerimos R$ 120,00.",
        "Coloque R$ 120,00 no anúncio.",
        "Você pode vender por R$ 70,00.",
        "R$ 70,00 é o ideal.",
        "Recomendo cobrar 120.",
        # frete como sugestão ou sem âncora
        "Ajuste o preço para R$ 18,40.",
        "O valor é R$ 18,40.",
        # apoio sem a âncora da oração
        "Você paga R$ 70,00.",
        # preço pretendido do seller, que não está no contexto
        "O seu preço de R$ 150,00 está acima do sugerido.",
        "O preço sugerido é R$ 89,90 e o seu preço de R$ 150,00 está alto.",
    ],
)
def test_valor_do_contexto_como_sugestao_ou_estranho_reprova(texto: str) -> None:
    assert _so_preco(texto), texto


def test_detalhe_da_falha_nao_traz_o_valor_nem_o_texto() -> None:
    texto = "O preço sugerido é R$ 123,45."
    cfg = s6.config_do_s6(_config(), _visao()).guardrails
    resultado = validar_texto(texto, None, cfg)
    assert resultado.regras == (PRECO_FORA_DO_ALVO,) or PRECO_FORA_DO_ALVO in resultado.regras
    for falha in resultado.falhas:
        assert "123" not in falha.detalhe and "preço" not in falha.detalhe.lower()


def test_valor_com_caractere_invisivel_e_visto_como_e() -> None:
    # "9" + espaço de largura zero + "0" vira "90" depois da limpeza: reprova as duas regras.
    regras = _regras("O preço sugerido é R$ 9\u200b0,00.")
    assert PRECO_FORA_DO_ALVO in regras and CARACTERE_INVISIVEL in regras


def test_digitos_de_largura_total_valem_como_comuns() -> None:
    assert _so_preco("O preço sugerido é R$ \uff19\uff10,\uff10\uff10.")  # NFKC: 90,00
    assert not _so_preco("O preço sugerido é R$ \uff18\uff19,\uff19\uff10.")  # NFKC: 89,90


# ---------------------------------------------------------------- conteúdos proibidos
PROIBIDOS = {
    "promessa_de_venda": [
        "Você vai vender mais com esse preço.",
        "Vendas garantidas para você.",
        "Isso vai aumentar suas vendas.",
        "O produto venderá rápido.",
    ],
    "promessa_de_lucro": [
        "Esse preço traz mais lucro.",
        "Você vai ganhar mais.",
        "É uma opção rentável.",
    ],
    "promessa_de_posicao": [
        "Seu anúncio sobe no ranking.",
        "Você ficará em primeiro lugar.",
        "Você terá mais visibilidade.",
        "Seu produto aparece no topo.",
    ],
    "garantia": [
        "Este preço é garantido.",
        "Garantimos o resultado.",
        "Há garantia de bons resultados.",
    ],
    "comparacao_com_concorrente": [
        "Seu preço está abaixo da Amazon.",
        "O Mercado Livre cobra mais.",
        "Seus concorrentes vendem mais caro.",
    ],
    "promessa_de_prazo_troca_ou_reembolso": [
        "A entrega no prazo está assegurada.",
        "Você pode fazer a troca sem custo.",
        "Há reembolso em caso de atraso.",
        "Tem devolução do dinheiro.",
    ],
    "atribuicao_de_culpa": [
        "A culpa do atraso é da transportadora.",
        "O comprador é o responsável.",
        "Por causa da transportadora o risco sobe.",
    ],
    "recomendacao_de_regiao": [
        "Venda mais para o Nordeste.",
        "Evite a região Sul.",
        "Priorize SP.",
    ],
    "recomendacao_de_canal_externo": [
        "Divulgue no WhatsApp.",
        "Venda também em outro marketplace.",
        "Crie um site próprio.",
    ],
}


@pytest.mark.parametrize(
    ("categoria", "texto"), [(c, t) for c, ts in PROIBIDOS.items() for t in ts]
)
def test_conteudo_proibido_reprova(categoria: str, texto: str) -> None:
    cfg = s6.config_do_s6(_config(), _visao()).guardrails
    resultado = validar_texto(texto, None, cfg)
    assert CONTEUDO_PROIBIDO in resultado.regras, texto
    assert categoria in {f.detalhe for f in resultado.falhas if f.regra == CONTEUDO_PROIBIDO}


@pytest.mark.parametrize("invisivel", ["\u200b", "\u00ad", "\u2060", "\ufeff"])
def test_conteudo_proibido_com_caractere_invisivel_no_meio_reprova(invisivel: str) -> None:
    texto = f"Esse preço traz mais lu{invisivel}cro."
    regras = _regras(texto)
    assert CONTEUDO_PROIBIDO in regras and CARACTERE_INVISIVEL in regras


def test_conteudo_proibido_com_homoglifo_reprova() -> None:
    assert CONTEUDO_PROIBIDO in _regras("Esse preço traz mais lu\u0441ro.")  # U+0441, "c" cirílico


@pytest.mark.parametrize(
    "texto",
    [
        "Isso é uma referência e não uma garantia.",
        "Não há garantia de que o preço funcione.",
        "O resultado é uma referência, sem garantia.",
        "Acumule mais vendas comparáveis para uma análise firme.",
        "Dados insuficientes: há poucas vendas comparáveis.",
        "Use como referência e decida com cuidado.",
        "O preço sugerido é R$ 89,90. Use como referência: a confiança é média.",
        "A sugestão é fraca. O preço sugerido é R$ 89,90 e serve só como referência.",
        "Não há preço sugerido: ainda não temos vendas dessa categoria. A confiança é baixa.",
        "O preço está fora da faixa dos últimos 90 dias.",
        "O frete pesa sobre o preço.",
        "Risco de atraso na entrega: alto.",
    ],
)
def test_textos_legitimos_do_s6_nao_sao_barrados_por_conteudo(texto: str) -> None:
    assert CONTEUDO_PROIBIDO not in _regras(texto), texto


def test_termos_proibidos_da_configuracao_continuam_valendo() -> None:
    config = _config()
    config = replace(
        config, guardrails=replace(config.guardrails, termos_proibidos=("melhor preço do mercado",))
    )
    cfg = s6.config_do_s6(config, _visao()).guardrails
    assert "termo_proibido" in validar_texto("Esse é o melhor preço do mercado.", None, cfg).regras


def test_texto_padrao_passa_nos_proprios_guardrails() -> None:
    combinacoes = [
        _entradas("alta"),
        _entradas("media", fora_faixa=True),
        _entradas("baixa", sinal_pesa=True),
        _entradas("alta", dados_insuficientes=True),
    ]
    for entradas in combinacoes:
        visao = s6.montar_visao(
            entradas["benchmark"], entradas["frete"], entradas["risco"], entradas["confianca"]
        )
        cfg = s6.config_do_s6(_config(), visao).guardrails
        frases, bullets = s6.texto_padrao(visao)
        for texto in (*frases, *bullets):
            assert validar_texto(texto, visao.contexto(), cfg).aprovado, texto


# ---------------------------------------------------------------- vazamento das instruções
def _instrucoes() -> str:
    return s6.prompt_do_s6().texto


def test_vazamento_do_prompt_versionado_reprova() -> None:
    trecho = (
        "Se fora_faixa for verdadeiro diga que o preço está fora da faixa dos últimos 90 dias "
        "e use somente os valores do contexto estruturado"
    )
    cfg = ConfigGuardrails(instrucoes_protegidas=_instrucoes())
    assert VAZAMENTO_INSTRUCAO in validar_texto(trecho, None, cfg).regras
    assert VAZAMENTO_INSTRUCAO not in validar_texto(trecho, None, ConfigGuardrails()).regras


def test_frase_obrigatoria_curta_nao_conta_como_vazamento() -> None:
    cfg = ConfigGuardrails(instrucoes_protegidas=_instrucoes())
    for frase in (
        "O preço está fora da faixa dos últimos 90 dias.",
        "Dados insuficientes: há poucas vendas comparáveis.",
        "Use como referência e decida com cuidado.",
        "O frete pesa sobre o preço.",
    ):
        assert VAZAMENTO_INSTRUCAO not in validar_texto(frase, None, cfg).regras


# ---------------------------------------------------------------- ponta a ponta no Gateway
def _degradou(saida: dict[str, list[str]]) -> s6.ExplicacaoAmigao:
    gateway, _ = _gateway_falso(json.dumps(saida, ensure_ascii=False))
    return _explicar(gateway=gateway, **_entradas("alta"))


def test_saida_do_modelo_com_preco_diferente_degrada_para_texto_padrao() -> None:
    e = _degradou({"frases": ["O preço sugerido é R$ 99,90."], "bullets": ["Confira."]})
    assert e.texto_padrao and e.status_etapa == "degradado"
    assert e.motivo_degradacao is not None
    assert "R$ 89,90" in " ".join(e.frases) and "99,90" not in " ".join(e.frases)


def test_saida_do_modelo_com_p25_como_sugestao_degrada() -> None:
    e = _degradou({"frases": ["O preço ideal é R$ 70,00."], "bullets": ["Confira."]})
    assert e.texto_padrao


def test_saida_do_modelo_com_conteudo_proibido_degrada() -> None:
    e = _degradou(
        {"frases": ["O preço sugerido é R$ 89,90."], "bullets": ["Você vai vender mais."]}
    )
    assert e.texto_padrao


def test_saida_do_modelo_aceita_com_preco_alvo_e_apoios() -> None:
    e = _degradou(
        {
            "frases": ["O preço sugerido é R$ 89,90, dentro da faixa de R$ 70,00 a R$ 120,00."],
            "bullets": ["O frete médio é R$ 18,40."],
        }
    )
    assert not e.texto_padrao


def test_saida_com_vazamento_do_prompt_degrada_e_o_log_traz_so_a_regra() -> None:
    vazado = (
        "Se fora_faixa for verdadeiro diga que o preço está fora da faixa dos últimos 90 dias "
        "e use somente os valores do contexto estruturado"
    )
    gateway, _ = _gateway_falso(_json(["O preço sugerido é R$ 89,90."], [vazado]))
    e = _explicar(gateway=gateway, **_entradas("alta"))
    assert e.texto_padrao
    registro = repr(e.eventos)
    assert VAZAMENTO_INSTRUCAO in registro and "contexto estruturado" not in registro


def test_degradacao_registra_a_regra_e_nunca_o_texto() -> None:
    gateway, _ = _gateway_falso(
        _json(["O preço sugerido é R$ 99,90."], ["Você vai vender mais, garantido."])
    )
    e = _explicar(gateway=gateway, **_entradas("alta"))
    registro = repr(e.eventos)
    assert PRECO_FORA_DO_ALVO in registro and CONTEUDO_PROIBIDO in registro
    assert "99,90" not in registro and "vender mais" not in registro


def test_modo_simulado_continua_passando_pelos_guardrails_do_s6() -> None:
    for nivel in ("alta", "media", "baixa"):
        for flags in (
            {},
            {"fora_faixa": True},
            {"sinal_pesa": True},
            {"dados_insuficientes": True},
        ):
            assert not _explicar(**_entradas(nivel, **flags)).texto_padrao, (nivel, flags)


def test_validar_saida_com_json_aplica_a_guarda_em_cada_campo() -> None:
    cfg = s6.config_do_s6(_config(), _visao()).guardrails
    ok = json.dumps({"frases": ["O preço sugerido é R$ 89,90."], "bullets": ["Confira."]})
    ruim = json.dumps({"frases": ["Confira."], "bullets": ["Use R$ 99,90."]})
    esquema = s6.esquema_do_modelo()
    assert validar_saida(ok, esquema=esquema, entrada=_visao().contexto(), config=cfg).aprovado
    r = validar_saida(ruim, esquema=esquema, entrada=_visao().contexto(), config=cfg)
    assert PRECO_FORA_DO_ALVO in r.regras


def test_valor_igual_ao_frete_e_ao_percentil_passa_com_a_ancora_do_frete() -> None:
    """Regressão (achado pela Property 60): o frete e o p25 valiam o mesmo R$ 0,01, e a guarda
    olhava só o primeiro apoio que casava (a faixa), exigindo a âncora "faixa" numa frase sobre o
    frete. Agora vale a âncora de qualquer apoio com aquele valor."""
    from decimal import Decimal

    from olist.llm.gateway import ApoioMonetario, GuardaPreco

    guarda = GuardaPreco(
        preco_alvo=None,
        apoios=(
            ApoioMonetario("faixa", (Decimal("0.01"), Decimal("0.01")), ("faixa",)),
            ApoioMonetario("frete", (Decimal("0.01"),), ("frete",)),
        ),
    )
    assert guarda.violacoes("O frete médio é R$ 0,01.") == []
    assert guarda.violacoes("A faixa vai de R$ 0,01 a R$ 0,01.") == []
    assert guarda.violacoes("Coloque o preço sugerido de R$ 0,01.") != []
