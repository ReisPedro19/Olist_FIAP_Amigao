"""Cofre_Segredos por variáveis de ambiente e disponibilidade do Perfil_LLM (Req 32.1, 32.2, 32.6).

O Perfil_LLM guarda só o NOME do segredo (``segredo_ref``). O valor é lido da variável de
ambiente do servidor no momento da chamada e viaja num ``Segredo``, cujo ``repr`` e ``str`` nunca
mostram o valor (Property 44). Nenhuma mensagem de erro, log ou resposta deste módulo traz o valor.

Segredo ausente (variável não definida, vazia ou só com espaços) marca o perfil como
``indisponivel`` e informa o NOME do segredo que falta (Req 32.6). Perfil sem ``segredo_ref``
(simulado, Ollama local) não depende de segredo e fica ``disponivel``.

Segredo de LLM só com nome permitido (Req 32.1, Property 3, Property 44). O ``CofreAmbiente`` também
guarda segredos da Plataforma (``PSEUDONIMO_CHAVE``, ``REATIVACAO_SALT``). Um Perfil_LLM que
apontasse para eles mandaria o valor ao provedor no cabeçalho de autenticação. Por isso o
``segredo_ref`` de um perfil precisa estar na lista de ``nome_segredo_llm`` (prefixo ``OLIST_LLM_``
ou o nome padrão de um provedor). O ``CofreLLM`` e as funções deste módulo recusam qualquer outro
nome como se o segredo não existisse: o perfil fica ``indisponivel`` e o adaptador não chama.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Final, Literal, Protocol, runtime_checkable

from olist.llm.adaptador import PerfilLLM
from olist.observabilidade.variaveis_ambiente import ler_variavel

#: Mesmo padrão de ``contratos/configuracao/comum.json#/$defs/nome_segredo``.
PADRAO_NOME_SEGREDO: Final = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")
#: Nome com cara de chave de API colada no lugar do nome (o contrato também o recusa).
_PARECE_CHAVE: Final = re.compile(r"^((AKIA|ASIA)[A-Z0-9]{16}|[A-Z0-9]{32,})$")
#: Mesmo padrão de ``contratos/configuracao/comum.json#/$defs/nome_segredo_llm``: nomes que um
#: Perfil_LLM pode usar. Os segredos da Plataforma ficam de fora por construção.
PADRAO_NOME_SEGREDO_LLM: Final = re.compile(
    r"^(OLIST_LLM_[A-Z0-9_]{1,54}|OPENAI_API_KEY|ANTHROPIC_API_KEY|GEMINI_API_KEY"
    r"|AZURE_OPENAI_API_KEY|AWS_BEARER_TOKEN_BEDROCK)$"
)
#: Texto que substitui um ``segredo_ref`` inválido nas mensagens: o valor pode ser uma chave.
NOME_INVALIDO: Final = "<nome_invalido>"

EstadoPerfil = Literal["disponivel", "indisponivel"]


def nome_segredo_valido(nome: object) -> bool:
    """Diz se ``nome`` é um nome de segredo aceito pelo contrato do Perfil_LLM."""
    return (
        isinstance(nome, str)
        and PADRAO_NOME_SEGREDO.fullmatch(nome) is not None
        and _PARECE_CHAVE.fullmatch(nome) is None
    )


def nome_segredo_llm_valido(nome: object) -> bool:
    """Diz se ``nome`` pode ser o ``segredo_ref`` de um Perfil_LLM (lista ``nome_segredo_llm``)."""
    return (
        isinstance(nome, str)
        and nome_segredo_valido(nome)
        and PADRAO_NOME_SEGREDO_LLM.fullmatch(nome) is not None
    )


def nome_seguro(nome: object) -> str:
    """Devolve o nome se for válido. Senão devolve ``<nome_invalido>``, sem ecoar o valor."""
    return nome if isinstance(nome, str) and nome_segredo_valido(nome) else NOME_INVALIDO


class Segredo:
    """Valor de um segredo que não aparece em ``repr``, ``str``, log nem exceção."""

    __slots__ = ("_valor",)

    def __init__(self, valor: str) -> None:
        self._valor = valor

    def revelar(self) -> str:
        """Entrega o valor, só para montar o cabeçalho de autenticação da chamada."""
        return self._valor

    def __repr__(self) -> str:
        return "Segredo(<oculto>)"

    __str__ = __repr__

    def __format__(self, _formato: str) -> str:
        return "Segredo(<oculto>)"

    def __eq__(self, outro: object) -> bool:
        return isinstance(outro, Segredo) and outro._valor == self._valor

    def __hash__(self) -> int:
        return hash(self._valor)

    def __reduce__(self) -> tuple[type[Segredo], tuple[str]]:
        # Impede que cópia ou serialização levem o valor para fora do processo por engano.
        raise TypeError("Segredo não pode ser serializado.")


class SegredoAusente(LookupError):
    """O segredo não existe no Cofre_Segredos. A mensagem traz só o nome (Req 32.6)."""

    def __init__(self, nome: object) -> None:
        self.nome = nome_seguro(nome)
        super().__init__(f"Segredo ausente: {self.nome}.")


@runtime_checkable
class CofreSegredos(Protocol):
    """Interface do Cofre_Segredos. A implementação padrão lê variáveis de ambiente (Req 32.1)."""

    def presente(self, nome: str) -> bool: ...

    def obter(self, nome: str) -> Segredo:
        """Devolve o segredo ou levanta ``SegredoAusente``."""
        ...


class CofreAmbiente:
    """Cofre_Segredos sobre variáveis de ambiente do servidor.

    Lê o ambiente a cada consulta, sem guardar cópia dos valores, então uma troca de chave vale
    na chamada seguinte. Os testes passam um ``Mapping`` no lugar de ``os.environ``.
    """

    def __init__(self, ambiente: Mapping[str, str] | None = None) -> None:
        self._ambiente = ambiente

    def _ler(self, nome: str) -> str | None:
        if not nome_segredo_valido(nome):
            return None
        valor = ler_variavel(nome, ambiente=self._ambiente)
        if valor is None or not valor.strip():
            return None
        return valor

    def presente(self, nome: str) -> bool:
        return self._ler(nome) is not None

    def obter(self, nome: str) -> Segredo:
        valor = self._ler(nome)
        if valor is None:
            raise SegredoAusente(nome)
        return Segredo(valor)


class CofreLLM:
    """Cofre_Segredos do Gateway_LLM e dos adaptadores: só nomes de ``nome_segredo_llm``.

    Envolve o cofre da Plataforma. Nome fora da lista conta como ausente e ``obter`` levanta
    ``SegredoAusente`` sem consultar o cofre de baixo, então o valor nem é lido.
    """

    def __init__(self, cofre: CofreSegredos | None = None) -> None:
        self._cofre: CofreSegredos = cofre if cofre is not None else CofreAmbiente()

    def presente(self, nome: str) -> bool:
        return nome_segredo_llm_valido(nome) and self._cofre.presente(nome)

    def obter(self, nome: str) -> Segredo:
        if not nome_segredo_llm_valido(nome):
            raise SegredoAusente(nome)
        return self._cofre.obter(nome)


@dataclass(frozen=True)
class SituacaoPerfil:
    """Disponibilidade de um Perfil_LLM para o Console_Admin e para o Gateway (Req 32.6, 32.7).

    Mostra só o nome do segredo e o indicador de presença, nunca o valor.
    """

    perfil_id: str
    estado: EstadoPerfil
    segredo_ref: str | None = None
    segredo_presente: bool = True
    segredo_ausente: str | None = None

    @property
    def disponivel(self) -> bool:
        return self.estado == "disponivel"


def situacao_do_perfil(perfil: PerfilLLM, cofre: CofreSegredos) -> SituacaoPerfil:
    """Marca o perfil como ``indisponivel`` quando o segredo referenciado não existe (Req 32.6)."""
    ref = perfil.segredo_ref
    if ref is None:
        return SituacaoPerfil(perfil.id, "disponivel")
    if nome_segredo_llm_valido(ref) and cofre.presente(ref):
        return SituacaoPerfil(perfil.id, "disponivel", segredo_ref=ref, segredo_presente=True)
    nome = nome_seguro(ref)
    return SituacaoPerfil(
        perfil.id,
        "indisponivel",
        segredo_ref=nome,
        segredo_presente=False,
        segredo_ausente=nome,
    )


def perfis_disponiveis(perfis: Iterable[PerfilLLM], cofre: CofreSegredos) -> list[PerfilLLM]:
    """Mantém, na ordem recebida, só os perfis cujo segredo existe (ou que não usam segredo)."""
    return [p for p in perfis if situacao_do_perfil(p, cofre).disponivel]


def segredo_do_perfil(perfil: PerfilLLM, cofre: CofreSegredos) -> Segredo | None:
    """Lê o segredo do perfil no momento da chamada. ``None`` quando o perfil não usa segredo.

    Levanta ``SegredoAusente`` quando ``segredo_ref`` aponta para um segredo que não existe.
    """
    if perfil.segredo_ref is None:
        return None
    if not nome_segredo_llm_valido(perfil.segredo_ref):
        raise SegredoAusente(perfil.segredo_ref)
    return cofre.obter(perfil.segredo_ref)
