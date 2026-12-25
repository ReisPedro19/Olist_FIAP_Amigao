"""Mercado: relatório semanal às quintas-feiras e tabela ``relatorio_semanal`` (tarefa 18.6).

Req 17.5, 16.19, 16.22. Exemplos sobre um banco da Carga_CSV com CSVs mínimos (as visões reais do
Mercado, S1 a S3 reais e S4 em Modo_Simulado), o Estado em memória migrado de verdade (ADR-007) e o
Orquestrador com o Agendador. A Data_Referencia é argumento, o relógio é injetado, sem rede e sem
credenciais. A propriedade 48 está em ``tests/propriedades/test_mercado_relatorio_semanal.py``.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import pytest

from olist.agentes.mercado import relatorio_semanal as rs
from olist.agentes.mercado.agente import AgenteMercado
from olist.agentes.mercado.pipeline import AGENTE_ID, ParametrosMercado, PipelineMercado
from olist.agentes.mercado.s1_atualidade import ParametrosAtualidade
from olist.composicao.mercado import (
    montar_agente_mercado,
    montar_parametros_do_mercado,
    montar_pipeline_mercado,
    montar_servico_relatorio_semanal,
)
from olist.dados.estado import ALIAS_ESTADO, ArmazemRelatorioSemanal, preparar_estado
from olist.dados.repositorio import RepositorioDuckDB
from olist.nucleo.agendador import DIA_ISO_DO_RELATORIO_SEMANAL, Agendador, Fato
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from olist.nucleo.orquestrador import Orquestrador
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.agentes.test_mercado_s3_concorrencia_ranking import _banco, _cenario
from tests.relogio import RelogioInjetado

QUINTA = date(2018, 8, 23)
SEMANA = [date(2018, 8, 20) + timedelta(days=d) for d in range(7)]  # segunda a domingo
MINIMA = 2
CARGA = "carga-2018-08-23"
TS_FIXO = datetime(2018, 8, 23, 12, 0, tzinfo=UTC)


def _assinatura(banco: Path, *linhas: tuple[str, str, str, str | None]) -> None:
    con = duckdb.connect(str(banco))
    try:
        con.execute("DELETE FROM sinteticos_assinatura")
        for linha in linhas:
            con.execute(
                "INSERT INTO sinteticos_assinatura VALUES (?, ?, ?, ?, 'sintetico')", list(linha)
            )
    finally:
        con.close()


@pytest.fixture
def banco(tmp_path: Path) -> Path:
    """s1 e s2 assinantes vigentes e s5 assinante sem pedido (perfil incompleto). s4 tem
    assinatura vencida, s3 não tem linha."""
    caminho = _banco(tmp_path, _cenario())
    _assinatura(
        caminho,
        ("s1", "plus", "2018-01-01", None),
        ("s2", "plus", "2018-01-01", "2018-12-31"),
        ("s4", "plus", "2018-01-01", "2018-08-01"),
        ("s5", "plus", "2018-08-23", None),
    )
    return caminho


@dataclass
class Montagem:
    servico: rs.ServicoRelatorioSemanal
    armazem: ArmazemRelatorioSemanal
    con: duckdb.DuckDBPyConnection
    log: LogEstruturado
    repositorio_log: RepositorioLogEmMemoria
    pipeline: PipelineMercado
    configuracao: ConfiguracaoViva
    versao: int

    def linhas(self) -> list[tuple[Any, ...]]:
        return self.con.execute(
            "SELECT seller_id, data_referencia, versao_config "
            f"FROM {ALIAS_ESTADO}.relatorio_semanal ORDER BY 1, 2, 3"
        ).fetchall()

    def eventos(self, tipo: str) -> list[Any]:
        return [e for e in self.repositorio_log.consultar() if e.evento == tipo]


def _configuracao() -> ConfiguracaoViva:
    viva = ConfiguracaoViva(ServicoVersoes(RepositorioVersoesEmMemoria(), lambda: TS_FIXO))
    viva.iniciar(carregar_conjunto(), "carga-inicial")
    return viva


def _com_piso(
    base: Callable[[int], ParametrosMercado], minima: int
) -> Callable[[int], ParametrosMercado]:
    """Os parâmetros reais da configuração com o piso do exemplo (o real é 30 pedidos por par)."""

    def da_versao(versao: int) -> ParametrosMercado:
        parametros = base(versao)
        return replace(
            parametros,
            atualidade=ParametrosAtualidade(minima),
            ranking=replace(
                parametros.ranking,
                amostra_minima=minima,
                n_confianca_alta=max(minima, parametros.ranking.n_confianca_alta),
            ),
        )

    return da_versao


@pytest.fixture
def estado() -> Iterator[duckdb.DuckDBPyConnection]:
    con = duckdb.connect(":memory:")
    preparar_estado(con, None, "demo")
    yield con
    con.close()


def _montar(
    banco: Path,
    estado: duckdb.DuckDBPyConnection,
    *,
    minima: int = MINIMA,
    carga_id: str | None = CARGA,
) -> Montagem:
    configuracao = _configuracao()
    carga = duckdb.connect(str(banco), read_only=True)
    repositorio_log = RepositorioLogEmMemoria()
    log = LogEstruturado(repositorio_log, lambda: TS_FIXO)
    pipeline = montar_pipeline_mercado(
        configuracao=configuracao,
        fabrica_fonte=lambda: RepositorioDuckDB(AGENTE_ID, carga.cursor()),
        carga_id=lambda: carga_id,
        parametros_da_versao=_com_piso(montar_parametros_do_mercado(configuracao), minima),
    )
    servico = montar_servico_relatorio_semanal(
        pipeline=pipeline, log=log, con=estado, relogio=lambda: TS_FIXO
    )
    return Montagem(
        servico,
        ArmazemRelatorioSemanal(estado),
        estado,
        log,
        repositorio_log,
        pipeline,
        configuracao,
        configuracao.vigente().versao,
    )


def _gerar(
    m: Montagem, dia: date = QUINTA, versao: int | None = None
) -> rs.ResultadoRelatorioSemanal:
    return m.servico.gerar(dia, versao or m.versao, correlacao="c-teste")


def _conteudo(m: Montagem, seller: str, dia: date = QUINTA) -> dict[str, Any]:
    linha = m.armazem.obter(seller, dia, m.versao)
    assert linha is not None, seller
    resultado: dict[str, Any] = json.loads(linha.conteudo)
    return resultado


def _oportunidades(m: Montagem, seller: str, dia: date = QUINTA) -> list[dict[str, Any]]:
    """As oportunidades ficam só na coluna ``ranking`` (R15 da 18.13), não no ``conteudo``."""
    linha = m.armazem.obter(seller, dia, m.versao)
    assert linha is not None, seller
    lista: list[dict[str, Any]] = json.loads(linha.ranking)["oportunidades"]
    return lista


# ------------------------------------------------------------------------- gatilho de quinta
def test_o_dia_da_quinta_e_o_mesmo_do_agendador() -> None:
    assert rs.DIA_ISO_DA_QUINTA_FEIRA == DIA_ISO_DO_RELATORIO_SEMANAL == 4


def test_quinta_grava_um_relatorio_por_assinante_vigente(
    banco: Path, estado: duckdb.DuckDBPyConnection
) -> None:
    """Req 17.5: quinta-feira gera para os assinantes. Vencida e sem linha ficam de fora."""
    m = _montar(banco, estado)
    resultado = _gerar(m)
    assert resultado.gerado
    assert resultado.sellers_gravados == ("s1", "s2", "s5")
    assert resultado.nao_assinantes == 1  # s4: assinatura vencida em 2018-08-01
    assert m.linhas() == [(s, QUINTA, m.versao) for s in ("s1", "s2", "s5")]


@pytest.mark.parametrize("dia", [d for d in SEMANA if d.isoweekday() != 4], ids=str)
def test_outro_dia_da_semana_nao_gera_nem_grava(
    banco: Path, estado: duckdb.DuckDBPyConnection, dia: date
) -> None:
    """Req 17.5, Property 48: fora da quinta-feira nada é gerado e o log registra o motivo."""
    m = _montar(banco, estado)
    resultado = _gerar(m, dia)
    assert not resultado.gerado
    assert resultado.sellers_gravados == ()
    assert m.linhas() == []
    [evento] = m.eventos(rs.EVENTO_RELATORIO_IGNORADO)
    assert evento.detalhes["dia_iso"] == dia.isoweekday()


def test_o_dia_da_semana_sai_da_data_de_referencia_e_nao_do_relogio(
    banco: Path, estado: duckdb.DuckDBPyConnection
) -> None:
    """O relógio do serviço marca uma segunda-feira, e a Data_Referencia é uma quinta."""
    m = _montar(banco, estado)
    segunda = datetime(2018, 8, 27, 9, 0, tzinfo=UTC)
    servico = montar_servico_relatorio_semanal(
        pipeline=m.pipeline, log=m.log, con=estado, relogio=lambda: segunda
    )
    assert servico.gerar(QUINTA, m.versao, correlacao="c").gerado
    linha = m.armazem.obter("s1", QUINTA, m.versao)
    assert linha is not None and linha.gerado_em == segunda.replace(tzinfo=None)


def test_nao_assinante_nao_roda_o_pipeline(banco: Path, estado: duckdb.DuckDBPyConnection) -> None:
    """R-12: seller sem assinatura vigente não tem linha, nem ranking no log."""
    m = _montar(banco, estado)
    analise = m.pipeline.analisar("s4", QUINTA, m.versao)
    assert not analise.assinante
    assert analise.ranking is None and analise.perfil is None and analise.explicacao is None
    _gerar(m)
    assert m.armazem.obter("s4", QUINTA, m.versao) is None
    assert m.armazem.obter("s3", QUINTA, m.versao) is None


# ------------------------------------------------------------------------------ idempotência
def test_reexecutar_a_mesma_quinta_deixa_uma_linha_com_o_mesmo_conteudo(
    banco: Path, estado: duckdb.DuckDBPyConnection
) -> None:
    """Property 48: gerar duas vezes para a mesma Data_Referencia dá conteúdo idêntico."""
    m = _montar(banco, estado)
    _gerar(m)
    antes = {s: m.armazem.obter(s, QUINTA, m.versao) for s in ("s1", "s2", "s5")}
    _gerar(m)
    depois = {s: m.armazem.obter(s, QUINTA, m.versao) for s in ("s1", "s2", "s5")}
    assert antes == depois
    assert len(m.linhas()) == 3


def test_outra_versao_de_configuracao_grava_outra_linha(
    banco: Path, estado: duckdb.DuckDBPyConnection
) -> None:
    """A chave inclui ``versao_config``: outra versão na mesma quinta não substitui a primeira."""
    m = _montar(banco, estado)
    _gerar(m)
    doc = m.configuracao.vigente().conjunto().agentes["mercado"]
    nova = m.configuracao.aplicar(
        "mercado", {**doc, "ranking": {**doc["ranking"], "corte_por_categoria": 3}}, "ana"
    ).versao
    assert nova == m.versao + 1
    _gerar(m, versao=nova)
    assert sorted({v for _, _, v in m.linhas()}) == [m.versao, nova]
    assert len(m.linhas()) == 6


def test_ultimo_relatorio_prevalece_na_leitura_do_mais_recente(
    banco: Path, estado: duckdb.DuckDBPyConnection
) -> None:
    """Design 17.5: em outro dia o relatório mais recente continua sendo o da última quinta."""
    m = _montar(banco, estado)
    _gerar(m, QUINTA)
    _gerar(m, QUINTA + timedelta(days=1))
    mais_recente = m.armazem.mais_recente("s1")
    assert mais_recente is not None and mais_recente.data_referencia == QUINTA


# ----------------------------------------------------------------------------------- conteúdo
def test_conteudo_minimo_com_resumo_ranking_e_janela(
    banco: Path, estado: duckdb.DuckDBPyConnection
) -> None:
    """Req 17.5, 17.12: janela de 7 dias que termina na Data_Referencia, resumo em até 3 frases e
    o top do ranking vigente (na coluna ``ranking``, sem cópia no ``conteudo``)."""
    m = _montar(banco, estado)
    _gerar(m)
    conteudo = _conteudo(m, "s1")
    oportunidades = _oportunidades(m, "s1")
    assert conteudo["janela"] == {"inicio": "2018-08-17", "fim": "2018-08-23"}
    assert conteudo["data_referencia"] == "2018-08-23"
    assert "oportunidades" not in conteudo
    assert 1 <= len(oportunidades) <= 5
    assert conteudo["perfil_insuficiente"] is False
    assert conteudo["motivo_lista_vazia"] is None
    assert 1 <= len(conteudo["resumo"]) <= 3
    assert set(conteudo) == set(rs.CHAVES_GRAVADAS)  # explicações gravadas, para os Cards (M2)
    assert len(conteudo["explicacoes"]) == len(oportunidades)
    assert conteudo["origem"] == {
        "data_referencia": "2018-08-23",
        "n_amostra": sum(o["origem"]["n_amostra"] for o in oportunidades),
    }
    # O ranking de s1 exclui o que ele já vende (beleza x SP, D-M2).
    pares = {(o["categoria"], o["uf"]) for o in oportunidades}
    assert ("beleza_saude", "SP") not in pares


def test_lista_curta_nao_e_completada(banco: Path, estado: duckdb.DuckDBPyConnection) -> None:
    """Req 17.4, 17.5: menos de 5 oportunidades segue curta, com o aviso da lista."""
    m = _montar(banco, estado)
    _gerar(m)
    conteudo = _conteudo(m, "s1")
    n = len(_oportunidades(m, "s1"))
    assert n < 5
    assert conteudo["aviso_lista"].startswith(f"Mostramos {n} de 5")
    assert conteudo["atingiram_piso"] >= n


def test_perfil_insuficiente_fica_junto_do_ranking_e_repetida_no_conteudo(
    banco: Path, estado: duckdb.DuckDBPyConnection
) -> None:
    """Req 16.19, 17.5 (D-M4): assinante sem pedido gera relatório com a flag, sem lista vazia."""
    m = _montar(banco, estado)
    _gerar(m)
    linha = m.armazem.obter("s5", QUINTA, m.versao)
    assert linha is not None
    assert linha.perfil_insuficiente is True
    assert json.loads(linha.ranking)["perfil_insuficiente"] is True
    conteudo = json.loads(linha.conteudo)
    assert conteudo["perfil_insuficiente"] is True
    assert _oportunidades(m, "s5"), "perfil incompleto nunca é motivo de lista vazia"
    assert conteudo["motivo_lista_vazia"] is None
    assert conteudo["resumo"][-1] == rs.TEXTO_PERFIL_INCOMPLETO
    normal = m.armazem.obter("s1", QUINTA, m.versao)
    assert normal is not None and normal.perfil_insuficiente is False


def test_lista_vazia_por_amostra_insuficiente_grava_o_relatorio_com_o_motivo(
    banco: Path, estado: duckdb.DuckDBPyConnection
) -> None:
    """Req 16.9, 17.5: sem par no piso, o relatório existe, vazio e com o motivo do S1."""
    m = _montar(banco, estado, minima=1000)
    _gerar(m)
    conteudo = _conteudo(m, "s1")
    assert _oportunidades(m, "s1") == [] and conteudo["explicacoes"] == []
    assert conteudo["motivo_lista_vazia"] == "amostra_insuficiente"
    assert conteudo["atingiram_piso"] is None  # o S1 não está apto e o S3 não rodou (M1)
    assert conteudo["resumo"] == [rs.TEXTO_LISTA_VAZIA]
    assert conteudo["aviso_lista"] is None
    assert conteudo["origem"] == {"data_referencia": "2018-08-23", "n_amostra": 0}
    linha = m.armazem.obter("s1", QUINTA, m.versao)
    assert linha is not None and linha.dados_log == "null"  # o S3 não rodou


def test_lista_vazia_sem_carga_usa_o_motivo_do_s1(
    banco: Path, estado: duckdb.DuckDBPyConnection
) -> None:
    m = _montar(banco, estado, carga_id=None)
    _gerar(m)
    conteudo = _conteudo(m, "s1")
    assert conteudo["motivo_lista_vazia"] == "sem_carga"
    assert conteudo["atingiram_piso"] is None
    assert conteudo["resumo"] == [rs.TEXTO_SEM_CARGA]


def test_ranking_guardado_e_os_dados_de_log_do_s3_vao_junto(
    banco: Path, estado: duckdb.DuckDBPyConnection
) -> None:
    """Req 16.22: o que ``para_log()`` reúne fica na linha e no Log_Estruturado, sem PII."""
    m = _montar(banco, estado)
    _gerar(m)
    linha = m.armazem.obter("s1", QUINTA, m.versao)
    assert linha is not None
    dados = json.loads(linha.dados_log)
    assert {
        "limiar_concentracao",
        "corte_por_categoria",
        "exposicao_minima",
        "total_baixas_universo",
        "total_baixas_top5",
        "substituicoes",
        "omitidas_por_corte",
        "exposicao_atendida",
        "itens",
    } <= set(dados)
    assert {i["motivo_inclusao"] for i in dados["itens"]} <= {"ranking", "exposicao"}
    ranking = json.loads(linha.ranking)
    assert [o["oportunidade_id"] for o in ranking["oportunidades"]] == [
        i["oportunidade_id"] for i in dados["itens"]
    ]
    # Os campos internos do S3 não vão ao contrato nem ao conteúdo do relatório.
    texto = linha.conteudo + linha.ranking
    assert "motivo_inclusao" not in texto and "omitidas_por_corte" not in texto
    entradas = m.eventos(rs.EVENTO_RANKING_S3)
    assert [e.detalhes["seller_id"] for e in entradas] == ["s1", "s2", "s5"]
    assert (
        entradas[0].resultado["itens"][0]["oportunidade_id"] == dados["itens"][0]["oportunidade_id"]
    )
    assert entradas[0].subagente == rs.SUBAGENTE_S3 and entradas[0].agente == AGENTE_ID


def test_frases_descartadas_vao_ao_log_so_como_contagem(
    banco: Path, estado: duckdb.DuckDBPyConnection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B3 do #379: ``relatorio_semanal_gravado`` registra quantas frases do resumo os guardrails
    tiraram, sem o texto delas."""
    m = _montar(banco, estado)
    _gerar(m)
    assert {e.detalhes["frases_descartadas"] for e in m.eventos(rs.EVENTO_RELATORIO_GRAVADO)} == {0}
    reprovada = "Vendas garantidas na semana!"
    monkeypatch.setattr(rs, "TEXTO_LISTA_CURTA_POR_CORTE", reprovada)
    monkeypatch.setattr(rs, "TEXTO_LISTA_CURTA_SEM_OUTROS", reprovada)
    _gerar(m)
    gravados = {
        e.detalhes["seller_id"]: e.detalhes["frases_descartadas"]
        for e in m.eventos(rs.EVENTO_RELATORIO_GRAVADO)[-3:]
    }
    assert gravados["s1"] == 1  # lista curta: a frase do aviso saiu
    assert gravados["s5"] == 0  # perfil incompleto: o aviso de lista curta nem entra
    assert reprovada not in _conteudo(m, "s1")["resumo"]
    assert all(
        "garantidas" not in json.dumps(e.detalhes) for e in m.eventos(rs.EVENTO_RELATORIO_GRAVADO)
    )


