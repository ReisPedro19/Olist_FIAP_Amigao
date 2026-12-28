"""Montagem do Console_Admin: Perfis_LLM e Modo_Simulado (ADR-008; tarefa 22.1; Req 44.3, 44.5).

Liga o ``ServicoConsoleAdmin`` do núcleo à configuração viva, ao Cofre_Segredos por variáveis de
ambiente (só a presença do nome, nunca o valor, Req 32.6, 32.7) e ao relógio do log, que data o
teste de conexão. O Cofre_Segredos é o ``CofreLLM``: nome fora de ``nome_segredo_llm`` conta como
ausente, então um segredo da Plataforma não ativa perfil (Req 32.1). O testador padrão é o sem
rede do núcleo: o perfil simulado passa e os demais falham fechado até o teste real da tarefa
23.2. O RIPD é lido de ``lgpd_md`` fora de ``demo`` e ``sandbox`` (Req 47.10).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from olist.llm.cofre import CofreLLM
from olist.nucleo.configuracao.console_admin import ServicoConsoleAdmin
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.observabilidade.log_estruturado import agora_utc


def montar_console_admin(
    *,
    ambiente: str,
    configuracao: ConfiguracaoViva,
    lgpd_md: Path | None,
    relogio: Callable[[], datetime] = agora_utc,
) -> ServicoConsoleAdmin:
    """Serviço das rotas ``/v1/admin/perfis-llm`` e ``/v1/admin/modo-simulado``."""
    return ServicoConsoleAdmin.para_ambiente(
        ambiente,
        configuracao,
        segredo_presente=CofreLLM().presente,
        relogio=relogio,
        lgpd_md=lgpd_md,
    )
