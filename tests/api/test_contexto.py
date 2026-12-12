"""``GET /v1/sellers`` e ``GET /v1/contexto`` (tarefa 10.3; Req 37.11, 37.3, 29.9, 36.7).

A rota é exercitada com a configuração real do repositório (``config/``), personas em memória e
Data_Referencia injetada. Sem rede, sem credenciais e sem data atual. A conformidade com o
OpenAPI inteiro é da tarefa 10.8.
"""

from __future__ import annotations

import itertools
import json
import re
import string
from datetime import UTC, date, datetime
from typing import Any

import pytest

from olist.api.app import CONTRATO_OPENAPI, carregar_contrato, criar_app
from olist.api.rotas.contexto import AGENTES, FontesDeContexto, PersonaSeller, Uf
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.api.cliente_asgi import ClienteAsgi
from tests.api.contratos import RAIZ_CONTRATOS, erros_de_componente, erros_de_esquema

DATA_REF = date(2018, 8, 20)
PERSONAS = [
    PersonaSeller("loja_1", "Seller 001", "SP", True),
    PersonaSeller("loja_2", "Seller 002", "RJ", False),
]
ADMIN = {"X-Demo-Usuario": "admin-demo"}
SELLER_1 = {"X-Demo-Usuario": "seller:loja_1"}
SELLER_2 = {"X-Demo-Usuario": "seller:loja_2"}


class PersonasEmMemoria:
    def __init__(self, personas: list[PersonaSeller]) -> None:
        self._personas = personas

    def listar(self) -> list[PersonaSeller]:
        return list(self._personas)


class Estado:
    """Valores que o teste muda entre uma requisição e outra."""

    def __init__(self) -> None:
        self.modo_simulado = True


@pytest.fixture
def repo() -> RepositorioLogEmMemoria:
    return RepositorioLogEmMemoria()


@pytest.fixture
def estado() -> Estado:
    return Estado()


@pytest.fixture
def configuracao() -> ConfiguracaoViva:
    relogio = lambda: datetime(2018, 8, 20, 12, 0, tzinfo=UTC)  # noqa: E731
    viva = ConfiguracaoViva(ServicoVersoes(RepositorioVersoesEmMemoria(), relogio))
    viva.iniciar(carregar_conjunto(), "carga-inicial")
    return viva


def montar_cliente(
    repo: RepositorioLogEmMemoria,
    fontes: FontesDeContexto | None,
    **kwargs: Any,
) -> ClienteAsgi:
    contador = itertools.count(1)
    log = LogEstruturado(repo, relogio=lambda: datetime(2018, 8, 20, 12, 0, tzinfo=UTC))
    app = criar_app(
        ambiente="demo",
        auth_modo="simulado",
        log=log,
        gerar_correlacao=lambda: f"c-{next(contador):04d}",
        fontes_contexto=fontes,
        **kwargs,
    )
    return ClienteAsgi(app)


@pytest.fixture
def cliente(
    repo: RepositorioLogEmMemoria, configuracao: ConfiguracaoViva, estado: Estado
) -> ClienteAsgi:
    fontes = FontesDeContexto(
        personas=PersonasEmMemoria(PERSONAS),
        configuracao=configuracao,
        data_referencia=lambda: DATA_REF,
        modo_simulado=lambda: estado.modo_simulado,
    )
    return montar_cliente(repo, fontes)


# ------------------------------------------------------------------- /v1/sellers


@pytest.mark.parametrize(
    "cabecalhos", [SELLER_1, SELLER_2, ADMIN], ids=["seller1", "seller2", "adm"]
)
def test_sellers_lista_as_personas_para_os_dois_papeis(
    cliente: ClienteAsgi, cabecalhos: dict[str, str]
) -> None:
    resposta = cliente.get("/v1/sellers", cabecalhos=cabecalhos)
    assert resposta.status == 200
    corpo = resposta.json()
    assert list(corpo) == ["itens"]
    assert [p["seller_id"] for p in corpo["itens"]] == ["loja_1", "loja_2"]
    assert corpo["itens"][0] == {
        "seller_id": "loja_1",
        "nome_exibicao": "Seller 001",
        "uf": "SP",
        "assinante_olist_plus": True,
    }
    contrato = carregar_contrato(CONTRATO_OPENAPI)
    for item in corpo["itens"]:
        assert erros_de_componente(contrato, "Persona", item) == []


