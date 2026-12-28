"""Revisão de segurança e LGPD da Plataforma (tarefa 23.4; Req 44.9, 44.11, 32.4, 32.5, 21.5).

Sonda do RBAC na app montada pela raiz de composição (``app_do_ambiente`` em ``demo``), sobre a
Base_Carga pequena do Mercado. Para cada operação de ``contratos/openapi.yaml``, contra o
``x-papeis`` dela:

- sem identidade: 401 ``NAO_AUTENTICADO`` (salvo ``publico``);
- papel fora de ``x-papeis``: 403 ``ACESSO_NEGADO``;
- seller que pede o ``seller_id`` de outro seller, onde a operação tem esse parâmetro: 403.

Toda resposta, de qualquer status, é varrida atrás de padrão de chave de API e do valor de um
segredo plantado no ambiente (Property 44). Sem rede, sem credenciais e sem data atual: a
Data_Referencia vem da carga. Os parâmetros de caminho levam valores sintéticos.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from typing import Any

import pytest

from olist.api.app import CONTRATO_OPENAPI, carregar_contrato
from olist.composicao import app_do_ambiente
from tests.api.cliente_asgi import ClienteAsgi
from tests.api.test_app_do_ambiente import ambiente_mercado  # noqa: F401 (fixture)

pytestmark = pytest.mark.integracao

CONTRATO = carregar_contrato(CONTRATO_OPENAPI)
SELLER = "s2"
OUTRO_SELLER = "s3"
CABECALHOS: Mapping[str, Mapping[str, str]] = {
    "administrador": {"X-Demo-Usuario": "admin-demo"},
    "seller": {"X-Demo-Usuario": f"seller:{SELLER}"},
    "anonimo": {},
}
PSEUDO = "cp1_" + "0123456789abcdef" * 2
#: Valores plantados nas variáveis de segredo (um por variável, porque o sal do Grupo_Controle não
#: pode ser a PSEUDONIMO_CHAVE): nenhum pode aparecer em resposta.
SEGREDOS_PLANTADOS: Mapping[str, str] = {
    nome: f"plantado-23-4-{nome.lower()}-" + "Zq9" * 8
    for nome in ("PSEUDONIMO_CHAVE", "REATIVACAO_SALT", "OPENAI_API_KEY")
}
PADRAO_CHAVE = re.compile(
    r"sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY"
    r"|eyJ[\w-]{8,}\.[\w-]{8,}\."
)


def _parametro(param: Mapping[str, Any]) -> Mapping[str, Any]:
    while "$ref" in param:
        param = CONTRATO["components"]["parameters"][str(param["$ref"]).rsplit("/", 1)[-1]]
    return param


def _operacoes() -> Iterator[tuple[str, str, list[str], set[str]]]:
    for caminho, operacoes in CONTRATO["paths"].items():
        comuns = operacoes.get("parameters", [])
        for metodo, op in operacoes.items():
            if not isinstance(op, dict) or "responses" not in op:
                continue
            nomes = {_parametro(p).get("name") for p in [*comuns, *op.get("parameters", [])]}
            yield metodo.upper(), caminho, list(op.get("x-papeis") or []), {str(n) for n in nomes}


OPERACOES = sorted(_operacoes())


def _caminho_real(modelo: str) -> str:
    caminho = modelo.replace("{cliente_pseudo}", PSEUDO).replace("{agente}", "mercado")
    return re.sub(r"\{[^}]+\}", "x1", caminho)


@pytest.fixture
def cliente(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> ClienteAsgi:
    request.getfixturevalue("ambiente_mercado")
    for nome, valor in SEGREDOS_PLANTADOS.items():
        monkeypatch.setenv(nome, valor)
    return ClienteAsgi(app_do_ambiente([SELLER, OUTRO_SELLER]))


def _sem_segredo(corpo: bytes) -> None:
    texto = corpo.decode("utf-8", "replace")
    assert not [nome for nome, valor in SEGREDOS_PLANTADOS.items() if valor in texto]
    assert PADRAO_CHAVE.search(texto) is None


def test_o_contrato_tem_papeis_em_toda_operacao() -> None:
    sem_papel = [(m, c) for m, c, papeis, _ in OPERACOES if not papeis]
    assert OPERACOES and sem_papel == []


@pytest.mark.parametrize(("metodo", "modelo", "papeis", "params"), OPERACOES)
def test_cada_operacao_respeita_o_x_papeis(
    cliente: ClienteAsgi, metodo: str, modelo: str, papeis: list[str], params: set[str]
) -> None:
    caminho = _caminho_real(modelo)
    for quem, cabecalhos in CABECALHOS.items():
        resposta = cliente.requisitar(metodo, caminho, cabecalhos=cabecalhos, corpo=b"{}")
        _sem_segredo(resposta.corpo)
        if "publico" in papeis:
            assert resposta.status not in (401, 403), (quem, resposta.status)
        elif quem == "anonimo":
            assert resposta.status == 401, (quem, resposta.status)
            assert resposta.json()["codigo"] == "NAO_AUTENTICADO"
        elif quem not in papeis:
            assert resposta.status == 403, (quem, resposta.status)
            assert resposta.json()["codigo"] == "ACESSO_NEGADO"
        else:
            assert resposta.status not in (401, 403), (quem, resposta.status, resposta.corpo[:200])
            assert resposta.status < 500, (quem, resposta.status, resposta.corpo[:200])


ESCOPO_POR_SELLER = [o for o in OPERACOES if "seller_id" in o[3] and "seller" in o[2]]


def test_ha_operacoes_com_escopo_por_seller() -> None:
    assert len(ESCOPO_POR_SELLER) >= 8


@pytest.mark.parametrize(("metodo", "modelo", "papeis", "params"), ESCOPO_POR_SELLER)
def test_seller_nao_le_outro_seller(
    cliente: ClienteAsgi, metodo: str, modelo: str, papeis: list[str], params: set[str]
) -> None:
    caminho = f"{_caminho_real(modelo)}?seller_id={OUTRO_SELLER}"
    resposta = cliente.requisitar(metodo, caminho, cabecalhos=CABECALHOS["seller"])
    _sem_segredo(resposta.corpo)
    assert resposta.status == 403, (resposta.status, resposta.corpo[:200])
    assert resposta.json()["codigo"] == "ACESSO_NEGADO"
