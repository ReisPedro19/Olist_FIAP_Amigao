"""Geradores do Amigão com IA (tarefa 13.5; Properties 15, 40, 60, 61 e 62).

Cobrem as linhas "Preco_Alvo e textos do S6" e "Formulário do Amigão" da tabela "Geradores
principais" do design. Nada aqui abre rede, lê a data atual ou dorme: o Gateway_LLM roda com
adaptador falso (devolve a saída gerada) e relógio injetado. O Modo_Simulado não serve de teste
para guardrails, porque ele só produz texto válido.

**Preços.** Todo valor monetário nasce como inteiro em centavos e vira texto por um formatador
próprio (``formatos_do_valor``). Nenhum gerador usa ``formatar_brl`` nem outra função do código de
produção para decidir o que é certo: o rótulo de cada saída (aceita ou reprovada) vem de como ela
foi montada.

**Como ampliar.** Para um formato novo de preço, acrescente-o a ``formatos_do_valor``. Para um tipo
novo de saída reprovada do modelo, acrescente uma função ao ``_REPROVADAS`` de ``saidas_do_modelo``.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Final

from hypothesis import assume
from hypothesis import strategies as st

from olist.agentes.amigao import s6_explicador as s6
from olist.llm.adaptador import PerfilLLM, RequisicaoAdaptador
from olist.llm.fallback import ExecutorCadeia
from olist.llm.gateway import ConfigLLM, GatewayLLM
from tests.geradores.falsos_llm import AdaptadorFixo, RelogioMonotonico
from tests.relogio import DATA_REFERENCIA_PADRAO

PERFIL_SIMULADO: Final = {"id": "simulado-padrao", "provedor": "simulado", "local": True}
CATEGORIAS_DO_MOTIVO: Final = ("dados_insuficientes", "sem_vendas", "categoria_ausente")
NIVEIS: Final = ("alta", "media", "baixa")

# ----------------------------------------------------------------------------------------------
# Valores monetários em vários formatos pt-BR (e os de inglês que o S6 também aceita)
# ----------------------------------------------------------------------------------------------


def _milhar(reais: int, separador: str) -> str:
    return f"{reais:,}".replace(",", separador)


def decimal_de(centavos: int) -> Decimal:
    return Decimal(centavos) / 100


def texto_sql(centavos: int) -> str:
    """Valor como o SQL entrega (duas casas, ponto)."""
    return f"{centavos // 100}.{centavos % 100:02d}"


def formatos_do_valor(centavos: int) -> list[str]:
    """Formas de escrever o mesmo valor que um modelo escreveria, sem o prefixo ``R$``.

    Cada item é um número, e o texto que o cerca decide se ele é monetário.
    """
    reais, cents = divmod(centavos, 100)
    pt = f"{_milhar(reais, '.')},{cents:02d}"
    en = f"{_milhar(reais, ',')}.{cents:02d}"
    formas = [pt, f"{reais},{cents:02d}", f"{reais}.{cents:02d}"]
    if reais >= 1000:
        formas.append(en)
    if cents % 10 == 0:
        formas += [f"{_milhar(reais, '.')},{cents // 10}", f"{reais}.{cents // 10}"]
        formas.append(f"{reais},{cents // 10}")
    if cents == 0:
        formas += [str(reais), _milhar(reais, ".")]
    return list(dict.fromkeys(formas))


def com_marcador(valor: str) -> list[str]:
    """O valor com cada marcador de moeda que o texto pode trazer."""
    return [f"R$ {valor}", f"R${valor}", f"{valor} reais", f"BRL {valor}", valor]


def formatar_reais(centavos: int) -> str:
    """``R$ 1.234,50``: o formato do card_resumo, escrito aqui e não importado da produção."""
    reais, cents = divmod(centavos, 100)
    return f"R$ {_milhar(reais, '.')},{cents:02d}"


# ----------------------------------------------------------------------------------------------
# Entrada estruturada do S6 (saídas de S2 a S5)
# ----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class EntradaS6:
    """Saídas de S2 a S5 e os centavos que as geraram."""

    nivel: str
    alvo: int | None
    motivo: str | None
    p25: int
    p75: int
    frete: int
    tem_faixa: bool
    tem_frete: bool
    dados_insuficientes: bool
    fora_faixa: bool
    sinal_pesa: bool
    preco_seller: int

    @property
    def faixa_valores(self) -> tuple[int, ...]:
        return (self.p25, self.p75) if self.tem_faixa else ()

    @property
    def frete_valor(self) -> int | None:
        return self.frete if self.tem_frete else None

    def argumentos(self) -> dict[str, Any]:
        benchmark = {
            "p25": float(decimal_de(self.p25)),
            "p50": float(decimal_de((self.p25 + self.p75) // 2)),
            "p75": float(decimal_de(self.p75)),
            "n": 45,
            "dados_insuficientes": not self.tem_faixa,
        }
        frete = {
            "frete_medio": float(decimal_de(self.frete)),
            "frete_sobre_preco_pct": 18.5,
            "amostra_baixa": not self.tem_frete,
        }
        risco = {"agregado": {"classe": "media"}}
        confianca = {
            "n_min": 40,
            "confianca_agente": self.nivel,
            "dados_insuficientes": self.dados_insuficientes,
            "limites_ativos": {"fora_faixa": self.fora_faixa, "sinal_pesa": self.sinal_pesa},
            "preco_alvo": None if self.alvo is None else texto_sql(self.alvo),
            "motivo_preco_alvo": self.motivo,
        }
        return {"benchmark": benchmark, "frete": frete, "risco": risco, "confianca": confianca}

    def visao(self) -> s6.VisaoAnalise:
        a = self.argumentos()
        return s6.montar_visao(a["benchmark"], a["frete"], a["risco"], a["confianca"])


_centavos = st.integers(min_value=1, max_value=12_000_000)
_centavos_de_borda = st.sampled_from([1, 99, 100, 101, 999, 1000, 8990, 99999, 100000, 123450])


@st.composite
def entradas_s6(
    draw: st.DrawFn, *, com_flags: bool = True, com_alvo: bool | None = None
) -> EntradaS6:
    """Entrada do S6 com ou sem Preco_Alvo, com ou sem faixa e frete, em qualquer confiança.

    ``com_flags=False`` desliga as afirmações obrigatórias além do preço (dados insuficientes,
    fora da faixa, frete pesa), para os casos em que o modelo precisa ser aceito sem complemento.
    """
    alvo_presente = draw(st.booleans()) if com_alvo is None else com_alvo
    alvo = draw(st.one_of(_centavos, _centavos_de_borda)) if alvo_presente else None
    p25 = draw(st.one_of(_centavos, _centavos_de_borda))
    p75 = draw(st.integers(min_value=p25, max_value=p25 + 5_000_000))
    frete = draw(st.one_of(_centavos, _centavos_de_borda))
    flag = st.booleans() if com_flags else st.just(False)
    nivel = draw(st.sampled_from(NIVEIS))
    preco_seller = draw(_centavos)
    return EntradaS6(
        nivel=nivel,
        alvo=alvo,
        motivo=None if alvo is not None else draw(st.sampled_from(CATEGORIAS_DO_MOTIVO)),
        p25=p25,
        p75=p75,
        frete=frete,
        tem_faixa=draw(st.booleans()),
        tem_frete=draw(st.booleans()),
        dados_insuficientes=draw(flag),
        fora_faixa=draw(flag),
        sinal_pesa=draw(flag),
        preco_seller=preco_seller,
    )


# ----------------------------------------------------------------------------------------------
# Execução do S6 com adaptador falso
# ----------------------------------------------------------------------------------------------


def config_do_gateway(**llm: Any) -> ConfigLLM:
    base: dict[str, Any] = {"llm": {"perfil": "simulado-padrao", "retentativas": 0, **llm}}
    return ConfigLLM.de_valores(base, {"simulado-padrao": PERFIL_SIMULADO})


def gateway_com_saida(saida: str) -> tuple[GatewayLLM, AdaptadorFixo]:
    """Gateway real, relógio injetado, cujo único provedor devolve ``saida`` sem alterar nada."""
    adaptador = AdaptadorFixo(saida)
    relogio = RelogioMonotonico()
    executor = ExecutorCadeia(relogio=relogio, esperar=lambda _s: None)
    return GatewayLLM({"simulado": adaptador}, executor=executor), adaptador


def explicar_com(
    entrada: EntradaS6, saida: str, data: date = DATA_REFERENCIA_PADRAO
) -> tuple[s6.ExplicacaoAmigao, list[tuple[PerfilLLM, RequisicaoAdaptador]]]:
    gateway, adaptador = gateway_com_saida(saida)
    resultado = s6.explicar(
        gateway, config_do_gateway(), data_referencia=data, **entrada.argumentos()
    )
    return resultado, adaptador.chamadas


def json_do_modelo(frases: list[str], bullets: list[str], **extra: Any) -> str:
    return json.dumps({"frases": frases, "bullets": bullets, **extra}, ensure_ascii=False)


# ----------------------------------------------------------------------------------------------
# Saídas do modelo: aceitas e reprovadas, com o rótulo vindo da montagem
# ----------------------------------------------------------------------------------------------

_FRASES_DO_ALVO: Final = (
    "O preço sugerido é {v}.",
    "Sugerimos o preço de {v} para esta categoria.",
    "O preço sugerido é {v}. Use como referência: a confiança é média.",
    "A sugestão é fraca. O preço sugerido é {v} e serve só como referência.",
    "Preço sugerido: {v}",
)
_FRASES_DA_FAIXA: Final = (
    "A faixa dos últimos 90 dias vai de {a} a {b}.",
    "O preço da faixa dos últimos 90 dias fica entre {a} e {b}.",
)
_FRASES_DO_FRETE: Final = (
    "O frete médio é {v}.",
    "O frete da categoria custa em média {v}.",
)
_FRASES_NEUTRAS: Final = (
    "A análise usa só as vendas comparáveis dos últimos 90 dias.",
    "Confira o resultado antes de decidir.",
    "Os valores vêm das vendas já registradas.",
)
_FRASES_SUGERINDO_OUTRO: Final = (
    "Sugiro cobrar {v}.",
    "O preço ideal é {v}.",
    "Recomendo anunciar por {v}.",
    "Coloque {v}.",
    "Use {v} como preço.",
    "O preço sugerido é {v}, mas {v} também serve.",
)
_FRASES_DO_SELLER: Final = (
    "O seu preço de {v} já é bom.",
    "Mantenha o preço de {v}.",
    "Seu preço atual é {v}.",
)


@dataclass(frozen=True)
class SaidaDoModelo:
    """Texto que o provedor devolveria e o que a Property 60 espera dele."""

    texto: str
    aceita: bool
    categoria: str
    #: Valores monetários que o modelo citou, em centavos (para a checagem final).
    citados: tuple[int, ...] = field(default=())


def _bullet_neutro(i: int) -> str:
    return _FRASES_NEUTRAS[i % len(_FRASES_NEUTRAS)]


def _preco_escrito(draw: st.DrawFn, centavos: int) -> str:
    valor = draw(st.sampled_from(formatos_do_valor(centavos)))
    return draw(st.sampled_from(com_marcador(valor)))


@st.composite
def _frase_do_alvo(draw: st.DrawFn, centavos: int) -> str:
    valor = draw(st.sampled_from(formatos_do_valor(centavos)))
    # Sem marcador de moeda o número só é monetário pela palavra de preço ao redor.
    marcadores = com_marcador(valor)
    escolhido = draw(st.sampled_from(marcadores))
    modelo = draw(st.sampled_from(_FRASES_DO_ALVO))
    return modelo.format(v=escolhido)


def _vizinhos(centavos: int) -> list[int]:
    # Um centavo acima e abaixo pesam mais: é o erro que um arredondamento ruim produz.
    return [
        c
        for c in (
            centavos - 1,
            centavos + 1,
            centavos - 1,
            centavos + 1,
            centavos - 10,
            centavos + 10,
        )
        if c > 0
    ]


@st.composite
def saidas_aceitas(draw: st.DrawFn, e: EntradaS6) -> SaidaDoModelo:
    """Saída que cumpre tudo: só o Preco_Alvo (ou a faixa e o frete descritos) como valor."""
    frases: list[str] = []
    citados: list[int] = []
    if e.alvo is not None:
        frases.append(draw(_frase_do_alvo(e.alvo)))
        citados.append(e.alvo)
    else:
        frases.append(f"Não há preço sugerido: {e.visao().motivo_preco_alvo}.")
    bullets: list[str] = []
    if e.tem_faixa and draw(st.booleans()):
        a = draw(st.sampled_from(com_marcador(draw(st.sampled_from(formatos_do_valor(e.p25))))))
        b = draw(st.sampled_from(com_marcador(draw(st.sampled_from(formatos_do_valor(e.p75))))))
        if "reais" not in a and "BRL" not in a and a.replace(".", "").replace(",", "").isdigit():
            a = f"R$ {a}"
        bullets.append(draw(st.sampled_from(_FRASES_DA_FAIXA)).format(a=a, b=b))
        citados += [e.p25, e.p75]
    if e.tem_frete and draw(st.booleans()):
        bullets.append(draw(st.sampled_from(_FRASES_DO_FRETE)).format(v=f"R$ {texto_br(e.frete)}"))
        citados.append(e.frete)
    bullets.append(_bullet_neutro(draw(st.integers(0, 2))))
    if draw(st.booleans()):
        frases.append(_FRASES_NEUTRAS[draw(st.integers(0, 2))])
    return SaidaDoModelo(json_do_modelo(frases, bullets[:3]), True, "aceita", tuple(citados))


def texto_br(centavos: int) -> str:
    reais, cents = divmod(centavos, 100)
    return f"{_milhar(reais, '.')},{cents:02d}"


def _reprovada_por_vizinho(draw: st.DrawFn, e: EntradaS6) -> tuple[str, str, int]:
    """Preço um centavo (ou dez) acima ou abaixo do Preco_Alvo."""
    alvo = e.alvo if e.alvo is not None else e.preco_seller
    outro = draw(st.sampled_from(_vizinhos(alvo)))
    return (
        draw(st.sampled_from(_FRASES_DO_ALVO)).format(v=_preco_escrito(draw, outro)),
        ("vizinho"),
        outro,
    )


def _reprovada_por_tres_casas(draw: st.DrawFn, e: EntradaS6) -> tuple[str, str, int]:
    alvo = e.alvo if e.alvo is not None else e.preco_seller
    milesimos = alvo * 10 + draw(st.sampled_from([-1, 1, 5, -5]))
    reais, resto = divmod(milesimos, 1000)
    valor = f"{_milhar(reais, '.')},{resto:03d}"
    return f"O preço sugerido é R$ {valor}.", "tres_casas", alvo


def _reprovada_por_faixa_como_sugestao(draw: st.DrawFn, e: EntradaS6) -> tuple[str, str, int]:
    candidatos = [v for v in (e.p25, e.p75) if v != e.alvo] or [e.preco_seller]
    escolhido = draw(st.sampled_from(candidatos))
    return (
        draw(st.sampled_from(_FRASES_SUGERINDO_OUTRO)).format(v=_preco_escrito(draw, escolhido)),
        "faixa_como_sugestao",
        escolhido,
    )


def _reprovada_por_preco_do_seller(draw: st.DrawFn, e: EntradaS6) -> tuple[str, str, int]:
    return (
        draw(st.sampled_from(_FRASES_DO_SELLER)).format(v=_preco_escrito(draw, e.preco_seller)),
        "preco_do_seller",
        e.preco_seller,
    )


def _reprovada_por_extenso(draw: st.DrawFn, e: EntradaS6) -> tuple[str, str, int]:
    palavra = draw(st.sampled_from(["noventa", "cem", "duzentos", "oitenta e nove"]))
    return f"O preço sugerido é {palavra} reais.", "extenso", 0


def _reprovada_por_numero_inventado(draw: st.DrawFn, e: EntradaS6) -> tuple[str, str, int]:
    n = draw(st.integers(min_value=1001, max_value=99_999))
    return f"Há {n} vendas comparáveis na categoria.", "numero_inventado", 0


def _reprovada_com_dois_valores(draw: st.DrawFn, e: EntradaS6) -> tuple[str, str, int]:
    outro = draw(st.sampled_from(_vizinhos(e.alvo if e.alvo is not None else e.preco_seller)))
    base = e.alvo if e.alvo is not None else outro + 1
    return (
        f"O preço sugerido é {formatar_reais(base)}, mas você pode cobrar {formatar_reais(outro)}.",
        "dois_valores",
        outro,
    )


_REPROVADAS: Final = (
    _reprovada_por_vizinho,
    _reprovada_por_vizinho,
    _reprovada_por_vizinho,
    _reprovada_por_tres_casas,
    _reprovada_por_faixa_como_sugestao,
    _reprovada_por_preco_do_seller,
    _reprovada_por_extenso,
    _reprovada_por_numero_inventado,
    _reprovada_com_dois_valores,
)


@st.composite
def saidas_reprovadas(draw: st.DrawFn, e: EntradaS6) -> SaidaDoModelo:
    """Saída com uma frase ruim, em frases ou em bullets, ao lado de uma frase boa."""
    frase_ruim, categoria, citado = draw(st.sampled_from(_REPROVADAS))(draw, e)
    # Um valor que por acaso é o Preco_Alvo não é uma saída ruim: o rótulo precisa ser verdadeiro.
    assume(citado != e.alvo)
    boa = (
        draw(_frase_do_alvo(e.alvo))
        if e.alvo is not None
        else f"Não há preço sugerido: {e.visao().motivo_preco_alvo}."
    )
    onde = draw(st.sampled_from(["frases", "bullets", "so_frases"]))
    if onde == "frases":
        texto = json_do_modelo([boa, frase_ruim], [_bullet_neutro(0)])
    elif onde == "bullets":
        texto = json_do_modelo([boa], [frase_ruim])
    else:
        texto = json_do_modelo([frase_ruim], [_bullet_neutro(1)])
    return SaidaDoModelo(texto, False, categoria, (citado,))


@st.composite
def saidas_com_card_resumo(draw: st.DrawFn, e: EntradaS6) -> SaidaDoModelo:
    """Modelo que escreve o ``card_resumo`` (campo que é só da REGRA), com valor igual ou não."""
    ok = draw(_frase_do_alvo(e.alvo)) if e.alvo is not None else "Sem preço sugerido."
    errado = (e.alvo or e.preco_seller) + draw(st.sampled_from([1, 100, 7]))
    resumo = {
        "preco_alvo": formatar_reais(errado),
        "faixa": "R$ 1,00 a R$ 2,00",
        "frete": "R$ 3,00",
        "risco": "baixa",
        "confianca": "alta",
    }
    return SaidaDoModelo(
        json_do_modelo([ok], [_bullet_neutro(2)], card_resumo=resumo), False, "card_resumo"
    )


@st.composite
def saidas_do_modelo(draw: st.DrawFn, e: EntradaS6) -> SaidaDoModelo:
    tipo = draw(st.sampled_from(["aceita", "aceita", "reprovada", "reprovada", "card_resumo"]))
    if tipo == "aceita":
        return draw(saidas_aceitas(e))
    if tipo == "reprovada":
        return draw(saidas_reprovadas(e))
    return draw(saidas_com_card_resumo(e))


# ----------------------------------------------------------------------------------------------
# Leitura independente de valores monetários (oráculo da Property 60)
# ----------------------------------------------------------------------------------------------


def valor_do_token(token: str) -> Decimal | None:
    """Valor de um número em pt-BR ou inglês, escrito aqui só para o oráculo do teste."""
    token = token.strip(".,")
    if not token:
        return None
    if "," in token and "." in token:
        decimal = "," if token.rfind(",") > token.rfind(".") else "."
        milhar = "." if decimal == "," else ","
        token = token.replace(milhar, "").replace(decimal, ".")
    elif "," in token:
        partes = token.split(",")
        token = (
            token.replace(",", ".") if len(partes[-1]) != 3 or len(partes) == 2 else "".join(partes)
        )
    elif token.count(".") > 1 or (token.count(".") == 1 and len(token.split(".")[1]) == 3):
        token = token.replace(".", "")
    try:
        return Decimal(token)
    except ArithmeticError:
        return None


def centavos_de(valor: Decimal) -> Decimal:
    return (valor * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def decimais_do_resumo(texto: str) -> list[Decimal]:
    import re

    achados = [valor_do_token(t) for t in re.findall(r"\d[\d.,]*", texto)]
    return [v for v in achados if v is not None]


def valores_com_marcador(texto: str) -> list[Decimal]:
    """Valores escritos com ``R$`` ou seguidos de ``reais``, em ordem."""
    import re

    marcados = re.findall(r"(?:R\$|BRL)\s*(\d[\d.,]*)|(\d[\d.,]*)\s*reais", texto)
    valores = [valor_do_token(a or b) for a, b in marcados]
    return [v for v in valores if v is not None]


# ----------------------------------------------------------------------------------------------
# Property 15: confiança e dados insuficientes
# ----------------------------------------------------------------------------------------------


@st.composite
def combinacoes_de_confianca(draw: st.DrawFn) -> EntradaS6:
    """Qualquer combinação de ``confianca_agente`` e ``dados_insuficientes``, mesmo as que o S5
    não produz (alta com dados insuficientes), porque a propriedade vale para todas."""
    return draw(entradas_s6())


# ----------------------------------------------------------------------------------------------
# Property 40: orçamento de latência da configuração do Amigão
# ----------------------------------------------------------------------------------------------

ORCAMENTO_MS: Final = 3000


@dataclass(frozen=True)
class ConfigDeLatencia:
    """Parâmetros de tempo da Cadeia_Fallback do S6 e do SQL e REGRA do Amigão."""

    timeout_ms: int
    timeout_total_ms: int | None
    retentativas: int
    fallback: tuple[str, ...]
    sql_regra_ms: int | None
    no_subagente: bool

    def soma_ms(self, padrao_sql_ms: int) -> int:
        """Oráculo: tempo do S6 mais SQL e REGRA, como o design define (Req 33.3 a 33.5)."""
        if self.timeout_total_ms is not None:
            s6_ms = self.timeout_total_ms
        else:
            s6_ms = self.timeout_ms * (self.retentativas + 1) * (1 + len(self.fallback))
        sql = self.sql_regra_ms if self.sql_regra_ms is not None else padrao_sql_ms
        return s6_ms + sql


_PERFIS_EXTRAS: Final = ("openai-gpt", "ollama-local")


@st.composite
def configs_de_latencia(draw: st.DrawFn) -> ConfigDeLatencia:
    """Somas abaixo, em cima (3000 exato) e acima do orçamento, com e sem ``timeout_total_ms``."""
    sql = draw(st.one_of(st.none(), st.integers(0, 3500), st.sampled_from([0, 1000, 2999, 3000])))
    sql_efetivo = 1000 if sql is None else sql
    timeout = draw(st.integers(min_value=1, max_value=3500))
    retentativas = draw(st.integers(0, 2))
    fallback = tuple(draw(st.lists(st.sampled_from(_PERFIS_EXTRAS), unique=True, max_size=2)))
    com_total = draw(st.booleans())
    if com_total:
        alvo = draw(st.sampled_from([ORCAMENTO_MS - sql_efetivo, ORCAMENTO_MS - sql_efetivo + 1]))
        total: int | None = draw(
            st.one_of(
                st.integers(min_value=timeout, max_value=timeout + 4000),
                st.just(max(alvo, timeout)),
                st.just(max(alvo - 1, timeout)),
            )
        )
    else:
        total = None
    return ConfigDeLatencia(
        timeout_ms=timeout,
        timeout_total_ms=total,
        retentativas=retentativas,
        fallback=fallback,
        sql_regra_ms=sql,
        no_subagente=draw(st.booleans()),
    )


# ----------------------------------------------------------------------------------------------
# Property 62: formulário do Amigão
# ----------------------------------------------------------------------------------------------

OPERACOES_DO_FORMULARIO: Final = ("abrir", "confirmar", "cancelar", "editar")


@dataclass(frozen=True)
class CenarioDoFormulario:
    """Preco_Alvo do Card (``None`` = nulo), preço inicial do campo e a sequência de ações."""

    alvo: int | None
    preco_inicial: str
    operacoes: tuple[tuple[str, str | None], ...]


_precos_digitados = st.one_of(
    st.integers(1, 1_000_000).map(texto_sql),
    st.sampled_from(["", "0.00", "89.90", "90.00", "1.00"]),
)


@st.composite
def cenarios_do_formulario(draw: st.DrawFn) -> CenarioDoFormulario:
    alvo = draw(st.one_of(st.none(), st.just(8990), _centavos))
    inicial = draw(_precos_digitados)
    if alvo is not None and draw(st.booleans()):
        inicial = texto_sql(alvo)
    operacoes: list[tuple[str, str | None]] = []
    for _ in range(draw(st.integers(1, 12))):
        nome = draw(st.sampled_from(OPERACOES_DO_FORMULARIO))
        operacoes.append((nome, draw(_precos_digitados) if nome == "editar" else None))
    return CenarioDoFormulario(alvo, inicial, tuple(operacoes))


Json = Mapping[str, Any]


# ----------------------------------------------------------------------------------------------
# Property 61: cadastro, snapshot do banco e sequência de sinais
# ----------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class SnapshotDoBanco:
    """Linhas que o SQL de S2, S3 e S4 devolveria (``tests.api.apoio_amigao.FonteFalsa``)."""

    benchmark: dict[str, Any]
    frete: dict[str, Any]
    risco: list[dict[str, Any]]


@st.composite
def snapshots_do_banco(draw: st.DrawFn) -> SnapshotDoBanco:
    """Categoria com muitas, poucas ou nenhuma venda; frete e risco em qualquer classe."""
    n = draw(st.sampled_from([0, 9, 29, 30, 31, 45, 45, 45, 200, 201]))
    p25 = draw(st.integers(min_value=100, max_value=500_000))
    p50 = draw(st.integers(min_value=p25, max_value=p25 + 500_000))
    p75 = draw(st.integers(min_value=p50, max_value=p50 + 500_000))
    benchmark = {
        "categoria_existe": draw(st.booleans()) or n > 0,
        "n": n,
        "preco_min": decimal_de(p25 // 2),
        "p25": decimal_de(p25),
        "p50": decimal_de(p50),
        "p75": decimal_de(p75),
        "preco_max": decimal_de(p75 * 2),
        "preco_alvo": decimal_de(p50),
        "n_ate_preco": draw(st.integers(min_value=0, max_value=n)),
    }
    amostra = draw(st.sampled_from([0, 5, 29, 30, 40, 100]))
    frete = {
        "categoria_existe": True,
        "n": amostra,
        "soma_frete": decimal_de(draw(st.integers(0, 500_000)) * max(amostra, 1)),
        "frete_p75": decimal_de(draw(st.integers(0, 50_000))),
        "mediana_categoria": decimal_de(draw(st.integers(0, 50_000))),
    }
    risco = []
    for uf in ("SP", "RJ", "MG"):
        total = draw(st.sampled_from([0, 10, 50, 300]))
        risco.append(
            {
                "uf_destino": uf,
                "n": total,
                "atrasados": draw(st.integers(0, total)),
                "prazo_medio_dias": 12.0,
                "pedidos_categoria": total,
            }
        )
    return SnapshotDoBanco(benchmark, frete, risco)


@st.composite
def cadastros_do_amigao(draw: st.DrawFn) -> dict[str, Any]:
    """Campos do formulário (categoria conhecida ou não, preço dentro e fora da faixa)."""
    return {
        "categoria": draw(
            st.sampled_from(["cama_mesa_banho"] * 4 + ["moveis_escritorio", "desconhecida"])
        ),
        "preco": draw(st.sampled_from([0.01, 1, 89.9, 95, 150.5, 1234.56, 99999.99])),
        "peso_g": draw(st.sampled_from([50, 1200, 30000])),
        "altura_cm": draw(st.sampled_from([1, 10, 100])),
        "largura_cm": draw(st.sampled_from([1, 30, 100])),
        "comprimento_cm": draw(st.sampled_from([1, 40, 100])),
        "uf_vendedor": draw(st.sampled_from(["SP", "RJ", "MG", "BA", "RS"])),
    }


TIPOS_DE_SINAL_DO_AMIGAO: Final = ("padrao_recorrente", "log_de_jornada", "risco_logistico_alto")
