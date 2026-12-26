"""Reativação: Grupo_Controle por hash (tarefa 19.3; R-16, Req 22.6, 22.9, 22.10, 22.11).

Decisões e premissas: ``docs/decisoes/reativacao-grupo-controle.md``. Este módulo é REGRA: não
abre DuckDB, não chama LLM e não lê o relógio. A Data_Referencia vem por argumento.

**Onde fica no pipeline (R-16).** Depois do S2 e antes do S3. Quem vai ao controle não segue
para o S3 nem para a fila de elegíveis, e não recebe mensagem preparada (22.11). A API mostra só
as quantidades (``contagem_por_grupo``).

**Regra (design, "Grupo_Controle", 22.9).** ``balde = HMAC-SHA256(sal, "olist.grupo_controle.v1:"
+ cliente_pseudo)``, primeiros 8 bytes como inteiro sem sinal, ``mod 10000``. O cliente vai ao
controle quando ``balde < limiar_baldes``, com ``limiar_baldes = round(proporcao_controle *
10000)`` (meio para cima). A proporção vem de ``reativacao.grupo_controle.proporcao_controle``
(Parametro_Calibravel, padrão 0,10, Req 48.2). O sal é o segredo cujo NOME está em
``grupo_controle.segredo_experimento_ref`` (``REATIVACAO_SALT``), lido do Cofre_Segredos a cada
chamada, nunca guardado nem gravado.

**Por que ``cliente_pseudo`` e não ``customer_unique_id``.** ``agentes`` só vê o pseudônimo
(R-09, ADR-007). Como o pseudônimo é uma função fixa do ``customer_unique_id`` para a mesma
``PSEUDONIMO_CHAVE``, a atribuição continua dependendo só do cliente e do sal. Trocar a
``PSEUDONIMO_CHAVE`` muda os pseudônimos e, com eles, os grupos: a troca já exige reprocessar o
Estado (``verificar_chave``) e abre um novo período de medição.

**Estabilidade (22.10).** A atribuição é determinística: o mesmo cliente, o mesmo sal e a mesma
proporção dão o mesmo grupo em qualquer execução, em qualquer ordem e depois de uma
Recarga_Quente que não mude a proporção. O período de medição é o trio (``VERSAO_REGRA``,
proporção, ``segredo_id``). A tabela ``grupo_reativacao`` guarda a primeira atribuição de cada
cliente no período, e o serviço recusa a execução se o grupo gravado divergir do calculado.
Com o mesmo sal, aumentar a proporção só move clientes do tratamento para o controle, nunca o
contrário, porque o balde do cliente não muda.
"""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Final, Literal, Protocol

from olist.agentes.comum.pseudonimo import PADRAO
from olist.observabilidade.log_estruturado import LogEstruturado

AGENTE_ID: Final = "reativacao"
SUBAGENTE: Final = "grupo_controle"
EVENTO_CONTROLE: Final = "grupo_controle"
#: Versão da fórmula do balde. Mudar a fórmula exige outra versão (e abre outro período).
VERSAO_REGRA: Final = "gc1"
BALDES: Final = 10_000
PREFIXO_BALDE: Final = b"olist.grupo_controle.v1:"
MENSAGEM_SEGREDO_ID: Final = b"olist.grupo_controle.segredo_id.v1"
#: Mesmo piso da ``PSEUDONIMO_CHAVE``: o sal precisa ser imprevisível para o sorteio não ser
#: reproduzido por quem conhece os pseudônimos.
TAMANHO_MINIMO_SAL: Final = 32

Grupo = Literal["tratamento", "controle"]
GRUPOS: Final[tuple[Grupo, ...]] = ("tratamento", "controle")


class ErroGrupoControle(RuntimeError):
    """Configuração, sal ou Estado fora do esperado. A mensagem nunca traz o sal nem o
    pseudônimo."""


class _SegredoLegivel(Protocol):
    def revelar(self) -> str: ...


class CofreSal(Protocol):
    """O que o Grupo_Controle precisa do Cofre_Segredos (``llm.cofre.CofreAmbiente`` atende).
    O cofre chega por injeção porque ``agentes`` não importa ``llm.cofre`` (ADR-003)."""

    def obter(self, nome: str) -> _SegredoLegivel:
        """Devolve o segredo ou levanta ``LookupError``."""
        ...


