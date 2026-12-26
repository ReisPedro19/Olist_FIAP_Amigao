"""Exemplos ponta a ponta do Olist Plus · Mercado (tarefa 18.11; Req 16.1, 16.2, 16.4, 16.9, 16.10,
16.11, 16.14, 17.1, 17.8 e 17.9).

Cada teste percorre o caminho de produção, montado como em ``olist.composicao.app_do_ambiente``:

- uma Carga_CSV de verdade (``carregar`` sobre CSVs mínimos, os mesmos geradores do S3) com as
  assinaturas sintéticas do relatório semanal;
- a conexão única do processo (``conectar``): a carga somente leitura e o Estado migrado num
  arquivo temporário, porque os efeitos das ações leem ``v_mercado_seller`` e gravam no Estado
  pela mesma conexão (o caso sem arquivo de Estado tem teste próprio no fim do arquivo);
- a configuração viva lida de um ``config/`` de teste (cópia do real, com o ``mercado.yaml``
  alterado só no que o teste diz), validada pelo Serviço de Configuração;
- ``montar_pipeline_mercado`` (S1 a S4) com o Gateway_LLM em Modo_Simulado,
  ``montar_servico_mercado`` (Montador de Card e Esquema_Card 1.1) e ``montar_servico_acoes``
  com os efeitos do Mercado.

A Data_Referencia, o identificador da carga, o instante e o relógio de intervalos são injetados.
Nada lê a data atual, e o bloqueio de sockets do ``tests/conftest.py`` vale para a sessão.

Os valores esperados das métricas e do perfil são calculados à mão no próprio teste, a partir das
vendas da fixture, sem passar pelo SQL. Os testes no fim do arquivo eram ``xfail(strict=True)``
dos defeitos achados nesta tarefa. Os três foram corrigidos (registro em ``docs/decisoes``:
``mercado-s4-explicador.md``, ``mercado-s3-ranking.md`` e ``mercado-api.md``) e viraram testes
de regressão.
"""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
import socket
import statistics
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any, Final

import duckdb
import pytest
import yaml

from olist.agentes.mercado import relatorio_semanal as rs
from olist.agentes.mercado.pipeline import AnaliseMercado, PipelineMercado
from olist.agentes.mercado.s3_concorrencia_ranking import Oportunidade
from olist.api.montador_card import violacoes_do_card
from olist.api.rotas.mercado import ServicoMercado
from olist.composicao.acoes import montar_servico_acoes
from olist.composicao.mercado import montar_pipeline_mercado, montar_servico_mercado
from olist.composicao.mercado_app import (
    montar_efeitos_mercado_da_app,
    montar_efeitos_reversao_mercado_da_app,
)
from olist.dados.estado import conectar
from olist.nucleo.acoes import PedidoAcao, RepositorioCardsEmMemoria, ServicoAcoes
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.modelos import ErroConfiguracao
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from olist.nucleo.estados_card import PayloadAcao
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.agentes.test_mercado_relatorio_semanal import _assinatura
from tests.agentes.test_mercado_s3_concorrencia_ranking import Venda, _banco, _cenario, _venda
from tests.api.apoio_mercado import ASSINANTE_SEM_PEDIDO, ASSINATURAS, CARGA, INSTANTE, REF
from tests.conftest import RedeBloqueadaError

RAIZ: Final = Path(__file__).resolve().parents[2]

#: Piso da fixture. O real é 30 pedidos por par (``limites.amostra_minima`` da Global), e o
#: ``mercado.yaml`` de teste o troca por este valor, pela configuração e não por código.
PISO: Final = 2

#: Assinante vigente com histórico só de beleza_saude x SP, em janeiro (ver ``_cenario``).
SELLER: Final = "s1"

#: O que os CSVs mínimos de ``_banco`` dizem: categoria de cada produto e UF de cada cliente.
CATEGORIA_DO_PRODUTO: Final = {"p1": "beleza_saude", "p2": "cama_mesa_banho", "p3": "esporte_lazer"}
UF_DO_CLIENTE: Final = {"cSP": "SP", "cRJ": "RJ"}
#: Identificadores e CEP de cliente da fixture: não podem aparecer em Card nenhum.
DADOS_DE_CLIENTE: Final = ("cSP", "cRJ", "uSP", "uRJ", "01000")

#: Ações de cada estado do Card ``mercado_oportunidade`` (``ciclo_de_vida.json``, R-18).
FEEDBACK: Final = ["feedback_util", "feedback_nao_util"]
ACOES_POR_ESTADO: Final = {
    "nova": ["seguir", "ignorar", "registrar_interesse", *FEEDBACK],
    "interesse": ["seguir", "ignorar", *FEEDBACK],
    "seguida": FEEDBACK,
    "ignorada": FEEDBACK,
}
#: Campos internos do S3 que só vão ao Log_Estruturado (Req 16.22): nunca ao Card.
CAMPOS_INTERNOS: Final = ("baixa_concentracao", "motivo_inclusao", "omitidas_por_corte")

#: Passo do relógio de intervalos injetado: cada etapa dura 5 ms.
PASSO_S: Final = 0.005


# ================================================================================ montagem


def _mesclar(base: dict[str, Any], mudancas: Mapping[str, Any]) -> dict[str, Any]:
    for chave, valor in mudancas.items():
        if isinstance(valor, Mapping) and isinstance(base.get(chave), dict):
            _mesclar(base[chave], valor)
        else:
            base[chave] = copy.deepcopy(valor)
    return base


