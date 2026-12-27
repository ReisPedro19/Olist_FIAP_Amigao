"""Exemplos da Reativação de ponta a ponta, sobre SQL real (tarefa 20.6; Req 18.1, 18.9, 18.14,
19.4, 19.10, 19.11, 19.13, 19.14, 19.15, 22.6).

Os testes de cada etapa já têm exemplos de borda (``tests/agentes/test_reativacao_s*.py``, sobre
CSVs mínimos ou regras puras) e a API tem exemplos sobre uma fonte falsa
(``tests/api/test_reativacao.py``). Aqui os exemplos da Matriz de rastreabilidade rodam pela
montagem real: Carga_CSV de uma fixture pequena, Dados_Sinteticos de ``config/sinteticos.yaml``,
consultas ``reativacao_*`` registradas, Estado DuckDB, Grupo_Controle com o sal do Cofre,
``montar_pipeline_reativacao`` e ``montar_servico_reativacao`` da raiz de composição, e o
gatilho pelo Agendador e pelo Orquestrador reais. Os valores esperados foram calculados à mão a
partir da fixture (comentários em ``PEDIDOS``).

Modo_Simulado, sem rede e sem credenciais. A Data_Referencia é injetada no serviço e o relógio do
log é fixo: nada lê a data atual.
"""

from __future__ import annotations

import copy
import dataclasses
from collections.abc import Iterable, Iterator, Mapping
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

import duckdb
import pytest

from olist.agentes.reativacao import s1_elegibilidade as s1
from olist.agentes.reativacao.grupo_controle import grupo_do_cliente
from olist.agentes.reativacao.pipeline import identificador_da_mensagem
from olist.api.erros import CodigoErro, ErroApi
from olist.api.rotas.reativacao import ServicoReativacao
from olist.composicao.acoes import montar_config_validador_mensagem
from olist.composicao.reativacao import (
    montar_fabrica_fonte_reativacao,
    montar_pipeline_reativacao,
    montar_servico_reativacao,
)
from olist.dados.carga_csv import carregar
from olist.dados.estado import conectar
from olist.dados.pseudonimo import pseudonimo
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from olist.llm.cofre import CofreAmbiente
from olist.nucleo.acoes import RepositorioCardsEmMemoria
from olist.nucleo.agendador import Agendador, Fato
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from olist.nucleo.orquestrador import AGENTE_POR_EVENTO, Envelope, Orquestrador
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.api.contratos import erros_de_esquema
from tests.dados.csv_util import escrever_csv, origem_vazia
from tests.dados.estado_util import inserir_mensagem

RAIZ: Final = Path(__file__).resolve().parents[2]
REF: Final = date(2018, 8, 20)
INSTANTE: Final = datetime(2018, 8, 20, 12, tzinfo=UTC)
CHAVE: Final = b"k" * 32
SAL: Final = "sal-dos-exemplos-da-reativacao-0123456789"
SELLER: Final = "a" * 32
CATEGORIA: Final = "cama_mesa_banho"
#: Proporção do controle da configuração real (0,10): 1.000 de 10.000 baldes.
LIMIAR_BALDES: Final = 1000
#: Recências dos clientes-alvo (dias entre a compra e a Data_Referencia) e o valor pago.
ALVOS: Final[Mapping[int, str]] = {
    13: "100.00",
    14: "100.00",
    # Valor igual à mediana (50): "alto" é maior ou igual, e não só maior (Req 18.9).
    20: "50.00",
    26: "10.00",
    27: "100.00",
    40: "10.00",
    52: "10.00",
}


def _pseudo(unico: str) -> str:
    return pseudonimo(unico, CHAVE)


def _no_tratamento(prefixo: str) -> str:
    """Primeiro ``customer_unique_id`` com o prefixo que o sal de teste põe no tratamento."""
    for n in range(100):
        unico = f"{prefixo}_{n}"
        if grupo_do_cliente(_pseudo(unico), SAL.encode("utf-8"), LIMIAR_BALDES) == "tratamento":
            return unico
    raise AssertionError("nenhum candidato no tratamento")  # pragma: no cover


#: ``customer_unique_id`` de cada alvo, escolhido no tratamento para o exemplo ser estável.
UNICO_DO_ALVO: Final[Mapping[int, str]] = {r: _no_tratamento(f"alvo{r}") for r in ALVOS}


