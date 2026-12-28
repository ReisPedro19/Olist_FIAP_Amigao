"""Apoio dos testes da API administrativa (tarefa 22.1).

Monta a aplicação real em Modo_Simulado, sem rede e sem credenciais, com a configuração real de
``config/`` em memória, um Cofre_Segredos em dicionário, um testador de conexão controlado pelo
teste e relógios injetados (o das versões, o do teste de conexão e o do log).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, Final

from olist.api.app import criar_app
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.console_admin import (
    ResultadoConexao,
    ServicoConsoleAdmin,
    Testador,
)
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from olist.observabilidade.log_estruturado import (
    EntradaLog,
    LogEstruturado,
    RepositorioLogEmMemoria,
)
from tests.api.cliente_asgi import ClienteAsgi, Resposta

ADMIN: Final = {"X-Demo-Usuario": "admin-demo"}
SELLER: Final = {"X-Demo-Usuario": "seller:loja_1"}
INSTANTE: Final = datetime(2018, 8, 29, 12, tzinfo=UTC)
#: Valor de segredo que nunca pode sair do Cofre (formato de chave de API do contrato).
SEGREDO: Final = "sk-" + "Zx9Yw8Vu7Ts6Rq5Po4Nm3Lk2"
PERFIL_REAL: Final[dict[str, Any]] = {
    "id": "openai-gpt",
    "provedor": "openai",
    "modelo": "modelo-a-definir",
    "endpoint": "https://api.openai.com/v1",
    "segredo_ref": "OPENAI_API_KEY",
    "local": False,
    "regiao_processamento": "sa-east-1",
}


class FalsoTestador:
    """Teste de conexão sem rede: devolve o resultado que o teste mandar e conta as chamadas."""

    def __init__(self, ok: bool = True, motivo: str | None = None) -> None:
        self.ok = ok
        self.motivo = motivo
        self.chamadas: list[dict[str, Any]] = []

    def __call__(self, perfil: Mapping[str, Any]) -> ResultadoConexao:
        self.chamadas.append(dict(perfil))
        if self.ok:
            return ResultadoConexao(True, 120, None)
        return ResultadoConexao(False, 1500, self.motivo or "timeout")


class MontagemAdmin:
    """Aplicação com a configuração real e o Console_Admin ligados por injeção."""

    def __init__(
        self,
        *,
        segredos: Mapping[str, str] | None = None,
        testador: FalsoTestador | Testador | None = None,
        exige_ripd: bool = False,
        ripd_cobre: frozenset[str] = frozenset(),
    ) -> None:
        self.segredos = dict(segredos or {})
        self.testador = testador or FalsoTestador()
        self.repo = RepositorioLogEmMemoria()
        self.repo_versoes = RepositorioVersoesEmMemoria()
        self.viva = ConfiguracaoViva(ServicoVersoes(self.repo_versoes, lambda: INSTANTE))
        self.viva.iniciar(carregar_conjunto(), "carga-inicial")
        self.console = ServicoConsoleAdmin(
            self.viva,
            segredo_presente=lambda nome: bool(self.segredos.get(nome, "").strip()),
            relogio=lambda: INSTANTE,
            testador=self.testador,
            exige_ripd=exige_ripd,
            ripd=lambda perfil_id: perfil_id in ripd_cobre,
        )
        log = LogEstruturado(self.repo, relogio=lambda: INSTANTE)
        app = criar_app(
            ambiente="demo",
            auth_modo="simulado",
            log=log,
            sellers_demo=["loja_1"],
            configuracao=self.viva,
            console_admin=self.console,
        )
        self.cliente = ClienteAsgi(app)

    def pedir(
        self,
        metodo: str,
        caminho: str,
        corpo: Any = None,
        cabecalhos: Mapping[str, str] = ADMIN,
    ) -> Resposta:
        if corpo is None:
            return self.cliente.requisitar(metodo, caminho, cabecalhos=dict(cabecalhos))
        dados = corpo if isinstance(corpo, bytes) else json.dumps(corpo).encode("utf-8")
        return self.cliente.requisitar(
            metodo,
            caminho,
            cabecalhos={**cabecalhos, "Content-Type": "application/json"},
            corpo=dados,
        )

    def eventos(self, nome: str) -> list[EntradaLog]:
        return [e for e in self.repo.consultar() if e.evento == nome]

    def log_em_texto(self) -> str:
        return repr(list(self.repo.consultar()))

    def conteudo(self, agente_id: str) -> dict[str, Any]:
        """Cópia do conteúdo vigente de ``global`` ou de um agente."""
        conjunto = self.viva.vigente().conjunto()
        return conjunto.global_ if agente_id == "global" else conjunto.agentes[agente_id]
