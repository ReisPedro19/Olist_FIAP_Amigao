"""Ligação dos serviços da aplicação de produção (ADR-008; Req 1.6, 24.2, 24.3; tarefa #408).

``montar_app`` recebe a conexão, a configuração viva e o log já montados por ``app_do_ambiente``
(``composicao/__init__.py``), monta cada agente pelo seu ``montar_*`` e entrega tudo a
``criar_app``. As peças que os testes trocam no pacote (``criar_app``,
``RepositorioCardsEmMemoria`` e ``montar_servico_acoes``) chegam aqui por argumento nomeado, e
``app_do_ambiente`` repassa os nomes do pacote. Sem regra de negócio: só constrói e liga.
Rota ou peça nova entra aqui, e o ``__init__`` não cresce.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Sequence
from pathlib import Path

from olist.api.app import Aplicacao, correlacao_aleatoria, criar_app
from olist.api.eventos_memoria import CanalEventosEmMemoria
from olist.composicao.acoes import (
    montar_config_validador_mensagem,
    montar_servico_acoes,
    montar_validador_texto,
)
from olist.composicao.amigao import (
    Conexao,
    montar_armazem_historico_amigao,
    montar_pipeline_amigao,
    montar_servico_amigao,
)
from olist.composicao.barramento import montar_barramento
from olist.composicao.chat import montar_servico_chat
from olist.composicao.console_admin import montar_console_admin
from olist.composicao.eliminacao import montar_servico_eliminacao
from olist.composicao.indicadores import montar_servico_indicadores
from olist.composicao.llm import montar_gateway_llm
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
from olist.composicao.metricas import montar_servico_metricas
from olist.composicao.painel import (
    montar_aviso_de_versao,
    montar_catalogo_categorias,
    montar_fontes_contexto,
    montar_servico_cards,
)
from olist.composicao.pdca import montar_servico_pdca
from olist.composicao.reativacao import montar_reativacao_da_app
from olist.composicao.reativacao_app import (
    montar_efeitos_reativacao_da_app,
    montar_validade_reclamacao,
)
from olist.composicao.reviews import (
    montar_fabrica_fonte_reviews,
    montar_pipeline_reviews,
    montar_servico_reviews,
    montar_sinteticos,
)
from olist.composicao.reviews_app import montar_efeitos_reviews_da_app
from olist.dados.categoria_canonica import ler_nomes
from olist.llm.orcamento import OrcamentoLLM
from olist.llm.registro_log import RegistroNoLog
from olist.nucleo.acoes import (
    RepositorioAcoesEmMemoria,
    RepositorioCardsEmMemoria,
    RepositorioFeedbackEmMemoria,
    ServicoAcoes,
)
from olist.nucleo.caixa_do_chat import CaixaDoServicoCasos
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.observabilidade.log_estruturado import (
    LogEstruturado,
    RegistroAutoria,
    RepositorioLogEmMemoria,
)


def montar_app(
    *,
    ambiente: str,
    auth_modo: str,
    sellers_demo: Collection[str],
    con: Conexao,
    configuracao: ConfiguracaoViva,
    log: LogEstruturado,
    repositorio_log: RepositorioLogEmMemoria,
    lgpd_md: Path,
    repositorio_cards: RepositorioCardsEmMemoria,
    autoria: RegistroAutoria | None = None,
    ids_demo: Sequence[str] | None = None,
    montar_acoes: Callable[..., ServicoAcoes] = montar_servico_acoes,
    criar: Callable[..., Aplicacao] = criar_app,
) -> Aplicacao:
    """Monta os serviços de todos os agentes sobre a conexão única e chama ``criar``.

    ``autoria`` é o ``RegistroAutoria`` dado ao ``log``: a API o alimenta e ``GET /v1/log`` filtra
    o seller por ele (tarefa 21.5). ``ids_demo`` (``OLIST_SELLERS_DEMO``) escolhe as
    Personas_Seller; sem ele, saem da carga (FUM-2)."""

    def modo_simulado() -> bool:
        """Modo_Simulado da Configuracao_Global vigente, lido a cada uso (Req 36.4, 36.7)."""
        return configuracao.vigente().modo_simulado()

    # Uma só Fila de Análise Humana e um só Barramento para Reviews e Amigão (13.10).
    fila, barramento = montar_barramento(configuracao, log)
    # Um só Gateway_LLM: o Orcamento_LLM do Amigão conta a análise e o chat juntos. Os adaptadores
    # reais só são chamados fora do Modo_Simulado, com perfil ativo na cadeia e segredo presente.
    # Os eventos do Gateway vão ao Log_Estruturado, de onde ``v_metricas_llm`` lê as chamadas
    # (21.2), e o mesmo ``OrcamentoLLM`` atende ``GET /v1/admin/orcamento-llm``.
    console_admin = montar_console_admin(
        ambiente=ambiente, configuracao=configuracao, lgpd_md=lgpd_md
    )
    registro_llm = RegistroNoLog(log)
    orcamento = OrcamentoLLM(registro=registro_llm)
    # Modo_Simulado ligado ou perfil inativo: nenhum adaptador real é chamado (Req 36.1, 34.6).
    gateway = montar_gateway_llm(
        modo_simulado=modo_simulado,
        perfil_ativo=console_admin.perfil_ativo,
        registro=registro_llm,
        orcamento=orcamento,
    )
    # Os repositórios de ações e de feedback são lidos também por ``GET /v1/metricas`` (21.2).
    # Um só canal SSE: o Serviço de Ações publica e GET /v1/stream/eventos lê (FUM-3).
    eventos = CanalEventosEmMemoria()
    configuracao.observar(montar_aviso_de_versao(eventos))  # config.versao_mudou (Req 46.3)
    acoes = RepositorioAcoesEmMemoria()
    feedback = RepositorioFeedbackEmMemoria()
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
            configuracao=configuracao, log=log, agente=agente_mercado, modo_simulado=modo_simulado
        ),
        modo_simulado=modo_simulado,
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
        modo_simulado=modo_simulado,
    )
    servico_acoes = montar_acoes(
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
            con=con,
            log=log,
            config_validador=config_s6,
            validade_reclamacao_dias=montar_validade_reclamacao(configuracao),
            ambiente=ambiente,
            lgpd_md=lgpd_md,
        ),
        acoes=acoes,
        feedback=feedback,
        eventos=eventos,
    )
    servico_metricas = montar_servico_metricas(
        con=con,
        configuracao=configuracao,
        log=log,
        repositorio_cards=repositorio_cards,
        acoes=acoes,
        feedback=feedback,
        orcamento=orcamento,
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
        modo_simulado=modo_simulado,
        publicador=eventos,  # caso.novo no mesmo canal SSE (Req 15.5, 46.3)
    )
    return criar(
        ambiente=ambiente,
        auth_modo=auth_modo,
        log=log,
        sellers_demo=sellers_demo,
        fontes_contexto=montar_fontes_contexto(
            con=con,
            configuracao=configuracao,
            modo_simulado=modo_simulado,
            assinante=pipeline_mercado.assinante,
            ids_demo=ids_demo,
        ),
        fonte_eventos=eventos,
        servico_cards=montar_servico_cards(con=con, repositorio_cards=repositorio_cards),
        catalogo_categorias=montar_catalogo_categorias(con=con, nomes_categoria=nomes_categoria),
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
            modo_simulado=modo_simulado,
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
        servico_metricas=servico_metricas,
        # Indicadores e tela Início (21.3): leem os Cards já guardados, sem rodar pipeline.
        servico_indicadores=montar_servico_indicadores(
            con=con,
            configuracao=configuracao,
            repositorio_cards=repositorio_cards,
            assinante=pipeline_mercado.assinante,
        ),
        # Checkpoint PDCA mensal (21.4): grava o snapshot dos indicadores e lê as métricas do
        # mesmo ``ServicoMetricas`` de ``GET /v1/metricas``. Não muda configuração.
        servico_pdca=montar_servico_pdca(
            con=con, configuracao=configuracao, log=log, metricas=servico_metricas
        ),
        configuracao=configuracao,
        console_admin=console_admin,
        fila_analise_humana=fila,
        autoria=autoria,
    )
