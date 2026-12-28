"""``GET /v1/log``: filtros, RBAC, mascaramento e paginação (tarefa 21.5; Req 22.8, 22.14, 22.15,
32.5, 38.9).

Exemplos na aplicação real em Modo_Simulado, sem rede e sem credenciais, com relógio injetado.
O seller vê só as entradas das próprias requisições. O Administrador vê todas. Nenhuma entrada sai
com segredo, ``prompt``, ``resposta`` ou PII.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

from olist.agentes.reativacao.acoes import EVENTO_CONTROLE_CONTAMINADO
from olist.agentes.reativacao.grupo_controle import EVENTO_CONTROLE
from olist.api.app import CONTRATO_OPENAPI, carregar_contrato
from olist.api.rotas.log import (
    AGENTES,
    EVENTOS_SO_ADMINISTRADOR,
    codificar_cursor,
    intervalo_do_periodo,
)
from olist.llm.fallback import EventoLLM
from olist.llm.registro_log import RegistroNoLog
from olist.observabilidade.log_estruturado import EntradaLog, RegistroAutoria
from tests.api.apoio_log import (
    CAB_ADMIN,
    CAB_S1,
    CAB_S2,
    DO_ADMIN,
    DO_S1,
    DO_S2,
    EMAIL,
    PSEUDO,
    S1,
    S2,
    SEGREDO,
    MontagemLog,
)
from tests.api.contratos import erros_de_componente

CONTRATO = carregar_contrato(CONTRATO_OPENAPI)


def _ids(resposta: Any) -> list[str]:
    return [i["correlacao"] for i in resposta.json()["itens"]]


def _conferir_schema(corpo: dict[str, Any]) -> None:
    for item in corpo["itens"]:
        assert erros_de_componente(CONTRATO, "EntradaLog", item) == []


@pytest.fixture
def m() -> MontagemLog:
    montagem = MontagemLog()
    montagem.registrar_como(DO_S1, correlacao="c-s1", evento="acao_registrada", agente="amigao")
    montagem.registrar_como(DO_S2, correlacao="c-s2", evento="acao_registrada", agente="amigao")
    montagem.registrar_como(DO_ADMIN, correlacao="c-admin", evento="config_alterada")
    montagem.registrar_como(None, correlacao="c-agendador", evento="varredura_diaria")
    return montagem


# ------------------------------------------------------------------------------- RBAC


def test_seller_ve_so_as_entradas_das_proprias_requisicoes(m: MontagemLog) -> None:
    resposta = m.get("/v1/log")
    assert resposta.status == 200
    assert _ids(resposta) == ["c-s1"]
    assert resposta.json()["total"] == 1
    _conferir_schema(resposta.json())


def test_outro_seller_nao_ve_as_do_primeiro(m: MontagemLog) -> None:
    assert _ids(m.get("/v1/log", CAB_S2)) == ["c-s2"]


def test_administrador_ve_todas_as_entradas(m: MontagemLog) -> None:
    corpo = m.get("/v1/log?limite=100", CAB_ADMIN).json()
    correlacoes = {i["correlacao"] for i in corpo["itens"]}
    assert {"c-s1", "c-s2", "c-admin", "c-agendador"} <= correlacoes
    assert corpo["total"] == len(m.log.consultar())
    _conferir_schema(corpo)


def test_administrador_com_seller_id_ve_as_requisicoes_daquele_seller(m: MontagemLog) -> None:
    assert _ids(m.get(f"/v1/log?seller_id={S2}", CAB_ADMIN)) == ["c-s2"]


def test_seller_com_o_proprio_seller_id_passa_e_com_outro_da_403(m: MontagemLog) -> None:
    assert _ids(m.get(f"/v1/log?seller_id={S1}")) == ["c-s1"]
    negado = m.get(f"/v1/log?seller_id={S2}")
    assert negado.status == 403
    assert negado.json()["codigo"] == "ACESSO_NEGADO"


def test_sem_identidade_da_401() -> None:
    resposta = MontagemLog().get("/v1/log", {})
    assert resposta.status == 401
    assert resposta.json()["codigo"] == "NAO_AUTENTICADO"


def test_eventos_do_grupo_controle_nao_chegam_ao_seller_e_chegam_ao_administrador() -> None:
    m = MontagemLog()
    for evento in (EVENTO_CONTROLE, EVENTO_CONTROLE_CONTAMINADO):
        m.registrar_como(
            DO_S1, correlacao="c-fila", evento=evento, detalhes={"cliente_pseudo": PSEUDO}
        )
    m.registrar_como(DO_S1, correlacao="c-fila", evento="reativacao_fila_calculada")
    assert [i["tipo_evento"] for i in m.get("/v1/log").json()["itens"]] == [
        "reativacao_fila_calculada"
    ]
    admin = m.get("/v1/log?correlacao=c-fila", CAB_ADMIN).json()["itens"]
    assert {i["tipo_evento"] for i in admin} == {
        EVENTO_CONTROLE,
        EVENTO_CONTROLE_CONTAMINADO,
        "reativacao_fila_calculada",
    }


def test_a_lista_de_eventos_so_do_administrador_e_a_dos_agentes() -> None:
    assert {EVENTO_CONTROLE, EVENTO_CONTROLE_CONTAMINADO} == EVENTOS_SO_ADMINISTRADOR


def test_entrada_que_cita_outro_seller_nao_chega_ao_seller() -> None:
    m = MontagemLog()
    m.registrar_como(DO_S1, correlacao="c-alheio", detalhes={"seller_id": S2})
    m.registrar_como(DO_S1, correlacao="c-proprio", detalhes={"seller_id": S1})
    assert _ids(m.get("/v1/log")) == ["c-proprio"]


def test_app_sem_registro_de_autoria_nao_mostra_nada_ao_seller() -> None:
    m = MontagemLog(sem_autoria=True)
    m.log.registrar(correlacao="c-x", evento="acao_registrada")
    assert m.get("/v1/log").json() == {"itens": [], "total": 0, "proximo_cursor": None}
    assert m.get("/v1/log", CAB_ADMIN).json()["total"] >= 1


def test_requisicao_real_do_seller_grava_entradas_com_a_autoria_dele() -> None:
    """A negativa de rota administrativa vira ``api_erro`` com a correlação da requisição."""
    m = MontagemLog()
    negada = m.get("/v1/admin/agentes/amigao/config", CAB_S1)
    assert negada.status == 403
    correlacao = negada.cabecalhos["x-correlacao"]
    itens = m.get("/v1/log").json()["itens"]
    assert [(i["correlacao"], i["tipo_evento"]) for i in itens] == [(correlacao, "api_erro")]
    assert m.get("/v1/log", CAB_S2).json()["itens"] == []
    entrada = m.log.reconstituir(correlacao)[0]
    assert entrada.autoria == DO_S1


def test_a_autoria_morre_com_a_requisicao() -> None:
    m = MontagemLog()
    resposta = m.get("/v1/log?periodo=2018-13")
    assert resposta.status == 400
    correlacao = resposta.cabecalhos["x-correlacao"]
    assert m.autoria.de(correlacao) is None
    m.log.registrar(correlacao=correlacao, evento="tarde_demais")
    assert [e.autoria for e in m.log.reconstituir(correlacao)] == [DO_S1, None]


def test_o_primeiro_vinculo_da_correlacao_vale() -> None:
    registro = RegistroAutoria()
    registro.vincular("c-1", DO_S1)
    registro.vincular("c-1", DO_S2)
    assert registro.de("c-1") == DO_S1
    registro.desvincular("c-1")
    registro.desvincular("c-1")
    assert registro.de("c-1") is None


def test_requisicao_de_administrador_nunca_chega_ao_seller() -> None:
    m = MontagemLog()
    m.get("/v1/admin/agentes/amigao/inexistente", CAB_ADMIN)  # 404 do administrador
    assert m.get("/v1/log").json()["itens"] == []


# ------------------------------------------------------------------- o que sai da entrada


def test_entrada_sai_sem_prompt_resposta_detalhes_nem_hash(m: MontagemLog) -> None:
    m.registrar_como(
        DO_S1,
        correlacao="c-llm",
        evento="chat_resposta",
        agente="amigao",
        subagente="explicador_amigao",
        modelo="simulado",
        versao_config=7,
        prompt="Explique o preço do seller",
        resposta="O preço está na faixa.",
        entrada={"x": 1},
        detalhes={"cliente_pseudo": PSEUDO},
    )
    item = m.get("/v1/log?correlacao=c-llm").json()["itens"][0]
    assert set(item) == {
        "id",
        "ts",
        "correlacao",
        "agente",
        "subagente",
        "tipo_evento",
        "versao_config",
        "modelo",
        "decisao_humana",
        "acao",
        "resultado",
    }
    assert (item["agente"], item["subagente"], item["modelo"], item["versao_config"]) == (
        "amigao",
        "explicador_amigao",
        "simulado",
        7,
    )


def test_entrada_de_llm_da_requisicao_do_seller_chega_a_ele_sem_prompt_resposta_nem_detalhes() -> (
    None
):
    """Desde o #420, o Gateway_LLM grava pelo ``LogEstruturado`` (``RegistroNoLog``), então a
    entrada de LLM herda a autoria da requisição que a causou (LOG-P2)."""
    m = MontagemLog()
    m.autoria.vincular("c-req-llm", DO_S1)
    try:
        RegistroNoLog(m.log).anexar(
            EventoLLM(
                "llm_chamada",
                "amigao",
                "explicador_amigao",
                "c-req-llm",
                {"perfil": "perfil-local", "tokens_entrada": 10, "cliente_pseudo": PSEUDO},
                modelo="simulado",
                prompt_ref={"id": "instrucao_sistema", "versao": 3},
            )
        )
    finally:
        m.autoria.desvincular("c-req-llm")
    assert m.log.reconstituir("c-req-llm")[0].autoria == DO_S1
    corpo = m.get("/v1/log?correlacao=c-req-llm").json()
    assert [(i["tipo_evento"], i["modelo"]) for i in corpo["itens"]] == [
        ("llm_chamada", "simulado")
    ]
    _conferir_schema(corpo)
    item = corpo["itens"][0]
    assert {"prompt", "resposta", "detalhes", "entrada_hash"}.isdisjoint(item)
    bruto = json.dumps(item)
    for vazamento in ("instrucao_sistema", "perfil-local", "tokens_entrada", PSEUDO):
        assert vazamento not in bruto
    assert m.get("/v1/log?correlacao=c-req-llm", CAB_S2).json()["itens"] == []
    assert m.get("/v1/log?correlacao=c-req-llm", CAB_ADMIN).json()["total"] == 1


def test_segredo_nunca_sai_nem_gravado_sem_omissao() -> None:
    """Segunda barreira: entrada anexada direto ao repositório, sem passar pelo ``registrar``."""
    m = MontagemLog()
    m.repo.anexar(
        EntradaLog(
            id=999,
            ts=datetime(2018, 8, 21, tzinfo=UTC),
            correlacao="c-direto",
            evento="evento_de_teste",
            acao={"api_key": "valor-qualquer", "texto": f"use {SEGREDO}"},
            resultado=f"token {SEGREDO}",
            decisao_humana={"senha": "abc"},
        )
    )
    corpo = m.get("/v1/log?correlacao=c-direto", CAB_ADMIN).corpo.decode()
    assert SEGREDO not in corpo
    assert "valor-qualquer" not in corpo
    assert "abc" not in corpo
    assert "[omitido]" in corpo


def test_pii_vira_mascarado_e_cliente_pseudo_so_aparece_ao_administrador() -> None:
    m = MontagemLog()
    m.registrar_como(
        DO_S1,
        correlacao="c-pii",
        evento="reativacao_mensagem_preparada",
        agente="reativacao",
        acao={"cliente_pseudo": PSEUDO, "obs": f"contato {EMAIL} ou (11) 91234-5678"},
        resultado={PSEUDO: "sugerida"},
    )
    do_seller = m.get("/v1/log?correlacao=c-pii").corpo.decode()
    assert PSEUDO not in do_seller and "cp1_" not in do_seller
    assert EMAIL not in do_seller and "91234-5678" not in do_seller
    assert "<mascarado>" in do_seller
    do_admin = m.get("/v1/log?correlacao=c-pii", CAB_ADMIN).json()["itens"][0]
    assert PSEUDO in do_admin["acao"] and PSEUDO in do_admin["resultado"]
    assert EMAIL not in do_admin["acao"]


def test_campos_estruturados_saem_como_texto_json(m: MontagemLog) -> None:
    m.registrar_como(
        DO_S1,
        correlacao="c-json",
        decisao_humana={"usuario_id": f"seller:{S1}", "papel": "seller"},
        acao={"tipo": "ignorar_recomendacao"},
        resultado={"aceita": True},
    )
    item = m.get("/v1/log?correlacao=c-json").json()["itens"][0]
    assert item["acao"] == '{"tipo":"ignorar_recomendacao"}'
    assert item["resultado"] == '{"aceita":true}'
    assert item["decisao_humana"] == '{"papel":"seller","usuario_id":"seller:seller_001"}'


def test_agente_fora_do_enum_do_contrato_sai_nulo() -> None:
    m = MontagemLog()
    m.registrar_como(DO_S1, correlacao="c-ag", agente="amigao_s3")
    item = m.get("/v1/log").json()["itens"][0]
    assert item["agente"] is None
    _conferir_schema(m.get("/v1/log").json())


def test_lista_de_agentes_e_o_enum_do_contrato() -> None:
    comum = json.loads((CONTRATO_OPENAPI.parent / "esquema_card" / "comum.json").read_text("utf-8"))
    assert tuple(comum["$defs"]["agente"]["enum"]) == AGENTES


# ---------------------------------------------------------------------------- filtros


def _seller_com_entradas() -> MontagemLog:
    m = MontagemLog()
    m.relogio.agora = datetime(2018, 7, 31, 23, 59, tzinfo=UTC)
    m.registrar_como(DO_S1, correlacao="c-jul", agente="amigao", evento="amigao_analise")
    m.relogio.agora = datetime(2018, 8, 1, 0, 0, tzinfo=UTC)
    m.registrar_como(DO_S1, correlacao="c-ago1", agente="reviews_alertas", evento="caso_aberto")
    m.relogio.agora = datetime(2018, 8, 31, 23, 59, 59, tzinfo=UTC)
    m.registrar_como(DO_S1, correlacao="c-ago2", agente="amigao", evento="acao_registrada")
    m.relogio.agora = datetime(2018, 9, 1, 0, 0, tzinfo=UTC)
    m.registrar_como(DO_S1, correlacao="c-set", agente="mercado", evento="acao_registrada")
    return m


def test_filtro_por_periodo_usa_o_mes_do_ts_com_limites_inclusivos() -> None:
    m = _seller_com_entradas()
    assert _ids(m.get("/v1/log?periodo=2018-08")) == ["c-ago2", "c-ago1"]
    assert _ids(m.get("/v1/log?periodo=2018-07")) == ["c-jul"]
    assert _ids(m.get("/v1/log?periodo=2017-08")) == []


def test_filtro_por_agente_e_por_tipo_de_evento() -> None:
    m = _seller_com_entradas()
    assert _ids(m.get("/v1/log?agente=amigao")) == ["c-ago2", "c-jul"]
    assert _ids(m.get("/v1/log?tipo_evento=acao_registrada")) == ["c-set", "c-ago2"]
    combinados = m.get("/v1/log?agente=amigao&tipo_evento=acao_registrada&periodo=2018-08")
    assert _ids(combinados) == ["c-ago2"]


def test_correlacao_reconstitui_a_decisao_em_ordem_fixa() -> None:
    """Req 22.8: as entradas de uma correlação, da mais recente para a mais antiga."""
    m = MontagemLog()
    for evento in ("execucao_iniciada", "amigao_analise", "acao_registrada"):
        m.registrar_como(DO_S1, correlacao="c-decisao", evento=evento, agente="amigao")
    m.registrar_como(DO_S1, correlacao="c-outra", evento="acao_registrada")
    itens = m.get("/v1/log?correlacao=c-decisao").json()["itens"]
    assert [i["tipo_evento"] for i in itens] == [
        "acao_registrada",
        "amigao_analise",
        "execucao_iniciada",
    ]


def test_empate_de_ts_desempata_por_id_decrescente() -> None:
    m = MontagemLog()
    m.relogio.passo = timedelta(0)
    for n in range(3):
        m.registrar_como(DO_S1, correlacao=f"c-{n}")
    ids = [int(i["id"]) for i in m.get("/v1/log").json()["itens"]]
    assert ids == sorted(ids, reverse=True)


@pytest.mark.parametrize(
    ("consulta", "campo"),
    [
        ("periodo=2018-13", "periodo"),
        ("periodo=2018-00", "periodo"),
        ("periodo=0000-01", "periodo"),
        ("periodo=2018-1", "periodo"),
        ("periodo=2018-08-01", "periodo"),
        ("periodo=%EF%BC%92%EF%BC%90%EF%BC%91%EF%BC%98-08", "periodo"),  # dígitos largos
        ("agente=amigao_s1", "agente"),
        ("tipo_evento=", "tipo_evento"),
        ("tipo_evento=" + "x" * 129, "tipo_evento"),
        ("correlacao=", "correlacao"),
        ("seller_id=", "seller_id"),
        ("limite=0", "limite"),
        ("limite=101", "limite"),
        ("limite=dez", "limite"),
        ("cursor=", "cursor"),
        ("cursor=" + "a" * 513, "cursor"),
    ],
)
def test_filtro_fora_do_dominio_da_400_sem_ecoar_o_valor(consulta: str, campo: str) -> None:
    resposta = MontagemLog().get("/v1/log?" + consulta)
    assert resposta.status == 400, resposta.corpo
    corpo = resposta.json()
    assert corpo["codigo"] == "REQUISICAO_INVALIDA"
    assert [d["campo"] for d in corpo["detalhes"]] == [campo]


def test_intervalo_do_periodo_cobre_o_mes_inteiro() -> None:
    assert intervalo_do_periodo("2018-02") == (date(2018, 2, 1), date(2018, 2, 28))
    assert intervalo_do_periodo("2016-02") == (date(2016, 2, 1), date(2016, 2, 29))
    assert intervalo_do_periodo("2018-12") == (date(2018, 12, 1), date(2018, 12, 31))
    with pytest.raises(ValueError):
        intervalo_do_periodo("2018-02\n")


# --------------------------------------------------------------------------- paginação


def test_paginas_seguem_o_cursor_sem_repetir_nem_pular() -> None:
    m = MontagemLog()
    for n in range(7):
        m.registrar_como(DO_S1, correlacao=f"c-{n}")
    primeira = m.get("/v1/log?limite=3").json()
    assert primeira["total"] == 7 and len(primeira["itens"]) == 3
    assert primeira["proximo_cursor"] is not None
    todas = m.todas_as_paginas("/v1/log", limite=3)
    assert [i["correlacao"] for i in todas] == [f"c-{n}" for n in reversed(range(7))]


def test_ultima_pagina_tem_cursor_nulo_e_limite_padrao_e_20() -> None:
    m = MontagemLog()
    for n in range(21):
        m.registrar_como(DO_S1, correlacao=f"c-{n}")
    primeira = m.get("/v1/log").json()
    assert len(primeira["itens"]) == 20
    segunda = m.get("/v1/log?cursor=" + primeira["proximo_cursor"]).json()
    assert len(segunda["itens"]) == 1 and segunda["proximo_cursor"] is None


def test_pagina_que_fecha_o_total_exato_tem_cursor_nulo() -> None:
    m = MontagemLog()
    for n in range(4):
        m.registrar_como(DO_S1, correlacao=f"c-{n}")
    primeira = m.get("/v1/log?limite=2").json()
    segunda = m.get("/v1/log?limite=2&cursor=" + primeira["proximo_cursor"]).json()
    assert len(segunda["itens"]) == 2 and segunda["proximo_cursor"] is None
    assert m.get("/v1/log?limite=4").json()["proximo_cursor"] is None


def test_entrada_nova_nao_muda_a_pagina_seguinte() -> None:
    m = MontagemLog()
    for n in range(4):
        m.registrar_como(DO_S1, correlacao=f"c-{n}")
    primeira = m.get("/v1/log?limite=2").json()
    m.registrar_como(DO_S1, correlacao="c-nova")
    segunda = m.get("/v1/log?limite=2&cursor=" + primeira["proximo_cursor"]).json()
    assert [i["correlacao"] for i in segunda["itens"]] == ["c-1", "c-0"]
    assert segunda["total"] == 5


@pytest.mark.parametrize(
    "cursor",
    [
        "lixo",
        "eyJ0cyI6IjIwMTgtMDgtMjBUMTI6MDA6MDAiLCJpZCI6MX0",  # ts sem fuso
        "eyJ0cyI6IjIwMTgtMDgtMjBUMTI6MDA6MDArMDA6MDAiLCJpZCI6IjEifQ",  # id em texto
        "eyJ0cyI6IjIwMTgtMDgtMjBUMTI6MDA6MDArMDA6MDAiLCJpZCI6MH0",  # id zero
        "eyJpZCI6MX0",  # sem ts
        codificar_cursor((datetime(2018, 8, 20, 12, tzinfo=UTC), 1)) + "==",  # fora do canônico
        "W10",  # lista vazia
    ],
)
def test_cursor_que_a_rota_nao_emitiu_da_400(cursor: str) -> None:
    resposta = MontagemLog().get("/v1/log?cursor=" + cursor)
    assert resposta.status == 400
    corpo = resposta.json()
    assert corpo["codigo"] == "REQUISICAO_INVALIDA"
    assert corpo["detalhes"] == [{"campo": "cursor", "motivo": "nao_reconhecido"}]


def test_falha_do_repositorio_vira_500_sem_pilha() -> None:
    m = MontagemLog()

    def falhar(_filtro: object = None) -> list[EntradaLog]:
        raise RuntimeError("banco caiu com token " + SEGREDO)

    m.repo.consultar = falhar  # type: ignore[method-assign,assignment]
    resposta = m.get("/v1/log", CAB_ADMIN)
    assert resposta.status == 500
    assert resposta.json()["codigo"] == "ERRO_INTERNO"
    assert SEGREDO not in resposta.corpo.decode() and "Traceback" not in resposta.corpo.decode()
