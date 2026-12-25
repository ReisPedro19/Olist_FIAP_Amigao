"""Montador de Card (tarefa 10.2; Req 46.4 a 46.6, 46.13, 1.8, 26.7, 26.10, 33.10, 36.7, 48.3).

Parte dos sete Cards de exemplo de ``contratos/esquema_card/card.json``: o Montador, alimentado
com os mesmos resultados, tem de reproduzi-los. Sem rede, sem credenciais e sem relógio.
As Properties 45, 66 e F1 a F8 são do qa-testes (tarefas 10.7 e 10.8).
"""

from __future__ import annotations

import copy
import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from olist.api.erros import CodigoErro, ErroApi
from olist.api.montador_card import (
    REGRAS_AMIGAO,
    EntradaCard,
    MontadorCard,
    RegraDecisao,
    acoes_permitidas,
    violacoes_do_card,
)
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria

RAIZ = Path(__file__).resolve().parents[2]
EXEMPLOS: list[dict[str, Any]] = json.loads(
    (RAIZ / "contratos" / "esquema_card" / "card.json").read_text(encoding="utf-8")
)["examples"]
PARAMETROS_AMIGAO = {
    "risco": {"prob_atraso_media": 0.05, "prob_atraso_alta": 0.15},
    "frete": {"sinal_pesa_pct": 20},
}
SAIDAS_AMIGAO = {
    "risco_logistico": {"agregado": {"prob_atraso_ponderada": 0.16}},
    "estimador_frete": {"frete_sobre_preco_pct": 19.4},
}
EMAIL = "fulano@exemplo.com"


@pytest.fixture
def repo() -> RepositorioLogEmMemoria:
    return RepositorioLogEmMemoria()


@pytest.fixture
def montador(repo: RepositorioLogEmMemoria) -> MontadorCard:
    log = LogEstruturado(repo, relogio=lambda: datetime(2018, 8, 20, 12, 0, tzinfo=UTC))
    return MontadorCard(log)


def entrada_do_exemplo(exemplo: dict[str, Any], **troca: Any) -> EntradaCard:
    """``EntradaCard`` que deve reproduzir o exemplo (``saida`` das etapas vem de SAIDAS_AMIGAO)."""
    etapas = [{**e, "saida": SAIDAS_AMIGAO.get(e["subagente"], {})} for e in exemplo["trilha"]]
    campos: dict[str, Any] = {
        "tipo": exemplo["tipo"],
        "card_id": exemplo["card_id"],
        "versao_card": exemplo["versao_card"],
        "seller_id": exemplo["seller_id"],
        "correlacao": exemplo["correlacao"],
        "versao_config": exemplo["versao_config"],
        "data_referencia": date.fromisoformat(exemplo["data_referencia"]),
        "confianca": exemplo["confianca"],
        "n": exemplo["n"],
        "dados_insuficientes": exemplo["dados_insuficientes"],
        "usa_llm": exemplo["usa_llm"],
        "perfil_usado": exemplo["perfil_usado"],
        "fallback": exemplo["fallback"],
        "texto_padrao": exemplo["texto_padrao"],
        "modo_simulado": exemplo["modo_simulado"],
        "corpo": copy.deepcopy(exemplo["corpo"]),
        "etapas": etapas,
        "parametros": PARAMETROS_AMIGAO,
        "sinais_contexto": exemplo["sinais_contexto"],
        "dado_sensivel": exemplo.get("dado_sensivel", False),
    }
    campos.update(troca)
    return EntradaCard(**campos)


DECISOES_AMIGAO = [
    {"regra": "risco_rota", "valor": 0.16, "limiar": 0.15, "resultado": "alta"},
    {"regra": "sinal_pesa", "valor": 19.4, "limiar": 20, "resultado": "nao_pesa"},
]


def esperado(exemplo: dict[str, Any]) -> dict[str, Any]:
    """O exemplo mais os campos aditivos. As decisões do Amigão saem de SAIDAS_AMIGAO.

    Os outros agentes ainda não têm regras no Montador (entram com os pipelines), então os
    Cards deles saem com ``decisoes`` vazia.
    """
    roda_s3_s4 = {e["subagente"] for e in exemplo["trilha"]} >= {
        "risco_logistico",
        "estimador_frete",
    }
    decisoes = DECISOES_AMIGAO if roda_s3_s4 else []
    return {"dado_sensivel": False, **exemplo, "decisoes": decisoes}


