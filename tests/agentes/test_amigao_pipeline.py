"""Pipeline do Amigão ponta a ponta (tarefa 13.3; Req 9.1, 9.3, 9.5, 26.1, 2.8, 1.11, 40.11, 40.12).

Testes de exemplo, em Modo_Simulado, com fonte de dados falsa e relógios injetados, sem rede e sem
credenciais. O serviço da rota (``ServicoAmigao``) fecha o caminho até o Card, então cada teste
confere o Card que o Painel receberia. As Properties 14, 15, 40 e 60 a 62 são da tarefa 13.5, e o
teste de integração sobre o dataset real é da 13.6.
"""

from __future__ import annotations

import threading
from decimal import Decimal
from typing import Any

import pytest

from olist.agentes.amigao import pipeline as pipe
from olist.agentes.amigao import s3_estimador_frete as s3
from olist.agentes.amigao import s4_risco_logistico as s4
from olist.agentes.amigao import s5_regras_confianca as s5
from olist.api.erros import CodigoErro, ErroApi
from olist.api.montador_card import violacoes_do_card
from olist.api.rotas import amigao as rota
from olist.llm import fallback
from olist.llm.adaptadores.simulado import AdaptadorSimulado
from olist.llm.gateway import GatewayLLM
from olist.nucleo.orquestrador import Evento
from tests.api.apoio_amigao import (
    CATEGORIA,
    DATA_REFERENCIA,
    SELLER,
    FonteFalsa,
    Montagem,
    configuracao_amigao,
    formulario,
    linha_benchmark,
    linha_frete,
    linhas_risco,
    montar_amigao,
)
from tests.api.contratos import erros_de_esquema


def analisar(m: Montagem, **campos: Any) -> dict[str, Any]:
    return m.servico.analisar(formulario(**campos), correlacao="c-0001")


def erro_ao_analisar(m: Montagem, **campos: Any) -> ErroApi:
    with pytest.raises(ErroApi) as info:
        analisar(m, **campos)
    return info.value


def eventos(m: Montagem, nome: str) -> list[Any]:
    return [e for e in m.repo_log.consultar() if e.evento == nome]


def trilha(card: dict[str, Any]) -> list[tuple[str, str, str, str, str | None]]:
    return [
        (e["etapa"], e["subagente"], e["tipo"], e["status"], e["motivo"]) for e in card["trilha"]
    ]


TRILHA_COMPLETA = [
    ("S1", "normalizador", "regra", "ok", None),
    ("S2", "benchmark_preco", "sql", "ok", None),
    ("S3", "estimador_frete", "sql", "ok", None),
    ("S4", "risco_logistico", "sql", "ok", None),
    ("S5", "regras_confianca", "regra", "ok", None),
    ("S6", "explicador_amigao", "ia", "ok", None),
]


# ---------------------------------------------------------------------------- Card válido
def test_formulario_valido_devolve_card_no_esquema_card_com_trilha_de_s1_a_s6() -> None:
    m = montar_amigao()
    card = analisar(m)
    assert violacoes_do_card(card) == []
    assert erros_de_esquema("esquema_card/card.json", card) == []
    assert (card["tipo"], card["agente"], card["estado"], card["versao_esquema"]) == (
        "amigao",
        "amigao",
        "analisado",
        "1.1",
    )
    assert trilha(card) == TRILHA_COMPLETA
    assert all(isinstance(e["duracao_ms"], int) for e in card["trilha"])
    assert (card["modo_simulado"], card["usa_llm"], card["texto_padrao"]) == (True, True, False)
    assert card["perfil_usado"] == "simulado-padrao" and card["fallback"] is False
    assert card["acoes_permitidas"][:3] == [
        "aplicar_preco_sugerido",
        "ajustar_preco",
        "ignorar_recomendacao",
    ]


