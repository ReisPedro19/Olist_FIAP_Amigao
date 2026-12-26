"""Properties 56 e F2 a F5 nas ações da Reativação, com contato bloqueado e Grupo_Controle (tarefa
20.3; Req 19.11, 19.16, 19.17, 20.12, 21.3, 21.4, 21.8, 22.11, 43.10; R-13, R-16, R-17).

O cenário ``reativacao`` de ``tests/geradores/acoes.py`` cobre o ciclo de vida com contato
liberado. Este teste sorteia o que aquele oráculo não modela: clientes do Grupo_Controle, contato
bloqueado (opt-out, sem Opt_In, Opt_In vencido, reclamação em aberto), clientes com mais de um Card
(o opt-out de um bloqueia o outro), mensagem do Card que reprova no S6 e texto editado reprovado.
O Serviço de Ações vem de ``montar_servico_acoes`` com os efeitos reais da Reativação sobre portas
em memória (``tests/nucleo/apoio_reativacao.py``) e o S6 real como validador do texto editado.

**Oráculo.** Um modelo independente da produção: a tabela de destino do design de front-end
(``DESTINO_DO_DESIGN``), a ordem de validação do contrato (ciclo de vida, payload, texto editado,
efeito) e o veredito do S6 sobre o texto. Depois de cada passo o modelo e as portas precisam bater:
linhas de ``reativacao_mensagem``, ``opt_out``, entradas do log do Reviews, ``acao_registrada`` (com
os campos do efeito), o evento interno ``grupo_controle_contaminado`` e o estado de cada Card. Ao
fim, a contagem do limite mensal do S3 sobre a tabela é a do modelo.

**Grupo_Controle (R-16, RA-P6, X1 da revisão de segurança).** No modelo o controle responde como o
tratamento sem Opt_In: ``aprovar`` e ``editar`` recusados com ``contato_bloqueado``, ``rejeitar`` e
``confirmar_reativacao`` aceitos, sem linha e sem log do Reviews. A segunda propriedade compara,
passo a passo, a resposta de um cliente do controle com a de um gêmeo do tratamento sem Opt_In.
Sem rede (espião de envio), sem credenciais e com o instante injetado.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from hypothesis import HealthCheck, event, example, given, settings
from hypothesis import strategies as st

from olist.agentes.reativacao.s3_agendador import ContadorMensagensPorFuncao, contar_no_mes
from olist.agentes.reativacao.s6_validador import revalidar_texto_editado
from olist.agentes.reviews.s7_validador import ConfigValidadorReview
from olist.composicao.acoes import montar_servico_acoes, montar_validador_texto
from olist.nucleo.acoes import ErroAcao, PedidoAcao, RepositorioCardsEmMemoria
from olist.nucleo.estados_card import PayloadAcao
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.api.ambiente_acoes import DESTINO_DO_DESIGN, EspiaoDeEnvio
from tests.geradores.llm import FRASES_SEGURAS
from tests.nucleo.apoio_reativacao import (
    CONFIG_S6,
    DATA_DA_ACAO,
    SELLER,
    EfeitosDaReativacaoEmMemoria,
    card_da_reativacao,
    pseudo,
)

INSTANTE = datetime(2018, 8, 21, 15, 0, tzinfo=UTC)
USUARIO = f"seller:{SELLER}"
TIPO = "reativacao_mensagem"
ACOES = ("aprovar", "editar", "rejeitar", "confirmar_reativacao", "registrar_pedido_opt_out")
#: ``ate_31``: Opt_In válido até 31/ago, o último dia do mês (vale no próprio dia, não em 01/set).
CONTATOS = ("liberado",) * 5 + ("ate_31", "sem_opt_in", "vencido", "reclamacao", "opt_out")
VALIDADE_ATE_31 = date(2018, 8, 31)
#: Peso de cada ação no sorteio: as que preparam contato vêm mais, para a sequência chegar a
#: ``aprovada`` e ``contato_confirmado`` antes de um ``rejeitar`` ou de um opt-out encerrar o Card.
PESOS_DAS_ACOES = (
    *("aprovar",) * 4,
    *("editar",) * 3,
    *("confirmar_reativacao",) * 3,
    "rejeitar",
    "registrar_pedido_opt_out",
    "feedback_util",
)
TEXTOS_VALIDOS = st.lists(st.sampled_from(FRASES_SEGURAS), min_size=1, max_size=2, unique=True).map(
    " ".join
)
TEXTOS_INVALIDOS = st.sampled_from(
    (
        "Olá, fale comigo em ana@exemplo.com para o seu cupom.",
        "Use o cupom de 20% na sua próxima compra.",
        "Garantimos que você vai voltar a comprar.",
        "Temos uma oferta de <falta_categoria> para você.",
        "a" * 301,
    )
)


# --------------------------------------------------------------------------- cenário
@dataclass(frozen=True)
class Cliente:
    controle: bool
    contato: str


#: Data_Referencia da ação: o mesmo mês, o último dia dele e o dia 1 do mês seguinte (R-17).
DIAS = (DATA_DA_ACAO, date(2018, 8, 31), date(2018, 9, 1))


@dataclass(frozen=True)
class Passo:
    card: int
    acao: str
    texto: str | None
    versao_ok: bool
    dia: date = DATA_DA_ACAO


@dataclass(frozen=True)
class Cenario:
    clientes: tuple[Cliente, ...]
    #: ``(cliente, estado inicial, piso)``: piso 5 faz a mensagem do exemplo reprovar no S6.
    cards: tuple[tuple[int, str, float], ...]
    passos: tuple[Passo, ...]


@st.composite
def cenarios(draw: st.DrawFn) -> Cenario:
    clientes = tuple(
        draw(
            st.lists(
                st.builds(
                    Cliente,
                    controle=st.sampled_from((False,) * 5 + (True,)),
                    contato=st.sampled_from(CONTATOS),
                ),
                min_size=1,
                max_size=3,
            )
        )
    )
    cards = tuple(
        draw(
            st.lists(
                st.tuples(
                    st.integers(min_value=0, max_value=len(clientes) - 1),
                    st.sampled_from(("sugerida", "sugerida", "aprovada")),
                    st.sampled_from((10.0, 10.0, 10.0, 5.0)),
                ),
                min_size=1,
                max_size=4,
            )
        )
    )
    passo = st.builds(
        Passo,
        card=st.integers(min_value=0, max_value=len(cards) - 1),
        acao=st.sampled_from(PESOS_DAS_ACOES),
        texto=st.one_of(st.none(), st.none(), TEXTOS_VALIDOS, TEXTOS_INVALIDOS),
        versao_ok=st.sampled_from((True,) * 9 + (False,)),
        dia=st.sampled_from(DIAS),
    )
    return Cenario(clientes, cards, tuple(draw(st.lists(passo, min_size=1, max_size=14))))


# --------------------------------------------------------------------------- modelo
@dataclass
class Modelo:
    """O que deveria estar gravado, calculado sem a produção (só o S6 como juiz do texto)."""

    estado: dict[str, str]
    versao: dict[str, int]
    texto: dict[str, str]
    linhas: dict[str, dict[str, Any]] = field(default_factory=dict)
    opt_out: set[str] = field(default_factory=set)
    reviews: list[dict[str, str]] = field(default_factory=list)
    contaminacao: list[tuple[str, str, bool]] = field(default_factory=list)
    #: Campos do efeito em cada ``acao_registrada``, na ordem.
    detalhes: list[dict[str, Any]] = field(default_factory=list)
    aceitas: int = 0


#: Campos que o Serviço de Ações põe em ``acao_registrada``; o resto vem do efeito.
CAMPOS_DO_SERVICO = frozenset(
    {
        "tipo",
        "id_acao",
        "card_id",
        "versao_card_anterior",
        "versao_card_nova",
        "estado_anterior",
        "estado_novo",
        "texto_editado",
        "feedback",
    }
)
ACOES_COM_EFEITO_NO_CONTROLE = frozenset({"aprovar", "editar", "rejeitar", "confirmar_reativacao"})


def _payload(passo: Passo) -> PayloadAcao:
    """Texto só nas ações que o aceitam (``editar`` sempre leva um), para o payload ser válido."""
    if passo.acao == "editar":
        return PayloadAcao(texto_editado=passo.texto or FRASES_SEGURAS[0])
    if passo.acao == "aprovar":
        return PayloadAcao(texto_editado=passo.texto)
    return PayloadAcao()


def _bloqueado(cliente: Cliente, pseudo_: str, modelo: Modelo, dia: date) -> bool:
    if pseudo_ in modelo.opt_out:
        return True
    if cliente.contato == "ate_31":
        return dia > VALIDADE_ATE_31
    return cliente.contato != "liberado"


def _esperado(
    passo: Passo,
    card: Mapping[str, Any],
    cliente: Cliente,
    modelo: Modelo,
) -> tuple[str, str | None]:
    """``("aceita", None)`` ou ``(codigo, motivo)`` na ordem de validação do contrato."""
    card_id = str(card["card_id"])
    if not passo.versao_ok:
        return "CONFLITO_VERSAO", "versao_desatualizada"
    estado = modelo.estado[card_id]
    if passo.acao != "feedback_util" and passo.acao not in DESTINO_DO_DESIGN.get(
        (TIPO, estado), {}
    ):
        return "ACAO_NAO_PERMITIDA", "fora_de_acoes_permitidas"
    texto = _payload(passo).texto_editado
    corpo = card["corpo"]
    if texto is not None and not revalidar_texto_editado(texto.strip(), corpo, CONFIG_S6).valida:
        return "VALIDACAO_TEXTO", None
    if passo.acao in {"feedback_util", "registrar_pedido_opt_out"}:
        return "aceita", None
    if cliente.controle:
        # Como o tratamento sem Opt_In: só ``aprovar`` e ``editar`` conferem contato (RA-P6).
        if passo.acao in {"aprovar", "editar"}:
            return "ACAO_NAO_PERMITIDA", "contato_bloqueado"
        return "aceita", None
    pseudo_ = str(corpo["cliente_pseudo"])
    if passo.acao in {"aprovar", "editar"} and _bloqueado(cliente, pseudo_, modelo, passo.dia):
        return "ACAO_NAO_PERMITIDA", "contato_bloqueado"
    if (
        passo.acao == "aprovar"
        and texto is None
        and not revalidar_texto_editado(modelo.texto[card_id], corpo, CONFIG_S6).valida
    ):
        return "VALIDACAO_TEXTO", None
    return "aceita", None


def _aplicar(passo: Passo, card: Mapping[str, Any], cliente: Cliente, modelo: Modelo) -> None:
    card_id = str(card["card_id"])
    pseudo_ = str(card["corpo"]["cliente_pseudo"])
    mensagem_id = str(card["corpo"]["mensagem_id"])
    modelo.aceitas += 1
    if passo.acao == "feedback_util":
        modelo.detalhes.append({})
        return
    modelo.versao[card_id] += 1
    destino = DESTINO_DO_DESIGN[(TIPO, modelo.estado[card_id])][passo.acao]
    modelo.estado[card_id] = destino
    texto = _payload(passo).texto_editado
    if texto is not None:
        modelo.texto[card_id] = texto.strip()
    if passo.acao == "registrar_pedido_opt_out":
        modelo.detalhes.append({"mensagem_id": mensagem_id, "opt_out_origem": "cliente"})
        modelo.opt_out.add(pseudo_)
    else:
        detalhes: dict[str, Any] = {"mensagem_id": mensagem_id, "estado_mensagem": destino}
        if passo.acao == "confirmar_reativacao":
            # X4: o contato confirmado depois de um opt-out fica marcado no log.
            detalhes["contato_apos_opt_out"] = pseudo_ in modelo.opt_out or (
                cliente.contato == "opt_out"
            )
        modelo.detalhes.append(detalhes)
    if cliente.controle:
        return  # o controle nunca ganha linha de mensagem nem log do Reviews (R-16)
    linha = modelo.linhas.setdefault(
        card_id,
        {"cliente_pseudo": pseudo_, "texto_aprovado": None, "aprovada_em": None},
    )
    linha["estado"] = destino
    if destino == "rejeitada":
        linha["texto_aprovado"] = None  # X3: minimização
    if passo.acao == "aprovar":
        linha["texto_aprovado"] = modelo.texto[card_id]
        linha["aprovada_em"] = passo.dia
    if passo.acao == "confirmar_reativacao":
        # O mês é o da aprovação (S3-P6); sem linha anterior, o da confirmação.
        linha["aprovada_em"] = linha["aprovada_em"] or passo.dia
        modelo.reviews.append(
            {
                "cliente_pseudo": pseudo_,
                "mensagem_id": str(card["corpo"]["mensagem_id"]),
                "card_id": card_id,
                "seller_id": SELLER,
                "correlacao": "c-20-3",
            }
        )


# --------------------------------------------------------------------------- montagem
@dataclass
class Mundo:
    dia: list[date]
    efeitos: EfeitosDaReativacaoEmMemoria
    cards: RepositorioCardsEmMemoria
    repo_log: RepositorioLogEmMemoria
    servico: Any


def _mundo(cenario: Cenario) -> tuple[Mundo, list[dict[str, Any]]]:
    pseudos = [pseudo(10 + i) for i in range(len(cenario.clientes))]
    dia = [DATA_DA_ACAO]
    efeitos = EfeitosDaReativacaoEmMemoria(
        INSTANTE,
        controle=[p for p, c in zip(pseudos, cenario.clientes, strict=True) if c.controle],
        data_referencia=lambda: dia[0],
    )
    for p, c in zip(pseudos, cenario.clientes, strict=True):
        if c.contato in {"liberado", "reclamacao"}:
            efeitos.politica.liberar(p)
        elif c.contato == "ate_31":
            efeitos.politica.liberar(p, validade=VALIDADE_ATE_31)
        elif c.contato == "vencido":
            efeitos.politica.liberar(p, validade=date(2018, 8, 20))  # antes de toda ação
        elif c.contato == "opt_out":
            efeitos.politica.linhas[p] = {"opt_in": False, "opt_in_validade": None, "opt_out": True}
        if c.contato == "reclamacao":
            efeitos.politica.linhas[p]["reclamacao_em_aberto"] = True
    cards = [
        card_da_reativacao(f"card-reativacao-{n:04d}", pseudos[cliente], estado=estado, piso=piso)
        for n, (cliente, estado, piso) in enumerate(cenario.cards)
    ]
    repo_log = RepositorioLogEmMemoria()
    log = LogEstruturado(repo_log, relogio=lambda: INSTANTE)
    repositorio = RepositorioCardsEmMemoria(cards)
    servico = montar_servico_acoes(
        log=log,
        repositorio_cards=repositorio,
        correlacao=lambda: "c-20-3",
        instante=lambda: INSTANTE,
        validador_texto=montar_validador_texto(ConfigValidadorReview(), CONFIG_S6),
        efeitos_reativacao=efeitos.efeitos,
    )
    return Mundo(dia, efeitos, repositorio, repo_log, servico), cards


def _linhas_gravadas(mundo: Mundo) -> dict[str, dict[str, Any]]:
    return {
        card_id: {k: r[k] for k in ("cliente_pseudo", "estado", "texto_aprovado", "aprovada_em")}
        for card_id, r in mundo.efeitos.mensagens.linhas.items()
    }


def _conferir(mundo: Mundo, modelo: Modelo, controle: set[str]) -> None:
    assert _linhas_gravadas(mundo) == modelo.linhas
    assert not {r["cliente_pseudo"] for r in mundo.efeitos.mensagens.linhas.values()} & controle
    assert mundo.efeitos.opt_out.clientes == modelo.opt_out
    assert all(
        (r["origem"], r["responsavel"]) == ("cliente", SELLER) for r in mundo.efeitos.opt_out.linhas
    )
    assert mundo.efeitos.reviews.entradas == modelo.reviews
    for card_id, estado in modelo.estado.items():
        atual = mundo.cards.obter(card_id)
        assert atual is not None
        assert (atual["estado"], atual["versao_card"]) == (estado, modelo.versao[card_id])
    acoes = [e for e in mundo.repo_log.consultar() if e.evento == "acao_registrada"]
    assert len(acoes) == modelo.aceitas
    assert [
        {k: v for k, v in e.acao.items() if k not in CAMPOS_DO_SERVICO} for e in acoes
    ] == modelo.detalhes
    assert [
        (e["cliente_pseudo"], e["acao"], e["recusada"]) for e in mundo.efeitos.contaminacao.entradas
    ] == modelo.contaminacao


# Feature: olist-ai-agents-marketplace, Property 56: Toda ação é registrada e nenhuma envia.
# Feature: olist-frontend-identidade-visual, Property F2: Ações seguem o ciclo de vida.
# Feature: olist-frontend-identidade-visual, Property F4: Concorrência de versão.
# Feature: olist-frontend-identidade-visual, Property F5: Texto editado sempre revalidado.
@settings(max_examples=200, suppress_health_check=[HealthCheck.too_slow])
@given(cenario=cenarios())
@example(  # Opt_In válido até o próprio dia (31/ago) e vencido no dia seguinte (01/set)
    cenario=Cenario(
        clientes=(Cliente(controle=False, contato="ate_31"),),
        cards=((0, "sugerida", 10.0), (0, "sugerida", 10.0)),
        passos=(
            Passo(0, "aprovar", None, True, date(2018, 8, 31)),
            Passo(1, "editar", FRASES_SEGURAS[0], True, date(2018, 9, 1)),
            Passo(0, "confirmar_reativacao", None, True, date(2018, 9, 1)),
        ),
    )
)
def test_acoes_da_reativacao_gravam_so_o_que_o_modelo_manda(cenario: Cenario) -> None:
    """Toda ação aceita grava a mensagem com o estado do design e uma ``acao_registrada``; a
    recusada (versão velha, fora do ciclo de vida, texto reprovado no S6, contato bloqueado,
    Grupo_Controle) não deixa linha, opt-out, log do Reviews nem versão nova. O opt-out vale também
    no controle e bloqueia o ``aprovar`` e o ``editar`` dos outros Cards do cliente. Nada é enviado.
    """
    mundo, cards = _mundo(cenario)
    controle = {
        str(card["corpo"]["cliente_pseudo"])
        for card, (cliente, _, _) in zip(cards, cenario.cards, strict=True)
        if cenario.clientes[cliente].controle
    }
    modelo = Modelo(
        estado={str(c["card_id"]): str(c["estado"]) for c in cards},
        versao={str(c["card_id"]): int(c["versao_card"]) for c in cards},
        texto={str(c["card_id"]): str(c["corpo"]["mensagem"]["texto"]) for c in cards},
    )
    espiao = EspiaoDeEnvio()
    with espiao.ativo():
        for n, passo in enumerate(cenario.passos):
            card = mundo.cards.obter(str(cards[passo.card]["card_id"]))
            assert card is not None
            cliente = cenario.clientes[cenario.cards[passo.card][0]]
            mundo.dia[0] = passo.dia
            esperado = _esperado(passo, card, cliente, modelo)
            versao = int(card["versao_card"]) + (0 if passo.versao_ok else 1)
            pedido = PedidoAcao(
                id_acao=f"3f1c2d54-8a7e-4b0e-9d6a-{n:012d}",
                tipo=passo.acao,
                card_id=str(card["card_id"]),
                versao_card=versao,
                payload=_payload(passo),
                usuario_id=USUARIO,
                seller_id=SELLER,
                correlacao="c-20-3",
            )
            try:
                mundo.servico.registrar(pedido)
                obtido: tuple[str, str | None] = ("aceita", None)
            except ErroAcao as erro:
                motivo = erro.detalhes[0].get("motivo") if erro.detalhes else None
                obtido = (
                    erro.codigo.value,
                    None if erro.codigo.value == "VALIDACAO_TEXTO" else motivo,
                )
                texto = pedido.payload.texto_editado
                assert texto is None or texto.strip() not in json.dumps(
                    [
                        erro.mensagem,
                        [{k: v for k, v in d.items() if k != "card_atual"} for d in erro.detalhes],
                    ],
                    ensure_ascii=False,
                )
            event(f"{passo.acao}: {esperado[0]} {esperado[1] or ''}".strip())
            assert obtido == esperado, (passo, esperado, obtido)
            chegou_ao_efeito = esperado in {
                ("aceita", None),
                ("ACAO_NAO_PERMITIDA", "contato_bloqueado"),
            }
            if cliente.controle and passo.acao in ACOES_COM_EFEITO_NO_CONTROLE and chegou_ao_efeito:
                modelo.contaminacao.append(
                    (
                        str(card["corpo"]["cliente_pseudo"]),
                        passo.acao,
                        passo.acao in {"aprovar", "editar"},
                    )
                )
            if esperado[0] == "aceita":
                _aplicar(passo, card, cliente, modelo)
            _conferir(mundo, modelo, controle)
    assert espiao.chamadas == []
    # O log leva o tipo e o alvo, nunca o texto que o seller digitou.
    log = json.dumps(
        [(e.acao, e.detalhes, e.resultado) for e in mundo.repo_log.consultar()],
        ensure_ascii=False,
        default=str,
    )
    for passo in cenario.passos:
        texto = _payload(passo).texto_editado
        assert texto is None or texto.strip() not in log
    # Limite mensal (R-17): o S3 conta na tabela só o que o modelo diz que foi aprovado em cada
    # mês civil, pela data da aprovação, de agosto (até o dia 31) e de setembro (dia 1).
    contador = ContadorMensagensPorFuncao(mundo.efeitos.mensagens.aprovadas_entre)
    clientes = {str(c["corpo"]["cliente_pseudo"]) for c in cards}
    for fim in (date(2018, 8, 31), date(2018, 9, 1)):
        contagem = contar_no_mes(
            contador.mensagens(clientes, inicio=fim.replace(day=1), fim=fim),
            data_referencia=fim,
        )
        esperado_mes: dict[str, int] = {}
        for linha in modelo.linhas.values():
            no_mes = linha["aprovada_em"] is not None and linha["aprovada_em"].month == fim.month
            if linha["estado"] in {"aprovada", "contato_confirmado"} and no_mes:
                p = linha["cliente_pseudo"]
                esperado_mes[p] = esperado_mes.get(p, 0) + 1
        assert contagem == esperado_mes, fim


# --------------------------------------------------------------------------- controle x tratamento
@dataclass(frozen=True)
class Gemeos:
    """Um Card de um cliente do controle e o mesmo Card de um gêmeo do tratamento sem Opt_In."""

    contato_controle: str
    contato_tratamento: str
    estado: str
    piso: float
    passos: tuple[Passo, ...]


@st.composite
def gemeos(draw: st.DrawFn) -> Gemeos:
    passo = st.builds(
        Passo,
        card=st.just(0),
        acao=st.sampled_from((*ACOES, "feedback_util")),
        texto=st.one_of(st.none(), st.none(), TEXTOS_VALIDOS, TEXTOS_INVALIDOS),
        versao_ok=st.sampled_from((True,) * 9 + (False,)),
        dia=st.sampled_from(DIAS),
    )
    return Gemeos(
        contato_controle=draw(st.sampled_from(CONTATOS)),
        contato_tratamento=draw(st.sampled_from(("sem_opt_in", "vencido"))),
        estado=draw(st.sampled_from(("sugerida", "aprovada"))),
        piso=draw(st.sampled_from((10.0, 10.0, 5.0))),
        passos=tuple(draw(st.lists(passo, min_size=1, max_size=4))),
    )


def _resposta_sem_cliente(mundo: Mundo, pedido: PedidoAcao, cliente_pseudo: str) -> Any:
    """``("aceita", resposta)`` ou ``(codigo, mensagem, detalhes)``, com o pseudônimo trocado."""
    try:
        saida: Any = ("aceita", mundo.servico.registrar(pedido))
    except ErroAcao as erro:
        saida = (erro.codigo.value, erro.mensagem, erro.detalhes)
    return json.loads(json.dumps(saida, default=str).replace(cliente_pseudo, "<cliente>"))


# Feature: olist-ai-agents-marketplace, Property 56: Toda ação é registrada e nenhuma envia.
# Feature: olist-frontend-identidade-visual, Property F2: Ações seguem o ciclo de vida.
@settings(max_examples=200, suppress_health_check=[HealthCheck.too_slow])
@given(caso=gemeos())
@example(  # X1: ``rejeitar`` aceito nos dois grupos, com o controle com Opt_In válido
    caso=Gemeos("liberado", "sem_opt_in", "sugerida", 10.0, (Passo(0, "rejeitar", None, True),))
)
@example(  # X1: ``aprovar`` recusado e ``confirmar_reativacao`` aceito nos dois grupos
    caso=Gemeos(
        "liberado",
        "vencido",
        "aprovada",
        10.0,
        (Passo(0, "confirmar_reativacao", None, True),),
    )
)
@example(
    caso=Gemeos(
        "liberado",
        "sem_opt_in",
        "sugerida",
        10.0,
        (Passo(0, "aprovar", None, True), Passo(0, "editar", FRASES_SEGURAS[0], True)),
    )
)
def test_controle_responde_como_o_tratamento_sem_opt_in(caso: Gemeos) -> None:
    """R-16, Req 22.11, RA-P6 (X1): em cada passo, o cliente do controle (com qualquer política de
    contato) recebe a mesma resposta (código, mensagem, detalhes, Card) que um gêmeo do tratamento
    sem Opt_In ou com Opt_In vencido. O controle nunca ganha linha nem log do Reviews."""
    mundos = []
    for controle, contato in ((True, caso.contato_controle), (False, caso.contato_tratamento)):
        cenario = Cenario(
            clientes=(Cliente(controle=controle, contato=contato),),
            cards=((0, caso.estado, caso.piso),),
            passos=caso.passos,
        )
        mundos.append(_mundo(cenario)[0])
    controle, tratamento = mundos
    cliente = pseudo(10)  # ``_mundo`` dá o mesmo pseudônimo aos dois; o grupo é que muda
    assert controle.efeitos.grupo.controle == {cliente}
    assert tratamento.efeitos.grupo.controle == set()
    espiao = EspiaoDeEnvio()
    with espiao.ativo():
        for n, passo in enumerate(caso.passos):
            respostas = []
            for mundo in (controle, tratamento):
                mundo.dia[0] = passo.dia
                atual = mundo.cards.obter("card-reativacao-0000")
                assert atual is not None
                pedido = PedidoAcao(
                    id_acao=f"3f1c2d54-8a7e-4b0e-9d6a-{n:012d}",
                    tipo=passo.acao,
                    card_id="card-reativacao-0000",
                    versao_card=int(atual["versao_card"]) + (0 if passo.versao_ok else 1),
                    payload=_payload(passo),
                    usuario_id=USUARIO,
                    seller_id=SELLER,
                    correlacao="c-20-3",
                )
                respostas.append(_resposta_sem_cliente(mundo, pedido, cliente))
            event(f"{passo.acao}: {respostas[1][0]}")
            assert respostas[0] == respostas[1], (passo, respostas)
    assert espiao.chamadas == []
    assert controle.efeitos.mensagens.linhas == {}
    assert controle.efeitos.reviews.entradas == []