@dataclass(frozen=True)
class ParametrosGrupoControle:
    """``reativacao.grupo_controle``: proporção em baldes de 0,01 p.p. e o NOME do sal."""

    limiar_baldes: int
    segredo_ref: str

    def __post_init__(self) -> None:
        limiar = self.limiar_baldes
        if isinstance(limiar, bool) or not isinstance(limiar, int) or not 0 <= limiar <= BALDES:
            raise ErroGrupoControle(f"limiar_baldes deve ser inteiro de 0 a {BALDES}.")
        if not isinstance(self.segredo_ref, str) or not self.segredo_ref:
            raise ErroGrupoControle("segredo_experimento_ref ausente.")

    @property
    def proporcao_controle(self) -> Decimal:
        """A proporção efetiva, com 4 casas (a que vai para ``grupo_reativacao``)."""
        return (Decimal(self.limiar_baldes) / BALDES).quantize(Decimal("0.0001"))

    @classmethod
    def de_valores(cls, valores: Mapping[str, Any]) -> ParametrosGrupoControle:
        """Valores efetivos da Reativação (``ConfiguracaoEfetiva.valores``)."""
        try:
            bloco = valores["grupo_controle"]
            proporcao, ref = bloco["proporcao_controle"], bloco["segredo_experimento_ref"]
        except (KeyError, TypeError) as erro:
            raise ErroGrupoControle(
                "A configuração efetiva não tem grupo_controle.proporcao_controle e "
                "segredo_experimento_ref."
            ) from erro
        if isinstance(proporcao, bool) or not isinstance(proporcao, int | float):
            raise ErroGrupoControle("proporcao_controle deve ser número.")
        try:
            # repr do float: 0.1 vira Decimal("0.1"), sem o erro binário de Decimal(0.1)
            exata = Decimal(repr(proporcao))
        except InvalidOperation as erro:
            raise ErroGrupoControle("proporcao_controle inválida.") from erro
        if not exata.is_finite() or not 0 <= exata < 1:
            raise ErroGrupoControle("proporcao_controle deve estar em [0, 1).")
        limiar = int((exata * BALDES).quantize(Decimal(1), ROUND_HALF_UP))
        return cls(limiar, ref)


def sal_do_cofre(cofre: CofreSal, nome: str) -> bytes:
    """Lê o sal do experimento no Cofre_Segredos. Falha fechada se faltar ou for curto: sem
    sal não há sorteio, e o pipeline não segue sem Grupo_Controle (22.6)."""
    try:
        valor = cofre.obter(nome).revelar()
    except LookupError:
        raise ErroGrupoControle(
            f"{nome} não definido no Cofre_Segredos: gere ao menos {TAMANHO_MINIMO_SAL} bytes "
            "aleatórios (.env.example)"
        ) from None
    sal = valor.encode("utf-8") if isinstance(valor, str) else b""
    if len(sal) < TAMANHO_MINIMO_SAL:
        raise ErroGrupoControle(f"{nome} curto demais: use ao menos {TAMANHO_MINIMO_SAL} bytes")
    return sal


def segredo_id(sal: bytes) -> str:
    """Versão do sal: ``hex(HMAC-SHA256(sal, mensagem fixa))[:12]``, como o ``chave_id``. Vai à
    tabela para identificar o período sem gravar o sal."""
    return hmac.new(sal, MENSAGEM_SEGREDO_ID, hashlib.sha256).hexdigest()[:12]


def balde(cliente_pseudo: str, sal: bytes) -> int:
    """Balde de 0 a 9999 do cliente: HMAC-SHA256 do pseudônimo com o sal, 8 bytes, mod 10000."""
    resumo = hmac.new(sal, PREFIXO_BALDE + cliente_pseudo.encode("ascii"), hashlib.sha256)
    return int.from_bytes(resumo.digest()[:8], "big") % BALDES


def grupo_do_cliente(cliente_pseudo: str, sal: bytes, limiar_baldes: int) -> Grupo:
    """REGRA do design: controle quando ``balde < proporcao_controle * 10000``."""
    return "controle" if balde(cliente_pseudo, sal) < limiar_baldes else "tratamento"


@dataclass(frozen=True)
class Atribuicao:
    """Grupo de um cliente no período. Só pseudônimo, sem PII."""

    cliente_pseudo: str
    grupo: Grupo


def atribuir(
    clientes: Iterable[str], *, parametros: ParametrosGrupoControle, sal: bytes
) -> tuple[Atribuicao, ...]:
    """Atribui cada ``cliente_pseudo`` a tratamento ou controle, em ordem de pseudônimo e sem
    repetição. Recusa valor fora do formato ``cp1_``: o sorteio nunca vê identificador bruto."""
    unicos = set()
    for pseudo in clientes:
        if not isinstance(pseudo, str) or not PADRAO.fullmatch(pseudo):
            raise ErroGrupoControle("O Grupo_Controle recebeu um cliente sem pseudônimo.")
        unicos.add(pseudo)
    return tuple(
        Atribuicao(p, grupo_do_cliente(p, sal, parametros.limiar_baldes)) for p in sorted(unicos)
    )


def contagem_por_grupo(atribuicoes: Iterable[Atribuicao]) -> dict[str, int]:
    """Quantidade por grupo, na ordem de ``GRUPOS``. É o que a API pode mostrar (R-16)."""
    contagem: dict[str, int] = dict.fromkeys(GRUPOS, 0)
    for a in atribuicoes:
        contagem[a.grupo] += 1
    return contagem


