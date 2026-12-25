"""Mercado: ações ``seguir``, ``ignorar`` e ``registrar_interesse``, o cadastro guiado (18.7) e a
reversão de ``ignorar`` (18.15). Requisitos: 46.15, 17.6, 17.10, 20.11 e 20.13 (Property 55).
Este módulo é REGRA: não chama LLM, não abre
DuckDB e não lê o relógio do sistema. O instante chega por argumento e a Data_Referencia vem do
Card.
O Serviço de Ações (``nucleo.acoes``) recebe ``POST /v1/acoes`` e garante ator humano,
idempotência por ``id_acao``, ``versao_card`` (``CONFLITO_VERSAO``), dono do Card,
``acoes_permitidas`` por estado e a transição de ``estados_card`` (``nova`` e ``interesse`` vão a
``seguida`` ou ``ignorada``, e ``nova`` vai a ``interesse``). Ele grava a entrada
``acao_registrada`` do Log_Estruturado, com o ator e sem PII. Os efeitos daqui rodam depois dessas
validações e antes de o Card ser gravado.
**O que cada efeito grava.**
- ``registrar_interesse`` e ``ignorar`` gravam uma linha em ``interesse_mercado`` (categoria, UF e
  Data_Referencia da oportunidade, tudo lido do Card; ``oportunidade_id`` não vem do payload,
  contrato 2.5). O ``id`` da linha é ``<card_id>|<acao>``: repetir a ação não duplica a linha.
- ``seguir`` grava também o ``rascunho_cadastro`` e o devolve ao Serviço, que o põe na resposta
  (``AcaoResposta.rascunho_cadastro``). O Amigão reaproveita o rascunho no cadastro guiado (20.11).
**Reversão de ``ignorar`` (18.15, gate 6.6, A-02; Req 46.15, 17.6).** O Serviço restaura o Card ao
estado anterior (``nova`` ou ``interesse``) e chama ``criar_efeito_reversao_ignorar``, que apaga
a linha ``<card_id>|ignorar`` de ``interesse_mercado`` (do seller dono). Só ``ignorar`` reverte:
``seguir`` e ``registrar_interesse`` não são "desfazer" do gate 6.6. A remoção roda depois de todas
as validações da reversão e antes do log e da gravação do Card, então quem lê a tabela nunca vê um
interesse que o seller desfez. Apagar basta: o histórico fica no Log_Estruturado
(``acao_registrada`` e ``reversao_registrada``). Ignorar de novo grava a linha outra vez. A linha de
``registrar_interesse`` do mesmo Card, se houver, não é tocada.
**Cadastro guiado (20.11, 20.13; Property 55).** O rascunho reaproveita só o que a oportunidade já
traz: ``categoria`` e ``uf_destino_oportunidade`` (``uf``) do Card, a faixa de referência
(``preco_p25``, ``preco_p75`` e a Data_Referencia de ``origem``), e ``uf_vendedor``, que é o
``seller_state`` do seller em ``v_mercado_seller``. Preço, peso e medidas ficam nulos: só o seller,
no formulário do Amigão, os preenche. O Mercado nunca altera preço nem cadastro (Req 17.8) e nada
é enviado ao cliente.
**Privacidade.** Só ids, categoria, UF e datas. Nada de ``cliente_pseudo``, texto do cliente ou
texto livre do seller. Mensagens de erro não trazem valor de dado.
**Camadas (ADR-003).** ``agentes`` não importa ``nucleo``: o contexto do efeito é um ``Protocol``
(o ``ContextoEfeito`` do Serviço o satisfaz) e a raiz de composição liga os efeitos à porta
``EfeitoAcao``. As portas de gravação são satisfeitas por ``dados.estado.ArmazemInteresseMercado`` e
``dados.estado.ArmazemRascunhoCadastro``.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Final, Protocol

from olist.dados.repositorio import FonteLeitura

TIPO_CARD: Final = "mercado_oportunidade"
ACAO_SEGUIR: Final = "seguir"
ACAO_IGNORAR: Final = "ignorar"
ACAO_REGISTRAR_INTERESSE: Final = "registrar_interesse"
ACOES_DO_MERCADO: Final = (ACAO_SEGUIR, ACAO_IGNORAR, ACAO_REGISTRAR_INTERESSE)
#: Ações que o "desfazer" reverte (18.15): as chaves de ``criar_efeitos_reversao``, na mesma ordem.
ACOES_REVERSIVEIS_DO_MERCADO: Final[tuple[str, ...]] = (ACAO_IGNORAR,)
ORIGEM_DO_RASCUNHO: Final = TIPO_CARD
PREFIXO_RASCUNHO: Final = "rc-"
VISAO_SELLER: Final = "v_mercado_seller"
COLUNAS_SELLER: Final = ("seller_id", "seller_state")
UFS: Final = frozenset(
    [
        "AC",
        "AL",
        "AP",
        "AM",
        "BA",
        "CE",
        "DF",
        "ES",
        "GO",
        "MA",
        "MT",
        "MS",
        "MG",
        "PA",
        "PB",
        "PR",
        "PE",
        "PI",
        "RJ",
        "RN",
        "RS",
        "RO",
        "RR",
        "SC",
        "SP",
        "SE",
        "TO",
    ]
)


class ErroAcaoMercado(Exception):
    """Defeito de quem chamou: o Serviço de Ações já valida estado, dono e payload antes do efeito,
    então Card incoerente ou seller sem UF na visão é erro de programa ou de dado, não do seller.
    Sobe como ``ERRO_INTERNO`` e o Card não muda. A mensagem nunca traz valor de dado."""


class ContextoDoEfeito(Protocol):
    """O que o efeito enxerga. O ``ContextoEfeito`` do Serviço de Ações satisfaz este formato."""

    @property
    def card(self) -> Mapping[str, Any]: ...

    @property
    def acao(self) -> str: ...

    @property
    def seller_id(self) -> str: ...


@dataclass(frozen=True)
class EfeitoDoMercado:
    """``detalhes_log``: campos de ``acao_registrada``, só ids, categoria, UF e data.
    ``rascunho_cadastro`` só vem em ``seguir``."""

    detalhes_log: Mapping[str, Any]
    rascunho_cadastro: Mapping[str, Any] | None = None


EfeitoMercado = Callable[[ContextoDoEfeito], EfeitoDoMercado]


class GravadorInteresse(Protocol):
    """Grava uma linha em ``interesse_mercado``. Repetir o ``id_`` não duplica a linha."""

    def registrar(
        self,
        *,
        id_: str,
        seller_id: str,
        categoria: str,
        uf: str,
        acao: str,
        data_referencia: date,
        ts: datetime,
    ) -> None: ...


class RemovedorInteresse(Protocol):
    """Apaga uma linha de ``interesse_mercado`` (reversão de ``ignorar``, 18.15). Só apaga a linha
    do seller informado, e id inexistente não é erro (repetir não muda nada)."""

    def remover(self, *, id_: str, seller_id: str) -> None: ...


class GravadorRascunho(Protocol):
    """Grava uma linha em ``rascunho_cadastro``. ``campos`` é o JSON do rascunho."""

    def gravar(
        self,
        *,
        id_: str,
        seller_id: str,
        oportunidade_id: str,
        campos: str,
        criado_em: datetime,
    ) -> None: ...


class ContextoDaReversao(Protocol):
    """O que o efeito da reversão enxerga. O ``ContextoReversao`` do Serviço satisfaz este
    formato."""

    @property
    def card(self) -> Mapping[str, Any]: ...
    @property
    def acao_desfeita(self) -> str: ...
    @property
    def seller_id(self) -> str: ...


@dataclass(frozen=True)
class ReversaoDoMercado:
    """``detalhes_log``: campos de ``reversao_registrada``, só ids, categoria e UF."""

    detalhes_log: Mapping[str, Any]


EfeitoReversaoMercado = Callable[[ContextoDaReversao], ReversaoDoMercado]


@dataclass(frozen=True)
class Oportunidade:
    """O que as ações usam do ``corpo`` do Card ``mercado_oportunidade``."""

    card_id: str
    oportunidade_id: str
    categoria: str
    nome_exibicao: str | None
    uf: str
    data_referencia: date
    preco_p25: float
    preco_p75: float


def _texto(valor: object) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise ErroAcaoMercado("o Card do Mercado não traz um campo de texto obrigatório")
    return valor


def _numero(valor: object) -> float:
    if isinstance(valor, bool) or not isinstance(valor, int | float):
        raise ErroAcaoMercado("o Card do Mercado não traz uma métrica numérica obrigatória")
    return float(valor)


def oportunidade_do_card(card: Mapping[str, Any]) -> Oportunidade:
    """Lê a oportunidade do Card. Card de outro tipo ou sem os campos do contrato é defeito."""
    corpo = card.get("corpo")
    if card.get("tipo") != TIPO_CARD or not isinstance(corpo, Mapping):
        raise ErroAcaoMercado("a ação do Mercado pede um Card mercado_oportunidade")
    metricas, origem = corpo.get("metricas"), corpo.get("origem")
    if not isinstance(metricas, Mapping) or not isinstance(origem, Mapping):
        raise ErroAcaoMercado("o Card do Mercado não traz métricas e origem")
    uf = _texto(corpo.get("uf"))
    if uf not in UFS:
        raise ErroAcaoMercado("o Card do Mercado traz UF fora das 27 UFs")
    try:
        data = date.fromisoformat(_texto(origem.get("data_referencia")))
    except ValueError:
        raise ErroAcaoMercado("o Card do Mercado traz Data_Referencia inválida") from None
    nome = corpo.get("nome_exibicao")
    return Oportunidade(
        card_id=_texto(card.get("card_id")),
        oportunidade_id=_texto(corpo.get("oportunidade_id")),
        categoria=_texto(corpo.get("categoria")),
        nome_exibicao=nome if isinstance(nome, str) and nome.strip() else None,
        uf=uf,
        data_referencia=data,
        preco_p25=_numero(metricas.get("preco_p25")),
        preco_p75=_numero(metricas.get("preco_p75")),
    )


def uf_do_vendedor(fonte: FonteLeitura, seller_id: str) -> str:
    """``seller_state`` do seller em ``v_mercado_seller``. Sem linha ou UF inválida é defeito de
    dado e falha fechada: o rascunho não sai com UF inventada."""
    linhas = fonte.ler(VISAO_SELLER, COLUNAS_SELLER, {"seller_id": seller_id})
    uf = linhas[0].get("seller_state") if linhas else None
    if not isinstance(uf, str) or uf.strip().upper() not in UFS:
        raise ErroAcaoMercado("o seller não tem UF válida em v_mercado_seller")
    return uf.strip().upper()


def montar_rascunho_cadastro(oportunidade: Oportunidade, *, uf_vendedor: str) -> dict[str, Any]:
    """``RascunhoCadastro`` do OpenAPI (Req 20.11, 20.13). Pura: só reaproveita campos da
    oportunidade. ``preco`` e as medidas ficam nulos, e ``id`` é ``rc-<card_id>``."""
    rascunho: dict[str, Any] = {
        "id": PREFIXO_RASCUNHO + oportunidade.card_id,
        "origem": {"tipo": ORIGEM_DO_RASCUNHO, "oportunidade_id": oportunidade.oportunidade_id},
        "categoria": oportunidade.categoria,
        "uf_vendedor": uf_vendedor,
        "uf_destino_oportunidade": oportunidade.uf,
        "referencia_faixa": {
            "p25": oportunidade.preco_p25,
            "p75": oportunidade.preco_p75,
            "data_referencia": oportunidade.data_referencia.isoformat(),
        },
        "preco": None,
        "peso_g": None,
        "altura_cm": None,
        "largura_cm": None,
        "comprimento_cm": None,
    }
    if oportunidade.nome_exibicao is not None:
        rascunho["nome_exibicao"] = oportunidade.nome_exibicao
    return rascunho


def _detalhes(oportunidade: Oportunidade) -> dict[str, Any]:
    return {
        "oportunidade_id": oportunidade.oportunidade_id,
        "categoria": oportunidade.categoria,
        "uf": oportunidade.uf,
    }


def _registrar_na_tabela(
    gravador: GravadorInteresse,
    contexto: ContextoDoEfeito,
    oportunidade: Oportunidade,
    instante: Callable[[], datetime],
) -> None:
    gravador.registrar(
        id_=f"{oportunidade.card_id}|{contexto.acao}",
        seller_id=contexto.seller_id,
        categoria=oportunidade.categoria,
        uf=oportunidade.uf,
        acao=contexto.acao,
        data_referencia=oportunidade.data_referencia,
        ts=instante(),
    )


def criar_efeito_interesse(
    *, gravador: GravadorInteresse, instante: Callable[[], datetime]
) -> EfeitoMercado:
    """Efeito de ``ignorar`` e ``registrar_interesse`` (Req 17.6, 17.10): grava uma linha em
    ``interesse_mercado``. ``ignorar`` oculta a oportunidade até a próxima Data_Referencia e
    ``registrar_interesse`` a deixa na lista "para análise posterior"; quem lê a tabela decide isso,
    e a ação nunca some sem a linha e sem a entrada do Log_Estruturado."""

    def registrar_na_tabela_de_interesse(contexto: ContextoDoEfeito) -> EfeitoDoMercado:
        oportunidade = oportunidade_do_card(contexto.card)
        _registrar_na_tabela(gravador, contexto, oportunidade, instante)
        return EfeitoDoMercado(detalhes_log=_detalhes(oportunidade))

    return registrar_na_tabela_de_interesse


def criar_efeito_reversao_ignorar(*, removedor: RemovedorInteresse) -> EfeitoReversaoMercado:
    """Efeito de desfazer ``ignorar`` (Req 46.15, 17.6): remove a linha de ``interesse_mercado``
    que o ``ignorar`` gravou. Outra ação desfeita é defeito de quem chamou e sobe como
    ``ERRO_INTERNO``."""

    def remover_o_interesse_ignorado(contexto: ContextoDaReversao) -> ReversaoDoMercado:
        if contexto.acao_desfeita != ACAO_IGNORAR:
            raise ErroAcaoMercado("só ignorar é desfeito no Mercado")
        oportunidade = oportunidade_do_card(contexto.card)
        removedor.remover(
            id_=f"{oportunidade.card_id}|{ACAO_IGNORAR}", seller_id=contexto.seller_id
        )
        return ReversaoDoMercado(detalhes_log=_detalhes(oportunidade))

    return remover_o_interesse_ignorado


def criar_efeitos_reversao(*, removedor: RemovedorInteresse) -> dict[str, EfeitoReversaoMercado]:
    """Efeitos de reversão do Mercado por tipo de ação desfeita, com as chaves de
    ``ACOES_REVERSIVEIS_DO_MERCADO`` (só ``ignorar``)."""
    return {ACAO_IGNORAR: criar_efeito_reversao_ignorar(removedor=removedor)}


def criar_efeito_seguir(
    *,
    gravador: GravadorInteresse,
    gravador_rascunho: GravadorRascunho,
    fonte: FonteLeitura,
    instante: Callable[[], datetime],
) -> EfeitoMercado:
    """Efeito de ``seguir`` (Req 17.6, 17.10, 20.11, 20.13): grava o interesse e o
    ``rascunho_cadastro`` e devolve o rascunho. Lê a UF do vendedor antes de gravar qualquer coisa,
    para uma falha de dado não deixar linha pela metade."""

    def seguir_e_montar_o_rascunho(contexto: ContextoDoEfeito) -> EfeitoDoMercado:
        oportunidade = oportunidade_do_card(contexto.card)
        rascunho = montar_rascunho_cadastro(
            oportunidade, uf_vendedor=uf_do_vendedor(fonte, contexto.seller_id)
        )
        _registrar_na_tabela(gravador, contexto, oportunidade, instante)
        gravador_rascunho.gravar(
            id_=rascunho["id"],
            seller_id=contexto.seller_id,
            oportunidade_id=oportunidade.oportunidade_id,
            campos=json.dumps(rascunho, sort_keys=True, ensure_ascii=False),
            criado_em=instante(),
        )
        return EfeitoDoMercado(
            detalhes_log={**_detalhes(oportunidade), "rascunho_cadastro_id": rascunho["id"]},
            rascunho_cadastro=rascunho,
        )

    return seguir_e_montar_o_rascunho


def criar_efeitos(
    *,
    gravador: GravadorInteresse,
    gravador_rascunho: GravadorRascunho,
    fonte: FonteLeitura,
    instante: Callable[[], datetime],
) -> dict[str, EfeitoMercado]:
    """Efeitos do Mercado por tipo de ação, para a raiz de composição ligar ao Serviço de Ações."""
    interesse = criar_efeito_interesse(gravador=gravador, instante=instante)
    return {
        ACAO_SEGUIR: criar_efeito_seguir(
            gravador=gravador,
            gravador_rascunho=gravador_rascunho,
            fonte=fonte,
            instante=instante,
        ),
        ACAO_IGNORAR: interesse,
        ACAO_REGISTRAR_INTERESSE: interesse,
    }


__all__ = [
    "ACAO_IGNORAR",
    "ACAO_REGISTRAR_INTERESSE",
    "ACAO_SEGUIR",
    "ACOES_DO_MERCADO",
    "ACOES_REVERSIVEIS_DO_MERCADO",
    "ContextoDaReversao",
    "ContextoDoEfeito",
    "EfeitoDoMercado",
    "EfeitoMercado",
    "EfeitoReversaoMercado",
    "ErroAcaoMercado",
    "GravadorInteresse",
    "GravadorRascunho",
    "Oportunidade",
    "RemovedorInteresse",
    "ReversaoDoMercado",
    "criar_efeito_interesse",
    "criar_efeito_reversao_ignorar",
    "criar_efeito_seguir",
    "criar_efeitos",
    "criar_efeitos_reversao",
    "montar_rascunho_cadastro",
    "oportunidade_do_card",
    "uf_do_vendedor",
]