#: Dias até a segunda compra de cada cliente "j" (ver ``PEDIDOS``).
_DIAS_ATE_A_SEGUNDA: Final = (14, 14, 14, 14, 20, 20, 20, 20, 26, 26)


def _momento(dia: date) -> str:
    return f"{dia.isoformat()} 10:00:00"


# (cliente, pedido, compra, valor). Valores à mão, com a Data_Referencia 2018-08-20:
# - Janela_Tipica de cama_mesa_banho (p25 e p75 dos dias até a segunda compra): 4 clientes "j" com
#   14 dias, 4 com 20, 2 com 26 e 2 clientes "k" com 30, ou seja [14 x4, 20 x4, 26 x2, 30 x2]:
#   p25 = 14 e p75 = 26 (a mediana, 20, é outra: o p75 não pode ser trocado por ela).
# - Coorte (primeira compra até 2018-05-22, 90 dias antes): 40 "o" + 10 "j" + 2 "k" = 52. Só os
#   2 "k" recompram entre 30 e 90 dias: score = 2 / 52 = 0,03846 -> 0,0385 (4 casas).
# - Mediana do valor por cliente: 3 x 10, 53 x 50 (cada "j" e "k" paga 25 + 25, e o alvo de
#   20 dias paga 50) e 3 x 100 -> 50. O alvo de 20 dias comprou depois do corte da coorte e uma
#   vez só: não muda a coorte nem a Janela_Tipica.
PEDIDOS: Final[tuple[tuple[str, str, str, str], ...]] = (
    *((f"o{n}", f"po{n}", _momento(date(2018, 3, 1)), "50.00") for n in range(40)),
    *((f"j{n}", f"pj{n}a", _momento(date(2018, 1, 10)), "25.00") for n in range(10)),
    *(
        (
            f"j{n}",
            f"pj{n}b",
            _momento(date(2018, 1, 10) + timedelta(days=_DIAS_ATE_A_SEGUNDA[n])),
            "25.00",
        )
        for n in range(10)
    ),
    *((f"k{n}", f"pk{n}a", _momento(date(2018, 3, 1)), "25.00") for n in range(2)),
    *((f"k{n}", f"pk{n}b", _momento(date(2018, 3, 31)), "25.00") for n in range(2)),
    *(
        (UNICO_DO_ALVO[r], f"palvo{r}", _momento(REF - timedelta(days=r)), valor)
        for r, valor in ALVOS.items()
    ),
)


def _montar_banco(pasta: Path) -> Path:
    (pasta / "csv").mkdir(parents=True)
    o = origem_vazia(pasta / "csv")
    escrever_csv(o, "customers", *(f"c_{p},{u},01000,cidade,SP" for u, p, _, _ in PEDIDOS))
    escrever_csv(o, "sellers", f"{SELLER},01000,sp,SP")
    escrever_csv(o, "products", f"p1,{CATEGORIA},10,20,1,100,10,10,10")
    escrever_csv(o, "orders", *(f"{p},c_{p},delivered,{m},,,," for _, p, m, _ in PEDIDOS))
    escrever_csv(
        o,
        "order_items",
        *(f"{p},1,p1,{SELLER},2018-08-05 00:00:00,{v},1.00" for _, p, _, v in PEDIDOS),
    )
    escrever_csv(o, "order_payments", *(f"{p},1,credit_card,1,{v}" for _, p, _, v in PEDIDOS))
    banco = pasta / "carga.duckdb"
    carregar(o, banco=banco)
    config = dataclasses.replace(
        ler_config(RAIZ / "config" / "sinteticos.yaml"),
        percentual_optin=100,
        percentual_assinantes=100,
    )
    carregar_sinteticos(banco, config, CHAVE, REF)
    return banco