def test_os_numeros_do_card_vem_do_sql_e_da_regra_e_nao_do_texto() -> None:
    card = analisar(montar_amigao())
    corpo = card["corpo"]
    assert corpo["preco_alvo"] == "89.90" and corpo["motivo_preco_alvo"] is None
    assert corpo["base_preco_alvo"] == {"n": 45, "data_referencia": "2018-08-20"}
    assert corpo["faixa"] == {
        "p25": 70.0,
        "p50": 89.9,
        "p75": 120.0,
        "posicao": "dentro_da_faixa",
        "percentil_preco": 55.56,
    }
    assert corpo["frete"] == {
        "frete_medio": 18.4,
        "frete_sobre_preco_pct": 19.37,
        "sinal_pesa": False,
    }
    assert corpo["risco"] == {
        "classe": "baixa",
        "confianca_rota": "alta",
        "destinos_alto_risco": [],
    }
    assert corpo["confianca"] == {"confianca_agente": "alta", "motivos": []}
    assert corpo["cadastro"] == {
        "categoria_canonica": CATEGORIA,
        "preco_brl": "95.00",
        "uf_vendedor": "SP",
        "nome_exibicao": "Cama, mesa e banho",
    }
    assert (card["confianca"], card["n"], card["dados_insuficientes"]) == ("alta", 40, False)
    assert card["data_referencia"] == DATA_REFERENCIA.isoformat()
    assert corpo["decisao"] == {"acao": None, "preco_final": None}


def test_decisoes_vem_so_de_sql_e_regra_com_o_limiar_da_versao_da_configuracao() -> None:
    m = montar_amigao()
    card = analisar(m)
    assert card["decisoes"] == [
        {"regra": "risco_rota", "valor": 0.05, "limiar": 0.15, "resultado": "baixa"},
        {"regra": "sinal_pesa", "valor": 19.37, "limiar": 20, "resultado": "nao_pesa"},
    ]
    assert card["versao_config"] == m.viva.vigente().versao


def test_card_e_guardado_no_repositorio_para_o_servico_de_acoes() -> None:
    m = montar_amigao()
    card = analisar(m)
    guardado = m.cards.obter(card["card_id"])
    assert guardado is not None and guardado["versao_card"] == 1


def test_sem_nome_de_exibicao_na_visao_o_campo_e_omitido() -> None:
    card = analisar(montar_amigao(fonte=FonteFalsa(nome_exibicao=None)))
    assert "nome_exibicao" not in card["corpo"]["cadastro"]
    assert violacoes_do_card(card) == []


def test_falha_ao_ler_o_nome_de_exibicao_nao_derruba_o_card() -> None:
    fonte = FonteFalsa()

    def quebrar(*_: Any, **__: Any) -> Any:
        raise RuntimeError("visão indisponível")

    fonte.ler = quebrar  # type: ignore[method-assign]
    card = analisar(montar_amigao(fonte=fonte))
    assert card["estado"] == "analisado" and "nome_exibicao" not in card["corpo"]["cadastro"]


def test_dados_insuficientes_nao_estimam_e_dizem_o_motivo() -> None:
    fonte = FonteFalsa(
        benchmark=linha_benchmark(n=6),
        frete=linha_frete(n=4, soma_frete=Decimal("70.00"), frete_p75=Decimal("20.00")),
    )
    card = analisar(montar_amigao(fonte=fonte))
    corpo = card["corpo"]
    assert corpo["preco_alvo"] is None and corpo["motivo_preco_alvo"] == "dados_insuficientes"
    assert corpo["faixa"]["posicao"] is None and corpo["faixa"]["p50"] == 0
    assert corpo["frete"] == {"frete_medio": 0, "frete_sobre_preco_pct": 0, "sinal_pesa": False}
    assert card["dados_insuficientes"] is True and card["n"] == 4
    assert card["confianca"] == "baixa" and "aplicar_preco_sugerido" not in card["acoes_permitidas"]
    assert "Dados insuficientes para a faixa de preço." in corpo["confianca"]["motivos"]
    assert violacoes_do_card(card) == []


def test_preco_alvo_nulo_nao_oferece_aplicar_preco_com_dados_insuficientes() -> None:
    fonte = FonteFalsa(benchmark=linha_benchmark(n=0, categoria_existe=False))
    card = analisar(montar_amigao(fonte=fonte))
    assert card["corpo"]["preco_alvo"] is None
    assert card["corpo"]["motivo_preco_alvo"] == "categoria_ausente"
    assert "aplicar_preco_sugerido" not in card["acoes_permitidas"]


