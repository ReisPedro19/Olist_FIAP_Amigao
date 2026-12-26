"""Exemplos do limiar do Amigão para ``padrao_recorrente`` (tarefa 13.10; Req 20.3, 20.6, 20.9,
20.10, 48.2; R-10, F-D3).

A pilha é a da raiz de composição (``montar_servico_amigao``) em Modo_Simulado, com a fonte falsa
do Amigão, o Barramento e a Fila de Análise Humana reais e o histórico em memória ou no Estado
(DuckDB em arquivo temporário). Sem rede, sem credenciais e com relógios injetados.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from olist.agentes.amigao.historico import (
    EVENTO_AVALIADO,
    EVENTO_EMITIDO,
    EVENTO_FALHOU,
    EVENTO_JORNADA,
    EVENTO_RECUSADO,
    AnaliseRisco,
    ArmazemHistorico,
    ArmazemHistoricoEmMemoria,
    LimiaresPadraoAmigao,
    motivo_recusa,
)
from olist.api.rotas.amigao import ServicoAmigao
from olist.composicao import montar_pipeline_amigao, montar_servico_amigao
from olist.dados.cache import CacheTTL
from olist.dados.estado import ArmazemAnaliseRiscoAmigao, conectar
from olist.nucleo.acoes import RepositorioCardsEmMemoria
from olist.nucleo.analise_humana import FilaAnaliseHumana, RepositorioAnaliseHumanaEmMemoria
from olist.nucleo.barramento import Barramento
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.observabilidade.log_estruturado import (
    EntradaLog,
    LogEstruturado,
    RepositorioLogEmMemoria,
)
from tests.api.apoio_amigao import (
    CATEGORIA,
    DATA_REFERENCIA,
    INSTANTE,
    FonteFalsa,
    RelogioMonotonico,
    configuracao_amigao,
    formulario,
    linhas_risco,
    mapear_categoria,
)
from tests.api.contratos import erros_de_esquema

SELLER = "3442f8959a84dea7ee197c632cb2df15"
OUTRO_SELLER = "1f50f920176fa81dab994f9023523100"
OUTRA_CATEGORIA = "moveis_escritorio"
CHAVE = {"seller_id": SELLER, "categoria_canonica": CATEGORIA}


def _id_formulario(n: int) -> str:
    return f"0b6c4c3e-1d2a-4f8b-9c3d-{n:012x}"


def _risco(prob_pct: int) -> list[dict[str, Any]]:
    """Três destinos com 300 pedidos e ``prob_pct`` % de atraso em todos."""
    linhas = linhas_risco()
    for linha in linhas:
        linha["atrasados"] = prob_pct * 3
    return linhas


RISCO_ALTO = 30  # 30% > 15%: classe alta com o amigao.yaml
RISCO_MEDIO = 10  # 5% < 10% <= 15%: classe media


@dataclass
class Pilha:
    servico: ServicoAmigao
    fila: FilaAnaliseHumana
    fonte: FonteFalsa
    repo_log: RepositorioLogEmMemoria
    armazem: ArmazemHistorico
    dia: list[date] = field(default_factory=lambda: [DATA_REFERENCIA])
    _n: Iterator[int] = field(default_factory=lambda: itertools.count(1))

    def analisar(self, n: int, *, prob_pct: int = RISCO_ALTO, **campos: Any) -> dict[str, Any]:
        """Analisa o formulário ``n`` do seller com o risco pedido."""
        self.fonte.risco = _risco(prob_pct)
        dados = {"seller_id": SELLER, "id_formulario": _id_formulario(n), **campos}
        return self.servico.analisar(formulario(**dados), correlacao=f"c-{next(self._n)}")

    def eventos(self, evento: str) -> list[EntradaLog]:
        return [e for e in self.repo_log.consultar() if e.evento == evento]


def _relogio_que_avanca() -> Any:
    """Relógio do cache que anda 1 dia por leitura: o risco é recalculado a cada análise."""
    passos = itertools.count()
    return lambda: INSTANTE + timedelta(days=next(passos))


def _pilha(
    *, viva: ConfiguracaoViva | None = None, armazem: ArmazemHistorico | None = None
) -> Pilha:
    viva = viva or configuracao_amigao()
    repo_log = RepositorioLogEmMemoria()
    log = LogEstruturado(repo_log, relogio=lambda: INSTANTE)
    fila = FilaAnaliseHumana(RepositorioAnaliseHumanaEmMemoria(), log, lambda: INSTANTE)
    barramento = Barramento(viva, log, fila)
    fonte = FonteFalsa()
    relogio = RelogioMonotonico()
    armazem = armazem if armazem is not None else ArmazemHistoricoEmMemoria()
    contador = itertools.count(1)
    dia = [DATA_REFERENCIA]
    pipeline = montar_pipeline_amigao(
        fabrica_fonte=lambda: fonte,
        mapeador=mapear_categoria,
        cache_risco=CacheTTL(ttl=timedelta(hours=12), relogio=_relogio_que_avanca()),
        relogio=lambda: INSTANTE,
        relogio_monotonico=relogio,
    )
    servico = montar_servico_amigao(
        configuracao=viva,
        log=log,
        repositorio_cards=RepositorioCardsEmMemoria(),
        pipeline=pipeline,
        data_referencia=lambda: dia[0],
        relogio=lambda: INSTANTE,
        relogio_monotonico=relogio,
        gerar_card_id=lambda: f"card-amigao-{next(contador):016x}",
        fabrica_emissor=barramento.emissor_para,
        armazem_historico=armazem,
        padrao_pendente=fila.padrao_pendente,
    )
    return Pilha(servico, fila, fonte, repo_log, armazem, dia)


@pytest.fixture
def pilha() -> Pilha:
    return _pilha()


# ------------------------------------------------------------------------------ limiar e janela


def test_duas_analises_de_risco_alto_nao_emitem_e_a_terceira_emite(pilha: Pilha) -> None:
    """Req 20.6, F-D3: 3 análises de risco alto do mesmo seller na mesma rota em 30 dias."""
    for n in (1, 2):
        card = pilha.analisar(n)
        assert card["corpo"]["risco"]["classe"] == "alta"
    assert pilha.fila.listar() == []
    assert len(pilha.eventos(EVENTO_AVALIADO)) == 2

    pilha.analisar(3)
    (item,) = pilha.fila.listar()
    assert item.status == "pendente"
    sinal = item.sinal
    assert erros_de_esquema("sinais/padrao_recorrente.json", sinal) == []
    assert sinal["origem"] == "amigao"
    assert sinal["destino"] == "humano"
    assert sinal["data_referencia"] == DATA_REFERENCIA.isoformat()
    assert sinal["payload"] == {
        "origem": "amigao",
        "dimensao": "seller",
        "valor": SELLER,
        "contagem": 3,
        "janela_dias": 30,
        "limiar": 3,
        "evidencias": [_id_formulario(n) for n in (1, 2, 3)],
    }
    (emitido,) = pilha.eventos(EVENTO_EMITIDO)
    assert emitido.resultado == {"contagem": 3, "status_barramento": "fila_analise_humana"}
    assert emitido.detalhes is not None
    assert emitido.detalhes["decisoes"] == [
        {
            "regra": "padrao_recorrente_analises_risco_alto",
            "valor": 3,
            "limiar": 3,
            "resultado": "atingido",
        }
    ]


def test_com_item_pendente_a_quarta_analise_nao_reemite(pilha: Pilha) -> None:
    """R-10: o mesmo padrão não entra de novo enquanto houver item pendente."""
    for n in range(1, 5):
        pilha.analisar(n)
    assert len(pilha.fila.listar()) == 1
    assert len(pilha.eventos("padrao_recorrente_suprimido")) == 1
    (item,) = pilha.fila.listar()
    pilha.fila.decidir(item.id, "revisao_pdca", "admin-1")
    pilha.analisar(5)
    assert [i.sinal["payload"]["contagem"] for i in pilha.fila.listar()] == [3, 5]


def test_limiares_vem_da_configuracao() -> None:
    """Req 48.2: ``limiar_analises_risco_alto`` e ``janela_dias`` da configuração mudam a regra."""
    pilha = _pilha(
        viva=configuracao_amigao(
            padrao_recorrente={"janela_dias": 10, "limiar_analises_risco_alto": 2}
        )
    )
    pilha.analisar(1)
    pilha.dia[0] = DATA_REFERENCIA + timedelta(days=10)  # o primeiro sai da janela de 10 dias
    pilha.analisar(2)
    assert pilha.fila.listar() == []
    pilha.analisar(3)
    (item,) = pilha.fila.listar()
    assert item.sinal["payload"]["limiar"] == 2
    assert item.sinal["payload"]["janela_dias"] == 10
    assert item.sinal["payload"]["evidencias"] == [_id_formulario(2), _id_formulario(3)]


def test_janela_de_30_dias_sobre_a_data_referencia(pilha: Pilha) -> None:
    """``(Data_Referencia - 30, Data_Referencia]``: no 30º dia depois a primeira análise sai."""
    pilha.analisar(1)
    pilha.dia[0] = DATA_REFERENCIA + timedelta(days=29)
    pilha.analisar(2)
    pilha.dia[0] = DATA_REFERENCIA + timedelta(days=30)
    pilha.analisar(3)
    assert pilha.fila.listar() == []
    pilha.analisar(4)
    (item,) = pilha.fila.listar()
    assert item.sinal["payload"]["evidencias"] == [_id_formulario(n) for n in (2, 3, 4)]


def test_outra_uf_de_origem_soma(pilha: Pilha) -> None:
    """A chave é (seller, categoria), como no design: a UF de origem não separa a contagem."""
    pilha.analisar(1)
    pilha.analisar(2, uf_vendedor="RJ")
    assert pilha.fila.listar() == []
    pilha.analisar(3, uf_vendedor="MG")
    (item,) = pilha.fila.listar()
    assert item.sinal["payload"]["evidencias"] == [_id_formulario(n) for n in (1, 2, 3)]
    ufs = {linha["uf_origem"] for linha in pilha.armazem.da_chave(**CHAVE)}
    assert ufs == {"SP", "RJ", "MG"}  # a UF continua gravada, para auditoria


def test_outra_categoria_ou_outro_seller_nao_somam(pilha: Pilha) -> None:
    """Outra categoria ou outro seller conta à parte."""
    pilha.analisar(1)
    pilha.analisar(2)
    pilha.analisar(3, categoria=OUTRA_CATEGORIA)
    pilha.analisar(4, seller_id=OUTRO_SELLER)
    assert pilha.fila.listar() == []
    pilha.analisar(5)
    (item,) = pilha.fila.listar()
    assert item.sinal["payload"]["evidencias"] == [_id_formulario(n) for n in (1, 2, 5)]


def test_risco_medio_nao_soma(pilha: Pilha) -> None:
    card = pilha.analisar(1, prob_pct=RISCO_MEDIO)
    assert card["corpo"]["risco"]["classe"] == "media"
    pilha.analisar(2)
    pilha.analisar(3, prob_pct=RISCO_MEDIO)
    pilha.analisar(4)
    assert pilha.fila.listar() == []
    assert len(pilha.armazem.da_chave(**CHAVE)) == 4
    pilha.analisar(5)
    assert len(pilha.fila.listar()) == 1


# ------------------------------------------------------------------------------ idempotência


def test_reanalisar_o_mesmo_formulario_nao_conta_duas_vezes(pilha: Pilha) -> None:
    """Novo ``card_id`` para o mesmo ``id_formulario`` é gravado, mas conta uma vez."""
    for _ in range(3):
        pilha.analisar(1)
    pilha.analisar(2)
    assert pilha.fila.listar() == []
    pilha.analisar(3)
    assert pilha.fila.listar()[0].sinal["payload"]["contagem"] == 3


def test_o_mesmo_card_gravado_de_novo_nao_conta_nem_reavalia(pilha: Pilha) -> None:
    """Idempotência por ``card_id``: o histórico recebe o mesmo Card três vezes."""
    card = pilha.analisar(1)
    historico = pilha.servico.historico
    assert historico is not None
    envelope = _envelope_de(card)
    for _ in range(2):
        historico(card, id_formulario=_id_formulario(1), envelope=envelope)
    linhas = pilha.armazem.da_chave(**CHAVE)
    assert [linha["card_id"] for linha in linhas] == [card["card_id"]]
    assert len(pilha.eventos(EVENTO_AVALIADO)) == 1


@dataclass(frozen=True)
class _Envelope:
    correlacao: str
    data_referencia: date
    versao_config: int
    agente: str = "amigao"


def _envelope_de(card: dict[str, Any]) -> _Envelope:
    return _Envelope(
        correlacao=card["correlacao"],
        data_referencia=date.fromisoformat(card["data_referencia"]),
        versao_config=card["versao_config"],
    )


# ------------------------------------------------------------------------------ Preco_Alvo


CAMPOS_DO_PRECO = ("preco_alvo", "motivo_preco_alvo", "base_preco_alvo", "faixa")


def _preco(card: dict[str, Any]) -> dict[str, Any]:
    return {campo: card["corpo"][campo] for campo in CAMPOS_DO_PRECO}


def test_preco_alvo_identico_com_e_sem_o_sinal() -> None:
    """Req 9.2, 20.9, 20.10: com ``padrao_recorrente`` emitido, Preco_Alvo e faixa não mudam."""
    sem_historico = _pilha()
    sem_historico.servico = _sem_historico(sem_historico.servico)
    esperado = _preco(sem_historico.analisar(9))

    com_sinal = _pilha()
    cards = [com_sinal.analisar(n) for n in (1, 2, 3)]
    assert len(com_sinal.fila.listar()) == 1
    depois = com_sinal.analisar(9)
    assert esperado["preco_alvo"] is not None
    assert all(_preco(card) == esperado for card in [*cards, depois])


def _sem_historico(servico: ServicoAmigao) -> ServicoAmigao:
    return replace(servico, historico=None)


# ------------------------------------------------------------------------------ log e PII


def test_log_de_jornada_registra_o_item_sem_pii(pilha: Pilha) -> None:
    for n in (1, 2, 3):
        pilha.analisar(n)
    (item,) = pilha.fila.listar()
    (jornada,) = pilha.eventos(EVENTO_JORNADA)
    assert jornada.agente == "amigao"
    assert jornada.detalhes is not None
    assert jornada.detalhes["item_id"] == item.id
    assert jornada.detalhes["seller_id"] == SELLER
    assert jornada.detalhes["categoria_canonica"] == CATEGORIA
    assert jornada.detalhes["uf_origem"] == "SP"
    assert jornada.detalhes["n_evidencias"] == 3
    texto = str(jornada)
    assert "cp1_" not in texto
    assert "preco" not in texto
    for n in (1, 2, 3):  # as evidências ficam no item da Fila, não no log
        assert _id_formulario(n) not in texto


def test_a_fila_de_analise_humana_recebe_o_item_sem_acionar_agente(pilha: Pilha) -> None:
    """Req 20.7: o sinal vai à Fila; nenhum consumidor de agente é chamado."""
    for n in (1, 2, 3):
        pilha.analisar(n)
    (item,) = pilha.fila.listar()
    assert item.chave == ("amigao", "seller", SELLER)
    entregues = [e for e in pilha.eventos("sinal_entregue") if e.detalhes]
    assert all(e.detalhes["tipo"] != "padrao_recorrente" for e in entregues if e.detalhes)
    assert [
        e.evento for e in pilha.repo_log.consultar() if e.evento.startswith("analise_humana")
    ] == ["analise_humana_registrada"]


def test_seller_fora_do_formato_nao_e_gravado_nem_registrado(pilha: Pilha) -> None:
    """O ``seller_id`` vai isento da omissão de 32 hexadecimais, então o formato é conferido
    antes. (E-mail e outra PII evidente o Montador de Card já descarta.)"""
    for n in (1, 2, 3):
        pilha.analisar(n, seller_id="seller_001")
    recusas = pilha.eventos(EVENTO_RECUSADO)
    assert [r.resultado for r in recusas] == [{"motivo": "seller_formato_invalido"}] * 3
    assert all("seller_001" not in str(r) for r in recusas)
    assert pilha.eventos(EVENTO_AVALIADO) == []
    assert pilha.fila.listar() == []
    chave = {"seller_id": "seller_001", "categoria_canonica": CATEGORIA}
    assert len(pilha.armazem.da_chave(**chave)) == 0


def test_falha_do_historico_nao_derruba_o_card() -> None:
    class Quebrado(ArmazemHistoricoEmMemoria):
        def registrar(self, **_: Any) -> bool:
            raise RuntimeError("estado indisponível: segredo=abc")

    pilha = _pilha(armazem=Quebrado())
    card = pilha.analisar(1)
    assert card["estado"] != "invalido"
    (falha,) = pilha.eventos(EVENTO_FALHOU)
    assert falha.resultado == {"erro": "RuntimeError"}
    assert "segredo" not in str(falha)


def test_card_invalido_nao_entra_no_historico(pilha: Pilha) -> None:
    card = pilha.analisar(1, preco=0)
    assert card["corpo"]["estado"] == "invalido"
    assert len(pilha.armazem.da_chave(**CHAVE)) == 0


# ------------------------------------------------------------------------------ Estado (DuckDB)


@pytest.fixture
def armazem_estado(tmp_path: Path) -> Iterator[ArmazemAnaliseRiscoAmigao]:
    arquivo = tmp_path / "estado" / "olist_estado.duckdb"
    arquivo.parent.mkdir()
    con = conectar(None, arquivo, "demo")
    try:
        yield ArmazemAnaliseRiscoAmigao(con)
    finally:
        con.close()


def test_historico_no_estado_conta_e_emite(armazem_estado: ArmazemAnaliseRiscoAmigao) -> None:
    """Migração 006: o mesmo fluxo com a tabela ``analise_risco_amigao`` do Estado."""
    pilha = _pilha(armazem=armazem_estado)
    for n in (1, 1, 2):
        pilha.analisar(n)
    assert pilha.fila.listar() == []
    pilha.analisar(3)
    assert pilha.fila.listar()[0].sinal["payload"]["contagem"] == 3
    linhas = armazem_estado.da_chave(**CHAVE)
    assert len(linhas) == 4
    assert set(linhas[0]) == {
        "card_id",
        "id_formulario",
        "seller_id",
        "categoria_canonica",
        "uf_origem",
        "classe",
        "data_referencia",
    }
    assert linhas[0]["data_referencia"] == DATA_REFERENCIA


def test_estado_recusa_o_mesmo_card_id(armazem_estado: ArmazemAnaliseRiscoAmigao) -> None:
    linha = {
        "card_id": "card-amigao-0000000000000001",
        "id_formulario": _id_formulario(1),
        "seller_id": SELLER,
        "categoria_canonica": CATEGORIA,
        "uf_origem": "SP",
        "classe": "alta",
        "data_referencia": DATA_REFERENCIA,
    }
    assert armazem_estado.registrar(**linha) is True
    assert armazem_estado.registrar(**{**linha, "classe": "baixa"}) is False
    (gravada,) = armazem_estado.da_chave(**CHAVE)
    assert gravada["classe"] == "alta"


@pytest.mark.parametrize(
    ("campo", "valor"),
    [
        ("card_id", "card-amigao-0001"),
        ("card_id", "joao@exemplo.com"),
        ("seller_id", "joao@exemplo.com"),
        ("id_formulario", "nao-e-uuid"),
        ("uf_origem", "sp"),
        ("classe", "altissima"),
        ("categoria_canonica", "Cama Mesa"),
    ],
)
def test_estado_recusa_campo_fora_do_formato(
    armazem_estado: ArmazemAnaliseRiscoAmigao, campo: str, valor: str
) -> None:
    linha: dict[str, Any] = {
        "card_id": "card-amigao-0000000000000001",
        "id_formulario": _id_formulario(1),
        "seller_id": SELLER,
        "categoria_canonica": CATEGORIA,
        "uf_origem": "SP",
        "classe": "alta",
        "data_referencia": DATA_REFERENCIA,
        campo: valor,
    }
    with pytest.raises(Exception, match=re.compile("constraint", re.IGNORECASE)):
        armazem_estado.registrar(**linha)


def test_limiares_invalidos_sao_recusados() -> None:
    with pytest.raises(ValueError, match="limiar_analises_risco_alto"):
        LimiaresPadraoAmigao(janela_dias=30, limiar_analises_risco_alto=0)
    with pytest.raises(ValueError, match="janela_dias"):
        LimiaresPadraoAmigao(janela_dias=True, limiar_analises_risco_alto=3)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "card_id",
    [
        "",
        "card-amigao-0001",
        "card-amigao-000000000000000G",
        "card-mercado-0000000000000001",
        "card-amigao-0000000000000001\n",
        "joao@exemplo.com",
    ],
)
def test_card_id_fora_do_formato_e_recusado_antes_do_estado(card_id: str) -> None:
    """Segurança B1: o ``card_id`` segue o formato do gerador, como o ``CHECK`` da migração 006."""
    analise = AnaliseRisco(
        card_id=card_id,
        id_formulario=_id_formulario(1),
        seller_id=SELLER,
        categoria_canonica=CATEGORIA,
        uf_origem="SP",
        classe="alta",
        data_referencia=DATA_REFERENCIA,
    )
    assert motivo_recusa(analise) == "card_id_formato_invalido"
    assert motivo_recusa(replace(analise, card_id="card-amigao-00000000000000ff")) is None
