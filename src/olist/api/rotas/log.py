"""``GET /v1/log``: consulta ao Log_Estruturado com filtros (tarefa 21.5; Req 22.8, 22.14, 22.15).

Filtros por agente, período (``AAAA-MM``), tipo de evento e correlação (a reconstituição de uma
decisão, Req 22.8). Paginação por cursor, na ordem fixa do contrato: ``ts`` decrescente e, no
empate, ``id`` decrescente. Premissas em ``docs/decisoes/consulta-ao-log.md``.

**Quem vê o quê (design, tela Log/Auditoria; ADR-004).**

- O Administrador vê todas as entradas. Com ``seller_id``, só as das requisições daquele seller.
- O seller vê só as entradas das próprias requisições: a ``Autoria`` gravada na entrada
  (``RegistroAutoria``) tem papel ``seller`` e o ``seller_id`` dele. Fica de fora a entrada sem
  autoria (Agendador, subida, correlação gerada fora da requisição), a de requisição do
  Administrador ou de outro seller, a que cita outro ``seller_id`` em ``detalhes`` e os eventos do
  Grupo_Controle (o seller não distingue cliente do Grupo_Controle, Req 22.6 e R-16). Outro
  ``seller_id`` no parâmetro dá 403 ``ACESSO_NEGADO``.
- As entradas do Gateway_LLM seguem a mesma regra: desde a tarefa 21.2 elas são gravadas pelo
  ``LogEstruturado`` (``RegistroNoLog``) e herdam a autoria da requisição que as causou. A do
  Agendador fica sem autoria e só o Administrador a vê.

**O que sai de cada entrada (Req 22.15, 32.5, 38.9).** Só os campos de ``EntradaLog`` do contrato.
``prompt`` e ``resposta`` nunca saem: são texto livre do LLM e só servem à auditoria interna.
``detalhes`` e ``entrada_hash`` também não. ``decisao_humana``, ``acao`` e ``resultado`` saem como
texto (JSON compacto) depois de três limpezas: ``omitir_segredos`` de novo (o log já grava sem
segredo, esta é a segunda barreira), os padrões de PII de ``padroes_pii`` (e-mail, CPF, telefone,
CEP...) viram ``<mascarado>`` e, para o seller, o ``cliente_pseudo`` também vira ``<mascarado>``.
O Administrador vê o ``cliente_pseudo``, que o critério 38.9 permite. Os identificadores da
Plataforma (``seller_id``, ``usuario_id`` do seller, ``card_id`` e ``id_acao``) ficam de fora das
três limpezas só quando a chave e o formato batem (``observabilidade.identificadores``): sem isso
um ``card_id`` com dígitos seguidos saía como CPF mascarado e a decisão não se reconstituía.

**Tempo.** O período filtra pelo mês (UTC) do ``ts`` da entrada, o instante da gravação. Nenhuma
regra desta rota lê a data atual.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Annotated, Any, Final, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from olist.api.autorizacao import exigir_acesso_seller
from olist.api.erros import MENSAGEM_ACESSO_NEGADO, CodigoErro, ErroApi
from olist.api.identidade import Papel, Principal, obter_principal
from olist.observabilidade.identificadores import IDS_DA_PLATAFORMA, eh_id_da_plataforma
from olist.observabilidade.log_estruturado import (
    EntradaLog,
    FiltroLog,
    LogEstruturado,
    omitir_segredos,
)
from olist.observabilidade.padroes_pii import PADROES_PII

LIMITE_PADRAO: Final = 20
LIMITE_MAXIMO: Final = 100
MASCARA: Final = "<mascarado>"

#: Valores do enum ``agente`` de ``contratos/esquema_card/comum.json``. Agente fora dele sai nulo.
AGENTES: Final = ("amigao", "reviews_alertas", "mercado", "reativacao")
AgenteFiltro = Literal["amigao", "reviews_alertas", "mercado", "reativacao"]

#: Eventos que o seller não vê nem das próprias requisições: um por cliente do Grupo_Controle
#: (``agentes.reativacao.grupo_controle``) e a contaminação do grupo (``agentes.reativacao.acoes``).
EVENTOS_SO_ADMINISTRADOR: Final = frozenset({"grupo_controle", "grupo_controle_contaminado"})

_PADROES_DE_PII: Final = tuple(p for nome, p in PADROES_PII if nome != "identificador")
_PSEUDONIMO: Final = re.compile(r"cp1_[0-9a-f]*", re.IGNORECASE)
_PERIODO: Final = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])")
_MENSAGEM_CURSOR: Final = "O cursor não é válido."
_MENSAGEM_PERIODO: Final = "O período não é válido."

router = APIRouter(prefix="/v1", tags=["Log, métricas e indicadores"])


class CursorInvalido(ValueError):
    """O cursor não é um valor que esta rota emitiu."""


@dataclass(frozen=True)
class Visao:
    """Quem consulta: ``seller_id`` alvo (nulo = tudo, só para o Administrador) e se é seller."""

    seller_id: str | None
    eh_seller: bool


def visivel(entrada: EntradaLog, visao: Visao) -> bool:
    """A entrada entra na consulta de ``visao``? (falha fechada: sem autoria, só o Administrador)"""
    if visao.seller_id is None:
        return not visao.eh_seller
    autoria = entrada.autoria
    if autoria is None or autoria.papel != Papel.SELLER.value:
        return False
    if autoria.seller_id != visao.seller_id:
        return False
    citado = entrada.detalhes.get("seller_id")
    if citado is not None and citado != visao.seller_id:
        return False
    return not (visao.eh_seller and entrada.evento in EVENTOS_SO_ADMINISTRADOR)


def _limpar(valor: Any, mascarar_pseudonimo: bool) -> Any:
    if isinstance(valor, str):
        for padrao in _PADROES_DE_PII:
            valor = padrao.sub(MASCARA, valor)
        return _PSEUDONIMO.sub(MASCARA, valor) if mascarar_pseudonimo else valor
    if isinstance(valor, Mapping):
        # Req 22.8 e 22.14: identificador da Plataforma no formato dela sai inteiro. Os dígitos de
        # um card_id ou de um seller_id não são CPF nem telefone (achado da 23.6).
        return {
            _limpar(str(k), mascarar_pseudonimo): v
            if eh_id_da_plataforma(str(k), v)
            else _limpar(v, mascarar_pseudonimo)
            for k, v in valor.items()
        }
    if isinstance(valor, list):
        return [_limpar(i, mascarar_pseudonimo) for i in valor]
    return valor


def _texto(valor: Any, mascarar_pseudonimo: bool) -> str | None:
    """Campo livre da entrada como texto, sem segredo e sem PII."""
    if valor is None:
        return None
    limpo = _limpar(omitir_segredos(valor, formatos_isentos=IDS_DA_PLATAFORMA), mascarar_pseudonimo)
    if isinstance(limpo, str):
        return limpo
    return json.dumps(limpo, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def serializar(entrada: EntradaLog, *, mascarar_pseudonimo: bool) -> dict[str, Any]:
    """``EntradaLog`` do contrato, sem ``prompt``, ``resposta``, ``detalhes`` e ``entrada_hash``."""
    return {
        "id": str(entrada.id),
        "ts": entrada.ts.isoformat(),
        "correlacao": entrada.correlacao,
        "agente": entrada.agente if entrada.agente in AGENTES else None,
        "subagente": _texto(entrada.subagente, mascarar_pseudonimo),
        "tipo_evento": entrada.evento,
        "versao_config": entrada.versao_config,
        "modelo": _texto(entrada.modelo, mascarar_pseudonimo),
        "decisao_humana": _texto(entrada.decisao_humana, mascarar_pseudonimo),
        "acao": _texto(entrada.acao, mascarar_pseudonimo),
        "resultado": _texto(entrada.resultado, mascarar_pseudonimo),
    }


ChaveOrdem = tuple[datetime, int]


def chave_de_ordem(entrada: EntradaLog) -> ChaveOrdem:
    return (entrada.ts, entrada.id)


def codificar_cursor(chave: ChaveOrdem) -> str:
    bruto = json.dumps({"ts": chave[0].isoformat(), "id": chave[1]}, separators=(",", ":"))
    return base64.urlsafe_b64encode(bruto.encode("utf-8")).decode("ascii").rstrip("=")


def decodificar_cursor(cursor: str) -> ChaveOrdem:
    try:
        bruto = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        conteudo = json.loads(bruto.decode("utf-8"))
        ts = datetime.fromisoformat(conteudo["ts"])
        ident = conteudo["id"]
    except (binascii.Error, ValueError, TypeError, KeyError, UnicodeDecodeError):
        raise CursorInvalido("cursor não reconhecido") from None
    if ts.tzinfo is None or type(ident) is not int or ident < 1:
        raise CursorInvalido("cursor não reconhecido")
    if codificar_cursor((ts, ident)) != cursor:  # só o que esta rota emitiu
        raise CursorInvalido("cursor não reconhecido")
    return (ts, ident)


@dataclass(frozen=True)
class PaginaLog:
    itens: list[dict[str, Any]]
    total: int
    proximo_cursor: str | None

    def como_dict(self) -> dict[str, Any]:
        return {"itens": self.itens, "total": self.total, "proximo_cursor": self.proximo_cursor}


def paginar(
    entradas: Iterable[EntradaLog],
    visao: Visao,
    *,
    limite: int,
    cursor: str | None,
) -> PaginaLog:
    """Entradas visíveis em ordem fixa (``ts`` e ``id`` decrescentes), a partir do ``cursor``."""
    posicao = decodificar_cursor(cursor) if cursor is not None else None
    visiveis = sorted((e for e in entradas if visivel(e, visao)), key=chave_de_ordem, reverse=True)
    restantes = [e for e in visiveis if posicao is None or chave_de_ordem(e) < posicao]
    pagina = restantes[:limite]
    tem_mais = len(restantes) > limite
    return PaginaLog(
        itens=[serializar(e, mascarar_pseudonimo=visao.eh_seller) for e in pagina],
        total=len(visiveis),
        proximo_cursor=codificar_cursor(chave_de_ordem(pagina[-1])) if tem_mais else None,
    )


def intervalo_do_periodo(periodo: str) -> tuple[date, date]:
    """Primeiro e último dia do mês ``AAAA-MM``. Levanta ``ValueError`` fora do formato."""
    if _PERIODO.fullmatch(periodo) is None:
        raise ValueError("periodo fora do formato AAAA-MM")
    ano, mes = int(periodo[:4]), int(periodo[5:])
    inicio = date(ano, mes, 1)  # ano 0000 levanta ValueError
    proximo = date(ano + 1, 1, 1) if mes == 12 else date(ano, mes + 1, 1)
    return inicio, date.fromordinal(proximo.toordinal() - 1)


def _visao(principal: Principal, seller_id: str | None) -> Visao:
    if principal.papel is Papel.ADMINISTRADOR:
        return Visao(seller_id=seller_id, eh_seller=False)
    alvo = seller_id if seller_id is not None else principal.seller_id
    if alvo is None:  # o seller autenticado sempre tem seller_id
        raise ErroApi(CodigoErro.ACESSO_NEGADO, MENSAGEM_ACESSO_NEGADO)
    exigir_acesso_seller(principal, alvo)
    return Visao(seller_id=alvo, eh_seller=True)


def _filtro(
    agente: str | None, periodo: str | None, tipo_evento: str | None, correlacao: str | None
) -> FiltroLog:
    desde = ate = None
    if periodo is not None:
        try:
            desde, ate = intervalo_do_periodo(periodo)
        except ValueError:
            raise ErroApi(
                CodigoErro.REQUISICAO_INVALIDA,
                _MENSAGEM_PERIODO,
                detalhes=[{"campo": "periodo", "motivo": "formato_invalido"}],
            ) from None
    return FiltroLog(correlacao=correlacao, agente=agente, evento=tipo_evento, desde=desde, ate=ate)


def _log(request: Request) -> LogEstruturado:
    log: LogEstruturado | None = getattr(request.app.state, "log", None)
    if log is None:
        raise ErroApi(
            CodigoErro.ERRO_INTERNO,
            "Log indisponível nesta instalação. Informe o código de correlação ao suporte.",
        )
    return log


def consultar(
    log: LogEstruturado, filtro: FiltroLog, visao: Visao, limite: int, cursor: str | None
) -> PaginaLog:
    entradas: Sequence[EntradaLog] = log.consultar(filtro)
    return paginar(entradas, visao, limite=limite, cursor=cursor)


@router.get("/log", operation_id="consultar_log", response_model=None, summary="Log/Auditoria")
async def consultar_log(
    request: Request,
    principal: Annotated[Principal, Depends(obter_principal)],
    agente: AgenteFiltro | None = None,
    periodo: Annotated[str | None, Query(min_length=7, max_length=7)] = None,
    tipo_evento: Annotated[str | None, Query(min_length=1, max_length=128)] = None,
    correlacao: Annotated[str | None, Query(min_length=1, max_length=128)] = None,
    seller_id: Annotated[str | None, Query(min_length=1, max_length=128)] = None,
    limite: Annotated[int, Query(ge=1, le=LIMITE_MAXIMO)] = LIMITE_PADRAO,
    cursor: Annotated[str | None, Query(min_length=1, max_length=512)] = None,
) -> JSONResponse:
    """Entradas do log visíveis para quem consulta, mascaradas e paginadas (Req 22.14)."""
    log = _log(request)
    visao = _visao(principal, seller_id)
    filtro = _filtro(agente, periodo, tipo_evento, correlacao)
    try:
        pagina = await run_in_threadpool(consultar, log, filtro, visao, limite, cursor)
    except CursorInvalido:
        raise ErroApi(
            CodigoErro.REQUISICAO_INVALIDA,
            _MENSAGEM_CURSOR,
            detalhes=[{"campo": "cursor", "motivo": "nao_reconhecido"}],
        ) from None
    return JSONResponse(pagina.como_dict())
