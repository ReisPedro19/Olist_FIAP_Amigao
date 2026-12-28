"""Cenário integrado com Data_Referencia fixa (tarefa fe 4.8; FE Req 24.1, 24.2, 24.3; Req 20.2,
20.4, 20.5, 20.11, 20.13; design de front-end, "Cenário integrado").

Uma só aplicação real (``app_do_ambiente``), com a API_Painel pelo ``ClienteAsgi`` (ASGI em
processo, sem socket), o Barramento de Sinais único, o Serviço de Ações e os quatro agentes sobre
uma única Carga_CSV pequena com os Dados_Sinteticos. O que cada teste confere é o que o Painel
recebe da API para mostrar a interação entre agentes:

- FE Req 24.2: a reclamação do Reviews + Alertas chega à Reativação pelo Barramento, e o cliente
  excluído pelo sinal ``atendimento_recentemente_aberto`` aparece na lista de excluídos com esse
  motivo e com ``origem_exclusao = reviews_alertas`` (o Painel mostra "Reviews + Alertas").
- FE Req 24.1: o sinal ``risco_logistico_alto`` sai do Amigão com ``origem = amigao`` e só para o
  Detector_Atraso. A nota no Card do caso (``sinais_contexto``) ainda não existe no back-end:
  ``xfail(strict=True)`` com a causa.
- FE Req 24.3: ``seguir`` uma oportunidade do Olist Plus · Mercado devolve o ``rascunho_cadastro``
  com a origem e os campos reaproveitados, e o Amigão analisa o cadastro guiado.

Data_Referencia fixa: 2018-08-20, passada à Carga_CSV como parâmetro (Req 27.9), igual em todos os
Cards e respostas. Modo_Simulado, sem rede (``tests/conftest.py`` bloqueia sockets) e sem
credenciais (sal e chave de pseudônimo de teste, nunca valores reais). Relógio injetado: o único
relógio de parede de ``src`` é ``observabilidade.log_estruturado.agora_utc``, e o teste o fixa em
``INSTANTE`` antes de montar a aplicação.

Premissa (registrada na entrega): o S5 do Reviews emite ``atendimento_recentemente_aberto``
quando escala por ``termo_critico``, ``tom_severo`` ou ``atendimento_aberto`` (Req 20.4). Pela
cadeia real o motivo exibido na Reativação é ``reclamacao_em_aberto``, também com origem
``reviews_alertas``: desde a #405 o caso escalado pelo S5 nasce ``escalado`` em ``caso_review``
(``estado_desde`` = Data_Referencia), e o caso escalado continua bloqueando o contato por 30 dias
(``docs/decisoes/ciclo-do-caso-review.md``). Sinal e bloqueio vencem no mesmo dia, e a reclamação
vem antes do sinal na precedência do S1, então o motivo do sinal só aparece pela cadeia real
depois que o caso sai de ``escalado``, transição que o Painel ainda não oferece (CR, ponto 1).
Para o motivo ``atendimento_recentemente_aberto`` o teste emite o sinal pela
mesma porta do Reviews (``Barramento.emissor_para`` com o envelope do agente e ``montar_sinal`` do
S5), para um cliente sem reclamação.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, tzinfo
from pathlib import Path
from typing import Any, Final

import duckdb
import pytest
import yaml

import olist.composicao as composicao
import olist.observabilidade.log_estruturado as log_estruturado
from olist.agentes.reviews.s5_decisor_escalonamento import montar_sinal
from olist.api.app import CONTRATO_OPENAPI
from olist.dados.carga_csv import carregar
from olist.dados.estado import ArmazemCasoReview, LinhaCasoReview
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from olist.nucleo.barramento import ResultadoSinal
from olist.nucleo.orquestrador import Envelope
from tests.api.apoio_amigao import formulario
from tests.api.cliente_asgi import ClienteAsgi, Resposta
from tests.api.contratos import erros_de_componente, erros_de_esquema
from tests.dados.csv_util import escrever_csv, origem_vazia

pytestmark = pytest.mark.integracao

RAIZ: Final = Path(__file__).resolve().parents[2]
REF: Final = date(2018, 8, 20)
INSTANTE: Final = datetime(2018, 8, 20, 15, 0, tzinfo=UTC)
SELLER: Final = "a" * 32  # seller do cenário: SP, assinante do Olist Plus
CONCORRENTE: Final = "b" * 32  # vende cama_mesa_banho para RJ, onde o SELLER não tem venda entregue
CATEGORIA: Final = "cama_mesa_banho"
CABECALHO: Final = {"X-Demo-Usuario": f"seller:{SELLER}"}
ATOR: Final = {"usuario_id": f"seller:{SELLER}", "papel": "seller"}
ID_ACAO_SEGUIR: Final = "6f0e2a7c-3b1d-4c5e-8f9a-0b1c2d3e4f50"
# Só para o teste: nenhum destes é segredo real.
CHAVE_PSEUDONIMO: Final = b"k" * 32
SAL_TESTE: Final = "s" * 40
CHAVE_AMBIENTE_TESTE: Final = "p" * 40


# --------------------------------------------------------------------------- Carga_CSV mínima
@dataclass(frozen=True)
class Pedido:
    nome: str
    cliente: str
    uf: str
    seller: str
    status: str
    compra: datetime
    entrega: datetime | None
    previsto: datetime
    preco: str


def _id(nome: str) -> str:
    """``order_id`` de 32 hexadecimais, como no Dataset_Olist (D5), derivado do nome."""
    return f"{int.from_bytes(nome.encode('utf-8'), 'big') % 16**32:032x}"


def _pedidos() -> tuple[Pedido, ...]:
    pedidos: list[Pedido] = []
    julho = datetime(2018, 7, 20, 10)
    # Reativação: 40 clientes de primeira compra do SELLER, entregues no prazo, para haver
    # tratamento e controle no Grupo_Controle.
    pedidos += [
        Pedido(
            f"v{n}",
            f"v{n}",
            "SP",
            SELLER,
            "delivered",
            julho,
            julho + timedelta(days=5),
            julho + timedelta(days=10),
            "25.00",
        )
        for n in range(40)
    ]
    # Reviews: z e q compraram do SELLER, o pedido não foi entregue e o prazo venceu (atraso).
    pedidos.append(
        Pedido(
            "z",
            "z",
            "SP",
            SELLER,
            "shipped",
            datetime(2018, 8, 1, 10),
            None,
            datetime(2018, 8, 18),
            "40.00",
        )
    )
    pedidos.append(
        Pedido(
            "q",
            "q",
            "RJ",
            SELLER,
            "shipped",
            datetime(2018, 8, 2, 10),
            None,
            datetime(2018, 8, 17),
            "40.00",
        )
    )
    # Mercado e Amigão: o CONCORRENTE vende 40 pedidos SP -> RJ em junho, entregues 3 dias depois
    # da estimativa (Atraso_Operacional), com preços distintos (p25 diferente de p75). O mesmo
    # cliente recompra, o que dá Janela_Tipica a cama_mesa_banho na Reativação.
    for n in range(40):
        compra = datetime(2018, 6, 1, 10) + timedelta(days=n % 20, hours=n)
        pedidos.append(
            Pedido(
                f"r{n}",
                "r",
                "RJ",
                CONCORRENTE,
                "delivered",
                compra,
                compra + timedelta(days=8),
                compra + timedelta(days=5),
                f"{40 + n}.00",
            )
        )
    return tuple(pedidos)


PEDIDOS: Final = _pedidos()
#: Casos fora da varredura: a reclamação anterior de ``z`` (mensagem) e a avaliação do caminho
#: reativo do Reviews, que ainda não está ligado (``agentes/reviews/pipeline.py``).
CASO_ANTERIOR: Final = f"caso-mensagem-{_id('z-mensagem-anterior')}"
CASO_AVALIACAO: Final = f"caso-avaliacao-{_id('avaliacao-reativa')}"


def _data(valor: datetime | None) -> str:
    return "" if valor is None else valor.strftime("%Y-%m-%d %H:%M:%S")


def _montar_banco(pasta: Path) -> Path:
    o = origem_vazia(pasta)
    escrever_csv(
        o, "customers", *(f"c{_id(p.nome)},{p.cliente},01000,cidade,{p.uf}" for p in PEDIDOS)
    )
    escrever_csv(o, "sellers", f"{SELLER},01000,sao paulo,SP", f"{CONCORRENTE},01000,sao paulo,SP")
    escrever_csv(o, "products", f"p1,{CATEGORIA},40,300,2,1200,40,10,30")
    escrever_csv(
        o,
        "orders",
        *(
            f"{_id(p.nome)},c{_id(p.nome)},{p.status},{_data(p.compra)},,,{_data(p.entrega)},"
            f"{_data(p.previsto)}"
            for p in PEDIDOS
        ),
    )
    escrever_csv(
        o,
        "order_items",
        *(f"{_id(p.nome)},1,p1,{p.seller},{_data(p.compra)},{p.preco},10.00" for p in PEDIDOS),
    )
    banco = pasta / "carga.duckdb"
    carregar(o, banco=banco, data_referencia=REF)
    config = dataclasses.replace(
        ler_config(RAIZ / "config" / "sinteticos.yaml"),
        percentual_optin=100,
        percentual_assinantes=100,
    )
    carregar_sinteticos(banco, config, CHAVE_PSEUDONIMO, REF)
    con = duckdb.connect(str(banco))
    try:
        # A Vitrine publicada guarda ``carga_meta`` (o S1 do Mercado responde ``sem_carga`` sem
        # ela). O ``chave_id`` é o da própria carga.
        (chave_id,) = con.execute("SELECT chave_id FROM pseudonimo_meta").fetchone() or ("",)
        con.execute(
            "CREATE TABLE carga_meta (carga_id VARCHAR, data_referencia DATE, chave_id VARCHAR)"
        )
        con.execute("INSERT INTO carga_meta VALUES ('carga-fe-4-8', ?, ?)", [REF, chave_id])
    finally:
        con.close()
    return banco


@pytest.fixture
def banco(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Uma Carga_CSV por teste. Com o arquivo compartilhado, o DuckDB reaproveita a instância
    aberta do mesmo caminho (com o ``ATTACH`` do Estado do teste anterior), o ``anexar_estado``
    não anexa o Estado novo e os casos de um teste aparecem no seguinte."""
    return _montar_banco(tmp_path_factory.mktemp("cenario_integrado"))


