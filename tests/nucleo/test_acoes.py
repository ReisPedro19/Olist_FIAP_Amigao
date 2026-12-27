"""Serviço de Ações sem HTTP (tarefa 10.5; R-15; Req 2.5, 2.6, 2.9, 22.2, 22.13, 23.5, 38.7).

Exemplos que fixam cada garantia do Serviço. As Properties F2 a F5 (100 iterações ou mais) estão em
``tests/propriedades/test_ciclo_de_vida.py`` (tarefa fe 4.5). Sem rede, sem credenciais e sem
data atual.
"""

from __future__ import annotations

import copy
import json
import threading
from collections.abc import Mapping
from typing import Any

import pytest

from olist.nucleo.acoes import (
    CodigoErroAcao,
    ContextoEfeito,
    ErroAcao,
    PedidoAcao,
    ResultadoEfeito,
    ResultadoValidacaoTexto,
)
from olist.nucleo.estados_card import PayloadAcao
from tests.nucleo.apoio_acoes import (
    AMIGAO,
    AMIGAO_INVALIDO,
    AMIGAO_SEM_PRECO,
    EMAIL,
    EXEMPLOS,
    INSTANTE,
    MERCADO,
    RASCUNHO_NOVO,
    REATIVACAO,
    REVIEW,
    REVIEW_ESCALADO,
    SELLER,
    TEXTO_BOM,
    USUARIO,
    UUIDS,
    Montagem,
    exemplo,
    montar,
)

CORRELACAO = "c-teste-0001"


def pedido(
    tipo: str,
    card_id: str,
    *,
    n: int = 0,
    versao: int = 3,
    texto: str | None = None,
    preco: str | None = None,
    usuario: str = USUARIO,
    seller: str = SELLER,
) -> PedidoAcao:
    return PedidoAcao(
        id_acao=UUIDS[n],
        tipo=tipo,
        card_id=card_id,
        versao_card=versao,
        payload=PayloadAcao(texto_editado=texto, preco=preco),
        usuario_id=usuario,
        seller_id=seller,
        correlacao=CORRELACAO,
    )


def recusa(m: Montagem, p: PedidoAcao) -> ErroAcao:
    with pytest.raises(ErroAcao) as erro:
        m.servico.registrar(p)
    return erro.value


# --------------------------------------------------------------------------- ação aceita


def test_acao_aceita_sobe_a_versao_grava_o_card_e_publica_o_evento() -> None:
    m = montar()
    resposta = m.servico.registrar(pedido("ignorar_recomendacao", AMIGAO))

    assert resposta["aceita"] is True
    assert resposta["id_acao"] == UUIDS[0]
    assert resposta["validacao"] == {"valida": True, "checks": []}
    assert resposta["card"]["versao_card"] == 4
    assert resposta["card"]["estado"] == "decidido"
    assert m.card(AMIGAO) == resposta["card"]
    assert [c["versao_card"] for c in m.publicador.publicados] == [4]
    assert "rascunho_cadastro" not in resposta


def test_o_card_novo_so_admite_o_feedback_e_recusa_outra_decisao() -> None:
    m = montar()
    novo = m.servico.registrar(pedido("ignorar_recomendacao", AMIGAO))["card"]
    assert novo["acoes_permitidas"] == ["feedback_util", "feedback_nao_util"]

    erro = recusa(m, pedido("ajustar_preco", AMIGAO, n=1, versao=4, preco="10.00"))
    assert erro.codigo is CodigoErroAcao.ACAO_NAO_PERMITIDA


def test_ajustar_preco_guarda_o_preco_no_card_e_no_log_sem_aplicar_nada() -> None:
    m = montar()
    resposta = m.servico.registrar(pedido("ajustar_preco", AMIGAO, preco="92.50"))

    assert resposta["card"]["corpo"]["decisao"] == {"acao": "ajustar_preco", "preco_final": "92.50"}
    assert m.entradas()[0].acao["preco"] == "92.50"


def test_seguir_devolve_o_rascunho_de_cadastro_do_efeito_do_agente() -> None:
    cadastro = {"tipo": "seguir", "campos": ["categoria"]}

    def efeito(contexto: ContextoEfeito) -> ResultadoEfeito:
        assert contexto.card["card_id"] == MERCADO
        return ResultadoEfeito(rascunho_cadastro=cadastro)

    m = montar(efeitos={"seguir": efeito})
    resposta = m.servico.registrar(pedido("seguir", MERCADO))

    assert resposta["rascunho_cadastro"] == cadastro
    assert resposta["card"]["estado"] == "seguida"


