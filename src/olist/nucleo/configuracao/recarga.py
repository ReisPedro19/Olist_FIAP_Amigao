"""Recarga_Quente com troca atômica e versão fixa por requisição (tarefa 7.5).

Requisitos: 30.3, 30.7 e 30.8.

A configuração em uso é um ``ConfiguracaoVigente``: uma fotografia imutável com o número da
versão, o conjunto completo e a configuração efetiva de cada agente e subagente, já resolvida.
``ConfiguracaoViva`` guarda um único ponteiro para a fotografia vigente.

- Troca atômica (30.3): uma alteração aceita grava a versão nova, monta a fotografia nova
  inteira e só então troca o ponteiro. A troca é uma atribuição de referência, então quem lê
  vê a fotografia antiga ou a nova, nunca uma mistura. A Plataforma não reinicia.
- Versão fixa (30.7, 30.8): quem começa uma requisição chama ``vigente()`` uma vez e usa só
  essa fotografia até o fim. Uma recarga no meio não a altera, e ``versao`` é o valor que vai
  ao ``versao_config`` do envelope, do Card e do Log_Estruturado.
- Falha (30.4): alteração inválida levanta ``ErroConfiguracao`` antes de qualquer troca, e o
  ponteiro continua na fotografia anterior.

A leitura não usa trava. As escritas se serializam em uma trava própria. O repositório de
versões é a fonte da verdade depois da primeira carga: os arquivos de ``config/`` só dão a
primeira versão (``iniciar``).

Aviso de versão nova (Req 46.3): ``observar`` registra quem quer saber de cada versão nova
(a composição liga o evento SSE ``config.versao_mudou``). O aviso sai depois da troca do ponteiro e
fora da trava, só quando a versão vigente mudou: conteúdo igual ao ativo não avisa. Falha de quem
observa não desfaz a versão, que já está gravada e vigente.
"""

from __future__ import annotations

import copy
import json
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

from olist.nucleo.configuracao.heranca import ID_GLOBAL, ConfiguracaoEfetiva, resolver_todas
from olist.nucleo.configuracao.modelos import (
    ConjuntoConfiguracao,
    Documento,
    ia_habilitada_do_global,
    modo_simulado_do_global,
)
from olist.nucleo.configuracao.versoes import ServicoVersoes, VersaoConfiguracao

_COMUM: Final = Path(__file__).resolve().parents[4] / "contratos" / "configuracao" / "comum.json"


@lru_cache(maxsize=1)
def limites_requisicao_padrao() -> tuple[int, int]:
    """Padrões seguros de ``limites_requisicao`` lidos do contrato (``comum.json``), sem literal
    no código. Valem quando a Global não traz o campo. Valores provisórios (``<definir>``)."""
    props = json.loads(_COMUM.read_text(encoding="utf-8"))["$defs"]["limites_requisicao"][
        "properties"
    ]
    return int(props["max_texto_editado"]["default"]), int(props["max_corpo_bytes"]["default"])


@lru_cache(maxsize=1)
def janela_reversao_padrao_minutos() -> int:
    """Padrão provisório (``<definir>``) da janela do "desfazer", lido do contrato (``comum.json``),
    sem literal no código. Vale quando a Global não traz ``reversao.janela_minutos``."""
    props = json.loads(_COMUM.read_text(encoding="utf-8"))["$defs"]["reversao"]["properties"]
    return int(props["janela_minutos"]["default"])


