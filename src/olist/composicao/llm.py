"""Ligação dos adaptadores de Provedor_LLM ao Gateway_LLM (ADR-008; Req 31.2, 31.3, 32.1).

O Gateway recebe um adaptador por provedor suportado, e a configuração (``llm.perfil`` e
``llm.fallback``) decide qual é chamado. Um provedor real só recebe chamada quando um Perfil_LLM
dele está na cadeia e o segredo do ``segredo_ref`` existe no ambiente (Req 32.6). Com a
configuração atual (só ``simulado-padrao``), nada sai da máquina. O mesmo Cofre_Segredos serve
ao Gateway (disponibilidade do perfil) e aos adaptadores (cabeçalho de autenticação).
"""

from __future__ import annotations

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
from olist.llm.cofre import CofreAmbiente, CofreSegredos
from olist.llm.gateway import GatewayLLM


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
    *, cofre: CofreSegredos | None = None, transporte: Transporte | None = None
) -> GatewayLLM:
    """Gateway_LLM de produção. Os testes passam um cofre em memória e respostas gravadas."""
    segredos = cofre if cofre is not None else CofreAmbiente()
    return GatewayLLM(montar_adaptadores_llm(cofre=segredos, transporte=transporte), cofre=segredos)