def test_seguir_sem_efeito_instalado_devolve_rascunho_cadastro_nulo() -> None:
    m = montar()
    assert m.servico.registrar(pedido("seguir", MERCADO))["rascunho_cadastro"] is None


def test_gerar_rascunho_usa_o_rascunho_do_efeito() -> None:
    card = exemplo(REVIEW)
    card["corpo"]["rascunho"]["status"] = "rejeitado"
    card["acoes_permitidas"] = ["gerar_rascunho", "escalar", "registrar_pedido_opt_out"]
    card["acoes_permitidas"] += ["feedback_util", "feedback_nao_util"]
    m = montar(
        cards=[card],
        efeitos={"gerar_rascunho": lambda _c: ResultadoEfeito(rascunho=RASCUNHO_NOVO)},
    )
    resposta = m.servico.registrar(pedido("gerar_rascunho", REVIEW))

    assert resposta["card"]["corpo"]["rascunho"]["rascunho_id"] == "rasc-0002"
    assert resposta["card"]["estado"] == "em_tratamento"


def test_gerar_rascunho_sem_efeito_falha_fechada_e_nao_muda_o_card() -> None:
    card = exemplo(REVIEW)
    card["corpo"]["rascunho"]["status"] = "rejeitado"
    card["acoes_permitidas"] = ["gerar_rascunho", "escalar", "registrar_pedido_opt_out"]
    card["acoes_permitidas"] += ["feedback_util", "feedback_nao_util"]
    m = montar(cards=[card])

    assert recusa(m, pedido("gerar_rascunho", REVIEW)).codigo is CodigoErroAcao.ERRO_INTERNO
    assert m.card(REVIEW)["versao_card"] == 3
    assert m.publicador.publicados == []


def test_efeito_que_falha_nao_muda_o_card_nem_consome_o_id_acao() -> None:
    estado = {"falhar": True}

    def efeito(_contexto: ContextoEfeito) -> ResultadoEfeito:
        if estado["falhar"]:
            raise RuntimeError("falha do agente")
        return ResultadoEfeito()

    m = montar(efeitos={"registrar_pedido_opt_out": efeito})
    with pytest.raises(RuntimeError):
        m.servico.registrar(pedido("registrar_pedido_opt_out", REVIEW))
    assert m.card(REVIEW)["versao_card"] == 3 and len(m.acoes) == 0 and m.entradas() == []

    estado["falhar"] = False
    resposta = m.servico.registrar(pedido("registrar_pedido_opt_out", REVIEW))
    assert resposta["card"]["versao_card"] == 4
    assert resposta["card"]["corpo"]["contato"] == {"opt_in": False, "bloqueio": "opt_out"}


# --------------------------------------------------------------------------- idempotência (F3)


def test_mesmo_id_acao_e_mesmo_corpo_devolve_a_mesma_resposta_sem_repetir_efeito() -> None:
    m = montar()
    primeira = m.servico.registrar(pedido("ignorar_recomendacao", AMIGAO))
    segunda = m.servico.registrar(pedido("ignorar_recomendacao", AMIGAO))

    assert segunda == primeira
    assert m.card(AMIGAO)["versao_card"] == 4
    assert len(m.entradas()) == 1
    assert len(m.publicador.publicados) == 1


def test_reenvio_com_a_versao_antiga_depois_de_o_card_avancar_devolve_o_guardado() -> None:
    m = montar()
    primeira = m.servico.registrar(pedido("ignorar_recomendacao", AMIGAO))
    m.servico.registrar(pedido("feedback_util", AMIGAO, n=1, versao=4))

    reenvio = m.servico.registrar(pedido("ignorar_recomendacao", AMIGAO, versao=3))
    assert reenvio == primeira


def test_resposta_devolvida_e_uma_copia_e_nao_deixa_alterar_o_guardado() -> None:
    m = montar()
    primeira = m.servico.registrar(pedido("ignorar_recomendacao", AMIGAO))
    primeira["card"]["estado"] = "adulterado"

    assert m.servico.registrar(pedido("ignorar_recomendacao", AMIGAO))["card"]["estado"] == (
        "decidido"
    )