@dataclass(frozen=True)
class ConfiguracaoVigente:
    """Fotografia imutável da configuração em uma versão. Toda leitura devolve uma cópia."""

    versao: int
    _conjunto: ConjuntoConfiguracao = field(repr=False)
    _efetivas: Mapping[str, ConfiguracaoEfetiva] = field(repr=False)

    @classmethod
    def montar(cls, versao: int, conjunto: ConjuntoConfiguracao) -> ConfiguracaoVigente:
        copia = copy.deepcopy(conjunto)
        return cls(versao, copia, resolver_todas(copia))

    def efetiva(self, id_config: str) -> ConfiguracaoEfetiva:
        """Configuração efetiva de ``global``, de um agente ou de um subagente (``KeyError``)."""
        return copy.deepcopy(self._efetivas[id_config])

    def esta_habilitado(self, id_config: str) -> bool:
        """Se o agente está habilitado. Sem configuração (``KeyError``) vale como desabilitado."""
        try:
            return bool(self._efetivas[id_config].valores.get("habilitado", False))
        except KeyError:
            return False

    def ia_habilitada(self) -> bool:
        """Interruptor global da IA (Req 47.7), lido da Configuracao_Global desta versão.
        A herança não leva ``ia_habilitada`` aos agentes (``CHAVES_SO_GLOBAIS``), então os valores
        efetivos de um agente nunca o trazem. Quem monta o ``ConfigLLM`` usa ``valores_llm``.
        """
        return ia_habilitada_do_global(self._efetivas[ID_GLOBAL].valores)

    def modo_simulado(self) -> bool:
        """Modo_Simulado global desta versão (Req 36.4, 36.7). Ausente vale verdadeiro.
        A troca é uma versão nova da Global, aplicada por Recarga_Quente como qualquer outra.
        """
        return modo_simulado_do_global(self._efetivas[ID_GLOBAL].valores)

    def limite_requisicoes_por_minuto(self) -> int | None:
        """``rate_limit.requisicoes_por_minuto`` da Configuracao_Global (Req 47.6).
        ``None`` é o ``<definir>`` do contrato. Lê sem copiar, porque a API consulta a cada
        requisição.
        """
        bloco = self._efetivas[ID_GLOBAL].valores.get("rate_limit") or {}
        limite = bloco.get("requisicoes_por_minuto")
        if limite is None:
            return None
        if isinstance(limite, bool) or not isinstance(limite, int) or limite < 1:
            raise ValueError("rate_limit.requisicoes_por_minuto precisa ser inteiro positivo")
        return limite

    def limites_requisicao(self) -> tuple[int, int]:
        """``(max_texto_editado, max_corpo_bytes)`` de ``limites_requisicao`` (Global).
        Campo ausente vale o padrão seguro do contrato (``limites_requisicao_padrao``).
        Valor que não é inteiro positivo levanta ``ValueError``.
        """
        bloco = self._efetivas[ID_GLOBAL].valores.get("limites_requisicao") or {}
        padrao_texto, padrao_corpo = limites_requisicao_padrao()
        texto = bloco.get("max_texto_editado", padrao_texto)
        corpo = bloco.get("max_corpo_bytes", padrao_corpo)
        for valor in (texto, corpo):
            if isinstance(valor, bool) or not isinstance(valor, int) or valor < 1:
                raise ValueError("limites_requisicao precisa ter inteiros positivos")
        return texto, corpo

    def janela_reversao(self) -> timedelta:
        """Janela do "desfazer" (``reversao.janela_minutos`` da Global, gate 6.6).
        Campo ausente vale o padrão do contrato. Valor que não é inteiro positivo levanta
        ``ValueError``.
        """
        bloco = self._efetivas[ID_GLOBAL].valores.get("reversao") or {}
        minutos = bloco.get("janela_minutos", janela_reversao_padrao_minutos())
        if isinstance(minutos, bool) or not isinstance(minutos, int) or minutos < 1:
            raise ValueError("reversao.janela_minutos precisa ser inteiro positivo")
        return timedelta(minutes=minutos)

    def valores_llm(self, id_config: str) -> Documento:
        """Valores efetivos de ``id_config`` mais o interruptor global, para o ``ConfigLLM``.
        Sem o interruptor, ``ConfigLLM.de_valores`` assumiria ``ia_habilitada`` verdadeiro para
        todo agente e o Req 47.7 não valeria.
        """
        valores = self.efetiva(id_config).valores
        valores["ia_habilitada"] = self.ia_habilitada()
        return valores

    def perfis(self) -> list[Documento]:
        """Perfis_LLM da versão (só nomes de segredo, nunca valores)."""
        return copy.deepcopy(self._conjunto.perfis)

    def conjunto(self) -> ConjuntoConfiguracao:
        return copy.deepcopy(self._conjunto)

    def ids(self) -> list[str]:
        return sorted(self._efetivas)


ObservadorVersao = Callable[[VersaoConfiguracao], None]
"""Recebe a linha de ``config_versao`` que acabou de entrar em vigor."""


