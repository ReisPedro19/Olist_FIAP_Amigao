"""Properties 15, 40, 60, 61 e 62: Amigão com IA (tarefa 13.5).

Requisitos: 8.2, 8.3, 8.5, 8.9, 8.10, 8.11, 33.4, 33.5, 20.3, 20.10, 9.2, 9.7 e 40.4 a 40.10.
A Property 14 (guardrails de texto) está em ``test_guardrails_texto.py``.

Tudo roda em Modo_Simulado, sem rede, sem credenciais e com relógio injetado. O Gateway_LLM é o
real, ligado a um adaptador falso que devolve a saída gerada sem mudar nada. Os oráculos são
escritos aqui e não chamam as funções que o teste verifica (ver ``tests/geradores/amigao_ia.py``).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from hypothesis import HealthCheck, event, example, given, settings
from hypothesis import strategies as st

from olist.agentes.amigao import s6_explicador as s6
from olist.agentes.amigao.acoes import cancelar_preco_sugerido
from olist.composicao.acoes import montar_efeitos_amigao
from olist.nucleo.acoes import CodigoErroAcao, ErroAcao, PedidoAcao
from olist.nucleo.analise_humana import FilaAnaliseHumana, RepositorioAnaliseHumanaEmMemoria
from olist.nucleo.barramento import AGENTE_DO_DESTINO, Barramento
from olist.nucleo.configuracao.modelos import ConjuntoConfiguracao
from olist.nucleo.configuracao.regras import ORCAMENTO_LATENCIA_AMIGAO_MS, validar_conjunto
from olist.nucleo.estados_card import PayloadAcao
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.api.apoio_amigao import FonteFalsa, Montagem, formulario, montar_amigao
from tests.geradores.amigao_ia import (
    ORCAMENTO_MS,
    TIPOS_DE_SINAL_DO_AMIGAO,
    CenarioDoFormulario,
    ConfigDeLatencia,
    EntradaS6,
    SaidaDoModelo,
    SnapshotDoBanco,
    cadastros_do_amigao,
    cenarios_do_formulario,
    configs_de_latencia,
    decimais_do_resumo,
    decimal_de,
    entradas_s6,
    explicar_com,
    formatar_reais,
    json_do_modelo,
    saidas_do_modelo,
    snapshots_do_banco,
    texto_sql,
)
from tests.geradores.nucleo import sinais_validos
from tests.nucleo.apoio_acoes import (
    AMIGAO,
    AMIGAO_SEM_PRECO,
    SELLER,
    USUARIO,
    UUIDS,
    exemplo,
    montar,
    recalcular,
)
from tests.nucleo.configuracao.conftest import conjunto_basico

SEM_LENTIDAO = [HealthCheck.too_slow, HealthCheck.data_too_large]
JANELA_DIAS = Decimal(90)
#: Categorias de saída reprovada que a guarda do preço enxerga sozinha (as demais caem em outro
#: guardrail: ``numero_inventado`` em ``numero_ausente`` e ``card_resumo`` no esquema).
MONETARIAS = frozenset(
    {"vizinho", "tres_casas", "faixa_como_sugestao", "preco_do_seller", "extenso", "dois_valores"}
)


@st.composite
def _entrada_e_saida(draw: st.DrawFn) -> tuple[EntradaS6, SaidaDoModelo]:
    entrada = draw(entradas_s6())
    return entrada, draw(saidas_do_modelo(entrada))


def _numeros_permitidos(e: EntradaS6) -> set[Decimal]:
    """Números que o texto final pode trazer: Preco_Alvo, faixa, frete e a janela de 90 dias."""
    permitidos = {JANELA_DIAS}
    if e.alvo is not None:
        permitidos.add(decimal_de(e.alvo))
    if e.tem_faixa:
        permitidos |= {decimal_de(e.p25), decimal_de(e.p75)}
    if e.tem_frete:
        permitidos.add(decimal_de(e.frete))
    return permitidos


# Feature: olist-ai-agents-marketplace, Property 60: O Explicador_Amigao não cita preço diferente do Preco_Alvo  # noqa: E501
@settings(suppress_health_check=SEM_LENTIDAO, deadline=None)
@given(_entrada_e_saida())
# "R$ 1.000" é mil reais. A leitura 1,000 (três casas) não pode passar como o Preco_Alvo R$ 1,00.
@example(
    (
        EntradaS6(
            nivel="alta",
            alvo=100,
            motivo=None,
            p25=100000,
            p75=100000,
            frete=1,
            tem_faixa=False,
            tem_frete=False,
            dados_insuficientes=False,
            fora_faixa=False,
            sinal_pesa=False,
            preco_seller=1,
        ),
        SaidaDoModelo(
            texto=json_do_modelo(
                ["O preço sugerido é R$ 1,00.", "Sugiro cobrar R$ 1.000."],
                ["A análise usa só as vendas comparáveis dos últimos 90 dias."],
            ),
            aceita=False,
            categoria="faixa_como_sugestao",
            citados=(100000,),
        ),
    )
)
def test_property_60_explicador_nao_cita_preco_diferente_do_preco_alvo(
    par: tuple[EntradaS6, SaidaDoModelo],
) -> None:
    """Req 8.5, 8.9, 8.10, 8.11: só o Preco_Alvo exato passa; o resto cai no Texto_Padrao."""
    entrada, saida = par
    event(f"saida={saida.categoria}")
    resultado, chamadas = explicar_com(entrada, saida.texto)
    assert len(chamadas) == 1
    texto = " ".join([*resultado.frases, *resultado.bullets])

    # O texto final nunca traz número fora da entrada, nem Preco_Alvo trocado por outro valor.
    for numero in decimais_do_resumo(texto):
        assert numero in _numeros_permitidos(entrada), (texto, saida.categoria)
    if entrada.alvo is None:
        assert entrada.visao().motivo_preco_alvo in texto.lower()
        assert "sugerido é" not in texto
    else:
        assert decimal_de(entrada.alvo) in decimais_do_resumo(texto)

    # O card_resumo é só da REGRA: cada campo é o da entrada, em texto.
    resumo = resultado.card_resumo
    esperado = "não disponível" if entrada.alvo is None else formatar_reais(entrada.alvo)
    assert resumo["preco_alvo"] == esperado

    # A guarda do preço, sozinha, decide cada item do texto proposto: a rejeição de um preço a um
    # centavo do Preco_Alvo não pode depender do guardrail ``numero_ausente`` que vem depois.
    guarda = s6.guarda_preco_do_s6(entrada.visao())
    proposto = json.loads(saida.texto)
    itens = [*proposto["frases"], *proposto["bullets"]]
    achados = [d for item in itens for d in guarda.violacoes(item)]
    if saida.aceita:
        assert achados == [], (saida.texto, achados)
    elif saida.categoria in MONETARIAS:
        assert achados, (saida.categoria, saida.texto)

    if not saida.aceita:
        assert resultado.texto_padrao, (saida.categoria, saida.texto)
        assert resultado.perfil_usado is None
    elif not (entrada.dados_insuficientes or entrada.fora_faixa or entrada.sinal_pesa):
        assert not resultado.texto_padrao, (
            saida.categoria,
            saida.texto,
            resultado.motivo_degradacao,
        )
        assert resultado.perfil_usado is not None


# Feature: olist-ai-agents-marketplace, Property 15: Tom conforme confiança
@settings(suppress_health_check=SEM_LENTIDAO, deadline=None)
@given(_entrada_e_saida())
def test_property_15_tom_conforme_confianca(par: tuple[EntradaS6, SaidaDoModelo]) -> None:
    """Req 8.2, 8.3: tom direto só com confiança alta e dados suficientes; senão, conservador."""
    entrada, saida = par
    direto = entrada.nivel == "alta" and not entrada.dados_insuficientes
    esperado = "direto" if direto else "neutro_conservador"
    event(f"tom={esperado}")
    resultado, chamadas = explicar_com(entrada, saida.texto)
    # O tom vale para o contexto enviado ao modelo e para o resultado, com ou sem Texto_Padrao.
    assert chamadas[0][1].contexto["tom"] == esperado
    assert resultado.tom == esperado
    # A frase do preço do Texto_Padrao é da REGRA e muda com o tom. Confere em todo exemplo, e não
    # só quando o modelo foi reprovado.
    padrao = " ".join(s6.texto_padrao(entrada.visao())[0])
    if entrada.alvo is not None:
        # Um só nome para o valor. "referência" só aparece no aviso de cautela (tom conservador).
        assert "O preço sugerido é" in padrao, padrao
        assert "preço de referência" not in padrao, padrao
        assert ("referência" in padrao) is not direto, padrao
        assert ("A sugestão é fraca." in padrao) is (entrada.nivel == "baixa"), padrao
        if resultado.texto_padrao:
            assert " ".join(resultado.frases) == padrao


PERFIS_DA_CADEIA: list[dict[str, Any]] = [
    {
        "id": "openai-gpt",
        "provedor": "openai",
        "modelo": "modelo-a-definir",
        "endpoint": "https://api.openai.com/v1",
        "segredo_ref": "OPENAI_API_KEY",
        "local": False,
        "regiao_processamento": "regiao-a-definir",
    },
    {
        "id": "ollama-local",
        "provedor": "ollama",
        "modelo": "modelo-a-definir",
        "endpoint": "http://localhost:11434",
        "segredo_ref": None,
        "local": True,
    },
]


def _conjunto_do_amigao(c: ConfigDeLatencia) -> ConjuntoConfiguracao:
    """Configuração do Amigão com a cadeia do S6 (no subagente ou no agente) e o tempo de SQL."""
    llm: dict[str, Any] = {
        "timeout_ms": c.timeout_ms,
        "retentativas": c.retentativas,
        "fallback": list(c.fallback),
    }
    if c.timeout_total_ms is not None:
        llm["timeout_total_ms"] = c.timeout_total_ms
    amigao: dict[str, Any] = {"agente": "amigao", "tipo": "agente"}
    if c.no_subagente:
        amigao["subagentes"] = {"explicador_amigao": {"tipo": "subagente_ia", "llm": llm}}
    else:
        amigao["llm"] = llm
    if c.sql_regra_ms is not None:
        amigao["parametros_amigao"] = {"tempo_estimado_sql_regra_ms": c.sql_regra_ms}
    conjunto = conjunto_basico(amigao=amigao)
    conjunto.perfis.extend(dict(p) for p in PERFIS_DA_CADEIA)
    if c.timeout_total_ms is None:
        conjunto.global_["llm"].pop("timeout_total_ms", None)
    return conjunto


# Feature: olist-ai-agents-marketplace, Property 40: Orçamento de latência do Amigão
@settings(suppress_health_check=SEM_LENTIDAO, deadline=None)
@given(configs_de_latencia())
def test_property_40_orcamento_de_latencia_do_amigao(c: ConfigDeLatencia) -> None:
    """Req 33.4, 33.5: soma de S6 e SQL/REGRA acima de 3 s dá ``orcamento_latencia_excedido``."""
    assert ORCAMENTO_LATENCIA_AMIGAO_MS == ORCAMENTO_MS
    soma = c.soma_ms(padrao_sql_ms=1000)
    achados = validar_conjunto(_conjunto_do_amigao(c))
    motivos = [v.motivo for v in achados]
    event("soma=" + ("acima" if soma > ORCAMENTO_MS else "dentro"))
    event(f"cadeia={'total' if c.timeout_total_ms is not None else 'pior_caso'}")
    if soma > ORCAMENTO_MS:
        assert motivos.count("orcamento_latencia_excedido") == 1, (soma, motivos)
    else:
        assert motivos == [], (soma, motivos)


CAMPOS_DO_PRECO = ("preco_alvo", "motivo_preco_alvo", "base_preco_alvo", "faixa")
INSTANTE = datetime(2018, 8, 20, 12, 0, tzinfo=UTC)


def _fonte(snapshot: SnapshotDoBanco) -> FonteFalsa:
    return FonteFalsa(
        benchmark=dict(snapshot.benchmark),
        frete=dict(snapshot.frete),
        risco=[dict(r) for r in snapshot.risco],
    )


def _preco_e_faixa(card: dict[str, Any]) -> dict[str, Any]:
    corpo = card["corpo"]
    return {campo: corpo.get(campo) for campo in CAMPOS_DO_PRECO}


def _com_barramento(m: Montagem) -> Barramento:
    """Barramento real com o Amigão e os demais consumidores ligados. Os sinais que o próprio
    pipeline emite (``risco_logistico_alto``) também passam por ele, como em produção."""
    log = LogEstruturado(RepositorioLogEmMemoria(), lambda: INSTANTE)
    fila = FilaAnaliseHumana(RepositorioAnaliseHumanaEmMemoria(), log, lambda: INSTANTE)
    barramento = Barramento(m.viva, log, fila)
    for destino in AGENTE_DO_DESTINO:
        barramento.registrar_consumidor(destino, lambda _sinal: None)
    return barramento


@st.composite
def _cenario_de_sinais(
    draw: st.DrawFn,
) -> tuple[SnapshotDoBanco, dict[str, Any], list[dict[str, Any]], int]:
    snapshot = draw(snapshots_do_banco())
    cadastro = draw(cadastros_do_amigao())
    sinais = draw(
        st.lists(st.sampled_from(TIPOS_DE_SINAL_DO_AMIGAO).flatmap(sinais_validos), max_size=6)
    )
    return snapshot, cadastro, sinais, draw(st.integers(0, len(sinais)))


# Feature: olist-ai-agents-marketplace, Property 61: Sinais não alteram o Preco_Alvo
@settings(suppress_health_check=SEM_LENTIDAO, deadline=None)
@given(_cenario_de_sinais())
def test_property_61_sinais_nao_alteram_o_preco_alvo(
    cenario: tuple[SnapshotDoBanco, dict[str, Any], list[dict[str, Any]], int],
) -> None:
    """Req 20.3, 20.10: com sinais recebidos e emitidos, ``preco_alvo`` e faixa são os mesmos."""
    snapshot, cadastro, sinais, corte = cenario
    event(f"sinais={min(len(sinais), 3)}")
    sem_sinais = montar_amigao(fonte=_fonte(snapshot)).servico.analisar(
        formulario(**cadastro), correlacao="c-sem-sinais"
    )

    m = montar_amigao(fonte=_fonte(snapshot))
    barramento = _com_barramento(m)
    entregues = [barramento.emitir(sinal).status for sinal in sinais[:corte]]
    assert all(status in ("entregue", "fila_analise_humana") for status in entregues), entregues
    antes = m.servico.analisar(formulario(**cadastro), correlacao="c-com-sinais-1")
    entregues = [barramento.emitir(sinal).status for sinal in sinais[corte:]]
    assert all(status in ("entregue", "fila_analise_humana") for status in entregues), entregues
    depois = m.servico.analisar(formulario(**cadastro), correlacao="c-com-sinais-2")

    esperado = _preco_e_faixa(sem_sinais)
    event("preco_alvo=" + ("nulo" if esperado["preco_alvo"] is None else "presente"))
    event("sinais_do_pipeline=" + str(bool(m.sinais.sinais)))
    assert _preco_e_faixa(antes) == esperado
    assert _preco_e_faixa(depois) == esperado


APLICAR = "aplicar_preco_sugerido"


def _card_do_formulario(alvo: int | None) -> dict[str, Any]:
    if alvo is None:
        return exemplo(AMIGAO_SEM_PRECO)
    card = exemplo(AMIGAO)
    card["corpo"]["preco_alvo"] = texto_sql(alvo)
    return recalcular(card)


def _pedido(card: dict[str, Any], n: int) -> PedidoAcao:
    return PedidoAcao(
        id_acao=UUIDS[n],
        tipo=APLICAR,
        card_id=card["card_id"],
        versao_card=card["versao_card"],
        payload=PayloadAcao(),
        usuario_id=USUARIO,
        seller_id=SELLER,
        correlacao="c-formulario",
    )


# Feature: olist-ai-agents-marketplace, Property 62: Aplicar preço sugerido
@settings(suppress_health_check=SEM_LENTIDAO, deadline=None)
@given(cenarios_do_formulario())
def test_property_62_aplicar_preco_sugerido(cenario: CenarioDoFormulario) -> None:
    """Req 9.2, 9.7, 40.4 a 40.6, 40.9, 40.10, com o Serviço de Ações e o cancelamento reais.

    O campo de preço é do front-end e não tem equivalente em Python. O teste o mantém num modelo
    do formulário (``campo``) e liga cada ação do diálogo ao back-end real: confirmar chama o
    Serviço de Ações, cancelar chama ``cancelar_preco_sugerido``. O Card é a prova de que abrir,
    cancelar e editar não aplicam nada.
    """
    servico = montar(
        cards=[_card_do_formulario(cenario.alvo)], efeitos=dict(montar_efeitos_amigao())
    )
    card_id = AMIGAO_SEM_PRECO if cenario.alvo is None else AMIGAO
    log = LogEstruturado(RepositorioLogEmMemoria(), lambda: INSTANTE)
    alvo = None if cenario.alvo is None else texto_sql(cenario.alvo)
    campo = cenario.preco_inicial
    dialogo = False
    aplicacoes = 0
    for passo, (operacao, digitado) in enumerate(cenario.operacoes):
        card = servico.card(card_id)
        habilitada = APLICAR in card["acoes_permitidas"]
        # Req 40.9, 40.10: sem Preco_Alvo, a ação nunca está habilitada nem altera o campo.
        assert (not habilitada) if alvo is None else (habilitada or card["estado"] != "analisado")
        campo_antes = campo
        if operacao == "abrir":
            dialogo = habilitada
            assert campo == campo_antes
            assert servico.card(card_id) == card
        elif operacao == "editar":
            assert digitado is not None
            campo = digitado  # o campo segue editável, antes e depois de aplicar (Req 40.5)
            assert servico.card(card_id) == card
        elif operacao == "cancelar" and dialogo:
            devolvido = cancelar_preco_sugerido(
                card=card, usuario_id=USUARIO, seller_id=SELLER, correlacao="c-formulario", log=log
            )
            dialogo = False
            assert devolvido == card and servico.card(card_id) == card  # Req 40.6
        elif operacao == "confirmar" and dialogo:
            resposta = servico.servico.registrar(_pedido(card, passo))
            dialogo = False
            aplicacoes += 1
            assert alvo is not None
            decisao = resposta["card"]["corpo"]["decisao"]
            assert decisao == {"acao": APLICAR, "preco_final": alvo}  # Req 9.2, 9.7, 40.4
            campo = decisao["preco_final"]
            assert campo == alvo
        event(f"operacao={operacao}")
    event(f"aplicacoes={min(aplicacoes, 2)}")
    if alvo is None:
        # Pedido direto ao back-end sem Preco_Alvo: recusado, Card intocado (Req 40.9).
        card = servico.card(card_id)
        with pytest.raises(ErroAcao) as erro:
            servico.servico.registrar(_pedido(card, 59))
        assert erro.value.codigo == CodigoErroAcao.ACAO_NAO_PERMITIDA
        assert servico.card(card_id) == card
    else:
        # Só o Card muda quando houve confirmação, e no máximo uma vez (depois vem ``decidido``).
        assert aplicacoes <= 1
        assert (servico.card(card_id)["estado"] == "decidido") is (aplicacoes == 1)
