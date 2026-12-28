"""Propriedades do teste de conexão de Perfil_LLM (tarefa 23.2).

Property 44 (segredos nunca vazam) e Property 39 (``nao_autorizado`` passa ao próximo perfil sem
retentativa), com Req 34.5 (chamada de verificação sem dado real), 34.6 (ativação impedida quando o
teste falha) e 32.1 (destino conferido contra SSRF). Sem rede e sem credenciais: o transporte é
falso e o resolvedor de DNS também. O profile do Hypothesis garante 100 exemplos ou mais.
"""

from __future__ import annotations

import ipaddress
import json
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from itertools import pairwise
from typing import Any

from hypothesis import given
from hypothesis import strategies as st

from olist.composicao.console_admin import montar_teste_conexao
from olist.composicao.llm import montar_gateway_llm
from olist.llm.adaptador import (
    AdaptadorLLM,
    PerfilLLM,
    RequisicaoAdaptador,
    RespostaNormalizada,
)
from olist.llm.adaptadores.transporte import (
    Destino,
    FalhaTransporte,
    PedidoHTTP,
    RespostaHTTP,
    Transporte,
    endereco_conferido,
    endereco_permitido,
)
from olist.llm.cofre import CofreAmbiente, CofreLLM
from olist.llm.fallback import EVENTO_DEGRADACAO, EVENTO_FALLBACK
from olist.llm.gateway import ConfigLLM, RequisicaoLLM
from olist.llm.teste_conexao import (
    MOTIVOS_TESTE,
    VerificadorConexao,
    requisicao_de_teste,
)
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.console_admin import ServicoConsoleAdmin
from olist.nucleo.configuracao.modelos import ErroConfiguracao
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from tests.geradores.llm import SegredoGerado, segredos
from tests.llm.apoio_provedores import (
    PROVEDORES_REAIS,
    REDE_LIBERADA,
    RelogioPasso,
    TransporteGravado,
    cenarios,
    gravacao,
    resposta_http,
)

# ==============================================================================================
# Property 44: o resultado do teste nunca traz o segredo
# ==============================================================================================

_COM_SEGREDO = tuple(p for p in PROVEDORES_REAIS if gravacao(p)["perfil"].get("segredo_ref"))


def _desfechos(valor: str) -> list[RespostaHTTP | BaseException]:
    gravados: list[RespostaHTTP | BaseException] = [
        resposta_http(gravacao(p)["cenarios"][n]["resposta"]) for p, n in cenarios()
    ]
    eco = json.dumps({"error": {"message": f"Incorrect API key provided: {valor}."}}).encode()
    return [
        *gravados,
        RespostaHTTP(401, eco),
        RespostaHTTP(403, eco),
        RespostaHTTP(200, eco),
        RespostaHTTP(200, b"{" + valor.encode()),
        FalhaTransporte("timeout"),
        FalhaTransporte("conexao"),
        FalhaTransporte("destino_recusado"),
        RuntimeError(f"Authorization: Bearer {valor}"),
        ValueError(f"Invalid header value {valor!r}"),
    ]


# Feature: olist-ai-agents-marketplace, Property 44: Segredos nunca vazam
@given(segredo=segredos, provedor=st.sampled_from(_COM_SEGREDO), indice=st.integers(0, 10**6))
def test_property_44_resultado_do_teste_nao_traz_o_segredo(
    segredo: SegredoGerado, provedor: str, indice: int
) -> None:
    valor = segredo.valor
    desfechos = _desfechos(valor)
    desfecho = desfechos[indice % len(desfechos)]
    ref = gravacao(provedor)["perfil"]["segredo_ref"]
    transporte = TransporteGravado([desfecho])
    testador = montar_teste_conexao(cofre=CofreAmbiente({ref: valor}), transporte=transporte)
    resultado = testador(gravacao(provedor)["perfil"])
    assert resultado.motivo is None or resultado.motivo in MOTIVOS_TESTE
    assert resultado.ok is (resultado.motivo is None)
    assert valor not in repr(resultado) and valor not in json.dumps(vars(resultado))
    # O segredo só viajou no cabeçalho de autenticação do único pedido.
    (pedido,) = transporte.pedidos
    assert valor.strip() in "".join(pedido.cabecalhos.values())
    assert valor not in pedido.url and valor not in pedido.corpo.decode("utf-8")


