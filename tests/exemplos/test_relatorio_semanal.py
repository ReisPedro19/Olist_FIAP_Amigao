"""Conteúdo do relatório semanal do Mercado (tarefa 18.13; gate 6.6, A-06).

Req 17.12 (resumo da semana em até 3 frases, oportunidades com título e dado-chave, quantidade que
atingiu o piso e origem com ``data_referencia`` e ``n_amostra``), 17.2, 17.3, 17.7 e 42.8. Exemplos
do resumo por REGRA (0, 1, 3 e 5 oportunidades, perfil incompleto, lista curta, categoria sem nome
legível, nome reprovado pelos guardrails), da visão de leitura de uma linha antiga e do endpoint
``GET /v1/mercado/relatorio-semanal`` contra o OpenAPI. Modo_Simulado, sem rede, sem credenciais
e com relógio injetado (``tests/api/apoio_mercado``).
"""

from __future__ import annotations

import json
import re
from datetime import date
from typing import Any, Final

import duckdb
import pytest

from olist.agentes.mercado import relatorio_semanal as rs
from olist.agentes.mercado.s4_explicador import TEXTO_LISTA_VAZIA, categoria_legivel
from olist.api.app import CONTRATO_OPENAPI, carregar_contrato, criar_app
from olist.dados.estado import ArmazemRelatorioSemanal
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.api.apoio_mercado import (
    ASSINANTE,
    ASSINANTE_SEM_PEDIDO,
    INSTANTE,
    QUINTA,
    Montagem,
    estado_em_memoria,
    montar,
)
from tests.api.cliente_asgi import ClienteAsgi
from tests.api.contratos import erros_de_schema_openapi

CONTRATO: Final = carregar_contrato(CONTRATO_OPENAPI)
RELATORIO: Final = "/v1/mercado/relatorio-semanal"
DE: Final = {nome: {"X-Demo-Usuario": f"seller:{nome}"} for nome in ("s1", "s2", "s5")}
REF: Final = date(2018, 8, 23)
#: Jargão que o resumo nunca mostra ao seller (pedido da 18.13 e ``jargao_interno`` do S4).
JARGAO: Final = re.compile(
    r"data[\s_-]?refer|\bcards?\b|fallback|baixa_concentracao|perfil_insuficiente|\bticket",
    re.IGNORECASE,
)


def _op(i: int, *, concorrentes: int = 11, n_amostra: int = 40) -> dict[str, Any]:
    """Oportunidade no contrato do S3 (só o que o resumo e a origem leem)."""
    return {
        "oportunidade_id": f"op_{i:016x}",
        "categoria": "cama_mesa_banho",
        "uf": "RJ",
        "concorrentes": concorrentes,
        "origem": {"data_referencia": REF.isoformat(), "n_amostra": n_amostra},
    }


def _ex(i: int, titulo: str = "Cama, mesa e banho em RJ") -> dict[str, Any]:
    """Explicação do S4 (contrato ``mercado_s4_explicador_mercado.json``)."""
    return {
        "oportunidade_id": f"op_{i:016x}",
        "titulo": titulo,
        "dado_chave": "11 vendedores. Os 10% maiores vendedores ficam com 52% da receita.",
        "frases": ["Há 11 vendedores neste par de categoria e UF."],
        "bullets": ["Faixa de preço por item de R$ 50,00 a R$ 90,00."],
        "proximo_passo": "Siga a oportunidade para abrir o cadastro guiado do Amigão.",
    }


def _resumo(
    n: int,
    *,
    piso: int | None = None,
    omitidas: int = 0,
    perfil: bool = False,
    motivo: str | None = None,
    titulo: str = "Cama, mesa e banho em RJ",
) -> list[str]:
    ops = [_op(i, concorrentes=11 + i) for i in range(n)]
    exs = [_ex(i, titulo) for i in range(n)]
    return rs.frases_do_resumo(
        ops,
        exs,
        atingiram_piso=n if piso is None else piso,
        omitidas_por_corte=omitidas,
        motivo_lista_vazia=motivo,
        perfil_insuficiente=perfil,
    ).frases