class ConfiguracaoViva:
    """Ponteiro atômico para a configuração vigente e as operações que o trocam."""

    def __init__(self, versoes: ServicoVersoes) -> None:
        self._versoes = versoes
        self._trava = threading.Lock()
        self._vigente: ConfiguracaoVigente | None = None
        self._observadores: tuple[ObservadorVersao, ...] = ()

    def observar(self, observador: ObservadorVersao) -> None:
        """Avisa ``observador`` de cada versão nova que ``aplicar`` ou ``reverter`` põe em vigor."""
        with self._trava:
            self._observadores = (*self._observadores, observador)

    # ---------------------------------------------------------------- leitura

    @property
    def versoes(self) -> ServicoVersoes:
        """Serviço de Versões por trás do ponteiro. A API o usa só para ler o histórico."""
        return self._versoes

    def vigente(self) -> ConfiguracaoVigente:
        """A fotografia vigente agora. Chame uma vez por requisição e guarde (Req 30.7).

        ``RuntimeError`` se a configuração ainda não foi iniciada.
        """
        atual = self._vigente  # uma única leitura da referência
        if atual is None:
            raise RuntimeError(
                "Configuração não iniciada: chame iniciar() na criação da aplicação."
            )
        return atual

    def na_versao(self, versao: int) -> ConfiguracaoVigente:
        """A fotografia da ``versao`` pedida (Req 30.7, 30.8).

        Quem fixou ``versao`` no envelope no início da execução a recupera aqui, mesmo que uma
        recarga tenha trocado o ponteiro no meio. Na versão vigente devolve a própria fotografia.
        ``RuntimeError`` se a versão não existe.
        """
        atual = self.vigente()
        if atual.versao == versao:
            return atual
        conjunto = self._versoes.conjunto_em(versao) if 1 <= versao <= atual.versao else None
        if conjunto is None:
            raise RuntimeError(f"Versão de configuração {versao} não existe.")
        return ConfiguracaoVigente.montar(versao, conjunto)

    # ---------------------------------------------------------------- escrita

    def iniciar(self, conjunto: ConjuntoConfiguracao, responsavel: str) -> ConfiguracaoVigente:
        """Registra a primeira versão, se o repositório está vazio, e publica a fotografia.

        Com versões já gravadas, vale o estado do repositório e ``conjunto`` é ignorado.
        """
        with self._trava:
            self._versoes.registrar_inicial(conjunto, responsavel)
            return self._publicar()

    def aplicar(
        self, agente_id: str, conteudo: Mapping[str, Any], responsavel: str
    ) -> VersaoConfiguracao:
        """Valida, registra a versão e troca a fotografia vigente (Req 30.2, 30.3, 30.4).

        Alteração inválida levanta ``ErroConfiguracao`` e o ponteiro não muda.
        """
        with self._trava:
            antes = self._versao_em_vigor()
            versao = self._versoes.aplicar(agente_id, conteudo, responsavel)
            mudou = self._publicar().versao != antes
            observadores = self._observadores
        if mudou:
            self._avisar(observadores, versao)
        return versao

    def reverter(self, agente_id: str, versao: int, responsavel: str) -> VersaoConfiguracao:
        """Rollback (Req 30.5) com a mesma troca atômica de ``aplicar``."""
        with self._trava:
            antes = self._versao_em_vigor()
            nova = self._versoes.reverter(agente_id, versao, responsavel)
            mudou = self._publicar().versao != antes
            observadores = self._observadores
        if mudou:
            self._avisar(observadores, nova)
        return nova

    def _versao_em_vigor(self) -> int | None:
        return None if self._vigente is None else self._vigente.versao

    @staticmethod
    def _avisar(observadores: tuple[ObservadorVersao, ...], versao: VersaoConfiguracao) -> None:
        for observador in observadores:
            try:
                observador(versao)
            except Exception:  # o aviso é acessório: a versão já vale (Req 30.3)
                continue

    def _publicar(self) -> ConfiguracaoVigente:
        versao = self._versoes.versao_atual()
        conjunto = self._versoes.conjunto_em(versao)
        if conjunto is None:
            raise RuntimeError("Nenhuma versão de configuração registrada.")
        atual = self._vigente
        if atual is not None and atual.versao == versao:
            return atual
        nova = ConfiguracaoVigente.montar(versao, conjunto)  # monta tudo antes de trocar
        self._vigente = nova  # troca atômica do ponteiro
        return nova