class ArmazemGrupo(Protocol):
    """Porta de ``grupo_reativacao`` (``olist.dados.estado.ArmazemGrupoReativacao``)."""

    def registrar(
        self,
        *,
        atribuicoes: Sequence[tuple[str, str]],
        chave_id: str,
        versao_regra: str,
        proporcao_controle: Decimal,
        segredo_id: str,
        data_referencia: date,
    ) -> Mapping[str, str]:
        """Grava no período e devolve o grupo gravado de cada cliente (a primeira vale)."""
        ...


class ArmazemGrupoEmMemoria:
    """``grupo_reativacao`` em memória, para testes e para a demonstração sem Estado."""

    def __init__(self) -> None:
        self.linhas: dict[tuple[str, str, Decimal, str], dict[str, object]] = {}

    def registrar(
        self,
        *,
        atribuicoes: Sequence[tuple[str, str]],
        chave_id: str,
        versao_regra: str,
        proporcao_controle: Decimal,
        segredo_id: str,
        data_referencia: date,
    ) -> dict[str, str]:
        gravados: dict[str, str] = {}
        for pseudo, grupo in atribuicoes:
            chave = (pseudo, versao_regra, proporcao_controle, segredo_id)
            linha = self.linhas.setdefault(
                chave,
                {"grupo": grupo, "chave_id": chave_id, "data_referencia": data_referencia},
            )
            gravados[pseudo] = str(linha["grupo"])
        return gravados


@dataclass(frozen=True)
class ResultadoGrupoControle:
    """Saída da etapa: quem segue para o S3 (``tratamento``) e quem fica no controle."""

    data_referencia: date
    proporcao_controle: Decimal
    segredo_id: str
    tratamento: tuple[str, ...]
    controle: tuple[str, ...]

    def contagem(self) -> dict[str, int]:
        return {"tratamento": len(self.tratamento), "controle": len(self.controle)}


class GrupoControleReativacao:
    """Atribui, grava em ``grupo_reativacao`` e registra cada cliente de controle no
    Log_Estruturado com ``evento = grupo_controle`` e ``cliente_pseudo`` (22.11).

    ``chave_id`` devolve a versão da ``PSEUDONIMO_CHAVE`` da carga (ADR-007, M3); a raiz de
    composição a liga a ``carga_meta``. O sal é lido do ``cofre`` a cada chamada."""

    def __init__(
        self,
        *,
        armazem: ArmazemGrupo,
        log: LogEstruturado,
        cofre: CofreSal,
        chave_id: Callable[[], str],
    ) -> None:
        self._armazem = armazem
        self._log = log
        self._cofre = cofre
        self._chave_id = chave_id

    def __call__(
        self,
        clientes: Iterable[str],
        *,
        data_referencia: date,
        parametros: ParametrosGrupoControle,
        correlacao: str,
        versao_config: int | None = None,
    ) -> ResultadoGrupoControle:
        if not isinstance(data_referencia, date) or isinstance(data_referencia, datetime):
            raise ValueError("data_referencia é obrigatória e deve ser uma data, sem hora")
        sal = sal_do_cofre(self._cofre, parametros.segredo_ref)
        sid = segredo_id(sal)
        proporcao = parametros.proporcao_controle
        atribuicoes = atribuir(clientes, parametros=parametros, sal=sal)
        gravados = self._armazem.registrar(
            atribuicoes=[(a.cliente_pseudo, a.grupo) for a in atribuicoes],
            chave_id=self._chave_id(),
            versao_regra=VERSAO_REGRA,
            proporcao_controle=proporcao,
            segredo_id=sid,
            data_referencia=data_referencia,
        )
        if any(gravados.get(a.cliente_pseudo) != a.grupo for a in atribuicoes):
            # Com a mesma regra, o mesmo sal e a mesma proporção o grupo não pode mudar (22.10).
            raise ErroGrupoControle("grupo_reativacao diverge da atribuição do período.")
        controle = tuple(a.cliente_pseudo for a in atribuicoes if a.grupo == "controle")
        for pseudo in controle:
            self._log.registrar(
                correlacao=correlacao,
                evento=EVENTO_CONTROLE,
                agente=AGENTE_ID,
                subagente=SUBAGENTE,
                versao_config=versao_config,
                resultado={"grupo": "controle", "mensagem_preparada": False},
                detalhes={
                    "cliente_pseudo": pseudo,
                    "versao_regra": VERSAO_REGRA,
                    "proporcao_controle": str(proporcao),
                    "segredo_id": sid,
                    "data_referencia": data_referencia.isoformat(),
                },
            )
        return ResultadoGrupoControle(
            data_referencia=data_referencia,
            proporcao_controle=proporcao,
            segredo_id=sid,
            tratamento=tuple(a.cliente_pseudo for a in atribuicoes if a.grupo == "tratamento"),
            controle=controle,
        )