# ==============================================================================================
# Req 34.5: a chamada de verificação é constante e não leva dado real
# ==============================================================================================


@dataclass
class _Espiao:
    chamadas: list[tuple[PerfilLLM, RequisicaoAdaptador]] = field(default_factory=list)

    def chamar(self, perfil: PerfilLLM, req: RequisicaoAdaptador) -> RespostaNormalizada:
        self.chamadas.append((perfil, req))
        return RespostaNormalizada("ok", "stop", 1, 1, perfil.id, 0)


_textos = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789-", min_size=1, max_size=24)


@st.composite
def _perfis(draw: st.DrawFn) -> dict[str, Any]:
    base = dict(gravacao(draw(st.sampled_from(PROVEDORES_REAIS)))["perfil"])
    base["id"] = "p-" + draw(_textos)
    base["modelo"] = draw(_textos)
    if draw(st.booleans()):
        base["parametros"] = {
            "temperatura": draw(st.floats(0, 2)),
            "max_tokens": draw(st.integers(1, 4000)),
        }
    return base


# Feature: olist-ai-agents-marketplace, Req 34.5: chamada de verificação sem dados reais
@given(perfil=_perfis(), timeout_ms=st.integers(1, 30_000))
def test_req_34_5_chamada_de_verificacao_e_a_mesma_para_todo_perfil(
    perfil: dict[str, Any], timeout_ms: int
) -> None:
    espiao = _Espiao()

    def fabrica(_rede: Transporte) -> dict[str, AdaptadorLLM]:
        return {perfil["provedor"]: espiao}

    ambiente = {perfil["segredo_ref"]: "valor-ficticio-Xq9Zk7"} if perfil.get("segredo_ref") else {}
    verificador = VerificadorConexao(
        fabrica,
        transporte=TransporteGravado([]),
        cofre=CofreAmbiente(ambiente),
        timeout_ms=timeout_ms,
        relogio=RelogioPasso(passo_s=0.0),
    )
    resultado = verificador.testar(perfil)
    assert resultado.ok and resultado.motivo is None
    ((recebido, req),) = espiao.chamadas
    assert recebido.id == perfil["id"]
    assert req == requisicao_de_teste(timeout_ms)
    assert req.contexto == {} and req.esquema_saida is None
    assert perfil["id"] not in req.prompt_usuario + req.prompt_sistema + req.entrada


# ==============================================================================================
# Req 34.6: ativação impedida quando o teste falha
# ==============================================================================================

_DESFECHOS_OPENAI = tuple(gravacao("openai")["cenarios"])
_PERFIL = {
    "id": "openai-prop",
    "provedor": "openai",
    "modelo": "modelo-a-definir",
    "endpoint": "https://api.openai.com/v1",
    "segredo_ref": "OLIST_LLM_CHAVE_PROP",
    "local": False,
    "regiao_processamento": "sa-east-1",
}
_INSTANTE = datetime(2018, 8, 29, 12, tzinfo=UTC)