def _sem_jargao(frases: list[str]) -> None:
    texto = " ".join(frases)
    assert not JARGAO.search(texto), texto
    assert "!" not in texto
    assert len(frases) <= rs.MAX_FRASES_DO_RESUMO


# ------------------------------------------------------------------------------------- resumo
@pytest.mark.parametrize(
    ("motivo", "texto"),
    [
        ("amostra_insuficiente", TEXTO_LISTA_VAZIA),
        (
            "sem_carga",
            "Os dados de vendas ainda não foram carregados, "
            "por isso não há oportunidades para sugerir.",
        ),
        (
            "sem_data_referencia",
            "A data de referência ainda não foi definida, "
            "por isso não há oportunidades para sugerir.",
        ),
        (None, TEXTO_LISTA_VAZIA),
    ],
)
def test_resumo_com_zero_oportunidades_traz_o_motivo(motivo: str | None, texto: str) -> None:
    """Req 17.12: lista vazia ainda tem resumo, com o texto do motivo do S1 ou do S3."""
    frases = _resumo(0, motivo=motivo)
    assert frases == [texto]
    _sem_jargao(frases)


def test_resumo_com_zero_oportunidades_e_perfil_incompleto() -> None:
    """Microcopy do #379: com a lista vazia, o aviso de perfil não promete oportunidades."""
    frases = _resumo(0, motivo="amostra_insuficiente", perfil=True)
    assert frases == [TEXTO_LISTA_VAZIA, "Seu histórico de vendas ainda está incompleto."]
    assert "continuam disponíveis" not in " ".join(frases)


def test_resumo_com_uma_oportunidade_usa_o_singular_e_o_aviso_de_lista_curta() -> None:
    """Uma oportunidade, nenhum outro par no piso: singular e o aviso de lista curta."""
    frases = _resumo(1)
    assert frases == [
        "Nesta semana encontramos 1 oportunidade com vendas comparáveis suficientes.",
        "A primeira da lista é Cama, mesa e banho em RJ, com 11 concorrentes.",
        "Não há outras oportunidades com vendas comparáveis suficientes, "
        "e não completamos a lista com estimativas.",
    ]
    _sem_jargao(frases)


def test_resumo_com_tres_oportunidades_e_corte_por_categoria() -> None:
    """Req 17.4: o corte por categoria do S3 omitiu oportunidades, e o resumo diz isso."""
    frases = _resumo(3, piso=7, omitidas=2)
    assert frases == [
        "Nesta semana encontramos 3 oportunidades com vendas comparáveis suficientes.",
        "A primeira da lista é Cama, mesa e banho em RJ, com 11 concorrentes.",
        "Outras oportunidades também tinham vendas comparáveis suficientes, "
        "mas ficaram de fora para variar as categorias.",
    ]


def test_resumo_com_piso_maior_sem_corte_nao_culpa_o_corte() -> None:
    """Req 17.4 (correção da 18.11): ``atingiram_piso`` conta também os pares que o seller já
    vende (D-M3, opção A). Sem omitidas pelo corte, vale o aviso sem outras oportunidades."""
    frases = _resumo(3, piso=4, omitidas=0)
    assert frases[-1] == rs.TEXTO_LISTA_CURTA_SEM_OUTROS
    assert rs.TEXTO_LISTA_CURTA_POR_CORTE not in frases


def test_resumo_com_cinco_oportunidades_nao_tem_aviso_de_lista() -> None:
    frases = _resumo(5, piso=12)
    assert frases == [
        "Nesta semana encontramos 5 oportunidades com vendas comparáveis suficientes.",
        "A primeira da lista é Cama, mesa e banho em RJ, com 11 concorrentes.",
    ]


def test_perfil_incompleto_vence_o_aviso_de_lista_curta() -> None:
    """R16: com as duas condições, o resumo mostra o perfil incompleto. O aviso da lista continua
    em ``conteudo.aviso_lista``."""
    frases = _resumo(2, perfil=True)
    assert len(frases) == 3
    assert frases[-1] == (
        "Seu histórico de vendas ainda está incompleto, mas as oportunidades continuam disponíveis."
    )
    assert rs.TEXTO_LISTA_CURTA_SEM_OUTROS not in frases


