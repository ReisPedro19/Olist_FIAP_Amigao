"""Propriedades do consumidor ``detector_atraso`` e da nota de sinal do Card do caso (#406).

FE Req 24.1, Req 20.1, 20.2 e 20.14, Esquema_Card 1.1 (``sinais_contexto``). Modo_Simulado, sem
rede, sem credenciais e sem relógio: toda data é gerada e a REGRA só compara com a
Data_Referencia passada.

- Property 28 (Barramento real com a caixa ligada pela raiz): o ``risco_logistico_alto`` aceito
  chega à caixa do Detector_Atraso, na ordem, e nada mais chega a ela.
- Nota pela rota e pela validade (FE Req 24.1 e Req 20.14; o design não numera esta propriedade):
  oráculo escrito à parte da REGRA de produção.
- Property F6: a nota não carrega payload nem PII, mesmo com PII plantada no sinal.
"""

from __future__ import annotations

import copy
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from hypothesis import HealthCheck, event, given, settings
from hypothesis import strategies as st
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from olist.agentes.reviews.sinais_contexto import RESUMO_RISCO, RotaDoPedido, notas_de_contexto
from olist.composicao.reviews_app import montar_caixa_de_sinais_detector
from olist.nucleo.analise_humana import FilaAnaliseHumana, RepositorioAnaliseHumanaEmMemoria
from olist.nucleo.barramento import Barramento
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.geradores.nucleo import (
    esquema_do_sinal,
    sinais_de_tipo_invalido,
    sinais_fora_do_contrato,
    sinais_validos,
)
from tests.geradores.textos_pii import cpfs, emails, nomes, telefones

CONFIG = settings(
    max_examples=200,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)
CONJUNTO_BASE = carregar_conjunto()
AGORA = datetime(2018, 8, 29, 12, 0, tzinfo=UTC)
ESQUEMA_CARD = Path(__file__).resolve().parents[2] / "contratos" / "esquema_card"


def _validador_das_notas() -> Draft202012Validator:
    comum = json.loads((ESQUEMA_CARD / "comum.json").read_text(encoding="utf-8"))
    esquema = json.loads((ESQUEMA_CARD / "sinais_contexto.json").read_text(encoding="utf-8"))
    registro: Registry[Any] = Registry().with_resource(comum["$id"], Resource.from_contents(comum))
    return Draft202012Validator(esquema, registry=registro)


NOTAS_VALIDAS = _validador_das_notas()


def _barramento() -> tuple[Barramento, RepositorioLogEmMemoria]:
    viva = ConfiguracaoViva(ServicoVersoes(RepositorioVersoesEmMemoria(), lambda: AGORA))
    viva.iniciar(copy.deepcopy(CONJUNTO_BASE), "teste")
    repositorio = RepositorioLogEmMemoria()
    log = LogEstruturado(repositorio, lambda: AGORA)
    fila = FilaAnaliseHumana(RepositorioAnaliseHumanaEmMemoria(), log, lambda: AGORA)
    return Barramento(viva, log, fila), repositorio


# ----------------------------------------------------------------------------- Property 28