def test_nada_de_pii_nem_texto_de_cliente_na_linha(
    banco: Path, estado: duckdb.DuckDBPyConnection
) -> None:
    m = _montar(banco, estado)
    _gerar(m)
    for seller in ("s1", "s2", "s5"):
        linha = m.armazem.obter(seller, QUINTA, m.versao)
        assert linha is not None
        texto = f"{linha.ranking}{linha.dados_log}{linha.conteudo}"
        assert "cliente_pseudo" not in texto and "cp1_" not in texto and "order_id" not in texto


# ------------------------------------------------------------------- configuração por versão
def test_parametros_vem_da_configuracao_e_nao_do_codigo() -> None:
    """Req 48.2: piso, limiar e pesos são os de ``config/agentes/mercado.yaml``."""
    parametros = montar_parametros_do_mercado(_configuracao())(1)
    assert parametros.atualidade.amostra_minima == 30
    assert float(parametros.ranking.limiar_concentracao) == 0.675
    assert parametros.ranking.corte_por_categoria == 2


# ------------------------------------------------------------------ Agendador e Orquestrador
class _FatosVazios:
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


class _AgenteMudo:
    """Recebe o ``agendador_diario`` da Reativação, que não é objeto deste teste."""

    def executar(self, envelope: Any, payload: Any, emitir_sinal: Any) -> None:
        return None


