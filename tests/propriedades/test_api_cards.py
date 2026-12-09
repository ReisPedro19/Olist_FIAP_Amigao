"""Properties 29, 45, 46 e 66: o Card que a API_Painel monta e entrega (tarefa 10.7).

Requisitos: 26.8, 28.8, 46.7 (P29); 46.4, 46.5, 46.6, 46.8 (P45); 26.7, 26.10, 33.6, 33.8, 38.1,
38.2, 36.5 (P46); 48.2, 48.3, 48.10 (P66). Tudo roda em Modo_Simulado, sem rede, sem credenciais e
com relógio injetado. Cada propriedade é um único teste com no mínimo 100 exemplos.

**Oráculos.** Os esquemas vêm de ``tests/api/contratos.py`` (``contratos/``), lidos à parte do
Montador. O ``resultado`` de cada decisão sai da implementação de referência de
``tests/geradores/decisoes.py``, escrita a partir do critério do requisito.

**Limite conhecido da Property 46.** Os critérios 33.6, 33.8, 36.5, 38.1 e 38.2 dizem o que o
*Painel exibe*. Este arquivo cobre o lado do back-end: o Card entregue (montado, devolvido por
``POST /v1/acoes`` e publicado em ``card.atualizado``) traz os campos de transparência com os
valores que o pipeline informou, sem alteração. A exibição (Selo_IA, "texto padrão, sem IA",
fallback, Modo simulado) tem exemplos em ``tests/frontend/card.test.js`` e fica sem teste de
propriedade com fast-check: pendência para o ``dev-frontend`` e para a tarefa 4.5 do FE (ver a
Entrega).
"""

from __future__ import annotations

import copy
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import yaml
from fastapi import Request
from fastapi.responses import JSONResponse
from hypothesis import HealthCheck, event, example, given, settings
from hypothesis import strategies as st

from olist.api.erros import CodigoErro, ErroApi
from olist.api.montador_card import REGRAS_POR_TIPO, EntradaCard, MontadorCard, RegraDecisao
from olist.nucleo.acoes import EfeitoAcao
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.heranca import resolver
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from olist.nucleo.estados_card import FEEDBACK
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.api.ambiente_acoes import (
    AmbienteDeAcoes,
    PassoDeAcao,
    acoes_do_contrato,
    aplicacao_de_teste,
    conferir_erro_padronizado,
    equivalentes,
)
from tests.api.cliente_asgi import ClienteAsgi, Resposta
from tests.api.contratos import erros_de_esquema, validador_de_esquema
from tests.geradores.acoes import CENARIO_CICLO_DE_VIDA, payload_valido
from tests.geradores.cards import (
    CAMPOS_COMUNS_OBRIGATORIOS,
    CAMPOS_DE_TRANSPARENCIA,
    EXEMPLOS_DE_ENTRADA,
    CardArmazenado,
    CasoDeEntrada,
    DocumentoVariado,
    cards_armazenados,
    casos_de_entrada,
    documentos_variados,
    entrada_do_exemplo,
    entradas_validas,
    exemplo_de_card,
)
from tests.geradores.datas import datas_referencia
from tests.geradores.decisoes import (
    CENARIOS_DE_DECISAO,
    CenarioDeDecisao,
    SaidaDeLlm,
    saidas_de_llm,
)

INSTANTE = datetime(2018, 8, 20, 12, 0, tzinfo=UTC)
ESQUEMA_CARD = "esquema_card/card.json"
SEM_LENTIDAO = [HealthCheck.too_slow, HealthCheck.data_too_large]

# --------------------------------------------------------------------------- apoio


def montador_novo(
    regras_por_tipo: Mapping[str, Sequence[RegraDecisao]] = REGRAS_POR_TIPO,
) -> tuple[MontadorCard, RepositorioLogEmMemoria]:
    repo = RepositorioLogEmMemoria()
    log = LogEstruturado(repo, relogio=lambda: INSTANTE)
    return MontadorCard(log, regras_por_tipo), repo


@dataclass
class _EstadoDaRota:
    montador: MontadorCard | None = None
    entrada: EntradaCard | None = None


_ROTA = _EstadoDaRota()
_CAMINHO_DA_ROTA = "/v1/_teste/card"


