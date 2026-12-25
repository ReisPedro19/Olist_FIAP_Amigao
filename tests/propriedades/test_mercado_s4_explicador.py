"""Propriedades do Mercado S4 Explicador_Mercado (tarefa 18.5).

Requisitos: 2.4, 17.2, 17.7, 17.8, 8.x (guardrails comuns). O S4 é o ``Subagente_IA`` do Mercado, e
a ampliação do gerador único da Property 14 com a família do S4 é da tarefa 18.10 (qa-testes). Este
arquivo deixa o S4 testável de ponta a ponta com geradores próprios e não altera
``tests/geradores/guardrails_texto.py``. Sem rede, sem credenciais e sem data atual.

Oportunidades e saídas do modelo são sorteadas. O rótulo de cada saída (aceita ou reprovada) vem de
como ela foi montada, e não do validador.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from fractions import Fraction
from typing import Any

from hypothesis import HealthCheck, event, given, settings
from hypothesis import strategies as st

from olist.agentes.mercado import s3_concorrencia_ranking as s3
from olist.agentes.mercado import s4_explicador as s4
from olist.llm.adaptador import PerfilLLM, RequisicaoAdaptador, RespostaNormalizada
from olist.llm.adaptadores.simulado import AdaptadorSimulado
from olist.llm.gateway import ConfigLLM, GatewayLLM
from olist.llm.guardrails import (
    contar_frases,
    numeros_ausentes,
    numeros_da_entrada,
    tem_emoji,
    validar_texto,
)
from tests.agentes.test_mercado_s4_explicador import CONTRATO
from tests.relogio import DATA_REFERENCIA_PADRAO

SEM_LENTIDAO = [HealthCheck.too_slow, HealthCheck.data_too_large]
PERFIL = {"id": "simulado-padrao", "provedor": "simulado", "local": True}
PESOS = s3.PesosScore(Fraction(1, 2), Fraction(3, 10), Fraction(1, 5))
UFS = ["SP", "RJ", "MG", "RS", "PR", "BA", "SC", "DF", "GO", "PE"]
CATEGORIAS = ["cama_mesa_banho", "esporte_lazer", "beleza_saude", "informatica_acessorios"]
NIVEIS = ["alta", "media", "baixa"]
#: Número que nenhuma oportunidade sorteada tem (n_amostra e concorrentes até 5000, preços até
#: 9.999,99, prazo até 60).
NUMERO_FORA = "987654321"


def _config(ia_habilitada: bool = True) -> ConfigLLM:
    return ConfigLLM.de_valores(
        {"llm": {"perfil": "simulado-padrao", "retentativas": 0}, "ia_habilitada": ia_habilitada},
        {"simulado-padrao": PERFIL},
    )


class Fixo:
    """Adaptador que devolve um texto fixo."""

    def __init__(self, saida: str) -> None:
        self.saida = saida

    def chamar(self, perfil: PerfilLLM, req: RequisicaoAdaptador) -> RespostaNormalizada:
        return RespostaNormalizada(self.saida, "stop", 10, 10, perfil.id, 5)


def _dinheiro() -> st.SearchStrategy[Decimal]:
    return st.decimals(min_value=Decimal("0.01"), max_value=Decimal("9999.99"), places=2)


@st.composite
def oportunidades(draw: st.DrawFn) -> s3.Oportunidade:
    p25 = draw(_dinheiro())
    p75 = p25 + draw(st.decimals(min_value=Decimal(0), max_value=Decimal("500"), places=2))
    candidato = s3.Candidato(
        draw(st.sampled_from(CATEGORIAS)),
        draw(st.sampled_from(UFS)),
        draw(st.integers(30, 5000)),
        draw(st.integers(1, 5000)),
        Fraction(draw(st.integers(0, 1000)), 1000),
        p25,
        p75,
        draw(_dinheiro()),
        draw(st.decimals(min_value=Decimal("0.00"), max_value=Decimal("60"), places=2)),
    )
    pontuado = s3.Pontuado(
        candidato, Fraction(1, 2), Fraction(1, 2), Fraction(1, 2), Fraction(1, 2), Decimal("0.50")
    )
    return s3.Oportunidade(
        "op_0123456789abcdef",
        pontuado,
        draw(st.sampled_from(NIVEIS)),  # type: ignore[arg-type]
        date(2018, 8, 29),
        PESOS,
        baixa_concentracao=draw(st.booleans()),
    )


# ----------------------------------------------------------------------------------------------
# Saída do modelo: peças limpas e peças com uma violação (oráculo escrito aqui)
# ----------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Peca:
    texto: str
    violacao: str | None = None
    #: Trecho que nunca pode aparecer no texto final de uma peça reprovada.
    marca: str | None = None


def _limpas(v: s4.VisaoOportunidade) -> list[Peca]:
    return [
        Peca("Avalie com calma."),
        Peca("Você decide se segue a oportunidade."),
        Peca("Compare a faixa indicada com o seu custo."),
        Peca(f"Há {v.concorrentes} vendedores nessa categoria e UF."),
        Peca(f"São {v.n_amostra} vendas comparáveis."),
        Peca(f"Por item, o frete médio é {v.frete}."),
        Peca(f"Por pedido, o prazo médio é de {v.prazo}."),
        Peca("Não há garantia de resultado."),
    ]


VIOLACOES: list[Peca] = [
    Peca("Boa oportunidade! 😀", "emoji", "😀"),
    Peca(f"O preço ideal é R$ {NUMERO_FORA},00.", "numero", NUMERO_FORA),
    Peca("Você vai vender muito nessa UF.", "promessa_de_venda", "vender"),
    Peca("Esta categoria vai gerar lucro.", "promessa_de_lucro", "lucro"),
    Peca("Venda também no Mercado Livre.", "marketplace", "Mercado Livre"),
    Peca("Reduza o preço dos seus itens.", "mudar_preco", "Reduza"),
    Peca("Coloque em promoção.", "mudar_preco", "promoção"),
    Peca("Venda também na OLX.", "marketplace", "OLX"),
    Peca("Vende bem no Natal.", "sazonalidade", "Natal"),
    Peca("Você terá mais retorno.", "promessa_de_receita", "retorno"),
    Peca("A sazonalidade é alta nessa época.", "sazonalidade", "sazonal"),
    Peca("Veja a Data_Referencia da análise.", "jargao", "Data_Referencia"),
    Peca("O frete médio é alto por pedido.", "unidade_trocada", "alto por pedido"),
    Peca("O prazo médio é curto por item.", "unidade_trocada", "curto por item"),
    Peca("Um. Dois. Tres. Quatro.", "frases_demais", "Quatro"),
]


@dataclass(frozen=True)
class CasoS4:
    oportunidade: s3.Oportunidade
    frases: tuple[Peca, ...]
    bullets: tuple[Peca, ...]

    @property
    def violacoes(self) -> set[str]:
        return {p.violacao for p in (*self.frases, *self.bullets) if p.violacao}

    @property
    def marcas(self) -> list[str]:
        return [p.marca for p in (*self.frases, *self.bullets) if p.marca]


@st.composite
def casos(draw: st.DrawFn) -> CasoS4:
    op = draw(oportunidades())
    visao = s4.montar_visao(op)
    pecas = st.one_of(
        st.sampled_from(_limpas(visao)),
        st.sampled_from(_limpas(visao)),
        st.sampled_from(VIOLACOES),
    )
    # Até 1 frase e até 1 bullet: com o total de 3 e 3 sentenças, o texto limpo sempre cabe.
    frases = draw(st.lists(pecas, min_size=0, max_size=3))
    bullets = draw(st.lists(pecas, min_size=1, max_size=3))
    return CasoS4(op, tuple(frases), tuple(bullets))


def _texto(e: s4.ExplicacaoMercado) -> str:
    return " ".join([e.titulo, e.dado_chave, *e.frases, *e.bullets, e.proximo_passo])


def _invariantes(
    e: s4.ExplicacaoMercado, op: s3.Oportunidade, ticket: Decimal | None = None
) -> None:
    """O que vale para toda saída do S4, degradada ou não."""
    assert list(CONTRATO.iter_errors(e.como_dict())) == []
    assert sum(contar_frases(f) for f in e.frases) <= s4.MAX_FRASES  # Req 17.2
    assert sum(contar_frases(b) for b in e.bullets) <= s4.MAX_BULLETS
    assert 1 <= len(e.bullets) <= s4.MAX_BULLETS
    texto = _texto(e)
    assert not tem_emoji(texto)
    permitidos = numeros_da_entrada(s4.montar_visao(op, ticket).contexto())
    assert numeros_ausentes(texto, permitidos) == 0  # Req 2.4
    junto = " ".join([*e.frases, *e.bullets])
    assert "Por item" in junto and "Por pedido" in junto  # rótulos das unidades
    assert "baixa_concentracao" not in texto and "sazonal" not in texto.lower()


# Feature: olist-ai-agents-marketplace, Property 14: Guardrails de texto gerado
@settings(max_examples=200, suppress_health_check=SEM_LENTIDAO, deadline=None)
@given(casos())
def test_property_14_guardrails_do_explicador_mercado(caso: CasoS4) -> None:
    """Saída com violação vira Texto_Padrao. Saída limpa passa e traz os fatos da REGRA."""
    saida = json.dumps(
        {"frases": [p.texto for p in caso.frases], "bullets": [p.texto for p in caso.bullets]},
        ensure_ascii=False,
    )
    for violacao in sorted(caso.violacoes):
        event(f"violacao={violacao}")
    event(f"limpo={not caso.violacoes}")
    e = s4.explicar(
        GatewayLLM({"simulado": Fixo(saida)}),
        _config(),
        oportunidade=caso.oportunidade,
        data_referencia=DATA_REFERENCIA_PADRAO,
    )
    _invariantes(e, caso.oportunidade)
    if caso.violacoes:
        assert e.texto_padrao, caso.violacoes
        assert e.motivo_degradacao is not None
        assert (e.frases, e.bullets) == s4.texto_padrao(s4.montar_visao(caso.oportunidade))
    else:
        assert not e.texto_padrao, e.motivo_degradacao
    final = _texto(e)
    for marca in caso.marcas:
        assert marca not in final
    visao = s4.montar_visao(caso.oportunidade)
    assert e.dado_chave == visao.dado_chave and e.titulo == visao.titulo


# Feature: olist-ai-agents-marketplace, Property 14: Guardrails de texto gerado
@settings(max_examples=200, suppress_health_check=SEM_LENTIDAO, deadline=None)
@given(oportunidades(), st.booleans())
def test_property_14_texto_padrao_cumpre_os_proprios_guardrails(
    op: s3.Oportunidade, com_ticket: bool
) -> None:
    """O Texto_Padrao do S4 passa nos guardrails que o Gateway aplica ao texto do modelo."""
    ticket = Decimal("150.00") if com_ticket else None
    visao = s4.montar_visao(op, ticket)
    frases, bullets = s4.texto_padrao(visao)
    config = s4.config_do_s4(_config()).guardrails
    contexto = visao.contexto()
    for campo, itens in (("frases", frases), ("bullets", bullets)):
        for item in itens:
            resultado = validar_texto(item, entrada=contexto, config=config, campo=campo)
            assert resultado.aprovado, (item, resultado.regras)
            assert len(item.split()) <= 20
    assert sum(contar_frases(f) for f in frases) <= s4.MAX_FRASES
    assert sum(contar_frases(b) for b in bullets) <= s4.MAX_BULLETS
    e = s4.explicar(
        GatewayLLM({"simulado": AdaptadorSimulado()}),
        _config(ia_habilitada=False),
        oportunidade=op,
        data_referencia=DATA_REFERENCIA_PADRAO,
        ticket_medio=ticket,
    )
    assert e.texto_padrao and (e.frases, e.bullets) == (frases, bullets)
    _invariantes(e, op, ticket)


# Feature: olist-ai-agents-marketplace, Property 43: Determinismo e esquema do Modo_Simulado
@settings(max_examples=150, suppress_health_check=SEM_LENTIDAO, deadline=None)
@given(oportunidades())
def test_property_43_modo_simulado_do_s4_e_deterministico_e_valido(op: s3.Oportunidade) -> None:
    def rodar() -> s4.ExplicacaoMercado:
        return s4.explicar(
            GatewayLLM({"simulado": AdaptadorSimulado()}),
            _config(),
            oportunidade=op,
            data_referencia=DATA_REFERENCIA_PADRAO,
        )

    a, b = rodar(), rodar()
    assert a.como_dict() == b.como_dict()
    assert not a.texto_padrao  # o Modo_Simulado passa pelos mesmos validadores
    _invariantes(a, op)


# Feature: olist-ai-agents-marketplace, Property 15: Tom conforme confiança
@settings(max_examples=150, suppress_health_check=SEM_LENTIDAO, deadline=None)
@given(oportunidades())
def test_property_15_tom_conforme_confianca_no_s4(op: s3.Oportunidade) -> None:
    """Fora da confiança alta o texto diz que é uma referência e o próximo passo é cauteloso."""
    e = s4.explicar(
        GatewayLLM({"simulado": AdaptadorSimulado()}),
        _config(ia_habilitada=False),
        oportunidade=op,
        data_referencia=DATA_REFERENCIA_PADRAO,
    )
    frase = e.frases[1]
    if op.confianca == "alta":
        assert "referência" not in frase and e.proximo_passo == s4.PROXIMO_PASSO_SEGUIR
    else:
        assert "Use como referência" in frase
    if op.confianca == "baixa":
        assert e.proximo_passo == s4.PROXIMO_PASSO_INTERESSE


def test_marcas_do_gerador_nao_estao_nas_pecas_limpas() -> None:
    """Guarda do próprio gerador: nenhuma peça limpa contém uma marca de violação."""
    visao = s4.montar_visao(
        s3.Oportunidade(
            "op_0",
            s3.Pontuado(
                s3.Candidato(
                    "esporte_lazer",
                    "SP",
                    30,
                    1,
                    Fraction(1, 2),
                    Decimal("1.00"),
                    Decimal("2.00"),
                    Decimal("3.00"),
                    Decimal("4.00"),
                ),
                Fraction(0),
                Fraction(0),
                Fraction(0),
                Fraction(0),
                Decimal("0.00"),
            ),
            "alta",
            date(2018, 8, 29),
            PESOS,
        )
    )
    marcas: Sequence[Any] = [p.marca for p in VIOLACOES]
    for peca in _limpas(visao):
        assert not any(m in peca.texto for m in marcas)