def _orquestrador(m: Montagem, mercado: AgenteMercado | None = None) -> Orquestrador:
    agente = mercado or montar_agente_mercado(relatorio=m.servico, log=m.log)
    return Orquestrador(
        m.configuracao,
        m.log,
        {AGENTE_ID: agente, "reativacao": _AgenteMudo()},
        relogio=RelogioInjetado().agora,
    )


def test_agendador_e_orquestrador_geram_so_na_quinta(
    banco: Path, estado: duckdb.DuckDBPyConnection
) -> None:
    """Req 1.5, 17.5: a quinta emite ``relatorio_semanal``, o Orquestrador roteia ao Mercado e a
    tabela recebe o relatório. As outras seis datas da semana não emitem o evento."""
    m = _montar(banco, estado)
    orquestrador = _orquestrador(m)
    agendador = Agendador(_FatosVazios())
    for dia in SEMANA:
        resultados = agendador.executar_dia(orquestrador, dia)
        tipos = [r.evento for r in resultados]
        assert ("relatorio_semanal" in tipos) == (dia.isoweekday() == 4)
    assert {d for _, d, _ in m.linhas()} == {QUINTA}
    assert len(m.linhas()) == 3


def test_falha_do_pipeline_vira_erro_interno_sem_relatorio(
    banco: Path, estado: duckdb.DuckDBPyConnection
) -> None:
    """R-21: falha de SQL ou de REGRA não grava estimativa e vira erro interno no Orquestrador."""
    m = _montar(banco, estado)

    class Quebrado:
        def sellers_com_assinatura(self) -> list[str]:
            return ["s1"]

        def analisar(self, *args: Any, **kwargs: Any) -> Any:
            raise RuntimeError("falha de SQL")

    servico = montar_servico_relatorio_semanal(
        pipeline=Quebrado(),  # type: ignore[arg-type]
        log=m.log,
        con=estado,
        relogio=lambda: TS_FIXO,
    )
    orquestrador = _orquestrador(m, montar_agente_mercado(relatorio=servico, log=m.log))
    resultados = Agendador(_FatosVazios()).executar_dia(orquestrador, QUINTA)
    relatorio = [r for r in resultados if r.evento == "relatorio_semanal"]
    assert [(r.status, r.codigo) for r in relatorio] == [("falhou", "erro_interno")]
    assert m.linhas() == []


def test_eventos_que_nao_sao_do_relatorio_ficam_sem_efeito(
    banco: Path, estado: duckdb.DuckDBPyConnection
) -> None:
    """``base_atualizada`` e o chat não geram relatório: o agente os registra como não tratados."""
    m = _montar(banco, estado)
    agente = montar_agente_mercado(relatorio=m.servico, log=m.log)

    @dataclass(frozen=True)
    class Envelope:
        correlacao: str = "c-1"
        evento: str = "base_atualizada"
        data_referencia: date = QUINTA
        versao_config: int = 1

    saida = agente.executar(Envelope(), {}, lambda _s: None)
    assert saida.gerado is False and saida.relatorios_gravados == 0
    assert m.linhas() == []
    assert len(m.eventos("evento_nao_tratado")) == 1
