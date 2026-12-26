"""Propriedades 48 e 14 do relatório semanal do Mercado (tarefas 18.6 e 18.13; Req 17.5, 16.19,
17.12, 17.7).

Para qualquer Data_Referencia, o Agendador emite ``relatorio_semanal`` exatamente quando o dia ISO
é 4, o Mercado só grava o relatório nesse caso, gerar duas vezes dá o mesmo resultado (uma linha por
chave, mesmo conteúdo) e duas execuções independentes dão linhas idênticas. O pipeline S1 a S4 é
trocado por uma análise determinística sorteada: o que se testa aqui é o gatilho, a gravação e a
idempotência, e não o ranking (coberto em ``tests/agentes``). Sem rede, sem credenciais, sem data
atual: o relógio é injetado.
"""

from __future__ import annotations

import re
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
from olist.llm.gateway import contar_frases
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


# Apoio à Property 48 (teste em propriedades/test_mercado.py): Relatório semanal às quintas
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


# Apoio à Property 48 (teste em propriedades/test_mercado.py): Relatório semanal às quintas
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


# ------------------------------------------------------------------ resumo da semana (18.13)
#: Palavras do título sorteado: nomes comuns e o que os guardrails do S4 precisam barrar
#: (jargão, data comemorativa, canal externo, promessa, número, emoji e exclamação).
PALAVRAS_DO_TITULO = (
    "Cama",
    "mesa",
    "banho",
    "Beleza",
    "saúde",
    "Natal",
    "card",
    "ticket",
    "fallback",
    "Data_Referencia",
    "perfil_insuficiente",
    "baixa_concentracao",
    "WhatsApp",
    "lucro",
    "2",
    "11",
    "!",
    "🙂",
)
JARGAO_DO_RESUMO = re.compile(
    r"data[\s_-]?refer|\bcards?\b|fallback|baixa_concentracao|perfil_insuficiente|\btickets?\b",
    re.IGNORECASE,
)
MOTIVOS = st.sampled_from([None, "amostra_insuficiente", "sem_carga", "sem_data_referencia"])


@st.composite
def entradas_do_resumo(draw: st.DrawFn) -> dict[str, Any]:
    """Ranking sorteado (0 a 5 oportunidades), explicações do S4 para parte delas, piso, motivo e
    flag do perfil."""
    n = draw(st.integers(min_value=0, max_value=5))
    oportunidades = [
        {
            "oportunidade_id": f"op_{i:016x}",
            "concorrentes": draw(st.integers(min_value=1, max_value=500)),
            "origem": {
                "data_referencia": "2018-08-23",
                "n_amostra": draw(st.integers(min_value=1, max_value=10_000)),
            },
        }
        for i in range(n)
    ]
    explicadas = draw(st.lists(st.booleans(), min_size=n, max_size=n))
    explicacoes = [
        {
            "oportunidade_id": o["oportunidade_id"],
            "titulo": " ".join(
                draw(st.lists(st.sampled_from(PALAVRAS_DO_TITULO), min_size=1, max_size=4))
            )
            + " em "
            + draw(st.sampled_from(["SP", "RJ", "MG"])),
        }
        for o, sim in zip(oportunidades, explicadas, strict=True)
        if sim
    ]
    piso = n + draw(st.integers(min_value=0, max_value=20))
    return {
        "oportunidades": oportunidades,
        "explicacoes": draw(st.permutations(explicacoes)),
        "atingiram_piso": piso,
        # O corte só omite pares que atingiram o piso (correção da 18.11).
        "omitidas_por_corte": draw(st.integers(min_value=0, max_value=piso - n)),
        "motivo_lista_vazia": None if n else draw(MOTIVOS),
        "perfil_insuficiente": draw(st.booleans()),
    }


def _frases(e: dict[str, Any], explicacoes: Any = None) -> list[str]:
    return rs.frases_do_resumo(
        e["oportunidades"],
        e["explicacoes"] if explicacoes is None else explicacoes,
        atingiram_piso=e["atingiram_piso"],
        omitidas_por_corte=e["omitidas_por_corte"],
        motivo_lista_vazia=e["motivo_lista_vazia"],
        perfil_insuficiente=e["perfil_insuficiente"],
    ).frases


# Feature: olist-ai-agents-marketplace, Property 14: Guardrails de texto gerado
@settings(max_examples=300, deadline=None)
@given(e=entradas_do_resumo())
def test_resumo_tem_ate_tres_frases_so_com_numeros_do_ranking(e: dict[str, Any]) -> None:
    """Req 17.12, 17.7: o resumo tem de 1 a 3 frases, cada uma aprovada pelos guardrails do S4,
    sem exclamação, emoji nem jargão, e todo número dele está no ranking (a contagem da lista ou
    os concorrentes de uma oportunidade). Com a lista vazia, nenhuma frase diz que as
    oportunidades continuam disponíveis (microcopy do #379)."""
    frases = _frases(e)
    assert 1 <= len(frases) <= rs.MAX_FRASES_DO_RESUMO
    texto = " ".join(frases)
    assert "!" not in texto and "🙂" not in texto
    assert not JARGAO_DO_RESUMO.search(texto), texto
    mostradas = rs.mostradas(e["oportunidades"], e["explicacoes"])
    permitidos = {len(mostradas)} | {int(o["concorrentes"]) for o in e["oportunidades"]}
    assert {int(n) for n in re.findall(r"\d+", texto)} <= permitidos, texto
    for frase in frases:
        assert contar_frases(frase) == 1, frase
    if not mostradas:
        assert "continuam disponíveis" not in texto, texto


# Apoio à Property 48 (teste em propriedades/test_mercado.py): Relatório semanal às quintas
@settings(max_examples=200, deadline=None)
@given(e=entradas_do_resumo())
def test_resumo_e_conteudo_sao_deterministicos(e: dict[str, Any]) -> None:
    """Mesmo ranking, mesmo texto: a ordem das explicações não muda o resumo (vale a do ranking),
    e a leitura do ``conteudo`` gravado devolve o mesmo ``conteudo`` (o texto da quinta-feira)."""
    assert _frases(e) == _frases(e) == _frases(e, list(reversed(e["explicacoes"])))
    ranking = {
        "oportunidades": e["oportunidades"],
        "atingiram_piso": e["atingiram_piso"],
        "motivo_vazio": e["motivo_lista_vazia"],
    }
    dia = date(2018, 8, 23)
    leitura = rs.conteudo_de_leitura(
        {"explicacoes": e["explicacoes"]}, ranking, dia, e["perfil_insuficiente"]
    )
    # A coluna ``ranking`` não guarda ``omitidas_por_corte`` (interno, Req 16.22): a leitura que
    # recalcula o resumo de uma linha antiga usa o aviso sem corte.
    assert leitura["resumo"] == _frases({**e, "omitidas_por_corte": 0})
    gravado = {**leitura, "explicacoes": e["explicacoes"]}
    assert rs.conteudo_de_leitura(gravado, ranking, dia, e["perfil_insuficiente"]) == leitura
