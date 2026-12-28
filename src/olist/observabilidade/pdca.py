"""Checkpoint PDCA mensal e revisão dos Parametros_Calibraveis (tarefa 21.4).

Requisitos 22.4, 22.12, 7.8 e 20.8 (com 22.5, 23.2, 25.7). Decisões em
``docs/decisoes/pdca-checkpoint.md``.

**Quando o checkpoint existe (22.4).** O checkpoint do mês M nasce no primeiro dia útil (segunda a
sexta) do mês M + 1, medido pela Data_Referencia, e retrata o mês M, já fechado. Para uma
Data_Referencia D, ``mes_do_checkpoint(D)`` é o último mês cujo checkpoint já venceu: o mês
anterior ao de D, ou o retrasado quando D ainda não chegou ao primeiro dia útil do mês. Nada lê
a data atual.

**Idempotência.** ``ServicoPdca.garantir(D)`` abre o checkpoint do mês devido só se ele não
existe. Se já existe, devolve o gravado sem recalcular: o retrato e a lista de parâmetros ficam
congelados na abertura. O id é ``pdca-AAAA-MM``, um por mês.

**O que a abertura grava.** O retrato (``retrato(mes, corte)``, montado na raiz de composição:
snapshot dos indicadores em ``indicador_snapshot``, métricas por agente, viés de concentração do
Mercado e caminhos de sinais), a versão da configuração vigente e um item por
Parametro_Calibravel da configuração efetiva, com o valor efetivo e a decisão nula.

**O checkpoint não muda a configuração (22.12, 22.5).** O Administrador registra para cada
parâmetro ``mantido`` ou ``alterado`` com o novo valor. ``alterado`` é uma proposta aprovada: quem
a aplica é o próprio Administrador, pela rota de configuração, que cria a Versao_Configuracao com
data e responsável. O fechamento confere a configuração vigente: o parâmetro mantido tem de estar
com o valor da abertura, e o alterado com o novo valor. ``versoes_aprovadas`` guarda a versão em
que cada valor alterado passou a valer (7.8: versão, data e responsável da mudança).

**Fechamento (22.12).** Só fecha com todos os parâmetros registrados. Faltou algum, ou a
configuração não confere: ``ErroPdca`` com um ``(campo, motivo)`` por problema, e nada é gravado.
Checkpoint fechado não aceita registro novo.

**Sem PII.** O retrato só tem agregados. Os textos Plan, Do, Check e Act e o novo valor em texto
são recusados com ``pii_no_texto`` quando casam com os padrões de PII da Plataforma.

Camadas (ADR-003): este módulo só importa ``observabilidade``. A configuração, o Estado e as
métricas chegam por funções injetadas, e a persistência pela porta ``RepositorioPdca``.
"""

from __future__ import annotations

import calendar
import json
import threading
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from typing import Any, Final, Protocol

from olist.observabilidade.log_estruturado import EntradaLog, LogEstruturado
from olist.observabilidade.padroes_pii import categorias_de_pii

FASES: Final[tuple[str, ...]] = ("plan", "do", "check", "act")
DECISOES: Final[tuple[str, ...]] = ("mantido", "alterado")
PREFIXO_ID: Final = "pdca-"
#: Último dia da semana útil (``date.weekday``: segunda 0, sexta 4).
ULTIMO_DIA_UTIL_DA_SEMANA: Final = 4

EVENTO_ABERTO: Final = "pdca_checkpoint_aberto"
EVENTO_REVISAO: Final = "pdca_revisao_registrada"
EVENTO_FECHADO: Final = "pdca_checkpoint_fechado"

# Motivos de ``ErroPdca`` (``detalhes[].motivo`` de 422 ``CONFIG_INVALIDA``, #196-P9).
MOTIVO_FECHADO: Final = "checkpoint_fechado"
MOTIVO_DESCONHECIDO: Final = "parametro_desconhecido"
MOTIVO_REPETIDO: Final = "parametro_repetido"
MOTIVO_SEM_NOVO_VALOR: Final = "novo_valor_ausente"
MOTIVO_NOVO_VALOR_EM_MANTIDO: Final = "novo_valor_sem_alteracao"
MOTIVO_VALOR_IGUAL: Final = "valor_igual_ao_efetivo"
MOTIVO_TIPO: Final = "tipo_incompativel"
MOTIVO_PII: Final = "pii_no_texto"
MOTIVO_SEM_REVISAO: Final = "parametro_sem_revisao"
MOTIVO_NAO_APLICADA: Final = "alteracao_nao_aplicada"
MOTIVO_MANTIDO_DIVERGENTE: Final = "mantido_divergente"