@pytest.fixture(scope="module")
def banco(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _montar_banco(tmp_path_factory.mktemp("exemplos_reativacao"))


@dataclasses.dataclass
class Ambiente:
    con: duckdb.DuckDBPyConnection
    viva: ConfiguracaoViva
    servico: ServicoReativacao
    repositorio_log: RepositorioLogEmMemoria
    referencia: list[date]

    def fila(self) -> dict[str, dict[str, Any]]:
        pagina = self.servico.fila(
            SELLER, status="elegivel", limite=200, cursor=None, correlacao="c-ex"
        )
        assert pagina["proximo_cursor"] is None
        return {i["cliente_pseudo"]: i for i in pagina["itens"]}

    def mensagem(self, pseudo: str) -> dict[str, Any]:
        return self.servico.mensagem(SELLER, pseudo, correlacao="c-ex")

    def eventos(self, tipo: str) -> list[Any]:
        return [e for e in self.repositorio_log.consultar() if e.evento == tipo]


def _viva() -> ConfiguracaoViva:
    viva = ConfiguracaoViva(ServicoVersoes(RepositorioVersoesEmMemoria(), lambda: INSTANTE))
    viva.iniciar(carregar_conjunto(), "carga-inicial")
    return viva


@pytest.fixture
def ambiente(banco: Path) -> Iterator[Ambiente]:
    """Pipeline e serviço da raiz de composição sobre a carga e um Estado novo em memória."""
    con = conectar(banco, None, "demo")
    viva = _viva()
    repositorio_log = RepositorioLogEmMemoria()
    log = LogEstruturado(repositorio_log, lambda: INSTANTE)
    sinteticos = ler_config(RAIZ / "config" / "sinteticos.yaml")
    pipeline = montar_pipeline_reativacao(
        configuracao=viva,
        log=log,
        sinteticos=sinteticos,
        config_validador=montar_config_validador_mensagem(sinteticos.termos),
        ambiente="demo",
        con=con,
        cofre=CofreAmbiente({"REATIVACAO_SALT": SAL, "PSEUDONIMO_CHAVE": "p" * 40}),
        relogio_monotonico=lambda: 0.0,
    )
    referencia = [REF]
    servico = montar_servico_reativacao(
        configuracao=viva,
        log=log,
        repositorio_cards=RepositorioCardsEmMemoria(),
        pipeline=pipeline,
        con=con,
        data_referencia=lambda: referencia[0],
    )
    try:
        yield Ambiente(con, viva, servico, repositorio_log, referencia)
    finally:
        con.close()


def alvo(recencia: int) -> str:
    return _pseudo(UNICO_DO_ALVO[recencia])


# ------------------------------------------------------------------------------ Req 18.1
@dataclasses.dataclass
class FatosDoDia:
    """``FonteDeFatos`` do Agendador com um pedido entregue no dia (o do alvo de 14 dias).

    Premissa: a Plataforma ainda não tem fonte de ``pedidos_entregues_no_dia`` sobre a carga
    (``FatosDoReviews`` devolve só prazos vencidos), então o fato vem daqui."""

    entregues: tuple[Fato, ...]

    def prazos_vencidos(self, data: date) -> Iterable[Fato]:
        return ()

    def avaliacoes_do_dia(self, data: date) -> Iterable[Fato]:
        return ()

    def mensagens_do_dia(self, data: date) -> Iterable[Fato]:
        return ()

    def pedidos_entregues_no_dia(self, data: date) -> Iterable[Fato]:
        return self.entregues

    def carga_concluida(self, data: date) -> str | None:
        return None


class AgenteS1:
    """Agente ``reativacao`` do teste: roda o S1 real com o ``cliente_pseudo`` do evento
    (``pedido_entregue``) ou sem ele (``agendador_diario``). Premissa: nenhum agente da
    Reativação está registrado no Orquestrador da aplicação (a API roda a carteira sob demanda)."""

    def __init__(self, ambiente: Ambiente) -> None:
        self._fonte = montar_fabrica_fonte_reativacao(ambiente.con, ambiente="demo")
        self._viva = ambiente.viva

    def executar(
        self, envelope: Envelope, payload: Mapping[str, Any], emitir_sinal: Any
    ) -> tuple[s1.ResultadoElegibilidade, ...]:
        valores = self._viva.na_versao(envelope.versao_config).efetiva("amigao").valores
        return s1.avaliar(
            self._fonte(),
            data_referencia=envelope.data_referencia,
            parametros=s1.ParametrosElegibilidade.de_valores(valores),
            sinais=(),
            cliente_pseudo=payload.get("cliente_pseudo"),
        )


def test_gatilhos_pedido_entregue_e_agendador_diario_avaliam_a_elegibilidade(
    ambiente: Ambiente,
) -> None:
    """Req 18.1 (Int): o Agendador gera ``pedido_entregue`` com o ``cliente_pseudo`` e o
    ``agendador_diario`` da Data_Referencia, o Orquestrador entrega os dois à Reativação e o S1
    avalia só o cliente do pedido no primeiro e todos os Clientes Únicos no segundo, com o mesmo
    resultado para o cliente do pedido."""
    assert (
        AGENTE_POR_EVENTO["pedido_entregue"]
        == AGENTE_POR_EVENTO["agendador_diario"]
        == ("reativacao")
    )
    fato = Fato("palvo14", SELLER, {"order_id": "palvo14", "cliente_pseudo": alvo(14)})
    orquestrador = Orquestrador(
        ambiente.viva,
        LogEstruturado(RepositorioLogEmMemoria(), lambda: INSTANTE),
        {"reativacao": AgenteS1(ambiente)},
        relogio=lambda: INSTANTE,
        gerar_correlacao=lambda: "c-gatilho",
    )
    resultados = Agendador(FatosDoDia((fato,))).executar_dia(orquestrador, REF)
    assert [(r.evento, r.agente, r.status) for r in resultados] == [
        ("pedido_entregue", "reativacao", "encaminhado"),
        ("agendador_diario", "reativacao", "encaminhado"),
    ]
    assert all(r.envelope is not None and r.envelope.data_referencia == REF for r in resultados)
    (do_pedido,) = resultados[0].saida
    diario = {r.cliente_pseudo: r for r in resultados[1].saida}
    assert do_pedido.cliente_pseudo == alvo(14) and do_pedido.elegivel
    assert diario[alvo(14)] == do_pedido
    unicos = {u for u, *_ in PEDIDOS}
    assert set(diario) == {_pseudo(u) for u in unicos}
    excluidos = {p for p, r in diario.items() if not r.elegivel}
    assert excluidos == {_pseudo(f"j{n}") for n in range(10)} | {_pseudo("k0"), _pseudo("k1")}
    assert {diario[p].motivo_exclusao for p in excluidos} == {"ja_comprou_mais_de_uma_vez"}


# ------------------------------------------------------------------------- Req 18.9 e 18.14
def test_rfm_propensao_e_janela_tipica_sobre_a_fixture(ambiente: Ambiente) -> None:
    """Req 18.9 (Ex): cluster RFM pela recência contra o fim da Janela_Tipica e pelo valor contra
    a mediana (50), score da coorte 2 / 52 e Janela_Tipica [14, 26], todos calculados à mão."""
    fila = ambiente.fila()
    esperado = {
        13: "recente_alto_valor",
        14: "recente_alto_valor",
        20: "recente_alto_valor",
        26: "recente_baixo_valor",
        27: "antigo_alto_valor",
        40: "antigo_baixo_valor",
        52: "antigo_baixo_valor",
    }
    for recencia, cluster in esperado.items():
        item = fila[alvo(recencia)]
        assert item["cluster_rfm"] == cluster, recencia
        assert item["score_propensao"] == 0.0385
        assert item["janela"] == {"inicio_dias": 14, "fim_dias": 26}
        assert item["categoria_principal"] == CATEGORIA
    card = ambiente.mensagem(alvo(14))
    assert erros_de_esquema("esquema_card/card.json", card) == []
    assert card["decisoes"][1] == {
        "regra": "cohort_minima",
        "valor": 52,
        "limiar": 30,
        "resultado": "cohort_suficiente",
    }


def test_janelas_14_e_26_abrem_em_14_27_e_40_dias(ambiente: Ambiente) -> None:
    """Req 18.12, 18.14 (Ex): com a Janela_Tipica [14, 26], D = 13 e as janelas são [14, 26],
    [27, 39] e [40, 52]. Recência 13 agenda a abertura (dia 14) sem mensagem; 14 e 26 estão na
    janela 1; 27 abre a 2; 40 e 52 estão na 3."""
    fila = ambiente.fila()
    ultima = {r: REF - timedelta(days=r) for r in ALVOS}
    esperado = {
        13: (ultima[13] + timedelta(days=14), "janela_fechada"),
        14: (ultima[14] + timedelta(days=14), None),
        20: (ultima[20] + timedelta(days=14), None),
        26: (ultima[26] + timedelta(days=14), None),
        27: (ultima[27] + timedelta(days=27), None),
        40: (ultima[40] + timedelta(days=40), None),
        52: (ultima[52] + timedelta(days=40), None),
    }
    for recencia, (abertura, motivo) in esperado.items():
        item = fila[alvo(recencia)]
        assert (item["abertura_janela"], item["motivo_agendamento"]) == (
            abertura.isoformat(),
            motivo,
        ), recencia
    with pytest.raises(ErroApi) as erro:
        ambiente.mensagem(alvo(13))
    assert erro.value.codigo is CodigoErro.RECURSO_NAO_ENCONTRADO
    # No Card, a janela 2 em diante é "vencida" (a janela 1 fechou), com o início da janela k.
    for recencia, inicio, estado in ((14, 14, "aberta"), (27, 27, "vencida"), (52, 40, "vencida")):
        card = ambiente.mensagem(alvo(recencia))
        assert card["decisoes"][2] == {
            "regra": "janela_reativacao",
            "valor": recencia,
            "limiar": inicio,
            "resultado": estado,
        }


# ---------------------------------------------------------------- Req 19.10, 19.11 e 19.15
def test_opcoes_de_aprovacao_sem_envio_e_alcada_dos_dados_sinteticos(
    ambiente: Ambiente,
) -> None:
    """Req 19.10, 19.11 (Ex): a mensagem validada chega com aprovar, editar e rejeitar, e nenhuma
    ação envia ao cliente. Req 19.15 (Ex): sem cross-sell, o cupom é o piso da Alçada lida de
    ``sinteticos_cupom`` (origem ``sintetico``), os valores de ``config/sinteticos.yaml``."""
    card = ambiente.mensagem(alvo(14))
    assert card["estado"] == "sugerida"
    assert {"aprovar", "editar", "rejeitar"} <= set(card["acoes_permitidas"])
    assert not any("envi" in a for a in card["acoes_permitidas"])
    linhas = ambiente.con.execute(
        "SELECT piso, teto, disponiveis, origem FROM v_reativacao_cupom WHERE seller_id = ?",
        [SELLER],
    ).fetchall()
    assert linhas == [(Decimal("10.00"), Decimal("50.00"), 5, "sintetico")]
    padrao = ler_config(RAIZ / "config" / "sinteticos.yaml").cupom_padrao
    oferta = card["corpo"]["oferta"]
    assert oferta["tipo"] == "cupom"
    assert (oferta["cupom"]["piso"], oferta["cupom"]["teto"]) == (
        float(padrao.piso),
        float(padrao.teto),
    )
    assert oferta["cupom"]["valor_pct"] == oferta["cupom"]["piso"]
    assert "10%" in card["corpo"]["mensagem"]["texto"]


# ------------------------------------------------------------------- Req 19.4, 19.13, 19.14
def _aprovar_no_estado(
    ambiente: Ambiente, pseudo: str, dia: date, estado: str, aprovada_em: date | None = None
) -> None:
    card_id, _ = identificador_da_mensagem(SELLER, pseudo, dia)
    inserir_mensagem(
        ambiente.con, card_id, pseudo, dia, estado=estado, seller_id=SELLER, aprovada_em=aprovada_em
    )


@pytest.mark.parametrize(
    ("estado", "aprovada_antes", "conta"),
    [
        ("aprovada", False, True),
        ("contato_confirmado", False, True),
        ("sugerida", False, False),
        ("rejeitada", False, False),
        # Aprovada e depois rejeitada pelo pedido de opt-out: ``aprovada_em`` fica gravado
        # (``coalesce`` do armazém), mas a mensagem não conta mais.
        ("rejeitada", True, False),
    ],
)
def test_mensagem_de_31_de_julho_nao_bloqueia_1_de_agosto(
    ambiente: Ambiente, estado: str, aprovada_antes: bool, conta: bool
) -> None:
    """Req 19.4, 19.13 (Ex): ``aprovada`` e ``contato_confirmado`` de 31/07 dão
    ``ja_enviado_no_mes`` em 31/07 e não bloqueiam 01/08 (mês civil). ``sugerida`` e
    ``rejeitada`` não contam. O alvo de 40 dias comprou em 11/07: a janela 1 está aberta nos dois
    dias."""
    pseudo = alvo(40)
    julho, agosto = date(2018, 7, 31), date(2018, 8, 1)
    _aprovar_no_estado(ambiente, pseudo, julho, estado, julho if aprovada_antes else None)
    ambiente.referencia[0] = julho
    item = ambiente.fila()[pseudo]
    assert item["motivo_agendamento"] == ("ja_enviado_no_mes" if conta else None)
    ambiente.referencia[0] = agosto
    item = ambiente.fila()[pseudo]
    assert item["motivo_agendamento"] is None
    assert item["card_id"] is None  # o Card de agosto é outro (um por mês civil)
    card = ambiente.mensagem(pseudo)
    assert card["decisoes"][3] == {
        "regra": "limite_mensal",
        "valor": 0,
        "limiar": 1,
        "resultado": "abaixo_do_limite",
    }


def test_padrao_1_da_configuracao_e_alteracao_aplicada(ambiente: Ambiente) -> None:
    """Req 19.13, 19.14 (Ex): ``frequencia_mensal_max`` vem da Configuracao_Agente com o padrão 1.
    Uma mensagem aprovada no mês bloqueia a segunda. Com a versão nova (2), a mesma carteira volta
    a ter mensagem, sem reiniciar, e o Card mostra o limiar novo."""
    efetiva = ambiente.viva.vigente().efetiva("reativacao").valores
    assert efetiva["frequencia_mensal_max"] == 1
    pseudo = alvo(40)
    # Outra mensagem do cliente aprovada em 05/08 (de outro Card): o Card do mês ainda não existe.
    inserir_mensagem(
        ambiente.con, "card-reativacao-outro", pseudo, date(2018, 8, 5), seller_id=SELLER
    )
    assert ambiente.fila()[pseudo]["motivo_agendamento"] == "ja_enviado_no_mes"
    documento = copy.deepcopy(dict(ambiente.viva.vigente().conjunto().agentes["reativacao"]))
    documento["frequencia_mensal_max"] = 2
    nova = ambiente.viva.aplicar("reativacao", documento, "teste-20.6")
    assert ambiente.viva.vigente().versao == nova.versao
    assert ambiente.fila()[pseudo]["motivo_agendamento"] is None
    card = ambiente.mensagem(pseudo)
    assert card["versao_config"] == nova.versao
    assert card["decisoes"][3] == {
        "regra": "limite_mensal",
        "valor": 1,
        "limiar": 2,
        "resultado": "abaixo_do_limite",
    }


# ------------------------------------------------------------------------------- Req 22.6
def test_grupo_controle_fica_fora_da_fila_sem_card_e_no_log(ambiente: Ambiente) -> None:
    """Req 22.6 (Ex): o Grupo_Controle é sorteado pelo sal do Cofre sobre os elegíveis, gravado
    em ``grupo_reativacao``, logado um a um e nunca aparece na fila nem ganha Card. O resumo fecha
    a conta da carteira e a segunda leitura não muda o grupo."""
    fila = ambiente.fila()
    grupos = dict(
        ambiente.con.execute("SELECT cliente_pseudo, grupo FROM estado.grupo_reativacao").fetchall()
    )
    controle = {p for p, g in grupos.items() if g == "controle"}
    esperado = {
        p for p in grupos if grupo_do_cliente(p, SAL.encode("utf-8"), LIMIAR_BALDES) == "controle"
    }
    assert controle == esperado and controle, "a fixture tem clientes no controle"
    assert controle.isdisjoint(fila)
    assert {alvo(r) for r in ALVOS} <= set(fila)
    resumo = ambiente.servico.resumo(SELLER, correlacao="c-ex")
    assert resumo["controle"] == len(controle)
    assert resumo["elegiveis"] + resumo["excluidos"] + resumo["controle"] == len(
        {u for u, *_ in PEDIDOS}
    )
    assert {e.detalhes["cliente_pseudo"] for e in ambiente.eventos("grupo_controle")} == controle
    for pseudo in sorted(controle)[:3]:
        with pytest.raises(ErroApi) as erro:
            ambiente.mensagem(pseudo)
        assert erro.value.codigo is CodigoErro.RECURSO_NAO_ENCONTRADO
    ambiente.referencia[0] = REF + timedelta(days=1)
    ambiente.fila()
    depois = dict(
        ambiente.con.execute("SELECT cliente_pseudo, grupo FROM estado.grupo_reativacao").fetchall()
    )
    assert {p for p, g in depois.items() if g == "controle"} == controle
