"""API da Reativação: fila, excluídos, resumo e mensagem (tarefa 20.4; Req 43.1, 43.2, 43.3, 43.8,
43.9, 43.11, 48.3, 48.5, 19.16, 22.6, 22.11; R-16, R-21, D-A3, F-D2).

Exemplos sobre o pipeline real (S1 a S6 e o Grupo_Controle de verdade, configuração real) com a
fonte falsa de ``tests/api/apoio_reativacao.py``, pela aplicação ASGI em Modo_Simulado. Os status e
os esquemas de cada resposta também estão em ``tests/contrato/test_openapi.py``. A Data_Referencia,
a versão e os relógios são injetados: sem rede, sem credenciais e sem data atual.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any, Final

import pytest

from olist.agentes.reativacao.grupo_controle import ErroGrupoControle
from olist.agentes.reativacao.pipeline import (
    MENSAGEM_CHAVE_ID,
    CofreDoSal,
    conferir_sal_distinto,
    identificador_da_mensagem,
)
from olist.agentes.reativacao.s3_agendador import MensagemReativacao
from olist.api.app import CONTRATO_OPENAPI, carregar_contrato, criar_app
from olist.api.erros import CodigoErro
from olist.api.montador_card import violacoes_do_card
from olist.dados.pseudonimo import MENSAGEM_CHAVE_ID as MENSAGEM_CHAVE_ID_DADOS
from olist.dados.pseudonimo import chave_id as chave_id_da_chave
from olist.llm.adaptador import ErroProvedor
from olist.llm.cofre import CofreAmbiente
from olist.llm.gateway import GatewayLLM
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.api.ambiente_acoes import conferir_erro_padronizado
from tests.api.apoio_reativacao import (
    CATEGORIA,
    CHAVE_ID,
    REF,
    SELLER,
    Categoria,
    Cliente,
    FonteFalsa,
    Montagem,
    configuracao_viva,
    controle,
    montar,
    sinal_atendimento,
    tratamento,
)
from tests.api.cliente_asgi import ClienteAsgi
from tests.api.contratos import erros_de_esquema, erros_de_schema_openapi
from tests.geradores.redator_mensagem import Falso

CONTRATO: Final = carregar_contrato(CONTRATO_OPENAPI)
FILA: Final = "/v1/reativacao/fila"
RESUMO: Final = "/v1/reativacao/resumo"
MENSAGENS: Final = "/v1/reativacao/mensagens/"
OUTRO: Final = "seller_002"
DE_SELLER: Final = {"X-Demo-Usuario": f"seller:{SELLER}"}
DE_OUTRO: Final = {"X-Demo-Usuario": f"seller:{OUTRO}"}
ADMIN: Final = {"X-Demo-Usuario": "admin-demo"}
#: Categorias de score diferente: 0,3 (A), 0,2 (B) e 0,2 também (C, para o empate).
A, B, C = "cama_mesa_banho", "beleza_saude", "esporte_lazer"
CATEGORIAS: Final = (
    Categoria(A, 10, 60, 100, 30),
    Categoria(B, 10, 60, 100, 20),
    Categoria(C, 10, 60, 100, 20),
)


def _cliente(m: Montagem | None, servico: Any = None) -> ClienteAsgi:
    app = criar_app(
        ambiente="demo",
        auth_modo="simulado",
        log=LogEstruturado(
            RepositorioLogEmMemoria(), relogio=lambda: datetime(2018, 8, 20, tzinfo=UTC)
        ),
        sellers_demo=[SELLER, OUTRO],
        servico_reativacao=servico if servico is not None else (m.servico if m else None),
        configuracao=m.configuracao if m else None,
    )
    return ClienteAsgi(app)


def _valida(nome: str, corpo: Any) -> None:
    schema = CONTRATO["components"]["schemas"][nome]
    assert erros_de_schema_openapi(CONTRATO, schema, corpo) == []


def _fila(c: ClienteAsgi, consulta: str = "", cab: dict[str, str] = DE_SELLER) -> dict[str, Any]:
    resposta = c.get(FILA + consulta, cabecalhos=cab)
    assert resposta.status == 200, resposta.corpo
    corpo: dict[str, Any] = resposta.json()
    _valida("FilaReativacao", corpo)
    return corpo


def _cenario_ordem() -> FonteFalsa:
    """Elegíveis com aberturas e scores escolhidos (todos no tratamento) e dois do controle.

    Com Data_Referencia 2018-08-20 e Janela_Tipica [10, 60]:
    - recência 20: janela 1 aberta em 2018-08-10 (última compra 2018-07-31);
    - recência 15: janela 1 aberta em 2018-08-15;
    - recência 5: janela fechada, abre em 2018-08-25 (proximo_disparo).
    """
    t = tratamento
    clientes = [
        Cliente(t(0), A, recencia=15),  # 08-15, score 0,3
        Cliente(t(1), B, recencia=20),  # 08-10, score 0,2
        Cliente(t(2), A, recencia=20),  # 08-10, score 0,3
        Cliente(t(3), C, recencia=20),  # 08-10, score 0,2 (empate com t(1))
        Cliente(t(4), A, recencia=5),  # 08-25 (janela fechada), score 0,3
        Cliente(controle(0), A, recencia=20),  # controle: nunca aparece
        Cliente(controle(1), A, recencia=5),
        Cliente(t(5), A, n_pedidos=2),  # ja_comprou_mais_de_uma_vez
        Cliente(t(6), A, opt_in=False),  # sem_opt_in
        Cliente(t(7), A, reclamacao=True),  # reclamacao_em_aberto (S1)
        Cliente(controle(2), A, opt_in=False),  # excluído no S1: aparece como excluído
    ]
    return FonteFalsa(clientes, CATEGORIAS)


# ------------------------------------------------------------------------------ fila
def test_fila_ordenada_pela_abertura_e_pelo_score_sem_o_controle() -> None:
    """Req 43.11, 48.5, D-A3: abertura da mais próxima à mais distante (data crescente), depois
    score decrescente e, no empate dos dois, ``cliente_pseudo`` crescente. Controle fora."""
    t = tratamento
    corpo = _fila(_cliente(montar(_cenario_ordem())))
    empate = sorted([t(1), t(3)])
    assert [i["cliente_pseudo"] for i in corpo["itens"]] == [t(2), *empate, t(0), t(4)]
    assert [i["abertura_janela"] for i in corpo["itens"]] == [
        "2018-08-10",
        "2018-08-10",
        "2018-08-10",
        "2018-08-15",
        "2018-08-25",
    ]
    assert corpo["total"] == 5 and corpo["proximo_cursor"] is None
    assert corpo["assinante"] is True and corpo["data_referencia"] == REF.isoformat()
    assert {controle(0), controle(1)}.isdisjoint(i["cliente_pseudo"] for i in corpo["itens"])
    fechada = corpo["itens"][-1]
    assert fechada["motivo_agendamento"] == "janela_fechada"
    primeiro = corpo["itens"][0]
    assert primeiro == {
        "cliente_pseudo": t(2),
        "card_id": None,
        "estado": None,
        "abertura_janela": "2018-08-10",
        "motivo_exclusao": None,
        "origem_exclusao": None,
        "categoria_principal": A,
        "cluster_rfm": "recente_alto_valor",
        "score_propensao": 0.3,
        "janela": {"inicio_dias": 10, "fim_dias": 60},
        "motivo_agendamento": None,
    }


def test_excluidos_com_motivo_e_origem_sem_o_controle_dos_elegiveis() -> None:
    """Req 43.2, 43.9: excluídos do S1 por ``cliente_pseudo``, com o motivo e o agente de origem.
    O cliente de controle elegível não aparece aqui também (R-16); o de controle excluído pelo S1
    aparece como qualquer excluído, então a lista não separa os grupos."""
    t = tratamento
    corpo = _fila(_cliente(montar(_cenario_ordem())), "?status=excluido")
    itens = {i["cliente_pseudo"]: i for i in corpo["itens"]}
    assert [i["cliente_pseudo"] for i in corpo["itens"]] == sorted(itens)
    assert {p: (i["motivo_exclusao"], i["origem_exclusao"]) for p, i in itens.items()} == {
        t(5): ("ja_comprou_mais_de_uma_vez", "reativacao"),
        t(6): ("sem_opt_in", "reativacao"),
        t(7): ("reclamacao_em_aberto", "reviews_alertas"),
        controle(2): ("sem_opt_in", "reativacao"),
    }
    assert {controle(0), controle(1)}.isdisjoint(itens)
    assert all(i["abertura_janela"] is None and i["card_id"] is None for i in itens.values())
    assert all("detalhe" not in i and "cluster_rfm" not in i for i in itens.values())


def test_atendimento_aberto_exclui_e_sinal_de_outro_destino_nao_chega_ao_s1() -> None:
    """Req 18.7, 20.5 e B5 do S1: o sinal de atendimento do destino ``reativacao`` exclui o
    cliente com origem ``reviews_alertas``. O de outro destino é filtrado antes do S1 (sem ele, o
    S1 levantaria e a fila responderia 500)."""
    m = montar(_cenario_ordem())
    m.caixa.receber(sinal_atendimento(tratamento(2)))
    m.pipeline._sinais = lambda: (
        *m.caixa.sinais(),
        sinal_atendimento(tratamento(0), destino="amigao"),
    )
    c = _cliente(m)
    excluidos = {i["cliente_pseudo"]: i for i in _fila(c, "?status=excluido")["itens"]}
    assert excluidos[tratamento(2)]["motivo_exclusao"] == "atendimento_recentemente_aberto"
    assert excluidos[tratamento(2)]["origem_exclusao"] == "reviews_alertas"
    elegiveis = [i["cliente_pseudo"] for i in _fila(c)["itens"]]
    assert tratamento(2) not in elegiveis and tratamento(0) in elegiveis


def test_paginacao_por_cursor_e_cursor_desconhecido() -> None:
    """Paginação (FE Req 11.7): o cursor segue a chave de ordem; cursor estranho dá 400."""
    c = _cliente(montar(_cenario_ordem()))
    inteira = [i["cliente_pseudo"] for i in _fila(c)["itens"]]
    pagina = _fila(c, "?limite=2")
    vistos = [i["cliente_pseudo"] for i in pagina["itens"]]
    while pagina["proximo_cursor"] is not None:
        pagina = _fila(c, f"?limite=2&cursor={pagina['proximo_cursor']}")
        vistos += [i["cliente_pseudo"] for i in pagina["itens"]]
    assert vistos == inteira
    for cursor in ("xyz", "WyJleGNsdWlkbyIsWyJ4Il1d"):  # o segundo é de outro ``status``
        resposta = c.get(f"{FILA}?cursor={cursor}", cabecalhos=DE_SELLER)
        corpo = conferir_erro_padronizado(resposta, CodigoErro.REQUISICAO_INVALIDA, 400)
        assert corpo["detalhes"] == [{"campo": "cursor", "motivo": "nao_reconhecido"}]


def test_limite_mensal_aparece_na_fila_sem_mensagem() -> None:
    """Req 19.4, R-17: com uma mensagem aprovada no mês, o S3 dá ``ja_enviado_no_mes``; o cliente
    continua elegível, sem mensagem nova (404)."""
    m = montar(_cenario_ordem())
    m.contador.registradas.append(
        MensagemReativacao(tratamento(2), "aprovada", REF - timedelta(days=3))
    )
    c = _cliente(m)
    item = next(i for i in _fila(c)["itens"] if i["cliente_pseudo"] == tratamento(2))
    assert item["motivo_agendamento"] == "ja_enviado_no_mes"
    resposta = c.get(MENSAGENS + tratamento(2), cabecalhos=DE_SELLER)
    conferir_erro_padronizado(resposta, CodigoErro.RECURSO_NAO_ENCONTRADO, 404)


# ------------------------------------------------------------------------------ resumo
def test_resumo_so_com_quantidades() -> None:
    """Req 22.6, R-16: elegíveis do tratamento, excluídos e controle, por motivo, por agendamento
    e por estado. Nenhum ``cliente_pseudo`` na resposta."""
    m = montar(_cenario_ordem())
    c = _cliente(m)
    assert c.get(MENSAGENS + tratamento(2), cabecalhos=DE_SELLER).status == 200
    resposta = c.get(RESUMO, cabecalhos=DE_SELLER)
    assert resposta.status == 200
    corpo = resposta.json()
    _valida("ResumoReativacao", corpo)
    assert corpo == {
        "seller_id": SELLER,
        "data_referencia": REF.isoformat(),
        "assinante": True,
        "elegiveis": 5,
        "excluidos": 4,
        "controle": 2,
        "por_motivo_exclusao": {
            "ja_comprou_mais_de_uma_vez": 1,
            "sem_opt_in": 2,
            "opt_in_expirado": 0,
            "reclamacao_em_aberto": 1,
            "categoria_sem_janela": 0,
            "atendimento_recentemente_aberto": 0,
        },
        "por_agendamento": {"mensagem_disponivel": 4, "janela_fechada": 1, "ja_enviado_no_mes": 0},
        "por_estado_mensagem": {
            "sem_mensagem": 4,
            "sugerida": 1,
            "aprovada": 0,
            "rejeitada": 0,
            "contato_confirmado": 0,
            "indisponivel": 0,
        },
    }
    assert "cp1_" not in resposta.corpo.decode("utf-8")


def test_nao_assinante_recebe_listas_vazias_e_404_na_mensagem() -> None:
    """F-D2 (padrão provisório): sem Olist Plus, o pipeline não roda. A fila e o resumo seguem o
    contrato 1.11.0, com todas as chaves das contagens em zero."""
    m = montar(_cenario_ordem(), assinantes=())
    c = _cliente(m)
    corpo = _fila(c)
    assert (corpo["assinante"], corpo["itens"], corpo["total"]) == (False, [], 0)
    resposta_resumo = c.get(RESUMO, cabecalhos=DE_SELLER)
    assert resposta_resumo.status == 200, resposta_resumo.corpo
    resumo = resposta_resumo.json()
    _valida("ResumoReativacao", resumo)
    assert (resumo["assinante"], resumo["elegiveis"], resumo["controle"]) == (False, 0, 0)
    assert set(resumo["por_motivo_exclusao"].values()) == {0}
    assert resumo["por_agendamento"] == {
        "mensagem_disponivel": 0,
        "janela_fechada": 0,
        "ja_enviado_no_mes": 0,
    }
    _fila(c, "?status=excluido")
    resposta = c.get(MENSAGENS + tratamento(2), cabecalhos=DE_SELLER)
    conferir_erro_padronizado(resposta, CodigoErro.RECURSO_NAO_ENCONTRADO, 404)
    assert m.fonte.consultas == []


# ------------------------------------------------------------------------------ mensagem
def test_mensagem_monta_o_card_valido_com_trilha_e_decisoes() -> None:
    """Req 43.3, 48.3, F1: Card do Esquema_Card 1.1, trilha S1 a S6 sem ``saida``, decisões de S1 a
    S4, ações do estado ``sugerida`` e o Card guardado no ``RepositorioCards``."""
    m = montar(_cenario_ordem())
    c = _cliente(m)
    resposta = c.get(MENSAGENS + tratamento(2), cabecalhos=DE_SELLER)
    assert resposta.status == 200, resposta.corpo
    card = resposta.json()
    assert erros_de_esquema("esquema_card/card.json", card) == []
    assert violacoes_do_card(card) == []
    card_id, mensagem_id = identificador_da_mensagem(SELLER, tratamento(2), REF)
    assert (card["card_id"], card["corpo"]["mensagem_id"]) == (card_id, mensagem_id)
    assert (card["tipo"], card["agente"], card["estado"]) == (
        "reativacao_mensagem",
        "reativacao",
        "sugerida",
    )
    assert card["acoes_permitidas"][:4] == [
        "aprovar",
        "editar",
        "rejeitar",
        "registrar_pedido_opt_out",
    ]
    assert [e["etapa"] for e in card["trilha"]] == ["S1", "S2", "S3", "S4", "S5", "S6"]
    assert all("saida" not in e for e in card["trilha"])
    assert [d["regra"] for d in card["decisoes"]] == [
        "elegibilidade",
        "cohort_minima",
        "janela_reativacao",
        "limite_mensal",
        "coocorrencia_cross_sell",
        "cupom_alcada",
        "cupons_disponiveis",
    ]
    assert card["decisoes"][1] == {
        "regra": "cohort_minima",
        "valor": 100,
        "limiar": 30,
        "resultado": "cohort_suficiente",
    }
    assert card["decisoes"][2] == {
        "regra": "janela_reativacao",
        "valor": 20,
        "limiar": 10,
        "resultado": "aberta",
    }
    corpo = card["corpo"]
    assert corpo["segmento"]["score_propensao"] == 0.3
    assert corpo["oferta"]["tipo"] == "cupom" and corpo["oferta"]["cupom"]["valor_pct"] == 10
    assert corpo["validacao"] == {"valida": True, "motivo": None}
    assert corpo["mensagem"]["caracteres"] == len(corpo["mensagem"]["texto"]) <= 300
    assert "10%" in corpo["mensagem"]["texto"]
    assert m.cards.obter(card_id) == card
    # A fila passa a publicar o Card, e a segunda leitura devolve o guardado.
    item = next(i for i in _fila(c)["itens"] if i["cliente_pseudo"] == tratamento(2))
    assert (item["card_id"], item["estado"]) == (card_id, "sugerida")
    assert c.get(MENSAGENS + tratamento(2), cabecalhos=DE_SELLER).json() == card
    (preparada,) = m.eventos("reativacao_mensagem_preparada")
    assert preparada.detalhes["cliente_pseudo"] == tratamento(2)
    texto = json.dumps(preparada.detalhes, ensure_ascii=False)
    assert corpo["mensagem"]["texto"] not in texto


def test_oferta_indisponivel_vira_card_sem_mensagem() -> None:
    """Req 43.8, 19.5: sem cupons, ``indisponivel`` com motivo e sem ações de aprovação."""
    fonte = _cenario_ordem()
    fonte.alcada = ("10.00", "50.00", 0)
    card = _cliente(montar(fonte)).get(MENSAGENS + tratamento(2), cabecalhos=DE_SELLER).json()
    assert erros_de_esquema("esquema_card/card.json", card) == []
    assert card["estado"] == "indisponivel"
    assert card["corpo"]["oferta"]["motivo"] == "cupom_zerado"
    assert "mensagem" not in card["corpo"] and "aprovar" not in card["acoes_permitidas"]
    assert [(e["etapa"], e["status"], e["motivo"]) for e in card["trilha"][4:]] == [
        ("S5", "pulado", "oferta_indisponivel"),
        ("S6", "pulado", "oferta_indisponivel"),
    ]


@pytest.mark.parametrize(
    ("cliente", "motivo"),
    [
        (controle(0), "fora_da_fila"),
        (tratamento(6), "fora_da_fila"),
        (tratamento(4), "janela_fechada"),
        ("cp1_" + "f" * 32, "fora_da_fila"),
    ],
)
def test_mensagem_404_igual_para_controle_excluido_fechado_e_desconhecido(
    cliente: str, motivo: str
) -> None:
    """R-16, X1: o controle nunca ganha Card, e o 404 não diz por quê. Sem Card no repositório."""
    m = montar(_cenario_ordem())
    resposta = _cliente(m).get(MENSAGENS + cliente, cabecalhos=DE_SELLER)
    corpo = conferir_erro_padronizado(resposta, CodigoErro.RECURSO_NAO_ENCONTRADO, 404)
    assert corpo["mensagem"] == "Não há mensagem de reativação para este cliente."
    assert m.cards.listar(tipo="reativacao_mensagem") == []
    del motivo  # o motivo é interno: a resposta é a mesma nos quatro casos


def test_sem_opt_in_na_hora_da_mensagem_nao_monta_card() -> None:
    """B5 do S5: o opt-out gravado depois da fila (só em ``v_politica_contato``) barra o Card."""
    m = montar(_cenario_ordem())
    c = _cliente(m)
    _fila(c)
    m.fonte.bloqueados.add(tratamento(2))
    resposta = c.get(MENSAGENS + tratamento(2), cabecalhos=DE_SELLER)
    conferir_erro_padronizado(resposta, CodigoErro.RECURSO_NAO_ENCONTRADO, 404)
    (evento,) = m.eventos("reativacao_mensagem_nao_preparada")
    assert evento.resultado == {"motivo": "contato_bloqueado"}
    assert evento.detalhes["contato_bloqueio"] == "opt_out"
    assert m.cards.listar(tipo="reativacao_mensagem") == []


def test_cliente_que_ja_foi_ao_controle_nao_ganha_card() -> None:
    """X1: mesmo no tratamento agora, quem foi ao controle em algum período não ganha Card."""
    m = montar(_cenario_ordem())
    m.armazem.linhas[(tratamento(2), "gc0", 0, "antigo")] = {"grupo": "controle"}  # type: ignore[index]
    resposta = _cliente(m).get(MENSAGENS + tratamento(2), cabecalhos=DE_SELLER)
    conferir_erro_padronizado(resposta, CodigoErro.RECURSO_NAO_ENCONTRADO, 404)
    (evento,) = m.eventos("reativacao_mensagem_nao_preparada")
    assert evento.resultado == {"motivo": "grupo_controle"}


def test_mensagem_reprovada_pelo_s6_nao_vira_card(monkeypatch: pytest.MonkeyPatch) -> None:
    """Req 19.16: só mensagem aprovada pelo S6 chega ao seller. A reprovação vai ao log."""
    from olist.agentes.reativacao import s6_validador

    m = montar(_cenario_ordem())
    original = s6_validador.validar_saida_do_s5

    def reprova(saida: Any, **kw: Any) -> Any:
        resultado = original(saida, **kw)
        return type(resultado)(mensagem=resultado.mensagem, checks=("pii",))

    monkeypatch.setattr(s6_validador, "validar_saida_do_s5", reprova)
    resposta = _cliente(m).get(MENSAGENS + tratamento(2), cabecalhos=DE_SELLER)
    conferir_erro_padronizado(resposta, CodigoErro.RECURSO_NAO_ENCONTRADO, 404)
    (evento,) = m.eventos("reativacao_mensagem_nao_preparada")
    assert evento.resultado == {"motivo": "mensagem_reprovada"}
    assert evento.detalhes["s6"]["checks"] == ["pii"]


def test_estado_gravado_volta_ao_card_depois_do_reinicio() -> None:
    """Sem o Card no ``RepositorioCards`` (reinício), a linha de ``reativacao_mensagem`` dá o
    estado e o texto aprovado, e a fila publica o ``card_id`` mesmo com o limite mensal."""
    m = montar(_cenario_ordem())
    card_id, mensagem_id = identificador_da_mensagem(SELLER, tratamento(2), REF)
    texto = "Olá, separamos uma sugestão de cama, mesa e banho para a sua próxima compra."
    m.mensagens[card_id] = {"card_id": card_id, "estado": "aprovada", "texto_aprovado": texto}
    m.contador.registradas.append(MensagemReativacao(tratamento(2), "aprovada", REF))
    c = _cliente(m)
    item = next(i for i in _fila(c)["itens"] if i["cliente_pseudo"] == tratamento(2))
    assert (item["card_id"], item["estado"], item["motivo_agendamento"]) == (
        card_id,
        "aprovada",
        "ja_enviado_no_mes",
    )
    card = c.get(MENSAGENS + tratamento(2), cabecalhos=DE_SELLER).json()
    assert erros_de_esquema("esquema_card/card.json", card) == []
    assert (card["estado"], card["corpo"]["mensagem"]["texto"]) == ("aprovada", texto)
    assert card["corpo"]["mensagem_id"] == mensagem_id
    assert card["acoes_permitidas"][:2] == ["confirmar_reativacao", "registrar_pedido_opt_out"]


def test_ia_desligada_usa_o_texto_padrao() -> None:
    """Req 47.7, 33.8: sem IA, a mensagem é o template preenchido, sem Selo_IA."""
    m = montar(_cenario_ordem(), configuracao=configuracao_viva(ia_habilitada=False))
    card = _cliente(m).get(MENSAGENS + tratamento(2), cabecalhos=DE_SELLER).json()
    assert (card["usa_llm"], card["texto_padrao"]) == (False, True)
    s5 = card["trilha"][4]
    assert (s5["status"], s5["motivo"]) == ("degradado", "ia_desabilitada")


def test_falha_do_provedor_degrada_e_o_card_sai_mesmo_assim() -> None:
    """Degradacao_Graciosa: o S5 cai no Texto_Padrao quando a cadeia falha."""
    falso = Falso(ErroProvedor("erro"))
    m = montar(_cenario_ordem(), gateway=GatewayLLM({"simulado": falso}))
    card = _cliente(m).get(MENSAGENS + tratamento(2), cabecalhos=DE_SELLER).json()
    assert card["estado"] == "sugerida" and card["texto_padrao"] is True
    assert card["usa_llm"] is False and falso.requisicoes
    s5 = card["trilha"][4]
    assert (s5["status"], s5["motivo"]) == ("degradado", "cadeia_fallback_esgotada")


# ------------------------------------------------------------------------------ guardado
def test_analise_guardada_ate_a_marca_do_estado_mudar() -> None:
    """A análise roda uma vez por (Data_Referencia, versão, marca) e a fila reflete opt-out,
    reclamação e ação novos quando a marca muda."""
    m = montar(_cenario_ordem())
    c = _cliente(m)
    _fila(c)
    _fila(c, "?status=excluido")
    c.get(RESUMO, cabecalhos=DE_SELLER)
    assert m.fonte.consultas.count("reativacao_carteira") == 1
    assert len(m.eventos("reativacao_fila_calculada")) == 1
    m.marca[0] += 1
    _fila(c)
    assert m.fonte.consultas.count("reativacao_carteira") == 2
    m.caixa.receber(sinal_atendimento(tratamento(0)))
    elegiveis = [i["cliente_pseudo"] for i in _fila(c)["itens"]]
    assert tratamento(0) not in elegiveis


def test_log_da_fila_so_com_quantidades() -> None:
    m = montar(_cenario_ordem())
    _fila(_cliente(m))
    (evento,) = m.eventos("reativacao_fila_calculada")
    assert evento.resultado["controle"] == 2
    assert "cp1_" not in json.dumps(evento.resultado)
    controles = m.eventos("grupo_controle")
    assert {e.detalhes["cliente_pseudo"] for e in controles} == {controle(0), controle(1)}


# ------------------------------------------------------------------------------ erros e RBAC
@pytest.mark.parametrize("caminho", [FILA, RESUMO, MENSAGENS + tratamento(2)])
def test_agente_desabilitado_responde_409(caminho: str) -> None:
    m = montar(_cenario_ordem(), configuracao=configuracao_viva(habilitado=False))
    resposta = _cliente(m).get(caminho, cabecalhos=DE_SELLER)
    conferir_erro_padronizado(resposta, CodigoErro.AGENTE_DESABILITADO, 409)
    assert m.fonte.consultas == []


@pytest.mark.parametrize("consulta", ["reativacao_carteira", "reativacao_segmentacao_cliente"])
def test_falha_de_sql_responde_erro_interno_sem_estimativa(consulta: str) -> None:
    """R-21: falha de etapa SQL ou REGRA vira 500 ``ERRO_INTERNO``, com a exceção no log."""
    fonte = _cenario_ordem()
    fonte.falhar = consulta
    m = montar(fonte)
    resposta = _cliente(m).get(FILA, cabecalhos=DE_SELLER)
    conferir_erro_padronizado(resposta, CodigoErro.ERRO_INTERNO, 500)
    (evento,) = m.eventos("reativacao_etapa_falhou")
    assert evento.resultado == {"excecao": "RuntimeError"}


def test_sal_ausente_ou_igual_a_chave_dos_pseudonimos_responde_erro_interno() -> None:
    """GC-P6 e B4: sem sal, ou com o sal igual à ``PSEUDONIMO_CHAVE``, o Grupo_Controle falha
    fechado e a fila não sai sem ele (22.6)."""
    for cofre in ({}, {"REATIVACAO_SALT": "x" * 40, "PSEUDONIMO_CHAVE": "x" * 40}):
        m = montar(_cenario_ordem(), cofre=cofre)
        m.pipeline._grupo._cofre = CofreDoSal(m.pipeline._grupo._cofre)  # type: ignore[attr-defined]
        resposta = _cliente(m).get(FILA, cabecalhos=DE_SELLER)
        conferir_erro_padronizado(resposta, CodigoErro.ERRO_INTERNO, 500)
        (evento,) = m.eventos("reativacao_etapa_falhou")
        assert evento.resultado == {"excecao": "ErroGrupoControle"}
        assert "x" * 40 not in json.dumps([e.detalhes for e in m.repositorio_log.consultar()])


def test_sal_que_pseudonimizou_a_carga_e_recusado_sem_a_chave_no_cofre() -> None:
    """M1 e RAPI-P15: sem a ``PSEUDONIMO_CHAVE`` no Cofre, a primeira conferência não tem o que
    comparar. A segunda compara ``HMAC(sal, MENSAGEM_CHAVE_ID)[:12]`` com o ``chave_id`` da carga e
    recusa o sal que é a chave da carga. Com outro ``chave_id``, o mesmo sal passa."""
    sal = "sal-que-tambem-e-a-chave-da-carga-0123456789"
    for chave_da_carga, status in ((chave_id_da_chave(sal.encode("utf-8")), 500), (CHAVE_ID, 200)):
        m = montar(_cenario_ordem(), cofre={"REATIVACAO_SALT": sal})
        cofre = m.pipeline._grupo._cofre  # type: ignore[attr-defined]
        m.pipeline._grupo._cofre = CofreDoSal(cofre, lambda c=chave_da_carga: c)  # type: ignore[attr-defined]
        resposta = _cliente(m).get(FILA, cabecalhos=DE_SELLER)
        assert resposta.status == status, resposta.corpo
        if status == 500:
            conferir_erro_padronizado(resposta, CodigoErro.ERRO_INTERNO, 500)
            (evento,) = m.eventos("reativacao_etapa_falhou")
            assert evento.resultado == {"excecao": "ErroGrupoControle"}
        registro = json.dumps([asdict(e) for e in m.repositorio_log.consultar()], default=str)
        assert sal not in registro


def test_mensagem_do_chave_id_e_a_mesma_de_dados_pseudonimo() -> None:
    """A conferência do sal refaz o ``chave_id`` com a mensagem fixa do ADR-007."""
    assert MENSAGEM_CHAVE_ID == MENSAGEM_CHAVE_ID_DADOS
    sal = b"s" * 40
    conferir_sal_distinto(CofreAmbiente({"REATIVACAO_SALT": sal.decode()}), "REATIVACAO_SALT")
    with pytest.raises(ErroGrupoControle):
        conferir_sal_distinto(
            CofreAmbiente({"REATIVACAO_SALT": sal.decode()}),
            "REATIVACAO_SALT",
            chave_id_da_chave(sal),
        )


def test_seller_so_le_a_propria_carteira_e_administrador_informa_o_seller() -> None:
    """RBAC (Req 44.9, A13 do Mercado): outro seller dá 403; o Administrador sem ``seller_id``
    dá 400 e com ele lê a carteira."""
    m = montar(_cenario_ordem())
    c = _cliente(m)
    for caminho in (FILA, RESUMO, MENSAGENS + tratamento(2)):
        sep = "&" if "?" in caminho else "?"
        alheio = c.get(f"{caminho}{sep}seller_id={OUTRO}", cabecalhos=DE_SELLER)
        conferir_erro_padronizado(alheio, CodigoErro.ACESSO_NEGADO, 403)
        sem_seller = c.get(caminho, cabecalhos=ADMIN)
        corpo = conferir_erro_padronizado(sem_seller, CodigoErro.REQUISICAO_INVALIDA, 400)
        assert corpo["detalhes"][0]["motivo"] == "obrigatorio_para_administrador"
        conferir_erro_padronizado(c.get(caminho, cabecalhos={}), CodigoErro.NAO_AUTENTICADO, 401)
    assert _fila(c, f"?seller_id={SELLER}", ADMIN)["total"] == 5
    # Outro seller na própria carteira: a fonte falsa devolve a mesma, mas ele não assina.
    corpo = _fila(c, "", DE_OUTRO)
    assert corpo["seller_id"] == OUTRO and corpo["assinante"] is False


@dataclass
class FontePorCarteira(FonteFalsa):
    """``FonteFalsa`` com a carteira de cada seller: as demais consultas devolvem todos."""

    carteiras: Mapping[str, Sequence[str]] = field(default_factory=dict)

    def consultar(self, nome: str, parametros: Mapping[str, object]) -> list[dict[str, Any]]:
        if nome == "reativacao_carteira":
            self.consultas.append(nome)
            pseudos = self.carteiras.get(str(parametros["seller_id"]), ())
            return [{"cliente_pseudo": p} for p in pseudos]
        return super().consultar(nome, parametros)


def test_mensagem_de_cliente_de_outra_carteira_da_o_mesmo_404() -> None:
    """Regressão B6 (RAPI-P2, R-16): o seller assinante que pede a mensagem de um cliente da
    carteira de outro seller recebe o mesmo 404 de um cliente que não existe, sem Card e sem
    evento de preparo."""
    base = _cenario_ordem()
    fonte = FontePorCarteira(
        base.clientes,
        base.categorias,
        carteiras={SELLER: [tratamento(2)], OUTRO: [tratamento(0)]},
    )
    m = montar(fonte, assinantes=(SELLER, OUTRO))
    c = _cliente(m)
    propria = _fila(c, "", DE_OUTRO)
    assert propria["assinante"] is True
    assert [i["cliente_pseudo"] for i in propria["itens"]] == [tratamento(0)]
    alheio = c.get(MENSAGENS + tratamento(2), cabecalhos=DE_OUTRO)
    inexistente = c.get(MENSAGENS + tratamento(90), cabecalhos=DE_OUTRO)
    corpos = [
        conferir_erro_padronizado(r, CodigoErro.RECURSO_NAO_ENCONTRADO, 404)
        for r in (alheio, inexistente)
    ]
    assert [{k: v for k, v in b.items() if k != "correlacao"} for b in corpos] == [
        {k: v for k, v in corpos[1].items() if k != "correlacao"}
    ] * 2
    card_alheio, _ = identificador_da_mensagem(OUTRO, tratamento(2), REF)
    assert m.cards.obter(card_alheio) is None
    assert m.eventos("reativacao_mensagem_preparada") == []
    assert m.eventos("reativacao_mensagem_nao_preparada") == []
    assert c.get(MENSAGENS + tratamento(2), cabecalhos=DE_SELLER).status == 200


def test_texto_da_mensagem_nao_vai_ao_evento_de_preparo() -> None:
    """Regressão B6 (Req 22.11, R-16): nenhum campo do evento ``reativacao_mensagem_preparada``
    traz o texto da mensagem, nem inteiro nem a primeira frase."""
    m = montar(_cenario_ordem())
    card = _cliente(m).get(MENSAGENS + tratamento(2), cabecalhos=DE_SELLER).json()
    texto = card["corpo"]["mensagem"]["texto"]
    trecho = texto.split(".")[0]
    assert len(trecho) >= 20
    (preparada,) = m.eventos("reativacao_mensagem_preparada")
    registro = json.dumps(asdict(preparada), ensure_ascii=False, default=str)
    assert texto not in registro and trecho not in registro


def test_pseudonimo_fora_do_formato_dá_400_e_sem_servico_dá_500() -> None:
    m = montar(_cenario_ordem())
    resposta = _cliente(m).get(MENSAGENS + "cliente-qualquer", cabecalhos=DE_SELLER)
    conferir_erro_padronizado(resposta, CodigoErro.REQUISICAO_INVALIDA, 400)
    sem = _cliente(None)
    for caminho in (FILA, RESUMO, MENSAGENS + tratamento(2)):
        conferir_erro_padronizado(
            sem.get(caminho, cabecalhos=DE_SELLER), CodigoErro.ERRO_INTERNO, 500
        )


def test_nenhuma_data_atual_a_data_referencia_e_a_injetada() -> None:
    """A abertura da janela é relativa à Data_Referencia injetada, nunca ao relógio."""
    outra = date(2018, 9, 4)
    m = montar(_cenario_ordem(), referencia=lambda: outra)
    corpo = _fila(_cliente(m))
    assert corpo["data_referencia"] == outra.isoformat()
    primeiro = corpo["itens"][0]
    assert primeiro["abertura_janela"] == "2018-08-25"  # recência 20 a partir de 09-04: 08-15 + 10
    assert CATEGORIA == A


def test_coorte_insuficiente_baixa_a_confianca_do_card() -> None:
    """Req 18.10, 26.4 e RAPI-P9: coorte abaixo de ``limites.amostra_minima`` dá score 0,
    ``confianca = baixa`` e ``dados_insuficientes``, com a decisão ``cohort_insuficiente``."""
    fonte = FonteFalsa([Cliente(tratamento(0), A)], (Categoria(A, 10, 60, 29, 10),))
    card = _cliente(montar(fonte)).get(MENSAGENS + tratamento(0), cabecalhos=DE_SELLER).json()
    assert erros_de_esquema("esquema_card/card.json", card) == []
    assert (card["confianca"], card["n"], card["dados_insuficientes"]) == ("baixa", 29, True)
    assert card["corpo"]["segmento"]["score_propensao"] == 0.0
    assert card["decisoes"][1]["resultado"] == "cohort_insuficiente"
    normal = _cliente(montar(_cenario_ordem())).get(MENSAGENS + tratamento(2), cabecalhos=DE_SELLER)
    assert (normal.json()["confianca"], normal.json()["dados_insuficientes"]) == ("media", False)


def test_decisao_do_limite_mensal_no_card_com_o_estado_gravado() -> None:
    """Req 48.3: com o limite atingido pelo próprio Card (estado gravado), a decisão
    ``limite_mensal`` mostra a contagem do mês contra ``frequencia_mensal_max``."""
    m = montar(_cenario_ordem())
    card_id, _ = identificador_da_mensagem(SELLER, tratamento(2), REF)
    m.mensagens[card_id] = {"card_id": card_id, "estado": "aprovada", "texto_aprovado": None}
    m.contador.registradas.append(MensagemReativacao(tratamento(2), "aprovada", REF))
    card = _cliente(m).get(MENSAGENS + tratamento(2), cabecalhos=DE_SELLER).json()
    assert card["decisoes"][3] == {
        "regra": "limite_mensal",
        "valor": 1,
        "limiar": 1,
        "resultado": "ja_enviado_no_mes",
    }
    livre = _cliente(montar(_cenario_ordem())).get(MENSAGENS + tratamento(2), cabecalhos=DE_SELLER)
    assert livre.json()["decisoes"][3]["resultado"] == "abaixo_do_limite"
