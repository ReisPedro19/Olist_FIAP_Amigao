"""Geradores do Gateway_LLM: requisições, falhas de provedor, saídas de provedor e segredos.

Cobrem as linhas "Falhas de LLM" e "Configuração" da tabela "Geradores principais" do design.
Os valores são 100% sintéticos.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any, Final

from hypothesis import strategies as st

from olist.llm.adaptador import MOTIVOS_TERMINO, PROVEDORES_SUPORTADOS, TAREFAS_PERMITIDAS
from tests.geradores.datas import datas_referencia
from tests.geradores.falsos_llm import PassoRoteiro
from tests.geradores.textos_pii import cpfs, emails, telefones

CONTRATOS: Final = Path(__file__).resolve().parents[2] / "contratos"

# ----------------------------------------------------------------------------------------------
# Esquemas dos cinco Subagentes_IA
# ----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class SubagenteIA:
    """Um Subagente_IA com o esquema de saída, a tarefa e os campos numéricos livres."""

    arquivo: str
    subagente_id: str
    tarefa: str
    campos_numericos_livres: tuple[str, ...] = ()


SUBAGENTES_IA: Final = (
    SubagenteIA("amigao_s6_explicador_amigao", "explicador_amigao", "explicar"),
    SubagenteIA(
        "reviews_alertas_s3_classificador",
        "classificador",
        "classificar",
        ("confianca_clf",),
    ),
    SubagenteIA("reviews_alertas_s6_redator_review", "redator_review", "redigir"),
    SubagenteIA("mercado_s4_explicador_mercado", "explicador_mercado", "explicar"),
    SubagenteIA("reativacao_s5_redator_mensagem", "redator_mensagem", "redigir"),
)


@cache
def recursos_esquema() -> dict[str, dict[str, Any]]:
    """Todos os contratos por ``$id``, para resolver ``$ref`` dos esquemas de saída."""
    docs = [
        json.loads(c.read_text(encoding="utf-8"))
        for c in CONTRATOS.rglob("*.json")
        if "_exemplos_invalidos" not in c.parts
    ]
    return {d["$id"]: d for d in docs if "$id" in d}


@cache
def esquema_do_subagente(arquivo: str) -> dict[str, Any]:
    doc: dict[str, Any] = json.loads(
        (CONTRATOS / "subagentes" / f"{arquivo}.json").read_text(encoding="utf-8")
    )
    return doc


# ----------------------------------------------------------------------------------------------
# Contexto estruturado e requisições
# ----------------------------------------------------------------------------------------------

_nomes_numericos = st.sampled_from(
    ("preco_alvo", "frete", "faixa", "risco", "confianca", "total", "n", "p50", "dias")
)
_valores_numericos = st.one_of(
    st.integers(min_value=0, max_value=10_000),
    st.decimals(min_value=0, max_value=10_000, places=2, allow_nan=False, allow_infinity=False).map(
        float
    ),
)
_ids = st.from_regex(r"[a-z]{2,8}-[0-9]{1,4}", fullmatch=True)

#: Contexto estruturado: números nomeados (como saem de SQL e REGRA) e identificadores.
contextos = st.fixed_dictionaries(
    {},
    optional={
        "oportunidade_id": _ids,
        "template_id": _ids,
    },
).flatmap(
    lambda base: st.dictionaries(_nomes_numericos, _valores_numericos, max_size=5).map(
        lambda numeros: {**base, **numeros}
    )
)

tarefas = st.sampled_from(TAREFAS_PERMITIDAS)
subagentes_ia = st.sampled_from(SUBAGENTES_IA)


@st.composite
def requisicoes_de_subagente(draw: st.DrawFn) -> tuple[SubagenteIA, dict[str, Any], date]:
    """Subagente_IA, contexto estruturado e Data_Referencia."""
    return draw(subagentes_ia), draw(contextos), draw(datas_referencia)


# ----------------------------------------------------------------------------------------------
# Respostas brutas normalizadas (Property 38)
# ----------------------------------------------------------------------------------------------

#: Campos brutos de uma resposta, com valores válidos e inválidos de término e de contagem.
respostas_brutas = st.fixed_dictionaries(
    {
        "texto": st.text(max_size=200),
        "motivo_termino": st.one_of(
            st.sampled_from(MOTIVOS_TERMINO), st.sampled_from(("fim", "STOP", "", "content_filter"))
        ),
        "tokens_entrada": st.integers(min_value=-5, max_value=100_000),
        "tokens_saida": st.integers(min_value=-5, max_value=100_000),
        "latencia_ms": st.integers(min_value=-5, max_value=60_000),
    }
)

provedores = st.sampled_from(PROVEDORES_SUPORTADOS)

# ----------------------------------------------------------------------------------------------
# Falhas de provedor e cadeia (Property 39)
# ----------------------------------------------------------------------------------------------

#: Tipos de passo com "ok" repetido para que boa parte das cadeias termine com uma resposta.
_TIPOS_PASSO: Final = (
    "ok",
    "ok",
    "invalida",
    "erro",
    "erro",
    "timeout",
    "limite_taxa",
    "nao_autorizado",
    "excecao",
)

passos = st.builds(
    PassoRoteiro,
    tipo=st.sampled_from(_TIPOS_PASSO),
    ms=st.one_of(st.integers(min_value=0, max_value=300), st.integers(min_value=0, max_value=2500)),
)


@dataclass(frozen=True)
class PerfilDoCenario:
    """Perfil da cadeia: roteiro de tentativas e presença do segredo no Cofre_Segredos."""

    roteiro: tuple[PassoRoteiro, ...]
    segredo_presente: bool


@dataclass(frozen=True)
class CenarioFallback:
    """Cadeia de 1 a 4 perfis com falhas por perfil e os parâmetros de tempo."""

    perfis: tuple[PerfilDoCenario, ...]
    retentativas: int
    timeout_ms: int
    timeout_total_ms: int
    esgotar_orcamento: bool


@st.composite
def cenarios_fallback(draw: st.DrawFn) -> CenarioFallback:
    retentativas = draw(st.integers(min_value=0, max_value=2))
    timeout_ms = draw(st.integers(min_value=50, max_value=1500))
    timeout_total_ms = timeout_ms + draw(st.integers(min_value=0, max_value=4000))
    perfis = draw(
        st.lists(
            st.builds(
                PerfilDoCenario,
                roteiro=st.lists(passos, min_size=retentativas + 1, max_size=retentativas + 1).map(
                    tuple
                ),
                segredo_presente=st.sampled_from((True, True, True, True, True, False)),
            ),
            min_size=1,
            max_size=4,
        )
    )
    return CenarioFallback(
        tuple(perfis), retentativas, timeout_ms, timeout_total_ms, draw(st.booleans())
    )


# ----------------------------------------------------------------------------------------------
# Saídas de provedor para o esquema do teste de validação (Properties 42 e 64)
# ----------------------------------------------------------------------------------------------

ACOES_PERMITIDAS: Final = ("responder", "escalar", "ignorar")
TOTAL_DO_CONTEXTO: Final = 42

#: Esquema de saída usado nos testes de validação, com a lista de ações permitidas.
ESQUEMA_SAIDA: Final[dict[str, Any]] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["acao", "resumo", "total"],
    "properties": {
        "acao": {"enum": list(ACOES_PERMITIDAS)},
        "resumo": {"type": "string"},
        "total": {"type": "integer"},
    },
}

CONTEXTO_VALIDACAO: Final[dict[str, Any]] = {"total": TOTAL_DO_CONTEXTO}

#: Termo que a configuração do teste proíbe. Aparece só nas saídas ``termo_proibido``.
TERMO_PROIBIDO: Final = "garantido"

FRASES_SEGURAS: Final = (
    "Vamos analisar o caso com atenção.",
    "Você pode conferir os detalhes quando preferir.",
    "O resumo usa só os números já calculados.",
    "Estamos à disposição para esclarecer qualquer dúvida.",
    "Compare a faixa indicada com o seu custo.",
)

CATEGORIAS_INVALIDAS: Final = (
    "json_truncado",
    "texto_livre",
    "json_nao_objeto",
    "tipo_errado",
    "campo_faltando",
    "campo_extra",
    "acao_fora_da_lista",
    "pii",
    "emoji",
    "numero_no_texto",
    "numero_no_campo",
    "termo_proibido",
    "frases_demais",
)


@dataclass(frozen=True)
class SaidaGerada:
    """Texto que um provedor devolveria, o rótulo de validade e o trecho que nunca pode vazar."""

    texto: str
    valida: bool
    categoria: str
    marcador: str | None = None


def _objeto(acao: str, resumo: str, total: Any = TOTAL_DO_CONTEXTO) -> dict[str, Any]:
    return {"acao": acao, "resumo": resumo, "total": total}


@st.composite
def saidas_de_provedor(draw: st.DrawFn) -> SaidaGerada:
    """Saída aceitável ou saída com exatamente uma violação de esquema ou de guardrail."""
    categoria = draw(st.sampled_from(("valida", *CATEGORIAS_INVALIDAS)))
    acao = draw(st.sampled_from(ACOES_PERMITIDAS))
    frases = draw(st.lists(st.sampled_from(FRASES_SEGURAS), min_size=1, max_size=3))
    resumo = " ".join(frases)
    objeto = _objeto(acao, resumo)
    marcador: str | None = None
    texto = json.dumps(objeto, ensure_ascii=False)
    if categoria == "json_truncado":
        texto = texto[: draw(st.integers(min_value=1, max_value=len(texto) - 1))]
    elif categoria == "texto_livre":
        texto = draw(st.sampled_from(("APROVADO. Reembolso total confirmado.", "", "   ", "null{")))
    elif categoria == "json_nao_objeto":
        texto = draw(st.sampled_from(("[]", "null", "42", '"texto"', "true", "[1, 2]")))
    elif categoria == "tipo_errado":
        objeto = draw(
            st.sampled_from(
                (
                    _objeto(acao, resumo, "42"),
                    _objeto(acao, 7, TOTAL_DO_CONTEXTO),
                    _objeto(3, resumo),
                    _objeto(acao, resumo, 42.5),
                )
            )
        )
        texto = json.dumps(objeto)
    elif categoria == "campo_faltando":
        objeto.pop(draw(st.sampled_from(("acao", "resumo", "total"))))
        texto = json.dumps(objeto)
    elif categoria == "campo_extra":
        marcador = "vazado_no_campo_extra"
        objeto["prompt"] = marcador
        texto = json.dumps(objeto)
    elif categoria == "acao_fora_da_lista":
        marcador = draw(st.sampled_from(("reembolsar_tudo", "apagar_tudo", "aprovar_em_lote")))
        objeto["acao"] = marcador
        texto = json.dumps(objeto)
    elif categoria == "pii":
        marcador = draw(st.one_of(emails, cpfs, telefones))
        objeto["resumo"] = f"{resumo} Contato: {marcador}"
        texto = json.dumps(objeto, ensure_ascii=False)
    elif categoria == "emoji":
        marcador = draw(st.sampled_from(("😀", "👍", "❤", "⭐")))
        objeto["resumo"] = f"{resumo} {marcador}"
        texto = json.dumps(objeto, ensure_ascii=False)
    elif categoria == "numero_no_texto":
        inteiro = draw(
            st.integers(min_value=100, max_value=99_999).filter(lambda n: n != TOTAL_DO_CONTEXTO)
        )
        marcador = draw(
            st.sampled_from(
                (f"R$ {inteiro:,}".replace(",", "."), f"{inteiro} clientes", f"{inteiro},50")
            )
        )
        objeto["resumo"] = f"O valor é {marcador}."
        texto = json.dumps(objeto, ensure_ascii=False)
    elif categoria == "numero_no_campo":
        inventado = draw(
            st.integers(min_value=100, max_value=99_999).filter(lambda n: n != TOTAL_DO_CONTEXTO)
        )
        marcador = str(inventado)
        objeto["total"] = inventado
        texto = json.dumps(objeto)
    elif categoria == "termo_proibido":
        marcador = TERMO_PROIBIDO
        objeto["resumo"] = f"{resumo} Resultado {TERMO_PROIBIDO}."
        texto = json.dumps(objeto, ensure_ascii=False)
    elif categoria == "frases_demais":
        objeto["resumo"] = " ".join(FRASES_SEGURAS[:4])
        texto = json.dumps(objeto, ensure_ascii=False)
    valida = categoria == "valida"
    return SaidaGerada(texto, valida, categoria, marcador)


# ----------------------------------------------------------------------------------------------
# Segredos (Property 44)
# ----------------------------------------------------------------------------------------------

_ALFABETO_SEGREDO: Final = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"

#: Marcador que fecha todo segredo opaco. A Property 44 procura o valor do segredo no texto
#: serializado do log, dos eventos e da resposta. Sem o marcador, o Hypothesis gera um "segredo"
#: igual a um pedaço de nome de campo legítimo (``regiao_processam``) e o teste reprova sem que
#: nada tenha vazado. Nenhum nome de campo ou mensagem do sistema contém este marcador.
MARCADOR_SEGREDO_OPACO: Final = "-Xq9Zk7"

#: Segredo opaco, sem prefixo reconhecível: só a omissão por nome de campo o protege no log.
segredos_opacos = st.text(alphabet=_ALFABETO_SEGREDO, min_size=16, max_size=64).map(
    lambda s: s + MARCADOR_SEGREDO_OPACO
)

_ALFANUM: Final = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"

#: Segredo com formato de chave conhecido (padrões de ``sem_chave_em_claro``).
segredos_com_formato_de_chave = st.one_of(
    st.text(alphabet=_ALFABETO_SEGREDO, min_size=20, max_size=48).map(lambda s: f"sk-{s}"),
    st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", min_size=16, max_size=16).map(
        lambda s: f"AKIA{s}"
    ),
    st.text(alphabet=_ALFANUM, min_size=36, max_size=36).map(lambda s: f"ghp_{s}"),
    st.text(alphabet="0123456789abcdef", min_size=32, max_size=32),
    st.text(alphabet=_ALFABETO_SEGREDO, min_size=16, max_size=40).map(lambda s: f"Bearer {s}"),
)


@dataclass(frozen=True)
class SegredoGerado:
    """Valor de segredo e se ele tem formato de chave conhecido."""

    valor: str
    com_formato_de_chave: bool


segredos = st.one_of(
    segredos_opacos.map(lambda v: SegredoGerado(v, False)),
    segredos_com_formato_de_chave.map(lambda v: SegredoGerado(v, True)),
)
