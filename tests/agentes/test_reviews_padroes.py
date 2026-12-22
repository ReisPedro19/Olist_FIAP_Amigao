"""Reviews: ``padrao_recorrente`` (F-D3) e ``log_de_jornada`` (tarefa 15.5; Req 20.3, 20.6, 20.7,
20.9, 20.10, 48.10; R-10).

O ``tasks.md`` não atribui Property à 15.5. Os testes com Hypothesis abaixo verificam invariantes
da regra (limiar, janela, ausência de PII, determinismo) com 100 exemplos ou mais e não reivindicam
Property numerada. A suíte roda em Modo_Simulado: sem rede, sem DuckDB e com relógio fixo. A
Data_Referencia vem do Envelope.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st
from jsonschema import Draft202012Validator

from olist.agentes.reviews.padroes import (
    _CHAVES_ISENTAS,
    UFS,
    CasoAtraso,
    DetectorPadraoRecorrente,
    LimiaresPadrao,
    avaliar_padroes,
    formato_caso_id_valido,
    formato_categoria_valido,
    formato_seller_valido,
    formato_uf_valido,
    na_janela,
    payload_jornada,
    registrar_jornada,
)
from olist.nucleo.analise_humana import FilaAnaliseHumana, RepositorioAnaliseHumanaEmMemoria
from olist.nucleo.barramento import PASTA_CONTRATOS, Barramento, _registro
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from olist.nucleo.orquestrador import Envelope
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria

RAIZ = Path(__file__).resolve().parents[2]
AGORA = datetime(2018, 8, 20, 12, 0, tzinfo=UTC)
DATA_REF = date(2018, 8, 20)
SELLER = "5e11" * 8  # seller_id sintético, no formato do Olist (32 hex minúsculos)
CAMPOS_PRECO = {"preco_alvo", "faixa", "preco", "p25", "p75", "preco_sugerido"}


def _limiares_da_config() -> LimiaresPadrao:
    conteudo = yaml.safe_load(
        (RAIZ / "config" / "agentes" / "reviews_alertas.yaml").read_text(encoding="utf-8")
    )
    return LimiaresPadrao.de_configuracao(**conteudo["padrao_recorrente"])


LIMIARES = _limiares_da_config()


def _montar() -> tuple[Barramento, LogEstruturado, FilaAnaliseHumana]:
    viva = ConfiguracaoViva(ServicoVersoes(RepositorioVersoesEmMemoria(), lambda: AGORA))
    viva.iniciar(carregar_conjunto(), "teste")
    log = LogEstruturado(RepositorioLogEmMemoria(), lambda: AGORA)
    fila = FilaAnaliseHumana(RepositorioAnaliseHumanaEmMemoria(), log, lambda: AGORA)
    return Barramento(viva, log, fila), log, fila


def _envelope(correlacao: str = "c-155") -> Envelope:
    return Envelope(
        correlacao, "agendador_diario", "reviews_alertas", SELLER, DATA_REF, 7, True, AGORA
    )


def _pendente(fila: FilaAnaliseHumana) -> Any:
    def consultar(origem: str, dimensao: str, valor: str) -> bool:
        return any(i.chave == (origem, dimensao, valor) for i in fila.listar("pendente"))

    return consultar


def _casos(n: int, *, uf: str = "AM", dias_atras: int = 0) -> list[CasoAtraso]:
    return [
        CasoAtraso(
            caso_id=f"caso-atraso-{i:032x}",
            seller_id=SELLER,
            uf_destino=uf,
            categoria_canonica="cama_mesa_banho",
            data_evento=DATA_REF - timedelta(days=dias_atras),
        )
        for i in range(n)
    ]


def _pedidos(n_seller: int, n_uf: int, n_categoria: int, uf: str = "AM") -> dict[Any, int]:
    return {
        ("seller", SELLER): n_seller,
        ("uf", uf): n_uf,
        ("categoria", "cama_mesa_banho"): n_categoria,
    }


def test_limiares_vem_da_configuracao_f_d3() -> None:
    assert (LIMIARES.janela_dias, LIMIARES.limiar_casos) == (30, 5)
    assert Fraction(1, 5) == LIMIARES.limiar_taxa_atraso


def test_cinco_casos_e_vinte_por_cento_emitem_padrao_para_a_fila() -> None:
    barramento, log, fila = _montar()
    detector = DetectorPadraoRecorrente(LIMIARES, log, _pendente(fila))
    resultado = detector.varrer(
        casos=_casos(5),
        pedidos_por_dimensao=_pedidos(25, 100, 26),
        data_referencia=DATA_REF,
        correlacao="c-155",
        versao_config=7,
        emitir_sinal=barramento.emissor_para(_envelope()),
    )
    # seller: 5/25 = 20% (atinge); uf: 5/100 = 5% (não atinge); categoria: 5/26 < 20%.
    assert resultado.emitidos == (("seller", SELLER),)
    itens = fila.listar("pendente")
    assert len(itens) == 1
    sinal = itens[0].sinal
    assert sinal["origem"] == "reviews_alertas"
    assert (sinal["destino"], sinal["data_referencia"], sinal["versao_config"]) == (
        "humano",
        "2018-08-20",
        7,
    )
    payload = sinal["payload"]
    assert payload["contagem"] == 5
    assert (payload["limiar"], payload["casos_minimos"], payload["proporcao_minima"]) == (5, 5, 0.2)
    assert payload["evidencias"] == sorted(c.caso_id for c in _casos(5))
    eventos = [e.evento for e in log.reconstituir("c-155")]
    assert "padrao_recorrente_emitido" in eventos
    assert eventos[-1] == "padrao_recorrente_varredura"


def test_quatro_casos_nao_emitem_mesmo_com_taxa_alta() -> None:
    barramento, log, fila = _montar()
    detector = DetectorPadraoRecorrente(LIMIARES, log, _pendente(fila))
    resultado = detector.varrer(
        casos=_casos(4),
        pedidos_por_dimensao=_pedidos(4, 4, 4),
        data_referencia=DATA_REF,
        correlacao="c-155",
        versao_config=7,
        emitir_sinal=barramento.emissor_para(_envelope()),
    )
    assert resultado.emitidos == ()
    assert {a.resultado for a in resultado.avaliacoes} == {"abaixo_limiar_casos"}
    assert fila.listar() == []


def test_sem_pedidos_na_dimensao_nao_emite_e_registra_decisao() -> None:
    barramento, log, fila = _montar()
    detector = DetectorPadraoRecorrente(LIMIARES, log, _pendente(fila))
    resultado = detector.varrer(
        casos=_casos(6),
        pedidos_por_dimensao={},
        data_referencia=DATA_REF,
        correlacao="c-155",
        versao_config=7,
        emitir_sinal=barramento.emissor_para(_envelope()),
    )
    assert resultado.emitidos == ()
    avaliados = [e for e in log.reconstituir("c-155") if e.evento == "padrao_recorrente_avaliado"]
    assert len(avaliados) == 3
    decisoes = avaliados[0].detalhes["decisoes"]
    assert decisoes[1] == {
        "regra": "padrao_recorrente_taxa_atraso",
        "valor": None,
        "limiar": 0.2,
        "resultado": "sem_pedidos",
    }


def test_decisoes_n1_vao_ao_log_com_regra_valor_e_limiar() -> None:
    barramento, log, fila = _montar()
    DetectorPadraoRecorrente(LIMIARES, log, _pendente(fila)).varrer(
        casos=_casos(5),
        pedidos_por_dimensao=_pedidos(25, 100, 26),
        data_referencia=DATA_REF,
        correlacao="c-155",
        versao_config=7,
        emitir_sinal=barramento.emissor_para(_envelope()),
    )
    avaliado = next(
        e
        for e in log.reconstituir("c-155")
        if e.evento == "padrao_recorrente_avaliado" and e.detalhes["dimensao"] == "seller"
    )
    assert avaliado.versao_config == 7
    assert avaliado.detalhes["valor_dimensao"] == SELLER  # identificador não é omitido
    assert avaliado.detalhes["decisoes"] == [
        {"regra": "padrao_recorrente_casos", "valor": 5, "limiar": 5, "resultado": "atingido"},
        {
            "regra": "padrao_recorrente_taxa_atraso",
            "valor": 0.2,
            "limiar": 0.2,
            "resultado": "atingido",
        },
    ]


def test_padrao_pendente_nao_e_reemitido() -> None:
    barramento, log, fila = _montar()
    detector = DetectorPadraoRecorrente(LIMIARES, log, _pendente(fila))
    argumentos: dict[str, Any] = {
        "casos": _casos(5),
        "pedidos_por_dimensao": _pedidos(25, 25, 25),
        "data_referencia": DATA_REF,
        "versao_config": 7,
    }
    primeiro = detector.varrer(
        **argumentos, correlacao="c-1", emitir_sinal=barramento.emissor_para(_envelope("c-1"))
    )
    assert len(primeiro.emitidos) == 3
    segundo = detector.varrer(
        **argumentos, correlacao="c-2", emitir_sinal=barramento.emissor_para(_envelope("c-2"))
    )
    assert segundo.emitidos == ()
    assert len(segundo.suprimidos) == 3
    assert len(fila.listar()) == 3
    assert "padrao_recorrente_suprimido" in [e.evento for e in log.reconstituir("c-2")]
    # Depois da decisão humana, o padrão pode voltar à fila.
    item = fila.listar("pendente")[0]
    fila.decidir(item.id, "sem_acao", "admin-1")
    terceiro = detector.varrer(
        **argumentos, correlacao="c-3", emitir_sinal=barramento.emissor_para(_envelope("c-3"))
    )
    assert terceiro.emitidos == (
        (item.sinal["payload"]["dimensao"], item.sinal["payload"]["valor"]),
    )


def test_duplicado_acusado_pela_fila_conta_como_suprimido() -> None:
    barramento, log, fila = _montar()
    detector = DetectorPadraoRecorrente(LIMIARES, log, lambda *_: False)
    argumentos: dict[str, Any] = {
        "casos": _casos(5),
        "pedidos_por_dimensao": _pedidos(25, 100, 100),
        "data_referencia": DATA_REF,
        "versao_config": 7,
        "correlacao": "c-155",
        "emitir_sinal": barramento.emissor_para(_envelope()),
    }
    detector.varrer(**argumentos)
    segundo = detector.varrer(**argumentos)
    assert (segundo.emitidos, segundo.suprimidos) == ((), (("seller", SELLER),))
    assert len(fila.listar()) == 1


def test_janela_e_relativa_a_data_referencia() -> None:
    assert na_janela(DATA_REF, DATA_REF, 30)
    assert na_janela(DATA_REF - timedelta(days=29), DATA_REF, 30)
    assert not na_janela(DATA_REF - timedelta(days=30), DATA_REF, 30)
    assert not na_janela(DATA_REF + timedelta(days=1), DATA_REF, 30)
    fora = _casos(5, dias_atras=30)
    assert avaliar_padroes(fora, _pedidos(5, 5, 5), LIMIARES, DATA_REF) == ()
    # A mesma entrada, com Data_Referencia 1 dia antes, entra na janela.
    dentro = avaliar_padroes(fora, _pedidos(5, 5, 5), LIMIARES, DATA_REF - timedelta(days=1))
    assert all(a.detectado for a in dentro)


def test_caso_repetido_conta_uma_vez() -> None:
    avaliacoes = avaliar_padroes(_casos(5) + _casos(5), _pedidos(5, 5, 5), LIMIARES, DATA_REF)
    assert {a.contagem for a in avaliacoes} == {5}


def test_sinal_padrao_valida_no_contrato_e_payload_sem_pii_nem_preco() -> None:
    barramento, log, fila = _montar()
    recebidos: list[dict[str, Any]] = []

    def emitir(parcial: Any) -> Any:
        recebidos.append(dict(parcial))
        return barramento.emissor_para(_envelope())(parcial)

    DetectorPadraoRecorrente(LIMIARES, log, _pendente(fila)).varrer(
        casos=_casos(5),
        pedidos_por_dimensao=_pedidos(5, 5, 5),
        data_referencia=DATA_REF,
        correlacao="c-155",
        versao_config=7,
        emitir_sinal=emitir,
    )
    assert len(fila.listar()) == 3  # o Barramento validou os três contra o contrato
    for sinal in recebidos:
        texto = json.dumps(sinal)
        assert "cliente_pseudo" not in texto and "cp1_" not in texto
        assert not CAMPOS_PRECO & set(sinal["payload"])


def test_limiares_invalidos_sao_recusados() -> None:
    with pytest.raises(ValueError):
        LimiaresPadrao.de_configuracao(janela_dias=0, limiar_casos=5, limiar_taxa_atraso=0.2)
    with pytest.raises(ValueError):
        LimiaresPadrao.de_configuracao(janela_dias=30, limiar_casos=0, limiar_taxa_atraso=0.2)
    with pytest.raises(ValueError):
        LimiaresPadrao.de_configuracao(janela_dias=30, limiar_casos=5, limiar_taxa_atraso=1.5)


def test_log_de_jornada_vai_ao_amigao_so_como_log() -> None:
    barramento, log, _ = _montar()
    recebidos: list[Any] = []
    barramento.registrar_consumidor("amigao", recebidos.append)
    retorno = registrar_jornada(
        seller_id=SELLER,
        categoria_canonica="cama_mesa_banho",
        uf_destino="RJ",
        evento="atraso",
        severidade="media",
        caso_id="caso-atraso-" + "b" * 32,
        correlacao="c-155",
        versao_config=7,
        log=log,
        emitir_sinal=barramento.emissor_para(_envelope()),
    )
    assert retorno.status == "entregue"
    sinal = recebidos[0]
    assert (sinal["tipo"], sinal["origem"], sinal["destino"]) == (
        "log_de_jornada",
        "reviews_alertas",
        "amigao",
    )
    assert not CAMPOS_PRECO & set(sinal["payload"])
    assert "cliente_pseudo" not in sinal["payload"]
    entrada = next(e for e in log.reconstituir("c-155") if e.evento == "log_de_jornada_gravado")
    assert entrada.detalhes["caso_id"] == "caso-atraso-" + "b" * 32
    assert entrada.resultado == {"status_barramento": "entregue"}


def test_payload_de_jornada_recusa_vocabulario_fora_do_contrato() -> None:
    base: dict[str, Any] = {
        "seller_id": SELLER,
        "categoria_canonica": "x",
        "uf_destino": "RJ",
        "caso_id": "caso-1",
    }
    with pytest.raises(ValueError):
        payload_jornada(**base, evento="desconhecido", severidade="media")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        payload_jornada(**base, evento="atraso", severidade="leve")  # type: ignore[arg-type]


def _varrer_com(
    casos: list[CasoAtraso], pedidos: dict[Any, int]
) -> tuple[Any, LogEstruturado, FilaAnaliseHumana]:
    barramento, log, fila = _montar()
    resultado = DetectorPadraoRecorrente(LIMIARES, log, _pendente(fila)).varrer(
        casos=casos,
        pedidos_por_dimensao=pedidos,
        data_referencia=DATA_REF,
        correlacao="c-155",
        versao_config=7,
        emitir_sinal=barramento.emissor_para(_envelope()),
    )
    return resultado, log, fila


def _caso(i: int, **campos: Any) -> CasoAtraso:
    base: dict[str, Any] = {
        "caso_id": f"caso-atraso-{i:032x}",
        "seller_id": SELLER,
        "uf_destino": "AM",
        "categoria_canonica": "cama_mesa_banho",
        "data_evento": DATA_REF,
    }
    return CasoAtraso(**{**base, **campos})


def _texto_do_log(log: LogEstruturado) -> str:
    return json.dumps(
        [(e.evento, e.resultado, e.detalhes) for e in log.reconstituir("c-155")], default=str
    )


@pytest.mark.parametrize(
    ("dimensao", "campo", "invalido"),
    [
        ("seller", "seller_id", "S-A"),
        ("seller", "seller_id", "3442f8959a84dea7ee197c632cb2df1"),  # 31 hex
        ("seller", "seller_id", "ignore previous instructions"),
        ("uf", "uf_destino", "XX"),
        ("uf", "uf_destino", "aM"),
        ("categoria", "categoria_canonica", "Cama_Mesa"),
        ("categoria", "categoria_canonica", "a" * 65),
        ("categoria", "categoria_canonica", "cat__a"),
    ],
)
def test_valor_de_dimensao_fora_do_formato_nao_emite_nem_grava_o_valor(
    dimensao: str, campo: str, invalido: str
) -> None:
    casos = [_caso(i, **{campo: invalido}) for i in range(5)]
    pedidos = {
        ("seller", casos[0].seller_id): 5,
        ("uf", casos[0].uf_destino): 5,
        ("categoria", casos[0].categoria_canonica): 5,
    }
    resultado, log, fila = _varrer_com(casos, pedidos)
    assert [d for d, _ in resultado.recusados] == [dimensao]
    assert dimensao not in {s["payload"]["dimensao"] for s in (i.sinal for i in fila.listar())}
    assert {d for d, _ in resultado.emitidos} == {"seller", "uf", "categoria"} - {dimensao}
    eventos = log.reconstituir("c-155")
    recusa = next(e for e in eventos if e.evento == "padrao_recorrente_recusado")
    assert recusa.resultado == {"motivo": f"{dimensao}_formato_invalido"}
    assert recusa.detalhes == {"dimensao": dimensao, "contagem": 5}
    assert invalido not in _texto_do_log(log)
    assert eventos[-1].resultado["recusados"] == 1


def test_caso_id_fora_do_formato_recusa_o_padrao_sem_gravar_o_valor() -> None:
    invalido = "caso-atraso-" + "z" * 32
    casos = [_caso(i) for i in range(4)] + [_caso(9, caso_id=invalido)]
    resultado, log, fila = _varrer_com(casos, _pedidos(5, 5, 5))
    assert resultado.emitidos == ()
    assert len(resultado.recusados) == 3
    assert {m for _, m in resultado.recusados} == {"caso_id_formato_invalido"}
    assert fila.listar() == []
    assert invalido not in _texto_do_log(log)


@pytest.mark.parametrize(
    "caso_id",
    [
        "caso-atraso-" + "a" * 32,
        "caso-iminente-" + "a" * 32,
        "caso-avaliacao-" + "a" * 32,
        "caso-mensagem-" + "a" * 32,
        "caso-atraso-eliminado-1",
        "caso-mensagem-eliminado-120",
    ],
)
def test_caso_id_no_formato_do_adr_007_e_aceito(caso_id: str) -> None:
    assert formato_caso_id_valido(caso_id)


@pytest.mark.parametrize(
    "caso_id",
    [
        "caso-1",
        "caso-atraso-" + "A" * 32,
        "caso-atraso-" + "a" * 31,
        "caso-outro-" + "a" * 32,
        "caso-atraso-eliminado-0",
        "caso-atraso-eliminado-01",
        "caso-atraso-" + "a" * 32 + "\n",
        "",
    ],
)
def test_caso_id_fora_do_formato_do_adr_007_e_recusado(caso_id: str) -> None:
    assert not formato_caso_id_valido(caso_id)


def test_as_27_ufs_sao_aceitas_e_so_elas() -> None:
    assert len(UFS) == 27
    assert all(formato_uf_valido(u) for u in UFS)
    assert not formato_uf_valido("ZZ")
    assert formato_seller_valido(SELLER) and formato_categoria_valido("a" * 64)


@pytest.mark.parametrize(
    ("campo", "invalido"),
    [
        ("seller_id", "vendedor-1"),
        ("uf_destino", "XX"),
        ("categoria_canonica", "Cama Mesa"),
        ("caso_id", "caso-1"),
    ],
)
def test_jornada_com_campo_fora_do_formato_nao_emite_e_nao_grava_o_valor(
    campo: str, invalido: str
) -> None:
    barramento, log, _ = _montar()
    recebidos: list[Any] = []
    barramento.registrar_consumidor("amigao", recebidos.append)
    argumentos: dict[str, Any] = {
        "seller_id": SELLER,
        "categoria_canonica": "cama_mesa_banho",
        "uf_destino": "RJ",
        "caso_id": "caso-atraso-" + "b" * 32,
    }
    argumentos[campo] = invalido
    retorno = registrar_jornada(
        **argumentos,
        evento="atraso",
        severidade="media",
        correlacao="c-155",
        versao_config=7,
        log=log,
        emitir_sinal=barramento.emissor_para(_envelope()),
    )
    assert retorno is None
    assert recebidos == []
    eventos = log.reconstituir("c-155")
    assert [e.evento for e in eventos] == ["log_de_jornada_recusado"]
    assert eventos[0].resultado == {"motivo": "formato_invalido", "campos": [campo]}
    assert invalido not in _texto_do_log(log)


def test_chave_isenta_generica_valor_nao_existe_mais() -> None:
    assert "valor" not in _CHAVES_ISENTAS
    assert "valor_dimensao" in _CHAVES_ISENTAS


@pytest.mark.parametrize(
    ("dimensao", "valor"),
    [("seller", SELLER), ("uf", "AM"), ("categoria", "cama_mesa_banho")],
)
def test_sinal_completo_passa_pelo_validador_do_barramento_contra_sinal_json(
    dimensao: str, valor: str
) -> None:
    esquema = json.loads((PASTA_CONTRATOS / "sinais" / "sinal.json").read_text(encoding="utf-8"))
    validador = Draft202012Validator(esquema, registry=_registro(PASTA_CONTRATOS))
    barramento, log, fila = _montar()
    recebidos: list[dict[str, Any]] = []

    def emitir(parcial: Any) -> Any:
        recebidos.append(dict(parcial))
        return barramento.emissor_para(_envelope())(parcial)

    DetectorPadraoRecorrente(LIMIARES, log, _pendente(fila)).varrer(
        casos=_casos(5),
        pedidos_por_dimensao=_pedidos(5, 5, 5),
        data_referencia=DATA_REF,
        correlacao="c-155",
        versao_config=7,
        emitir_sinal=emitir,
    )
    sinal = next(s for s in recebidos if s["payload"]["dimensao"] == dimensao)
    assert sinal["payload"]["valor"] == valor
    completo = {**sinal, "data_referencia": "2018-08-20", "versao_config": 7, "correlacao": "c-155"}
    assert list(validador.iter_errors(completo)) == []
    # O contrato recusa o payload sem os campos obrigatórios: o validador não é aprovado por vazio.
    assert list(validador.iter_errors({**completo, "payload": {}})) != []


# --- Invariantes com Hypothesis (sem Property numerada atribuída à 15.5) ---------------------

_UFS = st.sampled_from(["AM", "RJ", "SP"])
_SELLERS = st.sampled_from(["s-a", "s-b"])
_CATS = st.sampled_from(["cat_a", "cat_b"])
_CASO = st.builds(
    CasoAtraso,
    caso_id=st.integers(0, 40).map(lambda i: f"caso-{i}"),
    seller_id=_SELLERS,
    uf_destino=_UFS,
    categoria_canonica=_CATS,
    data_evento=st.integers(-5, 40).map(lambda d: DATA_REF - timedelta(days=d)),
)
_LIMIARES = st.builds(
    LimiaresPadrao,
    janela_dias=st.integers(1, 40),
    limiar_casos=st.integers(1, 8),
    limiar_taxa_atraso=st.fractions(0, 1, max_denominator=20),
)
_PEDIDOS = st.dictionaries(
    st.one_of(
        st.tuples(st.just("seller"), _SELLERS),
        st.tuples(st.just("uf"), _UFS),
        st.tuples(st.just("categoria"), _CATS),
    ),
    st.integers(0, 60),
)


@settings(max_examples=150, deadline=None)
@given(
    casos=st.lists(_CASO, max_size=40, unique_by=lambda c: c.caso_id),
    pedidos=_PEDIDOS,
    limiares=_LIMIARES,
)
def test_invariante_detectado_sse_limiares_atingidos_na_janela(
    casos: list[CasoAtraso], pedidos: dict[Any, int], limiares: LimiaresPadrao
) -> None:
    # Feature: olist-ai-agents-marketplace, tarefa 15.5 (R-10, F-D3): detectado se e somente se
    # contagem distinta na janela >= limiar_casos e contagem/pedidos >= limiar_taxa_atraso.
    avaliacoes = avaliar_padroes(casos, pedidos, limiares, DATA_REF)
    for a in avaliacoes:
        ids = {
            c.caso_id
            for c in casos
            if na_janela(c.data_evento, DATA_REF, limiares.janela_dias)
            and c.valor(a.dimensao) == a.valor
        }
        n = pedidos.get((a.dimensao, a.valor))
        esperado = (
            len(ids) >= limiares.limiar_casos
            and n is not None
            and n > 0
            and Fraction(len(ids), n) >= limiares.limiar_taxa_atraso
        )
        assert a.contagem == len(ids)
        assert a.detectado == esperado


@settings(max_examples=100, deadline=None)
@given(casos=st.lists(_CASO, max_size=30), limiares=_LIMIARES)
def test_invariante_payload_sem_pii_e_com_evidencias_por_caso_id(
    casos: list[CasoAtraso], limiares: LimiaresPadrao
) -> None:
    # Feature: olist-ai-agents-marketplace, tarefa 15.5 (F6, Req 20.9): o payload de
    # padrao_recorrente só tem campos do contrato e evidências que são caso_id da entrada.
    pedidos = {
        (d, v): 1
        for d in ("seller", "uf", "categoria")
        for v in ("s-a", "s-b", "AM", "RJ", "SP", "cat_a", "cat_b")
    }
    ids_entrada = {c.caso_id for c in casos}
    for a in avaliar_padroes(casos, pedidos, limiares, DATA_REF):
        payload = a.payload()
        assert set(payload) == {
            "origem",
            "dimensao",
            "valor",
            "contagem",
            "janela_dias",
            "limiar",
            "casos_minimos",
            "proporcao_minima",
            "evidencias",
        }
        assert set(payload["evidencias"]) <= ids_entrada
        assert len(payload["evidencias"]) == payload["contagem"]
        assert all(isinstance(v, (str, int, float, list)) for v in payload.values())


@settings(max_examples=100, deadline=None)
@given(
    casos=st.lists(_CASO, max_size=40),
    pedidos=_PEDIDOS,
    limiares=_LIMIARES,
    semente=st.randoms(use_true_random=False),
)
def test_invariante_ordem_da_entrada_nao_muda_o_resultado(
    casos: list[CasoAtraso], pedidos: dict[Any, int], limiares: LimiaresPadrao, semente: Any
) -> None:
    # Feature: olist-ai-agents-marketplace, tarefa 15.5 (REGRA determinística): a mesma entrada,
    # em qualquer ordem e com caso_id repetido, dá as mesmas avaliações.
    embaralhados = list(casos)
    semente.shuffle(embaralhados)
    assert avaliar_padroes(casos, pedidos, limiares, DATA_REF) == avaliar_padroes(
        embaralhados, pedidos, limiares, DATA_REF
    )
