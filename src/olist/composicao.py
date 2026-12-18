"""Raiz de composição da aplicação (ADR-008, emenda ao ADR-003; Req 1.6, 24.2, 24.3, 2.8, 36.6).

É o único módulo que importa as seis camadas ao mesmo tempo. Só monta: constrói objetos e os liga
por construtor, e entrega o resultado a ``criar_app``. Não tem regra de negócio, e as regras de
``tests/arquitetura/test_camadas.py`` (regra 10) o mantêm assim: sem ``class``, ``for``, ``while``,
``try`` nem comprehension, no máximo 300 linhas, sem ``duckdb``, ``fastapi``, SDK de provedor nem
relógio do sistema, e nenhuma camada o importa. Passou de 300 linhas, vira o pacote ``composicao/``.
Erro de montagem sobe como está: falhar na subida é melhor do que responder 500 depois.

Cada agente tem o seu ``montar_servico_<agente>``, com os padrões de produção e argumentos nomeados
para o teste trocar qualquer peça. Teste e produção passam pelo mesmo caminho de montagem.

Servidor: ``uvicorn olist.composicao:app_do_ambiente --factory``.
"""

from __future__ import annotations

import os
import time
import uuid
from collections.abc import Callable, Collection, Mapping
from datetime import date, datetime, timedelta
from operator import itemgetter
from pathlib import Path
from typing import Any

from olist.agentes.amigao import s3_estimador_frete as s3
from olist.agentes.amigao import s4_risco_logistico as s4
from olist.agentes.amigao.pipeline import AGENTE_ID as AGENTE_AMIGAO
from olist.agentes.amigao.pipeline import AgenteAmigao, FabricaFonte, PipelineAmigao
from olist.agentes.amigao.s1_normalizador import Mapeador
from olist.api.app import Aplicacao, correlacao_aleatoria, criar_app
from olist.api.montador_card import MontadorCard
from olist.api.rotas.amigao import ServicoAmigao
from olist.dados.cache import CacheTTL
from olist.dados.categoria_canonica import mapeador_preguicoso
from olist.dados.estado import (
    ArmazemConfigVersao,
    ErroEstado,
    arquivo_do_estado,
    conectar,
    criar_politica_contato,
    data_referencia_da_carga,
    pasta_do_ambiente,
)
from olist.dados.repositorio import RepositorioDuckDB, conferir_banco_do_ambiente
from olist.dados.retencao import (
    RegistroLog,
    ResultadoEliminacao,
    TabelaLog,
    eliminar_titular,
    tabelas_duckdb,
)
from olist.llm.adaptadores.simulado import AdaptadorSimulado
from olist.llm.gateway import GatewayLLM
from olist.nucleo.acoes import RepositorioCards, RepositorioCardsEmMemoria
from olist.nucleo.composicao_amigao import parametros_da_versao
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesSql, ServicoVersoes
from olist.nucleo.orquestrador import EmitirSinal, Envelope, Orquestrador
from olist.observabilidade.log_estruturado import (
    LogEstruturado,
    RepositorioLogEmMemoria,
    agora_utc,
)

EVENTO_AVISO_ESTADO = "estado_aviso"
EVENTO_SINAL_DESCARTADO = "sinal_descartado"
VISAO_CATEGORIAS = "v_amigao_produto"

# ``con`` é a conexão única do processo (ADR-007). O tipo do DuckDB não entra aqui (regra 5).
Conexao = Any
FabricaEmissor = Callable[[Envelope], EmitirSinal]


def _data_da_carga(con: Conexao) -> date:
    """Data_Referencia da carga aberta na conexão. Sem ela, o pedido falha, sem a data atual."""
    dia = data_referencia_da_carga(con.cursor())
    if dia is None:
        raise ErroEstado("sem Data_Referencia: rode a Carga_CSV ou informe a data")
    return dia


def _fabrica_fonte(con: Conexao | None) -> FabricaFonte:
    """Fonte do Amigão sobre a conexão única. Cada uso ganha o seu cursor: o DuckDB não divide
    uma conexão entre as threads de S2, S3 e S4. Só ``v_amigao_*`` e as consultas do Amigão."""
    if con is None:
        raise ValueError("sem conexão nem fabrica_fonte: não há de onde ler os dados")
    return lambda: RepositorioDuckDB("amigao", con.cursor())


def montar_fabrica_emissor_descartado(log: LogEstruturado) -> FabricaEmissor:
    """Emissor de sinais para quando o Barramento não está montado na aplicação.

    Registra no Log_Estruturado só o tipo e o motivo (nunca o payload, que traz o
    ``cliente_pseudo``) e descarta o sinal. Quando a aplicação ganhar o Barramento, a raiz o liga
    aqui, e este emissor deixa de ser o padrão.
    """

    def fabrica(envelope: Envelope) -> EmitirSinal:
        def emitir(sinal: Mapping[str, Any]) -> None:
            log.registrar(
                correlacao=envelope.correlacao,
                evento=EVENTO_SINAL_DESCARTADO,
                agente=envelope.agente,
                versao_config=envelope.versao_config,
                detalhes={"tipo": sinal.get("tipo"), "motivo": "barramento_nao_montado"},
            )

        return emitir

    return fabrica


