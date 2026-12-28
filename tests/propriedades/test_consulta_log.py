"""Propriedades de ``GET /v1/log`` (tarefa 21.5; Req 22.8, 22.14, 22.15, 32.4, 32.5, 38.9).

- Property 44 (Segredos nunca vazam) na consulta ao log: nenhum valor de segredo sai na resposta,
  nem quando a entrada foi anexada ao repositório sem passar pela omissão do ``registrar``.
- Apoio ao Ctr 22.14 e ao Ctr 38.9, sem Property no design (rótulo do ``qa-testes``): o RBAC e
  os filtros (22.14) seguem um modelo próprio, e a paginação por cursor entrega cada
  entrada visível uma vez, na ordem fixa do contrato, para qualquer ``limite``.

Tudo pela aplicação real em Modo_Simulado, sem rede, sem credenciais e com relógio injetado. O
oráculo é um modelo escrito aqui, independente de ``olist.api.rotas.log``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st

from olist.observabilidade.log_estruturado import Autoria, EntradaLog
from tests.api.apoio_log import (
    CAB_ADMIN,
    CAB_S1,
    DO_ADMIN,
    DO_S1,
    DO_S2,
    PSEUDO,
    S1,
    S2,
    MontagemLog,
)

CONFIGURACAO = settings(
    max_examples=100,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)

AUTORES: list[Autoria | None] = [DO_S1, DO_S2, DO_ADMIN, None]
AGENTES = ["amigao", "reviews_alertas", "mercado", "reativacao", None, "orquestrador"]
EVENTOS = ["acao_registrada", "amigao_analise", "grupo_controle", "grupo_controle_contaminado"]
INICIO = datetime(2018, 7, 30, tzinfo=UTC)


@dataclass(frozen=True)
class Gravacao:
    autor: Autoria | None
    agente: str | None
    evento: str
    dias: int  # deslocamento do ``ts`` a partir de INICIO
    cita: str | None  # ``detalhes.seller_id``


gravacoes = st.builds(
    Gravacao,
    autor=st.sampled_from(AUTORES),
    agente=st.sampled_from(AGENTES),
    evento=st.sampled_from(EVENTOS),
    dias=st.integers(min_value=0, max_value=40),
    cita=st.sampled_from([None, S1, S2]),
)


def _popular(m: MontagemLog, lista: list[Gravacao]) -> None:
    for n, g in enumerate(lista):
        m.relogio.agora = INICIO + timedelta(days=g.dias, seconds=n % 3)
        detalhes = {} if g.cita is None else {"seller_id": g.cita}
        m.registrar_como(g.autor, agente=g.agente, evento=g.evento, detalhes=detalhes)


def _modelo_visivel(e: EntradaLog, seller: str | None, eh_seller: bool) -> bool:
    """Oráculo do RBAC, escrito a partir do design e do contrato."""
    if seller is None:
        return not eh_seller
    if e.autoria != Autoria("seller", seller):
        return False
    if e.detalhes.get("seller_id") not in (None, seller):
        return False
    return not (eh_seller and e.evento.startswith("grupo_controle"))


def _modelo_filtro(
    e: EntradaLog, agente: str | None, periodo: str | None, evento: str | None
) -> bool:
    if agente is not None and e.agente != agente:
        return False
    if evento is not None and e.evento != evento:
        return False
    return periodo is None or e.ts.strftime("%Y-%m") == periodo


def _esperado(m: MontagemLog, aceita: Any) -> list[str]:
    visiveis = [e for e in m.log.consultar() if aceita(e)]
    visiveis.sort(key=lambda e: (e.ts, e.id), reverse=True)
    return [str(e.id) for e in visiveis]


visoes = st.sampled_from(
    [
        ("seller", CAB_S1, S1, True, ""),
        ("admin", CAB_ADMIN, None, False, ""),
        ("admin-s2", CAB_ADMIN, S2, False, f"seller_id={S2}"),
    ]
)


# Apoio ao Ctr 22.14 (sem Property no design): RBAC, filtros e paginação por cursor de GET /v1/log
@CONFIGURACAO
@given(
    lista=st.lists(gravacoes, max_size=14),
    visao=visoes,
    agente=st.sampled_from([None, "amigao", "mercado"]),
    periodo=st.sampled_from([None, "2018-07", "2018-08", "2018-09"]),
    evento=st.sampled_from([None, "acao_registrada", "grupo_controle"]),
    limite=st.integers(min_value=1, max_value=5),
)
def test_rbac_filtros_e_paginacao_seguem_o_modelo(
    lista: list[Gravacao],
    visao: tuple[str, dict[str, str], str | None, bool, str],
    agente: str | None,
    periodo: str | None,
    evento: str | None,
    limite: int,
) -> None:
    """RBAC, filtros e cursor do log seguem o modelo.

    Para qualquer conjunto de entradas de autores, agentes, eventos e meses variados, o que a
    visão recebe, seguindo o ``proximo_cursor`` até o fim, é exatamente o que o modelo aceita,
    em ``ts`` e ``id`` decrescentes, sem repetir, e ``total`` é o tamanho dessa lista.
    """
    m = MontagemLog()
    _popular(m, lista)
    _, cabecalhos, seller, eh_seller, extra = visao
    consulta = [extra] if extra else []
    consulta += [f"agente={agente}"] if agente else []
    consulta += [f"periodo={periodo}"] if periodo else []
    consulta += [f"tipo_evento={evento}"] if evento else []
    caminho = "/v1/log" + ("?" + "&".join(consulta) if consulta else "")

    esperado = _esperado(
        m,
        lambda e: (
            _modelo_visivel(e, seller, eh_seller) and _modelo_filtro(e, agente, periodo, evento)
        ),
    )
    recebidos = m.todas_as_paginas(caminho, cabecalhos, limite=limite)
    assert [i["id"] for i in recebidos] == esperado
    separador = "&" if "?" in caminho else "?"
    assert m.get(f"{caminho}{separador}limite={limite}", cabecalhos).json()["total"] == len(
        esperado
    )
    if eh_seller:
        assert all(i["tipo_evento"] in ("acao_registrada", "amigao_analise") for i in recebidos)


# ------------------------------------------------------------------------- Property 44

_ALFANUM = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
chaves_de_api = st.text(alphabet=_ALFANUM, min_size=20, max_size=32).map(lambda t: "sk-" + t)
valores_secretos = st.text(alphabet=_ALFANUM, min_size=10, max_size=24).map(lambda t: "Vz" + t)
nomes_de_segredo = st.sampled_from(
    ["api_key", "apikey", "token", "senha", "password", "secret", "authorization", "openai_token"]
)
campos = st.sampled_from(["acao", "resultado", "decisao_humana", "prompt", "resposta"])


# Feature: olist-ai-agents-marketplace, Property 44: Segredos nunca vazam
@CONFIGURACAO
@given(
    chave=chaves_de_api,
    valor=valores_secretos,
    nome=nomes_de_segredo,
    campo_chave=campos,
    campo_valor=campos,
    direto=st.booleans(),
    texto=st.text(max_size=40),
)
def test_segredo_nunca_sai_da_consulta_ao_log(
    chave: str,
    valor: str,
    nome: str,
    campo_chave: str,
    campo_valor: str,
    direto: bool,
    texto: str,
) -> None:
    """Segredos nunca vazam na consulta ao log.

    Para qualquer chave de API em texto livre e qualquer valor sob uma chave com nome de segredo,
    em qualquer campo da entrada, gravada pelo ``registrar`` ou anexada direto ao repositório, a
    resposta de ``GET /v1/log`` (seller e Administrador) não traz o valor, nem ``prompt`` e
    ``resposta``.
    """
    assume(chave not in texto and valor not in texto)
    m = MontagemLog()
    conteudo: dict[str, Any] = {
        campo_chave: f"{texto} {chave} {texto}",
    }
    aninhado = {"externo": {nome: valor, "lista": [{nome: valor}]}, "texto": texto}
    if campo_valor in conteudo:
        conteudo[campo_valor] = {"livre": conteudo[campo_valor], **aninhado}
    else:
        conteudo[campo_valor] = aninhado
    if direto:
        m.repo.anexar(
            EntradaLog(
                id=10_000,
                ts=datetime(2018, 8, 21, tzinfo=UTC),
                correlacao="c-direto",
                evento="acao_registrada",
                autoria=DO_S1,
                **conteudo,
            )
        )
    else:
        m.registrar_como(DO_S1, correlacao="c-direto", evento="acao_registrada", **conteudo)
    for cabecalhos in (CAB_S1, CAB_ADMIN):
        resposta = m.get("/v1/log?correlacao=c-direto", cabecalhos)
        assert resposta.status == 200
        corpo = resposta.corpo.decode("utf-8")
        assert chave not in corpo
        assert valor not in corpo
        (item,) = resposta.json()["itens"]
        assert "prompt" not in item and "resposta" not in item


# Apoio ao Ctr 38.9 (sem Property no design): cliente_pseudo não chega ao seller na consulta ao log
@CONFIGURACAO
@given(
    campo=st.sampled_from(["acao", "resultado", "decisao_humana"]),
    sufixo=st.text(alphabet="0123456789abcdef", min_size=0, max_size=32),
)
def test_cliente_pseudo_nunca_chega_ao_seller_em_campo_livre(campo: str, sufixo: str) -> None:
    """O seller não recebe ``cliente_pseudo``, inteiro ou truncado, em valor nem em chave.

    O Administrador recebe o inteiro."""
    m = MontagemLog()
    pseudo = "cp1_" + sufixo
    m.registrar_como(
        DO_S1,
        correlacao="c-p",
        **{campo: {"cliente": pseudo, pseudo: 1, "inteiro": PSEUDO}},
    )
    do_seller = json.dumps(m.get("/v1/log", CAB_S1).json(), ensure_ascii=False)
    assert "cp1_" not in do_seller
    do_admin = m.get("/v1/log", CAB_ADMIN).json()["itens"]
    assert any(PSEUDO in (i[campo] or "") for i in do_admin)
