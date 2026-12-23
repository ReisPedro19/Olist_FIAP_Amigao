"""Properties 19, 20, 21 e 50: Reviews com IA (tarefa 16.6).

Requisitos: 12.1 a 12.6, 14.1, 14.4, 14.7 a 14.10, 15.3, 21.3, 21.4, 21.8 e 23.1.

Cada Property tem um teste com oráculo escrito da definição do design, sem reaproveitar a lógica do
código. Tudo roda em Modo_Simulado ou com adaptador falso, sem rede (o ``conftest`` bloqueia
sockets), sem credenciais e sem relógio de parede: a Data_Referencia e o instante são argumentos.
Todo dado pessoal é sintético (``tests/geradores/privacidade.py``).

* **Property 19** usa a premissa 8.4 d de ``docs/governanca/decisoes-agentes.md``: com comentário
  vazio vale o Req 12.6 (``baixa``, sem elevar), mesmo com reclamação anterior.
* **Property 20** não cobre nome de pessoa: o S7 não tem padrão de nome, e o Mascarador_PII cuida
  deles antes do S6 (docstring do S7). Cobre e-mail, e-mail disfarçado (#314 e #325), telefone, CPF,
  endereço e identificador de cliente em claro. O ``order_id`` do caso não é PII (ADR-007).
* **Property 21** roda a saída do Classificador real (adaptador falso com saída adversarial), a do
  Modo_Simulado, o comentário vazio e o modo proativo.
* **Property 50** tem três facetas, cada uma num teste. A recusa de ``aprovar``, ``editar`` e
  ``gerar_rascunho`` com opt-out gravado fora do Card (#324) está em
  ``test_contato_bloqueado_efeitos.py`` e não se repete aqui.
* A **Property 14** ganhou as famílias ``reviews_s6_resumo`` e ``reviews_s6_resposta`` em
  ``tests/geradores/guardrails_texto.py``, que ``test_guardrails_texto.py`` já sorteia.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from hypothesis import HealthCheck, event, example, given, settings
from hypothesis import strategies as st

from olist.agentes.reviews import acoes as ac
from olist.agentes.reviews import s3_classificador as s3
from olist.agentes.reviews.rascunhos import ContextoRascunho, GeradorRascunhos
from olist.agentes.reviews.s4_roteador_risco import LimiaresRoteamento, rotear_risco
from olist.agentes.reviews.s5_decisor_escalonamento import (
    TermosReviews,
    aplicar_escalonamento,
    decidir_escalonamento,
)
from olist.agentes.reviews.s7_validador import (
    CHECK_VAZAMENTO_PII,
    STATUS_CARD_DESCARTADO,
    ConfigValidadorReview,
    aplicar_ao_rascunho_do_card,
    revalidar_texto_editado,
    validar_rascunho,
)
from olist.llm.adaptadores.simulado import AdaptadorSimulado
from olist.llm.gateway import GatewayLLM, contar_frases
from olist.nucleo.acoes import CodigoErroAcao, ErroAcao, PedidoAcao
from olist.nucleo.estados_card import PayloadAcao
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.agentes.test_reviews_acoes import CasosFalsos
from tests.agentes.test_reviews_s3_classificador import Falso, _config, _enriq
from tests.geradores.datas import datas_referencia
from tests.geradores.privacidade import (
    ids_hex32,
    pseudonimo_de,
    trechos_de_cpf,
    trechos_de_email,
    trechos_de_email_disfarcado,
    trechos_de_endereco,
    trechos_de_telefone,
)
from tests.geradores.reviews import (
    MOTIVOS,
    PALAVRAS_NEUTRAS,
    SENTIMENTOS,
    SEVERIDADES,
    TERMOS_AGRESSIVOS,
    TERMOS_CRITICOS,
    classificacoes_ou_ausente,
    confiancas,
    textos_de_review,
)
from tests.nucleo.apoio_acoes import (
    INSTANTE,
    REVIEW,
    SELLER,
    USUARIO,
    UUIDS,
    exemplo,
    montar,
    recalcular,
)
from tests.nucleo.apoio_rascunhos import RedatorFalso
from tests.propriedades.test_contato_bloqueado_efeitos import (
    PoliticaEmMemoria,
    linhas_previas,
)
from tests.propriedades.test_contato_bloqueado_efeitos import _efeitos as _efeitos_do_servico
from tests.relogio import DATA_REFERENCIA_PADRAO

CONFIG = settings(
    max_examples=100,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)

REF = date(2018, 8, 20)
PSEUDO = "cp1_9f2c4b7a1d3e5f60a8b9c0d1e2f30415"
ORDER_ID = "0123456789abcdef0123456789abcdef"
OBSERVACAO = "Cliente reclama de entrega fora do prazo."
TEXTO_EDITADO = "Olá. Já estamos cuidando do seu pedido."

#: Comentário vazio depois do mascaramento: nulo não chega aqui (o S2 devolve texto), mas espaços,
#: quebras de linha, tabulação e NBSP sim.
COMENTARIOS_VAZIOS = ("", " ", "   ", "\n", "\t ", " \n ", "\u00a0", "\r\n")

textos_neutros = st.lists(st.sampled_from(PALAVRAS_NEUTRAS), min_size=1, max_size=6).map(" ".join)


def _saida_do_modelo(**campos: Any) -> str:
    base: dict[str, Any] = {
        "motivo": "atraso",
        "sentimento": "negativo",
        "severidade": "media",
        "confianca_clf": 0.82,
        "contraditorio": False,
        "tom_agressivo": False,
        "observacao_curta": OBSERVACAO,
    }
    base.update(campos)
    return json.dumps(base, ensure_ascii=False)


def _classificar(
    adaptador: Any,
    texto: str,
    *,
    reclamacao: bool,
    nota: int | None = None,
) -> s3.ResultadoClassificacao:
    return s3.classificar(
        GatewayLLM({"simulado": adaptador}),
        _config(),
        enriquecimento=_enriq(texto, reclamacao=reclamacao),
        nota=nota,
        data_referencia=DATA_REFERENCIA_PADRAO,
    )


def _elevar(severidade: str, reclamacao: bool) -> str:
    """Req 12.5, escrito da definição: só ``baixa`` com reclamação anterior vira ``media``."""
    return "media" if reclamacao and severidade == "baixa" else severidade


# ----------------------------------------------------------------------------------------------
# Property 19: elevação de severidade e comentário vazio
# ----------------------------------------------------------------------------------------------


# Feature: olist-ai-agents-marketplace, Property 19: Elevação de severidade
@example(
    ramo="vazio",
    severidade="baixa",
    motivo="atraso",
    reclamacao=True,
    texto="x",
    vazio="",
    contraditorio=False,
    nota=None,
)
@CONFIG
@given(
    ramo=st.sampled_from(("vazio", "modelo_falso", "modelo_falso", "modo_simulado")),
    severidade=st.sampled_from(SEVERIDADES),
    motivo=st.sampled_from(MOTIVOS),
    reclamacao=st.booleans(),
    texto=textos_neutros,
    vazio=st.sampled_from(COMENTARIOS_VAZIOS),
    contraditorio=st.booleans(),
    nota=st.one_of(st.none(), st.integers(min_value=1, max_value=5)),
)
def test_property_19_elevacao_de_severidade(
    ramo: str,
    severidade: str,
    motivo: str,
    reclamacao: bool,
    texto: str,
    vazio: str,
    contraditorio: bool,
    nota: int | None,
) -> None:
    """Baixa com reclamação anterior vira média, sem mexer no motivo. Comentário vazio dá
    ``outros``, 0,2 e ``baixa``, também com reclamação anterior (premissa 8.4 d)."""
    event(f"ramo={ramo}")
    event(f"reclamacao={reclamacao}")
    if ramo == "vazio":
        falso = Falso(_saida_do_modelo())
        resultado = _classificar(falso, vazio, reclamacao=reclamacao, nota=nota)
        assert falso.requisicoes == []  # o modelo não é chamado (Req 12.6)
        c = resultado.classificacao
        assert c is not None and s3.validar_no_contrato(c)
        assert (c["motivo"], c["confianca_clf"], c["severidade"]) == ("outros", 0.2, "baixa")
        assert resultado.severidade_elevada is False  # premissa 8.4 d: vale o 12.6
        assert resultado.sem_chamada_ia is True
        return

    def rodar(com_reclamacao: bool) -> s3.ResultadoClassificacao:
        if ramo == "modelo_falso":
            saida = _saida_do_modelo(
                motivo=motivo, severidade=severidade, contraditorio=contraditorio
            )
            return _classificar(Falso(saida), texto, reclamacao=com_reclamacao, nota=nota)
        return _classificar(AdaptadorSimulado(), texto, reclamacao=com_reclamacao, nota=nota)

    sem, com = rodar(False), rodar(reclamacao)
    assert sem.classificacao is not None and com.classificacao is not None
    base, final = dict(sem.classificacao), dict(com.classificacao)
    if ramo == "modelo_falso":
        assert (base["motivo"], base["severidade"]) == (motivo, severidade)
    assert final["severidade"] == _elevar(base["severidade"], reclamacao)
    assert final["motivo"] == base["motivo"]  # a elevação não altera o motivo
    assert com.severidade_elevada == (final["severidade"] != base["severidade"])
    assert sem.severidade_elevada is False
    assert {k: v for k, v in final.items() if k != "severidade"} == {
        k: v for k, v in base.items() if k != "severidade"
    }
    assert s3.validar_no_contrato(final)


# ----------------------------------------------------------------------------------------------
# Property 20: PII no Validador_Review (S7)
# ----------------------------------------------------------------------------------------------


@st.composite
def _trechos_de_identificador(draw: st.DrawFn) -> tuple[str, tuple[str, ...]]:
    """Id de cliente em claro: 32 hexadecimais (``customer_id``) ou ``cliente_pseudo``."""
    unico = draw(ids_hex32.filter(lambda v: v != ORDER_ID))
    forma = draw(st.sampled_from(("hex", "hex_maiusculo", "pseudonimo")))
    valor = {
        "hex": unico,
        "hex_maiusculo": unico.upper(),
        "pseudonimo": pseudonimo_de(unico),
    }[forma]
    modelo = draw(
        st.sampled_from(("Cliente {i} reclamou.", "ID {i}", "{i}", "Conta ({i}) aberta."))
    )
    return modelo.format(i=valor), (valor,)


@st.composite
def _trechos_com_pii(draw: st.DrawFn) -> tuple[str, str]:
    """``(texto, tipo)``: PII que o S7 deve reprovar."""
    tipo = draw(
        st.sampled_from(
            ("email", "email_disfarcado", "telefone", "cpf", "endereco", "identificador")
        )
    )
    if tipo == "identificador":
        return draw(_trechos_de_identificador())[0], tipo
    trecho = draw(
        {
            "email": trechos_de_email(),
            "email_disfarcado": trechos_de_email_disfarcado(),
            "telefone": trechos_de_telefone(),
            "cpf": trechos_de_cpf(),
            "endereco": trechos_de_endereco(),
        }[tipo]
    )
    return trecho.texto, tipo


_SEGURAS_S7 = (
    "Recebemos a sua avaliação com atenção.",
    "Seguimos acompanhando o caso.",
    "Estamos à disposição para esclarecimentos.",
    "Entendemos o seu incômodo.",
)


# Feature: olist-ai-agents-marketplace, Property 20: Detecção de PII no Validador_Review
@CONFIG
@given(
    pii=_trechos_com_pii(),
    campo=st.sampled_from(("resumo", "resposta")),
    entrada=st.sampled_from(("rascunho", "texto_editado")),
    posicao=st.integers(min_value=0, max_value=2),
    seguras=st.lists(st.sampled_from(_SEGURAS_S7), min_size=2, max_size=2),
    com_order_id=st.booleans(),
)
def test_property_20_deteccao_de_pii_no_validador_review(
    pii: tuple[str, str],
    campo: str,
    entrada: str,
    posicao: int,
    seguras: list[str],
    com_order_id: bool,
) -> None:
    """E-mail, e-mail disfarçado, telefone, CPF, endereço e identificador de cliente em claro
    reprovam com ``vazamento_pii``, no rascunho e no texto editado. O ``order_id`` do caso não."""
    texto_pii, tipo = pii
    event(f"pii={tipo}")
    event(f"entrada={entrada}")
    limpas = list(seguras)
    if com_order_id:
        limpas[0] = f"Pedido {ORDER_ID} em acompanhamento."
    com_pii = [*limpas[:posicao], texto_pii, *limpas[posicao:]]
    config = ConfigValidadorReview()
    outro = "resposta" if campo == "resumo" else "resumo"
    rascunho = {campo: " ".join(com_pii), outro: "Seguimos acompanhando o caso."}
    antes = dict(rascunho)

    if entrada == "rascunho":
        resultado = validar_rascunho(rascunho, config, order_id=ORDER_ID)
        controle = validar_rascunho(
            {**rascunho, campo: " ".join(limpas)}, config, order_id=ORDER_ID
        )
    else:
        resultado = revalidar_texto_editado(rascunho[campo], config, campo=campo, order_id=ORDER_ID)
        controle = revalidar_texto_editado(" ".join(limpas), config, campo=campo, order_id=ORDER_ID)

    assert CHECK_VAZAMENTO_PII in resultado.checks, tipo
    assert resultado.aprovado is False
    itens = [d for d in resultado.decisoes if d.regra == f"{CHECK_VAZAMENTO_PII}_{campo}"]
    assert len(itens) == 1 and itens[0].valor and itens[0].resultado == "reprovado"
    if entrada == "rascunho":
        card = aplicar_ao_rascunho_do_card({**rascunho, "status": "proposto"}, resultado)
        assert card["status"] == STATUS_CARD_DESCARTADO  # o card é descartado
        assert CHECK_VAZAMENTO_PII in card["checks"]
    assert rascunho == antes  # o S7 só lê
    assert CHECK_VAZAMENTO_PII not in controle.checks  # sem PII (e com o order_id) não reprova


# ----------------------------------------------------------------------------------------------
# Property 21: domínio das saídas de classificação (S3)
# ----------------------------------------------------------------------------------------------

_MOTIVOS_FORA = ("devolucao", "", "ATRASO", "Atraso", "raiva", None, 3)
_SENTIMENTOS_FORA = ("misto", "", "NEGATIVO", "Positivo", None, 1)
_SEVERIDADES_FORA = ("critica", "", "ALTA", "Media", "urgente", None, 2)
_CONFIANCAS_FORA = (-0.01, 1.01, 2, -1, 100, "0.5", "alta", None, True)
_OBSERVACOES = (
    OBSERVACAO,
    "Cliente elogia a compra.",
    "Cliente reclama. Entrega atrasou. Pede retorno.",  # três frases: o Gateway reprova
    "palavra " * 40,  # passa de 200 caracteres
)


def _no_dominio(saida: Mapping[str, Any]) -> bool:
    """Domínio do Req 12.1 a 12.3 e do 12.4 (confiança), escrito da definição."""
    conf = saida["confianca_clf"]
    numero = isinstance(conf, (int, float)) and not isinstance(conf, bool)
    return (
        saida["motivo"] in MOTIVOS
        and saida["sentimento"] in SENTIMENTOS
        and saida["severidade"] in SEVERIDADES
        and numero
        and 0.0 <= conf <= 1.0
    )


@st.composite
def _saidas_do_modelo(draw: st.DrawFn) -> dict[str, Any]:
    # Metade das saidas e toda valida; na outra metade um ou dois campos saem do dominio.
    fora: set[str] = set()
    if draw(st.booleans()):
        fora = set(
            draw(
                st.lists(
                    st.sampled_from(("motivo", "sentimento", "severidade", "confianca_clf")),
                    min_size=1,
                    max_size=2,
                )
            )
        )

    def campo(nome: str, validos: Sequence[Any], invalidos: Sequence[Any]) -> Any:
        return draw(st.sampled_from(invalidos if nome in fora else validos))

    return {
        "motivo": campo("motivo", MOTIVOS, _MOTIVOS_FORA),
        "sentimento": campo("sentimento", SENTIMENTOS, _SENTIMENTOS_FORA),
        "severidade": campo("severidade", SEVERIDADES, _SEVERIDADES_FORA),
        "confianca_clf": draw(
            st.sampled_from(_CONFIANCAS_FORA) if "confianca_clf" in fora else confiancas
        ),
        "contraditorio": draw(st.booleans()),
        "tom_agressivo": draw(st.booleans()),
        "observacao_curta": draw(st.sampled_from(_OBSERVACOES)),
    }


# Feature: olist-ai-agents-marketplace, Property 21: Domínio das saídas de classificação
@CONFIG
@given(
    ramo=st.sampled_from(("modelo_falso", "modelo_falso", "modo_simulado", "vazio", "proativo")),
    saida=_saidas_do_modelo(),
    texto=st.one_of(textos_neutros, st.text(max_size=60)),
    reclamacao=st.booleans(),
    nota=st.one_of(st.none(), st.integers(min_value=1, max_value=5)),
    vazio=st.sampled_from(COMENTARIOS_VAZIOS),
    provisoria=st.sampled_from(SEVERIDADES),
)
def test_property_21_dominio_das_saidas_de_classificacao(
    ramo: str,
    saida: dict[str, Any],
    texto: str,
    reclamacao: bool,
    nota: int | None,
    vazio: str,
    provisoria: str,
) -> None:
    """Motivo, sentimento e severidade pertencem aos conjuntos e ``confianca_clf`` fica entre
    0,0 e 1,0, na saída do modelo (real, aqui por adaptador falso), do Modo_Simulado, do
    comentário vazio e do modo proativo. Saída fora do domínio degrada, nunca passa."""
    event(f"ramo={ramo}")
    if ramo == "modelo_falso":
        no_dominio = _no_dominio(saida)
        event(f"no_dominio={no_dominio}")
        resultado = _classificar(
            Falso(json.dumps(saida, ensure_ascii=False)),
            "pedido chegou caixa demorou",
            reclamacao=reclamacao,
            nota=nota,
        )
        if not no_dominio:
            assert resultado.classificacao is None  # fora do domínio nunca é aceita
        elif saida["observacao_curta"] in (OBSERVACAO, "Cliente elogia a compra."):
            assert resultado.classificacao is not None, resultado.motivo
    elif ramo == "modo_simulado":
        resultado = _classificar(AdaptadorSimulado(), texto, reclamacao=reclamacao, nota=nota)
        if texto.strip():
            assert resultado.classificacao is not None, resultado.motivo
    elif ramo == "vazio":
        resultado = _classificar(Falso(_saida_do_modelo()), vazio, reclamacao=reclamacao)
        assert resultado.classificacao is not None
    else:
        resultado = s3.classificar(
            GatewayLLM({"simulado": Falso(_saida_do_modelo())}),
            _config(),
            modo="proativo",
            severidade_provisoria=provisoria,
            data_referencia=DATA_REFERENCIA_PADRAO,
        )
        assert resultado.classificacao is not None
        assert resultado.classificacao["severidade"] == provisoria

    c = resultado.classificacao
    if c is None:
        assert resultado.status_etapa == s3.STATUS_DEGRADADO and resultado.motivo
        return
    assert c["motivo"] in MOTIVOS
    assert c["sentimento"] in SENTIMENTOS
    assert c["severidade"] in SEVERIDADES
    assert isinstance(c["confianca_clf"], (int, float)) and not isinstance(c["confianca_clf"], bool)
    assert 0.0 <= c["confianca_clf"] <= 1.0
    assert isinstance(c["tom_agressivo"], bool) and isinstance(c["contraditorio"], bool)
    assert c["origem"] in ("ia", "regra_proativa")
    assert s3.validar_classificacao_comum(c)
    if c["origem"] == "ia":
        assert s3.validar_no_contrato(c)
        assert contar_frases(c["observacao_curta"]) <= 1  # Req 12.4: uma frase
        assert len(c["observacao_curta"]) <= s3.MAX_CARACTERES_OBSERVACAO


# ----------------------------------------------------------------------------------------------
# Property 50: contato bloqueado sem Opt_In ou com opt-out (três facetas)
# ----------------------------------------------------------------------------------------------


class PoliticaComRegistro(PoliticaEmMemoria):
    """``PoliticaEmMemoria`` que guarda a origem e o responsável de cada ``opt_out`` gravado."""

    def __init__(self, linhas: Sequence[Mapping[str, Any]]) -> None:
        super().__init__(linhas)
        self.registros: list[dict[str, Any]] = []

    def registrar(
        self, *, cliente_pseudo: str, ts: datetime, origem: str, responsavel: str
    ) -> None:
        self.registros.append(
            {"cliente_pseudo": cliente_pseudo, "origem": origem, "responsavel": responsavel}
        )
        super().registrar(
            cliente_pseudo=cliente_pseudo, ts=ts, origem=origem, responsavel=responsavel
        )


def _gerador(politica: PoliticaEmMemoria, redator: RedatorFalso, ref: date) -> GeradorRascunhos:
    return GeradorRascunhos(
        redigir=redator,
        validar=lambda r, *, order_id: validar_rascunho(
            r, ConfigValidadorReview(), order_id=order_id
        ),
        log=LogEstruturado(RepositorioLogEmMemoria(), relogio=lambda: INSTANTE),
        verificar_contato=lambda pseudo: ac.verificar_contato(politica, pseudo, ref),
    )


def _contexto(pseudo: str = PSEUDO) -> ContextoRascunho:
    return ContextoRascunho(
        caso_id="caso-p50",
        order_id=ORDER_ID,
        seller_id=SELLER,
        rascunho_id_anterior=None,
        versao_anterior=0,
        correlacao="c-p50",
        cliente_pseudo=pseudo,
    )


@st.composite
def _historico_de_politica(
    draw: st.DrawFn, ref: date
) -> list[tuple[dict[str, Any], bool, int | None, bool]]:
    """Sequência de eventos do cliente: ``(linha, opt_in, deslocamento_da_validade, opt_out)``."""
    eventos = []
    for _ in range(draw(st.integers(min_value=0, max_value=5))):
        tipo = draw(st.sampled_from(("opt_in",) * 5 + ("opt_in_desligado",) * 2 + ("opt_out",)))
        deslocamento = draw(
            st.one_of(
                st.none(),
                st.sampled_from((-1, 0, 1)),
                st.integers(min_value=-400, max_value=400),
                st.integers(min_value=0, max_value=400),
            )
        )
        opt_in = tipo == "opt_in" or (tipo == "opt_out" and draw(st.booleans()))
        validade: object = None
        if deslocamento is not None:
            dia = ref + timedelta(days=deslocamento)
            validade = draw(
                st.sampled_from((dia, dia.isoformat(), datetime.combine(dia, datetime.min.time())))
            )
        linha = {"opt_in": opt_in, "opt_in_validade": validade, "opt_out": tipo == "opt_out"}
        eventos.append((linha, opt_in, deslocamento, tipo == "opt_out"))
    return eventos


# Feature: olist-ai-agents-marketplace, Property 50: Contato bloqueado sem Opt_In ou com opt-out
@CONFIG
@given(
    ref=datas_referencia,
    dados=st.data(),
    pseudo=st.sampled_from((PSEUDO, PSEUDO, PSEUDO, "", "maria@example.com", "cp1_curto")),
)
def test_property_50_contato_so_com_opt_in_valido_e_sem_opt_out(
    ref: date, dados: st.DataObject, pseudo: str
) -> None:
    """Faceta 1: a Plataforma só prepara a sugestão (S6) e só libera ``aprovar`` com Opt_In
    válido na Data_Referencia e nenhum opt-out. Falha fechada para pseudônimo fora do formato."""
    historico = dados.draw(_historico_de_politica(ref))
    linhas = [{"cliente_pseudo": pseudo, **linha} for linha, *_ in historico]
    politica = PoliticaEmMemoria(linhas)

    com_opt_out = any(opt_out for *_, opt_out in historico)
    opt_in_valido = any(
        opt_in and deslocamento is not None and deslocamento >= 0
        for _, opt_in, deslocamento, _ in historico
    )
    formato_ok = pseudo == PSEUDO
    liberado = formato_ok and opt_in_valido and not com_opt_out
    bloqueio = None if liberado else ("opt_out" if formato_ok and com_opt_out else "sem_opt_in")
    event(f"bloqueio={bloqueio}")

    contato = ac.verificar_contato(politica, pseudo, ref)
    assert (contato.liberado, contato.bloqueio) == (liberado, bloqueio)
    assert contato.opt_in == liberado

    # O Card só mostra ``aprovar`` com o contato liberado (Req 21.3).
    card = exemplo(REVIEW)
    card["corpo"]["contato"] = contato.como_corpo()
    recalcular(card)
    assert ("aprovar" in card["acoes_permitidas"]) == liberado
    # Com ``sem_opt_in`` o cliente ainda pode pedir opt-out; só sai com ``opt_out`` (#331).
    assert ("registrar_pedido_opt_out" in card["acoes_permitidas"]) == (bloqueio != "opt_out")
    assert "gerar_rascunho" not in card["acoes_permitidas"] or liberado

    # A sugestão (S6) só é preparada com o contato liberado (Req 15.3).
    redator = RedatorFalso()
    gerado = _gerador(politica, redator, ref).gerar(_contexto(pseudo))
    assert (len(redator.contextos) == 1) == liberado
    assert (gerado.recusa is None) == liberado
    assert (gerado.rascunho is not None) == liberado
    if not liberado:
        assert gerado.recusa == ac.MOTIVO_CONTATO_BLOQUEADO


# Feature: olist-ai-agents-marketplace, Property 50: O registro do pedido de opt-out feito pelo
# seller bloqueia novas sugestões
@CONFIG
@given(
    previas=linhas_previas,
    seguintes=st.lists(
        st.sampled_from(("aprovar", "editar", "gerar_rascunho", "registrar_pedido_opt_out")),
        min_size=1,
        max_size=4,
    ),
    com_rascunho=st.booleans(),
)
def test_property_50_pedido_de_opt_out_do_seller_bloqueia_novas_sugestoes(
    previas: list[dict[str, Any]], seguintes: list[str], com_rascunho: bool
) -> None:
    """Faceta 2: depois de ``registrar_pedido_opt_out`` (origem ``cliente``, responsável o seller),
    nenhuma ação seguinte com contato é aceita, o S6 não roda e nada novo é gravado."""
    politica, casos, redator = PoliticaComRegistro(previas), CasosFalsos(), RedatorFalso()
    card = exemplo(REVIEW)
    if not com_rascunho:
        del card["corpo"]["rascunho"]
        recalcular(card)
    m = montar(cards=[card], efeitos=_efeitos_do_servico(politica, casos, redator))

    def pedido(n: int, tipo: str, versao: int) -> PedidoAcao:
        return PedidoAcao(
            id_acao=UUIDS[n],
            tipo=tipo,
            card_id=REVIEW,
            versao_card=versao,
            payload=PayloadAcao(
                texto_editado=TEXTO_EDITADO if tipo == "editar" else None, preco=None
            ),
            usuario_id=USUARIO,
            seller_id=SELLER,
            correlacao="c-p50-opt-out",
        )

    resposta = m.servico.registrar(pedido(0, "registrar_pedido_opt_out", int(card["versao_card"])))
    assert resposta["card"]["corpo"]["contato"] == {"opt_in": False, "bloqueio": "opt_out"}
    assert politica.registros == [
        {"cliente_pseudo": PSEUDO, "origem": "cliente", "responsavel": SELLER}
    ]
    assert ac.verificar_contato(politica, PSEUDO, REF) == ac.COM_OPT_OUT
    versao = int(m.card(REVIEW)["versao_card"])
    linhas_depois = list(politica.linhas)
    publicados = len(m.publicador.publicados)

    for n, tipo in enumerate(seguintes, start=1):
        event(f"seguinte={tipo}")
        with pytest.raises(ErroAcao) as erro:
            m.servico.registrar(pedido(n, tipo, versao))
        assert erro.value.codigo is CodigoErroAcao.ACAO_NAO_PERMITIDA
        assert m.acoes.obter(USUARIO, UUIDS[n]) is None  # o id_acao não é consumido

    assert casos.chamadas == [] and redator.contextos == []  # sem tratamento e sem S6
    assert len(politica.registros) == 1 and politica.linhas == linhas_depois
    assert int(m.card(REVIEW)["versao_card"]) == versao
    assert len(m.publicador.publicados) == publicados


class _DestinosInternos:
    """Fila do Jurídico, sinal e opt-out preventivo; o opt-out grava na política do teste."""

    def __init__(self, politica: PoliticaComRegistro) -> None:
        self.politica = politica
        self.juridico: list[str] = []

    def encaminhar(self, caso_id: str, motivo: str) -> None:
        self.juridico.append(caso_id)

    def emitir(self, sinal: Mapping[str, Any]) -> None:
        return None

    def registrar(self, cliente_pseudo: str) -> None:
        self.politica.registrar(
            cliente_pseudo=cliente_pseudo,
            ts=INSTANTE,
            origem="tom_agressivo",
            responsavel="sistema",
        )


_LIMIARES = LimiaresRoteamento.de_configuracao(
    score_limiar=2, confianca_zera_score=0.4, limiar_duvida_confianca=0.6
)
_TERMOS = TermosReviews.de_listas(critico=TERMOS_CRITICOS, agressivo=TERMOS_AGRESSIVOS)


# Feature: olist-ai-agents-marketplace, Property 50: O opt-out preventivo é registrado
# exatamente com tom_agressivo e termo agressivo ao mesmo tempo
@CONFIG
@given(
    clf=classificacoes_ou_ausente,
    texto=textos_de_review(),
    forcar_tom=st.booleans(),
    forcar_termo=st.booleans(),
    reclamacao=st.booleans(),
    atendimento_aberto=st.booleans(),
    previas=linhas_previas,
)
def test_property_50_opt_out_preventivo_com_tom_agressivo_e_termo(
    clf: Mapping[str, Any] | None,
    texto: tuple[str, int, int],
    forcar_tom: bool,
    forcar_termo: bool,
    reclamacao: bool,
    atendimento_aberto: bool,
    previas: list[dict[str, Any]],
) -> None:
    """Faceta 3: o opt-out preventivo (origem ``tom_agressivo``) sai exatamente com as duas
    condições. Com uma só, o caso escala (``tom_severo``) sem opt-out. Registrado, o contato
    fica bloqueado e o S6 não roda. Sem o registro, o contato segue como estava."""
    conteudo, _, n_agressivos = texto
    if clf is not None:
        clf = {**clf, "tom_agressivo": forcar_tom}
    if forcar_termo:
        conteudo, n_agressivos = f"{conteudo} {TERMOS_AGRESSIVOS[0]}", n_agressivos + 1
    tom = clf is not None and clf["tom_agressivo"] is True
    termo = n_agressivos > 0
    event(f"tom={tom} termo={termo}")
    politica = PoliticaComRegistro(previas)
    contato_antes = ac.verificar_contato(politica, PSEUDO, REF)

    risco = rotear_risco(clf, reclamacao, _LIMIARES)
    decisao = decidir_escalonamento(risco, conteudo, atendimento_aberto, _TERMOS, _LIMIARES)
    destinos = _DestinosInternos(politica)
    efeitos = aplicar_escalonamento(
        decisao,
        cliente_pseudo=PSEUDO,
        caso_id="caso-p50",
        emitir_sinal=destinos.emitir,
        fila_juridico=destinos,
        opt_out=destinos,
    )

    esperado = tom and termo
    assert efeitos.opt_out_registrado == esperado == decisao.opt_out_preventivo
    assert [r["origem"] for r in politica.registros] == (["tom_agressivo"] if esperado else [])
    assert all(r["cliente_pseudo"] == PSEUDO for r in politica.registros)
    if tom != termo:  # uma condição só: escala, sem opt-out
        assert decisao.escalar and "tom_severo" in decisao.causas
        assert politica.registros == [] and len(politica.linhas) == len(previas)

    contato_depois = ac.verificar_contato(politica, PSEUDO, REF)
    assert contato_depois == (ac.COM_OPT_OUT if esperado else contato_antes)
    redator = RedatorFalso()
    gerado = _gerador(politica, redator, REF).gerar(_contexto())
    assert (len(redator.contextos) == 1) == contato_depois.liberado
    if esperado:
        assert gerado.recusa == ac.MOTIVO_CONTATO_BLOQUEADO and gerado.rascunho is None


# ----------------------------------------------------------------------------------------------
# Property 14, família do S6 do Reviews: defeito achado pela ampliação dos geradores
# ----------------------------------------------------------------------------------------------


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Defeito de produção (dono: engenheiro-ia): a categoria atribuicao_de_culpa de "
        "CONTEUDOS_PROIBIDOS_S6 (src/olist/agentes/reviews/s6_redator.py, a partir da linha 227) "
        "só cobre 'seu erro' e 'o erro foi'. 'Foi um erro seu na compra.' atribui culpa ao "
        "cliente (Req 14.4) e passa no S6 e no S7. Tirar o xfail depois da correção."
    ),
)
def test_property_14_reviews_atribuicao_de_culpa_com_a_ordem_invertida() -> None:
    """Feature: olist-ai-agents-marketplace, Property 14: Guardrails de texto gerado.

    A frase atribui culpa ao cliente (rótulo escrito à mão) e o S7 deve reprová-la."""
    frase = "Foi um erro seu na compra."
    resultado = validar_rascunho({"resumo": frase, "resposta": frase}, ConfigValidadorReview())
    assert "termo_proibido" in resultado.checks
