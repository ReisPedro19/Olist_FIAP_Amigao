"""Mercado: pipeline mínimo S1 a S4 para um seller (tarefa 18.6; Req 16.1, 16.19, 17.5; ADR-008).

Liga o portão de assinatura (R-12), o S1 Atualidade, o S2 Perfil_Assinante, o S3
Concorrencia_Ranking (com o viés da 18.4) e o S4 Explicador_Mercado, na ordem do design. Não lê
configuração, relógio nem data atual: recebe os parâmetros por ``versao_config``
(``ParametrosMercado``), as fontes por fábrica e a Data_Referencia como argumento. Nenhum limiar,
termo ou prompt mora aqui: tudo vem de ``config/agentes/mercado.yaml``, da herança da Global e do
prompt versionado do S4. Quem monta as peças de produção é ``olist.composicao.mercado``.

Escopo desta tarefa: só o necessário ao relatório semanal. A API de leitura do ranking (18.8), as
ações (18.7) e o chat não entram.

Fluxo de ``analisar``:

1. Portão de assinatura. Seller que não é assinante vigente na Data_Referencia não roda nada.
2. S2 Perfil_Assinante. Roda para todo assinante, também quando o S1 não está apto, para a flag
   ``perfil_insuficiente`` (perfil incompleto, D-M4) não depender do motivo da lista vazia.
3. S1 Atualidade. Sem aptidão, a lista é vazia com o motivo do S1 e o S3 não roda.
4. S3 com o viés de concentração, seguido do S4 sobre as oportunidades.

Falha de SQL ou de REGRA (``ErroRanking``, ``ErroPerfil``, ``ErroAtualidade``) sobe sem estimativa
(R-21). O S4 degrada sozinho para o Texto_Padrao (Req 47.2).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Final

from olist.agentes.mercado.s1_atualidade import (
    VISAO_ASSINATURA,
    ParametrosAtualidade,
    ResultadoAtualidade,
    ResultadoPortao,
    atualidade,
    verificar_assinatura,
)
from olist.agentes.mercado.s2_perfil_assinante import ParametrosPerfil, ResultadoPerfil, perfil
from olist.agentes.mercado.s3_concorrencia_ranking import (
    ParametrosRanking,
    ResultadoRanking,
    ranking,
)
from olist.agentes.mercado.s4_explicador import SUBAGENTE_ID as SUBAGENTE_S4
from olist.agentes.mercado.s4_explicador import ExplicacaoRanking, explicar_ranking
from olist.dados.repositorio import FonteConsulta
from olist.llm.gateway import ConfigLLM, GatewayLLM

AGENTE_ID: Final = "mercado"

FabricaFonte = Callable[[], FonteConsulta]
"""Uma fonte do agente ``mercado`` por uso (``RepositorioDuckDB`` sobre um cursor novo, porque o
DuckDB não divide um cursor entre threads)."""


class ConfiguracaoMercadoInvalida(ValueError):
    """A configuração efetiva do Mercado não tem o que o pipeline precisa."""


@dataclass(frozen=True)
class ParametrosMercado:
    """Parâmetros do Mercado lidos da configuração efetiva de uma ``versao_config`` (Req 48.2)."""

    atualidade: ParametrosAtualidade
    perfil: ParametrosPerfil
    ranking: ParametrosRanking
    config_llm: ConfigLLM = field(repr=False)

    @classmethod
    def de_configuracao(
        cls,
        valores: Mapping[str, Any],
        perfis: Sequence[Mapping[str, Any]],
        termos_proibidos: tuple[str, ...] = (),
        *,
        valores_subagentes: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> ParametrosMercado:
        """``valores`` são os efetivos do Mercado mais ``ia_habilitada`` (``valores_llm``).

        ``valores_subagentes`` traz os efetivos de cada Subagente_IA por nome, para valer o
        ``llm.perfil`` que o Console_Admin mostra no subagente (Req 29.2, 29.8). Ausente, vale o
        do agente.
        """
        try:
            return cls(
                atualidade=ParametrosAtualidade.de_valores(valores),
                perfil=ParametrosPerfil.de_valores(valores),
                ranking=ParametrosRanking.de_valores(valores),
                config_llm=ConfigLLM.de_valores(
                    (valores_subagentes or {}).get(SUBAGENTE_S4, valores),
                    {str(p["id"]): p for p in perfis},
                    termos_proibidos,
                ),
            )
        except (KeyError, TypeError, AttributeError) as erro:
            raise ConfiguracaoMercadoInvalida(
                "A configuração efetiva do Mercado está incompleta."
            ) from erro


@dataclass(frozen=True)
class AnaliseMercado:
    """O que S1 a S4 produziram para um seller. Sem ``cliente_pseudo`` nem texto de cliente."""

    seller_id: str
    #: ``None`` sem Data_Referencia configurada: o S1 responde ``sem_data_referencia``.
    data_referencia: date | None
    versao_config: int
    portao: ResultadoPortao
    atualidade: ResultadoAtualidade | None = None
    perfil: ResultadoPerfil | None = None
    ranking: ResultadoRanking | None = None
    explicacao: ExplicacaoRanking | None = None
    #: Duração de cada etapa em ms (``S1`` a ``S4``), do relógio de intervalos injetado. Vazio sem
    #: relógio. Só alimenta a Trilha_Pipeline do Card.
    duracoes_ms: Mapping[str, int] = field(default_factory=dict)

    @property
    def assinante(self) -> bool:
        return self.portao.assinante

    @property
    def perfil_insuficiente(self) -> bool:
        """Perfil incompleto (D-M4). Nunca é motivo de lista vazia."""
        return self.perfil is not None and self.perfil.dados_insuficientes

    @property
    def motivo_lista_vazia(self) -> str | None:
        """Motivo do S1 se ele não está apto, ou do S3 (``amostra_insuficiente``) se está."""
        if self.atualidade is not None and not self.atualidade.apto:
            return self.atualidade.motivo
        if self.ranking is not None:
            return self.ranking.motivo_vazio
        return None


class PipelineMercado:
    """S1 a S4 do Mercado para um seller, com tudo o que muda injetado."""

    def __init__(
        self,
        *,
        fabrica_fonte: FabricaFonte,
        gateway: GatewayLLM,
        parametros_da_versao: Callable[[int], ParametrosMercado],
        carga_id: Callable[[], str | None],
        nomes_categoria: Mapping[str, str] | None = None,
        relogio_monotonico: Callable[[], float] | None = None,
    ) -> None:
        self._relogio = relogio_monotonico
        self._fabrica_fonte = fabrica_fonte
        self._gateway = gateway
        self._parametros_da_versao = parametros_da_versao
        self._carga_id = carga_id
        self._nomes = dict(nomes_categoria or {})

    def sellers_com_assinatura(self) -> list[str]:
        """Sellers com alguma linha em ``v_mercado_assinatura``, em ordem crescente. A vigência na
        Data_Referencia é conferida pelo portão em ``analisar``."""
        linhas = self._fabrica_fonte().ler(VISAO_ASSINATURA, colunas=["seller_id"])
        return sorted({str(linha["seller_id"]) for linha in linhas})

    def assinante(self, seller_id: str, data_referencia: date | None) -> bool:
        """Só o portão de assinatura (R-12): o seller assina o Olist Plus na Data_Referencia?"""
        return verificar_assinatura(self._fabrica_fonte(), seller_id, data_referencia).assinante

    def analisar(
        self,
        seller_id: str,
        data_referencia: date | None,
        versao_config: int,
        *,
        correlacao: str | None = None,
    ) -> AnaliseMercado:
        """Roda o portão e, se assinante, S2, S1 e (com S1 apto) S3 e S4. Sem Data_Referencia
        (``None``), o S1 responde ``sem_data_referencia`` e nada mais roda."""
        parametros = self._parametros_da_versao(versao_config)
        fonte = self._fabrica_fonte()
        portao = verificar_assinatura(fonte, seller_id, data_referencia)
        if not portao.assinante:
            return AnaliseMercado(seller_id, data_referencia, versao_config, portao)
        duracoes: dict[str, int] = {}
        inicio = self._agora()
        resultado_perfil = (
            None
            if data_referencia is None
            else perfil(
                fonte,
                seller_id=seller_id,
                data_referencia=data_referencia,
                parametros=parametros.perfil,
            )
        )
        inicio = self._marcar(duracoes, "S2", inicio)
        resultado_s1 = atualidade(
            fonte,
            data_referencia=data_referencia,
            ultima_carga_id=self._carga_id(),
            parametros=parametros.atualidade,
        )
        inicio = self._marcar(duracoes, "S1", inicio)
        if not resultado_s1.apto or data_referencia is None or resultado_perfil is None:
            return AnaliseMercado(
                seller_id,
                data_referencia,
                versao_config,
                portao,
                atualidade=resultado_s1,
                perfil=resultado_perfil,
                duracoes_ms=duracoes,
            )
        resultado_s3 = ranking(
            fonte,
            perfil=resultado_perfil,
            data_referencia=data_referencia,
            parametros=parametros.ranking,
        )
        inicio = self._marcar(duracoes, "S3", inicio)
        explicacao = explicar_ranking(
            self._gateway,
            parametros.config_llm,
            resultado=resultado_s3,
            data_referencia=data_referencia,
            perfil=resultado_perfil.como_dict(),
            nomes_categoria=self._nomes,
            correlacao=correlacao,
        )
        self._marcar(duracoes, "S4", inicio)
        return AnaliseMercado(
            seller_id,
            data_referencia,
            versao_config,
            portao,
            atualidade=resultado_s1,
            perfil=resultado_perfil,
            ranking=resultado_s3,
            explicacao=explicacao,
            duracoes_ms=duracoes,
        )

    def _agora(self) -> float:
        return 0.0 if self._relogio is None else self._relogio()

    def _marcar(self, duracoes: dict[str, int], etapa: str, inicio: float) -> float:
        """Grava a duração da etapa (ms, nunca negativa) e devolve o instante para a seguinte."""
        fim = self._agora()
        duracoes[etapa] = max(0, round((fim - inicio) * 1000))
        return fim