def test_todo_motivo_do_s5_tem_texto_em_pt_br() -> None:
    codigos = {
        s5.MOTIVO_RISCO_ALTO_CONFIANCA_BAIXA,
        s5.MOTIVO_AMOSTRA_PEQUENA,
        *s5._MOTIVO_AUSENTE.values(),
        *s5._MOTIVO_INSUFICIENTE.values(),
    }
    assert codigos == set(pipe.TEXTO_DO_MOTIVO)
    assert all(
        texto.endswith(".") and texto[0].isupper() for texto in pipe.TEXTO_DO_MOTIVO.values()
    )


# ---------------------------------------------------------------------------- S1 interrompe
def test_preco_nao_positivo_devolve_o_card_de_cadastro_invalido_sem_chamar_s2_a_s6() -> None:
    m = montar_amigao()
    card = analisar(m, preco=0)
    assert card["estado"] == "invalido" and card["corpo"] == {
        "estado": "invalido",
        "erros": [{"campo": "preco", "motivo": "preco_nao_positivo"}],
        "status": "invalido",
        "motivo_invalido": "preco_nao_positivo",
    }
    assert trilha(card) == TRILHA_COMPLETA[:1]
    assert m.fonte.chamadas == []  # nenhuma consulta: S2 a S4 não rodaram
    assert (card["confianca"], card["n"], card["dados_insuficientes"]) == ("baixa", 0, True)
    assert (card["usa_llm"], card["perfil_usado"], card["texto_padrao"]) == (False, None, False)
    assert card["decisoes"] == []
    assert card["acoes_permitidas"] == ["feedback_util", "feedback_nao_util"]
    assert violacoes_do_card(card) == []


def test_uf_invalida_devolve_o_motivo_junto_do_campo() -> None:
    card = analisar(montar_amigao(), uf_vendedor="XX")
    assert card["corpo"]["erros"] == [{"campo": "uf_vendedor", "motivo": "uf_invalida"}]
    assert (card["corpo"]["status"], card["corpo"]["motivo_invalido"]) == (
        "invalido",
        "uf_invalida",
    )


def test_categoria_nao_mapeada_tem_status_proprio_e_motivo_nulo() -> None:
    m = montar_amigao()
    card = analisar(m, categoria="categoria_que_nao_existe")
    assert card["corpo"] == {
        "estado": "invalido",
        "erros": [{"campo": "categoria", "motivo": "categoria_nao_mapeada"}],
        "status": "categoria_nao_mapeada",
        "motivo_invalido": None,
    }
    assert m.fonte.chamadas == [] and violacoes_do_card(card) == []


def test_preco_e_categoria_ruins_listam_um_erro_por_campo_e_o_preco_vence_no_status() -> None:
    card = analisar(montar_amigao(), preco=-1, categoria="categoria_que_nao_existe")
    assert card["corpo"]["status"] == "invalido"
    assert card["corpo"]["erros"] == [
        {"campo": "categoria", "motivo": "categoria_nao_mapeada"},
        {"campo": "preco", "motivo": "preco_nao_positivo"},
    ]
    assert violacoes_do_card(card) == []


def test_cadastro_invalido_nao_aciona_o_gateway_llm() -> None:
    class GatewayQueNaoPodeSerChamado:
        def completar(self, *_: Any, **__: Any) -> Any:
            raise AssertionError("o S6 não roda quando o S1 interrompe")

    m = montar_amigao(gateway=GatewayQueNaoPodeSerChamado())  # type: ignore[arg-type]
    assert analisar(m, preco=0)["estado"] == "invalido"


# ---------------------------------------------------------------------------- paralelismo
def test_s2_s3_e_s4_rodam_em_paralelo() -> None:
    """A barreira só abre quando as três consultas estão em andamento ao mesmo tempo."""
    fonte = FonteFalsa(barreira=threading.Barrier(3, timeout=5))
    m = montar_amigao(fonte=fonte)
    card = analisar(m)
    assert trilha(card) == TRILHA_COMPLETA
    assert fonte.simultaneas_max == 3
    assert {n for n, _ in fonte.chamadas} == {"amigao_benchmark", s3.CONSULTA, s4.CONSULTA}


def test_s5_e_s6_so_rodam_depois_de_s2_a_s4() -> None:
    ordem: list[str] = []
    fonte = FonteFalsa(antes_de=lambda nome: ordem.append(f"sql:{nome}"))

    class GatewayEspiao(GatewayLLM):
        def completar(self, req: Any, config: Any) -> Any:
            ordem.append("s6")
            return super().completar(req, config)

    m = montar_amigao(fonte=fonte, gateway=GatewayEspiao({"simulado": AdaptadorSimulado()}))
    analisar(m)
    assert ordem[-1] == "s6" and set(ordem[:-1]) == {
        "sql:amigao_benchmark",
        f"sql:{s3.CONSULTA}",
        f"sql:{s4.CONSULTA}",
    }


