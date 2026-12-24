"""Regras cruzadas de validação da configuração (tarefa 7.2).

O JSON Schema confere o formato de cada campo. Estas regras olham mais de um campo, o valor
já herdado ou o arquivo de perfis, e devolvem o motivo de rejeição do design:
``llm_nao_permitido`` (29.4, 29.5, 4.10, 13.11),
``limiar_invalido`` (29.6, 10.3, 16.15, 6.3, 6.4, 7.3), ``provedor_nao_suportado`` (31.7),
``segredo_em_configuracao`` (32.3),
``perfil_externo_nao_permitido`` (35.5, 35.6), ``classificacao_dado_obrigatoria`` (11.12, 35.5)
e ``orcamento_latencia_excedido`` (33.4, 33.5).
Os motivos ``perfil_inexistente``, ``perfil_repetido_na_cadeia``, ``perfil_duplicado`` e
``timeout_total_menor_que_timeout`` completam as regras que o README de contratos deixou
"a definir" (33.1, 33.3, 31.4).

Nenhuma regra levanta exceção por causa de configuração malformada: documento fora do formato
vira violação do esquema, que ``validar_conjunto`` junta às demais. As mensagens são em pt-BR e
não repetem valores de campo, porque o valor pode ser um segredo (Req 32.3, 32.4).

Limiares de decisão não aparecem aqui: o que vale é a Configuracao_Agente (Req 48.2). As
únicas constantes numéricas são o orçamento de latência do Amigão, fixado pelo Requisito 9, e
a tolerância da soma de pesos.
"""

from __future__ import annotations

import itertools
import json
import math
import re
from collections.abc import Iterator, Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

from olist.nucleo.configuracao.carregador import (
    PASTA_CONTRATOS,
    juntar,
    validar_esquema_conjunto,
)
from olist.nucleo.configuracao.modelos import (
    AUSENTE,
    ConjuntoConfiguracao,
    Nivel,
    Violacao,
    buscar,
    niveis_do_agente,
    subagentes_de,
)

# Orçamento de latência do Amigão (Req 9, 33.4): 3 segundos de ponta a ponta.
ORCAMENTO_LATENCIA_AMIGAO_MS: Final = 3000
# Tolerância numérica da soma dos pesos do score_comb (ponto flutuante).
TOLERANCIA_SOMA_PESOS: Final = 1e-9

SUBAGENTE_SQL: Final = "subagente_sql"
SUBAGENTE_REGRA: Final = "subagente_regra"
SUBAGENTE_IA: Final = "subagente_ia"
TIPOS_SEM_LLM: Final = frozenset({SUBAGENTE_SQL, SUBAGENTE_REGRA})

# Subagentes de linguagem (Req 2, matriz de decisão): os cinco que o Gateway_LLM atende.
# Os demais são SQL ou REGRA e nunca usam LLM (Req 4.10, 13.11, 29.4). O teste de contrato
# confere esta lista com os esquemas de `contratos/subagentes`.
SUBAGENTES_IA: Final = frozenset(
    {
        "explicador_amigao",
        "classificador",
        "redator_review",
        "explicador_mercado",
        "redator_mensagem",
    }
)
# Blocos que só fazem sentido com LLM. Subagente SQL ou REGRA não pode ter nenhum (29.5).
CHAVES_DE_LLM: Final = (
    "llm",
    "prompt",
    "guardrails",
    "orcamento_llm",
    "max_contexto_tokens",
    "texto_padrao",
    "subagentes",
)
# Pares (bloco, limiar menor, limiar maior) que precisam estar em ordem estrita, nos blocos do
# agente: severidade (10.3), risco logístico (6.3), confiança do agente e da rota (7.3, 6.4) e
# sazonalidade do Mercado (16.3).
LIMIARES_EM_ORDEM: Final = (
    ("severidade", "limite_baixa_dias", "limite_media_dias"),
    ("risco", "prob_atraso_media", "prob_atraso_alta"),
    ("confianca", "n_media", "n_alta"),
    ("confianca", "rota_media", "rota_alta"),
    ("sazonalidade", "limiar_media", "limiar_alta"),
)
SUBAGENTE_DO_ORCAMENTO: Final = "explicador_amigao"  # S6 do Amigão (Req 33.4)
AGENTE_DO_ORCAMENTO: Final = "amigao"
CHAVES_COM_NOME_DE_SEGREDO: Final = frozenset({"segredo_ref", "segredo_experimento_ref"})

