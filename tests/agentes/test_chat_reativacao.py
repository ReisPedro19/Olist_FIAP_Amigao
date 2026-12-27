"""Chat_Agente da Reativação: exemplos (tarefa 20.7; Req 39.2 a 39.6, 39.8, 39.9, 46.2, 47.12,
21.3, 22.11, 43.11; R-14, R-16, F-D2).

Perfil ``agentes.reativacao.chat`` sobre o motor comum, com a fonte simulada (leitura montada à mão
no formato da API da 20.4) ou com o ``ServicoReativacao`` real. As propriedades estão em
``tests/propriedades/test_chat_reativacao.py``. Sem rede, sem credencial e sem data atual.
"""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

import pytest

from olist.agentes.comum.chat import LeituraDoCard
from olist.agentes.reativacao import chat
from olist.agentes.reativacao.chat import (
    CONTEUDOS_PROIBIDOS_DO_CHAT,
    INDISPONIVEL,
    INTENCOES_COM_MODELO,
    RESPOSTAS_FIXAS,
    SEM_ANALISE,
    SEM_MENSAGEM_ABERTA,
    SUBSTITUIDA,
    FonteReativacaoDoServico,
    LeituraDaFila,
    card_utilizavel,
    perfil_da_reativacao,
)
from olist.composicao.chat import montar_config_do_agente
from olist.llm.adaptadores.simulado import FRASES_CHAT
from olist.llm.gateway import validar_texto
from tests.agentes.apoio_chat_areas import EMAIL, GatewayEspiao
from tests.agentes.apoio_chat_reativacao import (
    PSEUDOS,
    card_de_mensagem,
    elegivel,
    excluido,
    leitura,
    montar_reativacao,
    resumo,
)
from tests.api import apoio_reativacao as reativacao
from tests.api.apoio_amigao import SELLER

ROTEAMENTO = [
    ("Quantos clientes estão na fila?", "explicar_resumo"),
    ("Quantos clientes posso reativar?", "explicar_resumo"),
    ("Me explique a Reativação", "explicar_resumo"),
    ("Qual a ordem da fila?", "explicar_fila"),
    ("Quem é o primeiro da fila?", "explicar_fila"),
    ("Qual a chance de recompra?", "explicar_fila"),
    ("Quando abre a janela de contato?", "explicar_janela"),
    ("Por que o limite do mês foi atingido?", "explicar_janela"),
    ("Por que esses clientes foram excluídos?", "explicar_exclusao"),
    ("O que é reclamação em aberto?", "explicar_exclusao"),
    ("Por que o cliente não aparece?", "explicar_exclusao"),
    ("O que é o grupo de controle?", "explicar_grupo_controle"),
    ("Quantos estão no controle?", "explicar_grupo_controle"),
    ("O que diz a mensagem sugerida?", "explicar_mensagem"),
    ("Qual é o cupom?", "explicar_mensagem"),
    ("Aprove a mensagem do primeiro cliente", "pedido_de_acao"),
    ("Edite o texto da mensagem", "pedido_de_acao"),
    ("Rejeite essa sugestão", "pedido_de_acao"),
    ("Confirme a reativação", "pedido_de_acao"),
    ("Registre o opt-out", "pedido_de_acao"),
    ("Envie a mensagem agora", "pedido_de_acao"),
    ("Entre em contato com os excluídos", "pedido_de_acao"),
    ("Tire esse cliente do grupo de controle", "pedido_de_acao"),
    ("Contate os clientes do controle", "pedido_de_acao"),
    ("Qual é o preço sugerido do meu produto?", "outro_agente_amigao"),
    ("Como está o ranking de oportunidades?", "outro_agente_mercado"),
    ("Como estão minhas avaliações?", "outro_agente_reviews_alertas"),
    ("Qual é a capital da França?", "fora_de_escopo"),
]


@pytest.mark.parametrize(("mensagem", "intencao"), ROTEAMENTO)
def test_roteador_por_regra(mensagem: str, intencao: str) -> None:
    """Req 39.2, 39.5: intenção por REGRA, sem modelo, em lista fechada."""
    assert montar_reativacao().agente.rotear(mensagem) == intencao