def montar_pipeline_amigao(
    *,
    con: Conexao | None = None,
    fabrica_fonte: FabricaFonte | None = None,
    mapeador: Mapeador | None = None,
    gateway: GatewayLLM | None = None,
    cache_frete: CacheTTL | None = None,
    cache_risco: CacheTTL | None = None,
    relogio: Callable[[], datetime] = agora_utc,
    relogio_monotonico: Callable[[], float] = time.monotonic,
) -> PipelineAmigao:
    """Pipeline S1 a S6 do Amigão com os padrões de produção (ADR-008).

    Fonte: ``dados.repositorio`` sobre ``con``. Mapeador: as Categorias_Canonicas de
    ``v_amigao_produto``, lidas na primeira análise. Gateway: só o ``AdaptadorSimulado`` até
    haver provedor real. Caches: ``CacheTTL`` com 24 h no S3 e 12 h no S4. Tudo troca por nome.
    """
    fonte = fabrica_fonte if fabrica_fonte is not None else _fabrica_fonte(con)
    return PipelineAmigao(
        mapear=mapeador
        if mapeador is not None
        else mapeador_preguicoso(
            lambda: map(
                itemgetter("categoria_canonica"),
                fonte().ler(VISAO_CATEGORIAS, ["categoria_canonica"]),
            )
        ),
        fabrica_fonte=fonte,
        gateway=gateway if gateway is not None else GatewayLLM({"simulado": AdaptadorSimulado()}),
        cache_frete=cache_frete
        if cache_frete is not None
        else CacheTTL(ttl=timedelta(hours=s3.TTL_CACHE_HORAS), relogio=relogio),
        cache_risco=cache_risco
        if cache_risco is not None
        else CacheTTL(ttl=timedelta(hours=s4.TTL_CACHE_HORAS), relogio=relogio),
        relogio_monotonico=relogio_monotonico,
    )


def montar_servico_amigao(
    *,
    configuracao: ConfiguracaoViva,
    log: LogEstruturado,
    repositorio_cards: RepositorioCards,
    con: Conexao | None = None,
    pipeline: PipelineAmigao | None = None,
    data_referencia: Callable[[], date] | None = None,
    relogio: Callable[[], datetime] = agora_utc,
    relogio_monotonico: Callable[[], float] = time.monotonic,
    gerar_card_id: Callable[[], str] | None = None,
    modo_simulado: Callable[[], bool] = lambda: True,
    fabrica_emissor: FabricaEmissor | None = None,
) -> ServicoAmigao:
    """Serviço de ``POST /v1/agentes/amigao/analises``: Orquestrador, agente e Montador de Card.

    ``modo_simulado`` é ``True`` por padrão (pergunta 6 do ADR-008): a resposta sai com
    ``modo_simulado: true`` até a Cadeia_Fallback real entrar. Sem ``data_referencia``, vale a
    da carga em ``con``. Sem ``fabrica_emissor``, os sinais vão ao emissor que descarta.
    """
    agente = AgenteAmigao(
        pipeline
        if pipeline is not None
        else montar_pipeline_amigao(
            con=con, relogio=relogio, relogio_monotonico=relogio_monotonico
        ),
        parametros_da_versao(configuracao),
    )
    orquestrador = Orquestrador(
        configuracao,
        log,
        {AGENTE_AMIGAO: agente},
        relogio=relogio,
        fabrica_emissor=fabrica_emissor
        if fabrica_emissor is not None
        else montar_fabrica_emissor_descartado(log),
        modo_simulado=modo_simulado,
    )
    return ServicoAmigao(
        orquestrador=orquestrador,
        montador=MontadorCard(log),
        log=log,
        data_referencia=data_referencia
        if data_referencia is not None
        else lambda: _data_da_carga(con),
        relogio_monotonico=relogio_monotonico,
        gerar_card_id=gerar_card_id
        if gerar_card_id is not None
        else lambda: f"card-amigao-{uuid.uuid4().hex[:16]}",
        repositorio_cards=repositorio_cards,
    )


def montar_servico_eliminacao(
    con: Conexao,
    *,
    registro: RegistroLog,
    repositorio_log: RepositorioLogEmMemoria,
    data_referencia: Callable[[], date | None] | None = None,
) -> Callable[..., ResultadoEliminacao]:
    """Serviço de ``POST /v1/admin/titulares/{p}/eliminacao`` sobre o Estado (ADR-006; Req 47.4).

    Liga ``dados.retencao`` à conexão única do processo. As tabelas são lidas a cada pedido, então
    só entram as que têm DDL no Estado. O pseudônimo nunca vai ao log nem à resposta. Sem
    Data_Referencia (nem injetada, nem em ``carga_meta`` ou ``qualidade_carga``) o pedido falha,
    sem usar a data atual.
    """
    fonte = data_referencia or (lambda: data_referencia_da_carga(con))

    def servico(*, cliente_pseudo: str, ator: str, correlacao: str) -> ResultadoEliminacao:
        dia = fonte()
        if dia is None:
            raise ErroEstado("sem Data_Referencia: rode a Carga_CSV ou informe a data")
        return eliminar_titular(
            cliente_pseudo=cliente_pseudo,
            tabelas=[*tabelas_duckdb(con), TabelaLog.em_memoria(repositorio_log)],
            data_referencia=dia,
            registro=registro,
            correlacao=correlacao,
            ator=ator,
        )

    return servico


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
            repositorio_cards=RepositorioCardsEmMemoria(),
        ),
        configuracao=configuracao,
    )
