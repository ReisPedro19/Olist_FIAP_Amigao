"""``GET /v1/indicadores`` e ``GET /v1/inicio`` (tarefa 21.3; Req 25.1, 25.7, 48.8; R-18, D-I1;
FE Req 6.2, 6.6).

Aplicação real com ``ServicoIndicadores`` de teste (``tests/api/apoio_indicadores.py``): Cards do
exemplo do protótipo e linhas de indicador fixas. Sem rede e sem data atual.
"""

from __future__ import annotations

import copy
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from typing import Any

import pytest

from olist.api.app import carregar_contrato, criar_app
from olist.api.autorizacao import exigir_administrador
from olist.api.rotas import indicadores as rota
from olist.api.rotas.indicadores import ServicoIndicadores, montar_inicio, ordenar_destaques
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.api.apoio_indicadores import (
    OUTRO_SELLER,
    REF,
    SELLER,
    TODOS,
    cards_de_exemplo,
    servico_de_contrato,
)
from tests.api.cliente_asgi import ClienteAsgi
from tests.api.contratos import erros_de_componente

CAB_SELLER = {"X-Demo-Usuario": f"seller:{SELLER}"}
CAB_ADMIN = {"X-Demo-Usuario": "admin-demo"}
CONTRATO = carregar_contrato()


def _cliente(servico: ServicoIndicadores | None) -> ClienteAsgi:
    log = LogEstruturado(
        RepositorioLogEmMemoria(), relogio=lambda: datetime(2018, 10, 17, 12, tzinfo=UTC)
    )
    app = criar_app(
        ambiente="demo",
        auth_modo="simulado",
        log=log,
        sellers_demo=[SELLER, OUTRO_SELLER],
        servico_indicadores=servico,
    )
    return ClienteAsgi(app)


def _inicio(servico: ServicoIndicadores, cab: Mapping[str, str] = CAB_SELLER) -> Any:
    resposta = _cliente(servico).get(f"/v1/inicio?seller_id={SELLER}", cabecalhos=dict(cab))
    assert resposta.status == 200, resposta.corpo
    corpo = resposta.json()
    assert erros_de_componente(CONTRATO, "Inicio", corpo) == []
    return corpo


def _card(card_id: str) -> dict[str, Any]:
    return next(c for c in cards_de_exemplo() if c["card_id"] == card_id)


def _variante(base: str, card_id: str, **mudancas: Any) -> dict[str, Any]:
    card = copy.deepcopy(_card(base))
    card["card_id"] = card_id
    for caminho, valor in mudancas.items():
        alvo = card
        partes = caminho.split("__")
        for parte in partes[:-1]:
            alvo = alvo[parte]
        alvo[partes[-1]] = valor
    return card


def _ids(corpo: Mapping[str, Any]) -> list[str]:
    return [p["card_id"] for p in corpo["prioridades"]]


# --------------------------------------------------------------------------- Início


def test_inicio_com_o_exemplo_traz_indicadores_destaques_e_previas() -> None:
    """FE Req 6.2, 6.4, 6.6, 48.8: quatro indicadores, os três primeiros destaques na ordem de
    níveis (o exemplo não tem caso aberto de severidade alta: escalado, mensagem e a oportunidade
    de melhor posição) e a prévia do último Card de cada agente."""
    corpo = _inicio(servico_de_contrato())
    assert corpo["data_referencia"] == "2018-10-17"
    valores = {i["id"]: i["valor"] for i in corpo["indicadores"]}
    assert valores == {
        "casos_em_aberto": 2,
        "pedidos_atrasados": 2,
        "oportunidades_novas": 5,
        "mensagens_para_aprovar": 1,
    }
    assert all(
        i["origem"] == {"data_referencia": "2018-10-17", "n": i["valor"]}
        for i in corpo["indicadores"]
    )
    assert [(p["agente"], p["severidade"]) for p in corpo["prioridades"]] == [
        ("reviews_alertas", "alta"),
        ("reativacao", "media"),
        ("mercado", "baixa"),
    ]
    assert _ids(corpo) == ["card-review-0002", "card-reativacao-0001", "card-mercado-0001"]
    assert [a["agente"] for a in corpo["agentes"]] == list(TODOS)
    previas = {a["agente"]: (a["previa"] or {}).get("card_id") for a in corpo["agentes"]}
    assert previas == {
        "amigao": "card-amigao-0001",
        "reviews_alertas": "card-review-0003",
        "mercado": "card-mercado-0005",
        "reativacao": "card-reativacao-0001",
    }


