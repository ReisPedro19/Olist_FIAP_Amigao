"""Gateway_LLM: ponto único de chamada a LLM (Req 31, 2.2).

Algoritmo de ``completar`` (design, "Gateway_LLM"), no que esta versão cobre:

* tarefa fora da lista de linguagem é rejeitada (Req 2.2);
* fluxo ``dado_sensivel`` filtra a cadeia para Perfis_Locais por ``montar_cadeia(...,
  somente_locais=True)``. Sem Perfil_Local o resultado é a Degradacao_Graciosa com o motivo
  ``sem_perfil_local``, nunca uma chamada a perfil externo (Req 35.1, 35.5, 35.6, 11.12);
* contexto acima de ``max_contexto_tokens`` não é enviado a provedor algum: cortar o contexto
  estruturado apagaria números, então o resultado é a Degradacao_Graciosa com o motivo
  ``contexto_excedido`` (Req 35.1);
* a cadeia, as retentativas e os timeouts ficam no ``ExecutorCadeia`` (Req 33), e cada saída passa
  pelo esquema do subagente e pelos guardrails antes de ser aceita (Req 35.2, 35.3, 35.7).

* ``ia_habilitada`` falso (passo 1) devolve a Degradacao_Graciosa sem chamar provedor (Req 47.7);
* com o Modo_Simulado ligado (``modo_simulado``, lido a cada chamada da Configuracao_Global), a
  cadeia só tem perfis do provedor ``simulado``: os da cadeia configurada ou, se ela não tem
  nenhum, os do catálogo. Nenhum adaptador real é chamado (Req 36.1, 36.7). Perfil inativo no
  Console_Admin (``perfil_ativo``) sai da cadeia (Req 34.6, 47.10). Cadeia vazia degrada com
  ``cadeia_vazia``, sem chamada;
* o prompt tem instrução de sistema fixa e versionada e o texto de terceiro em bloco delimitado e
  marcado como dado, com identificador novo por chamada (Req 47.2, 47.12).

* o Orcamento_LLM atingido (passo 2) devolve a Degradacao_Graciosa com o motivo
  ``orcamento_atingido``, e os tokens de cada resposta, aceita ou descartada, entram no consumo do
  agente (Req 34.2, 34.3, 34.4);
* o log (passo 8) recebe um evento ``llm_chamada`` por chamada concluída, com provedor, modelo,
  versão do prompt, latência, tokens e a Data_Referencia da requisição (Req 34.1, 34.7), e um
  ``llm_saida_descartada`` por saída reprovada, com o nome das regras violadas (Req 2.7). Texto
  de prompt, de cliente e de resposta nunca vão ao log;
* toda saída aceita de texto (tarefa diferente de ``classificar``) recebe ``rascunho_id`` e versão
  (Req 2.7). Com ``rascunho_id`` na requisição a saída é a versão seguinte do mesmo rascunho.
O Gateway não calcula número de negócio: os números vêm do contexto estruturado (SQL e REGRA).
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any, Final

from olist.llm.adaptador import (
    AdaptadorLLM,
    PerfilLLM,
    RequisicaoAdaptador,
    RespostaNormalizada,
    Tarefa,
    validar_tarefa,
)
from olist.llm.cofre import CofreLLM, CofreSegredos
from olist.llm.delimitacao import (
    INSTRUCAO_ID,
    INSTRUCAO_VERSAO,
    FonteAleatoria,
    FonteIdentificador,
    montar_prompt,
)
from olist.llm.fallback import (
    MOTIVO_CONTEXTO_EXCEDIDO,
    MOTIVO_IA_DESABILITADA,
    MOTIVO_ORCAMENTO,
    MOTIVO_SEM_PERFIL_LOCAL,
    EventoLLM,
    ExecutorCadeia,
    ParametrosCadeia,
    RegistroEventos,
    RegistroNulo,
    ResultadoCadeia,
    montar_cadeia,
)
from olist.llm.fallback import (
    MOTIVO_SAIDA_INVALIDA as MOTIVO_SAIDA_INVALIDA,  # reexportado: o chat decide a mensagem
)
from olist.llm.guardrails import (
    ApoioMonetario as ApoioMonetario,
)
from olist.llm.guardrails import (
    ConfigGuardrails as ConfigGuardrails,
)
from olist.llm.guardrails import (
    ConteudoProibido as ConteudoProibido,
)
from olist.llm.guardrails import (
    GuardaPreco as GuardaPreco,
)
from olist.llm.guardrails import (
    ResultadoValidacao,
    validar_saida,
)
from olist.llm.guardrails import (
    contar_frases as contar_frases,
)
from olist.llm.guardrails import (
    normalizar as normalizar,  # reexportado: o S6 da Reativação compara no texto normalizado
)
from olist.llm.guardrails import (
    validar_texto as validar_texto,
)
from olist.llm.orcamento import ConfigOrcamento, OrcamentoLLM
from olist.llm.rascunhos import Rascunho, VersionadorRascunhos, validar_rascunho_id

TEXTO_PADRAO_GENERICO: Final = "Os números foram calculados. Este resumo é um texto padrão, sem IA."

#: Classificações de fluxo da configuração (``llm.classificacao_dado``, Req 35.5).
CLASSIFICACAO_NORMAL: Final = "normal"
CLASSIFICACAO_SENSIVEL: Final = "dado_sensivel"
CLASSIFICACOES_DADO: Final = (CLASSIFICACAO_NORMAL, CLASSIFICACAO_SENSIVEL)
#: Evento de uma chamada concluída, com o que o critério 34.1 manda registrar.
EVENTO_CHAMADA: Final = "llm_chamada"
#: Tarefas cuja saída é um texto para revisão humana e, por isso, um rascunho (Req 2.7). A saída
#: de ``classificar`` é um rótulo, não um texto.
TAREFAS_SEM_RASCUNHO: Final = ("classificar",)

#: Provedor do adaptador sem rede (Modo_Simulado, Req 36.1).
PROVEDOR_SIMULADO: Final = "simulado"


def estimar_tokens(texto: str) -> int:
    """Estimativa de 1 token a cada 4 caracteres, a mesma do Modo_Simulado.

    Serve ao limite ``max_contexto_tokens``. Para texto em português é uma estimativa
    conservadora, e o Gateway não conhece o tokenizador de cada provedor.
    """
    return math.ceil(len(texto) / 4)


class PerfilNaoConfigurado(LookupError):
    """O perfil pedido pela configuração não existe em ``perfis_llm`` (Req 31.3)."""


@dataclass(frozen=True)
class ConfigLLM:
    """Parte da configuração efetiva que o Gateway usa (Req 28.3, 29.8).

    Não importa ``nucleo``: o chamador entrega os valores resolvidos (``ConfiguracaoEfetiva
    .valores``) e os perfis, e ``de_valores`` extrai o que interessa.

    ``classificacao_dado`` vem de ``llm.classificacao_dado`` do agente ou subagente: um valor
    desconhecido é erro, para que um erro de digitação nunca deixe um fluxo sensível passar por
    perfil externo. ``max_contexto_tokens`` ``None`` significa sem limite (Req 35.1).
    """

    perfil: str
    perfis: Mapping[str, PerfilLLM]
    fallback: tuple[str, ...] = ()
    temperatura: float = 0.2
    max_tokens: int = 400
    timeout_ms: int = 1500
    timeout_total_ms: int = 2000
    retentativas: int = 1
    texto_padrao: str = TEXTO_PADRAO_GENERICO
    classificacao_dado: str = CLASSIFICACAO_NORMAL
    max_contexto_tokens: int | None = None
    ia_habilitada: bool = True
    guardrails: ConfigGuardrails = field(default_factory=ConfigGuardrails)
    #: ``orcamento_llm`` do agente. ``None`` significa sem limite (Req 34.2).
    orcamento: ConfigOrcamento | None = None

    def __post_init__(self) -> None:
        if self.classificacao_dado not in CLASSIFICACOES_DADO:
            raise ValueError(f"classificacao_dado desconhecida: {self.classificacao_dado!r}")
        if self.max_contexto_tokens is not None and self.max_contexto_tokens < 1:
            raise ValueError("max_contexto_tokens precisa ser positivo")

    @property
    def dado_sensivel(self) -> bool:
        """Fluxo que só aceita Perfis_Locais (Req 35.5)."""
        return self.classificacao_dado == CLASSIFICACAO_SENSIVEL

    def perfil_ativo(self) -> PerfilLLM:
        try:
            return self.perfis[self.perfil]
        except KeyError:
            raise PerfilNaoConfigurado(self.perfil) from None

    def parametros_da_cadeia(self) -> ParametrosCadeia:
        return ParametrosCadeia(
            retentativas=self.retentativas,
            timeout_ms=self.timeout_ms,
            timeout_total_ms=self.timeout_total_ms,
        )

    @classmethod
    def de_valores(
        cls,
        valores: Mapping[str, Any],
        perfis: Mapping[str, Mapping[str, Any]],
        termos_proibidos: tuple[str, ...] = (),
    ) -> ConfigLLM:
        llm = valores.get("llm") or {}
        limite = valores.get("max_contexto_tokens")
        habilitada = valores.get("ia_habilitada", True)
        if not isinstance(habilitada, bool):
            raise ValueError("ia_habilitada precisa ser verdadeiro ou falso")
        return cls(
            perfil=str(llm["perfil"]),
            perfis={pid: PerfilLLM.de_documento(doc) for pid, doc in perfis.items()},
            fallback=tuple(str(pid) for pid in llm.get("fallback") or ()),
            temperatura=float(llm.get("temperatura", 0.2)),
            max_tokens=int(llm.get("max_tokens", 400)),
            timeout_ms=int(llm.get("timeout_ms", 1500)),
            timeout_total_ms=int(llm.get("timeout_total_ms", 2000)),
            retentativas=int(llm.get("retentativas", 1)),
            texto_padrao=str(valores.get("texto_padrao") or TEXTO_PADRAO_GENERICO),
            classificacao_dado=str(llm.get("classificacao_dado", CLASSIFICACAO_NORMAL)),
            max_contexto_tokens=None if limite is None else int(limite),
            ia_habilitada=habilitada,
            guardrails=ConfigGuardrails.de_configuracao(
                valores.get("guardrails") or {},
                valores.get("limites") or {},
                termos_proibidos,
            ),
            orcamento=ConfigOrcamento.de_valores(valores),
        )


@dataclass(frozen=True)
class RequisicaoLLM:
    """Pedido de um Subagente_IA ao Gateway (contexto já estruturado e mascarado)."""

    agente_id: str
    subagente_id: str
    tarefa: str
    contexto: Mapping[str, Any]
    data_referencia: date
    esquema_saida: Mapping[str, Any] | None = field(default=None, repr=False)
    #: Esquemas auxiliares por ``$id`` para resolver ``$ref`` do esquema de saída.
    recursos_esquema: Mapping[str, Mapping[str, Any]] = field(default_factory=dict, repr=False)
    #: Texto de cliente, seller ou chat por nome do campo. Vai ao prompt só em bloco de dado.
    textos_terceiros: Mapping[str, str] = field(default_factory=dict, repr=False)
    #: Campos numéricos da saída que o subagente deixa o modelo produzir (nome da folha), como
    #: ``confianca_clf``. Todo outro número da saída precisa existir em ``contexto`` (Req 2.4).
    campos_numericos_livres: tuple[str, ...] = ()
    #: Identificador da execução, para reconstituir a chamada no Log_Estruturado (Req 22.8).
    correlacao: str | None = None
    #: Rascunho que esta chamada reescreve. Ausente, a saída aceita abre um rascunho novo.
    rascunho_id: str | None = None
    #: O contexto ou ``textos_terceiros`` traz texto de cliente (avaliação, mensagem). Com ``True``,
    #: o Gateway só segue se a configuração for ``dado_sensivel`` (Req 11.12, 35.5).
    contem_texto_de_cliente: bool = False
    #: Prompt versionado do subagente (``prompts/<id>/v<n>.md``). Os três campos andam juntos:
    #: ``instrucoes`` é o texto que segue a instrução de sistema fixa, e ``prompt_id`` e
    #: ``prompt_versao`` vão ao adaptador, ao hash do Modo_Simulado e ao log (Req 34.1, 36.2).
    #: Ausentes, vale a instrução de sistema sozinha.
    prompt_id: str | None = None
    prompt_versao: int | None = None
    instrucoes: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if (self.prompt_id is None) != (self.prompt_versao is None):
            raise ValueError("prompt_id e prompt_versao devem vir juntos")
        if self.instrucoes is not None and self.prompt_id is None:
            raise ValueError("instrucoes exige prompt_id e prompt_versao")


@dataclass(frozen=True)
class RespostaLLM:
    """Resultado de ``completar`` com o que o Card precisa (Req 33.10).

    Com ``degradado`` verdadeiro, ``texto`` é o Texto_Padrao, ``perfil_usado`` e ``resposta`` são
    ``None`` e ``motivo_degradacao`` diz por quê. ``saida`` é a saída já convertida de JSON.
    """

    texto: str
    perfil_usado: str | None
    resposta: RespostaNormalizada | None
    degradado: bool = False
    fallback: bool = False
    motivo_degradacao: str | None = None
    saida: Any = None
    eventos: tuple[EventoLLM, ...] = ()
    #: ``rascunho_id`` e versão da saída aceita. ``None`` na degradação e em ``classificar``.
    rascunho: Rascunho | None = None

    @property
    def texto_padrao(self) -> bool:
        """Indica "texto padrão, sem IA" (Req 33.8)."""
        return self.degradado


def entrada_canonica(req: RequisicaoLLM) -> str:
    """Texto estável que identifica a chamada: subagente, tarefa e contexto estruturado.

    O Modo_Simulado deriva a saída daqui (Req 36.2). Chaves ordenadas, então a mesma entrada
    gera o mesmo texto em qualquer ordem de montagem do contexto.
    """
    campos: dict[str, Any] = {
        "subagente": req.subagente_id,
        "tarefa": req.tarefa,
        "contexto": req.contexto,
    }
    if req.textos_terceiros:
        campos["textos"] = dict(req.textos_terceiros)
    return json.dumps(
        campos,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    )


class GatewayLLM:
    """Resolve a cadeia pela configuração e chama os adaptadores dos provedores (Req 31.3)."""

    def __init__(
        self,
        adaptadores: Mapping[str, AdaptadorLLM],
        *,
        cofre: CofreSegredos | None = None,
        executor: ExecutorCadeia | None = None,
        fonte_id: FonteIdentificador | None = None,
        registro: RegistroEventos | None = None,
        orcamento: OrcamentoLLM | None = None,
        rascunhos: VersionadorRascunhos | None = None,
        modo_simulado: Callable[[], bool] | None = None,
        perfil_ativo: Callable[[str], bool] | None = None,
    ) -> None:
        """``registro`` recebe os eventos do Gateway e, por padrão, os do executor e do orçamento.

        Quem injeta um ``executor`` ou um ``orcamento`` próprio liga neles o mesmo registro.

        ``modo_simulado`` e ``perfil_ativo`` são consultados a cada chamada, então a Recarga_Quente
        e a ativação no Console_Admin valem na chamada seguinte. Sem eles (Gateways de teste com
        só o adaptador simulado), a cadeia é a configurada. A raiz de composição passa os dois.
        """
        self._adaptadores = dict(adaptadores)
        self._cofre: CofreSegredos = CofreLLM(cofre)
        self._registro: RegistroEventos = registro or RegistroNulo()
        self._executor = executor or ExecutorCadeia(self._registro)
        self._orcamento = orcamento or OrcamentoLLM(registro=self._registro)
        self._rascunhos = rascunhos or VersionadorRascunhos()
        self._fonte_id: FonteIdentificador = fonte_id or FonteAleatoria()
        self._modo_simulado = modo_simulado
        self._perfil_ativo = perfil_ativo

    def completar(self, req: RequisicaoLLM, config: ConfigLLM) -> RespostaLLM:
        tarefa: Tarefa = validar_tarefa(req.tarefa)
        validar_rascunho_id(req.rascunho_id)
        # Passo 0: texto de cliente sem ``dado_sensivel`` é configuração errada. Falha fechada,
        # antes de qualquer perfil, e o evento não leva o texto (Req 11.12, 35.5).
        if req.contem_texto_de_cliente and not config.dado_sensivel:
            return self._degradar(req, config, MOTIVO_SEM_PERFIL_LOCAL)
        # Passo 1: interruptor global ``ia_habilitada`` (Req 47.7).
        if not config.ia_habilitada:
            return self._degradar(req, config, MOTIVO_IA_DESABILITADA)
        # Passo 2: Orcamento_LLM atingido interrompe as chamadas do agente (Req 34.3).
        if self._orcamento.atingido(req.agente_id, config.orcamento, req.data_referencia):
            return self._degradar(req, config, MOTIVO_ORCAMENTO)
        config.perfil_ativo()

        # Passo 3: fluxo dado_sensivel só usa Perfis_Locais (Req 35.5, 35.6, 11.12).
        # Modo_Simulado e perfis inativos decidem quem entra na cadeia (Req 36.1, 34.6).
        ids = self._ids_da_cadeia(config)
        cadeia = (
            montar_cadeia(
                ids[0],
                ids[1:],
                config.perfis,
                self._adaptadores,
                self._cofre,
                somente_locais=config.dado_sensivel,
            )
            if ids
            else []
        )
        if config.dado_sensivel and ids and not cadeia:
            return self._degradar(req, config, MOTIVO_SEM_PERFIL_LOCAL)

        # Req 35.1: o contexto estruturado não é cortado, porque cortar apaga números.
        entrada = entrada_canonica(req)
        limite = config.max_contexto_tokens
        if limite is not None and estimar_tokens(entrada) > limite:
            return self._degradar(req, config, MOTIVO_CONTEXTO_EXCEDIDO)

        prompt_sistema, prompt_usuario = montar_prompt(
            tarefa=tarefa,
            contexto=req.contexto,
            textos_terceiros=req.textos_terceiros,
            identificador=self._fonte_id.novo(),
            instrucoes=req.instrucoes,
        )
        prompt_id = INSTRUCAO_ID if req.prompt_id is None else req.prompt_id
        prompt_versao = INSTRUCAO_VERSAO if req.prompt_versao is None else req.prompt_versao
        chamada = RequisicaoAdaptador(
            subagente_id=req.subagente_id,
            tarefa=tarefa,
            prompt_sistema=prompt_sistema,
            prompt_usuario=prompt_usuario,
            prompt_id=prompt_id,
            prompt_versao=prompt_versao,
            entrada=entrada,
            data_referencia=req.data_referencia,
            temperatura=config.temperatura,
            max_tokens=config.max_tokens,
            timeout_ms=config.timeout_ms,
            esquema_saida=req.esquema_saida,
            recursos_esquema=req.recursos_esquema,
            contexto=req.contexto,
        )

        guardrails = replace(
            config.guardrails,
            instrucoes_protegidas=req.instrucoes or config.guardrails.instrucoes_protegidas,
            campos_numericos_livres=(
                *config.guardrails.campos_numericos_livres,
                *req.campos_numericos_livres,
            ),
        )

        def validar(resposta: RespostaNormalizada) -> ResultadoValidacao:
            return validar_saida(
                resposta.texto,
                esquema=req.esquema_saida,
                entrada=req.contexto,
                config=guardrails,
                recursos_esquema=req.recursos_esquema,
            )

        resultado = self._executor.executar(
            cadeia,
            chamada,
            config.parametros_da_cadeia(),
            config.texto_padrao,
            validar=validar,
            agente=req.agente_id,
            correlacao=req.correlacao,
        )
        # Passo 8: log da chamada, rascunho versionado e consumo do orçamento (Req 34.1, 2.7).
        perfis = {perfil.id: perfil for perfil in config.perfis.values()}
        rascunho: Rascunho | None = None
        eventos = resultado.eventos
        if not resultado.degradado:
            if tarefa not in TAREFAS_SEM_RASCUNHO:
                rascunho = self._rascunhos.registrar(req.rascunho_id)
            eventos = (*eventos, self._registrar_chamada(req, resultado, perfis, rascunho))
        self._registrar_consumo(req, config, resultado, perfis)
        return _resposta(resultado, rascunho, eventos)

    def _ids_da_cadeia(self, config: ConfigLLM) -> list[str]:
        """Ids da cadeia: perfil e ``llm.fallback``, sem inativos e, no Modo_Simulado, só simulados.

        No Modo_Simulado, se a cadeia configurada não tem perfil simulado ativo, valem os
        perfis simulados ativos do catálogo, na ordem dele. Nunca entra perfil real (Req 36.1).
        """
        ativo = self._perfil_ativo
        ids = [
            pid
            for pid in dict.fromkeys([config.perfil, *config.fallback])
            if ativo is None or ativo(pid)
        ]
        if self._modo_simulado is None or not self._modo_simulado():
            return ids
        simulados = [pid for pid in ids if config.perfis[pid].provedor == PROVEDOR_SIMULADO]
        if simulados:
            return simulados
        return [
            pid
            for pid, perfil in config.perfis.items()
            if perfil.provedor == PROVEDOR_SIMULADO and (ativo is None or ativo(pid))
        ]

    def _registrar_chamada(
        self,
        req: RequisicaoLLM,
        resultado: ResultadoCadeia,
        perfis: Mapping[str, PerfilLLM],
        rascunho: Rascunho | None,
    ) -> EventoLLM:
        """Evento ``llm_chamada``: só metadados da chamada aceita (Req 34.1)."""
        resposta = resultado.resposta
        if resposta is None or resultado.perfil_usado is None:  # pragma: no cover
            raise AssertionError("chamada concluída sem resposta")
        perfil = perfis[resultado.perfil_usado]
        aceita = resultado.tentativas[-1]
        detalhes: dict[str, Any] = {
            "perfil": perfil.id,
            "provedor": perfil.provedor,
            "tarefa": req.tarefa,
            "latencia_ms": aceita.duracao_ms,
            "tokens_entrada": resposta.tokens_entrada,
            "tokens_saida": resposta.tokens_saida,
            "motivo_termino": resposta.motivo_termino,
            "fallback": resultado.fallback,
            "tentativas": len(resultado.tentativas),
            "tempo_total_ms": resultado.tempo_total_ms,
            # O ``ts`` do log é o relógio do servidor. ``v_metricas_llm`` agrupa pelo mês desta
            # data e corta na Data_Referencia, como o Orcamento_LLM (Req 34.7, tarefa 21.2).
            "data_referencia": req.data_referencia.isoformat(),
        }
        if rascunho is not None:
            detalhes["rascunho_id"] = rascunho.rascunho_id
            detalhes["rascunho_versao"] = rascunho.versao
        evento = EventoLLM(
            EVENTO_CHAMADA,
            req.agente_id,
            req.subagente_id,
            req.correlacao,
            detalhes,
            modelo=perfil.modelo,
            prompt_ref={
                "id": INSTRUCAO_ID if req.prompt_id is None else req.prompt_id,
                "versao": INSTRUCAO_VERSAO if req.prompt_versao is None else req.prompt_versao,
            },
        )
        self._registro.anexar(evento)
        return evento

    def _registrar_consumo(
        self,
        req: RequisicaoLLM,
        config: ConfigLLM,
        resultado: ResultadoCadeia,
        perfis: Mapping[str, PerfilLLM],
    ) -> None:
        """Soma ao orçamento os tokens de toda resposta, aceita ou descartada (Req 34.2)."""
        for tentativa in resultado.tentativas:
            if not (tentativa.tokens_entrada or tentativa.tokens_saida):
                continue
            self._orcamento.registrar_consumo(
                req.agente_id,
                config.orcamento,
                req.data_referencia,
                perfil=perfis[tentativa.perfil],
                tokens_entrada=tentativa.tokens_entrada,
                tokens_saida=tentativa.tokens_saida,
                subagente=req.subagente_id,
                correlacao=req.correlacao,
            )

    def _degradar(self, req: RequisicaoLLM, config: ConfigLLM, motivo: str) -> RespostaLLM:
        resultado = self._executor.degradar(
            motivo,
            config.texto_padrao,
            agente=req.agente_id,
            subagente=req.subagente_id,
            correlacao=req.correlacao,
        )
        return _resposta(resultado, None, resultado.eventos)


def _resposta(
    resultado: ResultadoCadeia, rascunho: Rascunho | None, eventos: tuple[EventoLLM, ...]
) -> RespostaLLM:
    validacao = resultado.validacao
    return RespostaLLM(
        texto=resultado.texto,
        perfil_usado=resultado.perfil_usado,
        resposta=resultado.resposta,
        degradado=resultado.degradado,
        fallback=resultado.fallback,
        motivo_degradacao=resultado.motivo_degradacao,
        saida=validacao.saida if validacao is not None else None,
        eventos=eventos,
        rascunho=rascunho,
    )
