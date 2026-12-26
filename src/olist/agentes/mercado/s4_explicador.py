"""Mercado S4 Explicador_Mercado: Subagente_IA que só redige (Req 17.1 a 17.4, 17.7 a 17.9).

Contrato: ``contratos/subagentes/mercado_s4_explicador_mercado.json``. Prompt versionado em
``prompts/explicador_mercado/v1.md`` (``prompt_id`` e ``prompt_versao`` seguem na requisição ao
Gateway_LLM). O S4 recebe as oportunidades do S3 (SQL e REGRA) e, se houver, o valor médio dos
pedidos do S2 (``ticket_medio`` no S2). Nunca
calcula um número de negócio, nunca recebe PII nem texto de cliente e nunca altera preço, estoque
ou cadastro (Req 17.8, 17.9). Sem rede, sem data atual.

**O que o modelo escreve.** ``frases`` e ``bullets``. ``titulo``, ``dado_chave`` e
``proximo_passo`` são REGRA, montados só com os números do S3, para que o número do dado-chave
seja sempre o calculado. A saída final valida no esquema completo do contrato. O esquema enviado
ao Gateway é o do contrato sem esses três campos nem ``oportunidade_id``.

**Unidades (Req 16.4, Nota da tarefa 18.5).** Preço e frete são por item (``price`` e
``freight_value`` de cada linha de ``order_items``). Prazo e valor médio dos pedidos são por
pedido. O texto
sempre diz "por item" ou "por pedido", e um guardrail reprova o rótulo trocado.

**Afirmações obrigatórias.** O dado-chave (vendedores e parcela da receita dos 10% maiores), a
confiança com as vendas comparáveis, e os fatos de preço, frete e prazo precisam estar no texto.
Se a saída aceita pelo Gateway não traz uma delas, o S4 acrescenta a frase da REGRA, a mesma do
Texto_Padrao. Se o conjunto não couber em 3 frases e 3 bullets, o resultado é o Texto_Padrao.

**O que não vai ao seller.** ``baixa_concentracao`` e ``motivo_inclusao`` são internos do S3 e
não entram no contexto nem no texto. A classe de sazonalidade do S2 é só informativa (D-M4) e não
entra como argumento. ``perfil_insuficiente`` (perfil incompleto) vira um aviso da lista, em
linguagem simples (``ExplicacaoRanking.aviso_perfil``), e não de cada oportunidade (D-M4, Card).
Sem perfil completo, o valor médio dos pedidos não é mostrado.

**Entrada não confiável.** Categoria e UF só entram se tiverem o formato canônico
(``[a-z0-9_]`` e duas letras maiúsculas). Categoria fora do formato vira "esta categoria" e nunca
chega ao prompt nem ao título. UF fora do formato ou confiança desconhecida é entrada inválida:
``explicar`` de uma oportunidade isolada levanta ``ErroEntradaInvalida`` (sem ecoar o valor) e
``explicar_ranking`` descarta só aquela oportunidade e registra ``entrada_invalida`` em
``ExplicacaoRanking.entradas_invalidas``, sem derrubar a lista. O contexto é dado estruturado,
nunca instrução (Req 47.2, 47.12).

**Nome da categoria.** O nome legível ("Cama, mesa e banho") vem de ``config/categorias_nome.yaml``
(``olist.dados.categoria_canonica.ler_nomes``), que a camada ``agentes`` não importa: quem monta o
S4 passa o mapa em ``nomes_categoria``. Sem mapa ou sem a categoria nele, vale o fallback
determinístico (``_`` vira espaço, inicial maiúscula).

**Texto_Padrao.** Quando o Gateway degrada (IA desligada, orçamento, falha da cadeia, saída
reprovada), o texto é montado aqui, sem IA, só com os números do contexto. A etapa fica com
status ``degradado`` na Trilha_Pipeline, e o Gateway registra a Degradacao_Graciosa nos eventos.

**Guardrails.** Valem os comuns do Gateway (PII, termos proibidos, emojis, limite de frases,
número ausente da entrada, vazamento do prompt) e ``CONTEUDOS_PROIBIDOS_S4`` por
``config_do_s4``: promessa de venda, receita ou lucro, marketplace paralelo, mudança de preço ou
estoque, jargão interno, sazonalidade e rótulo de unidade trocado (Req 17.7, 17.8, 2.4).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

from olist.agentes.mercado.s1_atualidade import JANELA_DIAS
from olist.agentes.mercado.s3_concorrencia_ranking import (
    FRACAO_TOPO_PCT,
    TAMANHO_RANKING,
    Oportunidade,
    ResultadoRanking,
)
from olist.llm.gateway import (
    ConfigLLM,
    ConteudoProibido,
    GatewayLLM,
    RequisicaoLLM,
    contar_frases,
)

_RAIZ_REPO: Final = Path(__file__).resolve().parents[4]
CONTRATO_S4: Final = _RAIZ_REPO / "contratos" / "subagentes" / "mercado_s4_explicador_mercado.json"
PASTA_PROMPTS: Final = _RAIZ_REPO / "prompts" / "explicador_mercado"

AGENTE_ID: Final = "mercado"
SUBAGENTE_ID: Final = "explicador_mercado"
TAREFA: Final = "explicar"
PROMPT_ID: Final = "explicador_mercado"
PROMPT_VERSAO: Final = 1

MAX_FRASES: Final = 3
MAX_BULLETS: Final = 3
#: Limite do texto do modelo. Premissa a calibrar: o Texto_Padrao completo tem cerca de 330
#: caracteres e o modelo escreve só o que sobra. O prompt v1 não cita este número.
MAX_CARACTERES_TOTAL: Final = 500

#: Motivo de degradação quando o texto do modelo não cobre uma afirmação obrigatória.
MOTIVO_COMPLEMENTO_INSUFICIENTE: Final = "complemento_insuficiente"
#: Motivo interno de uma oportunidade da lista descartada por entrada inválida (sem o valor).
MOTIVO_ENTRADA_INVALIDA: Final = "entrada_invalida"


class ErroEntradaInvalida(ValueError):
    """UF ou confiança fora do formato. A mensagem nunca traz o valor recebido (Req 47.2)."""


CATEGORIA_PADRAO: Final = "esta categoria"
_FORMATO_CATEGORIA: Final = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)*")
_FORMATO_UF: Final = re.compile(r"[A-Z]{2}")
_TAMANHO_CATEGORIA: Final = 80

_NIVEL: Final[Mapping[str, str]] = {"alta": "alta", "media": "média", "baixa": "baixa"}
_DUAS_CASAS: Final = Decimal("0.01")
_UMA_CASA: Final = Decimal("0.1")

#: Microcopy revisada com o Prototipo (``vazio_mercado``).
TEXTO_LISTA_VAZIA: Final = "Ainda não há vendas comparáveis suficientes para sugerir oportunidades."
AVISO_PERFIL_INCOMPLETO: Final = (
    "Seu histórico de vendas ainda está incompleto. "
    "Por isso não mostramos o valor médio dos seus pedidos. "
    "As oportunidades continuam disponíveis."
)
PROXIMO_PASSO_SEGUIR: Final = "Siga a oportunidade para abrir o cadastro guiado do Amigão."
PROXIMO_PASSO_INTERESSE: Final = "Registre interesse e volte quando houver mais vendas comparáveis."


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
    bruto = caminho.read_text(encoding="utf-8").replace("\r\n", "\n")
    partes = bruto.split("---\n", 2)
    if len(partes) != 3 or partes[0] != "":
        raise ValueError(f"prompt sem cabeçalho: {caminho.name}")
    meta = dict(linha.split(":", 1) for linha in partes[1].strip().splitlines() if ":" in linha)
    return PromptVersionado(
        id=meta["id"].strip(), versao=int(meta["versao"]), texto=partes[2].strip()
    )


@lru_cache(maxsize=1)
def prompt_do_s4() -> PromptVersionado:
    """Prompt ``v{PROMPT_VERSAO}``. O arquivo e as constantes precisam concordar."""
    prompt = ler_prompt(PASTA_PROMPTS / f"v{PROMPT_VERSAO}.md")
    if (prompt.id, prompt.versao) != (PROMPT_ID, PROMPT_VERSAO):
        raise ValueError("prompt do S4 não bate com PROMPT_ID e PROMPT_VERSAO")
    return prompt


@lru_cache(maxsize=1)
def esquema_do_contrato() -> Mapping[str, Any]:
    """Esquema completo da saída do S4."""
    contrato: Mapping[str, Any] = json.loads(CONTRATO_S4.read_text(encoding="utf-8"))
    return contrato


#: Campos que a REGRA monta e o modelo não escreve.
_CAMPOS_DA_REGRA: Final = frozenset({"oportunidade_id", "titulo", "dado_chave", "proximo_passo"})


@lru_cache(maxsize=1)
def esquema_do_modelo() -> Mapping[str, Any]:
    """Esquema que o modelo preenche: ``frases`` e ``bullets`` do contrato."""
    contrato = esquema_do_contrato()
    propriedades = {k: v for k, v in contrato["properties"].items() if k not in _CAMPOS_DA_REGRA}
    return {
        "$schema": contrato["$schema"],
        "type": "object",
        "properties": propriedades,
        "required": [k for k in contrato["required"] if k not in _CAMPOS_DA_REGRA],
        "additionalProperties": False,
    }


#: Conteúdos que o S4 não escreve (Req 17.7, 17.8, 17.9). Padrões sobre texto normalizado (sem
#: acento, minúsculas). O S4 descreve concorrência, concentração, preço, frete e prazo, então
#: "concorrente" e "receita" como fato não são proibidos, só a promessa. Termos da lista
#: ``proibido`` de ``config/sinteticos.yaml`` entram por ``termos_proibidos`` da configuração.
#: A promessa vale em qualquer tempo verbal (Req 17.7, defeito da 18.10): presente ("você vende
#: mais", "as vendas crescem"), perífrase ("vão crescer"), futuro simples ("crescerá") e "mais
#: vendas" como resultado. "Mais vendas comparáveis" e "da receita" (fato do S3) não são promessa.
_CRESCER: Final = (
    r"(?:cresc(?:e|em|er)|aument(?:a|am|ar)|sob(?:e|em)|subir|melhor(?:a|am|ar)|dobr(?:a|am|ar)"
    r"|triplic(?:a|am|ar)|multiplic(?:a|am|ar)|dispar(?:a|am|ar)|decol(?:a|am|ar)"
    r"|explod(?:e|em|ir))"
)
_CRESCER_NO_FUTURO: Final = (
    r"\b(?:crescer|aumentar|subir|melhorar|dobrar|triplicar|multiplicar|disparar|decolar"
    r"|explodir)(?:a|ao)\b"
)
_PERIFRASE: Final = r"(?:vai|vao|ira|irao|deve|devem|tende a|tendem a|podera|poderao)"
_RESULTADO: Final = (
    r"(?:ter|tera|terao|teria|teriam|ganha|ganham|ganhar|ganhara|consegue|conseguem|conseguir"
    r"|conseguira|recebe|recebem|receber|recebera|traz|trazem|trazer|trara|gera|geram|gerar"
    r"|gerara|dara|rende|rendem|render|rendera|garante|garantem|garantir|significa|resulta em"
    r"|resultar em|leva a|levar a)"
)
_MAIS_VENDAS: Final = r"mais\s+(?:vendas|pedidos|clientes|compradores)\b(?!\s+comparave)"
_MAIS_RECEITA: Final = r"mais\s+(?:receita|faturamento|lucro|renda|dinheiro)\b"
_COM_ISSO: Final = r"\b(?:com isso|assim|dessa forma|desse jeito|desta forma|deste jeito)\b"
_RECEITA: Final = r"(?:receitas?|faturamentos?|lucros?|rendas?|margem|margens|ganhos?)"
CONTEUDOS_PROIBIDOS_S4: Final[tuple[ConteudoProibido, ...]] = (
    ConteudoProibido(
        "promessa_de_venda",
        r"\b(vai|vao|ira|irao|podera|conseguira)\s+(?:\w+\s+){0,2}vender\b"
        r"|\bvender(a|ao|emos)\b|\bvender mais\b|\bvendas?\s+(garantid|certa|assegurad)\w*"
        r"|\b(aument|eleva|impulsion|dispar|acelera|multiplic|dobr|turbin|alavanc)\w*"
        r"\s+(?:\w+\s+){0,2}(vendas|pedidos)\b"
        # presente: "você vende mais", "vendem bem"
        r"|\bvend(?:e|es|em|emos)\s+(?:\w+\s+)?(?:mais|muito|bem|bastante|melhor)\b"
        # perífrase e futuro simples: "vão crescer", "vai aumentar", "crescerá"
        rf"|\b{_PERIFRASE}\s+(?:\w+\s+)?{_CRESCER}\b|{_CRESCER_NO_FUTURO}"
        # presente com vendas ou pedidos como sujeito: "as vendas crescem"
        rf"|\b(?:vendas|pedidos|clientes|compradores)\s+(?:\w+\s+){{0,2}}{_CRESCER}\b"
        # "mais vendas" como resultado: "você terá mais pedidos", "com isso, mais vendas"
        rf"|\b{_RESULTADO}\s+(?:\w+\s+){{0,2}}?{_MAIS_VENDAS}"
        rf"|{_COM_ISSO}[^.;!?]{{0,40}}\b{_MAIS_VENDAS}",
    ),
    ConteudoProibido(
        "promessa_de_receita_ou_lucro",
        r"\b(lucr\w+|ganh\w+|ganho\w*|rentab\w+|rentav\w+|faturamento|faturar)\b"
        r"|\bmais dinheiro\b|\bretornos?\b"
        r"|\b(aument|eleva|gera|garant|traz|render)\w*\s+(?:\w+\s+){0,3}(receita|faturamento)\b"
        # receita como sujeito, no presente, na perífrase ou no futuro: "a receita vai subir"
        rf"|\b{_RECEITA}\s+(?:\w+\s+){{0,2}}(?:{_PERIFRASE}\s+)?{_CRESCER}\b"
        rf"|\b{_RECEITA}\s+(?:\w+\s+){{0,2}}{_CRESCER_NO_FUTURO}"
        rf"|\b{_RESULTADO}\s+(?:\w+\s+){{0,2}}?{_MAIS_RECEITA}"
        rf"|{_COM_ISSO}[^.;!?]{{0,40}}\b{_MAIS_RECEITA}",
    ),
    ConteudoProibido(
        "promessa_de_posicao",
        r"\b(posic\w+|topo|lider\w*|destaque|visibilidade)\b"
        r"|\bprimeiro lugar\b|\bmais visivel\b",
    ),
    ConteudoProibido(
        "garantia", r"\bgarant\w+|\bcom (?:toda )?certeza\b|\bcertamente\b", negavel=True
    ),
    ConteudoProibido(
        "marketplace_paralelo_ou_canal_externo",
        r"\b(mercado[\s_-]?livre|mercadolivre|olx|tik[\s_-]?tok|telegram|shopee|amazon|magalu"
        r"|magazine luiza|americanas|casas bahia|shein|aliexpress|kabum|submarino|ml)\b"
        r"|\bmarketplaces?\b|\bcanais?\b|\b(whatsapp|instagram|facebook)\b"
        r"|\b(loja|site)\s+(?:virtual\s+)?(?:propri[ao]|da sua)\b|\bfora da plataforma\b",
    ),
    ConteudoProibido(
        "alterar_preco_ou_estoque",
        r"\b(?:(?:alter|ajust|mud|troc|reduz|abaix|aument|elev|diminu|corrij|defin|atualiz"
        r"|encarec|barate|remarc)\w*|baix(?:e|em|ar)|suba|subir|sobe|compr(?:e|em|ar)|repor)"
        r"\s+(?:\w+\s+){0,3}(?:precos?|valor(?:es)?|estoques?|tarifas?)\b"
        r"|\b(precos?|estoques?)\s+(?:\w+\s+){0,2}(sera|serao|foi|foram)\s+(alterad|ajustad)\w+"
        r"|\bpromoc\w+|\bdescontos?\b|\bliquidac\w+|\breposicao\b|\breponh\w+|\brepor\b",
    ),
    ConteudoProibido(
        "cadastro_fora_do_amigao",
        r"\b(vou|vamos|iremos|irei|faremos|farei|cadastrarei|cadastraremos)\s+(?:\w+\s+){0,2}"
        r"cadastr\w+|\b(cadastramos|cadastrei)\b",
    ),
    ConteudoProibido(
        "uso_da_sazonalidade",
        r"\bsazona\w*|\bepoca do ano\b|\bpico de vendas\b|\balta temporada\b"
        r"|\b(natal|natalin[ao]s?|black[\s_-]?friday|verao|ferias|pascoa|carnaval|cyber[\s_-]?monday"
        r"|dia (das|dos) (maes|pais|criancas|namorados|avos|mulheres)|volta as aulas"
        r"|fim de ano|datas? comemorativas?|festas? juninas?)\b",
    ),
    ConteudoProibido(
        "jargao_interno",
        r"data[\s_-]?referencia|\bcards?\b|\btickets?\b|\bfallback\b|\bgateway\b|\bllm\b|\bprompt\b"
        r"|baixa[ _]?concentracao|perfil[ _]?insuficiente|\bn[ _]?amostra\b|\bscore\w*"
        r"|\bpercentil\w*|\bp25\b|\bp75\b|\btop ?10\b|\bmotivo[ _]?inclusao\b",
    ),
    ConteudoProibido(
        "rotulo_de_unidade_trocado",
        r"\b(precos?|frete|faixa)\b[^.;!?]{0,40}\bpor pedidos?\b"
        r"|\b(prazo|ticket|entrega)\b[^.;!?]{0,40}\bpor (?:item|itens)\b"
        r"|\bvalor medio dos? (?:seus )?pedidos?\b[^.;!?]{0,40}\bpor (?:item|itens)\b",
    ),
)


def config_do_s4(config: ConfigLLM) -> ConfigLLM:
    """Configuração do Gateway com os guardrails do S4 sobre os da configuração do agente.

    Acrescenta limites de frases, de bullets e de caracteres e os conteúdos proibidos do S4
    (Req 17.2, 17.7). Preserva termos proibidos e emojis. O vazamento do prompt versionado é
    coberto pelo Gateway, que protege as ``instrucoes`` da requisição.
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
        conteudos_proibidos=(*base.conteudos_proibidos, *CONTEUDOS_PROIBIDOS_S4),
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


