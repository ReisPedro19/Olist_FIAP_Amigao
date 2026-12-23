"""Testes de exemplo do Reviews, de S2 a S7 e do evento ``caso.novo`` (tarefa 16.7).

Req 10.7, 10.8, 11.3, 11.4, 11.5, 11.6, 11.7, 12.7, 12.8, 14.2, 14.3, 14.5, 14.6, 14.11, 15.1, 15.2.

Cada teste atravessa o pipeline com dublês mínimos: fonte de leitura em memória, adaptador de LLM
falso (``Falso``, sem rede, sem credencial), relógio injetado e só a Data_Referencia. A
configuração real entra por arquivo: a tabela de tom de ``config/agentes/reviews_alertas.yaml``, os
limiares de roteamento, os termos e os templates de ``config/sinteticos.yaml`` (textos do #320). O
que cada módulo já prova em detalhe fica nos testes unitários de ``tests/agentes``. Todo dado
pessoal é fictício.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import duckdb
import pytest
import yaml

from olist.agentes.reviews import s2_enriquecimento as s2
from olist.agentes.reviews import s3_classificador as s3
from olist.agentes.reviews import s6_redator as s6
from olist.agentes.reviews import s7_validador as s7
from olist.agentes.reviews.casos import (
    TIPO_EVENTO_NOVO_CASO,
    AbridorDeCasos,
    ArmazemCasos,
    CasoAberto,
    EventoCasoNovo,
)
from olist.agentes.reviews.s4_roteador_risco import LimiaresRoteamento, rotear_risco
from olist.agentes.reviews.s5_decisor_escalonamento import (
    ResultadoEscalonamento,
    TermosReviews,
    decidir_escalonamento,
)
from olist.dados.estado import ArmazemCasoReview, preparar_estado
from olist.dados.sinteticos import ler_config
from olist.llm.adaptador import PerfilLLM, RequisicaoAdaptador, RespostaNormalizada
from olist.llm.gateway import ConfigLLM, GatewayLLM, contar_frases
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.relogio import DATA_REFERENCIA_PADRAO, RelogioInjetado

RAIZ = Path(__file__).resolve().parents[2]
REF = DATA_REFERENCIA_PADRAO
ORDER = "0123456789abcdef0123456789abcdef"
PSEUDO = "cp1_" + "ab12cd34" * 4
SELLER = "a" * 32
PERFIL_LOCAL: dict[str, Any] = {"id": "simulado-padrao", "provedor": "simulado", "local": True}
TEXTO_PADRAO = "Não foi possível preparar o rascunho. Escreva a resposta manualmente."

CONFIG_AGENTE = yaml.safe_load(
    (RAIZ / "config" / "agentes" / "reviews_alertas.yaml").read_text(encoding="utf-8")
)
TOM_POR_CANAL: dict[str, str] = CONFIG_AGENTE["redator_review"]["tom_por_canal"]
LIMIARES = LimiaresRoteamento.de_configuracao(**CONFIG_AGENTE["roteamento"])
_SINTETICOS = ler_config(RAIZ / "config" / "sinteticos.yaml")
TEMPLATES = _SINTETICOS.templates
_TERMOS = yaml.safe_load((RAIZ / "config" / "sinteticos.yaml").read_text(encoding="utf-8"))[
    "termos"
]
TERMOS = TermosReviews.de_listas(critico=_TERMOS["critico"], agressivo=_TERMOS["agressivo"])
CONFIG_S7 = s7.ConfigValidadorReview.de_listas(termos_agressivos=_TERMOS["agressivo"])


# ----------------------------------------------------------------------------------------------
# Dublês mínimos
# ----------------------------------------------------------------------------------------------
class Falso:
    """Adaptador que devolve um texto fixo e guarda as requisições (sem rede)."""

    def __init__(self, saida: str) -> None:
        self.saida = saida
        self.requisicoes: list[RequisicaoAdaptador] = []

    def chamar(self, perfil: PerfilLLM, req: RequisicaoAdaptador) -> RespostaNormalizada:
        self.requisicoes.append(req)
        return RespostaNormalizada(self.saida, "stop", 10, 10, perfil.id, 5)


class FonteFalsa:
    """``FonteLeitura`` em memória, só com as visões do agente e filtro por igualdade."""

    def __init__(self, visoes: Mapping[str, Sequence[Mapping[str, Any]]]) -> None:
        self.visoes = {k: [dict(r) for r in v] for k, v in visoes.items()}

    def ler(
        self,
        visao: str,
        colunas: Sequence[str] | None = None,
        filtros: Mapping[str, object] | None = None,
    ) -> list[dict[str, Any]]:
        linhas = [
            r for r in self.visoes[visao] if all(r.get(c) == v for c, v in (filtros or {}).items())
        ]
        if colunas:
            return [{c: r[c] for c in colunas} for r in linhas]
        return [dict(r) for r in linhas]


class CanaisFalsos:
    def __init__(self, canais: Mapping[str, str | None] | None = None) -> None:
        self.canais = dict(canais or {})

    def canal_preferido(self, cliente_pseudo: str) -> str | None:
        return self.canais.get(cliente_pseudo)


def _pedido(order_id: str, compra: datetime) -> dict[str, Any]:
    return {
        "order_id": order_id,
        "cliente_pseudo": PSEUDO,
        "order_status": "shipped",
        "order_purchase_timestamp": compra,
        "order_delivered_customer_date": None,
        "order_estimated_delivery_date": datetime(2018, 8, 20),
        "uf_destino": "SP",
    }


def _avaliacao(order_id: str, nota: int, criada: date) -> dict[str, Any]:
    return {
        "review_id": f"r_{order_id}",
        "order_id": order_id,
        "review_score": nota,
        "review_creation_date": datetime(criada.year, criada.month, criada.day),
        "review_answer_timestamp": None,
    }


def _fonte(
    anteriores: Sequence[tuple[str, datetime]] = (),
    avaliacoes: Sequence[dict[str, Any]] = (),
    reclamacao_em_aberto: bool = False,
) -> FonteFalsa:
    pedidos = [_pedido(ORDER, datetime(2018, 8, 1, 10, 0))]
    pedidos += [_pedido(oid, compra) for oid, compra in anteriores]
    return FonteFalsa(
        {
            "v_reviews_pedido": pedidos,
            "v_reviews_item": [
                {"order_id": ORDER, "categoria_canonica": "moveis", "uf_origem": "SP"}
            ],
            "v_reviews_avaliacao": list(avaliacoes),
            "v_politica_contato": [
                {"cliente_pseudo": PSEUDO, "reclamacao_em_aberto": reclamacao_em_aberto}
            ],
        }
    )


def _config_llm() -> ConfigLLM:
    llm = {"perfil": PERFIL_LOCAL["id"], "retentativas": 0, "classificacao_dado": "dado_sensivel"}
    return ConfigLLM.de_valores(
        {"llm": llm, "texto_padrao": TEXTO_PADRAO}, {PERFIL_LOCAL["id"]: PERFIL_LOCAL}
    )


def _json_s3(**campos: Any) -> str:
    base: dict[str, Any] = {
        "motivo": "atraso",
        "sentimento": "negativo",
        "severidade": "media",
        "confianca_clf": 0.82,
        "contraditorio": False,
        "tom_agressivo": False,
        "observacao_curta": "Cliente reclama de entrega fora do prazo.",
    }
    base.update(campos)
    return json.dumps(base, ensure_ascii=False)


def _json_s6(**campos: str) -> str:
    base = {
        "resumo": "Cliente relata que o pedido chegou depois da data estimada.",
        "complemento": "Obrigado por avisar.",
    }
    base.update(campos)
    return json.dumps(base, ensure_ascii=False)


@dataclass
class Travessia:
    """Saídas de S2 a S7 e os adaptadores falsos, para as asserções."""

    s2: s2.ResultadoEnriquecimento
    s3: s3.ResultadoClassificacao
    escalonamento: ResultadoEscalonamento
    s6: s6.ResultadoRedacao
    s7: s7.ResultadoValidacaoReview | None
    adaptador_s3: Falso
    adaptador_s6: Falso


def atravessar(
    *,
    mensagem: str = "O pedido chegou muito depois do prazo.",
    nota: int | None = 2,
    canais: Mapping[str, str | None] | None = None,
    fonte: FonteFalsa | None = None,
    canal: str | None = None,
    saida_s3: str | None = None,
    saida_s6: str | None = None,
    canal_padrao: str = "marketplace",
) -> Travessia:
    """S2 (enriquecer), S3 (classificar), S4, S5, S6 (redigir) e S7 (validar), sem envio."""
    enriq = s2.enriquecer(
        s2.CasoReview(order_id=ORDER, mensagem=mensagem),
        fonte or _fonte(),
        CanaisFalsos(canais),
        data_referencia=REF,
        canal_padrao=canal_padrao,
    )
    f3, f6 = Falso(saida_s3 or _json_s3()), Falso(saida_s6 or _json_s6())
    clf = s3.classificar(
        GatewayLLM({"simulado": f3}),
        _config_llm(),
        enriquecimento=enriq,
        nota=nota,
        data_referencia=REF,
    )
    risco = rotear_risco(clf.classificacao, enriq.tem_reclamacao_anterior, LIMIARES)
    decisao = decidir_escalonamento(risco, enriq.texto, False, TERMOS, LIMIARES)
    redacao = s6.redigir(
        GatewayLLM({"simulado": f6}),
        _config_llm(),
        enriquecimento=enriq,
        escalonamento=decisao,
        classificacao=clf.classificacao,
        templates=TEMPLATES,
        canal=canal,
        nota=nota,
        tom_por_canal=TOM_POR_CANAL,
        data_referencia=REF,
    )
    validacao = (
        None
        if redacao.rascunho is None
        else s7.validar_rascunho(redacao.rascunho, CONFIG_S7, order_id=ORDER)
    )
    return Travessia(enriq, clf, decisao, redacao, validacao, f3, f6)


# ----------------------------------------------------------------------------------------------
# Texto contraditório (Req 12.7, 12.8)
# ----------------------------------------------------------------------------------------------
def test_texto_contraditorio_fica_abaixo_de_0_6_escala_por_duvida_e_nao_gera_rascunho() -> None:
    """Req 12.7: confiança abaixo de 0,6 e a nota na observação. Req 12.8: o S3 não decide."""
    t = atravessar(
        mensagem="Adorei o produto, mas o pedido atrasou demais.",
        nota=5,
        saida_s3=_json_s3(
            contraditorio=True,
            confianca_clf=0.95,
            sentimento="neutro",
            observacao_curta="Elogia o produto e reclama da entrega.",
        ),
    )
    clf = t.s3.classificacao
    assert clf is not None
    assert clf["contraditorio"] is True
    assert clf["confianca_clf"] < 0.6
    assert "5" in clf["observacao_curta"]
    assert t.escalonamento.escalar is True
    assert t.escalonamento.motivo == "duvida"
    assert t.s6.rascunho is None
    assert t.s6.motivo == s6.MOTIVO_CASO_ESCALADO
    assert t.s7 is None
    assert t.adaptador_s6.requisicoes == []


# ----------------------------------------------------------------------------------------------
# Tom por canal (Req 14.2)
# ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("canal", sorted(TOM_POR_CANAL))
def test_tom_do_rascunho_vem_da_tabela_da_configuracao(canal: str) -> None:
    """Req 14.2 (D18): o tom é o de ``redator_review.tom_por_canal`` do canal da resposta."""
    t = atravessar(canal=canal)
    assert t.s6.rascunho is not None
    assert t.s6.canal == canal
    assert t.s6.rascunho["tom"] == TOM_POR_CANAL[canal]
    assert t.s7 is not None and t.s7.aprovado


def test_tabela_de_tom_cobre_todos_os_canais_de_template() -> None:
    assert set(TOM_POR_CANAL) == {t.canal for t in TEMPLATES}


def test_tom_acompanha_a_tabela_quando_a_configuracao_muda() -> None:
    """O código não guarda o tom: trocar a tabela troca o tom do rascunho."""
    enriq = atravessar(canal="chat").s2
    outra = {**TOM_POR_CANAL, "chat": "formal"}
    r = s6.redigir(
        GatewayLLM({"simulado": Falso(_json_s6())}),
        _config_llm(),
        enriquecimento=enriq,
        escalonamento=ResultadoEscalonamento(False, None, False),
        classificacao=None,
        templates=TEMPLATES,
        canal="chat",
        tom_por_canal=outra,
        data_referencia=REF,
    )
    assert r.rascunho is not None and r.rascunho["tom"] == "formal"


# ----------------------------------------------------------------------------------------------
# Comentário positivo (Req 14.3)
# ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("canal", ["email", "chat", "comentario_publico"])
def test_comentario_positivo_usa_tom_neutro_e_template_de_agradecimento(canal: str) -> None:
    """Req 14.3: neutro em qualquer canal, com o template de agradecimento."""
    t = atravessar(
        mensagem="Produto ótimo, chegou antes do prazo.",
        nota=5,
        canal=canal,
        saida_s3=_json_s3(
            motivo="outros",
            sentimento="positivo",
            severidade="baixa",
            observacao_curta="Cliente elogia a compra.",
        ),
    )
    assert t.escalonamento.escalar is False
    assert t.s6.rascunho is not None
    assert t.s6.rascunho["tom"] == "neutro"
    assert t.s6.template_id is not None and "elogio" in t.s6.template_id
    assert t.s7 is not None and t.s7.aprovado


# ----------------------------------------------------------------------------------------------
# Template aprovado (Req 14.5, 14.1)
# ----------------------------------------------------------------------------------------------
def test_resposta_e_o_template_aprovado_preenchido_mais_o_complemento() -> None:
    """Req 14.5: ``resposta = template do canal preenchido + complemento``, em até 4 frases."""
    t = atravessar(canal="email", saida_s6=_json_s6(complemento="Obrigado por avisar."))
    template = next(x for x in TEMPLATES if x.canal == "email")
    esperado = template.texto.replace("{numero_pedido}", ORDER).replace(
        "{data_prevista}", "20/08/2018"
    )
    assert t.s6.template_id == template.id
    assert t.s6.rascunho is not None
    resposta = t.s6.rascunho["resposta"]
    assert resposta == f"{esperado.strip()} Obrigado por avisar."
    assert "!" not in resposta
    assert contar_frases(resposta) <= 4
    assert t.s7 is not None and t.s7.aprovado


def test_sem_template_para_o_canal_degrada_com_texto_padrao_sem_inventar_rascunho() -> None:
    """Req 14.5: sem template aprovado não há rascunho, só o Texto_Padrao."""
    enriq = atravessar().s2
    r = s6.redigir(
        GatewayLLM({"simulado": Falso(_json_s6())}),
        _config_llm(),
        enriquecimento=enriq,
        escalonamento=ResultadoEscalonamento(False, None, False),
        classificacao=None,
        templates=[t for t in TEMPLATES if t.canal != "chat"],
        canal="chat",
        tom_por_canal=TOM_POR_CANAL,
        data_referencia=REF,
    )
    assert r.rascunho is None
    assert r.motivo == s6.MOTIVO_SEM_TEMPLATE
    assert r.texto_padrao == TEXTO_PADRAO


# ----------------------------------------------------------------------------------------------
# Rascunho sem envio (Req 14.6, 15.2)
# ----------------------------------------------------------------------------------------------
def test_rascunho_nasce_proposto_sem_checks_e_nao_conta_como_resposta() -> None:
    """Req 14.6: o S6 só propõe. O rascunho do Card fica ``proposto``, sem envio ao cliente."""
    t = atravessar()
    card = t.s6.como_rascunho_do_card()
    assert card is not None
    assert card["status"] == "proposto"
    assert card["checks"] == []
    assert not hasattr(t.s6, "enviar") and not hasattr(t.s6, "enviado")
    # Só o adaptador de LLM foi chamado: nenhum canal de envio existe no pipeline.
    assert len(t.adaptador_s6.requisicoes) == 1


# ----------------------------------------------------------------------------------------------
# card_ilegivel (Req 14.11)
# ----------------------------------------------------------------------------------------------
def test_rascunho_ilegivel_reprova_no_s7_e_o_card_vira_descartado() -> None:
    """Req 14.11: mais de 30% de caracteres não alfabéticos reprova com ``card_ilegivel``."""
    t = atravessar(saida_s6=_json_s6(resumo="Pedido atrasou ## ## ## ## ##."))
    assert t.s6.rascunho is not None
    assert t.s7 is not None
    assert t.s7.aprovado is False
    assert s7.CHECK_CARD_ILEGIVEL in t.s7.checks
    card = s7.aplicar_ao_rascunho_do_card(t.s6.como_rascunho_do_card() or {}, t.s7)
    assert card["status"] == s7.STATUS_CARD_DESCARTADO
    assert s7.CHECK_CARD_ILEGIVEL in card["checks"]


# ----------------------------------------------------------------------------------------------
# Histórico (Req 11.3, 11.5, 11.7)
# ----------------------------------------------------------------------------------------------
def test_historico_traz_so_agregados_ate_a_data_referencia() -> None:
    """Req 11.3: ``n_pedidos`` e ``n_reclamacoes`` do cliente, sem lista nominal.

    Uma avaliação criada depois da Data_Referencia não conta como reclamação.
    """
    anteriores = [
        ("p_antigo_1", datetime(2018, 6, 1)),
        ("p_antigo_2", datetime(2018, 7, 1)),
        ("p_antigo_3", datetime(2018, 7, 15)),
    ]
    avaliacoes = [
        _avaliacao("p_antigo_1", 5, date(2018, 6, 10)),
        _avaliacao("p_antigo_2", 1, date(2018, 7, 20)),
        _avaliacao("p_antigo_3", 1, REF + timedelta(days=10)),
    ]
    t = atravessar(fonte=_fonte(anteriores, avaliacoes))
    assert t.s2.historico == s2.Historico(n_pedidos=3, n_reclamacoes=1)
    assert set(t.s2.como_dict()["historico"]) == {"n_pedidos", "n_reclamacoes"}


def test_cliente_sem_historico_tem_zeros() -> None:
    """Req 11.7."""
    t = atravessar()
    assert t.s2.historico == s2.Historico(n_pedidos=0, n_reclamacoes=0)
    assert t.s2.tem_reclamacao_anterior is False


def test_reclamacao_anterior_em_aberto_eleva_severidade_baixa_para_media() -> None:
    """Req 11.5 e 12.5: a reclamação em aberto chega ao S3 e eleva ``baixa`` para ``media``."""
    saida = _json_s3(severidade="baixa")
    sem = atravessar(saida_s3=saida)
    com = atravessar(saida_s3=saida, fonte=_fonte(reclamacao_em_aberto=True))
    assert sem.s3.classificacao is not None and sem.s3.classificacao["severidade"] == "baixa"
    assert com.s2.tem_reclamacao_anterior is True
    assert com.s3.classificacao is not None and com.s3.classificacao["severidade"] == "media"
    assert com.s3.severidade_elevada is True


# ----------------------------------------------------------------------------------------------
# Canal sintético (Req 11.4, 14.2)
# ----------------------------------------------------------------------------------------------
def test_canal_sintetico_do_cliente_define_o_canal_e_o_template_do_rascunho() -> None:
    """Req 11.4: o canal vem de ``sinteticos_canal``. Sem canal, vale o canal padrão."""
    com = atravessar(canais={PSEUDO: "chat"})
    assert (com.s2.canal_preferido, com.s2.canal_origem) == ("chat", "sintetico")
    assert com.s6.canal == "chat"
    assert com.s6.template_id == "tpl_atraso_chat"
    assert com.s6.rascunho is not None and com.s6.rascunho["tom"] == TOM_POR_CANAL["chat"]

    sem = atravessar(canais={}, canal_padrao="marketplace")
    assert (sem.s2.canal_preferido, sem.s2.canal_origem) == ("marketplace", "padrao")
    assert sem.s6.canal == "marketplace"


def test_canal_invalido_do_cliente_cai_no_canal_padrao() -> None:
    t = atravessar(canais={PSEUDO: "fax"}, canal_padrao="email")
    assert (t.s2.canal_preferido, t.s2.canal_origem) == ("email", "padrao")


# ----------------------------------------------------------------------------------------------
# Privacidade na travessia (Req 11.3, 11.6)
# ----------------------------------------------------------------------------------------------
def test_pii_do_texto_nao_chega_ao_llm_nem_ao_s2() -> None:
    """Req 11.6: o texto é mascarado no S2 e o cliente só aparece como ``cliente_pseudo``."""
    t = atravessar(
        mensagem="Me liguem no 11 99999-1234 ou escrevam para maria.teste@example.com "
        "sobre o atraso"
    )
    assert "99999-1234" not in t.s2.texto and "@" not in t.s2.texto
    for falso in (t.adaptador_s3, t.adaptador_s6):
        enviado = repr(falso.requisicoes)
        assert falso.requisicoes
        assert "99999-1234" not in enviado and "maria.teste" not in enviado
        assert PSEUDO not in enviado


# ----------------------------------------------------------------------------------------------
# Evento caso.novo (Req 10.8, 15.1, 15.2, 15.5)
# ----------------------------------------------------------------------------------------------
class Publicador:
    def __init__(self) -> None:
        self.eventos: list[EventoCasoNovo] = []

    def publicar(self, evento: EventoCasoNovo) -> None:
        self.eventos.append(evento)


def _card(caso: CasoAberto) -> Mapping[str, Any]:
    return {"card_id": f"card-{caso.caso_id}", "seller_id": caso.seller_id, "tipo": "review_caso"}


@pytest.fixture
def con() -> Iterator[duckdb.DuckDBPyConnection]:
    c = duckdb.connect(":memory:")
    preparar_estado(c, None, "demo")
    yield c
    c.close()


def _abridor(
    con: duckdb.DuckDBPyConnection, publicador: Publicador, relogio: RelogioInjetado
) -> AbridorDeCasos:
    return AbridorDeCasos(
        armazem=cast(ArmazemCasos, ArmazemCasoReview(con)),
        relogio=relogio.agora,
        chave_id=lambda: "0123456789ab",
        construtor_card=_card,
        publicar=publicador.publicar,
        log=LogEstruturado(RepositorioLogEmMemoria(), relogio=relogio.agora),
    )


def test_avaliacao_negativa_abre_caso_e_publica_caso_novo_uma_vez(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """Req 15.1 e 15.5: a severidade vem do S3 e ``caso.novo`` sai uma vez."""
    t = atravessar(nota=1, saida_s3=_json_s3(severidade="alta"))
    assert t.s3.classificacao is not None
    publicador, relogio = Publicador(), RelogioInjetado()
    abridor = _abridor(con, publicador, relogio)
    dados: dict[str, Any] = {
        "order_id": ORDER,
        "nota": 1,
        "tem_comentario": True,
        "severidade": t.s3.classificacao["severidade"],
        "cliente_pseudo": t.s2.cliente_pseudo,
        "seller_id": SELLER,
        "correlacao": "c-1",
    }
    aberto = abridor.abrir_por_avaliacao(**dados)
    assert aberto is not None and aberto.criado and aberto.evento_publicado
    assert aberto.caso.caso_id == f"caso-avaliacao-{ORDER}"
    assert aberto.caso.modo == "reativo" and aberto.caso.severidade == "alta"
    assert [e.tipo for e in publicador.eventos] == [TIPO_EVENTO_NOVO_CASO] == ["caso.novo"]
    assert publicador.eventos[0].seller_id == SELLER
    assert publicador.eventos[0].dados["card"]["card_id"] == f"card-caso-avaliacao-{ORDER}"

    repetido = abridor.abrir_por_avaliacao(**dados)
    assert repetido is not None and repetido.criado is False
    assert len(publicador.eventos) == 1


def test_nota_alta_sem_comentario_nao_abre_caso_nem_publica(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """Req 15.1 (F-D1): só nota 1 ou 2, ou qualquer nota com comentário, abre caso."""
    publicador = Publicador()
    abridor = _abridor(con, publicador, RelogioInjetado())
    resultado = abridor.abrir_por_avaliacao(
        order_id=ORDER,
        nota=5,
        tem_comentario=False,
        severidade="baixa",
        cliente_pseudo=PSEUDO,
        seller_id=SELLER,
        correlacao="c-2",
    )
    assert resultado is None
    assert publicador.eventos == []


def test_gerar_rascunho_nao_conta_como_primeira_resposta_so_aprovar_conta(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """Req 15.2 e 15.7: o tempo até a primeira resposta mede só a ação ``aprovar``."""
    publicador, relogio = Publicador(), RelogioInjetado()
    abridor = _abridor(con, publicador, relogio)
    aberto = abridor.abrir_por_avaliacao(
        order_id=ORDER,
        nota=2,
        tem_comentario=False,
        severidade="media",
        cliente_pseudo=PSEUDO,
        seller_id=SELLER,
        correlacao="c-3",
    )
    assert aberto is not None
    atravessar()  # o rascunho é gerado e validado sem tocar o caso
    relogio.avancar(minutes=90)
    caso = abridor.registrar_acao(
        aberto.caso.caso_id, "rejeitar", seller_id=SELLER, correlacao="c-3"
    )
    assert caso is not None and caso.primeira_resposta_em is None
    relogio.avancar(minutes=30)
    caso = abridor.registrar_acao(
        aberto.caso.caso_id, "aprovar", seller_id=SELLER, correlacao="c-3"
    )
    assert caso is not None
    assert caso.tempo_ate_primeira_resposta() == timedelta(minutes=120)
