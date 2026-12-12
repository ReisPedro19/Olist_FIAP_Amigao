"""Herança global → agente → subagente e configuração efetiva com a origem de cada valor.

Requisitos: 29.2, 29.3, 29.8 e 31.5. Tarefa 7.3.

Regra de resolução (29.2, 29.3): cada campo vem do nível mais específico que o define, e o
campo ausente usa o nível imediatamente acima. Blocos (``llm``, ``limites``...) se combinam por
chave, então um subagente que só troca ``llm.perfil`` continua herdando ``llm.temperatura``.
Valores folha, inclusive listas (``llm.fallback``) e nulo, são substituídos inteiros. É a mesma
regra de ``modelos.buscar``, que as regras cruzadas usam para ler um campo isolado.

Subagente SQL ou REGRA nunca usa LLM (29.4): a configuração efetiva dele não traz nenhum
bloco de LLM, mesmo que a Global e o agente os definam, e ``usa_llm`` fica falso.

``ia_habilitada``, ``retencao_dias`` e ``rate_limit`` valem só para a Configuracao_Global e não
descem aos agentes (contrato do OpenAPI, parâmetro ``AgenteConfigId``).

A configuração efetiva é uma cópia: alterá-la não muda o conjunto de origem.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from olist.nucleo.configuracao.carregador import PASTA_CONTRATOS, juntar, validar_documento
from olist.nucleo.configuracao.modelos import (
    CHAVES_DE_ESTRUTURA,
    CHAVES_SO_GLOBAIS,
    ConjuntoConfiguracao,
    Documento,
    Nivel,
    Origem,
    Violacao,
    niveis_do_agente,
    subagentes_de,
)
from olist.nucleo.configuracao.regras import (
    CHAVES_DE_LLM,
    SUBAGENTE_IA,
    TIPOS_SEM_LLM,
    rotulo_do_agente,
)

ID_GLOBAL: Final = "global"


@dataclass(frozen=True)
class CampoEfetivo:
    """Um valor resolvido e o nível de onde veio (Req 29.8). ``caminho`` é ``llm.temperatura``."""

    caminho: str
    valor: Any
    origem: Origem


@dataclass(frozen=True)
class ConfiguracaoEfetiva:
    """Configuração resolvida de ``global``, de um agente ou de um subagente.

    ``agente_id`` é o id usado em ``GET /v1/admin/agentes/{id}/config/efetiva``: ``global``,
    o id do agente ou o nome do subagente.
    """

    agente_id: str
    agente: str | None
    subagente: str | None
    tipo: str
    usa_llm: bool
    valores: Documento
    campos: tuple[CampoEfetivo, ...]

    def origem_de(self, caminho: str) -> Origem | None:
        for c in self.campos:
            if c.caminho == caminho:
                return c.origem
        return None


def _mapa(valor: Any) -> bool:
    return isinstance(valor, Mapping)


def _combinar(
    niveis: Sequence[Nivel], prefixo: str, destino: Documento, campos: list[CampoEfetivo]
) -> None:
    chaves: list[str] = []
    for _, doc in niveis:
        chaves += [k for k in doc if k not in chaves]
    for chave in chaves:
        presentes = [(o, d[chave]) for o, d in niveis if chave in d]
        origem, topo = presentes[-1]
        caminho = juntar(prefixo, chave)
        if _mapa(topo):
            # Blocos se combinam até o primeiro nível, de cima para baixo, que não é bloco.
            blocos: list[Nivel] = []
            for o, v in reversed(presentes):
                if not _mapa(v):
                    break
                blocos.insert(0, (o, v))
            filho: Documento = {}
            antes = len(campos)
            _combinar(blocos, caminho, filho, campos)
            if len(campos) == antes:  # bloco vazio em todos os níveis
                campos.append(CampoEfetivo(caminho, {}, origem))
            destino[chave] = filho
        else:
            destino[chave] = copy.deepcopy(topo)
            campos.append(CampoEfetivo(caminho, copy.deepcopy(topo), origem))


def _montar(
    agente_id: str,
    agente: str | None,
    subagente: str | None,
    tipo: str,
    niveis: Sequence[Nivel],
) -> ConfiguracaoEfetiva:
    usa_llm = tipo not in TIPOS_SEM_LLM
    filtrados: list[Nivel] = []
    for origem, doc in niveis:
        omitir = set(CHAVES_DE_ESTRUTURA)
        if origem == "global" and (agente is not None):
            omitir |= CHAVES_SO_GLOBAIS
        if not usa_llm:
            omitir |= set(CHAVES_DE_LLM)
        filtrados.append((origem, {k: v for k, v in doc.items() if k not in omitir}))
    valores: Documento = {}
    campos: list[CampoEfetivo] = []
    _combinar(filtrados, "", valores, campos)
    campos.sort(key=lambda c: c.caminho)
    return ConfiguracaoEfetiva(agente_id, agente, subagente, tipo, usa_llm, valores, tuple(campos))


def resolver_global(conjunto: ConjuntoConfiguracao) -> ConfiguracaoEfetiva:
    """A Configuracao_Global como configuração efetiva: toda origem é ``global``."""
    return _montar(ID_GLOBAL, None, None, "global", [("global", conjunto.global_)])


def resolver(
    conjunto: ConjuntoConfiguracao, agente: str, subagente: str | None = None
) -> ConfiguracaoEfetiva:
    """Configuração efetiva de um agente, ou de um subagente dele (Req 29.2, 29.3, 29.8).

    Levanta ``KeyError`` se o agente ou o subagente não existe na configuração.
    """
    niveis = niveis_do_agente(conjunto, agente, subagente)
    if subagente is None:
        return _montar(agente, agente, None, "agente", niveis)
    tipo = str(subagentes_de(conjunto.agentes[agente])[subagente].get("tipo", SUBAGENTE_IA))
    return _montar(subagente, agente, subagente, tipo, niveis)


def resolver_por_id(conjunto: ConjuntoConfiguracao, id_config: str) -> ConfiguracaoEfetiva:
    """Resolve pelo id da API: ``global``, o id de um agente ou o nome de um subagente declarado.

    Os nomes de subagente são únicos entre os agentes (enum de ``resultado_etapa.json``).
    Levanta ``KeyError`` se nenhum bate.
    """
    if id_config == ID_GLOBAL:
        return resolver_global(conjunto)
    if id_config in conjunto.agentes:
        return resolver(conjunto, id_config)
    for agente, doc in sorted(conjunto.agentes.items()):
        if id_config in subagentes_de(doc):
            return resolver(conjunto, agente, id_config)
    raise KeyError(id_config)


def resolver_todas(conjunto: ConjuntoConfiguracao) -> dict[str, ConfiguracaoEfetiva]:
    """Configuração efetiva de ``global``, de cada agente e de cada subagente declarado."""
    todas = {ID_GLOBAL: resolver_global(conjunto)}
    for agente, doc in sorted(conjunto.agentes.items()):
        todas[agente] = resolver(conjunto, agente)
        for nome in sorted(subagentes_de(doc)):
            todas[nome] = resolver(conjunto, agente, nome)
    return todas


def validar_efetivas(
    conjunto: ConjuntoConfiguracao, pasta_contratos: Path = PASTA_CONTRATOS
) -> list[Violacao]:
    """Confere cada agente e cada Subagente_IA resolvido contra ``#/$defs/efetiva`` (28.5, 29.8).

    O esquema da configuração efetiva exige os campos de 28.3 e 28.4 depois da herança.
    Subagente SQL ou REGRA fica de fora: ele não tem os campos de LLM por definição (29.4).
    """
    achados: list[Violacao] = []
    for agente, doc in sorted(conjunto.agentes.items()):
        rotulo = rotulo_do_agente(agente)
        alvos: list[tuple[str, ConfiguracaoEfetiva]] = [("", resolver(conjunto, agente))]
        for nome, sub in sorted(subagentes_de(doc).items()):
            if sub.get("tipo") == SUBAGENTE_IA:
                alvos.append((f"subagentes.{nome}.", resolver(conjunto, agente, nome)))
        for prefixo, efetiva in alvos:
            tipo = "agente" if efetiva.subagente is None else SUBAGENTE_IA
            documento = {"agente": agente, "tipo": tipo, **efetiva.valores}
            for v in validar_documento(documento, "agente_efetiva", rotulo, pasta_contratos):
                achados.append(Violacao(f"{prefixo}{v.campo}", v.motivo, v.mensagem, rotulo))
    return achados
