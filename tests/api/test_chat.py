"""``POST /v1/agentes/{agente}/chat`` (tarefa 14.3; Req 39.2, 39.3, 39.6, 39.8, 39.9, 46.2, 47.12;
R-14). Sem rede, sem credenciais e sem data atual: Modo_Simulado, relógios e Data_Referencia
injetados. Cada status do contrato tem caso em ``tests/contrato/test_openapi.py``. Aqui ficam o
conteúdo do SSE, a validação por frase na rota, a desconexão, o keepalive e o log.
"""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Awaitable, Mapping
from dataclasses import dataclass, field
from typing import Any, TypeVar

from olist.agentes.comum.chat import FallbackOcorrido, RespostaChat
from olist.api.app import CONTRATO_OPENAPI, carregar_contrato, criar_app
from olist.composicao import montar_servico_chat
from olist.llm.adaptadores.simulado import AdaptadorSimulado
from olist.llm.gateway import ConfigLLM, GatewayLLM, RequisicaoLLM, RespostaLLM
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.agentes.test_chat import GatewayEspiao
from tests.api.apoio_amigao import (
    DATA_REFERENCIA,
    INSTANTE,
    SELLER,
    Montagem,
    configuracao_amigao,
    formulario,
    montar_amigao,
)
from tests.api.cliente_asgi import ClienteAsgi, Resposta
from tests.api.contratos import erros_de_componente
from tests.nucleo.apoio_acoes import AMIGAO, exemplo

T = TypeVar("T")
CONTRATO = carregar_contrato(CONTRATO_OPENAPI)
CAB_SELLER = {"X-Demo-Usuario": f"seller:{SELLER}"}
CAMINHO = "/v1/agentes/amigao/chat"
EMAIL = "fulano.de.tal@exemplo.com.br"
SEGREDO_DA_EXCECAO = "segredo-que-nao-pode-sair"


def rodar(corotina: Awaitable[T]) -> T:
    async def principal() -> T:
        resultado = await corotina
        restantes = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
        assert restantes == [], "nenhuma tarefa da aplicação pode sobreviver ao teste"
        return resultado

    return asyncio.run(principal())


def eventos_do(corpo: bytes) -> list[tuple[str, Any]]:
    """Eventos ``(tipo, dados)`` do corpo SSE. ``retry`` e ``keepalive`` ficam de fora."""
    achados: list[tuple[str, Any]] = []
    for quadro in corpo.decode("utf-8").split("\n\n"):
        linhas = [linha for linha in quadro.split("\n") if linha and not linha.startswith(":")]
        if not linhas or linhas[0].startswith("retry:"):
            continue
        tipo = linhas[0].removeprefix("event: ")
        dados = json.loads(linhas[1].removeprefix("data: ")) if len(linhas) > 1 else None
        achados.append((tipo, dados))
    return achados


@dataclass
class ChatFalso:
    """Chat que devolve uma resposta pronta, falha ou espera (para o keepalive e a queda)."""

    resposta: RespostaChat | None = None
    falha: Exception | None = None
    liberar: threading.Event | None = None
    iniciou: threading.Event = field(default_factory=threading.Event)
    mensagens: list[str] = field(default_factory=list)
    max_mensagem: int = 1000

    def responder(self, *, seller_id: str, mensagem: str, correlacao: str) -> RespostaChat:
        self.mensagens.append(mensagem)
        self.iniciou.set()
        if self.liberar is not None:
            assert self.liberar.wait(5.0), "o teste não liberou o cálculo"
        if self.falha is not None:
            raise self.falha
        assert self.resposta is not None
        return self.resposta


def resposta_pronta(**campos: Any) -> RespostaChat:
    base: dict[str, Any] = {
        "correlacao": "c-0001",
        "intencao": "explicar_frete",
        "frases": ("O frete pesa sobre o preço.",),
        "texto_final": "O frete pesa sobre o preço.",
    }
    return RespostaChat(**{**base, **campos})


