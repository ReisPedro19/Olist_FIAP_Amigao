"""Propriedade 48 do relatório semanal do Mercado (tarefa 18.6; Req 17.5, 16.19).

Para qualquer Data_Referencia, o Agendador emite ``relatorio_semanal`` exatamente quando o dia ISO
é 4, o Mercado só grava o relatório nesse caso, gerar duas vezes dá o mesmo resultado (uma linha por
chave, mesmo conteúdo) e duas execuções independentes dão linhas idênticas. O pipeline S1 a S4 é
trocado por uma análise determinística sorteada: o que se testa aqui é o gatilho, a gravação e a
idempotência, e não o ranking (coberto em ``tests/agentes``). Sem rede, sem credenciais, sem data
atual: o relógio é injetado.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from olist.agentes.mercado import relatorio_semanal as rs
from olist.agentes.mercado.pipeline import AnaliseMercado
from olist.agentes.mercado.s1_atualidade import ResultadoAtualidade, ResultadoPortao
from olist.agentes.mercado.s2_perfil_assinante import ResultadoPerfil
from olist.nucleo.agendador import Agendador, Fato
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria

TS = datetime(2018, 8, 29, 12, 0, tzinfo=UTC)
DATAS = st.dates(min_value=date(2000, 1, 1), max_value=date(2100, 12, 31))
SELLERS = st.lists(
    st.tuples(st.from_regex(r"s[0-9a-f]{6}", fullmatch=True), st.booleans(), st.booleans()),
    max_size=6,
    unique_by=lambda t: t[0],
)
VERSOES = st.integers(min_value=1, max_value=20)


@dataclass
class PipelineFalso:
    """Sellers sorteados: (id, assinante vigente, perfil incompleto). Resposta só da chave."""

    sellers: list[tuple[str, bool, bool]]

    def sellers_com_assinatura(self) -> list[str]:
        return sorted(s for s, _, _ in self.sellers)

    def analisar(
        self,
        seller_id: str,
        data_referencia: date,
        versao_config: int,
        *,
        correlacao: str | None = None,
    ) -> AnaliseMercado:
        _, assinante, incompleto = next(t for t in self.sellers if t[0] == seller_id)
        portao = ResultadoPortao(seller_id, assinante, "plus" if assinante else None)
        if not assinante:
            return AnaliseMercado(seller_id, data_referencia, versao_config, portao)
        perfil = ResultadoPerfil(
            seller_id=seller_id,
            data_referencia=data_referencia,
            volume_por_categoria=(),
            ticket_medio=None,
            ticket_p75=None,
            sazonalidade=None,
            amplitude_relativa=None,
            mix=(),
            n_pedidos=0 if incompleto else 5,
            n_pedidos_janela=0 if incompleto else 5,
        )
        s1 = ResultadoAtualidade(False, data_referencia, "carga", 0, "amostra_insuficiente")
        return AnaliseMercado(
            seller_id, data_referencia, versao_config, portao, atualidade=s1, perfil=perfil
        )


class ArmazemEmMemoria:
    """Substitui a linha da chave, como o ``INSERT OR REPLACE`` do Estado."""

    def __init__(self) -> None:
        self.linhas: dict[tuple[str, date, int], rs.LinhaRelatorio] = {}
        self.gravacoes = 0

    def gravar(self, linha: rs.LinhaRelatorio) -> None:
        self.gravacoes += 1
        self.linhas[(linha.seller_id, linha.data_referencia, linha.versao_config)] = linha


class FatosVazios:
    def prazos_vencidos(self, data: date) -> Iterable[Fato]:
        return ()

    def avaliacoes_do_dia(self, data: date) -> Iterable[Fato]:
        return ()

    def mensagens_do_dia(self, data: date) -> Iterable[Fato]:
        return ()

    def pedidos_entregues_no_dia(self, data: date) -> Iterable[Fato]:
        return ()

    def carga_concluida(self, data: date) -> str | None:
        return None


def _servico(
    sellers: list[tuple[str, bool, bool]],
) -> tuple[rs.ServicoRelatorioSemanal, ArmazemEmMemoria]:
    armazem = ArmazemEmMemoria()
    servico = rs.ServicoRelatorioSemanal(
        pipeline=PipelineFalso(sellers),
        gravar=armazem.gravar,
        log=LogEstruturado(RepositorioLogEmMemoria(), lambda: TS),
        relogio=lambda: TS,
    )
    return servico, armazem


def _gerar(servico: rs.ServicoRelatorioSemanal, dia: date, versao: int) -> Any:
    return servico.gerar(dia, versao, correlacao="c-p48")


# Feature: olist-ai-agents-marketplace, Property 48: Relatório semanal às quintas
@settings(max_examples=200, deadline=None)
@given(dia=DATAS, sellers=SELLERS, versao=VERSOES)
def test_relatorio_so_as_quintas_igual_ao_agendador(
    dia: date, sellers: list[tuple[str, bool, bool]], versao: int
) -> None:
    """O Agendador emite ``relatorio_semanal`` quando o dia ISO é 4, e o Mercado grava só então,
    uma linha por assinante vigente (Req 17.5)."""
    emitido = any(
        e.tipo == "relatorio_semanal" for e in Agendador(FatosVazios()).eventos_do_dia(dia)
    )
    assert emitido == (dia.isoweekday() == 4)
    servico, armazem = _servico(sellers)
    resultado = _gerar(servico, dia, versao)
    assert resultado.gerado == emitido
    assinantes = sorted(s for s, assina, _ in sellers if assina)
    if emitido:
        assert list(resultado.sellers_gravados) == assinantes
        assert sorted(s for s, _, _ in armazem.linhas) == assinantes
        assert {d for _, d, _ in armazem.linhas} <= {dia}
    else:
        assert armazem.linhas == {} and armazem.gravacoes == 0


# Feature: olist-ai-agents-marketplace, Property 48: Relatório semanal às quintas
@settings(max_examples=200, deadline=None)
@given(dia=DATAS, sellers=SELLERS, versao=VERSOES)
def test_gerar_duas_vezes_e_deterministico_e_idempotente(
    dia: date, sellers: list[tuple[str, bool, bool]], versao: int
) -> None:
    """Reexecutar a mesma Data_Referencia deixa as mesmas linhas, com o mesmo conteúdo, e duas
    montagens independentes dão linhas idênticas. A flag ``perfil_insuficiente`` da linha é a
    mesma de ``conteudo`` (Req 16.19, 17.5)."""
    servico, armazem = _servico(sellers)
    primeira = _gerar(servico, dia, versao)
    depois_de_uma = dict(armazem.linhas)
    segunda = _gerar(servico, dia, versao)
    assert primeira == segunda
    assert armazem.linhas == depois_de_uma
    outro_servico, outro_armazem = _servico(sellers)
    _gerar(outro_servico, dia, versao)
    assert outro_armazem.linhas == depois_de_uma
    for linha in depois_de_uma.values():
        assert f'"perfil_insuficiente":{str(linha.perfil_insuficiente).lower()}' in linha.conteudo
        assert f'"perfil_insuficiente":{str(linha.perfil_insuficiente).lower()}' in linha.ranking
