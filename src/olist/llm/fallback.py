"""Cadeia_Fallback, retentativas, timeouts e Texto_Padrao (Req 33.2, 33.3, 33.7, 33.9, 35.4).
Para cada perfil da cadeia, em ordem, o executor tenta até ``retentativas + 1`` vezes. Erro,
timeout e limite de taxa levam à retentativa e, esgotada esta, ao próximo perfil (Req 33.2).
Credencial recusada pelo provedor (``nao_autorizado``, HTTP 401 ou 403) vai direto ao próximo
perfil, sem retentativa: repetir a chamada com a mesma chave não muda a resposta e só gasta o
``timeout_total_ms``.
Saída que falha no esquema ou nos guardrails é descartada e segue direto ao próximo perfil, sem
retentativa (design, passo 6; Req 35.4). A soma dos tempos de todas as tentativas, mais as
esperas, nunca passa de ``timeout_total_ms`` (Req 33.3): cada tentativa recebe
``min(timeout_ms, tempo restante)``.
Quando nenhum perfil serve, o resultado traz o Texto_Padrao com ``degradado = True`` (Req 33.7).
Cada passagem de um perfil a outro e cada Degradacao_Graciosa vira um evento com origem, destino
e motivo (Req 33.9). O evento nunca leva texto de prompt, texto de saída, mensagem de exceção
nem segredo: só ids de perfil, o motivo e os nomes das regras de guardrail violadas.
O relógio e a espera são injetados. Nada aqui lê a data atual nem dorme de verdade nos testes.
O registro usa a porta ``RegistroEventos``. Cada saída descartada por esquema ou guardrail vira o
evento ``llm_saida_descartada`` com o nome das regras violadas, os tokens gastos e a latência, e a
ligação com o Log_Estruturado é ``olist.llm.registro_log`` (tarefa 8.8; Req 34.1, 2.7).
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Final, Protocol

from olist.llm.adaptador import (
    AdaptadorLLM,
    ErroProvedor,
    PerfilLLM,
    RequisicaoAdaptador,
    RespostaNormalizada,
)
from olist.llm.cofre import CofreSegredos, situacao_do_perfil
from olist.llm.guardrails import FalhaGuardrail, ResultadoValidacao

# ----------------------------------------------------------------------------------------------
# Motivos e eventos
# ----------------------------------------------------------------------------------------------

#: Motivos de falha de uma tentativa ou de um perfil.
MOTIVO_ERRO: Final = "erro"
MOTIVO_TIMEOUT: Final = "timeout"
MOTIVO_LIMITE_TAXA: Final = "limite_taxa"
#: Credencial recusada ou sem permissão (401, 403). Sem retentativa (tarefa 23.2).
MOTIVO_NAO_AUTORIZADO: Final = "nao_autorizado"
MOTIVO_SAIDA_INVALIDA: Final = "saida_invalida"
MOTIVO_INDISPONIVEL: Final = "perfil_indisponivel"
#: Motivos que só aparecem na Degradacao_Graciosa.
MOTIVO_TEMPO_ESGOTADO: Final = "tempo_total_esgotado"
MOTIVO_CADEIA_VAZIA: Final = "cadeia_vazia"
MOTIVO_ORCAMENTO: Final = "orcamento_atingido"
MOTIVO_IA_DESABILITADA: Final = "ia_desabilitada"
#: Fluxo ``dado_sensivel`` sem nenhum Perfil_Local na cadeia (Req 35.5, 35.6).
MOTIVO_SEM_PERFIL_LOCAL: Final = "sem_perfil_local"
#: Contexto acima de ``max_contexto_tokens`` (Req 35.1).
MOTIVO_CONTEXTO_EXCEDIDO: Final = "contexto_excedido"

EVENTO_FALLBACK: Final = "llm_fallback"
EVENTO_DEGRADACAO: Final = "llm_degradacao"
#: Saída reprovada pelo esquema ou pelos guardrails e descartada (comportamento fora do esperado,
#: Req 2.7). Leva só o nome das regras violadas, nunca o texto descartado.
EVENTO_SAIDA_DESCARTADA: Final = "llm_saida_descartada"

#: ``destino`` da Degradacao_Graciosa.
DESTINO_TEXTO_PADRAO: Final = "texto_padrao"
#: ``origem`` quando nenhum perfil chegou a ser tentado.
ORIGEM_NENHUMA: Final = "nenhum"


@dataclass(frozen=True)
class EventoLLM:
    """Evento do Gateway_LLM para o Log_Estruturado (Req 33.9, 34.1).
    Os nomes dos campos seguem as colunas de ``EntradaLog`` (``evento``, ``agente``,
    ``subagente``, ``correlacao``, ``modelo``, ``detalhes``). ``olist.llm.registro_log`` converte
    para ``EntradaLog``, acrescentando ``id`` e ``ts``. Este módulo não importa o Log_Estruturado.
    ``prompt_ref`` é só a referência ``{"id", "versao"}`` do prompt, nunca o texto (Req 34.1).
    """

    evento: str
    agente: str | None = None
    subagente: str | None = None
    correlacao: str | None = None
    detalhes: Mapping[str, Any] = field(default_factory=dict)
    modelo: str | None = None
    prompt_ref: Mapping[str, Any] | None = None


class RegistroEventos(Protocol):
    """Porta mínima do log. ``anexar`` só acrescenta, como o repositório do Log_Estruturado."""

    def anexar(self, evento: EventoLLM) -> None: ...


class RegistroNulo:
    """Registro que descarta tudo. Útil quando o chamador não quer log."""

    def anexar(self, evento: EventoLLM) -> None:
        return None


# ----------------------------------------------------------------------------------------------
# Configuração e cadeia
# ----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ParametrosCadeia:
    """Parâmetros de retentativa e tempo, da configuração efetiva (``llm.*``, Req 33.2, 33.3)."""

    retentativas: int = 1
    timeout_ms: int = 1500
    timeout_total_ms: int = 2000
    #: Espera entre tentativas do mesmo perfil. Zero por padrão: a configuração não a define.
    espera_retentativa_ms: int = 0

    def __post_init__(self) -> None:
        if self.retentativas < 0 or self.espera_retentativa_ms < 0:
            raise ValueError("retentativas e espera não podem ser negativas")
        if self.timeout_ms < 1 or self.timeout_total_ms < 1:
            raise ValueError("timeouts precisam ser positivos")

    @classmethod
    def de_valores(cls, valores: Mapping[str, Any]) -> ParametrosCadeia:
        """Extrai de ``ConfiguracaoEfetiva.valores`` o bloco ``llm``."""
        llm = valores.get("llm") or {}
        return cls(
            retentativas=int(llm.get("retentativas", 1)),
            timeout_ms=int(llm.get("timeout_ms", 1500)),
            timeout_total_ms=int(llm.get("timeout_total_ms", 2000)),
        )


@dataclass(frozen=True)
class ElementoCadeia:
    """Um perfil da cadeia com o adaptador que o atende.
    ``disponivel`` é falso quando o segredo falta (Req 32.6) ou não há adaptador do provedor.
    Perfil indisponível não recebe tentativa: conta como falha e a cadeia segue.
    """

    perfil: PerfilLLM
    adaptador: AdaptadorLLM | None
    disponivel: bool = True


def montar_cadeia(
    ativo: str,
    fallback: Iterable[str],
    perfis: Mapping[str, PerfilLLM],
    adaptadores: Mapping[str, AdaptadorLLM],
    cofre: CofreSegredos,
    *,
    somente_locais: bool = False,
) -> list[ElementoCadeia]:
    """Perfil ativo seguido de ``llm.fallback``, sem repetição (Req 33.1).
    ``somente_locais`` filtra a cadeia para Perfis_Locais (fluxo ``dado_sensivel``, Req 35.5).
    Id desconhecido levanta ``KeyError`` com o id: a configuração validada não o permite.
    """
    ids = list(dict.fromkeys([ativo, *fallback]))
    cadeia: list[ElementoCadeia] = []
    for pid in ids:
        perfil = perfis[pid]
        if somente_locais and not perfil.local:
            continue
        adaptador = adaptadores.get(perfil.provedor)
        pronto = adaptador is not None and situacao_do_perfil(perfil, cofre).disponivel
        cadeia.append(ElementoCadeia(perfil, adaptador, pronto))
    return cadeia


# ----------------------------------------------------------------------------------------------
# Resultado
# ----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Tentativa:
    """Uma tentativa de chamada. Sem texto de prompt nem de saída.

    Os tokens só existem quando o provedor respondeu, aceita ou descartada: é o que o
    Orcamento_LLM soma (Req 34.2).
    """

    perfil: str
    numero: int
    sucesso: bool
    motivo: str | None
    duracao_ms: int
    tokens_entrada: int = 0
    tokens_saida: int = 0


@dataclass(frozen=True)
class ResultadoCadeia:
    """Resultado da cadeia: saída aceita ou Texto_Padrao com ``degradado`` (Req 33.7, 33.10)."""

    texto: str
    degradado: bool
    perfil_usado: str | None = None
    #: Verdadeiro quando o perfil usado não é o primeiro da cadeia (Req 33.6).
    fallback: bool = False
    resposta: RespostaNormalizada | None = None
    validacao: ResultadoValidacao | None = None
    motivo_degradacao: str | None = None
    tempo_total_ms: int = 0
    tentativas: tuple[Tentativa, ...] = ()
    eventos: tuple[EventoLLM, ...] = ()

    @property
    def texto_padrao(self) -> bool:
        """Indica "texto padrão, sem IA" (Req 33.8)."""
        return self.degradado


Validador = Callable[[RespostaNormalizada], ResultadoValidacao]


def _aceita_qualquer_texto(resposta: RespostaNormalizada) -> ResultadoValidacao:
    return ResultadoValidacao(True, saida=resposta.texto)


def _ms(segundos: float) -> int:
    return max(int(segundos * 1000), 0)


# ----------------------------------------------------------------------------------------------
# Executor
# ----------------------------------------------------------------------------------------------


class ExecutorCadeia:
    """Percorre a Cadeia_Fallback de uma chamada (Req 33.2, 33.3, 33.7, 33.9, 35.4)."""

    def __init__(
        self,
        registro: RegistroEventos | None = None,
        *,
        relogio: Callable[[], float] = time.monotonic,
        esperar: Callable[[float], None] = time.sleep,
    ) -> None:
        """``relogio`` devolve segundos monotônicos e ``esperar`` recebe segundos.
        Os testes injetam os dois, então nenhuma espera é real.
        """
        self._registro: RegistroEventos = registro or RegistroNulo()
        self._relogio = relogio
        self._esperar = esperar

    # -- API -----------------------------------------------------------------------------------

    def executar(
        self,
        cadeia: Sequence[ElementoCadeia],
        requisicao: RequisicaoAdaptador,
        parametros: ParametrosCadeia,
        texto_padrao: str,
        *,
        validar: Validador = _aceita_qualquer_texto,
        agente: str | None = None,
        correlacao: str | None = None,
    ) -> ResultadoCadeia:
        """Tenta cada perfil e devolve a primeira saída válida, ou o Texto_Padrao."""
        estado = _Estado(
            agente=agente,
            subagente=requisicao.subagente_id,
            correlacao=correlacao,
        )
        if not cadeia:
            return self._degradar(estado, ORIGEM_NENHUMA, MOTIVO_CADEIA_VAZIA, texto_padrao)
        for indice, elemento in enumerate(cadeia):
            motivo, resultado = self._tentar_perfil(
                elemento, indice, requisicao, parametros, validar, estado
            )
            if resultado is not None:
                return self._sucesso(estado, indice, elemento, resultado)
            if motivo == MOTIVO_TEMPO_ESGOTADO:
                return self._degradar(estado, elemento.perfil.id, motivo, texto_padrao)
            proximo = cadeia[indice + 1] if indice + 1 < len(cadeia) else None
            if proximo is None:
                return self._degradar(estado, elemento.perfil.id, motivo, texto_padrao)
            self._emitir(
                estado,
                EVENTO_FALLBACK,
                {"origem": elemento.perfil.id, "destino": proximo.perfil.id, "motivo": motivo},
                regras=estado.regras_ultimo_perfil,
            )
        raise AssertionError("inalcançável")  # pragma: no cover

    def degradar(
        self,
        motivo: str,
        texto_padrao: str,
        *,
        origem: str = ORIGEM_NENHUMA,
        agente: str | None = None,
        subagente: str | None = None,
        correlacao: str | None = None,
    ) -> ResultadoCadeia:
        """Degradacao_Graciosa sem chamada: orçamento atingido ou ``ia_habilitada`` falso."""
        estado = _Estado(agente=agente, subagente=subagente, correlacao=correlacao)
        return self._degradar(estado, origem, motivo, texto_padrao)

    # -- Internos ------------------------------------------------------------------------------

    def _tentar_perfil(
        self,
        elemento: ElementoCadeia,
        indice: int,
        base: RequisicaoAdaptador,
        parametros: ParametrosCadeia,
        validar: Validador,
        estado: _Estado,
    ) -> tuple[str, _Aceita | None]:
        """Devolve ``(motivo, None)`` se o perfil falhou ou ``("", aceita)`` se serviu."""
        perfil = elemento.perfil
        estado.regras_ultimo_perfil = ()
        if not elemento.disponivel or elemento.adaptador is None:
            return MOTIVO_INDISPONIVEL, None
        motivo = MOTIVO_ERRO
        for numero in range(1, parametros.retentativas + 2):
            restante = parametros.timeout_total_ms - estado.gasto_ms
            if restante <= 0:
                return MOTIVO_TEMPO_ESGOTADO, None
            if numero > 1 and parametros.espera_retentativa_ms:
                espera = min(parametros.espera_retentativa_ms, restante)
                self._esperar(espera / 1000)
                estado.gasto_ms += espera
                restante = parametros.timeout_total_ms - estado.gasto_ms
                if restante <= 0:
                    return MOTIVO_TEMPO_ESGOTADO, None
            limite = min(parametros.timeout_ms, restante)
            chamada = replace(base, timeout_ms=limite)
            resposta, motivo, duracao = self._chamar(elemento.adaptador, perfil, chamada, limite)
            estado.gasto_ms += duracao
            if resposta is not None:
                if resposta.motivo_termino == "filtro":
                    validacao = ResultadoValidacao(False)
                else:
                    validacao = self._validar_sem_propagar(validar, resposta)
                tokens = (resposta.tokens_entrada, resposta.tokens_saida)
                if validacao.aprovado:
                    estado.tentativas.append(
                        Tentativa(perfil.id, numero, True, None, duracao, *tokens)
                    )
                    return "", _Aceita(resposta, validacao, indice)
                # Saída inválida: descarta e passa ao próximo perfil, sem retentativa.
                estado.regras_ultimo_perfil = validacao.regras
                estado.tentativas.append(
                    Tentativa(perfil.id, numero, False, MOTIVO_SAIDA_INVALIDA, duracao, *tokens)
                )
                self._emitir_descarte(estado, perfil, base, resposta, validacao, numero, duracao)
                return MOTIVO_SAIDA_INVALIDA, None
            estado.tentativas.append(Tentativa(perfil.id, numero, False, motivo, duracao))
            if motivo == MOTIVO_NAO_AUTORIZADO:
                # A mesma chave seria recusada de novo: passa ao próximo perfil já.
                return motivo, None
        return motivo, None

    @staticmethod
    def _validar_sem_propagar(
        validar: Validador, resposta: RespostaNormalizada
    ) -> ResultadoValidacao:
        """Exceção do validador vira saída inválida e a cadeia segue (achado 24).

        A mensagem da exceção pode conter o texto da saída, então ela é descartada.
        """
        try:
            return validar(resposta)
        except Exception:
            return ResultadoValidacao(
                False, (FalhaGuardrail(MOTIVO_SAIDA_INVALIDA, "(validador)"),)
            )

    def _chamar(
        self,
        adaptador: AdaptadorLLM,
        perfil: PerfilLLM,
        chamada: RequisicaoAdaptador,
        limite_ms: int,
    ) -> tuple[RespostaNormalizada | None, str, int]:
        """Uma tentativa. Devolve ``(resposta, motivo_da_falha, duração_ms)``."""
        inicio = self._relogio()
        try:
            resposta = adaptador.chamar(perfil, chamada)
        except ErroProvedor as erro:
            duracao = max(_ms(self._relogio() - inicio), erro.duracao_ms)
            if erro.motivo == MOTIVO_TIMEOUT or duracao > limite_ms:
                # Quem passou do limite é timeout, e a tentativa custa no máximo o limite.
                return None, MOTIVO_TIMEOUT, limite_ms
            return None, erro.motivo, duracao
        except Exception:
            # Bug do adaptador: a mensagem pode trazer dado sensível, então não é guardada.
            return None, MOTIVO_ERRO, min(_ms(self._relogio() - inicio), limite_ms)
        duracao = max(_ms(self._relogio() - inicio), resposta.latencia_ms)
        if duracao > limite_ms:
            return None, MOTIVO_TIMEOUT, limite_ms
        if resposta.motivo_termino == "erro":
            return None, MOTIVO_ERRO, duracao
        return resposta, "", duracao

    def _emitir_descarte(
        self,
        estado: _Estado,
        perfil: PerfilLLM,
        base: RequisicaoAdaptador,
        resposta: RespostaNormalizada,
        validacao: ResultadoValidacao,
        numero: int,
        duracao: int,
    ) -> None:
        """Registra a saída descartada (Req 2.7). Sem o texto: só metadados e nomes de regra."""
        detalhes: dict[str, Any] = {
            "perfil": perfil.id,
            "provedor": perfil.provedor,
            "motivo": MOTIVO_SAIDA_INVALIDA,
            "regras": list(validacao.regras),
            "motivo_termino": resposta.motivo_termino,
            "tentativa": numero,
            "latencia_ms": duracao,
            "tokens_entrada": resposta.tokens_entrada,
            "tokens_saida": resposta.tokens_saida,
        }
        evento = EventoLLM(
            EVENTO_SAIDA_DESCARTADA,
            estado.agente,
            estado.subagente,
            estado.correlacao,
            detalhes,
            modelo=perfil.modelo,
            prompt_ref={"id": base.prompt_id, "versao": base.prompt_versao},
        )
        estado.eventos.append(evento)
        self._registro.anexar(evento)

    def _sucesso(
        self, estado: _Estado, indice: int, elemento: ElementoCadeia, aceita: _Aceita
    ) -> ResultadoCadeia:
        return ResultadoCadeia(
            texto=aceita.resposta.texto,
            degradado=False,
            perfil_usado=elemento.perfil.id,
            fallback=indice > 0,
            resposta=aceita.resposta,
            validacao=aceita.validacao,
            tempo_total_ms=estado.gasto_ms,
            tentativas=tuple(estado.tentativas),
            eventos=tuple(estado.eventos),
        )

    def _degradar(
        self, estado: _Estado, origem: str, motivo: str, texto_padrao: str
    ) -> ResultadoCadeia:
        self._emitir(
            estado,
            EVENTO_DEGRADACAO,
            {"origem": origem, "destino": DESTINO_TEXTO_PADRAO, "motivo": motivo},
            regras=estado.regras_ultimo_perfil,
        )
        return ResultadoCadeia(
            texto=texto_padrao,
            degradado=True,
            motivo_degradacao=motivo,
            tempo_total_ms=estado.gasto_ms,
            tentativas=tuple(estado.tentativas),
            eventos=tuple(estado.eventos),
        )

    def _emitir(
        self,
        estado: _Estado,
        tipo: str,
        detalhes: dict[str, Any],
        *,
        regras: tuple[str, ...] = (),
    ) -> None:
        if detalhes["motivo"] == MOTIVO_SAIDA_INVALIDA and regras:
            detalhes["regras"] = list(regras)
        evento = EventoLLM(tipo, estado.agente, estado.subagente, estado.correlacao, detalhes)
        estado.eventos.append(evento)
        self._registro.anexar(evento)


@dataclass
class _Estado:
    """Estado mutável de uma chamada: tempo gasto, tentativas e eventos."""

    agente: str | None
    subagente: str | None
    correlacao: str | None
    gasto_ms: int = 0
    regras_ultimo_perfil: tuple[str, ...] = ()
    tentativas: list[Tentativa] = field(default_factory=list)
    eventos: list[EventoLLM] = field(default_factory=list)


@dataclass(frozen=True)
class _Aceita:
    resposta: RespostaNormalizada
    validacao: ResultadoValidacao
    indice: int
