"""Mercado S3 Concorrencia_Ranking, Subagente_SQL/REGRA.

Requisitos: 16.4 a 16.10, 16.15, 16.17 a 16.19 e 48.3.
Contrato de saída: ``contratos/subagentes/mercado_s3_concorrencia_ranking.json`` (esquema da R-11).
**O que calcula.** Para cada par Categoria_Canonica x UF de destino, nos 90 dias até o fim do dia da
Data_Referencia: ``n_amostra``, concorrentes, concentração da receita do top 10% dos sellers do par,
preço p25 e p75, frete médio e prazo médio. Os números vêm da consulta registrada
``mercado_concorrencia_ranking``, que lê só ``v_mercado_demanda`` (sem coluna de cliente, sem PII).
Este módulo não abre DuckDB e não usa LLM. O score, a ordenação e a confiança são REGRA, em frações
exatas (``Fraction``), sem erro de ponto flutuante nos empates e nas fronteiras.
**Universo de candidatos (Req 16.4, 16.4a, 16.5; D-M2, D-M3).** Pares com ``n_amostra`` maior ou
igual a ``limites.amostra_minima``, a mesma contagem do S1 (pedidos ``delivered`` distintos na mesma
janela), menos os pares cuja categoria o assinante já vende na mesma UF. "Já vende" é o mix do
histórico completo do S2 (pedidos ``delivered`` até a Data_Referencia, itens sem categoria ou UF
fora). A exclusão vale sempre que o mix não está vazio, inclusive com ``perfil_insuficiente``
(D-M4, DB). Com mix vazio nada é excluído. O min-max usa só o universo que sobra.
**score_comb (Req 16.6, 16.15; D4 provisória).** ``peso_demanda x minmax(n_amostra) + peso_espaco x
(1 - concentracao) + peso_concorrencia x (1 - minmax(concorrentes))``, com os pesos de
``ranking.pesos`` da Configuracao_Agente. ``minmax(x) = (x - min) ÷ (max - min)``, e vale 0 quando
max = min (convenção provisória). O score publicado é arredondado a 2 casas (meio para cima) e a
ordenação usa esse valor, como pede o critério 16.6.
**Ordem (Req 16.7).** Score publicado decrescente, depois maior ``n_amostra`` (volume), depois menor
concentração, e por fim categoria e UF em ordem alfabética (só para a saída ser determinística).
**Confiança (Req 16.8).** ``alta`` com ``n_amostra`` a partir de ``ranking.confianca_n_alta``,
``media`` a partir de ``limites.amostra_minima`` e ``baixa`` abaixo disso.
**Lista vazia (Req 16.9).** Sem candidato depois do piso e da exclusão, ``motivo_vazio`` é
``amostra_insuficiente``. O S1 conta os pares antes da exclusão, então o S1 pode estar ``apto`` e o
S3 devolver este motivo. ``sem_data_referencia`` e ``sem_carga`` são do S1: o pipeline não chama o
S3 quando o S1 os devolve.
**Perfil (Req 16.19; D-M4).** ``perfil_insuficiente`` repete ``dados_insuficientes`` do S2 e
significa perfil incompleto. Não esvazia a lista nem liga a exclusão. A classe ``sazonalidade``
do S2 é só informativa: nenhuma regra daqui a usa e o contrato do S3 não tem campo para ela.
**Viés de concentração (tarefa 18.4; Req 16.11 a 16.14, 23.2).** ``oportunidades`` é a lista final
de até ``TAMANHO_RANKING``: o corte por categoria e a exposição mínima de ``vies.aplicar_vies``
sobre ``ranking_completo`` (o ranking puro, já ordenado). Limiar, corte e exposição vêm da
Configuracao_Agente e são repetidos em ``parametros_vies``. ``Oportunidade.baixa_concentracao`` e
``Oportunidade.motivo_inclusao`` (``ranking`` ou ``exposicao``) são só internos: o contrato do S3 e
o Card não têm esses campos. ``ResultadoRanking.para_log()`` reúne o que a tarefa 18.8 grava no
Log_Estruturado (Req 16.22).
**Decisões do Card (Req 48.3).** ``Oportunidade.decisoes()`` devolve os três fatores com a regra, o
valor medido e o peso (limiar) da Configuracao_Agente, no formato de
``contratos/esquema_card/decisoes.json``.
Premissas aprovadas (2026-12-23, Req 45.8): ``docs/decisoes/mercado-s3-ranking.md`` e critérios
16.20 e 16.21 do Requisito 16.
- Preço p25 e p75 e frete médio são por item vendido (``price`` e ``freight_value`` de cada linha
  de ``order_items``), como no benchmark do Amigão. Prazo médio é por pedido. A concentração usa a
  receita (soma de ``price``) por seller no par, e o top 10% tem ``ceil(10% x sellers do par)``
  sellers (mínimo 1), com desempate por ``seller_id``, como na linha de base do relatório.
- As receitas do SQL (``receita_topo`` e ``receita_total``) são ``DECIMAL`` (``Decimal`` no Python)
  e viram ``Fraction`` sem perda. Um ``float`` (outra fonte) entra pelo texto mais curto, como o
  limiar, para 0,675 não virar 0,67500000000000004.
- Par sem preço, sem frete, sem prazo ou sem receita não tem métrica a publicar (Req 16.21, 26.4).
  Ele conta em ``candidatos_avaliados`` e ``atingiram_piso``, mas sai do universo e do ``min-max``.
  O número fica em ``descartados_incompletos``.
- ``ranking.confianca_n_alta`` (Req 16.8, 16.20) vem da Configuracao_Agente. Só se a chave faltar
  vale ``PADRAO_N_CONFIANCA_ALTA``, o ``default`` do esquema ``configuracao_agente.json``.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from typing import Any, Final, Literal

from olist.agentes.mercado.s1_atualidade import JANELA_DIAS
from olist.agentes.mercado.s2_perfil_assinante import ResultadoPerfil
from olist.agentes.mercado.vies import ParametrosVies, aplicar_vies, eh_baixa_concentracao
from olist.dados.repositorio import FonteConsulta

CONSULTA: Final = "mercado_concorrencia_ranking"

#: Req 16.4: o "top 10%" da concentração, em pontos percentuais. É parte da definição da métrica
#: (``concentracao_top10``), não um limiar calibrável.
FRACAO_TOPO_PCT: Final = 10
#: Req 16.6: tamanho do ranking. O máximo 5 também está no esquema do S3 (``maxItems``).
TAMANHO_RANKING: Final = 5
#: Req 16.6: casas decimais do score publicado.
CASAS_SCORE: Final = 2
#: Casas decimais de preço, frete e prazo publicados.
CASAS_METRICA: Final = 2
#: Casas decimais da concentração e dos fatores publicados.
CASAS_FRACAO: Final = 4
#: Req 16.8, 16.20: valor de ``ranking.confianca_n_alta`` quando a configuração não traz a chave. É
#: o ``default`` do esquema ``configuracao_agente.json``, e um teste confere que os dois coincidem.
PADRAO_N_CONFIANCA_ALTA: Final = 200

Nivel = Literal["baixa", "media", "alta"]
MotivoVazio = Literal["amostra_insuficiente"]
MotivoInclusao = Literal["ranking", "exposicao"]


class ErroRanking(RuntimeError):
    """Resultado do SQL ou da configuração fora do esperado."""


class LimiarInvalido(ValueError):
    """Configuração rejeitada com o motivo ``limiar_invalido`` (Req 16.15)."""

    motivo: Final = "limiar_invalido"


def _fracao(valor: Any, nome: str) -> Fraction:
    """Converte um número da configuração em fração exata, pelo texto (0.3 vira 3/10). Valor que
    não é número (inclusive bool, nan e infinito) levanta ``LimiarInvalido``."""
    if isinstance(valor, bool) or not isinstance(valor, (int, float, str)):
        raise LimiarInvalido(f"{nome} deve ser número")
    try:
        return Fraction(str(valor))
    except ValueError as erro:
        raise LimiarInvalido(f"{nome} deve ser número") from erro


def _inteiro(valor: Any, nome: str, minimo: int) -> int:
    """Inteiro da configuração, ``>= minimo``. Aceita ``int`` e ``float`` de valor inteiro (2.0),
    sem truncar (2.7 é rejeitado) e sem aceitar bool. Qualquer violação é ``LimiarInvalido``."""
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise LimiarInvalido(f"{nome} deve ser inteiro maior ou igual a {minimo}")
    if isinstance(valor, float) and not valor.is_integer():
        raise LimiarInvalido(f"{nome} deve ser inteiro maior ou igual a {minimo}")
    inteiro = int(valor)
    if inteiro < minimo:
        raise LimiarInvalido(f"{nome} deve ser inteiro maior ou igual a {minimo}")
    return inteiro


def _exata(valor: Any) -> Fraction:
    """Receita do SQL em fração exata: ``Decimal`` e ``int`` sem perda, ``float`` pelo texto."""
    if isinstance(valor, float):
        return Fraction(repr(valor))
    return Fraction(valor)


@dataclass(frozen=True)
class PesosScore:
    """Pesos do score_comb (``ranking.pesos``). Rejeita peso negativo e soma diferente de 1."""

    demanda: Fraction
    espaco: Fraction
    concorrencia: Fraction

    def __post_init__(self) -> None:
        pesos = (self.demanda, self.espaco, self.concorrencia)
        if any(p < 0 for p in pesos) or sum(pesos, Fraction(0)) != 1:
            raise LimiarInvalido("os pesos do score_comb não podem ser negativos e somam 1")


@dataclass(frozen=True)
class ParametrosRanking:
    """Parametros_Calibraveis do S3 (Req 16.8, 16.11 a 16.15, 16.20): ``limites.amostra_minima``,
    ``ranking.pesos``, ``confianca_n_alta`` e os três do viés (``limiar_concentracao``,
    ``corte_por_categoria`` e ``exposicao_minima``)."""

    amostra_minima: int
    pesos: PesosScore
    corte_por_categoria: int
    exposicao_minima: int
    limiar_concentracao: Fraction
    n_confianca_alta: int = PADRAO_N_CONFIANCA_ALTA

    def __post_init__(self) -> None:
        for nome in ("amostra_minima", "corte_por_categoria", "n_confianca_alta"):
            valor = getattr(self, nome)
            if isinstance(valor, bool) or not isinstance(valor, int) or valor < 1:
                raise LimiarInvalido(f"{nome} deve ser inteiro maior ou igual a 1")
        if (
            isinstance(self.exposicao_minima, bool)
            or not isinstance(self.exposicao_minima, int)
            or self.exposicao_minima < 0
        ):
            raise LimiarInvalido("exposicao_minima deve ser inteiro maior ou igual a 0")
        if self.n_confianca_alta < self.amostra_minima:
            raise LimiarInvalido("confianca_n_alta não pode ser menor que amostra_minima")
        if not 0 <= self.limiar_concentracao <= 1:
            raise LimiarInvalido("limiar_concentracao deve ficar de 0 a 1")

    @property
    def vies(self) -> ParametrosVies:
        return ParametrosVies(
            self.limiar_concentracao, self.corte_por_categoria, self.exposicao_minima
        )

    @classmethod
    def de_valores(cls, valores: Mapping[str, Any]) -> ParametrosRanking:
        """Valores efetivos do Mercado (``ConfiguracaoEfetiva.valores``). Valor inválido (pesos,
        limiar de concentração, ``corte_por_categoria``, ``exposicao_minima``, ``amostra_minima`` ou
        ``confianca_n_alta``) levanta ``LimiarInvalido``, motivo ``limiar_invalido`` (Req 16.14,
        16.15, 16.20). Configuração incompleta levanta ``ErroRanking``."""
        try:
            ranking = valores["ranking"]
            pesos = ranking["pesos"]
            leitura = (
                _inteiro(valores["limites"]["amostra_minima"], "amostra_minima", 1),
                _inteiro(ranking["corte_por_categoria"], "corte_por_categoria", 1),
                _inteiro(ranking["exposicao_minima"], "exposicao_minima", 0),
                _fracao(pesos["demanda"], "pesos.demanda"),
                _fracao(pesos["espaco"], "pesos.espaco"),
                _fracao(pesos["concorrencia"], "pesos.concorrencia"),
                _fracao(ranking["limiar_concentracao"], "limiar_concentracao"),
                _inteiro(
                    ranking.get("confianca_n_alta", PADRAO_N_CONFIANCA_ALTA),
                    "confianca_n_alta",
                    1,
                ),
            )
        except LimiarInvalido:
            raise
        except (KeyError, TypeError, ValueError) as erro:
            raise ErroRanking("A configuração efetiva do Mercado está incompleta.") from erro
        return cls(
            leitura[0],
            PesosScore(*leitura[3:6]),
            leitura[1],
            leitura[2],
            leitura[6],
            n_confianca_alta=leitura[7],
        )


# ------------------------------------------------------------------------------ regra pura


@dataclass(frozen=True)
class Candidato:
    """Par categoria e UF com as métricas do SQL, já com o piso atingido e as métricas completas."""

    categoria: str
    uf: str
    n_amostra: int
    concorrentes: int
    concentracao: Fraction
    preco_p25: Decimal
    preco_p75: Decimal
    frete_medio: Decimal
    prazo_medio: Decimal


@dataclass(frozen=True)
class Pontuado:
    """Candidato com os três fatores, o score exato e o score publicado (2 casas)."""

    candidato: Candidato
    demanda: Fraction
    espaco: Fraction
    concorrencia: Fraction
    score: Fraction
    score_publicado: Decimal


def minmax(valores: Sequence[int | Fraction]) -> list[Fraction]:
    """``(x - min) ÷ (max - min)`` em frações exatas. Com max = min todos valem 0 (Req 16.6)."""
    if not valores:
        return []
    menor, maior = min(valores), max(valores)
    if maior == menor:
        return [Fraction(0) for _ in valores]
    return [Fraction(v - menor) / Fraction(maior - menor) for v in valores]


def arredondar_score(score: Fraction) -> Decimal:
    """Arredonda a ``CASAS_SCORE`` casas, meio para cima (scores não são negativos)."""
    escala = 10**CASAS_SCORE
    inteiro = (score * escala + Fraction(1, 2)).__floor__()
    return Decimal(inteiro).scaleb(-CASAS_SCORE)


def pontuar(candidatos: Sequence[Candidato], pesos: PesosScore) -> list[Pontuado]:
    """Calcula o score_comb sobre o universo ``candidatos`` e devolve na ordem do ranking
    (Req 16.6, 16.7): score publicado decrescente, maior volume, menor concentração, categoria, UF.
    Função pura: o resultado só depende dos candidatos e dos pesos."""
    demanda = minmax([c.n_amostra for c in candidatos])
    concorrencia = minmax([c.concorrentes for c in candidatos])
    pontuados: list[Pontuado] = []
    for c, d, k in zip(candidatos, demanda, concorrencia, strict=True):
        espaco = 1 - c.concentracao
        fator_concorrencia = 1 - k
        score = pesos.demanda * d + pesos.espaco * espaco + pesos.concorrencia * fator_concorrencia
        pontuados.append(Pontuado(c, d, espaco, fator_concorrencia, score, arredondar_score(score)))
    return sorted(
        pontuados,
        key=lambda p: (
            -p.score_publicado,
            -p.candidato.n_amostra,
            p.candidato.concentracao,
            p.candidato.categoria,
            p.candidato.uf,
        ),
    )


def excluir_ja_vende(
    candidatos: Sequence[Candidato], mix: Sequence[tuple[str, str]]
) -> list[Candidato]:
    """Tira os pares cuja categoria o assinante já vende na mesma UF (Req 16.4, D-M2). ``mix`` são
    os pares (categoria, UF) do histórico completo do S2. Mix vazio não exclui nada."""
    vendidos = frozenset(mix)
    return [c for c in candidatos if (c.categoria, c.uf) not in vendidos]


def classificar_confianca(n_amostra: int, parametros: ParametrosRanking) -> Nivel:
    """Req 16.8: ``alta`` de ``n_confianca_alta``, ``media`` de ``amostra_minima``, ou ``baixa``."""
    if n_amostra >= parametros.n_confianca_alta:
        return "alta"
    if n_amostra >= parametros.amostra_minima:
        return "media"
    return "baixa"


def identificador_oportunidade(
    seller_id: str, data_referencia: date, categoria: str, uf: str
) -> str:
    """``op_`` e 16 hexadecimais do SHA-256 de ``seller_id|data_referencia|categoria|uf``."""
    texto = f"{seller_id}|{data_referencia.isoformat()}|{categoria}|{uf}"
    return "op_" + hashlib.sha256(texto.encode("utf-8")).hexdigest()[:16]


# ------------------------------------------------------------------------------ resultado


def _arredondar(valor: Decimal, casas: int = CASAS_METRICA) -> Decimal:
    return valor.quantize(Decimal(1).scaleb(-casas), rounding=ROUND_HALF_UP)


def _f(valor: Fraction, casas: int = CASAS_FRACAO) -> float:
    """Fração em ``float`` com ``casas`` casas, meio para cima."""
    escala: int = 10**casas
    inteiro: int = (valor * escala + Fraction(1, 2)).__floor__()
    return inteiro / escala


@dataclass(frozen=True)
class Oportunidade:
    """Oportunidade do ranking, no formato de ``$defs/oportunidade`` do contrato do S3."""

    oportunidade_id: str
    pontuado: Pontuado
    confianca: Nivel
    data_referencia: date
    pesos: PesosScore
    baixa_concentracao: bool = False
    #: Só interno (não vai ao contrato): ``ranking`` entrou pelo ranking com corte e ``exposicao``
    #: entrou pela exposição mínima (Req 16.13, 16.22). O viés preenche.
    motivo_inclusao: MotivoInclusao = "ranking"

    def decisoes(self) -> list[dict[str, Any]]:
        """Os três fatores do score_comb como itens ``{regra, valor, limiar, resultado}`` do Card
        (Req 48.3): o valor é o fator em [0, 1], o limiar é o peso da Configuracao_Agente e o
        resultado é a contribuição do fator no score, com 4 casas."""
        p = self.pontuado
        fatores = (
            ("score_demanda", p.demanda, self.pesos.demanda),
            ("score_espaco", p.espaco, self.pesos.espaco),
            ("score_concorrencia", p.concorrencia, self.pesos.concorrencia),
        )
        return [
            {
                "regra": regra,
                "valor": _f(fator),
                "limiar": _f(peso),
                "resultado": f"{_f(fator * peso):.{CASAS_FRACAO}f}",
            }
            for regra, fator, peso in fatores
        ]

    def como_dict(self) -> dict[str, Any]:
        c = self.pontuado.candidato
        return {
            "oportunidade_id": self.oportunidade_id,
            "categoria": c.categoria,
            "uf": c.uf,
            "score": float(self.pontuado.score_publicado),
            "concorrentes": c.concorrentes,
            "concentracao_top10": _f(c.concentracao),
            "preco_p25": float(c.preco_p25),
            "preco_p75": float(c.preco_p75),
            "frete_medio": float(c.frete_medio),
            "prazo_medio": float(c.prazo_medio),
            "confianca": self.confianca,
            "origem": {
                "data_referencia": self.data_referencia.isoformat(),
                "n_amostra": c.n_amostra,
            },
        }


@dataclass(frozen=True)
class ResultadoRanking:
    """Saída do S3, no formato de ``contratos/subagentes/mercado_s3_concorrencia_ranking.json``."""

    seller_id: str
    data_referencia: date
    candidatos_avaliados: int
    atingiram_piso: int
    descartados_incompletos: int
    ranking_completo: tuple[Oportunidade, ...]
    oportunidades: tuple[Oportunidade, ...]
    parametros_vies: tuple[int, int]
    perfil_insuficiente: bool
    exposicao_atendida: bool = True
    substituicoes_vies: int = 0
    #: Os itens que o corte por categoria pulou no percurso do ranking (Req 16.12, 16.22).
    omitidas_por_corte: int = 0
    #: ``limiar_concentracao`` efetivo (Req 16.11). ``parametros_vies`` traz corte e exposição.
    limiar_concentracao: Fraction = Fraction(0)
    #: Pares ``baixa_concentracao`` do universo (depois do piso e da exclusão "já vende").
    total_baixas_universo: int = 0
    #: Pares ``baixa_concentracao`` entre as ``oportunidades`` finais (top 5).
    total_baixas_top5: int = 0

    @property
    def motivo_vazio(self) -> MotivoVazio | None:
        return None if self.oportunidades else "amostra_insuficiente"

    def para_log(self) -> dict[str, Any]:
        """O que a tarefa 18.8 grava no Log_Estruturado a cada execução do S3 (Req 16.22). Só
        interno: não é o contrato do S3. Sem PII: só parâmetros, contagens e códigos de motivo."""
        corte, exposicao = self.parametros_vies
        return {
            "limiar_concentracao": float(self.limiar_concentracao),
            "corte_por_categoria": corte,
            "exposicao_minima": exposicao,
            "total_baixas_universo": self.total_baixas_universo,
            "total_baixas_top5": self.total_baixas_top5,
            "substituicoes": self.substituicoes_vies,
            "omitidas_por_corte": self.omitidas_por_corte,
            "exposicao_atendida": self.exposicao_atendida,
            "itens": [
                {
                    "oportunidade_id": o.oportunidade_id,
                    "motivo_inclusao": o.motivo_inclusao,
                    "baixa_concentracao": o.baixa_concentracao,
                }
                for o in self.oportunidades
            ],
        }

    def como_dict(self) -> dict[str, Any]:
        corte, exposicao = self.parametros_vies
        return {
            "candidatos_avaliados": self.candidatos_avaliados,
            "atingiram_piso": self.atingiram_piso,
            "oportunidades": [o.como_dict() for o in self.oportunidades],
            "motivo_vazio": self.motivo_vazio,
            "parametros_vies": {"corte_por_categoria": corte, "exposicao_minima": exposicao},
            "perfil_insuficiente": self.perfil_insuficiente,
        }


def _candidato(linha: Mapping[str, Any]) -> Candidato | None:
    """Candidato do par, ou ``None`` quando falta alguma métrica a publicar (Req 26.4)."""
    campos = (
        "preco_p25",
        "preco_p75",
        "frete_total",
        "prazo_medio",
        "receita_topo",
        "receita_total",
    )
    if any(linha[c] is None for c in campos) or not linha["frete_n"]:
        return None
    receita_total = _exata(linha["receita_total"])
    if receita_total <= 0:
        return None
    concentracao = _exata(linha["receita_topo"]) / receita_total
    if not 0 <= concentracao <= 1:
        raise ErroRanking("A concentração do par ficou fora de 0 a 1.")
    return Candidato(
        categoria=str(linha["categoria"]),
        uf=str(linha["uf"]),
        n_amostra=int(linha["n_amostra"]),
        concorrentes=int(linha["concorrentes"]),
        concentracao=concentracao,
        preco_p25=_arredondar(Decimal(linha["preco_p25"])),
        preco_p75=_arredondar(Decimal(linha["preco_p75"])),
        frete_medio=_arredondar(Decimal(linha["frete_total"]) / Decimal(int(linha["frete_n"]))),
        prazo_medio=_arredondar(Decimal(str(linha["prazo_medio"]))),
    )


def ranking(
    fonte: FonteConsulta,
    *,
    perfil: ResultadoPerfil,
    data_referencia: date,
    parametros: ParametrosRanking,
) -> ResultadoRanking:
    """S3 Concorrencia_Ranking (Req 16.4 a 16.10, 16.15, 16.19, 48.3). ``perfil`` é a saída do S2
    do mesmo assinante e da mesma Data_Referencia: o mix dele define a exclusão "já vende"."""
    if not isinstance(data_referencia, date):
        raise ValueError("data_referencia deve ser uma data")
    if perfil.data_referencia != data_referencia:
        raise ValueError("o perfil do S2 é de outra Data_Referencia")
    linhas = fonte.consultar(
        CONSULTA,
        {
            "data_referencia": data_referencia,
            "janela_dias": JANELA_DIAS,
            "fracao_topo_pct": FRACAO_TOPO_PCT,
        },
    )
    no_piso = [r for r in linhas if int(r["n_amostra"]) >= parametros.amostra_minima]
    completos = [c for c in map(_candidato, no_piso) if c is not None]
    universo = excluir_ja_vende(completos, [(c, u) for c, u, _ in perfil.mix])
    pontuados = pontuar(universo, parametros.pesos)
    completo = tuple(
        Oportunidade(
            identificador_oportunidade(
                perfil.seller_id, data_referencia, p.candidato.categoria, p.candidato.uf
            ),
            p,
            classificar_confianca(p.candidato.n_amostra, parametros),
            data_referencia,
            parametros.pesos,
            eh_baixa_concentracao(p.candidato.concentracao, parametros.limiar_concentracao),
        )
        for p in pontuados
    )
    final = aplicar_vies(
        completo,
        chave=lambda o: (o.pontuado.candidato.categoria, o.pontuado.candidato.concentracao),
        parametros=parametros.vies,
        tamanho=TAMANHO_RANKING,
    )
    exposicao = frozenset(final.por_exposicao)
    oportunidades = tuple(
        replace(completo[i], motivo_inclusao="exposicao") if i in exposicao else completo[i]
        for i in final.indices
    )
    return ResultadoRanking(
        seller_id=perfil.seller_id,
        data_referencia=data_referencia,
        candidatos_avaliados=len(linhas),
        atingiram_piso=len(no_piso),
        descartados_incompletos=len(no_piso) - len(completos),
        ranking_completo=completo,
        oportunidades=oportunidades,
        parametros_vies=(parametros.corte_por_categoria, parametros.exposicao_minima),
        perfil_insuficiente=perfil.dados_insuficientes,
        exposicao_atendida=final.exposicao_atendida,
        substituicoes_vies=final.substituicoes,
        omitidas_por_corte=final.omitidas_por_corte,
        limiar_concentracao=parametros.limiar_concentracao,
        total_baixas_universo=sum(o.baixa_concentracao for o in completo),
        total_baixas_top5=final.baixa_concentracao,
    )
