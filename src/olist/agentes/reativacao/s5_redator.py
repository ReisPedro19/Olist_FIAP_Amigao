"""Reativação S5 Redator_Mensagem, Subagente_IA que só redige (tarefa 20.1; Req 19.6, 19.7, 19.12,
2.2 a 2.5, 35.1 a 35.7, 47.2, 47.12).

Contrato de saída: ``contratos/subagentes/reativacao_s5_redator_mensagem.json`` (``template_id``,
``variaveis``, ``mensagem`` e ``faltantes``). Prompt versionado em
``prompts/redator_mensagem/v1.md``.
Decisões e premissas: ``docs/decisoes/reativacao-s5-redator.md``. O S6 (tarefa 20.2) valida a
mensagem. O S5 não faz o papel dele, não envia nada ao cliente e não decide o contato (Req 2.5,
19.11). Sem rede, sem data atual e sem PII em log, exceção ou doc.

**Template aprovado (Req 19.6).** A mensagem nunca é texto livre. A REGRA escolhe o template de
``sinteticos_template`` pelo canal e pelo tipo da oferta (``id`` com prefixo
``tpl_reativacao_<tipo>_``), preenche as variáveis e monta
``mensagem = template preenchido + complemento``. O modelo escreve só o ``complemento``: no máximo
1 frase curta que fecha a mensagem no tom pedido. Ele nunca reescreve o template.

**Variáveis só da REGRA, depois do LLM.** ``categoria`` vem do S4 (``categoria_sugerida`` no
cross-sell) ou do S1 (categoria principal no cupom). ``cupom`` vem do S4 (``valor_pct``, que é o
piso da Alçada, D-A2). Outras variáveis vêm de ``valores_seller``. Nenhum valor de variável vai ao
Gateway: o prompt leva o template com as chaves ainda abertas, e a substituição acontece depois da
resposta, fora do prompt. Assim, nada de cliente ou de seller chega ao provedor (Req 2.3, 35.1).

**Variável ausente (Req 19.7).** Variável sem valor válido vira o literal ``<falta_X>`` na
mensagem e em ``faltantes``. A mensagem fica marcada, nada é inventado, e o S6 a reprova. Sem
chamada ao Gateway nesse caso: a mensagem não chega ao seller, então o complemento seria gasto à
toa.

**Limite de 300 caracteres (Req 19.6).** O espaço do complemento é o que sobra do limite depois do
template preenchido e vai ao esquema do modelo como ``maxLength``. O S5 nunca corta o template. Se
o template preenchido já passa de 300, a mensagem segue sem complemento e com ``excede_limite``,
para o S6 registrar ``excede_300``.

**Sem promessa (Req 19.12).** ``CONTEUDOS_PROIBIDOS_S5`` reprova no complemento promessa de
recompra, garantia, oferta além do template (desconto, cupom, brinde, frete grátis), prazo e
urgência, ganho, link, pedido de dado pessoal, jargão interno, "!" e caixa alta. Os termos
``proibido`` de ``config/sinteticos.yaml`` entram por ``termos_proibidos`` da configuração.

**Texto de terceiro delimitado (Req 47.2, 47.12).** O template vai ao Gateway em
``textos_terceiros``, dentro do bloco de dado, nunca como instrução.

**Texto_Padrao (Req 33.8, Degradacao_Graciosa).** Quando o Gateway degrada (IA desligada,
orçamento, falha da cadeia, saída reprovada) ou não há espaço para o complemento, a mensagem é o
template preenchido, sem IA, determinística. ``status_etapa`` fica ``degradado`` com o motivo.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from olist.agentes.comum.templates import PREFIXO_REATIVACAO, TemplateAprovado, eh_de_reativacao
from olist.agentes.reativacao.s4_oferta import ResultadoOferta
from olist.llm.gateway import ConfigLLM, ConteudoProibido, GatewayLLM, RequisicaoLLM

_RAIZ_REPO: Final = Path(__file__).resolve().parents[4]
CONTRATO_S5: Final = _RAIZ_REPO / "contratos" / "subagentes" / "reativacao_s5_redator_mensagem.json"
CONTRATO_COMUM: Final = _RAIZ_REPO / "contratos" / "comum.json"
PASTA_PROMPTS: Final = _RAIZ_REPO / "prompts" / "redator_mensagem"

AGENTE_ID: Final = "reativacao"
SUBAGENTE_ID: Final = "redator_mensagem"
TAREFA: Final = "redigir"
PROMPT_ID: Final = "redator_mensagem"
PROMPT_VERSAO: Final = 1

#: Req 19.6. Premissa: ainda sem parâmetro no esquema da configuração (pendência da 7.8).
LIMITE_CARACTERES: Final = 300
MAX_FRASES_COMPLEMENTO: Final = 1
#: Teto do complemento, mesmo com espaço sobrando no limite (premissa a calibrar).
MAX_CARACTERES_COMPLEMENTO: Final = 120

#: Canais de contato da reativação: os do canal preferido (``sinteticos.canal``). Sem
#: ``comentario_publico``: o contato com o cliente é privado.
CANAIS_REATIVACAO: Final[tuple[str, ...]] = ("email", "chat", "marketplace")
TONS: Final[tuple[str, ...]] = ("neutro", "formal", "informal")
TOM_PADRAO: Final = "neutro"
TIPOS_COM_MENSAGEM: Final[tuple[str, ...]] = ("cross_sell", "cupom")

VARIAVEL_CATEGORIA: Final = "categoria"
VARIAVEL_CUPOM: Final = "cupom"
VARIAVEIS_DA_REGRA: Final = frozenset({VARIAVEL_CATEGORIA, VARIAVEL_CUPOM})

STATUS_OK: Final = "ok"
STATUS_PULADO: Final = "pulado"
STATUS_DEGRADADO: Final = "degradado"
MOTIVO_OFERTA_INDISPONIVEL: Final = "oferta_indisponivel"
MOTIVO_SEM_TEMPLATE: Final = "sem_template_aprovado"
MOTIVO_VARIAVEL_AUSENTE: Final = "variavel_ausente"
MOTIVO_SEM_ESPACO: Final = "sem_espaco_para_complemento"
MOTIVO_FORA_DO_CONTRATO: Final = "saida_fora_do_contrato"

ROTULO_TEMPLATE: Final = "template_aprovado"

_CHAVE: Final = re.compile(r"\{([a-z][a-z0-9_]*)\}")
_FORMATO_CATEGORIA: Final = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)*")
_TAMANHO_CATEGORIA: Final = 80
#: Valor de seller aceito numa variável: letras, espaço e pontuação simples, sem dígito (telefone,
#: CPF), sem "@" (e-mail), sem "<", ">" ou chaves (delimitador e variável falsos) e sem URL.
_VALOR_SELLER: Final = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ .,&'-]{0,59}")


class ErroRedator(ValueError):
    """Entrada inconsistente do S5. A mensagem nunca traz pseudônimo nem valor recebido."""


def marcador_falta(nome: str) -> str:
    """Literal da variável ausente (Req 19.7): ``<falta_X>``, com X igual ao nome."""
    return f"<falta_{nome}>"


# ----------------------------------------------------------------------------------------------
# Prompt, esquemas e contrato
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
def prompt_do_s5() -> PromptVersionado:
    """Prompt ``v{PROMPT_VERSAO}``. O arquivo e as constantes precisam concordar."""
    prompt = ler_prompt(PASTA_PROMPTS / f"v{PROMPT_VERSAO}.md")
    if (prompt.id, prompt.versao) != (PROMPT_ID, PROMPT_VERSAO):
        raise ValueError("prompt do S5 não bate com PROMPT_ID e PROMPT_VERSAO")
    return prompt


@lru_cache(maxsize=1)
def esquema_do_contrato() -> Mapping[str, Any]:
    """Esquema de saída do S5 (o que o S6 recebe)."""
    contrato: Mapping[str, Any] = json.loads(CONTRATO_S5.read_text(encoding="utf-8"))
    return contrato


@lru_cache(maxsize=1)
def _validador_contrato() -> Draft202012Validator:
    comum: Mapping[str, Any] = json.loads(CONTRATO_COMUM.read_text(encoding="utf-8"))
    registro: Registry[Any] = Registry().with_resource(
        str(comum["$id"]), Resource.from_contents(dict(comum))
    )
    return Draft202012Validator(dict(esquema_do_contrato()), registry=registro)


def validar_no_contrato(saida: Mapping[str, Any]) -> bool:
    """A saída do S5 valida contra o contrato (Req 35.2)."""
    return _validador_contrato().is_valid(dict(saida))


def esquema_do_modelo(max_caracteres: int) -> Mapping[str, Any]:
    """Esquema que o modelo preenche: só ``complemento``, com o espaço que sobra do limite."""
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": {
            "complemento": {"type": "string", "maxLength": max(max_caracteres, 0)},
        },
        "required": ["complemento"],
        "additionalProperties": False,
    }


#: Conteúdos que o complemento do S5 não escreve (Req 19.6, 19.12, 2.4). Padrões sobre texto
#: normalizado (sem acento, minúsculas), sem ``negavel``: nem a negação de uma promessa entra numa
#: mensagem ao cliente. O template aprovado não passa por aqui: o S6 o valida inteiro (20.2).
_POR_EXTENSO: Final = (
    r"(?:um|uma|dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez|quinze|trinta)"
)
CONTEUDOS_PROIBIDOS_S5: Final[tuple[ConteudoProibido, ...]] = (
    ConteudoProibido(
        "promessa_de_recompra",
        r"\brecompr\w*|\b(?:volt|torn)\w*\s+a\s+compr\w*"
        r"|\bcompr\w*\s+(?:de novo|novamente|outra vez|mais uma vez)\b"
        r"|\b(?:vai|vao|ira|irao|vamos)\s+(?:\w+\s+){0,2}compr\w*"
        r"|\bcomprar(?:a|ao|emos)\b|\bvai adorar\b|\bvai amar\b",
    ),
    ConteudoProibido(
        "garantia",
        r"\bgarant\w+|\bprometo\b|\bprometemos\b|\bpromessa\b|\basseguramos\b"
        r"|\bcom (?:toda )?certeza\b|\bcertamente\b|\bsem falta\b|\bsem duvida\b",
    ),
    ConteudoProibido(
        "oferta_fora_do_template",
        r"\bdescont\w*|\bcupo(?:m|ns)\b|\bpromoc\w*|\bofert\w*|\bbrindes?\b|\bpresentes?\b"
        r"|\bgratis\b|\bgratuit\w*|\bfrete\b|\bcashback\b|\bvouchers?\b|\bcreditos?\b|\bbonus\b"
        r"|\bpor cento\b|%|\bliquidac\w*|\babatiment\w*|\bmetade do preco\b|\bpreco\w*",
    ),
    ConteudoProibido(
        "prazo_ou_urgencia",
        r"\bprazo\b|\bvalid\w*|\bso (?:ate|hoje|agora|nesta|neste|esta|este)\b"
        r"|\bate (?:hoje|amanha|o fim|o final|domingo|sexta)\b|\bhoje\b|\bamanha\b|\bagora mesmo\b"
        r"|\bultim[oa]s?\s+(?:dias?|horas?|unidades?|chances?|pecas?)\b|\bcorr[ae]\b"
        r"|\bnao perca\b|\baproveite\b|\bpressa\b|\burgent\w*|\bimediatamente\b|\bem breve\b"
        r"|\bexpir\w*|\bacab\w*|\btermin\w*|\blimitad\w*|\bestoque\b"
        rf"|\b(?:\d+|{_POR_EXTENSO})\s+(?:dias?|horas?|semanas?|meses|mes)\b"
        r"|\bproxim[oa]s?\s+(?:dias?|horas?|semanas?|mes)\b|\bsemana que vem\b",
    ),
    ConteudoProibido(
        "promessa_de_ganho",
        r"\beconomi\w*|\bganh\w*|\blucr\w*|\bvantage\w*|\bimperdive\w*|\bmelhor preco\b"
        r"|\bmais barat\w*|\bpague menos\b|\bvale a pena\b",
    ),
    ConteudoProibido(
        "link_ou_endereco",
        r"https?:|\bwww\b|\.com\b|\.br\b|\blinks?\b|\bclique\b|\bclica\b|\bsite\b|\burl\b",
    ),
    # O objeto basta, sem depender do verbo: "Qual é o seu telefone?" também pede o dado. O
    # complemento só fecha a mensagem, então nenhum desses termos tem uso legítimo nele.
    ConteudoProibido(
        "pedido_de_dado_pessoal",
        r"\b(?:cpf|rg|cnh|documento|telefone|celular|whats\w*|zap|e-?mail|endereco|cep|senha"
        r"|cartao|pix|conta bancaria|codigo|nome completo|dados)\b",
    ),
    ConteudoProibido(
        "jargao_interno",
        r"\bcliente[_ ]pseudo\b|\bcards?\b|\bllm\b|\bprompt\b|\bscore\w*|\bcluster\w*|\brfm\b"
        r"|\bpropens\w*|\bjanela\b|\bsegment\w*|data[_ ]?referencia|\bfallback\b|\bgateway\b"
        r"|\btemplate\w*|\bfalta_|\w_\w",
    ),
    ConteudoProibido("exclamacao", r"!", caixa_original=True),
    ConteudoProibido("caixa_alta", r"\b[A-ZÁÀÂÃÉÊÍÓÔÕÚÇ]{3,}\b", caixa_original=True),
)


def config_do_s5(config: ConfigLLM) -> ConfigLLM:
    """Configuração do Gateway com os guardrails do S5 sobre os da configuração do agente.

    Limita o ``complemento`` a 1 frase e a ``MAX_CARACTERES_COMPLEMENTO`` e acrescenta os
    conteúdos proibidos do S5. Preserva termos proibidos, emojis e PII da configuração. O
    contexto do S5 não tem número, então nenhum número passa no complemento (Req 2.4).
    """
    base = config.guardrails
    guardrails = replace(
        base,
        max_frases_por_campo={**base.max_frases_por_campo, "complemento": MAX_FRASES_COMPLEMENTO},
        max_caracteres_por_campo={
            **base.max_caracteres_por_campo,
            "complemento": MAX_CARACTERES_COMPLEMENTO,
        },
        conteudos_proibidos=(*base.conteudos_proibidos, *CONTEUDOS_PROIBIDOS_S5),
    )
    return replace(config, guardrails=guardrails)


# ----------------------------------------------------------------------------------------------
# REGRA: template, variáveis e montagem
# ----------------------------------------------------------------------------------------------
def escolher_template(
    templates: Sequence[TemplateAprovado], canal: str, tipo_oferta: str
) -> TemplateAprovado | None:
    """Primeiro template de reativação do canal para o tipo da oferta, na ordem recebida."""
    prefixo = f"{PREFIXO_REATIVACAO}{tipo_oferta}_"
    return next(
        (
            t
            for t in templates
            if eh_de_reativacao(t) and t.id.startswith(prefixo) and t.canal == canal
        ),
        None,
    )


def nome_da_categoria(categoria: str | None, nomes: Mapping[str, str] | None = None) -> str | None:
    """Nome legível da categoria no meio da frase ("cama, mesa e banho"), ou ``None``.

    Usa ``nomes`` (``config/categorias_nome.yaml``, passado pelo chamador) ou o fallback
    (``_`` vira espaço). Categoria fora do formato canônico é ausente: nunca entra na mensagem.
    Sigla no início ("CDs", "PC") mantém a caixa.
    """
    if (
        categoria is None
        or len(categoria) > _TAMANHO_CATEGORIA
        or not _FORMATO_CATEGORIA.fullmatch(categoria)
    ):
        return None
    nome = (nomes or {}).get(categoria, "").strip() or categoria.replace("_", " ")
    if len(nome) > 1 and nome[1].isupper():
        return nome
    return nome[:1].lower() + nome[1:]


def formatar_pct(valor: Decimal) -> str:
    """Percentual em pt-BR sem zeros à direita: ``Decimal("10.00")`` vira ``"10%"``."""
    texto = format(valor.quantize(Decimal("0.01")), "f").rstrip("0").rstrip(".")
    return f"{texto.replace('.', ',')}%"


def _valor_do_cupom(oferta: ResultadoOferta) -> str | None:
    """``valor_pct`` do S4, que é o piso da Alçada. O S5 nunca oferece mais que o piso."""
    cupom = oferta.cupom
    if cupom is None:
        return None
    if cupom.valor_pct != cupom.piso or cupom.valor_pct > cupom.teto:
        raise ErroRedator("cupom do S4 diferente do piso da Alçada")
    if cupom.valor_pct <= 0:
        return None
    return formatar_pct(cupom.valor_pct)


def _valor_de_seller(valor: object) -> str | None:
    if not isinstance(valor, str):
        return None
    limpo = " ".join(valor.split())
    return limpo if _VALOR_SELLER.fullmatch(limpo) else None


def valores_da_regra(
    oferta: ResultadoOferta,
    *,
    categoria_principal: str | None,
    nomes_categoria: Mapping[str, str] | None = None,
    valores_seller: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Valores das variáveis, só os válidos. O que faltar vira ``<falta_X>`` no template.

    ``categoria``: a sugerida no cross-sell, a principal no cupom. ``cupom``: o piso da Alçada.
    ``valores_seller`` não substitui ``categoria`` nem ``cupom``.
    """
    valores: dict[str, str] = {}
    for nome, valor in (valores_seller or {}).items():
        aceito = _valor_de_seller(valor)
        if nome not in VARIAVEIS_DA_REGRA and aceito is not None:
            valores[nome] = aceito
    origem = oferta.categoria_sugerida if oferta.tipo == "cross_sell" else categoria_principal
    categoria = nome_da_categoria(origem, nomes_categoria)
    if categoria is not None:
        valores[VARIAVEL_CATEGORIA] = categoria
    if oferta.tipo == "cupom":
        cupom = _valor_do_cupom(oferta)
        if cupom is not None:
            valores[VARIAVEL_CUPOM] = cupom
    return valores


