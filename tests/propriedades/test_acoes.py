"""Properties 56, F2, F3, F4 e F5: ``POST /v1/acoes`` e o Serviço de Ações (tarefa 10.7).

Requisitos: 2.5, 9.4, 15.4, 17.6, 19.11, 22.2, 23.5, 38.7, 39.9, 40.5, 41.7, 42.3, 43.6 e 43.7
(P56); 25.1 a 25.6 do design de front-end (F2 a F5). Tudo roda em Modo_Simulado, sem rede, sem
credenciais e com o instante do Serviço injetado. Cada propriedade é um único teste com no mínimo
100 exemplos.

**Cobertura hoje.** O cenário ``ciclo_de_vida`` de ``tests/geradores/acoes.py`` reúne os sete Cards
de exemplo e cinco variantes que alcançam todos os estados com ação dos quatro tipos de Card
(Amigão, Reviews, Mercado e Reativação). A Property 56 vale para as 14 ações de ``POST /v1/acoes``
porque as sequências sorteiam qualquer ação que o ``ciclo_de_vida.json`` admite.

**Estender nas sprints 3 a 6.** Os testes sorteiam o cenário em ``CENARIOS_DE_ACOES``. Para incluir
o agente que a sprint entrega, acrescente um ``CenarioDeAcoes`` àquela lista (Cards, efeitos reais,
payloads), conforme o docstring de ``tests/geradores/acoes.py``. Nada neste arquivo muda.

**Reversão (tarefa 13.9).** A Property 56 também sorteia passos de ``POST /v1/acoes/{id}/reversao``
(``passos_do_seller``): reversão válida, repetida, de ação não reversível, na borda da janela com o
relógio injetado andando, com versão velha, reenviada, com ``id_acao`` reutilizado, sem ator, de
outro seller e de ação inexistente. Cada reversão aceita ganha uma entrada ``reversao_registrada``
no log, e a recusada não deixa rastro. O desfecho esperado sai do contrato (``openapi.yaml`` 1.3.0)
e do estado da sequência, não da tabela de produção.
**Oráculos.** O que a ação pode fazer sai de ``contratos/esquema_card/ciclo_de_vida.json`` e do
diagrama de estados do design de front-end (``DESTINO_DO_DESIGN``), nunca da tabela de produção.
O erro de cada rótulo de passo sai do contrato publicado (``openapi.yaml`` 1.2.0): ``id_acao``
reutilizado dá 422 ``ACAO_NAO_PERMITIDA`` com ``motivo = id_acao_reutilizado``, e o 403 é
``ACESSO_NEGADO``.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

from hypothesis import HealthCheck, assume, event, given, settings
from hypothesis import strategies as st

from olist.api.app import carregar_contrato
from olist.api.erros import CodigoErro
from olist.nucleo.estados_card import FEEDBACK
from tests.api.ambiente_acoes import (
    ATOR_SELLER,
    JANELA_REVERSAO,
    REVERSIVEIS_DO_DESIGN,
    AmbienteDeAcoes,
    EspiaoDeEnvio,
    PassoDeAcao,
    PassoDeReversao,
    acoes_do_contrato,
    conferir_erro_padronizado,
    destino_do_design,
    terminal,
)
from tests.api.contratos import erros_de_componente, erros_de_esquema
from tests.geradores.acoes import (
    CENARIO_MERCADO,
    ROTULOS_COM_REVERSAO,
    CenarioDeAcoes,
    cenarios_de_acoes,
    instantes,
    passos_de_acao,
    passos_do_seller,
    textos_do_seller,
)
from tests.nucleo.apoio_acoes import validador_guardrails

SEM_LENTIDAO = [HealthCheck.too_slow, HealthCheck.data_too_large]
ESQUEMA_CARD = "esquema_card/card.json"
MAX_PASSOS = 12
CONTRATO = carregar_contrato()

#: Rótulos que não dependem do estado do Card: a regra de borda decide sozinha.
REJEITADOS_NA_BORDA = {
    "sem_ator": (CodigoErro.ACESSO_NEGADO, 403),
    "ator_divergente": (CodigoErro.ACESSO_NEGADO, 403),
    "papel_divergente": (CodigoErro.ACESSO_NEGADO, 403),
    "outro_seller": (CodigoErro.ACESSO_NEGADO, 403),
    "sem_identidade": (CodigoErro.NAO_AUTENTICADO, 401),
}


# --------------------------------------------------------------------------- oráculo do passo


@dataclass
class Registro:
    """O que a sequência sabe de uma ação aceita (ou de uma reversão aceita)."""

    tipo: str  # tipo da ação, ou ``reversao``
    card_id: str
    card_antes: dict[str, Any]
    card_depois: dict[str, Any]
    instante: datetime
    revertida: bool = False


class Sequencia:
    """Estado da sequência: passos aceitos (para reenvio e reutilização) e as respostas deles."""

    def __init__(self, ambiente: AmbienteDeAcoes, cenario: CenarioDeAcoes) -> None:
        self.ambiente = ambiente
        self.cenario = cenario
        self.aceitos: list[PassoDeAcao] = []
        self.reversoes: list[PassoDeReversao] = []
        self.respostas: dict[str, Any] = {}
        self.registros: dict[str, Registro] = {}

    def cards(self) -> dict[str, dict[str, Any]]:
        return {i: self.ambiente.card(i) for i in self.cenario.ids}

    def contadores(self) -> tuple[int, int, int, int]:
        """Entradas de ação, eventos de Card, feedbacks e entradas de reversão."""
        a = self.ambiente
        return (
            len(a.entradas()),
            len(a.eventos_de_card()),
            len(a.feedback.itens),
            len(a.entradas_de_reversao()),
        )

    def instantes_aceitos(self) -> dict[str, datetime]:
        return {i: r.instante for i, r in self.registros.items()}


def conferir_passo(seq: Sequencia, rotulo: str, passo: PassoDeAcao) -> bool:
    """Envia o passo e confere o resultado que o rótulo e o contrato exigem.

    Devolve ``True`` se a ação foi aceita agora (uma ação nova, não um reenvio).
    """
    ambiente = seq.ambiente
    cards_antes = seq.cards()
    contadores_antes = seq.contadores()
    card_antes = cards_antes[passo.card_id]
    resposta = ambiente.agir(passo)

    def nada_mudou() -> None:
        assert seq.cards() == cards_antes, rotulo
        assert seq.contadores() == contadores_antes, rotulo

    if rotulo in REJEITADOS_NA_BORDA:
        codigo, status = REJEITADOS_NA_BORDA[rotulo]
        conferir_erro_padronizado(resposta, codigo, status)
        nada_mudou()
        return False

    if rotulo == "versao_defasada":
        corpo = conferir_erro_padronizado(resposta, CodigoErro.CONFLITO_VERSAO, 409)
        assert corpo["detalhes"][0]["card_atual"] == card_antes
        nada_mudou()
        return False

    if rotulo == "reenvio":
        assert resposta.status == 200, resposta.corpo
        assert resposta.json() == seq.respostas[passo.id_acao]
        nada_mudou()
        return False

    if rotulo == "id_reutilizado":
        corpo = conferir_erro_padronizado(resposta, CodigoErro.ACAO_NAO_PERMITIDA, 422)
        assert corpo["detalhes"] == [{"campo": "id_acao", "motivo": "id_acao_reutilizado"}]
        nada_mudou()
        return False

    # permitida e qualquer_tipo: o ciclo de vida do Card manda.
    permitidas = acoes_do_contrato(card_antes)
    if passo.tipo not in permitidas:
        corpo = conferir_erro_padronizado(resposta, CodigoErro.ACAO_NAO_PERMITIDA, 422)
        assert corpo["detalhes"] == [{"campo": "tipo", "motivo": "fora_de_acoes_permitidas"}]
        nada_mudou()
        return False
    if resposta.status != 200:
        # Só o payload sorteado ao acaso pode falhar: o gerador de payload válido sempre passa.
        assert rotulo == "qualquer_tipo", (rotulo, resposta.corpo)
        if resposta.status == 400:
            conferir_erro_padronizado(resposta, CodigoErro.REQUISICAO_INVALIDA, 400)
        else:
            conferir_erro_padronizado(resposta, CodigoErro.VALIDACAO_TEXTO, 422)
        nada_mudou()
        return False

    corpo = resposta.json()
    assert erros_de_componente(CONTRATO, "AcaoResposta", corpo) == []
    assert corpo["aceita"] is True and corpo["id_acao"] == passo.id_acao
    novo = ambiente.card(passo.card_id)
    assert corpo["card"] == novo
    assert erros_de_esquema(ESQUEMA_CARD, novo) == []
    # Estado novo e versão novos, pelo diagrama de estados do design (F2) e pela regra A2.
    assert novo["estado"] == destino_do_design(card_antes, passo.tipo), (passo.tipo, card_antes)
    feedback = passo.tipo in FEEDBACK
    assert novo["versao_card"] == card_antes["versao_card"] + (0 if feedback else 1)
    if feedback:
        assert novo == card_antes
    outros = {i: c for i, c in cards_antes.items() if i != passo.card_id}
    assert {i: c for i, c in seq.cards().items() if i != passo.card_id} == outros
    if passo.tipo == "ignorar" and seq.cenario.interesse is not None:
        assert f"{passo.card_id}|ignorar" in seq.cenario.interesse  # 18.7: o efeito grava a linha
    # Uma entrada no log, um evento no SSE (só quando o Card muda) e um feedback quando é o caso.
    log, eventos, feedbacks, reversoes = contadores_antes
    assert seq.contadores() == (
        log + 1,
        eventos + (0 if feedback else 1),
        feedbacks + (1 if feedback else 0),
        reversoes,
    )
    # O "desfazer" é oferecido só às ações que o contrato diz reversíveis, com a janela do contrato.
    if passo.tipo in REVERSIVEIS_DO_DESIGN.get(str(card_antes["tipo"]), ()):
        assert corpo["reversao"] == {
            "reversivel_ate": (ambiente.agora + JANELA_REVERSAO).isoformat()
        }
    else:
        assert "reversao" not in corpo
    seq.aceitos.append(passo)
    seq.respostas[passo.id_acao] = corpo
    seq.registros[passo.id_acao] = Registro(
        passo.tipo, passo.card_id, card_antes, novo, ambiente.agora
    )
    return True


MOTIVO_DA_REVERSAO = "ACAO_NAO_PERMITIDA"


def _desfecho_da_reversao(seq: Sequencia, rotulo: str, passo: PassoDeReversao) -> tuple[str, Any]:
    """Desfecho que o contrato manda para a reversão, dado o estado da sequência e o relógio.
    Devolve ``("borda", (codigo, status))``, ``("reenvio", None)``, ``("reutilizado", None)``,
    ``("conflito", registro)``, ``("recusada", (registro, motivos))`` ou ``("aceita", registro)``.
    Ordem do contrato: identidade, idempotência, dono, versão, reversibilidade. Dentro da
    reversibilidade, ação não reversível vem antes de ação já desfeita (que sempre tem o Card
    mudado depois, então o motivo ``acao_ja_revertida`` só existe se vier antes de
    ``card_mudou_depois``). ``card_mudou_depois`` e ``janela_vencida`` não têm ordem entre si.
    """
    if rotulo in {"reversao_sem_ator", "reversao_outro_seller"}:
        return "borda", (CodigoErro.ACESSO_NEGADO, 403)
    previa = next((r for r in seq.reversoes if r.id_acao == passo.id_acao), None)
    if previa is not None and previa.id_acao_revertida == passo.id_acao_revertida:
        return "reenvio", None
    if passo.id_acao in seq.registros:
        return "reutilizado", None
    registro = seq.registros.get(passo.id_acao_revertida)
    if registro is None:
        return "borda", (CodigoErro.ACESSO_NEGADO, 403)
    atual = seq.ambiente.card(registro.card_id)
    if passo.versao_card != atual["versao_card"]:
        return "conflito", registro
    if registro.tipo not in REVERSIVEIS_DO_DESIGN.get(str(atual["tipo"]), ()):
        return "recusada", (registro, {"acao_nao_reversivel"})
    if registro.revertida:
        return "recusada", (registro, {"acao_ja_revertida"})
    motivos = set()
    if atual["versao_card"] != registro.card_depois["versao_card"]:
        motivos.add("card_mudou_depois")
    if seq.ambiente.agora + passo.avanco > registro.instante + JANELA_REVERSAO:
        motivos.add("janela_vencida")
    return ("recusada", (registro, motivos)) if motivos else ("aceita", registro)


def conferir_reversao(seq: Sequencia, rotulo: str, passo: PassoDeReversao) -> bool:
    """Envia a reversão e confere o desfecho do contrato. ``True`` se foi aceita agora."""
    ambiente = seq.ambiente
    cards_antes = seq.cards()
    contadores_antes = seq.contadores()
    # O desfecho depende do relógio já com o avanço do passo (ele anda antes do envio).
    desfecho, dado = _desfecho_da_reversao(seq, rotulo, passo)
    resposta = ambiente.reverter(passo)
    event(f"desfecho={desfecho}")

    interesse_antes = dict(seq.cenario.interesse or {})

    def nada_mudou() -> None:
        assert seq.cards() == cards_antes, (rotulo, desfecho)
        assert seq.contadores() == contadores_antes, (rotulo, desfecho)
        # Reversão recusada ou repetida não mexe em ``interesse_mercado`` (18.15).
        assert dict(seq.cenario.interesse or {}) == interesse_antes, (rotulo, desfecho)

    if desfecho == "borda":
        codigo, status = dado
        conferir_erro_padronizado(resposta, codigo, status)
        nada_mudou()
        return False
    if desfecho == "reenvio":
        assert resposta.status == 200, resposta.corpo
        assert resposta.json() == seq.respostas[passo.id_acao]
        nada_mudou()
        return False
    if desfecho == "reutilizado":
        corpo = conferir_erro_padronizado(resposta, CodigoErro.ACAO_NAO_PERMITIDA, 422)
        assert corpo["detalhes"] == [{"campo": "id_acao", "motivo": "id_acao_reutilizado"}]
        nada_mudou()
        return False
    if desfecho == "conflito":
        corpo = conferir_erro_padronizado(resposta, CodigoErro.CONFLITO_VERSAO, 409)
        assert corpo["detalhes"][0]["card_atual"] == cards_antes[dado.card_id]
        nada_mudou()
        return False
    if desfecho == "recusada":
        _, motivos = dado
        event(f"motivos={sorted(motivos)}")
        corpo = conferir_erro_padronizado(resposta, CodigoErro.ACAO_NAO_PERMITIDA, 422)
        (detalhe,) = corpo["detalhes"]
        assert detalhe["campo"] == "id_acao_revertida" and detalhe["motivo"] in motivos, (
            detalhe,
            motivos,
        )
        nada_mudou()
        return False
    # Aceita: o Card volta ao estado anterior, com a versão nova (A2), e a reversão não se desfaz.
    registro: Registro = dado
    assert resposta.status == 200, resposta.corpo
    corpo = resposta.json()
    assert erros_de_esquema("reversao_resposta.json", corpo) == []
    assert corpo["id_acao"] == passo.id_acao
    assert corpo["id_acao_revertida"] == passo.id_acao_revertida
    novo = ambiente.card(registro.card_id)
    assert corpo["card"] == novo
    assert erros_de_esquema(ESQUEMA_CARD, novo) == []
    assert novo["versao_card"] == registro.card_depois["versao_card"] + 1
    assert novo == {**registro.card_antes, "versao_card": novo["versao_card"]}
    if novo["tipo"] == "amigao":
        assert novo["corpo"]["decisao"] == {"acao": None, "preco_final": None}
    if registro.tipo == "ignorar":
        # Mercado (18.15): o Card volta ao estado anterior com ``acoes_permitidas`` dele (já
        # conferido acima) e, no cenário com a tabela, o interesse do ``ignorar`` some.
        assert novo["estado"] == registro.card_antes["estado"]
    if registro.tipo == "ignorar" and seq.cenario.interesse is not None:
        assert f"{registro.card_id}|ignorar" not in seq.cenario.interesse
    outros = {i: c for i, c in cards_antes.items() if i != registro.card_id}
    assert {i: c for i, c in seq.cards().items() if i != registro.card_id} == outros
    log, eventos, feedbacks, reversoes = contadores_antes
    assert seq.contadores() == (log, eventos + 1, feedbacks, reversoes + 1)
    entrada = ambiente.entradas_de_reversao()[-1]
    assert entrada.acao["id_acao"] == passo.id_acao
    assert entrada.acao["id_acao_revertida"] == passo.id_acao_revertida
    assert entrada.acao["tipo_desfeito"] == registro.tipo
    assert entrada.acao["card_id"] == registro.card_id
    assert entrada.acao["versao_card_anterior"] == registro.card_depois["versao_card"]
    assert entrada.acao["versao_card_nova"] == novo["versao_card"]
    assert entrada.ts == ambiente.agora and entrada.correlacao
    assert entrada.decisao_humana == {
        "usuario_id": ATOR_SELLER["usuario_id"],
        "papel": ATOR_SELLER["papel"],
    }
    registro.revertida = True
    seq.reversoes.append(passo)
    seq.respostas[passo.id_acao] = corpo
    seq.registros[passo.id_acao] = Registro(
        "reversao", registro.card_id, cards_antes[registro.card_id], novo, ambiente.agora
    )
    return True


def executar_sequencia(
    data: st.DataObject,
    seq: Sequencia,
    rotulos: Sequence[str],
    *,
    minimo: int = 1,
) -> list[tuple[str, PassoDeAcao | PassoDeReversao]]:
    """Sorteia e envia de ``minimo`` a ``MAX_PASSOS`` passos, conferindo cada um."""
    historico: list[tuple[str, PassoDeAcao | PassoDeReversao]] = []
    for _ in range(data.draw(st.integers(min_value=minimo, max_value=MAX_PASSOS))):
        rotulo, passo = data.draw(
            passos_do_seller(
                seq.ambiente,
                seq.cenario,
                seq.aceitos,
                seq.reversoes,
                seq.instantes_aceitos(),
                rotulos,
            )
        )
        if isinstance(passo, PassoDeReversao):
            conferir_reversao(seq, rotulo, passo)
        else:
            conferir_passo(seq, rotulo, passo)
        historico.append((rotulo, passo))
    return historico


def novo_ambiente(cenario: CenarioDeAcoes, instante: datetime) -> AmbienteDeAcoes:
    return AmbienteDeAcoes(
        cenario.copias(),
        instante=instante,
        efeitos=cenario.efeitos_do_exemplo(),
        efeitos_reversao=cenario.efeitos_reversao,
    )


def passo_permitido(
    data: st.DataObject, ambiente: AmbienteDeAcoes, cenario: CenarioDeAcoes, *, sem_feedback: bool
) -> PassoDeAcao:
    """Ação do contrato com payload válido, em um Card do cenário, na versão atual."""
    por_card = {
        i: [a for a in acoes_do_contrato(ambiente.card(i)) if not (sem_feedback and a in FEEDBACK)]
        for i in cenario.ids
    }
    assume(any(por_card.values()))
    card_id = data.draw(st.sampled_from([i for i, tipos in por_card.items() if tipos]))
    card = ambiente.card(card_id)
    tipo = data.draw(st.sampled_from(por_card[card_id]))
    payload = data.draw(cenario.payload(tipo, card))
    return PassoDeAcao(
        tipo, card_id, str(data.draw(st.uuids(version=4))), int(card["versao_card"]), payload
    )


# --------------------------------------------------------------------------- Property 56


@settings(max_examples=100, suppress_health_check=SEM_LENTIDAO)
@given(cenario=cenarios_de_acoes(), instante=instantes, data=st.data())
def test_property_56_toda_acao_e_registrada_e_nenhuma_envia(
    cenario: CenarioDeAcoes, instante: datetime, data: st.DataObject
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 56: Toda ação é registrada e nenhuma envia.

    Em qualquer sequência de ações (válidas, fora do ciclo de vida, repetidas, com versão velha, de
    outro seller e sem ator humano), o Log_Estruturado ganha exatamente uma entrada por ação aceita,
    com tipo, ator, alvo e data e hora. Nenhuma ação abre conexão nem envia algo ao cliente. Pedido
    sem ator humano é recusado e não deixa rastro de ação. As sequências incluem reversões
    ("desfazer"): cada reversão aceita ganha uma entrada ``reversao_registrada``, e a recusada (ação
    não reversível, já desfeita, fora da janela, versão velha, de outro seller) não deixa rastro. O
    Card segue sempre válido no Esquema_Card 1.1.
    """
    event(f"cenario={cenario.nome}")
    ambiente = novo_ambiente(cenario, instante)
    seq = Sequencia(ambiente, cenario)
    espiao = EspiaoDeEnvio()
    with espiao.ativo():
        historico = executar_sequencia(data, seq, ROTULOS_COM_REVERSAO)
    for rotulo, _ in historico:
        event(f"rotulo={rotulo}")
    assert espiao.chamadas == []

    entradas = ambiente.entradas()
    assert len(entradas) == len(seq.aceitos)
    assert [e.acao["id_acao"] for e in entradas] == [p.id_acao for p in seq.aceitos]
    assert len({e.acao["id_acao"] for e in entradas}) == len(entradas)
    for entrada, passo in zip(entradas, seq.aceitos, strict=True):
        assert entrada.acao["tipo"] == passo.tipo
        assert entrada.acao["card_id"] == passo.card_id
        assert entrada.decisao_humana == {
            "usuario_id": ATOR_SELLER["usuario_id"],
            "papel": ATOR_SELLER["papel"],
        }
        assert entrada.ts == seq.registros[passo.id_acao].instante >= instante
        assert entrada.correlacao
    # Pedido sem ator humano nunca vira ação: nenhum passo aceito deixou de ter ator.
    assert all(p.ator is not None and p.cabecalhos for p in seq.aceitos)
    # O log leva o tipo e o alvo, não o texto que o seller digitou.
    texto_do_log = json.dumps([e.acao for e in entradas], ensure_ascii=False, default=str)
    for passo in seq.aceitos:
        texto = passo.payload.get("texto_editado")
        assert texto is None or texto.strip() not in texto_do_log
    assert len(ambiente.feedback.itens) == sum(1 for p in seq.aceitos if p.tipo in FEEDBACK)