def test_categoria_sem_nome_legivel_usa_o_nome_derivado_do_s4() -> None:
    """Sem nome em ``config/categorias_nome.yaml``, o S4 deriva o nome do código (A1 do S4)."""
    titulo = f"{categoria_legivel('cama_mesa_banho', {})} em RJ"
    frases = _resumo(1, titulo=titulo)
    assert frases[1] == "A primeira da lista é Cama mesa banho em RJ, com 11 concorrentes."


@pytest.mark.parametrize(
    "titulo",
    ["Artigos de Natal em SP", "Pcs 2000 em SP", "Cards colecionáveis em SP", ""],
    ids=["data-comemorativa", "numero-fora-do-ranking", "jargao", "vazio"],
)
def test_nome_reprovado_pelos_guardrails_cai_na_frase_sem_o_nome(titulo: str) -> None:
    """Req 17.7: a frase da REGRA passa pelos guardrails do S4. Reprovada, sai sem o nome."""
    frases = _resumo(1, titulo=titulo)
    assert frases[1] == "A primeira da lista tem 11 concorrentes."
    _sem_jargao(frases)


def test_oportunidade_que_o_s4_descartou_nao_conta() -> None:
    """A26 da 18.8: só as oportunidades explicadas viram Card, e o resumo conta só elas."""
    ops = [_op(0), _op(1)]
    frases = rs.frases_do_resumo(
        ops,
        [_ex(1)],
        atingiram_piso=2,
        omitidas_por_corte=0,
        motivo_lista_vazia=None,
        perfil_insuficiente=False,
    ).frases
    assert frases[0].startswith("Nesta semana encontramos 1 oportunidade ")
    vazias = rs.frases_do_resumo(
        ops,
        [],
        atingiram_piso=2,
        omitidas_por_corte=0,
        motivo_lista_vazia=None,
        perfil_insuficiente=False,
    ).frases
    assert vazias == [
        "Nesta semana não há oportunidades para mostrar.",
        "O próximo relatório sai na quinta-feira.",
    ]
    com_perfil = rs.frases_do_resumo(
        ops,
        [],
        atingiram_piso=2,
        omitidas_por_corte=0,
        motivo_lista_vazia=None,
        perfil_insuficiente=True,
    ).frases
    assert com_perfil == [*vazias, rs.TEXTO_PERFIL_INCOMPLETO_SEM_LISTA]
    assert len(com_perfil) == rs.MAX_FRASES_DO_RESUMO


def test_frase_reprovada_sai_e_e_contada(monkeypatch: pytest.MonkeyPatch) -> None:
    """B3 do #379: a frase que os guardrails reprovam sai do resumo e entra na contagem. A troca
    da frase da primeira pela versão sem o nome não conta."""
    ops, exs = [_op(0)], [_ex(0, "Artigos de Natal em SP")]
    args: dict[str, Any] = {
        "atingiram_piso": 1,
        "omitidas_por_corte": 0,
        "motivo_lista_vazia": None,
        "perfil_insuficiente": False,
    }
    assert rs.frases_do_resumo(ops, exs, **args).descartadas == 0
    monkeypatch.setattr(rs, "TEXTO_LISTA_CURTA_SEM_OUTROS", "Lucro garantido!")
    resultado = rs.frases_do_resumo(ops, exs, **args)
    assert resultado.descartadas == 1
    assert len(resultado.frases) == 2 and "Lucro garantido!" not in resultado.frases


def test_textos_fixos_passam_pelos_guardrails() -> None:
    for texto in (
        rs.TEXTO_SEM_CARGA,
        rs.TEXTO_SEM_DATA,
        rs.TEXTO_SEM_OPORTUNIDADES_MOSTRADAS,
        rs.TEXTO_PROXIMO_RELATORIO,
        rs.TEXTO_PERFIL_INCOMPLETO,
        rs.TEXTO_PERFIL_INCOMPLETO_SEM_LISTA,
        rs.TEXTO_LISTA_CURTA_POR_CORTE,
        rs.TEXTO_LISTA_CURTA_SEM_OUTROS,
        TEXTO_LISTA_VAZIA,
    ):
        assert rs.frase_aprovada(texto, {}), texto


