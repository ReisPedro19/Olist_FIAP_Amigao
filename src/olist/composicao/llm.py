"""Ligação dos adaptadores de Provedor_LLM ao Gateway_LLM (ADR-008; Req 31.2, 31.3, 32.1).

O Gateway recebe um adaptador por provedor suportado, e a configuração (``llm.perfil`` e
``llm.fallback``) decide qual é chamado. Um provedor real só recebe chamada quando o
Modo_Simulado está desligado, um Perfil_LLM dele está ativo na cadeia e o segredo do
``segredo_ref`` existe no ambiente com nome permitido para LLM (Req 36.1, 34.6, 32.6, 32.1). Com a
configuração atual (só ``simulado-padrao``), nada sai da máquina. O mesmo Cofre_Segredos serve
ao Gateway (disponibilidade do perfil) e aos adaptadores (cabeçalho de autenticação).
"""

from __future__ import annotations

from collections.abc import Callable

from olist.llm.adaptador import AdaptadorLLM
from olist.llm.adaptadores.anthropic import AdaptadorAnthropic
from olist.llm.adaptadores.bedrock import AdaptadorBedrock
from olist.llm.adaptadores.gemini import AdaptadorGemini
from olist.llm.adaptadores.ollama import AdaptadorOllama
from olist.llm.adaptadores.openai import (
    AdaptadorAzureOpenAI,
    AdaptadorOpenAI,
    AdaptadorOpenAICompativel,
)
from olist.llm.adaptadores.simulado import AdaptadorSimulado
from olist.llm.adaptadores.transporte import Transporte, TransporteHTTP
from olist.llm.cofre import CofreLLM, CofreSegredos
from olist.llm.fallback import RegistroEventos
from olist.llm.gateway import GatewayLLM
from olist.llm.orcamento import OrcamentoLLM


def montar_adaptadores_llm(
    *, cofre: CofreSegredos, transporte: Transporte | None = None
) -> dict[str, AdaptadorLLM]:
    """Um adaptador por provedor de ``PROVEDORES_SUPORTADOS``, todos sobre o mesmo cofre."""
    rede = transporte if transporte is not None else TransporteHTTP()
    return {
        "openai": AdaptadorOpenAI(cofre=cofre, transporte=rede),
        "anthropic": AdaptadorAnthropic(cofre=cofre, transporte=rede),
        "gemini": AdaptadorGemini(cofre=cofre, transporte=rede),
        "azure_openai": AdaptadorAzureOpenAI(cofre=cofre, transporte=rede),
        "bedrock": AdaptadorBedrock(cofre=cofre, transporte=rede),
        "ollama": AdaptadorOllama(cofre=cofre, transporte=rede),
        "openai_compativel": AdaptadorOpenAICompativel(cofre=cofre, transporte=rede),
        "simulado": AdaptadorSimulado(),
    }


def montar_gateway_llm(
    *,
    modo_simulado: Callable[[], bool],
    perfil_ativo: Callable[[str], bool],
    registro: RegistroEventos | None = None,
    orcamento: OrcamentoLLM | None = None,
    cofre: CofreSegredos | None = None,
    transporte: Transporte | None = None,
) -> GatewayLLM:
    """Gateway_LLM de produção. Os testes passam um cofre em memória e respostas gravadas.

    ``modo_simulado`` (Configuracao_Global vigente) e ``perfil_ativo`` (Console_Admin) são
    obrigatórios: sem eles um perfil real em ``llm.perfil`` chamaria a rede com o Modo_Simulado
    ligado (Req 36.1, 36.7, 34.6). O cofre é sempre o ``CofreLLM``, que só lê nomes de
    ``nome_segredo_llm`` e nunca um segredo da Plataforma (Req 32.1, Property 44).
    ``registro`` leva os eventos do Gateway ao Log_Estruturado e ``orcamento`` é o mesmo
    ``OrcamentoLLM`` lido por ``GET /v1/admin/orcamento-llm`` (21.2).
    """
    segredos = CofreLLM(cofre)
    return GatewayLLM(
        montar_adaptadores_llm(cofre=segredos, transporte=transporte),
        cofre=segredos,
        registro=registro,
        orcamento=orcamento,
        modo_simulado=modo_simulado,
        perfil_ativo=perfil_ativo,
    )
