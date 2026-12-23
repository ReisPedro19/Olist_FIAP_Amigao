"""``GeradorRascunhos``: S6 e S7 montam o ``rascunho`` versionado do Card (tarefa 16.4; R-19;
Req 2.7, 14.6). Sem rede, sem credenciais e sem data atual."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from olist.agentes.reviews.acoes import LIBERADO
from olist.agentes.reviews.rascunhos import (
    ContextoRascunho,
    GeradorRascunhos,
    contexto_do_card,
)
from olist.agentes.reviews.s6_redator import STATUS_OK, ResultadoRedacao
from olist.agentes.reviews.s7_validador import ConfigValidadorReview, validar_rascunho
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.nucleo.apoio_acoes import exemplo
from tests.nucleo.apoio_rascunhos import ORDER_ID, RESPOSTA, RESUMO, TOM


def gerador(
    *, rascunho_id: str | None = "rasc-9", versao: int | None = 1
) -> tuple[GeradorRascunhos, RepositorioLogEmMemoria]:
    repo = RepositorioLogEmMemoria()

    def redigir(_: ContextoRascunho) -> ResultadoRedacao:
        return ResultadoRedacao(
            rascunho={"resumo": RESUMO, "resposta": RESPOSTA, "tom": TOM},
            status_etapa=STATUS_OK,
            rascunho_id=rascunho_id,
            versao=versao,
        )

    def validar(rascunho: Any, *, order_id: str | None) -> Any:
        return validar_rascunho(rascunho, ConfigValidadorReview(), order_id=order_id)

    log = LogEstruturado(repo, relogio=lambda: datetime(2018, 8, 20, tzinfo=UTC))
    return (
        GeradorRascunhos(
            redigir=redigir, validar=validar, log=log, verificar_contato=lambda _: LIBERADO
        ),
        repo,
    )


def contexto(*, anterior: str | None = None, versao: int = 0) -> ContextoRascunho:
    return ContextoRascunho("caso-1", ORDER_ID, "seller_001", anterior, versao, "c-1")


def test_contexto_do_card_le_caso_pedido_e_rascunho_anterior() -> None:
    card = exemplo("card-review-0001")
    ctx = contexto_do_card(card, correlacao="c-9")
    assert ctx == ContextoRascunho(
        "caso-0001",
        ORDER_ID,
        "seller_001",
        "rasc-0001",
        1,
        "c-9",
        ctx.cliente_pseudo,
        card["corpo"]["classificacao"],
    )
    assert ctx.cliente_pseudo is not None
    assert ctx.classificacao is not None


def test_contexto_do_card_sem_rascunho_comeca_na_versao_zero() -> None:
    card = exemplo("card-review-0001")
    del card["corpo"]["rascunho"]
    ctx = contexto_do_card(card, correlacao="c-9")
    assert (ctx.rascunho_id_anterior, ctx.versao_anterior) == (None, 0)


def test_primeira_geracao_usa_o_id_e_a_versao_do_s6() -> None:
    ger, _ = gerador(rascunho_id="rasc-9", versao=1)
    rascunho = ger.gerar(contexto()).rascunho
    assert rascunho is not None
    assert (rascunho["rascunho_id"], rascunho["versao"], rascunho["status"]) == (
        "rasc-9",
        1,
        "proposto",
    )


def test_versao_do_s6_que_nao_passa_da_anterior_sobe_para_anterior_mais_um() -> None:
    ger, _ = gerador(rascunho_id="rasc-9", versao=1)
    rascunho = ger.gerar(contexto(anterior="rasc-1", versao=4)).rascunho
    assert rascunho is not None
    assert (rascunho["rascunho_id"], rascunho["versao"]) == ("rasc-1", 5)


def test_s6_sem_id_de_rascunho_nao_gera_versao_e_loga_so_codigos() -> None:
    ger, repo = gerador(rascunho_id=None)
    gerado = ger.gerar(contexto())
    assert gerado.rascunho is None
    entrada = repo.consultar()[0]
    assert entrada.evento == "rascunho_indisponivel"
    assert RESPOSTA not in repr(entrada) and RESUMO not in repr(entrada)


def test_contato_bloqueado_nao_chama_o_s6_e_recusa() -> None:
    """#324: com bloqueio o gerador devolve a recusa e o S6 nem roda."""
    from olist.agentes.reviews.acoes import COM_OPT_OUT, SEM_OPT_IN

    for bloqueio in (SEM_OPT_IN, COM_OPT_OUT):
        chamadas: list[ContextoRascunho] = []

        def redigir(c: ContextoRascunho, chamadas: list[ContextoRascunho] = chamadas) -> Any:
            chamadas.append(c)

        ger = GeradorRascunhos(
            redigir=redigir,
            validar=lambda r, *, order_id: None,
            log=LogEstruturado(
                RepositorioLogEmMemoria(), relogio=lambda: datetime(2018, 8, 20, tzinfo=UTC)
            ),
            verificar_contato=lambda _, b=bloqueio: b,
        )
        gerado = ger.gerar(contexto())
        assert gerado.rascunho is None and gerado.recusa == "contato_bloqueado"
        assert chamadas == []