#: Evento do Log_Estruturado com o que o S3 do Mercado grava a cada execução (Req 16.22).
EVENTO_RANKING_S3: Final = "mercado_s3_ranking"


@dataclass(frozen=True)
class TemaEmAberto:
    """Pendência levada ao PDCA por uma decisão registrada em ``docs/decisoes``."""

    id: str
    assunto: str
    parametros: tuple[str, ...]
    documento: str

    def como_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "assunto": self.assunto,
            "parametros": list(self.parametros),
            "documento": self.documento,
        }


#: Temas que as decisões já tomadas mandaram ao checkpoint mensal. Cada nome de parâmetro é um
#: item do catálogo (``nucleo.configuracao.parametros``); um teste confere.
TEMAS_EM_ABERTO: Final[tuple[TemaEmAberto, ...]] = (
    TemaEmAberto(
        "D-M5",
        "Limiar de concentração 0,675 provisório: distribuição de concentracao_top10pct e viés "
        "de concentração em sellers grandes (Req 23.2)",
        ("mercado.ranking.limiar_concentracao", "mercado.ranking.exposicao_minima"),
        "docs/decisoes/d-m5-limiar-de-concentracao.md",
    ),
    TemaEmAberto(
        "D-M4",
        "Classe de sazonalidade informativa: revisar a distribuição com os limiares 0,2 e 0,4",
        ("mercado.sazonalidade.limiar_media", "mercado.sazonalidade.limiar_alta"),
        "docs/decisoes/d-m4-perfil-do-assinante.md",
    ),
    TemaEmAberto(
        "D4",
        "Pesos provisórios do score_comb",
        (
            "mercado.ranking.pesos.demanda",
            "mercado.ranking.pesos.espaco",
            "mercado.ranking.pesos.concorrencia",
        ),
        "docs/decisoes/d4-score-comb.md",
    ),
    TemaEmAberto(
        "D24",
        "Critérios provisórios: cross-sell, cupom no piso, validade dos sinais e limites do "
        "padrao_recorrente",
        (
            "reativacao.oferta.coocorrencia_minima",
            "reativacao.oferta.cupom",
            "amigao.sinais.validade_atendimento_recentemente_aberto_dias",
            "amigao.sinais.validade_risco_logistico_alto_dias",
            "amigao.padrao_recorrente.limiar_analises_risco_alto",
            "reviews_alertas.padrao_recorrente.limiar_casos",
            "reviews_alertas.padrao_recorrente.limiar_taxa_atraso",
        ),
        "docs/decisoes/reativacao-s4-oferta.md",
    ),
    TemaEmAberto(
        "GC-P4",
        "Período de medição do Grupo_Controle: trocar a proporção abre um período novo (22.10)",
        ("reativacao.grupo_controle.proporcao_controle",),
        "docs/decisoes/reativacao-grupo-controle.md",
    ),
    TemaEmAberto(
        "LGPD-47.3",
        "Prazos de retenção e limite de requisições ainda <definir> com o encarregado",
        (
            "global.retencao_dias.log_estruturado",
            "global.retencao_dias.caso_review",
            "global.retencao_dias.grupo_reativacao",
            "global.retencao_dias.reativacao_mensagem",
            "global.retencao_dias.opt_out",
            "global.rate_limit.requisicoes_por_minuto",
        ),
        "docs/governanca/lgpd.md",
    ),
)


# --------------------------------------------------------------------------- calendário


def primeiro_dia_util(mes: date) -> date:
    """Primeiro dia de segunda a sexta do mês de ``mes`` (sem feriados, premissa PD-P2)."""
    dia = mes.replace(day=1)
    while dia.weekday() > ULTIMO_DIA_UTIL_DA_SEMANA:
        dia += timedelta(days=1)
    return dia


def mes_anterior(mes: date) -> date:
    """Primeiro dia do mês anterior ao de ``mes``."""
    return (mes.replace(day=1) - timedelta(days=1)).replace(day=1)