def amigao_analisado() -> dict[str, Any]:
    return EXEMPLOS[0]


def levanta_card_invalido(montador: MontadorCard, entrada: EntradaCard) -> ErroApi:
    with pytest.raises(ErroApi) as info:
        montador.montar(entrada)
    assert info.value.codigo is CodigoErro.CARD_INVALIDO
    return info.value


# ------------------------------------------------------------------- Cards válidos


@pytest.mark.parametrize("exemplo", EXEMPLOS, ids=lambda e: f"{e['tipo']}-{e['estado']}")
def test_reproduz_os_cards_de_exemplo_do_esquema(
    montador: MontadorCard, exemplo: dict[str, Any]
) -> None:
    assert montador.montar(entrada_do_exemplo(exemplo)) == esperado(exemplo)


def test_card_carrega_os_campos_comuns_do_esquema_1_1(montador: MontadorCard) -> None:
    card = montador.montar(entrada_do_exemplo(amigao_analisado()))
    for campo in (
        "tipo",
        "versao_esquema",
        "agente",
        "data_referencia",
        "confianca",
        "n",
        "dados_insuficientes",
        "usa_llm",
        "perfil_usado",
        "fallback",
        "texto_padrao",
        "modo_simulado",
    ):
        assert campo in card
    assert card["versao_esquema"] == "1.1"
    assert card["data_referencia"] == "2018-08-20"


def test_card_nao_compartilha_estado_com_a_entrada(montador: MontadorCard) -> None:
    entrada = entrada_do_exemplo(amigao_analisado())
    card = montador.montar(entrada)
    card["corpo"]["preco_alvo"] = "1.00"
    assert entrada.corpo["preco_alvo"] == "89.90"


# ------------------------------------------------------------------- acoes_permitidas


def _com_status(exemplo: dict[str, Any], status: str) -> dict[str, Any]:
    corpo = {**exemplo["corpo"], "status": status}
    return entrada_do_exemplo(exemplo, corpo=corpo)


@pytest.mark.parametrize("status", ["nova", "interesse", "seguida", "ignorada"])
def test_acoes_do_mercado_seguem_o_estado(montador: MontadorCard, status: str) -> None:
    card = montador.montar(_com_status(EXEMPLOS[5], status))
    assert card["estado"] == status
    assert ("registrar_interesse" in card["acoes_permitidas"]) is (status == "nova")
    assert ("seguir" in card["acoes_permitidas"]) is (status in {"nova", "interesse"})


@pytest.mark.parametrize("status", ["sugerida", "aprovada", "rejeitada", "contato_confirmado"])
def test_acoes_da_reativacao_seguem_o_estado(montador: MontadorCard, status: str) -> None:
    card = montador.montar(_com_status(EXEMPLOS[6], status))
    assert card["estado"] == status
    assert ("confirmar_reativacao" in card["acoes_permitidas"]) is (status == "aprovada")
    assert ("aprovar" in card["acoes_permitidas"]) is (status == "sugerida")


def test_reativacao_indisponivel_so_tem_feedback(montador: MontadorCard) -> None:
    corpo = {k: v for k, v in EXEMPLOS[6]["corpo"].items() if k not in {"mensagem", "validacao"}}
    corpo["status"] = "indisponivel"
    corpo["oferta"] = {
        "tipo": "indisponivel",
        "categoria_sugerida": None,
        "coocorrencia_n": 0,
        "cupom": None,
        "motivo": "cupom_zerado",
    }
    card = montador.montar(entrada_do_exemplo(EXEMPLOS[6], corpo=corpo))
    assert card["acoes_permitidas"] == ["feedback_util", "feedback_nao_util"]


@pytest.mark.parametrize("bloqueio", [None, "sem_opt_in", "opt_out"])
@pytest.mark.parametrize("com_rascunho", [True, False])
def test_acoes_do_review_aberto_seguem_rascunho_e_bloqueio(
    montador: MontadorCard, com_rascunho: bool, bloqueio: str | None
) -> None:
    corpo = copy.deepcopy(EXEMPLOS[3]["corpo"])
    corpo["contato"] = {"opt_in": bloqueio is None, "bloqueio": bloqueio}
    if not com_rascunho:
        del corpo["rascunho"]
    acoes = montador.montar(entrada_do_exemplo(EXEMPLOS[3], corpo=corpo))["acoes_permitidas"]
    assert ("aprovar" in acoes) is (com_rascunho and bloqueio is None)
    assert ("gerar_rascunho" in acoes) is (not com_rascunho and bloqueio is None)
    assert ("registrar_pedido_opt_out" in acoes) is (bloqueio != "opt_out")  # #331
    assert "escalar" in acoes