def test_dentro_do_nivel_vale_a_ordem_da_lista_de_origem() -> None:
    """D-I1: casos pela caixa de entrada (41.14: mais antigo primeiro), mensagens por
    ``score_propensao`` decrescente e oportunidades por ``posicao_ranking``."""
    cards = [
        _variante(
            "card-review-0001",
            "k-nova",
            corpo__tempos__aberto_ha_dias=1,
            corpo__classificacao__severidade="alta",
        ),
        _variante(
            "card-review-0001",
            "k-velha",
            corpo__tempos__aberto_ha_dias=9,
            corpo__classificacao__severidade="alta",
        ),
        _variante("card-reativacao-0001", "m-baixo", corpo__segmento__score_propensao=0.1),
        _variante("card-reativacao-0001", "m-alto", corpo__segmento__score_propensao=0.9),
        _variante("card-mercado-0001", "o-3", corpo__posicao_ranking=3),
        _variante("card-mercado-0001", "o-1", corpo__posicao_ranking=1),
    ]
    destaques = ordenar_destaques(cards)
    assert [c["card_id"] for _, c in destaques] == [
        "k-velha",
        "k-nova",
        "m-alto",
        "m-baixo",
        "o-1",
        "o-3",
    ]
    assert [n for n, _ in destaques] == [1, 1, 2, 2, 3, 3]


def test_no_maximo_tres_destaques_e_oportunidade_so_sem_outros_niveis() -> None:
    """FE Req 6.6: só as oportunidades novas, as três de melhor posição, com o título da
    oportunidade."""
    cards = [c for c in cards_de_exemplo() if c["tipo"] == "mercado_oportunidade"]
    corpo = _inicio(servico_de_contrato(cards=cards))
    assert _ids(corpo) == ["card-mercado-0001", "card-mercado-0002", "card-mercado-0003"]
    assert corpo["prioridades"][0]["titulo"].startswith("Nova oportunidade: ")
    assert {p["severidade"] for p in corpo["prioridades"]} == {"baixa"}


def test_nao_sao_destaque_caso_resolvido_caso_nao_alto_e_estados_finais() -> None:
    cards = [
        _variante("card-review-0002", "resolvido", estado="resolvido", corpo__status="resolvido"),
        _variante("card-review-0001", "media", corpo__classificacao__severidade="media"),
        _variante("card-mercado-0001", "ignorada", estado="ignorada", corpo__status="ignorada"),
        _variante(
            "card-reativacao-0001", "rejeitada", estado="rejeitada", corpo__status="rejeitada"
        ),
    ]
    assert [rota.nivel_de_prioridade(c) for c in cards] == [None, None, None, None]


def test_casos_em_aberto_e_atrasados_contam_so_casos_abertos_nao_escalados() -> None:
    """FE Req 6.2: caso escalado (pelo status ou por ``escalonamento.escalado``) não conta como em
    aberto, e pedido atrasado é o caso aberto do tipo ``atraso`` (``iminente`` fica fora)."""
    cards = [
        _variante("card-review-0001", "atraso"),
        _variante("card-review-0001", "iminente", corpo__tipo="iminente"),
        _variante(
            "card-review-0001",
            "escalado-aberto",
            corpo__escalonamento={"escalado": True, "motivo": "tom_severo", "juridico": False},
        ),
        _card("card-review-0002"),
    ]
    corpo = _inicio(servico_de_contrato(cards=cards))
    valores = {i["id"]: i["valor"] for i in corpo["indicadores"]}
    assert (valores["casos_em_aberto"], valores["pedidos_atrasados"]) == (2, 1)
    assert [p["card_id"] for p in corpo["prioridades"]][:2] == [
        "card-review-0002",
        "escalado-aberto",
    ]