# ---------------------------------------------------------------------------- leitura antiga
def _conteudo_da_18_6(ops: list[dict[str, Any]], exs: list[dict[str, Any]]) -> dict[str, Any]:
    """``conteudo`` como a 18.6 gravava: ``resumo`` em texto, a lista do S3 repetida e sem
    ``origem``."""
    return {
        "data_referencia": REF.isoformat(),
        "janela": {"inicio": "2018-08-17", "fim": REF.isoformat()},
        "resumo": "Nesta semana encontramos 2 oportunidades com vendas comparáveis suficientes.",
        "perfil_insuficiente": False,
        "atingiram_piso": 2,
        "motivo_lista_vazia": None,
        "oportunidades": ops,
        "explicacoes": exs,
        "aviso_lista": "Mostramos 2 de 5 oportunidades.",
    }


def test_linha_antiga_e_preenchida_na_leitura() -> None:
    """Compatibilidade: a linha da 18.6 continua legível. ``resumo`` vira a lista calculada pela
    mesma REGRA, ``origem`` é calculada do ranking, a lista do S3 sai e o texto gravado fica."""
    ops = [_op(0, n_amostra=30), _op(1, n_amostra=12)]
    exs = [_ex(0), _ex(1)]
    ranking = {"oportunidades": ops, "atingiram_piso": 2, "motivo_vazio": None}
    visao = rs.conteudo_de_leitura(_conteudo_da_18_6(ops, exs), ranking, REF, True)
    assert list(visao) == list(rs.CHAVES_DO_CONTEUDO)
    assert (
        visao["resumo"]
        == rs.frases_do_resumo(
            ops,
            exs,
            atingiram_piso=2,
            omitidas_por_corte=0,
            motivo_lista_vazia=None,
            perfil_insuficiente=True,
        ).frases
    )
    assert visao["resumo"][-1] == rs.TEXTO_PERFIL_INCOMPLETO  # a flag vem da coluna
    assert visao["perfil_insuficiente"] is True
    assert visao["origem"] == {"data_referencia": REF.isoformat(), "n_amostra": 42}
    assert visao["aviso_lista"] == "Mostramos 2 de 5 oportunidades."
    assert "explicacoes" not in visao  # M2: ficam só no gravado, para os Cards


def test_linha_mais_antiga_sem_campos_ganha_todos_na_leitura() -> None:
    visao = rs.conteudo_de_leitura({}, {"oportunidades": [], "atingiram_piso": 0}, REF, False)
    assert visao["resumo"] == [TEXTO_LISTA_VAZIA]
    assert visao["janela"] == {"inicio": "2018-08-17", "fim": REF.isoformat()}
    assert visao["origem"] == {"data_referencia": REF.isoformat(), "n_amostra": 0}
    assert visao["aviso_lista"] is None and "explicacoes" not in visao


@pytest.mark.parametrize("motivo", sorted(rs.MOTIVOS_SEM_S3))
def test_linha_antiga_com_zero_sem_s3_le_atingiram_piso_nulo(motivo: str) -> None:
    """M1 do #379: sem S3, ``atingiram_piso`` é nulo, como em ``Oportunidades``. A linha gravada
    antes da correção, com 0 e motivo do S1, é lida como nula."""
    ranking = {"oportunidades": [], "atingiram_piso": 0, "motivo_vazio": motivo}
    gravado = {"atingiram_piso": 0, "motivo_lista_vazia": motivo}
    assert rs.conteudo_de_leitura(gravado, ranking, REF, False)["atingiram_piso"] is None
    assert rs.conteudo_de_leitura({}, ranking, REF, False)["atingiram_piso"] is None