@pytest.mark.parametrize(
    "outro",
    [
        pedido("ajustar_preco", AMIGAO, preco="10.00"),
        pedido("ignorar_recomendacao", AMIGAO_SEM_PRECO),
    ],
)
def test_mesmo_id_acao_com_outro_conteudo_e_id_acao_reutilizado(outro: PedidoAcao) -> None:
    m = montar()
    m.servico.registrar(pedido("ignorar_recomendacao", AMIGAO))

    erro = recusa(m, outro)
    assert erro.codigo is CodigoErroAcao.ACAO_NAO_PERMITIDA
    assert erro.detalhes == ({"campo": "id_acao", "motivo": "id_acao_reutilizado"},)
    assert m.card(AMIGAO_SEM_PRECO)["versao_card"] == 3
    assert len(m.entradas()) == 1


def test_mesmo_id_acao_com_outro_texto_editado_e_id_acao_reutilizado() -> None:
    m = montar()
    m.servico.registrar(pedido("editar", REVIEW, texto=TEXTO_BOM))

    erro = recusa(m, pedido("editar", REVIEW, texto=TEXTO_BOM + " Obrigado."))
    assert erro.detalhes[0]["motivo"] == "id_acao_reutilizado"


def test_id_acao_e_por_usuario() -> None:
    m = montar()
    m.servico.registrar(pedido("ignorar_recomendacao", AMIGAO))
    # Outro usuário do mesmo seller usa o mesmo UUID: não é reenvio, e o Card já avançou.
    erro = recusa(m, pedido("ignorar_recomendacao", AMIGAO, usuario="seller:outro"))
    assert erro.codigo is CodigoErroAcao.CONFLITO_VERSAO


def test_erro_nao_consome_o_id_acao() -> None:
    m = montar()
    erro = recusa(m, pedido("aprovar", AMIGAO))
    assert erro.codigo is CodigoErroAcao.ACAO_NAO_PERMITIDA

    resposta = m.servico.registrar(pedido("ignorar_recomendacao", AMIGAO))
    assert resposta["aceita"] is True


# --------------------------------------------------------------------------- versão (F4)


def test_versao_desatualizada_da_conflito_com_o_card_atual_e_nada_muda() -> None:
    m = montar()
    erro = recusa(m, pedido("ignorar_recomendacao", AMIGAO, versao=2))

    assert erro.codigo is CodigoErroAcao.CONFLITO_VERSAO
    assert erro.detalhes[0]["campo"] == "versao_card"
    assert erro.detalhes[0]["motivo"] == "versao_desatualizada"
    assert erro.detalhes[0]["card_atual"] == exemplo(AMIGAO)
    assert m.card(AMIGAO) == exemplo(AMIGAO)
    assert m.entradas() == [] and m.publicador.publicados == []


def test_versao_a_frente_do_card_tambem_e_conflito() -> None:
    m = montar()
    assert recusa(m, pedido("feedback_util", AMIGAO, versao=9)).codigo is (
        CodigoErroAcao.CONFLITO_VERSAO
    )


def test_duas_acoes_com_a_mesma_versao_so_uma_vence() -> None:
    m = montar()
    resultados: list[str] = []
    largada = threading.Barrier(8)

    def agir(n: int) -> None:
        largada.wait()
        try:
            m.servico.registrar(pedido("ignorar_recomendacao", AMIGAO, n=n))
            resultados.append("ok")
        except ErroAcao as erro:
            resultados.append(erro.codigo.value)

    fios = [threading.Thread(target=agir, args=(n,)) for n in range(8)]
    for fio in fios:
        fio.start()
    for fio in fios:
        fio.join()

    assert resultados.count("ok") == 1
    assert resultados.count("CONFLITO_VERSAO") == 7
    assert m.card(AMIGAO)["versao_card"] == 4
    assert len(m.entradas()) == 1 and len(m.publicador.publicados) == 1


def test_o_mesmo_id_acao_em_paralelo_aplica_uma_vez_e_todos_recebem_a_mesma_resposta() -> None:
    m = montar()
    respostas: list[dict[str, Any]] = []
    largada = threading.Barrier(6)

    def agir() -> None:
        largada.wait()
        respostas.append(m.servico.registrar(pedido("ignorar_recomendacao", AMIGAO)))

    fios = [threading.Thread(target=agir) for _ in range(6)]
    for fio in fios:
        fio.start()
    for fio in fios:
        fio.join()

    assert len(respostas) == 6 and all(r == respostas[0] for r in respostas)
    assert m.card(AMIGAO)["versao_card"] == 4
    assert len(m.entradas()) == 1


