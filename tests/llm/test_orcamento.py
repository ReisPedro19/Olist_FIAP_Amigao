"""Orcamento_LLM por agente e período, com alerta em 80% (Req 34.2, 34.3, 34.4)."""

from __future__ import annotations

from datetime import date

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from olist.llm.adaptador import PerfilLLM
from olist.llm.fallback import MOTIVO_ORCAMENTO, EventoLLM, ExecutorCadeia
from olist.llm.orcamento import (
    EVENTO_ALERTA_ORCAMENTO,
    ArmazemEmMemoria,
    ConfigOrcamento,
    OrcamentoLLM,
    chave_do_periodo,
    custo_da_chamada,
)
from tests.relogio import DATA_REFERENCIA_PADRAO

PERFIL = PerfilLLM(id="p", provedor="simulado", local=True)
PERFIL_PAGO = PerfilLLM(id="n", provedor="openai", local=False, preco_mil_tokens=0.5)
CFG = ConfigOrcamento("tokens", 1000, "mensal")


class Registro:
    def __init__(self) -> None:
        self.eventos: list[EventoLLM] = []

    def anexar(self, evento: EventoLLM) -> None:
        self.eventos.append(evento)


def _gastar(
    o: OrcamentoLLM,
    agente: str,
    tokens: int,
    data: date = DATA_REFERENCIA_PADRAO,
    cfg: ConfigOrcamento | None = CFG,
    perfil: PerfilLLM = PERFIL,
) -> None:
    o.registrar_consumo(
        agente,
        cfg,
        data,
        perfil=perfil,
        tokens_entrada=tokens - tokens // 4,
        tokens_saida=tokens // 4,
    )


def test_config_de_valores_le_o_bloco_da_configuracao_global() -> None:
    cfg = ConfigOrcamento.de_valores(
        {
            "orcamento_llm": {
                "unidade": "tokens",
                "limite": 200000,
                "periodo": "mensal",
                "alerta_pct": 80,
            }
        }
    )
    assert cfg == ConfigOrcamento("tokens", 200000.0, "mensal", 80)


def test_config_sem_alerta_pct_usa_80_e_sem_bloco_devolve_none() -> None:
    cfg = ConfigOrcamento.de_valores(
        {"orcamento_llm": {"unidade": "custo", "limite": 5, "periodo": "diario"}}
    )
    assert cfg is not None and cfg.alerta_pct == 80
    assert ConfigOrcamento.de_valores({}) is None


@pytest.mark.parametrize(
    "kw",
    [
        {"unidade": "reais"},
        {"periodo": "semanal"},
        {"limite": 0},
        {"limite": -1},
        {"alerta_pct": 0},
        {"alerta_pct": 101},
    ],
)
def test_config_invalida_e_recusada(kw: dict[str, object]) -> None:
    base: dict[str, object] = {"unidade": "tokens", "limite": 10, "periodo": "mensal"}
    with pytest.raises(ValueError):
        ConfigOrcamento(**{**base, **kw})  # type: ignore[arg-type]


def test_periodo_vem_da_data_referencia() -> None:
    d = date(2018, 8, 29)
    assert chave_do_periodo("diario", d) == "2018-08-29"
    assert chave_do_periodo("mensal", d) == "2018-08"


def test_consumo_soma_tokens_de_entrada_e_de_saida() -> None:
    o = OrcamentoLLM()
    est = o.registrar_consumo(
        "amigao", CFG, DATA_REFERENCIA_PADRAO, perfil=PERFIL, tokens_entrada=300, tokens_saida=50
    )
    assert est is not None and est.consumo == 350
    assert o.estado("amigao", CFG, DATA_REFERENCIA_PADRAO).consumo == 350


def test_consumo_e_separado_por_agente() -> None:
    o = OrcamentoLLM()
    _gastar(o, "amigao", 400)
    assert o.estado("mercado", CFG, DATA_REFERENCIA_PADRAO).consumo == 0
    assert o.estado("amigao", CFG, DATA_REFERENCIA_PADRAO).consumo == 400


def test_consumo_e_separado_por_periodo_da_data_referencia() -> None:
    o = OrcamentoLLM()
    _gastar(o, "amigao", 900, date(2018, 8, 29))
    assert not o.atingido("amigao", CFG, date(2018, 9, 1))
    assert o.estado("amigao", CFG, date(2018, 8, 1)).consumo == 900
    diario = ConfigOrcamento("tokens", 1000, "diario")
    _gastar(o, "amigao", 1000, date(2018, 8, 29), diario)
    assert o.atingido("amigao", diario, date(2018, 8, 29))
    assert not o.atingido("amigao", diario, date(2018, 8, 30))


def test_atingido_no_limite_exato_e_nao_antes() -> None:
    o = OrcamentoLLM()
    _gastar(o, "amigao", 999)
    assert not o.atingido("amigao", CFG, DATA_REFERENCIA_PADRAO)
    _gastar(o, "amigao", 1)
    assert o.atingido("amigao", CFG, DATA_REFERENCIA_PADRAO)


def test_sem_orcamento_configurado_nunca_bloqueia_nem_registra() -> None:
    o = OrcamentoLLM()
    assert not o.atingido("amigao", None, DATA_REFERENCIA_PADRAO)
    assert (
        o.registrar_consumo(
            "amigao", None, DATA_REFERENCIA_PADRAO, perfil=PERFIL, tokens_entrada=5, tokens_saida=5
        )
        is None
    )


