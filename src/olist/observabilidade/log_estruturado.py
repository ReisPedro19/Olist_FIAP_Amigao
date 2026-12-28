"""Log_Estruturado: registro append-only, reconstituição por correlação e omissão de segredos.

Requisitos: 22.1, 22.8, 30.8 e 32.4. Tarefa 9.4.

- Cada decisão grava correlação, versão da configuração, prompt, resposta, modelo, decisão
  humana, ação e resultado, com data e hora (22.1, 30.8). Os campos de conteúdo chegam já
  mascarados: o Mascarador_PII é dos agentes e roda antes do registro (Req 21.2).
- ``reconstituir(correlacao)`` devolve as entradas de uma execução na ordem em que foram
  gravadas (22.8).
- Segredos nunca são gravados (32.4). Antes de anexar, todo texto e todo valor aninhado passam
  por ``omitir_segredos``: valores de chaves com nome de segredo (``api_key``, ``token``...) e
  textos que casam com os padrões de chave de API do contrato de configuração viram
  ``VALOR_OMITIDO``. Nomes de segredo (``segredo_ref``) continuam visíveis.
- O repositório só expõe ``anexar`` e ``consultar`` (design, "Privacidade"). Alterar ou excluir
  entradas existe apenas na rotina de retenção e na anonimização (tarefa 9.7, Req 47.5), por um
  caminho interno separado, a porta ``ManutencaoLog`` (``ManutencaoLogEmMemoria``), que não faz
  parte de ``RepositorioLog`` e não é exposta por ``LogEstruturado``. Só ``dados.retencao`` a
  recebe.
  ``tests/observabilidade/test_log_sem_alteracao.py`` prova isso por inspeção da API pública
  (tarefa 10.9, Req 47.5).

**Autoria (tarefa 21.5, Req 22.14).** ``RegistroAutoria`` liga a correlação de uma requisição da
API_Painel ao papel e ao ``seller_id`` de quem a fez, enquanto a requisição dura. O
``LogEstruturado`` que o recebe grava essa ``Autoria`` em cada entrada da correlação. É por ela que
``GET /v1/log`` mostra ao seller só as entradas das próprias requisições. Entrada sem autoria
(Agendador, subida, correlação gerada fora da requisição) fica só para o Administrador.

A persistência é uma porta (``RepositorioLog``) com implementação em memória, conforme o
ADR-006. O adaptador DuckDB entra depois, em ``dados/estado.py``. O relógio é injetado: o log é
um dos pontos em que o ADR-003 (regra 8) permite o relógio do sistema.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Final, Protocol

from olist.observabilidade.identificadores import eh_id_da_plataforma

VALOR_OMITIDO: Final = "[omitido]"

_RAIZ_REPO: Final = Path(__file__).resolve().parents[3]
_COMUM_CONFIGURACAO: Final = _RAIZ_REPO / "contratos" / "configuracao" / "comum.json"

# Chaves cujo valor é um segredo. Casa o nome inteiro ou o sufixo após sublinhado, então
# ``tokens_entrada`` (contagem) e ``segredo_ref`` (nome do segredo) não casam.
_CHAVE_DE_SEGREDO: Final = re.compile(
    r"(^|_)(api_?key|secret|segredo|senha|password|passwd|token|authorization|"
    r"credencial|credenciais)$",
    re.IGNORECASE,
)
_PSEUDO_PREFIXO: Final = "cp1_"


@lru_cache(maxsize=1)
def _padrao_de_chave() -> re.Pattern[str]:
    """Padrão de chave de API do contrato de configuração, a mesma fonte do Serviço de Config."""
    conteudo = json.loads(_COMUM_CONFIGURACAO.read_text(encoding="utf-8"))
    return re.compile(conteudo["$defs"]["sem_chave_em_claro"]["not"]["pattern"])


def _omitir_em_texto(texto: str) -> str:
    padrao = _padrao_de_chave()

    def trocar(m: re.Match[str]) -> str:
        # O padrão de 32 hexadecimais isolados também casaria o ``cliente_pseudo``
        # (``cp1_`` + 32 hex), que é identificador e deve continuar legível.
        if m.start() >= len(_PSEUDO_PREFIXO) - 1 and texto.startswith(
            _PSEUDO_PREFIXO, m.start() - (len(_PSEUDO_PREFIXO) - 1)
        ):
            return m.group(0)
        return VALOR_OMITIDO

    return padrao.sub(trocar, texto)


def omitir_segredos(
    valor: Any,
    *,
    padroes_em_texto: bool = True,
    chaves_isentas: frozenset[str] = frozenset(),
    formatos_isentos: Mapping[str, re.Pattern[str]] | None = None,
) -> Any:
    """Cópia de ``valor`` sem segredos (Req 32.4). Não altera o original.

    Dois mecanismos: o valor de uma chave com nome de segredo (``token``, ``senha``...) e, com
    ``padroes_em_texto``, o texto que tem formato de chave de API. O segundo casa também 32
    hexadecimais isolados, que é o formato do ``order_id`` do Olist. Por isso quem entrega um
    documento de contrato já validado (o Card do SSE, que passa pelo Esquema_Card 1.1 e pela
    checagem de PII) passa ``chaves_isentas`` com os nomes dos campos de identificador
    (``order_id``, ``card_id``): o texto desses campos não passa pela busca de padrão, e todo o
    resto do documento continua com ela. Um valor sob chave de segredo é omitido mesmo assim.

    ``formatos_isentos`` (``observabilidade.identificadores``) isenta por nome **e** formato, valor
    a valor: o texto sob a chave só passa inteiro se casar com o formato da chave. É o que o log
    usa para os identificadores da Plataforma (Req 22.8, 22.14). Sem nenhum dos dois, vale a
    omissão inteira.
    """
    if isinstance(valor, str):
        return _omitir_em_texto(valor) if padroes_em_texto else valor
    if isinstance(valor, Mapping):
        saida: dict[str, Any] = {}
        for chave, item in valor.items():
            nome = str(chave)
            if _CHAVE_DE_SEGREDO.search(nome) and item is not None and not isinstance(item, bool):
                saida[nome] = VALOR_OMITIDO
            elif (nome in chaves_isentas and isinstance(item, str)) or (
                formatos_isentos is not None and eh_id_da_plataforma(nome, item, formatos_isentos)
            ):
                saida[nome] = item
            else:
                saida[nome] = omitir_segredos(
                    item,
                    padroes_em_texto=padroes_em_texto,
                    chaves_isentas=chaves_isentas,
                    formatos_isentos=formatos_isentos,
                )
        return saida
    if isinstance(valor, (list, tuple, set, frozenset)):
        return [
            omitir_segredos(
                i,
                padroes_em_texto=padroes_em_texto,
                chaves_isentas=chaves_isentas,
                formatos_isentos=formatos_isentos,
            )
            for i in valor
        ]
    return copy.deepcopy(valor)


def hash_entrada(entrada: Any) -> str:
    """SHA-256 da entrada em JSON canônico, depois da omissão de segredos (``entrada_hash``)."""
    canonico = json.dumps(
        omitir_segredos(entrada),
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(canonico.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Autoria:
    """Quem fez a requisição que gerou a entrada: ``papel`` (``seller`` ou ``administrador``) e o
    ``seller_id`` do seller (nulo para o Administrador). Não é PII: o ``seller_id`` é do negócio."""

    papel: str
    seller_id: str | None = None


class RegistroAutoria:
    """Correlação da requisição em curso para a ``Autoria`` dela (tarefa 21.5).

    A API vincula ao autenticar e desvincula ao fim da requisição, então o mapa só guarda as
    requisições abertas. O primeiro vínculo de uma correlação vale: um segundo, diferente, não o
    troca (a correlação é do servidor e nasce uma por requisição)."""

    def __init__(self) -> None:
        self._por_correlacao: dict[str, Autoria] = {}
        self._trava = threading.Lock()

    def vincular(self, correlacao: str, autoria: Autoria) -> None:
        with self._trava:
            self._por_correlacao.setdefault(correlacao, autoria)

    def desvincular(self, correlacao: str) -> None:
        with self._trava:
            self._por_correlacao.pop(correlacao, None)

    def de(self, correlacao: str) -> Autoria | None:
        with self._trava:
            return self._por_correlacao.get(correlacao)


@dataclass(frozen=True)
class EntradaLog:
    """Uma linha de ``log_estruturado``. ``evento`` é o tipo do evento (filtro do critério 22.14).

    ``detalhes`` leva o que não cabe nas colunas do design (por exemplo ``cliente_pseudo``,
    ``card_id``, motivo de rejeição). Nunca recebe PII nem segredo.

    ``autoria`` é quem fez a requisição da correlação, quando ela veio da API_Painel (tarefa 21.5).
    """

    id: int
    ts: datetime
    correlacao: str
    evento: str
    agente: str | None = None
    subagente: str | None = None
    versao_config: int | None = None
    entrada_hash: str | None = None
    prompt: Any = None
    resposta: Any = None
    modelo: str | None = None
    decisao_humana: Any = None
    acao: Any = None
    resultado: Any = None
    detalhes: Mapping[str, Any] = field(default_factory=dict)
    autoria: Autoria | None = None


@dataclass(frozen=True)
class FiltroLog:
    """Filtros da consulta (Req 22.14): agente, período (datas inclusivas) e tipo de evento."""

    correlacao: str | None = None
    agente: str | None = None
    evento: str | None = None
    desde: date | None = None
    ate: date | None = None

    def aceita(self, e: EntradaLog) -> bool:
        if self.correlacao is not None and e.correlacao != self.correlacao:
            return False
        if self.agente is not None and e.agente != self.agente:
            return False
        if self.evento is not None and e.evento != self.evento:
            return False
        if self.desde is not None and e.ts.date() < self.desde:
            return False
        return not (self.ate is not None and e.ts.date() > self.ate)


class RepositorioLog(Protocol):
    """Porta do Log_Estruturado: só acrescentar e consultar."""

    def anexar(self, entrada: EntradaLog) -> None: ...

    def consultar(self, filtro: FiltroLog | None = None) -> list[EntradaLog]: ...


class RepositorioLogEmMemoria:
    """Implementação em memória da porta. Devolve cópias, então o chamador não altera o log."""

    def __init__(self) -> None:
        self._entradas: list[EntradaLog] = []
        self._trava = threading.Lock()

    def anexar(self, entrada: EntradaLog) -> None:
        with self._trava:
            self._entradas.append(copy.deepcopy(entrada))

    def consultar(self, filtro: FiltroLog | None = None) -> list[EntradaLog]:
        with self._trava:
            return [copy.deepcopy(e) for e in self._entradas if filtro is None or filtro.aceita(e)]


class ManutencaoLogEmMemoria:
    """``ManutencaoLog`` sobre um ``RepositorioLogEmMemoria``. Fica fora do repositório, que só
    expõe ``anexar`` e ``consultar``. Só ``dados.retencao`` recebe uma instância (Req 47.5).
    """

    def __init__(self, repositorio: RepositorioLogEmMemoria) -> None:
        self._repo = repositorio

    def remover_antes_de(self, corte: date) -> int:
        with self._repo._trava:
            antes = len(self._repo._entradas)
            self._repo._entradas = [e for e in self._repo._entradas if e.ts.date() >= corte]
            return antes - len(self._repo._entradas)

    def anonimizar_titular(self, cliente_pseudo: str, descartavel: str) -> int:
        """Troca o pseudônimo, apaga prompt e resposta e zera ``entrada_hash`` das entradas dele.
        O ``entrada_hash`` sai porque deriva de uma entrada que continha o pseudônimo.
        """
        mudou = 0
        with self._repo._trava:
            for i, e in enumerate(self._repo._entradas):
                if not _cita(e, cliente_pseudo):
                    continue
                campos: dict[str, Any] = dict.fromkeys(_CAMPOS_TEXTO_APAGADOS)
                for c in _CAMPOS_COM_PSEUDONIMO:
                    campos[c] = _trocar_pseudonimo(getattr(e, c), cliente_pseudo, descartavel)
                self._repo._entradas[i] = replace(e, entrada_hash=None, **campos)
                mudou += 1
        return mudou


class ManutencaoLog(Protocol):
    """Caminho interno da retenção (Req 47.3, 47.4, 47.5), separado da porta ``RepositorioLog``.
    Só a rotina de expurgo e a anonimização de um Titular usam esta porta. Nada mais altera ou
    exclui entrada do log.
    """

    def remover_antes_de(self, corte: date) -> int:
        """Remove as entradas com data (``ts``) anterior a ``corte``. Devolve quantas."""
        ...

    def anonimizar_titular(self, cliente_pseudo: str, descartavel: str) -> int:
        """Anonimiza as entradas que citam ``cliente_pseudo``. Devolve quantas mudaram."""
        ...


# Campos de texto livre apagados na anonimização (prompt e resposta já chegam mascarados).
_CAMPOS_TEXTO_APAGADOS: Final = ("prompt", "resposta")
_CAMPOS_COM_PSEUDONIMO: Final = ("decisao_humana", "acao", "resultado", "detalhes")


def _trocar_pseudonimo(valor: Any, antigo: str, novo: str) -> Any:
    """Cópia de ``valor`` com ``antigo`` trocado por ``novo`` em textos e em chaves."""
    if isinstance(valor, str):
        return valor.replace(antigo, novo)
    if isinstance(valor, Mapping):
        return {
            str(_trocar_pseudonimo(str(k), antigo, novo)): _trocar_pseudonimo(v, antigo, novo)
            for k, v in valor.items()
        }
    if isinstance(valor, (list, tuple)):
        return [_trocar_pseudonimo(i, antigo, novo) for i in valor]
    return copy.deepcopy(valor)


def _cita(entrada: EntradaLog, pseudonimo: str) -> bool:
    campos = (
        *(getattr(entrada, c) for c in _CAMPOS_TEXTO_APAGADOS),
        *(getattr(entrada, c) for c in _CAMPOS_COM_PSEUDONIMO),
    )
    return pseudonimo in json.dumps(campos, ensure_ascii=False, default=str)


def agora_utc() -> datetime:
    """Relógio de data e hora do sistema: o padrão do log e o que a raiz de composição injeta."""
    return datetime.now(UTC)


class LogEstruturado:
    """Registra entradas sem segredos e reconstitui uma execução pela correlação.

    Com ``autoria``, cada entrada leva a ``Autoria`` vinculada à correlação no momento da gravação.
    """

    def __init__(
        self,
        repositorio: RepositorioLog,
        relogio: Callable[[], datetime] = agora_utc,
        autoria: RegistroAutoria | None = None,
    ) -> None:
        self._repositorio = repositorio
        self._relogio = relogio
        self._autoria = autoria
        self._trava = threading.Lock()
        self._proximo_id = 1

    def registrar(
        self,
        *,
        correlacao: str,
        evento: str,
        agente: str | None = None,
        subagente: str | None = None,
        versao_config: int | None = None,
        entrada: Any = None,
        prompt: Any = None,
        resposta: Any = None,
        modelo: str | None = None,
        decisao_humana: Any = None,
        acao: Any = None,
        resultado: Any = None,
        detalhes: Mapping[str, Any] | None = None,
        chaves_isentas: frozenset[str] = frozenset(),
        chaves_isentas_resultado: frozenset[str] = frozenset(),
        formatos_isentos: Mapping[str, re.Pattern[str]] | None = None,
    ) -> EntradaLog:
        """Anexa uma entrada. ``entrada`` vira só o ``entrada_hash``, sem o dado bruto.

        ``chaves_isentas`` vale só para ``detalhes`` e poupa, por nome de chave, os campos de
        identificador (``caso_id``, ``order_id``). ``chaves_isentas_resultado`` faz o mesmo em
        ``resultado``. Quem isenta valida antes o formato do identificador. Texto livre sob
        qualquer outra chave continua passando pela omissão de 32 hexadecimais.
        ``formatos_isentos`` vale para ``decisao_humana``, ``acao`` e ``detalhes`` e isenta só o
        valor que casa com o formato da chave (``observabilidade.identificadores``)."""
        ts = self._relogio()
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=UTC)
        with self._trava:
            registro = EntradaLog(
                id=self._proximo_id,
                ts=ts,
                correlacao=correlacao,
                evento=evento,
                agente=agente,
                subagente=subagente,
                versao_config=versao_config,
                entrada_hash=None if entrada is None else hash_entrada(entrada),
                prompt=omitir_segredos(prompt),
                resposta=omitir_segredos(resposta),
                modelo=modelo,
                decisao_humana=omitir_segredos(decisao_humana, formatos_isentos=formatos_isentos),
                acao=omitir_segredos(acao, formatos_isentos=formatos_isentos),
                resultado=omitir_segredos(resultado, chaves_isentas=chaves_isentas_resultado),
                detalhes=omitir_segredos(
                    dict(detalhes or {}),
                    chaves_isentas=chaves_isentas,
                    formatos_isentos=formatos_isentos,
                ),
                autoria=None if self._autoria is None else self._autoria.de(correlacao),
            )
            self._repositorio.anexar(registro)
            self._proximo_id += 1
        return registro

    def reconstituir(self, correlacao: str) -> list[EntradaLog]:
        """Todas as entradas da correlação, na ordem de gravação (Req 22.8)."""
        return sorted(
            self._repositorio.consultar(FiltroLog(correlacao=correlacao)), key=lambda e: e.id
        )

    def consultar(self, filtro: FiltroLog | None = None) -> list[EntradaLog]:
        """Consulta com filtros por agente, período e tipo de evento (Req 22.14)."""
        return sorted(self._repositorio.consultar(filtro), key=lambda e: e.id)