# --------------------------------------------------------------------------- aplicação real
class _RelogioFixo:
    """Substitui ``datetime`` em ``log_estruturado``: ``agora_utc`` passa a devolver INSTANTE."""

    @staticmethod
    def now(tz: tzinfo | None = None) -> datetime:
        return INSTANTE if tz is None else INSTANTE.astimezone(tz)


@dataclass
class Cenario:
    app: Any
    con: duckdb.DuckDBPyConnection
    cliente: ClienteAsgi

    def get(self, caminho: str) -> Resposta:
        return self.cliente.get(caminho, cabecalhos=CABECALHO)

    def ok(self, caminho: str) -> Any:
        resposta = self.get(caminho)
        assert resposta.status == 200, resposta.corpo
        return resposta.json()

    def fila(self, status: str) -> list[dict[str, Any]]:
        corpo = self.ok(f"/v1/reativacao/fila?status={status}&limite=100")
        assert corpo["data_referencia"] == REF.isoformat()
        assert corpo["proximo_cursor"] is None
        itens: list[dict[str, Any]] = corpo["itens"]
        return itens

    def pseudo(self, cliente: str) -> str:
        """``cliente_pseudo`` do cliente do CSV, pela visão do Reviews (o pedido o identifica)."""
        linha = self.con.execute(
            "SELECT cliente_pseudo FROM v_reviews_pedido WHERE order_id = ?",
            [_id(next(p.nome for p in PEDIDOS if p.cliente == cliente))],
        ).fetchone()
        assert linha is not None
        return str(linha[0])

    def eventos(self, nome: str) -> list[Any]:
        return [e for e in self.app.state.log.consultar() if e.evento == nome]

    def sinais_recebidos_pela_reativacao(self) -> tuple[dict[str, Any], ...]:
        # A porta ``sinais`` que o pipeline entrega ao S1 (a caixa registrada no Barramento).
        recebidos: tuple[dict[str, Any], ...] = (
            self.app.state.servico_reativacao.analisador._sinais()
        )
        return recebidos

    def emitir_como_reviews(self, cliente_pseudo: str, motivo: str) -> ResultadoSinal:
        """O sinal do S5 do Reviews, pela mesma porta do Orquestrador (``emissor_para``)."""
        envelope = Envelope(
            correlacao="c-fe-4-8-reviews",
            evento="avaliacao_registrada",
            agente="reviews_alertas",
            seller_id=SELLER,
            data_referencia=REF,
            versao_config=self.app.state.configuracao.vigente().versao,
            modo_simulado=True,
            iniciado_em=INSTANTE,
        )
        emitir = self.app.state.servico_reviews._barramento.emissor_para(envelope)
        resultado: ResultadoSinal = emitir(montar_sinal(cliente_pseudo, motivo, CASO_AVALIACAO))
        return resultado