def test_zero_com_amostra_insuficiente_continua_zero_na_leitura() -> None:
    """Com ``amostra_insuficiente`` o 0 gravado vale: o S3 pode ter rodado sem par no piso."""
    ranking = {"oportunidades": [], "atingiram_piso": 0, "motivo_vazio": "amostra_insuficiente"}
    gravado = {"atingiram_piso": 0, "motivo_lista_vazia": "amostra_insuficiente"}
    assert rs.conteudo_de_leitura(gravado, ranking, REF, False)["atingiram_piso"] == 0
    gravado_nulo = {"atingiram_piso": None, "motivo_lista_vazia": "amostra_insuficiente"}
    assert rs.conteudo_de_leitura(gravado_nulo, ranking, REF, False)["atingiram_piso"] is None


@pytest.mark.parametrize(
    ("chave", "valor"),
    [
        ("origem", {"data_referencia": "2018-08-23"}),
        ("origem", {"n_amostra": 3}),
        ("origem", {"data_referencia": "2018-08-23", "n_amostra": -1}),
        ("janela", {"inicio": "2018-08-17"}),
        ("janela", {"fim": "2018-08-23"}),
        ("atingiram_piso", True),
        ("atingiram_piso", "3"),
    ],
)
def test_forma_incompleta_gravada_e_recalculada_na_leitura(chave: str, valor: Any) -> None:
    """B4 do #379: ``origem`` e ``janela`` gravadas sem as chaves exigidas valem como ausentes."""
    ranking = {"oportunidades": [_op(0, n_amostra=30)], "atingiram_piso": 1}
    esperado = rs.conteudo_de_leitura({"explicacoes": [_ex(0)]}, ranking, REF, False)
    visao = rs.conteudo_de_leitura({"explicacoes": [_ex(0)], chave: valor}, ranking, REF, False)
    assert visao[chave] == esperado[chave]


def test_texto_gravado_na_quinta_vale_na_leitura() -> None:
    """Property 48: o resumo gravado na quinta é o que a leitura devolve, mesmo se a REGRA mudar."""
    gravado = rs.conteudo_de_leitura({}, {"oportunidades": []}, REF, False)
    gravado["resumo"] = ["Frase gravada na quinta-feira."]
    assert rs.conteudo_de_leitura(gravado, {"oportunidades": []}, REF, False)["resumo"] == [
        "Frase gravada na quinta-feira."
    ]


# ---------------------------------------------------------------------------------- endpoint
@pytest.fixture
def estado() -> Any:
    con = estado_em_memoria()
    yield con
    con.close()


def _cliente(m: Montagem) -> ClienteAsgi:
    app = criar_app(
        ambiente="demo",
        auth_modo="simulado",
        log=LogEstruturado(RepositorioLogEmMemoria(), relogio=lambda: INSTANTE),
        sellers_demo=list(DE),
        servico_mercado=m.servico,
        configuracao=m.configuracao,
    )
    return ClienteAsgi(app)


def _relatorio(m: Montagem, seller: str = ASSINANTE) -> dict[str, Any]:
    resposta = _cliente(m).get(RELATORIO, cabecalhos=DE[seller])
    assert resposta.status == 200, resposta.corpo
    corpo: dict[str, Any] = resposta.json()
    schema = CONTRATO["components"]["schemas"]["RelatorioSemanal"]
    assert erros_de_schema_openapi(CONTRATO, schema, corpo) == []
    return corpo


