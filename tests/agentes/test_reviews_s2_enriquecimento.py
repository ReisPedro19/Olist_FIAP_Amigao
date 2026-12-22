"""Reviews S2, enriquecimento: exemplos e propriedades do módulo (tarefa 15.2; Req 11.3, 11.4,
11.5, 11.7).

A suíte roda em Modo_Simulado: as visões são listas em memória, sem DuckDB, sem CSV, sem rede e sem
relógio (a Data_Referencia é argumento). Todo dado pessoal dos exemplos é fictício: CPFs com prefixo
000, e-mails em ``example.com`` e telefones 99999-xxxx.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from olist.agentes.reviews import s2_enriquecimento as s2
from olist.agentes.reviews.s2_enriquecimento import (
    CasoReview,
    ErroEnriquecimento,
    PedidoNaoEncontrado,
    enriquecer,
)
from olist.dados.repositorio import ErroAcessoVisao

RAIZ = Path(__file__).resolve().parents[2]
REF = date(2018, 8, 20)
PSEUDO = "cp1_" + "ab12cd34" * 4
OUTRO_PSEUDO = "cp1_" + "11223344" * 4
ORDER = "pedido_sintetico_0000000000000001"


def _esquema() -> Draft202012Validator:
    esquema = json.loads(
        (RAIZ / "contratos/subagentes/reviews_alertas_s2_mascarador_pii.json").read_text("utf-8")
    )
    comum = json.loads((RAIZ / "contratos/comum.json").read_text("utf-8"))
    registro = Registry().with_resource("../comum.json", Resource.from_contents(comum))
    return Draft202012Validator(esquema, registry=registro)


VALIDADOR = _esquema()


def _validar(saida: dict[str, Any]) -> None:
    erros = [e.message for e in VALIDADOR.iter_errors(saida)]
    assert not erros, erros


class FonteFalsa:
    """``FonteLeitura`` em memória: filtro por igualdade, só as visões do agente."""

    def __init__(self, visoes: Mapping[str, Sequence[Mapping[str, Any]]]) -> None:
        self.visoes = {k: [dict(r) for r in v] for k, v in visoes.items()}
        self.lidas: list[tuple[str, tuple[str, ...] | None]] = []

    def ler(
        self,
        visao: str,
        colunas: Sequence[str] | None = None,
        filtros: Mapping[str, object] | None = None,
    ) -> list[dict[str, Any]]:
        if visao not in self.visoes:
            raise ErroAcessoVisao(f"visão {visao!r} não pertence ao agente")
        self.lidas.append((visao, tuple(colunas) if colunas else None))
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


def _pedido(order_id: str, pseudo: str, compra: datetime) -> dict[str, Any]:
    return {
        "order_id": order_id,
        "cliente_pseudo": pseudo,
        "order_status": "shipped",
        "order_purchase_timestamp": compra,
        "order_delivered_customer_date": None,
        "order_estimated_delivery_date": compra + timedelta(days=10),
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
    pedidos: Sequence[dict[str, Any]] = (),
    avaliacoes: Sequence[dict[str, Any]] = (),
    itens: Sequence[dict[str, Any]] = (),
    politica: Sequence[dict[str, Any]] = (),
) -> FonteFalsa:
    atual = _pedido(ORDER, PSEUDO, datetime(2018, 8, 1, 10, 0))
    return FonteFalsa(
        {
            "v_reviews_pedido": [atual, *pedidos],
            "v_reviews_item": list(itens),
            "v_reviews_avaliacao": list(avaliacoes),
            "v_politica_contato": list(politica),
        }
    )


def _rodar(
    fonte: FonteFalsa,
    canais: CanaisFalsos | None = None,
    caso: CasoReview | None = None,
    **kw: Any,
) -> s2.ResultadoEnriquecimento:
    return enriquecer(
        caso or CasoReview(order_id=ORDER, mensagem="O pedido atrasou."),
        fonte,
        canais or CanaisFalsos(),
        data_referencia=kw.pop("data_referencia", REF),
        canal_padrao=kw.pop("canal_padrao", "marketplace"),
        **kw,
    )


# ------------------------------------------------------------------------------ contrato e PII


def test_saida_cumpre_o_contrato_do_s2() -> None:
    fonte = _fonte(
        itens=[
            {
                "order_id": ORDER,
                "order_item_id": 1,
                "seller_id": "s1",
                "uf_origem": "MG",
                "categoria_canonica": "beleza_saude",
            },
        ]
    )
    r = _rodar(fonte, CanaisFalsos({PSEUDO: "chat"}))
    saida = r.como_dict()
    _validar(saida)
    assert saida["cliente_pseudo"] == PSEUDO
    assert saida["pedido"]["categorias"] == ["beleza_saude"]
    assert saida["pedido"]["ufs_origem"] == ["MG"]
    assert saida["pedido"]["n_itens"] == 1


def test_campos_pii_do_pedido_saem_mascarados() -> None:
    pedido = _rodar(_fonte()).como_dict()["pedido"]
    for campo in ("customer_id", "customer_unique_id", "customer_zip_code_prefix", "customer_city"):
        assert pedido[campo] == "<mascarado>"


def test_texto_do_cliente_sai_mascarado() -> None:
    caso = CasoReview(
        order_id=ORDER,
        titulo="Falar com 000.000.000-00",
        mensagem="Meu e-mail é fulano@example.com e o fone (11) 99999-1234. Não chegou.",
    )
    texto = _rodar(_fonte(), caso=caso).texto
    assert "example.com" not in texto
    assert "000.000.000-00" not in texto
    assert "99999-1234" not in texto
    assert "<mascarado>" in texto
    assert "Não chegou" in texto


def test_texto_nulo_ou_vazio_sai_vazio() -> None:
    for caso in (
        CasoReview(order_id=ORDER),
        CasoReview(order_id=ORDER, titulo="", mensagem="  "),
    ):
        assert _rodar(_fonte(), caso=caso).texto == ""


def test_titulo_e_mensagem_sao_unidos_depois_de_mascarados() -> None:
    caso = CasoReview(order_id=ORDER, titulo="Atraso", mensagem="Ainda não chegou")
    assert _rodar(_fonte(), caso=caso).texto == "Atraso\nAinda não chegou"
    sem_titulo = CasoReview(order_id=ORDER, titulo=None, mensagem="Ainda não chegou")
    assert _rodar(_fonte(), caso=sem_titulo).texto == "Ainda não chegou"


def test_pii_incompleta_mascara_todo_o_texto_nao_vazio() -> None:
    registro = {
        "customer_id": "abc123",
        "customer_unique_id": None,
        "customer_zip_code_prefix": "01310",
    }
    caso = CasoReview(order_id=ORDER, titulo="", mensagem="Chegou quebrado")
    r = _rodar(_fonte(), caso=caso, registro_pii=registro)
    assert r.texto == "<mascarado>"
    assert r.cliente_pseudo == PSEUDO
    _validar(r.como_dict())


def test_pii_completa_mascara_valores_do_registro_no_texto() -> None:
    registro = {
        "customer_id": "c" * 32,
        "customer_unique_id": "u" * 32,
        "customer_zip_code_prefix": "01310",
        "customer_city": "Campinas",
    }
    caso = CasoReview(order_id=ORDER, mensagem="Moro em Campinas e nada chegou")
    texto = _rodar(_fonte(), caso=caso, registro_pii=registro).texto
    assert "Campinas" not in texto
    assert "nada chegou" in texto


def test_pseudonimo_invalido_na_visao_nao_vira_saida_em_registro_pii() -> None:
    fonte = _fonte()
    fonte.visoes["v_reviews_pedido"][0]["cliente_pseudo"] = "customer_unique_id_cru"
    registro = dict.fromkeys(
        ("customer_id", "customer_unique_id", "customer_zip_code_prefix", "customer_city"), "x1234"
    )
    with pytest.raises(ValueError) as e:
        _rodar(fonte, registro_pii=registro)
    assert "customer_unique_id_cru" not in str(e.value)


def test_texto_enorme_sai_inteiro_mascarado() -> None:
    caso = CasoReview(order_id=ORDER, mensagem="a " * 4000)
    assert _rodar(_fonte(), caso=caso).texto == "<mascarado>"


def test_so_visoes_do_reviews_e_so_colunas_de_texto_nunca_sao_lidas() -> None:
    fonte = _fonte(
        pedidos=[_pedido("o0", PSEUDO, datetime(2018, 7, 1))],
        avaliacoes=[_avaliacao("o0", 1, date(2018, 7, 10))],
    )
    _rodar(fonte)
    assert {v for v, _ in fonte.lidas} <= {
        "v_reviews_pedido",
        "v_reviews_item",
        "v_reviews_avaliacao",
        "v_politica_contato",
    }
    for visao, colunas in fonte.lidas:
        if visao == "v_reviews_avaliacao":
            assert colunas is not None
            assert not {"review_comment_title", "review_comment_message"} & set(colunas)


def test_pedido_desconhecido_levanta_sem_texto_do_cliente() -> None:
    caso = CasoReview(order_id="f" * 32, mensagem="Meu CPF 000.000.000-00")
    with pytest.raises(PedidoNaoEncontrado) as e:
        _rodar(_fonte(), caso=caso)
    assert "000.000.000-00" not in str(e.value)


def test_canal_padrao_invalido_e_recusado() -> None:
    with pytest.raises(ErroEnriquecimento):
        _rodar(_fonte(), canal_padrao="fax")


# ---------------------------------------------------------------------------------- canal (11.4)


def test_canal_vem_de_dados_sinteticos_e_e_marcado_como_tal() -> None:
    r = _rodar(_fonte(), CanaisFalsos({PSEUDO: "email"}))
    assert (r.canal_preferido, r.canal_origem) == ("email", "sintetico")


@pytest.mark.parametrize("canal", [None, "", "fax", "SMS"])
def test_sem_canal_valido_usa_o_padrao_da_configuracao(canal: str | None) -> None:
    r = _rodar(_fonte(), CanaisFalsos({PSEUDO: canal}), canal_padrao="chat")
    assert (r.canal_preferido, r.canal_origem) == ("chat", "padrao")
    _validar(r.como_dict())


def test_canal_de_outro_cliente_nao_vaza() -> None:
    r = _rodar(_fonte(), CanaisFalsos({OUTRO_PSEUDO: "email"}))
    assert r.canal_preferido == "marketplace"


# ------------------------------------------------------------------------------ histórico (11.3)


def test_sem_historico_os_agregados_sao_zero() -> None:
    h = _rodar(_fonte()).historico
    assert (h.n_pedidos, h.n_reclamacoes) == (0, 0)


def test_historico_conta_pedidos_anteriores_e_reclamacoes_sem_lista_nominal() -> None:
    fonte = _fonte(
        pedidos=[
            _pedido("o1", PSEUDO, datetime(2018, 5, 1)),
            _pedido("o2", PSEUDO, datetime(2018, 6, 1)),
            _pedido("o3", PSEUDO, datetime(2018, 7, 1)),
            _pedido("o4", OUTRO_PSEUDO, datetime(2018, 7, 2)),  # outro cliente
            _pedido("o5", PSEUDO, datetime(2018, 8, 10)),  # posterior ao pedido do caso
        ],
        avaliacoes=[
            _avaliacao("o1", 1, date(2018, 5, 20)),
            _avaliacao("o2", 5, date(2018, 6, 20)),
            _avaliacao("o3", 2, date(2018, 7, 20)),
            _avaliacao("o4", 1, date(2018, 7, 20)),
            _avaliacao("o5", 1, date(2018, 8, 15)),
        ],
    )
    r = _rodar(fonte)
    assert (r.historico.n_pedidos, r.historico.n_reclamacoes) == (3, 2)
    saida = r.como_dict()
    _validar(saida)
    assert set(saida["historico"]) == {"n_pedidos", "n_reclamacoes"}
    assert "o1" not in json.dumps(saida)


def test_avaliacao_criada_depois_da_data_referencia_nao_conta() -> None:
    fonte = _fonte(
        pedidos=[_pedido("o1", PSEUDO, datetime(2018, 5, 1))],
        avaliacoes=[_avaliacao("o1", 1, REF + timedelta(days=1))],
    )
    assert _rodar(fonte).historico == s2.Historico(1, 0)


def test_pedido_comprado_depois_da_data_referencia_nao_entra() -> None:
    fonte = _fonte(pedidos=[_pedido("o1", PSEUDO, datetime(2018, 5, 1))])
    assert _rodar(fonte, data_referencia=date(2018, 4, 30)).historico.n_pedidos == 0


def test_pedido_com_duas_avaliacoes_ruins_conta_uma_reclamacao() -> None:
    a1, a2 = _avaliacao("o1", 1, date(2018, 5, 2)), _avaliacao("o1", 2, date(2018, 5, 3))
    a2["review_id"] = "outra"
    fonte = _fonte(pedidos=[_pedido("o1", PSEUDO, datetime(2018, 5, 1))], avaliacoes=[a1, a2])
    assert _rodar(fonte).historico.n_reclamacoes == 1


# ------------------------------------------------------------------------ reclamação (11.5)


def test_reclamacao_em_aberto_marca_tem_reclamacao_anterior() -> None:
    linha = {
        "cliente_pseudo": PSEUDO,
        "opt_in": True,
        "opt_in_validade": None,
        "opt_out": False,
        "reclamacao_em_aberto": True,
    }
    assert _rodar(_fonte(politica=[linha])).tem_reclamacao_anterior is True


def test_sem_reclamacao_em_aberto_ou_sem_linha_e_falso() -> None:
    linha = {"cliente_pseudo": PSEUDO, "reclamacao_em_aberto": False}
    assert _rodar(_fonte(politica=[linha])).tem_reclamacao_anterior is False
    assert _rodar(_fonte()).tem_reclamacao_anterior is False


def test_reclamacao_de_outro_cliente_nao_conta() -> None:
    linha = {"cliente_pseudo": OUTRO_PSEUDO, "reclamacao_em_aberto": True}
    assert _rodar(_fonte(politica=[linha])).tem_reclamacao_anterior is False


def test_determinismo_mesma_entrada_mesma_saida() -> None:
    fonte = _fonte(pedidos=[_pedido("o1", PSEUDO, datetime(2018, 5, 1))])
    a = _rodar(fonte, CanaisFalsos({PSEUDO: "chat"})).como_dict()
    b = _rodar(fonte, CanaisFalsos({PSEUDO: "chat"})).como_dict()
    assert a == b


# ---------------------------------------------------------------------------------- propriedades

_LOCAL = st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=3, max_size=10)
_PII_TEXTO = st.one_of(
    _LOCAL.map(lambda s: f"{s}@example.com"),
    st.integers(0, 9999).map(lambda n: f"(11) 99999-{n:04d}"),
    st.integers(0, 99).map(lambda n: f"000.000.0{n:02d}-00"),
)
_CONTEXTO = st.sampled_from(
    ["O pedido não chegou", "Produto quebrado", "Ninguém responde", "Chegou atrasado"]
)


@settings(max_examples=100, deadline=None)
@given(
    pii=_PII_TEXTO,
    antes=_CONTEXTO,
    depois=_CONTEXTO,
    no_titulo=st.booleans(),
    com_registro=st.booleans(),
)
def test_propriedade_pii_no_texto_nunca_chega_ao_contexto(
    pii: str, antes: str, depois: str, no_titulo: bool, com_registro: bool
) -> None:
    """Feature: olist-ai-agents-marketplace, Property 2: Nenhuma PII chega ao Gateway_LLM
    (contexto do S2: e-mail, telefone e CPF do texto livre saem mascarados)."""
    texto = f"{antes}. Contato: {pii}. {depois}"
    caso = (
        CasoReview(order_id=ORDER, titulo=texto, mensagem=None)
        if no_titulo
        else CasoReview(order_id=ORDER, titulo=None, mensagem=texto)
    )
    registro = (
        {
            "customer_id": "c" * 32,
            "customer_unique_id": "u" * 32,
            "customer_zip_code_prefix": "01310",
            "customer_city": "Campinas",
        }
        if com_registro
        else None
    )
    saida = _rodar(_fonte(), caso=caso, registro_pii=registro).como_dict()
    _validar(saida)
    assert pii not in saida["texto"]
    assert "<mascarado>" in saida["texto"]


@settings(max_examples=100, deadline=None)
@given(
    titulo=st.one_of(st.none(), st.sampled_from(["", " ", "\n\t "])),
    mensagem=st.one_of(st.none(), st.sampled_from(["", " ", "\n\t "])),
)
def test_propriedade_texto_vazio_permanece_vazio(titulo: str | None, mensagem: str | None) -> None:
    """Feature: olist-ai-agents-marketplace, Property 4: Texto vazio permanece vazio
    (contexto do S2, com e sem registro de PII)."""
    caso = CasoReview(order_id=ORDER, titulo=titulo, mensagem=mensagem)
    assert _rodar(_fonte(), caso=caso).texto == ""


@settings(max_examples=100, deadline=None)
@given(
    compras=st.lists(
        st.tuples(
            st.integers(-60, 60),  # dias em relação à compra do caso
            st.booleans(),  # do mesmo cliente
            st.one_of(st.none(), st.integers(1, 5)),  # nota
            st.integers(-5, 40),  # dias da avaliação em relação à compra
        ),
        max_size=8,
    ),
    dias_ref=st.integers(-30, 60),
)
def test_propriedade_historico_agregado_bate_com_o_modelo(
    compras: list[tuple[int, bool, int | None, int]], dias_ref: int
) -> None:
    """Propriedade do módulo (Req 11.3, 11.7, sem número na spec): n_pedidos e n_reclamacoes
    batem com um modelo independente, e sem pedido anterior valem zero."""
    base = datetime(2018, 8, 1, 10, 0)
    ref = (base + timedelta(days=dias_ref)).date()
    pedidos, avaliacoes = [], []
    esperado_pedidos = esperado_reclamacoes = 0
    for i, (delta, meu, nota, dias_aval) in enumerate(compras):
        compra = base + timedelta(days=delta)
        pedidos.append(_pedido(f"p{i}", PSEUDO if meu else OUTRO_PSEUDO, compra))
        criada = compra.date() + timedelta(days=dias_aval)
        if nota is not None:
            avaliacoes.append(_avaliacao(f"p{i}", nota, criada))
        if meu and compra < base and compra.date() <= ref:
            esperado_pedidos += 1
            if nota is not None and nota <= 2 and criada <= ref:
                esperado_reclamacoes += 1
    r = _rodar(_fonte(pedidos, avaliacoes), data_referencia=ref)
    assert (r.historico.n_pedidos, r.historico.n_reclamacoes) == (
        esperado_pedidos,
        esperado_reclamacoes,
    )
    assert r.historico.n_reclamacoes <= r.historico.n_pedidos
    _validar(r.como_dict())


@settings(max_examples=100, deadline=None)
@given(
    canal=st.one_of(st.none(), st.text(max_size=12), st.sampled_from(list(s2.CANAIS_CLIENTE))),
    padrao=st.sampled_from(list(s2.CANAIS_CLIENTE)),
)
def test_propriedade_canal_sempre_valido_e_marcado(canal: str | None, padrao: str) -> None:
    """Propriedade do módulo (Req 11.4): o canal é sempre um de CANAIS_CLIENTE, e a origem diz
    se veio dos Dados_Sinteticos ou do padrão da configuração."""
    r = _rodar(_fonte(), CanaisFalsos({PSEUDO: canal}), canal_padrao=padrao)
    assert r.canal_preferido in s2.CANAIS_CLIENTE
    if canal in s2.CANAIS_CLIENTE:
        assert (r.canal_preferido, r.canal_origem) == (canal, "sintetico")
    else:
        assert (r.canal_preferido, r.canal_origem) == (padrao, "padrao")
    _validar(r.como_dict())