@pytest.fixture
def cenario(banco: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Cenario]:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OLIST_BANCO", str(banco))
    monkeypatch.setenv("OLIST_ESTADO_DIR", str(tmp_path / "estado"))
    monkeypatch.setenv("OLIST_AMBIENTE", "demo")
    monkeypatch.setenv("OLIST_AUTH_MODO", "simulado")
    monkeypatch.setenv("REATIVACAO_SALT", SAL_TESTE)
    monkeypatch.setenv("PSEUDONIMO_CHAVE", CHAVE_AMBIENTE_TESTE)
    monkeypatch.setattr(log_estruturado, "datetime", _RelogioFixo)
    conexoes: list[duckdb.DuckDBPyConnection] = []
    conectar_real = composicao.conectar

    def conectar_espiando(*args: Any, **kwargs: Any) -> duckdb.DuckDBPyConnection:
        conexoes.append(conectar_real(*args, **kwargs))
        return conexoes[-1]

    monkeypatch.setattr(composicao, "conectar", conectar_espiando)
    app = composicao.app_do_ambiente([SELLER, CONCORRENTE])
    (con,) = conexoes
    try:
        yield Cenario(app, con, ClienteAsgi(app))
        # Nada no cenário leu a data atual: todo registro do log tem o instante injetado.
        assert {e.ts for e in app.state.log.consultar()} <= {INSTANTE}
    finally:
        # Fecha a instância do DuckDB do teste para nada dela chegar ao teste seguinte.
        con.close()


