"""Base dos adaptadores reais: segredo, envio, mapeamento de erros e normalização (Req 31.6).

Cada provedor implementa só ``montar_pedido`` (formato da requisição) e ``interpretar`` (formato
da resposta). O resto é igual para todos:

* o segredo é lido do Cofre_Segredos pelo ``segredo_ref`` no momento da chamada (Req 32.1) e só
  entra no cabeçalho de autenticação. Nenhuma exceção, ``repr`` ou resposta o leva (Property 44);
* a falha vira ``ErroProvedor`` com um dos motivos do Gateway (``erro``, ``timeout``,
  ``limite_taxa``, ``nao_autorizado``). Retentativa, timeout total e Cadeia_Fallback ficam no
  ``ExecutorCadeia``;
* conteúdo bloqueado pelo filtro do provedor vira ``motivo_termino = "filtro"``, que o executor
  descarta e manda ao próximo perfil sem retentativa;
* toda exceção é levantada fora do bloco ``except``: ``__context__`` e ``__cause__`` ficam vazios,
  e nada do corpo, da URL ou do cabeçalho viaja junto.

Mapeamento de status HTTP (premissa em ``docs/decisoes/adaptadores-reais.md``):

====================  ==================
Situação              Motivo do Gateway
====================  ==================
429                   ``limite_taxa``
408, 504              ``timeout``
401, 403              ``nao_autorizado``
outro 4xx             ``erro``
5xx (inclui 529)      ``erro``
timeout de socket     ``timeout``
conexão, URL, corpo   ``erro``
JSON malformado       ``erro``
campo ausente         ``erro``
====================  ==================
"""

from __future__ import annotations

import json
import math
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Any, ClassVar, Final

from olist.llm.adaptador import (
    ErroLimiteTaxa,
    ErroNaoAutorizado,
    ErroProvedor,
    ErroTimeout,
    MotivoFalha,
    MotivoTermino,
    PerfilLLM,
    RequisicaoAdaptador,
    RespostaNormalizada,
)
from olist.llm.adaptadores.transporte import (
    FalhaTransporte,
    PedidoHTTP,
    RespostaHTTP,
    Transporte,
    TransporteHTTP,
)
from olist.llm.cofre import CofreLLM, CofreSegredos, Segredo, SegredoAusente, segredo_do_perfil

#: Cerca de bloco de código em volta do JSON inteiro (```json ... ```), comum em modelos de chat.
_CERCA: Final = re.compile(r"^\s*```(?:json)?[ \t]*\r?\n(?P<corpo>.*?)\r?\n```\s*$", re.DOTALL)

#: Status que o Gateway trata como timeout.
STATUS_TIMEOUT: Final = frozenset({408, 504})


class RespostaMalformada(ValueError):
    """A resposta 200 não tem o formato documentado do provedor. Vira ``ErroProvedor("erro")``."""


@dataclass(frozen=True)
class Interpretada:
    """O que o adaptador extrai da resposta do provedor, antes de virar ``RespostaNormalizada``."""

    texto: str
    motivo_termino: MotivoTermino
    tokens_entrada: int | None
    tokens_saida: int | None


def estimar_tokens(texto: str) -> int:
    """1 token a cada 4 caracteres, a mesma estimativa do Gateway e do Modo_Simulado."""
    return math.ceil(len(texto) / 4)


def sem_cerca(texto: str) -> str:
    """Tira a cerca de código quando ela envolve a resposta inteira. Senão devolve o texto igual."""
    casada = _CERCA.fullmatch(texto)
    return casada.group("corpo") if casada else texto


def campo(objeto: object, *caminho: str | int) -> Any:
    """Lê ``objeto[a][b]...``. Tipo errado ou campo ausente levanta ``RespostaMalformada``."""
    atual: Any = objeto
    for passo in caminho:
        if isinstance(passo, int):
            if not isinstance(atual, list) or not -len(atual) <= passo < len(atual):
                raise RespostaMalformada("campo ausente")
        elif not isinstance(atual, dict) or passo not in atual:
            raise RespostaMalformada("campo ausente")
        atual = atual[passo]
    return atual