def _instalar_rota_de_card() -> ClienteAsgi:
    """Rota de teste que entrega o Card do Montador, como a API_Painel entregaria (Req 46.4).

    Passa pela mesma aplicação (middleware de correlação, manipulador de ``ErroApi`` e log de erro)
    que ``POST /v1/acoes``. Só o teste a conhece: ela não existe no contrato nem na produção.
    """
    app = aplicacao_de_teste()
    if not getattr(app.state, "rota_de_card_de_teste", False):

        @app.get(_CAMINHO_DA_ROTA)
        async def entregar_card(_request: Request) -> JSONResponse:
            assert _ROTA.montador is not None and _ROTA.entrada is not None
            return JSONResponse(_ROTA.montador.montar(_ROTA.entrada))

        app.state.rota_de_card_de_teste = True
    return ClienteAsgi(app)


def entregar(montador: MontadorCard, entrada: EntradaCard) -> Resposta:
    cliente = _instalar_rota_de_card()
    _ROTA.montador, _ROTA.entrada = montador, entrada
    try:
        return cliente.get(_CAMINHO_DA_ROTA)
    finally:
        _ROTA.montador = _ROTA.entrada = None


# --------------------------------------------------------------------------- Property 29


@st.composite
def cards_montados(draw: st.DrawFn) -> DocumentoVariado:
    """Card que o Montador de verdade entrega, a partir de uma entrada válida qualquer."""
    montador, _ = montador_novo()
    card = montador.montar(draw(entradas_validas()))
    return DocumentoVariado("montador", ESQUEMA_CARD, card, 0)


def _ainda_valido(esquema: str, documento: Any) -> bool:
    return bool(validador_de_esquema(esquema).is_valid(documento))


#: Dois terços vêm do corpus de contratos (saídas de subagente, Cards, Configuracao_Agente) e um
#: terço do Montador.
documentos_para_ida_e_volta = st.one_of(
    documentos_variados(_ainda_valido),
    documentos_variados(_ainda_valido),
    cards_montados(),
)


