"""Integração e exemplos do Amigão (tarefa 13.6).
Req 9.1, 26.1, 6.1, 9.3, 9.6, 8.4, 8.5, 8.6, 8.8, 8.10, 8.11, 2.1.
Tudo pelas fábricas públicas da raiz de composição (``montar_pipeline_amigao`` e
``montar_servico_amigao``, via ``tests.api.apoio_amigao.montar_amigao``), sem trocar atributo
privado. O ``app_do_ambiente`` não entra: ele lê o relógio do sistema e o diretório de trabalho, e
o Gateway só recebe adaptador de teste por argumento nomeado. Modo_Simulado, sem rede, sem
credenciais e com relógios injetados.
O p95 abaixo de 3 s sobre o dataset real (Req 9.1, 26.1) é medido por um único teste, em
``test_amigao_p95_dataset.py``. Aqui ele não se repete.
Marcador ``integracao`` em tudo. Marcador ``dataset`` só nos testes que leem o Database_Olist.
"""

from __future__ import annotations

import json
import re
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import pytest

from olist.agentes.amigao import s3_estimador_frete as s3
from olist.agentes.amigao import s4_risco_logistico as s4
from olist.api.montador_card import violacoes_do_card
from olist.composicao import montar_pipeline_amigao
from olist.llm.adaptador import ErroProvedor, PerfilLLM, RequisicaoAdaptador, RespostaNormalizada
from olist.llm.adaptadores.simulado import AdaptadorSimulado
from olist.llm.gateway import GatewayLLM
from tests.api.apoio_amigao import (
    CATEGORIA,
    FonteFalsa,
    Montagem,
    configuracao_amigao,
    formulario,
    linha_benchmark,
    linha_frete,
    montar_amigao,
)
from tests.integracao import test_amigao_p95_dataset as _p95
from tests.integracao.test_amigao_p95_dataset import FonteReal

pytestmark = pytest.mark.integracao

banco = _p95.banco  # a fixture do banco carregado é a do teste de p95, sem duplicar a carga

OUTRO_FORMULARIO = "7d0e0f3a-3d0b-4a8e-8d52-0a8f9d1c2b3a"
PRECO_FORA_DA_FAIXA = 60  # abaixo do p25 (70) e com frete de 30% do preço: fora_faixa e sinal_pesa
MOTIVO_CADEIA = "cadeia_fallback_esgotada"
MOTIVO_ORCAMENTO = "orcamento_llm_esgotado"
TEXTO_MODELO = ["Uma frase.", "Outra frase.", "O frete pesa sobre o preço."]


# ------------------------------------------------------------------------------------ apoio
class Espiao:
    """Adaptador que guarda as requisições e devolve o simulado, um texto fixo ou uma falha."""

    def __init__(self, saida: str | Exception | None = None) -> None:
        self.saida = saida
        self.requisicoes: list[RequisicaoAdaptador] = []
        self._simulado = AdaptadorSimulado()

    def chamar(self, perfil: PerfilLLM, req: RequisicaoAdaptador) -> RespostaNormalizada:
        self.requisicoes.append(req)
        if isinstance(self.saida, Exception):
            raise self.saida
        if self.saida is None:
            return self._simulado.chamar(perfil, req)
        return RespostaNormalizada(self.saida, "stop", 10, 10, perfil.id, 5)


def _json(frases: list[str], bullets: list[str]) -> str:
    return json.dumps({"frases": frases, "bullets": bullets}, ensure_ascii=False)


def _gateway(espiao: Espiao) -> GatewayLLM:
    return GatewayLLM({"simulado": espiao})


def _analisar(m: Montagem, **campos: Any) -> dict[str, Any]:
    return m.servico.analisar(formulario(**campos), correlacao="c-0001")


def _s6(card: dict[str, Any]) -> dict[str, Any]:
    return next(e for e in card["trilha"] if e["etapa"] == "S6")


