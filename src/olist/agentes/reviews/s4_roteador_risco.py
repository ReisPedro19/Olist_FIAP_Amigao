"""Reviews + Alertas S4 Roteador_Risco: Subagente_Regra, sem LLM e sem SQL (Req 13.1 a 13.4, 13.11).

Contrato de saída: ``contratos/subagentes/reviews_alertas_s4_roteador_risco.json``. A entrada é a
classificação do S3 (``contratos/subagentes/reviews_alertas_s3_classificador.json``, origem ``ia``)
ou a da regra do modo proativo (origem ``regra_proativa``), mais ``tem_reclamacao_anterior`` do S2.
Este módulo não implementa o S3 e não chama o Gateway_LLM.

**Score (Req 13.1).** Soma de 2 para severidade ``alta``, 1 para motivo ``atendimento`` com
sentimento ``negativo`` e 1 para reclamação anterior com severidade final diferente de ``baixa``.
``risco_alto`` vale com ``score >= score_limiar`` (padrão 2, Req 13.2).

**Severidade final.** É a severidade recebida, sem alteração. A elevação de ``baixa`` para ``media``
quando há reclamação anterior é do Classificador (Req 12.5, Property 19). Premissa: este módulo não
a refaz. Se o chamador entregar ``baixa`` com reclamação anterior (S3 inconsistente), o ponto de
reincidência não é contado, porque a severidade final é ``baixa`` (Req 13.1, texto literal).

**Confiança baixa (Req 13.3).** ``confianca_clf < confianca_zera_score`` (padrão 0,4) mantém o
score em 0. Os pontos que a regra daria ficam em ``pontos_anulados``, para o log mostrar o que a
confiança baixa zerou. Nesse caso ``decisoes`` ganha o item ``confianca_zera_score`` com
``valor`` = ``confianca_clf``, ``limiar`` = ``confianca_zera_score`` e ``resultado`` =
``score_zerado`` (Req 48.10).

**Classificação ausente (Req 13.4).** Severidade ``baixa`` e score 0. O contrato exige o objeto
``classificacao``, então ``como_dict`` devolve um marcador neutro (``confianca_clf`` 0, observação
"Classificação ausente.", origem ``ia``). O marcador não é uma classificação: o S5 decide pela
propriedade ``classificacao_ausente``, nunca pelo marcador.

**Limiares (Req 48.2).** ``LimiaresRoteamento`` recebe os valores de
``reviews_alertas.roteamento`` da Configuracao_Agente. Nenhum valor literal da regra mora aqui. As
comparações usam ``Fraction`` do texto decimal, para 0,4 e 0,6 serem exatos.

**Decisões (Req 48.3, 48.10).** ``decisoes`` leva ``regra``, ``valor``, ``limiar`` e ``resultado``
do score, sem LLM, mais o item ``confianca_zera_score`` quando a confiança zera o score.

Sem relógio, sem data atual, sem texto de cliente e sem PII. Nenhuma exceção carrega valor de campo
livre (``observacao_curta``).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
from typing import Any, Final, Literal, get_args

Motivo = Literal["atraso", "embalagem", "produto", "frete", "atendimento", "outros"]
Sentimento = Literal["positivo", "neutro", "negativo"]
Severidade = Literal["baixa", "media", "alta"]
OrigemClassificacao = Literal["regra_proativa", "ia"]

#: Pontos de cada regra do Req 13.1. Fazem parte da definição da regra, não da calibração.
PONTOS_SEVERIDADE_ALTA: Final = 2
PONTOS_ATENDIMENTO_NEGATIVO: Final = 1
PONTOS_RECLAMACAO_ANTERIOR: Final = 1

REGRA_SCORE: Final = "score_risco"
REGRA_CONFIANCA_ZERA_SCORE: Final = "confianca_zera_score"
RESULTADO_SCORE_ZERADO: Final = "score_zerado"
RESULTADO_RISCO_ALTO: Final = "risco_alto"
RESULTADO_SEM_RISCO_ALTO: Final = "sem_risco_alto"

_MOTIVOS: Final = frozenset(get_args(Motivo))
_SENTIMENTOS: Final = frozenset(get_args(Sentimento))
_SEVERIDADES: Final = frozenset(get_args(Severidade))
_ORIGENS: Final = frozenset(get_args(OrigemClassificacao))
_CAMPOS: Final = frozenset(
    {
        "motivo",
        "sentimento",
        "severidade",
        "confianca_clf",
        "contraditorio",
        "tom_agressivo",
        "observacao_curta",
        "origem",
    }
)

_OBSERVACAO_AUSENTE: Final = "Classificação ausente."


class ErroRoteamento(ValueError):
    """Entrada fora do contrato. A mensagem traz só nomes de campo, nunca valores."""


def _fracao(valor: float | int, nome: str) -> Fraction:
    if isinstance(valor, bool) or not isinstance(valor, int | float):
        raise ErroRoteamento(f"{nome} deve ser numérico")
    return Fraction(str(valor))


@dataclass(frozen=True)
class LimiaresRoteamento:
    """Parâmetros de ``reviews_alertas.roteamento`` (Req 13.2, 13.3, 13.9, D-R1).

    ``confianca_zera_score`` e ``limiar_duvida_confianca`` são proporções de 0 a 1 e o primeiro não
    passa do segundo. ``score_limiar`` é inteiro e positivo.
    """

    score_limiar: int
    confianca_zera_score: Fraction
    limiar_duvida_confianca: Fraction

    def __post_init__(self) -> None:
        if isinstance(self.score_limiar, bool) or self.score_limiar < 1:
            raise ValueError("score_limiar deve ser inteiro maior ou igual a 1")
        if not 0 <= self.confianca_zera_score <= self.limiar_duvida_confianca <= 1:
            raise ValueError("limiares devem cumprir 0 <= confianca_zera_score <= duvida <= 1")

    @classmethod
    def de_configuracao(
        cls,
        *,
        score_limiar: int,
        confianca_zera_score: float,
        limiar_duvida_confianca: float,
    ) -> LimiaresRoteamento:
        return cls(
            score_limiar=score_limiar,
            confianca_zera_score=Fraction(str(confianca_zera_score)),
            limiar_duvida_confianca=Fraction(str(limiar_duvida_confianca)),
        )


@dataclass(frozen=True)
class Classificacao:
    """``$defs/classificacao`` de ``contratos/comum.json`` (S3 ou regra do modo proativo)."""

    motivo: Motivo
    sentimento: Sentimento
    severidade: Severidade
    confianca_clf: float
    contraditorio: bool
    tom_agressivo: bool
    observacao_curta: str
    origem: OrigemClassificacao

    @classmethod
    def de_mapeamento(cls, dados: Mapping[str, Any]) -> Classificacao:
        """Valida um objeto no formato do contrato e o converte. Levanta ``ErroRoteamento``."""
        if not isinstance(dados, Mapping):
            raise ErroRoteamento("classificacao deve ser um objeto")
        ausentes = sorted(_CAMPOS - dados.keys())
        extras = sorted(set(dados.keys()) - _CAMPOS)
        if ausentes or extras:
            raise ErroRoteamento(
                f"classificacao fora do contrato: faltam {ausentes}, sobram {extras}"
            )
        for campo, validos in (
            ("motivo", _MOTIVOS),
            ("sentimento", _SENTIMENTOS),
            ("severidade", _SEVERIDADES),
            ("origem", _ORIGENS),
        ):
            if dados[campo] not in validos:
                raise ErroRoteamento(f"classificacao.{campo} fora do vocabulário")
        confianca = dados["confianca_clf"]
        if isinstance(confianca, bool) or not isinstance(confianca, int | float):
            raise ErroRoteamento("classificacao.confianca_clf deve ser numérico")
        if not 0 <= confianca <= 1:
            raise ErroRoteamento("classificacao.confianca_clf fora de 0 a 1")
        for campo in ("contraditorio", "tom_agressivo"):
            if not isinstance(dados[campo], bool):
                raise ErroRoteamento(f"classificacao.{campo} deve ser booleano")
        if not isinstance(dados["observacao_curta"], str):
            raise ErroRoteamento("classificacao.observacao_curta deve ser texto")
        return cls(
            motivo=dados["motivo"],
            sentimento=dados["sentimento"],
            severidade=dados["severidade"],
            confianca_clf=float(confianca),
            contraditorio=dados["contraditorio"],
            tom_agressivo=dados["tom_agressivo"],
            observacao_curta=dados["observacao_curta"],
            origem=dados["origem"],
        )

    def como_dict(self) -> dict[str, Any]:
        return {
            "motivo": self.motivo,
            "sentimento": self.sentimento,
            "severidade": self.severidade,
            "confianca_clf": self.confianca_clf,
            "contraditorio": self.contraditorio,
            "tom_agressivo": self.tom_agressivo,
            "observacao_curta": self.observacao_curta,
            "origem": self.origem,
        }


@dataclass(frozen=True)
class ItemDecisao:
    """Item do campo ``decisoes`` do Card (Req 48.3): regra, valor medido, limiar e resultado."""

    regra: str
    valor: float | int | str | None
    limiar: float | int | str | None
    resultado: str

    def como_dict(self) -> dict[str, Any]:
        return {
            "regra": self.regra,
            "valor": self.valor,
            "limiar": self.limiar,
            "resultado": self.resultado,
        }


@dataclass(frozen=True)
class ResultadoRisco:
    """Saída do S4, no formato do contrato, mais campos de apoio fora dele."""

    score: int
    risco_alto: bool
    #: ``None`` quando a classificação está ausente (Req 13.4).
    classificacao: Classificacao | None
    #: Pontos que contaram, por regra. Fora do contrato.
    pontos: tuple[str, ...] = ()
    #: Pontos que a confiança baixa zerou (Req 13.3). Fora do contrato.
    pontos_anulados: tuple[str, ...] = ()
    decisoes: tuple[ItemDecisao, ...] = ()

    @property
    def classificacao_ausente(self) -> bool:
        return self.classificacao is None

    @property
    def severidade_final(self) -> Severidade:
        """Req 13.4: sem classificação, a severidade assumida é ``baixa``."""
        return "baixa" if self.classificacao is None else self.classificacao.severidade

    def como_dict(self) -> dict[str, Any]:
        """Objeto de ``reviews_alertas_s4_roteador_risco.json`` (ver o marcador no docstring)."""
        if self.classificacao is None:
            classificacao = Classificacao(
                motivo="outros",
                sentimento="neutro",
                severidade="baixa",
                confianca_clf=0.0,
                contraditorio=False,
                tom_agressivo=False,
                observacao_curta=_OBSERVACAO_AUSENTE,
                origem="ia",
            )
        else:
            classificacao = self.classificacao
        return {
            "score": self.score,
            "risco_alto": self.risco_alto,
            "classificacao": classificacao.como_dict(),
        }


def rotear_risco(
    classificacao: Classificacao | Mapping[str, Any] | None,
    tem_reclamacao_anterior: bool,
    limiares: LimiaresRoteamento,
) -> ResultadoRisco:
    """Calcula o score e o ``risco_alto`` (Req 13.1 a 13.4).

    ``classificacao`` ausente (``None``) dá severidade ``baixa`` e score 0, sem pontos.
    """
    if not isinstance(tem_reclamacao_anterior, bool):
        raise ErroRoteamento("tem_reclamacao_anterior deve ser booleano")
    if classificacao is None:
        return _montar(0, None, (), (), limiares)
    clf = (
        classificacao
        if isinstance(classificacao, Classificacao)
        else Classificacao.de_mapeamento(classificacao)
    )
    pontos: list[tuple[str, int]] = []
    if clf.severidade == "alta":
        pontos.append(("severidade_alta", PONTOS_SEVERIDADE_ALTA))
    if clf.motivo == "atendimento" and clf.sentimento == "negativo":
        pontos.append(("atendimento_negativo", PONTOS_ATENDIMENTO_NEGATIVO))
    if tem_reclamacao_anterior and clf.severidade != "baixa":
        pontos.append(("reclamacao_anterior", PONTOS_RECLAMACAO_ANTERIOR))
    nomes = tuple(nome for nome, _ in pontos)
    if _fracao(clf.confianca_clf, "confianca_clf") < limiares.confianca_zera_score:
        return _montar(0, clf, (), nomes, limiares, confianca=clf.confianca_clf)
    return _montar(sum(valor for _, valor in pontos), clf, nomes, (), limiares)


def _montar(
    score: int,
    clf: Classificacao | None,
    pontos: tuple[str, ...],
    anulados: tuple[str, ...],
    limiares: LimiaresRoteamento,
    confianca: float | None = None,
) -> ResultadoRisco:
    """``confianca`` só vem preenchida quando a confiança baixa zerou o score (Req 13.3)."""
    risco_alto = score >= limiares.score_limiar
    decisao = ItemDecisao(
        regra=REGRA_SCORE,
        valor=score,
        limiar=limiares.score_limiar,
        resultado=RESULTADO_RISCO_ALTO if risco_alto else RESULTADO_SEM_RISCO_ALTO,
    )
    zerou = ItemDecisao(
        regra=REGRA_CONFIANCA_ZERA_SCORE,
        valor=confianca,
        limiar=float(limiares.confianca_zera_score),
        resultado=RESULTADO_SCORE_ZERADO,
    )
    return ResultadoRisco(
        score=score,
        risco_alto=risco_alto,
        classificacao=clf,
        pontos=pontos,
        pontos_anulados=anulados,
        decisoes=(decisao,) if confianca is None else (zerou, decisao),
    )
