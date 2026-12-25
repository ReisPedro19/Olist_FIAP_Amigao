"""Propriedades do limiar do Amigão para ``padrao_recorrente`` (tarefa 13.10; Req 20.3, 20.6,
20.9, 20.10, 48.2; R-10, F-D3).

Property 28 ganha o gerador do Amigão: todo ``padrao_recorrente`` que o histórico emite é um dos
quatro sinais autorizados, cumpre o contrato, vai à Fila de Análise Humana sem acionar agente e sai
exatamente quando o modelo de referência (escrito à parte) diz que o limiar foi atingido. Property
61 ganha o histórico: com ou sem o sinal emitido, o Preco_Alvo e a faixa são os mesmos.
Modo_Simulado, sem rede, relógio injetado.
"""

from __future__ import annotations

import itertools
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from hypothesis import HealthCheck, event, given, settings
from hypothesis import strategies as st

from olist.agentes.amigao.historico import (
    ArmazemHistoricoEmMemoria,
    HistoricoPadraoAmigao,
    LimiaresPadraoAmigao,
)
from olist.composicao import montar_pipeline_amigao, montar_servico_amigao
from olist.dados.cache import CacheTTL
from olist.nucleo.acoes import RepositorioCardsEmMemoria
from olist.nucleo.analise_humana import FilaAnaliseHumana, RepositorioAnaliseHumanaEmMemoria
from olist.nucleo.barramento import AGENTE_DO_DESTINO, TIPOS_AUTORIZADOS, Barramento
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.api.apoio_amigao import (
    DATA_REFERENCIA,
    INSTANTE,
    FonteFalsa,
    RelogioMonotonico,
    configuracao_amigao,
    formulario,
    mapear_categoria,
)
from tests.api.contratos import erros_de_esquema
from tests.geradores.amigao_ia import SnapshotDoBanco, cadastros_do_amigao, snapshots_do_banco
from tests.geradores.amigao_padrao import (
    SELLERS,
    Passo,
    PassoAnalise,
    historicos_do_amigao,
    id_formulario,
    limiares_padrao,
)

SEM_LENTIDAO = [HealthCheck.too_slow, HealthCheck.data_too_large]
CHAVES_PROIBIDAS = ("cliente_pseudo", "customer", "preco", "texto", "email", "cpf")


@dataclass(frozen=True)
class _Envelope:
    correlacao: str
    data_referencia: date
    versao_config: int
    agente: str = "amigao"


class _Modelo:
    """Referência da regra do design, sem o código de produção: chave (seller, categoria, UF),
    formulários distintos de classe alta em ``(dia - janela, dia]``, primeira gravação vale."""

    def __init__(self, limiares: LimiaresPadraoAmigao) -> None:
        self._limiares = limiares
        self._linhas: dict[str, PassoAnalise] = {}
        self.pendentes: set[str] = set()

    def analisar(self, p: PassoAnalise) -> tuple[str, list[str]]:
        if p.card_id in self._linhas:
            return "repetido", []
        self._linhas[p.card_id] = p
        if p.classe != "alta":
            return "sem_risco_alto", []
        inicio = p.dia - timedelta(days=self._limiares.janela_dias)
        formularios = sorted(
            {
                o.id_formulario
                for o in self._linhas.values()
                if (o.seller_id, o.categoria_canonica, o.uf_origem)
                == (p.seller_id, p.categoria_canonica, p.uf_origem)
                and o.classe == "alta"
                and inicio < o.dia <= p.dia
            }
        )
        if len(formularios) < self._limiares.limiar_analises_risco_alto:
            return "abaixo_limiar", formularios
        if p.seller_id in self.pendentes:
            return "suprimido", formularios
        self.pendentes.add(p.seller_id)
        return "emitido", formularios


def _sem_pii(valor: Any) -> bool:
    if isinstance(valor, Mapping):
        return all(
            not any(p in str(k).lower() for p in CHAVES_PROIBIDAS) and _sem_pii(v)
            for k, v in valor.items()
        )
    if isinstance(valor, list):
        return all(_sem_pii(v) for v in valor)
    return True


