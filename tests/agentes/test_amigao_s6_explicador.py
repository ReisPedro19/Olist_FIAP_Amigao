"""Amigão S6 Explicador_Amigao: tom, Texto_Padrao, prompt versionado e determinismo (tarefa 13.1).

Req 8.1, 8.2, 8.3, 8.4, 8.6, 8.7, 8.8, 8.10, 8.11. Testes de exemplo, em Modo_Simulado ou com
adaptador falso, sem rede e sem credencial. As Properties 14, 15, 40 e 60 a 62 são da tarefa 13.5.
"""

from __future__ import annotations

import copy
import json
import re
from decimal import Decimal
from itertools import product
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from olist.agentes.amigao import s6_explicador as s6
from olist.llm.adaptador import (
    ErroProvedor,
    PerfilLLM,
    RequisicaoAdaptador,
    RespostaNormalizada,
)
from olist.llm.adaptadores.simulado import AdaptadorSimulado
from olist.llm.fallback import (
    MOTIVO_CONTEXTO_EXCEDIDO,
    MOTIVO_ERRO,
    MOTIVO_IA_DESABILITADA,
    MOTIVO_ORCAMENTO,
    MOTIVO_SAIDA_INVALIDA,
)
from olist.llm.gateway import ConfigLLM, GatewayLLM
from olist.llm.guardrails import contar_frases, numeros_ausentes, numeros_da_entrada, tem_emoji
from olist.llm.orcamento import ConfigOrcamento
from tests.relogio import DATA_REFERENCIA_PADRAO

PERFIL = {"id": "simulado-padrao", "provedor": "simulado", "local": True}
CONTRATO = Draft202012Validator(dict(s6.esquema_do_contrato()))


def _config(**extra: Any) -> ConfigLLM:
    base: dict[str, Any] = {"llm": {"perfil": "simulado-padrao", "retentativas": 0}}
    base.update(extra)
    return ConfigLLM.de_valores(base, {"simulado-padrao": PERFIL})


def _benchmark(**mudancas: Any) -> dict[str, Any]:
    base = {
        "p25": 70.0, "p50": 89.9, "p75": 120.0, "n": 45, "percentil_preco": 50.0,
        "posicao": "dentro_da_faixa", "dados_insuficientes": False, "motivo": None,
        "preco_alvo": "89.90", "motivo_preco_alvo": None,
        "base_preco_alvo": {"n": 45, "data_referencia": "2018-08-29"},
        "data_referencia": "2018-08-29",
    }  # fmt: skip
    return {**base, **mudancas}


def _frete(**mudancas: Any) -> dict[str, Any]:
    base = {
        "frete_medio": 18.4, "frete_p75": 22.0, "frete_sobre_preco_pct": 20.5,
        "desvio_mediana_categoria": 1.2, "sinal_pesa": False, "amostra_baixa": False,
        "n": 40, "data_referencia": "2018-08-29",
    }  # fmt: skip
    return {**base, **mudancas}


def _risco(classe: str = "media") -> dict[str, Any]:
    return {
        "uf_origem": "SP",
        "agregado": {
            "prob_atraso_ponderada": 0.1, "classe": classe, "confianca_rota": "alta",
            "n": 300, "ponderacao": "participacao_pedidos_categoria_por_uf",
        },
        "rotas": [], "destinos_alto_risco": [], "data_referencia": "2018-08-29",
    }  # fmt: skip


def _confianca(
    nivel: str = "alta",
    *,
    preco: str | None = "89.90",
    motivo: str | None = None,
    dados_insuficientes: bool = False,
    fora_faixa: bool = False,
    sinal_pesa: bool = False,
    n_min: int = 40,
) -> dict[str, Any]:
    return {
        "n_min": n_min,
        "confianca_agente": nivel,
        "dados_insuficientes": dados_insuficientes,
        "limites_ativos": {"fora_faixa": fora_faixa, "sinal_pesa": sinal_pesa},
        "motivos": [],
        "preco_alvo": preco,
        "motivo_preco_alvo": motivo,
        "base_preco_alvo": {"n": n_min, "data_referencia": "2018-08-29"},
    }


def _entradas(nivel: str = "alta", **flags: Any) -> dict[str, Any]:
    return {
        "benchmark": _benchmark(),
        "frete": _frete(sinal_pesa=bool(flags.get("sinal_pesa"))),
        "risco": _risco(),
        "confianca": _confianca(nivel, **flags),
    }


