"""AdaptadorSimulado: determinismo, esquema e ausência de rede (Req 36.1, 36.2, 36.3, 36.6)."""

from __future__ import annotations

import json
import socket
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from olist.llm.adaptador import (
    AdaptadorLLM,
    ErroProvedor,
    PerfilLLM,
    RequisicaoAdaptador,
)
from olist.llm.adaptadores.simulado import AdaptadorSimulado, semente_da_requisicao
from olist.llm.esquema import erros_de_esquema
from olist.llm.gateway import ConfigLLM, GatewayLLM, RequisicaoLLM
from tests.relogio import DATA_REFERENCIA_PADRAO

CONTRATOS = Path(__file__).resolve().parents[2] / "contratos"
PERFIL = PerfilLLM(id="simulado-padrao", provedor="simulado", local=True)
SUBAGENTES_IA = (
    "amigao_s6_explicador_amigao",
    "reviews_alertas_s3_classificador",
    "reviews_alertas_s6_redator_review",
    "mercado_s4_explicador_mercado",
    "reativacao_s5_redator_mensagem",
)


def _ler(caminho: Path) -> dict[str, Any]:
    return json.loads(caminho.read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def _recursos() -> dict[str, dict[str, Any]]:
    docs = [_ler(c) for c in CONTRATOS.rglob("*.json") if "_exemplos_invalidos" not in c.parts]
    return {d["$id"]: d for d in docs if "$id" in d}


def _esquema(nome: str) -> dict[str, Any]:
    return _ler(CONTRATOS / "subagentes" / f"{nome}.json")


def _req(
    *,
    esquema: dict[str, Any] | None = None,
    tarefa: str = "explicar",
    entrada: str = '{"preco_alvo":89.9}',
    data: date = DATA_REFERENCIA_PADRAO,
    contexto: dict[str, Any] | None = None,
    **extra: Any,
) -> RequisicaoAdaptador:
    base = RequisicaoAdaptador(
        subagente_id="sub",
        tarefa=tarefa,  # type: ignore[arg-type]
        prompt_sistema="sistema",
        prompt_usuario="usuario",
        entrada=entrada,
        data_referencia=data,
        temperatura=0.2,
        max_tokens=400,
        timeout_ms=1500,
        esquema_saida=esquema,
        recursos_esquema=_recursos() if esquema else {},
        contexto=contexto or {},
    )
    return replace(base, **extra) if extra else base


def test_cumpre_a_interface_adaptador() -> None:
    assert isinstance(AdaptadorSimulado(), AdaptadorLLM)


def test_resposta_normalizada_do_perfil() -> None:
    resposta = AdaptadorSimulado().chamar(PERFIL, _req())
    assert resposta.perfil == "simulado-padrao"
    assert resposta.motivo_termino == "stop"
    assert resposta.texto
    assert resposta.tokens_entrada > 0
    assert resposta.tokens_saida > 0
    assert 0 <= resposta.latencia_ms < 100


@pytest.mark.parametrize("nome", SUBAGENTES_IA)
def test_saida_satisfaz_o_esquema_de_cada_subagente_ia(nome: str) -> None:
    esquema = _esquema(nome)
    resposta = AdaptadorSimulado().chamar(PERFIL, _req(esquema=esquema))
    assert resposta.motivo_termino == "stop"
    assert erros_de_esquema(json.loads(resposta.texto), esquema, _recursos()) == []


@pytest.mark.parametrize("nome", SUBAGENTES_IA)
def test_mesma_entrada_gera_a_mesma_saida(nome: str) -> None:
    esquema = _esquema(nome)
    adaptador = AdaptadorSimulado()
    primeira = adaptador.chamar(PERFIL, _req(esquema=esquema))
    segunda = AdaptadorSimulado().chamar(PERFIL, _req(esquema=esquema))
    assert primeira == segunda


def test_prompt_montado_nao_altera_a_saida() -> None:
    a = AdaptadorSimulado().chamar(PERFIL, _req(prompt_usuario="bloco-aaaa"))
    b = AdaptadorSimulado().chamar(PERFIL, _req(prompt_usuario="bloco-bbbb"))
    assert a == b


def _textos(n: int, **variacao: Any) -> set[str]:
    return {
        AdaptadorSimulado().chamar(PERFIL, _req(entrada=f"entrada-{i}", **variacao)).texto
        for i in range(n)
    }


def test_entradas_diferentes_variam_a_saida() -> None:
    assert len(_textos(20)) > 1


@pytest.mark.parametrize(
    "mudanca",
    [
        {"data": DATA_REFERENCIA_PADRAO + timedelta(days=1)},
        {"temperatura": 0.7},
        {"prompt_versao": 2},
        {"max_tokens": 399},
    ],
)
def test_configuracao_e_data_referencia_entram_no_hash(mudanca: dict[str, Any]) -> None:
    assert semente_da_requisicao(PERFIL, _req()) != semente_da_requisicao(PERFIL, _req(**mudanca))


def test_perfil_entra_no_hash() -> None:
    outro = replace(PERFIL, id="simulado-b")
    assert semente_da_requisicao(PERFIL, _req()) != semente_da_requisicao(outro, _req())


def test_nao_abre_rede(monkeypatch: pytest.MonkeyPatch) -> None:
    def proibido(*_a: object, **_k: object) -> None:
        raise AssertionError("o Modo_Simulado tentou abrir rede")

    monkeypatch.setattr(socket, "socket", proibido)
    monkeypatch.setattr(socket, "create_connection", proibido)
    monkeypatch.setattr(socket, "getaddrinfo", proibido)
    esquema = _esquema("amigao_s6_explicador_amigao")
    AdaptadorSimulado().chamar(PERFIL, _req(esquema=esquema))
    AdaptadorSimulado().chamar(PERFIL, _req())


def test_nao_le_a_data_atual(monkeypatch: pytest.MonkeyPatch) -> None:
    import time

    def proibido(*_a: object, **_k: object) -> float:
        raise AssertionError("o Modo_Simulado leu o relógio")

    monkeypatch.setattr(time, "time", proibido)
    AdaptadorSimulado().chamar(PERFIL, _req(esquema=_esquema("reviews_alertas_s3_classificador")))


def test_texto_sem_esquema_e_curto_e_sem_numeros() -> None:
    for tarefa in ("resumir", "classificar", "redigir", "explicar"):
        texto = AdaptadorSimulado().chamar(PERFIL, _req(tarefa=tarefa)).texto
        assert texto.count(".") <= 2
        assert not any(c.isdigit() for c in texto)


def test_nao_inventa_numero_em_campo_de_texto() -> None:
    esquema = _esquema("amigao_s6_explicador_amigao")
    saida = json.loads(AdaptadorSimulado().chamar(PERFIL, _req(esquema=esquema)).texto)
    textos = [*saida["frases"], *saida["bullets"]]
    assert not any(c.isdigit() for t in textos for c in t)


def test_numero_do_contexto_com_o_mesmo_nome_e_reaproveitado() -> None:
    esquema = _esquema("amigao_s6_explicador_amigao")
    contexto = {"preco_alvo": 89.9, "frete": 12.5}
    saida = json.loads(
        AdaptadorSimulado().chamar(PERFIL, _req(esquema=esquema, contexto=contexto)).texto
    )
    assert saida["card_resumo"]["preco_alvo"] == "89.9"
    assert saida["card_resumo"]["frete"] == "12.5"


def test_identificador_do_contexto_e_reaproveitado() -> None:
    esquema = _esquema("mercado_s4_explicador_mercado")
    saida = json.loads(
        AdaptadorSimulado()
        .chamar(PERFIL, _req(esquema=esquema, contexto={"oportunidade_id": "op-7"}))
        .texto
    )
    assert saida["oportunidade_id"] == "op-7"


def test_respeita_enum_const_e_limites_numericos() -> None:
    esquema = {
        "type": "object",
        "properties": {
            "tipo": {"const": "x"},
            "grau": {"enum": ["a", "b", "c"]},
            "nota": {"type": "number", "minimum": 0, "maximum": 1},
            "contagem": {"type": "integer", "minimum": 3, "maximum": 5},
            "ativo": {"type": "boolean"},
            "curto": {"type": "string", "maxLength": 20},
            "lista": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 1},
        },
        "required": ["tipo", "grau", "nota", "contagem", "ativo", "curto", "lista"],
        "additionalProperties": False,
    }
    saida = json.loads(AdaptadorSimulado().chamar(PERFIL, _req(esquema=esquema)).texto)
    assert erros_de_esquema(saida, esquema) == []
    assert len(saida["curto"]) <= 20