def formatar_dias(valor: Decimal) -> str:
    """Prazo em dias com uma casa, sem o ",0" final: ``12.46`` vira ``"12,5 dias"``."""
    q = valor.quantize(_UMA_CASA, rounding=ROUND_HALF_UP)
    texto = f"{q:.1f}".replace(".", ",").removesuffix(",0")
    return f"{texto} {'dia' if texto == '1' else 'dias'}"


def _percentual(fracao: Fraction) -> int:
    """Fração em pontos percentuais inteiros, meio para cima."""
    return int(fracao * 100 + Fraction(1, 2)) if fracao >= 0 else 0


def _plural(n: int, singular: str, plural: str) -> str:
    return f"{n} {singular if n == 1 else plural}"


def categoria_legivel(categoria: str, nomes: Mapping[str, str] | None = None) -> str:
    """Nome legível da categoria: o de ``nomes`` ("Cama, mesa e banho") ou o fallback
    (``cama_mesa_banho`` vira ``Cama mesa banho``). Formato fora do canônico vira o padrão."""
    if len(categoria) > _TAMANHO_CATEGORIA or not _FORMATO_CATEGORIA.fullmatch(categoria):
        return CATEGORIA_PADRAO.capitalize()
    nome = (nomes or {}).get(categoria, "").strip()
    if nome:
        return nome
    texto = categoria.replace("_", " ")
    return texto[:1].upper() + texto[1:]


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


