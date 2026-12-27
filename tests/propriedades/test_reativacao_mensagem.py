"""Property 26 consolidada: a mensagem de reativação da oferta ao Card (tarefa 20.6; Req 19.6,
19.7, 19.8, 19.9, 19.12, 19.16, 43.4, 43.10; R-13).

As partes de cada etapa já têm teste próprio: o S5 em ``test_reativacao_s5_redator.py`` (template,
``<falta_X>``, limite e complemento) e o S6 em ``test_reativacao_s6_validador.py`` (cada check
sobre texto gerado). Faltava a cadeia: a mensagem que o S5 gera de verdade, a partir da oferta do
S4, passa pelo S6 e só vira Card exibível quando é aprovada. Este teste roda o pipeline real
(S1 a S6, Grupo_Controle real, configuração real) pelo ``ServicoReativacao`` sobre a fonte falsa de
``tests/api/apoio_reativacao.py``, com templates aprovados e templates gerados com violações, e
confere, para qualquer caso:

* a mensagem exibida tem até 300 caracteres, não tem emoji, caixa alta, "!" repetido, PII, URL nem
  ``<falta_X>``, cita só o cupom igual ao piso da Alçada (dentro do teto) e começa pelo template
  preenchido (conferido por regras escritas aqui, não pela produção);
* toda violação montada no caso (fragmento, cupom por extenso, variável sem fonte, mais de 300)
  impede a exibição: a API responde 404, nenhum Card é guardado e o log traz o motivo e os checks;
* com template e complemento limpos, a mensagem é exibida (o S6 não barra o que cumpre as regras),
  com o complemento quando ele cabe; resposta com promessa ou outra violação do modelo não entra
  (Req 19.12);
* variável ausente aparece como ``<falta_X>`` no log do S5, na ordem do template;
* a mensagem exibida passa na revalidação do ``editar`` (R-13) e, editada para mais de 300
  caracteres, é recusada com ``excede_300`` (Req 43.4);
* oferta indisponível vira Card sem mensagem, com S5 e S6 pulados.

O esperado vem de ``tests/geradores/mensagem_reativacao.py``. Sem rede, sem credenciais, com a
Data_Referencia e os relógios injetados.
"""

from __future__ import annotations

import re
import unicodedata
from decimal import Decimal
from functools import lru_cache
from typing import Any, Final

from hypothesis import HealthCheck, event, example, given, settings

from olist.agentes.reviews.s7_validador import ConfigValidadorReview
from olist.api.erros import CodigoErro, ErroApi
from olist.composicao.acoes import montar_config_validador_mensagem, montar_validador_texto
from olist.llm.gateway import GatewayLLM
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from tests.api.apoio_reativacao import (
    SELLER,
    Montagem,
    configuracao_viva,
    montar,
    sinteticos,
    tratamento,
)
from tests.api.contratos import erros_de_esquema
from tests.geradores.mensagem_reativacao import (
    COMPLEMENTOS_LIMPOS,
    COMPLEMENTOS_RUINS,
    NOMES_CATEGORIA,
    CasoMensagem,
    caso,
    casos_mensagem,
    template_com_tamanho,
)
from tests.geradores.redator_mensagem import LIMITE, Falso, complemento
from tests.geradores.validador_mensagem import encher

TIPO_CARD: Final = "reativacao_mensagem"
VALIDAR: Any = montar_validador_texto(
    ConfigValidadorReview(),
    montar_config_validador_mensagem(sinteticos().termos, NOMES_CATEGORIA),
)

# Regras da Property 26 escritas à mão (Req 19.6 e 19.8), independentes do S6.
_EMOJI: Final = re.compile("[\U0001f000-\U0001faff\u2600-\u27bf\ufe0f\u200d]")
_CAIXA_ALTA: Final = re.compile(r"\b[A-ZÁÀÂÃÉÊÍÓÔÕÚÇ]{3,}\b")
_URL: Final = re.compile(r"https?:|www\.|\b[\w-]+\.(?:com|br|net|org|io|ly)\b|@", re.IGNORECASE)
_PII: Final = re.compile(r"\S+@\S+|\d[\d.\-() ]{7,}\d")
_PERCENTUAL: Final = re.compile(r"(\d+(?:,\d+)?)\s*%")


@lru_cache(maxsize=1)
def _viva() -> ConfiguracaoViva:
    return configuracao_viva()


def _executar(c: CasoMensagem) -> tuple[Montagem, dict[str, Any] | None]:
    gateway = (
        None if c.resposta is None else GatewayLLM({"simulado": Falso(complemento(c.resposta))})
    )
    m = montar(c.fonte(), configuracao=_viva(), gateway=gateway)
    m.pipeline._templates = c.templates()
    m.pipeline._canal = c.canal
    try:
        card = m.servico.mensagem(SELLER, tratamento(0), correlacao="c-p26")
    except ErroApi as erro:
        assert erro.codigo is CodigoErro.RECURSO_NAO_ENCONTRADO
        return m, None
    return m, card


def _conferir_regras_da_mensagem(texto: str, c: CasoMensagem) -> None:
    """Req 19.6 e 19.8 sobre a mensagem exibida, sem usar o S6."""
    assert len(texto) <= LIMITE
    assert not _EMOJI.search(texto), texto
    assert not any(unicodedata.category(ch) == "Cf" for ch in texto), texto
    assert not _CAIXA_ALTA.search(texto), texto
    assert texto.count("!") <= 1, texto
    assert "<falta_" not in texto and not {"{", "}"} & set(texto), texto
    assert not _URL.search(texto), texto
    assert not _PII.search(texto), texto
    percentuais = [Decimal(p.replace(",", ".")) for p in _PERCENTUAL.findall(texto)]
    if c.tipo == "cupom":
        assert all(p == c.piso <= c.teto for p in percentuais), (texto, c.piso, c.teto)
    else:
        assert percentuais == [] and "cupom" not in texto.lower(), texto