def ultimo_dia(mes: date) -> date:
    """Último dia do mês de ``mes``: o corte do retrato."""
    return mes.replace(day=calendar.monthrange(mes.year, mes.month)[1])


def mes_do_checkpoint(data_referencia: date) -> date:
    """Primeiro dia do último mês com checkpoint vencido na Data_Referencia (22.4)."""
    atual = data_referencia.replace(day=1)
    if data_referencia >= primeiro_dia_util(atual):
        return mes_anterior(atual)
    return mes_anterior(mes_anterior(atual))


def periodo(mes: date) -> str:
    return f"{mes.year:04d}-{mes.month:02d}"


def id_do_checkpoint(mes: date) -> str:
    return f"{PREFIXO_ID}{periodo(mes)}"


# --------------------------------------------------------------------------- valores


def _categoria(valor: Any) -> str:
    if valor is None:
        return "nulo"
    if isinstance(valor, bool):
        return "booleano"
    if isinstance(valor, int | float):
        return "numero"
    if isinstance(valor, str):
        return "texto"
    if isinstance(valor, list | tuple):
        return "lista"
    return "outro"


def valores_iguais(a: Any, b: Any) -> bool:
    """Igualdade de valor de configuração que não confunde ``True`` com ``1``. ``20`` e ``20.0``
    são iguais (o YAML e o JSON escrevem números de jeitos diferentes)."""
    if _categoria(a) != _categoria(b):
        return False
    if isinstance(a, list | tuple):
        return len(a) == len(b) and all(valores_iguais(x, y) for x, y in zip(a, b, strict=True))
    return bool(a == b)


def _normalizar(valor: Any) -> Any:
    """Cópia em tipos JSON (tupla vira lista), para gravar e comparar."""
    if isinstance(valor, list | tuple):
        return [_normalizar(v) for v in valor]
    return valor


def _textos(valor: Any) -> Iterable[str]:
    if isinstance(valor, str):
        yield valor
    elif isinstance(valor, list | tuple):
        for item in valor:
            yield from _textos(item)


def _tem_pii(valor: Any) -> bool:
    return any(categorias_de_pii(t) for t in _textos(valor))


# --------------------------------------------------------------------------- modelo


@dataclass(frozen=True)
class RevisaoParametro:
    """Um Parametro_Calibravel no checkpoint. ``nome`` é ``<config>.<caminho>``. ``decisao``
    nula enquanto não há registro. ``responsavel`` e ``data_referencia`` são do último registro
    (auditoria, fora do contrato)."""

    nome: str
    valor_efetivo: Any
    decisao: str | None = None
    novo_valor: Any = None
    responsavel: str | None = None
    data_referencia: date | None = None

    def como_contrato(self) -> dict[str, Any]:
        return {
            "nome": self.nome,
            "valor_efetivo": _normalizar(self.valor_efetivo),
            "decisao": self.decisao,
            "novo_valor": _normalizar(self.novo_valor),
        }


@dataclass(frozen=True)
class Checkpoint:
    """Uma linha de ``pdca_checkpoint``. ``data_referencia`` e ``versao_config`` são os da
    abertura. ``fechado_em`` é a Data_Referencia do fechamento."""

    id: str
    mes: str
    data_referencia: date
    versao_config: int
    retrato: Mapping[str, Any]
    parametros: tuple[RevisaoParametro, ...]
    decisoes: Mapping[str, str | None] = field(default_factory=lambda: dict.fromkeys(FASES))
    versoes_aprovadas: tuple[int, ...] = ()
    fechado: bool = False
    responsavel: str | None = None
    fechado_em: date | None = None

    def como_contrato(self) -> dict[str, Any]:
        """Corpo de ``CheckpointPdca`` do OpenAPI."""
        return {
            "id": self.id,
            "mes": self.mes,
            "retrato_metricas": json.loads(json.dumps(self.retrato)),
            "decisoes": {f: self.decisoes.get(f) for f in FASES},
            "parametros_calibraveis": [p.como_contrato() for p in self.parametros],
            "versoes_aprovadas": list(self.versoes_aprovadas),
            "fechado": self.fechado,
            "responsavel": self.responsavel,
        }