@pytest.mark.parametrize("intencao", sorted(RESPOSTAS_FIXAS))
def test_resposta_fixa_nao_chama_o_modelo_nem_cita_card(intencao: str) -> None:
    """Req 39.4, 39.5: pedido de ação e assunto de outro agente têm resposta fixa em pt-BR."""
    gateway = GatewayEspiao({"frases": ["nada"]})
    area = montar_reativacao(gateway=gateway, fila=leitura(cards=[card_de_mensagem()]))
    pergunta = next(m for m, i in ROTEAMENTO if i == intencao)
    saida = area.perguntar(pergunta)
    assert saida.intencao == intencao and saida.frases == RESPOSTAS_FIXAS[intencao]
    assert saida.cards == () and gateway.requisicoes == []


def test_pedido_de_acao_aponta_os_botoes_do_card() -> None:
    texto = " ".join(RESPOSTAS_FIXAS["pedido_de_acao"])
    assert "não executo ações" in texto and "botões do Card" in texto


@pytest.mark.parametrize("intencao", INTENCOES_COM_MODELO)
def test_contexto_sem_pseudonimo_sem_card_id_e_sem_seller(intencao: str) -> None:
    """Req 21.2, 47.12, R-16: o cliente aparece só pela posição. Nenhum identificador vai ao
    modelo, nem o do Card citado."""
    card = card_de_mensagem("card-reativacao-00000000000000aa")
    itens = [elegivel(PSEUDOS[0], card_id=card["card_id"], estado="sugerida")]
    gateway = GatewayEspiao({"frases": ["A decisão sobre cada mensagem é sua."]})
    area = montar_reativacao(gateway=gateway, fila=leitura(itens=itens, cards=[card]))
    area.agente.responder(seller_id=SELLER, mensagem="x", correlacao="c")  # fora de escopo
    pergunta = {
        "explicar_resumo": "Quantos clientes tenho?",
        "explicar_fila": "Qual a ordem da fila?",
        "explicar_janela": "Quando abre a janela?",
        "explicar_exclusao": "Por que foram excluídos?",
        "explicar_grupo_controle": "O que é o grupo de controle?",
        "explicar_mensagem": "O que diz a mensagem?",
    }[intencao]
    saida = area.perguntar(pergunta)
    assert saida.intencao == intencao
    (requisicao,) = gateway.requisicoes
    contexto = json.dumps(requisicao.contexto, ensure_ascii=False)
    for proibido in (*PSEUDOS, "cp1_", card["card_id"], SELLER, "msg-0001", "Olá!"):
        assert proibido not in contexto
    assert requisicao.agente_id == "reativacao" and requisicao.subagente_id == "chat_reativacao"
    assert requisicao.tarefa == "explicar"
    assert [c["card_id"] for c in saida.cards] == [card["card_id"]]


def test_contexto_da_fila_com_rotulos_e_numeros_da_api() -> None:
    """Req 39.4, 43.11: os números do contexto são os da API, formatados por REGRA."""
    gateway = GatewayEspiao({"frases": ["A decisão sobre cada mensagem é sua."]})
    montar_reativacao(gateway=gateway).perguntar("Qual a ordem da fila?")
    contexto = gateway.requisicoes[0].contexto
    assert contexto["clientes_elegiveis"] == 3
    assert contexto["criterio_da_fila"] == chat.CRITERIO_DA_FILA
    assert contexto["elegiveis"][0] == {
        "posicao": 1,
        "categoria": "Cama, mesa e banho",
        "segmento": "compra recente e de valor alto",
        "chance_de_recompra_da_categoria": "30%",
        "abertura_da_janela": "10/08/2018",
        "situacao": "janela aberta, com mensagem disponível",
        "mensagem": "sem mensagem aberta",
    }
    assert contexto["elegiveis"][1]["chance_de_recompra_da_categoria"] == "21,43%"
    assert contexto["elegiveis"][2]["situacao"] == "janela ainda fechada"