class Ambiente:
    """Aplicação real com o chat do Amigão sobre o Card que a própria análise gerou."""

    def __init__(
        self,
        *,
        gateway: Any = None,
        servico_chat: Mapping[str, Any] | None = None,
        com_analise: bool = True,
        intervalo_keepalive_s: float = 60.0,
    ) -> None:
        self.viva = configuracao_amigao()
        self.montagem: Montagem = montar_amigao(viva=self.viva)
        if com_analise:
            card = self.montagem.servico.analisar(formulario(), correlacao="c-analise")
            assert card["estado"] == "analisado"
        self.repo_log = RepositorioLogEmMemoria()
        self.log = LogEstruturado(self.repo_log, relogio=lambda: INSTANTE)
        self.servico = (
            servico_chat
            if servico_chat is not None
            else montar_servico_chat(
                configuracao=self.viva,
                log=self.log,
                repositorio_cards=self.montagem.cards,
                gateway=gateway
                if gateway is not None
                else GatewayLLM({"simulado": AdaptadorSimulado()}),
                data_referencia=lambda: DATA_REFERENCIA,
            )
        )
        self.app = criar_app(
            ambiente="demo",
            auth_modo="simulado",
            log=self.log,
            sellers_demo=[SELLER],
            servico_amigao=self.montagem.servico,
            servico_chat=self.servico,
            configuracao=self.viva,
            intervalo_keepalive_s=intervalo_keepalive_s,
        )
        self.cliente = ClienteAsgi(self.app)

    def perguntar(self, mensagem: str) -> Resposta:
        """Abre o stream, lê até o fim e fecha. ``ClienteAsgi.post`` não serve: ele desconecta o
        cliente logo depois do corpo, e a resposta SSE para quando o cliente sai."""

        async def caso() -> Resposta:
            async with self.cliente.transmitir(
                CAMINHO,
                cabecalhos=CAB_SELLER,
                metodo="POST",
                json_corpo={"seller_id": SELLER, "mensagem": mensagem},
            ) as fluxo:
                corpo = await fluxo.ler_corpo_ate_o_fim()
                return Resposta(fluxo.status, fluxo.cabecalhos, corpo)

        return rodar(caso())

    def log_como_texto(self) -> str:
        return repr(self.repo_log.consultar())


# --------------------------------------------------------------------------- o stream
def test_o_stream_traz_deltas_e_o_fim_nos_schemas_do_contrato() -> None:
    resposta = Ambiente().perguntar("Por que o frete pesa no meu preço?")
    assert resposta.status == 200
    assert resposta.cabecalhos["content-type"] == "text/event-stream; charset=utf-8"
    assert resposta.cabecalhos["cache-control"] == "no-cache"
    assert resposta.cabecalhos["x-correlacao"].startswith("c-")
    assert resposta.corpo.startswith(b"retry: 3000\n\n")
    eventos = eventos_do(resposta.corpo)
    tipos = [t for t, _ in eventos]
    assert tipos[-1] == "chat.fim" and set(tipos[:-1]) == {"chat.delta"} and len(tipos) >= 2
    for tipo, dados in eventos:
        nome = "EventoChatDelta" if tipo == "chat.delta" else "EventoChatFim"
        assert erros_de_componente(CONTRATO, nome, dados) == []
        assert dados["correlacao"] == resposta.cabecalhos["x-correlacao"]
    fim = eventos[-1][1]
    assert fim["texto_final"] == " ".join(d["texto"] for t, d in eventos if t == "chat.delta")
    assert fim["substituido"] is False and fim["perfil"] == "simulado-padrao"
    assert [c["card_id"] for c in fim["cards"]] == ["card-amigao-0001"]