def _contrato() -> dict[str, Any]:
    contrato: dict[str, Any] = yaml.safe_load(CONTRATO_OPENAPI.read_text(encoding="utf-8"))
    return contrato


def _conferir_card(card: dict[str, Any]) -> None:
    """Esquema_Card 1.1, Data_Referencia fixa, Modo_Simulado e só o seller do cenário."""
    assert erros_de_esquema("esquema_card/card.json", card) == []
    assert card["data_referencia"] == REF.isoformat()
    assert card["modo_simulado"] is True
    assert card["seller_id"] == SELLER


def _reclamacao_anterior(cenario: Cenario, cliente_pseudo: str) -> None:
    """Reclamação do cliente já em aberto antes da Data_Referencia (caso de mensagem, sem
    pedido), gravada pelo armazém do Estado com o ``chave_id`` da carga. É a condição do Req 20.4
    ("reclamação em aberto") para o S5 escalar e emitir o sinal."""
    (chave_id,) = cenario.con.execute("SELECT chave_id FROM carga_meta").fetchone() or ("",)
    ArmazemCasoReview(cenario.con).gravar(
        LinhaCasoReview(
            id=CASO_ANTERIOR,
            order_id=None,
            cliente_pseudo=cliente_pseudo,
            chave_id=chave_id,
            estado="aberto",
            severidade="media",
            status="aberto",
            aberto_em=INSTANTE - timedelta(days=10),
            primeira_resposta_em=None,
            modo="reativo",
            tipo="mensagem",
            rascunho_versao=None,
        )
    )


