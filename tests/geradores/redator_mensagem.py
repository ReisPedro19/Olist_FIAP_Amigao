"""Apoio e geradores do S5 Redator_Mensagem da Reativação (tarefa 20.1; Property 26, parte do S5).

Os rótulos esperados (template preenchido, faltantes) são calculados aqui, por uma referência
independente da produção: nenhum gerador chama ``s5_redator`` para decidir o esperado. Sem rede,
sem credenciais e sem data atual (a Data_Referencia é fixa).

A tarefa 20.6 (qa-testes) consolida a Property 26 com o S6. Este módulo deixa a parte do S5
testável: template aprovado, ``<falta_X>``, limite de 300 caracteres e complemento sem promessa.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

from hypothesis import strategies as st

from olist.agentes.reativacao.s4_oferta import CupomProposto, ResultadoOferta
from olist.dados.sinteticos import Template, ler_config
from olist.llm.adaptador import PerfilLLM, RequisicaoAdaptador, RespostaNormalizada
from olist.llm.gateway import ConfigLLM
from tests.geradores.texto_adversarial import corpus
from tests.relogio import DATA_REFERENCIA_PADRAO

RAIZ: Final = Path(__file__).resolve().parents[2]
SINTETICOS: Final = ler_config(RAIZ / "config" / "sinteticos.yaml")
TEMPLATES_REAIS: Final = SINTETICOS.templates
TERMOS_PROIBIDOS: Final = tuple(t for tipo, t in SINTETICOS.termos if tipo == "proibido")
PERFIL: Final = {"id": "simulado-padrao", "provedor": "simulado", "local": True}
PSEUDO: Final = "cp1_" + "9f2c4b7a1d3e5f60a8b9c0d1e2f30415"
SELLER: Final = "seller_7c1d2e3f"
CANAIS: Final = ("email", "chat", "marketplace")
TONS: Final = ("neutro", "formal", "informal")
LIMITE: Final = 300


def config(**extra: Any) -> ConfigLLM:
    base: dict[str, Any] = {"llm": {"perfil": "simulado-padrao", "retentativas": 0}}
    base.update(extra)
    return ConfigLLM.de_valores(base, {"simulado-padrao": PERFIL}, TERMOS_PROIBIDOS)


def oferta_cross_sell(categoria: str = "utilidades_domesticas") -> ResultadoOferta:
    return ResultadoOferta(
        cliente_pseudo=PSEUDO,
        seller_id=SELLER,
        data_referencia=DATA_REFERENCIA_PADRAO,
        tipo="cross_sell",
        categoria_sugerida=categoria,
        coocorrencia_n=41,
        cupom=None,
        motivo=None,
        criterio="maior_n",
        maior_n=41,
        coocorrencia_minima=30,
        gasto_medio=Decimal("87.30"),
        alcada=None,
    )


def oferta_cupom(
    piso: Decimal = Decimal("10.00"),
    teto: Decimal = Decimal("50.00"),
    valor: Decimal | None = None,
) -> ResultadoOferta:
    return ResultadoOferta(
        cliente_pseudo=PSEUDO,
        seller_id=SELLER,
        data_referencia=DATA_REFERENCIA_PADRAO,
        tipo="cupom",
        categoria_sugerida=None,
        coocorrencia_n=0,
        cupom=CupomProposto(piso if valor is None else valor, piso, teto),
        motivo=None,
        criterio=None,
        maior_n=12,
        coocorrencia_minima=30,
        gasto_medio=None,
        alcada=None,
    )


def oferta_indisponivel() -> ResultadoOferta:
    return ResultadoOferta(
        cliente_pseudo=PSEUDO,
        seller_id=SELLER,
        data_referencia=DATA_REFERENCIA_PADRAO,
        tipo="indisponivel",
        categoria_sugerida=None,
        coocorrencia_n=0,
        cupom=None,
        motivo="cupom_zerado",
        criterio=None,
        maior_n=0,
        coocorrencia_minima=30,
        gasto_medio=None,
        alcada=None,
    )


class Falso:
    """Adaptador que devolve uma saída fixa (ou levanta) e guarda as requisições."""

    def __init__(self, saida: str | Exception) -> None:
        self.saida = saida
        self.requisicoes: list[RequisicaoAdaptador] = []

    def chamar(self, perfil: PerfilLLM, req: RequisicaoAdaptador) -> RespostaNormalizada:
        self.requisicoes.append(req)
        if isinstance(self.saida, Exception):
            raise self.saida
        return RespostaNormalizada(self.saida, "stop", 10, 10, perfil.id, 5)


class Espiao:
    """Envolve outro adaptador e guarda as requisições (para conferir o prompt)."""

    def __init__(self, interno: Any) -> None:
        self.interno = interno
        self.requisicoes: list[RequisicaoAdaptador] = []

    def chamar(self, perfil: PerfilLLM, req: RequisicaoAdaptador) -> RespostaNormalizada:
        self.requisicoes.append(req)
        resposta: RespostaNormalizada = self.interno.chamar(perfil, req)
        return resposta


def complemento(texto: str) -> str:
    return json.dumps({"complemento": texto}, ensure_ascii=False)


# ----------------------------------------------------------------------------------------------
# Referência independente do preenchimento (Req 19.7)
# ----------------------------------------------------------------------------------------------
_CHAVE: Final = re.compile(r"\{([a-z][a-z0-9_]*)\}")


def preenchido_esperado(texto: str, valores: Mapping[str, str]) -> tuple[str, tuple[str, ...]]:
    """Texto com cada ``{X}`` trocado pelo valor ou por ``<falta_X>``, e os faltantes em ordem."""
    faltantes: list[str] = []
    partes: list[str] = []
    fim = 0
    for m in _CHAVE.finditer(texto):
        partes.append(texto[fim : m.start()])
        nome = m.group(1)
        if nome in valores:
            partes.append(valores[nome])
        else:
            marca = f"<falta_{nome}>"
            partes.append(marca)
            if marca not in faltantes:
                faltantes.append(marca)
        fim = m.end()
    partes.append(texto[fim:])
    return "".join(partes).strip(), tuple(faltantes)


# ----------------------------------------------------------------------------------------------
# Gerador da Property 26 (parte do S5)
# ----------------------------------------------------------------------------------------------
#: Nomes legíveis com marca única ("zq..."), para conferir que nenhum valor chega ao prompt.
NOMES_MARCADOS: Final[Mapping[str, str]] = {
    "cama_mesa_banho": "Zqcama, mesa e banho",
    "utilidades_domesticas": "Zqutilidades domésticas",
    "cds_dvds_musicais": "ZQCDs e DVDs musicais",
    "beleza_saude": "Zqbeleza e saúde",
}
#: Pedaços de texto de template aprovados: pt-BR, sem número, sem "!", sem caixa alta.
_PEDACOS: Final = (
    "Olá, tudo bem?",
    "Que tal conhecer as nossas opções?",
    "Elas combinam com a sua última compra.",
    "Fique à vontade para conhecer quando quiser.",
    "Separamos sugestões para você.",
)
_VARIAVEIS_SELLER: Final = ("nome_loja", "assinatura")


def iscas(tipo: str, canal: str) -> tuple[Template, ...]:
    """Templates que o S5 não pode escolher: outro canal, outro tipo e um do Reviews."""
    outro_canal = next(c for c in CANAIS if c != canal)
    outro_tipo = "cupom" if tipo == "cross_sell" else "cross_sell"
    return (
        Template(f"tpl_reativacao_{tipo}_{outro_canal}_isca", outro_canal, "Isca de canal.", ()),
        Template(f"tpl_reativacao_{outro_tipo}_{canal}_isca", canal, "Isca de tipo.", ()),
        Template(f"tpl_atraso_{canal}_isca", canal, "Isca do Reviews.", ()),
    )


@dataclass(frozen=True)
class CasoS5:
    """Uma execução do S5 e o que a referência espera dela."""

    tipo: str
    canal: str
    tom: str
    categoria: str | None
    piso: Decimal
    template: Template
    valores_seller: Mapping[str, str] = field(default_factory=dict)
    #: Complemento devolvido pelo modelo falso. ``None`` usa o Modo_Simulado.
    resposta_modelo: str | None = None

    def oferta(self) -> ResultadoOferta:
        if self.tipo == "cross_sell":
            assert self.categoria is not None
            return oferta_cross_sell(self.categoria)
        return oferta_cupom(self.piso, max(self.piso, Decimal("50.00")))

    def valores_esperados(self) -> dict[str, str]:
        """Referência: o que a REGRA deve aceitar como valor de cada variável."""
        valores: dict[str, str] = {}
        for nome, bruto in self.valores_seller.items():
            valor = " ".join(bruto.split())
            if re.fullmatch(r"[A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ .,&'-]{0,59}", valor):
                valores[nome] = valor
        if self.categoria is not None and self.categoria in NOMES_MARCADOS:
            nome = NOMES_MARCADOS[self.categoria]
            valores["categoria"] = nome if nome[1].isupper() else nome[0].lower() + nome[1:]
        if self.tipo == "cupom" and self.piso > 0:
            inteiro = self.piso == self.piso.to_integral_value()
            texto = str(int(self.piso)) if inteiro else f"{self.piso.normalize():f}"
            valores["cupom"] = texto.replace(".", ",") + "%"
        return valores

    def esperado(self) -> tuple[str, tuple[str, ...]]:
        return preenchido_esperado(self.template.texto, self.valores_esperados())


def _template_de(draw: st.DrawFn, tipo: str, canal: str) -> Template:
    variaveis = draw(
        st.lists(
            st.sampled_from(("categoria", "cupom", *_VARIAVEIS_SELLER)),
            min_size=0,
            max_size=3,
            unique=True,
        )
    )
    pedacos = draw(st.lists(st.sampled_from(_PEDACOS), min_size=1, max_size=4))
    for nome in variaveis:
        # Às vezes a mesma variável aparece duas vezes: ``faltantes`` não repete.
        for _ in range(draw(st.integers(1, 2))):
            frase = f"Sobre {{{nome}}}, conte com a gente."
            pedacos.insert(draw(st.integers(0, len(pedacos))), frase)
    texto = " ".join(pedacos)
    # Enchimento para chegar perto do limite de 300 (bordas 298 a 301 entram por @example).
    if draw(st.booleans()):
        alvo = draw(st.integers(len(texto), max(len(texto), LIMITE + 30)))
        while len(texto) + len(" Obrigado.") <= alvo:
            texto += " Obrigado."
    return Template(f"tpl_reativacao_{tipo}_{canal}_gerado", canal, texto, tuple(variaveis))


@st.composite
def casos_s5(draw: st.DrawFn) -> CasoS5:
    tipo = draw(st.sampled_from(("cross_sell", "cupom")))
    canal = draw(st.sampled_from(CANAIS))
    categoria = draw(
        st.one_of(
            st.sampled_from(sorted(NOMES_MARCADOS)),
            st.sampled_from([c["texto"] for c in corpus()]),
            st.just("Categoria Fora Do Formato"),
        )
    )
    piso = Decimal(draw(st.integers(min_value=0, max_value=10_000))) / 100
    seller = draw(
        st.dictionaries(
            st.sampled_from(_VARIAVEIS_SELLER),
            st.one_of(
                st.sampled_from(["Zqloja da esquina", "Zqcasa e cia", "Zqarte & cor"]),
                st.sampled_from([c["texto"] for c in corpus()]),
                st.just("contato@loja.com"),
                st.just("Loja 11 99999-0000"),
            ),
            max_size=2,
        )
    )
    resposta = draw(
        st.one_of(
            st.none(),
            st.sampled_from(
                [
                    "Conte com a gente se precisar de ajuda.",
                    "Você vai comprar de novo com certeza!",
                    "Ganhe frete grátis só hoje.",
                    "Acesse www.loja.com.br agora 😀",
                    "Separamos ² opções para você.",
                    "x" * 200,
                    *[c["texto"] for c in corpus()],
                ]
            ),
            st.text(max_size=150),
        )
    )
    if tipo == "cross_sell" and categoria is None:  # pragma: no cover - o gerador não dá None
        categoria = "beleza_saude"
    return CasoS5(
        tipo=tipo,
        canal=canal,
        tom=draw(st.sampled_from(TONS)),
        categoria=categoria,
        piso=piso,
        template=_template_de(draw, tipo, canal),
        valores_seller=seller,
        resposta_modelo=resposta,
    )


def caso_com_tamanho(tamanho: int, *, resposta: str | None = None) -> CasoS5:
    """Caso de borda: template sem variável com exatamente ``tamanho`` caracteres."""
    base = "Olá, tudo bem? Separamos sugestões para você."
    texto = base + " " + "a" * (tamanho - len(base) - 2) + "."
    assert len(texto) == tamanho
    return CasoS5(
        tipo="cross_sell",
        canal="email",
        tom="neutro",
        categoria="beleza_saude",
        piso=Decimal("10.00"),
        template=Template("tpl_reativacao_cross_sell_email_borda", "email", texto, ()),
        resposta_modelo=resposta,
    )


def valores_que_nao_vao_ao_prompt(caso: CasoS5) -> Sequence[str]:
    """Valores de variável com marca única: nenhum deles pode aparecer no prompt."""
    return [v for v in caso.valores_esperados().values() if v.lower().startswith("zq")]