ROTULO_GLOBAL: Final = "global"
ROTULO_PERFIS: Final = "perfis"

_MENSAGENS: Final = {
    "llm_nao_permitido": "Subagente SQL ou REGRA não usa LLM. Remova este campo.",
    "subagente_ia_invalido": "Este subagente é SQL ou REGRA e não pode ser declarado como IA.",
    "limiar_invalido": "Os limiares não são coerentes entre si.",
    "provedor_nao_suportado": "O provedor de LLM não é suportado.",
    "segredo_em_configuracao": "O valor parece uma chave de API. Informe só o nome do segredo.",
    "perfil_externo_nao_permitido": (
        "Fluxo com dado sensível só aceita Perfil_LLM local, e este perfil não é local."
    ),
    "classificacao_dado_obrigatoria": (
        "Fluxo com texto de cliente exige classificacao_dado dado_sensivel."
    ),
    "perfil_inexistente": "O perfil não existe em perfis_llm.",
    "perfil_repetido_na_cadeia": "O perfil ativo não pode repetir-se na cadeia de fallback.",
    "perfil_duplicado": "Dois perfis usam o mesmo id.",
    "timeout_total_menor_que_timeout": (
        "O tempo total das tentativas não pode ser menor que o timeout de uma tentativa."
    ),
}


def _v(campo: str, motivo: str, arquivo: str, detalhe: str = "") -> Violacao:
    mensagem = _MENSAGENS.get(motivo, "Valor rejeitado.")
    return Violacao(campo, motivo, f"{mensagem} {detalhe}".strip(), arquivo)


def rotulo_do_agente(agente_id: str) -> str:
    return f"agentes/{agente_id}"


# ------------------------------------------------------------------------- leitura dos contratos


@lru_cache(maxsize=4)
def _contrato(pasta_contratos: Path, nome: str) -> Mapping[str, Any]:
    conteudo: Mapping[str, Any] = json.loads(
        (pasta_contratos / "configuracao" / nome).read_text(encoding="utf-8")
    )
    return conteudo


def _padrao_do_esquema(pasta: Path, bloco: str, chave: str) -> Any:
    """Valor `default` de ``$defs/<bloco>/properties/<chave>`` em configuracao_agente.json."""
    try:
        return _contrato(pasta, "configuracao_agente.json")["$defs"][bloco]["properties"][chave][
            "default"
        ]
    except KeyError:
        return AUSENTE


@lru_cache(maxsize=4)
def _padroes_de_segredo(pasta_contratos: Path) -> tuple[re.Pattern[str], re.Pattern[str]]:
    """Padrões `sem_chave_em_claro` e `nome_segredo` do esquema: a regex não é copiada aqui."""
    defs = _contrato(pasta_contratos, "comum.json")["$defs"]
    return (
        re.compile(defs["sem_chave_em_claro"]["not"]["pattern"]),
        re.compile(defs["nome_segredo"]["not"]["pattern"]),
    )


@lru_cache(maxsize=4)
def _subagentes_com_dado_sensivel(pasta_contratos: Path) -> Mapping[str, frozenset[str]]:
    """Agente para subagentes de texto de cliente, de ``x-obrigatoria-dado-sensivel``."""
    mapa = _contrato(pasta_contratos, "comum.json")["$defs"]["classificacao_dado"][
        "x-obrigatoria-dado-sensivel"
    ]
    return {agente: frozenset(nomes) for agente, nomes in mapa.items()}


@lru_cache(maxsize=4)
def _provedores(pasta_contratos: Path) -> frozenset[str]:
    enum = _contrato(pasta_contratos, "perfil_llm.json")["properties"]["provedor"]["enum"]
    return frozenset(enum)


# --------------------------------------------------------------------------- utilidades de acesso


def _perfis_por_id(conjunto: ConjuntoConfiguracao) -> dict[str, Mapping[str, Any]]:
    return {str(p["id"]): p for p in conjunto.perfis if isinstance(p, Mapping) and "id" in p}


def _texto_lista(valor: Any) -> list[str]:
    if isinstance(valor, list):
        return [x for x in valor if isinstance(x, str)]
    return []