def _brl(valor: Any) -> str:
    """``89.9`` vira ``R$ 89,90``. Formatador próprio do teste, independente do S6."""
    q = f"{Decimal(str(valor)):.2f}"
    inteiro, decimais = q.split(".")
    return f"R$ {int(inteiro):,}".replace(",", ".") + f",{decimais}"


def _nivel(classe: str) -> str:
    return {"alta": "alta", "media": "média", "baixa": "baixa"}[classe]


def _texto(corpo: dict[str, Any]) -> str:
    return " ".join([*corpo["texto"]["frases"], *corpo["texto"]["bullets"]])


def _confere_texto_padrao(card: dict[str, Any], preco_alvo: str | None = "89.90") -> None:
    """O Card mostra o texto padrão, sem IA, com os números de S2 a S5 intactos."""
    assert card["texto_padrao"] is True and card["usa_llm"] is False
    assert card["perfil_usado"] is None and card["fallback"] is False
    etapa = _s6(card)
    assert (etapa["status"], etapa["tipo"]) == ("degradado", "ia")
    assert card["corpo"]["preco_alvo"] == preco_alvo
    assert card["corpo"]["texto"]["frases"] and card["corpo"]["texto"]["bullets"]
    assert violacoes_do_card(card) == []


# ------------------------------------------------------------------------------------ Texto_Padrao
def test_texto_padrao_em_cada_flag_mostra_o_mesmo_texto_e_marca_s6_como_degradado() -> None:
    """Req 8.4, 8.5, 8.6: ia desligada, orçamento, falha da cadeia, guardrail e complemento."""
    normal = _analisar(montar_amigao(), preco=PRECO_FORA_DA_FAIXA)
    assert normal["texto_padrao"] is False and _s6(normal)["status"] == "ok"

    orcamento = {"unidade": "tokens", "limite": 1, "periodo": "mensal", "alerta_pct": 80}
    com_orcamento = montar_amigao(
        viva=configuracao_amigao(orcamento_llm=orcamento), gateway=_gateway(Espiao())
    )
    _analisar(com_orcamento, preco=PRECO_FORA_DA_FAIXA)  # a primeira chamada consome o limite
    texto_com_emoji = _json(["Ótimo preço! 😀"], ["Bullet."])
    cenarios: dict[str, tuple[Montagem, Espiao | None, str]] = {
        "ia_habilitada=false": (
            montar_amigao(viva=configuracao_amigao(ia_habilitada=False)),
            None,
            MOTIVO_CADEIA,
        ),
        "orcamento atingido": (com_orcamento, None, MOTIVO_ORCAMENTO),
        "falha da cadeia": (
            montar_amigao(gateway=_gateway(falha := Espiao(ErroProvedor("erro")))),
            falha,
            MOTIVO_CADEIA,
        ),
        "saida reprovada pelo guardrail": (
            montar_amigao(gateway=_gateway(reprovada := Espiao(texto_com_emoji))),
            reprovada,
            MOTIVO_CADEIA,
        ),
        "complemento_insuficiente": (
            montar_amigao(gateway=_gateway(curta := Espiao(_json(TEXTO_MODELO, ["Um bullet."])))),
            curta,
            MOTIVO_CADEIA,
        ),
    }
    textos = []
    for nome, (m, espiao, motivo) in cenarios.items():
        card = _analisar(m, preco=PRECO_FORA_DA_FAIXA, id_formulario=OUTRO_FORMULARIO)
        _confere_texto_padrao(card)
        assert _s6(card)["motivo"] == motivo, nome
        for campo in ("faixa", "frete", "risco", "confianca", "decisao", "base_preco_alvo"):
            assert card["corpo"][campo] == normal["corpo"][campo], (nome, campo)
        if espiao is not None:
            assert espiao.requisicoes, nome  # o provedor foi chamado (com retentativa) e vencido
        textos.append(card["corpo"]["texto"])
    assert all(t == textos[0] for t in textos), "o Texto_Padrao é o mesmo em toda degradação"
    assert "frete pesa" in " ".join(textos[0]["frases"]).lower()
    assert "Uma frase." not in textos[0]["frases"]  # a frase do modelo descartado não vaza