# Feature: olist-ai-agents-marketplace, Property 28: Sinais autorizados
@settings(suppress_health_check=SEM_LENTIDAO, deadline=None)
@given(passos=historicos_do_amigao(), limiares=limiares_padrao)
def test_property_28_padrao_recorrente_do_amigao_e_sinal_autorizado_e_vai_a_fila(
    passos: list[Passo], limiares: LimiaresPadraoAmigao
) -> None:
    """Req 20.1, 20.6, 20.7, R-10, F-D3, com o gerador de histórico do Amigão."""
    viva = configuracao_amigao()
    log = LogEstruturado(RepositorioLogEmMemoria(), relogio=lambda: INSTANTE)
    fila = FilaAnaliseHumana(RepositorioAnaliseHumanaEmMemoria(), log, lambda: INSTANTE)
    barramento = Barramento(viva, log, fila)
    acionados: list[Mapping[str, Any]] = []
    for destino in AGENTE_DO_DESTINO:
        barramento.registrar_consumidor(destino, acionados.append)
    historico = HistoricoPadraoAmigao(
        armazem=ArmazemHistoricoEmMemoria(),
        log=log,
        padrao_pendente=fila.padrao_pendente,
        limiares_da_versao=lambda _versao: limiares,
        fabrica_emissor=barramento.emissor_para,
    )
    modelo = _Modelo(limiares)
    versao = viva.vigente().versao
    contador = itertools.count()

    for passo in passos:
        if not isinstance(passo, PassoAnalise):
            pendentes = [
                i for i in fila.listar("pendente") if i.sinal["payload"]["valor"] == passo.seller_id
            ]
            for item in pendentes:
                fila.decidir(item.id, passo.decisao, "admin-1")
            modelo.pendentes.discard(passo.seller_id)
            continue
        antes = len(fila.listar())
        envelope = _Envelope(f"c-{next(contador)}", passo.dia, versao)
        obtido = historico(passo.card(), id_formulario=passo.id_formulario, envelope=envelope)
        esperado, formularios = modelo.analisar(passo)
        event(f"status={esperado}")
        assert obtido.status == esperado, (obtido, esperado)
        if esperado in ("abaixo_limiar", "suprimido", "emitido"):
            assert obtido.contagem == len(formularios)
        if esperado != "emitido":
            assert len(fila.listar()) == antes
            continue
        item = fila.listar()[-1]
        assert obtido.item_id == item.id
        sinal = item.sinal
        assert sinal["tipo"] in TIPOS_AUTORIZADOS
        assert erros_de_esquema("sinais/padrao_recorrente.json", sinal) == []
        assert sinal["data_referencia"] == passo.dia.isoformat()
        assert sinal["payload"]["evidencias"] == formularios
        assert sinal["payload"]["limiar"] == limiares.limiar_analises_risco_alto
        assert sinal["payload"]["janela_dias"] == limiares.janela_dias
        assert _sem_pii(sinal["payload"])

    assert acionados == []  # padrao_recorrente nunca aciona agente (Req 20.7)
    for seller in SELLERS:  # no máximo um item pendente por padrão (R-10)
        assert sum(i.chave[2] == seller for i in fila.listar("pendente")) <= 1


CAMPOS_DO_PRECO = ("preco_alvo", "motivo_preco_alvo", "base_preco_alvo", "faixa")
SELLER = SELLERS[0]


def _servico(snapshot: SnapshotDoBanco, *, com_historico: bool) -> tuple[Any, FilaAnaliseHumana]:
    fonte = FonteFalsa(
        benchmark=dict(snapshot.benchmark),
        frete=dict(snapshot.frete),
        risco=[dict(r) for r in snapshot.risco],
    )
    viva = configuracao_amigao()
    log = LogEstruturado(RepositorioLogEmMemoria(), relogio=lambda: INSTANTE)
    fila = FilaAnaliseHumana(RepositorioAnaliseHumanaEmMemoria(), log, lambda: INSTANTE)
    barramento = Barramento(viva, log, fila)
    relogio = RelogioMonotonico()
    contador = itertools.count(1)
    servico = montar_servico_amigao(
        configuracao=viva,
        log=log,
        repositorio_cards=RepositorioCardsEmMemoria(),
        pipeline=montar_pipeline_amigao(
            fabrica_fonte=lambda: fonte,
            mapeador=mapear_categoria,
            cache_risco=CacheTTL(ttl=timedelta(hours=12), relogio=lambda: INSTANTE),
            relogio=lambda: INSTANTE,
            relogio_monotonico=relogio,
        ),
        data_referencia=lambda: DATA_REFERENCIA,
        relogio=lambda: INSTANTE,
        relogio_monotonico=relogio,
        gerar_card_id=lambda: f"card-amigao-{next(contador):016x}",
        fabrica_emissor=barramento.emissor_para,
        armazem_historico=ArmazemHistoricoEmMemoria() if com_historico else None,
        padrao_pendente=fila.padrao_pendente,
    )
    return servico, fila


def _preco(card: Mapping[str, Any]) -> dict[str, Any]:
    return {campo: card["corpo"].get(campo) for campo in CAMPOS_DO_PRECO}


# Feature: olist-ai-agents-marketplace, Property 61: Sinais não alteram o Preco_Alvo
@settings(suppress_health_check=SEM_LENTIDAO, deadline=None)
@given(
    snapshot=snapshots_do_banco(),
    cadastro=cadastros_do_amigao(),
    analises=st.integers(min_value=1, max_value=5),
)
def test_property_61_padrao_recorrente_do_amigao_nao_altera_o_preco_alvo(
    snapshot: SnapshotDoBanco, cadastro: dict[str, Any], analises: int
) -> None:
    """Req 9.2, 20.9, 20.10: o histórico e o ``padrao_recorrente`` que ele emite não mudam o
    Preco_Alvo nem a faixa, em qualquer snapshot e em qualquer número de análises."""
    base = {**cadastro, "seller_id": SELLER}
    sem, _ = _servico(snapshot, com_historico=False)
    esperado = _preco(
        sem.analisar(formulario(**base, id_formulario=id_formulario(0)), correlacao="c-0")
    )

    com, fila = _servico(snapshot, com_historico=True)
    for n in range(analises + 1):
        card = com.analisar(formulario(**base, id_formulario=id_formulario(n)), correlacao=f"c-{n}")
        assert _preco(card) == esperado
    event(f"padrao_emitido={bool(fila.listar())}")
