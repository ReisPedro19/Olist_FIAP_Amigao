"""Montagem do que vem do ambiente: a conexão única do processo e a configuração viva (ADR-004,
ADR-006, ADR-007, ADR-008; tarefa #408).

``app_do_ambiente`` (em ``composicao/__init__.py``) lê as variáveis de ambiente e chama estas
funções. Sem regra de negócio: só constrói e liga. Erro de montagem sobe como está.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from olist.api.app import correlacao_aleatoria
from olist.composicao.amigao import Conexao
from olist.dados.estado import (
    ArmazemConfigVersao,
    arquivo_do_estado,
    conectar,
    criar_politica_contato,
    pasta_do_ambiente,
)
from olist.dados.repositorio import conferir_banco_do_ambiente
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesSql, ServicoVersoes
from olist.observabilidade.log_estruturado import LogEstruturado

EVENTO_AVISO_ESTADO = "estado_aviso"


def montar_configuracao_viva(con: Conexao, relogio: Callable[[], datetime]) -> ConfiguracaoViva:
    """Configuração viva sobre ``config_versao`` do Estado (ADR-006). Com versões já gravadas, vale
    o que está no Estado e os arquivos de ``config/`` só valem na primeira subida."""
    viva = ConfiguracaoViva(
        ServicoVersoes(RepositorioVersoesSql(ArmazemConfigVersao(con)), relogio)
    )
    viva.iniciar(carregar_conjunto(), "carga-inicial")
    return viva


def montar_conexao_do_ambiente(
    *,
    raiz: Path,
    ambiente: str,
    banco: str | None,
    lgpd_md: Path,
    log: LogEstruturado,
    conectar: Callable[..., Conexao] = conectar,
) -> Conexao:
    """A conexão única do processo (ADR-007): a Carga em ``banco`` (sem ela, em memória) mais o
    Estado em ``OLIST_ESTADO_DIR``. ``demo`` e ``sandbox`` criam o Estado na primeira subida e
    registram o aviso no log. ``piloto`` e ``expansao`` falham sem o Estado e sem o registro da D9.
    ``conectar`` é argumento para ``app_do_ambiente`` repassar o nome do pacote, que os testes
    trocam."""

    def avisar(mensagem: str) -> None:
        log.registrar(
            correlacao=correlacao_aleatoria(),
            evento=EVENTO_AVISO_ESTADO,
            detalhes={"mensagem": mensagem},
        )

    con = conectar(
        Path(banco) if banco else None,
        arquivo_do_estado(pasta_do_ambiente(raiz)),
        ambiente,
        lgpd_md=lgpd_md,
        avisar=avisar,
    )
    conferir_banco_do_ambiente(con, ambiente, com_banco=bool(banco))
    criar_politica_contato(con, ambiente, lgpd_md=lgpd_md, avisar=avisar)
    return con