# Feature: olist-ai-agents-marketplace, Property 26: Validação da mensagem de reativação
@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(casos_mensagem())
@example(caso())
@example(caso(sugerida="utilidades_domesticas"))
@example(caso(categoria="casa_conforto_2"))
@example(caso(piso="60", teto="50"))
@example(caso(disponiveis=0))
@example(caso(texto=template_com_tamanho(LIMITE)))
@example(caso(texto=template_com_tamanho(LIMITE + 1)))
@example(caso(texto=template_com_tamanho(LIMITE - 1), resposta="Agradecemos a sua atenção."))
@example(
    caso(texto="Você pode usar um cupom de 60% de desconto.", checks=frozenset({"acima_do_teto"}))
)
@example(caso(texto="Você pode usar um cupom de 10% de desconto."))
@example(
    caso(texto="Você pode usar um cupom de 5% de desconto.", checks=frozenset({"cupom_divergente"}))
)
@example(caso(texto="Temos opções de {categoria} para você. Até mais, {nome_loja}."))
@example(caso(texto="Olá, tudo bem? Fale em ana@exemplo.com.", checks=frozenset({"pii"})))
@example(caso(texto="Olá, tudo bem? Até logo!!", checks=frozenset({"formato_proibido"})))
@example(caso(texto="Olá, tudo bem? Veja loja.com.", checks=frozenset({"url_nao_autorizada"})))
# Só o padrão próprio do S6 pega (o S5 não tem "privado" nem "pv"): o S6 é a última barreira.
@example(
    caso(texto="Olá, tudo bem? Me chama no privado.", checks=frozenset({"url_nao_autorizada"}))
)
@example(caso(resposta="Você vai comprar de novo com certeza!"))
# Chave solta escrita pelo modelo no complemento: o S5 recusa e a mensagem segue sem ele.
@example(caso(categoria="agro_industria_e_comercio", piso="0.5", teto="0.5", resposta="{"))
@example(caso(resposta="Até mais }"))
def test_property_26_mensagem_gerada_so_e_exibida_quando_valida(c: CasoMensagem) -> None:
    m, card = _executar(c)
    event(f"tipo={c.tipo}")
    event(f"exibida={card is not None}")
    if c.tipo == "indisponivel":
        # Req 19.3, 19.5: sem oferta, o Card sai sem mensagem e sem S5 e S6.
        assert card is not None and card["estado"] == "indisponivel"
        assert "mensagem" not in card["corpo"] and "aprovar" not in card["acoes_permitidas"]
        assert [(e["etapa"], e["status"]) for e in card["trilha"][4:]] == [
            ("S5", "pulado"),
            ("S6", "pulado"),
        ]
        return
    preenchido, faltantes = c.esperado()
    obrigatorios = c.checks_obrigatorios()
    for check in sorted(obrigatorios):
        event(f"check={check}")
    (evento,) = m.eventos(
        "reativacao_mensagem_preparada" if card is not None else "reativacao_mensagem_nao_preparada"
    )
    # Req 19.7: cada variável ausente aparece como <falta_X>, na ordem do template.
    s5 = evento.detalhes["s5"]
    assert s5["faltantes"] == list(faltantes)
    assert s5["excede_limite"] is (len(preenchido) > LIMITE)
    s6 = evento.detalhes["s6"]
    assert s6["motivo"] == (s6["checks"][0] if s6["checks"] else None)
    if card is None:
        # Req 19.9, 19.16: a falha de validação impede a exibição e registra o motivo.
        assert evento.resultado == {"motivo": "mensagem_reprovada"}
        assert s6["valida"] is False and obrigatorios <= set(s6["checks"]), (obrigatorios, s6)
        assert m.cards.listar(tipo=TIPO_CARD) == []
        assert obrigatorios or not c.resposta_limpa, ("limpa e reprovada", s6, c)
        return
    # Somente quando: nenhuma violação montada chega ao seller.
    assert not obrigatorios, (obrigatorios, card["corpo"]["mensagem"]["texto"])
    assert erros_de_esquema("esquema_card/card.json", card) == []
    corpo = card["corpo"]
    texto = corpo["mensagem"]["texto"]
    assert card["estado"] == "sugerida" and corpo["validacao"] == {"valida": True, "motivo": None}
    assert s6["valida"] is True and s6["checks"] == []
    assert corpo["mensagem"]["caracteres"] == len(texto)
    assert texto == preenchido or texto.startswith(preenchido + " ")
    if c.resposta in COMPLEMENTOS_RUINS:
        # Req 19.6, 19.12: promessa, oferta fora do template, URL, número, PII, caixa alta ou
        # texto longo do modelo não entram, e a mensagem segue só com o template preenchido.
        assert texto == preenchido, (texto, c.resposta)
    elif c.resposta in COMPLEMENTOS_LIMPOS and len(preenchido) + 1 + len(c.resposta) <= LIMITE:
        assert texto == f"{preenchido} {c.resposta}", (texto, c.resposta)
    _conferir_regras_da_mensagem(texto, c)
    # R-13 e Req 43.4: o editar revalida com a mesma regra, e acima de 300 é recusado.
    assert VALIDAR(tipo_card=TIPO_CARD, texto=texto, card=card).valida is True
    longo = VALIDAR(tipo_card=TIPO_CARD, texto=encher(texto, LIMITE + 1), card=card)
    assert longo.valida is False and "excede_300" in longo.checks