def _cita_valor(texto: str, valor: Decimal, casas: Decimal = _DUAS_CASAS) -> bool:
    """O texto escreve ``valor`` em algum formato, comparado na precisão de ``casas``."""
    alvo = valor.quantize(casas, rounding=ROUND_HALF_UP)
    for token in re.findall(r"\d[\d.,]*", texto):
        achado = _valor_do_token(token)
        if achado is not None and achado.quantize(casas, rounding=ROUND_HALF_UP) == alvo:
            return True
    return False


# ----------------------------------------------------------------------------------------------
# Visão da oportunidade: tudo o que o S4 sabe, já em texto de apresentação
# ----------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class VisaoOportunidade:
    oportunidade_id: str
    categoria: str
    uf: str
    confianca: str
    n_amostra: int
    concorrentes: int
    concentracao_pct: int
    preco_p25: Decimal
    preco_p75: Decimal
    frete_medio: Decimal
    prazo_medio: Decimal
    ticket_medio: Decimal | None = None
    #: Nome legível da categoria (``config/categorias_nome.yaml``). Vazio usa o fallback.
    nome_categoria: str = ""

    @property
    def categoria_exibicao(self) -> str:
        return self.nome_categoria or categoria_legivel(self.categoria)

    @property
    def titulo(self) -> str:
        return f"{self.categoria_exibicao} em {self.uf}"

    @property
    def faixa(self) -> str:
        return f"{formatar_brl(self.preco_p25)} a {formatar_brl(self.preco_p75)}"

    @property
    def frete(self) -> str:
        return formatar_brl(self.frete_medio)

    @property
    def prazo(self) -> str:
        return formatar_dias(self.prazo_medio)

    @property
    def ticket(self) -> str | None:
        return None if self.ticket_medio is None else formatar_brl(self.ticket_medio)

    @property
    def dado_chave(self) -> str:
        return (
            f"{_plural(self.concorrentes, 'vendedor', 'vendedores')}. "
            f"Os {FRACAO_TOPO_PCT}% maiores vendedores ficam com {self.concentracao_pct}% "
            "da receita."
        )

    @property
    def proximo_passo(self) -> str:
        return PROXIMO_PASSO_INTERESSE if self.confianca == "baixa" else PROXIMO_PASSO_SEGUIR

    def contexto(self) -> dict[str, Any]:
        """Contexto estruturado enviado ao Gateway: só números calculados e rótulos, sem PII,
        sem ``baixa_concentracao``, sem sazonalidade e sem identificador."""
        return {
            "categoria": self.categoria_exibicao,
            "uf": self.uf,
            "confianca": self.confianca,
            "vendas_comparaveis": self.n_amostra,
            "janela_dias": JANELA_DIAS,
            "concorrentes": self.concorrentes,
            "fracao_topo_pct": FRACAO_TOPO_PCT,
            "concentracao_pct": self.concentracao_pct,
            "faixa_preco_por_item": self.faixa,
            "frete_medio_por_item": self.frete,
            "prazo_medio_por_pedido": self.prazo,
            "valor_medio_dos_pedidos": self.ticket,
        }


