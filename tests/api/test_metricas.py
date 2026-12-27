"""``GET /v1/metricas`` e ``GET /v1/admin/orcamento-llm`` (tarefa 21.2; Req 34.7, 34.8, 22.3).

Exemplos sobre o ``ServicoMetricas`` de ``apoio_metricas`` (linhas fixas, nos tipos reais). A
aplicação roda em Modo_Simulado, sem rede e sem credenciais, com o relógio do log injetado e a
Data_Referencia fixa. Toda resposta 200 é validada contra o contrato 1.13.0.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
import yaml
from fastapi.routing import APIRoute

from olist.api.app import CONTRATO_OPENAPI, criar_app
from olist.api.autorizacao import exigir_administrador
from olist.api.rotas import metricas
from olist.api.rotas.metricas import ServicoMetricas
from olist.dados.metricas_agente import LinhaMetrica
from olist.llm.orcamento import EstadoOrcamento
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.api.apoio_metricas import (
    LINHAS_AGENTE,
    MES,
    PERIODO_GC,
    PERIODO_GC_PEQUENO,
    servico_de_contrato,
)
from tests.api.cliente_asgi import ClienteAsgi, Resposta
from tests.api.contratos import erros_de_componente

ADMIN = {"X-Demo-Usuario": "admin-demo"}
SELLER = {"X-Demo-Usuario": "seller:loja_1"}
CONTRATO = yaml.safe_load(CONTRATO_OPENAPI.read_text(encoding="utf-8"))


class Montagem:
    def __init__(self, servico: ServicoMetricas | None = None) -> None:
        self.repo = RepositorioLogEmMemoria()
        log = LogEstruturado(self.repo, relogio=lambda: datetime(2018, 10, 17, 12, tzinfo=UTC))
        app = criar_app(
            ambiente="demo",
            auth_modo="simulado",
            log=log,
            sellers_demo=["loja_1"],
            servico_metricas=servico if servico is not None else servico_de_contrato(),
        )
        self.app = app
        self.cliente = ClienteAsgi(app)

    def get(self, caminho: str, cabecalhos: dict[str, str] = ADMIN) -> Resposta:
        return self.cliente.requisitar("GET", caminho, cabecalhos=cabecalhos)


def _metricas(caminho: str = "/v1/metricas", servico: ServicoMetricas | None = None) -> Any:
    r = Montagem(servico).get(caminho)
    assert r.status == 200
    corpo = r.json()
    assert erros_de_componente(CONTRATO, "Metricas", corpo) == []
    return corpo


def _por_agente(corpo: Any) -> dict[str, Any]:
    return {item["agente"]: item for item in corpo["agentes"]}


def _orcamento(caminho: str = "/v1/admin/orcamento-llm", **kw: Any) -> Any:
    r = Montagem(servico_de_contrato(**kw)).get(caminho)
    assert r.status == 200
    corpo = r.json()
    assert erros_de_componente(CONTRATO, "OrcamentoLlm", corpo) == []
    return corpo


SEM_BASE = {"valor": None, "motivo": "sem_base"}


# --------------------------------------------------------------------------- /v1/metricas
def test_sem_periodo_vale_o_mes_da_data_referencia_e_vem_um_item_por_agente() -> None:
    corpo = _metricas()
    assert corpo["periodo"] == "2018-10"
    assert [a["agente"] for a in corpo["agentes"]] == [
        "amigao",
        "reviews_alertas",
        "mercado",
        "reativacao",
    ]


def test_amigao_traz_contagens_taxas_e_llm_por_perfil_so_do_mes() -> None:
    amigao = _por_agente(_metricas())["amigao"]
    assert amigao["confianca"] == {
        "alta": 3,
        "media": 1,
        "baixa": 1,
        "dados_insuficientes": {"valor": 0.2, "motivo": None},
    }
    assert amigao["precisao"] == {"valor": 0.5, "motivo": None}
    assert amigao["adocao"] == {"valor": 0.2, "motivo": None}
    assert (amigao["escalonamento"], amigao["reativacao"]) == (None, None)
    # Ordem por perfil; a linha de setembro fica de fora.
    assert amigao["llm"] == [
        {
            "perfil": "externo",
            "tokens": 1000,
            "custo_estimado": 2.0,
            "taxa_fallback": {"valor": 0.0, "motivo": None},
            "latencia_media_ms": 800.0,
        },
        {
            "perfil": "simulado",
            "tokens": 400,
            "custo_estimado": 0.0,
            "taxa_fallback": {"valor": 0.25, "motivo": None},
            "latencia_media_ms": 120.5,
        },
    ]


def test_reviews_traz_escalonamento_e_sem_base_quando_nao_ha_feedback() -> None:
    reviews = _por_agente(_metricas())["reviews_alertas"]
    assert reviews["escalonamento"] == {"valor": 0.25, "motivo": None}
    assert reviews["precisao"] == SEM_BASE
    assert reviews["adocao"] == SEM_BASE
    assert reviews["llm"][0]["taxa_fallback"] == {"valor": 1.0, "motivo": None}


def test_agente_sem_linhas_vem_com_zero_e_sem_base() -> None:
    mercado = _por_agente(_metricas())["mercado"]
    assert mercado == {
        "agente": "mercado",
        "confianca": {"alta": 0, "media": 0, "baixa": 0, "dados_insuficientes": SEM_BASE},
        "precisao": SEM_BASE,
        "adocao": SEM_BASE,
        "escalonamento": None,
        "reativacao": None,
        "llm": [],
    }


def test_reativacao_usa_o_periodo_de_medicao_com_mais_clientes_no_mes() -> None:
    reativacao = _por_agente(_metricas())["reativacao"]["reativacao"]
    assert reativacao["tratamento"] == {
        "entrega": {"valor": 0.5, "motivo": None},
        "clique": {"valor": None, "motivo": "sem_fonte"},
        "compra": {"valor": 0.1, "motivo": None},
        "opt_out": {"valor": pytest.approx(1 / 60), "motivo": None},
    }
    assert reativacao["controle"]["compra"] == {"valor": 0.05, "motivo": None}
    assert reativacao["ganho_incremental"] == 0.05


def test_reativacao_abaixo_da_amostra_minima_sai_amostra_baixa_no_contrato() -> None:
    so_pequeno = [m for m in LINHAS_AGENTE if m.periodo == PERIODO_GC_PEQUENO]
    corpo = _metricas(servico=servico_de_contrato(linhas_agente=so_pequeno))
    reativacao = _por_agente(corpo)["reativacao"]["reativacao"]
    assert reativacao["controle"]["compra"] == {"valor": None, "motivo": "amostra_baixa"}
    assert reativacao["tratamento"]["compra"] == SEM_BASE
    assert reativacao["ganho_incremental"] is None


def test_reativacao_sem_atribuicao_no_mes_vem_sem_base() -> None:
    corpo = _metricas("/v1/metricas?agente=reativacao&periodo=2018-09")
    reativacao = corpo["agentes"][0]["reativacao"]
    assert reativacao["tratamento"]["compra"] == SEM_BASE
    assert reativacao["ganho_incremental"] is None


def test_periodo_escolhe_outro_mes() -> None:
    corpo = _metricas("/v1/metricas?periodo=2018-09&agente=amigao")
    assert corpo["periodo"] == "2018-09"
    (amigao,) = corpo["agentes"]
    assert amigao["confianca"]["alta"] == 9
    assert [(p["perfil"], p["tokens"]) for p in amigao["llm"]] == [("simulado", 18)]


def test_agente_filtra_a_lista() -> None:
    corpo = _metricas("/v1/metricas?agente=reviews_alertas")
    assert [a["agente"] for a in corpo["agentes"]] == ["reviews_alertas"]


def test_sem_data_referencia_periodo_nulo_e_lista_vazia() -> None:
    corpo = _metricas(servico=servico_de_contrato(data_referencia=None))
    assert corpo == {"periodo": None, "agentes": []}


def test_empate_de_clientes_entre_periodos_escolhe_o_menor_texto() -> None:
    def linha(periodo: str, metrica: str, unidade: str, num: int, valor: float) -> LinhaMetrica:
        return LinhaMetrica(
            "reativacao", MES, periodo, "tratamento", metrica, unidade, num, 10, valor, None
        )

    linhas = [
        linha(PERIODO_GC_PEQUENO, "clientes", "contagem", 10, 10),
        linha(PERIODO_GC_PEQUENO, "compra", "taxa", 2, 0.2),
        linha(PERIODO_GC, "clientes", "contagem", 10, 10),
        linha(PERIODO_GC, "compra", "taxa", 1, 0.1),
    ]
    assert PERIODO_GC < PERIODO_GC_PEQUENO
    corpo = _metricas(servico=servico_de_contrato(linhas_agente=linhas))
    tratamento = _por_agente(corpo)["reativacao"]["reativacao"]["tratamento"]
    assert tratamento["compra"] == {"valor": 0.1, "motivo": None}


@pytest.mark.parametrize(
    "consulta",
    ["periodo=2018-13", "periodo=18-10", "periodo=2018-1", "agente=chat", "agente="],
)
def test_parametro_fora_do_dominio_da_400(consulta: str) -> None:
    r = Montagem().get(f"/v1/metricas?{consulta}")
    assert r.status == 400
    assert r.json()["codigo"] == "REQUISICAO_INVALIDA"


def test_resposta_so_tem_agregados_sem_identificador_de_cliente_seller_ou_card() -> None:
    texto = Montagem().get("/v1/metricas").corpo.decode("utf-8")
    for proibido in ("cp1_", "seller", "card_id", "order_id", "prompt", "abcdef012345"):
        assert proibido not in texto


# --------------------------------------------------------------------------- RBAC (Decisão B)
@pytest.mark.parametrize("caminho", ["/v1/metricas", "/v1/admin/orcamento-llm"])
def test_seller_recebe_403_e_sem_identidade_401(caminho: str) -> None:
    m = Montagem()
    negado = m.get(caminho, SELLER)
    assert (negado.status, negado.json()["codigo"]) == (403, "ACESSO_NEGADO")
    anonimo = m.get(caminho, {})
    assert (anonimo.status, anonimo.json()["codigo"]) == (401, "NAO_AUTENTICADO")
    for e in m.repo.consultar():
        if e.evento == "api_erro":
            assert "prompt" not in str(e.detalhes)


def test_as_duas_rotas_exigem_o_administrador_tambem_na_propria_rota() -> None:
    """Defesa em profundidade: além do middleware por prefixo, a rota tem a dependência."""
    for rota in metricas.router.routes:
        assert isinstance(rota, APIRoute)
        chamadas = {d.call for d in rota.dependant.dependencies}
        assert exigir_administrador in chamadas, rota.path


def test_seller_e_barrado_antes_de_ler_as_fontes() -> None:
    def explodir(*_a: Any) -> Any:
        raise AssertionError("a fonte não pode ser lida para o seller")

    servico = ServicoMetricas(
        data_referencia=explodir,
        metricas_agente=explodir,
        metricas_llm=explodir,
        orcamentos=explodir,
    )
    m = Montagem(servico)
    assert m.get("/v1/metricas", SELLER).status == 403
    assert m.get("/v1/admin/orcamento-llm", SELLER).status == 403


# --------------------------------------------------------------------------- orçamento
def test_sem_agente_vem_o_agente_em_alerta_com_maior_consumo_relativo() -> None:
    corpo = _orcamento()
    assert corpo == {
        "agente": "reviews_alertas",
        "unidade": "tokens",
        "limite": 1000,
        "periodo": "mensal",
        "consumo": 990,
        "consumo_pct": 99.0,
        "alerta_pct": 99,
        "alerta": True,
    }


def test_com_agente_vem_o_orcamento_dele() -> None:
    corpo = _orcamento("/v1/admin/orcamento-llm?agente=amigao")
    assert (corpo["agente"], corpo["consumo_pct"], corpo["alerta"]) == ("amigao", 82.5, True)
    custo = _orcamento("/v1/admin/orcamento-llm?agente=reativacao")
    assert (custo["unidade"], custo["consumo_pct"], custo["alerta"]) == ("custo", 10.0, False)


def test_alerta_vence_consumo_relativo_maior_sem_alerta() -> None:
    estados = (
        EstadoOrcamento("amigao", "2018-10", "tokens", 100, "mensal", 85, 80),
        EstadoOrcamento("mercado", "2018-10", "tokens", 100, "mensal", 95, 100),
    )
    corpo = _orcamento(orcamentos=estados)
    assert (corpo["agente"], corpo["alerta"]) == ("amigao", True)


def test_sem_nenhum_alerta_vem_o_de_maior_consumo_e_empate_pelo_id() -> None:
    estados = (
        EstadoOrcamento("reativacao", "2018-10", "tokens", 100, "mensal", 10, 80),
        EstadoOrcamento("mercado", "2018-10", "tokens", 200, "mensal", 20, 80),
    )
    corpo = _orcamento(orcamentos=estados)
    assert (corpo["agente"], corpo["alerta"], corpo["consumo_pct"]) == ("mercado", False, 10.0)


def test_alerta_exatamente_em_80_por_cento() -> None:
    estados = (EstadoOrcamento("amigao", "2018-10", "tokens", 200_000, "mensal", 160_000, 80),)
    corpo = _orcamento(orcamentos=estados)
    assert (corpo["consumo_pct"], corpo["alerta"]) == (80.0, True)


def test_agente_sem_orcamento_da_404() -> None:
    r = Montagem().get("/v1/admin/orcamento-llm?agente=mercado")
    assert (r.status, r.json()["codigo"]) == (404, "RECURSO_NAO_ENCONTRADO")


def test_nenhum_orcamento_configurado_da_404() -> None:
    r = Montagem(servico_de_contrato(orcamentos=())).get("/v1/admin/orcamento-llm")
    assert r.status == 404


def test_sem_data_referencia_o_orcamento_recebe_nulo() -> None:
    zerado = (EstadoOrcamento("amigao", "", "tokens", 200_000, "mensal", 0.0, 80),)
    corpo = _orcamento(data_referencia=None, orcamentos=zerado)
    assert (corpo["consumo"], corpo["consumo_pct"], corpo["alerta"]) == (0.0, 0.0, False)


def test_sem_servico_as_duas_rotas_dao_500() -> None:
    m = Montagem()
    m.app.state.servico_metricas = None
    for caminho in ("/v1/metricas", "/v1/admin/orcamento-llm"):
        r = m.get(caminho)
        assert (r.status, r.json()["codigo"]) == (500, "ERRO_INTERNO")