@dataclass(frozen=True)
class PedidoRevisao:
    """Um item de ``parametros_calibraveis`` do corpo de ``POST /v1/admin/pdca``."""

    nome: str
    decisao: str
    novo_valor: Any = None


class ErroPdca(ValueError):
    """Registro recusado. ``violacoes`` tem um ``(campo, motivo)`` por problema."""

    def __init__(self, violacoes: Sequence[tuple[str, str]]) -> None:
        self.violacoes = tuple(violacoes)
        super().__init__("; ".join(f"{c}: {m}" for c, m in self.violacoes))


class CheckpointInexistente(KeyError):
    """Nenhum checkpoint com o id pedido."""


# --------------------------------------------------------------------------- persistência


class RepositorioPdca(Protocol):
    """Porta de ``pdca_checkpoint``. ``gravar`` insere ou troca a linha do ``id``."""

    def listar(self) -> Sequence[Checkpoint]: ...

    def obter(self, checkpoint_id: str) -> Checkpoint | None: ...

    def gravar(self, checkpoint: Checkpoint) -> None: ...


class RepositorioPdcaEmMemoria:
    def __init__(self) -> None:
        self._linhas: dict[str, Checkpoint] = {}

    def listar(self) -> list[Checkpoint]:
        return list(self._linhas.values())

    def obter(self, checkpoint_id: str) -> Checkpoint | None:
        return self._linhas.get(checkpoint_id)

    def gravar(self, checkpoint: Checkpoint) -> None:
        self._linhas[checkpoint.id] = checkpoint


#: Linha de ``pdca_checkpoint`` em primitivos: id, mes, data_referencia, versao_config,
#: retrato (JSON), parametros (JSON), decisoes (JSON), versoes_aprovadas (JSON), fechado,
#: responsavel, fechado_em.
LinhaPdca = tuple[str, str, date, int, str, str, str, str, bool, str | None, date | None]


class ArmazemPdca(Protocol):
    """Tabela ``pdca_checkpoint`` em primitivos (``dados.pdca.ArmazemPdcaCheckpoint``)."""

    def listar(self) -> Sequence[LinhaPdca]: ...

    def gravar(self, linha: LinhaPdca) -> None: ...