def test_s2_a_s4_usam_a_mesma_data_referencia_do_envelope() -> None:
    m = montar_amigao(fonte=FonteFalsa())
    analisar(m)
    assert {str(p["data_referencia"]) for _, p in m.fonte.chamadas} == {"2018-08-20"}


def test_caches_de_frete_e_risco_evitam_a_segunda_consulta() -> None:
    m = montar_amigao()
    analisar(m)
    analisar(m, id_formulario="7d0e0f3a-3d0b-4a8e-8d52-0a8f9d1c2b3a", preco=99)
    assert len(m.fonte.consultas(s3.CONSULTA)) == 1
    assert len(m.fonte.consultas(s4.CONSULTA)) == 1
    assert len(m.fonte.consultas("amigao_benchmark")) == 2  # o benchmark depende do preço


# ---------------------------------------------------------------------------- configuração
def test_faixas_de_cubagem_vem_da_configuracao_em_cm3_divididas_pelo_fator() -> None:
    m = montar_amigao()
    analisar(m)  # 10 x 30 x 40 cm = 12000 cm³, ou 2,0 depois do fator 6000
    parametros = m.fonte.consultas(s3.CONSULTA)[0]
    assert parametros["volume_min"] == pytest.approx(4000 / 6000)
    assert parametros["volume_max"] == pytest.approx(12837 / 6000)
    assert parametros["fator_cubagem"] == 6000


def test_trocar_as_faixas_na_configuracao_muda_a_consulta_sem_mexer_no_codigo() -> None:
    viva = configuracao_amigao()
    base = viva.vigente().efetiva("amigao").valores["parametros_amigao"]
    novo = viva.vigente().conjunto().agentes["amigao"]
    novo["parametros_amigao"] = {**base, "faixas_cubagem": [1000]}
    viva.aplicar("amigao", novo, "teste")
    m = montar_amigao(viva=viva)
    analisar(m)
    parametros = m.fonte.consultas(s3.CONSULTA)[0]
    assert (
        parametros["volume_min"] == pytest.approx(1000 / 6000) and parametros["volume_max"] is None
    )


def test_sem_faixas_na_configuracao_vale_uma_faixa_so() -> None:
    viva = configuracao_amigao()
    novo = viva.vigente().conjunto().agentes["amigao"]
    del novo["parametros_amigao"]["faixas_cubagem"]
    viva.aplicar("amigao", novo, "teste")
    m = montar_amigao(viva=viva)
    analisar(m)
    parametros = m.fonte.consultas(s3.CONSULTA)[0]
    assert (parametros["volume_min"], parametros["volume_max"]) == (None, None)


def test_limiares_de_risco_e_confianca_vem_da_configuracao() -> None:
    viva = configuracao_amigao()
    novo = viva.vigente().conjunto().agentes["amigao"]
    novo["confianca"] = {**novo["confianca"], "n_alta": 50, "n_media": 20}
    viva.aplicar("amigao", novo, "teste")
    card = analisar(montar_amigao(viva=viva))  # n_min = 40: com n_alta 50 a confiança é média
    assert card["confianca"] == "media"


def test_configuracao_incompleta_do_amigao_vira_erro_interno() -> None:
    viva = configuracao_amigao()
    novo = viva.vigente().conjunto().agentes["amigao"]
    del novo["frete"]
    viva.aplicar("amigao", novo, "teste")
    erro = erro_ao_analisar(montar_amigao(viva=viva))
    assert erro.codigo is CodigoErro.ERRO_INTERNO


def test_agente_desabilitado_nao_roda_e_responde_agente_desabilitado() -> None:
    m = montar_amigao(viva=configuracao_amigao(habilitado=False))
    erro = erro_ao_analisar(m)
    assert erro.codigo is CodigoErro.AGENTE_DESABILITADO and erro.status == 409
    assert m.fonte.chamadas == []