# Feature: olist-ai-agents-marketplace, Req 34.6: perfil com teste falho não é ativado
@given(desfechos=st.lists(st.sampled_from(_DESFECHOS_OPENAI), min_size=1, max_size=4))
def test_req_34_6_perfil_so_fica_ativo_com_teste_aprovado(desfechos: list[str]) -> None:
    transporte = TransporteGravado([])
    segredos_ = {"OLIST_LLM_CHAVE_PROP": "valor-ficticio-Xq9Zk7"}
    viva = ConfiguracaoViva(ServicoVersoes(RepositorioVersoesEmMemoria(), lambda: _INSTANTE))
    viva.iniciar(carregar_conjunto(), "carga-inicial")
    console = ServicoConsoleAdmin(
        viva,
        segredo_presente=CofreLLM(CofreAmbiente(segredos_)).presente,
        relogio=lambda: _INSTANTE,
        testador=montar_teste_conexao(cofre=CofreAmbiente(segredos_), transporte=transporte),
        exige_ripd=False,
    )
    console.criar(_PERFIL, "admin")
    for nome in desfechos:
        cenario = gravacao("openai")["cenarios"][nome]
        esperado_ok = cenario["esperado"].get("motivo_termino") in ("stop", "length")
        transporte.respostas[:] = [resposta_http(cenario["resposta"])]
        ativo_antes = console.perfil_ativo(_PERFIL["id"])
        recusado = False
        try:
            console.atualizar(_PERFIL["id"], {**_PERFIL, "ativo": True}, "admin")
        except ErroConfiguracao as erro:
            recusado = True
            assert [v.motivo for v in erro.violacoes] == ["teste_conexao_falhou"]
        if ativo_antes:
            # Já ativo: reativar não testa de novo (ADM-P6). Desativa para o próximo passo.
            assert not recusado and len(transporte.respostas) == 1
            console.atualizar(_PERFIL["id"], {**_PERFIL, "ativo": False}, "admin")
            continue
        assert transporte.respostas == [], "a ativação testou o perfil na hora"
        assert recusado is not esperado_ok
        assert console.perfil_ativo(_PERFIL["id"]) is esperado_ok
        ultimo = console.obter(_PERFIL["id"]).ultimo_teste
        assert ultimo is not None and ultimo.ok is esperado_ok
        assert ultimo.motivo is None or ultimo.motivo in MOTIVOS_TESTE


# ==============================================================================================
# Req 32.1 e T-09: destino conferido contra SSRF
# ==============================================================================================

_REDES_PROIBIDAS = (
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "127.0.0.0/8",
    "169.254.0.0/16",
    "100.64.0.0/10",
    "0.0.0.0/8",
    "224.0.0.0/4",
    "fc00::/7",
    "fe80::/10",
    "::1/128",
)


def _no_ipv6(ip: ipaddress.IPv4Address, forma: str) -> str:
    """O mesmo IPv4 embutido num IPv6 (``::ffff:``, 6to4 ou NAT64)."""
    n = int(ip)
    if forma == "mapeado":
        return str(ipaddress.IPv6Address((0xFFFF << 32) | n))
    if forma == "6to4":
        return str(ipaddress.IPv6Address((0x2002 << 112) | (n << 80) | 1))
    return str(ipaddress.IPv6Address((0x64FF9B << 96) | n))


_ipv4_proibidos = st.sampled_from(_REDES_PROIBIDAS[:8]).flatmap(
    lambda rede: st.ip_addresses(network=rede)
)
_proibidos = st.one_of(
    st.sampled_from(_REDES_PROIBIDAS).flatmap(lambda rede: st.ip_addresses(network=rede)).map(str),
    st.tuples(_ipv4_proibidos, st.sampled_from(("mapeado", "6to4", "nat64"))).map(
        lambda par: _no_ipv6(*par)  # type: ignore[arg-type]
    ),
)
_publicos = st.ip_addresses(v=4).filter(lambda ip: ip.is_global and not ip.is_multicast).map(str)


# Feature: olist-ai-agents-marketplace, Req 32.1: destino do perfil não local só em IP público
@given(
    proibido=_proibidos,
    publicos=st.lists(_publicos, max_size=3),
    posicao=st.integers(0, 3),
)
def test_req_32_1_um_endereco_interno_entre_os_resolvidos_recusa_o_destino(
    proibido: str, publicos: list[str], posicao: int
) -> None:
    enderecos = list(publicos)
    enderecos.insert(posicao % (len(enderecos) + 1), proibido)
    assert not endereco_permitido(proibido, local=False)
    destino = Destino(True, "llm.exemplo.com", None, "/v1")
    try:
        endereco_conferido(destino, local=False, resolvedor=lambda _h, _p: enderecos)
    except FalhaTransporte as falha:
        assert falha.motivo == "destino_recusado"
    else:
        raise AssertionError("destino interno aceito")