def test_so_a_ultima_analise_do_seller_vai_no_fim() -> None:
    ambiente = Ambiente()
    ambiente.montagem.servico.analisar(
        formulario(id_formulario="1c6c4c3e-1d2a-4f8b-9c3d-5e6f7a8b9c0d", preco=80),
        correlacao="c-analise-2",
    )
    fim = eventos_do(ambiente.perguntar("Explique o frete").corpo)[-1][1]
    assert [c["card_id"] for c in fim["cards"]] == ["card-amigao-0002"]


def test_sem_analise_o_chat_responde_com_texto_fixo_e_sem_card() -> None:
    corpo = Ambiente(com_analise=False).perguntar("Explique o frete").corpo
    fim = eventos_do(corpo)[-1][1]
    assert "Ainda não há uma análise" in fim["texto_final"]
    assert fim["cards"] == [] and fim["perfil"] is None and fim["substituido"] is False


def test_pedido_fora_de_escopo_nao_chama_o_modelo_e_indica_o_agente() -> None:
    """Req 39.4 e 39.5: pedido fora do escopo não chama o modelo e indica o agente certo."""
    gateway = GatewayEspiao()
    corpo = Ambiente(gateway=gateway).perguntar("Como estão minhas avaliações?").corpo
    assert gateway.requisicoes == []
    fim = eventos_do(corpo)[-1][1]
    assert "Reviews + Alertas" in fim["texto_final"] and fim["cards"] == []


def test_frase_reprovada_nao_sai_no_stream_e_o_fim_vem_substituido() -> None:
    saida = {"frases": ["O preço sugerido é R$ 89,90.", "Coloque o preço em R$ 120,00."]}
    resposta = Ambiente(gateway=GatewayEspiao(saida)).perguntar("Qual é o preço sugerido?")
    assert b"Coloque" not in resposta.corpo
    eventos = eventos_do(resposta.corpo)
    assert [t for t, _ in eventos] == ["chat.delta", "chat.fim"]
    assert eventos[0][1]["texto"] == "O preço sugerido é R$ 89,90."
    fim = eventos[1][1]
    assert fim["substituido"] is True
    assert (
        fim["texto_final"]
        == "Não consegui validar esta resposta. Os números calculados estão no Card abaixo."
    )
    assert erros_de_componente(CONTRATO, "EventoChatFim", fim) == []
    assert [c["card_id"] for c in fim["cards"]] == ["card-amigao-0001"]


def test_degradacao_da_ia_informa_a_indisponibilidade_e_traz_o_card() -> None:
    ambiente = Ambiente()
    ambiente.viva.aplicar(
        "global", {**ambiente.viva.vigente().conjunto().global_, "ia_habilitada": False}, "teste"
    )
    fim = eventos_do(ambiente.perguntar("Explique o frete").corpo)[-1][1]
    assert "A IA está indisponível agora." in fim["texto_final"]
    assert fim["cards"][0]["corpo"]["preco_alvo"] == "89.90"
    assert fim["substituido"] is False


def test_fallback_do_gateway_vira_evento_fallback_ocorrido_antes_dos_deltas() -> None:
    chat = ChatFalso(
        resposta_pronta(
            fallback=True,
            perfil="local-b",
            fallbacks=(
                FallbackOcorrido("local-a", "local-b", "timeout"),
                FallbackOcorrido("local-b", None, "erro"),
            ),
        )
    )
    eventos = eventos_do(
        Ambiente(servico_chat={"amigao": chat}).perguntar("Explique o frete").corpo
    )
    assert [t for t, _ in eventos] == [
        "fallback.ocorrido",
        "fallback.ocorrido",
        "chat.delta",
        "chat.fim",
    ]
    for _tipo, dados in eventos[:2]:
        assert erros_de_componente(CONTRATO, "EventoFallbackOcorrido", dados) == []
    assert eventos[1][1]["perfil_destino"] is None
    assert eventos[3][1]["fallback"] is True