@CONFIG
@given(
    fluxo=st.lists(
        st.one_of(
            sinais_validos(),
            sinais_validos("risco_logistico_alto"),
            sinais_de_tipo_invalido(),
            sinais_fora_do_contrato().map(lambda par: par[0]),
        ),
        min_size=1,
        max_size=10,
    )
)
def test_property_28_risco_aceito_chega_so_a_caixa_do_detector(
    fluxo: list[dict[str, Any]],
) -> None:
    # Feature: olist-ai-agents-marketplace, Property 28: Para qualquer sinal, o Barramento aceita
    # somente os quatro tipos autorizados, rejeita qualquer outro (aqui: e o risco_logistico_alto
    # aceito chega ao consumidor do Detector_Atraso ligado pela raiz, FE Req 24.1).
    barramento, repositorio = _barramento()
    caixa = montar_caixa_de_sinais_detector(barramento)
    esperados: list[dict[str, Any]] = []
    for numero, sinal in enumerate(fluxo):
        sinal = copy.deepcopy(sinal)
        if isinstance(sinal.get("correlacao"), str):
            sinal["correlacao"] = f"{sinal['correlacao']}-{numero}"
        tipo = sinal.get("tipo")
        aceito = tipo == "risco_logistico_alto" and esquema_do_sinal(tipo).is_valid(sinal)
        resultado = barramento.emitir(sinal)
        event(f"risco_aceito={aceito}")
        if aceito:
            assert resultado.status == "entregue"
            esperados.append(sinal)
    assert list(caixa.sinais()) == esperados
    sem_consumidor = [
        e
        for e in repositorio.consultar()
        if e.evento == "sinal_sem_consumidor"
        and (e.detalhes or {}).get("destino") == "detector_atraso"
    ]
    assert sem_consumidor == []


# -------------------------------------------------- nota pela rota e pela validade (oráculo)

SELLERS = ("a" * 32, "b" * 32)
CATEGORIAS = ("cama_mesa_banho", "esporte_lazer", "moveis_decoracao")
UFS = ("SP", "MG", "RJ", "AM")
BASE = date(2018, 8, 20)


@st.composite
def rotas(draw: st.DrawFn) -> RotaDoPedido:
    return RotaDoPedido(
        seller_id=draw(st.sampled_from(SELLERS)),
        ufs_origem=frozenset(draw(st.sets(st.sampled_from(UFS[:2]), min_size=1))),
        uf_destino=draw(st.sampled_from(UFS)),
        categorias=frozenset(draw(st.sets(st.sampled_from(CATEGORIAS), min_size=1))),
    )


def _quase(draw: st.DrawFn, certo: Any, opcoes: tuple[Any, ...]) -> Any:
    """O valor da rota em 7 de 8 vezes, para a chave bater em boa parte dos exemplos."""
    return certo if draw(st.integers(0, 7)) else draw(st.sampled_from(opcoes))


@st.composite
def sinais_perto_da_rota(draw: st.DrawFn, rota: RotaDoPedido) -> dict[str, Any]:
    """``risco_logistico_alto`` com chave quase sempre igual à da rota e datas de um intervalo
    pequeno, para cair nos extremos da validade."""
    emitido = BASE + timedelta(days=draw(st.integers(-4, 4)))
    valido_ate = emitido + timedelta(days=draw(st.integers(0, 6)))
    destinos = set(draw(st.sets(st.sampled_from(UFS), max_size=2)))
    if draw(st.integers(0, 7)):
        destinos.add(rota.uf_destino)
    return {
        "tipo": "risco_logistico_alto",
        "origem": "amigao",
        "destino": "detector_atraso",
        "payload": {
            "seller_id": _quase(draw, rota.seller_id, SELLERS),
            "categoria_canonica": _quase(draw, min(rota.categorias), CATEGORIAS),
            "uf_origem": _quase(draw, min(rota.ufs_origem), UFS[:2]),
            "classe": "alta",
            "confianca_rota": draw(st.sampled_from(("baixa", "media", "alta"))),
            "destinos_alto_risco": sorted(destinos),
            "id_formulario": str(draw(st.uuids())),
            "valido_ate": valido_ate.isoformat(),
        },
        "data_referencia": emitido.isoformat(),
        "versao_config": 1,
        "correlacao": "c-1",
    }


@st.composite
def cenarios(draw: st.DrawFn) -> tuple[RotaDoPedido, list[dict[str, Any]]]:
    rota = draw(rotas())
    return rota, draw(st.lists(sinais_perto_da_rota(rota), max_size=4))


