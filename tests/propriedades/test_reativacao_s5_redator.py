"""Property 26, parte do S5 Redator_Mensagem (tarefa 20.1; Req 19.6, 19.7, 19.12, 2.3, 35.1,
47.2).

A tarefa 20.6 consolidou a Property 26 com o S6 Validador_Mensagem em um único teste
(``tests/propriedades/test_reativacao_mensagem.py``). Este fica como apoio (``Apoio à Property
26``), com a parte do S5, para qualquer template aprovado, oferta, canal, tom e resposta do modelo
(Modo_Simulado ou modelo falso que desobedece):

* a mensagem é o template preenchido pela REGRA mais, no máximo, um complemento aprovado;
* variável ausente aparece como ``<falta_X>`` e não chama o LLM;
* a mensagem cabe em 300 caracteres sempre que o template preenchido cabe;
* nenhum valor de variável chega ao prompt, e o template vai só dentro do bloco de dado.

O esperado vem de ``tests/geradores/redator_mensagem.py``, uma referência independente. Sem rede,
sem credenciais e sem data atual.
"""

from __future__ import annotations

import json

from hypothesis import HealthCheck, event, example, given, settings
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from olist.agentes.reativacao import s5_redator as s5
from olist.llm.adaptadores.simulado import AdaptadorSimulado
from olist.llm.delimitacao import neutralizar
from olist.llm.gateway import GatewayLLM
from olist.llm.guardrails import contar_frases, tem_emoji
from tests.geradores.redator_mensagem import (
    LIMITE,
    NOMES_MARCADOS,
    PSEUDO,
    RAIZ,
    SELLER,
    CasoS5,
    Espiao,
    Falso,
    caso_com_tamanho,
    casos_s5,
    complemento,
    config,
    iscas,
    valores_que_nao_vao_ao_prompt,
)

_COMUM = json.loads((RAIZ / "contratos/comum.json").read_text("utf-8"))
CONTRATO = Draft202012Validator(
    json.loads(
        (RAIZ / "contratos/subagentes/reativacao_s5_redator_mensagem.json").read_text("utf-8")
    ),
    registry=Registry().with_resource(_COMUM["$id"], Resource.from_contents(_COMUM)),
)
#: Escrito à mão (não importado da produção): o que nunca pode estar no complemento.
_PROIBIDO_NO_COMPLEMENTO = (
    "garant",
    "recompr",
    "descont",
    "cupom",
    "grátis",
    "gratis",
    "hoje",
    "www",
    "http",
    "<falta_",
)


def _executar(caso: CasoS5) -> tuple[s5.ResultadoMensagem, Espiao]:
    interno = (
        AdaptadorSimulado()
        if caso.resposta_modelo is None
        else Falso(complemento(caso.resposta_modelo))
    )
    espiao = Espiao(interno)
    r = s5.redigir(
        GatewayLLM({"simulado": espiao}),
        config(),
        oferta=caso.oferta(),
        categoria_principal=caso.categoria,
        canal=caso.canal,
        templates=[*iscas(caso.tipo, caso.canal), caso.template],
        tom=caso.tom,
        nomes_categoria=NOMES_MARCADOS,
    )
    return r, espiao


# Apoio à Property 26 (teste em propriedades/test_reativacao_mensagem.py): Validação da mensagem
# de reativação
@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(casos_s5())
@example(caso_com_tamanho(LIMITE))
@example(caso_com_tamanho(LIMITE + 1))
@example(caso_com_tamanho(LIMITE - 1))
@example(caso_com_tamanho(LIMITE - 2))
@example(caso_com_tamanho(LIMITE - 2, resposta="Conte com a gente."))
@example(caso_com_tamanho(200, resposta="Conte com a gente se precisar de ajuda."))
@example(caso_com_tamanho(200, resposta="Você vai comprar de novo com certeza!"))
@example(caso_com_tamanho(200, resposta="Conte com a gente. Estamos aqui."))
@example(caso_com_tamanho(200, resposta="Separamos ² opções para você."))
def test_property_26_s5_template_faltantes_e_limite(caso: CasoS5) -> None:
    r, espiao = _executar(caso)
    preenchido, faltantes = caso.esperado()
    event(f"faltantes={bool(faltantes)}")
    event(f"status={r.status_etapa}")

    # Contrato e template: a mensagem começa pelo template preenchido, sem reescrita.
    assert r.saida is not None
    assert list(CONTRATO.iter_errors(r.como_dict())) == []
    mensagem = r.mensagem
    assert mensagem is not None
    assert mensagem == preenchido or mensagem.startswith(preenchido + " ")
    extra = mensagem[len(preenchido) :].strip()

    # Req 19.7: cada variável ausente vira <falta_X>, listada e presente no texto.
    assert r.faltantes == faltantes
    assert all(f in mensagem for f in faltantes)
    if faltantes:
        assert espiao.requisicoes == [] and r.texto_padrao and extra == ""

    # Req 19.6: o S5 nunca passa de 300 por causa do complemento e nunca corta o template.
    if len(preenchido) > LIMITE:
        assert extra == "" and r.excede_limite and espiao.requisicoes == []
    else:
        assert len(mensagem) <= LIMITE and not r.excede_limite
    if len(preenchido) >= LIMITE - 1:
        assert espiao.requisicoes == []

    # Req 19.6, 19.12, 2.4: o complemento aceito é 1 frase limpa, sem número e sem promessa.
    if extra:
        assert r.status_etapa == s5.STATUS_OK and not r.texto_padrao
        assert contar_frases(extra) <= 1 and len(extra) <= 120
        assert "!" not in extra and not tem_emoji(extra)
        assert not any(c.isdigit() for c in extra)
        assert not any(p in extra.lower() for p in _PROIBIDO_NO_COMPLEMENTO)
    else:
        assert r.status_etapa in (s5.STATUS_OK, s5.STATUS_DEGRADADO)
    # O Modo_Simulado sempre passa nos guardrails e no esquema quando há espaço.
    if caso.resposta_modelo is None and not faltantes and len(preenchido) < LIMITE - 1:
        assert r.status_etapa == s5.STATUS_OK and not r.texto_padrao, r.motivo
        if LIMITE - len(preenchido) - 1 >= 60:
            assert extra, "com espaço, o Modo_Simulado escreve o complemento"

    # Req 2.3, 35.1, 47.2: nenhum valor de variável nem identificador vai ao prompt, e o template
    # vai só dentro do bloco de dado.
    for req in espiao.requisicoes:
        enviado = (req.prompt_sistema + "\n" + req.prompt_usuario).lower()
        for valor in valores_que_nao_vao_ao_prompt(caso):
            assert valor.lower() not in enviado
        assert PSEUDO not in enviado and SELLER.lower() not in enviado
        assert neutralizar(caso.template.texto) not in req.prompt_sistema
        inicio = req.prompt_usuario.index("<<DADO:")
        fim = req.prompt_usuario.index("<<FIM:")
        assert inicio < req.prompt_usuario.index(neutralizar(caso.template.texto)) < fim

    # Modo_Simulado determinístico: a mesma entrada dá a mesma saída.
    if caso.resposta_modelo is None:
        assert _executar(caso)[0].como_dict() == r.como_dict()