def test_esquema_impossivel_levanta_erro_de_provedor_sem_vazar_nada() -> None:
    esquema = {"type": "string", "pattern": "^[0-9]{40}$"}
    with pytest.raises(ErroProvedor) as erro:
        AdaptadorSimulado().chamar(PERFIL, _req(esquema=esquema, entrada="dado-sigiloso"))
    assert "dado-sigiloso" not in str(erro.value)
    assert erro.value.motivo == "erro"


def test_max_tokens_curto_trunca_e_marca_length() -> None:
    resposta = AdaptadorSimulado().chamar(PERFIL, _req(max_tokens=3))
    assert resposta.motivo_termino == "length"
    assert resposta.tokens_saida <= 3


def test_gateway_entrega_entrada_estavel_ao_adaptador() -> None:
    config = ConfigLLM.de_valores(
        {"llm": {"perfil": "simulado-padrao"}},
        {"simulado-padrao": {"id": "simulado-padrao", "provedor": "simulado", "local": True}},
    )
    gateway = GatewayLLM({"simulado": AdaptadorSimulado()})

    def pedir(contexto: dict[str, Any]) -> str:
        req = RequisicaoLLM("amigao", "s6", "explicar", contexto, DATA_REFERENCIA_PADRAO)
        return gateway.completar(req, config).texto

    assert pedir({"a": 1, "b": 2}) == pedir({"b": 2, "a": 1})
    assert len({pedir({"n": i}) for i in range(20)}) > 1
