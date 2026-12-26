"""Reativação S4 Oferta, Subagente_SQL/REGRA (tarefa 19.5; Req 19.1, 19.2, 19.3, 19.5, 19.15, 48.3;
decisões D-A1 e D-A2).

Contrato de saída: ``contratos/subagentes/reativacao_s4_oferta.json``. Decisões e premissas:
``docs/decisoes/reativacao-s4-oferta.md``.

**Onde está o cálculo.** A consulta registrada ``reativacao_oferta_coocorrencia`` (agente
``reativacao``) devolve, por par (categoria de origem, categoria de destino), a coocorrência ``n`` e
a soma e a contagem que formam o gasto médio da categoria de destino. Ela lê só
``v_reativacao_pedido`` e ``v_reativacao_item``, até o fim do dia da Data_Referencia. A Alçada
(piso, teto e cupons disponíveis) vem só de ``v_reativacao_cupom``, a visão sobre
``sinteticos_cupom`` (19.15, D5). O módulo não abre DuckDB e não usa LLM.

**Coocorrência (S4-P1).** ``n`` = Clientes Únicos distintos que compraram a categoria principal e,
em um pedido posterior ao primeiro pedido com ela, compraram a categoria de destino.

**Decisão, na ordem (Property 27):**

1. cross-sell (19.1, D-A1): entre os destinos com ``n >= oferta.coocorrencia_minima`` (30), vence
   o de maior ``n``; em empate, o de maior gasto médio, arredondado a centavos (meio para cima);
   persistindo o empate, a categoria em ordem alfabética (só para a saída ser determinística);
2. sem cross-sell elegível, a Alçada do seller:
   - ``indisponivel`` com ``acima_do_teto`` quando o piso excede o teto (19.3);
   - ``indisponivel`` com ``cupom_zerado`` quando não há cupons disponíveis (19.5);
   - senão, ``cupom`` com ``valor_pct`` igual ao piso (19.2, D-A2).

O S4 não devolve ``ja_enviado_no_mes``: o motivo é do S3 (decisão #193-P1), e ``EntradaOferta``
só aceita o cliente que o S3 liberou (``prepara_mensagem``).

**Decisões do Card (Req 48.3).** ``ResultadoOferta.decisoes()`` lista cada regra avaliada com o
valor medido, o limiar e o resultado, no formato de ``contratos/esquema_card/decisoes.json``.

**Sem data atual, sem PII.** A Data_Referencia é argumento obrigatório e o módulo não lê o
relógio. ``coocorrencia_minima`` vem da configuração efetiva (Req 48.2), sem valor literal aqui. O
cliente aparece só como ``cliente_pseudo``. O módulo não registra log, e nenhuma exceção carrega
pseudônimo.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Final, Literal

from olist.agentes.comum.pseudonimo import PADRAO
from olist.agentes.reativacao.s1_elegibilidade import ResultadoElegibilidade
from olist.agentes.reativacao.s3_agendador import ResultadoAgendador
from olist.dados.repositorio import FonteConsulta

CONSULTA: Final = "reativacao_oferta_coocorrencia"
VISAO_CUPOM: Final = "v_reativacao_cupom"
#: Req 19.15, 27.14: a Alçada só vale vinda dos Dados_Sinteticos.
ORIGEM_SINTETICA: Final = "sintetico"
#: Única regra de valor do cupom aceita pelo esquema da configuração (D-A2).
REGRA_VALOR_CUPOM: Final = "piso_da_alcada"
#: Decisão #193-P10: piso, teto e ``valor_pct`` vão de 0 a 100.
PCT_MAXIMO: Final = Decimal(100)
#: O gasto médio é comparado e publicado em centavos.
CENTAVOS: Final = Decimal("0.01")

TipoOferta = Literal["cross_sell", "cupom", "indisponivel"]
Motivo = Literal["acima_do_teto", "cupom_zerado"]
#: Critério que decidiu o cross-sell (D-A1). Fora do contrato: vai às ``decisoes`` e ao log.
Criterio = Literal["maior_n", "gasto_medio", "alfabetica"]

TIPOS: Final[tuple[TipoOferta, ...]] = ("cross_sell", "cupom", "indisponivel")
#: Ordem da Alçada quando não há cross-sell: a ordem dos critérios 19.3 e 19.5 (S4-P5).
PRECEDENCIA_ALCADA: Final[tuple[Motivo, ...]] = ("acima_do_teto", "cupom_zerado")

REGRA_COOCORRENCIA: Final = "coocorrencia_cross_sell"
REGRA_DESEMPATE: Final = "desempate_cross_sell"
REGRA_ALCADA: Final = "cupom_alcada"
REGRA_DISPONIVEIS: Final = "cupons_disponiveis"


class ErroOferta(RuntimeError):
    """Configuração, entrada ou resultado do SQL fora do esperado. Sem dado de cliente na
    mensagem."""


def _data(valor: Any, nome: str) -> date:
    if not isinstance(valor, date) or isinstance(valor, datetime):
        raise ValueError(f"{nome} é obrigatória e deve ser uma data, sem hora")
    return valor


def _inteiro(valor: Any, nome: str, minimo: int) -> int:
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < minimo:
        raise ErroOferta(f"{nome} deve ser inteiro maior ou igual a {minimo}.")
    return valor


def _texto(valor: Any, nome: str) -> str:
    if not isinstance(valor, str) or not valor:
        raise ErroOferta(f"{nome} deve ser texto não vazio.")
    return valor


def _pct(valor: Any, nome: str) -> Decimal:
    if not isinstance(valor, Decimal) or not Decimal(0) <= valor <= PCT_MAXIMO:
        raise ErroOferta(f"{nome} da Alçada deve ser DECIMAL de 0 a 100.")
    return valor


# --- Parâmetros --------------------------------------------------------------------------------


@dataclass(frozen=True)
class ParametrosOferta:
    """Parametro_Calibravel do S4: ``oferta.coocorrencia_minima`` (30, Req 19.1, 48.2)."""

    coocorrencia_minima: int

    def __post_init__(self) -> None:
        _inteiro(self.coocorrencia_minima, "coocorrencia_minima", 1)

    @classmethod
    def de_valores(cls, valores: Mapping[str, Any]) -> ParametrosOferta:
        """Valores efetivos da Reativação (``ConfiguracaoEfetiva.valores``). Recusa regra de
        cupom diferente de ``piso_da_alcada``, a única que o S4 implementa (D-A2)."""
        try:
            oferta = valores["oferta"]
            minimo = oferta["coocorrencia_minima"]
            regra = oferta.get("cupom", REGRA_VALOR_CUPOM)
        except (KeyError, TypeError, AttributeError) as erro:
            raise ErroOferta("A configuração efetiva não tem oferta.coocorrencia_minima.") from erro
        if regra != REGRA_VALOR_CUPOM:
            raise ErroOferta("oferta.cupom só aceita piso_da_alcada.")
        return cls(minimo)


# --- Dados de entrada (SQL e Dados_Sinteticos) -------------------------------------------------


@dataclass(frozen=True)
class CandidatoCrossSell:
    """Uma linha de ``reativacao_oferta_coocorrencia`` para a categoria principal do cliente."""

    categoria: str
    n: int
    gasto_total: Decimal | None
    n_pedidos: int

    def __post_init__(self) -> None:
        _texto(self.categoria, "categoria_destino")
        _inteiro(self.n, "n", 1)
        _inteiro(self.n_pedidos, "n_pedidos", 1)
        if self.gasto_total is not None and not isinstance(self.gasto_total, Decimal):
            raise ErroOferta("O gasto da categoria deve vir em DECIMAL.")

    @property
    def gasto_medio(self) -> Decimal | None:
        """Gasto por pedido na categoria, em centavos (meio para cima). Nulo sem preço."""
        if self.gasto_total is None:
            return None
        return (self.gasto_total / Decimal(self.n_pedidos)).quantize(CENTAVOS, ROUND_HALF_UP)


@dataclass(frozen=True)
class Coocorrencia:
    """Uma linha de ``reativacao_oferta_coocorrencia``: o par e o candidato."""

    categoria_origem: str
    candidato: CandidatoCrossSell

    @classmethod
    def de_linha(cls, linha: Mapping[str, Any]) -> Coocorrencia:
        try:
            return cls(
                categoria_origem=_texto(linha["categoria_origem"], "categoria_origem"),
                candidato=CandidatoCrossSell(
                    categoria=linha["categoria_destino"],
                    n=linha["n"],
                    gasto_total=linha["gasto_total"],
                    n_pedidos=linha["n_pedidos"],
                ),
            )
        except KeyError as erro:
            raise ErroOferta("A consulta de coocorrência devolveu linha inválida.") from erro


@dataclass(frozen=True)
class Alcada:
    """Alçada de um seller em ``v_reativacao_cupom`` (19.15). Só aceita ``origem = 'sintetico'``.
    ``piso`` e ``teto`` estão na unidade de ``valor_pct`` (0 a 100, #193-P10)."""

    seller_id: str
    piso: Decimal
    teto: Decimal
    disponiveis: int

    def __post_init__(self) -> None:
        _texto(self.seller_id, "seller_id")
        _pct(self.piso, "piso")
        _pct(self.teto, "teto")
        _inteiro(self.disponiveis, "disponiveis", 0)

    @classmethod
    def de_linha(cls, linha: Mapping[str, Any]) -> Alcada:
        try:
            if linha["origem"] != ORIGEM_SINTETICA:
                raise ErroOferta("A Alçada não veio dos Dados_Sinteticos.")
            return cls(
                seller_id=linha["seller_id"],
                piso=linha["piso"],
                teto=linha["teto"],
                disponiveis=linha["disponiveis"],
            )
        except KeyError as erro:
            raise ErroOferta("A visão de cupom devolveu linha inválida.") from erro


@dataclass(frozen=True)
class EntradaOferta:
    """O que o S4 precisa de um cliente: a categoria principal do S1 e o seller dono do Card."""

    cliente_pseudo: str
    categoria_principal: str
    seller_id: str

    def __post_init__(self) -> None:
        if not isinstance(self.cliente_pseudo, str) or not PADRAO.fullmatch(self.cliente_pseudo):
            raise ErroOferta("O S4 recebeu um cliente sem pseudônimo.")
        _texto(self.categoria_principal, "categoria_principal")
        _texto(self.seller_id, "seller_id")

    @classmethod
    def de_etapas(
        cls, s1: ResultadoElegibilidade, s3: ResultadoAgendador, *, seller_id: str
    ) -> EntradaOferta:
        """Junta o S1 e o S3 do mesmo cliente. Só aceita quem o S1 tornou elegível e o S3
        liberou (janela aberta, sem bloqueio nem limite mensal): os motivos do S3 nunca chegam
        à saída do S4."""
        if s1.cliente_pseudo != s3.cliente_pseudo:
            raise ErroOferta("S1 e S3 de clientes diferentes no S4.")
        if not s1.elegivel or not s3.prepara_mensagem:
            raise ErroOferta("O S4 recebeu um cliente que o S1 ou o S3 não liberou.")
        if s1.categoria_principal is None:
            raise ErroOferta("O S4 recebeu um cliente sem categoria principal.")
        return cls(s1.cliente_pseudo, s1.categoria_principal, seller_id)


# --- REGRA pura --------------------------------------------------------------------------------


def _chave_cross_sell(c: CandidatoCrossSell) -> tuple[int, bool, Decimal, str]:
    """Maior ``n``, depois maior gasto médio (sem preço por último), depois ordem alfabética."""
    gasto = c.gasto_medio
    return (-c.n, gasto is None, -(gasto or Decimal(0)), c.categoria)


def escolher_cross_sell(
    candidatos: Iterable[CandidatoCrossSell], coocorrencia_minima: int
) -> tuple[CandidatoCrossSell, Criterio] | None:
    """D-A1: o cross-sell escolhido e o critério que decidiu, ou ``None`` sem elegível."""
    _inteiro(coocorrencia_minima, "coocorrencia_minima", 1)
    elegiveis = sorted((c for c in candidatos if c.n >= coocorrencia_minima), key=_chave_cross_sell)
    if not elegiveis:
        return None
    vencedor = elegiveis[0]
    mesmo_n = [c for c in elegiveis if c.n == vencedor.n]
    if len(mesmo_n) == 1:
        return vencedor, "maior_n"
    mesmo_gasto = [c for c in mesmo_n if c.gasto_medio == vencedor.gasto_medio]
    return vencedor, "gasto_medio" if len(mesmo_gasto) == 1 else "alfabetica"


def avaliar_alcada(alcada: Alcada) -> Motivo | None:
    """D-A2 na ``PRECEDENCIA_ALCADA``: ``acima_do_teto`` quando o piso excede o teto,
    ``cupom_zerado`` sem cupons disponíveis, ``None`` quando o cupom no piso cabe."""
    if alcada.piso > alcada.teto:
        return "acima_do_teto"
    if alcada.disponiveis == 0:
        return "cupom_zerado"
    return None


def _numero(valor: Decimal) -> float | int:
    return int(valor) if valor == valor.to_integral_value() else float(valor)


@dataclass(frozen=True)
class CupomProposto:
    """Cupom da saída: valor igual ao piso, com a Alçada (D-A2)."""

    valor_pct: Decimal
    piso: Decimal
    teto: Decimal

    def como_dict(self) -> dict[str, Any]:
        return {
            "valor_pct": _numero(self.valor_pct),
            "piso": _numero(self.piso),
            "teto": _numero(self.teto),
        }


@dataclass(frozen=True)
class ResultadoOferta:
    """Saída do S4. ``como_dict`` segue o contrato. ``decisoes`` vai ao Card (48.3); ``criterio``
    e os números da Alçada vão só às decisões e ao Log_Estruturado."""

    cliente_pseudo: str
    seller_id: str
    data_referencia: date
    tipo: TipoOferta
    categoria_sugerida: str | None
    coocorrencia_n: int
    cupom: CupomProposto | None
    motivo: Motivo | None
    criterio: Criterio | None
    maior_n: int
    coocorrencia_minima: int
    gasto_medio: Decimal | None
    alcada: Alcada | None

    def como_dict(self) -> dict[str, Any]:
        return {
            "tipo": self.tipo,
            "categoria_sugerida": self.categoria_sugerida,
            "coocorrencia_n": self.coocorrencia_n,
            "cupom": None if self.cupom is None else self.cupom.como_dict(),
            "motivo": self.motivo,
        }

    def decisoes(self) -> list[dict[str, Any]]:
        """Itens ``{regra, valor, limiar, resultado}`` das regras avaliadas, na ordem em que
        foram avaliadas (Req 48.3), sem LLM."""
        itens: list[dict[str, Any]] = [
            {
                "regra": REGRA_COOCORRENCIA,
                "valor": self.maior_n,
                "limiar": self.coocorrencia_minima,
                "resultado": "cross_sell" if self.tipo == "cross_sell" else "sem_cross_sell",
            }
        ]
        if self.tipo == "cross_sell":
            valor: float | int | str | None
            if self.criterio == "maior_n":
                valor = self.coocorrencia_n
            elif self.criterio == "gasto_medio":
                valor = None if self.gasto_medio is None else _numero(self.gasto_medio)
            else:
                valor = self.categoria_sugerida
            itens.append(
                {
                    "regra": REGRA_DESEMPATE,
                    "valor": valor,
                    "limiar": None,
                    "resultado": self.criterio,
                }
            )
            return itens
        if self.alcada is None:  # pragma: no cover - garantido por decidir
            raise ErroOferta("Oferta sem cross-sell e sem Alçada.")
        a = self.alcada
        acima = a.piso > a.teto
        itens.append(
            {
                "regra": REGRA_ALCADA,
                "valor": _numero(a.piso),
                "limiar": _numero(a.teto),
                "resultado": "acima_do_teto" if acima else "piso_dentro_do_teto",
            }
        )
        if not acima:
            itens.append(
                {
                    "regra": REGRA_DISPONIVEIS,
                    "valor": a.disponiveis,
                    "limiar": None,
                    "resultado": "cupom_zerado" if a.disponiveis == 0 else "disponivel",
                }
            )
        return itens


def decidir(
    entrada: EntradaOferta,
    *,
    data_referencia: date,
    candidatos: Sequence[CandidatoCrossSell],
    alcada: Alcada | None,
    parametros: ParametrosOferta,
) -> ResultadoOferta:
    """REGRA pura do S4 para um cliente. ``candidatos`` são os destinos da categoria principal.
    ``alcada`` é a do seller e só é exigida quando não há cross-sell elegível."""
    _data(data_referencia, "data_referencia")
    nomes = [c.categoria for c in candidatos]
    if len(set(nomes)) != len(nomes) or entrada.categoria_principal in nomes:
        raise ErroOferta("Candidatos de cross-sell repetidos ou iguais à categoria principal.")
    minimo = parametros.coocorrencia_minima
    maior_n = max((c.n for c in candidatos), default=0)
    escolha = escolher_cross_sell(candidatos, minimo)
    comum: dict[str, Any] = {
        "cliente_pseudo": entrada.cliente_pseudo,
        "seller_id": entrada.seller_id,
        "data_referencia": data_referencia,
        "maior_n": maior_n,
        "coocorrencia_minima": minimo,
    }
    if escolha is not None:
        vencedor, criterio = escolha
        return ResultadoOferta(
            **comum,
            tipo="cross_sell",
            categoria_sugerida=vencedor.categoria,
            coocorrencia_n=vencedor.n,
            cupom=None,
            motivo=None,
            criterio=criterio,
            gasto_medio=vencedor.gasto_medio,
            alcada=None,
        )
    if alcada is None or alcada.seller_id != entrada.seller_id:
        raise ErroOferta("Seller sem Alçada em sinteticos_cupom.")
    motivo = avaliar_alcada(alcada)
    return ResultadoOferta(
        **comum,
        tipo="cupom" if motivo is None else "indisponivel",
        categoria_sugerida=None,
        coocorrencia_n=0,
        cupom=None if motivo is not None else CupomProposto(alcada.piso, alcada.piso, alcada.teto),
        motivo=motivo,
        criterio=None,
        gasto_medio=None,
        alcada=alcada,
    )


# --- Leitura e execução em lote ----------------------------------------------------------------


def coocorrencias(
    fonte: FonteConsulta, data_referencia: date, categoria_origem: str | None = None
) -> dict[str, tuple[CandidatoCrossSell, ...]]:
    """Candidatos de cross-sell por categoria de origem na Data_Referencia. Com
    ``categoria_origem``, a consulta vai filtrada por ela, como parâmetro."""
    linhas = fonte.consultar(
        CONSULTA, {"data_referencia": data_referencia, "categoria_origem": categoria_origem}
    )
    por_origem: dict[str, list[CandidatoCrossSell]] = {}
    for c in map(Coocorrencia.de_linha, linhas):
        por_origem.setdefault(c.categoria_origem, []).append(c.candidato)
    return {k: tuple(v) for k, v in por_origem.items()}


def alcadas(fonte: FonteConsulta, sellers: Iterable[str]) -> dict[str, Alcada]:
    """Alçada dos ``sellers`` em ``v_reativacao_cupom``. Com um seller, a leitura vai filtrada
    por ele, como parâmetro. Seller com mais de uma linha é erro (Alçada ambígua)."""
    alvo = sorted(set(sellers))
    if not alvo:
        return {}
    filtros = {"seller_id": alvo[0]} if len(alvo) == 1 else None
    resultado: dict[str, Alcada] = {}
    for linha in fonte.ler(VISAO_CUPOM, filtros=filtros):
        a = Alcada.de_linha(linha)
        if a.seller_id not in alvo:
            continue
        if a.seller_id in resultado:
            raise ErroOferta("Seller com mais de uma Alçada em sinteticos_cupom.")
        resultado[a.seller_id] = a
    return resultado


def ofertar(
    fonte: FonteConsulta,
    *,
    data_referencia: date,
    parametros: ParametrosOferta,
    entradas: Iterable[EntradaOferta],
) -> tuple[ResultadoOferta, ...]:
    """S4 Oferta dos clientes liberados pelo S3, em ordem de ``cliente_pseudo``. A coocorrência
    é lida uma vez por execução (filtrada pela categoria quando só há uma) e a Alçada uma vez por
    conjunto de sellers. Recusa cliente repetido."""
    _data(data_referencia, "data_referencia")
    alvos: dict[str, EntradaOferta] = {}
    for e in entradas:
        if e.cliente_pseudo in alvos:
            raise ErroOferta("O S4 recebeu o mesmo cliente duas vezes.")
        alvos[e.cliente_pseudo] = e
    if not alvos:
        return ()
    categorias = {e.categoria_principal for e in alvos.values()}
    unica = next(iter(categorias)) if len(categorias) == 1 else None
    por_origem = coocorrencias(fonte, data_referencia, unica)
    escolhas = {
        cat: escolher_cross_sell(por_origem.get(cat, ()), parametros.coocorrencia_minima)
        for cat in categorias
    }
    sem_cross_sell = {
        e.seller_id for e in alvos.values() if escolhas[e.categoria_principal] is None
    }
    por_seller = alcadas(fonte, sem_cross_sell)
    return tuple(
        decidir(
            alvos[p],
            data_referencia=data_referencia,
            candidatos=por_origem.get(alvos[p].categoria_principal, ()),
            alcada=por_seller.get(alvos[p].seller_id),
            parametros=parametros,
        )
        for p in sorted(alvos)
    )


def contagem_por_tipo(resultados: Iterable[ResultadoOferta]) -> dict[str, int]:
    """Quantidade de ofertas por tipo e, nas indisponíveis, por motivo. Só números: serve ao
    resumo e ao Log_Estruturado sem pseudônimo."""
    contagem: dict[str, int] = {**dict.fromkeys(TIPOS, 0), **dict.fromkeys(PRECEDENCIA_ALCADA, 0)}
    for r in resultados:
        contagem[r.tipo] += 1
        if r.motivo is not None:
            contagem[r.motivo] += 1
    return contagem
