"""Teste de contrato da API contra o OpenAPI e o Esquema_Card 1.1 (tarefa 10.8; Req 46.11, 46.4).

Cada operação já implementada é exercitada pela aplicação real em Modo_Simulado, sem rede, sem
credenciais e com relógio injetado. Para cada status que o ``contratos/openapi.yaml`` declara, o
teste confere:

- o status e o tipo de conteúdo declarados;
- o corpo contra o schema da resposta (``components/schemas`` e ``$ref`` de arquivo, entre eles o
  Esquema_Card 1.1 em ``esquema_card/card.json``);
- os erros contra ``contratos/erro.json``, com o código esperado e a correlação do cabeçalho;
- os cabeçalhos declarados na resposta (``Retry-After`` do 429).

**Cobertura declarada.** Toda operação do OpenAPI está em ``CASOS`` (implementada) ou em
``PENDENTES`` (ainda sem rota). Três guardas mantêm as duas listas honestas:

1. operação que sumiu do OpenAPI e continua em ``PENDENTES`` reprova o teste;
2. operação com rota na aplicação e sem caso em ``CASOS`` reprova (saiu da lista sem cobertura), e
   o mesmo vale para a rota que continua em ``PENDENTES``;
3. status declarado que nenhum caso exercita e que não consta em ``NAO_EXERCITAVEIS`` (com o
   motivo) reprova.

**SSE.** ``GET /v1/stream/eventos`` tem os cabeçalhos, o ``retry`` e o ``: keepalive`` do contrato
conferidos, e cada evento de ``x-eventos-sse`` é validado contra o schema que o contrato aponta. O
``card.atualizado`` traz o Card inteiro, validado contra o Esquema_Card 1.1.

``GET /v1/openapi.json`` entrega o contrato versionado, sem identidade.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import re
from collections.abc import Awaitable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from typing import Any, Final, TypeVar

import pytest
import yaml
from fastapi import FastAPI

from olist.api.app import CONTRATO_OPENAPI, carregar_contrato, criar_app
from olist.api.erros import CodigoErro
from olist.api.montador_card import violacoes_do_card
from olist.api.rotas.acoes import PublicadorCardSse
from olist.api.rotas.categorias import CatalogoCategorias
from olist.api.rotas.contexto import FontesDeContexto, PersonaSeller
from olist.api.rotas.stream import EventoSse
from olist.composicao import montar_servico_chat
from olist.llm.adaptadores.simulado import AdaptadorSimulado
from olist.llm.gateway import GatewayLLM
from olist.nucleo.cards import ServicoCards
from olist.nucleo.configuracao.console_admin import ServicoConsoleAdmin
from olist.nucleo.configuracao.parametros import PARAMETROS_CALIBRAVEIS
from olist.nucleo.rascunhos import ServicoRascunhos
from olist.observabilidade.log_estruturado import (
    Autoria,
    LogEstruturado,
    RegistroAutoria,
    RepositorioLogEmMemoria,
)
from tests.api.ambiente_acoes import conferir_erro_padronizado
from tests.api.apoio_amigao import FonteFalsa, configuracao_amigao, formulario, montar_amigao
from tests.api.apoio_configuracao import RelogioMonotonico, configuracao_viva, global_com
from tests.api.apoio_indicadores import servico_de_contrato as servico_indicadores_de_contrato
from tests.api.apoio_log import fila_de_exemplo
from tests.api.apoio_mercado import servico_de_contrato
from tests.api.apoio_metricas import servico_de_contrato as servico_metricas_de_contrato
from tests.api.apoio_pdca import servico_de_contrato as servico_pdca_de_contrato
from tests.api.apoio_reativacao import controle as pseudo_controle
from tests.api.apoio_reativacao import servico_de_contrato as servico_reativacao_de_contrato
from tests.api.apoio_reativacao import tratamento as pseudo_tratamento
from tests.api.cliente_asgi import ClienteAsgi, Resposta
from tests.api.contratos import erros_de_esquema, erros_de_schema_openapi
from tests.api.fonte_eventos_falsa import FonteEventosFalsa
from tests.nucleo.apoio_acoes import (
    AMIGAO,
    MERCADO,
    REVIEW,
    REVIEW_ESCALADO,
    TEXTO_BOM,
    UUIDS,
    exemplo,
    montar,
)
from tests.nucleo.apoio_casos import servico_casos_de_exemplo
from tests.nucleo.apoio_rascunhos import RedatorFalso, efeitos_de_rascunho, localizador

T = TypeVar("T")

CONTRATO: Final[dict[str, Any]] = carregar_contrato(CONTRATO_OPENAPI)
METODOS_HTTP: Final = ("get", "post", "put", "patch", "delete")

SELLER: Final = "seller_001"
OUTRO_SELLER: Final = "seller_002"
CAB_SELLER: Final = {"X-Demo-Usuario": f"seller:{SELLER}"}
CAB_OUTRO: Final = {"X-Demo-Usuario": f"seller:{OUTRO_SELLER}"}
CAB_ADMIN: Final = {"X-Demo-Usuario": "admin-demo"}
ATOR: Final = {"usuario_id": f"seller:{SELLER}", "papel": "seller"}
PSEUDO: Final = "cp1_" + "9f2c4b7a1d3e5f60a8b9c0d1e2f30415"
DATA_REFERENCIA: Final = date(2018, 8, 20)
EMAIL: Final = "fulano@exemplo.com"


# --------------------------------------------------------------------------- o contrato
@dataclass(frozen=True)
class Operacao:
    """Uma operação de ``paths`` do OpenAPI, com as respostas já resolvidas."""

    id: str
    metodo: str
    modelo: str
    definicao: Mapping[str, Any]

    @property
    def rota(self) -> tuple[str, str]:
        return (self.metodo, self.modelo)

    @property
    def respostas(self) -> dict[int, Mapping[str, Any]]:
        return {
            int(status): _resolver(resposta)
            for status, resposta in self.definicao["responses"].items()
        }

    @property
    def schema_do_corpo(self) -> Any:
        """Schema JSON do corpo da requisição, ou ``None`` se a operação não recebe corpo."""
        corpo = self.definicao.get("requestBody")
        return corpo["content"]["application/json"]["schema"] if corpo else None

    def aceita_caminho(self, caminho: str) -> bool:
        """O caminho concreto da requisição é uma instância do modelo desta operação."""
        padrao = re.sub(r"\\\{[^}]+\\\}", "[^/]+", re.escape(self.modelo))
        return re.fullmatch(padrao, caminho.split("?", 1)[0]) is not None


def _resolver(objeto: Mapping[str, Any]) -> Mapping[str, Any]:
    """Segue um ``$ref`` interno de ``components/responses``."""
    ref = objeto.get("$ref")
    if ref is None:
        return objeto
    prefixo = "#/components/responses/"
    assert ref.startswith(prefixo), ref
    resolvida: Mapping[str, Any] = CONTRATO["components"]["responses"][ref.removeprefix(prefixo)]
    return resolvida


def _operacoes_do_contrato() -> dict[str, Operacao]:
    operacoes: dict[str, Operacao] = {}
    for modelo, item in CONTRATO["paths"].items():
        for metodo in METODOS_HTTP:
            if metodo in item:
                definicao = item[metodo]
                operacoes[definicao["operationId"]] = Operacao(
                    definicao["operationId"], metodo.upper(), modelo, definicao
                )
    return operacoes


OPERACOES: Final = _operacoes_do_contrato()
ROTAS_DO_CONTRATO: Final = frozenset(o.rota for o in OPERACOES.values())

#: Operações do OpenAPI que ainda não têm rota na aplicação. Quando uma tarefa implementar a rota,
#: ela tira a operação desta lista e acrescenta os casos de ``CASOS``. O teste de cobertura falha
#: nos dois sentidos: rota implementada que ficou aqui, e rota implementada sem caso.
PENDENTES: Final = frozenset({})

#: Status que o OpenAPI declara numa operação implementada e que a rota não produz, com o motivo.
#: Só entra aqui o que não pode acontecer. Um status alcançável precisa de caso em ``CASOS``.
NAO_EXERCITAVEIS: Final[Mapping[str, Mapping[int, str]]] = {
    "listar_sellers": {
        400: "a rota não tem parâmetro nem corpo, então não há o que recusar por forma",
    },
    "obter_sessao": {
        500: "a rota só devolve a identidade já resolvida e não depende de serviço injetado",
    },
    "obter_card": {
        403: (
            "o seller autenticado sempre tem seller_id e o Administrador lê qualquer Card. Card de "
            "outro seller dá 404, igual a Card inexistente, para não revelar quais Cards existem"
        ),
    },
    "gerar_analise_amigao": {
        404: "a rota não busca recurso por id: o seller vem do corpo e o 403 cobre o alheio",
    },
    "obter_caso_review": {
        403: (
            "o seller autenticado sempre tem seller_id e o Administrador lê qualquer caso. Caso de "
            "outro seller dá 404, igual a caso inexistente, para não revelar quais casos existem"
        ),
    },
    "consultar_log": {
        500: (
            "o Log_Estruturado é argumento obrigatório de criar_app. A falha do repositório vira "
            "500 ERRO_INTERNO no CorrelacaoMiddleware, coberta em tests/api/test_log.py"
        ),
    },
    "registrar_acao": {
        404: (
            "Card inexistente e Card de outro seller dão o mesmo 403 ACESSO_NEGADO, de propósito, "
            "para a resposta não revelar quais Cards existem (decisão da tarefa 10.5)"
        ),
    },
}


# --------------------------------------------------------------------------- cenário
class PersonasEmMemoria:
    def listar(self) -> list[PersonaSeller]:
        return [
            PersonaSeller(SELLER, "Seller 001", "SP", True),
            PersonaSeller(OUTRO_SELLER, "Seller 002", "RJ", False),
        ]


@dataclass(frozen=True)
class EliminacaoFalsa:
    """Resultado do serviço de eliminação (a porta da tarefa 9.7), com contagens fixas."""

    data_referencia: date
    anonimizados: Mapping[str, int]
    total: int


# O contrato (1.1.1) torna as cinco tabelas opcionais: a resposta cita só as que existem.
def eliminacao_falsa(*, cliente_pseudo: str, ator: str, correlacao: str) -> EliminacaoFalsa:
    contagens = {
        "caso_review": 2,
        "grupo_reativacao": 1,
        "opt_out": 1,
        "feedback": 3,
        "log_estruturado": 14,
    }
    return EliminacaoFalsa(DATA_REFERENCIA, contagens, sum(contagens.values()))


DEPENDENCIAS: Final = (
    "fontes_contexto",
    "fonte_eventos",
    "servico_acoes",
    "configuracao",
    "console_admin",
    "servico_eliminacao",
    "servico_amigao",
    "servico_chat",
    "servico_rascunhos",
    "servico_casos",
    "servico_mercado",
    "servico_reativacao",
    "servico_metricas",
    "servico_indicadores",
    "fila_analise_humana",
    "servico_cards",
    "catalogo_categorias",
    "servico_pdca",
)


class Cenario:
    """Aplicação real em Modo_Simulado, com todas as dependências ou sem algumas delas.

    ``sem`` tira dependências de ``criar_app`` (a rota correspondente responde 500). ``limite`` é
    o ``rate_limit`` da Configuracao_Global, com relógio de intervalos parado: a janela nunca
    avança, então o excedente dá 429 sem espera real. ``card_invalido`` faz o validador de Card do
    Serviço de Ações reprovar o Card novo (500 ``CARD_INVALIDO``).
    """

    def __init__(
        self,
        *,
        sem: tuple[str, ...] = (),
        limite: int | None = None,
        card_invalido: bool = False,
        amigao_desabilitado: bool = False,
        amigao_falha_sql: bool = False,
        rascunho_s7_reprova: bool = False,
        rascunho_s6_degradado: bool = False,
        rascunho_corrida: bool = False,
        mercado_desabilitado: bool = False,
        mercado_sem_relatorio: bool = False,
        reativacao_desabilitada: bool = False,
        chat_sem: tuple[str, ...] = (),
        com_log_do_seller: bool = False,
    ) -> None:
        assert set(sem) <= set(DEPENDENCIAS), sem
        self.fonte = FonteEventosFalsa()
        self.repo_log = RepositorioLogEmMemoria()
        self.viva = (
            configuracao_amigao(habilitado=False)
            if amigao_desabilitado
            else configuracao_viva(limite=limite)
        )
        publicador = PublicadorCardSse(self.fonte)
        redator = RedatorFalso(
            resposta="Fale conosco em fulano@exemplo.com." if rascunho_s7_reprova else TEXTO_BOM,
            degradar="sem_perfil_local" if rascunho_s6_degradado else None,
        )
        efeitos = efeitos_de_rascunho(
            redator,
            LogEstruturado(self.repo_log, relogio=lambda: datetime(2018, 8, 20, tzinfo=UTC)),
        )
        if card_invalido:
            reprovar = lambda _card: [{"campo": "corpo", "motivo": "incoerente"}]  # noqa: E731
            self.montagem = montar(
                publicador_externo=publicador, validar_card=reprovar, efeitos=efeitos
            )
        else:
            self.montagem = montar(publicador_externo=publicador, efeitos=efeitos)
        fonte_amigao = FonteFalsa()
        if amigao_falha_sql:
            fonte_amigao.falhas["amigao_benchmark"] = RuntimeError("falha de SQL")
        self.montagem_amigao = montar_amigao(
            fonte=fonte_amigao, viva=configuracao_amigao(habilitado=not amigao_desabilitado)
        )
        autoria = RegistroAutoria()
        relogio_log = lambda: datetime(2018, 8, 20, 12, tzinfo=UTC)  # noqa: E731
        log = LogEstruturado(self.repo_log, relogio=relogio_log, autoria=autoria)
        if com_log_do_seller:  # uma requisição anterior do seller, com a correlação dele
            autoria.vincular("c-do-seller", Autoria("seller", SELLER))
            log.registrar(
                correlacao="c-do-seller",
                evento="acao_registrada",
                agente="amigao",
                versao_config=1,
                decisao_humana=ATOR,
                acao={"tipo": "ignorar_recomendacao", "cliente_pseudo": PSEUDO},
                resultado={"aceita": True},
            )
            autoria.desvincular("c-do-seller")
        servico_mercado, self.estado_mercado = servico_de_contrato(
            SELLER, habilitado=not mercado_desabilitado, com_relatorio=not mercado_sem_relatorio
        )
        servico_reativacao = servico_reativacao_de_contrato(habilitado=not reativacao_desabilitada)
        chats = montar_servico_chat(
            configuracao=self.montagem_amigao.viva,
            log=log,
            repositorio_cards=self.montagem_amigao.cards,
            gateway=GatewayLLM({"simulado": AdaptadorSimulado()}),
            data_referencia=lambda: DATA_REFERENCIA,
            servico_reativacao=servico_reativacao,
        )
        dependencias: dict[str, Any] = {
            "servico_mercado": servico_mercado,
            "servico_reativacao": servico_reativacao,
            "servico_amigao": self.montagem_amigao.servico,
            "servico_chat": {a: c for a, c in chats.items() if a not in chat_sem},
            "fontes_contexto": FontesDeContexto(
                personas=PersonasEmMemoria(),
                configuracao=self.viva,
                data_referencia=lambda: DATA_REFERENCIA,
                modo_simulado=lambda: True,
            ),
            "fonte_eventos": self.fonte,
            "servico_acoes": self.montagem.servico,
            "servico_rascunhos": ServicoRascunhos(
                acoes=self.montagem.servico,
                localizar_card=localizador(self.montagem, obsoleto=rascunho_corrida),
            ),
            "servico_casos": servico_casos_de_exemplo(),
            "configuracao": self.viva,
            # Cofre sem nenhum segredo e sem RIPD: perfil real nunca ativa (falha fechada).
            "console_admin": ServicoConsoleAdmin(
                self.viva,
                segredo_presente=lambda _nome: False,
                relogio=lambda: datetime(2018, 8, 20, 12, tzinfo=UTC),
            ),
            "servico_eliminacao": eliminacao_falsa,
            "fila_analise_humana": fila_de_exemplo(log, relogio_log),
            "servico_metricas": servico_metricas_de_contrato(),
            "servico_indicadores": servico_indicadores_de_contrato(),
            "servico_cards": ServicoCards(
                repositorio=self.montagem.cards,
                card_valido=lambda card: not violacoes_do_card(card),
                seller_existe=lambda seller_id: seller_id in {SELLER, OUTRO_SELLER},
            ),
            "catalogo_categorias": CatalogoCategorias(
                valores=lambda: ["cama_mesa_banho", "informatica_acessorios", None, "Inválida"],
                rotulo={
                    "cama_mesa_banho": "Cama, mesa e banho",
                    "informatica_acessorios": "Informática e acessórios",
                }.__getitem__,
            ),
            "servico_pdca": servico_pdca_de_contrato(),
        }
        for nome in sem:
            dependencias[nome] = None
        contador = itertools.count(1)
        self.app = criar_app(
            ambiente="demo",
            auth_modo="simulado",
            log=log,
            sellers_demo=[SELLER, OUTRO_SELLER],
            gerar_correlacao=lambda: f"c-{next(contador):04d}",
            relogio_monotonico=RelogioMonotonico(),
            autoria=autoria,
            **dependencias,
        )
        self.cliente = ClienteAsgi(self.app)


@dataclass(frozen=True)
class Pedido:
    """Uma requisição. ``corpo`` pode ser uma função do cenário (para usar a configuração viva)."""

    metodo: str
    caminho: str
    cabecalhos: Mapping[str, str] = field(default_factory=lambda: dict(CAB_SELLER))
    corpo: Any = None
    bruto: bytes | None = None

    def json_do_corpo(self, cenario: Cenario) -> Any:
        return self.corpo(cenario) if callable(self.corpo) else self.corpo

    def enviar(self, cenario: Cenario) -> Resposta:
        cabecalhos = dict(self.cabecalhos)
        corpo = self.bruto
        if corpo is None and self.corpo is not None:
            corpo = json.dumps(self.json_do_corpo(cenario)).encode("utf-8")
        if corpo is None:
            return cenario.cliente.requisitar(self.metodo, self.caminho, cabecalhos=cabecalhos)
        cabecalhos["Content-Type"] = "application/json"
        return cenario.cliente.requisitar(
            self.metodo, self.caminho, cabecalhos=cabecalhos, corpo=corpo
        )


@dataclass(frozen=True)
class Caso:
    """Um status de uma operação, com a requisição que o produz.

    ``previas`` rodam antes e têm de dar 200 (consomem o limite de taxa, ou criam o ``id_acao`` a
    reutilizar). ``corpo_valido`` diz se o corpo enviado respeita o schema da requisição: os casos
    de 2xx e os 4xx de domínio devem respeitar, e os 400 de forma não. ``streaming`` abre o stream
    e confere só o início (o conteúdo do SSE tem testes próprios).
    """

    operacao: str
    status: int
    rotulo: str
    pedido: Pedido
    codigo: CodigoErro | None = None
    motivo: str | None = None
    previas: tuple[Pedido, ...] = ()
    cenario: Mapping[str, Any] = field(default_factory=dict)
    corpo_valido: bool = True
    streaming: bool = False

    def __post_init__(self) -> None:
        assert (self.status >= 400) == (self.codigo is not None), self.id

    @property
    def id(self) -> str:
        return f"{self.operacao}-{self.status}-{self.rotulo}"


def acao(
    tipo: str,
    card_id: str,
    *,
    n: int = 0,
    versao: int = 3,
    payload: Mapping[str, Any] | None = None,
    ator: Mapping[str, str] | None = ATOR,
) -> dict[str, Any]:
    corpo: dict[str, Any] = {
        "id_acao": UUIDS[n],
        "tipo": tipo,
        "card_id": card_id,
        "versao_card": versao,
        "payload": dict(payload or {}),
    }
    if ator is not None:
        corpo["ator"] = dict(ator)
    return corpo


def reversao(
    n: int,
    revertida: int,
    *,
    versao: int = 4,
    ator: Mapping[str, str] | None = ATOR,
    cabecalhos: Mapping[str, str] = CAB_SELLER,
    id_acao_revertida: str | None = None,
) -> Pedido:
    """``POST /v1/acoes/{id_acao_revertida}/reversao``. A ação desfeita sobe o Card a 4."""
    corpo: dict[str, Any] = {"id_acao": UUIDS[n], "versao_card": versao}
    if ator is not None:
        corpo["ator"] = dict(ator)
    caminho = f"/v1/acoes/{id_acao_revertida or UUIDS[revertida]}/reversao"
    return Pedido("POST", caminho, cabecalhos, corpo)


def pedido_acao(corpo: Any, cabecalhos: Mapping[str, str] = CAB_SELLER) -> Pedido:
    return Pedido("POST", "/v1/acoes", cabecalhos, corpo)


LISTAR_SELLERS: Final = Pedido("GET", "/v1/sellers")
#: Ação reversível que as reversões dos casos desfazem (o Card sobe de 3 para 4).
DECIDIR: Final = pedido_acao(acao("ignorar_recomendacao", AMIGAO))
CONTEXTO: Final = "/v1/contexto?seller_id=" + SELLER
ELIMINACAO: Final = f"/v1/admin/titulares/{PSEUDO}/eliminacao"
ANALISE: Final = "/v1/agentes/amigao/analises"
CHAT: Final = "/v1/agentes/amigao/chat"
PERGUNTA: Final = {"seller_id": SELLER, "mensagem": "Por que o frete pesa no meu preço?"}
GERAR_ANALISE: Final = Pedido("POST", ANALISE, corpo=formulario())
CONFIG_GLOBAL: Final = "/v1/admin/agentes/global/config"


REJEITAR: Final = pedido_acao(acao("rejeitar", REVIEW, n=1))
RASCUNHO: Final = "/v1/reviews/casos/caso-0001/rascunhos"
GERAR_RASCUNHO: Final = Pedido("POST", RASCUNHO)
CASOS_REVIEWS: Final = "/v1/reviews/casos"
OPORTUNIDADES: Final = "/v1/mercado/oportunidades"
RELATORIO_SEMANAL: Final = "/v1/mercado/relatorio-semanal"
FILA_REATIVACAO: Final = "/v1/reativacao/fila"
RESUMO_REATIVACAO: Final = "/v1/reativacao/resumo"
MENSAGEM_REATIVACAO: Final = "/v1/reativacao/mensagens/" + pseudo_tratamento(0)
MENSAGEM_CONTROLE: Final = "/v1/reativacao/mensagens/" + pseudo_controle(0)
METRICAS: Final = "/v1/metricas"
ORCAMENTO_LLM: Final = "/v1/admin/orcamento-llm"
INDICADORES: Final = "/v1/indicadores"
INICIO: Final = "/v1/inicio?seller_id=" + SELLER


def _config_global_sem_ia(cenario: Cenario) -> dict[str, Any]:
    return global_com(cenario.viva, ia_habilitada=False)


# ------------------------------------------------------------------ API administrativa (22.1)
CONFIG_AMIGAO: Final = "/v1/admin/agentes/amigao/config"
EFETIVA_AMIGAO: Final = "/v1/admin/agentes/amigao/config/efetiva"
VERSOES_AMIGAO: Final = "/v1/admin/agentes/amigao/versoes"
ROLLBACK_AMIGAO: Final = "/v1/admin/agentes/amigao/rollback"
ROLLBACK_GLOBAL: Final = "/v1/admin/agentes/global/rollback"
INEXISTENTE: Final = "agente_que_nao_existe"
PERFIS: Final = "/v1/admin/perfis-llm"
PERFIL_SIMULADO: Final = "/v1/admin/perfis-llm/simulado-padrao"
TESTAR_SIMULADO: Final = "/v1/admin/perfis-llm/simulado-padrao/testar"
MODO: Final = "/v1/admin/modo-simulado"
SEGREDO_EM_CLARO: Final = "sk-" + "a1B2c3D4e5F6g7H8i9J0k1L2"
SIMULADO: Final = {"id": "simulado-padrao", "provedor": "simulado", "local": True, "ativo": True}
PERFIL_REAL: Final = {
    "id": "openai-gpt",
    "provedor": "openai",
    "modelo": "modelo-a-definir",
    "endpoint": "https://api.openai.com/v1",
    "segredo_ref": "OPENAI_API_KEY",
    "local": False,
    "regiao_processamento": "regiao-a-definir",
}
#: Amigão com o próprio ``timeout_total_ms``. Depois que a Global sobe o dela para 2500 ms, voltar
#: o Amigão à versão 1 (que herdava da Global) passa do orçamento de 3 s (Req 33.4): 422.
AMIGAO_COM_TIMEOUT: Final = {
    "agente": "amigao",
    "tipo": "agente",
    "limites": {"max_frases": 3},
    "llm": {"timeout_ms": 500, "timeout_total_ms": 1000},
}


def _global_com_timeout_alto(cenario: Cenario) -> dict[str, Any]:
    documento = global_com(cenario.viva)
    documento["llm"] = {**documento["llm"], "timeout_total_ms": 2500}
    return documento


PREVIAS_ROLLBACK_INVALIDO: Final = (
    Pedido("PUT", CONFIG_AMIGAO, CAB_ADMIN, AMIGAO_COM_TIMEOUT),
    Pedido("PUT", CONFIG_GLOBAL, CAB_ADMIN, _global_com_timeout_alto),
)


def _casos_comuns_admin(operacao: str, pedido: Pedido) -> tuple[Caso, ...]:
    """401, 403, 429 e 500 de uma rota administrativa, com o mesmo pedido do caso de sucesso."""
    sem_dependencia = (
        "console_admin"
        if "perfis-llm" in pedido.caminho or pedido.caminho == MODO
        else "configuracao"
    )
    return (
        Caso(
            operacao,
            401,
            "sem-identidade",
            Pedido(pedido.metodo, pedido.caminho, {}, pedido.corpo),
            CodigoErro.NAO_AUTENTICADO,
        ),
        Caso(
            operacao,
            403,
            "seller",
            Pedido(pedido.metodo, pedido.caminho, CAB_SELLER, pedido.corpo),
            CodigoErro.ACESSO_NEGADO,
        ),
        Caso(
            operacao,
            429,
            "limite-excedido",
            pedido,
            CodigoErro.LIMITE_EXCEDIDO,
            previas=(Pedido("GET", "/v1/sellers", CAB_ADMIN),),
            cenario={"limite": 1},
        ),
        Caso(
            operacao,
            500,
            f"sem-{sem_dependencia}",
            pedido,
            CodigoErro.ERRO_INTERNO,
            cenario={"sem": (sem_dependencia,)},
        ),
    )


OBTER_CONFIG: Final = Pedido("GET", CONFIG_AMIGAO, CAB_ADMIN)
OBTER_EFETIVA: Final = Pedido("GET", EFETIVA_AMIGAO, CAB_ADMIN)
LISTAR_VERSOES: Final = Pedido("GET", VERSOES_AMIGAO, CAB_ADMIN)
REVERTER_GLOBAL: Final = Pedido("POST", ROLLBACK_GLOBAL, CAB_ADMIN, {"versao": 1})
LISTAR_PERFIS: Final = Pedido("GET", PERFIS, CAB_ADMIN)
CRIAR_PERFIL: Final = Pedido("POST", PERFIS, CAB_ADMIN, PERFIL_REAL)
EDITAR_SIMULADO: Final = Pedido("PUT", PERFIL_SIMULADO, CAB_ADMIN, SIMULADO)
TESTAR: Final = Pedido("POST", TESTAR_SIMULADO, CAB_ADMIN)
MODO_LIGADO: Final = Pedido("PUT", MODO, CAB_ADMIN, {"modo_simulado": True})

CASOS_ADMIN: Final[tuple[Caso, ...]] = (
    # --------------------------------------------------- GET /v1/admin/agentes/{id}/config
    Caso("obter_config_agente", 200, "agente", OBTER_CONFIG),
    Caso("obter_config_agente", 200, "global", Pedido("GET", CONFIG_GLOBAL, CAB_ADMIN)),
    Caso(
        "obter_config_agente",
        404,
        "agente-inexistente",
        Pedido("GET", f"/v1/admin/agentes/{INEXISTENTE}/config", CAB_ADMIN),
        CodigoErro.RECURSO_NAO_ENCONTRADO,
    ),
    *_casos_comuns_admin("obter_config_agente", OBTER_CONFIG),
    # ------------------------------------------- GET /v1/admin/agentes/{id}/config/efetiva
    Caso("obter_config_efetiva", 200, "agente", OBTER_EFETIVA),
    Caso(
        "obter_config_efetiva",
        200,
        "global",
        Pedido("GET", "/v1/admin/agentes/global/config/efetiva", CAB_ADMIN),
    ),
    Caso(
        "obter_config_efetiva",
        404,
        "agente-inexistente",
        Pedido("GET", f"/v1/admin/agentes/{INEXISTENTE}/config/efetiva", CAB_ADMIN),
        CodigoErro.RECURSO_NAO_ENCONTRADO,
    ),
    *_casos_comuns_admin("obter_config_efetiva", OBTER_EFETIVA),
    # ------------------------------------------------- GET /v1/admin/agentes/{id}/versoes
    Caso(
        "listar_versoes_config",
        200,
        "com-diff",
        LISTAR_VERSOES,
        previas=(Pedido("PUT", CONFIG_AMIGAO, CAB_ADMIN, AMIGAO_COM_TIMEOUT),),
    ),
    Caso(
        "listar_versoes_config",
        404,
        "agente-inexistente",
        Pedido("GET", f"/v1/admin/agentes/{INEXISTENTE}/versoes", CAB_ADMIN),
        CodigoErro.RECURSO_NAO_ENCONTRADO,
    ),
    *_casos_comuns_admin("listar_versoes_config", LISTAR_VERSOES),
    # ------------------------------------------------ POST /v1/admin/agentes/{id}/rollback
    Caso(
        "reverter_config_agente",
        200,
        "global-volta-a-ligar-a-ia",
        REVERTER_GLOBAL,
        previas=(Pedido("PUT", CONFIG_GLOBAL, CAB_ADMIN, _config_global_sem_ia),),
    ),
    Caso("reverter_config_agente", 200, "idempotente-ja-ativo", REVERTER_GLOBAL),
    Caso(
        "reverter_config_agente",
        400,
        "versao-zero",
        Pedido("POST", ROLLBACK_GLOBAL, CAB_ADMIN, {"versao": 0}),
        CodigoErro.REQUISICAO_INVALIDA,
        corpo_valido=False,
    ),
    Caso(
        "reverter_config_agente",
        404,
        "versao-inexistente",
        Pedido("POST", ROLLBACK_GLOBAL, CAB_ADMIN, {"versao": 999}),
        CodigoErro.RECURSO_NAO_ENCONTRADO,
    ),
    Caso(
        "reverter_config_agente",
        422,
        "orcamento-de-latencia",
        Pedido("POST", ROLLBACK_AMIGAO, CAB_ADMIN, {"versao": 1}),
        CodigoErro.CONFIG_INVALIDA,
        motivo="orcamento_latencia_excedido",
        previas=PREVIAS_ROLLBACK_INVALIDO,
    ),
    *_casos_comuns_admin("reverter_config_agente", REVERTER_GLOBAL),
    # ------------------------------------------------------------ GET /v1/admin/perfis-llm
    Caso("listar_perfis_llm", 200, "simulado", LISTAR_PERFIS),
    *_casos_comuns_admin("listar_perfis_llm", LISTAR_PERFIS),
    # ----------------------------------------------------------- POST /v1/admin/perfis-llm
    Caso("criar_perfil_llm", 201, "perfil-real-inativo", CRIAR_PERFIL),
    Caso(
        "criar_perfil_llm",
        400,
        "campo-extra-api-key",
        Pedido("POST", PERFIS, CAB_ADMIN, {**PERFIL_REAL, "api_key": "x"}),
        CodigoErro.REQUISICAO_INVALIDA,
        corpo_valido=False,
    ),
    Caso(
        "criar_perfil_llm",
        422,
        "chave-de-api-no-modelo",
        Pedido("POST", PERFIS, CAB_ADMIN, {**PERFIL_REAL, "modelo": SEGREDO_EM_CLARO}),
        CodigoErro.CONFIG_INVALIDA,
    ),
    Caso(
        "criar_perfil_llm",
        422,
        "ativo-com-segredo-ausente",
        Pedido("POST", PERFIS, CAB_ADMIN, {**PERFIL_REAL, "ativo": True}),
        CodigoErro.PERFIL_INDISPONIVEL,
        motivo="segredo_ausente",
    ),
    *_casos_comuns_admin("criar_perfil_llm", CRIAR_PERFIL),
    # ------------------------------------------------------- PUT /v1/admin/perfis-llm/{id}
    Caso("atualizar_perfil_llm", 200, "simulado-ativo", EDITAR_SIMULADO),
    Caso(
        "atualizar_perfil_llm",
        400,
        "local-nao-booleano",
        Pedido("PUT", PERFIL_SIMULADO, CAB_ADMIN, {**SIMULADO, "local": "sim"}),
        CodigoErro.REQUISICAO_INVALIDA,
        corpo_valido=False,
    ),
    Caso(
        "atualizar_perfil_llm",
        404,
        "perfil-inexistente",
        Pedido(
            "PUT", "/v1/admin/perfis-llm/nao-existe", CAB_ADMIN, {**SIMULADO, "id": "nao-existe"}
        ),
        CodigoErro.RECURSO_NAO_ENCONTRADO,
    ),
    Caso(
        "atualizar_perfil_llm",
        422,
        "id-divergente",
        Pedido("PUT", PERFIL_SIMULADO, CAB_ADMIN, {**SIMULADO, "id": "outro"}),
        CodigoErro.CONFIG_INVALIDA,
        motivo="id_divergente",
    ),
    *_casos_comuns_admin("atualizar_perfil_llm", EDITAR_SIMULADO),
    # ------------------------------------------------- POST /v1/admin/perfis-llm/{id}/testar
    Caso("testar_perfil_llm", 200, "simulado", TESTAR),
    Caso(
        "testar_perfil_llm",
        404,
        "perfil-inexistente",
        Pedido("POST", "/v1/admin/perfis-llm/nao-existe/testar", CAB_ADMIN),
        CodigoErro.RECURSO_NAO_ENCONTRADO,
    ),
    *_casos_comuns_admin("testar_perfil_llm", TESTAR),
    # ------------------------------------------------------- PUT /v1/admin/modo-simulado
    Caso("alternar_modo_simulado", 200, "ja-ligado", MODO_LIGADO),
    Caso(
        "alternar_modo_simulado",
        400,
        "texto-no-lugar-do-booleano",
        Pedido("PUT", MODO, CAB_ADMIN, {"modo_simulado": "sim"}),
        CodigoErro.REQUISICAO_INVALIDA,
        corpo_valido=False,
    ),
    Caso(
        "alternar_modo_simulado",
        422,
        "sem-perfil-real-ativo",
        Pedido("PUT", MODO, CAB_ADMIN, {"modo_simulado": False}),
        CodigoErro.CONFIG_INVALIDA,
        motivo="sem_perfil_real_ativo",
    ),
    *_casos_comuns_admin("alternar_modo_simulado", MODO_LIGADO),
)


# ------------------------------------------------- Log_Estruturado e Análise humana (21.5)
LOG: Final = "/v1/log"
COM_LOG_DO_SELLER: Final[Mapping[str, Any]] = {"com_log_do_seller": True}
ANALISE_HUMANA: Final = "/v1/analise-humana"
DECIDIR_PENDENTE: Final = Pedido(
    "POST", "/v1/analise-humana/ah-0001/decisao", CAB_ADMIN, {"decisao": "revisao_pdca"}
)


def _comuns_analise(operacao: str, pedido: Pedido) -> tuple[Caso, ...]:
    sem_identidade = Pedido(pedido.metodo, pedido.caminho, {}, pedido.corpo)
    do_seller = Pedido(pedido.metodo, pedido.caminho, CAB_SELLER, pedido.corpo)
    return (
        Caso(operacao, 401, "sem-identidade", sem_identidade, CodigoErro.NAO_AUTENTICADO),
        Caso(operacao, 403, "seller", do_seller, CodigoErro.ACESSO_NEGADO),
        Caso(
            operacao,
            429,
            "limite-excedido",
            pedido,
            CodigoErro.LIMITE_EXCEDIDO,
            previas=(Pedido("GET", "/v1/sellers", CAB_ADMIN),),
            cenario={"limite": 1},
        ),
        Caso(
            operacao,
            500,
            "sem-fila",
            pedido,
            CodigoErro.ERRO_INTERNO,
            cenario={"sem": ("fila_analise_humana",)},
        ),
    )


CASOS_LOG_E_ANALISE: Final[tuple[Caso, ...]] = (
    # -------------------------------------------------------------------------- GET /v1/log
    # ``com_log_do_seller``: o log já tem uma entrada de requisição do seller.
    Caso("consultar_log", 200, "seller", Pedido("GET", LOG), cenario=COM_LOG_DO_SELLER),
    Caso(
        "consultar_log",
        200,
        "filtros-e-pagina",
        Pedido("GET", LOG + "?agente=amigao&periodo=2018-08&tipo_evento=acao_registrada&limite=1"),
        cenario=COM_LOG_DO_SELLER,
    ),
    Caso("consultar_log", 200, "administrador-tudo", Pedido("GET", LOG, CAB_ADMIN)),
    Caso(
        "consultar_log",
        200,
        "administrador-com-seller",
        Pedido("GET", LOG + "?seller_id=" + SELLER, CAB_ADMIN),
        cenario=COM_LOG_DO_SELLER,
    ),
    Caso(
        "consultar_log",
        400,
        "periodo-fora-do-formato",
        Pedido("GET", LOG + "?periodo=2018-13"),
        CodigoErro.REQUISICAO_INVALIDA,
    ),
    Caso(
        "consultar_log",
        400,
        "cursor-desconhecido",
        Pedido("GET", LOG + "?cursor=lixo"),
        CodigoErro.REQUISICAO_INVALIDA,
        motivo="nao_reconhecido",
    ),
    Caso(
        "consultar_log",
        401,
        "sem-identidade",
        Pedido("GET", LOG, {}),
        CodigoErro.NAO_AUTENTICADO,
    ),
    Caso(
        "consultar_log",
        403,
        "seller-de-outro-seller",
        Pedido("GET", LOG + "?seller_id=" + OUTRO_SELLER),
        CodigoErro.ACESSO_NEGADO,
    ),
    Caso(
        "consultar_log",
        429,
        "limite-excedido",
        Pedido("GET", LOG),
        CodigoErro.LIMITE_EXCEDIDO,
        previas=(LISTAR_SELLERS,),
        cenario={"limite": 1},
    ),
    # ------------------------------------------------------------- GET /v1/analise-humana
    Caso("listar_analise_humana", 200, "tudo", Pedido("GET", ANALISE_HUMANA, CAB_ADMIN)),
    Caso(
        "listar_analise_humana",
        200,
        "pendentes",
        Pedido("GET", ANALISE_HUMANA + "?status=pendente", CAB_ADMIN),
    ),
    Caso(
        "listar_analise_humana",
        400,
        "status-fora-do-enum",
        Pedido("GET", ANALISE_HUMANA + "?status=aberto", CAB_ADMIN),
        CodigoErro.REQUISICAO_INVALIDA,
    ),
    *_comuns_analise("listar_analise_humana", Pedido("GET", ANALISE_HUMANA, CAB_ADMIN)),
    # ------------------------------------------------- POST /v1/analise-humana/{id}/decisao
    Caso("decidir_analise_humana", 200, "pendente", DECIDIR_PENDENTE),
    Caso(
        "decidir_analise_humana",
        400,
        "decisao-fora-do-enum",
        Pedido("POST", DECIDIR_PENDENTE.caminho, CAB_ADMIN, {"decisao": "aprovar"}),
        CodigoErro.REQUISICAO_INVALIDA,
        corpo_valido=False,
    ),
    Caso(
        "decidir_analise_humana",
        404,
        "item-inexistente",
        Pedido("POST", "/v1/analise-humana/ah-9999/decisao", CAB_ADMIN, {"decisao": "sem_acao"}),
        CodigoErro.RECURSO_NAO_ENCONTRADO,
    ),
    Caso(
        "decidir_analise_humana",
        422,
        "ja-decidido",
        Pedido("POST", "/v1/analise-humana/ah-0002/decisao", CAB_ADMIN, {"decisao": "sem_acao"}),
        CodigoErro.ACAO_NAO_PERMITIDA,
        motivo="ja_decidido",
    ),
    *_comuns_analise("decidir_analise_humana", DECIDIR_PENDENTE),
)


# ------------------------------------------- sessão, categorias e Cards do Painel (FUM-1)
SESSAO: Final = Pedido("GET", "/v1/sessao")
CATEGORIAS: Final = Pedido("GET", "/v1/categorias")
CARDS: Final = "/v1/cards?seller_id=" + SELLER
CARD: Final = "/v1/cards/" + AMIGAO

CASOS_PAINEL: Final[tuple[Caso, ...]] = (
    Caso("obter_sessao", 200, "seller", SESSAO),
    Caso("obter_sessao", 200, "admin", Pedido("GET", "/v1/sessao", CAB_ADMIN)),
    Caso(
        "obter_sessao",
        401,
        "sem-identidade",
        Pedido("GET", "/v1/sessao", {}),
        CodigoErro.NAO_AUTENTICADO,
    ),
    Caso(
        "obter_sessao",
        429,
        "limite-excedido",
        SESSAO,
        CodigoErro.LIMITE_EXCEDIDO,
        previas=(LISTAR_SELLERS,),
        cenario={"limite": 1},
    ),
    Caso("listar_categorias", 200, "seller", CATEGORIAS),
    Caso("listar_categorias", 200, "admin", Pedido("GET", "/v1/categorias", CAB_ADMIN)),
    Caso(
        "listar_categorias",
        401,
        "sem-identidade",
        Pedido("GET", "/v1/categorias", {}),
        CodigoErro.NAO_AUTENTICADO,
    ),
    Caso(
        "listar_categorias",
        429,
        "limite-excedido",
        CATEGORIAS,
        CodigoErro.LIMITE_EXCEDIDO,
        previas=(LISTAR_SELLERS,),
        cenario={"limite": 1},
    ),
    Caso(
        "listar_categorias",
        500,
        "sem-catalogo",
        CATEGORIAS,
        CodigoErro.ERRO_INTERNO,
        cenario={"sem": ("catalogo_categorias",)},
    ),
    Caso("listar_cards", 200, "seller", Pedido("GET", CARDS)),
    Caso("listar_cards", 200, "filtro-e-pagina", Pedido("GET", CARDS + "&agente=amigao&limite=1")),
    Caso("listar_cards", 200, "admin", Pedido("GET", CARDS, CAB_ADMIN)),
    Caso(
        "listar_cards",
        400,
        "sem-seller-id",
        Pedido("GET", "/v1/cards"),
        CodigoErro.REQUISICAO_INVALIDA,
    ),
    Caso(
        "listar_cards",
        400,
        "agente-fora-do-enum",
        Pedido("GET", CARDS + "&agente=outro"),
        CodigoErro.REQUISICAO_INVALIDA,
    ),
    Caso(
        "listar_cards",
        400,
        "cursor-desconhecido",
        Pedido("GET", CARDS + "&cursor=lixo"),
        CodigoErro.REQUISICAO_INVALIDA,
        motivo="nao_reconhecido",
    ),
    Caso(
        "listar_cards", 401, "sem-identidade", Pedido("GET", CARDS, {}), CodigoErro.NAO_AUTENTICADO
    ),
    Caso(
        "listar_cards",
        403,
        "outro-seller",
        Pedido("GET", CARDS, CAB_OUTRO),
        CodigoErro.ACESSO_NEGADO,
    ),
    Caso(
        "listar_cards",
        404,
        "seller-fora-da-carga",
        Pedido("GET", "/v1/cards?seller_id=seller_999", CAB_ADMIN),
        CodigoErro.RECURSO_NAO_ENCONTRADO,
    ),
    Caso(
        "listar_cards",
        429,
        "limite-excedido",
        Pedido("GET", CARDS),
        CodigoErro.LIMITE_EXCEDIDO,
        previas=(LISTAR_SELLERS,),
        cenario={"limite": 1},
    ),
    Caso(
        "listar_cards",
        500,
        "sem-servico",
        Pedido("GET", CARDS),
        CodigoErro.ERRO_INTERNO,
        cenario={"sem": ("servico_cards",)},
    ),
    Caso("obter_card", 200, "seller", Pedido("GET", CARD)),
    Caso("obter_card", 200, "escalado", Pedido("GET", "/v1/cards/" + REVIEW_ESCALADO)),
    Caso("obter_card", 200, "admin", Pedido("GET", CARD, CAB_ADMIN)),
    Caso("obter_card", 401, "sem-identidade", Pedido("GET", CARD, {}), CodigoErro.NAO_AUTENTICADO),
    Caso(
        "obter_card",
        404,
        "card-de-outro-seller",
        Pedido("GET", CARD, CAB_OUTRO),
        CodigoErro.RECURSO_NAO_ENCONTRADO,
    ),
    Caso(
        "obter_card",
        404,
        "card-inexistente",
        Pedido("GET", "/v1/cards/card-que-nao-existe"),
        CodigoErro.RECURSO_NAO_ENCONTRADO,
    ),
    Caso(
        "obter_card",
        429,
        "limite-excedido",
        Pedido("GET", CARD),
        CodigoErro.LIMITE_EXCEDIDO,
        previas=(LISTAR_SELLERS,),
        cenario={"limite": 1},
    ),
    Caso(
        "obter_card",
        500,
        "sem-servico",
        Pedido("GET", CARD),
        CodigoErro.ERRO_INTERNO,
        cenario={"sem": ("servico_cards",)},
    ),
)


# ------------------------------------------------------------------ Checkpoint PDCA (21.4)
PDCA: Final = "/v1/admin/pdca"
CHECKPOINT: Final = "pdca-2018-09"
TODOS_MANTIDOS: Final = [{"nome": p.nome, "decisao": "mantido"} for p in PARAMETROS_CALIBRAVEIS]
REGISTRAR_PDCA: Final = Pedido(
    "POST", PDCA, CAB_ADMIN, {"checkpoint_id": CHECKPOINT, "decisoes": {"plan": "Revisar D-M5."}}
)


def _comuns_pdca(operacao: str, pedido: Pedido) -> tuple[Caso, ...]:
    return tuple(
        replace(c, rotulo="sem-servico-pdca", cenario={"sem": ("servico_pdca",)})
        if c.status == 500
        else c
        for c in _comuns_analise(operacao, pedido)
    )


CASOS_PDCA: Final[tuple[Caso, ...]] = (
    Caso("listar_pdca", 200, "abre-e-lista", Pedido("GET", PDCA, CAB_ADMIN)),
    *_comuns_pdca("listar_pdca", Pedido("GET", PDCA, CAB_ADMIN)),
    Caso("registrar_pdca", 200, "registro-parcial", REGISTRAR_PDCA),
    Caso(
        "registrar_pdca",
        200,
        "fecha-com-todos-mantidos",
        Pedido(
            "POST",
            PDCA,
            CAB_ADMIN,
            {"checkpoint_id": CHECKPOINT, "parametros_calibraveis": TODOS_MANTIDOS, "fechar": True},
        ),
    ),
    Caso(
        "registrar_pdca",
        400,
        "fechar-como-texto",
        Pedido("POST", PDCA, CAB_ADMIN, {"checkpoint_id": CHECKPOINT, "fechar": "sim"}),
        CodigoErro.REQUISICAO_INVALIDA,
        corpo_valido=False,
    ),
    Caso(
        "registrar_pdca",
        404,
        "checkpoint-inexistente",
        Pedido("POST", PDCA, CAB_ADMIN, {"checkpoint_id": "pdca-2017-01"}),
        CodigoErro.RECURSO_NAO_ENCONTRADO,
    ),
    Caso(
        "registrar_pdca",
        422,
        "fechamento-incompleto",
        Pedido(
            "POST",
            PDCA,
            CAB_ADMIN,
            {
                "checkpoint_id": CHECKPOINT,
                "parametros_calibraveis": TODOS_MANTIDOS[1:],
                "fechar": True,
            },
        ),
        CodigoErro.CONFIG_INVALIDA,
        motivo="parametro_sem_revisao",
    ),
    *_comuns_pdca("registrar_pdca", REGISTRAR_PDCA),
)


CASOS: Final[tuple[Caso, ...]] = (
    # ------------------------------------------------------------------ GET /v1/sellers
    Caso("listar_sellers", 200, "seller", LISTAR_SELLERS),
    Caso("listar_sellers", 200, "admin", Pedido("GET", "/v1/sellers", CAB_ADMIN)),
    Caso(
        "listar_sellers",
        401,
        "sem-identidade",
        Pedido("GET", "/v1/sellers", {}),
        CodigoErro.NAO_AUTENTICADO,
    ),
    Caso(
        "listar_sellers",
        429,
        "limite-excedido",
        LISTAR_SELLERS,
        CodigoErro.LIMITE_EXCEDIDO,
        previas=(LISTAR_SELLERS,),
        cenario={"limite": 1},
    ),
    Caso(
        "listar_sellers",
        500,
        "sem-fontes",
        LISTAR_SELLERS,
        CodigoErro.ERRO_INTERNO,
        cenario={"sem": ("fontes_contexto",)},
    ),
    # ------------------------------------------------------------------ GET /v1/contexto
    Caso("obter_contexto", 200, "seller", Pedido("GET", CONTEXTO)),
    Caso("obter_contexto", 200, "admin", Pedido("GET", CONTEXTO, CAB_ADMIN)),
    Caso(
        "obter_contexto",
        400,
        "sem-seller-id",
        Pedido("GET", "/v1/contexto"),
        CodigoErro.REQUISICAO_INVALIDA,
    ),
    Caso(
        "obter_contexto",
        401,
        "sem-identidade",
        Pedido("GET", CONTEXTO, {}),
        CodigoErro.NAO_AUTENTICADO,
    ),
    Caso(
        "obter_contexto",
        403,
        "outro-seller",
        Pedido("GET", CONTEXTO, CAB_OUTRO),
        CodigoErro.ACESSO_NEGADO,
    ),
    Caso(
        "obter_contexto",
        404,
        "persona-inexistente",
        Pedido("GET", "/v1/contexto?seller_id=seller_999", CAB_ADMIN),
        CodigoErro.RECURSO_NAO_ENCONTRADO,
    ),
    Caso(
        "obter_contexto",
        429,
        "limite-excedido",
        Pedido("GET", CONTEXTO),
        CodigoErro.LIMITE_EXCEDIDO,
        previas=(Pedido("GET", CONTEXTO),),
        cenario={"limite": 1},
    ),
    Caso(
        "obter_contexto",
        500,
        "sem-fontes",
        Pedido("GET", CONTEXTO),
        CodigoErro.ERRO_INTERNO,
        cenario={"sem": ("fontes_contexto",)},
    ),
    # ------------------------------------------------------------------ POST /v1/acoes
    Caso(
        "registrar_acao",
        200,
        "ignorar-recomendacao",
        pedido_acao(acao("ignorar_recomendacao", AMIGAO)),
    ),
    Caso("registrar_acao", 200, "seguir-sem-rascunho", pedido_acao(acao("seguir", MERCADO))),
    Caso(
        "registrar_acao",
        200,
        "editar-texto",
        pedido_acao(acao("editar", REVIEW, payload={"texto_editado": TEXTO_BOM})),
    ),
    Caso("registrar_acao", 200, "feedback", pedido_acao(acao("feedback_util", AMIGAO))),
    Caso(
        "registrar_acao",
        200,
        "reenvio-idempotente",
        pedido_acao(acao("ignorar_recomendacao", AMIGAO)),
        previas=(pedido_acao(acao("ignorar_recomendacao", AMIGAO)),),
    ),
    Caso(
        "registrar_acao",
        400,
        "id-acao-fora-do-formato",
        pedido_acao({**acao("ignorar_recomendacao", AMIGAO), "id_acao": "nao-e-uuid"}),
        CodigoErro.REQUISICAO_INVALIDA,
        corpo_valido=False,
    ),
    Caso(
        "registrar_acao",
        401,
        "sem-identidade",
        pedido_acao(acao("ignorar_recomendacao", AMIGAO), {}),
        CodigoErro.NAO_AUTENTICADO,
    ),
    Caso(
        "registrar_acao",
        403,
        "administrador",
        pedido_acao(acao("ignorar_recomendacao", AMIGAO), CAB_ADMIN),
        CodigoErro.ACESSO_NEGADO,
    ),
    Caso(
        "registrar_acao",
        403,
        "sem-ator-humano",
        pedido_acao(acao("ignorar_recomendacao", AMIGAO, ator=None)),
        CodigoErro.ACESSO_NEGADO,
    ),
    Caso(
        "registrar_acao",
        409,
        "versao-desatualizada",
        pedido_acao(acao("ignorar_recomendacao", AMIGAO, versao=2)),
        CodigoErro.CONFLITO_VERSAO,
        motivo="versao_desatualizada",
    ),
    Caso(
        "registrar_acao",
        422,
        "acao-fora-de-acoes-permitidas",
        pedido_acao(acao("aprovar", AMIGAO)),
        CodigoErro.ACAO_NAO_PERMITIDA,
        motivo="fora_de_acoes_permitidas",
    ),
    Caso(
        "registrar_acao",
        422,
        "id-acao-reutilizado",
        pedido_acao(acao("ajustar_preco", AMIGAO, payload={"preco": "10.00"})),
        CodigoErro.ACAO_NAO_PERMITIDA,
        motivo="id_acao_reutilizado",
        previas=(pedido_acao(acao("ignorar_recomendacao", AMIGAO)),),
    ),
    Caso(
        "registrar_acao",
        422,
        "texto-editado-reprovado",
        pedido_acao(acao("editar", REVIEW, payload={"texto_editado": f"Escreva para {EMAIL}."})),
        CodigoErro.VALIDACAO_TEXTO,
    ),
    Caso(
        "registrar_acao",
        429,
        "limite-excedido",
        pedido_acao(acao("ignorar_recomendacao", AMIGAO)),
        CodigoErro.LIMITE_EXCEDIDO,
        previas=(LISTAR_SELLERS,),
        cenario={"limite": 1},
    ),
    Caso(
        "registrar_acao",
        500,
        "sem-servico",
        pedido_acao(acao("ignorar_recomendacao", AMIGAO)),
        CodigoErro.ERRO_INTERNO,
        cenario={"sem": ("servico_acoes",)},
    ),
    Caso(
        "registrar_acao",
        500,
        "card-novo-invalido",
        pedido_acao(acao("ignorar_recomendacao", AMIGAO)),
        CodigoErro.CARD_INVALIDO,
        cenario={"card_invalido": True},
    ),
    # ---------------------------------------------------------- POST /v1/acoes/{id}/reversao
    Caso("reverter_acao", 200, "desfazer", reversao(1, 0), previas=(DECIDIR,)),
    Caso(
        "reverter_acao",
        200,
        "reenvio-idempotente",
        reversao(1, 0),
        previas=(DECIDIR, reversao(1, 0)),
    ),
    Caso(
        "reverter_acao",
        400,
        "id-acao-fora-do-formato",
        Pedido(
            "POST",
            f"/v1/acoes/{UUIDS[0]}/reversao",
            CAB_SELLER,
            {"id_acao": "nao-e-uuid", "versao_card": 4, "ator": ATOR},
        ),
        CodigoErro.REQUISICAO_INVALIDA,
        corpo_valido=False,
    ),
    Caso(
        "reverter_acao",
        401,
        "sem-identidade",
        reversao(1, 0, cabecalhos={}),
        CodigoErro.NAO_AUTENTICADO,
        previas=(DECIDIR,),
    ),
    Caso(
        "reverter_acao",
        403,
        "administrador",
        reversao(1, 0, cabecalhos=CAB_ADMIN),
        CodigoErro.ACESSO_NEGADO,
        previas=(DECIDIR,),
    ),
    Caso(
        "reverter_acao",
        403,
        "sem-ator-humano",
        reversao(1, 0, ator=None),
        CodigoErro.ACESSO_NEGADO,
        previas=(DECIDIR,),
    ),
    Caso(
        "reverter_acao",
        403,
        "acao-inexistente",
        reversao(1, 7),
        CodigoErro.ACESSO_NEGADO,
    ),
    Caso(
        "reverter_acao",
        403,
        "acao-de-outro-seller",
        reversao(
            1,
            0,
            ator={"usuario_id": f"seller:{OUTRO_SELLER}", "papel": "seller"},
            cabecalhos=CAB_OUTRO,
        ),
        CodigoErro.ACESSO_NEGADO,
        previas=(DECIDIR,),
    ),
    Caso(
        "reverter_acao",
        409,
        "versao-desatualizada",
        reversao(1, 0, versao=3),
        CodigoErro.CONFLITO_VERSAO,
        motivo="versao_desatualizada",
        previas=(DECIDIR,),
    ),
    Caso(
        "reverter_acao",
        422,
        "acao-nao-reversivel",
        reversao(1, 0, versao=3),
        CodigoErro.ACAO_NAO_PERMITIDA,
        motivo="acao_nao_reversivel",
        previas=(pedido_acao(acao("feedback_util", AMIGAO)),),
    ),
    Caso(
        "reverter_acao",
        422,
        "acao-ja-revertida",
        reversao(2, 0, versao=5),
        CodigoErro.ACAO_NAO_PERMITIDA,
        motivo="acao_ja_revertida",
        previas=(DECIDIR, reversao(1, 0)),
    ),
    Caso(
        "reverter_acao",
        422,
        "id-acao-reutilizado",
        reversao(0, 0),
        CodigoErro.ACAO_NAO_PERMITIDA,
        motivo="id_acao_reutilizado",
        previas=(DECIDIR,),
    ),
    Caso(
        "reverter_acao",
        429,
        "limite-excedido",
        reversao(1, 0),
        CodigoErro.LIMITE_EXCEDIDO,
        previas=(LISTAR_SELLERS,),
        cenario={"limite": 1},
    ),
    Caso(
        "reverter_acao",
        500,
        "sem-servico",
        reversao(1, 0),
        CodigoErro.ERRO_INTERNO,
        cenario={"sem": ("servico_acoes",)},
    ),
    # ------------------------------------------------------------------ GET /v1/stream/eventos
    Caso(
        "assinar_eventos",
        200,
        "seller",
        Pedido("GET", "/v1/stream/eventos"),
        streaming=True,
    ),
    Caso(
        "assinar_eventos",
        200,
        "administrador-com-seller-id",
        Pedido("GET", f"/v1/stream/eventos?seller_id={SELLER}", CAB_ADMIN),
        streaming=True,
    ),
    Caso(
        "assinar_eventos",
        400,
        "last-event-id-malformado",
        Pedido("GET", "/v1/stream/eventos", {**CAB_SELLER, "Last-Event-ID": "x" * 129}),
        CodigoErro.REQUISICAO_INVALIDA,
    ),
    Caso(
        "assinar_eventos",
        401,
        "sem-identidade",
        Pedido("GET", "/v1/stream/eventos", {}),
        CodigoErro.NAO_AUTENTICADO,
    ),
    Caso(
        "assinar_eventos",
        403,
        "outro-seller",
        Pedido("GET", f"/v1/stream/eventos?seller_id={OUTRO_SELLER}"),
        CodigoErro.ACESSO_NEGADO,
    ),
    Caso(
        "assinar_eventos",
        429,
        "limite-excedido",
        Pedido("GET", "/v1/stream/eventos"),
        CodigoErro.LIMITE_EXCEDIDO,
        previas=(LISTAR_SELLERS,),
        cenario={"limite": 1},
    ),
    Caso(
        "assinar_eventos",
        500,
        "sem-fonte-de-eventos",
        Pedido("GET", "/v1/stream/eventos"),
        CodigoErro.ERRO_INTERNO,
        cenario={"sem": ("fonte_eventos",)},
    ),
    # ------------------------------------------------------- PUT /v1/admin/agentes/{id}/config
    Caso(
        "atualizar_config_agente",
        200,
        "global",
        Pedido("PUT", CONFIG_GLOBAL, CAB_ADMIN, _config_global_sem_ia),
    ),
    Caso(
        "atualizar_config_agente",
        400,
        "corpo-nao-e-objeto",
        Pedido("PUT", CONFIG_GLOBAL, CAB_ADMIN, bruto=b"[1, 2]"),
        CodigoErro.REQUISICAO_INVALIDA,
        corpo_valido=False,
    ),
    Caso(
        "atualizar_config_agente",
        401,
        "sem-identidade",
        Pedido("PUT", CONFIG_GLOBAL, {}, _config_global_sem_ia),
        CodigoErro.NAO_AUTENTICADO,
    ),
    Caso(
        "atualizar_config_agente",
        403,
        "seller",
        Pedido("PUT", CONFIG_GLOBAL, CAB_SELLER, _config_global_sem_ia),
        CodigoErro.ACESSO_NEGADO,
    ),
    Caso(
        "atualizar_config_agente",
        404,
        "agente-inexistente",
        Pedido(
            "PUT", "/v1/admin/agentes/agente_que_nao_existe/config", CAB_ADMIN, {"habilitado": True}
        ),
        CodigoErro.RECURSO_NAO_ENCONTRADO,
    ),
    Caso(
        "atualizar_config_agente",
        422,
        "temperatura-fora-do-intervalo",
        Pedido(
            "PUT",
            "/v1/admin/agentes/amigao/config",
            CAB_ADMIN,
            {"habilitado": True, "llm": {"temperatura": 99}},
        ),
        CodigoErro.CONFIG_INVALIDA,
    ),
    Caso(
        "atualizar_config_agente",
        429,
        "limite-excedido",
        Pedido("PUT", CONFIG_GLOBAL, CAB_ADMIN, _config_global_sem_ia),
        CodigoErro.LIMITE_EXCEDIDO,
        previas=(Pedido("GET", "/v1/sellers", CAB_ADMIN),),
        cenario={"limite": 1},
    ),
    Caso(
        "atualizar_config_agente",
        500,
        "sem-configuracao",
        Pedido("PUT", CONFIG_GLOBAL, CAB_ADMIN, {"habilitado": True}),
        CodigoErro.ERRO_INTERNO,
        cenario={"sem": ("configuracao",)},
    ),
    # ---------------------- POST /v1/admin/titulares/{cliente_pseudo}/eliminacao
    Caso("eliminar_titular", 200, "administrador", Pedido("POST", ELIMINACAO, CAB_ADMIN)),
    Caso(
        "eliminar_titular",
        400,
        "pseudonimo-fora-do-formato",
        Pedido("POST", "/v1/admin/titulares/cp1_curto/eliminacao", CAB_ADMIN),
        CodigoErro.REQUISICAO_INVALIDA,
    ),
    Caso(
        "eliminar_titular",
        401,
        "sem-identidade",
        Pedido("POST", ELIMINACAO, {}),
        CodigoErro.NAO_AUTENTICADO,
    ),
    Caso(
        "eliminar_titular",
        403,
        "seller",
        Pedido("POST", ELIMINACAO, CAB_SELLER),
        CodigoErro.ACESSO_NEGADO,
    ),
    Caso(
        "eliminar_titular",
        429,
        "limite-excedido",
        Pedido("POST", ELIMINACAO, CAB_ADMIN),
        CodigoErro.LIMITE_EXCEDIDO,
        previas=(Pedido("GET", "/v1/sellers", CAB_ADMIN),),
        cenario={"limite": 1},
    ),
    Caso(
        "eliminar_titular",
        500,
        "sem-servico-de-eliminacao",
        Pedido("POST", ELIMINACAO, CAB_ADMIN),
        CodigoErro.ERRO_INTERNO,
        cenario={"sem": ("servico_eliminacao",)},
    ),
    # ------------------------------------------------------- POST /v1/agentes/amigao/analises
    Caso("gerar_analise_amigao", 200, "card-completo", Pedido("POST", ANALISE, corpo=formulario())),
    Caso(
        "gerar_analise_amigao",
        200,
        "cadastro-invalido-em-s1",
        Pedido("POST", ANALISE, corpo=formulario(preco=-1)),
    ),
    Caso(
        "gerar_analise_amigao",
        400,
        "corpo-nao-e-json",
        Pedido("POST", ANALISE, bruto=b"{nao-json"),
        CodigoErro.REQUISICAO_INVALIDA,
        corpo_valido=False,
    ),
    Caso(
        "gerar_analise_amigao",
        401,
        "sem-identidade",
        Pedido("POST", ANALISE, {}, formulario()),
        CodigoErro.NAO_AUTENTICADO,
    ),
    Caso(
        "gerar_analise_amigao",
        403,
        "outro-seller",
        Pedido("POST", ANALISE, CAB_OUTRO, formulario()),
        CodigoErro.ACESSO_NEGADO,
    ),
    Caso(
        "gerar_analise_amigao",
        409,
        "agente-desabilitado",
        Pedido("POST", ANALISE, corpo=formulario()),
        CodigoErro.AGENTE_DESABILITADO,
        cenario={"amigao_desabilitado": True},
    ),
    Caso(
        "gerar_analise_amigao",
        429,
        "limite-excedido",
        Pedido("POST", ANALISE, corpo=formulario()),
        CodigoErro.LIMITE_EXCEDIDO,
        previas=(LISTAR_SELLERS,),
        cenario={"limite": 1},
    ),
    Caso(
        "gerar_analise_amigao",
        500,
        "sem-servico",
        Pedido("POST", ANALISE, corpo=formulario()),
        CodigoErro.ERRO_INTERNO,
        cenario={"sem": ("servico_amigao",)},
    ),
    Caso(
        "gerar_analise_amigao",
        500,
        "falha-de-etapa-sql",
        Pedido("POST", ANALISE, corpo=formulario()),
        CodigoErro.ERRO_INTERNO,
        cenario={"amigao_falha_sql": True},
    ),
    # ------------------------------------------------------- POST /v1/agentes/{agente}/chat
    Caso(
        "conversar_com_agente",
        200,
        "resposta-do-modelo",
        Pedido("POST", CHAT, corpo=PERGUNTA),
        previas=(GERAR_ANALISE,),
        streaming=True,
    ),
    Caso(
        "conversar_com_agente",
        200,
        "sem-analise",
        Pedido("POST", CHAT, corpo=PERGUNTA),
        streaming=True,
    ),
    Caso(
        "conversar_com_agente",
        400,
        "corpo-nao-e-json",
        Pedido("POST", CHAT, bruto=b"{nao-json"),
        CodigoErro.REQUISICAO_INVALIDA,
        corpo_valido=False,
    ),
    Caso(
        "conversar_com_agente",
        400,
        "campo-fora-do-contrato",
        Pedido("POST", CHAT, corpo={**PERGUNTA, "extra": 1}),
        CodigoErro.REQUISICAO_INVALIDA,
        corpo_valido=False,
    ),
    Caso(
        "conversar_com_agente",
        400,
        "mensagem-longa-demais",
        Pedido("POST", CHAT, corpo={**PERGUNTA, "mensagem": "a" * 1001}),
        CodigoErro.REQUISICAO_INVALIDA,
        motivo="mensagem_longa_demais",
        corpo_valido=False,
    ),
    Caso(
        "conversar_com_agente",
        400,
        "mensagem-so-com-espacos",
        Pedido("POST", CHAT, corpo={**PERGUNTA, "mensagem": "   "}),
        CodigoErro.REQUISICAO_INVALIDA,
        motivo="mensagem_vazia",
    ),
    Caso(
        "conversar_com_agente",
        401,
        "sem-identidade",
        Pedido("POST", CHAT, {}, PERGUNTA),
        CodigoErro.NAO_AUTENTICADO,
    ),
    Caso(
        "conversar_com_agente",
        403,
        "outro-seller",
        Pedido("POST", CHAT, CAB_OUTRO, PERGUNTA),
        CodigoErro.ACESSO_NEGADO,
    ),
    Caso(
        "conversar_com_agente",
        403,
        "administrador",
        Pedido("POST", CHAT, CAB_ADMIN, PERGUNTA),
        CodigoErro.ACESSO_NEGADO,
    ),
    Caso(
        "conversar_com_agente",
        404,
        "agente-sem-chat",
        # Os quatro agentes têm chat desde a 20.7: o 404 é a instalação sem o chat de um deles.
        Pedido("POST", "/v1/agentes/reativacao/chat", corpo=PERGUNTA),
        CodigoErro.RECURSO_NAO_ENCONTRADO,
        cenario={"chat_sem": ("reativacao",)},
    ),
    Caso(
        "conversar_com_agente",
        409,
        "agente-desabilitado",
        Pedido("POST", CHAT, corpo=PERGUNTA),
        CodigoErro.AGENTE_DESABILITADO,
        cenario={"amigao_desabilitado": True},
    ),
    Caso(
        "conversar_com_agente",
        429,
        "limite-excedido",
        Pedido("POST", CHAT, corpo=PERGUNTA),
        CodigoErro.LIMITE_EXCEDIDO,
        previas=(LISTAR_SELLERS,),
        cenario={"limite": 1},
    ),
    Caso(
        "conversar_com_agente",
        500,
        "sem-servico",
        Pedido("POST", CHAT, corpo=PERGUNTA),
        CodigoErro.ERRO_INTERNO,
        cenario={"sem": ("servico_chat",)},
    ),
    # ----------------------------------------------- POST /v1/reviews/casos/{id}/rascunhos
    Caso("gerar_rascunho_caso", 201, "depois-de-rejeitar", GERAR_RASCUNHO, previas=(REJEITAR,)),
    Caso(
        "gerar_rascunho_caso",
        201,
        "s7-reprova-e-descarta",
        GERAR_RASCUNHO,
        previas=(REJEITAR,),
        cenario={"rascunho_s7_reprova": True},
    ),
    Caso(
        "gerar_rascunho_caso",
        401,
        "sem-identidade",
        Pedido("POST", RASCUNHO, {}),
        CodigoErro.NAO_AUTENTICADO,
    ),
    Caso(
        "gerar_rascunho_caso",
        403,
        "administrador",
        Pedido("POST", RASCUNHO, CAB_ADMIN),
        CodigoErro.ACESSO_NEGADO,
    ),
    Caso(
        "gerar_rascunho_caso",
        404,
        "caso-inexistente",
        Pedido("POST", "/v1/reviews/casos/caso-9999/rascunhos"),
        CodigoErro.RECURSO_NAO_ENCONTRADO,
    ),
    Caso(
        "gerar_rascunho_caso",
        404,
        "caso-de-outro-seller",
        Pedido("POST", RASCUNHO, CAB_OUTRO),
        CodigoErro.RECURSO_NAO_ENCONTRADO,
    ),
    Caso(
        "gerar_rascunho_caso",
        409,
        "card-mudou-entre-a-leitura-e-o-registro",
        GERAR_RASCUNHO,
        CodigoErro.CONFLITO_VERSAO,
        motivo="versao_desatualizada",
        previas=(REJEITAR,),
        cenario={"rascunho_corrida": True},
    ),
    Caso(
        "gerar_rascunho_caso",
        422,
        "rascunho-ativo",
        GERAR_RASCUNHO,
        CodigoErro.ACAO_NAO_PERMITIDA,
        motivo="fora_de_acoes_permitidas",
    ),
    Caso(
        "gerar_rascunho_caso",
        429,
        "limite-excedido",
        GERAR_RASCUNHO,
        CodigoErro.LIMITE_EXCEDIDO,
        previas=(LISTAR_SELLERS,),
        cenario={"limite": 1},
    ),
    Caso(
        "gerar_rascunho_caso",
        500,
        "sem-servico",
        GERAR_RASCUNHO,
        CodigoErro.ERRO_INTERNO,
        cenario={"sem": ("servico_rascunhos",)},
    ),
    Caso(
        "gerar_rascunho_caso",
        500,
        "s6-sem-rascunho",
        GERAR_RASCUNHO,
        CodigoErro.ERRO_INTERNO,
        previas=(REJEITAR,),
        cenario={"rascunho_s6_degradado": True},
    ),
    # ------------------------------------------------------------------ GET /v1/reviews/casos
    Caso("listar_casos_reviews", 200, "seller", Pedido("GET", CASOS_REVIEWS)),
    Caso(
        "listar_casos_reviews",
        200,
        "filtros-e-pagina",
        Pedido("GET", CASOS_REVIEWS + "?tipo=mensagem&severidade=alta&status=escalado&limite=1"),
    ),
    Caso(
        "listar_casos_reviews",
        200,
        "administrador-com-seller",
        Pedido("GET", CASOS_REVIEWS + "?seller_id=" + SELLER, CAB_ADMIN),
    ),
    Caso(
        "listar_casos_reviews",
        400,
        "limite-fora-da-faixa",
        Pedido("GET", CASOS_REVIEWS + "?limite=0"),
        CodigoErro.REQUISICAO_INVALIDA,
    ),
    Caso(
        "listar_casos_reviews",
        400,
        "filtro-fora-do-enum",
        Pedido("GET", CASOS_REVIEWS + "?severidade=critica"),
        CodigoErro.REQUISICAO_INVALIDA,
    ),
    Caso(
        "listar_casos_reviews",
        400,
        "cursor-desconhecido",
        Pedido("GET", CASOS_REVIEWS + "?cursor=lixo"),
        CodigoErro.REQUISICAO_INVALIDA,
        motivo="nao_reconhecido",
    ),
    Caso(
        "listar_casos_reviews",
        400,
        "administrador-sem-seller",
        Pedido("GET", CASOS_REVIEWS, CAB_ADMIN),
        CodigoErro.REQUISICAO_INVALIDA,
        motivo="obrigatorio_para_administrador",
    ),
    Caso(
        "listar_casos_reviews",
        401,
        "sem-identidade",
        Pedido("GET", CASOS_REVIEWS, {}),
        CodigoErro.NAO_AUTENTICADO,
    ),
    Caso(
        "listar_casos_reviews",
        403,
        "seller-de-outro-seller",
        Pedido("GET", CASOS_REVIEWS + "?seller_id=" + OUTRO_SELLER),
        CodigoErro.ACESSO_NEGADO,
    ),
    Caso(
        "listar_casos_reviews",
        429,
        "limite-excedido",
        Pedido("GET", CASOS_REVIEWS),
        CodigoErro.LIMITE_EXCEDIDO,
        previas=(LISTAR_SELLERS,),
        cenario={"limite": 1},
    ),
    Caso(
        "listar_casos_reviews",
        500,
        "sem-servico",
        Pedido("GET", CASOS_REVIEWS),
        CodigoErro.ERRO_INTERNO,
        cenario={"sem": ("servico_casos",)},
    ),
    # --------------------------------------------------------------- GET /v1/reviews/casos/{id}
    Caso("obter_caso_review", 200, "seller", Pedido("GET", CASOS_REVIEWS + "/caso-0001")),
    Caso("obter_caso_review", 200, "escalado", Pedido("GET", CASOS_REVIEWS + "/caso-0002")),
    Caso(
        "obter_caso_review",
        200,
        "administrador",
        Pedido("GET", CASOS_REVIEWS + "/caso-0003", CAB_ADMIN),
    ),
    Caso(
        "obter_caso_review",
        401,
        "sem-identidade",
        Pedido("GET", CASOS_REVIEWS + "/caso-0001", {}),
        CodigoErro.NAO_AUTENTICADO,
    ),
    Caso(
        "obter_caso_review",
        404,
        "caso-inexistente",
        Pedido("GET", CASOS_REVIEWS + "/caso-9999"),
        CodigoErro.RECURSO_NAO_ENCONTRADO,
    ),
    Caso(
        "obter_caso_review",
        404,
        "caso-de-outro-seller",
        Pedido("GET", CASOS_REVIEWS + "/caso-0003"),
        CodigoErro.RECURSO_NAO_ENCONTRADO,
    ),
    Caso(
        "obter_caso_review",
        429,
        "limite-excedido",
        Pedido("GET", CASOS_REVIEWS + "/caso-0001"),
        CodigoErro.LIMITE_EXCEDIDO,
        previas=(LISTAR_SELLERS,),
        cenario={"limite": 1},
    ),
    Caso(
        "obter_caso_review",
        500,
        "sem-servico",
        Pedido("GET", CASOS_REVIEWS + "/caso-0001"),
        CodigoErro.ERRO_INTERNO,
        cenario={"sem": ("servico_casos",)},
    ),
    # ------------------------------------------------------- GET /v1/mercado/oportunidades
    Caso("listar_oportunidades_mercado", 200, "assinante", Pedido("GET", OPORTUNIDADES)),
    Caso(
        "listar_oportunidades_mercado",
        200,
        "nao-assinante",
        Pedido("GET", OPORTUNIDADES, CAB_OUTRO),
    ),
    Caso(
        "listar_oportunidades_mercado",
        200,
        "administrador-com-seller",
        Pedido("GET", OPORTUNIDADES + "?seller_id=" + SELLER, CAB_ADMIN),
    ),
    Caso(
        "listar_oportunidades_mercado",
        400,
        "administrador-sem-seller",
        Pedido("GET", OPORTUNIDADES, CAB_ADMIN),
        CodigoErro.REQUISICAO_INVALIDA,
        motivo="obrigatorio_para_administrador",
    ),
    Caso(
        "listar_oportunidades_mercado",
        401,
        "sem-identidade",
        Pedido("GET", OPORTUNIDADES, {}),
        CodigoErro.NAO_AUTENTICADO,
    ),
    Caso(
        "listar_oportunidades_mercado",
        403,
        "seller-de-outro-seller",
        Pedido("GET", OPORTUNIDADES + "?seller_id=" + OUTRO_SELLER),
        CodigoErro.ACESSO_NEGADO,
    ),
    Caso(
        "listar_oportunidades_mercado",
        409,
        "agente-desabilitado",
        Pedido("GET", OPORTUNIDADES),
        CodigoErro.AGENTE_DESABILITADO,
        cenario={"mercado_desabilitado": True},
    ),
    Caso(
        "listar_oportunidades_mercado",
        429,
        "limite-excedido",
        Pedido("GET", OPORTUNIDADES),
        CodigoErro.LIMITE_EXCEDIDO,
        previas=(LISTAR_SELLERS,),
        cenario={"limite": 1},
    ),
    Caso(
        "listar_oportunidades_mercado",
        500,
        "sem-servico",
        Pedido("GET", OPORTUNIDADES),
        CodigoErro.ERRO_INTERNO,
        cenario={"sem": ("servico_mercado",)},
    ),
    # --------------------------------------------------- GET /v1/mercado/relatorio-semanal
    Caso("obter_relatorio_semanal", 200, "assinante", Pedido("GET", RELATORIO_SEMANAL)),
    Caso(
        "obter_relatorio_semanal",
        200,
        "administrador-com-seller",
        Pedido("GET", RELATORIO_SEMANAL + "?seller_id=" + SELLER, CAB_ADMIN),
    ),
    Caso(
        "obter_relatorio_semanal",
        400,
        "administrador-sem-seller",
        Pedido("GET", RELATORIO_SEMANAL, CAB_ADMIN),
        CodigoErro.REQUISICAO_INVALIDA,
        motivo="obrigatorio_para_administrador",
    ),
    Caso(
        "obter_relatorio_semanal",
        401,
        "sem-identidade",
        Pedido("GET", RELATORIO_SEMANAL, {}),
        CodigoErro.NAO_AUTENTICADO,
    ),
    Caso(
        "obter_relatorio_semanal",
        403,
        "seller-de-outro-seller",
        Pedido("GET", RELATORIO_SEMANAL + "?seller_id=" + OUTRO_SELLER),
        CodigoErro.ACESSO_NEGADO,
    ),
    Caso(
        "obter_relatorio_semanal",
        404,
        "sem-relatorio",
        Pedido("GET", RELATORIO_SEMANAL),
        CodigoErro.RECURSO_NAO_ENCONTRADO,
        cenario={"mercado_sem_relatorio": True},
    ),
    Caso(
        "obter_relatorio_semanal",
        404,
        "nao-assinante",
        Pedido("GET", RELATORIO_SEMANAL, CAB_OUTRO),
        CodigoErro.RECURSO_NAO_ENCONTRADO,
    ),
    Caso(
        "obter_relatorio_semanal",
        429,
        "limite-excedido",
        Pedido("GET", RELATORIO_SEMANAL),
        CodigoErro.LIMITE_EXCEDIDO,
        previas=(LISTAR_SELLERS,),
        cenario={"limite": 1},
    ),
    Caso(
        "obter_relatorio_semanal",
        500,
        "sem-servico",
        Pedido("GET", RELATORIO_SEMANAL),
        CodigoErro.ERRO_INTERNO,
        cenario={"sem": ("servico_mercado",)},
    ),
    # ------------------------------------------------------- GET /v1/reativacao/fila
    Caso("listar_fila_reativacao", 200, "elegiveis", Pedido("GET", FILA_REATIVACAO)),
    Caso(
        "listar_fila_reativacao",
        200,
        "excluidos",
        Pedido("GET", FILA_REATIVACAO + "?status=excluido"),
    ),
    Caso(
        "listar_fila_reativacao",
        200,
        "nao-assinante",
        Pedido("GET", FILA_REATIVACAO, CAB_OUTRO),
    ),
    Caso(
        "listar_fila_reativacao",
        200,
        "administrador-com-seller",
        Pedido("GET", FILA_REATIVACAO + "?seller_id=" + SELLER, CAB_ADMIN),
    ),
    Caso(
        "listar_fila_reativacao",
        400,
        "administrador-sem-seller",
        Pedido("GET", FILA_REATIVACAO, CAB_ADMIN),
        CodigoErro.REQUISICAO_INVALIDA,
        motivo="obrigatorio_para_administrador",
    ),
    Caso(
        "listar_fila_reativacao",
        400,
        "cursor-desconhecido",
        Pedido("GET", FILA_REATIVACAO + "?cursor=xyz"),
        CodigoErro.REQUISICAO_INVALIDA,
        motivo="nao_reconhecido",
    ),
    Caso(
        "listar_fila_reativacao",
        401,
        "sem-identidade",
        Pedido("GET", FILA_REATIVACAO, {}),
        CodigoErro.NAO_AUTENTICADO,
    ),
    Caso(
        "listar_fila_reativacao",
        403,
        "seller-de-outro-seller",
        Pedido("GET", FILA_REATIVACAO + "?seller_id=" + OUTRO_SELLER),
        CodigoErro.ACESSO_NEGADO,
    ),
    Caso(
        "listar_fila_reativacao",
        409,
        "agente-desabilitado",
        Pedido("GET", FILA_REATIVACAO),
        CodigoErro.AGENTE_DESABILITADO,
        cenario={"reativacao_desabilitada": True},
    ),
    Caso(
        "listar_fila_reativacao",
        429,
        "limite-excedido",
        Pedido("GET", FILA_REATIVACAO),
        CodigoErro.LIMITE_EXCEDIDO,
        previas=(LISTAR_SELLERS,),
        cenario={"limite": 1},
    ),
    Caso(
        "listar_fila_reativacao",
        500,
        "sem-servico",
        Pedido("GET", FILA_REATIVACAO),
        CodigoErro.ERRO_INTERNO,
        cenario={"sem": ("servico_reativacao",)},
    ),
    # ------------------------------------------------------- GET /v1/reativacao/resumo
    Caso("obter_resumo_reativacao", 200, "seller", Pedido("GET", RESUMO_REATIVACAO)),
    Caso(
        "obter_resumo_reativacao",
        200,
        "administrador-com-seller",
        Pedido("GET", RESUMO_REATIVACAO + "?seller_id=" + SELLER, CAB_ADMIN),
    ),
    Caso(
        "obter_resumo_reativacao",
        400,
        "administrador-sem-seller",
        Pedido("GET", RESUMO_REATIVACAO, CAB_ADMIN),
        CodigoErro.REQUISICAO_INVALIDA,
        motivo="obrigatorio_para_administrador",
    ),
    Caso(
        "obter_resumo_reativacao",
        401,
        "sem-identidade",
        Pedido("GET", RESUMO_REATIVACAO, {}),
        CodigoErro.NAO_AUTENTICADO,
    ),
    Caso(
        "obter_resumo_reativacao",
        403,
        "seller-de-outro-seller",
        Pedido("GET", RESUMO_REATIVACAO + "?seller_id=" + OUTRO_SELLER),
        CodigoErro.ACESSO_NEGADO,
    ),
    Caso(
        "obter_resumo_reativacao",
        409,
        "agente-desabilitado",
        Pedido("GET", RESUMO_REATIVACAO),
        CodigoErro.AGENTE_DESABILITADO,
        cenario={"reativacao_desabilitada": True},
    ),
    Caso(
        "obter_resumo_reativacao",
        429,
        "limite-excedido",
        Pedido("GET", RESUMO_REATIVACAO),
        CodigoErro.LIMITE_EXCEDIDO,
        previas=(LISTAR_SELLERS,),
        cenario={"limite": 1},
    ),
    Caso(
        "obter_resumo_reativacao",
        500,
        "sem-servico",
        Pedido("GET", RESUMO_REATIVACAO),
        CodigoErro.ERRO_INTERNO,
        cenario={"sem": ("servico_reativacao",)},
    ),
    # ------------------------------------------------------------------ GET /v1/metricas
    Caso("consultar_metricas", 200, "todos", Pedido("GET", METRICAS, CAB_ADMIN)),
    Caso(
        "consultar_metricas",
        200,
        "reativacao-no-mes",
        Pedido("GET", METRICAS + "?agente=reativacao&periodo=2018-10", CAB_ADMIN),
    ),
    Caso(
        "consultar_metricas",
        400,
        "periodo-malformado",
        Pedido("GET", METRICAS + "?periodo=2018-13", CAB_ADMIN),
        CodigoErro.REQUISICAO_INVALIDA,
        corpo_valido=False,
    ),
    Caso(
        "consultar_metricas",
        401,
        "sem-identidade",
        Pedido("GET", METRICAS, {}),
        CodigoErro.NAO_AUTENTICADO,
    ),
    Caso(
        "consultar_metricas",
        403,
        "seller",
        Pedido("GET", METRICAS),
        CodigoErro.ACESSO_NEGADO,
    ),
    Caso(
        "consultar_metricas",
        429,
        "limite-excedido",
        Pedido("GET", METRICAS, CAB_ADMIN),
        CodigoErro.LIMITE_EXCEDIDO,
        previas=(Pedido("GET", "/v1/sellers", CAB_ADMIN),),
        cenario={"limite": 1},
    ),
    Caso(
        "consultar_metricas",
        500,
        "sem-servico",
        Pedido("GET", METRICAS, CAB_ADMIN),
        CodigoErro.ERRO_INTERNO,
        cenario={"sem": ("servico_metricas",)},
    ),
    # ------------------------------------------------------- GET /v1/admin/orcamento-llm
    Caso("consultar_orcamento_llm", 200, "todos", Pedido("GET", ORCAMENTO_LLM, CAB_ADMIN)),
    Caso(
        "consultar_orcamento_llm",
        200,
        "por-agente",
        Pedido("GET", ORCAMENTO_LLM + "?agente=reativacao", CAB_ADMIN),
    ),
    Caso(
        "consultar_orcamento_llm",
        400,
        "agente-desconhecido",
        Pedido("GET", ORCAMENTO_LLM + "?agente=chat", CAB_ADMIN),
        CodigoErro.REQUISICAO_INVALIDA,
        corpo_valido=False,
    ),
    Caso(
        "consultar_orcamento_llm",
        401,
        "sem-identidade",
        Pedido("GET", ORCAMENTO_LLM, {}),
        CodigoErro.NAO_AUTENTICADO,
    ),
    Caso(
        "consultar_orcamento_llm",
        403,
        "seller",
        Pedido("GET", ORCAMENTO_LLM),
        CodigoErro.ACESSO_NEGADO,
    ),
    Caso(
        "consultar_orcamento_llm",
        404,
        "agente-sem-orcamento",
        Pedido("GET", ORCAMENTO_LLM + "?agente=mercado", CAB_ADMIN),
        CodigoErro.RECURSO_NAO_ENCONTRADO,
    ),
    Caso(
        "consultar_orcamento_llm",
        429,
        "limite-excedido",
        Pedido("GET", ORCAMENTO_LLM, CAB_ADMIN),
        CodigoErro.LIMITE_EXCEDIDO,
        previas=(Pedido("GET", "/v1/sellers", CAB_ADMIN),),
        cenario={"limite": 1},
    ),
    Caso(
        "consultar_orcamento_llm",
        500,
        "sem-servico",
        Pedido("GET", ORCAMENTO_LLM, CAB_ADMIN),
        CodigoErro.ERRO_INTERNO,
        cenario={"sem": ("servico_metricas",)},
    ),
    # ------------------------------------------------------------------ GET /v1/indicadores
    Caso("consultar_indicadores", 200, "mes-padrao", Pedido("GET", INDICADORES, CAB_ADMIN)),
    Caso(
        "consultar_indicadores",
        200,
        "periodo",
        Pedido("GET", INDICADORES + "?periodo=2018-09", CAB_ADMIN),
    ),
    Caso(
        "consultar_indicadores",
        400,
        "periodo-malformado",
        Pedido("GET", INDICADORES + "?periodo=2018-13", CAB_ADMIN),
        CodigoErro.REQUISICAO_INVALIDA,
        corpo_valido=False,
    ),
    Caso(
        "consultar_indicadores",
        401,
        "sem-identidade",
        Pedido("GET", INDICADORES, {}),
        CodigoErro.NAO_AUTENTICADO,
    ),
    Caso(
        "consultar_indicadores",
        403,
        "seller",
        Pedido("GET", INDICADORES),
        CodigoErro.ACESSO_NEGADO,
    ),
    Caso(
        "consultar_indicadores",
        429,
        "limite-excedido",
        Pedido("GET", INDICADORES, CAB_ADMIN),
        CodigoErro.LIMITE_EXCEDIDO,
        previas=(Pedido("GET", "/v1/sellers", CAB_ADMIN),),
        cenario={"limite": 1},
    ),
    Caso(
        "consultar_indicadores",
        500,
        "sem-servico",
        Pedido("GET", INDICADORES, CAB_ADMIN),
        CodigoErro.ERRO_INTERNO,
        cenario={"sem": ("servico_indicadores",)},
    ),
    # ------------------------------------------------------------------ GET /v1/inicio
    Caso("obter_inicio", 200, "seller", Pedido("GET", INICIO)),
    Caso("obter_inicio", 200, "administrador", Pedido("GET", INICIO, CAB_ADMIN)),
    Caso(
        "obter_inicio",
        400,
        "sem-seller-id",
        Pedido("GET", "/v1/inicio"),
        CodigoErro.REQUISICAO_INVALIDA,
        corpo_valido=False,
    ),
    Caso(
        "obter_inicio",
        401,
        "sem-identidade",
        Pedido("GET", INICIO, {}),
        CodigoErro.NAO_AUTENTICADO,
    ),
    Caso(
        "obter_inicio",
        403,
        "outro-seller",
        Pedido("GET", INICIO, CAB_OUTRO),
        CodigoErro.ACESSO_NEGADO,
    ),
    Caso(
        "obter_inicio",
        404,
        "seller-fora-da-carga",
        Pedido("GET", "/v1/inicio?seller_id=seller_999", CAB_ADMIN),
        CodigoErro.RECURSO_NAO_ENCONTRADO,
    ),
    Caso(
        "obter_inicio",
        429,
        "limite-excedido",
        Pedido("GET", INICIO),
        CodigoErro.LIMITE_EXCEDIDO,
        previas=(LISTAR_SELLERS,),
        cenario={"limite": 1},
    ),
    Caso(
        "obter_inicio",
        500,
        "sem-servico",
        Pedido("GET", INICIO),
        CodigoErro.ERRO_INTERNO,
        cenario={"sem": ("servico_indicadores",)},
    ),
    # ------------------------------------- GET /v1/reativacao/mensagens/{cliente_pseudo}
    Caso("obter_mensagem_reativacao", 200, "sugerida", Pedido("GET", MENSAGEM_REATIVACAO)),
    Caso(
        "obter_mensagem_reativacao",
        200,
        "administrador-com-seller",
        Pedido("GET", MENSAGEM_REATIVACAO + "?seller_id=" + SELLER, CAB_ADMIN),
    ),
    Caso(
        "obter_mensagem_reativacao",
        400,
        "pseudonimo-fora-do-formato",
        Pedido("GET", "/v1/reativacao/mensagens/cliente-1"),
        CodigoErro.REQUISICAO_INVALIDA,
    ),
    Caso(
        "obter_mensagem_reativacao",
        401,
        "sem-identidade",
        Pedido("GET", MENSAGEM_REATIVACAO, {}),
        CodigoErro.NAO_AUTENTICADO,
    ),
    Caso(
        "obter_mensagem_reativacao",
        403,
        "seller-de-outro-seller",
        Pedido("GET", MENSAGEM_REATIVACAO + "?seller_id=" + OUTRO_SELLER),
        CodigoErro.ACESSO_NEGADO,
    ),
    Caso(
        "obter_mensagem_reativacao",
        404,
        "cliente-do-controle",
        Pedido("GET", MENSAGEM_CONTROLE),
        CodigoErro.RECURSO_NAO_ENCONTRADO,
    ),
    Caso(
        "obter_mensagem_reativacao",
        409,
        "agente-desabilitado",
        Pedido("GET", MENSAGEM_REATIVACAO),
        CodigoErro.AGENTE_DESABILITADO,
        cenario={"reativacao_desabilitada": True},
    ),
    Caso(
        "obter_mensagem_reativacao",
        429,
        "limite-excedido",
        Pedido("GET", MENSAGEM_REATIVACAO),
        CodigoErro.LIMITE_EXCEDIDO,
        previas=(LISTAR_SELLERS,),
        cenario={"limite": 1},
    ),
    Caso(
        "obter_mensagem_reativacao",
        500,
        "sem-servico",
        Pedido("GET", MENSAGEM_REATIVACAO),
        CodigoErro.ERRO_INTERNO,
        cenario={"sem": ("servico_reativacao",)},
    ),
    *CASOS_LOG_E_ANALISE,
    *CASOS_PAINEL,
    *CASOS_PDCA,
    # ------------------------------------------------------------------ GET /v1/openapi.json
    Caso("obter_openapi", 200, "sem-identidade", Pedido("GET", "/v1/openapi.json", {})),
    Caso("obter_openapi", 200, "seller", Pedido("GET", "/v1/openapi.json")),
    *CASOS_ADMIN,
)


# --------------------------------------------------------------------------- conferências
def rodar(corotina: Awaitable[T]) -> T:
    async def principal() -> T:
        resultado = await corotina
        restantes = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
        assert restantes == [], "nenhuma tarefa da aplicação pode sobreviver ao teste"
        return resultado

    return asyncio.run(principal())


def tipo_de_conteudo(resposta: Resposta) -> str:
    return resposta.cabecalhos.get("content-type", "").split(";")[0].strip()


def conferir_resposta(
    operacao: Operacao,
    resposta: Resposta,
    *,
    status: int,
    codigo: CodigoErro | None = None,
    motivo: str | None = None,
) -> None:
    """Status, tipo de conteúdo, corpo, cabeçalhos e (se erro) ``erro.json`` da resposta."""
    assert resposta.status == status, (operacao.id, resposta.status, resposta.corpo[:300])
    declarada = operacao.respostas.get(resposta.status)
    assert declarada is not None, f"{operacao.id}: o OpenAPI não declara o status {resposta.status}"
    conteudo: Mapping[str, Any] = declarada.get("content", {})
    if conteudo:
        tipo = tipo_de_conteudo(resposta)
        assert tipo in conteudo, f"{operacao.id}: tipo {tipo!r} fora de {sorted(conteudo)}"
        schema = conteudo[tipo].get("schema")
        if schema is not None:
            instancia = resposta.json() if tipo == "application/json" else resposta.corpo.decode()
            assert erros_de_schema_openapi(CONTRATO, schema, instancia) == [], operacao.id
    else:
        assert resposta.corpo == b"", f"{operacao.id}: o OpenAPI não declara corpo"
    for nome, cabecalho in declarada.get("headers", {}).items():
        valor = resposta.cabecalhos.get(nome.lower())
        assert valor is not None, f"{operacao.id}: falta o cabeçalho declarado {nome}"
        tipado: Any = int(valor) if cabecalho["schema"].get("type") == "integer" else valor
        assert erros_de_schema_openapi(CONTRATO, cabecalho["schema"], tipado) == [], nome
    if status >= 400:
        assert codigo is not None
        corpo = conferir_erro_padronizado(resposta, codigo, status)
        assert erros_de_esquema("erro.json", corpo) == []
        assert "Traceback" not in resposta.corpo.decode(), "o erro não pode trazer rastro de pilha"
        if motivo is not None:
            assert corpo["detalhes"][0]["motivo"] == motivo


def abrir_stream(cenario: Cenario, pedido: Pedido) -> Resposta:
    """Abre o SSE, lê o primeiro bloco e fecha. A resposta tem o início do corpo."""

    async def caso() -> Resposta:
        async with cenario.cliente.transmitir(
            pedido.caminho,
            cabecalhos=pedido.cabecalhos,
            metodo=pedido.metodo,
            json_corpo=pedido.json_do_corpo(cenario),
        ) as f:
            return Resposta(f.status, f.cabecalhos, await f.ler_bloco())

    return rodar(caso())


@pytest.mark.parametrize("caso", CASOS, ids=lambda c: c.id)
def test_operacao_implementada_cumpre_o_contrato(caso: Caso) -> None:
    operacao = OPERACOES[caso.operacao]
    pedido = caso.pedido
    assert pedido.metodo == operacao.metodo, "o pedido usa outro método que o da operação"
    assert operacao.aceita_caminho(pedido.caminho), "o pedido não é uma instância do caminho"
    assert caso.status in operacao.respostas, "o caso mira um status que o OpenAPI não declara"
    cenario = Cenario(**caso.cenario)
    for previa in caso.previas:
        assert previa.enviar(cenario).status == 200
    if caso.corpo_valido and operacao.schema_do_corpo is not None:
        corpo = pedido.json_do_corpo(cenario)
        violacoes = erros_de_schema_openapi(CONTRATO, operacao.schema_do_corpo, corpo)
        assert violacoes == [], "o corpo do teste não respeita o schema da requisição"
    resposta = abrir_stream(cenario, pedido) if caso.streaming else pedido.enviar(cenario)
    conferir_resposta(
        operacao, resposta, status=caso.status, codigo=caso.codigo, motivo=caso.motivo
    )


def test_resposta_200_de_acao_traz_card_no_esquema_card_1_1_em_modo_simulado() -> None:
    cenario = Cenario()
    resposta = pedido_acao(acao("ignorar_recomendacao", AMIGAO)).enviar(cenario)
    assert resposta.status == 200
    card = resposta.json()["card"]
    assert erros_de_esquema("esquema_card/card.json", card) == []
    assert (card["versao_esquema"], card["modo_simulado"]) == ("1.1", True)
    assert card["versao_card"] == 4 and card["estado"] == "decidido"


def test_contexto_informa_o_modo_simulado() -> None:
    corpo = Pedido("GET", CONTEXTO).enviar(Cenario()).json()
    assert corpo["modo_simulado"] is True and corpo["modo_autenticacao"] == "simulado"


# --------------------------------------------------------------------------- cobertura
def divergencias_de_cobertura(
    *,
    openapi: frozenset[tuple[str, str]],
    pendentes: frozenset[tuple[str, str]],
    cobertas: frozenset[tuple[str, str]],
    registradas: frozenset[tuple[str, str]],
) -> list[str]:
    """Problemas entre o OpenAPI, a lista de pendentes, os casos e as rotas da aplicação."""
    problemas: list[str] = []
    for rota in sorted(pendentes - openapi):
        problemas.append(f"{rota}: sumiu do OpenAPI e continua em PENDENTES. Tire da lista.")
    for rota in sorted(registradas - openapi):
        problemas.append(f"{rota}: a aplicação serve a rota e o OpenAPI não a declara.")
    for rota in sorted(pendentes & registradas):
        problemas.append(f"{rota}: já tem rota e continua em PENDENTES. Tire da lista e cubra.")
    for rota in sorted(registradas - pendentes - cobertas):
        problemas.append(f"{rota}: tem rota e não tem caso em CASOS. Cubra a operação.")
    for rota in sorted(cobertas - registradas):
        problemas.append(f"{rota}: tem caso em CASOS e a aplicação não serve a rota.")
    for rota in sorted(openapi - pendentes - cobertas):
        problemas.append(f"{rota}: nem pendente nem coberta. Classifique a operação nova.")
    return problemas


def rotas_da_aplicacao(app: FastAPI) -> frozenset[tuple[str, str]]:
    """Operações que a aplicação serve, lidas das rotas dela e não do contrato versionado.

    O FastAPI embrulha cada ``include_router`` em um objeto lazy, então ``app.routes`` só mostra as
    rotas declaradas direto na aplicação. ``app.openapi()`` percorre todas (e é o documento que o
    FastAPI geraria, que a aplicação não publica). A rota do contrato, fora do schema do FastAPI,
    entra pela lista de rotas diretas.
    """
    registradas: set[tuple[str, str]] = set()
    for caminho, item in app.openapi()["paths"].items():
        registradas |= {(m.upper(), caminho) for m in item if m in METODOS_HTTP}
    for rota in app.routes:
        caminho = getattr(rota, "path", None)
        if caminho is not None:
            registradas |= {
                (m, caminho) for m in getattr(rota, "methods", ()) if m.lower() in METODOS_HTTP
            }
    return frozenset(registradas)


COBERTAS: Final = frozenset(OPERACOES[c.operacao].rota for c in CASOS)


def test_operacoes_do_openapi_estao_cobertas_ou_pendentes_e_a_lista_bate_com_as_rotas() -> None:
    registradas = rotas_da_aplicacao(Cenario().app)
    assert registradas, "a aplicação não registrou nenhuma rota"
    assert (
        divergencias_de_cobertura(
            openapi=ROTAS_DO_CONTRATO,
            pendentes=PENDENTES,
            cobertas=COBERTAS,
            registradas=registradas,
        )
        == []
    )


def test_guarda_reprova_operacao_que_saiu_dos_pendentes_sem_cobertura() -> None:
    openapi = frozenset({("GET", "/v1/a"), ("GET", "/v1/b")})
    problemas = divergencias_de_cobertura(
        openapi=openapi,
        pendentes=frozenset({("GET", "/v1/b")}),
        cobertas=frozenset(),
        registradas=frozenset({("GET", "/v1/a")}),
    )
    assert any("('GET', '/v1/a')" in p and "não tem caso" in p for p in problemas)


def test_guarda_reprova_operacao_que_sumiu_do_openapi_sem_sair_dos_pendentes() -> None:
    problemas = divergencias_de_cobertura(
        openapi=frozenset({("GET", "/v1/a")}),
        pendentes=frozenset({("GET", "/v1/b")}),
        cobertas=frozenset({("GET", "/v1/a")}),
        registradas=frozenset({("GET", "/v1/a")}),
    )
    assert any("('GET', '/v1/b')" in p and "sumiu do OpenAPI" in p for p in problemas)


def test_guarda_reprova_rota_implementada_que_continua_nos_pendentes() -> None:
    problemas = divergencias_de_cobertura(
        openapi=frozenset({("GET", "/v1/a")}),
        pendentes=frozenset({("GET", "/v1/a")}),
        cobertas=frozenset({("GET", "/v1/a")}),
        registradas=frozenset({("GET", "/v1/a")}),
    )
    assert any("continua em PENDENTES" in p for p in problemas)


def test_guarda_reprova_operacao_nova_sem_classificacao_e_rota_fora_do_openapi() -> None:
    problemas = divergencias_de_cobertura(
        openapi=frozenset({("GET", "/v1/a")}),
        pendentes=frozenset(),
        cobertas=frozenset(),
        registradas=frozenset({("GET", "/v1/oculta")}),
    )
    assert any("nem pendente nem coberta" in p for p in problemas)
    assert any("o OpenAPI não a declara" in p for p in problemas)


def lacunas_de_status(
    declarados: set[int], cobertos: set[int], nao_exercitaveis: Mapping[int, str]
) -> list[str]:
    lacunas = [
        f"{s}: declarado e sem caso nem justificativa"
        for s in sorted(declarados - cobertos - set(nao_exercitaveis))
    ]
    lacunas += [
        f"{s}: justificado como inalcançável e tem caso"
        for s in sorted(cobertos & set(nao_exercitaveis))
    ]
    lacunas += [
        f"{s}: justificado e o OpenAPI não o declara"
        for s in sorted(set(nao_exercitaveis) - declarados)
    ]
    lacunas += [f"{s}: caso para status não declarado" for s in sorted(cobertos - declarados)]
    return lacunas


@pytest.mark.parametrize("operacao", sorted({c.operacao for c in CASOS}))
def test_todo_status_declarado_tem_caso_ou_justificativa(operacao: str) -> None:
    declarados = set(OPERACOES[operacao].respostas)
    cobertos = {c.status for c in CASOS if c.operacao == operacao}
    justificados = NAO_EXERCITAVEIS.get(operacao, {})
    assert lacunas_de_status(declarados, cobertos, justificados) == []
    assert all(motivo.strip() for motivo in justificados.values())


def test_justificativas_so_citam_operacoes_implementadas() -> None:
    assert set(NAO_EXERCITAVEIS) <= {c.operacao for c in CASOS}


def test_guarda_de_status_reprova_status_sem_caso_e_justificativa_ociosa() -> None:
    assert lacunas_de_status({200, 404}, {200}, {}) == [
        "404: declarado e sem caso nem justificativa"
    ]
    assert lacunas_de_status({200}, {200}, {200: "x"}) == [
        "200: justificado como inalcançável e tem caso"
    ]


def test_toda_operacao_coberta_tem_caso_de_sucesso_e_de_erro_sem_identidade() -> None:
    for operacao in {c.operacao for c in CASOS}:
        status = {c.status for c in CASOS if c.operacao == operacao}
        assert any(200 <= s < 300 for s in status), operacao
        if operacao != "obter_openapi":  # público, não exige identidade
            assert 401 in status, operacao


# ------------------------------------------------------------------- erros fora das operações
def test_rota_inexistente_responde_404_no_formato_de_erro_do_contrato() -> None:
    resposta = Cenario().cliente.get("/v1/nao-existe", cabecalhos=CAB_SELLER)
    conferir_erro_padronizado(resposta, CodigoErro.RECURSO_NAO_ENCONTRADO, 404)
    assert erros_de_esquema("erro.json", resposta.json()) == []


def test_metodo_nao_permitido_responde_no_formato_de_erro_do_contrato() -> None:
    # O OpenAPI não declara 405 em nenhuma operação e o mapa de status dele não cita o código
    # (REQUISICAO_INVALIDA aparece só com 400). A API devolve 405 com o corpo de erro.json.
    resposta = Cenario().cliente.requisitar("DELETE", "/v1/sellers", cabecalhos=CAB_SELLER)
    corpo = conferir_erro_padronizado(resposta, CodigoErro.REQUISICAO_INVALIDA, 405)
    assert erros_de_esquema("erro.json", corpo) == []
    assert "GET" in resposta.cabecalhos["allow"]


# --------------------------------------------------------------------------- GET /v1/openapi.json
def test_openapi_publicado_e_o_contrato_versionado_e_nao_exige_identidade() -> None:
    resposta = Cenario().cliente.get("/v1/openapi.json")
    assert resposta.status == 200 and tipo_de_conteudo(resposta) == "application/json"
    publicado = resposta.json()
    versionado = yaml.safe_load(CONTRATO_OPENAPI.read_text(encoding="utf-8"))
    assert publicado == json.loads(json.dumps(versionado))
    assert publicado["openapi"].startswith("3.1")
    assert publicado["info"]["version"] == CONTRATO["info"]["version"]
    assert publicado["info"]["x-esquema-card"] == "1.1"


def test_openapi_publicado_nao_conta_no_limite_de_taxa() -> None:
    cenario = Cenario(limite=1)
    assert LISTAR_SELLERS.enviar(cenario).status == 200
    for _ in range(3):
        assert cenario.cliente.get("/v1/openapi.json", cabecalhos=CAB_SELLER).status == 200


# --------------------------------------------------------------------------- SSE
RETRY_MS: Final = int(re.search(r"retry: (\d+)", CONTRATO["info"]["description"]).group(1))  # type: ignore[union-attr]
ID_DE_EVENTO: Final = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")
EVENTOS_SSE: Final[Mapping[str, Mapping[str, Any]]] = CONTRATO["paths"]["/v1/stream/eventos"][
    "get"
]["responses"]["200"]["x-eventos-sse"]


def quadro(bloco: bytes) -> dict[str, str]:
    """Campos de um quadro SSE (``id``, ``event``, ``data``), conferindo o formato linha a linha."""
    texto = bloco.decode("utf-8")
    assert texto.endswith("\n\n") and not texto.endswith("\n\n\n")
    campos: dict[str, str] = {}
    for linha in texto.removesuffix("\n\n").split("\n"):
        nome, separador, valor = linha.partition(": ")
        assert separador and nome in {"id", "event", "data"}, linha
        assert nome not in campos, f"campo {nome} repetido"
        campos[nome] = valor
    return campos


def _schema_do_evento(tipo: str) -> Any:
    return EVENTOS_SSE[tipo]


def _exemplo_do_componente(nome: str) -> dict[str, Any]:
    exemplos: list[dict[str, Any]] = CONTRATO["components"]["schemas"][nome]["examples"]
    return exemplos[0]


ITEM_ANALISE_HUMANA: Final = {
    "id": "ah-0001",
    "sinal": {
        "origem": "amigao",
        "dimensao": "uf",
        "valor": "SP",
        "contagem": 5,
        "janela_dias": 14,
        "limiar": 3,
        "evidencias": ["0b6c4c3e-1d2a-4f8b-9c3d-5e6f7a8b9c0d"],
    },
    "status": "pendente",
    "decisao": None,
    "responsavel": None,
    "ts": "2018-08-20T12:00:00+00:00",
}


@dataclass(frozen=True)
class EventoDeExemplo:
    """Evento de domínio publicado na fonte e a identidade que o recebe."""

    evento: EventoSse
    cabecalhos: Mapping[str, str]


EVENTOS_DE_EXEMPLO: Final[Mapping[str, EventoDeExemplo]] = {
    "card.atualizado": EventoDeExemplo(
        EventoSse("card-a1-v3", "card.atualizado", {"card": exemplo(AMIGAO)}, SELLER), CAB_SELLER
    ),
    "caso.novo": EventoDeExemplo(
        EventoSse("caso-0001", "caso.novo", {"card": exemplo(REVIEW)}, SELLER), CAB_SELLER
    ),
    "fallback.ocorrido": EventoDeExemplo(
        EventoSse(
            "fb-0001",
            "fallback.ocorrido",
            _exemplo_do_componente("EventoFallbackOcorrido"),
            SELLER,
        ),
        CAB_SELLER,
    ),
    "config.versao_mudou": EventoDeExemplo(
        EventoSse(
            "cfg-0001", "config.versao_mudou", _exemplo_do_componente("EventoConfigVersaoMudou")
        ),
        CAB_ADMIN,
    ),
    "analise_humana.nova": EventoDeExemplo(
        EventoSse("ah-evt-0001", "analise_humana.nova", {"item": ITEM_ANALISE_HUMANA}),
        CAB_ADMIN,
    ),
}


def test_eventos_do_contrato_e_eventos_do_teste_sao_os_mesmos() -> None:
    assert set(EVENTOS_SSE) == set(EVENTOS_DE_EXEMPLO) | {"erro"}


def test_sse_abre_com_cabecalhos_retry_e_keepalive_do_contrato() -> None:
    info = CONTRATO["info"]["description"]
    assert f"retry: {RETRY_MS}" in info and "`: keepalive`" in info
    declarada = OPERACOES["assinar_eventos"].respostas[200]["content"]
    cenario = Cenario()

    async def caso() -> None:
        async with cenario.cliente.transmitir("/v1/stream/eventos", cabecalhos=CAB_SELLER) as f:
            assert f.status == 200
            assert f.cabecalhos["content-type"].split(";")[0] in declarada
            assert f.cabecalhos["content-type"] == "text/event-stream; charset=utf-8"
            assert f.cabecalhos["cache-control"] == "no-cache"
            assert f.cabecalhos["x-accel-buffering"] == "no"
            assert f.cabecalhos["x-correlacao"].startswith("c-")
            assert await f.ler_bloco() == f"retry: {RETRY_MS}\n\n".encode()
            cenario.fonte.estourar_intervalo()
            assert await f.ler_bloco() == b": keepalive\n\n"

    rodar(caso())


@pytest.mark.parametrize("tipo", sorted(EVENTOS_DE_EXEMPLO))
def test_evento_sse_tem_o_formato_e_o_schema_que_o_contrato_declara(tipo: str) -> None:
    exemplo_de_evento = EVENTOS_DE_EXEMPLO[tipo]
    cenario = Cenario()

    async def caso() -> bytes:
        caminho = "/v1/stream/eventos"
        async with cenario.cliente.transmitir(
            caminho, cabecalhos=exemplo_de_evento.cabecalhos
        ) as f:
            await f.ler_bloco()
            cenario.fonte.publicar(exemplo_de_evento.evento)
            return await f.ler_bloco()

    campos = quadro(rodar(caso()))
    assert list(campos) == ["id", "event", "data"]
    assert ID_DE_EVENTO.fullmatch(campos["id"]) and campos["event"] == tipo
    dados = json.loads(campos["data"])
    assert erros_de_schema_openapi(CONTRATO, _schema_do_evento(tipo), dados) == []
    if tipo in {"card.atualizado", "caso.novo"}:
        assert list(dados) == ["card"]
        assert erros_de_esquema("esquema_card/card.json", dados["card"]) == []
        assert dados["card"]["versao_esquema"] == "1.1"
        assert dados["card"]["modo_simulado"] is True
        enviado = exemplo_de_evento.evento.dados["card"]
        assert (dados["card"]["card_id"], dados["card"]["versao_card"]) == (
            enviado["card_id"],
            enviado["versao_card"],
        )


def test_card_invalido_nao_sai_no_sse_e_o_evento_seguinte_chega() -> None:
    cenario = Cenario()
    quebrado = exemplo(AMIGAO)
    quebrado["versao_esquema"] = "9.9"

    async def caso() -> dict[str, str]:
        async with cenario.cliente.transmitir("/v1/stream/eventos", cabecalhos=CAB_SELLER) as f:
            await f.ler_bloco()
            cenario.fonte.publicar(
                EventoSse("e-ruim", "card.atualizado", {"card": quebrado}, SELLER)
            )
            cenario.fonte.publicar(EVENTOS_DE_EXEMPLO["card.atualizado"].evento)
            return quadro(await f.ler_bloco())

    assert rodar(caso())["id"] == "card-a1-v3"


def test_falha_no_meio_do_stream_vira_evento_erro_no_schema_de_erro_do_contrato() -> None:
    cenario = Cenario()

    async def caso() -> bytes:
        async with cenario.cliente.transmitir("/v1/stream/eventos", cabecalhos=CAB_SELLER) as f:
            await f.ler_bloco()
            cenario.fonte.falhar_proximo()
            cenario.fonte.estourar_intervalo()
            return await f.ler_bloco()

    bloco = rodar(caso()).decode()
    assert bloco.startswith("event: erro\ndata: ") and bloco.endswith("\n\n")
    corpo = json.loads(bloco.split("data: ", 1)[1])
    assert erros_de_schema_openapi(CONTRATO, _schema_do_evento("erro"), corpo) == []
    assert corpo["codigo"] == "ERRO_INTERNO" and "cp1_" not in bloco


def acao_com_sse_aberto(cenario: Cenario, corpo: dict[str, Any]) -> tuple[Resposta, bytes]:
    """Registra a ação com o stream do seller aberto. Devolve a resposta e o primeiro quadro."""

    async def caso() -> tuple[Resposta, bytes]:
        async with cenario.cliente.transmitir("/v1/stream/eventos", cabecalhos=CAB_SELLER) as f:
            await f.ler_bloco()
            resposta = await cenario.cliente.requisitar_assincrono(
                "POST",
                "/v1/acoes",
                cabecalhos={**CAB_SELLER, "Content-Type": "application/json"},
                corpo=json.dumps(corpo).encode(),
            )
            return resposta, await f.ler_bloco()

    return rodar(caso())


def test_card_da_acao_chega_ao_sse_igual_ao_da_resposta_e_no_esquema_card() -> None:
    resposta, bloco = acao_com_sse_aberto(Cenario(), acao("ignorar_recomendacao", AMIGAO))
    assert resposta.status == 200
    campos = quadro(bloco)
    assert campos["event"] == "card.atualizado" and ID_DE_EVENTO.fullmatch(campos["id"])
    dados = json.loads(campos["data"])
    assert erros_de_schema_openapi(CONTRATO, _schema_do_evento("card.atualizado"), dados) == []
    assert dados["card"] == resposta.json()["card"]
    assert dados["card"]["versao_card"] == 4 and dados["card"]["modo_simulado"] is True


#: ``stream._quadro_evento`` passa o payload por ``omitir_segredos`` (``rotas/stream.py``, linha
#: 141). O padrão de chave de API do contrato de configuração casa 32 hexadecimais isolados, que é
#: o formato do ``order_id`` do Olist, e ``omitir_segredos`` o troca por ``[omitido]`` (padrão em
#: ``observabilidade/log_estruturado.py``, ``_omitir_em_texto``). O Card do evento sai com
#: ``corpo.order_id = "[omitido]"`` e o Card da resposta REST traz o valor real. O contrato diz que
#: o evento leva "o Card inteiro, na versão nova" (``EventoCardAtualizado``), e a reconciliação por
#: ``versao_card`` (R-15) descarta o evento de versão igual, então o Painel guardaria o Card certo
#: ou o errado conforme a ordem de chegada. O schema não pega o defeito porque ``order_id`` é um
#: ``identificador`` genérico. Dono da correção: dev-backend.
def test_card_de_review_no_sse_e_o_card_inteiro_do_contrato() -> None:
    resposta, bloco = acao_com_sse_aberto(
        Cenario(), acao("editar", REVIEW, payload={"texto_editado": TEXTO_BOM})
    )
    assert resposta.status == 200
    dados = json.loads(quadro(bloco)["data"])
    assert dados["card"]["corpo"]["order_id"] == resposta.json()["card"]["corpo"]["order_id"]
    assert dados["card"] == resposta.json()["card"]


def test_caso_novo_no_sse_traz_o_card_inteiro_do_contrato() -> None:
    enviado = EVENTOS_DE_EXEMPLO["caso.novo"]
    cenario = Cenario()

    async def caso() -> bytes:
        async with cenario.cliente.transmitir("/v1/stream/eventos", cabecalhos=CAB_SELLER) as f:
            await f.ler_bloco()
            cenario.fonte.publicar(enviado.evento)
            return await f.ler_bloco()

    card = json.loads(quadro(rodar(caso()))["data"])["card"]
    assert card["corpo"]["order_id"] == enviado.evento.dados["card"]["corpo"]["order_id"]
    assert {"card": card} == enviado.evento.dados


def test_resposta_200_do_amigao_traz_card_no_esquema_card_1_1_em_modo_simulado() -> None:
    cenario = Cenario()
    resposta = Pedido("POST", ANALISE, corpo=formulario()).enviar(cenario)
    assert resposta.status == 200
    card = resposta.json()
    assert erros_de_esquema("esquema_card/card.json", card) == []
    assert (card["tipo"], card["versao_esquema"], card["modo_simulado"]) == ("amigao", "1.1", True)


# ------------------------------------------------------------- Oportunidades (OpenAPI 1.8.0)
SCHEMA_OPORTUNIDADES: Final = CONTRATO["components"]["schemas"]["Oportunidades"]


def _oportunidades_do_cenario(cabecalhos: Mapping[str, str] | None = None) -> dict[str, Any]:
    pedido = Pedido("GET", OPORTUNIDADES, cabecalhos or dict(CAB_SELLER))
    resposta = pedido.enviar(Cenario())
    assert resposta.status == 200
    corpo: dict[str, Any] = resposta.json()
    assert erros_de_schema_openapi(CONTRATO, SCHEMA_OPORTUNIDADES, corpo) == []
    return corpo


def test_oportunidades_do_assinante_trazem_ocultas_por_ignorar_e_aviso_lista() -> None:
    corpo = _oportunidades_do_cenario()
    assert corpo["assinante"] is True
    assert corpo["ocultas_por_ignorar"] == 0
    assert isinstance(corpo["aviso_lista"], str) and len(corpo["itens"]) < 5


def test_oportunidades_do_nao_assinante_tem_os_campos_novos_nulos() -> None:
    corpo = _oportunidades_do_cenario(CAB_OUTRO)
    assert corpo["assinante"] is False
    assert (corpo["ocultas_por_ignorar"], corpo["aviso_lista"]) == (None, None)


@pytest.mark.parametrize(
    "troca",
    [{"ocultas_por_ignorar": None}, {"ocultas_por_ignorar": -1}, {"aviso_lista": ""}],
    ids=["ocultas-nulo", "ocultas-negativo", "aviso-vazio"],
)
def test_schema_de_oportunidades_reprova_campos_novos_fora_da_regra(troca: dict[str, Any]) -> None:
    """Para o assinante, ``ocultas_por_ignorar`` é contagem obrigatória. ``aviso_lista`` não é
    texto vazio."""
    corpo = {**_oportunidades_do_cenario(), **troca}
    assert erros_de_schema_openapi(CONTRATO, SCHEMA_OPORTUNIDADES, corpo) != []


def test_schema_de_oportunidades_exige_ocultas_por_ignorar_do_assinante() -> None:
    corpo = _oportunidades_do_cenario()
    del corpo["ocultas_por_ignorar"]
    assert erros_de_schema_openapi(CONTRATO, SCHEMA_OPORTUNIDADES, corpo) != []
    nao_assinante = _oportunidades_do_cenario(CAB_OUTRO)
    del nao_assinante["ocultas_por_ignorar"]
    assert erros_de_schema_openapi(CONTRATO, SCHEMA_OPORTUNIDADES, nao_assinante) == []