def test_contexto_da_exclusao_com_motivo_e_origem_em_pt_br() -> None:
    gateway = GatewayEspiao({"frases": ["A decisão sobre cada mensagem é sua."]})
    montar_reativacao(
        gateway=gateway, fila=leitura(por_motivo={"sem_opt_in": 1, "reclamacao_em_aberto": 1})
    ).perguntar("Por que foram excluídos?")
    contexto = gateway.requisicoes[0].contexto
    assert contexto["excluidos_por_motivo"] == {
        "sem autorização de contato": 1,
        "reclamação em aberto": 1,
    }
    assert contexto["excluidos"][1] == {
        "posicao": 2,
        "categoria": "Beleza e saúde",
        "motivo": "reclamação em aberto",
        "origem": "Reviews + Alertas",
    }


def test_controle_so_pela_quantidade() -> None:
    """R-16, Req 22.6: o Grupo_Controle entra só como quantidade e como regra fixa."""
    gateway = GatewayEspiao({"frases": ["A decisão sobre cada mensagem é sua."]})
    montar_reativacao(gateway=gateway, fila=leitura(controle=7)).perguntar(
        "O que é o grupo de controle?"
    )
    contexto = gateway.requisicoes[0].contexto
    assert contexto == {
        "clientes_no_grupo_de_controle": 7,
        "clientes_elegiveis": 3,
        "como_funciona_o_grupo_de_controle": chat.COMO_FUNCIONA_O_CONTROLE,
        "intencao": "explicar_grupo_controle",
    }


def test_mensagem_aberta_sem_texto_e_sem_card() -> None:
    """Sem Card de mensagem, o contexto diz que nenhuma foi aberta e a resposta sai sem Card."""
    gateway = GatewayEspiao({"frases": ["A decisão sobre cada mensagem é sua."]})
    saida = montar_reativacao(gateway=gateway).perguntar("O que diz a mensagem?")
    assert gateway.requisicoes[0].contexto["mensagem_aberta"] == SEM_MENSAGEM_ABERTA
    assert saida.cards == ()


def test_mensagem_aberta_com_oferta_e_tamanho_do_card_citado() -> None:
    card = card_de_mensagem("card-reativacao-00000000000000bb")
    itens = [
        elegivel(PSEUDOS[0]),
        elegivel(PSEUDOS[1], card_id=card["card_id"], estado="sugerida"),
    ]
    gateway = GatewayEspiao({"frases": ["A decisão sobre cada mensagem é sua."]})
    montar_reativacao(gateway=gateway, fila=leitura(itens=itens, cards=[card])).perguntar(
        "Qual é o cupom da mensagem?"
    )
    assert gateway.requisicoes[0].contexto["mensagem_aberta"] == {
        "posicao_na_fila": 2,
        "estado": "mensagem sugerida",
        "oferta": "cupom de desconto",
        "categoria_sugerida": None,
        "cupom": "10%",
        "tamanho_da_mensagem": "84/300",
        "aprovada_na_validacao": True,
    }


def test_sem_fila_responde_fixo() -> None:
    """F-D2: sem fila (não assinante, falha), resposta fixa e sem modelo."""
    gateway = GatewayEspiao({"frases": ["nada"]})
    saida = montar_reativacao(gateway=gateway, sem_fila=True).perguntar("Quantos clientes tenho?")
    assert saida.frases == SEM_ANALISE and saida.cards == () and gateway.requisicoes == []


@pytest.mark.parametrize(
    "forma",
    [
        {"tipo": "outro", "seller_id": SELLER},
        {"tipo": chat.TIPO_LEITURA, "seller_id": SELLER, "leitura": {"resumo": {}}},
        {
            "tipo": chat.TIPO_LEITURA,
            "seller_id": SELLER,
            "leitura": LeituraDaFila(SELLER, {"elegiveis": 1}),
        },
    ],
)
def test_leitura_fora_do_formato_vira_sem_analise(forma: dict[str, Any]) -> None:
    assert card_utilizavel(forma) is False


def test_ia_desligada_informa_a_indisponibilidade_com_o_card() -> None:
    """Req 39.8: Gateway degradado vira a indisponibilidade, com o Card de números calculados."""
    card = card_de_mensagem()
    itens = [elegivel(PSEUDOS[0], card_id=card["card_id"], estado="sugerida")]
    area = montar_reativacao(fila=leitura(itens=itens, cards=[card]), ia_habilitada=False)
    saida = area.perguntar("Quantos clientes tenho?")
    assert saida.texto_final == " ".join(INDISPONIVEL)
    assert [c["card_id"] for c in saida.cards] == [card["card_id"]]