def test_amigao_sem_preco_alvo_nao_oferece_aplicar_preco() -> None:
    corpo = {**amigao_analisado()["corpo"], "preco_alvo": None}
    assert "aplicar_preco_sugerido" not in acoes_permitidas(
        "amigao", "analisado", corpo, dados_insuficientes=False
    )
    com_preco = amigao_analisado()["corpo"]
    assert "aplicar_preco_sugerido" not in acoes_permitidas(
        "amigao", "analisado", com_preco, dados_insuficientes=True
    )


def test_estado_desconhecido_so_traz_feedback_e_o_esquema_reprova(montador: MontadorCard) -> None:
    corpo = {**EXEMPLOS[5]["corpo"], "status": "inventado"}
    assert acoes_permitidas(
        "mercado_oportunidade", "inventado", corpo, dados_insuficientes=False
    ) == [
        "feedback_util",
        "feedback_nao_util",
    ]
    erro = levanta_card_invalido(montador, entrada_do_exemplo(EXEMPLOS[5], corpo=corpo))
    assert {"campo": "estado", "motivo": "valor_invalido"} in erro.detalhes


# ------------------------------------------------------------------- trilha


def test_trilha_nao_leva_saida_nem_campo_extra(montador: MontadorCard) -> None:
    exemplo = amigao_analisado()
    etapas = [
        {**e, "saida": {"segredo": "x"}, "prompt": "texto do cliente"}
        if e["tipo"] == "ia"
        else {**e, "saida": SAIDAS_AMIGAO.get(e["subagente"], {})}
        for e in exemplo["trilha"]
    ]
    card = montador.montar(entrada_do_exemplo(exemplo, etapas=etapas))
    assert card["trilha"] == exemplo["trilha"]
    assert "saida" not in json.dumps(card["trilha"])


@pytest.mark.parametrize("tipo", ["sql", "regra"])
def test_etapa_que_falhou_nao_emite_card_e_vira_erro_interno(
    montador: MontadorCard, repo: RepositorioLogEmMemoria, tipo: str
) -> None:
    exemplo = amigao_analisado()
    etapas = [dict(e, saida={}) for e in exemplo["trilha"]]
    etapas[2] = {**etapas[2], "tipo": tipo, "status": "falhou", "motivo": "falha_na_etapa"}
    with pytest.raises(ErroApi) as info:
        montador.montar(entrada_do_exemplo(exemplo, etapas=etapas))
    assert info.value.codigo is CodigoErro.ERRO_INTERNO
    assert info.value.status == 500
    assert info.value.detalhes == ()
    entrada = repo.consultar()[-1]
    assert (entrada.evento, entrada.correlacao) == ("card_nao_emitido", exemplo["correlacao"])
    assert entrada.detalhes["motivo"] == "etapa_falhou"
    assert entrada.detalhes["subagente"] == "estimador_frete"


def test_trilha_fora_de_ordem_ou_repetida_e_descartada(montador: MontadorCard) -> None:
    exemplo = amigao_analisado()
    etapas = list(entrada_do_exemplo(exemplo).etapas)
    for embaralhada in (list(reversed(etapas)), [*etapas, etapas[0]]):
        erro = levanta_card_invalido(montador, entrada_do_exemplo(exemplo, etapas=embaralhada))
        assert {"campo": "trilha", "motivo": "ordem_invalida"} in erro.detalhes


def test_trilha_vazia_e_descartada(montador: MontadorCard) -> None:
    erro = levanta_card_invalido(montador, entrada_do_exemplo(amigao_analisado(), etapas=[]))
    assert {"campo": "trilha", "motivo": "tamanho_invalido"} in erro.detalhes


# ------------------------------------------------------------------- decisoes


def test_decisoes_saem_dos_valores_calculados_e_da_configuracao(montador: MontadorCard) -> None:
    card = montador.montar(entrada_do_exemplo(amigao_analisado()))
    assert card["decisoes"] == DECISOES_AMIGAO