def _explicar(
    gateway: GatewayLLM | None = None, config: ConfigLLM | None = None, **entradas: Any
) -> s6.ExplicacaoAmigao:
    return s6.explicar(
        gateway or GatewayLLM({"simulado": AdaptadorSimulado()}),
        config or _config(),
        data_referencia=DATA_REFERENCIA_PADRAO,
        **(entradas or _entradas()),
    )


def _texto(e: s6.ExplicacaoAmigao) -> str:
    return " ".join([*e.frases, *e.bullets])


def _contexto(entradas: dict[str, Any]) -> dict[str, Any]:
    return s6.montar_visao(
        entradas["benchmark"], entradas["frete"], entradas["risco"], entradas["confianca"]
    ).contexto()


def _sem_numero_fora_do_contexto(e: s6.ExplicacaoAmigao, entradas: dict[str, Any]) -> bool:
    permitidos = numeros_da_entrada(_contexto(entradas))
    return numeros_ausentes(_texto(e), permitidos) == 0


class Falso:
    """Adaptador que devolve um texto fixo e guarda a última requisição."""

    def __init__(self, saida: str | Exception) -> None:
        self.saida = saida
        self.requisicoes: list[RequisicaoAdaptador] = []

    def chamar(self, perfil: PerfilLLM, req: RequisicaoAdaptador) -> RespostaNormalizada:
        self.requisicoes.append(req)
        if isinstance(self.saida, Exception):
            raise self.saida
        return RespostaNormalizada(self.saida, "stop", 10, 10, perfil.id, 5)


def _gateway_falso(saida: str | Exception) -> tuple[GatewayLLM, Falso]:
    falso = Falso(saida)
    return GatewayLLM({"simulado": falso}), falso


def _json(frases: list[str], bullets: list[str]) -> str:
    return json.dumps({"frases": frases, "bullets": bullets}, ensure_ascii=False)


# ----------------------------------------------------------------------------------------------
# Modo_Simulado: saída no contrato, números e determinismo
# ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("nivel", ["alta", "media", "baixa"])
def test_saida_simulada_valida_no_contrato_e_cita_o_preco_alvo(nivel: str) -> None:
    entradas = _entradas(nivel)
    e = _explicar(**entradas)
    assert not e.texto_padrao and e.status_etapa == "ok" and e.motivo_degradacao is None
    assert list(CONTRATO.iter_errors(e.como_dict())) == []
    assert "R$ 89,90" in _texto(e)  # Req 8.10
    assert len(e.frases) <= 3 and 1 <= len(e.bullets) <= 3  # Req 8.1
    assert _sem_numero_fora_do_contexto(e, entradas)  # Req 2.4


def test_card_resumo_traz_preco_faixa_frete_risco_e_confianca() -> None:
    e = _explicar(**_entradas("media"))
    assert e.card_resumo == {  # Req 8.8
        "preco_alvo": "R$ 89,90",
        "faixa": "R$ 70,00 a R$ 120,00",
        "frete": "R$ 18,40",
        "risco": "média",
        "confianca": "média",
    }


def test_card_resumo_marca_o_que_nao_existe() -> None:
    entradas = {
        "benchmark": _benchmark(dados_insuficientes=True, p25=0.0, p75=0.0, preco_alvo=None),
        "frete": None,
        "risco": None,
        "confianca": _confianca(
            "baixa", preco=None, motivo="dados_insuficientes", dados_insuficientes=True, n_min=0
        ),
    }
    e = _explicar(**entradas)
    assert e.card_resumo == {
        "preco_alvo": "não disponível",
        "faixa": "não disponível",
        "frete": "não disponível",
        "risco": "não disponível",
        "confianca": "baixa",
    }
    assert list(CONTRATO.iter_errors(e.como_dict())) == []


def test_mesma_entrada_da_a_mesma_saida() -> None:
    primeira = _explicar(**_entradas("media", fora_faixa=True))
    segunda = _explicar(
        gateway=GatewayLLM({"simulado": AdaptadorSimulado()}), **_entradas("media", fora_faixa=True)
    )
    assert primeira.como_dict() == segunda.como_dict()
    assert primeira.tom == segunda.tom


def test_o_contexto_enviado_nao_muda_com_a_ordem_das_chaves() -> None:
    entradas = _entradas("alta")
    invertido = {k: entradas[k] for k in reversed(list(entradas))}
    assert _contexto(entradas) == _contexto(invertido)


