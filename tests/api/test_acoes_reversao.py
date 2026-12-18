"""``POST /v1/acoes/{id_acao_revertida}/reversao`` (tarefa 13.8; gate 6.6, A-02; Req 46.15, 23.5).
A rota com o Serviço real e Cards de exemplo. Os status de cada operação do contrato são
exercitados em ``tests/contrato/test_openapi.py``. Aqui ficam as regras de borda e a oferta do
"desfazer" na resposta de ``POST /v1/acoes``. Relógio injetado, sem rede e sem data atual.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from olist.api.app import criar_app
from olist.api.rotas.acoes import PublicadorCardSse
from olist.nucleo.configuracao.modelos import ErroConfiguracao
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.api.apoio_configuracao import configuracao_viva, global_com
from tests.api.cliente_asgi import ClienteAsgi
from tests.api.fonte_eventos_falsa import FonteEventosFalsa
from tests.contrato.test_openapi import CONTRATO, erros_de_schema_openapi
from tests.nucleo.apoio_acoes import AMIGAO, INSTANTE, UUIDS, Montagem, montar

SELLER_1 = {"X-Demo-Usuario": "seller:seller_001"}
ADMIN = {"X-Demo-Usuario": "admin-demo"}
ATOR = {"usuario_id": "seller:seller_001", "papel": "seller"}
JANELA = timedelta(minutes=15)


class Ambiente:
    def __init__(self) -> None:
        self.agora = INSTANTE
        self.fonte = FonteEventosFalsa()
        self.montagem: Montagem = montar(
            publicador_externo=PublicadorCardSse(self.fonte),
            instante=lambda: self.agora,
            janela_reversao=lambda: JANELA,
        )
        app = criar_app(
            ambiente="demo",
            auth_modo="simulado",
            log=LogEstruturado(
                RepositorioLogEmMemoria(), relogio=lambda: datetime(2018, 8, 20, tzinfo=UTC)
            ),
            sellers_demo=["seller_001", "seller_002"],
            fonte_eventos=self.fonte,
            servico_acoes=self.montagem.servico,
        )
        self.cliente = ClienteAsgi(app)

    def agir(self, tipo: str = "ignorar_recomendacao", n: int = 0, versao: int = 3) -> Any:
        corpo = {
            "id_acao": UUIDS[n],
            "tipo": tipo,
            "card_id": AMIGAO,
            "versao_card": versao,
            "payload": {},
            "ator": ATOR,
        }
        return self.cliente.post("/v1/acoes", json_corpo=corpo, cabecalhos=SELLER_1)

    def reverter(
        self,
        n: int = 1,
        revertida: str = UUIDS[0],
        *,
        versao: int = 4,
        cabecalhos: dict[str, str] = SELLER_1,
        **extra: Any,
    ) -> Any:
        corpo: dict[str, Any] = {"id_acao": UUIDS[n], "versao_card": versao, "ator": ATOR, **extra}
        return self.cliente.post(
            f"/v1/acoes/{revertida}/reversao", json_corpo=corpo, cabecalhos=cabecalhos
        )


@pytest.fixture
def amb() -> Ambiente:
    return Ambiente()


def test_acao_reversivel_oferece_o_desfazer_no_formato_do_contrato(amb: Ambiente) -> None:
    r = amb.agir()
    assert r.status == 200
    corpo = r.json()
    assert corpo["reversao"] == {"reversivel_ate": (INSTANTE + JANELA).isoformat()}
    schema = CONTRATO["components"]["schemas"]["AcaoResposta"]
    assert erros_de_schema_openapi(CONTRATO, schema, corpo) == []


def test_acao_sem_reversao_nao_traz_o_campo(amb: Ambiente) -> None:
    assert "reversao" not in amb.agir("feedback_util").json()


def test_reversao_devolve_o_card_restaurado_e_publica_card_atualizado(amb: Ambiente) -> None:
    amb.agir()
    r = amb.reverter()
    assert r.status == 200
    corpo = r.json()
    assert corpo["id_acao"] == UUIDS[1] and corpo["id_acao_revertida"] == UUIDS[0]
    assert corpo["card"]["estado"] == "analisado" and corpo["card"]["versao_card"] == 5
    versoes = [e.dados["card"]["versao_card"] for e in amb.fonte.historico]
    assert versoes == [4, 5]


def test_janela_vencida_responde_422_com_o_motivo(amb: Ambiente) -> None:
    amb.agir()
    amb.agora = INSTANTE + JANELA + timedelta(seconds=1)
    r = amb.reverter()
    assert r.status == 422
    assert r.json()["codigo"] == "ACAO_NAO_PERMITIDA"
    assert r.json()["detalhes"][0]["motivo"] == "janela_vencida"


def test_administrador_recebe_403_antes_de_o_corpo_ser_lido(amb: Ambiente) -> None:
    amb.agir()
    r = amb.cliente.post(f"/v1/acoes/{UUIDS[0]}/reversao", json_corpo={"lixo": 1}, cabecalhos=ADMIN)
    assert r.status == 403 and r.json()["codigo"] == "ACESSO_NEGADO"


def test_ator_diferente_da_identidade_recebe_403(amb: Ambiente) -> None:
    amb.agir()
    r = amb.reverter(ator={"usuario_id": "seller:seller_002", "papel": "seller"})
    assert r.status == 403 and r.json()["codigo"] == "ACESSO_NEGADO"
    assert amb.montagem.card(AMIGAO)["estado"] == "decidido"


@pytest.mark.parametrize(
    "extra",
    [
        {"id_acao_revertida": UUIDS[0]},
        {"payload": {}},
        {"card_id": AMIGAO},
        {"tipo": "ignorar_recomendacao"},
    ],
)
def test_corpo_com_campo_alheio_ao_contrato_da_400(amb: Ambiente, extra: dict[str, Any]) -> None:
    amb.agir()
    r = amb.reverter(**extra)
    assert r.status == 400 and r.json()["codigo"] == "REQUISICAO_INVALIDA"


def test_id_acao_revertida_que_nao_e_uuid_da_400(amb: Ambiente) -> None:
    r = amb.reverter(revertida="nao-e-uuid")
    assert r.status == 400
    assert r.json()["detalhes"] == [{"campo": "id_acao_revertida", "motivo": "uuid_parsing"}]


def test_versao_zero_da_400(amb: Ambiente) -> None:
    amb.agir()
    assert amb.reverter(versao=0).status == 400


def test_janela_lida_da_configuracao_vigente_com_padrao_do_contrato() -> None:
    viva = configuracao_viva()
    assert viva.vigente().janela_reversao() == JANELA
    viva.aplicar("global", global_com(viva, reversao={"janela_minutos": 5}), "admin-demo")
    assert viva.vigente().janela_reversao() == timedelta(minutes=5)


@pytest.mark.parametrize("valor", [0, -1, True, "15", 1.5])
def test_janela_invalida_e_recusada_pelo_esquema_e_a_vigente_nao_muda(valor: Any) -> None:
    viva = configuracao_viva()
    with pytest.raises(ErroConfiguracao):
        viva.aplicar("global", global_com(viva, reversao={"janela_minutos": valor}), "admin-demo")
    assert viva.vigente().janela_reversao() == JANELA
