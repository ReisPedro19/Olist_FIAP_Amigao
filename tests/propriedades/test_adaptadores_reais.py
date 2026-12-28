"""Propriedades dos adaptadores reais com respostas gravadas (tarefa 23.1).

Properties 38 (normalização), 39 (Cadeia_Fallback com provedores reais) e 44 (segredos nunca
vazam), Req 31.1, 31.2, 31.6, 32.1, 32.4, 32.5, 33.2, 33.3, 33.7 e 33.9. Sem rede e sem
credenciais: o transporte devolve respostas geradas no formato documentado de cada provedor ou
gravadas em ``tests/fixtures/provedores_llm``. O profile do Hypothesis garante 100 exemplos ou mais.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import UTC, date
from typing import Any

from hypothesis import given
from hypothesis import strategies as st

from olist.composicao.llm import montar_adaptadores_llm, montar_gateway_llm
from olist.llm.adaptador import MOTIVOS_TERMINO, ErroProvedor, RespostaNormalizada
from olist.llm.adaptadores.transporte import FalhaTransporte, PedidoHTTP, RespostaHTTP
from olist.llm.cofre import CofreAmbiente
from olist.llm.fallback import EVENTO_DEGRADACAO, EVENTO_FALLBACK, ExecutorCadeia
from olist.llm.gateway import ConfigLLM, GatewayLLM, RequisicaoLLM
from olist.llm.registro_log import RegistroLogEstruturado, SequenciaIds
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.geradores.llm import SegredoGerado, segredos
from tests.geradores.provedores_llm import (
    RespostaValida,
    corpos_mutados,
    desfechos,
    provedores_reais,
    respostas_validas,
    valores_json,
)
from tests.llm.apoio_provedores import (
    AUTENTICACAO,
    PROVEDORES_REAIS,
    REDE_LIBERADA,
    adaptador,
    cenarios,
    gravacao,
    perfil_de,
    requisicao,
    resposta_http,
)
from tests.relogio import RelogioInjetado

# ==============================================================================================
# Property 38: normalização de respostas dos provedores
# ==============================================================================================


def _bytes(corpo: Any) -> bytes:
    return json.dumps(corpo, ensure_ascii=False).encode("utf-8")


# Feature: olist-ai-agents-marketplace, Property 38: Normalização de respostas dos provedores
@given(valida=respostas_validas)
def test_property_38_resposta_valida_de_cada_provedor_vira_o_formato_comum(
    valida: RespostaValida,
) -> None:
    instancia, _ = adaptador(valida.provedor, [RespostaHTTP(200, _bytes(valida.corpo))])
    perfil = perfil_de(valida.provedor)
    resposta = instancia.chamar(perfil, requisicao(valida.provedor))
    assert resposta == RespostaNormalizada(
        texto=valida.texto,
        motivo_termino=valida.motivo_termino,  # type: ignore[arg-type]
        tokens_entrada=valida.tokens_entrada,
        tokens_saida=valida.tokens_saida,
        perfil=perfil.id,
        latencia_ms=resposta.latencia_ms,
    )


def _motivo_esperado(status: int) -> str:
    if status == 429:
        return "limite_taxa"
    if status in (408, 504):
        return "timeout"
    if status in (401, 403):
        return "nao_autorizado"
    return "erro"


def _so_formato_comum_ou_erro_do_gateway(provedor: str, http: RespostaHTTP) -> None:
    instancia, _ = adaptador(provedor, [http])
    try:
        resposta = instancia.chamar(perfil_de(provedor), requisicao(provedor))
    except ErroProvedor as erro:
        assert erro.__context__ is None and erro.__cause__ is None
        if http.status != 200:
            assert erro.motivo == _motivo_esperado(http.status)
        else:
            assert erro.motivo == "erro"
        return
    assert isinstance(resposta, RespostaNormalizada)
    assert isinstance(resposta.texto, str)
    assert resposta.motivo_termino in MOTIVOS_TERMINO
    assert type(resposta.tokens_entrada) is int and resposta.tokens_entrada >= 0
    assert type(resposta.tokens_saida) is int and resposta.tokens_saida >= 0
    if http.status != 200:
        # Só o filtro de conteúdo do Azure (400 com ``content_filter``) vira resposta.
        assert (provedor, http.status, resposta.motivo_termino) == ("azure_openai", 400, "filtro")


# Feature: olist-ai-agents-marketplace, Property 38: Normalização de respostas dos provedores
@given(
    provedor=provedores_reais,
    status=st.one_of(st.just(200), st.integers(min_value=100, max_value=599)),
    corpo=st.one_of(valores_json.map(_bytes), st.binary(max_size=64)),
)
def test_property_38_resposta_fora_do_formato_vira_erro_do_gateway(
    provedor: str, status: int, corpo: bytes
) -> None:
    _so_formato_comum_ou_erro_do_gateway(provedor, RespostaHTTP(status, corpo))


# Feature: olist-ai-agents-marketplace, Property 38: Normalização de respostas dos provedores
@given(mutado=corpos_mutados())
def test_property_38_corpo_com_campo_ausente_ou_trocado_nunca_quebra_o_adaptador(
    mutado: tuple[str, Any],
) -> None:
    provedor, corpo = mutado
    _so_formato_comum_ou_erro_do_gateway(provedor, RespostaHTTP(200, _bytes(corpo)))


# ==============================================================================================
# Property 39: Cadeia_Fallback com os adaptadores reais
# ==============================================================================================


def _http_do_desfecho(provedor: str, desfecho: str) -> RespostaHTTP | BaseException:
    gravados = gravacao(provedor)["cenarios"]
    if desfecho == "timeout":
        return FalhaTransporte("timeout")
    nome = {
        "ok": "sucesso",
        "401": "nao_autorizado_401",
        "429": "limite_taxa_429",
        "500": "erro_interno_500",
        "503": "indisponivel_503",
        "malformado": "json_truncado",
        "filtro": "filtro_de_conteudo",
    }[desfecho]
    if desfecho == "filtro" and nome not in gravados:
        nome = next(
            n for n, c in gravados.items() if c["esperado"].get("motivo_termino") == "filtro"
        )
    return resposta_http(gravados[nome]["resposta"])


_MOTIVO_GATEWAY = {
    "filtro": "saida_invalida",
    "401": "nao_autorizado",
    "429": "limite_taxa",
    "500": "erro",
    "503": "erro",
    "timeout": "timeout",
    "malformado": "erro",
}


class _TransportePorHost:
    """Fila de respostas por URL: cada perfil da cadeia é de um provedor diferente."""

    def __init__(self, filas: dict[str, list[RespostaHTTP | BaseException]]) -> None:
        self.filas = filas
        self.pedidos: list[PedidoHTTP] = []

    def requisitar(self, pedido: PedidoHTTP) -> RespostaHTTP:
        self.pedidos.append(pedido)
        proxima = self.filas[pedido.url].pop(0)
        if isinstance(proxima, BaseException):
            raise proxima
        return proxima


def _ambiente(*provedores: str, valor: str = "valor-ficticio-Xq9Zk7") -> dict[str, str]:
    ambiente: dict[str, str] = {}
    for provedor in provedores:
        ref = gravacao(provedor)["perfil"].get("segredo_ref")
        if ref:
            ambiente[ref] = valor
    return ambiente


# Feature: olist-ai-agents-marketplace, Property 39: Cadeia_Fallback e degradação graciosa
@given(
    cadeia=st.lists(provedores_reais, min_size=1, max_size=4, unique=True).flatmap(
        lambda ps: st.tuples(
            st.just(ps),
            st.lists(st.tuples(desfechos, desfechos), min_size=len(ps), max_size=len(ps)),
        )
    )
)
def test_property_39_fallback_entre_provedores_reais(
    cadeia: tuple[list[str], list[tuple[str, str]]],
) -> None:
    provedores, bruto = cadeia
    # O Ollama não tem filtro de conteúdo: ali o desfecho "filtro" vira resposta malformada.
    roteiro = [
        tuple("malformado" if p == "ollama" and d == "filtro" else d for d in tentativas)
        for p, tentativas in zip(provedores, bruto, strict=True)
    ]
    filas = {
        gravacao(p)["requisicao"]["url"]: [_http_do_desfecho(p, d) for d in tentativas]
        for p, tentativas in zip(provedores, roteiro, strict=True)
    }
    transporte = _TransportePorHost(filas)
    gateway = montar_gateway_llm(
        **REDE_LIBERADA, cofre=CofreAmbiente(_ambiente(*provedores)), transporte=transporte
    )
    ids = [gravacao(p)["perfil"]["id"] for p in provedores]
    config = ConfigLLM.de_valores(
        {"llm": {"perfil": ids[0], "fallback": ids[1:], "retentativas": 1, "timeout_ms": 1500,
                 "timeout_total_ms": 600000}},
        {gravacao(p)["perfil"]["id"]: gravacao(p)["perfil"] for p in provedores},
    )  # fmt: skip
    req = RequisicaoLLM("amigao", "explicador_amigao", "explicar", {"n": 1}, date(2018, 8, 31))

    resposta = gateway.completar(req, config)

    # Modelo da cadeia: até 2 tentativas por perfil; filtro e 401 passam ao próximo sem
    # retentativa (o 401 é ``nao_autorizado``, tarefa 23.2).
    usado: str | None = None
    chamadas = 0
    motivos: list[str] = []
    for pid, tentativas in zip(ids, roteiro, strict=True):
        ultimo = ""
        for desfecho in tentativas:
            chamadas += 1
            ultimo = desfecho
            if desfecho in ("ok", "filtro", "401"):
                break
        if ultimo == "ok":
            usado = pid
            break
        motivos.append(_MOTIVO_GATEWAY[ultimo])

    assert resposta.perfil_usado == usado
    assert resposta.degradado is (usado is None)
    assert resposta.fallback is (usado is not None and usado != ids[0])
    assert len(transporte.pedidos) == chamadas
    trocas = [e.detalhes for e in resposta.eventos if e.evento == EVENTO_FALLBACK]
    assert [t["motivo"] for t in trocas] == motivos[: len(trocas)]
    if usado is None:
        (degradacao,) = [e for e in resposta.eventos if e.evento == EVENTO_DEGRADACAO]
        assert degradacao.detalhes["motivo"] == motivos[-1]
        assert degradacao.detalhes["origem"] == ids[-1]
    else:
        assert resposta.texto == "O preço sugerido segue o mercado."


# ==============================================================================================
# Property 44: segredos nunca vazam
# ==============================================================================================

_COM_SEGREDO = tuple(p for p in PROVEDORES_REAIS if AUTENTICACAO[p] is not None)


def _desfechos_de_segredo(provedor: str, valor: str) -> list[RespostaHTTP | BaseException]:
    gravados = [resposta_http(c["resposta"]) for p, n in cenarios() if p == provedor
                for c in [gravacao(p)["cenarios"][n]]]  # fmt: skip
    eco = _bytes(
        {"error": {"message": f"Incorrect API key provided: {valor}.", "code": "invalid_api_key"}}
    )
    return [
        *gravados,
        RespostaHTTP(401, eco),
        RespostaHTTP(200, b"{" + valor.encode()),
        FalhaTransporte("timeout"),
        FalhaTransporte("conexao"),
        RuntimeError(f"Authorization: Bearer {valor}"),
        ValueError(f"Invalid header value {valor!r}"),
    ]


def _dump(*partes: object) -> str:
    return "\n".join(
        p if isinstance(p, str) else json.dumps(p, default=str, ensure_ascii=False) for p in partes
    )


# Feature: olist-ai-agents-marketplace, Property 44: Segredos nunca vazam
@given(segredo=segredos, provedor=st.sampled_from(_COM_SEGREDO), indice=st.integers(0, 10**6))
def test_property_44_segredo_so_no_cabecalho_de_autenticacao(
    segredo: SegredoGerado, provedor: str, indice: int
) -> None:
    valor = segredo.valor
    desfechos_ = _desfechos_de_segredo(provedor, valor)
    desfecho = desfechos_[indice % len(desfechos_)]
    ambiente = _ambiente(provedor, valor=valor)
    instancia, transporte = adaptador(provedor, [desfecho], ambiente=ambiente)

    superficies: list[object] = []
    try:
        resposta = instancia.chamar(perfil_de(provedor), requisicao(provedor))
        superficies.append(repr(resposta))
    except ErroProvedor as erro:
        assert erro.__context__ is None and erro.__cause__ is None
        superficies += [str(erro), repr(erro), repr(erro.args), repr(vars(erro))]

    (pedido,) = transporte.pedidos
    nome, prefixo = AUTENTICACAO[provedor]  # type: ignore[misc]
    assert pedido.cabecalhos[nome] == f"{prefixo}{valor.strip()}"
    outros = {k: v for k, v in pedido.cabecalhos.items() if k != nome}
    superficies += [repr(pedido), pedido.url, pedido.corpo.decode("utf-8"), outros, repr(instancia)]
    assert valor not in _dump(*superficies)


# Feature: olist-ai-agents-marketplace, Property 44: Segredos nunca vazam
@given(
    segredo=segredos,
    provedor=st.sampled_from(_COM_SEGREDO),
    desfecho=st.sampled_from(("ok", "401", "429", "500", "timeout", "malformado")),
)
def test_property_44_segredo_fora_do_log_e_da_resposta_do_gateway(
    segredo: SegredoGerado, provedor: str, desfecho: str
) -> None:
    valor = segredo.valor
    perfil = gravacao(provedor)["perfil"]
    transporte = _TransportePorHost(
        {gravacao(provedor)["requisicao"]["url"]: [_http_do_desfecho(provedor, desfecho)] * 2}
    )
    relogio_log = RelogioInjetado()
    repositorio = RepositorioLogEmMemoria()
    registro = RegistroLogEstruturado(
        repositorio,
        relogio=lambda: relogio_log.agora().replace(tzinfo=UTC),
        proximo_id=SequenciaIds(),
    )
    cofre = CofreAmbiente(_ambiente(provedor, valor=valor))
    gateway = GatewayLLM(
        montar_adaptadores_llm(cofre=cofre, transporte=transporte),
        cofre=cofre,
        executor=ExecutorCadeia(registro),
        registro=registro,
    )
    config = ConfigLLM.de_valores(
        {"llm": {"perfil": perfil["id"], "retentativas": 1, "timeout_total_ms": 600000}},
        {perfil["id"]: perfil},
    )
    resposta = gateway.completar(
        RequisicaoLLM("amigao", "explicador_amigao", "explicar", {"n": 1}, date(2018, 8, 31)),
        config,
    )
    assert resposta.degradado is (desfecho != "ok")
    entradas = LogEstruturado(repositorio, relogio_log.agora).consultar()
    assert entradas
    assert valor not in _dump(
        [asdict(e) for e in entradas],
        [asdict(e) for e in resposta.eventos],
        repr(resposta),
        repr(config),
    )
