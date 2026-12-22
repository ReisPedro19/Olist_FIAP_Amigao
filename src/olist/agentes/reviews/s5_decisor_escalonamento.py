"""Reviews + Alertas S5 Decisor_Escalonamento: Subagente_Regra, sem LLM (Req 13.5 a 13.11, 23.1).

Contrato de saída: ``contratos/subagentes/reviews_alertas_s5_decisor_escalonamento.json``. Entrada:
a saída do S4 (``ResultadoRisco``, que leva a classificação do S3 ou da regra proativa), o texto
mascarado do S2 e o indicador de atendimento humano aberto (``tem_reclamacao_anterior`` do S2, que
vem de ``reclamacao_em_aberto`` de ``v_politica_contato``). Nada vai ao cliente: os efeitos são
internos (N1): sinal entre agentes, fila do Jurídico e opt-out preventivo.

**Causas e motivo.** O caso escala quando ocorre ao menos uma causa. O contrato tem um só
``motivo``, então vale a ordem dos critérios: ``risco_alto`` (13.5), ``termo_critico`` (13.6),
``tom_severo`` (13.7), ``atendimento_aberto`` (13.8) e ``duvida`` (13.9). Todas as causas que
ocorreram ficam em ``causas`` (fora do contrato) para o log e o campo ``decisoes``.

**Dúvida (D-R1, Req 13.9, 48.7).** ``contraditorio`` verdadeiro, ``confianca_clf`` menor que
``limiar_duvida_confianca`` (padrão 0,6, Parametro_Calibravel) ou classificação ausente.

**Termo crítico (13.6).** Termo da lista fechada ``termos.critico`` no texto mascarado. A lista
cobre fraude, questão jurídica, dano e ameaça. A busca ignora maiúsculas, acentos e espaços
repetidos e casa só palavras inteiras (``processo`` não casa ``processos``). Premissa: o texto de
cliente que chega vem do S2, já mascarado. Este módulo não mascara nem guarda o texto, e nenhum
resultado, decisão ou exceção o repete.

**Tom severo (D-R2, 13.7).** ``tom_agressivo`` do S3 verdadeiro OU termo de ``termos.agressivo`` no
texto. **Opt-out preventivo (23.1):** só com as duas condições juntas. Com uma só, escala com
``tom_severo`` e não registra opt-out. A classificação ausente não tem ``tom_agressivo``, então não
gera opt-out.

**Jurídico (13.10).** ``encaminhar_juridico`` é verdadeiro quando o caso escala e a reclamação é
grave: há termo crítico, ou a severidade é ``alta`` com ``risco_alto``. Premissa a confirmar com o
product-owner: o opt-out preventivo também encaminha ao Jurídico, porque o Req 23.1 diz que ele
permite o reenquadramento pelo Jurídico. Tom severo com uma só condição não encaminha.

**Sinal (20.4, 20.5).** ``atendimento_recentemente_aberto`` cobre só os motivos do Req 20.4:
``termo_critico``, ``tom_severo`` e ``atendimento_aberto`` (``MOTIVOS_SINAL``). Com ``risco_alto``
ou ``duvida`` como únicas causas, o caso escala ao humano e o sinal não sai. Com várias causas, o
motivo do sinal é a primeira causa coberta, na ordem de ``ORDEM_MOTIVOS``. O cliente aparece só por
``cliente_pseudo`` (R-09, F6). O Barramento valida o sinal.

**Limiares e listas (Req 48.2).** ``LimiaresRoteamento`` (do S4) e ``TermosReviews`` entram por
argumento. A lista ``termos.agressivo`` e ``termos.critico`` vem dos Dados_Sinteticos
(``config/sinteticos.yaml``). Nada literal aqui.

**Decisões (48.3, 48.10).** ``decisoes`` leva ``regra``, ``valor``, ``limiar`` e ``resultado`` de
cada decisão, sem repetir termo ou texto: só contagens e booleanos.

Sem relógio e sem data atual: o horário do opt-out é do adaptador injetado.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from fractions import Fraction
from typing import Any, Final, Literal, Protocol

from olist.agentes.reviews.s4_roteador_risco import (
    ErroRoteamento,
    ItemDecisao,
    LimiaresRoteamento,
    ResultadoRisco,
)

MotivoEscalonamento = Literal[
    "risco_alto", "termo_critico", "tom_severo", "atendimento_aberto", "duvida"
]

#: Ordem de precedência do ``motivo`` (critérios 13.5 a 13.9).
ORDEM_MOTIVOS: Final[tuple[MotivoEscalonamento, ...]] = (
    "risco_alto",
    "termo_critico",
    "tom_severo",
    "atendimento_aberto",
    "duvida",
)

#: Motivos que o Req 20.4 cobre no sinal ``atendimento_recentemente_aberto``.
MOTIVOS_SINAL: Final[frozenset[str]] = frozenset(
    {"termo_critico", "tom_severo", "atendimento_aberto"}
)
TIPO_SINAL: Final = "atendimento_recentemente_aberto"
ORIGEM_SINAL: Final = "reviews_alertas"
DESTINO_SINAL: Final = "reativacao"

REGRA_DUVIDA: Final = "duvida"
REGRA_TERMO_CRITICO: Final = "termo_critico"
REGRA_TOM_SEVERO: Final = "tom_severo"
REGRA_ESCALONAMENTO: Final = "escalonamento"
REGRA_OPT_OUT: Final = "opt_out_preventivo"
REGRA_JURIDICO: Final = "encaminhar_juridico"

_ESPACOS: Final = re.compile(r"\s+")


def normalizar(texto: str) -> str:
    """Minúsculas, sem acentos e com espaços repetidos reduzidos a um."""
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)
    )
    return _ESPACOS.sub(" ", sem_acento.casefold()).strip()


def _padrao(termos: Iterable[str], nome: str) -> re.Pattern[str] | None:
    normalizados: list[str] = []
    for termo in termos:
        if not isinstance(termo, str) or not (limpo := normalizar(termo)):
            raise ValueError(f"{nome} tem termo vazio ou que não é texto")
        normalizados.append(limpo)
    if not normalizados:
        return None
    alternativas = "|".join(re.escape(t) for t in sorted(set(normalizados), key=len, reverse=True))
    return re.compile(rf"(?<!\w)(?:{alternativas})(?!\w)")


class TermosReviews:
    """Listas fechadas ``termos.critico`` e ``termos.agressivo`` (``sinteticos_termos``)."""

    def __init__(self, critico: Iterable[str], agressivo: Iterable[str]) -> None:
        self._critico = _padrao(critico, "termos.critico")
        self._agressivo = _padrao(agressivo, "termos.agressivo")

    @classmethod
    def de_listas(cls, *, critico: Iterable[str], agressivo: Iterable[str]) -> TermosReviews:
        return cls(critico, agressivo)

    def contar_criticos(self, texto: str) -> int:
        return _contar(self._critico, texto)

    def contar_agressivos(self, texto: str) -> int:
        return _contar(self._agressivo, texto)


def _contar(padrao: re.Pattern[str] | None, texto: str) -> int:
    if padrao is None or not texto:
        return 0
    return len(padrao.findall(normalizar(texto)))


@dataclass(frozen=True)
class ResultadoEscalonamento:
    """Saída do S5, no formato do contrato, mais campos de apoio fora dele."""

    escalar: bool
    motivo: MotivoEscalonamento | None
    encaminhar_juridico: bool
    #: Todas as causas que ocorreram, na ordem de ``ORDEM_MOTIVOS``. Fora do contrato.
    causas: tuple[MotivoEscalonamento, ...] = ()
    #: Verdadeiro com ``tom_agressivo`` E termo agressivo (Req 23.1). Fora do contrato.
    opt_out_preventivo: bool = False
    decisoes: tuple[ItemDecisao, ...] = ()

    def como_dict(self) -> dict[str, Any]:
        """Objeto de ``reviews_alertas_s5_decisor_escalonamento.json``."""
        return {
            "escalar": self.escalar,
            "motivo": self.motivo,
            "encaminhar_juridico": self.encaminhar_juridico,
        }


def decidir_escalonamento(
    risco: ResultadoRisco,
    texto: str,
    atendimento_aberto: bool,
    termos: TermosReviews,
    limiares: LimiaresRoteamento,
) -> ResultadoEscalonamento:
    """Decide se o caso vai ao atendimento humano (Req 13.5 a 13.10, 23.1, 48.7).

    ``texto`` é o texto já mascarado do S2 (pode ser vazio). Função pura e determinística.
    """
    if not isinstance(atendimento_aberto, bool):
        raise ErroRoteamento("atendimento_aberto deve ser booleano")
    if not isinstance(texto, str):
        raise ErroRoteamento("texto deve ser texto")
    clf = risco.classificacao
    n_criticos = termos.contar_criticos(texto)
    n_agressivos = termos.contar_agressivos(texto)

    duvida = (
        clf is None
        or clf.contraditorio
        or _confianca(clf.confianca_clf) < limiares.limiar_duvida_confianca
    )
    tom_classificador = clf is not None and clf.tom_agressivo
    tom_severo = tom_classificador or n_agressivos > 0
    opt_out = tom_classificador and n_agressivos > 0
    termo_critico = n_criticos > 0

    ocorreu: Mapping[MotivoEscalonamento, bool] = {
        "risco_alto": risco.risco_alto,
        "termo_critico": termo_critico,
        "tom_severo": tom_severo,
        "atendimento_aberto": atendimento_aberto,
        "duvida": duvida,
    }
    causas = tuple(m for m in ORDEM_MOTIVOS if ocorreu[m])
    escalar = bool(causas)
    motivo = causas[0] if causas else None
    grave = termo_critico or (risco.risco_alto and risco.severidade_final == "alta")
    juridico = escalar and (grave or opt_out)

    decisoes = (
        *risco.decisoes,
        ItemDecisao(
            REGRA_DUVIDA,
            None if clf is None else clf.confianca_clf,
            float(limiares.limiar_duvida_confianca),
            "classificacao_ausente" if clf is None else ("duvida" if duvida else "sem_duvida"),
        ),
        ItemDecisao(
            REGRA_TERMO_CRITICO, n_criticos, None, _sim_nao(termo_critico, "termo_critico")
        ),
        ItemDecisao(REGRA_TOM_SEVERO, n_agressivos, None, _sim_nao(tom_severo, "tom_severo")),
        ItemDecisao(REGRA_ESCALONAMENTO, motivo, None, "escalar" if escalar else "nao_escalar"),
        ItemDecisao(REGRA_OPT_OUT, n_agressivos, None, _sim_nao(opt_out, "registrar")),
        ItemDecisao(REGRA_JURIDICO, None, None, "encaminhar" if juridico else "nao_encaminhar"),
    )
    return ResultadoEscalonamento(
        escalar=escalar,
        motivo=motivo,
        encaminhar_juridico=juridico,
        causas=causas,
        opt_out_preventivo=opt_out,
        decisoes=decisoes,
    )


def _confianca(valor: float) -> Fraction:
    return Fraction(str(valor))


def _sim_nao(condicao: bool, sim: str) -> str:
    return sim if condicao else f"sem_{sim}"


# --- Efeitos internos (N1) -------------------------------------------------------------------


class FilaJuridico(Protocol):
    """Fila do Jurídico (Req 13.10). Recebe só ``caso_id`` e o motivo, sem PII."""

    def encaminhar(self, caso_id: str, motivo: str) -> None: ...


class RegistroOptOutPreventivo(Protocol):
    """Grava o opt-out com ``origem = tom_agressivo`` (Req 23.1), por exemplo sobre
    ``olist.dados.politica_contato.registrar_opt_out``. O horário e o responsável são do adaptador.
    """

    def registrar(self, cliente_pseudo: str) -> None: ...


EmitirSinal = Callable[[Mapping[str, Any]], Any]


@dataclass(frozen=True)
class EfeitosEscalonamento:
    """O que ``aplicar_escalonamento`` fez."""

    sinal_emitido: bool
    #: Retorno do ``emitir_sinal`` (``ResultadoSinal`` do Barramento), ou ``None`` sem sinal.
    resultado_sinal: Any
    encaminhado_juridico: bool
    opt_out_registrado: bool


def montar_sinal(cliente_pseudo: str, motivo: str, caso_id: str) -> dict[str, Any]:
    """Sinal ``atendimento_recentemente_aberto`` sem os campos que o Barramento completa
    (``data_referencia``, ``versao_config`` e ``correlacao``). Só ``cliente_pseudo`` identifica o
    cliente (R-09).
    """
    return {
        "tipo": TIPO_SINAL,
        "origem": ORIGEM_SINAL,
        "destino": DESTINO_SINAL,
        "payload": {"cliente_pseudo": cliente_pseudo, "motivo": motivo, "caso_id": caso_id},
    }


def aplicar_escalonamento(
    resultado: ResultadoEscalonamento,
    *,
    cliente_pseudo: str,
    caso_id: str,
    emitir_sinal: EmitirSinal,
    fila_juridico: FilaJuridico,
    opt_out: RegistroOptOutPreventivo,
) -> EfeitosEscalonamento:
    """Aplica os efeitos internos da decisão. Caso não escalado não tem efeito nenhum.

    Ordem: opt-out, sinal, Jurídico. O opt-out vai primeiro porque protege o cliente (Property 50):
    se o sinal ou a fila do Jurídico falharem, ele já está gravado. Uma exceção de um destino
    interrompe a sequência e sobe ao chamador (o pipeline a trata como falha de etapa, sem
    estimativa, R-21). O sinal só sai quando uma causa coberta pelo Req 20.4 ocorreu
    (``MOTIVOS_SINAL``). Nada é enviado ao cliente (N3).
    """
    if not resultado.escalar or resultado.motivo is None:
        return EfeitosEscalonamento(False, None, False, False)
    if resultado.opt_out_preventivo:
        opt_out.registrar(cliente_pseudo)
    motivo_sinal = next((m for m in resultado.causas if m in MOTIVOS_SINAL), None)
    retorno = (
        None
        if motivo_sinal is None
        else emitir_sinal(montar_sinal(cliente_pseudo, motivo_sinal, caso_id))
    )
    if resultado.encaminhar_juridico:
        fila_juridico.encaminhar(caso_id, resultado.motivo)
    return EfeitosEscalonamento(
        sinal_emitido=motivo_sinal is not None,
        resultado_sinal=retorno,
        encaminhado_juridico=resultado.encaminhar_juridico,
        opt_out_registrado=resultado.opt_out_preventivo,
    )
