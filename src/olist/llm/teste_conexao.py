"""Teste de conexão de um Perfil_LLM (tarefa 23.2; Req 34.5, 34.6, 32.1, 32.4, 32.6, 36.1).

O Console_Admin pede o teste pelo ``POST /v1/admin/perfis-llm/{id}/testar`` e antes de ativar o
perfil. O ``ServicoConsoleAdmin`` grava o resultado em ``ultimo_teste`` e impede a ativação
quando o teste falha (Req 34.6). Este módulo faz a chamada de verificação:

* **Sem dado real (Req 34.5).** A requisição é a constante ``requisicao_de_teste``: prompt mínimo
  fixo, sem contexto, sem esquema e sem nenhum dado de cliente, seller ou pedido. Ela não passa
  pelo Gateway_LLM de produção, então não entra no Orcamento_LLM, na Cadeia_Fallback nem no
  ``perfil_ativo``: o teste é justamente o que libera a ativação.
* **Uma tentativa e timeout curto.** O adaptador do provedor do perfil é chamado uma vez, com
  ``timeout_ms`` (padrão ``TIMEOUT_TESTE_MS``). Passou do limite, o resultado é ``timeout``.
* **Destino conferido (SSRF).** O transporte resolve o host e recusa loopback, RFC 1918,
  link-local (``169.254.169.254``) e outros endereços não públicos em perfil não local, e tudo
  que não é loopback em Perfil_Local (``transporte.endereco_conferido``). A recusa vira
  ``endpoint_recusado``, sem conexão aberta.
* **Resultado fechado.** ``ok``, latência em milissegundos e um motivo de ``MOTIVOS_TESTE``. O
  texto da resposta do provedor é descartado: só importa que ele respondeu. Nenhum campo do
  resultado carrega segredo, URL, cabeçalho, corpo ou mensagem de exceção (Property 44).

O relógio é monotônico e injetado, e serve só para medir a latência. A data da requisição é uma
constante (``DATA_TESTE``) que alimenta o hash do Modo_Simulado. Não é a Data_Referencia e não
entra em cálculo de negócio.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any, Final, Literal

from olist.llm.adaptador import (
    AdaptadorLLM,
    ErroProvedor,
    PerfilLLM,
    RequisicaoAdaptador,
    RespostaNormalizada,
)
from olist.llm.adaptadores.transporte import (
    FalhaTransporte,
    MotivoTransporte,
    PedidoHTTP,
    RespostaHTTP,
    Transporte,
)
from olist.llm.cofre import CofreLLM, CofreSegredos, situacao_do_perfil

MotivoTeste = Literal[
    "segredo_ausente",
    "provedor_nao_suportado",
    "configuracao_invalida",
    "endpoint_recusado",
    "sem_conexao",
    "timeout",
    "nao_autorizado",
    "limite_taxa",
    "erro_provedor",
    "resposta_invalida",
]

#: Lista fechada de motivos de falha do teste de conexão (descrição em ``ResultadoTeste``).
MOTIVOS_TESTE: Final[tuple[MotivoTeste, ...]] = (
    "segredo_ausente",
    "provedor_nao_suportado",
    "configuracao_invalida",
    "endpoint_recusado",
    "sem_conexao",
    "timeout",
    "nao_autorizado",
    "limite_taxa",
    "erro_provedor",
    "resposta_invalida",
)

#: Limite da chamada de verificação. Curto, mas acima do ``timeout_ms`` de 1500 ms do Amigão,
#: porque a primeira chamada a um provedor inclui DNS, TLS e, no Ollama, a carga do modelo.
TIMEOUT_TESTE_MS: Final = 5000
MAX_TOKENS_TESTE: Final = 16
PROMPT_SISTEMA_TESTE: Final = "Teste de conexão do Console_Admin. Responda só com a palavra ok."
PROMPT_USUARIO_TESTE: Final = "ok"
#: Constante, não a Data_Referencia: só alimenta o hash do Modo_Simulado.
DATA_TESTE: Final = date(2000, 1, 1)
SUBAGENTE_TESTE: Final = "teste_conexao"

FabricaAdaptadores = Callable[[Transporte], Mapping[str, AdaptadorLLM]]


@dataclass(frozen=True)
class ResultadoTesteConexao:
    """Sucesso ou falha, latência medida e motivo de ``MOTIVOS_TESTE`` (nulo quando ``ok``).

    ``latencia_ms`` é nula quando nenhuma conexão foi aberta (segredo ausente, configuração
    inválida, provedor sem adaptador ou endpoint recusado).
    """

    ok: bool
    latencia_ms: int | None
    motivo: MotivoTeste | None


def requisicao_de_teste(timeout_ms: int = TIMEOUT_TESTE_MS) -> RequisicaoAdaptador:
    """A chamada de verificação: igual para todo perfil, sem dado real (Req 34.5)."""
    return RequisicaoAdaptador(
        subagente_id=SUBAGENTE_TESTE,
        tarefa="resumir",
        prompt_sistema=PROMPT_SISTEMA_TESTE,
        prompt_usuario=PROMPT_USUARIO_TESTE,
        entrada=SUBAGENTE_TESTE,
        data_referencia=DATA_TESTE,
        temperatura=0.0,
        max_tokens=MAX_TOKENS_TESTE,
        timeout_ms=timeout_ms,
        prompt_id=SUBAGENTE_TESTE,
        prompt_versao=1,
    )


#: Falha de transporte que significa "não houve conversa com o provedor".
_MOTIVO_DO_TRANSPORTE: Final[dict[MotivoTransporte, MotivoTeste]] = {
    "url_recusada": "endpoint_recusado",
    "destino_recusado": "endpoint_recusado",
    "conexao": "sem_conexao",
    "timeout": "timeout",
    "corpo_excedido": "resposta_invalida",
}
_MOTIVO_DO_PROVEDOR: Final[dict[str, MotivoTeste]] = {
    "nao_autorizado": "nao_autorizado",
    "limite_taxa": "limite_taxa",
    "timeout": "timeout",
    "erro": "erro_provedor",
}
#: Falhas sem conexão aberta: a latência fica nula.
_SEM_CONEXAO: Final = frozenset(
    {"segredo_ausente", "provedor_nao_suportado", "configuracao_invalida", "endpoint_recusado"}
)


class _TransporteObservado:
    """Repassa ao transporte real e guarda o que o adaptador não devolve: a falha de transporte
    e o status HTTP. Uma instância por teste, então dois testes ao mesmo tempo não se misturam."""

    def __init__(self, base: Transporte) -> None:
        self._base = base
        self.pedidos = 0
        self.falha: MotivoTransporte | None = None
        self.status: int | None = None

    def requisitar(self, pedido: PedidoHTTP) -> RespostaHTTP:
        self.pedidos += 1
        try:
            resposta = self._base.requisitar(pedido)
        except FalhaTransporte as falha:
            self.falha = falha.motivo
            raise
        self.status = resposta.status
        return resposta


def _ms(segundos: float) -> int:
    return max(round(segundos * 1000), 0)


class VerificadorConexao:
    """Testa um Perfil_LLM com uma chamada de verificação ao adaptador do provedor."""

    def __init__(
        self,
        fabrica_adaptadores: FabricaAdaptadores,
        *,
        transporte: Transporte,
        cofre: CofreSegredos | None = None,
        timeout_ms: int = TIMEOUT_TESTE_MS,
        relogio: Callable[[], float] = time.monotonic,
    ) -> None:
        if timeout_ms < 1:
            raise ValueError("timeout_ms precisa ser positivo")
        self._fabrica = fabrica_adaptadores
        self._transporte = transporte
        self._cofre: CofreSegredos = CofreLLM(cofre)
        self._timeout_ms = timeout_ms
        self._relogio = relogio

    def __call__(self, documento: Mapping[str, Any]) -> ResultadoTesteConexao:
        return self.testar(documento)

    def testar(self, documento: Mapping[str, Any]) -> ResultadoTesteConexao:
        """Testa o perfil descrito por ``documento`` (forma do ``perfil_llm.json``)."""
        perfil = self._perfil(documento)
        if perfil is None:
            return self._falha("configuracao_invalida")
        if not situacao_do_perfil(perfil, self._cofre).disponivel:
            return self._falha("segredo_ausente")
        observado = _TransporteObservado(self._transporte)
        adaptador = self._fabrica(observado).get(perfil.provedor)
        if adaptador is None:
            return self._falha("provedor_nao_suportado")
        resposta, motivo_provedor, duracao = self._chamar(adaptador, perfil)
        if resposta is not None:
            if duracao > self._timeout_ms:
                return self._falha("timeout", duracao)
            if resposta.motivo_termino in ("stop", "length"):
                return ResultadoTesteConexao(True, duracao, None)
            return self._falha("resposta_invalida", duracao)
        if observado.falha is not None:
            return self._falha(_MOTIVO_DO_TRANSPORTE[observado.falha], duracao)
        if observado.pedidos == 0:
            # O adaptador recusou antes da rede: sem modelo, sem endpoint, região inválida etc.
            return self._falha("configuracao_invalida")
        if duracao > self._timeout_ms:
            return self._falha("timeout", duracao)
        if motivo_provedor == "erro" and observado.status == 200:
            return self._falha("resposta_invalida", duracao)
        return self._falha(_MOTIVO_DO_PROVEDOR.get(motivo_provedor, "erro_provedor"), duracao)

    # -- Apoio ---------------------------------------------------------------------------------

    @staticmethod
    def _perfil(documento: Mapping[str, Any]) -> PerfilLLM | None:
        invalido = False
        perfil: PerfilLLM | None = None
        try:
            perfil = PerfilLLM.de_documento(documento)
        except (KeyError, TypeError, ValueError, AttributeError):
            invalido = True
        return None if invalido else perfil

    def _chamar(
        self, adaptador: AdaptadorLLM, perfil: PerfilLLM
    ) -> tuple[RespostaNormalizada | None, str, int]:
        """Uma tentativa. Devolve ``(resposta, motivo do provedor, duração em ms)``."""
        inicio = self._relogio()
        resposta: RespostaNormalizada | None = None
        motivo = "erro"
        duracao_erro = 0
        try:
            resposta = adaptador.chamar(perfil, requisicao_de_teste(self._timeout_ms))
        except ErroProvedor as erro:
            motivo, duracao_erro = erro.motivo, erro.duracao_ms
        except Exception:
            # Bug do adaptador: a mensagem pode trazer cabeçalho ou corpo. Fica de fora.
            motivo = "erro"
        medida = _ms(self._relogio() - inicio)
        if resposta is not None:
            return resposta, "", max(medida, resposta.latencia_ms)
        return None, motivo, max(medida, duracao_erro)

    @staticmethod
    def _falha(motivo: MotivoTeste, duracao: int | None = None) -> ResultadoTesteConexao:
        latencia = None if motivo in _SEM_CONEXAO else duracao
        return ResultadoTesteConexao(False, latencia, motivo)


__all__ = [
    "DATA_TESTE",
    "MAX_TOKENS_TESTE",
    "MOTIVOS_TESTE",
    "PROMPT_SISTEMA_TESTE",
    "PROMPT_USUARIO_TESTE",
    "TIMEOUT_TESTE_MS",
    "MotivoTeste",
    "ResultadoTesteConexao",
    "VerificadorConexao",
    "requisicao_de_teste",
]