def test_endpoint_entrega_o_conteudo_completo_no_contrato(
    estado: duckdb.DuckDBPyConnection,
) -> None:
    """Req 17.12, 42.8: resumo, Cards com título e dado-chave do S4, ``atingiram_piso``, aviso,
    janela e origem, no ``RelatorioSemanal`` 1.9.0. As explicações do S4 ficam gravadas e só
    chegam pelos Cards (M2 do #379)."""
    m = montar(estado)
    assert m.servico.gerar_relatorio_semanal(QUINTA, correlacao="c-1813").saida.gerado
    conteudo = _relatorio(m)["conteudo"]
    assert set(conteudo) == {*rs.CHAVES_DO_CONTEUDO, "oportunidades"}
    assert "explicacoes" not in conteudo
    linha = ArmazemRelatorioSemanal(estado).mais_recente(ASSINANTE)
    assert linha is not None
    gravado = json.loads(linha.conteudo)
    assert set(gravado) == set(rs.CHAVES_GRAVADAS)
    cards = conteudo["oportunidades"]
    assert 1 <= len(cards) < 5
    assert [c["corpo"]["texto"]["titulo"] for c in cards] == [
        e["titulo"] for e in gravado["explicacoes"]
    ]
    assert [c["corpo"]["texto"]["dado_chave"] for c in cards] == [
        e["dado_chave"] for e in gravado["explicacoes"]
    ]
    assert conteudo["origem"] == {
        "data_referencia": QUINTA.isoformat(),
        "n_amostra": sum(c["corpo"]["origem"]["n_amostra"] for c in cards),
    }
    assert conteudo["atingiram_piso"] >= len(cards)
    assert conteudo["aviso_lista"].startswith(f"Mostramos {len(cards)} de 5")
    assert 2 <= len(conteudo["resumo"]) <= 3
    assert conteudo["resumo"][0].startswith(f"Nesta semana encontramos {len(cards)} ")
    assert cards[0]["corpo"]["texto"]["titulo"] in conteudo["resumo"][1]
    _sem_jargao(conteudo["resumo"])


def test_endpoint_do_perfil_incompleto(estado: duckdb.DuckDBPyConnection) -> None:
    m = montar(estado)
    m.servico.gerar_relatorio_semanal(QUINTA, correlacao="c-1813")
    conteudo = _relatorio(m, ASSINANTE_SEM_PEDIDO)["conteudo"]
    assert conteudo["perfil_insuficiente"] is True
    assert conteudo["resumo"][-1] == rs.TEXTO_PERFIL_INCOMPLETO


def test_endpoint_le_linha_antiga_da_18_6(estado: duckdb.DuckDBPyConnection) -> None:
    """Compatibilidade: a linha gravada no formato da 18.6 responde 200 no contrato 1.9.0."""
    m = montar(estado)
    m.servico.gerar_relatorio_semanal(QUINTA, correlacao="c-1813")
    armazem = ArmazemRelatorioSemanal(estado)
    linha = armazem.mais_recente(ASSINANTE)
    assert linha is not None
    ranking = json.loads(linha.ranking)
    antigo = _conteudo_da_18_6(ranking["oportunidades"], json.loads(linha.conteudo)["explicacoes"])
    armazem.gravar(linha._replace(conteudo=json.dumps(antigo)))
    conteudo = _relatorio(m)["conteudo"]
    assert isinstance(conteudo["resumo"], list) and conteudo["resumo"]
    assert all(c["tipo"] == "mercado_oportunidade" for c in conteudo["oportunidades"])
    assert conteudo["origem"]["n_amostra"] == sum(
        o["origem"]["n_amostra"] for o in ranking["oportunidades"]
    )


def test_schema_reprova_chave_fora_do_contrato_e_resumo_longo(
    estado: duckdb.DuckDBPyConnection,
) -> None:
    """``additionalProperties: false`` em ``conteudo`` e no máximo 3 frases (1.9.0)."""
    m = montar(estado)
    m.servico.gerar_relatorio_semanal(QUINTA, correlacao="c-1813")
    corpo = _relatorio(m)
    schema = CONTRATO["components"]["schemas"]["RelatorioSemanal"]
    for troca in (
        {"ranking": {}},
        {"explicacoes": []},
        {"resumo": ["Uma.", "Duas.", "Três.", "Quatro."]},
        {"resumo": "texto solto"},
        {"origem": {"data_referencia": QUINTA.isoformat()}},
        {"janela": {"inicio": QUINTA.isoformat()}},
    ):
        errado = {**corpo, "conteudo": {**corpo["conteudo"], **troca}}
        assert erros_de_schema_openapi(CONTRATO, schema, errado) != [], troca