def _json(valor: Any) -> str:
    return json.dumps(valor, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def para_linha(c: Checkpoint) -> LinhaPdca:
    parametros = [
        {
            **p.como_contrato(),
            "responsavel": p.responsavel,
            "data_referencia": None if p.data_referencia is None else p.data_referencia.isoformat(),
        }
        for p in c.parametros
    ]
    return (
        c.id,
        c.mes,
        c.data_referencia,
        c.versao_config,
        _json(c.retrato),
        _json(parametros),
        _json({f: c.decisoes.get(f) for f in FASES}),
        _json(list(c.versoes_aprovadas)),
        c.fechado,
        c.responsavel,
        c.fechado_em,
    )


def de_linha(linha: Sequence[Any]) -> Checkpoint:
    cid, mes, dia, versao, retrato, parametros, decisoes, versoes, fechado, resp, fechado_em = linha
    return Checkpoint(
        id=str(cid),
        mes=str(mes),
        data_referencia=dia,
        versao_config=int(versao),
        retrato=json.loads(retrato),
        parametros=tuple(
            RevisaoParametro(
                nome=p["nome"],
                valor_efetivo=p["valor_efetivo"],
                decisao=p["decisao"],
                novo_valor=p["novo_valor"],
                responsavel=p["responsavel"],
                data_referencia=(
                    None
                    if p["data_referencia"] is None
                    else date.fromisoformat(p["data_referencia"])
                ),
            )
            for p in json.loads(parametros)
        ),
        decisoes=json.loads(decisoes),
        versoes_aprovadas=tuple(int(v) for v in json.loads(versoes)),
        fechado=bool(fechado),
        responsavel=None if resp is None else str(resp),
        fechado_em=fechado_em,
    )


class RepositorioPdcaSql:
    """``RepositorioPdca`` sobre um ``ArmazemPdca`` em primitivos (ADR-006)."""

    def __init__(self, armazem: ArmazemPdca) -> None:
        self._armazem = armazem

    def listar(self) -> list[Checkpoint]:
        return [de_linha(li) for li in self._armazem.listar()]

    def obter(self, checkpoint_id: str) -> Checkpoint | None:
        return next((c for c in self.listar() if c.id == checkpoint_id), None)

    def gravar(self, checkpoint: Checkpoint) -> None:
        self._armazem.gravar(para_linha(checkpoint))


# --------------------------------------------------------------------------- retrato


def resumo_vies_concentracao(entradas: Iterable[EntradaLog], mes: date) -> dict[str, Any]:
    """Viés de concentração do Mercado no mês (Req 23.2, D-M5): as execuções do S3 gravadas no
    Log_Estruturado (``mercado_s3_ranking``, Req 16.22) cuja Data_Referencia cai no mês. Só
    contagens e os limiares usados, sem ``seller_id`` nem ``oportunidade_id``."""
    alvo = periodo(mes)
    execucoes = 0
    com_substituicao = 0
    exposicao_nao_atendida = 0
    soma: dict[str, int] = dict.fromkeys(
        ("substituicoes", "omitidas_por_corte", "total_baixas_top5", "total_baixas_universo"), 0
    )
    limiares: set[float] = set()
    for e in entradas:
        dia = e.detalhes.get("data_referencia") if isinstance(e.detalhes, Mapping) else None
        r = e.resultado
        if e.evento != EVENTO_RANKING_S3 or not isinstance(dia, str) or not isinstance(r, Mapping):
            continue
        if dia[:7] != alvo:
            continue
        execucoes += 1
        for chave in soma:
            soma[chave] += int(r.get(chave) or 0)
        com_substituicao += int(bool(r.get("substituicoes")))
        exposicao_nao_atendida += int(r.get("exposicao_atendida") is False)
        if isinstance(r.get("limiar_concentracao"), int | float):
            limiares.add(float(r["limiar_concentracao"]))
    return {
        "execucoes_s3": execucoes,
        "execucoes_com_substituicao": com_substituicao,
        "execucoes_sem_exposicao_minima": exposicao_nao_atendida,
        **soma,
        "limiares_concentracao": sorted(limiares),
    }


# --------------------------------------------------------------------------- serviço

#: Valores dos Parametros_Calibraveis numa versão (``None``: a vigente), com o número dela.
FonteParametros = Callable[[int | None], tuple[int, Mapping[str, Any]]]
#: Retrato do mês: ``retrato(primeiro_dia_do_mes, corte)``.
FonteRetrato = Callable[[date, date], Mapping[str, Any]]


class ServicoPdca:
    """Abre, lista, registra e fecha checkpoints. Uma trava serializa as escritas."""

    def __init__(
        self,
        *,
        repositorio: RepositorioPdca,
        parametros: FonteParametros,
        retrato: FonteRetrato,
        log: LogEstruturado | None = None,
    ) -> None:
        self._repo = repositorio
        self._parametros = parametros
        self._retrato = retrato
        self._log = log
        self._trava = threading.Lock()

    # ------------------------------------------------------------------ leitura

    def listar(self) -> list[Checkpoint]:
        """Do mês mais recente ao mais antigo."""
        return sorted(self._repo.listar(), key=lambda c: c.mes, reverse=True)

    def obter(self, checkpoint_id: str) -> Checkpoint:
        checkpoint = self._repo.obter(checkpoint_id)
        if checkpoint is None:
            raise CheckpointInexistente(checkpoint_id)
        return checkpoint

    # ------------------------------------------------------------------ abertura

    def garantir(self, data_referencia: date, *, correlacao: str) -> Checkpoint:
        """Abre o checkpoint devido na Data_Referencia, se ainda não existe (22.4)."""
        mes = mes_do_checkpoint(data_referencia)
        cid = id_do_checkpoint(mes)
        with self._trava:
            existente = self._repo.obter(cid)
            if existente is not None:
                return existente
            versao, valores = self._parametros(None)
            corte = ultimo_dia(mes)
            retrato = {
                "periodo": periodo(mes),
                "corte": corte.isoformat(),
                "data_referencia": data_referencia.isoformat(),
                "versao_config": versao,
                **self._retrato(mes, corte),
                "temas_em_aberto": [t.como_dict() for t in TEMAS_EM_ABERTO],
            }
            checkpoint = Checkpoint(
                id=cid,
                mes=periodo(mes),
                data_referencia=data_referencia,
                versao_config=versao,
                retrato=json.loads(_json(retrato)),
                parametros=tuple(
                    RevisaoParametro(nome, _normalizar(valor)) for nome, valor in valores.items()
                ),
            )
            self._repo.gravar(checkpoint)
        self._registrar(
            correlacao,
            EVENTO_ABERTO,
            versao,
            {
                "checkpoint_id": cid,
                "mes": checkpoint.mes,
                "data_referencia": data_referencia.isoformat(),
                "parametros": len(checkpoint.parametros),
            },
        )
        return checkpoint

    # ------------------------------------------------------------------ registro

    def registrar(
        self,
        checkpoint_id: str,
        *,
        responsavel: str,
        data_referencia: date | None,
        correlacao: str,
        decisoes: Mapping[str, str] | None = None,
        revisoes: Sequence[PedidoRevisao] = (),
        fechar: bool = False,
    ) -> Checkpoint:
        """Registra decisões e revisões e, com ``fechar``, fecha o checkpoint. Tudo ou nada:
        qualquer violação levanta ``ErroPdca`` e nada é gravado."""
        decisoes = dict(decisoes or {})
        with self._trava:
            atual = self.obter(checkpoint_id)
            if atual.fechado:
                raise ErroPdca([("checkpoint_id", MOTIVO_FECHADO)])
            dia = data_referencia or atual.data_referencia
            violacoes = _violacoes_do_pedido(atual, decisoes, revisoes)
            if violacoes:
                raise ErroPdca(violacoes)
            novo = _aplicar(atual, decisoes, revisoes, responsavel, dia)
            versao_atual: int | None = None
            if fechar:
                versao_atual, aprovadas = self._conferir_fechamento(novo)
                novo = replace(novo, fechado=True, versoes_aprovadas=aprovadas, fechado_em=dia)
            self._repo.gravar(novo)
        self._registrar(
            correlacao,
            EVENTO_REVISAO,
            atual.versao_config,
            {"checkpoint_id": checkpoint_id, "ator": responsavel, "fases": sorted(decisoes)},
            decisao_humana=[
                {"nome": r.nome, "decisao": r.decisao, "novo_valor": _normalizar(r.novo_valor)}
                for r in revisoes
            ],
        )
        if fechar:
            self._registrar(
                correlacao,
                EVENTO_FECHADO,
                versao_atual,
                {
                    "checkpoint_id": checkpoint_id,
                    "ator": responsavel,
                    "data_referencia": dia.isoformat(),
                    "mantidos": sum(p.decisao == "mantido" for p in novo.parametros),
                    "alterados": sum(p.decisao == "alterado" for p in novo.parametros),
                    "versoes_aprovadas": list(novo.versoes_aprovadas),
                },
                decisao_humana="fechar",
            )
        return novo

    def _conferir_fechamento(self, c: Checkpoint) -> tuple[int, tuple[int, ...]]:
        """Todos registrados e a configuração vigente confere (22.12). Devolve a versão vigente
        e, para os alterados, a versão em que o novo valor passou a valer."""
        versao, vigentes = self._parametros(None)
        violacoes: list[tuple[str, str]] = []
        for p in c.parametros:
            if p.decisao is None:
                violacoes.append((p.nome, MOTIVO_SEM_REVISAO))
            elif p.nome not in vigentes:
                motivo = (
                    MOTIVO_NAO_APLICADA if p.decisao == "alterado" else MOTIVO_MANTIDO_DIVERGENTE
                )
                violacoes.append((p.nome, motivo))
            elif p.decisao == "mantido" and not valores_iguais(vigentes[p.nome], p.valor_efetivo):
                violacoes.append((p.nome, MOTIVO_MANTIDO_DIVERGENTE))
            elif p.decisao == "alterado" and not valores_iguais(vigentes[p.nome], p.novo_valor):
                violacoes.append((p.nome, MOTIVO_NAO_APLICADA))
        if violacoes:
            raise ErroPdca(violacoes)
        aprovadas = {
            self._versao_da_alteracao(p, versao, c.versao_config)
            for p in c.parametros
            if p.decisao == "alterado"
        }
        return versao, tuple(sorted(aprovadas))

    def _versao_da_alteracao(self, p: RevisaoParametro, atual: int, abertura: int) -> int:
        """Menor versão depois da abertura a partir da qual o valor ficou igual ao novo."""
        escolhida = atual
        for v in range(atual - 1, abertura, -1):
            _, valores = self._parametros(v)
            if p.nome not in valores or not valores_iguais(valores[p.nome], p.novo_valor):
                break
            escolhida = v
        return escolhida

    def _registrar(
        self,
        correlacao: str,
        evento: str,
        versao: int | None,
        detalhes: Mapping[str, Any],
        *,
        decisao_humana: Any = None,
    ) -> None:
        if self._log is not None:
            self._log.registrar(
                correlacao=correlacao,
                evento=evento,
                versao_config=versao,
                decisao_humana=decisao_humana,
                detalhes=detalhes,
            )


def _violacoes_do_pedido(
    c: Checkpoint, decisoes: Mapping[str, str], revisoes: Sequence[PedidoRevisao]
) -> list[tuple[str, str]]:
    violacoes: list[tuple[str, str]] = []
    for fase in FASES:
        texto = decisoes.get(fase)
        if texto is not None and _tem_pii(texto):
            violacoes.append((f"decisoes.{fase}", MOTIVO_PII))
    por_nome = {p.nome: p for p in c.parametros}
    vistos: set[str] = set()
    for i, r in enumerate(revisoes):
        campo = f"parametros_calibraveis[{i}]"
        item = por_nome.get(r.nome)
        if item is None:
            violacoes.append((f"{campo}.nome", MOTIVO_DESCONHECIDO))
            continue
        if r.nome in vistos:
            violacoes.append((f"{campo}.nome", MOTIVO_REPETIDO))
        vistos.add(r.nome)
        if r.decisao == "mantido":
            if r.novo_valor is not None:
                violacoes.append((f"{campo}.novo_valor", MOTIVO_NOVO_VALOR_EM_MANTIDO))
        elif r.novo_valor is None:
            violacoes.append((f"{campo}.novo_valor", MOTIVO_SEM_NOVO_VALOR))
        elif item.valor_efetivo is not None and _categoria(r.novo_valor) != _categoria(
            item.valor_efetivo
        ):
            violacoes.append((f"{campo}.novo_valor", MOTIVO_TIPO))
        elif valores_iguais(r.novo_valor, item.valor_efetivo):
            violacoes.append((f"{campo}.novo_valor", MOTIVO_VALOR_IGUAL))
        elif _tem_pii(r.novo_valor):
            violacoes.append((f"{campo}.novo_valor", MOTIVO_PII))
    return violacoes


def _aplicar(
    c: Checkpoint,
    decisoes: Mapping[str, str],
    revisoes: Sequence[PedidoRevisao],
    responsavel: str,
    dia: date,
) -> Checkpoint:
    pedidos = {r.nome: r for r in revisoes}
    parametros = tuple(
        replace(
            p,
            decisao=pedidos[p.nome].decisao,
            novo_valor=_normalizar(pedidos[p.nome].novo_valor),
            responsavel=responsavel,
            data_referencia=dia,
        )
        if p.nome in pedidos
        else p
        for p in c.parametros
    )
    return replace(
        c,
        decisoes={f: decisoes.get(f, c.decisoes.get(f)) for f in FASES},
        parametros=parametros,
        responsavel=responsavel,
    )


__all__ = [
    "DECISOES",
    "EVENTO_ABERTO",
    "EVENTO_FECHADO",
    "EVENTO_RANKING_S3",
    "EVENTO_REVISAO",
    "FASES",
    "TEMAS_EM_ABERTO",
    "ArmazemPdca",
    "Checkpoint",
    "CheckpointInexistente",
    "ErroPdca",
    "LinhaPdca",
    "PedidoRevisao",
    "RepositorioPdca",
    "RepositorioPdcaEmMemoria",
    "RepositorioPdcaSql",
    "RevisaoParametro",
    "ServicoPdca",
    "TemaEmAberto",
    "id_do_checkpoint",
    "mes_anterior",
    "mes_do_checkpoint",
    "primeiro_dia_util",
    "resumo_vies_concentracao",
    "ultimo_dia",
    "valores_iguais",
]
