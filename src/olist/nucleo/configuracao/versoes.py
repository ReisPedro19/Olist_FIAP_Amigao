"""Versionamento em ``config_versao``, comparação de versões e rollback (tarefa 7.4).

Requisitos: 30.1, 30.2, 30.4, 30.5, 30.6, 22.5 e 7.8.

Modelo. A ``versao`` é o número da configuração inteira: cada alteração aceita cria a versão
``N + 1`` e grava uma linha para o item alterado, que é ``global``, ``perfis`` ou um agente
(``config_versao``: agente_id, versao, ts, responsavel, conteudo, hash). O estado na versão N é a
linha mais recente até N de cada item. Assim o ``versao_config`` de um Card identifica a
configuração completa, herança incluída, e o Log_Estruturado permite reconstituí-la (Req 30.8).
Em um mesmo item os números crescem, mas podem ter saltos, porque outro item mudou no meio.
A versão 0 significa "sem versão registrada" (``contratos/envelope.json`` aceita 0).

Fluxo de uma alteração (30.2, 30.4): monta o conjunto candidato (estado atual com o item
trocado), valida esquema, regras cruzadas e configuração efetiva, e só então grava. Se a
validação falha, nada é gravado e a versão ativa continua a mesma (``ErroConfiguracao``).

Rollback (30.5): reaplica o conteúdo da versão escolhida como versão nova, com o responsável.
O histórico nunca é apagado. O conteúdo é revalidado contra o estado atual, porque os perfis
podem ter mudado desde então.

Persistência. O núcleo não importa ``duckdb`` (ADR-003). O armazenamento entra pela porta
``RepositorioVersoes``. Há uma implementação em memória e o ``RepositorioVersoesSql``, que
converte de e para tuplas de primitivos sobre o ``Protocol`` ``ArmazemLinhas``. O armazém DuckDB
da tabela ``config_versao`` fica em ``dados/estado.py`` e satisfaz o ``Protocol`` por estrutura,
sem importar o núcleo (ADR-006). A montagem é feita na criação da aplicação.

O relógio é injetado e devolve data e hora com fuso. O ``ts`` é o instante da alteração, para
auditoria. Nenhum cálculo de negócio usa a data atual (a Data_Referencia não entra aqui).
"""

from __future__ import annotations

import copy
import hashlib
import json
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Final, Protocol

from olist.nucleo.configuracao.carregador import PASTA_CONTRATOS, juntar, violacao
from olist.nucleo.configuracao.heranca import validar_efetivas
from olist.nucleo.configuracao.modelos import (
    ConjuntoConfiguracao,
    Documento,
    ErroConfiguracao,
    Violacao,
)
from olist.nucleo.configuracao.regras import validar_conjunto

ID_GLOBAL: Final = "global"
ID_PERFIS: Final = "perfis"
Relogio = Callable[[], datetime]


def validar_completo(
    conjunto: ConjuntoConfiguracao, pasta_contratos: Path = PASTA_CONTRATOS
) -> list[Violacao]:
    """Esquema, regras cruzadas e configuração efetiva de um conjunto (Req 28.5, 30.2).

    A configuração efetiva só é conferida quando o resto passou, porque depende de documentos
    bem formados. Lista vazia significa que o conjunto pode ser aplicado.
    """
    achados = validar_conjunto(conjunto, pasta_contratos)
    return achados or validar_efetivas(conjunto, pasta_contratos)