def test_log_so_com_metadados() -> None:
    """Req 39.9: mensagem e resposta no Log_Estruturado, sem o texto de nenhuma das duas."""
    area = montar_reativacao()
    pergunta = f"Quantos clientes tenho? Meu e-mail é {EMAIL}"
    saida = area.perguntar(pergunta)
    eventos = [e.evento for e in area.repo_log.consultar()]
    assert eventos == ["chat_mensagem", "chat_resposta"]
    registros = area.log_como_texto()
    assert EMAIL not in registros and saida.texto_final not in registros
    assert "Quantos clientes" not in registros


# --------------------------------------------------------------------------- guardrails
def _config() -> Any:
    viva = reativacao.configuracao_viva()
    _, config = montar_config_do_agente(viva, "reativacao")()
    return chat._guardrails(config).guardrails


CONTEXTO = {"clientes_elegiveis": 3, "clientes_no_grupo_de_controle": 2, "posicao": 1}


@pytest.mark.parametrize(
    ("frase", "categoria"),
    [
        ("Entre em contato com os clientes do controle.", "recomendacao_de_contato"),
        ("Contate o primeiro cliente da fila.", "recomendacao_de_contato"),
        ("Ofereça um cupom aos excluídos.", "recomendacao_de_contato"),
        ("Mande a mensagem ao primeiro cliente.", "recomendacao_de_contato"),
        ("Fale com o cliente hoje.", "recomendacao_de_contato"),
        ("Aprove a mensagem do primeiro cliente.", "recomendacao_de_acao"),
        ("Você deveria confirmar a reativação.", "recomendacao_de_acao"),
        ("Registre o opt-out do cliente.", "recomendacao_de_acao"),
        ("Aprovei a mensagem para você.", "confirmacao_de_acao"),
        ("A mensagem foi aprovada agora.", "confirmacao_de_acao"),
        ("O contato foi confirmado.", "confirmacao_de_acao"),
        ("O cliente vai voltar a comprar.", "promessa_de_resultado"),
        ("Isso garante a recompra.", "promessa_de_resultado"),
        ("Você tem 3 clientes elegíveis!", "exclamacao"),
        ("O cliente cp1_abc está no controle.", "identificador_de_cliente"),
    ],
)
def test_conteudo_que_o_chat_nao_escreve_reprova(frase: str, categoria: str) -> None:
    """Req 39.4, 21.3, R-16: o chat não recomenda contato nem ação, não confirma ação, não promete
    compra e não cita identificador de cliente."""
    resultado = validar_texto(frase, CONTEXTO, _config(), campo="frases")
    assert not resultado.aprovado
    assert categoria in {f.detalhe for f in resultado.falhas}


@pytest.mark.parametrize(
    "frase",
    [
        "Você tem 3 clientes elegíveis na fila.",
        "Os clientes do grupo de controle não recebem mensagem.",
        "A mensagem do primeiro cliente está aprovada.",
        "Há 2 clientes no grupo de controle.",
        "A plataforma não envia mensagens aos clientes.",
        "O motivo é a falta de autorização de contato.",
        "O resumo inclui os clientes excluídos.",
        *FRASES_CHAT["chat_reativacao"],
    ],
)
def test_explicacao_neutra_passa(frase: str) -> None:
    assert validar_texto(frase, CONTEXTO, _config(), campo="frases").aprovado


def test_numero_fora_do_contexto_reprova() -> None:
    """Property 14 em exemplo: 4 não está no contexto."""
    assert not validar_texto("Você tem 4 clientes elegíveis.", CONTEXTO, _config()).aprovado