def test_evento_roteado_e_cadastro_editado_com_a_versao_da_configuracao() -> None:
    m = montar_amigao()
    analisar(m)
    [inicio] = eventos(m, "execucao_iniciada")
    assert inicio.detalhes["tipo_evento"] == "cadastro_editado" == rota.EVENTO_ANALISE
    assert inicio.agente == "amigao" and inicio.versao_config == m.viva.vigente().versao


# ---------------------------------------------------------------------------- falha de etapa
@pytest.mark.parametrize(
    ("consulta", "etapa"),
    [("amigao_benchmark", "S2"), (s3.CONSULTA, "S3"), (s4.CONSULTA, "S4")],
)
def test_falha_de_etapa_sql_vira_erro_interno_sem_card_e_sem_estimativa(
    consulta: str, etapa: str
) -> None:
    fonte = FonteFalsa(falhas={consulta: RuntimeError("falha com dado sensivel@exemplo.com")})
    m = montar_amigao(fonte=fonte)
    erro = erro_ao_analisar(m)
    assert erro.codigo is CodigoErro.ERRO_INTERNO and erro.status == 500
    assert "sensivel" not in erro.mensagem
    assert m.cards.obter("card-amigao-0001") is None  # nenhum Card guardado
    [falha] = eventos(m, "amigao_etapa_falhou")
    assert falha.resultado == {"etapa": etapa, "excecao": "RuntimeError"}
    assert "sensivel" not in repr(m.repo_log.consultar())  # nem a mensagem da exceção vai ao log
    [nao_emitido] = eventos(m, "card_nao_emitido")
    assert (
        nao_emitido.detalhes["motivo"] == "etapa_falhou" and nao_emitido.detalhes["etapa"] == etapa
    )


def test_falha_de_uma_etapa_sql_nao_cancela_as_irmas_e_todas_as_falhas_sao_logadas() -> None:
    fonte = FonteFalsa(
        falhas={s3.CONSULTA: ValueError("a"), s4.CONSULTA: KeyError("b")},
    )
    m = montar_amigao(fonte=fonte)
    erro_ao_analisar(m)
    assert {e.resultado["etapa"] for e in eventos(m, "amigao_etapa_falhou")} == {"S3", "S4"}
    assert len(fonte.chamadas) == 3  # as três consultas rodaram


def test_falha_do_s5_regra_vira_erro_interno(monkeypatch: pytest.MonkeyPatch) -> None:
    def quebrar(*_: Any, **__: Any) -> Any:
        raise ZeroDivisionError

    monkeypatch.setattr(pipe.s5, "executar", quebrar)
    m = montar_amigao()
    assert erro_ao_analisar(m).codigo is CodigoErro.ERRO_INTERNO
    [falha] = eventos(m, "amigao_etapa_falhou")
    assert falha.resultado["etapa"] == "S5"


def test_falha_do_s1_regra_vira_erro_interno(monkeypatch: pytest.MonkeyPatch) -> None:
    def quebrar(*_: Any, **__: Any) -> Any:
        raise ZeroDivisionError

    monkeypatch.setattr("olist.agentes.amigao.s1_normalizador.normalizar", quebrar)
    m = montar_amigao()
    assert erro_ao_analisar(m).codigo is CodigoErro.ERRO_INTERNO
    assert m.fonte.chamadas == []


# ---------------------------------------------------------------------------- S6 degradado
def test_ia_desabilitada_vira_texto_padrao_com_os_numeros_intactos() -> None:
    normal = analisar(montar_amigao())
    card = analisar(montar_amigao(viva=configuracao_amigao(ia_habilitada=False)))
    assert card["texto_padrao"] is True and card["usa_llm"] is False
    assert card["perfil_usado"] is None and card["fallback"] is False
    assert trilha(card)[-1] == (
        "S6",
        "explicador_amigao",
        "ia",
        "degradado",
        "cadeia_fallback_esgotada",
    )
    for campo in (
        "preco_alvo",
        "faixa",
        "frete",
        "risco",
        "confianca",
        "decisao",
        "base_preco_alvo",
    ):
        assert card["corpo"][campo] == normal["corpo"][campo]
    assert card["decisoes"] == normal["decisoes"]
    assert violacoes_do_card(card) == []
    assert card["corpo"]["texto"]["frases"] and card["corpo"]["texto"]["bullets"]