# ----------------------------------------------------------------------------------------------
# Tom por confiança (Req 8.2, 8.3) e afirmações obrigatórias (Req 8.4, 8.6, 8.10, 8.11)
# ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("nivel", "dados_insuficientes", "tom"),
    [
        ("alta", False, "direto"),
        ("media", False, "neutro_conservador"),
        ("baixa", False, "neutro_conservador"),
        ("alta", True, "neutro_conservador"),
    ],
)
def test_tom_segue_a_confianca_e_os_dados_insuficientes(
    nivel: str, dados_insuficientes: bool, tom: str
) -> None:
    entradas = _entradas(nivel, dados_insuficientes=dados_insuficientes)
    assert _explicar(**entradas).tom == tom
    assert _contexto(entradas)["tom"] == tom


def test_o_contexto_enviado_ao_gateway_leva_tom_flags_e_prompt_versionado() -> None:
    gateway, falso = _gateway_falso(_json(["Preço sugerido: R$ 89,90."], ["Confira."]))
    _explicar(gateway=gateway, **_entradas("media", sinal_pesa=True))
    (req,) = falso.requisicoes
    assert req.prompt_id == "explicador_amigao" and req.prompt_versao == 2
    assert req.contexto["tom"] == "neutro_conservador"
    assert req.contexto["sinal_pesa"] is True and req.contexto["preco_alvo"] == "89.90"
    assert s6.prompt_do_s6().texto in req.prompt_sistema
    assert "card_resumo" not in req.esquema_saida["properties"]  # type: ignore[index]


def test_texto_padrao_direto_com_confianca_alta() -> None:
    gateway, _ = _gateway_falso(RuntimeError("falha"))
    e = _explicar(gateway=gateway)
    assert e.texto_padrao and e.tom == "direto"
    assert e.frases == ("O preço sugerido é R$ 89,90.",)
    assert "fraca" not in _texto(e)


def test_texto_padrao_neutro_com_confianca_media() -> None:
    gateway, _ = _gateway_falso(RuntimeError("falha"))
    e = _explicar(gateway=gateway, **_entradas("media"))
    assert e.frases == ("O preço sugerido é R$ 89,90. Use como referência: a confiança é média.",)


def test_texto_padrao_com_confianca_baixa_diz_que_a_sugestao_e_fraca() -> None:
    gateway, _ = _gateway_falso(RuntimeError("falha"))
    e = _explicar(gateway=gateway, **_entradas("baixa"))
    assert e.frases[0] == (
        "A sugestão é fraca. O preço sugerido é R$ 89,90 e serve só como referência."
    )
    assert "confiança é" not in e.frases[0]


def test_sinal_pesa_diz_que_o_frete_pesa_sem_prescrever_acao() -> None:
    e = _explicar(**_entradas("alta", sinal_pesa=True))
    texto = _texto(e).lower()
    assert "frete pesa sobre o preço" in texto  # Req 8.4
    assert not re.search(r"\b(reduza|aumente|baixe|suba|altere|mude)\b", texto)


def test_fora_da_faixa_cita_a_janela_e_so_o_preco_alvo_como_valor_exato() -> None:
    entradas = _entradas("media", fora_faixa=True)
    e = _explicar(**entradas)
    assert "fora da faixa dos últimos 90 dias" in _texto(e)
    assert _sem_numero_fora_do_contexto(e, entradas)


def test_dados_insuficientes_informa_e_sugere_acumular_vendas() -> None:
    entradas = _entradas("media", dados_insuficientes=True)
    e = _explicar(**entradas)
    texto = _texto(e).lower()
    assert "dados insuficientes: há poucas vendas comparáveis." in texto  # Req 8.6
    assert "use como referência e decida com cuidado." in texto


@pytest.mark.parametrize(
    ("motivo", "trecho"),
    [
        ("dados_insuficientes", "dados insuficientes"),
        ("sem_vendas", "sem vendas na categoria nos últimos 90 dias"),
        ("categoria_ausente", "ainda não temos vendas dessa categoria"),
    ],
)
def test_preco_alvo_nulo_informa_o_motivo_e_omite_valor_de_preco(motivo: str, trecho: str) -> None:
    entradas = _entradas("baixa", preco=None, motivo=motivo, dados_insuficientes=True)
    entradas["benchmark"] = _benchmark(preco_alvo=None, dados_insuficientes=True, p25=0.0, p75=0.0)
    e = _explicar(**entradas)
    assert trecho in _texto(e)  # Req 8.11
    assert not re.search(r"R\$\s*\d", " ".join(e.frases))
    assert e.card_resumo["preco_alvo"] == "não disponível"


