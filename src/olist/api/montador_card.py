"""Montador de Card do Esquema_Card 1.1 (tarefa 10.2; Req 46.4, 46.5, 46.6, 46.13, 1.8, 26.7, 26.10,
33.10, 36.7, 48.3).

O Montador junta o que os pipelines já calcularam e entrega o Card validado. Ele **não chama
LLM** e não calcula número de negócio: tudo o que vai ao Card vem de uma saída de Subagente_SQL ou
Subagente_Regra, do corpo que o agente montou ou da configuração da ``versao_config``.

- **Validação.** O Card inteiro é validado contra ``contratos/esquema_card/card.json``, que já
  aplica o JSON Schema do corpo do seu tipo e o ciclo de vida (estado e ``acoes_permitidas``).
  Card fora do esquema é descartado com ``CARD_INVALIDO`` (500, Req 46.6). O erro e o
  Log_Estruturado levam só os caminhos dos campos e um motivo curto, nunca o conteúdo do Card
  (que pode trazer ``cliente_pseudo`` ou texto do cliente).
- **``trilha``** (Property F1). É a lista dos resultados de etapa sem ``saida``. Só os seis campos
  do contrato passam. Etapa ``falhou`` (só SQL ou REGRA) não gera Card: a chamada levanta
  ``ERRO_INTERNO`` sem estimativa (R-21).
- **``decisoes``** (Req 48.3, Property 66). Cada ``RegraDecisao`` lê o valor da saída de uma etapa
  SQL ou REGRA, o limiar da configuração efetiva da ``versao_config`` do Card, e calcula o
  ``resultado`` por uma função pura. Saída de etapa IA nunca alimenta uma decisão. A regra de uma
  etapa ausente ou pulada não gera item (por exemplo, o Amigão ``invalido`` não roda S2 a S6).
- **``acoes_permitidas``** (Property F8). Derivadas do estado e do corpo, na mesma tabela do
  ``ciclo_de_vida.json``. O Serviço de Ações (tarefa 10.5) confere a ação pedida contra a lista
  do Card.
- **PII.** Além do esquema, todo texto do Card passa pelo padrão de PII evidente do
  ``comum.json``. Dado de cliente só entra como ``cliente_pseudo`` (``^cp1_[0-9a-f]{32}$``).

Nenhuma data é lida do relógio: ``data_referencia`` chega como argumento.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, Final, NoReturn

from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from olist.api.erros import MENSAGEM_ERRO_INTERNO, CodigoErro, ErroApi
from olist.observabilidade.log_estruturado import LogEstruturado

PASTA_ESQUEMA_CARD: Final = Path(__file__).resolve().parents[3] / "contratos" / "esquema_card"
ID_CARD: Final = "https://olist-amigao.example/contratos/esquema_card/card.json"
ID_COMUM: Final = "https://olist-amigao.example/contratos/esquema_card/comum.json"
VERSAO_ESQUEMA: Final = "1.1"
EVENTO_CARD_DESCARTADO: Final = "card_descartado"
EVENTO_CARD_NAO_EMITIDO: Final = "card_nao_emitido"
MENSAGEM_CARD_INVALIDO: Final = (
    "O Card gerado não atende ao Esquema_Card e foi descartado. "
    "Informe o código de correlação ao suporte."
)
LIMITE_DETALHES: Final = 20

AGENTE_POR_TIPO: Final[Mapping[str, str]] = {
    "amigao": "amigao",
    "review_caso": "reviews_alertas",
    "mercado_oportunidade": "mercado",
    "reativacao_mensagem": "reativacao",
}
FEEDBACK: Final = ("feedback_util", "feedback_nao_util")
_CAMPOS_DA_TRILHA: Final = ("etapa", "subagente", "tipo", "status", "duracao_ms", "motivo")
_TIPOS_SEM_LLM: Final = frozenset({"sql", "regra"})
_PADRAO_REGRA: Final = re.compile(r"^[a-z][a-z0-9_]*$")

_MOTIVO_POR_VALIDADOR: Final[Mapping[str, str]] = {
    "required": "obrigatorio",
    "additionalProperties": "campo_nao_permitido",
    "enum": "valor_invalido",
    "const": "valor_invalido",
    "type": "tipo_invalido",
    "pattern": "formato_invalido",
    "minimum": "fora_do_intervalo",
    "maximum": "fora_do_intervalo",
    "minLength": "tamanho_invalido",
    "minItems": "tamanho_invalido",
    "maxItems": "tamanho_invalido",
    "uniqueItems": "itens_repetidos",
    "contains": "item_obrigatorio_ausente",
    "not": "valor_nao_permitido",
}

Detalhe = dict[str, str]


# --------------------------------------------------------------------------- esquema


@lru_cache(maxsize=1)
def _registro() -> Registry[Any]:
    registro: Registry[Any] = Registry()
    for arquivo in sorted(PASTA_ESQUEMA_CARD.glob("*.json")):
        conteudo = json.loads(arquivo.read_text(encoding="utf-8"))
        registro = registro.with_resource(
            conteudo["$id"], Resource.from_contents(conteudo, default_specification=DRAFT202012)
        )
    return registro


@lru_cache(maxsize=1)
def _validador() -> Draft202012Validator:
    esquema = json.loads((PASTA_ESQUEMA_CARD / "card.json").read_text(encoding="utf-8"))
    return Draft202012Validator(esquema, registry=_registro())


@lru_cache(maxsize=1)
def _padrao_pii() -> re.Pattern[str]:
    """Padrão de PII evidente do ``comum.json``, a mesma fonte do esquema."""
    comum = json.loads((PASTA_ESQUEMA_CARD / "comum.json").read_text(encoding="utf-8"))
    return re.compile(comum["$defs"]["texto_sem_pii_evidente"]["not"]["pattern"])


def _caminho(partes: Sequence[Any]) -> str:
    return ".".join(str(p) for p in partes) or "(card)"


def _detalhes_do_esquema(card: Any) -> set[tuple[str, str]]:
    """Caminho e motivo de cada violação. Nunca usa ``e.message``, que repete o valor."""
    achados: set[tuple[str, str]] = set()
    for erro in _validador().iter_errors(card):
        base = list(erro.absolute_path)
        instancia = erro.instance
        if erro.validator == "required" and isinstance(instancia, Mapping):
            for nome in erro.validator_value:
                if nome not in instancia:
                    achados.add((_caminho([*base, nome]), "obrigatorio"))
        elif erro.validator == "additionalProperties" and isinstance(instancia, Mapping):
            propriedades = erro.schema.get("properties", {})
            for nome in instancia:
                if nome not in propriedades:
                    achados.add((_caminho([*base, nome]), "campo_nao_permitido"))
        elif erro.validator is None:  # esquema ``false``: o campo não pode existir
            achados.add((_caminho(base), "campo_nao_permitido"))
        else:
            motivo = _MOTIVO_POR_VALIDADOR.get(str(erro.validator), "invalido")
            achados.add((_caminho(base), motivo))
    return achados


def _detalhes_de_pii(valor: Any, caminho: list[Any], achados: set[tuple[str, str]]) -> None:
    if isinstance(valor, str):
        if _padrao_pii().search(valor):
            achados.add((_caminho(caminho), "pii_evidente"))
    elif isinstance(valor, Mapping):
        for chave, item in valor.items():
            _detalhes_de_pii(item, [*caminho, chave], achados)
    elif isinstance(valor, list):
        for indice, item in enumerate(valor):
            _detalhes_de_pii(item, [*caminho, indice], achados)


def violacoes_do_card(card: Any) -> list[Detalhe]:
    """Violações do Card contra o Esquema_Card 1.1, como ``{campo, motivo}`` (vazio se válido).

    Devolve caminhos de campo e motivos curtos. O valor do campo não aparece em lugar nenhum.
    """
    achados = _detalhes_do_esquema(card)
    _detalhes_de_pii(card, [], achados)
    ordenados = sorted(achados)[:LIMITE_DETALHES]
    return [{"campo": campo, "motivo": motivo} for campo, motivo in ordenados]


# --------------------------------------------------------------------------- ações do estado


def _bloqueado(corpo: Mapping[str, Any]) -> bool:
    contato = corpo.get("contato")
    return isinstance(contato, Mapping) and isinstance(contato.get("bloqueio"), str)


def _rascunho_ativo(corpo: Mapping[str, Any]) -> bool:
    rascunho = corpo.get("rascunho")
    return isinstance(rascunho, Mapping) and rascunho.get("status") in {"proposto", "editado"}


def _acoes_do_amigao(estado: str, corpo: Mapping[str, Any], dados_insuficientes: bool) -> list[str]:
    if estado != "analisado":
        return []
    com_preco = not dados_insuficientes and isinstance(corpo.get("preco_alvo"), str)
    return [
        *(["aplicar_preco_sugerido"] if com_preco else []),
        "ajustar_preco",
        "ignorar_recomendacao",
    ]


def _acoes_do_review(estado: str, corpo: Mapping[str, Any]) -> list[str]:
    if estado not in {"aberto", "em_tratamento"}:
        return []
    bloqueado = _bloqueado(corpo)
    if _rascunho_ativo(corpo):
        return (
            ["editar", "rejeitar", "escalar"]
            if bloqueado
            else ["aprovar", "editar", "rejeitar", "escalar", "registrar_pedido_opt_out"]
        )
    return ["gerar_rascunho", "escalar", *([] if bloqueado else ["registrar_pedido_opt_out"])]


_ACOES_DO_MERCADO: Final[Mapping[str, tuple[str, ...]]] = {
    "nova": ("seguir", "ignorar", "registrar_interesse"),
    "interesse": ("seguir", "ignorar"),
}
_ACOES_DA_REATIVACAO: Final[Mapping[str, tuple[str, ...]]] = {
    "sugerida": ("aprovar", "editar", "rejeitar", "registrar_pedido_opt_out"),
    "aprovada": ("confirmar_reativacao", "registrar_pedido_opt_out"),
}


def acoes_permitidas(
    tipo: str, estado: str | None, corpo: Mapping[str, Any], *, dados_insuficientes: bool
) -> list[str]:
    """Ações que o estado do Card admite, na tabela de ``ciclo_de_vida.json`` (R-18).

    Todo Card traz ``feedback_util`` e ``feedback_nao_util``. Estado desconhecido só traz o
    feedback, e o esquema reprova o Card pelo ``estado``. Nenhuma ação envia nada ao cliente.
    """
    especificas: list[str] = []
    if estado is not None:
        if tipo == "amigao":
            especificas = _acoes_do_amigao(estado, corpo, dados_insuficientes)
        elif tipo == "review_caso":
            especificas = _acoes_do_review(estado, corpo)
        elif tipo == "mercado_oportunidade":
            especificas = list(_ACOES_DO_MERCADO.get(estado, ()))
        elif tipo == "reativacao_mensagem":
            especificas = list(_ACOES_DA_REATIVACAO.get(estado, ()))
    return [*especificas, *FEEDBACK]


def estado_do_corpo(tipo: str, corpo: Mapping[str, Any]) -> str | None:
    """Estado do Card: ``corpo.estado`` no Amigão e ``corpo.status`` nos demais tipos."""
    valor = corpo.get("estado" if tipo == "amigao" else "status")
    return valor if isinstance(valor, str) else None


# --------------------------------------------------------------------------- decisões


def _numero(valor: Any) -> bool:
    return isinstance(valor, int | float) and not isinstance(valor, bool)


def _buscar(documento: Any, caminho: str) -> Any:
    atual = documento
    for parte in caminho.split("."):
        if not isinstance(atual, Mapping) or parte not in atual:
            return None
        atual = atual[parte]
    return atual


@dataclass(frozen=True)
class RegraDecisao:
    """Uma regra do campo ``decisoes``.

    ``valor`` vem de ``caminho_valor`` na ``saida`` da etapa ``subagente`` (SQL ou REGRA).
    ``limiar`` vem de ``caminho_limiar`` na configuração efetiva do agente. ``avaliar`` é a
    função pura da regra: recebe o valor e a configuração e devolve o ``resultado``.
    """

    regra: str
    subagente: str
    caminho_valor: str
    caminho_limiar: str
    avaliar: Callable[[float, Mapping[str, Any]], str]

    def __post_init__(self) -> None:
        if not _PADRAO_REGRA.fullmatch(self.regra):
            raise ValueError(f"nome de regra inválido: {self.regra!r}")


def _avaliar_frete(valor: float, parametros: Mapping[str, Any]) -> str:
    return "pesa" if valor > _buscar(parametros, "frete.sinal_pesa_pct") else "nao_pesa"


def _avaliar_risco(valor: float, parametros: Mapping[str, Any]) -> str:
    if valor > _buscar(parametros, "risco.prob_atraso_alta"):
        return "alta"
    return "media" if valor > _buscar(parametros, "risco.prob_atraso_media") else "baixa"


#: Regras do Amigão (Matriz_Decisao, Req 5.4 e 6.3). As dos outros agentes entram com os
#: pipelines deles (tarefas 12 a 19), que passam suas regras ao Montador.
REGRAS_AMIGAO: Final[tuple[RegraDecisao, ...]] = (
    RegraDecisao(
        regra="risco_rota",
        subagente="risco_logistico",
        caminho_valor="agregado.prob_atraso_ponderada",
        caminho_limiar="risco.prob_atraso_alta",
        avaliar=_avaliar_risco,
    ),
    RegraDecisao(
        regra="sinal_pesa",
        subagente="estimador_frete",
        caminho_valor="frete_sobre_preco_pct",
        caminho_limiar="frete.sinal_pesa_pct",
        avaliar=_avaliar_frete,
    ),
)
REGRAS_POR_TIPO: Final[Mapping[str, tuple[RegraDecisao, ...]]] = {"amigao": REGRAS_AMIGAO}


class _FalhaNoCard(Exception):
    """Falha de pipeline que impede o Card. Vira ``ERRO_INTERNO`` sem estimativa (R-21)."""

    def __init__(self, motivo: str, **detalhes: str) -> None:
        super().__init__(motivo)
        self.motivo = motivo
        self.detalhes = detalhes


def montar_decisoes(
    regras: Sequence[RegraDecisao],
    etapas: Sequence[Mapping[str, Any]],
    parametros: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Itens ``{regra, valor, limiar, resultado}`` a partir das saídas já calculadas (Req 48.3)."""
    por_subagente = {e.get("subagente"): e for e in etapas}
    itens: list[dict[str, Any]] = []
    for regra in regras:
        etapa = por_subagente.get(regra.subagente)
        if etapa is None or etapa.get("status") != "ok":
            continue
        if etapa.get("tipo") not in _TIPOS_SEM_LLM:
            raise _FalhaNoCard("decisao_de_etapa_ia", regra=regra.regra, subagente=regra.subagente)
        valor = _buscar(etapa.get("saida"), regra.caminho_valor)
        limiar = _buscar(parametros, regra.caminho_limiar)
        if not (_numero(valor) and _numero(limiar)):
            raise _FalhaNoCard("decisao_sem_valor", regra=regra.regra, subagente=regra.subagente)
        itens.append(
            {
                "regra": regra.regra,
                "valor": valor,
                "limiar": limiar,
                "resultado": regra.avaliar(valor, parametros),
            }
        )
    return itens