@dataclass(frozen=True)
class TemplatePreenchido:
    """Template com as variáveis da REGRA. ``faltantes`` em ordem de aparição no texto."""

    template_id: str
    texto: str
    variaveis: Mapping[str, str]
    faltantes: tuple[str, ...]


def preencher_template(
    template: TemplateAprovado, valores: Mapping[str, str]
) -> TemplatePreenchido:
    """Troca cada ``{X}`` pelo valor ou por ``<falta_X>`` (Req 19.7). Nunca inventa um valor."""
    usadas: dict[str, str] = {}
    faltantes: list[str] = []

    def trocar(achado: re.Match[str]) -> str:
        nome = achado.group(1)
        valor = valores.get(nome)
        if valor is None:
            valor = marcador_falta(nome)
            if valor not in faltantes:
                faltantes.append(valor)
        usadas[nome] = valor
        return valor

    texto = _CHAVE.sub(trocar, template.texto)
    for nome in template.variaveis:
        if nome not in usadas:  # variável declarada sem chave no texto: registrada como ausente
            usadas[nome] = valores.get(nome, marcador_falta(nome))
    return TemplatePreenchido(template.id, texto, usadas, tuple(faltantes))


def montar_mensagem(preenchido: str, complemento: str) -> str:
    """``mensagem = template preenchido + complemento`` (Req 19.6)."""
    return f"{preenchido.strip()} {complemento.strip()}".strip()