def _uf_valida(uf: str) -> str:
    if not _FORMATO_UF.fullmatch(uf):
        raise ErroEntradaInvalida("UF fora do formato canônico (duas letras maiúsculas)")
    return uf


def montar_visao(
    oportunidade: Oportunidade,
    ticket_medio: Decimal | None = None,
    nomes_categoria: Mapping[str, str] | None = None,
) -> VisaoOportunidade:
    """Reúne a oportunidade do S3. Categoria fora do formato canônico vira "esta categoria".

    Levanta ``ErroEntradaInvalida`` (sem ecoar o valor) se a UF não tem duas letras maiúsculas
    ou se a confiança não é ``alta``, ``media`` ou ``baixa``.
    """
    c = oportunidade.pontuado.candidato
    if oportunidade.confianca not in _NIVEL:
        raise ErroEntradaInvalida("confiança fora do conjunto conhecido")
    categoria = c.categoria if _FORMATO_CATEGORIA.fullmatch(c.categoria) else ""
    return VisaoOportunidade(
        oportunidade_id=oportunidade.oportunidade_id,
        categoria=categoria,
        uf=_uf_valida(c.uf),
        confianca=oportunidade.confianca,
        n_amostra=c.n_amostra,
        concorrentes=c.concorrentes,
        concentracao_pct=_percentual(c.concentracao),
        preco_p25=c.preco_p25,
        preco_p75=c.preco_p75,
        frete_medio=c.frete_medio,
        prazo_medio=c.prazo_medio,
        ticket_medio=ticket_medio,
        nome_categoria=categoria_legivel(categoria, nomes_categoria) if categoria else "",
    )