def _contextos_de_llm(
    conjunto: ConjuntoConfiguracao,
) -> Iterator[tuple[str, str, list[Nivel]]]:
    """Cada ponto onde o LLM é usado: Global, cada agente e cada Subagente_IA.

    Devolve (rótulo do arquivo, prefixo do campo, níveis da herança até esse ponto).
    """
    yield ROTULO_GLOBAL, "", [("global", conjunto.global_)]
    for agente_id in sorted(conjunto.agentes):
        doc = conjunto.agentes[agente_id]
        rotulo = rotulo_do_agente(agente_id)
        yield rotulo, "", niveis_do_agente(conjunto, agente_id)
        for nome, sub in sorted(subagentes_de(doc).items()):
            if sub.get("tipo") == SUBAGENTE_IA:
                yield rotulo, f"subagentes.{nome}.", niveis_do_agente(conjunto, agente_id, nome)


def _numero(valor: Any) -> float | None:
    if isinstance(valor, bool) or not isinstance(valor, int | float):
        return None
    return float(valor)


# ------------------------------------------------------------------------------------ regras


def varrer_segredos(
    conjunto: ConjuntoConfiguracao, pasta_contratos: Path = PASTA_CONTRATOS
) -> list[Violacao]:
    """Rejeita todo valor de texto que case com padrão de chave de API (Req 32.3).

    A varredura cobre todos os valores do arquivo, e não só os campos de texto livre que o
    esquema marca. Em ``segredo_ref`` e ``segredo_experimento_ref`` vale também o padrão do
    nome de segredo (que recusa valor com cara de chave). A regex vem do esquema.
    """
    chave_em_claro, nome_invalido = _padroes_de_segredo(pasta_contratos)
    achados: list[Violacao] = []

    def varrer(no: Any, campo: str, arquivo: str, chave: str | None) -> None:
        if isinstance(no, str):
            suspeito = chave_em_claro.search(no) or (
                chave in CHAVES_COM_NOME_DE_SEGREDO and nome_invalido.search(no)
            )
            if suspeito:
                achados.append(_v(campo, "segredo_em_configuracao", arquivo))
        elif isinstance(no, Mapping):
            for k, v in no.items():
                varrer(v, juntar(campo, str(k)), arquivo, str(k))
        elif isinstance(no, list | tuple):
            for i, v in enumerate(no):
                varrer(v, juntar(campo, i), arquivo, chave)

    varrer(conjunto.global_, "", ROTULO_GLOBAL, None)
    for agente_id, doc in sorted(conjunto.agentes.items()):
        varrer(doc, "", rotulo_do_agente(agente_id), None)
    varrer({"perfis": conjunto.perfis}, "", ROTULO_PERFIS, None)
    return achados


def _regra_llm_nao_permitido(conjunto: ConjuntoConfiguracao) -> list[Violacao]:
    achados: list[Violacao] = []
    for agente_id, doc in sorted(conjunto.agentes.items()):
        rotulo = rotulo_do_agente(agente_id)
        if doc.get("tipo") in TIPOS_SEM_LLM:
            achados += [_v(c, "llm_nao_permitido", rotulo) for c in CHAVES_DE_LLM if c in doc]
        for nome, sub in sorted(subagentes_de(doc).items()):
            tipo = sub.get("tipo")
            base = f"subagentes.{nome}"
            if tipo in TIPOS_SEM_LLM:
                achados += [
                    _v(f"{base}.{c}", "llm_nao_permitido", rotulo)
                    for c in CHAVES_DE_LLM
                    if c in sub
                ]
            elif tipo == SUBAGENTE_IA and nome not in SUBAGENTES_IA:
                achados.append(_v(f"{base}.tipo", "llm_nao_permitido", rotulo))
    return achados


def _regra_provedores(conjunto: ConjuntoConfiguracao, pasta_contratos: Path) -> list[Violacao]:
    suportados = _provedores(pasta_contratos)
    achados: list[Violacao] = []
    vistos: set[str] = set()
    for i, perfil in enumerate(conjunto.perfis):
        if not isinstance(perfil, Mapping):
            continue
        provedor = perfil.get("provedor")
        if isinstance(provedor, str) and provedor not in suportados:
            achados.append(
                _v(juntar("perfis", i, "provedor"), "provedor_nao_suportado", ROTULO_PERFIS)
            )
        id_perfil = perfil.get("id")
        if isinstance(id_perfil, str):
            if id_perfil in vistos:
                achados.append(_v(juntar("perfis", i, "id"), "perfil_duplicado", ROTULO_PERFIS))
            vistos.add(id_perfil)
    return achados