def test_ia_desabilitada_nao_chama_o_provedor() -> None:
    """Req 8.4: com ``ia_habilitada = false`` o Gateway nem chega ao adaptador."""
    espiao = Espiao()
    m = montar_amigao(viva=configuracao_amigao(ia_habilitada=False), gateway=_gateway(espiao))
    _confere_texto_padrao(_analisar(m))
    assert espiao.requisicoes == []


# ------------------------------------------------------------------------------------ card_resumo
def test_card_resumo_e_regra_e_repete_os_numeros_de_s2_a_s5() -> None:
    """Req 8.8: com o LLM, sem ele e com texto de modelo diferente, o ``card_resumo`` não muda."""
    esperado_de: dict[str, Any] = {}
    gateways = {
        "simulado": _gateway(Espiao()),
        "texto fixo": _gateway(Espiao(_json(["Frase do modelo."], ["Bullet do modelo."]))),
        "falha": _gateway(Espiao(ErroProvedor("erro"))),
    }
    for nome, gateway in gateways.items():
        card = _analisar(montar_amigao(gateway=gateway))
        corpo = card["corpo"]
        resumo = corpo["card_resumo"]
        esperado = {
            "preco_alvo": _brl(corpo["preco_alvo"]),
            "faixa": f"{_brl(corpo['faixa']['p25'])} a {_brl(corpo['faixa']['p75'])}",
            "frete": _brl(corpo["frete"]["frete_medio"]),
            "risco": _nivel(corpo["risco"]["classe"]),
            "confianca": _nivel(corpo["confianca"]["confianca_agente"]),
        }
        assert resumo == esperado, nome
        esperado_de[nome] = resumo
    assert esperado_de["simulado"] == esperado_de["texto fixo"] == esperado_de["falha"]


def test_card_resumo_diz_nao_disponivel_onde_nao_ha_numero() -> None:
    """Req 8.8, 8.11: sem estimativa, o resumo não inventa valor."""
    fonte = FonteFalsa(benchmark=linha_benchmark(n=0, categoria_existe=False))
    resumo = _analisar(montar_amigao(fonte=fonte))["corpo"]["card_resumo"]
    assert resumo["preco_alvo"] == resumo["faixa"] == "não disponível"
    assert not re.search(r"R\$ \d", resumo["preco_alvo"] + resumo["faixa"])


# ------------------------------------------------------------------------------- Preco_Alvo nulo
def test_preco_alvo_nulo_nao_mostra_preco_e_o_texto_explica_o_motivo() -> None:
    """Req 8.10, 8.11: amostra insuficiente."""
    fonte = FonteFalsa(
        benchmark=linha_benchmark(n=6, preco_alvo=None, n_ate_preco=3),
        frete=linha_frete(n=4, soma_frete=Decimal("70.00"), frete_p75=Decimal("20.00")),
    )
    card = _analisar(montar_amigao(fonte=fonte))
    corpo = card["corpo"]
    assert corpo["preco_alvo"] is None and corpo["motivo_preco_alvo"] == "dados_insuficientes"
    assert "aplicar_preco_sugerido" not in card["acoes_permitidas"]
    texto = _texto(corpo)
    assert "dados insuficientes" in texto.lower()
    assert "preço sugerido é" not in texto.lower()
    assert corpo["card_resumo"]["preco_alvo"] == "não disponível"
    assert violacoes_do_card(card) == []


def test_preco_alvo_nulo_tambem_no_texto_padrao() -> None:
    """Req 8.10, 8.11: a degradação do LLM não faz o preço reaparecer."""
    fonte = FonteFalsa(benchmark=linha_benchmark(n=0, categoria_existe=False))
    m = montar_amigao(fonte=fonte, viva=configuracao_amigao(ia_habilitada=False))
    card = _analisar(m)
    _confere_texto_padrao(card, preco_alvo=None)
    texto = _texto(card["corpo"])
    assert card["corpo"]["motivo_preco_alvo"] == "categoria_ausente"
    assert "R$ 89,90" not in texto and "Não há preço sugerido" in texto