def _vale(sinal: dict[str, Any], rota: RotaDoPedido, ref: date) -> bool:
    """Oráculo: a tabela "Interações entre agentes" do design de front-end, literal."""
    p = sinal["payload"]
    inicio = date.fromisoformat(sinal["data_referencia"])
    fim = date.fromisoformat(p["valido_ate"])
    return (
        p["seller_id"] == rota.seller_id
        and p["categoria_canonica"] in rota.categorias
        and p["uf_origem"] in rota.ufs_origem
        and rota.uf_destino in p["destinos_alto_risco"]
        and (ref - inicio).days >= 0
        and (fim - ref).days >= 0
    )


@CONFIG
@given(
    cenario=cenarios(),
    deslocamento=st.integers(-5, 11),
    embaralhar=st.randoms(use_true_random=False),
)
def test_nota_sai_so_quando_algum_sinal_vale_para_a_rota_na_data_referencia(
    cenario: tuple[RotaDoPedido, list[dict[str, Any]]],
    deslocamento: int,
    embaralhar: Any,
) -> None:
    # Feature: olist-frontend-identidade-visual, FE Req 24.1 e Req 20.14 (sem Property numerada
    # no design): casos de pedidos do seller na categoria, com destino em destinos_alto_risco,
    # recebem a nota enquanto o sinal vale na Data_Referencia do Card.
    rota, sinais = cenario
    ref = BASE + timedelta(days=deslocamento)
    esperado = any(_vale(s, rota, ref) for s in sinais)
    event(f"nota={esperado}")
    notas = notas_de_contexto(sinais, rota, ref)
    assert notas == (
        [{"tipo": "risco_logistico_alto", "origem": "amigao", "resumo": RESUMO_RISCO}]
        if esperado
        else []
    )
    assert NOTAS_VALIDAS.is_valid(notas)
    outra_ordem = list(sinais)
    embaralhar.shuffle(outra_ordem)
    assert notas_de_contexto(outra_ordem, rota, ref) == notas  # não depende da ordem de chegada


# ------------------------------------------------------------------------------ Property F6

_pii = st.one_of(emails, cpfs, nomes, telefones)


@CONFIG
@given(
    sinal=sinais_validos("risco_logistico_alto"),
    pii=st.dictionaries(
        st.sampled_from(["email", "cpf", "nome", "telefone", "customer_city"]),
        _pii,
        min_size=1,
    ),
    uf_destino=st.sampled_from(UFS),
)
def test_property_f6_nota_nao_carrega_payload_nem_pii(
    sinal: dict[str, Any], pii: dict[str, str], uf_destino: str
) -> None:
    # Feature: olist-frontend-identidade-visual, Property F6: Para qualquer sinal emitido, o
    # payload identifica o cliente apenas por cliente_pseudo e não contém campos PII (aqui: a
    # nota no Card não repete nada do payload, nem PII plantada fora do contrato).
    # Sinal que vale para a rota na Data_Referencia, para a nota sair em todo exemplo.
    p = {
        **sinal["payload"],
        "destinos_alto_risco": sorted({*sinal["payload"]["destinos_alto_risco"], uf_destino}),
        "valido_ate": sinal["data_referencia"],
    }
    rota = RotaDoPedido(
        seller_id=p["seller_id"],
        ufs_origem=frozenset({p["uf_origem"]}),
        uf_destino=uf_destino,
        categorias=frozenset({p["categoria_canonica"]}),
    )
    contaminado = {**sinal, **pii, "payload": {**p, **pii}}
    ref = date.fromisoformat(sinal["data_referencia"])
    notas = notas_de_contexto([contaminado], rota, ref)
    assert len(notas) == 1
    assert NOTAS_VALIDAS.is_valid(notas)
    for nota in notas:
        assert set(nota) == {"tipo", "origem", "resumo"}
        assert nota["resumo"] == RESUMO_RISCO
    texto = json.dumps(notas, ensure_ascii=False)
    proibidos = [*pii.values(), p["seller_id"], p["id_formulario"], sinal["correlacao"]]
    assert not [v for v in proibidos if v and v in texto]