# ----------------------------------------------------------------------------------------------
# Afirmações obrigatórias e Texto_Padrao (mesma fonte de texto)
# ----------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Afirmacao:
    """Frase da REGRA, o campo em que ela entra e a checagem de que um texto já a cobre."""

    texto: str
    coberta_por: Callable[[str], bool]
    campo: str  # "frases" ou "bullets"


def _frase_do_dado_chave(v: VisaoOportunidade) -> str:
    quantos = _plural(v.concorrentes, "vendedor", "vendedores")
    return (
        f"Há {quantos} neste par de categoria e UF, e os {FRACAO_TOPO_PCT}% maiores "
        f"ficam com {v.concentracao_pct}% da receita."
    )


def _frase_da_confianca(v: VisaoOportunidade) -> str:
    nivel = _NIVEL[v.confianca]
    janela = _plural(JANELA_DIAS, "dia", "dias")
    if v.confianca == "alta":
        vendas = _plural(v.n_amostra, "venda comparável", "vendas comparáveis")
        return f"A confiança é {nivel}, com {vendas} nos últimos {janela}."
    verbo = "é" if v.n_amostra == 1 else "são"
    vendas = _plural(v.n_amostra, "venda", "vendas")
    return (
        f"A confiança é {nivel}, porque há poucas vendas comparáveis. "
        f"Use como referência: {verbo} {vendas} nos últimos {janela}."
    )