# ------------------------------------------------------------------------------------ cache
def test_cache_de_s3_e_s4_nao_chama_o_gateway_e_nao_repete_o_sql() -> None:
    """Req 9.6: o cache é determinístico. Só o S6 fala com o Gateway, uma vez por análise."""
    espiao = Espiao()
    m = montar_amigao(gateway=_gateway(espiao))
    _analisar(m)
    antes = len(espiao.requisicoes)
    segunda = _analisar(m, id_formulario=OUTRO_FORMULARIO)
    assert len(m.fonte.consultas(s3.CONSULTA)) == 1
    assert len(m.fonte.consultas(s4.CONSULTA)) == 1
    assert (antes, len(espiao.requisicoes)) == (1, 2)
    assert {r.subagente_id for r in espiao.requisicoes} == {"explicador_amigao"}
    assert segunda["corpo"]["frete"]["frete_medio"] == 18.4
    assert [e["status"] for e in segunda["trilha"]] == ["ok"] * 6


def test_cache_atende_o_s3_e_o_s4_mesmo_com_a_ia_desligada() -> None:
    """Req 9.6: sem LLM, o cache segue valendo e nenhum cálculo vem de inferência."""
    espiao = Espiao()
    m = montar_amigao(viva=configuracao_amigao(ia_habilitada=False), gateway=_gateway(espiao))
    primeiro = _analisar(m)
    segundo = _analisar(m, id_formulario=OUTRO_FORMULARIO)
    assert espiao.requisicoes == []
    assert len(m.fonte.consultas(s3.CONSULTA)) == len(m.fonte.consultas(s4.CONSULTA)) == 1
    for campo in ("frete", "risco"):
        assert segundo["corpo"][campo] == primeiro["corpo"][campo]


# ------------------------------------------------------------------------------------ Modo_Simulado
def test_modo_simulado_marca_o_card_e_a_saida_e_deterministica() -> None:
    """Req 2.1, 6.1: duas montagens independentes dão o mesmo Card, sem rede e sem relógio real."""
    primeira = _analisar(montar_amigao())
    segunda = _analisar(montar_amigao())
    assert primeira["modo_simulado"] is True and primeira["perfil_usado"] == "simulado-padrao"
    sem_duracao = [{k: v for k, v in e.items() if k != "duracao_ms"} for e in primeira["trilha"]]
    outra = [{k: v for k, v in e.items() if k != "duracao_ms"} for e in segunda["trilha"]]
    assert sem_duracao == outra
    assert {k: v for k, v in primeira.items() if k != "trilha"} == {
        k: v for k, v in segunda.items() if k != "trilha"
    }
    assert primeira["corpo"]["cadastro"]["categoria_canonica"] == CATEGORIA


def test_modo_simulado_tambem_marca_o_texto_padrao() -> None:
    card = _analisar(montar_amigao(viva=configuracao_amigao(ia_habilitada=False)))
    assert card["modo_simulado"] is True and card["texto_padrao"] is True


# ------------------------------------------------------------------------------------ dataset real
def _categorias_por_volume(banco: Path, ordem: str) -> list[str]:
    con = duckdb.connect(str(banco), read_only=True)
    try:
        return [
            str(r[0])
            for r in con.execute(
                "SELECT c.categoria_canonica FROM order_items i "
                "JOIN products p USING (product_id) "
                "JOIN categoria_canonica c ON c.product_category_name = p.product_category_name "
                f"GROUP BY 1 ORDER BY count(*) {ordem}, 1 LIMIT 3"
            ).fetchall()
        ]
    finally:
        con.close()


class FonteContada(FonteReal):
    """``FonteReal`` que conta as consultas por nome, para provar o cache."""

    def __init__(self, banco: Path) -> None:
        super().__init__(banco)
        self.nomes: list[str] = []

    def consultar(self, nome: str, parametros: Any) -> Any:
        self.nomes.append(nome)
        return super().consultar(nome, parametros)