def test_card_de_outro_seller_ou_fora_do_esquema_nao_sai_no_fim() -> None:
    alheio = {**exemplo(AMIGAO), "seller_id": "seller_999"}
    quebrado = {**exemplo(AMIGAO), "versao_esquema": "9.9"}
    bom = exemplo(AMIGAO) | {"seller_id": SELLER}
    chat = ChatFalso(resposta_pronta(cards=(alheio, quebrado, bom)))
    ambiente = Ambiente(servico_chat={"amigao": chat})
    fim = eventos_do(ambiente.perguntar("Explique o frete").corpo)[-1][1]
    assert [c["card_id"] for c in fim["cards"]] == [bom["card_id"]]
    motivos = [
        e.detalhes["motivo"]
        for e in ambiente.repo_log.consultar()
        if e.evento == "chat_card_descartado"
    ]
    assert sorted(motivos) == ["card_invalido", "seller_divergente"]


# --------------------------------------------------------------------------- PII e log
def test_pii_da_mensagem_nao_chega_ao_modelo_nem_ao_log_nem_a_resposta() -> None:
    gateway = GatewayEspiao({"frases": ["O frete pesa sobre o preço."]})
    ambiente = Ambiente(gateway=gateway)
    mensagem = f"Explique o frete. Meu e-mail é {EMAIL}"
    resposta = ambiente.perguntar(mensagem)
    assert resposta.status == 200
    requisicao = gateway.requisicoes[0]
    assert EMAIL not in repr(dict(requisicao.textos_terceiros))
    assert "<mascarado>" in requisicao.textos_terceiros["mensagem_do_seller"]
    assert EMAIL.encode() not in resposta.corpo
    assert EMAIL not in ambiente.log_como_texto()
    assert "Explique o frete" not in ambiente.log_como_texto()


def test_cada_mensagem_e_resposta_vao_ao_log_com_a_correlacao_da_requisicao() -> None:
    ambiente = Ambiente()
    resposta = ambiente.perguntar("Explique o frete")
    correlacao = resposta.cabecalhos["x-correlacao"]
    eventos = [e.evento for e in ambiente.repo_log.consultar() if e.correlacao == correlacao]
    assert eventos == ["chat_mensagem", "chat_resposta"]


def test_o_erro_da_requisicao_nao_repete_a_mensagem() -> None:
    ambiente = Ambiente()
    resposta = ambiente.cliente.post(
        CAMINHO,
        json_corpo={"seller_id": SELLER, "mensagem": EMAIL + "x" * 1001},
        cabecalhos=CAB_SELLER,
    )
    assert resposta.status == 400
    assert EMAIL.encode() not in resposta.corpo
    assert EMAIL not in ambiente.log_como_texto()


def test_corpo_acima_do_limite_da_configuracao_e_400() -> None:
    resposta = Ambiente().cliente.post(
        CAMINHO,
        corpo=b'{"seller_id": "seller_001", "mensagem": "' + b"a" * 20000 + b'"}',
        cabecalhos={**CAB_SELLER, "Content-Type": "application/json"},
    )
    assert resposta.status == 400
    assert resposta.json()["detalhes"][0]["motivo"] == "corpo_grande_demais"


# --------------------------------------------------------------------------- falha no stream
def test_falha_no_meio_do_stream_vira_evento_erro_sem_a_mensagem_da_excecao() -> None:
    chat = ChatFalso(falha=RuntimeError(SEGREDO_DA_EXCECAO))
    ambiente = Ambiente(servico_chat={"amigao": chat})
    resposta = ambiente.perguntar("Explique o frete")
    assert resposta.status == 200
    (tipo, dados), *resto = eventos_do(resposta.corpo)
    assert (tipo, resto) == ("erro", [])
    assert dados["codigo"] == "ERRO_INTERNO"
    assert SEGREDO_DA_EXCECAO.encode() not in resposta.corpo
    assert SEGREDO_DA_EXCECAO not in ambiente.log_como_texto()
    falhas = [e for e in ambiente.repo_log.consultar() if e.evento == "chat_falha"]
    assert falhas[0].detalhes["excecao"] == "RuntimeError"