# --------------------------------------------------------------------------- FE Req 24.2
def test_reclamacao_escalada_no_reviews_chega_a_reativacao_pelo_barramento(
    cenario: Cenario,
) -> None:
    """Req 20.4 e FE Req 24.2 pela cadeia real: varredura do Reviews, S5, Barramento e S1."""
    z = cenario.pseudo("z")
    _reclamacao_anterior(cenario, z)

    resultado = cenario.app.state.servico_reviews.varrer_dia(REF)
    assert resultado.falhas == 0

    casos = cenario.ok("/v1/reviews/casos")["itens"]
    for card in casos:
        _conferir_card(card)
    (escalado,) = [c for c in casos if c["estado"] == "escalado"]
    assert escalado["corpo"]["escalonamento"]["motivo"] == "atendimento_aberto"
    # #405: caso_review acompanha o Card, com a Data_Referencia da mudança de estado.
    gravado = ArmazemCasoReview(cenario.con).obter(escalado["corpo"]["caso_id"])
    assert gravado is not None
    assert (gravado.estado, gravado.status, gravado.estado_desde) == ("escalado", "escalado", REF)

    # O Barramento entregou o sinal só à Reativação, com a origem do Reviews.
    entregues = cenario.eventos("sinal_entregue")
    assert [(e.agente, e.detalhes) for e in entregues] == [
        (
            "reativacao",
            {
                "tipo": "atendimento_recentemente_aberto",
                "origem": "reviews_alertas",
                "destino": "reativacao",
            },
        )
    ]
    (sinal,) = cenario.sinais_recebidos_pela_reativacao()
    assert sinal["origem"] == "reviews_alertas" and sinal["destino"] == "reativacao"
    assert sinal["data_referencia"] == REF.isoformat()
    # R-09 e FE Req 24.4: o cliente só aparece pelo pseudônimo.
    assert sinal["payload"] == {
        "cliente_pseudo": z,
        "motivo": "atendimento_aberto",
        "caso_id": escalado["corpo"]["caso_id"],
    }

    # Na Reativação o cliente sai da fila. A reclamação em aberto vem antes do sinal na
    # precedência do S1, e as duas exclusões têm a origem "Reviews + Alertas".
    assert z not in {i["cliente_pseudo"] for i in cenario.fila("elegivel")}
    (excluido,) = [i for i in cenario.fila("excluido") if i["cliente_pseudo"] == z]
    assert excluido["motivo_exclusao"] == "reclamacao_em_aberto"
    assert excluido["origem_exclusao"] == "reviews_alertas"


