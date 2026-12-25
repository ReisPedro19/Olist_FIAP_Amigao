"""Mercado: relatório semanal às quintas-feiras e tabela ``relatorio_semanal`` (tarefa 18.6).

Requisitos: 17.5 (quinta-feira gera o relatório para os assinantes) e 16.19 (``perfil_insuficiente``
guardada junto do ranking e repetida em ``conteudo``). Property 48. O texto rico do relatório
(17.12, A-06) é da tarefa 18.13: aqui o ``conteudo`` é o mínimo, com resumo curto em REGRA e o
ranking.

**Gatilho.** O Agendador (``nucleo.agendador``) emite ``relatorio_semanal`` quando o dia ISO da
Data_Referencia é 4. Este módulo confere de novo, pela mesma Data_Referencia (nenhum relógio nem
data atual), e só gera numa quinta-feira. Em outro dia não grava nada e o relatório mais recente
continua valendo (design, "Tratamento de erros").

**Execução.** Para cada seller com linha em ``v_mercado_assinatura``, o ``PipelineMercado`` aplica
o portão de assinatura (R-12) e, se assinante vigente, S1 a S4. Seller não assinante não gera linha.
Falha de SQL ou de REGRA sobe sem estimativa (R-21): o Orquestrador a traduz em erro interno.
Como a gravação substitui a linha, repetir a execução depois da falha é seguro.

**Gravação.** Uma linha por ``(seller_id, data_referencia, versao_config)`` no Estado (ADR-007;
migração ``003_relatorio_semanal.sql``). Gerar de novo a mesma chave substitui a linha pelo mesmo
resultado (Property 48). Junto do ``conteudo`` vão o ``ranking`` (saída do S3 no contrato), o que
``ResultadoRanking.para_log()`` reúne (16.22) e a flag ``perfil_insuficiente``. O JSON é canônico
(chaves ordenadas), então o mesmo resultado dá o mesmo texto. ``gerado_em`` vem do relógio injetado
e fica fora da comparação de conteúdo.

**Log_Estruturado.** Cada execução do S3 grava ``para_log()`` (``mercado_s3_ranking``), sem PII: só
parâmetros, contagens e códigos. Cada relatório gravado gera ``relatorio_semanal_gravado``.

**Privacidade.** Nada aqui toca ``cliente_pseudo``, texto de cliente ou segredo.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Final, Protocol

from olist.agentes.mercado.pipeline import AGENTE_ID, AnaliseMercado
from olist.agentes.mercado.s4_explicador import TEXTO_LISTA_VAZIA
from olist.observabilidade.log_estruturado import LogEstruturado

#: Quinta-feira no calendário ISO (``date.isoweekday``). Mesmo valor do Agendador (Req 1.5).
DIA_ISO_DA_QUINTA_FEIRA: Final = 4
#: Janela do relatório: 7 dias que terminam na Data_Referencia, inclusive (design, 17.5).
DIAS_DA_JANELA: Final = 7

EVENTO_RELATORIO_GRAVADO: Final = "relatorio_semanal_gravado"
EVENTO_RELATORIO_IGNORADO: Final = "relatorio_semanal_ignorado"
EVENTO_RANKING_S3: Final = "mercado_s3_ranking"
SUBAGENTE_S3: Final = "concorrencia_ranking"

#: Textos do resumo (REGRA, pt-BR, sem número calculado por modelo). A confirmar com o
#: ``designer-ux-a11y`` e na 18.13 (``docs/decisoes/mercado-relatorio-semanal.md``).
TEXTO_SEM_CARGA: Final = "Ainda não há dados carregados para sugerir oportunidades."
TEXTO_SEM_DATA: Final = "Ainda não há uma data de análise definida para sugerir oportunidades."
TEXTO_PERFIL_INCOMPLETO: Final = (
    "Seu histórico de vendas ainda está incompleto, e as oportunidades continuam disponíveis."
)
_TEXTO_POR_MOTIVO: Final = {
    "sem_carga": TEXTO_SEM_CARGA,
    "sem_data_referencia": TEXTO_SEM_DATA,
    "amostra_insuficiente": TEXTO_LISTA_VAZIA,
}


def e_quinta_feira(data_referencia: date) -> bool:
    """O relatório sai quando o dia ISO da Data_Referencia é 4 (Req 17.5, Property 48)."""
    return data_referencia.isoweekday() == DIA_ISO_DA_QUINTA_FEIRA


def _json(valor: Any) -> str:
    """JSON canônico: chaves ordenadas e sem espaços, igual a cada chamada."""
    return json.dumps(valor, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


@dataclass(frozen=True)
class LinhaRelatorio:
    """Linha de ``relatorio_semanal``. ``ranking``, ``dados_log`` e ``conteudo`` são JSON."""

    seller_id: str
    data_referencia: date
    versao_config: int
    perfil_insuficiente: bool
    ranking: str
    dados_log: str
    conteudo: str
    gerado_em: datetime


GravarRelatorio = Callable[[LinhaRelatorio], None]
"""Porta de escrita: insere ou substitui a linha da chave ``(seller_id, data_referencia,
versao_config)``. A composição a liga ao ``ArmazemRelatorioSemanal`` do Estado (ADR-007), porque
``agentes`` não importa ``dados.estado``."""


class AnalisadorDeSellers(Protocol):
    """O que o serviço usa do ``PipelineMercado``."""

    def sellers_com_assinatura(self) -> list[str]: ...

    def analisar(
        self,
        seller_id: str,
        data_referencia: date,
        versao_config: int,
        *,
        correlacao: str | None = None,
    ) -> AnaliseMercado: ...


def resumo(analise: AnaliseMercado) -> str:
    """Resumo curto em REGRA (até 3 frases, Req 17.12): quantas oportunidades vêm no ranking e,
    se for o caso, que o histórico de vendas está incompleto. Só contagens do S3."""
    ranking = analise.ranking
    if ranking is None or not ranking.oportunidades:
        motivo = analise.motivo_lista_vazia or "amostra_insuficiente"
        frases = [_TEXTO_POR_MOTIVO.get(motivo, TEXTO_LISTA_VAZIA)]
    else:
        n = len(ranking.oportunidades)
        quantas = "1 oportunidade" if n == 1 else f"{n} oportunidades"
        frases = [f"Nesta semana encontramos {quantas} com vendas comparáveis suficientes."]
    if analise.perfil_insuficiente:
        frases.append(TEXTO_PERFIL_INCOMPLETO)
    return " ".join(frases)


def montar_conteudo(analise: AnaliseMercado) -> dict[str, Any]:
    """``conteudo`` mínimo (17.5): janela de 7 dias, resumo, ranking e ``perfil_insuficiente``.

    A 18.13 enriquece com o resumo final, título e dado-chave no formato do Painel e a origem.
    ``oportunidades`` traz o contrato do S3 (``como_dict``), e ``explicacoes`` a saída do S4.
    """
    ref = analise.data_referencia
    ranking = analise.ranking
    explicacao = analise.explicacao
    return {
        "data_referencia": ref.isoformat(),
        "janela": {
            "inicio": (ref - timedelta(days=DIAS_DA_JANELA - 1)).isoformat(),
            "fim": ref.isoformat(),
        },
        "resumo": resumo(analise),
        "perfil_insuficiente": analise.perfil_insuficiente,
        "atingiram_piso": 0 if ranking is None else ranking.atingiram_piso,
        "motivo_lista_vazia": analise.motivo_lista_vazia,
        "oportunidades": [] if ranking is None else [o.como_dict() for o in ranking.oportunidades],
        "explicacoes": [] if explicacao is None else [e.como_dict() for e in explicacao.itens],
        "aviso_lista": None if explicacao is None else explicacao.aviso_lista,
    }


def montar_linha(analise: AnaliseMercado, gerado_em: datetime) -> LinhaRelatorio:
    """Linha a gravar. O ranking guardado e a flag valem mesmo com a lista vazia."""
    ranking = analise.ranking
    return LinhaRelatorio(
        seller_id=analise.seller_id,
        data_referencia=analise.data_referencia,
        versao_config=analise.versao_config,
        perfil_insuficiente=analise.perfil_insuficiente,
        ranking=_json(
            {
                "oportunidades": []
                if ranking is None
                else [o.como_dict() for o in ranking.oportunidades],
                "atingiram_piso": 0 if ranking is None else ranking.atingiram_piso,
                "motivo_vazio": analise.motivo_lista_vazia,
                "perfil_insuficiente": analise.perfil_insuficiente,
            }
        ),
        dados_log=_json(None if ranking is None else ranking.para_log()),
        conteudo=_json(montar_conteudo(analise)),
        gerado_em=gerado_em,
    )


@dataclass(frozen=True)
class ResultadoRelatorioSemanal:
    """Resumo de uma execução. ``gerado`` é falso fora da quinta-feira."""

    data_referencia: date
    gerado: bool
    sellers_gravados: tuple[str, ...] = ()
    nao_assinantes: int = 0


class ServicoRelatorioSemanal:
    """Gera e grava o relatório semanal de cada assinante numa Data_Referencia de quinta-feira."""

    def __init__(
        self,
        *,
        pipeline: AnalisadorDeSellers,
        gravar: GravarRelatorio,
        log: LogEstruturado,
        relogio: Callable[[], datetime],
    ) -> None:
        self._pipeline = pipeline
        self._gravar = gravar
        self._log = log
        self._relogio = relogio

    def gerar(
        self, data_referencia: date, versao_config: int, *, correlacao: str
    ) -> ResultadoRelatorioSemanal:
        """Gera os relatórios da Data_Referencia, na ordem crescente de ``seller_id``."""
        if not e_quinta_feira(data_referencia):
            self._log.registrar(
                correlacao=correlacao,
                evento=EVENTO_RELATORIO_IGNORADO,
                agente=AGENTE_ID,
                versao_config=versao_config,
                detalhes={
                    "data_referencia": data_referencia.isoformat(),
                    "dia_iso": data_referencia.isoweekday(),
                },
            )
            return ResultadoRelatorioSemanal(data_referencia, gerado=False)
        gravados: list[str] = []
        nao_assinantes = 0
        for seller_id in self._pipeline.sellers_com_assinatura():
            analise = self._pipeline.analisar(
                seller_id, data_referencia, versao_config, correlacao=correlacao
            )
            if not analise.assinante:
                nao_assinantes += 1
                continue
            self._registrar_s3(analise, correlacao)
            self._gravar(montar_linha(analise, self._relogio()))
            self._log.registrar(
                correlacao=correlacao,
                evento=EVENTO_RELATORIO_GRAVADO,
                agente=AGENTE_ID,
                versao_config=versao_config,
                detalhes={
                    "seller_id": seller_id,
                    "data_referencia": data_referencia.isoformat(),
                    "perfil_insuficiente": analise.perfil_insuficiente,
                    "oportunidades": 0
                    if analise.ranking is None
                    else len(analise.ranking.oportunidades),
                },
                chaves_isentas=frozenset({"seller_id"}),
            )
            gravados.append(seller_id)
        return ResultadoRelatorioSemanal(data_referencia, True, tuple(gravados), nao_assinantes)

    def _registrar_s3(self, analise: AnaliseMercado, correlacao: str) -> None:
        """Req 16.22: o que ``ResultadoRanking.para_log()`` reúne, a cada execução do S3."""
        if analise.ranking is None:
            return
        self._log.registrar(
            correlacao=correlacao,
            evento=EVENTO_RANKING_S3,
            agente=AGENTE_ID,
            subagente=SUBAGENTE_S3,
            versao_config=analise.versao_config,
            resultado=analise.ranking.para_log(),
            detalhes={
                "seller_id": analise.seller_id,
                "data_referencia": analise.data_referencia.isoformat(),
                "descartados_incompletos": analise.ranking.descartados_incompletos,
            },
            chaves_isentas=frozenset({"seller_id"}),
        )