# --------------------------------------------------------------------------- ciclo de vida (F2)


@pytest.mark.parametrize(
    ("card_id", "tipo"),
    [
        (AMIGAO, "aprovar"),
        (AMIGAO, "seguir"),
        (AMIGAO_SEM_PRECO, "aplicar_preco_sugerido"),
        (AMIGAO_INVALIDO, "ajustar_preco"),
        (REVIEW, "gerar_rascunho"),
        (REVIEW_ESCALADO, "aprovar"),
        (MERCADO, "aprovar"),
        (REATIVACAO, "confirmar_reativacao"),
    ],
)
def test_acao_fora_de_acoes_permitidas_da_422_e_nunca_altera_o_card(
    card_id: str, tipo: str
) -> None:
    m = montar()
    erro = recusa(m, pedido(tipo, card_id, preco="10.00" if tipo == "ajustar_preco" else None))

    assert erro.codigo is CodigoErroAcao.ACAO_NAO_PERMITIDA
    assert erro.detalhes == ({"campo": "tipo", "motivo": "fora_de_acoes_permitidas"},)
    assert m.card(card_id) == exemplo(card_id)
    assert m.entradas() == [] and m.publicador.publicados == []
    assert len(m.acoes) == 0


def test_o_servico_recalcula_as_acoes_permitidas_e_nao_confia_no_campo_do_card() -> None:
    card = exemplo(AMIGAO_INVALIDO)
    card["acoes_permitidas"] = ["ajustar_preco", "feedback_util", "feedback_nao_util"]
    m = montar(cards=[card])

    erro = recusa(m, pedido("ajustar_preco", AMIGAO_INVALIDO, preco="10.00"))
    assert erro.codigo is CodigoErroAcao.ACAO_NAO_PERMITIDA


def test_card_com_bloqueio_nao_aceita_aprovar() -> None:
    m = montar(efeitos={"registrar_pedido_opt_out": lambda _c: ResultadoEfeito()})
    resposta = m.servico.registrar(pedido("registrar_pedido_opt_out", REVIEW))
    assert "aprovar" not in resposta["card"]["acoes_permitidas"]

    erro = recusa(m, pedido("aprovar", REVIEW, n=1, versao=4))
    assert erro.codigo is CodigoErroAcao.ACAO_NAO_PERMITIDA


def test_card_do_ciclo_inteiro_do_review_e_da_reativacao() -> None:
    m = montar()
    m.servico.registrar(pedido("aprovar", REVIEW))
    assert m.card(REVIEW)["estado"] == "resolvido"
    assert recusa(m, pedido("escalar", REVIEW, n=1, versao=4)).codigo is (
        CodigoErroAcao.ACAO_NAO_PERMITIDA
    )

    m.servico.registrar(pedido("aprovar", REATIVACAO, n=2))
    m.servico.registrar(pedido("confirmar_reativacao", REATIVACAO, n=3, versao=4))
    assert m.card(REATIVACAO)["estado"] == "contato_confirmado"
    assert m.card(REATIVACAO)["versao_card"] == 5


def test_nenhuma_acao_de_envio_ou_lote_existe_entre_as_aceitas() -> None:
    m = montar()
    for tipo in ("enviar", "aprovar_lote", "cancelar_preco_sugerido", "opt_out"):
        assert recusa(m, pedido(tipo, AMIGAO)).codigo is CodigoErroAcao.ACAO_NAO_PERMITIDA


# --------------------------------------------------------------------------- dono do Card


@pytest.mark.parametrize("card_id", ["card-inexistente", AMIGAO])
def test_card_inexistente_e_card_de_outro_seller_dao_o_mesmo_acesso_negado(card_id: str) -> None:
    m = montar()
    erro = recusa(m, pedido("ignorar_recomendacao", card_id, seller="seller_002"))

    assert erro.codigo is CodigoErroAcao.ACESSO_NEGADO
    assert erro.mensagem == "Acesso negado." and erro.detalhes == ()
    assert m.card(AMIGAO) == exemplo(AMIGAO)


# --------------------------------------------------------------------------- texto editado (F5)


def test_texto_editado_aprovado_pelos_guardrails_entra_no_card() -> None:
    m = montar()
    resposta = m.servico.registrar(pedido("editar", REVIEW, texto=f"  {TEXTO_BOM}  "))

    rascunho = resposta["card"]["corpo"]["rascunho"]
    assert rascunho["resposta"] == TEXTO_BOM and rascunho["status"] == "editado"