@pytest.mark.parametrize(
    ("prob", "classe"), [(0.05, "baixa"), (0.0501, "media"), (0.15, "media"), (0.1501, "alta")]
)
def test_risco_rota_usa_os_limiares_da_configuracao(
    montador: MontadorCard, prob: float, classe: str
) -> None:
    exemplo = amigao_analisado()
    etapas = [
        {**e, "saida": {"agregado": {"prob_atraso_ponderada": prob}}}
        if e["subagente"] == "risco_logistico"
        else {**e, "saida": SAIDAS_AMIGAO.get(e["subagente"], {})}
        for e in exemplo["trilha"]
    ]
    card = montador.montar(entrada_do_exemplo(exemplo, etapas=etapas))
    assert card["decisoes"][0] == {
        "regra": "risco_rota",
        "valor": prob,
        "limiar": 0.15,
        "resultado": classe,
    }


def test_limiar_acompanha_a_configuracao_da_versao(montador: MontadorCard) -> None:
    parametros = {**PARAMETROS_AMIGAO, "frete": {"sinal_pesa_pct": 15}}
    card = montador.montar(entrada_do_exemplo(amigao_analisado(), parametros=parametros))
    assert card["decisoes"][1] == {
        "regra": "sinal_pesa",
        "valor": 19.4,
        "limiar": 15,
        "resultado": "pesa",
    }


def test_decisoes_nao_mudam_com_a_saida_da_etapa_ia(montador: MontadorCard) -> None:
    exemplo = amigao_analisado()
    base = montador.montar(entrada_do_exemplo(exemplo))["decisoes"]
    adversarial = [
        {**e, "saida": {"agregado": {"prob_atraso_ponderada": 0.0}, "frete_sobre_preco_pct": 99}}
        if e["tipo"] == "ia"
        else {**e, "saida": SAIDAS_AMIGAO.get(e["subagente"], {})}
        for e in exemplo["trilha"]
    ]
    assert montador.montar(entrada_do_exemplo(exemplo, etapas=adversarial))["decisoes"] == base


def test_regra_lida_de_etapa_ia_nao_gera_card(
    montador: MontadorCard, repo: RepositorioLogEmMemoria
) -> None:
    exemplo = amigao_analisado()
    etapas = [
        {**e, "tipo": "ia"} if e["subagente"] == "risco_logistico" else e
        for e in entrada_do_exemplo(exemplo).etapas
    ]
    with pytest.raises(ErroApi) as info:
        montador.montar(entrada_do_exemplo(exemplo, etapas=etapas))
    assert info.value.codigo is CodigoErro.ERRO_INTERNO
    assert repo.consultar()[-1].detalhes["motivo"] == "decisao_de_etapa_ia"


@pytest.mark.parametrize("quebra", ["valor", "limiar"])
def test_valor_ou_limiar_ausente_nao_vira_estimativa(montador: MontadorCard, quebra: str) -> None:
    exemplo = amigao_analisado()
    entrada = entrada_do_exemplo(exemplo)
    if quebra == "valor":
        etapas = [
            {**e, "saida": {}} if e["subagente"] == "estimador_frete" else e for e in entrada.etapas
        ]
        entrada = entrada_do_exemplo(exemplo, etapas=etapas)
    else:
        entrada = entrada_do_exemplo(exemplo, parametros={})
    with pytest.raises(ErroApi) as info:
        montador.montar(entrada)
    assert info.value.codigo is CodigoErro.ERRO_INTERNO


def test_etapa_pulada_ou_ausente_nao_gera_item(montador: MontadorCard) -> None:
    exemplo = amigao_analisado()
    etapas = [
        {**e, "status": "pulado", "motivo": "dados_insuficientes", "saida": {}}
        if e["subagente"] == "risco_logistico"
        else {**e, "saida": SAIDAS_AMIGAO.get(e["subagente"], {})}
        for e in exemplo["trilha"]
        if e["subagente"] != "estimador_frete"
    ]
    card = montador.montar(entrada_do_exemplo(exemplo, etapas=etapas))
    assert card["decisoes"] == []


