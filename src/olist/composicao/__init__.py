"""Raiz de composição da aplicação (ADR-008, emenda ao ADR-003; Req 1.6, 24.2, 24.3, 2.8, 36.6).

Único pacote que importa as seis camadas ao mesmo tempo. Só monta: constrói objetos, liga por
construtor e entrega a ``criar_app``. A regra 10 de ``tests/arquitetura/test_camadas.py`` vale
para cada arquivo: sem ``class``, laço, ``try`` nem comprehension, até 300 linhas, sem
``duckdb``, ``fastapi``, SDK de provedor nem relógio do sistema, e nenhuma camada o importa.

Divisão (#408): ``ambiente`` (conexão e configuração viva), ``app`` (liga os serviços e chama
``criar_app``) e um submódulo por agente ou serviço. Este ``__init__`` só lê o ambiente e
reexporta os ``montar_*``. Rota ou peça nova entra em ``app.montar_app`` ou num submódulo.
Servidor: ``uvicorn olist.composicao:app_do_ambiente --factory``.
"""

from __future__ import annotations

from collections.abc import Collection
from pathlib import Path

from olist.api.app import Aplicacao, criar_app
from olist.composicao.acoes import montar_servico_acoes, montar_validador_texto
from olist.composicao.ambiente import (
    EVENTO_AVISO_ESTADO,
    montar_conexao_do_ambiente,
    montar_configuracao_viva,
)
from olist.composicao.amigao import (
    EVENTO_SINAL_DESCARTADO,
    VISAO_CATEGORIAS,
    Conexao,
    FabricaEmissor,
    montar_armazem_historico_amigao,
    montar_fabrica_emissor_descartado,
    montar_historico_amigao,
    montar_pipeline_amigao,
    montar_servico_amigao,
)
from olist.composicao.app import montar_app
from olist.composicao.barramento import montar_barramento
from olist.composicao.chat import montar_config_do_agente, montar_servico_chat
from olist.composicao.console_admin import montar_console_admin
from olist.composicao.eliminacao import montar_servico_eliminacao
from olist.composicao.mercado import (
    montar_agente_mercado,
    montar_fonte_mercado,
    montar_orquestrador_mercado,
    montar_pipeline_mercado,
    montar_servico_mercado,
    montar_servico_relatorio_semanal,
)
from olist.composicao.mercado_app import (
    montar_efeitos_mercado_da_app,
    montar_efeitos_reversao_mercado_da_app,
)
from olist.composicao.reativacao import (
    montar_pipeline_reativacao,
    montar_reativacao_da_app,
    montar_servico_reativacao,
)
from olist.composicao.reativacao_app import (
    montar_contador_mensagens_reativacao,
    montar_efeitos_reativacao_da_app,
)
from olist.composicao.reviews import (
    montar_fabrica_fonte_reviews,
    montar_pipeline_reviews,
    montar_servico_reviews,
    montar_sinteticos,
)
from olist.composicao.reviews_app import montar_efeitos_reviews_da_app
from olist.dados.estado import conectar
from olist.dados.personas import ler_ids_demo
from olist.nucleo.acoes import RepositorioCardsEmMemoria
from olist.observabilidade.log_estruturado import (
    LogEstruturado,
    RegistroAutoria,
    RepositorioLogEmMemoria,
    agora_utc,
)
from olist.observabilidade.variaveis_ambiente import ler_variavel

__all__ = [
    "EVENTO_AVISO_ESTADO",
    "EVENTO_SINAL_DESCARTADO",
    "VISAO_CATEGORIAS",
    "Conexao",
    "FabricaEmissor",
    "app_do_ambiente",
    "montar_agente_mercado",
    "montar_armazem_historico_amigao",
    "montar_barramento",
    "montar_config_do_agente",
    "montar_configuracao_viva",
    "montar_console_admin",
    "montar_contador_mensagens_reativacao",
    "montar_efeitos_mercado_da_app",
    "montar_efeitos_reativacao_da_app",
    "montar_efeitos_reversao_mercado_da_app",
    "montar_efeitos_reviews_da_app",
    "montar_fabrica_emissor_descartado",
    "montar_fabrica_fonte_reviews",
    "montar_fonte_mercado",
    "montar_historico_amigao",
    "montar_orquestrador_mercado",
    "montar_pipeline_amigao",
    "montar_pipeline_mercado",
    "montar_pipeline_reativacao",
    "montar_pipeline_reviews",
    "montar_reativacao_da_app",
    "montar_servico_acoes",
    "montar_servico_amigao",
    "montar_servico_chat",
    "montar_servico_eliminacao",
    "montar_servico_mercado",
    "montar_servico_reativacao",
    "montar_servico_relatorio_semanal",
    "montar_servico_reviews",
    "montar_sinteticos",
    "montar_validador_texto",
]


def app_do_ambiente(sellers_demo: Collection[str] = ()) -> Aplicacao:
    """Fábrica do servidor. Sem ``OLIST_AMBIENTE`` e ``OLIST_AUTH_MODO`` explícitos, valem os
    padrões restritivos do ADR-004 e a subida é recusada. ``OLIST_BANCO`` (opcional) é a Carga, e
    o log é em memória. ``OLIST_SELLERS_DEMO`` (opcional, ids separados por vírgula) escolhe as
    Personas_Seller; sem ele, saem da carga. ``sellers_demo`` só acrescenta ids aceitos no
    ``X-Demo-Usuario`` (testes). ``conectar``, ``RepositorioCardsEmMemoria``,
    ``montar_servico_acoes`` e ``criar_app`` são lidos do pacote a cada chamada, para os testes
    os trocarem."""
    ambiente = ler_variavel("OLIST_AMBIENTE", padrao="piloto")
    repositorio_log = RepositorioLogEmMemoria()
    autoria = RegistroAutoria()  # o mesmo no log e na API: GET /v1/log filtra o seller por ele
    log = LogEstruturado(repositorio_log, autoria=autoria)
    raiz = Path.cwd()
    lgpd_md = raiz / "docs" / "governanca" / "lgpd.md"
    con = montar_conexao_do_ambiente(
        raiz=raiz,
        ambiente=ambiente,
        banco=ler_variavel("OLIST_BANCO"),
        lgpd_md=lgpd_md,
        log=log,
        conectar=conectar,
    )
    return montar_app(
        ambiente=ambiente,
        auth_modo=ler_variavel("OLIST_AUTH_MODO", padrao="oidc"),
        sellers_demo=sellers_demo,
        con=con,
        configuracao=montar_configuracao_viva(con, agora_utc),
        log=log,
        repositorio_log=repositorio_log,
        lgpd_md=lgpd_md,
        repositorio_cards=RepositorioCardsEmMemoria(),
        autoria=autoria,
        ids_demo=ler_ids_demo(ler_variavel("OLIST_SELLERS_DEMO")),
        montar_acoes=montar_servico_acoes,
        criar=criar_app,
    )