@settings(max_examples=100, suppress_health_check=SEM_LENTIDAO)
@given(
    doc=documentos_para_ida_e_volta,
    ascii_apenas=st.booleans(),
    ordenar=st.booleans(),
    recuo=st.sampled_from((None, 2)),
)
@example(
    doc=DocumentoVariado("fixo", ESQUEMA_CARD, exemplo_de_card("card-review-0001"), 0),
    ascii_apenas=False,
    ordenar=True,
    recuo=2,
)
def test_property_29_round_trip_de_json_e_yaml(
    doc: DocumentoVariado, ascii_apenas: bool, ordenar: bool, recuo: int | None
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 29: Round-trip de JSON.

    Saída de subagente, Card e Configuracao_Agente válidos, serializados para JSON ou YAML e lidos
    de volta, voltam equivalentes (mesmos tipos e valores) e continuam válidos no próprio esquema.
    """
    event(f"origem={doc.origem.split('/')[0]}")
    original = doc.documento
    assert _ainda_valido(doc.esquema, original)

    em_json = json.dumps(
        original, allow_nan=False, ensure_ascii=ascii_apenas, sort_keys=ordenar, indent=recuo
    )
    de_json = json.loads(em_json)
    assert equivalentes(original, de_json)
    assert _ainda_valido(doc.esquema, de_json)
    # Serializar de novo o que voltou dá o mesmo texto: a ida e volta é estável.
    assert (
        json.dumps(
            de_json, allow_nan=False, ensure_ascii=ascii_apenas, sort_keys=ordenar, indent=recuo
        )
        == em_json
    )

    em_yaml = yaml.safe_dump(original, allow_unicode=not ascii_apenas, sort_keys=ordenar)
    de_yaml = yaml.safe_load(em_yaml)
    assert equivalentes(original, de_yaml)
    assert _ainda_valido(doc.esquema, de_yaml)
    # JSON e YAML contam a mesma história: o que veio de um é equivalente ao que veio do outro.
    assert equivalentes(de_json, de_yaml)


# --------------------------------------------------------------------------- Property 45


@dataclass(frozen=True)
class CasoDeEntrega:
    """Um Card a entregar: montado agora (``montador``) ou já guardado e alterado por uma ação."""

    via: str
    montador: CasoDeEntrada | None = None
    armazenado: CardArmazenado | None = None
    tipo_da_acao: str | None = None
    payload: Mapping[str, str] | None = None


#: Exemplos em que o seller ainda pode agir (os terminais só têm feedback, que não muda o Card).
EXEMPLOS_COM_ACAO = tuple(
    c
    for c in EXEMPLOS_DE_ENTRADA
    if any(a not in FEEDBACK for a in acoes_do_contrato(exemplo_de_card(c)))
)


@st.composite
def casos_de_entrega(draw: st.DrawFn) -> CasoDeEntrega:
    if draw(st.booleans()):
        return CasoDeEntrega("montador", montador=draw(casos_de_entrada()))
    base = exemplo_de_card(draw(st.sampled_from(EXEMPLOS_COM_ACAO)))
    candidatas = [a for a in acoes_do_contrato(base) if a not in FEEDBACK]
    tipo = draw(st.sampled_from(candidatas))
    return CasoDeEntrega(
        "acao",
        armazenado=draw(cards_armazenados(base)),
        tipo_da_acao=tipo,
        payload=draw(payload_valido(tipo, base)),
    )


def _entrega_pelo_montador(caso: CasoDeEntrada) -> None:
    montador, repo = montador_novo()
    resposta = entregar(montador, caso.entrada)
    if caso.defeito is None:
        assert resposta.status == 200, resposta.corpo
        card = resposta.json()
        assert erros_de_esquema(ESQUEMA_CARD, card) == []
        assert not [c for c in CAMPOS_COMUNS_OBRIGATORIOS if c not in card]
        # A cada campo comum que falta, o Esquema_Card 1.1 recusa o Card (o Painel não o aceitaria).
        for campo in CAMPOS_COMUNS_OBRIGATORIOS:
            sem_campo = {k: v for k, v in card.items() if k != campo}
            assert erros_de_esquema(ESQUEMA_CARD, sem_campo), campo
        assert not [e for e in repo.consultar() if e.evento == "card_descartado"]
        return
    corpo = conferir_erro_padronizado(resposta, CodigoErro.CARD_INVALIDO, 500)
    assert corpo["detalhes"], caso.defeito
    assert all(set(d) == {"campo", "motivo"} and d["campo"] for d in corpo["detalhes"])
    # Nenhum pedaço do Card inválido sai na resposta nem no log (pode ter PII e texto do cliente).
    sai = resposta.corpo.decode("utf-8") + json.dumps(
        [(e.detalhes, e.resultado) for e in repo.consultar()], default=str, ensure_ascii=False
    )
    if caso.pii is not None:
        assert caso.pii not in sai
        assert any(d["motivo"] == "pii_evidente" for d in corpo["detalhes"])
    assert [e.resultado for e in repo.consultar() if e.evento == "card_descartado"] == [
        {"codigo": "CARD_INVALIDO"}
    ]


def _entrega_pela_acao(caso: CasoDeEntrega) -> None:
    assert caso.armazenado is not None and caso.tipo_da_acao is not None
    guardado = caso.armazenado
    ambiente = AmbienteDeAcoes([guardado.card], instante=INSTANTE, efeitos=_EFEITOS_DO_CICLO)
    card_id = guardado.card["card_id"]
    passo = PassoDeAcao(
        caso.tipo_da_acao,
        card_id,
        "3f1c2d54-8a7e-4b0e-9d6a-1c2b3a4d5e01",
        int(guardado.card["versao_card"]),
        dict(caso.payload or {}),
    )
    antes = ambiente.card(card_id)
    resposta = ambiente.agir(passo)
    if guardado.defeito is None:
        assert resposta.status == 200, resposta.corpo
        assert erros_de_esquema(ESQUEMA_CARD, resposta.json()["card"]) == []
        assert ambiente.eventos_de_card(), "o Card válido é publicado"
        return
    corpo = conferir_erro_padronizado(resposta, CodigoErro.CARD_INVALIDO, 500)
    assert corpo["detalhes"], guardado.defeito
    # O Card inválido não é entregue: nem na resposta, nem no evento, nem gravado, nem registrado.
    assert ambiente.card(card_id) == antes
    assert not ambiente.eventos_de_card()
    assert not ambiente.entradas()
    assert [e.resultado["codigo"] for e in ambiente.entradas("acao_card_invalido")] == [
        "CARD_INVALIDO"
    ]


_EFEITOS_DO_CICLO: dict[str, EfeitoAcao] = dict(CENARIO_CICLO_DE_VIDA.efeitos)


@settings(max_examples=100, suppress_health_check=SEM_LENTIDAO)
@given(caso=casos_de_entrega())
@example(
    caso=CasoDeEntrega(
        "montador",
        montador=CasoDeEntrada(
            entrada_do_exemplo(exemplo_de_card("card-amigao-0001"), confianca="altissima"),
            "confianca_fora_do_enum",
        ),
    )
)
def test_property_45_card_so_e_entregue_se_satisfaz_o_esquema(caso: CasoDeEntrega) -> None:
    """Feature: olist-ai-agents-marketplace, Property 45: Esquema_Card e erros padronizados.

    O Card só chega ao Painel se satisfaz o Esquema_Card 1.1 (todos os campos comuns). Senão a API
    o descarta e responde erro JSON com código, mensagem em português e correlação. Cobre as duas
    portas por onde o Card sai: o Montador e o Card novo de ``POST /v1/acoes``.
    """
    event(f"via={caso.via}")
    if caso.montador is not None:
        event(f"defeito={caso.montador.defeito}")
        _entrega_pelo_montador(caso.montador)
    else:
        assert caso.armazenado is not None
        event(f"defeito={caso.armazenado.defeito}")
        _entrega_pela_acao(caso)


# --------------------------------------------------------------------------- Property 46


@settings(max_examples=100, suppress_health_check=SEM_LENTIDAO)
@given(entrada=entradas_validas())
def test_property_46_card_traz_os_campos_de_transparencia(entrada: EntradaCard) -> None:
    """Feature: olist-ai-agents-marketplace, Property 46: Campos de transparência no Card.

    Lado do back-end: o Card entregue (montado, devolvido por ``POST /v1/acoes`` e publicado em
    ``card.atualizado``) traz confiança, Data_Referencia, ``n``, ``usa_llm``, ``perfil_usado``,
    ``fallback``, ``texto_padrao`` e ``modo_simulado`` com os valores do pipeline, sem mudança.
    """
    event(f"usa_llm={entrada.usa_llm} fallback={entrada.fallback} padrao={entrada.texto_padrao}")
    montador, _ = montador_novo()
    resposta = entregar(montador, entrada)
    assert resposta.status == 200, resposta.corpo
    card = resposta.json()
    esperado = {
        "confianca": entrada.confianca,
        "data_referencia": entrada.data_referencia.isoformat(),
        "n": entrada.n,
        "usa_llm": entrada.usa_llm,
        "perfil_usado": entrada.perfil_usado,
        "fallback": entrada.fallback,
        "texto_padrao": entrada.texto_padrao,
        "modo_simulado": entrada.modo_simulado,
    }
    assert set(esperado) == set(CAMPOS_DE_TRANSPARENCIA)
    assert all(equivalentes(card[campo], valor) for campo, valor in esperado.items()), card
    # O Painel decide o que exibir só por estes campos: nenhum pode ficar de fora do Card.
    assert esperado.keys() <= card.keys()

    # Uma ação aceita muda o Card, mas não o que o Painel mostra sobre a procedência do texto.
    ambiente = AmbienteDeAcoes([card], instante=INSTANTE, efeitos=_EFEITOS_DO_CICLO)
    candidatas = [a for a in acoes_do_contrato(card) if a not in FEEDBACK]
    if not candidatas:
        return
    tipo = candidatas[0]
    passo = PassoDeAcao(
        tipo,
        card["card_id"],
        "3f1c2d54-8a7e-4b0e-9d6a-1c2b3a4d5e02",
        int(card["versao_card"]),
        _primeiro_payload(tipo, card),
    )
    acao = ambiente.agir(passo)
    assert acao.status == 200, acao.corpo
    novo = acao.json()["card"]
    publicados = ambiente.eventos_de_card()
    assert len(publicados) == 1
    for visto in (novo, publicados[0].dados["card"]):
        assert all(equivalentes(visto[campo], valor) for campo, valor in esperado.items())


def _primeiro_payload(tipo: str, card: Mapping[str, Any]) -> dict[str, str]:
    """Payload mínimo e válido de cada ação (sem sorteio: a Property 46 não varia o payload)."""
    if tipo == "ajustar_preco":
        return {"preco": "99.90"}
    if tipo == "editar":
        return {"texto_editado": "Olá. Seguimos com o seu caso."}
    return {}


# --------------------------------------------------------------------------- Property 66

_CONJUNTO_BASE = carregar_conjunto()


def _servico_de_versoes() -> ServicoVersoes:
    servico = ServicoVersoes(
        RepositorioVersoesEmMemoria(), lambda: datetime(2018, 8, 20, 12, 0, tzinfo=UTC)
    )
    servico.registrar_inicial(copy.deepcopy(_CONJUNTO_BASE), "qa-testes")
    return servico


def _etapas_com(
    exemplo: Mapping[str, Any], saidas: Mapping[str, Mapping[str, Any]], llm: Mapping[str, Any]
) -> list[dict[str, Any]]:
    """Trilha do exemplo com a ``saida`` de cada etapa: SQL e REGRA de ``saidas``, IA de ``llm``."""
    return [
        {
            **etapa,
            "saida": copy.deepcopy(
                dict(llm if etapa["tipo"] == "ia" else saidas.get(etapa["subagente"], {}))
            ),
        }
        for etapa in exemplo["trilha"]
    ]


def _corpo_com_texto(corpo: Mapping[str, Any], texto: SaidaDeLlm) -> dict[str, Any]:
    novo = copy.deepcopy(dict(corpo))
    if isinstance(novo.get("texto"), dict):
        novo["texto"] = {"frases": list(texto.frases), "bullets": list(texto.bullets)}
    return novo


@st.composite
def casos_de_decisao(draw: st.DrawFn) -> tuple[CenarioDeDecisao, ServicoVersoes, int]:
    """Cenário, histórico de versões da configuração e a versão em que o Card foi gerado."""
    cenario = draw(st.sampled_from(CENARIOS_DE_DECISAO))
    servico = _servico_de_versoes()
    for _ in range(draw(st.integers(min_value=0, max_value=3))):
        vigente = servico.conjunto_em().agentes[cenario.agente_id]  # type: ignore[union-attr]
        servico.aplicar(cenario.agente_id, draw(cenario.edicoes(vigente)), "qa-testes")
    versao = draw(st.integers(min_value=1, max_value=servico.versao_atual()))
    return cenario, servico, versao


@settings(max_examples=100, suppress_health_check=SEM_LENTIDAO)
@given(caso=casos_de_decisao(), data=st.data(), llm=saidas_de_llm(), dia=datas_referencia)
def test_property_66_decisoes_explicadas_no_card(
    caso: tuple[CenarioDeDecisao, ServicoVersoes, int],
    data: st.DataObject,
    llm: SaidaDeLlm,
    dia: Any,
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 66: Decisões explicadas no Card.

    Cada item de ``decisoes`` tem ``valor`` igual ao da saída do Subagente_SQL ou REGRA,
    ``limiar`` igual ao da Configuracao_Agente na ``versao_config`` do Card (não à vigente) e
    ``resultado`` igual ao da implementação de referência. Trocar a saída do LLM, até por uma
    adversarial, não muda ``decisoes``.
    """
    cenario, servico, versao = caso
    config = resolver(servico.conjunto_em(versao), cenario.agente_id).valores  # type: ignore[arg-type]
    event(f"agente={cenario.agente_id} versoes={servico.versao_atual()}")
    event(f"versao_antiga={versao != servico.versao_atual()}")
    saidas = data.draw(cenario.saidas(config))
    for subagente, saida in saidas.items():
        assert erros_de_esquema(cenario.esquemas_de_saida[subagente], saida) == []

    exemplo = exemplo_de_card(cenario.exemplo)
    montador, _ = montador_novo({cenario.tipo_card: cenario.regras})

    def montar(saida_ia: Mapping[str, Any], texto: SaidaDeLlm) -> dict[str, Any]:
        entrada = entrada_do_exemplo(
            exemplo,
            versao_config=versao,
            data_referencia=dia,
            etapas=_etapas_com(exemplo, saidas, saida_ia),
            parametros=copy.deepcopy(dict(config)),
            corpo=_corpo_com_texto(exemplo["corpo"], texto),
        )
        return montador.montar(entrada)

    neutro = SaidaDeLlm(
        {"frases": ["Texto padrão."], "bullets": ["Sem dado novo."]},
        ["Texto padrão."],
        ["Sem dado novo."],
    )
    base = montar(neutro.saida, neutro)
    assert base["versao_config"] == versao

    esperado = [ref.decisao(saidas, config) for ref in cenario.referencias]
    assert [d["regra"] for d in base["decisoes"]] == [r.regra for r in cenario.regras]
    assert base["decisoes"] == esperado
    assert all(
        equivalentes(d["limiar"], ref.limiar(config))
        and equivalentes(d["valor"], ref.valor(saidas))
        for d, ref in zip(base["decisoes"], cenario.referencias, strict=True)
    )

    # LLM trocado por qualquer saída. A saída da etapa IA (números inventados, instruções) nunca
    # muda as decisões. O texto do Card pode ser descartado por PII, e nunca sai com decisão outra.
    assert montar(llm.saida, neutro)["decisoes"] == base["decisoes"]
    try:
        com_texto = montar(llm.saida, llm)
    except ErroApi as erro:
        assert erro.codigo is CodigoErro.CARD_INVALIDO
        event("texto_do_llm=card_descartado")
        return
    event("texto_do_llm=card_entregue")
    assert com_texto["decisoes"] == base["decisoes"]