def test_regras_de_outros_agentes_entram_pelo_construtor(repo: RepositorioLogEmMemoria) -> None:
    regra = RegraDecisao(
        regra="score_comb",
        subagente="regras_confianca",
        caminho_valor="n_min",
        caminho_limiar="limites.amostra_minima",
        avaliar=lambda valor, _p: "elegivel" if valor >= 30 else "descartado",
    )
    montador = MontadorCard(LogEstruturado(repo), {"amigao": (*REGRAS_AMIGAO, regra)})
    exemplo = amigao_analisado()
    etapas = [
        {**e, "saida": {**SAIDAS_AMIGAO.get(e["subagente"], {}), "n_min": 340}}
        for e in exemplo["trilha"]
    ]
    parametros = {**PARAMETROS_AMIGAO, "limites": {"amostra_minima": 30}}
    card = montador.montar(entrada_do_exemplo(exemplo, etapas=etapas, parametros=parametros))
    assert card["decisoes"][-1] == {
        "regra": "score_comb",
        "valor": 340,
        "limiar": 30,
        "resultado": "elegivel",
    }


def test_nome_de_regra_invalido_e_recusado() -> None:
    with pytest.raises(ValueError, match="nome de regra"):
        RegraDecisao("Risco Rota", "x", "a", "b", lambda _v, _p: "x")


# ------------------------------------------------------------------- CARD_INVALIDO


def test_card_invalido_vira_erro_padronizado_sem_expor_o_conteudo(
    montador: MontadorCard, repo: RepositorioLogEmMemoria
) -> None:
    corpo = {**amigao_analisado()["corpo"], "contato": EMAIL}
    erro = levanta_card_invalido(montador, entrada_do_exemplo(amigao_analisado(), corpo=corpo))
    assert erro.status == 500
    assert {"campo": "corpo.contato", "motivo": "campo_nao_permitido"} in erro.detalhes
    assert {"campo": "corpo.contato", "motivo": "pii_evidente"} in erro.detalhes
    assert "Esquema_Card" in erro.mensagem
    registro = repo.consultar()[-1]
    assert registro.evento == "card_descartado"
    assert registro.correlacao == "c-7f3a"
    assert registro.resultado == {"codigo": "CARD_INVALIDO"}
    for saida in (str(erro.detalhes), erro.mensagem, repr(registro)):
        assert EMAIL not in saida


def test_cliente_pseudo_fora_do_padrao_so_aparece_pelo_caminho(
    montador: MontadorCard, repo: RepositorioLogEmMemoria
) -> None:
    ruim = "cliente-" + "9f2c4b7a1d3e5f60a8b9c0d1e2f30415"
    corpo = {**EXEMPLOS[3]["corpo"], "cliente_pseudo": ruim}
    erro = levanta_card_invalido(montador, entrada_do_exemplo(EXEMPLOS[3], corpo=corpo))
    assert erro.detalhes == ({"campo": "corpo.cliente_pseudo", "motivo": "formato_invalido"},)
    assert ruim not in repr(repo.consultar()[-1]) + str(erro.detalhes)


def test_campo_obrigatorio_ausente_e_nomeado_pelo_caminho(montador: MontadorCard) -> None:
    corpo = {k: v for k, v in amigao_analisado()["corpo"].items() if k != "frete"}
    erro = levanta_card_invalido(montador, entrada_do_exemplo(amigao_analisado(), corpo=corpo))
    assert {"campo": "corpo.frete", "motivo": "obrigatorio"} in erro.detalhes


def test_texto_do_cliente_com_pii_e_descartado(montador: MontadorCard) -> None:
    corpo = {**EXEMPLOS[3]["corpo"], "mensagem_cliente": f"Escrevam para {EMAIL}"}
    erro = levanta_card_invalido(montador, entrada_do_exemplo(EXEMPLOS[3], corpo=corpo))
    assert {"campo": "corpo.mensagem_cliente", "motivo": "valor_nao_permitido"} in erro.detalhes


def test_pii_em_campo_sem_regra_propria_tambem_e_descartada(montador: MontadorCard) -> None:
    corpo = {**EXEMPLOS[3]["corpo"], "caso_id": "caso-123.456.789-09"}
    erro = levanta_card_invalido(montador, entrada_do_exemplo(EXEMPLOS[3], corpo=corpo))
    assert {"campo": "corpo.caso_id", "motivo": "pii_evidente"} in erro.detalhes