def _bullet_de_preco_e_frete(v: VisaoOportunidade) -> str:
    return f"Por item, a faixa de preço é {v.faixa} e o frete médio é {v.frete}."


def _bullet_de_prazo(v: VisaoOportunidade) -> str:
    return f"Por pedido, o prazo médio de entrega é de {v.prazo}."


def _bullet_do_ticket(v: VisaoOportunidade) -> str | None:
    return None if v.ticket is None else f"O valor médio dos seus pedidos é {v.ticket}."


def _tem_inteiro(texto: str, n: int) -> bool:
    return re.search(rf"(?<![\d.,]){n}(?![\d]|[.,]\d)", texto) is not None


def afirmacoes_obrigatorias(v: VisaoOportunidade) -> list[Afirmacao]:
    """O que o texto precisa dizer para esta oportunidade, em ordem de prioridade."""
    nivel = _NIVEL[v.confianca]
    return [
        Afirmacao(
            _frase_do_dado_chave(v),
            lambda t: _tem_inteiro(t, v.concorrentes) and f"{v.concentracao_pct}%" in t,
            "frases",
        ),
        Afirmacao(
            _frase_da_confianca(v),
            lambda t: (
                "confiança" in t.lower() and nivel in t.lower() and _tem_inteiro(t, v.n_amostra)
            ),
            "frases",
        ),
        Afirmacao(
            _bullet_de_preco_e_frete(v),
            lambda t: (
                "por item" in t.lower()
                and _cita_valor(t, v.preco_p25)
                and _cita_valor(t, v.preco_p75)
                and _cita_valor(t, v.frete_medio)
            ),
            "bullets",
        ),
        Afirmacao(
            _bullet_de_prazo(v),
            lambda t: "por pedido" in t.lower() and _cita_valor(t, v.prazo_medio, _UMA_CASA),
            "bullets",
        ),
    ]


class _Espaco:
    """Frases restantes em ``frases`` e em ``bullets``, contadas como o guardrail conta."""

    def __init__(self) -> None:
        self.frases: list[str] = []
        self.bullets: list[str] = []

    @staticmethod
    def _cabe(lista: list[str], limite: int, item: str) -> bool:
        return sum(contar_frases(x) for x in lista) + contar_frases(item) <= limite

    def em_frases(self, item: str) -> bool:
        if self._cabe(self.frases, MAX_FRASES, item):
            self.frases.append(item)
            return True
        return False

    def em_bullets(self, item: str) -> bool:
        if self._cabe(self.bullets, MAX_BULLETS, item):
            self.bullets.append(item)
            return True
        return False

    def resultado(self) -> tuple[tuple[str, ...], tuple[str, ...]]:
        return tuple(self.frases), tuple(self.bullets)


def _encaixar(espaco: _Espaco, afirmacoes: Sequence[Afirmacao]) -> None:
    for a in afirmacoes:
        if a.campo == "frases":
            espaco.em_frases(a.texto)
        else:
            espaco.em_bullets(a.texto)