def _documento_mercado(mudancas: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """O ``config/agentes/mercado.yaml`` real, com o piso da fixture e as ``mudancas``."""
    doc = yaml.safe_load((RAIZ / "config" / "agentes" / "mercado.yaml").read_text("utf-8"))
    _mesclar(doc, {"limites": {"amostra_minima": PISO}})
    return _mesclar(doc, mudancas or {})


def _pasta_config(destino: Path, mudancas: Mapping[str, Any] | None = None) -> Path:
    """Cópia de ``config/`` com o ``mercado.yaml`` de teste."""
    pasta = destino / "config"
    shutil.copytree(RAIZ / "config", pasta)
    texto = yaml.safe_dump(_documento_mercado(mudancas), allow_unicode=True, sort_keys=False)
    (pasta / "agentes" / "mercado.yaml").write_text(texto, encoding="utf-8")
    return pasta


def _configuracao(pasta: Path) -> ConfiguracaoViva:
    """Configuração viva como a da aplicação: ``iniciar`` passa pelo Serviço de Configuração."""
    viva = ConfiguracaoViva(ServicoVersoes(RepositorioVersoesEmMemoria(), lambda: INSTANTE))
    viva.iniciar(carregar_conjunto(pasta), "teste-18.11")
    return viva


def _carga(destino: Path, vendas: Sequence[Venda], itens_extras: Sequence[Venda] = ()) -> Path:
    """Carga_CSV dos CSVs mínimos, com as assinaturas do apoio da API do Mercado.

    ``itens_extras`` são segundos itens de pedidos que já estão em ``vendas`` (mesmo número). O
    gerador do S3 escreve um item por pedido, então eles entram em ``order_items`` depois da carga,
    para o teste distinguir métrica por item de métrica por pedido."""
    destino.mkdir(parents=True)
    banco = _banco(destino, vendas)
    _assinatura(banco, *ASSINATURAS)
    if itens_extras:
        con = duckdb.connect(str(banco))
        try:
            for item, (n, seller, *_, produto, preco, frete) in enumerate(itens_extras, start=2):
                con.execute(
                    "INSERT INTO order_items VALUES (?, ?, ?, ?, TIMESTAMP '2018-09-01', ?, ?)",
                    [f"o{n}", item, produto, seller, Decimal(preco), Decimal(frete)],
                )
        finally:
            con.close()
    return banco


class RelogioDeIntervalos:
    """Relógio monotônico injetado: cada leitura avança ``PASSO_S`` segundos."""

    def __init__(self) -> None:
        self._agora = 0.0

    def __call__(self) -> float:
        self._agora += PASSO_S
        return self._agora


@dataclass
class Ambiente:
    """O Mercado montado pela composição de produção sobre a conexão única do processo."""

    con: duckdb.DuckDBPyConnection
    configuracao: ConfiguracaoViva
    pipeline: PipelineMercado
    servico: ServicoMercado
    acoes: ServicoAcoes
    log: RepositorioLogEmMemoria

    def analisar(self, seller: str = SELLER, ref: date | None = REF) -> AnaliseMercado:
        return self.pipeline.analisar(
            seller, ref, self.configuracao.vigente().versao, correlacao="c-18.11"
        )

    def oportunidades(self, seller: str = SELLER) -> dict[str, Any]:
        return self.servico.oportunidades(seller, correlacao="c-18.11")

    def agir(self, card: Mapping[str, Any], tipo: str, seller: str = SELLER) -> dict[str, Any]:
        return self.acoes.registrar(
            PedidoAcao(
                id_acao=f"acao-{tipo}-{card['card_id']}",
                tipo=tipo,
                card_id=str(card["card_id"]),
                versao_card=int(card["versao_card"]),
                payload=PayloadAcao(),
                usuario_id=f"seller:{seller}",
                seller_id=seller,
                correlacao="c-acao",
            )
        )

    def eventos(self, tipo: str) -> list[Any]:
        return [e for e in self.log.consultar() if e.evento == tipo]


MontarAmbiente = Callable[..., Ambiente]


@pytest.fixture
def montar_ambiente(tmp_path: Path) -> Iterator[MontarAmbiente]:
    """Fábrica de ``Ambiente``: cada chamada tem a sua carga, o seu Estado e o seu ``config/``."""
    abertas: list[duckdb.DuckDBPyConnection] = []
    contador = iter(range(1_000))

    def montar(
        vendas: Sequence[Venda] | None = None,
        *,
        itens_extras: Sequence[Venda] = (),
        mudancas: Mapping[str, Any] | None = None,
        carga_id: str | None = CARGA,
        data: date | None = REF,
    ) -> Ambiente:
        pasta = tmp_path / f"ambiente-{next(contador)}"
        banco = _carga(pasta / "carga", _cenario() if vendas is None else vendas, itens_extras)
        configuracao = _configuracao(_pasta_config(pasta, mudancas))
        con = conectar(banco, pasta / "estado" / "olist_estado.duckdb", "demo")
        abertas.append(con)
        repositorio_log = RepositorioLogEmMemoria()
        log = LogEstruturado(repositorio_log, lambda: INSTANTE)
        cards = RepositorioCardsEmMemoria()
        pipeline = montar_pipeline_mercado(
            configuracao=configuracao,
            con=con,
            carga_id=lambda: carga_id,
            relogio_monotonico=RelogioDeIntervalos(),
        )
        servico = montar_servico_mercado(
            configuracao=configuracao,
            log=log,
            repositorio_cards=cards,
            pipeline=pipeline,
            con=con,
            data_referencia=lambda: data,
        )
        acoes = montar_servico_acoes(
            log=log,
            repositorio_cards=cards,
            correlacao=lambda: "c-acao",
            instante=lambda: INSTANTE,
            efeitos_mercado=montar_efeitos_mercado_da_app(con=con, relogio=lambda: INSTANTE),
            efeitos_reversao_mercado=montar_efeitos_reversao_mercado_da_app(con=con),
        )
        return Ambiente(con, configuracao, pipeline, servico, acoes, repositorio_log)

    yield montar
    for con in abertas:
        con.close()


# ======================================================================== cálculo à mão


@dataclass(frozen=True)
class Item:
    """Uma linha de ``order_items`` com o pedido e o cliente, lida das tuplas da fixture."""

    pedido: int
    seller: str
    categoria: str
    uf: str
    status: str
    compra: datetime
    entrega: datetime
    preco: Decimal
    frete: Decimal


def _itens(vendas: Sequence[Venda], itens_extras: Sequence[Venda] = ()) -> list[Item]:
    return [
        Item(
            n,
            seller,
            CATEGORIA_DO_PRODUTO[produto],
            UF_DO_CLIENTE[cliente],
            status,
            datetime.fromisoformat(compra),
            datetime.fromisoformat(entrega),
            Decimal(preco),
            Decimal(frete),
        )
        for n, seller, cliente, status, compra, entrega, produto, preco, frete in [
            *vendas,
            *itens_extras,
        ]
    ]


def _ate_o_fim_do_dia(item: Item, ref: date = REF) -> bool:
    return item.status == "delivered" and item.compra < datetime.combine(
        ref + timedelta(days=1), datetime.min.time()
    )


def _na_janela_de_90_dias(item: Item, ref: date = REF) -> bool:
    inicio = datetime.combine(ref - timedelta(days=90), datetime.min.time())
    return _ate_o_fim_do_dia(item, ref) and item.compra >= inicio


def _arredondar(valor: Fraction | Decimal, casas: int) -> float:
    """Meio para cima, como o S3 publica."""
    exato = (
        Decimal(valor.numerator) / Decimal(valor.denominator)
        if isinstance(valor, Fraction)
        else valor
    )
    return float(exato.quantize(Decimal(1).scaleb(-casas), rounding=ROUND_HALF_UP))


def _quantil(valores: Sequence[Decimal], q: int) -> Decimal:
    """Quantil linear (tipo 7, o ``quantile_cont`` do DuckDB): o q-ésimo quartil inclusivo."""
    if len(valores) == 1:
        return valores[0]
    return Decimal(str(statistics.quantiles(valores, n=4, method="inclusive")[q - 1]))


def _metricas_a_mao(itens: Sequence[Item]) -> dict[tuple[str, str], dict[str, Any]]:
    """Métricas do S3 por par (Req 16.4, 16.4a), contadas sobre as tuplas da fixture."""
    por_par: dict[tuple[str, str], list[Item]] = defaultdict(list)
    for item in filter(_na_janela_de_90_dias, itens):
        por_par[(item.categoria, item.uf)].append(item)
    saida: dict[tuple[str, str], dict[str, Any]] = {}
    for par, linhas in por_par.items():
        receita: dict[str, Decimal] = defaultdict(Decimal)
        for linha in linhas:
            receita[linha.seller] += linha.preco
        vendedores = sorted(receita.items(), key=lambda sr: (-sr[1], sr[0]))
        topo = -(-len(vendedores) // 10)  # teto de 10% dos sellers, mínimo 1
        concentracao = Fraction(sum(r for _, r in vendedores[:topo])) / Fraction(
            sum(receita.values())
        )
        prazos = {
            linha.pedido: Fraction(int((linha.entrega - linha.compra).total_seconds()), 86_400)
            for linha in linhas
        }
        precos = sorted(linha.preco for linha in linhas)
        saida[par] = {
            "n_amostra": len({linha.pedido for linha in linhas}),
            "concorrentes": len(receita),
            "concentracao": concentracao,
            "concentracao_top10": _arredondar(concentracao, 4),
            "preco_p25": _arredondar(_quantil(precos, 1), 2),
            "preco_p75": _arredondar(_quantil(precos, 3), 2),
            "frete_medio": _arredondar(
                Fraction(sum(linha.frete for linha in linhas)) / len(linhas), 2
            ),
            "prazo_medio": _arredondar(sum(prazos.values(), Fraction(0)) / len(prazos), 2),
        }
    return saida


def _publicado(o: Oportunidade) -> dict[str, Any]:
    d = o.como_dict()
    return {
        "n_amostra": d["origem"]["n_amostra"],
        "concorrentes": d["concorrentes"],
        "concentracao": o.pontuado.candidato.concentracao,
        **{
            k: d[k]
            for k in (
                "concentracao_top10",
                "preco_p25",
                "preco_p75",
                "frete_medio",
                "prazo_medio",
            )
        },
    }


def _pares(oportunidades: Sequence[Oportunidade]) -> list[tuple[str, str]]:
    return [(o.pontuado.candidato.categoria, o.pontuado.candidato.uf) for o in oportunidades]


def _por_par(oportunidades: Sequence[Oportunidade]) -> dict[tuple[str, str], Oportunidade]:
    return dict(zip(_pares(oportunidades), oportunidades, strict=True))


def _chaves(documento: Any) -> set[str]:
    """Todas as chaves de um JSON, em qualquer profundidade."""
    if isinstance(documento, Mapping):
        return {str(k) for k in documento} | set().union(*map(_chaves, documento.values()))
    if isinstance(documento, list):
        return set().union(*map(_chaves, documento))
    return set()


# ============================================================================ (a) atualidade


@pytest.mark.parametrize(
    ("data", "carga_id", "amostra_minima", "motivo"),
    [
        pytest.param(None, None, 1000, "sem_data_referencia", id="sem-data-vence-tudo"),
        pytest.param(None, CARGA, PISO, "sem_data_referencia", id="sem-data"),
        pytest.param(REF, None, 1000, "sem_carga", id="sem-carga-vence-amostra"),
        pytest.param(REF, "   ", PISO, "sem_carga", id="carga-em-branco"),
        pytest.param(REF, CARGA, 1000, "amostra_insuficiente", id="amostra"),
        pytest.param(REF, CARGA, PISO, None, id="apto"),
    ],
)
def test_a_atualidade_tem_tres_motivos_na_ordem_de_precedencia(
    montar_ambiente: MontarAmbiente,
    data: date | None,
    carga_id: str | None,
    amostra_minima: int,
    motivo: str | None,
) -> None:
    """Req 16.1, 16.9 (42.5): o S1 confere Data_Referencia, carga e amostra, nessa ordem, e
    devolve o primeiro motivo que vale. Sem aptidão o S3 e o S4 não rodam, e a API repete o
    motivo do S1. A amostra mínima vem do ``mercado.yaml`` de teste."""
    ambiente = montar_ambiente(
        carga_id=carga_id,
        data=data,
        mudancas={
            "limites": {"amostra_minima": amostra_minima},
            "ranking": {"confianca_n_alta": max(200, amostra_minima)},
        },
    )
    analise = ambiente.analisar(ref=data)
    corpo = ambiente.oportunidades()

    assert analise.assinante and analise.atualidade is not None
    s1 = analise.atualidade.como_dict()
    assert s1["motivo"] == motivo and s1["apto"] is (motivo is None)
    assert analise.motivo_lista_vazia == corpo["motivo_lista_vazia"] == motivo
    if motivo is None:
        # Pares no piso de 2 antes da exclusão "já vende": beleza SP e RJ, cama SP e RJ.
        assert s1["candidatos_com_amostra"] == 4
        assert analise.ranking is not None and analise.explicacao is not None
        assert corpo["itens"]
        return
    assert s1["candidatos_com_amostra"] == 0
    assert analise.ranking is None and analise.explicacao is None
    assert corpo["itens"] == [] and corpo["atingiram_piso"] is None
    assert ambiente.eventos("mercado_s3_ranking") == []
    assert corpo["data_referencia"] == (None if data is None else data.isoformat())


# =============================================================================== (b) perfil


def test_b_perfil_completo_confere_com_a_conta_a_mao(montar_ambiente: MontarAmbiente) -> None:
    """Req 16.2, 16.3, 16.17: volume por categoria, ticket médio e p75 (por pedido, só o
    ``price`` do assinante), mix de categoria e UF, sazonalidade na janela ancorada e os
    contadores ``n_pedidos`` e ``n_pedidos_janela``, para o assinante s2."""
    seller = "s2"
    itens = _itens(_cenario())
    ate_ref = [i for i in itens if _ate_o_fim_do_dia(i) and i.seller == seller]
    valor_do_pedido: dict[int, Decimal] = defaultdict(Decimal)
    for i in ate_ref:
        valor_do_pedido[i.pedido] += i.preco
    tickets = sorted(valor_do_pedido.values())
    volume = Counter(i.categoria for i in {i.pedido: i for i in ate_ref}.values())
    mix = Counter((i.categoria, i.uf) for i in {i.pedido: i for i in ate_ref}.values())
    # Mês-âncora: último mês com pedido delivered de qualquer seller até a Data_Referencia.
    ancora = max(i.compra for i in itens if _ate_o_fim_do_dia(i))
    # Cada mês civil vira um inteiro (ano x 12 + mês - 1): o âncora e os 11 anteriores.
    meses = [ancora.year * 12 + ancora.month - 1 - k for k in range(12)]
    por_mes = Counter(
        i.compra.year * 12 + i.compra.month - 1 for i in {p.pedido: p for p in ate_ref}.values()
    )
    contagens = [por_mes.get(m, 0) for m in meses]
    amplitude = Fraction(max(contagens) - min(contagens)) / (Fraction(sum(contagens), 12))

    analise = montar_ambiente().analisar(seller)

    assert analise.perfil is not None and analise.perfil_insuficiente is False
    perfil = analise.perfil.como_dict()
    assert perfil["n_pedidos"] == len(tickets) == 7
    assert perfil["n_pedidos_janela"] == sum(contagens) == 7
    assert perfil["ticket_medio"] == _arredondar(Fraction(sum(tickets)) / len(tickets), 2)
    assert perfil["ticket_p75"] == _arredondar(_quantil(tickets, 3), 2)
    assert {v["categoria"]: v["pedidos"] for v in perfil["volume_por_categoria"]} == volume
    assert {(m["categoria"], m["uf"]): m["participacao"] for m in perfil["mix"]} == {
        par: _arredondar(Fraction(n, sum(mix.values())), 4) for par, n in mix.items()
    }
    assert perfil["amplitude_relativa"] == _arredondar(amplitude, 4)
    assert perfil["sazonalidade"] == "alta"  # todos os pedidos em julho: amplitude 12 > 0,4
    assert perfil["dados_insuficientes"] is False and perfil["motivo"] is None


def test_b_perfil_insuficiente_com_historico_fora_da_janela_ancorada(
    montar_ambiente: MontarAmbiente,
) -> None:
    """Req 16.2, 16.19 (D-M4): o assinante s5 só vendeu beleza_saude x SP em 2016, fora dos 12
    meses da janela ancorada. O perfil sai incompleto (``perfil_insuficiente``), sem ticket nem
    sazonalidade, mas com volume e mix, e a exclusão "já vende" continua no S3. A lista não fica
    vazia por isso: a flag é aviso, não motivo."""
    vendas = [
        *_cenario(),
        _venda(20, ASSINANTE_SEM_PEDIDO, "cSP", "p1", "30.00", "1.00", "2016-12-10 10:00:00"),
    ]
    ambiente = montar_ambiente(vendas)

    analise = ambiente.analisar(ASSINANTE_SEM_PEDIDO)
    corpo = ambiente.oportunidades(ASSINANTE_SEM_PEDIDO)

    assert analise.perfil is not None
    perfil = analise.perfil.como_dict()
    assert (perfil["n_pedidos"], perfil["n_pedidos_janela"]) == (1, 0)
    assert perfil["dados_insuficientes"] is True and perfil["motivo"] == "perfil_insuficiente"
    assert perfil["ticket_medio"] is perfil["ticket_p75"] is None
    assert perfil["sazonalidade"] is perfil["amplitude_relativa"] is None
    assert perfil["volume_por_categoria"] == [{"categoria": "beleza_saude", "pedidos": 1}]
    assert perfil["mix"] == [{"categoria": "beleza_saude", "uf": "SP", "participacao": 1.0}]
    assert analise.ranking is not None and analise.ranking.perfil_insuficiente is True
    assert ("beleza_saude", "SP") not in _pares(analise.ranking.ranking_completo)
    assert corpo["perfil_insuficiente"] is True
    assert corpo["itens"] and corpo["motivo_lista_vazia"] is None


# ================================================================ (c) métricas sobre a fixture


def test_c_metricas_do_s3_conferem_com_a_conta_a_mao(montar_ambiente: MontarAmbiente) -> None:
    """Req 16.4, 16.4a, 16.10: por par categoria x UF, nos 90 dias até o fim do dia da
    Data_Referencia, n_amostra (pedidos delivered distintos), concorrentes, concentração do top
    10% da receita, p25 e p75 de preço por item, frete médio por item e prazo médio por pedido.

    O pedido o9 (cama_mesa_banho x SP) ganha um segundo item: assim, contar por pedido em vez de
    por item muda o preço, o frete e o prazo esperados, e o teste pega a troca."""
    extra = [_venda(9, "s2", "cSP", "p2", "60.00", "11.00", "2018-07-09 10:00:00", dias=10)]
    itens = _itens(_cenario(), extra)
    esperado = _metricas_a_mao(itens)
    no_piso = {par: m for par, m in esperado.items() if m["n_amostra"] >= PISO}

    cama_sp = [
        i
        for i in itens
        if _na_janela_de_90_dias(i) and i.categoria == "cama_mesa_banho" and i.uf == "SP"
    ]
    assert len(cama_sp) == 4 and len({i.pedido for i in cama_sp}) == 3
    por_pedido = sorted(
        sum((i.preco for i in cama_sp if i.pedido == p), Decimal(0))
        for p in {i.pedido for i in cama_sp}
    )
    assert _quantil(por_pedido, 1) != _quantil(sorted(i.preco for i in cama_sp), 1)
    assert no_piso[("cama_mesa_banho", "SP")]["prazo_medio"] == 8.0  # (6 + 8 + 10) / 3 pedidos
    assert no_piso[("cama_mesa_banho", "SP")]["frete_medio"] == 8.0  # (5 + 7 + 9 + 11) / 4 itens

    # s5 assina sem pedido: mix vazio, então nada é excluído e todo par no piso é candidato.
    analise = montar_ambiente(itens_extras=extra).analisar(ASSINANTE_SEM_PEDIDO)

    assert analise.ranking is not None
    assert analise.ranking.candidatos_avaliados == len(esperado) == 5
    assert analise.ranking.atingiram_piso == len(no_piso) == 4
    obtido = {par: _publicado(o) for par, o in _por_par(analise.ranking.ranking_completo).items()}
    assert obtido == no_piso


# ============================================================================ (d) lista vazia


def test_d_lista_vazia_por_amostra_insuficiente_no_s1_e_no_s3(
    montar_ambiente: MontarAmbiente,
) -> None:
    """Req 16.9 (D-M3, opção A): sem par no piso, o S1 não fica apto e devolve
    ``amostra_insuficiente``. Com o único par no piso já vendido pelo assinante, o S1 fica apto
    (conta antes da exclusão) e quem devolve ``amostra_insuficiente`` é o S3. Nos dois casos a
    lista vem vazia, sem estimativa."""
    pelo_s1 = montar_ambiente(
        mudancas={"limites": {"amostra_minima": 1000}, "ranking": {"confianca_n_alta": 1000}}
    )
    analise_s1 = pelo_s1.analisar()
    corpo_s1 = pelo_s1.oportunidades()
    assert analise_s1.atualidade is not None and analise_s1.atualidade.apto is False
    assert analise_s1.atualidade.motivo == "amostra_insuficiente"
    assert analise_s1.ranking is None
    assert corpo_s1["itens"] == [] and corpo_s1["motivo_lista_vazia"] == "amostra_insuficiente"
    assert corpo_s1["atingiram_piso"] is None

    so_o_que_s1_vende = [
        _venda(1, "s2", "cSP", "p1", "10.00", "1.00", "2018-07-01 10:00:00"),
        _venda(2, "s3", "cSP", "p1", "10.00", "1.00", "2018-07-02 10:00:00"),
        _venda(3, SELLER, "cSP", "p1", "10.00", "1.00", "2018-07-03 10:00:00"),
    ]
    pelo_s3 = montar_ambiente(so_o_que_s1_vende, mudancas={"limites": {"amostra_minima": 3}})
    analise_s3 = pelo_s3.analisar()
    corpo_s3 = pelo_s3.oportunidades()
    assert analise_s3.atualidade is not None and analise_s3.atualidade.apto is True
    assert analise_s3.atualidade.candidatos_com_amostra == 1
    assert analise_s3.ranking is not None
    assert analise_s3.ranking.atingiram_piso == 1 and analise_s3.ranking.oportunidades == ()
    assert analise_s3.ranking.motivo_vazio == "amostra_insuficiente"
    assert corpo_s3["itens"] == [] and corpo_s3["motivo_lista_vazia"] == "amostra_insuficiente"
    assert corpo_s3["atingiram_piso"] == 1 and corpo_s3["perfil_insuficiente"] is False


# ========================================================================== (e) rede bloqueada


def test_e_rede_bloqueada_e_nenhuma_chamada_de_rede_no_fluxo(
    montar_ambiente: MontarAmbiente, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Req 16.10: as métricas vêm só de SQL e REGRA, sem fonte externa. O fluxo inteiro (S1 a
    S4, Cards e ações) roda sem abrir socket nem resolver nome, e o S4 usa o Modo_Simulado. O
    bloqueio do ``conftest`` está ativo: uma tentativa de rede externa falha."""
    tentativas: list[tuple[str, Any]] = []
    connect, connect_ex, getaddrinfo = (
        socket.socket.connect,
        socket.socket.connect_ex,
        socket.getaddrinfo,
    )

    def espiar_connect(self: socket.socket, endereco: Any) -> Any:
        tentativas.append(("connect", endereco))
        return connect(self, endereco)

    def espiar_connect_ex(self: socket.socket, endereco: Any) -> Any:
        tentativas.append(("connect_ex", endereco))
        return connect_ex(self, endereco)

    def espiar_getaddrinfo(host: Any, *args: Any, **kwargs: Any) -> Any:
        tentativas.append(("getaddrinfo", host))
        return getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", espiar_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", espiar_connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", espiar_getaddrinfo)

    ambiente = montar_ambiente()
    corpo = ambiente.oportunidades()
    ambiente.agir(corpo["itens"][0], "seguir")

    assert tentativas == []
    assert corpo["itens"] and all(c["modo_simulado"] is True for c in corpo["itens"])
    assert {c["perfil_usado"] for c in corpo["itens"]} == {"simulado-padrao"}

    with pytest.raises(RedeBloqueadaError):
        socket.create_connection(("203.0.113.10", 443), timeout=0.1)
    with (
        socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock,
        pytest.raises(RedeBloqueadaError),
    ):
        sock.connect(("198.51.100.7", 80))
    assert [nome for nome, _ in tentativas] == ["getaddrinfo", "connect"]


# =============================================================== (f) fronteira da concentração


def test_f_concentracao_exata_0675_nao_e_baixa_e_06749_e(montar_ambiente: MontarAmbiente) -> None:
    """Req 16.11 (D-M5): a concentração do top 10% é comparada em fração exata, estritamente
    menor que o ``limiar_concentracao`` do ``mercado.yaml`` (0,675). beleza_saude x SP tem
    27/40 = 0,675 (não é baixa) e cama_mesa_banho x SP tem 0,6749 (é baixa). A marca é interna:
    o Log_Estruturado conta 1 par baixo e o Card não traz o campo."""
    vendas = [
        _venda(1, "s2", "cSP", "p1", "27.00", "1.00", "2018-07-01 10:00:00"),
        _venda(2, "s3", "cSP", "p1", "13.00", "1.00", "2018-07-02 10:00:00"),
        _venda(3, "s2", "cSP", "p2", "67.49", "1.00", "2018-07-03 10:00:00"),
        _venda(4, "s3", "cSP", "p2", "32.51", "1.00", "2018-07-04 10:00:00"),
    ]
    ambiente = montar_ambiente(vendas)
    assert (
        ambiente.configuracao.vigente().valores_llm("mercado")["ranking"]["limiar_concentracao"]
        == 0.675
    )

    analise = ambiente.analisar(ASSINANTE_SEM_PEDIDO)
    corpo = ambiente.oportunidades(ASSINANTE_SEM_PEDIDO)

    assert analise.ranking is not None
    por_par = _por_par(analise.ranking.ranking_completo)
    exato, abaixo = por_par[("beleza_saude", "SP")], por_par[("cama_mesa_banho", "SP")]
    assert exato.pontuado.candidato.concentracao == Fraction(27, 40)
    assert abaixo.pontuado.candidato.concentracao == Fraction(6749, 10_000)
    assert exato.baixa_concentracao is False
    assert abaixo.baixa_concentracao is True
    assert analise.ranking.para_log()["total_baixas_universo"] == 1
    (evento,) = ambiente.eventos("mercado_s3_ranking")
    assert evento.resultado["total_baixas_universo"] == 1
    assert evento.resultado["limiar_concentracao"] == 0.675
    metricas = {
        (c["corpo"]["categoria"], c["corpo"]["uf"]): c["corpo"]["metricas"]["concentracao_top10"]
        for c in corpo["itens"]
    }
    assert metricas == {("beleza_saude", "SP"): 0.675, ("cama_mesa_banho", "SP"): 0.6749}
    assert not _chaves(corpo) & set(CAMPOS_INTERNOS)


# ===================================================================== (g) parâmetros na config


def _seis_pares_com_um_baixo_no_fim() -> list[Venda]:
    """Seis pares (3 categorias x 2 UFs), 2 pedidos cada. Cinco têm 1 seller (concentração 1) e
    esporte_lazer x RJ tem 2 sellers com a mesma receita (0,5, baixa). Com demanda igual, o par
    baixo tem score 0,3 x 0,5 = 0,15 e os outros 0,2 x 1 = 0,2: ele fica em 6º, fora do top 5."""
    vendas: list[Venda] = []
    for produto in ("p1", "p2", "p3"):
        for cliente in ("cSP", "cRJ"):
            baixo = (produto, cliente) == ("p3", "cRJ")
            for seller in ("s2", "s3") if baixo else ("s2", "s2"):
                n = len(vendas) + 1
                vendas.append(
                    _venda(
                        n, seller, cliente, produto, "10.00", "1.00", f"2018-07-{n:02d} 10:00:00"
                    )
                )
    return vendas


def _ordem(analise: AnaliseMercado) -> Any:
    assert analise.ranking is not None
    return _pares(analise.ranking.oportunidades)


def _baixas_no_universo(analise: AnaliseMercado) -> Any:
    assert analise.ranking is not None
    return analise.ranking.para_log()["total_baixas_universo"]


def _confianca_de_cama_sp(analise: AnaliseMercado) -> Any:
    assert analise.ranking is not None
    (o,) = [o for o in analise.ranking.oportunidades if _pares([o]) == [("cama_mesa_banho", "SP")]]
    return o.confianca


def _inclusao(analise: AnaliseMercado) -> Any:
    assert analise.ranking is not None
    return {par: o.motivo_inclusao for par, o in _por_par(analise.ranking.oportunidades).items()}


CAMA_SP, CAMA_RJ, BELEZA_RJ = (
    ("cama_mesa_banho", "SP"),
    ("cama_mesa_banho", "RJ"),
    ("beleza_saude", "RJ"),
)


@pytest.mark.parametrize(
    ("vendas", "seller", "mudanca", "resumo", "antes", "depois"),
    [
        pytest.param(
            None,
            SELLER,
            {"ranking": {"pesos": {"demanda": 0, "espaco": 1, "concorrencia": 0}}},
            _ordem,
            [CAMA_SP, CAMA_RJ, BELEZA_RJ],  # 0,70, 0,20 e 0,15
            [BELEZA_RJ, CAMA_SP, CAMA_RJ],  # só espaço: 0,5, e o empate em 0 vai ao volume
            id="pesos",
        ),
        pytest.param(
            None,
            SELLER,
            {"ranking": {"corte_por_categoria": 1}},
            _ordem,
            [CAMA_SP, CAMA_RJ, BELEZA_RJ],
            [CAMA_SP, BELEZA_RJ],
            id="corte_por_categoria",
        ),
        pytest.param(
            _seis_pares_com_um_baixo_no_fim(),
            ASSINANTE_SEM_PEDIDO,
            {"ranking": {"exposicao_minima": 0}},
            _inclusao,
            {
                ("beleza_saude", "RJ"): "ranking",
                ("beleza_saude", "SP"): "ranking",
                ("cama_mesa_banho", "RJ"): "ranking",
                ("cama_mesa_banho", "SP"): "ranking",
                ("esporte_lazer", "RJ"): "exposicao",
            },
            {
                ("beleza_saude", "RJ"): "ranking",
                ("beleza_saude", "SP"): "ranking",
                ("cama_mesa_banho", "RJ"): "ranking",
                ("cama_mesa_banho", "SP"): "ranking",
                ("esporte_lazer", "SP"): "ranking",
            },
            id="exposicao_minima",
        ),
        pytest.param(
            None,
            SELLER,
            {"ranking": {"limiar_concentracao": 0.4}},
            _baixas_no_universo,
            1,  # beleza_saude x RJ, com 0,5 < 0,675
            0,  # 0,5 não é menor que 0,4
            id="limiar_concentracao",
        ),
        pytest.param(
            None,
            SELLER,
            {"ranking": {"confianca_n_alta": 3}},
            _confianca_de_cama_sp,
            "media",  # n = 3 < 200
            "alta",  # n = 3 >= 3
            id="confianca_n_alta",
        ),
    ],
)
def test_g_parametros_do_mercado_yaml_mudam_o_resultado(
    montar_ambiente: MontarAmbiente,
    vendas: Sequence[Venda] | None,
    seller: str,
    mudanca: Mapping[str, Any],
    resumo: Callable[[AnaliseMercado], Any],
    antes: Any,
    depois: Any,
) -> None:
    """Req 16.14, 16.15, 16.8, 16.20, 48.2: pesos, corte, exposição, limiar e confianca_n_alta
    são Parametros_Calibraveis. A mudança no ``mercado.yaml`` de teste, aplicada pelo Serviço de
    Configuração como nova versão (Recarga_Quente), muda o ranking sem mudar código, e o Card da
    nova versão traz os pesos efetivos nas decisões."""
    ambiente = montar_ambiente(vendas)
    versao_antes = ambiente.configuracao.vigente().versao
    assert resumo(ambiente.analisar(seller)) == antes

    ambiente.configuracao.aplicar("mercado", _documento_mercado(mudanca), "teste-18.11")

    assert ambiente.configuracao.vigente().versao == versao_antes + 1
    assert resumo(ambiente.analisar(seller)) == depois
    pesos = ambiente.configuracao.vigente().valores_llm("mercado")["ranking"]["pesos"]
    card = ambiente.oportunidades(seller)["itens"][0]
    assert card["versao_config"] == versao_antes + 1
    assert [d["limiar"] for d in card["decisoes"]] == [
        pesos["demanda"],
        pesos["espaco"],
        pesos["concorrencia"],
    ]


@pytest.mark.parametrize(
    ("mudanca", "campo"),
    [
        pytest.param(
            {"ranking": {"pesos": {"demanda": 0.6, "espaco": 0.3, "concorrencia": 0.2}}},
            "ranking.pesos",
            id="pesos-somam-1,1",
        ),
        pytest.param(
            {"ranking": {"pesos": {"demanda": 0.4, "espaco": 0.3, "concorrencia": 0.2}}},
            "ranking.pesos",
            id="pesos-somam-0,9",
        ),
        pytest.param(
            {"ranking": {"confianca_n_alta": 1}},
            "ranking.confianca_n_alta",
            id="confianca-n-alta-abaixo-do-piso",
        ),
    ],
)
def test_g_configuracao_invalida_e_rejeitada_com_limiar_invalido(
    montar_ambiente: MontarAmbiente, tmp_path: Path, mudanca: Mapping[str, Any], campo: str
) -> None:
    """Req 16.15, 16.20, 30.4: o Serviço de Configuração rejeita com ``limiar_invalido`` o
    ``mercado.yaml`` com pesos de soma diferente de 1 ou ``confianca_n_alta`` abaixo da amostra
    mínima, na subida e na Recarga_Quente. Na recarga, a versão em uso não muda e o ranking
    continua o mesmo, sem publicação parcial."""
    with pytest.raises(ErroConfiguracao) as na_subida:
        _configuracao(_pasta_config(tmp_path / "subida", mudanca))
    assert (campo, "limiar_invalido") in {(v.campo, v.motivo) for v in na_subida.value.violacoes}

    ambiente = montar_ambiente()
    versao = ambiente.configuracao.vigente().versao
    antes = ambiente.oportunidades()
    with pytest.raises(ErroConfiguracao) as na_recarga:
        ambiente.configuracao.aplicar("mercado", _documento_mercado(mudanca), "teste-18.11")
    assert (campo, "limiar_invalido") in {(v.campo, v.motivo) for v in na_recarga.value.violacoes}
    assert ambiente.configuracao.vigente().versao == versao
    depois = ambiente.oportunidades()
    assert [c["card_id"] for c in depois["itens"]] == [c["card_id"] for c in antes["itens"]]
    assert {c["versao_config"] for c in depois["itens"]} == {versao}


# ======================================================================= (h) campos do Card


def test_h_card_mercado_oportunidade_cumpre_o_esquema_card_1_1(
    montar_ambiente: MontarAmbiente,
) -> None:
    """Req 17.1, 17.2, 17.3, 48.3, F1: cada oportunidade vira um Card ``mercado_oportunidade``
    válido no Esquema_Card 1.1, com a Trilha_Pipeline S1 a S4 sem ``saida``, as decisões dos três
    fatores do score com o peso da configuração, título, dado-chave, até 3 frases e 3 bullets,
    confiança, origem com data_referencia e n_amostra e próximo passo. ``acoes_permitidas``
    acompanha o estado. Nada de PII nem dos campos internos do S3."""
    ambiente = montar_ambiente()
    corpo = ambiente.oportunidades()
    pesos = ambiente.configuracao.vigente().valores_llm("mercado")["ranking"]["pesos"]
    texto = json.dumps(corpo, ensure_ascii=False)

    assert len(corpo["itens"]) == 3
    for posicao, card in enumerate(corpo["itens"], start=1):
        assert violacoes_do_card(card) == []
        assert (card["tipo"], card["agente"], card["versao_esquema"]) == (
            "mercado_oportunidade",
            "mercado",
            "1.1",
        )
        assert card["seller_id"] == SELLER and card["data_referencia"] == REF.isoformat()
        assert card["trilha"] == [
            {
                "etapa": e,
                "subagente": s,
                "tipo": t,
                "status": "ok",
                "duracao_ms": round(PASSO_S * 1000),
                "motivo": None,
            }
            for e, s, t in (
                ("S1", "atualidade", "sql"),
                ("S2", "perfil_assinante", "sql"),
                ("S3", "concorrencia_ranking", "regra"),
                ("S4", "explicador_mercado", "ia"),
            )
        ]
        assert [(d["regra"], d["limiar"]) for d in card["decisoes"]] == [
            ("score_demanda", pesos["demanda"]),
            ("score_espaco", pesos["espaco"]),
            ("score_concorrencia", pesos["concorrencia"]),
        ]
        for d in card["decisoes"]:
            assert (
                d["resultado"]
                == f"{_arredondar(Fraction(str(d['valor'])) * Fraction(str(d['limiar'])), 4):.4f}"
            )
        miolo = card["corpo"]
        assert miolo["posicao_ranking"] == posicao
        assert miolo["origem"] == {"data_referencia": REF.isoformat(), "n_amostra": card["n"]}
        assert card["confianca"] in {"media", "alta"}
        assert miolo["texto"]["titulo"] and miolo["texto"]["dado_chave"]
        assert "\n" not in miolo["texto"]["dado_chave"]
        assert 1 <= len(miolo["texto"]["frases"]) <= 3 and len(miolo["texto"]["bullets"]) <= 3
        assert miolo["texto"]["proximo_passo"]
        assert card["estado"] == miolo["status"] == "nova"
        assert card["acoes_permitidas"] == ACOES_POR_ESTADO["nova"]
    assert not _chaves(corpo) & {*CAMPOS_INTERNOS, "cliente_pseudo", "customer_id"}
    assert not [dado for dado in DADOS_DE_CLIENTE if dado in texto]

    primeiro, segundo = corpo["itens"][0], corpo["itens"][1]
    interesse = ambiente.agir(primeiro, "registrar_interesse")["card"]
    assert interesse["estado"] == "interesse"
    assert interesse["acoes_permitidas"] == ACOES_POR_ESTADO["interesse"]
    seguida = ambiente.agir(interesse, "seguir")["card"]
    ignorada = ambiente.agir(segundo, "ignorar")["card"]
    for card, estado in ((seguida, "seguida"), (ignorada, "ignorada")):
        assert card["estado"] == card["corpo"]["status"] == estado
        assert card["acoes_permitidas"] == ACOES_POR_ESTADO[estado]
        assert violacoes_do_card(card) == []


# ============================================================ (i) sem escrita em preço e cadastro


def _fotografia(con: duckdb.DuckDBPyConnection) -> dict[str, str]:
    """Hash do conteúdo de cada tabela da carga e do Estado e das visões do Amigão. A carga é o
    catálogo principal da conexão e aparece como ``carga.<nome>``."""
    (principal,) = con.execute("SELECT current_database()").fetchone() or ("",)
    tabelas = con.execute(
        "SELECT database_name, schema_name, table_name FROM duckdb_tables() ORDER BY ALL"
    ).fetchall()
    visoes = con.execute(
        "SELECT database_name, schema_name, view_name FROM duckdb_views() "
        "WHERE NOT internal AND view_name LIKE 'v_amigao_%' ORDER BY ALL"
    ).fetchall()
    fotografia: dict[str, str] = {}
    for banco, esquema, nome in [*tabelas, *visoes]:
        linhas = con.execute(f'SELECT * FROM "{banco}"."{esquema}"."{nome}"').fetchall()
        rotulo = "carga" if banco == principal else banco
        fotografia[f"{rotulo}.{nome}"] = hashlib.sha256(
            repr(sorted(map(repr, linhas))).encode("utf-8")
        ).hexdigest()
    return fotografia


def test_i_acoes_nao_escrevem_em_preco_nem_em_cadastro(montar_ambiente: MontarAmbiente) -> None:
    """Req 17.8, 17.9, 17.6, 20.11: ``registrar_interesse``, ``seguir`` e ``ignorar`` só gravam
    em ``interesse_mercado`` e (no ``seguir``) em ``rascunho_cadastro``. Produtos, itens, preços,
    sellers e as visões do Amigão ficam iguais, e o rascunho deixa preço, peso e medidas para o
    seller preencher no Amigão. A carga nem aceita escrita."""
    ambiente = montar_ambiente()
    corpo = ambiente.oportunidades()
    antes = _fotografia(ambiente.con)
    assert {
        "carga.products",
        "carga.order_items",
        "carga.sellers",
        "carga.v_amigao_produto",
        "carga.v_amigao_vendas",
        "estado.interesse_mercado",
        "estado.rascunho_cadastro",
    } <= set(antes)

    primeiro, segundo = corpo["itens"][0], corpo["itens"][1]
    interesse = ambiente.agir(primeiro, "registrar_interesse")["card"]
    resposta_seguir = ambiente.agir(interesse, "seguir")
    ambiente.agir(segundo, "ignorar")

    depois = _fotografia(ambiente.con)
    alteradas = {nome for nome in antes if antes[nome] != depois.get(nome)}
    assert alteradas == {"estado.interesse_mercado", "estado.rascunho_cadastro"}
    assert set(depois) == set(antes)
    acoes = ambiente.con.execute(
        "SELECT acao, categoria, uf, data_referencia FROM estado.interesse_mercado ORDER BY acao"
    ).fetchall()
    assert acoes == [
        ("ignorar", segundo["corpo"]["categoria"], segundo["corpo"]["uf"], REF),
        ("registrar_interesse", primeiro["corpo"]["categoria"], primeiro["corpo"]["uf"], REF),
        ("seguir", primeiro["corpo"]["categoria"], primeiro["corpo"]["uf"], REF),
    ]
    (campos,) = ambiente.con.execute("SELECT campos FROM estado.rascunho_cadastro").fetchone() or (
        None,
    )
    rascunho = json.loads(str(campos))
    assert resposta_seguir["rascunho_cadastro"] == rascunho
    assert all(
        rascunho[k] is None
        for k in ("preco", "peso_g", "altura_cm", "largura_cm", "comprimento_cm")
    )
    assert rascunho["referencia_faixa"] == {
        "data_referencia": REF.isoformat(),
        "p25": primeiro["corpo"]["metricas"]["preco_p25"],
        "p75": primeiro["corpo"]["metricas"]["preco_p75"],
    }
    with pytest.raises(duckdb.Error):
        ambiente.con.execute("UPDATE products SET product_weight_g = 1")


# ======================================== regressões dos defeitos achados na 18.11 (corrigidos)


def test_aviso_da_lista_nao_atribui_a_exclusao_ja_vende_ao_corte(
    montar_ambiente: MontarAmbiente,
) -> None:
    """Req 17.4 (defeito achado na 18.11, corrigido): s1 já vende beleza_saude x SP, então há 4
    pares no piso, 3 no universo e nenhum omitido pelo corte. ``atingiram_piso`` conta antes da
    exclusão "já vende" (D-M3, opção A). A API, o S4 e o relatório semanal (aviso e resumo) só
    falam do corte por categoria com ``omitidas_por_corte > 0``."""
    ambiente = montar_ambiente()
    analise = ambiente.analisar()
    corpo = ambiente.oportunidades()
    assert analise.ranking is not None
    assert analise.ranking.omitidas_por_corte == 0
    assert len(analise.ranking.ranking_completo) == len(corpo["itens"]) == 3
    assert corpo["atingiram_piso"] == 4
    assert "variar as categorias" not in str(corpo["aviso_lista"])
    assert corpo["aviso_lista"] == (
        "Mostramos 3 de 5 oportunidades. 4 pares de categoria e UF atingiram o mínimo de vendas "
        "comparáveis. Não preenchemos a lista com estimativas."
    )
    assert analise.explicacao is not None
    assert analise.explicacao.aviso_lista == corpo["aviso_lista"]
    conteudo = rs.montar_conteudo(analise)
    assert conteudo["aviso_lista"] == corpo["aviso_lista"]
    assert conteudo["resumo"][-1] == rs.TEXTO_LISTA_CURTA_SEM_OUTROS
    assert rs.TEXTO_LISTA_CURTA_POR_CORTE not in conteudo["resumo"]


@pytest.mark.parametrize(
    ("mudanca", "campo"),
    [
        pytest.param(
            {"ranking": {"limiar_concentracao": 1.5}},
            "ranking.limiar_concentracao",
            id="limiar-acima-de-1",
        ),
        pytest.param(
            {"ranking": {"limiar_concentracao": -0.1}},
            "ranking.limiar_concentracao",
            id="limiar-negativo",
        ),
        pytest.param(
            {"ranking": {"corte_por_categoria": 0}}, "ranking.corte_por_categoria", id="corte-zero"
        ),
        pytest.param(
            {"ranking": {"corte_por_categoria": 6}},
            "ranking.corte_por_categoria",
            id="corte-acima-de-5",
        ),
        pytest.param(
            {"ranking": {"exposicao_minima": -1}},
            "ranking.exposicao_minima",
            id="exposicao-negativa",
        ),
        pytest.param(
            {"ranking": {"corte_por_categoria": 2.5}},
            "ranking.corte_por_categoria",
            id="corte-nao-inteiro",
        ),
        pytest.param(
            {"ranking": {"exposicao_minima": "1"}},
            "ranking.exposicao_minima",
            id="exposicao-nao-inteira",
        ),
        pytest.param(
            {"ranking": {"pesos": {"demanda": 1.2, "espaco": 0.0, "concorrencia": -0.2}}},
            "ranking.pesos.concorrencia",
            id="peso-negativo",
        ),
        pytest.param(
            {"ranking": {"confianca_n_alta": 0}}, "ranking.confianca_n_alta", id="n-alta-zero"
        ),
        pytest.param(
            {"sazonalidade": {"limiar_media": 0, "limiar_alta": 0.4}},
            "sazonalidade.limiar_media",
            id="sazonalidade-zero",
        ),
    ],
)
def test_parametro_fora_do_intervalo_sai_como_limiar_invalido(
    tmp_path: Path, mudanca: Mapping[str, Any], campo: str
) -> None:
    """Req 16.14, 16.15, 16.18 (defeito achado na 18.11, corrigido): os parâmetros do ranking e
    da sazonalidade do Mercado fora do intervalo do esquema saem com ``limiar_invalido``, pelo
    ``x-motivo-rejeicao`` do esquema, e não com ``fora_do_intervalo``."""
    with pytest.raises(ErroConfiguracao) as erro:
        _configuracao(_pasta_config(tmp_path, mudanca))
    assert {v.motivo for v in erro.value.violacoes} == {"limiar_invalido"}
    assert campo in {v.campo for v in erro.value.violacoes}


def test_conectar_sem_arquivo_de_estado_mantem_a_carga_no_cursor(
    tmp_path: Path,
) -> None:
    """Defeito achado na 18.11, corrigido: sem arquivo de Estado, ``conectar`` espelha a carga no
    catálogo em memória, e o cursor novo da composição (``con.cursor()``) acha
    ``v_mercado_assinatura`` e as outras visões sem qualificar."""
    banco = _carga(tmp_path / "carga", _cenario())
    configuracao = _configuracao(_pasta_config(tmp_path))
    con = conectar(banco, None, "demo")
    try:
        pipeline = montar_pipeline_mercado(
            configuracao=configuracao, con=con, carga_id=lambda: CARGA
        )
        analise = pipeline.analisar(SELLER, REF, configuracao.vigente().versao)
        assert analise.assinante
    finally:
        con.close()