def test_sellers_exige_identidade(cliente: ClienteAsgi) -> None:
    resposta = cliente.get("/v1/sellers")
    assert resposta.status == 401
    assert resposta.json()["codigo"] == "NAO_AUTENTICADO"
    assert resposta.json()["correlacao"] == resposta.cabecalhos["x-correlacao"]


def test_personas_da_fonte_podem_se_identificar_sem_sellers_demo(
    repo: RepositorioLogEmMemoria, configuracao: ConfiguracaoViva
) -> None:
    fontes = FontesDeContexto(
        PersonasEmMemoria([PersonaSeller("so_na_lista", "Seller 003", "MG", False)]),
        configuracao,
        lambda: DATA_REF,
        lambda: True,
    )
    cliente = montar_cliente(repo, fontes, sellers_demo=["outro"])
    assert (
        cliente.get("/v1/sellers", cabecalhos={"X-Demo-Usuario": "seller:so_na_lista"}).status
        == 200
    )
    assert cliente.get("/v1/sellers", cabecalhos={"X-Demo-Usuario": "seller:outro"}).status == 200
    assert cliente.get("/v1/sellers", cabecalhos={"X-Demo-Usuario": "seller:ninguem"}).status == 401


def test_persona_com_dado_fora_do_contrato_nao_chega_ao_painel(
    repo: RepositorioLogEmMemoria, configuracao: ConfiguracaoViva
) -> None:
    fontes = FontesDeContexto(
        PersonasEmMemoria([PersonaSeller("loja_1", "Seller 001", "ZZ", True)]),
        configuracao,
        lambda: DATA_REF,
        lambda: True,
    )
    resposta = montar_cliente(repo, fontes).get("/v1/sellers", cabecalhos=ADMIN)
    assert resposta.status == 500
    assert resposta.json()["codigo"] == "ERRO_INTERNO"
    assert "ZZ" not in resposta.corpo.decode()


def test_uf_do_modelo_e_a_do_esquema_card() -> None:
    comum = json.loads((RAIZ_CONTRATOS / "esquema_card" / "comum.json").read_text("utf-8"))
    do_contrato = set(comum["$defs"]["uf"]["enum"])
    padrao = Uf.__metadata__[0].pattern
    aceitas = {
        a + b
        for a, b in itertools.product(string.ascii_uppercase, repeat=2)
        if re.fullmatch(padrao, a + b)
    }
    assert aceitas == do_contrato


# ------------------------------------------------------------------- /v1/contexto


def test_contexto_do_proprio_seller(cliente: ClienteAsgi) -> None:
    resposta = cliente.get("/v1/contexto?seller_id=loja_1", cabecalhos=SELLER_1)
    assert resposta.status == 200
    corpo = resposta.json()
    assert corpo == {
        "seller_id": "loja_1",
        "data_referencia": "2018-08-20",
        "perfil_ativo": "simulado-padrao",
        "modo_simulado": True,
        "modo_autenticacao": "simulado",
        "agentes": [{"agente": a, "habilitado": True} for a in AGENTES],
    }
    contrato = carregar_contrato(CONTRATO_OPENAPI)
    assert erros_de_componente(contrato, "Contexto", corpo) == []


def test_contexto_traz_a_data_referencia_injetada_e_o_modo_simulado_atual(
    cliente: ClienteAsgi, estado: Estado
) -> None:
    estado.modo_simulado = False
    corpo = cliente.get("/v1/contexto?seller_id=loja_1", cabecalhos=SELLER_1).json()
    assert corpo["modo_simulado"] is False
    assert corpo["data_referencia"] == DATA_REF.isoformat()