# Feature: olist-ai-agents-marketplace, Req 32.1: destino do perfil não local só em IP público
@given(publicos=st.lists(_publicos, min_size=1, max_size=4))
def test_req_32_1_destino_publico_conecta_no_primeiro_endereco(publicos: list[str]) -> None:
    destino = Destino(True, "llm.exemplo.com", None, "/v1")
    assert (
        endereco_conferido(destino, local=False, resolvedor=lambda _h, _p: publicos)
        == (publicos[0])
    )


# Feature: olist-ai-agents-marketplace, Req 35.5: Perfil_Local só fala com loopback
@given(endereco=st.ip_addresses().map(str))
def test_req_35_5_perfil_local_so_aceita_loopback(endereco: str) -> None:
    ip = ipaddress.ip_address(endereco)
    mapeado = ip.ipv4_mapped if isinstance(ip, ipaddress.IPv6Address) else None
    assert endereco_permitido(endereco, local=True) is (mapeado or ip).is_loopback
    if endereco_permitido(endereco, local=False):
        assert ip.is_global and not ip.is_loopback


# ==============================================================================================
# Property 39: nao_autorizado passa ao próximo perfil sem retentativa
# ==============================================================================================


class _PorUrl:
    def __init__(self, filas: dict[str, list[RespostaHTTP]]) -> None:
        self.filas = filas
        self.pedidos: list[PedidoHTTP] = []

    def requisitar(self, pedido: PedidoHTTP) -> RespostaHTTP:
        self.pedidos.append(pedido)
        return self.filas[pedido.url].pop(0)


_NAO_AUTORIZADO = ("nao_autorizado_401", "proibido_403")


# Feature: olist-ai-agents-marketplace, Property 39: Cadeia_Fallback e degradação graciosa
@given(
    provedores=st.lists(st.sampled_from(PROVEDORES_REAIS), min_size=1, max_size=4, unique=True),
    recusas=st.lists(st.sampled_from(_NAO_AUTORIZADO), min_size=4, max_size=4),
    ultimo_ok=st.booleans(),
    retentativas=st.integers(0, 3),
)
def test_property_39_credencial_recusada_vai_ao_proximo_perfil_sem_retentativa(
    provedores: list[str], recusas: list[str], ultimo_ok: bool, retentativas: int
) -> None:
    filas: dict[str, list[RespostaHTTP]] = {}
    for i, p in enumerate(provedores):
        nome = "sucesso" if ultimo_ok and i == len(provedores) - 1 else recusas[i]
        filas[gravacao(p)["requisicao"]["url"]] = [
            resposta_http(gravacao(p)["cenarios"][nome]["resposta"])
        ] * (retentativas + 1)
    transporte = _PorUrl(filas)
    ambiente = {
        ref: "valor-ficticio-Xq9Zk7"
        for p in provedores
        if (ref := gravacao(p)["perfil"].get("segredo_ref"))
    }
    gateway = montar_gateway_llm(
        **REDE_LIBERADA, cofre=CofreAmbiente(ambiente), transporte=transporte
    )
    ids = [gravacao(p)["perfil"]["id"] for p in provedores]
    config = ConfigLLM.de_valores(
        {"llm": {"perfil": ids[0], "fallback": ids[1:], "retentativas": retentativas,
                 "timeout_ms": 1500, "timeout_total_ms": 600000}},
        {gravacao(p)["perfil"]["id"]: gravacao(p)["perfil"] for p in provedores},
    )  # fmt: skip
    req = RequisicaoLLM("amigao", "explicador_amigao", "explicar", {"n": 1}, date(2018, 8, 31))
    resposta = gateway.completar(req, config)
    assert len(transporte.pedidos) == len(provedores), "uma chamada por perfil, sem retentativa"
    trocas = [e.detalhes for e in resposta.eventos if e.evento == EVENTO_FALLBACK]
    assert [t["motivo"] for t in trocas] == ["nao_autorizado"] * len(trocas)
    assert [(t["origem"], t["destino"]) for t in trocas] == list(pairwise(ids))
    if ultimo_ok:
        assert resposta.perfil_usado == ids[-1] and not resposta.degradado
    else:
        (degradacao,) = [e for e in resposta.eventos if e.evento == EVENTO_DEGRADACAO]
        assert degradacao.detalhes["motivo"] == "nao_autorizado"
        assert resposta.degradado
