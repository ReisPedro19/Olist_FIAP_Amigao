"""Amigão S6 Explicador_Amigao: Subagente_IA que só redige (Req 8.1 a 8.4, 8.6 a 8.8, 8.10, 8.11).

Contrato: ``contratos/subagentes/amigao_s6_explicador_amigao.json``. Prompt versionado em
``prompts/explicador_amigao/v1.md`` (``prompt_id`` e ``prompt_versao`` seguem na requisição ao
Gateway_LLM). O S6 recebe as saídas de S2 a S5 (``como_dict()``) e nunca calcula nem altera um
número de negócio: todo número do texto vem do contexto. Sem rede, sem data atual, sem PII.

**O que o modelo escreve.** ``frases`` e ``bullets``. O esquema enviado ao Gateway é o do contrato
sem ``card_resumo``, porque o ``card_resumo`` é só formatação dos campos de S2 a S5 (Req 8.8) e a
REGRA o monta, então cada número dele é igual ao campo de origem e nenhum guardrail precisa
confirmá-lo. A saída final tem os três campos e valida no esquema completo do contrato.

**Tom (Req 8.2, 8.3).** Direto só com ``confianca_agente`` alta e sem ``dados_insuficientes``. Nos
demais casos o tom é neutro-conservador, e com confiança baixa o texto diz que a sugestão é fraca
e não afirma o preço com segurança.

**Afirmações obrigatórias (Req 8.4, 8.6, 8.10, 8.11).** O Preco_Alvo (ou o motivo de ele não
existir), "dados insuficientes" com a sugestão de acumular vendas, "fora da faixa" e "frete pesa"
precisam estar no texto quando o dado pede. Se a saída do modelo aceita pelo Gateway não traz uma
delas, o S6 acrescenta a frase da REGRA, a mesma do Texto_Padrao. Se mesmo assim não couber nos
limites de 3 frases e 3 bullets, o resultado é o Texto_Padrao.

**Texto_Padrao.** Quando o Gateway degrada (IA desligada, orçamento, falha da cadeia, saída
reprovada), o texto é montado aqui, sem IA, só com os números do contexto, nas mesmas regras de tom
e de conteúdo. ``ExplicacaoAmigao.texto_padrao`` é verdadeiro e o Card mostra "texto padrão, sem
IA" (FE Req 23). A etapa fica com status ``degradado`` na Trilha_Pipeline.

**Guardrails.** Valem os comuns do Gateway (PII, termos proibidos, emojis, limite de frases, número
ausente da entrada). ``config_do_s6`` é o ponto em que a tarefa 13.2 acrescenta a guarda do
Preco_Alvo e os conteúdos proibidos do S6 (Req 8.5, 8.9).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

from olist.agentes.amigao.s2_benchmark_preco import JANELA_DIAS
from olist.llm.gateway import ConfigLLM, GatewayLLM, RequisicaoLLM

_RAIZ_REPO: Final = Path(__file__).resolve().parents[4]
CONTRATO_S6: Final = _RAIZ_REPO / "contratos" / "subagentes" / "amigao_s6_explicador_amigao.json"
PASTA_PROMPTS: Final = _RAIZ_REPO / "prompts" / "explicador_amigao"

AGENTE_ID: Final = "amigao"
SUBAGENTE_ID: Final = "explicador_amigao"
TAREFA: Final = "explicar"
PROMPT_ID: Final = "explicador_amigao"
PROMPT_VERSAO: Final = 1

TOM_DIRETO: Final = "direto"
TOM_NEUTRO_CONSERVADOR: Final = "neutro_conservador"

NAO_DISPONIVEL: Final = "não disponível"
MAX_FRASES: Final = 3
MAX_BULLETS: Final = 3
#: "Cerca de 350 caracteres" (Req 8.1) com 20% de folga para o modelo. Premissa a calibrar.
MAX_CARACTERES_TOTAL: Final = 420

#: Motivo de degradação quando o texto do modelo não cobre uma afirmação obrigatória.
MOTIVO_COMPLEMENTO_INSUFICIENTE: Final = "complemento_insuficiente"

_NIVEL: Final[Mapping[str, str]] = {"alta": "alta", "media": "média", "baixa": "baixa"}
_MOTIVO_PRECO_ALVO: Final[Mapping[str, str]] = {
    "dados_insuficientes": "dados insuficientes",
    "sem_vendas": f"sem vendas na categoria nos últimos {JANELA_DIAS} dias",
    "categoria_ausente": "categoria fora da base da plataforma",
}
_MOTIVO_PADRAO: Final = "dados insuficientes"
_BULLET_SEM_FATOS: Final = "Revise os dados do cadastro antes de decidir."

_DUAS_CASAS: Final = Decimal("0.01")


# ----------------------------------------------------------------------------------------------
# Prompt e esquema
# ----------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class PromptVersionado:
    id: str
    versao: int
    texto: str


def ler_prompt(caminho: Path) -> PromptVersionado:
    """Lê um prompt em markdown com cabeçalho ``id`` e ``versao`` entre linhas ``---``."""
    bruto = caminho.read_text(encoding="utf-8")
    partes = bruto.split("---\n", 2)
    if len(partes) != 3 or partes[0] != "":
        raise ValueError(f"prompt sem cabeçalho: {caminho.name}")
    meta = dict(linha.split(":", 1) for linha in partes[1].strip().splitlines() if ":" in linha)
    return PromptVersionado(
        id=meta["id"].strip(), versao=int(meta["versao"]), texto=partes[2].strip()
    )


@lru_cache(maxsize=1)
def prompt_do_s6() -> PromptVersionado:
    """Prompt ``v{PROMPT_VERSAO}``. O arquivo e as constantes precisam concordar."""
    prompt = ler_prompt(PASTA_PROMPTS / f"v{PROMPT_VERSAO}.md")
    if (prompt.id, prompt.versao) != (PROMPT_ID, PROMPT_VERSAO):
        raise ValueError("prompt do S6 não bate com PROMPT_ID e PROMPT_VERSAO")
    return prompt


@lru_cache(maxsize=1)
def esquema_do_contrato() -> Mapping[str, Any]:
    """Esquema completo da saída do S6 (frases, bullets e card_resumo)."""
    contrato: Mapping[str, Any] = json.loads(CONTRATO_S6.read_text(encoding="utf-8"))
    return contrato


@lru_cache(maxsize=1)
def esquema_do_modelo() -> Mapping[str, Any]:
    """Esquema que o modelo preenche: o do contrato sem ``card_resumo`` (ver o docstring)."""
    contrato = esquema_do_contrato()
    propriedades = {k: v for k, v in contrato["properties"].items() if k != "card_resumo"}
    return {
        "$schema": contrato["$schema"],
        "type": "object",
        "properties": propriedades,
        "required": [k for k in contrato["required"] if k != "card_resumo"],
        "additionalProperties": False,
    }


def config_do_s6(config: ConfigLLM) -> ConfigLLM:
    """Configuração do Gateway com os guardrails do S6 sobre os da configuração do agente.

    Acrescenta limites de frases, de bullets e de caracteres e preserva termos proibidos e emojis.
    Ponto de extensão da tarefa 13.2 (guarda do Preco_Alvo e conteúdos proibidos do S6).
    """
    base = config.guardrails
    guardrails = replace(
        base,
        max_frases_por_campo={
            **base.max_frases_por_campo,
            "frases": MAX_FRASES,
            "bullets": MAX_BULLETS,
        },
        max_caracteres_total=MAX_CARACTERES_TOTAL,
    )
    return replace(config, guardrails=guardrails)


# ----------------------------------------------------------------------------------------------
# Formatação (só apresentação: nenhum valor muda)
# ----------------------------------------------------------------------------------------------
def formatar_brl(valor: Decimal) -> str:
    """``Decimal("1234.5")`` vira ``"R$ 1.234,50"``."""
    q = valor.quantize(_DUAS_CASAS, rounding=ROUND_HALF_UP)
    inteiro, decimais = f"{abs(q):.2f}".split(".")
    sinal = "-" if q < 0 else ""
    return f"{sinal}R$ {int(inteiro):,}".replace(",", ".") + f",{decimais}"


def _decimal(valor: object) -> Decimal:
    return Decimal(str(valor))


def _valor_do_token(token: str) -> Decimal | None:
    """Valor de um número escrito em pt-BR ou em inglês ("1.234,50", "1234.5", "89,9")."""
    token = token.strip(".,")
    if "," in token and "." in token:
        decimal = "," if token.rfind(",") > token.rfind(".") else "."
        milhar = "." if decimal == "," else ","
        token = token.replace(milhar, "").replace(decimal, ".")
    elif "," in token:
        token = token.replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", token):
        token = token.replace(".", "")
    try:
        return Decimal(token)
    except InvalidOperation:
        return None


def cita_valor(texto: str, valor: Decimal) -> bool:
    """O texto escreve ``valor`` em algum formato, comparado com duas casas."""
    alvo = valor.quantize(_DUAS_CASAS, rounding=ROUND_HALF_UP)
    for token in re.findall(r"\d[\d.,]*", texto):
        achado = _valor_do_token(token)
        if achado is not None and achado.quantize(_DUAS_CASAS, rounding=ROUND_HALF_UP) == alvo:
            return True
    return False


# ----------------------------------------------------------------------------------------------
# Visão da análise: tudo o que o S6 sabe, já em texto de apresentação
# ----------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class VisaoAnalise:
    confianca: str
    dados_insuficientes: bool
    fora_faixa: bool
    sinal_pesa: bool
    n_min: int
    preco_alvo: Decimal | None
    motivo_preco_alvo: str
    faixa: str | None
    frete: str | None
    risco: str | None
    frete_sobre_preco_pct: float | None

    @property
    def tom(self) -> str:
        """Req 8.2 e 8.3."""
        if self.confianca == "alta" and not self.dados_insuficientes:
            return TOM_DIRETO
        return TOM_NEUTRO_CONSERVADOR

    @property
    def preco_texto(self) -> str | None:
        return None if self.preco_alvo is None else formatar_brl(self.preco_alvo)

    def card_resumo(self) -> dict[str, str]:
        """Req 8.8: cada valor é o campo de origem em texto."""
        return {
            "preco_alvo": self.preco_texto or NAO_DISPONIVEL,
            "faixa": self.faixa or NAO_DISPONIVEL,
            "frete": self.frete or NAO_DISPONIVEL,
            "risco": self.risco or NAO_DISPONIVEL,
            "confianca": _NIVEL[self.confianca],
        }

    def contexto(self) -> dict[str, Any]:
        """Contexto estruturado enviado ao Gateway: só números calculados e rótulos, sem PII."""
        return {
            "tom": self.tom,
            "confianca": self.confianca,
            "dados_insuficientes": self.dados_insuficientes,
            "fora_faixa": self.fora_faixa,
            "sinal_pesa": self.sinal_pesa,
            "preco_alvo": None if self.preco_alvo is None else format(self.preco_alvo, "f"),
            "preco_alvo_texto": self.preco_texto,
            "motivo_preco_alvo": None if self.preco_alvo is not None else self.motivo_preco_alvo,
            "faixa": self.faixa,
            "frete": self.frete,
            "frete_sobre_preco_pct": self.frete_sobre_preco_pct,
            "risco": self.risco,
            "vendas_comparaveis": self.n_min,
            "janela_dias": JANELA_DIAS,
        }


def montar_visao(
    benchmark: Mapping[str, Any] | None,
    frete: Mapping[str, Any] | None,
    risco: Mapping[str, Any] | None,
    confianca: Mapping[str, Any],
) -> VisaoAnalise:
    """Reúne S2 a S5. ``None`` em S2, S3 ou S4 é etapa sem saída: o valor sai "não disponível"."""
    nivel = str(confianca["confianca_agente"])
    if nivel not in _NIVEL:
        raise ValueError(f"confianca_agente desconhecida: {nivel!r}")
    limites = confianca["limites_ativos"]
    alvo = confianca["preco_alvo"]
    faixa = None
    if benchmark is not None and not benchmark["dados_insuficientes"]:
        faixa = (
            f"{formatar_brl(_decimal(benchmark['p25']))} a "
            f"{formatar_brl(_decimal(benchmark['p75']))}"
        )
    frete_texto = None
    percentual = None
    if frete is not None and not frete["amostra_baixa"]:
        frete_texto = formatar_brl(_decimal(frete["frete_medio"]))
        percentual = float(frete["frete_sobre_preco_pct"])
    classe = None if risco is None else _NIVEL[str(risco["agregado"]["classe"])]
    motivo = _MOTIVO_PRECO_ALVO.get(str(confianca["motivo_preco_alvo"]), _MOTIVO_PADRAO)
    return VisaoAnalise(
        confianca=nivel,
        dados_insuficientes=bool(confianca["dados_insuficientes"]),
        fora_faixa=bool(limites["fora_faixa"]),
        sinal_pesa=bool(limites["sinal_pesa"]),
        n_min=int(confianca["n_min"]),
        preco_alvo=None if alvo is None else _decimal(alvo),
        motivo_preco_alvo=motivo,
        faixa=faixa,
        frete=frete_texto,
        risco=classe,
        frete_sobre_preco_pct=percentual,
    )


# ----------------------------------------------------------------------------------------------
# Afirmações obrigatórias e Texto_Padrao (mesma fonte de texto)
# ----------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Afirmacao:
    """Frase da REGRA e a checagem de que um texto já a cobre."""

    texto: str
    coberta_por: Callable[[str], bool]


def _frase_do_preco(v: VisaoAnalise) -> str:
    """Req 8.10 e 8.11, no tom da confiança (Req 8.2, 8.3)."""
    if v.preco_alvo is None:
        sufixo = "" if v.confianca == "alta" else f" e a confiança é {_NIVEL[v.confianca]}"
        return f"Não há preço sugerido: {v.motivo_preco_alvo}{sufixo}."
    preco = v.preco_texto
    if v.confianca == "alta" and not v.dados_insuficientes:
        return f"O preço sugerido é {preco}."
    if v.confianca == "baixa":
        return f"A sugestão é fraca: {preco} é só uma referência, com confiança baixa."
    return f"O preço de referência é {preco}, com confiança {_NIVEL[v.confianca]}."


def afirmacoes_obrigatorias(v: VisaoAnalise) -> list[Afirmacao]:
    """O que o texto precisa dizer para esta análise, em ordem de prioridade."""
    lista: list[Afirmacao] = []
    if v.preco_alvo is not None:
        alvo = v.preco_alvo
        lista.append(Afirmacao(_frase_do_preco(v), lambda t: cita_valor(t, alvo)))
    else:
        motivo = v.motivo_preco_alvo
        lista.append(Afirmacao(_frase_do_preco(v), lambda t: motivo in t.lower()))
    if v.dados_insuficientes:
        lista.append(
            Afirmacao(
                "Dados insuficientes: acumule mais vendas comparáveis para uma análise firme.",
                lambda t: "dados insuficientes" in t.lower() and "vendas comparáveis" in t.lower(),
            )
        )
    if v.fora_faixa:
        lista.append(
            Afirmacao(
                f"O preço está fora da faixa dos últimos {JANELA_DIAS} dias.",
                lambda t: "fora da faixa" in t.lower(),
            )
        )
    if v.sinal_pesa:
        lista.append(
            Afirmacao(
                "O frete pesa sobre o preço.",
                lambda t: "frete" in t.lower() and "pesa" in t.lower(),
            )
        )
    return lista


def _fatos(v: VisaoAnalise) -> list[str]:
    fatos: list[str] = []
    if v.faixa:
        fatos.append(f"Faixa dos últimos {JANELA_DIAS} dias: {v.faixa}.")
    if v.frete:
        fatos.append(f"Frete médio: {v.frete}.")
    if v.risco:
        fatos.append(f"Risco de atraso: {v.risco}.")
    return fatos


def _repartir(frases: list[str], bullets: list[str]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    return tuple(frases[:MAX_FRASES]), tuple(bullets[:MAX_BULLETS])


def texto_padrao(v: VisaoAnalise) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Texto_Padrao do S6 (Req 33.7): determinístico, sem IA, só com os números do contexto."""
    frases = [a.texto for a in afirmacoes_obrigatorias(v)]
    excedentes = frases[MAX_FRASES:]
    bullets = [*excedentes, *_fatos(v)] or [_BULLET_SEM_FATOS]
    return _repartir(frases, bullets)


