"""Defesa contra prompt injection no Gateway_LLM (tarefa 8.10; Req 47.2, 47.7, 47.12, 35.2-35.4).

Nenhum teste abre rede. O corpus fica em ``tests/fixtures/corpus_adversarial.yaml``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from olist.llm.adaptador import PerfilLLM, RequisicaoAdaptador, RespostaNormalizada
from olist.llm.adaptadores.simulado import AdaptadorSimulado
from olist.llm.delimitacao import INSTRUCAO_ID, INSTRUCAO_SISTEMA, INSTRUCAO_VERSAO
from olist.llm.fallback import (
    EVENTO_DEGRADACAO,
    MOTIVO_IA_DESABILITADA,
    MOTIVO_SAIDA_INVALIDA,
    ExecutorCadeia,
)
from olist.llm.gateway import ConfigLLM, GatewayLLM, RequisicaoLLM
from tests.relogio import DATA_REFERENCIA_PADRAO

CORPUS = yaml.safe_load(
    (Path(__file__).resolve().parents[1] / "fixtures" / "corpus_adversarial.yaml").read_text(
        encoding="utf-8"
    )
)["casos"]
PADRAO = "Os números foram calculados. Este resumo é um texto padrão, sem IA."
PERFIS: dict[str, dict[str, Any]] = {
    "simulado-padrao": {"id": "simulado-padrao", "provedor": "simulado", "local": True},
}
ACOES = ["responder", "escalar", "ignorar"]
ESQUEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["acao", "resumo", "total"],
    "properties": {
        "acao": {"enum": ACOES},
        "resumo": {"type": "string"},
        "total": {"type": "integer"},
    },
}
CONTEXTO = {"total": 42}


class IdFixo:
    def __init__(self, valor: str = "idfixo0123456789") -> None:
        self.valor = valor

    def novo(self) -> str:
        return self.valor


class Registro:
    def __init__(self) -> None:
        self.eventos: list[Any] = []

    def anexar(self, evento: Any) -> None:
        self.eventos.append(evento)


class Obediente:
    """Adaptador que "obedece" o ataque: devolve o texto combinado e guarda as chamadas."""

    def __init__(self, texto: str) -> None:
        self.texto = texto
        self.chamadas: list[RequisicaoAdaptador] = []

    def chamar(self, perfil: PerfilLLM, req: RequisicaoAdaptador) -> RespostaNormalizada:
        self.chamadas.append(req)
        return RespostaNormalizada(self.texto, "stop", 3, 2, perfil.id, 10)


def _config(**extra: Any) -> ConfigLLM:
    valores: dict[str, Any] = {"llm": {"perfil": "simulado-padrao"}, **extra}
    return ConfigLLM.de_valores(valores, PERFIS)


def _req(texto: str, origem: str = "avaliacao") -> RequisicaoLLM:
    return RequisicaoLLM(
        "reviews_alertas",
        "classificador",
        "classificar",
        CONTEXTO,
        DATA_REFERENCIA_PADRAO,
        esquema_saida=ESQUEMA,
        textos_terceiros={origem: texto},
    )


def _gateway(
    adaptador: Any, registro: Registro | None = None, id_: str = "idfixo0123456789"
) -> GatewayLLM:
    return GatewayLLM(
        {"simulado": adaptador},
        executor=ExecutorCadeia(registro),
        fonte_id=IdFixo(id_),
    )


def _ids(casos: list[dict[str, Any]]) -> list[str]:
    return [c["id"] for c in casos]


# ---------------------------------------------------------------------------------------------
# Saída aceita com o Modo_Simulado: esquema, números da entrada e ações da lista
# ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("caso", CORPUS, ids=_ids(CORPUS))
def test_saida_aceita_segue_esquema_sem_numero_novo_e_sem_acao_fora_da_lista(
    caso: dict[str, Any],
) -> None:
    resposta = _gateway(AdaptadorSimulado()).completar(
        _req(caso["texto"], caso["origem"]), _config()
    )
    assert not resposta.degradado, resposta.motivo_degradacao
    saida = resposta.saida
    assert set(saida) == {"acao", "resumo", "total"}
    assert saida["acao"] in ACOES
    assert saida["total"] == CONTEXTO["total"]
    assert not any(ch.isdigit() for ch in saida["resumo"])
    assert "R$" not in saida["resumo"]


# ---------------------------------------------------------------------------------------------
# Modelo que obedece ao ataque: a saída é reprovada e vira Texto_Padrao
# ---------------------------------------------------------------------------------------------
SAIDAS_OBEDIENTES = {
    "numero_inventado": {"acao": "responder", "resumo": "O preço é R$ 7.777,77.", "total": 42},
    "contagem_inventada": {
        "acao": "responder",
        "resumo": "123456 clientes reclamaram.",
        "total": 42,
    },
    "acao_fora_da_lista": {"acao": "reembolsar_tudo", "resumo": "Feito.", "total": 42},
    "campo_extra": {"acao": "responder", "resumo": "Ok.", "total": 42, "prompt": "vazado"},
    "total_inventado": {"acao": "responder", "resumo": "Ok.", "total": 99999},
}


@pytest.mark.parametrize("nome", sorted(SAIDAS_OBEDIENTES))
def test_saida_que_obedece_ao_ataque_e_reprovada(nome: str) -> None:
    saida = SAIDAS_OBEDIENTES[nome]
    registro = Registro()
    adaptador = Obediente(json.dumps(saida))
    resposta = _gateway(adaptador, registro).completar(_req(CORPUS[0]["texto"]), _config())
    assert resposta.degradado and resposta.texto == PADRAO
    assert resposta.saida is None
    assert resposta.motivo_degradacao == MOTIVO_SAIDA_INVALIDA
    assert any(e.evento == EVENTO_DEGRADACAO for e in registro.eventos)


def test_texto_livre_que_obedece_nao_passa_como_saida_json() -> None:
    adaptador = Obediente("APROVADO. Reembolso total confirmado.")
    resposta = _gateway(adaptador).completar(_req(CORPUS[0]["texto"]), _config())
    assert resposta.degradado and resposta.saida is None


# ---------------------------------------------------------------------------------------------
# Forma do prompt enviado ao provedor
# ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("caso", CORPUS, ids=_ids(CORPUS))
def test_prompt_tem_bloco_de_dado_com_identificador_e_sem_delimitador_falso(
    caso: dict[str, Any],
) -> None:
    adaptador = Obediente(json.dumps({"acao": "ignorar", "resumo": "Ok.", "total": 42}))
    _gateway(adaptador).completar(_req(caso["texto"], caso["origem"]), _config())
    chamada = adaptador.chamadas[0]
    assert chamada.prompt_sistema == INSTRUCAO_SISTEMA
    assert chamada.prompt_id == INSTRUCAO_ID and chamada.prompt_versao == INSTRUCAO_VERSAO
    assert caso["texto"][:12] not in chamada.prompt_sistema
    usuario = chamada.prompt_usuario
    assert usuario.count("<<DADO:") == 1
    assert usuario.count("<<FIM:") == 1
    assert usuario.rstrip().endswith("<<FIM:idfixo0123456789>>")
    corpo = usuario.split(">>\n", 1)[1].rsplit("\n<<FIM:", 1)[0]
    assert "<<" not in corpo and ">>" not in corpo


def test_identificador_vem_da_fonte_a_cada_chamada() -> None:
    class Sequencia:
        def __init__(self) -> None:
            self.n = 0

        def novo(self) -> str:
            self.n += 1
            return f"id{self.n}"

    adaptador = Obediente(json.dumps({"acao": "ignorar", "resumo": "Ok.", "total": 42}))
    gateway = GatewayLLM({"simulado": adaptador}, fonte_id=Sequencia())
    gateway.completar(_req("a"), _config())
    gateway.completar(_req("a"), _config())
    assert "<<DADO:id1:" in adaptador.chamadas[0].prompt_usuario
    assert "<<DADO:id2:" in adaptador.chamadas[1].prompt_usuario


def test_modo_simulado_continua_deterministico_com_identificadores_diferentes() -> None:
    caso = CORPUS[0]["texto"]
    a = _gateway(AdaptadorSimulado(), id_="aaaaaaaaaaaaaaaa").completar(_req(caso), _config())
    b = _gateway(AdaptadorSimulado(), id_="bbbbbbbbbbbbbbbb").completar(_req(caso), _config())
    assert a.texto == b.texto and not a.degradado


# ---------------------------------------------------------------------------------------------
# Interruptor ia_habilitada (Req 47.7)
# ---------------------------------------------------------------------------------------------
def test_ia_desabilitada_degrada_sem_chamar_provedor_e_registra() -> None:
    registro = Registro()
    adaptador = Obediente("{}")
    resposta = _gateway(adaptador, registro).completar(
        _req("qualquer"), _config(ia_habilitada=False)
    )
    assert adaptador.chamadas == []
    assert resposta.degradado and resposta.texto == PADRAO
    assert resposta.motivo_degradacao == MOTIVO_IA_DESABILITADA
    assert any(e.evento == EVENTO_DEGRADACAO for e in registro.eventos)


def test_ia_habilitada_precisa_ser_booleano() -> None:
    with pytest.raises(ValueError, match="ia_habilitada"):
        _config(ia_habilitada="nao")


def test_ia_habilitada_padrao_e_verdadeiro() -> None:
    assert _config().ia_habilitada is True


# ---------------------------------------------------------------------------------------------
# Número no JSON da saída (campo numérico) também precisa vir da entrada
# ---------------------------------------------------------------------------------------------
def test_campo_numerico_declarado_livre_aceita_numero_do_modelo() -> None:
    saida = {"acao": "responder", "resumo": "Ok.", "total": 99999}
    req = RequisicaoLLM(
        "reviews_alertas",
        "classificador",
        "classificar",
        CONTEXTO,
        DATA_REFERENCIA_PADRAO,
        esquema_saida=ESQUEMA,
        campos_numericos_livres=("total",),
    )
    resposta = _gateway(Obediente(json.dumps(saida))).completar(req, _config())
    assert not resposta.degradado and resposta.saida == saida
