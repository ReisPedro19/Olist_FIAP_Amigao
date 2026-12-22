"""``POST /v1/reviews/casos/{id}/rascunhos`` (tarefa 16.4; R-19, R-15; Req 2.7, 41.5).

A rota é exercitada com o Serviço de Ações real, o S7 real e o S6 de dublê. Sem rede, sem
credenciais e sem data atual.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Final

from olist.api.app import criar_app
from olist.nucleo.acoes import PedidoAcao
from olist.nucleo.estados_card import PayloadAcao
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.api.cliente_asgi import ClienteAsgi, Resposta
from tests.api.contratos import erros_de_esquema
from tests.api.fonte_eventos_falsa import FonteEventosFalsa
from tests.nucleo.apoio_acoes import REVIEW, SELLER, USUARIO, UUIDS
from tests.nucleo.apoio_rascunhos import Rascunhos, montar_rascunhos

SELLER_1: Final = {"X-Demo-Usuario": "seller:seller_001"}
SELLER_2: Final = {"X-Demo-Usuario": "seller:seller_002"}
ADMIN: Final = {"X-Demo-Usuario": "admin-demo"}
CAMINHO: Final = "/v1/reviews/casos/caso-0001/rascunhos"


class Ambiente:
    def __init__(self, *, com_servico: bool = True, rejeitado: bool = True) -> None:
        self.fonte = FonteEventosFalsa()
        self.r: Rascunhos = montar_rascunhos()
        self.repo_log = RepositorioLogEmMemoria()
        if rejeitado:
            self.r.montagem.servico.registrar(
                PedidoAcao(UUIDS[40], "rejeitar", REVIEW, 3, PayloadAcao(), USUARIO, SELLER, "c-0")
            )
        app = criar_app(
            ambiente="demo",
            auth_modo="simulado",
            log=LogEstruturado(self.repo_log, relogio=lambda: datetime(2018, 8, 20, tzinfo=UTC)),
            sellers_demo=["seller_001", "seller_002"],
            fonte_eventos=self.fonte,
            servico_acoes=self.r.montagem.servico,
            servico_rascunhos=self.r.servico if com_servico else None,
        )
        self.cliente = ClienteAsgi(app)

    def post(self, caminho: str = CAMINHO, cabecalhos: dict[str, str] | None = None) -> Resposta:
        return self.cliente.requisitar(
            "POST", caminho, cabecalhos=SELLER_1 if cabecalhos is None else cabecalhos
        )


def codigo_do_erro(resposta: Resposta) -> str:
    corpo: dict[str, Any] = resposta.json()
    assert erros_de_esquema("erro.json", corpo) == []
    return str(corpo["codigo"])


def test_201_devolve_o_card_com_a_nova_versao_do_rascunho() -> None:
    a = Ambiente()
    resposta = a.post()
    assert resposta.status == 201
    card = resposta.json()
    assert erros_de_esquema("esquema_card/card.json", card) == []
    assert (card["card_id"], card["versao_card"], card["estado"]) == (REVIEW, 5, "em_tratamento")
    assert card["corpo"]["rascunho"]["versao"] == 2
    assert card["corpo"]["rascunho"]["status"] == "proposto"


def test_o_evento_card_atualizado_sai_para_o_seller_do_caso() -> None:
    a = Ambiente()
    a.post()
    publicados = a.r.montagem.publicador.publicados
    assert [(c["card_id"], c["versao_card"]) for c in publicados][-1] == (REVIEW, 5)


def test_s7_reprovado_responde_201_com_rascunho_descartado() -> None:
    a = Ambiente()
    a.r.redator.resposta = "Fale conosco em fulano@exemplo.com para saber mais."
    resposta = a.post()
    assert resposta.status == 201
    rascunho = resposta.json()["corpo"]["rascunho"]
    assert (rascunho["status"], rascunho["checks"]) == ("descartado", ["vazamento_pii"])
    assert "resposta" not in rascunho and "resumo" not in rascunho


def test_401_sem_identidade() -> None:
    resposta = Ambiente().post(cabecalhos={})
    assert (resposta.status, codigo_do_erro(resposta)) == (401, "NAO_AUTENTICADO")


def test_403_administrador() -> None:
    resposta = Ambiente().post(cabecalhos=ADMIN)
    assert (resposta.status, codigo_do_erro(resposta)) == (403, "ACESSO_NEGADO")


def test_404_caso_inexistente_e_caso_de_outro_seller() -> None:
    a = Ambiente()
    inexistente = a.post("/v1/reviews/casos/caso-9999/rascunhos")
    alheio = a.post(cabecalhos=SELLER_2)
    assert (inexistente.status, alheio.status) == (404, 404)
    assert codigo_do_erro(inexistente) == codigo_do_erro(alheio) == "RECURSO_NAO_ENCONTRADO"
    assert a.r.redator.contextos == []


def test_422_com_rascunho_ativo_e_o_card_nao_muda() -> None:
    a = Ambiente(rejeitado=False)
    resposta = a.post()
    assert (resposta.status, codigo_do_erro(resposta)) == (422, "ACAO_NAO_PERMITIDA")
    assert resposta.json()["detalhes"][0]["motivo"] == "fora_de_acoes_permitidas"
    assert a.r.montagem.card(REVIEW)["versao_card"] == 3


def test_500_sem_servico_instalado() -> None:
    resposta = Ambiente(com_servico=False).post()
    assert (resposta.status, codigo_do_erro(resposta)) == (500, "ERRO_INTERNO")


def test_500_quando_o_s6_nao_entrega_rascunho_e_nada_muda() -> None:
    a = Ambiente()
    a.r.redator.degradar = "sem_perfil_local"
    resposta = a.post()
    assert (resposta.status, codigo_do_erro(resposta)) == (500, "ERRO_INTERNO")
    assert a.r.montagem.card(REVIEW)["versao_card"] == 4


def test_pedido_repetido_na_mesma_versao_nao_gera_outra_versao() -> None:
    a = Ambiente()
    primeira = a.post()
    # A versão avançou para 5 e o rascunho está ativo: o segundo pedido é ação fora do ciclo.
    segunda = a.post()
    assert (primeira.status, segunda.status) == (201, 422)
    assert len(a.r.redator.contextos) == 1
