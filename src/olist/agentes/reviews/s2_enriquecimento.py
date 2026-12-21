"""Reviews + Alertas S2 (Mascarador_PII), enriquecimento: Subagente_Regra, sem LLM (Req 11).

Contrato de saída: ``contratos/subagentes/reviews_alertas_s2_mascarador_pii.json``. Requisitos:
11.3, 11.4, 11.5 e 11.7 (11.1, 11.6, 11.9 e 11.11 vêm do ``Mascarador_PII`` de 11.1, que este módulo
chama). Este módulo monta o contexto que o S3 e o S6 recebem e que pode seguir ao Gateway_LLM.

**Identificação.** O cliente aparece só por ``cliente_pseudo`` (R-09, F6). O pseudônimo vem de
``v_reviews_pedido``, a única visão que o liga ao ``order_id`` (ADR-007, D5). Nenhum campo PII de
cliente sai: ``customer_id``, ``customer_unique_id``, ``customer_zip_code_prefix`` e
``customer_city`` saem sempre como ``"<mascarado>"`` (Req 11.9).

**Texto do cliente.** Título e mensagem passam por ``mascarar_texto`` antes de entrar em ``texto``,
e este módulo não devolve nenhum texto que não tenha passado por ele. Um campo nulo ou vazio fica
vazio, sem preenchimento (Req 11.11). Título e mensagem mascarados são unidos por uma quebra de
linha. O texto só segue ao Gateway_LLM nos fluxos ``dado_sensivel`` (S3 e S6, Req 11.12).

**PII incompleta (Req 11.6).** Se o chamador passa ``registro_pii`` (os quatro campos de cliente do
evento) e algum falta, está nulo ou vazio, o texto não vazio sai inteiro como ``"<mascarado>"``.
Sem ``registro_pii`` (o caso da Vitrine, em que os agentes não veem esses campos) o texto é
mascarado pelas regras normais. Premissa: a Vitrine não tem os campos, então a ausência de
``registro_pii`` não é "PII incompleta".

**Contexto do pedido (Req 11.3).** ``pedido`` leva ``order_id``, status, datas (ISO), UF de destino,
``n_itens``, ``categorias`` (Categoria_Canonica, sem repetição, em ordem) e ``ufs_origem``. Os
quatro campos PII vão como ``"<mascarado>"``. Pedido que a visão não conhece levanta
``PedidoNaoEncontrado`` (o pipeline trata como falha de etapa REGRA, sem estimativa, R-21).

**Histórico agregado (Req 11.3, 11.7).** Só dois inteiros, sem lista nominal. ``n_pedidos`` conta os
outros pedidos do mesmo ``cliente_pseudo`` comprados antes deste, até o fim do dia da
Data_Referencia. ``n_reclamacoes`` conta os pedidos anteriores com avaliação de nota 1 ou 2 criada
até a Data_Referencia (um pedido conta uma vez). Premissa, a confirmar com o product-owner: a spec
não define "reclamação" no histórico, e a nota 1 ou 2 é o mesmo corte da abertura de caso (15.1).
Sem pedido anterior, os dois valem zero (Req 11.7).

**Canal preferido (Req 11.4).** O Dataset_Olist não tem canal. O canal vem de ``sinteticos_canal``,
que nenhuma visão do Reviews expõe, então chega por injeção (``FonteCanal``): quem monta a
aplicação passa um adaptador sobre a tabela ou uma visão dedicada (pedido ao ``engenheiro-dados``).
O canal só vale se for um de ``CANAIS_CLIENTE``. Sem canal válido, usa ``canal_padrao`` (argumento
obrigatório, sem valor literal aqui). ``canal_origem`` diz de onde veio (``sintetico`` ou
``padrao``) e fica fora do contrato (``additionalProperties`` falso), como o ``motivo`` do S3 do
Amigão. Nos dois casos o dado é sintético, não do cliente real.

**Reclamação anterior (Req 11.5).** ``tem_reclamacao_anterior`` é ``reclamacao_em_aberto`` de
``v_politica_contato`` para o ``cliente_pseudo`` (R-08). Sem linha na visão, é falso. Atenção do
chamador: um caso já gravado para o mesmo cliente conta como reclamação em aberto na visão. O
pipeline deve rodar o S2 antes de gravar o ``caso_review`` do evento atual.

Sem relógio e sem data atual: a Data_Referencia é argumento. O módulo não registra log e nenhuma
exceção carrega texto de cliente.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Final, Literal, Protocol

from olist.agentes.comum.mascarador_pii import (
    CAMPOS_PII_CLIENTE,
    LIMITE_PADRAO_CARACTERES,
    MASCARA,
    mascarar_registro_cliente,
    mascarar_texto,
)
from olist.dados.repositorio import FonteLeitura

#: Req 11.4: canais possíveis de cliente (mesma lista de ``sinteticos_canal``).
CANAIS_CLIENTE: Final[tuple[str, ...]] = ("email", "chat", "marketplace")
#: Req 11.5 e 11.3: nota que conta como reclamação no histórico (premissa, ver o docstring).
NOTA_MAXIMA_RECLAMACAO: Final = 2
VISAO_PEDIDO: Final = "v_reviews_pedido"
VISAO_ITEM: Final = "v_reviews_item"
VISAO_AVALIACAO: Final = "v_reviews_avaliacao"
VISAO_POLITICA: Final = "v_politica_contato"
CanalOrigem = Literal["sintetico", "padrao"]


class ErroEnriquecimento(RuntimeError):
    """Entrada ou resultado de visão inconsistente. A mensagem nunca traz texto de cliente."""


class PedidoNaoEncontrado(ErroEnriquecimento):
    """``v_reviews_pedido`` não tem o ``order_id`` do caso."""


class FonteCanal(Protocol):
    """Canal preferido por ``cliente_pseudo``, vindo de ``sinteticos_canal`` (Req 11.4)."""

    def canal_preferido(self, cliente_pseudo: str) -> str | None: ...


@dataclass(frozen=True)
class CasoReview:
    """Entrada do S2: o pedido do caso e o texto bruto do cliente (que só este módulo lê).

    ``titulo`` e ``mensagem`` são ``review_comment_title`` e ``review_comment_message`` (ou o texto
    de ``mensagem_recebida``). Nulos ou vazios saem vazios.
    """

    order_id: str
    titulo: str | None = None
    mensagem: str | None = None


@dataclass(frozen=True)
class Historico:
    """Só agregados, sem lista nominal (Req 11.3). Zeros quando não há histórico (Req 11.7)."""

    n_pedidos: int
    n_reclamacoes: int


@dataclass(frozen=True)
class ResultadoEnriquecimento:
    """Saída do S2, no formato de ``reviews_alertas_s2_mascarador_pii.json``."""

    cliente_pseudo: str
    texto: str
    pedido: Mapping[str, Any]
    historico: Historico
    canal_preferido: str
    tem_reclamacao_anterior: bool
    canal_origem: CanalOrigem

    def como_dict(self) -> dict[str, Any]:
        return {
            "cliente_pseudo": self.cliente_pseudo,
            "texto": self.texto,
            "pedido": dict(self.pedido),
            "historico": {
                "n_pedidos": self.historico.n_pedidos,
                "n_reclamacoes": self.historico.n_reclamacoes,
            },
            "canal_preferido": self.canal_preferido,
            "tem_reclamacao_anterior": self.tem_reclamacao_anterior,
        }


def _como_data(valor: object) -> date | None:
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    if isinstance(valor, str) and valor.strip():
        try:
            return date.fromisoformat(valor.strip()[:10])
        except ValueError:
            return None
    return None


def _iso(valor: object) -> str | None:
    if isinstance(valor, datetime | date):
        return valor.isoformat()
    return None if valor is None else str(valor)


def _momento(valor: object) -> datetime | None:
    if isinstance(valor, datetime):
        return valor
    if isinstance(valor, date):
        return datetime(valor.year, valor.month, valor.day)
    return None


def _contexto_pedido(fonte: FonteLeitura, linha: Mapping[str, Any]) -> dict[str, Any]:
    itens = fonte.ler(
        VISAO_ITEM, ("order_id", "categoria_canonica", "uf_origem"), {"order_id": linha["order_id"]}
    )
    categorias = sorted({str(i["categoria_canonica"]) for i in itens if i["categoria_canonica"]})
    ufs = sorted({str(i["uf_origem"]) for i in itens if i["uf_origem"]})
    pedido: dict[str, Any] = {
        "order_id": linha["order_id"],
        "order_status": linha.get("order_status"),
        "order_purchase_timestamp": _iso(linha.get("order_purchase_timestamp")),
        "order_delivered_customer_date": _iso(linha.get("order_delivered_customer_date")),
        "order_estimated_delivery_date": _iso(linha.get("order_estimated_delivery_date")),
        "uf_destino": linha.get("uf_destino"),
        "n_itens": len(itens),
        "categorias": categorias,
        "ufs_origem": ufs,
    }
    pedido.update(dict.fromkeys(CAMPOS_PII_CLIENTE, MASCARA))
    return pedido


def _historico(
    fonte: FonteLeitura, cliente_pseudo: str, atual: Mapping[str, Any], data_referencia: date
) -> Historico:
    compra_atual = _momento(atual.get("order_purchase_timestamp"))
    if compra_atual is None:
        return Historico(0, 0)
    anteriores: list[str] = []
    for outro in fonte.ler(VISAO_PEDIDO, None, {"cliente_pseudo": cliente_pseudo}):
        compra = _momento(outro.get("order_purchase_timestamp"))
        data = _como_data(compra)
        if (
            outro["order_id"] != atual["order_id"]
            and compra is not None
            and data is not None
            and compra < compra_atual
            and data <= data_referencia
        ):
            anteriores.append(str(outro["order_id"]))
    reclamados = 0
    for order_id in anteriores:
        avaliacoes = fonte.ler(
            VISAO_AVALIACAO,
            ("order_id", "review_score", "review_creation_date"),
            {"order_id": order_id},
        )
        for a in avaliacoes:
            criada = _como_data(a.get("review_creation_date"))
            nota = a.get("review_score")
            if (
                isinstance(nota, int)
                and nota <= NOTA_MAXIMA_RECLAMACAO
                and criada is not None
                and criada <= data_referencia
            ):
                reclamados += 1
                break
    return Historico(n_pedidos=len(anteriores), n_reclamacoes=reclamados)


def _tem_reclamacao_anterior(fonte: FonteLeitura, cliente_pseudo: str) -> bool:
    linhas = fonte.ler(
        VISAO_POLITICA,
        ("cliente_pseudo", "reclamacao_em_aberto"),
        {"cliente_pseudo": cliente_pseudo},
    )
    return any(bool(linha.get("reclamacao_em_aberto")) for linha in linhas)


def _canal(canais: FonteCanal, cliente_pseudo: str, canal_padrao: str) -> tuple[str, CanalOrigem]:
    canal = canais.canal_preferido(cliente_pseudo)
    if isinstance(canal, str) and canal in CANAIS_CLIENTE:
        return canal, "sintetico"
    return canal_padrao, "padrao"


def _texto(
    caso: CasoReview,
    cliente_pseudo: str,
    registro_pii: Mapping[str, Any] | None,
    max_caracteres: int,
) -> str:
    if registro_pii is None:
        partes = [
            mascarar_texto(
                bruto,
                preservar=[caso.order_id],
                pseudonimos=[cliente_pseudo],
                max_caracteres=max_caracteres,
            )
            for bruto in (caso.titulo, caso.mensagem)
        ]
    else:
        registro: dict[str, Any] = {c: registro_pii.get(c) for c in CAMPOS_PII_CLIENTE}
        registro["review_comment_title"] = caso.titulo
        registro["review_comment_message"] = caso.mensagem
        saida = mascarar_registro_cliente(
            registro,
            cliente_pseudo=cliente_pseudo,
            preservar=[caso.order_id],
            max_caracteres=max_caracteres,
        )
        partes = [saida["review_comment_title"], saida["review_comment_message"]]
    return "\n".join(p for p in partes if p)


def enriquecer(
    caso: CasoReview,
    fonte: FonteLeitura,
    canais: FonteCanal,
    *,
    data_referencia: date,
    canal_padrao: str,
    registro_pii: Mapping[str, Any] | None = None,
    max_caracteres: int = LIMITE_PADRAO_CARACTERES,
) -> ResultadoEnriquecimento:
    """Monta o contexto mascarado do caso (Req 11.3, 11.4, 11.5, 11.7).

    ``fonte`` é o repositório do agente ``reviews_alertas`` (só as visões dele). ``canais`` dá o
    canal sintético. ``canal_padrao`` (da configuração) cobre o cliente sem canal válido.
    """
    if canal_padrao not in CANAIS_CLIENTE:
        raise ErroEnriquecimento("canal_padrao fora de CANAIS_CLIENTE")
    pedidos = fonte.ler(VISAO_PEDIDO, None, {"order_id": caso.order_id})
    if not pedidos:
        raise PedidoNaoEncontrado("pedido do caso não existe em v_reviews_pedido")
    linha = pedidos[0]
    cliente_pseudo = linha.get("cliente_pseudo")
    if not isinstance(cliente_pseudo, str) or not cliente_pseudo:
        raise ErroEnriquecimento("v_reviews_pedido sem cliente_pseudo")
    canal, origem = _canal(canais, cliente_pseudo, canal_padrao)
    return ResultadoEnriquecimento(
        cliente_pseudo=cliente_pseudo,
        texto=_texto(caso, cliente_pseudo, registro_pii, max_caracteres),
        pedido=_contexto_pedido(fonte, linha),
        historico=_historico(fonte, cliente_pseudo, linha, data_referencia),
        canal_preferido=canal,
        tem_reclamacao_anterior=_tem_reclamacao_anterior(fonte, cliente_pseudo),
        canal_origem=origem,
    )