def texto_padrao(v: VisaoOportunidade) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Texto_Padrao do S4: determinístico, sem IA, só com os números da oportunidade."""
    espaco = _Espaco()
    _encaixar(espaco, afirmacoes_obrigatorias(v))
    ticket = _bullet_do_ticket(v)
    if ticket is not None:
        espaco.em_bullets(ticket)
    return espaco.resultado()


# ----------------------------------------------------------------------------------------------
# Resultado e execução
# ----------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class ExplicacaoMercado:
    """Saída do S4 para uma oportunidade. ``texto_padrao`` verdadeiro marca "texto padrão, sem IA"
    (FE Req 23)."""

    oportunidade_id: str
    titulo: str
    dado_chave: str
    frases: tuple[str, ...]
    bullets: tuple[str, ...]
    proximo_passo: str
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
        """Saída no formato de ``mercado_s4_explicador_mercado.json``."""
        return {
            "oportunidade_id": self.oportunidade_id,
            "titulo": self.titulo,
            "dado_chave": self.dado_chave,
            "frases": list(self.frases),
            "bullets": list(self.bullets),
            "proximo_passo": self.proximo_passo,
        }


def _padrao(
    v: VisaoOportunidade, motivo: str | None, eventos: tuple[Any, ...] = ()
) -> ExplicacaoMercado:
    frases, bullets = texto_padrao(v)
    return ExplicacaoMercado(
        oportunidade_id=v.oportunidade_id,
        titulo=v.titulo,
        dado_chave=v.dado_chave,
        frases=frases,
        bullets=bullets,
        proximo_passo=v.proximo_passo,
        texto_padrao=True,
        motivo_degradacao=motivo,
        eventos=eventos,
    )


def _complementar(
    v: VisaoOportunidade, frases: list[str], bullets: list[str]
) -> tuple[tuple[str, ...], tuple[str, ...]] | None:
    """Acrescenta as afirmações obrigatórias que o modelo omitiu. ``None`` se não couberem.

    O texto do modelo fica no campo em que veio, se couber. O que não couber é descartado, e uma
    afirmação que só o texto descartado cobria volta pela frase da REGRA na rodada seguinte.
    """
    obrigatorias = afirmacoes_obrigatorias(v)
    mantidas_frases, mantidas_bullets = list(frases), list(bullets)
    for _ in range(len(frases) + len(bullets) + 1):
        junto = " ".join([*mantidas_frases, *mantidas_bullets])
        espaco = _Espaco()
        _encaixar(espaco, [a for a in obrigatorias if not a.coberta_por(junto)])
        retidas_frases = [f for f in mantidas_frases if espaco.em_frases(f)]
        retidas_bullets = [b for b in mantidas_bullets if espaco.em_bullets(b)]
        novas, novos = espaco.resultado()
        final = " ".join([*novas, *novos])
        if all(a.coberta_por(final) for a in obrigatorias):
            return (novas, novos) if novos else None
        if (retidas_frases, retidas_bullets) == (mantidas_frases, mantidas_bullets):
            return None
        mantidas_frases, mantidas_bullets = retidas_frases, retidas_bullets
    return None


def explicar(
    gateway: GatewayLLM,
    config: ConfigLLM,
    *,
    oportunidade: Oportunidade,
    data_referencia: date,
    ticket_medio: Decimal | None = None,
    nomes_categoria: Mapping[str, str] | None = None,
    correlacao: str | None = None,
) -> ExplicacaoMercado:
    """Executa o S4 sobre uma oportunidade do S3.

    ``ticket_medio`` (valor médio dos pedidos, do S2) só vai se o perfil estiver completo.
    Nunca levanta por falha do LLM: qualquer degradação do Gateway vira Texto_Padrao. Levanta
    ``ErroEntradaInvalida`` se a UF ou a confiança da oportunidade são inválidas, antes de
    qualquer chamada ao Gateway.
    """
    visao = montar_visao(oportunidade, ticket_medio, nomes_categoria)
    prompt = prompt_do_s4()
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
    resposta = gateway.completar(requisicao, config_do_s4(config))
    if resposta.degradado:
        return _padrao(visao, resposta.motivo_degradacao, resposta.eventos)
    saida = resposta.saida
    completo = _complementar(visao, list(saida["frases"]), list(saida["bullets"]))
    if completo is None:
        return _padrao(visao, MOTIVO_COMPLEMENTO_INSUFICIENTE, resposta.eventos)
    frases, bullets = completo
    return ExplicacaoMercado(
        oportunidade_id=visao.oportunidade_id,
        titulo=visao.titulo,
        dado_chave=visao.dado_chave,
        frases=frases,
        bullets=bullets,
        proximo_passo=visao.proximo_passo,
        perfil_usado=resposta.perfil_usado,
        fallback=resposta.fallback,
        eventos=resposta.eventos,
    )


# ----------------------------------------------------------------------------------------------
# Lista (Req 17.4) e perfil incompleto (D-M4)
# ----------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class ExplicacaoRanking:
    """Explicações das oportunidades do S3 e os avisos da lista, todos em REGRA."""

    itens: tuple[ExplicacaoMercado, ...]
    #: Req 17.4: quantos pares atingiram o piso, quando a lista tem menos de 5. Sem completar.
    aviso_lista: str | None
    #: D-M4: perfil incompleto, em linguagem simples. O aviso é da lista, e não de cada item.
    aviso_perfil: str | None
    atingiram_piso: int
    #: Interno, fora de ``como_dict``: pares (posição na lista do S3, ``entrada_invalida``) das
    #: oportunidades descartadas. Nunca guarda o valor recebido.
    entradas_invalidas: tuple[tuple[int, str], ...] = ()

    def como_dict(self) -> dict[str, Any]:
        return {
            "explicacoes": [i.como_dict() for i in self.itens],
            "aviso_lista": self.aviso_lista,
            "aviso_perfil": self.aviso_perfil,
            "atingiram_piso": self.atingiram_piso,
        }


def aviso_da_lista(mostradas: int, atingiram_piso: int, *, omitidas_por_corte: int) -> str | None:
    """Req 17.4: com menos de ``TAMANHO_RANKING`` oportunidades, diz quantas atingiram o piso.

    Só quando o corte por categoria pulou alguma oportunidade (``omitidas_por_corte > 0``, do
    ``ResultadoRanking`` do S3) o aviso diz que outras ficaram de fora para variar as categorias.
    ``atingiram_piso`` conta os pares antes da exclusão "já vende" (D-M3, opção A) e pode passar
    das mostradas sem corte nenhum: aí vale o texto da contagem, e a lista não é completada com
    estimativas (correção da 18.11, ``docs/decisoes/mercado-s4-explicador.md``).
    """
    if mostradas == 0:
        return TEXTO_LISTA_VAZIA
    if mostradas >= TAMANHO_RANKING:
        return None
    inicio = f"Mostramos {mostradas} de {TAMANHO_RANKING} oportunidades. "
    if omitidas_por_corte > 0:
        return (
            f"{inicio}Outras oportunidades também tinham vendas comparáveis suficientes, "
            "mas ficaram de fora para variar as categorias."
        )
    pares = _plural(
        atingiram_piso, "par de categoria e UF atingiu", "pares de categoria e UF atingiram"
    )
    return (
        f"{inicio}{pares[:1].upper()}{pares[1:]} o mínimo de vendas comparáveis. "
        "Não preenchemos a lista com estimativas."
    )


def ticket_do_perfil(perfil: Mapping[str, Any] | None) -> Decimal | None:
    """Valor médio dos pedidos (``ticket_medio`` do S2), só com perfil completo.

    Não lê a classe de sazonalidade.
    """
    if perfil is None or perfil.get("dados_insuficientes") or perfil.get("ticket_medio") is None:
        return None
    return Decimal(str(perfil["ticket_medio"]))


def explicar_ranking(
    gateway: GatewayLLM,
    config: ConfigLLM,
    *,
    resultado: ResultadoRanking,
    data_referencia: date,
    perfil: Mapping[str, Any] | None = None,
    nomes_categoria: Mapping[str, str] | None = None,
    correlacao: str | None = None,
) -> ExplicacaoRanking:
    """S4 sobre as oportunidades de um ``ResultadoRanking`` (uma chamada ao Gateway por item).

    Sem oportunidades, não há chamada ao Gateway: o aviso da lista diz que faltam vendas
    comparáveis. ``perfil`` é a saída do S2 (``como_dict()``), usada só para o valor médio dos
    pedidos. Uma oportunidade com UF ou confiança inválida é descartada e registrada em
    ``entradas_invalidas``, e as demais seguem (``aviso_lista`` usa só as mostradas).
    """
    ticket = None if resultado.perfil_insuficiente else ticket_do_perfil(perfil)
    itens: list[ExplicacaoMercado] = []
    invalidas: list[tuple[int, str]] = []
    for posicao, o in enumerate(resultado.oportunidades):
        try:
            itens.append(
                explicar(
                    gateway,
                    config,
                    oportunidade=o,
                    data_referencia=data_referencia,
                    ticket_medio=ticket,
                    nomes_categoria=nomes_categoria,
                    correlacao=correlacao,
                )
            )
        except ErroEntradaInvalida:
            invalidas.append((posicao, MOTIVO_ENTRADA_INVALIDA))
    return ExplicacaoRanking(
        itens=tuple(itens),
        aviso_lista=aviso_da_lista(
            len(itens), resultado.atingiram_piso, omitidas_por_corte=resultado.omitidas_por_corte
        ),
        aviso_perfil=AVISO_PERFIL_INCOMPLETO if resultado.perfil_insuficiente else None,
        atingiram_piso=resultado.atingiram_piso,
        entradas_invalidas=tuple(invalidas),
    )
