"""Leitura de variáveis de ambiente: ``os.environ`` primeiro, ``.env`` da raiz como reserva.

A regra D10 (Req 32.1) exige que segredos venham do ambiente do processo, nunca de arquivo de
configuração. Para a execução local, o ``.env`` da raiz do repositório é lido como reserva quando
a variável não está em ``os.environ``. Assim:

- um ``export`` na sessão continua valendo sobre o arquivo (e o ``uv run --env-file`` também, pois
  injeta em ``os.environ``);
- os testes que injetam um ``Mapping`` próprio (``CofreAmbiente``, ``pasta_do_ambiente``) seguem
  isolados do ``.env`` real, porque ``ambiente`` informado troca as duas origens;
- ``monkeypatch.setenv`` continua vencendo, já que escreve em ``os.environ``;
- durante o pytest o ``.env`` não é lido: os testes rodam sem rede e sem credenciais e precisam
  ser determinísticos, e um ``monkeypatch.delenv`` limpa ``os.environ`` mas não o arquivo ``.env``.

O módulo fica em ``observabilidade`` porque é a única camada que ``dados`` e ``llm`` podem
importar (ADR-003, matriz "quem chama quem"), e as duas precisam ler variáveis de ambiente. Só usa
a biblioteca padrão e ``python-dotenv`` (dependência direta do ``pyproject.toml``).
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import overload

from dotenv import dotenv_values

NOME_ARQUIVO_ENV: str = ".env"


def _em_testes() -> bool:
    """True durante a execução do pytest (o próprio pytest define ``PYTEST_CURRENT_TEST``)."""
    return "PYTEST_CURRENT_TEST" in os.environ


def _valores_do_dotenv() -> Mapping[str, str | None]:
    """Conteúdo do ``.env`` da pasta atual (raiz do repositório), vazio se não existir."""
    caminho = Path.cwd() / NOME_ARQUIVO_ENV
    if not caminho.is_file():
        return {}
    # Sem interpolação: um valor com `$` (ex.: hash) fica literal, sem virar referência a outra
    # variável nem sumir quando a variável referida não existe.
    return dotenv_values(caminho, interpolate=False)


@overload
def ler_variavel(nome: str, *, ambiente: Mapping[str, str] | None = None, padrao: str) -> str: ...


@overload
def ler_variavel(
    nome: str, *, ambiente: Mapping[str, str] | None = None, padrao: None = None
) -> str | None: ...


def ler_variavel(
    nome: str, *, ambiente: Mapping[str, str] | None = None, padrao: str | None = None
) -> str | None:
    """Devolve o valor de ``nome``: ``os.environ`` primeiro, depois o ``.env`` da raiz.

    ``ambiente`` troca as duas origens por um ``Mapping`` fixo (seam dos testes); com ele
    informado, ``os.environ`` e ``.env`` não são consultados. Valor ausente ou vazio devolve
    ``padrao``.
    """
    if ambiente is not None:
        valor: str | None = ambiente.get(nome)
    else:
        valor = os.environ.get(nome)
        if (valor is None or valor == "") and not _em_testes():
            valor = _valores_do_dotenv().get(nome)
    if valor is None or valor == "":
        return padrao
    return valor