def test_dado_sensivel_so_vale_no_reviews(montador: MontadorCard) -> None:
    erro = levanta_card_invalido(
        montador, entrada_do_exemplo(amigao_analisado(), dado_sensivel=True)
    )
    assert any(d["campo"] == "tipo" for d in erro.detalhes)


def test_tipo_desconhecido_e_descartado_sem_agente(
    montador: MontadorCard, repo: RepositorioLogEmMemoria
) -> None:
    erro = levanta_card_invalido(montador, entrada_do_exemplo(amigao_analisado(), tipo="outro"))
    assert {"campo": "agente", "motivo": "obrigatorio"} in erro.detalhes
    assert {"campo": "tipo", "motivo": "valor_invalido"} in erro.detalhes
    registro = repo.consultar()[-1]
    assert registro.detalhes["tipo"] is None
    assert registro.agente is None


def test_valor_que_nao_e_json_e_descartado(montador: MontadorCard) -> None:
    corpo = {**amigao_analisado()["corpo"], "preco_alvo": float("nan")}
    erro = levanta_card_invalido(montador, entrada_do_exemplo(amigao_analisado(), corpo=corpo))
    assert erro.detalhes == ({"campo": "(card)", "motivo": "nao_serializavel"},)


def test_confianca_e_n_do_card_sao_validados(montador: MontadorCard) -> None:
    erro = levanta_card_invalido(
        montador, entrada_do_exemplo(amigao_analisado(), confianca="altissima", n=-1)
    )
    assert {"campo": "confianca", "motivo": "valor_invalido"} in erro.detalhes
    assert {"campo": "n", "motivo": "fora_do_intervalo"} in erro.detalhes


def test_violacoes_do_card_valido_e_vazia() -> None:
    assert violacoes_do_card(esperado(amigao_analisado())) == []


# ------------------------------------------------------------------- decisoes prontas


def _exemplo_do_tipo(tipo: str) -> dict[str, Any]:
    return next(e for e in EXEMPLOS if e["tipo"] == tipo)


DECISAO_PRONTA = {"regra": "score_demanda", "valor": 0.5, "limiar": 0.4, "resultado": "0.2"}


@pytest.mark.parametrize("tipo", ["amigao", "review_caso"])
def test_decisoes_prontas_so_valem_para_o_mercado(
    montador: MontadorCard, repo: RepositorioLogEmMemoria, tipo: str
) -> None:
    """O Amigão tem ``regras_por_tipo`` e o Reviews não entrega decisões prontas: os dois
    recusam ``EntradaCard.decisoes`` com ``CARD_INVALIDO``."""
    entrada = entrada_do_exemplo(_exemplo_do_tipo(tipo), decisoes=[DECISAO_PRONTA])
    erro = levanta_card_invalido(montador, entrada)
    assert list(erro.detalhes) == [{"campo": "decisoes", "motivo": "decisoes_nao_permitidas"}]
    assert [e.evento for e in repo.consultar()] == ["card_descartado"]


def test_decisoes_prontas_recusadas_se_o_tipo_ganhar_regra(repo: RepositorioLogEmMemoria) -> None:
    """Tipo com regra registrada calcula as próprias decisões, mesmo o do Mercado."""
    montador = MontadorCard(
        LogEstruturado(repo, relogio=lambda: datetime(2018, 8, 20, tzinfo=UTC)),
        regras_por_tipo={"mercado_oportunidade": REGRAS_AMIGAO},
    )
    entrada = entrada_do_exemplo(_exemplo_do_tipo("mercado_oportunidade"), decisoes=[])
    levanta_card_invalido(montador, entrada)


def test_item_de_decisao_que_nao_e_objeto_e_card_invalido(montador: MontadorCard) -> None:
    entrada = entrada_do_exemplo(
        _exemplo_do_tipo("mercado_oportunidade"), decisoes=[DECISAO_PRONTA, "score_espaco"]
    )
    erro = levanta_card_invalido(montador, entrada)
    assert list(erro.detalhes) == [{"campo": "decisoes", "motivo": "item_nao_e_objeto"}]


def test_decisoes_prontas_do_mercado_entram_no_card(montador: MontadorCard) -> None:
    entrada = entrada_do_exemplo(
        _exemplo_do_tipo("mercado_oportunidade"), decisoes=[DECISAO_PRONTA]
    )
    assert montador.montar(entrada)["decisoes"] == [DECISAO_PRONTA]