def espaco_do_complemento(preenchido: str) -> int:
    """Caracteres que o complemento pode ter: o que sobra do limite, menos o espaço separador."""
    return min(MAX_CARACTERES_COMPLEMENTO, LIMITE_CARACTERES - len(preenchido.strip()) - 1)


# ----------------------------------------------------------------------------------------------
# Resultado
# ----------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class ResultadoMensagem:
    """Saída do S5 e o estado da etapa na Trilha_Pipeline.

    ``saida`` segue o contrato e vai ao S6. É ``None`` só quando a etapa foi pulada (oferta
    indisponível) ou não há template aprovado. ``texto_padrao`` verdadeiro marca "texto padrão,
    sem IA": a mensagem é o template preenchido, sem complemento.
    """

    saida: Mapping[str, Any] | None
    status_etapa: str
    motivo: str | None = None
    canal: str | None = None
    tom: str | None = None
    texto_padrao: bool = False
    rascunho_id: str | None = None
    versao: int | None = None
    perfil_usado: str | None = None
    fallback: bool = False
    #: Eventos do Gateway (fallback, degradação, chamada) para a Trilha_Pipeline e o log.
    eventos: tuple[Any, ...] = field(default=(), repr=False)

    @property
    def mensagem(self) -> str | None:
        return None if self.saida is None else str(self.saida["mensagem"])

    @property
    def faltantes(self) -> tuple[str, ...]:
        return () if self.saida is None else tuple(self.saida["faltantes"])

    @property
    def caracteres(self) -> int:
        return 0 if self.mensagem is None else len(self.mensagem)

    @property
    def excede_limite(self) -> bool:
        """A mensagem passa de 300 caracteres. O S6 registra ``excede_300`` (Req 19.9)."""
        return self.caracteres > LIMITE_CARACTERES

    def como_dict(self) -> dict[str, Any] | None:
        """Saída no formato do contrato, ou ``None`` quando ausente."""
        if self.saida is None:
            return None
        return {**self.saida, "variaveis": dict(self.saida["variaveis"])}

    def detalhes_log(self) -> dict[str, Any]:
        """Campos do Log_Estruturado da etapa (Req 19.7, 22.1): template, faltantes, status e
        tamanho. Sem texto da mensagem, sem valor de variável e sem pseudônimo."""
        return {
            "subagente": SUBAGENTE_ID,
            "status_etapa": self.status_etapa,
            "motivo": self.motivo,
            "template_id": None if self.saida is None else self.saida["template_id"],
            "faltantes": list(self.faltantes),
            "caracteres": self.caracteres,
            "excede_limite": self.excede_limite,
            "texto_padrao": self.texto_padrao,
        }