def test_sem_prioridades_vem_lista_vazia() -> None:
    """FE Req 6.8: o Painel mostra "Nada pendente por aqui"."""
    amigao = [c for c in cards_de_exemplo() if c["agente"] == "amigao"]
    corpo = _inicio(servico_de_contrato(cards=amigao))
    assert corpo["prioridades"] == []
    assert {i["id"]: i["valor"] for i in corpo["indicadores"]}["casos_em_aberto"] == 0


def test_nao_assinante_nao_ve_mercado_nem_reativacao() -> None:
    """R-12, F-D2: sem Olist Plus, só Reviews nos indicadores e nos destaques, e prévias nulas."""
    corpo = _inicio(servico_de_contrato(assinante=False))
    assert [i["id"] for i in corpo["indicadores"]] == ["casos_em_aberto", "pedidos_atrasados"]
    assert {p["agente"] for p in corpo["prioridades"]} == {"reviews_alertas"}
    previas = {a["agente"]: a["previa"] for a in corpo["agentes"]}
    assert previas["mercado"] is None and previas["reativacao"] is None
    assert all(a["habilitado"] for a in corpo["agentes"])


def test_agente_desabilitado_fica_fora_e_sem_previa() -> None:
    habilitados = dict.fromkeys(TODOS, True) | {"reviews_alertas": False}
    corpo = _inicio(servico_de_contrato(habilitados=habilitados))
    assert "casos_em_aberto" not in {i["id"] for i in corpo["indicadores"]}
    assert {p["agente"] for p in corpo["prioridades"]} == {"reativacao", "mercado"}
    reviews = next(a for a in corpo["agentes"] if a["agente"] == "reviews_alertas")
    assert reviews == {"agente": "reviews_alertas", "habilitado": False, "previa": None}


def test_card_de_data_futura_ou_invalido_nao_entra() -> None:
    """Card com Data_Referencia depois da vigente (nunca a data atual) e Card fora do Esquema_Card
    são descartados."""
    futuro = _variante("card-review-0002", "futuro", data_referencia="2018-10-18")
    invalido = _variante("card-review-0002", "invalido", versao_esquema="9.9")
    corpo = _inicio(servico_de_contrato(cards=[futuro, invalido]))
    assert corpo["prioridades"] == []
    assert next(a for a in corpo["agentes"] if a["agente"] == "reviews_alertas")["previa"] is None


def test_previa_do_caso_escalado_sai_sem_rascunho() -> None:
    """41.8: a prévia não mostra a resposta sugerida de caso escalado. O Esquema_Card só aceita
    rascunho com ``status`` aberto: o caso conta como escalado por ``escalonamento.escalado``."""
    escalado = _variante(
        "card-review-0001",
        "escalado-com-rascunho",
        corpo__escalonamento={"escalado": True, "motivo": "tom_severo", "juridico": False},
    )
    inicio = montar_inicio(
        SELLER, REF, {"reviews_alertas": [escalado]}, dict.fromkeys(TODOS, True), True
    )
    previa = inicio["agentes"][1]["previa"]
    assert previa["card_id"] == "escalado-com-rascunho" and "rascunho" not in previa["corpo"]
    assert "rascunho" in escalado["corpo"]  # a cópia do repositório não muda


def test_seller_so_le_o_proprio_e_seller_fora_da_carga_da_404() -> None:
    cliente = _cliente(servico_de_contrato())
    alheio = cliente.get(f"/v1/inicio?seller_id={OUTRO_SELLER}", cabecalhos=CAB_SELLER)
    assert alheio.status == 403 and alheio.json()["codigo"] == "ACESSO_NEGADO"
    fora = cliente.get("/v1/inicio?seller_id=seller_999", cabecalhos=CAB_ADMIN)
    assert fora.status == 404 and fora.json()["codigo"] == "RECURSO_NAO_ENCONTRADO"
    admin = cliente.get(f"/v1/inicio?seller_id={OUTRO_SELLER}", cabecalhos=CAB_ADMIN)
    assert admin.status == 200 and admin.json()["prioridades"] == []