def _montagem_real(
    banco: Path,
    categoria: str,
    gateway: GatewayLLM | None = None,
    viva: Any = None,
) -> tuple[Montagem, FonteContada]:
    fonte = FonteContada(banco)
    pipeline = montar_pipeline_amigao(
        fabrica_fonte=lambda: fonte, mapeador={categoria: categoria}.get, gateway=gateway
    )
    return montar_amigao(pipeline=pipeline, viva=viva, data_referencia=date(2018, 10, 17)), fonte


@pytest.mark.dataset
def test_dataset_real_card_resumo_cache_e_modo_simulado(banco: Path) -> None:
    """Req 9.3, 9.6, 8.8, 2.1: categoria mais vendida, dois pedidos iguais e um Gateway espião."""
    categoria = _categorias_por_volume(banco, "DESC")[0]
    espiao = Espiao()
    m, fonte = _montagem_real(banco, categoria, _gateway(espiao))
    campos = {"categoria": categoria, "preco": 80}
    primeiro = _analisar(m, **campos)
    segundo = _analisar(m, id_formulario=OUTRO_FORMULARIO, **campos)
    assert primeiro["estado"] == "analisado" and primeiro["modo_simulado"] is True
    assert fonte.nomes.count(s3.CONSULTA) == 1 and fonte.nomes.count(s4.CONSULTA) == 1
    assert len(espiao.requisicoes) == 2
    assert {r.subagente_id for r in espiao.requisicoes} == {"explicador_amigao"}
    assert segundo["corpo"]["frete"] == primeiro["corpo"]["frete"]
    assert segundo["corpo"]["risco"] == primeiro["corpo"]["risco"]
    corpo = primeiro["corpo"]
    assert corpo["preco_alvo"] is not None
    assert corpo["card_resumo"]["preco_alvo"] == _brl(corpo["preco_alvo"])
    faixa = corpo["faixa"]
    assert corpo["card_resumo"]["faixa"] == f"{_brl(faixa['p25'])} a {_brl(faixa['p75'])}"
    assert corpo["card_resumo"]["frete"] == _brl(corpo["frete"]["frete_medio"])
    assert corpo["card_resumo"]["risco"] == _nivel(corpo["risco"]["classe"])
    texto = _texto(corpo)
    assert _brl(corpo["preco_alvo"]) in texto
    assert violacoes_do_card(primeiro) == []


@pytest.mark.dataset
def test_dataset_real_texto_padrao_e_o_mesmo_nos_dois_caminhos_de_degradacao(
    banco: Path,
) -> None:
    """Req 8.4 a 8.6: ia desligada e falha da cadeia dão o mesmo Card sobre o dataset real."""
    categoria = _categorias_por_volume(banco, "DESC")[0]
    por_flag, _ = _montagem_real(banco, categoria, viva=configuracao_amigao(ia_habilitada=False))
    por_falha, _ = _montagem_real(banco, categoria, _gateway(Espiao(ErroProvedor("erro"))))
    a = _analisar(por_flag, categoria=categoria, preco=80)
    b = _analisar(por_falha, categoria=categoria, preco=80)
    _confere_texto_padrao(a, a["corpo"]["preco_alvo"])
    _confere_texto_padrao(b, b["corpo"]["preco_alvo"])
    assert a["corpo"] == b["corpo"]


@pytest.mark.dataset
def test_dataset_real_categoria_rara_nao_sugere_preco_e_explica(banco: Path) -> None:
    """Req 8.10, 8.11: a categoria menos vendida do dataset real não tem amostra para sugerir."""
    categoria = _categorias_por_volume(banco, "ASC")[0]
    m, _ = _montagem_real(banco, categoria)
    card = _analisar(m, categoria=categoria, preco=80)
    corpo = card["corpo"]
    assert corpo["preco_alvo"] is None and corpo["motivo_preco_alvo"] is not None
    assert card["dados_insuficientes"] is True
    texto = _texto(corpo)
    assert "preço sugerido é" not in texto.lower()
    assert "R$" not in corpo["card_resumo"]["preco_alvo"]
    assert "aplicar_preco_sugerido" not in card["acoes_permitidas"]