def texto_de(valor: object) -> str:
    if not isinstance(valor, str):
        raise RespostaMalformada("texto não é string")
    return valor


def inteiro_opcional(objeto: Mapping[str, Any] | None, nome: str) -> int | None:
    """Contagem de tokens. Ausente ou ``None`` devolve ``None``. Negativa ou não inteira é erro."""
    if not isinstance(objeto, Mapping):
        return None
    valor = objeto.get(nome)
    if valor is None:
        return None
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < 0:
        raise RespostaMalformada("contagem de tokens inválida")
    return valor


#: Status de credencial recusada ou sem permissão: sem retentativa (tarefa 23.2).
STATUS_NAO_AUTORIZADO: Final = frozenset({401, 403})


def motivo_do_status(status: int) -> MotivoFalha:
    if status == 429:
        return "limite_taxa"
    if status in STATUS_NAO_AUTORIZADO:
        return "nao_autorizado"
    if status in STATUS_TIMEOUT:
        return "timeout"
    return "erro"


def erro_do_motivo(motivo: MotivoFalha, duracao_ms: int) -> ErroProvedor:
    if motivo == "timeout":
        return ErroTimeout(duracao_ms)
    if motivo == "limite_taxa":
        return ErroLimiteTaxa(duracao_ms)
    if motivo == "nao_autorizado":
        return ErroNaoAutorizado(duracao_ms)
    return ErroProvedor("erro", duracao_ms)