def test_agente_desabilitado_aparece_e_a_recarga_quente_vale_na_proxima_chamada(
    cliente: ClienteAsgi, configuracao: ConfiguracaoViva
) -> None:
    doc = configuracao.vigente().conjunto().agentes["reativacao"]
    doc["habilitado"] = False
    configuracao.aplicar("reativacao", doc, "admin-demo")
    corpo = cliente.get("/v1/contexto?seller_id=loja_1", cabecalhos=SELLER_1).json()
    assert {a["agente"]: a["habilitado"] for a in corpo["agentes"]} == {
        "amigao": True,
        "reviews_alertas": True,
        "mercado": True,
        "reativacao": False,
    }


def test_seller_nao_le_o_contexto_de_outra_persona(
    cliente: ClienteAsgi, repo: RepositorioLogEmMemoria
) -> None:
    existente = cliente.get("/v1/contexto?seller_id=loja_2", cabecalhos=SELLER_1)
    inexistente = cliente.get("/v1/contexto?seller_id=nao_existe", cabecalhos=SELLER_1)
    for resposta in (existente, inexistente):
        assert resposta.status == 403
        assert resposta.json()["codigo"] == "ACESSO_NEGADO"
    # a mensagem não separa "existe" de "não existe"
    assert existente.json()["mensagem"] == inexistente.json()["mensagem"]
    negada = [e for e in repo.consultar() if e.evento == "api_erro"][-1]
    assert negada.detalhes["usuario_id"] == "seller:loja_1"
    assert negada.detalhes["papel"] == "seller"
    assert negada.detalhes["rota"] == "/v1/contexto"
    assert "loja_2" not in repr(negada)


def test_administrador_le_o_contexto_de_qualquer_persona(cliente: ClienteAsgi) -> None:
    resposta = cliente.get("/v1/contexto?seller_id=loja_2", cabecalhos=ADMIN)
    assert resposta.status == 200
    assert resposta.json()["seller_id"] == "loja_2"


def test_administrador_com_persona_desconhecida_recebe_404(cliente: ClienteAsgi) -> None:
    resposta = cliente.get("/v1/contexto?seller_id=nao_existe", cabecalhos=ADMIN)
    assert resposta.status == 404
    assert resposta.json()["codigo"] == "RECURSO_NAO_ENCONTRADO"
    assert "nao_existe" not in resposta.corpo.decode()


@pytest.mark.parametrize("consulta", ["", "?seller_id="], ids=["sem_parametro", "vazio"])
def test_seller_id_obrigatorio_e_nao_vazio(cliente: ClienteAsgi, consulta: str) -> None:
    resposta = cliente.get(f"/v1/contexto{consulta}", cabecalhos=ADMIN)
    assert resposta.status == 400
    assert resposta.json()["codigo"] == "REQUISICAO_INVALIDA"
    assert resposta.json()["detalhes"][0]["campo"] == "seller_id"


def test_contexto_exige_identidade(cliente: ClienteAsgi) -> None:
    resposta = cliente.get("/v1/contexto?seller_id=loja_1")
    assert resposta.status == 401
    assert resposta.json()["codigo"] == "NAO_AUTENTICADO"


def test_respostas_de_erro_seguem_o_esquema_de_erro(cliente: ClienteAsgi) -> None:
    for caminho, cabecalhos in [
        ("/v1/contexto?seller_id=loja_2", SELLER_1),
        ("/v1/contexto?seller_id=x", ADMIN),
        ("/v1/contexto", ADMIN),
        ("/v1/sellers", {}),
    ]:
        resposta = cliente.get(caminho, cabecalhos=cabecalhos)
        assert erros_de_esquema("erro.json", resposta.json()) == []


def test_sem_fontes_de_contexto_as_rotas_respondem_erro_interno(
    repo: RepositorioLogEmMemoria,
) -> None:
    cliente = montar_cliente(repo, None, sellers_demo=["loja_1"])
    for caminho in ("/v1/sellers", "/v1/contexto?seller_id=loja_1"):
        resposta = cliente.get(caminho, cabecalhos=SELLER_1)
        assert resposta.status == 500
        assert resposta.json()["codigo"] == "ERRO_INTERNO"