def test_cliente_excluido_pelo_sinal_mostra_motivo_e_origem_reviews_alertas(
    cenario: Cenario,
) -> None:
    """FE Req 24.2, Req 20.5: o sinal tira o cliente da fila, a lista de excluídos traz o motivo
    e a origem, e não há mensagem nem cupom para ele."""
    contrato = _contrato()
    elegiveis = cenario.fila("elegivel")
    assert elegiveis, "o cenário precisa de cliente elegível no tratamento"
    alvo = elegiveis[0]["cliente_pseudo"]
    antes = cenario.ok("/v1/reativacao/resumo")["por_motivo_exclusao"]
    assert antes["atendimento_recentemente_aberto"] == 0

    resultado = cenario.emitir_como_reviews(alvo, "termo_critico")
    assert resultado.status == "entregue"

    assert alvo not in {i["cliente_pseudo"] for i in cenario.fila("elegivel")}
    excluidos = cenario.fila("excluido")
    for item in excluidos:
        assert erros_de_componente(contrato, "ItemFilaReativacao", item) == []
    (item,) = [i for i in excluidos if i["cliente_pseudo"] == alvo]
    assert item["motivo_exclusao"] == "atendimento_recentemente_aberto"
    assert item["origem_exclusao"] == "reviews_alertas"
    assert item["card_id"] is None and item["estado"] is None
    resumo = cenario.ok("/v1/reativacao/resumo")
    assert resumo["data_referencia"] == REF.isoformat()
    assert resumo["por_motivo_exclusao"]["atendimento_recentemente_aberto"] == 1
    # Req 20.5: nenhum cupom nem mensagem para o cliente bloqueado (o mesmo 404 de fora da fila).
    assert cenario.get(f"/v1/reativacao/mensagens/{alvo}").status == 404


def test_sinal_de_outro_destino_nao_chega_a_reativacao(cenario: Cenario) -> None:
    """O Barramento entrega pelo destino do sinal: o ``risco_logistico_alto`` do Amigão vai ao
    Detector_Atraso (agente ``reviews_alertas``) e não muda a fila da Reativação."""
    elegiveis_antes = [i["cliente_pseudo"] for i in cenario.fila("elegivel")]
    resposta = cenario.cliente.post(
        "/v1/agentes/amigao/analises",
        json_corpo=formulario(seller_id=SELLER),
        cabecalhos=CABECALHO,
    )
    assert resposta.status == 200, resposta.corpo
    assert resposta.json()["corpo"]["risco"]["classe"] == "alta"
    assert cenario.sinais_recebidos_pela_reativacao() == ()
    assert cenario.eventos("sinal_entregue") == []
    assert [e.agente for e in cenario.eventos("sinal_sem_consumidor")] == ["reviews_alertas"]
    assert [i["cliente_pseudo"] for i in cenario.fila("elegivel")] == elegiveis_antes


# --------------------------------------------------------------------------- FE Req 24.1
def test_amigao_emite_o_risco_logistico_alto_com_a_sua_origem(cenario: Cenario) -> None:
    """FE Req 24.1 e Req 20.2: o sinal que vira nota no Card leva o agente de origem. O emissor do
    Barramento recusa sinal com outra origem, então um sinal que chega é do Amigão."""
    resposta = cenario.cliente.post(
        "/v1/agentes/amigao/analises",
        json_corpo=formulario(seller_id=SELLER),
        cabecalhos=CABECALHO,
    )
    assert resposta.status == 200, resposta.corpo
    card = resposta.json()
    _conferir_card(card)
    risco = card["corpo"]["risco"]
    assert risco == {"classe": "alta", "confianca_rota": "media", "destinos_alto_risco": ["RJ"]}
    assert cenario.eventos("sinal_rejeitado") == []
    (sinal,) = cenario.eventos("sinal_sem_consumidor")
    assert sinal.detalhes == {
        "tipo": "risco_logistico_alto",
        "origem": "amigao",
        "destino": "detector_atraso",
    }


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason=(
        "FE Req 24.1 sem back-end: nenhum Card sai com sinais_contexto. O destino detector_atraso "
        "não tem consumidor no Barramento (só a caixa da Reativação é registrada, em "
        "src/olist/composicao/reativacao.py; o sinal vira sinal_sem_consumidor) e nenhum "
        "chamador preenche EntradaCard.sinais_contexto (padrão vazio em "
        "src/olist/api/montador_card.py:336). Dono: dev-backend."
    ),
)
def test_caso_do_reviews_na_rota_de_risco_traz_a_nota_do_amigao(cenario: Cenario) -> None:
    """Design de front-end: "No Card do caso: Amigão indicou risco logístico alto nesta rota"."""
    resposta = cenario.cliente.post(
        "/v1/agentes/amigao/analises",
        json_corpo=formulario(seller_id=SELLER),
        cabecalhos=CABECALHO,
    )
    assert resposta.status == 200, resposta.corpo
    assert cenario.app.state.servico_reviews.varrer_dia(REF).falhas == 0
    casos = cenario.ok("/v1/reviews/casos")["itens"]
    pedido_q = _id("q")  # SELLER, cama_mesa_banho, SP -> RJ (destino de risco alto)
    (caso,) = [c for c in casos if c["corpo"]["caso_id"].endswith(pedido_q)]
    assert [(s["tipo"], s["origem"]) for s in caso["sinais_contexto"]] == [
        ("risco_logistico_alto", "amigao")
    ]
    assert all(s["resumo"].strip() for s in caso["sinais_contexto"])


