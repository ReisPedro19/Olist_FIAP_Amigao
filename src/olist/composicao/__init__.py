"""Raiz de composição da aplicação (ADR-008, emenda ao ADR-003; Req 1.6, 24.2, 24.3, 2.8, 36.6).

É o único pacote que importa as seis camadas ao mesmo tempo. Só monta: constrói objetos e os liga
por construtor, e entrega o resultado a ``criar_app``. Não tem regra de negócio, e as regras de
``tests/arquitetura/test_camadas.py`` (regra 10) o mantêm assim: sem ``class``, ``for``, ``while``,
``try`` nem comprehension, no máximo 300 linhas por arquivo, sem ``duckdb``, ``fastapi``, SDK de
provedor nem relógio do sistema, e nenhuma camada o importa. Erro de montagem sobe como está:
falhar na subida é melhor do que responder 500 depois.

O ADR-008 manda virar pacote ao passar de 300 linhas, e o módulo único chegou a 300. A divisão é
por agente e por serviço: ``amigao`` (fonte, pipeline e ``ServicoAmigao``), ``acoes`` (Serviço de
Ações e os efeitos do Amigão), ``chat`` (Chat_Agente de cada agente), ``barramento`` (a Fila de
Análise Humana e o Barramento únicos, entregues ao Reviews e ao Amigão) e ``eliminacao``. Este
``__init__`` guarda a configuração viva e ``app_do_ambiente``, e reexporta os ``montar_*`` para o
caminho ``olist.composicao.<nome>`` não mudar. Cada agente novo ganha o seu
``montar_servico_<agente>`` num arquivo próprio. ``reativacao`` monta o pipeline e a API da
Reativação (20.4), e ``reativacao_app`` os efeitos das ações (20.3) e o limite mensal do S3.

Servidor: ``uvicorn olist.composicao:app_do_ambiente --factory``.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Collection
from datetime import datetime
from pathlib import Path

from olist.api.app import Aplicacao, correlacao_aleatoria, criar_app
from olist.composicao.acoes import (
    montar_config_validador_mensagem,
    montar_servico_acoes,
    montar_validador_texto,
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
from olist.composicao.barramento import montar_barramento
from olist.composicao.chat import montar_config_do_agente, montar_servico_chat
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
    montar_efeitos_reviews_da_app,
    montar_fabrica_fonte_reviews,
    montar_pipeline_reviews,
    montar_servico_reviews,
    montar_sinteticos,
)
from olist.dados.categoria_canonica import ler_nomes
from olist.dados.estado import (
    ArmazemConfigVersao,
    arquivo_do_estado,
    conectar,
    criar_politica_contato,
    pasta_do_ambiente,
)
from olist.dados.repositorio import conferir_banco_do_ambiente
from olist.llm.adaptadores.simulado import AdaptadorSimulado
from olist.llm.gateway import GatewayLLM
from olist.nucleo.acoes import RepositorioCardsEmMemoria
from olist.nucleo.caixa_do_chat import CaixaDoServicoCasos
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesSql, ServicoVersoes
from olist.observabilidade.log_estruturado import (
    LogEstruturado,
    RepositorioLogEmMemoria,
    agora_utc,
)

EVENTO_AVISO_ESTADO = "estado_aviso"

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


def montar_configuracao_viva(con: Conexao, relogio: Callable[[], datetime]) -> ConfiguracaoViva:
    """Configuração viva sobre ``config_versao`` do Estado (ADR-006). Com versões já gravadas, vale
    o que está no Estado e os arquivos de ``config/`` só valem na primeira subida."""
    viva = ConfiguracaoViva(
        ServicoVersoes(RepositorioVersoesSql(ArmazemConfigVersao(con)), relogio)
    )
    viva.iniciar(carregar_conjunto(), "carga-inicial")
    return viva


def app_do_ambiente(sellers_demo: Collection[str] = ()) -> Aplicacao:
    """Fábrica para o servidor (``uvicorn olist.composicao:app_do_ambiente --factory``).

    Os padrões são os restritivos do ADR-004: sem ``OLIST_AMBIENTE`` e ``OLIST_AUTH_MODO``
    explícitos (``demo`` e ``simulado``, como no ``.env.example``), a subida é recusada.
    O processo abre uma única conexão (ADR-007): a Carga em ``OLIST_BANCO`` (opcional; sem ela a
    conexão é em memória) mais o Estado em ``OLIST_ESTADO_DIR``. ``demo`` e ``sandbox`` criam o
    Estado na primeira subida e registram o aviso no log. ``piloto`` e ``expansao`` falham sem o
    Estado e sem o registro da D9. O log é em memória até o armazém de log existir: o registro se
    perde quando o processo termina.
    """
    ambiente = os.environ.get("OLIST_AMBIENTE", "piloto")
    repositorio_log = RepositorioLogEmMemoria()
    log = LogEstruturado(repositorio_log)

    def avisar(mensagem: str) -> None:
        log.registrar(
            correlacao=correlacao_aleatoria(),
            evento=EVENTO_AVISO_ESTADO,
            detalhes={"mensagem": mensagem},
        )

    raiz = Path.cwd()
    banco = os.environ.get("OLIST_BANCO")
    lgpd_md = raiz / "docs" / "governanca" / "lgpd.md"
    con = conectar(
        Path(banco) if banco else None,
        arquivo_do_estado(pasta_do_ambiente(raiz)),
        ambiente,
        lgpd_md=lgpd_md,
        avisar=avisar,
    )
    conferir_banco_do_ambiente(con, ambiente, com_banco=bool(banco))
    criar_politica_contato(con, ambiente, lgpd_md=lgpd_md, avisar=avisar)
    configuracao = montar_configuracao_viva(con, agora_utc)
    repositorio_cards = RepositorioCardsEmMemoria()
    # Uma só Fila de Análise Humana e um só Barramento para Reviews e Amigão (13.10).
    fila, barramento = montar_barramento(configuracao, log)
    # Um só Gateway_LLM: o Orcamento_LLM do Amigão conta a análise e o chat juntos.
    gateway = GatewayLLM({"simulado": AdaptadorSimulado()})
    sinteticos = montar_sinteticos()
    fonte_reviews = montar_fabrica_fonte_reviews(con, ambiente=ambiente, lgpd_md=lgpd_md)
    pipeline_reviews = montar_pipeline_reviews(
        configuracao=configuracao,
        log=log,
        ambiente=ambiente,
        con=con,
        fabrica_fonte=fonte_reviews,
        sinteticos=sinteticos,
        gateway=gateway,
    )
    nomes_categoria = ler_nomes()
    # Um só S6 para o texto editado e para a mensagem revalidada no ``aprovar`` (20.3).
    config_s6 = montar_config_validador_mensagem(sinteticos.termos, nomes_categoria)
    pipeline_mercado = montar_pipeline_mercado(
        configuracao=configuracao, con=con, gateway=gateway, nomes_categoria=nomes_categoria
    )
    agente_mercado = montar_agente_mercado(
        relatorio=montar_servico_relatorio_semanal(pipeline=pipeline_mercado, log=log, con=con),
        log=log,
    )
    servico_mercado = montar_servico_mercado(
        configuracao=configuracao,
        log=log,
        repositorio_cards=repositorio_cards,
        pipeline=pipeline_mercado,
        con=con,
        nomes_categoria=nomes_categoria,
        orquestrador=montar_orquestrador_mercado(
            configuracao=configuracao, log=log, agente=agente_mercado
        ),
    )
    servico_reativacao = montar_reativacao_da_app(
        configuracao=configuracao,
        log=log,
        repositorio_cards=repositorio_cards,
        con=con,
        barramento=barramento,
        sinteticos=sinteticos,
        config_validador=config_s6,
        ambiente=ambiente,
        lgpd_md=lgpd_md,
        gateway=gateway,
        assinante=pipeline_mercado.assinante,
        nomes_categoria=nomes_categoria,
    )
    servico_acoes = montar_servico_acoes(
        log=log,
        repositorio_cards=repositorio_cards,
        correlacao=correlacao_aleatoria,
        janela_reversao=lambda: configuracao.vigente().janela_reversao(),
        efeitos_reviews=montar_efeitos_reviews_da_app(
            con=con, pipeline=pipeline_reviews, fabrica_fonte=fonte_reviews, log=log
        ),
        efeitos_mercado=montar_efeitos_mercado_da_app(con=con),
        efeitos_reversao_mercado=montar_efeitos_reversao_mercado_da_app(con=con),
        validador_texto=montar_validador_texto(pipeline_reviews.config_validador, config_s6),
        efeitos_reativacao=montar_efeitos_reativacao_da_app(
            con=con, log=log, config_validador=config_s6, ambiente=ambiente, lgpd_md=lgpd_md
        ),
    )
    reviews = montar_servico_reviews(
        configuracao=configuracao,
        log=log,
        repositorio_cards=repositorio_cards,
        pipeline=pipeline_reviews,
        servico_acoes=servico_acoes,
        con=con,
        ambiente=ambiente,
        fila=fila,
        barramento=barramento,
        fabrica_fonte=fonte_reviews,
        sinteticos=sinteticos,
    )
    return criar_app(
        ambiente=ambiente,
        auth_modo=os.environ.get("OLIST_AUTH_MODO", "oidc"),
        log=log,
        sellers_demo=sellers_demo,
        servico_eliminacao=montar_servico_eliminacao(
            con, registro=log, repositorio_log=repositorio_log
        ),
        servico_amigao=montar_servico_amigao(
            con=con,
            configuracao=configuracao,
            log=log,
            repositorio_cards=repositorio_cards,
            pipeline=montar_pipeline_amigao(con=con, gateway=gateway),
            fabrica_emissor=barramento.emissor_para,
            armazem_historico=montar_armazem_historico_amigao(con),
            padrao_pendente=fila.padrao_pendente,
        ),
        servico_chat=montar_servico_chat(
            con=con,
            configuracao=configuracao,
            log=log,
            repositorio_cards=repositorio_cards,
            gateway=gateway,
            caixa_reviews=CaixaDoServicoCasos(reviews.casos),
            fonte_mercado=montar_fonte_mercado(servico_mercado, nomes_categoria),
            servico_reativacao=servico_reativacao,
        ),
        servico_mercado=servico_mercado,
        servico_reativacao=servico_reativacao,
        servico_acoes=servico_acoes,
        servico_casos=reviews.casos,
        servico_rascunhos=reviews.rascunhos,
        servico_reviews=reviews,
        configuracao=configuracao,
    )