def json_do_corpo(corpo: bytes) -> Any:
    """JSON do corpo. ``None`` quando o corpo não é JSON válido em UTF-8."""
    try:
        return json.loads(corpo.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None


class AdaptadorHTTP:
    """Adaptador de provedor real sobre HTTP. As subclasses definem o formato do provedor."""

    #: Valor de ``perfil.provedor`` que o adaptador atende.
    provedor: ClassVar[str]
    #: URL base quando o perfil não traz ``endpoint``. ``None``: o endpoint é obrigatório.
    endpoint_padrao: ClassVar[str | None] = None
    #: O provedor exige credencial. Perfil sem ``segredo_ref`` vira ``erro`` sem chamada.
    exige_segredo: ClassVar[bool] = True

    def __init__(
        self,
        *,
        cofre: CofreSegredos | None = None,
        transporte: Transporte | None = None,
        relogio: Callable[[], float] = time.monotonic,
    ) -> None:
        # Sempre pelo CofreLLM: só nomes de ``nome_segredo_llm`` (Req 32.1, Property 44).
        self._cofre: CofreSegredos = CofreLLM(cofre)
        self._transporte: Transporte = transporte or TransporteHTTP()
        self._relogio = relogio

    # -- Pontos de extensão --------------------------------------------------------------------

    def montar_pedido(
        self, perfil: PerfilLLM, req: RequisicaoAdaptador, segredo: Segredo | None
    ) -> PedidoHTTP:
        raise NotImplementedError  # pragma: no cover

    def interpretar(self, corpo: Any) -> Interpretada:
        """Extrai texto, motivo de término e tokens da resposta 200 já convertida de JSON."""
        raise NotImplementedError  # pragma: no cover

    def interpretar_erro(self, status: int, corpo: Any) -> Interpretada | MotivoFalha:
        """Status diferente de 200. Devolve o motivo de falha ou, para filtro, uma resposta."""
        return motivo_do_status(status)

    # -- Apoio às subclasses -------------------------------------------------------------------

    def base_url(self, perfil: PerfilLLM) -> str:
        base = perfil.endpoint or self.endpoint_padrao
        if not base:
            raise RespostaMalformada("perfil sem endpoint")
        return base.rstrip("/")

    @staticmethod
    def modelo(perfil: PerfilLLM) -> str:
        if not perfil.modelo:
            raise RespostaMalformada("perfil sem modelo")
        return perfil.modelo

    @staticmethod
    def corpo_json(dados: Mapping[str, Any]) -> bytes:
        return json.dumps(dados, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    @staticmethod
    def cabecalhos_json(**extras: str) -> dict[str, str]:
        return {"Content-Type": "application/json", "Accept": "application/json", **extras}

    # -- Chamada -------------------------------------------------------------------------------

    def chamar(self, perfil: PerfilLLM, req: RequisicaoAdaptador) -> RespostaNormalizada:
        pedido = self._preparar(perfil, req)
        inicio = self._relogio()
        resposta: RespostaHTTP | None = None
        motivo_transporte: str | None = None
        try:
            resposta = self._transporte.requisitar(pedido)
        except FalhaTransporte as falha:
            motivo_transporte = falha.motivo
        except Exception:
            # Transporte com bug: a mensagem pode trazer cabeçalho ou corpo. Fica de fora.
            motivo_transporte = "conexao"
        duracao = max(round((self._relogio() - inicio) * 1000), 0)
        if resposta is None:
            raise erro_do_motivo("timeout" if motivo_transporte == "timeout" else "erro", duracao)
        interpretada = self._interpretar_resposta(resposta, duracao)
        texto = (
            sem_cerca(interpretada.texto) if req.esquema_saida is not None else interpretada.texto
        )
        tokens_entrada = interpretada.tokens_entrada
        tokens_saida = interpretada.tokens_saida
        return RespostaNormalizada(
            texto=texto,
            motivo_termino=interpretada.motivo_termino,
            tokens_entrada=(
                estimar_tokens(req.prompt_sistema + req.prompt_usuario)
                if tokens_entrada is None
                else tokens_entrada
            ),
            tokens_saida=estimar_tokens(interpretada.texto)
            if tokens_saida is None
            else tokens_saida,
            perfil=perfil.id,
            latencia_ms=duracao,
        )

    def _preparar(self, perfil: PerfilLLM, req: RequisicaoAdaptador) -> PedidoHTTP:
        """Lê o segredo e monta o pedido. Qualquer problema vira ``erro`` sem chamada."""
        falhou = False
        pedido: PedidoHTTP | None = None
        try:
            if perfil.provedor != self.provedor:
                raise RespostaMalformada("provedor diferente do adaptador")
            segredo = self._segredo(perfil)
            # O transporte confere o destino pelo tipo do perfil: loopback só em Perfil_Local.
            pedido = replace(self.montar_pedido(perfil, req, segredo), local=perfil.local)
        except (SegredoAusente, RespostaMalformada, ValueError, TypeError):
            falhou = True
        if falhou or pedido is None:
            raise ErroProvedor("erro")
        return pedido

    def _segredo(self, perfil: PerfilLLM) -> Segredo | None:
        if perfil.segredo_ref is None:
            if self.exige_segredo:
                raise RespostaMalformada("perfil sem segredo_ref")
            return None
        # Só nomes de ``nome_segredo_llm``: um segredo da Plataforma nunca vai ao provedor.
        return segredo_do_perfil(perfil, self._cofre)

    def _interpretar_resposta(self, resposta: RespostaHTTP, duracao: int) -> Interpretada:
        corpo = json_do_corpo(resposta.corpo)
        resultado: Interpretada | MotivoFalha = "erro"
        try:
            if resposta.status == 200:
                if corpo is not None:
                    resultado = self.interpretar(corpo)
            else:
                resultado = self.interpretar_erro(resposta.status, corpo)
        except (RespostaMalformada, AttributeError, KeyError, IndexError, TypeError, ValueError):
            resultado = "erro"
        if isinstance(resultado, Interpretada):
            return resultado
        raise erro_do_motivo(resultado, duracao)


def mensagens_chat(req: RequisicaoAdaptador) -> list[dict[str, str]]:
    """Mensagens no formato de chat (OpenAI, Azure, compatíveis e Ollama)."""
    return [
        {"role": "system", "content": req.prompt_sistema},
        {"role": "user", "content": req.prompt_usuario},
    ]