# ----------------------------------------------------------------------------------------------
# Resultado e execução
# ----------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class ExplicacaoAmigao:
    """Saída do S6. ``texto_padrao`` verdadeiro marca "texto padrão, sem IA" (FE Req 23)."""

    frases: tuple[str, ...]
    bullets: tuple[str, ...]
    card_resumo: Mapping[str, str]
    tom: str
    texto_padrao: bool = False
    motivo_degradacao: str | None = None
    perfil_usado: str | None = None
    fallback: bool = False
    #: Eventos do Gateway (fallback, degradação, chamada) para a Trilha_Pipeline e o log.
    eventos: tuple[Any, ...] = field(default=(), repr=False)

    @property
    def status_etapa(self) -> str:
        """Status da etapa na Trilha_Pipeline: ``degradado`` só quando o texto veio sem IA."""
        return "degradado" if self.texto_padrao else "ok"

    def como_dict(self) -> dict[str, Any]:
        """Saída no formato de ``amigao_s6_explicador_amigao.json``."""
        return {
            "frases": list(self.frases),
            "bullets": list(self.bullets),
            "card_resumo": dict(self.card_resumo),
        }


def _padrao(v: VisaoAnalise, motivo: str | None, eventos: tuple[Any, ...] = ()) -> ExplicacaoAmigao:
    frases, bullets = texto_padrao(v)
    return ExplicacaoAmigao(
        frases=frases,
        bullets=bullets,
        card_resumo=v.card_resumo(),
        tom=v.tom,
        texto_padrao=True,
        motivo_degradacao=motivo,
        eventos=eventos,
    )


