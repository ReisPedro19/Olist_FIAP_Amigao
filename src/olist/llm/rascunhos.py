"""Identificador e versão dos rascunhos gerados por Subagente_IA (Req 2.7).

Todo texto que um Subagente_IA gera para um humano revisar é um rascunho e recebe um
``rascunho_id`` e uma ``versao``. A primeira geração cria o id e a versão 1. Uma nova geração
do mesmo rascunho (``gerar_rascunho`` depois de ``rejeitar``, ou ``editar``, R-19) chega com o
``rascunho_id`` anterior e recebe a versão seguinte. O conteúdo do rascunho fica no Card e no
caso, nunca aqui: este módulo guarda só o contador de versões.

A origem do id é injetável (``FonteRascunhoId``), como a do identificador do bloco de dado em
``delimitacao``. Em produção ela é aleatória. No Modo_Simulado e nos testes ela é sequencial, e
a mesma sequência de chamadas gera os mesmos ids e versões.

Os ids não podem ter 32 hexadecimais seguidos: o Log_Estruturado trata essa forma como chave de
API e a omite (Req 32.4).
"""

from __future__ import annotations

import re
import secrets
import threading
from dataclasses import dataclass
from typing import Final, Protocol

PREFIXO_PADRAO: Final = "rasc"
_FORMATO_ID: Final = re.compile(r"[A-Za-z0-9_-]{1,64}")


class RascunhoIdInvalido(ValueError):
    """O ``rascunho_id`` recebido do chamador não tem a forma de um identificador."""


def validar_rascunho_id(rascunho_id: str | None) -> None:
    """Recusa um id com texto livre, que iria ao log. ``None`` (rascunho novo) é aceito."""
    if rascunho_id is not None and not _FORMATO_ID.fullmatch(rascunho_id):
        raise RascunhoIdInvalido("rascunho_id fora do formato de identificador")


@dataclass(frozen=True)
class Rascunho:
    """Referência a uma versão de rascunho: ``{"rascunho_id", "versao"}`` do Card (design)."""

    rascunho_id: str
    versao: int


class FonteRascunhoId(Protocol):
    """Origem do ``rascunho_id`` de um rascunho novo. Injetável para testes e Modo_Simulado."""

    def novo(self) -> str: ...


class FonteRascunhoAleatoria:
    """Id imprevisível, de ``secrets`` (64 bits em hexadecimal). Padrão fora do Modo_Simulado."""

    def __init__(self, prefixo: str = PREFIXO_PADRAO) -> None:
        self._prefixo = prefixo

    def novo(self) -> str:
        return f"{self._prefixo}-{secrets.token_hex(8)}"


class FonteRascunhoSequencial:
    """Id determinístico ``rasc-000001``, ``rasc-000002``... Seguro entre threads."""

    def __init__(self, prefixo: str = PREFIXO_PADRAO, inicio: int = 1) -> None:
        if inicio < 0:
            raise ValueError("o início da sequência não pode ser negativo")
        self._prefixo = prefixo
        self._proximo = inicio
        self._trava = threading.Lock()

    def novo(self) -> str:
        with self._trava:
            numero = self._proximo
            self._proximo += 1
        return f"{self._prefixo}-{numero:06d}"


class VersionadorRascunhos:
    """Dá ``rascunho_id`` e versão incremental a cada rascunho gerado (Req 2.7)."""

    def __init__(self, fonte: FonteRascunhoId | None = None) -> None:
        self._fonte: FonteRascunhoId = fonte or FonteRascunhoAleatoria()
        self._versoes: dict[str, int] = {}
        self._trava = threading.Lock()

    def registrar(self, rascunho_id: str | None = None) -> Rascunho:
        """Cria o rascunho (``rascunho_id`` ausente) ou acrescenta uma versão ao existente.

        Um id que o versionador ainda não conhece começa na versão 1, por exemplo depois de
        reiniciar o processo com o caso já gravado.
        """
        validar_rascunho_id(rascunho_id)
        with self._trava:
            identificador = rascunho_id if rascunho_id is not None else self._fonte.novo()
            versao = self._versoes.get(identificador, 0) + 1
            self._versoes[identificador] = versao
        return Rascunho(identificador, versao)

    def versao_atual(self, rascunho_id: str) -> int:
        """Última versão gerada do rascunho, ou 0 se ele não existe."""
        with self._trava:
            return self._versoes.get(rascunho_id, 0)