# ----------------------------------------------------------------------------------------------
# Execução
# ----------------------------------------------------------------------------------------------
def _saida(preenchido: TemplatePreenchido, mensagem: str) -> dict[str, Any]:
    return {
        "template_id": preenchido.template_id,
        "variaveis": dict(preenchido.variaveis),
        "mensagem": mensagem,
        "faltantes": list(preenchido.faltantes),
    }


def redigir(
    gateway: GatewayLLM,
    config: ConfigLLM,
    *,
    oferta: ResultadoOferta,
    categoria_principal: str | None,
    canal: str,
    templates: Sequence[TemplateAprovado],
    tom: str = TOM_PADRAO,
    nomes_categoria: Mapping[str, str] | None = None,
    valores_seller: Mapping[str, str] | None = None,
    rascunho_id: str | None = None,
    correlacao: str | None = None,
) -> ResultadoMensagem:
    """Executa o S5 sobre a oferta do S4 de um cliente.

    ``categoria_principal`` vem do S1. ``canal`` é o canal preferido do cliente
    (``sinteticos_canal``). ``tom`` é ``neutro`` até haver tom por seller na configuração.
    ``nomes_categoria`` é o mapa de ``config/categorias_nome.yaml``. ``rascunho_id`` pede uma
    nova versão de uma mensagem existente (Req 2.7). Nunca levanta por falha do LLM e nunca envia
    a mensagem (Req 2.5, 19.11). A Data_Referencia é a da oferta.
    """
    if canal not in CANAIS_REATIVACAO:
        raise ErroRedator("canal fora dos canais da reativação")
    if tom not in TONS:
        raise ErroRedator("tom desconhecido")
    if oferta.tipo not in TIPOS_COM_MENSAGEM:
        return ResultadoMensagem(
            saida=None, status_etapa=STATUS_PULADO, motivo=MOTIVO_OFERTA_INDISPONIVEL
        )
    template = escolher_template(templates, canal, oferta.tipo)
    if template is None:
        return ResultadoMensagem(
            saida=None, status_etapa=STATUS_DEGRADADO, motivo=MOTIVO_SEM_TEMPLATE, canal=canal
        )
    preenchido = preencher_template(
        template,
        valores_da_regra(
            oferta,
            categoria_principal=categoria_principal,
            nomes_categoria=nomes_categoria,
            valores_seller=valores_seller,
        ),
    )
    padrao = _saida(preenchido, montar_mensagem(preenchido.texto, ""))

    def degradado(motivo: str | None, eventos: tuple[Any, ...] = ()) -> ResultadoMensagem:
        return ResultadoMensagem(
            saida=padrao,
            status_etapa=STATUS_DEGRADADO,
            motivo=motivo,
            canal=canal,
            tom=tom,
            texto_padrao=True,
            eventos=eventos,
        )

    if preenchido.faltantes:
        return degradado(MOTIVO_VARIAVEL_AUSENTE)
    espaco = espaco_do_complemento(preenchido.texto)
    if espaco <= 0:
        return degradado(MOTIVO_SEM_ESPACO)

    prompt = prompt_do_s5()
    requisicao = RequisicaoLLM(
        agente_id=AGENTE_ID,
        subagente_id=SUBAGENTE_ID,
        tarefa=TAREFA,
        contexto={
            "canal": canal,
            "tom": tom,
            "tipo_oferta": oferta.tipo,
            "variaveis": sorted(preenchido.variaveis),
        },
        data_referencia=oferta.data_referencia,
        esquema_saida=esquema_do_modelo(espaco),
        # O template vai com as chaves abertas: nenhum valor de variável chega ao Gateway.
        textos_terceiros={ROTULO_TEMPLATE: template.texto},
        correlacao=correlacao,
        rascunho_id=rascunho_id,
        contem_texto_de_cliente=False,
        prompt_id=prompt.id,
        prompt_versao=prompt.versao,
        instrucoes=prompt.texto,
    )
    resposta = gateway.completar(requisicao, config_do_s5(config))
    if resposta.degradado:
        return degradado(resposta.motivo_degradacao, resposta.eventos)
    complemento = str(resposta.saida["complemento"]).strip()
    saida = _saida(preenchido, montar_mensagem(preenchido.texto, complemento))
    if (
        len(saida["mensagem"]) > LIMITE_CARACTERES
        or resposta.rascunho is None
        or not validar_no_contrato(saida)
    ):
        return degradado(MOTIVO_FORA_DO_CONTRATO, resposta.eventos)
    return ResultadoMensagem(
        saida=saida,
        status_etapa=STATUS_OK,
        canal=canal,
        tom=tom,
        rascunho_id=resposta.rascunho.rascunho_id,
        versao=resposta.rascunho.versao,
        perfil_usado=resposta.perfil_usado,
        fallback=resposta.fallback,
        eventos=resposta.eventos,
    )