def test_aprovar_sem_texto_nao_chama_o_validador() -> None:
    chamadas: list[str] = []

    def validador(
        *, tipo_card: str, texto: str, card: Mapping[str, Any]
    ) -> ResultadoValidacaoTexto:
        chamadas.append(texto)
        return ResultadoValidacaoTexto(True)

    m = montar(validador_texto=validador)
    m.servico.registrar(pedido("aprovar", REVIEW))
    assert chamadas == []


def test_texto_reprovado_da_validacao_texto_sem_alterar_o_card_nem_logar_o_texto() -> None:
    m = montar()
    texto = f"Mande para {EMAIL}, é golpe."
    erro = recusa(m, pedido("editar", REVIEW, texto=texto))

    assert erro.codigo is CodigoErroAcao.VALIDACAO_TEXTO
    assert erro.detalhes and all(d["campo"] == "texto_editado" for d in erro.detalhes)
    assert EMAIL not in json.dumps(erro.detalhes) and "golpe" not in json.dumps(erro.detalhes)
    assert m.card(REVIEW) == exemplo(REVIEW)
    assert m.entradas() == [] and m.publicador.publicados == []


def test_texto_longo_demais_na_reativacao_e_reprovado_pelo_validador_da_mensagem() -> None:
    m = montar()
    erro = recusa(m, pedido("editar", REATIVACAO, texto="Olá. " * 80))
    assert erro.codigo is CodigoErroAcao.VALIDACAO_TEXTO


def test_check_com_formato_inesperado_vira_texto_invalido_e_nunca_vaza_o_trecho() -> None:
    def validador(
        *, tipo_card: str, texto: str, card: Mapping[str, Any]
    ) -> ResultadoValidacaoTexto:
        return ResultadoValidacaoTexto(False, (f"trecho: {EMAIL}", "pii_evidente"))

    m = montar(validador_texto=validador)
    erro = recusa(m, pedido("editar", REVIEW, texto=TEXTO_BOM))

    assert [d["motivo"] for d in erro.detalhes] == ["texto_invalido", "pii_evidente"]
    assert EMAIL not in json.dumps(erro.detalhes)


def test_validador_que_reprova_sem_checks_ainda_devolve_um_detalhe() -> None:
    m = montar(validador_texto=lambda *, tipo_card, texto, card: ResultadoValidacaoTexto(False))
    erro = recusa(m, pedido("editar", REVIEW, texto=TEXTO_BOM))
    assert [d["motivo"] for d in erro.detalhes] == ["texto_invalido"]


def test_sem_validador_instalado_a_acao_com_texto_falha_fechada() -> None:
    m = montar(validador_texto=None)
    assert recusa(m, pedido("editar", REVIEW, texto=TEXTO_BOM)).codigo is (
        CodigoErroAcao.ERRO_INTERNO
    )
    assert m.card(REVIEW) == exemplo(REVIEW)
    # Sem texto, a ação não depende do validador.
    assert m.servico.registrar(pedido("aprovar", REVIEW, n=1))["aceita"] is True


def test_payload_que_nao_serve_a_acao_e_requisicao_invalida() -> None:
    m = montar()
    erro = recusa(m, pedido("ignorar_recomendacao", AMIGAO, texto=TEXTO_BOM))
    assert erro.codigo is CodigoErroAcao.REQUISICAO_INVALIDA
    assert erro.detalhes == ({"campo": "payload.texto_editado", "motivo": "campo_nao_aplicavel"},)

    assert recusa(m, pedido("ajustar_preco", AMIGAO)).detalhes[0]["motivo"] == "obrigatorio"


# --------------------------------------------------------------------------- feedback (22.2, 22.13)


@pytest.mark.parametrize(
    ("tipo", "esperado"), [("feedback_util", "util"), ("feedback_nao_util", "nao_util")]
)
def test_feedback_registra_sem_mudar_o_card_a_versao_nem_publicar(tipo: str, esperado: str) -> None:
    m = montar()
    resposta = m.servico.registrar(pedido(tipo, AMIGAO_INVALIDO))

    assert resposta["card"] == exemplo(AMIGAO_INVALIDO)
    assert m.card(AMIGAO_INVALIDO) == exemplo(AMIGAO_INVALIDO)
    assert [(f.tipo, f.card_id, f.usuario_id) for f in m.feedback.itens] == [
        (esperado, AMIGAO_INVALIDO, USUARIO)
    ]
    assert m.publicador.publicados == []
    assert m.entradas()[0].acao["feedback"] == esperado


