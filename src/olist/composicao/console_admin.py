"""Montagem do Console_Admin: Perfis_LLM e Modo_Simulado (ADR-008; tarefas 22.1 e 23.2).

Liga o ``ServicoConsoleAdmin`` do núcleo à configuração viva, ao Cofre_Segredos por variáveis de
ambiente (só a presença do nome, nunca o valor, Req 32.6, 32.7) e ao relógio do log, que data o
teste de conexão. O Cofre_Segredos é o ``CofreLLM``: nome fora de ``nome_segredo_llm`` conta como
ausente, então um segredo da Plataforma não ativa perfil (Req 32.1). O RIPD é lido de ``lgpd_md``
fora de ``demo`` e ``sandbox`` (Req 47.10).

O testador é o teste de conexão real de ``olist.llm.teste_conexao`` (tarefa 23.2, Req 34.5): uma
chamada de verificação sem dado real ao adaptador do provedor, com timeout curto e destino
conferido contra SSRF. Os testes passam um cofre em memória e um transporte com respostas
gravadas, então nada sai da máquina.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from olist.composicao.llm import montar_adaptadores_llm
from olist.llm.adaptadores.transporte import Transporte, TransporteHTTP
from olist.llm.cofre import CofreLLM, CofreSegredos
from olist.llm.teste_conexao import VerificadorConexao
from olist.nucleo.configuracao.console_admin import (
    ResultadoConexao,
    ServicoConsoleAdmin,
    Testador,
)
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.observabilidade.log_estruturado import agora_utc


def montar_teste_conexao(
    *, cofre: CofreSegredos | None = None, transporte: Transporte | None = None
) -> Testador:
    """Testador do Console_Admin sobre os mesmos adaptadores do Gateway_LLM (Req 34.5)."""
    segredos = CofreLLM(cofre)
    teste = VerificadorConexao(
        lambda rede: montar_adaptadores_llm(cofre=segredos, transporte=rede),
        transporte=transporte if transporte is not None else TransporteHTTP(),
        cofre=segredos,
    )

    def testar(perfil: Mapping[str, Any]) -> ResultadoConexao:
        resultado = teste.testar(perfil)
        return ResultadoConexao(resultado.ok, resultado.latencia_ms, resultado.motivo)

    return testar


def montar_console_admin(
    *,
    ambiente: str,
    configuracao: ConfiguracaoViva,
    lgpd_md: Path | None,
    relogio: Callable[[], datetime] = agora_utc,
    cofre: CofreSegredos | None = None,
    transporte: Transporte | None = None,
) -> ServicoConsoleAdmin:
    """Serviço das rotas ``/v1/admin/perfis-llm`` e ``/v1/admin/modo-simulado``."""
    segredos = CofreLLM(cofre)
    return ServicoConsoleAdmin.para_ambiente(
        ambiente,
        configuracao,
        segredo_presente=segredos.presente,
        relogio=relogio,
        lgpd_md=lgpd_md,
        testador=montar_teste_conexao(cofre=segredos, transporte=transporte),
    )