def _regra_perfis_da_cadeia(conjunto: ConjuntoConfiguracao) -> list[Violacao]:
    """Existência, repetição e localidade dos perfis do fluxo (33.1, 35.5, 35.6)."""
    perfis = _perfis_por_id(conjunto)
    achados: list[Violacao] = []
    for arquivo, prefixo, niveis in _contextos_de_llm(conjunto):
        ativo, _ = buscar(niveis, "llm.perfil")
        fallback = _texto_lista(buscar(niveis, "llm.fallback")[0])
        sensivel = buscar(niveis, "llm.classificacao_dado")[0] == "dado_sensivel"
        cadeia: list[tuple[str, str]] = []
        if isinstance(ativo, str):
            cadeia.append((f"{prefixo}llm.perfil", ativo))
        cadeia += [(f"{prefixo}llm.fallback[{i}]", pid) for i, pid in enumerate(fallback)]
        for campo, perfil_id in cadeia:
            perfil = perfis.get(perfil_id)
            if perfil is None:
                achados.append(_v(campo, "perfil_inexistente", arquivo))
            elif sensivel and perfil.get("local") is not True:
                achados.append(_v(campo, "perfil_externo_nao_permitido", arquivo))
        if isinstance(ativo, str) and ativo in fallback:
            campo = f"{prefixo}llm.fallback[{fallback.index(ativo)}]"
            achados.append(_v(campo, "perfil_repetido_na_cadeia", arquivo))
    return achados


def _regra_classificacao_obrigatoria(
    conjunto: ConjuntoConfiguracao, pasta_contratos: Path
) -> list[Violacao]:
    """Agente e subagentes de texto de cliente exigem ``dado_sensivel`` efetivo (11.12, 35.5).
    A lista vem do contrato (``x-obrigatoria-dado-sensivel``). Vale o valor herdado: ausente
    equivale ao padrão ``normal`` e também é rejeitado (falha fechada).
    """
    obrigatorios = _subagentes_com_dado_sensivel(pasta_contratos)
    achados: list[Violacao] = []
    for agente_id, nomes in sorted(obrigatorios.items()):
        doc = conjunto.agentes.get(agente_id)
        if doc is None:
            continue
        rotulo = rotulo_do_agente(agente_id)
        alvos: list[tuple[str, str | None]] = [("", None)]
        alvos += [(f"subagentes.{n}.", n) for n in sorted(nomes) if n in subagentes_de(doc)]
        for prefixo, nome in alvos:
            niveis = niveis_do_agente(conjunto, agente_id, nome)
            if buscar(niveis, "llm.classificacao_dado")[0] != "dado_sensivel":
                achados.append(
                    _v(f"{prefixo}llm.classificacao_dado", "classificacao_dado_obrigatoria", rotulo)
                )
    return achados


def _regra_timeout_total(conjunto: ConjuntoConfiguracao) -> list[Violacao]:
    achados: list[Violacao] = []
    for arquivo, prefixo, niveis in _contextos_de_llm(conjunto):
        total = _numero(buscar(niveis, "llm.timeout_total_ms")[0])
        por_tentativa = _numero(buscar(niveis, "llm.timeout_ms")[0])
        if total is not None and por_tentativa is not None and total < por_tentativa:
            achados.append(
                _v(f"{prefixo}llm.timeout_total_ms", "timeout_total_menor_que_timeout", arquivo)
            )
    return achados