def test_alerta_dispara_uma_vez_ao_chegar_a_80_por_cento() -> None:
    reg = Registro()
    o = OrcamentoLLM(registro=reg)
    _gastar(o, "amigao", 799)
    assert reg.eventos == []
    _gastar(o, "amigao", 1)  # 800 de 1000 = 80%
    assert len(reg.eventos) == 1
    ev = reg.eventos[0]
    assert ev.evento == EVENTO_ALERTA_ORCAMENTO and ev.agente == "amigao"
    assert ev.detalhes["consumo_pct"] == 80.0 and ev.detalhes["atingido"] is False
    _gastar(o, "amigao", 150)
    assert len(reg.eventos) == 1


def test_alerta_dispara_de_novo_em_outro_periodo_e_em_outro_agente() -> None:
    reg = Registro()
    o = OrcamentoLLM(registro=reg)
    _gastar(o, "amigao", 900, date(2018, 8, 29))
    _gastar(o, "amigao", 900, date(2018, 9, 2))
    _gastar(o, "mercado", 900, date(2018, 9, 2))
    assert [(e.agente, e.detalhes["periodo_chave"]) for e in reg.eventos] == [
        ("amigao", "2018-08"),
        ("amigao", "2018-09"),
        ("mercado", "2018-09"),
    ]


def test_alerta_respeita_alerta_pct_configurado() -> None:
    reg = Registro()
    o = OrcamentoLLM(registro=reg)
    cfg = ConfigOrcamento("tokens", 1000, "mensal", alerta_pct=50)
    _gastar(o, "amigao", 499, cfg=cfg)
    assert reg.eventos == []
    _gastar(o, "amigao", 1, cfg=cfg)
    assert len(reg.eventos) == 1


def test_chamada_unica_que_passa_do_limite_alerta_e_marca_atingido() -> None:
    reg = Registro()
    o = OrcamentoLLM(registro=reg)
    _gastar(o, "amigao", 1500)
    assert reg.eventos[0].detalhes["atingido"] is True
    assert o.atingido("amigao", CFG, DATA_REFERENCIA_PADRAO)


def test_orcamento_em_custo_usa_preco_por_mil_tokens_do_perfil() -> None:
    cfg = ConfigOrcamento("custo", 1.0, "diario")
    assert custo_da_chamada(PERFIL_PAGO, 1500, 500) == pytest.approx(1.0)
    o = OrcamentoLLM()
    o.registrar_consumo(
        "amigao",
        cfg,
        DATA_REFERENCIA_PADRAO,
        perfil=PERFIL_PAGO,
        tokens_entrada=1000,
        tokens_saida=0,
    )
    est = o.estado("amigao", cfg, DATA_REFERENCIA_PADRAO)
    assert est.consumo == pytest.approx(0.5) and not est.atingido
    o.registrar_consumo(
        "amigao",
        cfg,
        DATA_REFERENCIA_PADRAO,
        perfil=PERFIL_PAGO,
        tokens_entrada=1000,
        tokens_saida=0,
    )
    assert o.atingido("amigao", cfg, DATA_REFERENCIA_PADRAO)


def test_perfil_sem_preco_nao_consome_orcamento_em_custo() -> None:
    assert custo_da_chamada(PERFIL, 5000, 5000) == 0.0


def test_tokens_negativos_sao_recusados() -> None:
    with pytest.raises(ValueError):
        OrcamentoLLM().registrar_consumo(
            "a", CFG, DATA_REFERENCIA_PADRAO, perfil=PERFIL, tokens_entrada=-1, tokens_saida=0
        )


def test_estado_expoe_percentual_e_alerta() -> None:
    o = OrcamentoLLM()
    _gastar(o, "amigao", 825)
    est = o.estado("amigao", CFG, DATA_REFERENCIA_PADRAO)
    assert est.consumo_pct == pytest.approx(82.5) and est.alerta and not est.atingido


def test_orcamento_atingido_leva_a_degradacao_com_motivo_orcamento_atingido() -> None:
    reg = Registro()
    o = OrcamentoLLM()
    _gastar(o, "amigao", 1000)
    assert o.atingido("amigao", CFG, DATA_REFERENCIA_PADRAO)
    r = ExecutorCadeia(reg).degradar(MOTIVO_ORCAMENTO, "Texto padrão.", origem="p", agente="amigao")
    assert r.degradado and r.texto == "Texto padrão."
    assert reg.eventos[0].detalhes["motivo"] == "orcamento_atingido"


def test_armazem_proprio_e_usado() -> None:
    armazem = ArmazemEmMemoria()
    o = OrcamentoLLM(armazem)
    _gastar(o, "amigao", 100)
    assert armazem.consumo("amigao", "2018-08") == 100


# Feature: olist-ai-agents-marketplace, Property 39: Cadeia_Fallback e degradação graciosa
@settings(max_examples=100, deadline=None)
@given(
    gastos=st.lists(st.integers(0, 600), max_size=15),
    limite=st.integers(1, 3000),
    alerta=st.integers(1, 100),
)
def test_propriedade_orcamento_bloqueia_no_limite_e_alerta_so_uma_vez(
    gastos: list[int], limite: int, alerta: int
) -> None:
    reg = Registro()
    o = OrcamentoLLM(registro=reg)
    cfg = ConfigOrcamento("tokens", limite, "mensal", alerta)
    total = 0
    for g in gastos:
        _gastar(o, "amigao", g, cfg=cfg)
        total += g
        assert o.atingido("amigao", cfg, DATA_REFERENCIA_PADRAO) == (total >= limite)
    assert len(reg.eventos) == (1 if total * 100 >= alerta * limite and gastos else 0)
