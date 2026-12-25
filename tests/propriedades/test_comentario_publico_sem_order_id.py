"""Comentário público sem ``order_id`` (issue #307; Req 11.1, 14.5, 14.7, 21.x).

Decisão do responsável da Sprint 5: o comentário público (``tpl_avaliacao_publica``) não mostra o
número do pedido, nem completo nem parcial. Os ids de exemplo são sintéticos.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from olist.agentes.reviews import s6_redator as s6
from olist.agentes.reviews import s7_validador as s7
from olist.agentes.reviews.rascunhos import ContextoRascunho, GeradorRascunhos
from olist.agentes.reviews.s6_redator import ResultadoRedacao
from olist.dados.sinteticos import ler_config
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.exemplos.test_reviews import ORDER, TEMPLATES, atravessar
from tests.relogio import DATA_REFERENCIA_PADRAO, RelogioInjetado

CONFIG = settings(
    max_examples=100,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)
RAIZ = Path(__file__).resolve().parents[2]
PUBLICO = "comentario_publico"
MIN = s7.MIN_TRECHO_ORDER_ID
_TPL = next(t for t in TEMPLATES if t.id == "tpl_avaliacao_publica")
_order_ids = st.text(alphabet="0123456789abcdef", min_size=32, max_size=32)


def _trechos(order_id: str) -> list[str]:
    """Valor completo, prefixos e sufixos de 6 ou mais hexadecimais."""
    return [order_id[:n] for n in range(MIN, 33)] + [order_id[-n:] for n in range(MIN, 33)]


def _sem_trecho(texto: str, order_id: str) -> bool:
    minusculo = texto.lower()
    return all(order_id[i : i + MIN] not in minusculo for i in range(len(order_id) - MIN + 1))


# ----------------------------------------------------------------------------------------------
# Exemplos
# ----------------------------------------------------------------------------------------------
def test_template_publico_nao_tem_variavel_nem_order_id() -> None:
    assert "{" not in _TPL.texto
    assert _TPL.variaveis == ()
    bruto = (RAIZ / "config" / "sinteticos.yaml").read_text(encoding="utf-8")
    assert "pedido {numero_pedido} e ficamos" not in bruto
    publicos = [
        t for t in ler_config(RAIZ / "config" / "sinteticos.yaml").templates if t.canal == PUBLICO
    ]
    assert publicos
    assert all(
        "numero_pedido" not in t.variaveis and "{numero_pedido}" not in t.texto for t in publicos
    )


def test_regra_nao_entrega_numero_do_pedido_ao_canal_publico() -> None:
    pedido = {"order_id": ORDER, "order_estimated_delivery_date": "2018-08-20"}
    assert "numero_pedido" in s6.variaveis_do_pedido(pedido, "email")
    assert "numero_pedido" not in s6.variaveis_do_pedido(pedido, PUBLICO)


def test_template_publico_com_variavel_numero_pedido_degrada_sem_vazar() -> None:
    class Antigo:
        id = "tpl_antigo"
        canal = PUBLICO
        texto = "Lamentamos o ocorrido no pedido {numero_pedido}."
        variaveis = ("numero_pedido",)

    valores = s6.variaveis_do_pedido({"order_id": ORDER}, PUBLICO)
    assert s6.preencher_template(Antigo(), valores) is None


def test_s6_e_s7_no_canal_publico_geram_texto_sem_order_id() -> None:
    t = atravessar(canal=PUBLICO)
    assert t.s6.rascunho is not None
    assert t.s6.template_id == "tpl_avaliacao_publica"
    for campo in ("resumo", "resposta"):
        assert _sem_trecho(t.s6.rascunho[campo], ORDER)
    r = s7.validar_rascunho(t.s6.rascunho, order_id=ORDER, canal=PUBLICO)
    assert r.aprovado is True


@pytest.mark.parametrize(
    "trecho", [ORDER, ORDER.upper(), ORDER[:6], ORDER[:8], ORDER[-6:], ORDER[-10:]]
)
def test_s7_reprova_order_id_no_comentario_publico(trecho: str) -> None:
    texto = f"Agradecemos o retorno. Lamentamos o ocorrido no pedido {trecho}."
    r = s7.revalidar_texto_editado(texto, order_id=ORDER, canal=PUBLICO)
    assert r.aprovado is False
    assert s7.CHECK_VAZAMENTO_PII in r.checks


def test_s7_continua_aceitando_order_id_completo_fora_do_canal_publico() -> None:
    """ADR-007: e-mail, chat e marketplace seguem com o número do pedido."""
    texto = f"Olá, sobre o pedido {ORDER}: entendemos a sua preocupação e ficamos à disposição."
    assert s7.revalidar_texto_editado(texto, order_id=ORDER).aprovado is True
    assert s7.revalidar_texto_editado(texto, order_id=ORDER, canal="marketplace").aprovado is True


def test_s7_reprova_32_hex_publico_mesmo_sem_order_id_do_caso() -> None:
    texto = f"Lamentamos o ocorrido no pedido {ORDER}."
    r = s7.revalidar_texto_editado(texto, order_id=None, canal=PUBLICO)
    assert r.aprovado is False


def _redacao_publica(resposta: str) -> ResultadoRedacao:
    rascunho = {"resumo": "Cliente relata atraso.", "resposta": resposta, "tom": "neutro"}
    return ResultadoRedacao(
        rascunho=rascunho,
        status_etapa=s6.STATUS_OK,
        rascunho_id="r1",
        versao=1,
        canal=PUBLICO,
        template_id="tpl_avaliacao_publica",
    )


def test_gerador_de_rascunhos_descarta_resposta_publica_com_order_id() -> None:
    from olist.agentes.reviews.acoes import ContatoReview

    def gerar(resposta: str) -> dict[str, Any]:
        gerador = GeradorRascunhos(
            redigir=lambda _c: _redacao_publica(resposta),
            validar=s7.validar_rascunho,
            log=LogEstruturado(RepositorioLogEmMemoria(), RelogioInjetado(DATA_REFERENCIA_PADRAO)),
            verificar_contato=lambda _p: ContatoReview(opt_in=True, bloqueio=None),
        )
        ctx = ContextoRascunho(
            caso_id="c1",
            seller_id="a" * 32,
            order_id=ORDER,
            rascunho_id_anterior=None,
            versao_anterior=0,
            correlacao="corr-1",
            cliente_pseudo="cp1_" + "ab12cd34" * 4,
        )
        card = gerador.gerar(ctx).rascunho
        assert card is not None
        return card

    assert gerar("Agradecemos o retorno e ficamos à disposição.")["status"] == "proposto"
    assert gerar(f"Lamentamos o pedido {ORDER[:8]}.")["status"] == "descartado"


# ----------------------------------------------------------------------------------------------
# Propriedades
# ----------------------------------------------------------------------------------------------
# Feature: olist-ai-agents-marketplace, Property 20: Detecção de PII no Validador_Review
@CONFIG
@given(order_id=_order_ids)
def test_property_texto_publico_gerado_nunca_contem_order_id(order_id: str) -> None:
    """O texto que a REGRA monta para o canal público (template aprovado) não traz o ``order_id``
    completo nem trecho de 6 ou mais hexadecimais, e o S7 o aprova."""
    valores = s6.variaveis_do_pedido({"order_id": order_id}, PUBLICO)
    for modelo in (t for t in TEMPLATES if t.canal == PUBLICO):
        texto = s6.preencher_template(modelo, valores)
        assert texto is not None
        assert order_id not in texto.lower()
        assert _sem_trecho(texto, order_id)
        r = s7.revalidar_texto_editado(texto, order_id=order_id, canal=PUBLICO)
        assert r.aprovado is True


# Feature: olist-ai-agents-marketplace, Property 20: Detecção de PII no Validador_Review
@CONFIG
@given(
    order_id=_order_ids,
    indice=st.integers(min_value=0, max_value=2 * (33 - MIN) - 1),
    caixa_alta=st.booleans(),
    campo=st.sampled_from(("resumo", "resposta")),
)
def test_property_validador_reprova_order_id_completo_ou_parcial_no_publico(
    order_id: str, indice: int, caixa_alta: bool, campo: str
) -> None:
    """Texto público com o ``order_id`` inteiro, prefixo ou sufixo de 6+ hexadecimais reprova com
    ``vazamento_pii``, com ou sem caixa alta."""
    trecho = _trechos(order_id)[indice]
    trecho = trecho.upper() if caixa_alta else trecho
    texto = f"Lamentamos o ocorrido no pedido {trecho} e ficamos à disposição."
    r = s7.revalidar_texto_editado(texto, order_id=order_id, canal=PUBLICO, campo=campo)
    assert r.aprovado is False
    assert s7.CHECK_VAZAMENTO_PII in r.checks
    rascunho = {"resumo": "Resumo sem id.", "resposta": "Resposta sem id.", campo: texto}
    r2 = s7.validar_rascunho(rascunho, order_id=order_id, canal=PUBLICO)
    assert s7.CHECK_VAZAMENTO_PII in r2.checks


def test_json_do_contrato_nao_muda() -> None:
    """Sanidade: o contrato do Card segue com os mesmos checks (a mudança não toca o esquema)."""
    esquema = json.loads(
        (RAIZ / "contratos" / "esquema_card" / "corpo_review_caso.json").read_text(encoding="utf-8")
    )
    assert "vazamento_pii" in json.dumps(esquema)