def test_saida_do_modelo_sem_preco_recebe_a_frase_da_regra() -> None:
    gateway, _ = _gateway_falso(_json(["Veja a análise."], ["Confira os dados."]))
    e = _explicar(gateway=gateway)
    assert not e.texto_padrao
    assert e.frases[0] == "O preço sugerido é R$ 89,90."  # Req 8.10
    assert e.frases[1:] == ("Veja a análise.",)


def test_saida_do_modelo_que_ja_cita_o_preco_nao_e_alterada() -> None:
    frases = ["Você pode usar 89,9 como preço."]
    gateway, _ = _gateway_falso(_json(frases, ["Compare com o seu custo."]))
    e = _explicar(gateway=gateway)
    assert list(e.frases) == frases and list(e.bullets) == ["Compare com o seu custo."]


def test_afirmacoes_obrigatorias_cabem_em_frases_e_bullets() -> None:
    cheio = ["Uma frase.", "Outra frase.", "Mais uma frase."]
    gateway, _ = _gateway_falso(_json(cheio, ["Um bullet."]))
    entradas = _entradas("media", dados_insuficientes=True, fora_faixa=True, sinal_pesa=True)
    e = _explicar(gateway=gateway, **entradas)
    assert not e.texto_padrao
    # Até 3 frases em cada campo, contadas como o guardrail conta (Req 8.1).
    assert sum(contar_frases(f) for f in e.frases) == 3
    assert 1 <= sum(contar_frases(b) for b in e.bullets) <= 3
    texto = _texto(e).lower()
    assert "R$ 89,90" in _texto(e) and "frete pesa" in texto
    assert "dados insuficientes" in texto and "fora da faixa" in texto


def test_complemento_que_empurra_para_fora_a_frase_do_modelo_vira_texto_padrao() -> None:
    frases = ["Uma frase.", "Outra frase.", "O frete pesa sobre o preço."]
    gateway, _ = _gateway_falso(_json(frases, ["Um bullet."]))
    entradas = _entradas("media", dados_insuficientes=True, fora_faixa=True, sinal_pesa=True)
    e = _explicar(gateway=gateway, **entradas)
    assert e.texto_padrao and e.motivo_degradacao == s6.MOTIVO_COMPLEMENTO_INSUFICIENTE
    assert "frete pesa" in _texto(e).lower()


# ----------------------------------------------------------------------------------------------
# Degradação: Texto_Padrao sem IA em cada motivo (Req 33.7)
# ----------------------------------------------------------------------------------------------
def _checar_texto_padrao(e: s6.ExplicacaoAmigao, entradas: dict[str, Any], motivo: str) -> None:
    assert e.texto_padrao and e.status_etapa == "degradado"
    assert e.motivo_degradacao == motivo
    assert e.perfil_usado is None
    assert "R$ 89,90" in _texto(e)
    assert list(CONTRATO.iter_errors(e.como_dict())) == []
    assert _sem_numero_fora_do_contexto(e, entradas)


def test_ia_desabilitada_devolve_texto_padrao_sem_chamar_o_provedor() -> None:
    gateway, falso = _gateway_falso(_json(["x."], ["y."]))
    entradas = _entradas("media")
    e = _explicar(gateway=gateway, config=_config(ia_habilitada=False), **entradas)
    _checar_texto_padrao(e, entradas, MOTIVO_IA_DESABILITADA)
    assert falso.requisicoes == []


def test_orcamento_atingido_devolve_texto_padrao() -> None:
    gateway, falso = _gateway_falso(_json(["Frase sem número."], ["Bullet sem número."]))
    config = _config(orcamento_llm={"unidade": "tokens", "limite": 1, "periodo": "mensal"})
    assert config.orcamento == ConfigOrcamento("tokens", 1, "mensal")
    _explicar(gateway=gateway, config=config)  # consome o orçamento
    entradas = _entradas("baixa")
    e = _explicar(gateway=gateway, config=config, **entradas)
    _checar_texto_padrao(e, entradas, MOTIVO_ORCAMENTO)
    assert len(falso.requisicoes) == 1