def test_feedback_reenviado_com_o_mesmo_id_acao_conta_uma_vez() -> None:
    m = montar()
    m.servico.registrar(pedido("feedback_util", AMIGAO))
    m.servico.registrar(pedido("feedback_util", AMIGAO))
    assert len(m.feedback.itens) == 1 and len(m.entradas()) == 1


def test_feedback_nao_impede_a_decisao_na_mesma_versao() -> None:
    m = montar()
    m.servico.registrar(pedido("feedback_nao_util", AMIGAO))
    assert m.servico.registrar(pedido("ignorar_recomendacao", AMIGAO, n=1))["card"][
        "versao_card"
    ] == (4)


def test_feedback_em_card_terminal_e_aceito() -> None:
    m = montar()
    assert m.servico.registrar(pedido("feedback_util", REVIEW_ESCALADO))["aceita"] is True


# --------------------------------------------------------------------------- log (2.6, 2.9)


def test_log_leva_ator_acao_card_versoes_e_correlacao() -> None:
    m = montar()
    m.servico.registrar(pedido("ignorar_recomendacao", AMIGAO))

    (entrada,) = m.entradas()
    assert entrada.correlacao == CORRELACAO
    assert entrada.agente == "amigao"
    assert entrada.decisao_humana == {"usuario_id": USUARIO, "papel": "seller"}
    assert entrada.acao == {
        "tipo": "ignorar_recomendacao",
        "id_acao": UUIDS[0],
        "card_id": AMIGAO,
        "versao_card_anterior": 3,
        "versao_card_nova": 4,
        "estado_anterior": "analisado",
        "estado_novo": "decidido",
    }
    assert entrada.ts == INSTANTE


def test_log_nao_grava_o_texto_do_seller() -> None:
    m = montar()
    m.servico.registrar(pedido("editar", REVIEW, texto=TEXTO_BOM))

    (entrada,) = m.entradas()
    assert entrada.acao["texto_editado"] is True
    assert TEXTO_BOM not in repr(entrada) and "Lamentamos" not in repr(entrada)


def test_o_log_e_gravado_antes_do_card() -> None:
    m = montar()
    visto: list[int] = []
    salvar = m.cards.salvar

    def salvar_conferindo(card: Mapping[str, Any]) -> None:
        visto.append(len(m.entradas()))
        salvar(card)

    m.cards.salvar = salvar_conferindo  # type: ignore[method-assign]
    m.servico.registrar(pedido("ignorar_recomendacao", AMIGAO))
    assert visto == [1]


# --------------------------------------------------------------------------- evento


def test_evento_publicado_leva_o_card_novo_e_o_original_fica_intacto() -> None:
    m = montar()
    antes = copy.deepcopy(EXEMPLOS)
    resposta = m.servico.registrar(pedido("ignorar_recomendacao", AMIGAO))

    assert m.publicador.publicados == [resposta["card"]]
    assert antes == EXEMPLOS


def test_falha_ao_publicar_nao_desfaz_a_acao_e_o_log_nao_leva_a_mensagem_da_excecao() -> None:
    m = montar()
    m.publicador.falhar = True
    resposta = m.servico.registrar(pedido("ignorar_recomendacao", AMIGAO))

    assert resposta["card"]["versao_card"] == 4 and m.card(AMIGAO)["versao_card"] == 4
    (nao_publicado,) = m.entradas("card_atualizado_nao_publicado")
    assert nao_publicado.detalhes == {"card_id": AMIGAO, "excecao": "RuntimeError"}
    assert "cp1_" not in repr(m.repo_log.consultar())


# --------------------------------------------------------------------------- esquema


def test_card_novo_invalido_nao_vale_da_card_invalido_e_registra_no_log() -> None:
    m = montar(validar_card=lambda _c: [{"campo": "corpo", "motivo": "incoerente"}])
    erro = recusa(m, pedido("ignorar_recomendacao", AMIGAO))

    assert erro.codigo is CodigoErroAcao.CARD_INVALIDO
    assert erro.detalhes == ({"campo": "corpo", "motivo": "incoerente"},)
    assert m.card(AMIGAO) == exemplo(AMIGAO)
    assert m.entradas() == [] and len(m.entradas("acao_card_invalido")) == 1
    assert len(m.acoes) == 0 and m.publicador.publicados == []
