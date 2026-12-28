"""Montagem das rotas de abertura do Painel (FUM-1 a FUM-3; ADR-008; Req 37.3, 37.11, 46.1,
46.3; FE Req 10.5).

Liga à conexão única, à configuração viva e ao repositório de Cards:

- ``montar_fontes_contexto``: ``GET /v1/sellers`` e ``GET /v1/contexto``. As Personas_Seller saem
  da carga (``dados.personas``), lidas uma vez na subida, com o portão do Olist Plus na
  Data_Referencia da carga. As mesmas personas entram no ``X-Demo-Usuario`` (``criar_app``).
- ``montar_servico_cards``: ``GET /v1/cards`` e ``GET /v1/cards/{card_id}`` sobre o mesmo
  repositório em que os agentes e o Serviço de Ações gravam.
- ``montar_catalogo_categorias``: ``GET /v1/categorias`` com as Categorias_Canonicas de
  ``v_amigao_produto`` e o rótulo de ``config/categorias_nome.yaml``.
- ``montar_aviso_de_versao``: cada versão nova da configuração (Console_Admin ou rollback) vira o
  evento SSE ``config.versao_mudou``, só para o Administrador (Req 46.3), com os campos de
  ``config_versao`` (``EventoConfigVersaoMudou``).

Sem regra de negócio: só constrói e liga.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date
from functools import partial
from operator import itemgetter
from typing import Final

from olist.api.montador_card import violacoes_do_card
from olist.api.rotas.categorias import CatalogoCategorias
from olist.api.rotas.contexto import FontesDeContexto, PersonasDaCarga
from olist.api.rotas.stream import EventoSse, PublicadorEventos
from olist.composicao.amigao import VISAO_CATEGORIAS, Conexao, montar_data_da_carga
from olist.dados.categoria_canonica import nome_exibicao
from olist.dados.estado import data_referencia_da_carga
from olist.dados.indicadores import seller_na_carga
from olist.dados.personas import personas_da_carga
from olist.dados.repositorio import RepositorioDuckDB
from olist.dados.transacao import com_cursor
from olist.nucleo.acoes import RepositorioCardsEmMemoria
from olist.nucleo.cards import ServicoCards
from olist.nucleo.configuracao.recarga import ConfiguracaoViva, ObservadorVersao
from olist.nucleo.configuracao.versoes import VersaoConfiguracao

TIPO_EVENTO_VERSAO: Final = "config.versao_mudou"


def montar_fontes_contexto(
    *,
    con: Conexao,
    configuracao: ConfiguracaoViva,
    modo_simulado: Callable[[], bool],
    assinante: Callable[[str, date | None], bool],
    ids_demo: Sequence[str] | None,
) -> FontesDeContexto:
    """Fontes de ``/v1/sellers`` e ``/v1/contexto``. ``ids_demo`` é ``OLIST_SELLERS_DEMO`` lido;
    sem ele, os sellers de maior volume da carga (``dados.personas``)."""
    dia = com_cursor(con, data_referencia_da_carga)
    return FontesDeContexto(
        personas=PersonasDaCarga(
            com_cursor(con, partial(personas_da_carga, ids=ids_demo)),
            partial(_assinante_no_dia, assinante, dia),
        ),
        configuracao=configuracao,
        data_referencia=partial(montar_data_da_carga, con),
        modo_simulado=modo_simulado,
    )


def _assinante_no_dia(
    assinante: Callable[[str, date | None], bool], dia: date | None, seller_id: str
) -> bool:
    return assinante(seller_id, dia)


def montar_servico_cards(
    *, con: Conexao, repositorio_cards: RepositorioCardsEmMemoria
) -> ServicoCards:
    """Leitura dos Cards guardados. O seller existe se está em ``v_mercado_seller``."""
    return ServicoCards(
        repositorio=repositorio_cards,
        card_valido=lambda card: not violacoes_do_card(card),
        seller_existe=lambda seller_id: com_cursor(
            con, partial(seller_na_carga, seller_id=seller_id)
        ),
    )


def montar_catalogo_categorias(
    *, con: Conexao, nomes_categoria: Mapping[str, str]
) -> CatalogoCategorias:
    """Categorias_Canonicas que o S1 aceita, lidas na primeira chamada (a carga não muda)."""
    return CatalogoCategorias(
        valores=lambda: map(
            itemgetter("categoria_canonica"),
            RepositorioDuckDB("amigao", con.cursor()).ler(VISAO_CATEGORIAS, ["categoria_canonica"]),
        ),
        rotulo=partial(_rotulo, nomes_categoria),
    )


def _rotulo(nomes: Mapping[str, str], categoria: str) -> str:
    return nome_exibicao(categoria, nomes)


def montar_aviso_de_versao(eventos: PublicadorEventos) -> ObservadorVersao:
    """``config.versao_mudou`` no canal SSE. Global (``seller_id`` nulo): a rota o entrega só ao
    Administrador. Sem conteúdo nem diff, que ficam no log (``config_alterada``)."""
    return partial(_publicar_versao, eventos)


def _publicar_versao(eventos: PublicadorEventos, versao: VersaoConfiguracao) -> None:
    ts = versao.ts if versao.ts.tzinfo is not None else versao.ts.replace(tzinfo=UTC)
    eventos.publicar(
        EventoSse(
            id=f"config-versao.{versao.versao}",
            tipo=TIPO_EVENTO_VERSAO,
            dados={
                "agente_id": versao.agente_id,
                "versao": versao.versao,
                "ts": ts.isoformat(),
                "responsavel": versao.responsavel,
            },
        )
    )