# --------------------------------------------------------------------------- FE Req 24.3
def test_seguir_oportunidade_do_mercado_abre_o_amigao_com_os_campos_reaproveitados(
    cenario: Cenario,
) -> None:
    """FE Req 24.3, Req 20.11 e 20.13: ``seguir`` devolve o rascunho com a origem (o selo "a
    partir de oportunidade do Olist Plus · Mercado") e os campos reaproveitados da própria
    oportunidade, e o Amigão analisa o cadastro guiado."""
    lista = cenario.ok("/v1/mercado/oportunidades")
    assert lista["assinante"] is True and lista["data_referencia"] == REF.isoformat()
    (oportunidade,) = [
        c
        for c in lista["itens"]
        if (c["corpo"]["categoria"], c["corpo"]["uf"]) == (CATEGORIA, "RJ")
    ]
    _conferir_card(oportunidade)
    corpo = oportunidade["corpo"]
    assert "seguir" in oportunidade["acoes_permitidas"]

    resposta = cenario.cliente.post(
        "/v1/acoes",
        json_corpo={
            "id_acao": ID_ACAO_SEGUIR,
            "tipo": "seguir",
            "card_id": oportunidade["card_id"],
            "versao_card": oportunidade["versao_card"],
            "payload": {},
            "ator": ATOR,
        },
        cabecalhos=CABECALHO,
    )
    assert resposta.status == 200, resposta.corpo
    acao = resposta.json()
    assert erros_de_componente(_contrato(), "AcaoResposta", acao) == []
    rascunho = acao["rascunho_cadastro"]
    assert rascunho["origem"] == {
        "tipo": "mercado_oportunidade",
        "oportunidade_id": corpo["oportunidade_id"],
    }
    assert rascunho["categoria"] == corpo["categoria"] == CATEGORIA
    assert rascunho["uf_vendedor"] == "SP"
    assert rascunho["uf_destino_oportunidade"] == corpo["uf"] == "RJ"
    metricas = corpo["metricas"]
    assert metricas["preco_p25"] < metricas["preco_p75"]
    assert rascunho["referencia_faixa"] == {
        "p25": metricas["preco_p25"],
        "p75": metricas["preco_p75"],
        "data_referencia": REF.isoformat(),
    }
    # O preço e as medidas ficam para o seller (Req 9.2): o rascunho não inventa valor.
    assert [
        rascunho[c] for c in ("preco", "peso_g", "altura_cm", "largura_cm", "comprimento_cm")
    ] == [None] * 5
    _conferir_card(acao["card"])
    assert acao["card"]["estado"] == "seguida"

    guiado = formulario(
        seller_id=SELLER,
        categoria=rascunho["categoria"],
        uf_vendedor=rascunho["uf_vendedor"],
        rascunho_cadastro_id=rascunho["id"],
    )
    analise = cenario.cliente.post(
        "/v1/agentes/amigao/analises", json_corpo=guiado, cabecalhos=CABECALHO
    )
    assert analise.status == 200, analise.corpo
    card = analise.json()
    _conferir_card(card)
    assert card["estado"] == "analisado"
    assert card["corpo"]["cadastro"]["categoria_canonica"] == CATEGORIA
    assert card["corpo"]["cadastro"]["uf_vendedor"] == "SP"
