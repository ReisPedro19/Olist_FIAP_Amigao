"""Peças do Reviews + Alertas ligadas ao Estado e ao Barramento (ADR-008; #406).

Saiu de ``composicao/reviews.py`` quando ele chegou a 300 linhas (regra 5 do ADR-008). Sem regra
de negócio: só constrói e liga.

- ``caso_review`` e ``chave_id`` da carga, com um cursor por operação (o cursor do DuckDB não se
  divide entre threads), e a gravação do opt-out.
- ``montar_efeitos_reviews_da_app``: efeitos das ações do Reviews no Serviço de Ações.
- ``montar_caixa_de_sinais_detector`` e ``montar_notas_do_caso``: o consumidor do destino
  ``detector_atraso`` no Barramento e as notas de sinal do Card do caso (FE Req 24.1, Req 20.2).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date, datetime
from functools import partial
from typing import Any, cast

from olist.agentes.reviews.acoes import EfeitoReview, criar_efeitos, criar_sincronizador_do_caso
from olist.agentes.reviews.adaptadores import (
    ArmazemSobDemanda,
    FonteSobDemanda,
    GravadorOptOutPorFuncao,
)
from olist.agentes.reviews.casos import AbridorDeCasos, ArmazemCasos, CasoAberto
from olist.agentes.reviews.pipeline import FabricaFonte, PipelineReviews
from olist.agentes.reviews.sinais_contexto import (
    DESTINO_SINAIS,
    CaixaDeSinaisDetector,
    notas_do_caso,
)
from olist.api.card_review import NotasDoCaso
from olist.composicao.acoes import montar_efeitos_reviews
from olist.composicao.amigao import Conexao, montar_data_da_carga
from olist.composicao.rascunhos import montar_efeito_gerar_rascunho
from olist.dados.estado import ArmazemCasoReview, ErroEstado
from olist.dados.politica_contato import registrar_opt_out
from olist.dados.repositorio import FonteLeitura
from olist.dados.retencao import chave_atual_da_carga
from olist.nucleo.acoes import EfeitoAcao
from olist.nucleo.barramento import Barramento
from olist.nucleo.estados_card import TIPO_REVIEW, proximo_estado
from olist.observabilidade.log_estruturado import LogEstruturado, agora_utc


def _armazem_do_cursor(con: Conexao) -> ArmazemCasos:
    """``caso_review`` num cursor novo: o cursor do DuckDB não se divide entre threads."""
    return cast(ArmazemCasos, ArmazemCasoReview(con.cursor()))


def montar_armazem_casos_por_operacao(con: Conexao) -> ArmazemSobDemanda:
    return ArmazemSobDemanda(partial(_armazem_do_cursor, con))


def montar_chave_id_da_carga(con: Conexao) -> str:
    chave = chave_atual_da_carga(con.cursor())
    if chave is None:
        raise ErroEstado("sem chave_id da carga: não há como gravar o opt-out")
    return chave


def montar_opt_out_no_estado(con: Conexao) -> partial[None]:
    return partial(_gravar_opt_out, con)


def _gravar_opt_out(con: Conexao, *argumentos: Any) -> None:
    registrar_opt_out(con.cursor(), *argumentos)


def montar_caixa_de_sinais_detector(barramento: Barramento | None = None) -> CaixaDeSinaisDetector:
    """Caixa dos sinais do destino ``detector_atraso``, registrada como consumidor do Barramento.
    Sem ela, o ``risco_logistico_alto`` do Amigão vira ``sinal_sem_consumidor``."""
    caixa = CaixaDeSinaisDetector()
    if barramento is not None:
        barramento.registrar_consumidor(DESTINO_SINAIS, caixa.receber)
    return caixa


def montar_notas_do_caso(
    caixa: CaixaDeSinaisDetector, fabrica_fonte: Callable[[], FonteLeitura]
) -> NotasDoCaso:
    """Porta ``NotasDoCaso`` do Card do caso: os sinais da caixa e a rota pela fonte do Reviews."""
    return partial(notas_do_caso, caixa.sinais, fabrica_fonte)


def _sem_card(caso: CasoAberto) -> Mapping[str, Any]:
    raise LookupError("este Abridor só registra ação: o Card do caso nasce na varredura")


def montar_efeitos_reviews_da_app(
    *,
    con: Conexao,
    pipeline: PipelineReviews,
    fabrica_fonte: FabricaFonte,
    log: LogEstruturado,
    data_referencia: Callable[[], date] | None = None,
    relogio: Callable[[], datetime] = agora_utc,
) -> Mapping[str, EfeitoAcao]:
    """Efeitos do Reviews por tipo de ação, na porta ``EfeitoAcao`` do Serviço de Ações.

    ``gerar_rascunho`` roda S6 e S7 (R-19). ``aprovar`` e ``editar`` conferem o contato antes de
    registrar a ação (#324). ``registrar_pedido_opt_out`` grava em ``opt_out`` (Req 21.4). O
    estado de destino vai a ``caso_review`` (#405). ``caso_review`` usa um cursor por operação."""
    hoje = data_referencia if data_referencia is not None else partial(montar_data_da_carga, con)
    abridor = AbridorDeCasos(
        armazem=montar_armazem_casos_por_operacao(con),
        relogio=relogio,
        chave_id=partial(montar_chave_id_da_carga, con),
        construtor_card=_sem_card,
        publicar=lambda evento: None,
        log=log,
    )
    sincronizar = criar_sincronizador_do_caso(
        casos=abridor, destino_do_caso=partial(proximo_estado, TIPO_REVIEW), data_referencia=hoje
    )
    efeitos: Mapping[str, EfeitoReview] = criar_efeitos(
        gravador=GravadorOptOutPorFuncao(
            montar_opt_out_no_estado(con), partial(montar_chave_id_da_carga, con)
        ),
        casos=abridor,
        instante=relogio,
        fonte=FonteSobDemanda(fabrica_fonte),
        data_referencia=hoje,
        sincronizar=sincronizar,
    )
    return {
        **montar_efeitos_reviews(efeitos),
        "gerar_rascunho": montar_efeito_gerar_rascunho(
            pipeline.gerador_de_rascunhos(), sincronizar
        ),
    }