@settings(max_examples=100, suppress_health_check=SEM_LENTIDAO)
@given(instante=instantes, data=st.data())
def test_property_56_reversao_do_ignorar_do_mercado(
    instante: datetime, data: st.DataObject
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 56: Toda ação é registrada e nenhuma envia.
    Mesmas sequências da Property 56, só no cenário do Mercado (18.15, Req 46.15 e 17.6). Só
    ``ignorar`` reverte (``seguir`` e ``registrar_interesse`` são recusados como não reversíveis).
    A reversão aceita devolve o Card ao estado anterior, com a ``versao_card`` nova, e apaga a linha
    ``<card_id>|ignorar`` de ``interesse_mercado``. A recusada, a repetida e o reenvio não mexem na
    tabela, no Card nem no log, e nada é enviado ao cliente.
    """
    ambiente = novo_ambiente(CENARIO_MERCADO, instante)
    seq = Sequencia(ambiente, CENARIO_MERCADO)
    espiao = EspiaoDeEnvio()
    with espiao.ativo():
        historico = executar_sequencia(data, seq, ROTULOS_COM_REVERSAO)
    for rotulo, _ in historico:
        event(f"rotulo={rotulo}")
    desfeitos = [r for r in seq.registros.values() if r.revertida and r.tipo == "ignorar"]
    event(f"ignorar_desfeito={bool(desfeitos)}")
    assert espiao.chamadas == []
    assert len(ambiente.entradas()) == len(seq.aceitos)
    assert len(ambiente.entradas_de_reversao()) == len(seq.reversoes)


# --------------------------------------------------------------------------- Property F2


@settings(max_examples=100, suppress_health_check=SEM_LENTIDAO)
@given(cenario=cenarios_de_acoes(), instante=instantes, data=st.data())
def test_property_f2_acoes_permitidas_seguem_o_ciclo_de_vida(
    cenario: CenarioDeAcoes, instante: datetime, data: st.DataObject
) -> None:
    """Feature: olist-frontend-identidade-visual, Property F2: Ações seguem o ciclo de vida.

    O servidor só aceita ação presente em ``acoes_permitidas`` do estado. O estado novo é o do
    diagrama do tipo de Card. Card em estado terminal só aceita feedback, e o feedback não muda o
    Card nem a versão.
    """
    event(f"cenario={cenario.nome}")
    ambiente = novo_ambiente(cenario, instante)
    seq = Sequencia(ambiente, cenario)
    for _ in range(data.draw(st.integers(min_value=1, max_value=MAX_PASSOS))):
        rotulo, passo = data.draw(
            passos_de_acao(ambiente, cenario, seq.aceitos, ("permitida", "qualquer_tipo"))
        )
        antes = ambiente.card(passo.card_id)
        event(f"terminal={terminal(antes)} rotulo={rotulo}")
        aceita = conferir_passo(seq, rotulo, passo)
        if terminal(antes):
            assert not aceita or passo.tipo in FEEDBACK
    cards_finais = seq.cards()
    assert all(erros_de_esquema(ESQUEMA_CARD, c) == [] for c in cards_finais.values())


# --------------------------------------------------------------------------- Property F3


@settings(max_examples=100, suppress_health_check=SEM_LENTIDAO)
@given(
    cenario=cenarios_de_acoes(),
    instante=instantes,
    reenvios=st.integers(min_value=1, max_value=4),
    falha_antes=st.booleans(),
    data=st.data(),
)
def test_property_f3_idempotencia_das_acoes(
    cenario: CenarioDeAcoes,
    instante: datetime,
    reenvios: int,
    falha_antes: bool,
    data: st.DataObject,
) -> None:
    """Feature: olist-frontend-identidade-visual, Property F3: Idempotência das ações.

    Enviar a mesma ação várias vezes com o mesmo ``id_acao`` dá uma entrada no Log_Estruturado, um
    evento e a mesma resposta, mesmo depois de o Card avançar por outras ações. Uma tentativa
    recusada antes não consome o ``id_acao``.
    """
    ambiente = novo_ambiente(cenario, instante)
    seq = Sequencia(ambiente, cenario)
    passo = passo_permitido(data, ambiente, cenario, sem_feedback=False)
    if falha_antes:
        defasado = replace(passo, versao_card=passo.versao_card + 1)
        conferir_passo(seq, "versao_defasada", defasado)
        assert not ambiente.entradas()  # o erro não consome o id_acao
    event(f"falha_antes={falha_antes}")
    assert conferir_passo(seq, "permitida", passo)
    primeira = seq.respostas[passo.id_acao]
    for _ in range(reenvios):
        # Outra ação no meio, para o Card avançar entre os reenvios.
        if data.draw(st.booleans()):
            outro = passo_permitido(data, ambiente, cenario, sem_feedback=False)
            conferir_passo(seq, "permitida", outro)
        conferir_passo(seq, "reenvio", passo)
        assert seq.respostas[passo.id_acao] == primeira
    do_id = [e for e in ambiente.entradas() if e.acao["id_acao"] == passo.id_acao]
    assert len(do_id) == 1
    assert len(ambiente.entradas()) == len(seq.aceitos)
    publicados = [
        e for e in ambiente.eventos_de_card() if e.dados["card"]["card_id"] == passo.card_id
    ]
    assert len(publicados) == sum(
        1 for p in seq.aceitos if p.card_id == passo.card_id and p.tipo not in FEEDBACK
    )


# --------------------------------------------------------------------------- Property F4


@settings(max_examples=100, suppress_health_check=SEM_LENTIDAO)
@given(
    cenario=cenarios_de_acoes(),
    instante=instantes,
    defasagem=st.integers(min_value=1, max_value=5),
    para_tras=st.booleans(),
    data=st.data(),
)
def test_property_f4_concorrencia_de_versao(
    cenario: CenarioDeAcoes,
    instante: datetime,
    defasagem: int,
    para_tras: bool,
    data: st.DataObject,
) -> None:
    """Feature: olist-frontend-identidade-visual, Property F4: Concorrência de versão.

    Ação com ``versao_card`` diferente da atual recebe ``CONFLITO_VERSAO`` com o Card atual e o
    estado do Card não muda. Quando duas ações partem da mesma versão, só a primeira vale.
    """
    ambiente = novo_ambiente(cenario, instante)
    seq = Sequencia(ambiente, cenario)
    primeira = passo_permitido(data, ambiente, cenario, sem_feedback=True)
    versao = primeira.versao_card
    outra_versao = max(1, versao - defasagem) if para_tras else versao + defasagem
    assume(outra_versao != versao)
    event(f"para_tras={para_tras}")
    conferir_passo(seq, "versao_defasada", replace(primeira, versao_card=outra_versao))

    # Duas ações na mesma versão: a primeira vence, a segunda enxerga o Card novo e perde.
    assert conferir_passo(seq, "permitida", primeira)
    card_depois = ambiente.card(primeira.card_id)
    assert card_depois["versao_card"] == versao + 1
    segunda = passo_permitido(data, ambiente, cenario, sem_feedback=False)
    atrasada = replace(
        segunda,
        card_id=primeira.card_id,
        versao_card=versao,
        payload={},
    )
    conferir_passo(seq, "versao_defasada", atrasada)
    assert ambiente.card(primeira.card_id) == card_depois

    # Com a versão do ``card_atual`` o pedido volta a valer: aceito ou recusado pelo ciclo de vida.
    nova = replace(atrasada, id_acao=segunda.id_acao, versao_card=card_depois["versao_card"])
    permitidas = acoes_do_contrato(card_depois)
    rotulo = "permitida" if nova.tipo in permitidas else "qualquer_tipo"
    nova = replace(nova, payload=dict(data.draw(cenario.payload(nova.tipo, card_depois))))
    conferir_passo(seq, rotulo, nova)


# --------------------------------------------------------------------------- Property F5


@settings(max_examples=100, suppress_health_check=SEM_LENTIDAO)
@given(
    cenario=cenarios_de_acoes(),
    instante=instantes,
    texto=textos_do_seller,
    margem=st.sampled_from(("", " ", "\n  ")),
    data=st.data(),
)
def test_property_f5_texto_editado_e_sempre_revalidado(
    cenario: CenarioDeAcoes,
    instante: datetime,
    texto: str,
    margem: str,
    data: st.DataObject,
) -> None:
    """Feature: olist-frontend-identidade-visual, Property F5: Texto editado sempre revalidado.

    Todo texto editado passa pelos mesmos guardrails do rascunho gerado. Texto reprovado dá
    ``VALIDACAO_TEXTO``, e não chega ao Card, ao evento nem ao log. Texto aprovado vira a versão
    atual, sem as bordas em branco.
    """
    ambiente = novo_ambiente(cenario, instante)
    candidatos = [
        (i, a)
        for i in cenario.ids
        for a in acoes_do_contrato(ambiente.card(i))
        if a in {"editar", "aprovar"}
    ]
    assume(candidatos)
    card_id, tipo = data.draw(st.sampled_from(candidatos))
    card = ambiente.card(card_id)
    enviado = f"{margem}{texto}{margem}"
    passo = PassoDeAcao(
        tipo,
        card_id,
        str(data.draw(st.uuids(version=4))),
        int(card["versao_card"]),
        {"texto_editado": enviado},
    )
    veredito = validador_guardrails(tipo_card=card["tipo"], texto=enviado.strip())
    event(f"tipo={tipo} aprovado={veredito.valida}")
    resposta = ambiente.agir(passo)

    # Os mesmos guardrails rodaram uma vez, sobre o texto sem as bordas em branco.
    assert ambiente.validador.chamadas == [(card["tipo"], enviado.strip(), veredito.valida)]
    if not veredito.valida:
        corpo = conferir_erro_padronizado(resposta, CodigoErro.VALIDACAO_TEXTO, 422)
        assert corpo["detalhes"]
        assert {d["campo"] for d in corpo["detalhes"]} == {"texto_editado"}
        assert ambiente.card(card_id) == card
        assert not ambiente.entradas() and not ambiente.eventos_de_card()
        sai = resposta.corpo.decode("utf-8") + json.dumps(
            [(e.detalhes, e.acao, e.resultado) for e in ambiente.repo_log.consultar()],
            default=str,
            ensure_ascii=False,
        )
        assert enviado.strip() not in sai
        return
    assert resposta.status == 200, resposta.corpo
    novo = ambiente.card(card_id)
    assert enviado.strip() in _textos(novo)
    assert erros_de_esquema(ESQUEMA_CARD, novo) == []
    assert len(ambiente.entradas()) == 1
    assert enviado.strip() not in json.dumps(
        [e.acao for e in ambiente.entradas()], ensure_ascii=False, default=str
    )


def _textos(valor: Any) -> list[str]:
    if isinstance(valor, str):
        return [valor]
    if isinstance(valor, Mapping):
        return [t for v in valor.values() for t in _textos(v)]
    if isinstance(valor, list):
        return [t for v in valor for t in _textos(v)]
    return []
