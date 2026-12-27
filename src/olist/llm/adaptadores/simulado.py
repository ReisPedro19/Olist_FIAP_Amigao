"""AdaptadorSimulado: Modo_Simulado determinístico e sem rede (Req 36.1, 36.2, 36.3, 36.6).

A saída é função pura de ``hash(entrada, configuração, Data_Referencia)``. Não abre socket,
não lê a data atual, não usa número aleatório e não precisa de credencial. O que muda a saída:
subagente, tarefa, ``entrada``, ``data_referencia``, perfil, temperatura, ``max_tokens`` e a
versão do prompt. O prompt montado fica de fora do hash porque carrega um identificador por
chamada (delimitador do bloco de dados) e quebraria a reprodutibilidade.

Com ``esquema_saida``, o adaptador gera um JSON que satisfaz o esquema (Req 36.3). Sem esquema,
devolve texto curto em pt-BR. Todo texto vem de um conjunto fixo de frases sem número, sem
emoji e sem PII, então não cita valor ausente da entrada. Os únicos números que entram na saída
são campos numéricos do contexto com o mesmo nome da propriedade do esquema. A saída passa pelos
mesmos validadores e guardrails dos provedores reais (Req 35.7).
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any, Final

from jsonschema import Draft202012Validator

from olist.llm.adaptador import (
    ErroProvedor,
    PerfilLLM,
    RequisicaoAdaptador,
    RespostaNormalizada,
    Tarefa,
)
from olist.llm.esquema import registro_de, resolvedor_raiz

#: Frases fixas por tarefa: pt-BR, tratamento por "você", até 20 palavras, sem dígitos.
FRASES: Final[Mapping[str, tuple[str, ...]]] = {
    "resumir": (
        "Este resumo usa só os números já calculados pela plataforma.",
        "Os dados disponíveis apontam para um cenário estável.",
        "Vale acompanhar o comportamento do mercado nos próximos dias.",
        "Você pode revisar os detalhes antes de decidir.",
    ),
    "classificar": (
        "O texto trata de uma questão comum em pedidos.",
        "O tom da mensagem parece direto e sem exageros.",
        "A classificação segue o conteúdo informado.",
        "Você pode corrigir o resultado se achar necessário.",
    ),
    "redigir": (
        "Agradecemos o seu contato e queremos ajudar.",
        "Vamos analisar o caso com atenção.",
        "Você pode conferir os detalhes quando preferir.",
        "Estamos à disposição para esclarecer qualquer dúvida.",
    ),
    "explicar": (
        "Este valor vem do cálculo feito com os dados do seu catálogo.",
        "A confiança depende de quantos registros comparáveis existem.",
        "Você decide se aplica a sugestão ou mantém o preço atual.",
        "Compare a faixa indicada com o seu custo antes de agir.",
    ),
}
#: Variantes neutras do Explicador_Mercado (``explicar``): o Mercado não sugere preço nem cálculo
#: de preço. Texto fixo, sem número, sem promessa e sem mudança de preço ou estoque.
_MERCADO_SUBAGENTE: Final = "explicador_mercado"
FRASES_MERCADO: Final[tuple[str, ...]] = (
    "Use estes números como ponto de partida para decidir.",
    "A decisão é sua.",
    "Você pode avaliar a oportunidade com calma.",
    "Compare a faixa indicada com o seu custo antes de agir.",
)
#: Chat_Agente do Mercado e do Reviews (tarefa 18.16) e da Reativação (20.7), tarefa ``explicar``:
#: variantes neutras que não falam de preço sugerido nem recomendam ação ou contato. Texto fixo,
#: sem número e sem promessa.
FRASES_CHAT: Final[Mapping[str, tuple[str, ...]]] = {
    "chat_mercado": (
        "Estes números vêm do ranking já calculado para você.",
        "Use a faixa de preço como referência do mercado.",
        "Os dados vêm das vendas comparáveis do período.",
        "A decisão sobre cada oportunidade é sua.",
    ),
    "chat_reviews": (
        "Estes dados vêm dos casos já calculados na sua caixa de entrada.",
        "Os casos mais graves aparecem primeiro na caixa.",
        "A severidade e o tempo em aberto ajudam a priorizar o atendimento.",
        "A decisão sobre cada caso é sua.",
    ),
    "chat_reativacao": (
        "Estes números vêm da fila de reativação já calculada para você.",
        "A fila mostra primeiro as janelas de contato que abrem antes.",
        "A plataforma não envia mensagens aos clientes.",
        "A decisão sobre cada mensagem é sua.",
    ),
}
#: Redator_Review (Reviews S6): o ``resumo`` e o ``complemento`` variam com sentimento e tom do
#: contexto. Texto fixo, sem número, sem promessa e sem agradecimento (o template já agradece).
_REDATOR_SUBAGENTE: Final = "redator_review"
_RESUMO_REDATOR: Final[Mapping[str, str]] = {
    "positivo": "Cliente elogia a compra e a experiência com o pedido.",
    "atraso": "Cliente relata atraso na entrega do pedido.",
    "outro": "Cliente relata um problema com o pedido.",
}
_COMPLEMENTO_REDATOR_POSITIVO: Final = (
    "Ficamos à disposição se você precisar de algo.",
    "Conte conosco sempre que precisar.",
)
_COMPLEMENTO_REDATOR_NEGATIVO: Final[Mapping[str, str]] = {
    "empatico": "Entendemos o seu incômodo e seguimos acompanhando o caso.",
    "formal": "Seguimos acompanhando o caso e permanecemos à disposição para esclarecimentos.",
    "neutro": "Seguimos acompanhando o caso.",
}
#: Redator_Mensagem da Reativação (S5, tarefa 20.1): o ``complemento`` fecha a mensagem no tom do
#: contexto. Texto fixo e neutro: sem número, sem promessa de recompra, sem oferta, sem prazo, sem
#: "!" e sem caixa alta. Não cabendo no ``maxLength`` do esquema, o complemento fica vazio.
_REDATOR_MENSAGEM_SUBAGENTE: Final = "redator_mensagem"
_COMPLEMENTO_MENSAGEM: Final[Mapping[str, tuple[str, ...]]] = {
    "neutro": (
        "Se tiver alguma dúvida, estamos à disposição.",
        "Conte com a gente se precisar de ajuda.",
    ),
    "formal": (
        "Permanecemos à disposição para qualquer esclarecimento.",
        "Agradecemos a sua atenção.",
    ),
    "informal": (
        "Qualquer dúvida, é só chamar a gente.",
        "Obrigado pela atenção e conte com a gente.",
    ),
}
_CANDIDATOS_PADRAO: Final = ("simulado", "item_simulado", "<falta_simulado>")
_MAX_FRASES_SEM_ESQUEMA: Final = 2


class ErroGeracaoSimulada(ErroProvedor):
    """O esquema pedido não pode ser satisfeito pelo gerador. É bug de esquema ou de gerador."""

    def __init__(self) -> None:
        super().__init__("erro")


class _Sorteio:
    """Escolhas reproduzíveis: cada chave (caminho no esquema) dá um valor estável."""

    def __init__(self, semente: bytes) -> None:
        self._semente = semente

    def inteiro(self, chave: str, n: int) -> int:
        if n <= 1:
            return 0
        resumo = hashlib.sha256(self._semente + b"|" + chave.encode("utf-8")).digest()
        return int.from_bytes(resumo[:8], "big") % n

    def fracao(self, chave: str) -> float:
        return self.inteiro(chave, 10_000) / 9_999


def _canonico(valor: object) -> str:
    return json.dumps(valor, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def semente_da_requisicao(perfil: PerfilLLM, req: RequisicaoAdaptador) -> bytes:
    """Hash de entrada, configuração e Data_Referencia (Req 36.2)."""
    configuracao = {
        "perfil": perfil.id,
        "temperatura": req.temperatura,
        "max_tokens": req.max_tokens,
        "prompt_id": req.prompt_id,
        "prompt_versao": req.prompt_versao,
    }
    partes = (
        req.subagente_id,
        req.tarefa,
        req.entrada,
        _canonico(configuracao),
        req.data_referencia.isoformat(),
    )
    return hashlib.sha256("\x1f".join(partes).encode("utf-8")).digest()


def _tokens(texto: str) -> int:
    """Estimativa fixa de 1 token a cada 4 caracteres, só para o Orcamento_LLM nos testes."""
    return math.ceil(len(texto) / 4)


def _frase(
    tarefa: str, sorteio: _Sorteio, chave: str, deslocamento: int = 0, subagente: str = ""
) -> str:
    if tarefa == "explicar" and subagente in FRASES_CHAT:
        pool = FRASES_CHAT[subagente]
    elif subagente == _MERCADO_SUBAGENTE and tarefa == "explicar":
        pool = FRASES_MERCADO
    else:
        pool = FRASES[tarefa]
    return pool[(sorteio.inteiro(chave, len(pool)) + deslocamento) % len(pool)]


def _cortar(texto: str, maximo: int | None) -> str:
    if maximo is None or len(texto) <= maximo:
        return texto
    corte = texto[:maximo]
    if " " in corte:
        corte = corte[: corte.rindex(" ")]
    return corte.rstrip(" ,;:") or texto[:maximo]


# ----------------------------------------------------------------------------------------------
# Geração a partir do esquema
# ----------------------------------------------------------------------------------------------

_Parte = tuple[Mapping[str, Any], Any]  # (subesquema, resolvedor posicionado nele)


def _partes(no: Mapping[str, Any], resolvedor: Any, fundo: int = 0) -> list[_Parte]:
    """Achata ``$ref`` e ``allOf`` numa lista de subesquemas. ``oneOf``/``anyOf`` usam o 1º ramo."""
    if fundo > 32:
        raise ErroGeracaoSimulada
    partes: list[_Parte] = []
    atual, res = no, resolvedor
    while "$ref" in atual:
        resolvido = res.lookup(atual["$ref"])
        partes.append(({k: v for k, v in atual.items() if k != "$ref"}, res))
        atual, res = resolvido.contents, resolvido.resolver
    partes.append((atual, res))
    for parte, pres in list(partes):
        for sub in parte.get("allOf", ()):
            partes += _partes(sub, pres, fundo + 1)
        for chave in ("oneOf", "anyOf"):
            alternativas = parte.get(chave)
            if alternativas:
                partes += _partes(alternativas[0], pres, fundo + 1)
    return partes


def _primeiro(partes: Sequence[_Parte], chave: str) -> Any:
    for parte, _ in partes:
        if chave in parte:
            return parte[chave]
    return None


def _tipo(partes: Sequence[_Parte]) -> str | None:
    tipo = _primeiro(partes, "type")
    if isinstance(tipo, list):
        tipo = next((t for t in tipo if t != "null"), "null")
    if tipo is None and any("properties" in p for p, _ in partes):
        return "object"
    return tipo if isinstance(tipo, str) else None


def _numerico(valor: object) -> bool:
    return isinstance(valor, int | float | Decimal) and not isinstance(valor, bool)


class _Gerador:
    def __init__(self, req: RequisicaoAdaptador, sorteio: _Sorteio) -> None:
        self._req = req
        self._sorteio = sorteio

    def gerar(self, partes: Sequence[_Parte], caminho: str, nome: str | None) -> Any:
        constante = [p["const"] for p, _ in partes if "const" in p]
        if constante:
            return constante[0]
        opcoes = _primeiro(partes, "enum")
        if opcoes:
            return opcoes[self._sorteio.inteiro(caminho, len(opcoes))]
        tipo = _tipo(partes)
        if tipo == "object":
            return self._objeto(partes, caminho)
        if tipo == "array":
            return self._lista(partes, caminho)
        if tipo == "string":
            return self._texto(partes, caminho, nome)
        if tipo in ("integer", "number"):
            return self._numero(partes, caminho, nome, inteiro=tipo == "integer")
        if tipo == "boolean":
            return False
        if tipo == "null":
            return None
        raise ErroGeracaoSimulada

    def _objeto(self, partes: Sequence[_Parte], caminho: str) -> dict[str, Any]:
        por_nome: dict[str, list[_Parte]] = {}
        for parte, res in partes:
            for nome, sub in (parte.get("properties") or {}).items():
                por_nome.setdefault(nome, []).extend(_partes(sub, res))
        return {
            nome: self.gerar(subpartes, f"{caminho}/{nome}", nome)
            for nome, subpartes in por_nome.items()
        }

    def _lista(self, partes: Sequence[_Parte], caminho: str) -> list[Any]:
        itens: list[_Parte] = []
        for parte, res in partes:
            if isinstance(parte.get("items"), Mapping):
                itens.extend(_partes(parte["items"], res))
        minimo = int(_primeiro(partes, "minItems") or 0)
        maximo = _primeiro(partes, "maxItems")
        com_padrao = any("pattern" in p for p, _ in itens)
        quantidade = minimo or (0 if com_padrao or not itens else 2)
        if maximo is not None:
            quantidade = min(quantidade, int(maximo))
        return [
            self.gerar(itens, f"{caminho}/{i}", None)
            if not _primeiro(partes, "uniqueItems")
            else self._item_unico(itens, f"{caminho}/{i}", i)
            for i in range(quantidade)
        ]

    def _item_unico(self, itens: Sequence[_Parte], caminho: str, indice: int) -> Any:
        valor = self.gerar(itens, caminho, None)
        return f"{valor}_{indice}" if isinstance(valor, str) and indice else valor

    def _texto(self, partes: Sequence[_Parte], caminho: str, nome: str | None) -> str:
        formato = _primeiro(partes, "format")
        if formato == "date":
            return self._req.data_referencia.isoformat()
        if formato == "date-time":
            return f"{self._req.data_referencia.isoformat()}T00:00:00Z"
        padrao = _primeiro(partes, "pattern")
        minimo = int(_primeiro(partes, "minLength") or 0)
        maximo = _primeiro(partes, "maxLength")
        mensagem = self._complemento_da_mensagem(nome, caminho, maximo)
        if mensagem is not None:
            return mensagem
        redator = self._texto_do_redator(nome, caminho)
        if redator is not None:
            return _cortar(redator, None if maximo is None else int(maximo))
        candidatos: list[str] = []
        ecoado = self._do_contexto(nome)
        if ecoado is not None:
            candidatos.append(ecoado)
        if padrao is None:
            candidatos.append(
                _frase(self._req.tarefa, self._sorteio, caminho, 0, self._req.subagente_id)
            )
        else:
            candidatos.extend(_CANDIDATOS_PADRAO)
        for candidato in candidatos:
            texto = _cortar(candidato, None if maximo is None else int(maximo))
            if len(texto) < minimo:
                proxima = _frase(
                    self._req.tarefa, self._sorteio, caminho, 1, self._req.subagente_id
                )
                texto = (texto + " " + proxima).strip()
            if (padrao is None or re.search(padrao, texto)) and len(texto) >= minimo:
                return texto
        raise ErroGeracaoSimulada

    def _complemento_da_mensagem(self, nome: str | None, caminho: str, maximo: Any) -> str | None:
        """Complemento do Redator_Mensagem pelo tom, ou vazio sem espaço. Outros: ``None``."""
        if self._req.subagente_id != _REDATOR_MENSAGEM_SUBAGENTE or nome != "complemento":
            return None
        pool = _COMPLEMENTO_MENSAGEM.get(
            str(self._req.contexto.get("tom")), _COMPLEMENTO_MENSAGEM["neutro"]
        )
        frase = pool[self._sorteio.inteiro(caminho, len(pool))]
        return frase if maximo is None or len(frase) <= int(maximo) else ""

    def _texto_do_redator(self, nome: str | None, caminho: str) -> str | None:
        """Resumo e complemento do Redator_Review por sentimento e tom. Outros: ``None``."""
        if self._req.subagente_id != _REDATOR_SUBAGENTE or nome not in ("resumo", "complemento"):
            return None
        contexto = self._req.contexto
        positivo = contexto.get("sentimento") == "positivo"
        if nome == "resumo":
            if positivo:
                return _RESUMO_REDATOR["positivo"]
            return _RESUMO_REDATOR["atraso" if contexto.get("motivo") == "atraso" else "outro"]
        if contexto.get("max_frases_complemento") == 0:
            return ""
        if positivo:
            pool = _COMPLEMENTO_REDATOR_POSITIVO
            return pool[self._sorteio.inteiro(caminho, len(pool))]
        return _COMPLEMENTO_REDATOR_NEGATIVO.get(
            str(contexto.get("tom")), _COMPLEMENTO_REDATOR_NEGATIVO["neutro"]
        )

    def _do_contexto(self, nome: str | None) -> str | None:
        """Texto vindo do contexto: número com o mesmo nome (já presente na entrada) ou ``*_id``."""
        if nome is None:
            return None
        valor = self._req.contexto.get(nome)
        if _numerico(valor):
            return str(valor)
        if nome.endswith("_id") and isinstance(valor, str) and valor:
            return valor
        return None

    def _numero(
        self, partes: Sequence[_Parte], caminho: str, nome: str | None, *, inteiro: bool
    ) -> int | float:
        minimo = _primeiro(partes, "minimum")
        if minimo is None and _primeiro(partes, "exclusiveMinimum") is not None:
            minimo = _primeiro(partes, "exclusiveMinimum") + (1 if inteiro else 0.01)
        maximo = _primeiro(partes, "maximum")
        if maximo is None and _primeiro(partes, "exclusiveMaximum") is not None:
            maximo = _primeiro(partes, "exclusiveMaximum") - (1 if inteiro else 0.01)
        baixo = 0 if minimo is None else minimo
        alto = baixo + 100 if maximo is None else maximo
        do_contexto = self._req.contexto.get(nome) if nome else None
        if _numerico(do_contexto) and baixo <= do_contexto <= alto:  # type: ignore[operator]
            return int(do_contexto) if inteiro else float(do_contexto)  # type: ignore[arg-type]
        valor = baixo + (alto - baixo) * self._sorteio.fracao(caminho)
        return round(valor) if inteiro else round(valor, 2)


def _gerar_json(req: RequisicaoAdaptador, sorteio: _Sorteio) -> str:
    esquema = req.esquema_saida
    assert esquema is not None
    resolvedor = resolvedor_raiz(esquema, req.recursos_esquema)
    objeto = _Gerador(req, sorteio).gerar(_partes(esquema, resolvedor), "", None)
    registro, _ = registro_de(esquema, req.recursos_esquema)
    if not Draft202012Validator(dict(esquema), registry=registro).is_valid(objeto):
        raise ErroGeracaoSimulada
    return json.dumps(objeto, ensure_ascii=False, sort_keys=True)


def _gerar_texto(tarefa: Tarefa, sorteio: _Sorteio) -> str:
    return " ".join(_frase(tarefa, sorteio, "texto", i) for i in range(_MAX_FRASES_SEM_ESQUEMA))


class AdaptadorSimulado:
    """Adaptador do provedor ``simulado``. Implementa ``AdaptadorLLM`` sem tocar a rede."""

    def chamar(self, perfil: PerfilLLM, req: RequisicaoAdaptador) -> RespostaNormalizada:
        sorteio = _Sorteio(semente_da_requisicao(perfil, req))
        if req.esquema_saida is not None:
            texto = _gerar_json(req, sorteio)
        else:
            texto = _gerar_texto(req.tarefa, sorteio)
        tokens_saida = _tokens(texto)
        motivo = "stop"
        if tokens_saida > req.max_tokens:
            texto = texto[: max(req.max_tokens, 0) * 4]
            tokens_saida = _tokens(texto)
            motivo = "length"
        return RespostaNormalizada(
            texto=texto,
            motivo_termino=motivo,  # type: ignore[arg-type]
            tokens_entrada=_tokens(req.entrada),
            tokens_saida=tokens_saida,
            perfil=perfil.id,
            latencia_ms=5 + sorteio.inteiro("latencia", 20),
        )


__all__ = ["FRASES", "AdaptadorSimulado", "ErroGeracaoSimulada", "semente_da_requisicao"]