# --------------------------------------------------------------------------- trilha


def montar_trilha(etapas: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Resultados de etapa sem ``saida`` (Property F1). Etapa ``falhou`` impede o Card (R-21)."""
    for etapa in etapas:
        if etapa.get("status") == "falhou":
            raise _FalhaNoCard(
                "etapa_falhou",
                etapa=str(etapa.get("etapa")),
                subagente=str(etapa.get("subagente")),
            )
    return [
        {campo: etapa.get(campo) for campo in _CAMPOS_DA_TRILHA if campo in etapa}
        for etapa in etapas
    ]


def _ordem_da_trilha(trilha: Sequence[Mapping[str, Any]]) -> list[Detalhe]:
    """As etapas vêm em ordem estritamente crescente (S1, S2, ...), sem repetir."""
    numeros: list[int] = []
    for etapa in trilha:
        rotulo = etapa.get("etapa")
        if isinstance(rotulo, str) and re.fullmatch(r"S[1-7]", rotulo):
            numeros.append(int(rotulo[1:]))
    if numeros != sorted(set(numeros)):
        return [{"campo": "trilha", "motivo": "ordem_invalida"}]
    return []


# --------------------------------------------------------------------------- Montador


@dataclass(frozen=True)
class EntradaCard:
    """O que o pipeline entrega ao Montador. Tudo já calculado.

    ``etapas`` são os resultados de etapa de ``contratos/resultado_etapa.json`` (com ``saida``).
    ``parametros`` é a configuração efetiva do agente na ``versao_config`` do envelope.
    ``estado`` e ``agente`` não são entrada: saem do corpo e do tipo.
    """

    tipo: str
    card_id: str
    versao_card: int
    seller_id: str
    correlacao: str
    versao_config: int
    data_referencia: date
    confianca: str
    n: int
    dados_insuficientes: bool
    usa_llm: bool
    perfil_usado: str | None
    fallback: bool
    texto_padrao: bool
    modo_simulado: bool
    corpo: Mapping[str, Any]
    etapas: Sequence[Mapping[str, Any]]
    parametros: Mapping[str, Any] = field(default_factory=dict)
    sinais_contexto: Sequence[Mapping[str, Any]] = ()
    dado_sensivel: bool = False


def _correlacao_segura(valor: Any) -> str:
    return valor if isinstance(valor, str) and valor else "sem-correlacao"


class MontadorCard:
    """Monta e valida o Card. Sem LLM, sem relógio e sem acesso a dados."""

    def __init__(
        self,
        log: LogEstruturado,
        regras_por_tipo: Mapping[str, Sequence[RegraDecisao]] = REGRAS_POR_TIPO,
    ) -> None:
        self._log = log
        self._regras = dict(regras_por_tipo)

    def montar(self, entrada: EntradaCard) -> dict[str, Any]:
        """Card validado, ou ``ErroApi`` ``CARD_INVALIDO`` (Req 46.6) e ``ERRO_INTERNO`` (R-21)."""
        tipo = entrada.tipo
        try:
            trilha = montar_trilha(entrada.etapas)
            decisoes = montar_decisoes(
                self._regras.get(tipo, ()), entrada.etapas, entrada.parametros
            )
        except _FalhaNoCard as falha:
            self._registrar(entrada, EVENTO_CARD_NAO_EMITIDO, "ERRO_INTERNO", [], falha)
            raise ErroApi(CodigoErro.ERRO_INTERNO, MENSAGEM_ERRO_INTERNO) from None
        card: dict[str, Any] = {
            "card_id": entrada.card_id,
            "versao_card": entrada.versao_card,
            "tipo": tipo,
            "versao_esquema": VERSAO_ESQUEMA,
            "seller_id": entrada.seller_id,
            "correlacao": entrada.correlacao,
            "versao_config": entrada.versao_config,
            "data_referencia": entrada.data_referencia.isoformat(),
            "confianca": entrada.confianca,
            "n": entrada.n,
            "dados_insuficientes": entrada.dados_insuficientes,
            "usa_llm": entrada.usa_llm,
            "perfil_usado": entrada.perfil_usado,
            "fallback": entrada.fallback,
            "texto_padrao": entrada.texto_padrao,
            "modo_simulado": entrada.modo_simulado,
            "trilha": trilha,
            "sinais_contexto": [dict(s) for s in entrada.sinais_contexto],
            "decisoes": decisoes,
            "dado_sensivel": entrada.dado_sensivel,
            "corpo": entrada.corpo,
        }
        if tipo in AGENTE_POR_TIPO:
            card["agente"] = AGENTE_POR_TIPO[tipo]
        estado = estado_do_corpo(tipo, entrada.corpo)
        if estado is not None:
            card["estado"] = estado
        card["acoes_permitidas"] = acoes_permitidas(
            tipo, estado, entrada.corpo, dados_insuficientes=entrada.dados_insuficientes
        )
        # Cópia profunda em JSON puro: o Card não compartilha estado com o chamador, e valores
        # que não são JSON (data, Decimal, NaN) viram violação em vez de erro na resposta.
        try:
            copia: dict[str, Any] | None = json.loads(json.dumps(card, allow_nan=False))
        except (TypeError, ValueError):
            copia = None
        if copia is None:
            self._descartar(entrada, [{"campo": "(card)", "motivo": "nao_serializavel"}])
        card = copia
        detalhes = [*violacoes_do_card(card), *_ordem_da_trilha(card.get("trilha", []))]
        if detalhes:
            self._descartar(entrada, detalhes)
        return card

    def _descartar(self, entrada: EntradaCard, detalhes: list[Detalhe]) -> NoReturn:
        self._registrar(entrada, EVENTO_CARD_DESCARTADO, CodigoErro.CARD_INVALIDO.value, detalhes)
        raise ErroApi(CodigoErro.CARD_INVALIDO, MENSAGEM_CARD_INVALIDO, detalhes=detalhes)

    def _registrar(
        self,
        entrada: EntradaCard,
        evento: str,
        codigo: str,
        campos: list[Detalhe],
        falha: _FalhaNoCard | None = None,
    ) -> None:
        """Grava só caminhos e motivos. Nunca o corpo, o texto nem o ``cliente_pseudo``."""
        tipo = entrada.tipo if entrada.tipo in AGENTE_POR_TIPO else None
        detalhes: dict[str, Any] = {"tipo": tipo, "campos": campos}
        if falha is not None:
            detalhes["motivo"] = falha.motivo
            detalhes.update(falha.detalhes)
        self._log.registrar(
            correlacao=_correlacao_segura(entrada.correlacao),
            evento=evento,
            agente=AGENTE_POR_TIPO.get(entrada.tipo),
            versao_config=entrada.versao_config if isinstance(entrada.versao_config, int) else None,
            resultado={"codigo": codigo},
            detalhes=detalhes,
        )