def _regra_orcamento_do_amigao(
    conjunto: ConjuntoConfiguracao, pasta_contratos: Path
) -> list[Violacao]:
    """Soma do tempo do S6 mais o de SQL e REGRA no máximo igual a 3 s (33.4, 33.5).

    O tempo do S6 é o ``timeout_total_ms`` efetivo, que já limita todas as tentativas e
    perfis da Cadeia_Fallback em uma chamada (33.3). Sem ele, vale o pior caso da cadeia:
    ``timeout_ms`` por tentativa, ``retentativas + 1`` tentativas por perfil, todos os perfis.
    """
    doc = conjunto.agentes.get(AGENTE_DO_ORCAMENTO)
    if doc is None:
        return []
    subs = subagentes_de(doc)
    alvo = SUBAGENTE_DO_ORCAMENTO if SUBAGENTE_DO_ORCAMENTO in subs else None
    niveis = niveis_do_agente(conjunto, AGENTE_DO_ORCAMENTO, alvo)
    total, _ = buscar(niveis, "llm.timeout_total_ms")
    tempo_s6 = _numero(total)
    if tempo_s6 is None:
        por_tentativa = _numero(buscar(niveis, "llm.timeout_ms")[0])
        retentativas = _numero(buscar(niveis, "llm.retentativas")[0]) or 0
        cadeia = 1 + len(_texto_lista(buscar(niveis, "llm.fallback")[0]))
        if por_tentativa is None:
            return []
        tempo_s6 = por_tentativa * (retentativas + 1) * cadeia
    sql, _ = buscar(niveis, "parametros_amigao.tempo_estimado_sql_regra_ms")
    if sql is AUSENTE:
        sql = _padrao_do_esquema(
            pasta_contratos, "parametros_amigao", "tempo_estimado_sql_regra_ms"
        )
    tempo_sql = _numero(sql)
    if tempo_sql is None or tempo_s6 + tempo_sql <= ORCAMENTO_LATENCIA_AMIGAO_MS:
        return []
    campo = "llm.timeout_total_ms" if total is not AUSENTE else "llm.timeout_ms"
    if alvo is not None:
        campo = f"subagentes.{alvo}.{campo}"
    detalhe = (
        f"S6 {tempo_s6:g} ms mais {tempo_sql:g} ms de SQL e REGRA passam do orçamento de "
        f"{ORCAMENTO_LATENCIA_AMIGAO_MS} ms."
    )
    return [
        _v(campo, "orcamento_latencia_excedido", rotulo_do_agente(AGENTE_DO_ORCAMENTO), detalhe)
    ]


def _regra_limiares(conjunto: ConjuntoConfiguracao, pasta_contratos: Path) -> list[Violacao]:
    """Coerência entre limiares do mesmo bloco (10.3, 16.15, 29.6, 6.3, 6.4, 7.3)."""
    achados: list[Violacao] = []
    for agente_id, doc in sorted(conjunto.agentes.items()):
        rotulo = rotulo_do_agente(agente_id)
        achados += _limites_de_amostra(doc, rotulo)
        for bloco, menor, maior in LIMIARES_EM_ORDEM:
            achados += _limiares_em_ordem(doc, bloco, menor, maior, rotulo, pasta_contratos)
        achados += _faixas_de_cubagem(doc, rotulo)
        ranking = doc.get("ranking")
        pesos = ranking.get("pesos") if isinstance(ranking, Mapping) else None
        if isinstance(pesos, Mapping):
            valores = [_numero(v) for v in pesos.values()]
            if any(v is None or v < 0 for v in valores) or not math.isclose(
                sum(v for v in valores if v is not None), 1.0, abs_tol=TOLERANCIA_SOMA_PESOS
            ):
                achados.append(_v("ranking.pesos", "limiar_invalido", rotulo))
        achados += _confianca_n_alta(agente_id, conjunto, rotulo, pasta_contratos)
    achados += _limites_de_amostra(conjunto.global_, ROTULO_GLOBAL)
    return achados


SUBAGENTE_DO_RANKING: Final = "concorrencia_ranking"


def _confianca_n_alta(
    agente_id: str, conjunto: ConjuntoConfiguracao, arquivo: str, pasta_contratos: Path
) -> list[Violacao]:
    """``ranking.confianca_n_alta`` menor que ``limites.amostra_minima`` (16.20), na configuração
    efetiva do S3: Global, agente e subagente ``concorrencia_ranking``, o mais específico vence.
    Chave ausente vale o padrão do esquema. O ``detalhe`` diz de que nível veio a amostra mínima."""
    doc = conjunto.agentes[agente_id]
    alvo = SUBAGENTE_DO_RANKING if SUBAGENTE_DO_RANKING in subagentes_de(doc) else None
    niveis = niveis_do_agente(conjunto, agente_id, alvo)
    if not any(isinstance(n.get("ranking"), Mapping) for o, n in niveis if o != "global"):
        return []
    bruto, origem_n = buscar(niveis, "ranking.confianca_n_alta")
    if bruto is AUSENTE:
        bruto = _padrao_do_esquema(pasta_contratos, "ranking", "confianca_n_alta")
        origem_n = None
    n_alta = _numero(bruto)
    minimo_bruto, origem_min = buscar(niveis, "limites.amostra_minima")
    minimo = _numero(minimo_bruto)
    if n_alta is None or minimo is None or n_alta >= minimo:
        return []
    de_n = f"do nível {origem_n}" if origem_n else "do padrão do esquema"
    campo = "ranking.confianca_n_alta"
    if alvo is not None and origem_n == "subagente":
        campo = f"subagentes.{alvo}.{campo}"
    detalhe = (
        f"É preciso definir ranking.confianca_n_alta ({n_alta:g}, {de_n}) maior ou igual a "
        f"limites.amostra_minima ({minimo:g}, do nível {origem_min})."
    )
    return [_v(campo, "limiar_invalido", arquivo, detalhe)]