def test_inicio_sem_data_referencia_responde_erro_interno() -> None:
    cliente = _cliente(servico_de_contrato(data_referencia=None))
    resposta = cliente.get(f"/v1/inicio?seller_id={SELLER}", cabecalhos=CAB_SELLER)
    assert resposta.status == 500 and resposta.json()["codigo"] == "ERRO_INTERNO"


def test_sem_servico_as_duas_rotas_respondem_500() -> None:
    cliente = _cliente(None)
    for caminho, cab in (
        (f"/v1/inicio?seller_id={SELLER}", CAB_SELLER),
        ("/v1/indicadores", CAB_ADMIN),
    ):
        resposta = cliente.get(caminho, cabecalhos=cab)
        assert resposta.status == 500 and resposta.json()["codigo"] == "ERRO_INTERNO"


# --------------------------------------------------------------------------- Indicadores


def _indicadores(caminho: str, servico: ServicoIndicadores | None = None) -> Any:
    resposta = _cliente(servico or servico_de_contrato()).get(caminho, cabecalhos=CAB_ADMIN)
    assert resposta.status == 200, resposta.corpo
    corpo = resposta.json()
    assert erros_de_componente(CONTRATO, "Indicadores", corpo) == []
    return corpo


def test_indicadores_do_mes_da_data_referencia_com_base_meta_e_motivos() -> None:
    corpo = _indicadores("/v1/indicadores")
    assert corpo["periodo"] == "2018-10"
    por_id = {i["indicador"]: i for i in corpo["itens"]}
    assert por_id["recompra"] == {
        "indicador": "recompra",
        "agente": None,
        "valor": 0.0312,
        "motivo": None,
        "base": 0.0312,
        "meta": 0.12,
        "data_referencia": "2018-10-17",
    }
    assert por_id["recompra_coorte_30"]["motivo"] == "amostra_baixa"
    assert por_id["avaliacoes_baixas_sem_tratamento"]["motivo"] == "sem_base"


def test_periodo_escolhe_o_mes_e_sem_data_referencia_a_lista_e_vazia() -> None:
    meses: list[Any] = []
    servico = servico_de_contrato()
    espiao = ServicoIndicadores(
        data_referencia=servico.data_referencia,
        indicadores=lambda dia, mes: meses.append((dia, mes)) or servico.indicadores(dia, mes),
        repositorio_cards=servico.repositorio_cards,
        seller_existe=servico.seller_existe,
        assinante=servico.assinante,
        habilitados=servico.habilitados,
    )
    assert _indicadores("/v1/indicadores?periodo=2018-03", espiao)["periodo"] == "2018-03"
    assert meses == [(REF, REF.replace(month=3, day=1))]
    vazio = _indicadores("/v1/indicadores", servico_de_contrato(data_referencia=None))
    assert vazio == {"periodo": None, "itens": []}


def test_indicadores_exigem_o_administrador_tambem_na_propria_rota() -> None:
    """Decisão B: além do middleware por prefixo, a rota depende de ``exigir_administrador``."""
    rotas = [r for r in rota.router.routes if getattr(r, "path", "") == "/v1/indicadores"]
    assert len(rotas) == 1
    dependencias = [d.call for d in rotas[0].dependant.dependencies]  # type: ignore[attr-defined]
    assert exigir_administrador in dependencias
    negado = _cliente(servico_de_contrato()).get("/v1/indicadores", cabecalhos=CAB_SELLER)
    assert negado.status == 403


@pytest.mark.parametrize("periodo", ["2018-13", "18-01", "2018-1"])
def test_periodo_malformado_da_400(periodo: str) -> None:
    resposta = _cliente(servico_de_contrato()).get(
        f"/v1/indicadores?periodo={periodo}", cabecalhos=CAB_ADMIN
    )
    assert resposta.status == 400


def _sem_pii(valores: Iterable[Any]) -> bool:
    return all("cp1_" not in repr(v) for v in valores)


def test_resposta_dos_indicadores_nao_tem_pseudonimo() -> None:
    assert _sem_pii(_indicadores("/v1/indicadores")["itens"])