def test_a_mensagem_vai_so_ao_agente_da_url() -> None:
    amigao, outro = ChatFalso(resposta_pronta()), ChatFalso(resposta_pronta())
    ambiente = Ambiente(servico_chat={"amigao": amigao, "mercado": outro})
    ambiente.perguntar("Explique o frete")
    assert amigao.mensagens == ["Explique o frete"] and outro.mensagens == []


# --------------------------------------------------------------------------- keepalive e queda
def test_keepalive_enquanto_a_resposta_e_calculada_e_fechamento_limpo() -> None:
    chat = ChatFalso(resposta_pronta(), liberar=threading.Event())
    ambiente = Ambiente(servico_chat={"amigao": chat}, intervalo_keepalive_s=0.01)

    async def caso() -> list[bytes]:
        blocos: list[bytes] = []
        async with ambiente.cliente.transmitir(
            CAMINHO,
            cabecalhos=CAB_SELLER,
            metodo="POST",
            json_corpo={"seller_id": SELLER, "mensagem": "Explique o frete"},
        ) as f:
            assert f.status == 200
            blocos.append(await f.ler_bloco())
            blocos.append(await f.ler_bloco())
            blocos.append(await f.ler_bloco())
            # O keepalive sai por tempo (10 ms) e, no Windows, pode vir antes de a thread do
            # cálculo começar. Espera o início sem bloquear o loop, em vez de supor que já começou.
            assert await asyncio.to_thread(chat.iniciou.wait, 5.0)
            chat.liberar.set()  # type: ignore[union-attr]
            resto = await f.ler_corpo_ate_o_fim()
            blocos.append(resto)
        return blocos

    blocos = rodar(caso())
    assert blocos[0] == b"retry: 3000\n\n"
    assert blocos[1] == blocos[2] == b": keepalive\n\n"
    assert b"event: chat.fim" in b"".join(blocos)


def test_desconexao_do_cliente_cancela_o_calculo_e_encerra_a_aplicacao() -> None:
    chat = ChatFalso(resposta_pronta(), liberar=threading.Event())
    ambiente = Ambiente(servico_chat={"amigao": chat}, intervalo_keepalive_s=0.01)

    async def caso() -> None:
        async with ambiente.cliente.transmitir(
            CAMINHO,
            cabecalhos=CAB_SELLER,
            metodo="POST",
            json_corpo={"seller_id": SELLER, "mensagem": "Explique o frete"},
        ) as f:
            assert await f.ler_bloco() == b"retry: 3000\n\n"
            assert await f.ler_bloco() == b": keepalive\n\n"
            await f.desconectar()
        # sair do bloco espera a aplicação terminar: sem tarefa pendente, o stream fechou

    try:
        rodar(caso())
    finally:
        chat.liberar.set()  # type: ignore[union-attr]


# --------------------------------------------------------------------------- Cadeia sem rede
class GatewayQueFalha:
    """Gateway que quebra: o chat não pode derrubar a aplicação (a falha vira evento ``erro``)."""

    def completar(self, req: RequisicaoLLM, config: ConfigLLM) -> RespostaLLM:
        raise RuntimeError(SEGREDO_DA_EXCECAO)


def test_excecao_do_gateway_vira_evento_erro() -> None:
    resposta = Ambiente(gateway=GatewayQueFalha()).perguntar("Explique o frete")
    assert eventos_do(resposta.corpo)[0][0] == "erro"
    assert SEGREDO_DA_EXCECAO.encode() not in resposta.corpo


def test_tipos_auxiliares_sao_os_do_contrato() -> None:
    assert set(CONTRATO["components"]["schemas"]) >= {
        "ChatRequisicao",
        "EventoChatDelta",
        "EventoChatFim",
        "EventoFallbackOcorrido",
    }