def test_orcamento_do_llm_esgotado_degrada_com_o_motivo_proprio() -> None:
    orcamento = {"unidade": "tokens", "limite": 1, "periodo": "mensal", "alerta_pct": 80}
    m = montar_amigao(viva=configuracao_amigao(orcamento_llm=orcamento))
    primeiro = analisar(m)  # a primeira chamada consome o orçamento
    card = analisar(m, id_formulario="7d0e0f3a-3d0b-4a8e-8d52-0a8f9d1c2b3a")
    assert primeiro["texto_padrao"] is False
    assert card["texto_padrao"] is True
    assert trilha(card)[-1][3:] == ("degradado", "orcamento_llm_esgotado")


def test_excecao_inesperada_do_gateway_vira_texto_padrao_e_nao_derruba_o_card() -> None:
    class GatewayQuebrado:
        def completar(self, *_: Any, **__: Any) -> Any:
            raise RuntimeError("adaptador quebrou")

    card = analisar(montar_amigao(gateway=GatewayQuebrado()))  # type: ignore[arg-type]
    assert card["texto_padrao"] is True and card["corpo"]["preco_alvo"] == "89.90"
    assert trilha(card)[-1][3:] == ("degradado", "cadeia_fallback_esgotada")
    assert violacoes_do_card(card) == []


def test_motivos_da_trilha_para_cada_degradacao_do_gateway() -> None:
    assert pipe.MOTIVO_TRILHA_POR_DEGRADACAO == {
        fallback.MOTIVO_ORCAMENTO: "orcamento_llm_esgotado",
        fallback.MOTIVO_TEMPO_ESGOTADO: "tempo_total_excedido",
        fallback.MOTIVO_TIMEOUT: "tempo_total_excedido",
    }


# ---------------------------------------------------------------------------- sinal e orçamento
def test_risco_alto_publica_o_sinal_pelo_emissor_do_orquestrador_uma_so_vez() -> None:
    fonte = FonteFalsa(risco=linhas_risco(atrasados_em_sp=150))  # (150 + 15 + 15) / 900 = 20%
    m = montar_amigao(fonte=fonte)
    card = analisar(m)
    assert card["corpo"]["risco"]["classe"] == "alta"
    assert [s["tipo"] for s in m.sinais.sinais] == ["risco_logistico_alto"]
    assert m.sinais.sinais[0]["payload"]["id_formulario"] == "0b6c4c3e-1d2a-4f8b-9c3d-5e6f7a8b9c0d"
    assert card["decisoes"][0]["resultado"] == "alta"


def test_sem_risco_alto_nenhum_sinal_e_publicado() -> None:
    m = montar_amigao()
    analisar(m)
    assert m.sinais.sinais == []


def test_duracao_total_e_medida_com_o_relogio_injetado_e_cabe_no_orcamento() -> None:
    m = montar_amigao()
    analisar(m)
    [log] = eventos(m, "amigao_analise")
    assert log.resultado == {"estado": "analisado", "duracao_ms": 0, "dentro_do_orcamento": True}
    assert pipe.ORCAMENTO_MS == rota.ORCAMENTO_MS == 3000


def test_orcamento_estourado_aparece_no_log_e_na_duracao_da_etapa() -> None:
    m = montar_amigao()
    m.fonte.antes_de = lambda nome: m.relogio.avancar(3.5) if nome == "amigao_benchmark" else None
    card = analisar(m)
    assert card["trilha"][1]["duracao_ms"] >= 3500
    [log] = eventos(m, "amigao_analise")
    assert log.resultado["duracao_ms"] >= 3500 and log.resultado["dentro_do_orcamento"] is False


def test_pipeline_devolve_a_duracao_total() -> None:
    m = montar_amigao()
    m.fonte.antes_de = lambda nome: m.relogio.avancar(1.0) if nome == s4.CONSULTA else None
    evento = Evento("cadastro_editado", "f", SELLER, formulario())
    analise = m.orquestrador.encaminhar(evento, DATA_REFERENCIA).saida
    assert analise.duracao_ms >= 1000 and analise.falhou is False


# ---------------------------------------------------------------------------- privacidade
def test_nada_de_cliente_ou_segredo_chega_ao_card_nem_ao_log() -> None:
    m = montar_amigao()
    card = analisar(m)
    texto = repr(card) + repr(m.repo_log.consultar())
    assert "cp1_" not in texto and "customer" not in texto.lower()
    assert "sk-" not in texto