def test_falha_da_cadeia_devolve_texto_padrao() -> None:
    gateway, falso = _gateway_falso(ErroProvedor("erro"))
    entradas = _entradas("alta", sinal_pesa=True)
    e = _explicar(gateway=gateway, **entradas)
    _checar_texto_padrao(e, entradas, MOTIVO_ERRO)
    assert len(falso.requisicoes) == 1


@pytest.mark.parametrize(
    "saida",
    [
        "isto não é JSON",
        _json(["Ótimo preço! 😀"], ["Bullet."]),
        _json(["O preço ideal é R$ 77,70."], ["Bullet."]),
        _json(["a. b. c. d."], ["Bullet."]),
        json.dumps({"frases": ["Oi."], "bullets": ["Oi."], "card_resumo": {}}),
    ],
)
def test_saida_reprovada_devolve_texto_padrao(saida: str) -> None:
    gateway, _ = _gateway_falso(saida)
    entradas = _entradas("media", fora_faixa=True)
    e = _explicar(gateway=gateway, **entradas)
    _checar_texto_padrao(e, entradas, MOTIVO_SAIDA_INVALIDA)


def test_contexto_acima_do_limite_devolve_texto_padrao() -> None:
    gateway, falso = _gateway_falso(_json(["x."], ["y."]))
    entradas = _entradas("alta")
    e = _explicar(gateway=gateway, config=_config(max_contexto_tokens=1), **entradas)
    _checar_texto_padrao(e, entradas, MOTIVO_CONTEXTO_EXCEDIDO)
    assert falso.requisicoes == []


def test_texto_padrao_e_o_mesmo_em_toda_degradacao() -> None:
    entradas = _entradas("media", fora_faixa=True, sinal_pesa=True)
    desligada = _explicar(config=_config(ia_habilitada=False), **entradas)
    quebrada = _explicar(gateway=_gateway_falso(ErroProvedor("erro"))[0], **entradas)
    assert desligada.como_dict() == quebrada.como_dict()


# ----------------------------------------------------------------------------------------------
# Texto_Padrao em todas as combinações: limites e linguagem (Req 8.1, 8.7)
# ----------------------------------------------------------------------------------------------
COMBINACOES = list(
    product(
        ["alta", "media", "baixa"],
        [True, False],  # preço alvo existe
        [True, False],  # dados insuficientes
        [True, False],  # fora da faixa
        [True, False],  # sinal pesa
    )
)


@pytest.mark.parametrize(("nivel", "com_preco", "insuf", "fora", "pesa"), COMBINACOES)
def test_texto_padrao_respeita_limites_linguagem_e_numeros(
    nivel: str, com_preco: bool, insuf: bool, fora: bool, pesa: bool
) -> None:
    entradas = _entradas(
        nivel,
        preco="89.90" if com_preco else None,
        motivo=None if com_preco else "sem_vendas",
        dados_insuficientes=insuf,
        fora_faixa=fora,
        sinal_pesa=pesa,
    )
    e = _explicar(config=_config(ia_habilitada=False), **entradas)
    texto = _texto(e)
    assert 1 <= len(e.frases) <= 3 and 1 <= len(e.bullets) <= 3
    # O limite é de frases, contadas como o guardrail conta: um item pode ter duas frases.
    assert sum(contar_frases(f) for f in e.frases) <= s6.MAX_FRASES
    assert sum(contar_frases(b) for b in e.bullets) <= s6.MAX_BULLETS
    # Toda afirmação obrigatória cabe no Texto_Padrao, mesmo no pior caso.
    visao = s6.montar_visao(
        **{k: entradas[k] for k in ("benchmark", "frete", "risco", "confianca")}
    )
    assert all(a.coberta_por(texto) for a in s6.afirmacoes_obrigatorias(visao))
    assert len(texto) <= s6.MAX_CARACTERES_TOTAL
    assert not tem_emoji(texto) and "!" not in texto
    for frase in (*e.frases, *e.bullets):
        assert len(frase.split()) <= 20
    assert _sem_numero_fora_do_contexto(e, entradas)
    assert list(CONTRATO.iter_errors(e.como_dict())) == []
    if com_preco:
        assert "R$ 89,90" in texto
    else:
        assert not re.search(r"R\$ ?\d", " ".join(e.frases))  # sem valor de preço sugerido
    if nivel == "baixa" and com_preco:
        assert "fraca" in texto
    if not com_preco and nivel != "alta":
        # Motivo e confiança em frases separadas, sem "e" juntando os dois.
        assert f"A confiança é {s6._NIVEL[nivel]}." in texto and " e a confiança" not in texto