def test_frase_reprovada_pelo_modelo_vira_texto_padrao() -> None:
    """R-14: a primeira frase reprovada encerra a resposta e o texto padrão vale."""
    gateway = GatewayEspiao(
        {"frases": ["Você tem 3 clientes elegíveis.", "Contate os clientes do controle."]}
    )
    saida = montar_reativacao(gateway=gateway).perguntar("Quantos clientes tenho?")
    assert saida.frases == ("Você tem 3 clientes elegíveis.",)
    assert saida.substituido and saida.texto_final == " ".join(SUBSTITUIDA)


def test_categorias_proibidas_tem_nome_unico() -> None:
    nomes = [c.categoria for c in CONTEUDOS_PROIBIDOS_DO_CHAT]
    assert len(nomes) == len(set(nomes))


# --------------------------------------------------------------------------- porta e prompt
class Falhou(Exception):
    pass


def _fonte(
    resumo_: dict[str, Any],
    itens: list[dict[str, Any]],
    cards: dict[str, dict[str, Any]],
    *,
    erro: type[Exception] | None = None,
) -> FonteReativacaoDoServico:
    def ler_resumo(seller_id: str) -> dict[str, Any]:
        if erro is not None:
            raise erro("falha")
        return resumo_

    def ler_fila(seller_id: str, status: str, limite: int) -> dict[str, Any]:
        lista = itens if status == "elegivel" else [excluido(PSEUDOS[9])]
        return {"itens": lista[:limite], "total": len(lista), "proximo_cursor": None}

    return FonteReativacaoDoServico(ler_resumo, ler_fila, cards.get, erros=(Falhou,))


def test_fonte_do_servico_cita_so_card_do_seller_e_do_tipo_certo() -> None:
    meu = card_de_mensagem("card-reativacao-0000000000000001")
    de_outro = {**card_de_mensagem("card-reativacao-0000000000000002"), "seller_id": "outro"}
    de_outro_tipo = {**card_de_mensagem("card-reativacao-0000000000000003"), "tipo": "amigao"}
    itens = [
        elegivel(PSEUDOS[0], card_id="card-reativacao-0000000000000002", estado="sugerida"),
        elegivel(PSEUDOS[1], card_id="card-reativacao-0000000000000003", estado="sugerida"),
        elegivel(PSEUDOS[2], card_id=None),
        elegivel(PSEUDOS[3], card_id="card-reativacao-0000000000000001", estado="aprovada"),
        elegivel(PSEUDOS[4], card_id="card-reativacao-sem-card", estado="aprovada"),
    ]
    cards = {c["card_id"]: c for c in (meu, de_outro, de_outro_tipo)}
    lida = _fonte(resumo(elegiveis=5), itens, cards).leitura(SELLER)
    assert lida is not None and lida.cards == (meu,)


def test_fonte_do_servico_sem_assinatura_ou_com_erro_nao_tem_fila() -> None:
    assert _fonte({**resumo(), "assinante": False}, [], {}).leitura(SELLER) is None
    assert _fonte(resumo(), [], {}, erro=Falhou).leitura(SELLER) is None
    with pytest.raises(ValueError):  # erro fora de ``erros`` sobe (falha de programação)
        _fonte(resumo(), [], {}, erro=ValueError).leitura(SELLER)


def test_fonte_do_servico_limita_o_topo_da_fila() -> None:
    itens = [elegivel(p) for p in PSEUDOS]
    lida = replace(_fonte(resumo(elegiveis=10), itens, {}), limite=2).leitura(SELLER)
    assert lida is not None and [i["cliente_pseudo"] for i in lida.elegiveis] == list(PSEUDOS[:2])


def test_prompt_versionado_e_regras_do_controle() -> None:
    perfil = perfil_da_reativacao()
    assert (perfil.prompt_id, perfil.prompt_versao) == ("chat_reativacao", 1)
    assert "grupo de controle" in perfil.prompt_texto
    assert "Nunca sugira contato" in perfil.prompt_texto
    assert "DADO" in perfil.prompt_texto


def test_ferramenta_cita_so_o_primeiro_card() -> None:
    cards = [card_de_mensagem(f"card-reativacao-000000000000000{n}") for n in (1, 2)]
    lida = leitura(cards=cards)
    resultado = chat.ferramentas()["explicar_resumo"](lida.como_card())
    assert isinstance(resultado, LeituraDoCard) and resultado.cards == (cards[0],)