def _canonico(conteudo: Mapping[str, Any]) -> str:
    return json.dumps(conteudo, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def calcular_hash(conteudo: Mapping[str, Any]) -> str:
    """SHA-256 do conteúdo em JSON canônico (chaves ordenadas). Igual para conteúdo igual."""
    return hashlib.sha256(_canonico(conteudo).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class VersaoConfiguracao:
    """Linha imutável de ``config_versao`` (Req 30.1).

    O conteúdo fica em JSON canônico, então a linha não muda depois de criada. ``conteudo``
    devolve uma cópia nova a cada leitura. ``origem_rollback`` é a versão reaplicada, quando a
    linha nasce de um rollback.
    """

    agente_id: str
    versao: int
    ts: datetime
    responsavel: str
    conteudo_json: str
    hash: str
    origem_rollback: int | None = None

    @property
    def conteudo(self) -> Documento:
        conteudo: Documento = json.loads(self.conteudo_json)
        return conteudo

    @classmethod
    def criar(
        cls,
        agente_id: str,
        versao: int,
        ts: datetime,
        responsavel: str,
        conteudo: Mapping[str, Any],
        origem_rollback: int | None = None,
    ) -> VersaoConfiguracao:
        return cls(
            agente_id,
            versao,
            ts,
            responsavel,
            _canonico(conteudo),
            calcular_hash(conteudo),
            origem_rollback,
        )


class RepositorioVersoes(Protocol):
    """Porta de armazenamento de ``config_versao``. Só acrescenta linhas, nunca altera."""

    def listar(self) -> Sequence[VersaoConfiguracao]:
        """Todas as linhas gravadas."""
        ...

    def gravar(self, linhas: Sequence[VersaoConfiguracao]) -> None:
        """Grava as linhas de uma versão de uma vez (tudo ou nada)."""
        ...


class RepositorioVersoesEmMemoria:
    """Implementação em memória da porta, para testes e para a demonstração sem banco."""

    def __init__(self) -> None:
        self._linhas: list[VersaoConfiguracao] = []

    def listar(self) -> Sequence[VersaoConfiguracao]:
        return tuple(self._linhas)

    def gravar(self, linhas: Sequence[VersaoConfiguracao]) -> None:
        existentes = {(v.agente_id, v.versao) for v in self._linhas}
        novas = [(v.agente_id, v.versao) for v in linhas]
        if len(set(novas)) != len(novas) or existentes & set(novas):
            raise ValueError("config_versao: (agente_id, versao) já existe")
        self._linhas.extend(linhas)


LinhaPrimitiva = tuple[str, int, datetime, str, str, str, int | None]
"""Linha de ``config_versao`` em primitivos: agente_id, versao, ts, responsavel, conteudo_json,
hash e origem_rollback."""


class ArmazemLinhas(Protocol):
    """Armazém de linhas de ``config_versao`` em primitivos (ADR-006). Estrutural: o núcleo não
    importa ``dados`` nem ``duckdb``. O armazém guarda as linhas em memória após a primeira
    leitura, porque o serviço é o único escritor."""

    def listar(self) -> Sequence[LinhaPrimitiva]:
        """Todas as linhas gravadas."""
        ...

    def gravar(self, linhas: Sequence[LinhaPrimitiva]) -> None:
        """Grava as linhas de uma versão de uma vez (tudo ou nada)."""
        ...


class RepositorioVersoesSql:
    """Porta ``RepositorioVersoes`` sobre um ``ArmazemLinhas``: só converte os tipos."""

    def __init__(self, armazem: ArmazemLinhas) -> None:
        self._armazem = armazem

    def listar(self) -> Sequence[VersaoConfiguracao]:
        return tuple(VersaoConfiguracao(*linha) for linha in self._armazem.listar())

    def gravar(self, linhas: Sequence[VersaoConfiguracao]) -> None:
        self._armazem.gravar(
            [
                (
                    v.agente_id,
                    v.versao,
                    v.ts,
                    v.responsavel,
                    v.conteudo_json,
                    v.hash,
                    v.origem_rollback,
                )
                for v in linhas
            ]
        )


@dataclass(frozen=True)
class Diferenca:
    """Mudança de um campo entre duas versões. Campo novo tem ``anterior`` nulo (Req 30.6)."""

    caminho: str
    anterior: Any
    novo: Any


@dataclass(frozen=True)
class RegistroHistorico:
    """Uma versão do item e o que mudou em relação à versão anterior do mesmo item."""

    versao: VersaoConfiguracao
    diff: tuple[Diferenca, ...]


def _lista_por_id(valor: Any) -> dict[str, Any] | None:
    """Lista de objetos com ``id`` único vira dicionário por id, para o diff apontar o item."""
    if not isinstance(valor, list) or not valor:
        return None
    if not all(isinstance(i, Mapping) and isinstance(i.get("id"), str) for i in valor):
        return None
    por_id = {str(i["id"]): i for i in valor}
    return por_id if len(por_id) == len(valor) else None


def diferencas(anterior: Any, novo: Any, caminho: str = "") -> list[Diferenca]:
    """Diferenças campo a campo entre dois conteúdos, ordenadas pelo caminho (Req 30.6)."""
    achados: list[Diferenca] = []
    blocos = (anterior is None or isinstance(anterior, Mapping)) and (
        novo is None or isinstance(novo, Mapping)
    )
    if blocos and (anterior is not None or novo is not None):
        # Bloco novo ou removido aparece campo a campo, como em um bloco que mudou.
        a_bloco: Mapping[str, Any] = anterior or {}
        n_bloco: Mapping[str, Any] = novo or {}
        for chave in sorted(set(a_bloco) | set(n_bloco), key=str):
            achados += diferencas(
                a_bloco.get(chave), n_bloco.get(chave), juntar(caminho, str(chave))
            )
        return achados
    antes, depois = _lista_por_id(anterior), _lista_por_id(novo)
    if antes is not None or depois is not None:
        antes, depois = antes or {}, depois or {}
        for chave in sorted(set(antes) | set(depois)):
            achados += diferencas(antes.get(chave), depois.get(chave), f"{caminho}[{chave}]")
        return achados
    return [] if anterior == novo else [Diferenca(caminho or "(raiz)", anterior, novo)]


def _conteudo_do_item(conjunto: ConjuntoConfiguracao, item: str) -> Documento:
    if item == ID_GLOBAL:
        return copy.deepcopy(conjunto.global_)
    if item == ID_PERFIS:
        return {"perfis": copy.deepcopy(conjunto.perfis)}
    return copy.deepcopy(conjunto.agentes[item])


def _trocar_item(
    conjunto: ConjuntoConfiguracao, item: str, conteudo: Mapping[str, Any]
) -> ConjuntoConfiguracao:
    novo = copy.deepcopy(dict(conteudo))
    global_ = copy.deepcopy(conjunto.global_)
    agentes = copy.deepcopy(conjunto.agentes)
    perfis = copy.deepcopy(conjunto.perfis)
    if item == ID_GLOBAL:
        global_ = novo
    elif item == ID_PERFIS:
        lista = novo.get("perfis")
        perfis = list(lista) if isinstance(lista, list) else []
    else:
        agentes[item] = novo
    return ConjuntoConfiguracao(global_, agentes, perfis)


def _itens(conjunto: ConjuntoConfiguracao) -> list[str]:
    return [ID_GLOBAL, ID_PERFIS, *sorted(conjunto.agentes)]


class ServicoVersoes:
    """Versões da configuração: registrar, listar, comparar e reverter.

    Um ``threading.Lock`` serializa as escritas, então duas alterações simultâneas recebem
    números diferentes e cada uma valida sobre o estado que a antecede.
    """

    def __init__(
        self,
        repositorio: RepositorioVersoes,
        relogio: Relogio,
        pasta_contratos: Path = PASTA_CONTRATOS,
    ) -> None:
        self._repo = repositorio
        self._relogio = relogio
        self._pasta = pasta_contratos
        self._trava = threading.Lock()

    # ------------------------------------------------------------------ leitura

    def versao_atual(self) -> int:
        """Número da versão ativa, ou 0 se ainda não há nenhuma registrada."""
        return max((v.versao for v in self._repo.listar()), default=0)

    def conjunto_em(self, versao: int | None = None) -> ConjuntoConfiguracao | None:
        """Configuração completa na ``versao`` (a ativa, se omitida). ``None`` se não há versão."""
        ultimas: dict[str, VersaoConfiguracao] = {}
        for linha in self._repo.listar():
            if versao is not None and linha.versao > versao:
                continue
            if linha.agente_id not in ultimas or linha.versao > ultimas[linha.agente_id].versao:
                ultimas[linha.agente_id] = linha
        if ID_GLOBAL not in ultimas or ID_PERFIS not in ultimas:
            return None
        perfis = ultimas[ID_PERFIS].conteudo.get("perfis", [])
        agentes = {
            i: linha.conteudo
            for i, linha in sorted(ultimas.items())
            if i not in {ID_GLOBAL, ID_PERFIS}
        }
        return ConjuntoConfiguracao(ultimas[ID_GLOBAL].conteudo, agentes, list(perfis))

    def _linhas_do_item(self, agente_id: str) -> list[VersaoConfiguracao]:
        linhas = sorted(
            (v for v in self._repo.listar() if v.agente_id == agente_id), key=lambda v: v.versao
        )
        if not linhas:
            raise KeyError(agente_id)
        return linhas

    def versao_do_item(self, agente_id: str, versao: int) -> VersaoConfiguracao:
        """Linha do item na versão exata. ``KeyError`` se o item não teve essa versão."""
        for linha in self._linhas_do_item(agente_id):
            if linha.versao == versao:
                return linha
        raise KeyError(f"{agente_id}@{versao}")

    def linha_ativa(self, agente_id: str, versao: int | None = None) -> VersaoConfiguracao:
        """Linha do item vigente na ``versao`` da configuração (a ativa, se omitida).

        ``KeyError`` se o item não existe ou não tinha linha até essa versão.
        """
        linhas = [
            v for v in self._linhas_do_item(agente_id) if versao is None or v.versao <= versao
        ]
        if not linhas:
            raise KeyError(f"{agente_id}@{versao}")
        return linhas[-1]

    def historico(self, agente_id: str) -> list[RegistroHistorico]:
        """Versões do item, da mais recente para a mais antiga, com o diff de cada uma (30.6)."""
        registros: list[RegistroHistorico] = []
        anterior: Documento = {}
        for linha in self._linhas_do_item(agente_id):
            atual = linha.conteudo
            registros.append(RegistroHistorico(linha, tuple(diferencas(anterior, atual))))
            anterior = atual
        return registros[::-1]

    def comparar(self, agente_id: str, de: int, para: int) -> list[Diferenca]:
        """O que muda indo da versão ``de`` para a versão ``para`` do mesmo item (Req 30.6)."""
        return diferencas(
            self.versao_do_item(agente_id, de).conteudo,
            self.versao_do_item(agente_id, para).conteudo,
        )

    # ------------------------------------------------------------------ escrita

    def _gravar(
        self,
        itens: Mapping[str, Mapping[str, Any]],
        responsavel: str,
        origem_rollback: int | None = None,
    ) -> list[VersaoConfiguracao]:
        ts = self._relogio()
        proxima = self.versao_atual() + 1
        linhas = [
            VersaoConfiguracao.criar(i, proxima, ts, responsavel, c, origem_rollback)
            for i, c in sorted(itens.items())
        ]
        self._repo.gravar(linhas)
        return linhas

    def _checar_pedido(self, responsavel: str) -> None:
        if not responsavel.strip():
            raise ErroConfiguracao([violacao("responsavel", "responsavel_obrigatorio")])
        if self._relogio().tzinfo is None:
            raise ValueError("O relógio deve devolver data e hora com fuso (ISO 8601).")

    def registrar_inicial(self, conjunto: ConjuntoConfiguracao, responsavel: str) -> int:
        """Grava a configuração carregada dos arquivos como primeira versão, se não há versão.

        Devolve a versão ativa. Com o repositório já preenchido, não grava nada.
        """
        with self._trava:
            self._checar_pedido(responsavel)
            if self._repo.listar():
                return self.versao_atual()
            achados = validar_completo(conjunto, self._pasta)
            if achados:
                raise ErroConfiguracao(achados)
            self._gravar({i: _conteudo_do_item(conjunto, i) for i in _itens(conjunto)}, responsavel)
            return self.versao_atual()

    def aplicar(
        self, agente_id: str, conteudo: Mapping[str, Any], responsavel: str
    ) -> VersaoConfiguracao:
        """Valida e registra uma alteração do item como nova versão (Req 30.1, 30.2, 30.4).

        ``agente_id`` é ``global``, ``perfis`` ou o id de um agente já registrado. Se o conteúdo
        é igual ao da versão ativa do item, nada muda e a versão ativa é devolvida. Conteúdo
        inválido levanta ``ErroConfiguracao`` e não grava nada.
        """
        with self._trava:
            self._checar_pedido(responsavel)
            atual = self.conjunto_em()
            if atual is None or agente_id not in _itens(atual):
                raise KeyError(agente_id)
            ativa = self._linhas_do_item(agente_id)[-1]
            if calcular_hash(conteudo) == ativa.hash:
                return ativa
            self._validar_troca(atual, agente_id, conteudo)
            return self._gravar({agente_id: conteudo}, responsavel)[0]

    def reverter(self, agente_id: str, versao: int, responsavel: str) -> VersaoConfiguracao:
        """Rollback: reaplica o conteúdo da ``versao`` do item como versão nova (Req 30.5).

        ``KeyError`` se o item ou a versão não existem. O conteúdo é revalidado contra o estado
        atual, e a falha levanta ``ErroConfiguracao`` sem gravar.
        """
        with self._trava:
            self._checar_pedido(responsavel)
            alvo = self.versao_do_item(agente_id, versao)
            atual = self.conjunto_em()
            if atual is None:
                raise KeyError(agente_id)
            conteudo = alvo.conteudo
            self._validar_troca(atual, agente_id, conteudo)
            return self._gravar({agente_id: conteudo}, responsavel, origem_rollback=versao)[0]

    def _validar_troca(
        self, atual: ConjuntoConfiguracao, agente_id: str, conteudo: Mapping[str, Any]
    ) -> None:
        achados: list[Violacao] = []
        if agente_id not in {ID_GLOBAL, ID_PERFIS} and conteudo.get("agente") != agente_id:
            achados.append(violacao("agente", "agente_divergente", agente_id))
        achados += validar_completo(_trocar_item(atual, agente_id, conteudo), self._pasta)
        if achados:
            raise ErroConfiguracao(achados)
