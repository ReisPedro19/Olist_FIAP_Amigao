"""``cliente_pseudo`` por HMAC-SHA-256 com a chave ``PSEUDONIMO_CHAVE`` do Cofre_Segredos
(Req 11.2, 11.10, 47.11; R-09; contratos/comum.json, ``cliente_pseudo``).

``cliente_pseudo = "cp1_" + hex(HMAC-SHA256(chave, customer_unique_id))[:32]``, em minúsculas,
no formato ``^cp1_[0-9a-f]{32}$``. A mesma chave e a mesma entrada dão sempre o mesmo valor, em
qualquer evento (Req 11.2). Identificadores diferentes dão pseudônimos diferentes.

**Chave.** Lida do Cofre_Segredos no momento da chamada, sem guardar cópia: uma troca de chave vale
na chamada seguinte. Sem a chave (ausente, vazia ou com menos de 32 bytes) a função falha fechada
com ``ErroChavePseudonimo``. A mensagem cita só o NOME da variável, nunca o valor, o tamanho da
chave nem o identificador do cliente. Não existe chave padrão.

**Cofre por injeção.** ``agentes`` só importa ``llm.gateway`` (ADR-003), então este módulo não
importa ``llm.cofre``. Ele recebe qualquer objeto com ``obter(nome)`` que devolva um segredo com
``revelar()``, que é o contrato do ``CofreAmbiente``. Quem monta a aplicação passa o cofre.

**Dado pessoal.** O pseudônimo é dado pessoal pseudonimizado, não anonimizado (``docs/governanca/
lgpd.md``, PR-5), porque a chave e o dataset permitem reverter ou cruzar. A retenção e a eliminação
do pseudônimo nas tabelas da Plataforma são da rotina da tarefa 9.7 (``dados/retencao.py``).

**Mesma fórmula de ``dados.pseudonimo``.** ``dados`` precisa do pseudônimo nas visões e nos
Dados_Sinteticos e não importa nenhuma outra camada, e a matriz do ADR-003 não deixa ``agentes``
importar ``dados.pseudonimo`` (só ``dados.repositorio``). Por isso a fórmula existe nos dois
lugares. O teste ``tests/agentes/test_pseudonimo.py`` compara os dois com Hypothesis e quebra se
um dia divergirem. Diferenças de contrato, de propósito: aqui a chave vem do Cofre e não direto do
ambiente, e um ``customer_unique_id`` vazio é recusado, para que clientes sem identificador não
caiam todos no mesmo pseudônimo.

**Pendência do piloto: rotação da chave.** Trocar ``PSEUDONIMO_CHAVE`` muda todos os pseudônimos e
exige reprocessar os registros (``caso_review``, ``grupo_reativacao``, ``opt_out``, ``feedback``,
Log_Estruturado). Antes de reprocessar, um pedido do Titular feito depois da rotação não encontra os
registros antigos, e um opt-out gravado com a chave antiga deixa de bloquear contato. Está
registrada em ``docs/governanca/lgpd.md``, seção 5.4, item 5, e a versão da chave por opt-out é da
tarefa 3.11 (achado M3 da revisão LGPD). Este módulo não implementa rotação nem versão de chave.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from typing import Final, Protocol

PREFIXO: Final = "cp1_"
VARIAVEL_CHAVE: Final = "PSEUDONIMO_CHAVE"
TAMANHO_MINIMO_CHAVE: Final = 32
TAMANHO_HEX: Final = 32

#: Formato do contrato (``comum.json``). Use ``fullmatch``.
PADRAO: Final = re.compile(r"^cp1_[0-9a-f]{32}\Z")


class ErroChavePseudonimo(ValueError):
    """Chave ausente ou curta demais, ou identificador vazio. A mensagem nunca traz valor."""


class _SegredoLegivel(Protocol):
    def revelar(self) -> str: ...


class CofrePseudonimo(Protocol):
    """O que a pseudonimização precisa do Cofre_Segredos (satisfeito por ``CofreAmbiente``)."""

    def obter(self, nome: str) -> _SegredoLegivel:
        """Devolve o segredo ou levanta ``LookupError`` (``SegredoAusente`` é um)."""
        ...


def eh_pseudonimo(valor: object) -> bool:
    """Diz se ``valor`` tem o formato ``cp1_`` mais 32 hexadecimais minúsculos."""
    return isinstance(valor, str) and PADRAO.fullmatch(valor) is not None


def chave_do_cofre(cofre: CofrePseudonimo) -> bytes:
    """Lê a ``PSEUDONIMO_CHAVE`` do Cofre_Segredos. Falha fechada se faltar ou for curta."""
    try:
        valor = cofre.obter(VARIAVEL_CHAVE).revelar()
    except LookupError:
        raise ErroChavePseudonimo(
            f"{VARIAVEL_CHAVE} não definida no Cofre_Segredos: gere uma chave com ao menos "
            f"{TAMANHO_MINIMO_CHAVE} bytes aleatórios (.env.example)"
        ) from None
    chave = valor.encode("utf-8") if isinstance(valor, str) else b""
    if len(chave) < TAMANHO_MINIMO_CHAVE:
        raise ErroChavePseudonimo(
            f"{VARIAVEL_CHAVE} curta demais: use ao menos {TAMANHO_MINIMO_CHAVE} bytes aleatórios"
        )
    return chave


def pseudonimo(customer_unique_id: str, cofre: CofrePseudonimo) -> str:
    """``cliente_pseudo`` do ``customer_unique_id``, com a chave lida do Cofre_Segredos.

    Levanta ``ErroChavePseudonimo`` se a chave faltar ou for curta, ou se o identificador for
    vazio. Nenhuma mensagem de erro repete a chave nem o identificador.
    """
    if not isinstance(customer_unique_id, str) or not customer_unique_id.strip():
        raise ErroChavePseudonimo("customer_unique_id vazio: não há como gerar o cliente_pseudo")
    chave = chave_do_cofre(cofre)
    resumo = hmac.new(chave, customer_unique_id.encode("utf-8"), hashlib.sha256).hexdigest()
    return PREFIXO + resumo[:TAMANHO_HEX]