def _limiares_em_ordem(
    doc: Mapping[str, Any],
    bloco: str,
    menor: str,
    maior: str,
    arquivo: str,
    pasta_contratos: Path,
) -> list[Violacao]:
    """``bloco.menor`` deve ser menor que ``bloco.maior``. Ausente vale o padrão."""
    valores = doc.get(bloco)
    if not isinstance(valores, Mapping):
        return []
    dois = [
        _numero(valores[c] if c in valores else _padrao_do_esquema(pasta_contratos, bloco, c))
        for c in (menor, maior)
    ]
    if dois[0] is None or dois[1] is None or dois[0] < dois[1]:
        return []
    return [_v(f"{bloco}.{menor}", "limiar_invalido", arquivo)]


def _faixas_de_cubagem(doc: Mapping[str, Any], arquivo: str) -> list[Violacao]:
    """``parametros_amigao.faixas_cubagem`` precisa ser estritamente crescente (Req 5.1)."""
    bloco = doc.get("parametros_amigao")
    faixas = bloco.get("faixas_cubagem") if isinstance(bloco, Mapping) else None
    if not isinstance(faixas, list):
        return []
    numeros = [n for n in map(_numero, faixas) if n is not None]  # tipo errado é do esquema
    if any(a >= b for a, b in itertools.pairwise(numeros)):
        return [_v("parametros_amigao.faixas_cubagem", "limiar_invalido", arquivo)]
    return []


def _limites_de_amostra(doc: Mapping[str, Any], arquivo: str) -> list[Violacao]:
    """``limites.amostra_minima`` menor que 1, no nível do arquivo e nos subagentes (29.6)."""
    achados: list[Violacao] = []
    alvos: list[tuple[str, Mapping[str, Any]]] = [("", doc)]
    alvos += [(f"subagentes.{n}.", s) for n, s in sorted(subagentes_de(doc).items())]
    for prefixo, no in alvos:
        limites = no.get("limites")
        minimo = _numero(limites.get("amostra_minima")) if isinstance(limites, Mapping) else None
        if minimo is not None and minimo < 1:
            achados.append(_v(f"{prefixo}limites.amostra_minima", "limiar_invalido", arquivo))
    return achados


def validar_regras(
    conjunto: ConjuntoConfiguracao, pasta_contratos: Path = PASTA_CONTRATOS
) -> list[Violacao]:
    """Aplica todas as regras cruzadas. Lista vazia significa que nenhuma foi violada."""
    return [
        *_regra_llm_nao_permitido(conjunto),
        *_regra_limiares(conjunto, pasta_contratos),
        *_regra_provedores(conjunto, pasta_contratos),
        *_regra_perfis_da_cadeia(conjunto),
        *_regra_classificacao_obrigatoria(conjunto, pasta_contratos),
        *_regra_timeout_total(conjunto),
        *_regra_orcamento_do_amigao(conjunto, pasta_contratos),
    ]


def validar_conjunto(
    conjunto: ConjuntoConfiguracao, pasta_contratos: Path = PASTA_CONTRATOS
) -> list[Violacao]:
    """Segredos, esquema e regras cruzadas de um conjunto (Req 28.5, 29.4 a 29.6, 30.2, 32.3).

    Ordem de precedência no mesmo campo: segredo, regra cruzada e esquema. O motivo mais
    específico vence, então um ``llm`` em subagente SQL aparece como ``llm_nao_permitido``, e
    não como ``campo_nao_permitido``. Lista vazia significa configuração válida.
    """
    nomes = {ROTULO_GLOBAL: ROTULO_GLOBAL, ROTULO_PERFIS: ROTULO_PERFIS}
    nomes.update({a: rotulo_do_agente(a) for a in conjunto.agentes})
    candidatas = [
        *varrer_segredos(conjunto, pasta_contratos),
        *validar_regras(conjunto, pasta_contratos),
        *validar_esquema_conjunto(conjunto, pasta_contratos, nomes),
    ]
    resultado: list[Violacao] = []
    campos_vistos: set[tuple[str | None, str]] = set()
    for v in candidatas:
        if (v.arquivo, v.campo) in campos_vistos:
            continue
        campos_vistos.add((v.arquivo, v.campo))
        resultado.append(v)
    return resultado
