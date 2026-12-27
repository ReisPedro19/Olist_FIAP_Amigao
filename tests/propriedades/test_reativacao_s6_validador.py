"""Property 26, parte do S6 Validador_Mensagem (tarefa 20.2; Req 19.8, 19.9, 43.10, 19.6, 19.7,
19.12; R-13).

A tarefa 20.6 consolidou a Property 26 em um único teste
(``tests/propriedades/test_reativacao_mensagem.py``). Este fica como apoio (``Apoio à Property
26``), com a parte do S6, para qualquer mensagem gerada a partir dos templates aprovados, das 73
categorias reais e de qualquer Alçada, com ou sem fragmentos que violam um check:

* a mensagem é aprovada exatamente quando não tem fragmento proibido e tem até 300 caracteres;
* os fragmentos cobrem as famílias da revisão de segurança da 20.2: pedido de dado pessoal (A1),
  URL e canal fora da plataforma (A2), número diferente do cupom (M1), prazo e promessa com
  letras isoladas (M2), exclamações, marcador incompleto e HTML (B2, B3 e B5), e frases limpas
  que não podem disparar nada (falsos positivos);
* e as da revalidação: domínio com ponto disfarçado e encurtador sem ponto (R1), canal fora da
  plataforma (R2), dado pessoal por paráfrase (R3), segundo percentual e oferta repetida ou sem
  fim (R4);
* cada fragmento injetado aparece em ``checks``, e ``excede_300`` aparece exatamente acima de 300;
* ``motivo`` é o primeiro check na ordem do contrato, ``checks`` não repete, e a saída valida
  contra o contrato do S6;
* o S6 não reescreve a mensagem e dá o mesmo resultado para a mensagem do S5 e para o texto
  editado pelo seller sobre o corpo do Card (R-13).

O esperado vem de ``tests/geradores/validador_mensagem.py``. Sem rede, sem credenciais e sem
data atual.
"""

from __future__ import annotations

import json

from hypothesis import HealthCheck, event, example, given, settings

from olist.agentes.reativacao import s6_validador as s6
from olist.composicao.acoes import montar_config_validador_mensagem
from olist.composicao.reviews import montar_sinteticos
from tests.geradores.redator_mensagem import oferta_cross_sell, oferta_cupom
from tests.geradores.validador_mensagem import (
    FRAGMENTOS,
    LIMITE,
    ORDEM_DOS_CHECKS,
    CasoS6,
    caso_com_fragmento,
    caso_com_tamanho,
    casos_s6,
)

CONFIG = montar_config_validador_mensagem(montar_sinteticos().termos)


def _cupom(caso: CasoS6) -> s6.CupomDaAlcada | None:
    a = caso.alcada
    return None if a is None else s6.CupomDaAlcada(a.piso, a.piso, a.teto)


# Apoio à Property 26 (teste em propriedades/test_reativacao_mensagem.py): Validação da mensagem
# de reativação
@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(casos_s6())
@example(caso_com_tamanho(LIMITE))
@example(caso_com_tamanho(LIMITE + 1))
@example(caso_com_tamanho(LIMITE, cupom=False))
@example(caso_com_tamanho(LIMITE + 1, cupom=False))
@example(caso_com_tamanho(LIMITE - 1))
@example(caso_com_fragmento(" Volte a comprar.", "promessa_proibida", cupom=True))
@example(caso_com_fragmento(" Oi!!", "formato_proibido"))
@example(caso_com_fragmento(" Na <falta_categoria>.", "variavel_ausente"))
@example(caso_com_fragmento(" Leve 10% off.", "cupom_divergente"))
@example(caso_com_fragmento(" Leve 60% off.", "acima_do_teto", cupom=True))
@example(caso_com_fragmento(" Leve 15% off.", "cupom_divergente", cupom=True))
@example(caso_com_fragmento(" Fale em ana@exemplo.com.", "pii"))
@example(caso_com_fragmento(" Informe seu C.P.F.", "termo_proibido", cupom=True))
@example(caso_com_fragmento(" Veja olist ponto com.", "url_nao_autorizada", cupom=True))
@example(caso_com_fragmento(" Leve 2 pague 1.", "cupom_divergente", cupom=True))
@example(caso_com_fragmento(" Conte 20 vezes conosco.", "cupom_divergente", cupom=True))
@example(caso_com_fragmento(" Conte 10 vezes conosco.", "cupom_divergente"))
@example(caso_com_fragmento(" G.a.r.a.n.t.i.d.o.", "promessa_proibida"))
@example(caso_com_fragmento(" Oi! Tchau!", "formato_proibido"))
@example(caso_com_fragmento(" Veja minhaloja\u3002com\u3002br.", "url_nao_autorizada", cupom=True))
@example(caso_com_fragmento(" Fale no zapzap.", "url_nao_autorizada", cupom=True))
@example(caso_com_fragmento(" Confirme a identidade.", "termo_proibido", cupom=True))
@example(caso_com_fragmento(" Mais 10 por cento.", "cupom_divergente", cupom=True))
@example(caso_com_fragmento(" E outro de 10%.", "cupom_divergente", cupom=True))
@example(caso_com_fragmento(" Separamos 10 opções.", "cupom_divergente"))
def test_property_26_validador_da_mensagem(caso: CasoS6) -> None:
    cupom = _cupom(caso)
    resultado = s6.validar_mensagem(caso.texto, cupom=cupom, config=CONFIG)
    checks = set(resultado.checks)
    event(f"valida={resultado.valida}")
    for c in resultado.checks:
        event(f"check={c}")

    assert resultado.valida is caso.deve_ser_valida, (caso, resultado.checks)
    assert caso.obrigatorios <= checks, (caso, resultado.checks)
    assert ("excede_300" in checks) is (len(caso.texto) > LIMITE)

    # Ordem, motivo e contrato.
    assert list(resultado.checks) == [c for c in ORDEM_DOS_CHECKS if c in checks]
    assert resultado.motivo == (resultado.checks[0] if resultado.checks else None)
    saida = resultado.como_dict()
    assert s6.validar_no_contrato(saida)
    assert saida["mensagem"] == caso.texto  # não reescreve
    assert saida["caracteres"] == len(caso.texto)
    assert caso.texto not in json.dumps(resultado.detalhes_log(), ensure_ascii=False)

    # R-13: a mesma regra para a mensagem do S5 e para o texto editado sobre o corpo do Card.
    oferta = (
        oferta_cross_sell()
        if caso.alcada is None
        else oferta_cupom(piso=caso.alcada.piso, teto=caso.alcada.teto)
    )
    faltantes = ["<falta_categoria>"] if caso.faltantes else []
    do_s5 = s6.validar_saida_do_s5(
        {"mensagem": caso.texto, "faltantes": faltantes}, oferta=oferta, config=CONFIG
    )
    editado = s6.revalidar_texto_editado(caso.texto, {"oferta": oferta.como_dict()}, CONFIG)
    assert editado == resultado
    if caso.faltantes:  # Req 19.7: ``faltantes`` do S5 reprova mesmo sem o marcador no texto
        assert do_s5.checks == tuple(
            c for c in ORDEM_DOS_CHECKS if c in checks | {"variavel_ausente"}
        )
    else:
        assert do_s5 == resultado


def test_os_fragmentos_cobrem_todos_os_checks_do_contrato() -> None:
    """Os geradores injetam cada check do enum (os de cupom, PII e tamanho por construção)."""
    por_construcao = {"excede_300", "acima_do_teto", "pii", "cupom_divergente", "mensagem_vazia"}
    assert set(FRAGMENTOS) | por_construcao == set(ORDEM_DOS_CHECKS)