def test_texto_padrao_sem_nenhum_fato_ainda_tem_um_bullet() -> None:
    entradas = {
        "benchmark": None,
        "frete": None,
        "risco": None,
        "confianca": _confianca("baixa", preco=None, motivo="dados_insuficientes", n_min=0),
    }
    e = _explicar(config=_config(ia_habilitada=False), **entradas)
    assert e.bullets == ("Revise os dados do cadastro antes de decidir.",)


# ----------------------------------------------------------------------------------------------
# Prompt versionado, formatação e entradas
# ----------------------------------------------------------------------------------------------
def test_prompt_versionado_tem_id_e_versao_do_cabecalho() -> None:
    prompt = s6.prompt_do_s6()
    assert (
        (prompt.id, prompt.versao) == (s6.PROMPT_ID, s6.PROMPT_VERSAO) == ("explicador_amigao", 2)
    )
    assert prompt.texto.startswith("Você é o Explicador do Amigão")
    assert not tem_emoji(prompt.texto)


def test_prompt_diz_o_limite_de_caracteres_que_o_codigo_aplica() -> None:
    assert f"no máximo {s6.MAX_CARACTERES_TOTAL} caracteres" in s6.prompt_do_s6().texto


def test_prompt_v1_continua_no_repositorio() -> None:
    v1 = s6.ler_prompt(s6.PASTA_PROMPTS / "v1.md")
    assert (v1.id, v1.versao) == ("explicador_amigao", 1)


@pytest.mark.parametrize(
    ("codigo", "texto"), [("baixa", "baixo"), ("media", "médio"), ("alta", "alto")]
)
def test_risco_chega_em_pt_br_e_vai_ao_bullet(codigo: str, texto: str) -> None:
    """O S4 entrega a classe como código interno; o S6 traduz por tabela fixa."""
    visao = s6.montar_visao(_benchmark(), _frete(), _risco(codigo), _confianca("media"))
    assert visao.risco_entrega == texto == visao.contexto()["risco"]
    assert (
        visao.card_resumo()["risco"] == {"baixa": "baixa", "media": "média", "alta": "alta"}[codigo]
    )
    assert f"Risco de atraso na entrega: {texto}." in s6.texto_padrao(visao)[1]


def test_ler_prompt_sem_cabecalho_falha(tmp_path: Any) -> None:
    arquivo = tmp_path / "v1.md"
    arquivo.write_text("só texto", encoding="utf-8")
    with pytest.raises(ValueError, match="sem cabeçalho"):
        s6.ler_prompt(arquivo)


def test_esquema_do_modelo_e_o_do_contrato_sem_card_resumo() -> None:
    modelo = s6.esquema_do_modelo()
    contrato = s6.esquema_do_contrato()
    assert set(modelo["properties"]) == {"frases", "bullets"}
    assert modelo["required"] == ["frases", "bullets"]
    assert modelo["properties"]["frases"] == contrato["properties"]["frases"]


@pytest.mark.parametrize(
    ("valor", "texto"),
    [
        ("1234.5", "R$ 1.234,50"),
        ("89.9", "R$ 89,90"),
        ("0", "R$ 0,00"),
        ("1234567.895", "R$ 1.234.567,90"),
    ],
)
def test_formatar_brl(valor: str, texto: str) -> None:
    assert s6.formatar_brl(Decimal(valor)) == texto


@pytest.mark.parametrize("escrito", ["R$ 1.234,50", "1234.5", "1234,5", "1.234,5", "1,234.50"])
def test_cita_valor_aceita_os_formatos(escrito: str) -> None:
    assert s6.cita_valor(f"O preço é {escrito}.", Decimal("1234.50"))


@pytest.mark.parametrize("escrito", ["R$ 1.234,51", "12,34", "89,90"])
def test_cita_valor_recusa_outro_valor(escrito: str) -> None:
    assert not s6.cita_valor(f"O preço é {escrito}.", Decimal("1234.50"))


def test_confianca_desconhecida_e_erro() -> None:
    entradas = _entradas("alta")
    entradas["confianca"] = copy.deepcopy(entradas["confianca"]) | {"confianca_agente": "altíssima"}
    with pytest.raises(ValueError, match="confianca_agente"):
        _explicar(**entradas)
