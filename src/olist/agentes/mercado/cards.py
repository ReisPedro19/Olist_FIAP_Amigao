"""Mercado: do ranking guardado aos campos do Card ``mercado_oportunidade`` (tarefa 18.8; Req 42.1,
42.8, 17.3, 17.4, 48.3, F1).
Este módulo é REGRA pura: não chama LLM, não abre DuckDB e não lê relógio. Ele traduz o que o
pipeline calculou (S1 a S4) em dados neutros que o Montador de Card (``olist.api.montador_card``)
valida contra o Esquema_Card 1.1. A camada ``api`` não importa ``agentes``, então a ponte é este
formato de dicionários.
**Um só caminho.** ``ranking_guardado`` produz o JSON que o relatório semanal grava na coluna
``ranking`` e que a rota ``GET /v1/mercado/oportunidades`` usa ao vivo. ``campos_dos_cards`` lê
esse mesmo JSON, ao vivo ou da tabela (``GET /v1/mercado/relatorio-semanal``), e devolve os campos
de cada Card. Assim o Card da rota de oportunidades e o do relatório saem da mesma função.
**O que o JSON guarda a mais que o contrato do S3** (``docs/decisoes/mercado-api.md``, A2):
``etapas`` (S1 a S3 sem ``saida``, para a Trilha_Pipeline, F1) e, por oportunidade, as
``decisoes`` dos três fatores do ``score_comb`` (Req 48.3) e os metadados do S4 (``texto_padrao``,
``perfil_usado``, ``fallback`` e a etapa S4). ``motivo_inclusao`` e ``omitidas_por_corte`` ficam
fora: são só do log (16.22).
**Texto.** O texto do Card vem do S4 (``explicacoes``). Oportunidade sem explicação (entrada
inválida no S4) não vira Card: o S4 a descartou e o Card sem texto não cumpre o esquema.
Privacidade: só categoria, UF, métricas e texto do Explicador. Nada de ``cliente_pseudo``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any, Final

from olist.agentes.mercado.pipeline import AnaliseMercado

TIPO_CARD: Final = "mercado_oportunidade"
STATUS_NOVA: Final = "nova"
#: Motivos que a Trilha_Pipeline aceita em etapa ``degradado`` (``resultado_etapa.json``).
_MOTIVOS_DE_DEGRADACAO: Final = frozenset(
    {
        "cadeia_fallback_esgotada",
        "tempo_total_excedido",
        "orcamento_llm_esgotado",
        "ia_desabilitada",
    }
)
_MOTIVO_PADRAO_DE_DEGRADACAO: Final = "cadeia_fallback_esgotada"
_ETAPAS: Final = (
    ("S1", "atualidade", "sql"),
    ("S2", "perfil_assinante", "sql"),
    ("S3", "concorrencia_ranking", "regra"),
)
_ETAPA_S4: Final = ("S4", "explicador_mercado", "ia")

StatusDe = Callable[[str, str, str], str]
"""``(oportunidade_id, categoria, uf) -> status`` do Card (``nova``, ``interesse``, ``seguida``,
``ignorada``)."""


def _etapa(
    numero: str,
    subagente: str,
    tipo: str,
    duracao_ms: int,
    *,
    status: str = "ok",
    motivo: str | None = None,
) -> dict[str, Any]:
    return {
        "etapa": numero,
        "subagente": subagente,
        "tipo": tipo,
        "status": status,
        "duracao_ms": duracao_ms,
        "motivo": motivo,
    }


def _etapas_do_pipeline(analise: AnaliseMercado, *, duracoes: bool) -> list[dict[str, Any]]:
    """S1 a S3 sem ``saida`` (F1). Só as que rodaram, e todas com ``status = ok``: falha de SQL ou
    de REGRA sobe como exceção e nunca chega ao Card (R-21)."""
    ran = {
        "S1": analise.atualidade is not None,
        "S2": analise.perfil is not None,
        "S3": analise.ranking is not None,
    }
    return [
        _etapa(numero, subagente, tipo, analise.duracoes_ms.get(numero, 0) if duracoes else 0)
        for numero, subagente, tipo in _ETAPAS
        if ran[numero]
    ]


def _detalhes_do_s4(analise: AnaliseMercado, *, duracoes: bool) -> dict[str, dict[str, Any]]:
    """Decisões do S3 e metadados do S4 por ``oportunidade_id`` (só as que o S4 explicou)."""
    ranking, explicacao = analise.ranking, analise.explicacao
    if ranking is None or explicacao is None:
        return {}
    decisoes = {o.oportunidade_id: o.decisoes() for o in ranking.oportunidades}
    duracao = analise.duracoes_ms.get("S4", 0) if duracoes else 0
    detalhes: dict[str, dict[str, Any]] = {}
    for item in explicacao.itens:
        motivo = item.motivo_degradacao
        if item.texto_padrao and motivo not in _MOTIVOS_DE_DEGRADACAO:
            motivo = _MOTIVO_PADRAO_DE_DEGRADACAO
        detalhes[item.oportunidade_id] = {
            "decisoes": decisoes.get(item.oportunidade_id, []),
            "texto_padrao": item.texto_padrao,
            "perfil_usado": item.perfil_usado,
            "fallback": item.fallback,
            "etapa_s4": _etapa(
                *_ETAPA_S4,
                duracao,
                status=item.status_etapa,
                motivo=motivo if item.texto_padrao else None,
            ),
        }
    return detalhes


def ranking_guardado(analise: AnaliseMercado, *, duracoes: bool = True) -> dict[str, Any]:
    """JSON do ranking que fica junto do relatório semanal (R5) e alimenta os Cards.
    ``oportunidades`` segue o contrato do S3. ``etapas`` e ``por_oportunidade`` são acréscimos
    (A2). Vale também com a lista vazia: o motivo e a flag ``perfil_insuficiente`` ficam.
    ``duracoes = False`` zera ``duracao_ms`` da trilha: o relatório semanal grava assim, porque o
    mesmo resultado precisa dar o mesmo texto (Property 48) e a duração muda a cada execução."""
    ranking = analise.ranking
    return {
        "oportunidades": [] if ranking is None else [o.como_dict() for o in ranking.oportunidades],
        "atingiram_piso": 0 if ranking is None else ranking.atingiram_piso,
        "motivo_vazio": analise.motivo_lista_vazia,
        "perfil_insuficiente": analise.perfil_insuficiente,
        "etapas": _etapas_do_pipeline(analise, duracoes=duracoes),
        "por_oportunidade": _detalhes_do_s4(analise, duracoes=duracoes),
    }


def explicacoes_do_s4(analise: AnaliseMercado) -> list[dict[str, Any]]:
    """Saída do S4 no formato do contrato (``mercado_s4_explicador_mercado.json``)."""
    explicacao = analise.explicacao
    return [] if explicacao is None else [item.como_dict() for item in explicacao.itens]


def _corpo(
    oportunidade: Mapping[str, Any],
    texto: Mapping[str, Any],
    *,
    posicao: int,
    atingiram_piso: int,
    status: str,
    nome_exibicao: str | None,
) -> dict[str, Any]:
    corpo: dict[str, Any] = {
        "oportunidade_id": oportunidade["oportunidade_id"],
        "posicao_ranking": posicao,
        "status": status,
        "categoria": oportunidade["categoria"],
        "uf": oportunidade["uf"],
        "score": oportunidade["score"],
        "metricas": {
            "concorrentes": oportunidade["concorrentes"],
            "concentracao_top10": oportunidade["concentracao_top10"],
            "preco_p25": oportunidade["preco_p25"],
            "preco_p75": oportunidade["preco_p75"],
            "frete_medio": oportunidade["frete_medio"],
            "prazo_medio": oportunidade["prazo_medio"],
        },
        "texto": {
            "titulo": texto["titulo"],
            "dado_chave": texto["dado_chave"],
            "frases": list(texto["frases"]),
            "bullets": list(texto["bullets"]),
            "proximo_passo": texto["proximo_passo"],
        },
        "origem": dict(oportunidade["origem"]),
        "ranking": {"atingiram_piso": atingiram_piso},
    }
    if nome_exibicao is not None:
        corpo["nome_exibicao"] = nome_exibicao
    return corpo


def campos_dos_cards(
    ranking: Mapping[str, Any],
    explicacoes: Sequence[Mapping[str, Any]],
    *,
    nomes_categoria: Mapping[str, str],
    status_de: StatusDe,
) -> list[dict[str, Any]]:
    """Campos de cada Card da lista, na ordem do ranking (``posicao_ranking`` = posição no S3).
    Cada item traz ``oportunidade_id``, ``categoria``, ``uf``, ``data_referencia`` e ``campos``,
    que são os argumentos de ``EntradaCard`` que não dependem da execução (``confianca``, ``n``,
    ``corpo``, ``etapas``, ``decisoes`` e os do S4). ``status_de`` diz o estado de cada uma."""
    texto_por_id = {str(e["oportunidade_id"]): e for e in explicacoes}
    detalhes = ranking.get("por_oportunidade", {})
    base = list(ranking.get("etapas", []))
    atingiram_piso = int(ranking["atingiram_piso"])
    cards: list[dict[str, Any]] = []
    for posicao, oportunidade in enumerate(ranking["oportunidades"], start=1):
        id_ = str(oportunidade["oportunidade_id"])
        texto, detalhe = texto_por_id.get(id_), detalhes.get(id_)
        if texto is None or detalhe is None:
            continue
        categoria, uf = str(oportunidade["categoria"]), str(oportunidade["uf"])
        cards.append(
            {
                "oportunidade_id": id_,
                "categoria": categoria,
                "uf": uf,
                "data_referencia": oportunidade["origem"]["data_referencia"],
                "campos": {
                    "confianca": oportunidade["confianca"],
                    "n": oportunidade["origem"]["n_amostra"],
                    "dados_insuficientes": False,
                    "usa_llm": not detalhe["texto_padrao"],
                    "perfil_usado": detalhe["perfil_usado"],
                    "fallback": detalhe["fallback"],
                    "texto_padrao": detalhe["texto_padrao"],
                    "corpo": _corpo(
                        oportunidade,
                        texto,
                        posicao=posicao,
                        atingiram_piso=atingiram_piso,
                        status=status_de(id_, categoria, uf),
                        nome_exibicao=nomes_categoria.get(categoria),
                    ),
                    "etapas": [*base, detalhe["etapa_s4"]],
                    "decisoes": list(detalhe["decisoes"]),
                },
            }
        )
    return cards