def _complementar(
    v: VisaoAnalise, frases: list[str], bullets: list[str]
) -> tuple[tuple[str, ...], tuple[str, ...]] | None:
    """Acrescenta as afirmações obrigatórias que o modelo omitiu. ``None`` se não couberem."""
    obrigatorias = afirmacoes_obrigatorias(v)
    junto = " ".join([*frases, *bullets])
    faltam = [a.texto for a in obrigatorias if not a.coberta_por(junto)]
    novas, novos = _repartir([*faltam[:MAX_FRASES], *frases], [*faltam[MAX_FRASES:], *bullets])
    final = " ".join([*novas, *novos])
    if not novos or any(not a.coberta_por(final) for a in obrigatorias):
        return None
    return novas, novos


def explicar(
    gateway: GatewayLLM,
    config: ConfigLLM,
    *,
    benchmark: Mapping[str, Any] | None,
    frete: Mapping[str, Any] | None,
    risco: Mapping[str, Any] | None,
    confianca: Mapping[str, Any],
    data_referencia: date,
    correlacao: str | None = None,
) -> ExplicacaoAmigao:
    """Executa o S6 sobre as saídas de S2 a S5 (``como_dict()``).

    Nunca levanta por falha do LLM: qualquer degradação do Gateway vira Texto_Padrao.
    """
    visao = montar_visao(benchmark, frete, risco, confianca)
    prompt = prompt_do_s6()
    requisicao = RequisicaoLLM(
        agente_id=AGENTE_ID,
        subagente_id=SUBAGENTE_ID,
        tarefa=TAREFA,
        contexto=visao.contexto(),
        data_referencia=data_referencia,
        esquema_saida=esquema_do_modelo(),
        correlacao=correlacao,
        contem_texto_de_cliente=False,
        prompt_id=prompt.id,
        prompt_versao=prompt.versao,
        instrucoes=prompt.texto,
    )
    resposta = gateway.completar(requisicao, config_do_s6(config))
    if resposta.degradado:
        return _padrao(visao, resposta.motivo_degradacao, resposta.eventos)
    saida = resposta.saida
    completo = _complementar(visao, list(saida["frases"]), list(saida["bullets"]))
    if completo is None:
        return _padrao(visao, MOTIVO_COMPLEMENTO_INSUFICIENTE, resposta.eventos)
    frases, bullets = completo
    return ExplicacaoAmigao(
        frases=frases,
        bullets=bullets,
        card_resumo=visao.card_resumo(),
        tom=visao.tom,
        perfil_usado=resposta.perfil_usado,
        fallback=resposta.fallback,
        eventos=resposta.eventos,
    )
