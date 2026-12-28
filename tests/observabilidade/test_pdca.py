"""Checkpoint PDCA mensal (tarefa 21.4; Req 22.4, 22.12, 7.8, 20.8, com 22.5, 23.2 e 25.7).

Exemplos do ``ServicoPdca`` sobre a configuração real de ``config/``, com retrato falso e
repositório em memória. Premissas PD-P1 a PD-P12 em ``docs/decisoes/pdca-checkpoint.md``. Nada
lê a data atual.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from olist.nucleo.configuracao.parametros import PARAMETROS_CALIBRAVEIS
from olist.observabilidade.log_estruturado import EntradaLog
from olist.observabilidade.padroes_pii import categorias_de_pii
from olist.observabilidade.pdca import (
    EVENTO_ABERTO,
    EVENTO_FECHADO,
    EVENTO_RANKING_S3,
    EVENTO_REVISAO,
    TEMAS_EM_ABERTO,
    Checkpoint,
    CheckpointInexistente,
    ErroPdca,
    LinhaPdca,
    PedidoRevisao,
    RepositorioPdcaSql,
    RevisaoParametro,
    id_do_checkpoint,
    mes_do_checkpoint,
    primeiro_dia_util,
    resumo_vies_concentracao,
    valores_iguais,
)
from tests.observabilidade.apoio_pdca import (
    ADMIN,
    CORTE,
    IA,
    ID,
    LIMIAR,
    MES,
    PROPORCAO,
    REF,
    aplicar_valor,
    montar,
    todos_mantidos,
)

RAIZ = Path(__file__).resolve().parents[2]
EMAIL = "fulano@exemplo.com"


# --------------------------------------------------------------------------- calendário (22.4)


@pytest.mark.parametrize(
    ("data_referencia", "mes"),
    [
        (date(2018, 10, 17), date(2018, 9, 1)),  # depois do primeiro dia útil de outubro
        (date(2018, 10, 1), date(2018, 9, 1)),  # segunda-feira: o próprio dia 1 é útil
        (date(2018, 9, 1), date(2018, 7, 1)),  # sábado: o de agosto ainda não venceu
        (date(2018, 9, 2), date(2018, 7, 1)),  # domingo
        (date(2018, 9, 3), date(2018, 8, 1)),  # segunda, primeiro dia útil de setembro
        (date(2018, 1, 1), date(2017, 12, 1)),  # virada do ano
        (date(2017, 1, 1), date(2016, 11, 1)),  # domingo na virada: o de dezembro não venceu
    ],
)
def test_mes_do_checkpoint_segue_o_primeiro_dia_util_da_data_referencia(
    data_referencia: date, mes: date
) -> None:
    assert mes_do_checkpoint(data_referencia) == mes


def test_primeiro_dia_util_pula_o_fim_de_semana() -> None:
    assert primeiro_dia_util(date(2018, 9, 20)) == date(2018, 9, 3)
    assert primeiro_dia_util(date(2018, 12, 31)) == date(2018, 12, 3)
    assert primeiro_dia_util(date(2018, 8, 15)) == date(2018, 8, 1)
    assert id_do_checkpoint(date(2018, 9, 1)) == "pdca-2018-09"


# --------------------------------------------------------------------------- abertura (22.4, 22.12)


def test_abertura_lista_todos_os_parametros_da_configuracao_efetiva_sem_decisao() -> None:
    m = montar()
    c = m.servico.garantir(REF, correlacao="c-1")
    assert (c.id, c.mes, c.data_referencia, c.versao_config) == (ID, "2018-09", REF, 1)
    assert [p.nome for p in c.parametros] == [p.nome for p in PARAMETROS_CALIBRAVEIS]
    por_nome = {p.nome: p for p in c.parametros}
    assert por_nome[LIMIAR].valor_efetivo == 0.675
    assert por_nome[PROPORCAO].valor_efetivo == 0.1
    assert por_nome[IA].valor_efetivo is True
    assert all(p.decisao is None and p.novo_valor is None for p in c.parametros)
    assert not c.fechado and c.responsavel is None and c.versoes_aprovadas == ()
    assert c.decisoes == {"plan": None, "do": None, "check": None, "act": None}


def test_abertura_grava_o_retrato_do_mes_fechado_com_os_temas_em_aberto() -> None:
    m = montar()
    c = m.servico.garantir(REF, correlacao="c-1")
    assert m.retrato.chamadas == [(MES, CORTE)]
    assert c.retrato["periodo"] == "2018-09"
    assert c.retrato["corte"] == "2018-09-30"
    assert c.retrato["data_referencia"] == "2018-10-17"
    assert c.retrato["versao_config"] == 1
    assert c.retrato["indicadores"][0]["indicador"] == "recompra"
    temas = {t["id"]: t for t in c.retrato["temas_em_aberto"]}
    assert "D-M5" in temas
    assert LIMIAR in temas["D-M5"]["parametros"]
    assert "0,675" in temas["D-M5"]["assunto"]


def test_abertura_e_idempotente_e_nao_recalcula_o_retrato() -> None:
    """O mesmo mês devolve o checkpoint gravado, mesmo com a configuração já trocada."""
    m = montar()
    primeiro = m.servico.garantir(REF, correlacao="c-1")
    aplicar_valor(m.viva, LIMIAR, 0.7)
    segundo = m.servico.garantir(date(2018, 10, 31), correlacao="c-2")
    assert segundo == primeiro
    assert len(m.retrato.chamadas) == 1
    assert len(m.repo.listar()) == 1
    abertos = [e for e in m.repo_log.consultar() if e.evento == EVENTO_ABERTO]
    assert len(abertos) == 1


def test_mes_novo_abre_outro_checkpoint_e_a_lista_vem_do_mais_recente() -> None:
    m = montar()
    m.servico.garantir(REF, correlacao="c-1")
    m.servico.garantir(date(2018, 11, 5), correlacao="c-2")
    assert [c.id for c in m.servico.listar()] == ["pdca-2018-10", "pdca-2018-09"]


def test_temas_em_aberto_citam_parametros_do_catalogo_e_documentos_que_existem() -> None:
    nomes = {p.nome for p in PARAMETROS_CALIBRAVEIS}
    assert {t.id for t in TEMAS_EM_ABERTO} >= {"D-M5", "D4", "D24", "GC-P4"}
    for tema in TEMAS_EM_ABERTO:
        assert set(tema.parametros) <= nomes, tema.id
        assert (RAIZ / tema.documento).is_file(), tema.documento


# --------------------------------------------------------------------------- registro (22.12, 22.5)


def test_registro_parcial_grava_decisoes_e_revisoes_sem_mudar_a_configuracao() -> None:
    m = montar()
    m.servico.garantir(REF, correlacao="c-1")
    c = m.servico.registrar(
        ID,
        responsavel=ADMIN,
        data_referencia=date(2018, 10, 18),
        correlacao="c-2",
        decisoes={"plan": "Revisar o limiar de concentração."},
        revisoes=[PedidoRevisao(LIMIAR, "alterado", 0.7), PedidoRevisao(IA, "mantido")],
    )
    por_nome = {p.nome: p for p in c.parametros}
    assert (por_nome[LIMIAR].decisao, por_nome[LIMIAR].novo_valor) == ("alterado", 0.7)
    assert por_nome[LIMIAR].responsavel == ADMIN
    assert por_nome[LIMIAR].data_referencia == date(2018, 10, 18)
    assert (por_nome[IA].decisao, por_nome[IA].novo_valor) == ("mantido", None)
    assert c.decisoes["plan"] == "Revisar o limiar de concentração." and c.decisoes["do"] is None
    assert c.responsavel == ADMIN and not c.fechado
    assert m.servico.obter(ID) == c
    # O checkpoint não aplica nada: a configuração continua na versão 1, com o valor antigo.
    assert m.viva.vigente().versao == 1
    assert m.viva.vigente().efetiva("mercado").valores["ranking"]["limiar_concentracao"] == 0.675


def test_fase_ausente_mantem_o_texto_anterior() -> None:
    m = montar()
    m.servico.garantir(REF, correlacao="c-1")
    m.servico.registrar(
        ID, responsavel=ADMIN, data_referencia=REF, correlacao="c", decisoes={"plan": "a"}
    )
    c = m.servico.registrar(
        ID, responsavel=ADMIN, data_referencia=REF, correlacao="c", decisoes={"do": "b"}
    )
    assert (c.decisoes["plan"], c.decisoes["do"]) == ("a", "b")


def test_sem_data_referencia_o_registro_usa_a_da_abertura() -> None:
    m = montar()
    m.servico.garantir(REF, correlacao="c-1")
    c = m.servico.registrar(
        ID,
        responsavel=ADMIN,
        data_referencia=None,
        correlacao="c",
        revisoes=[PedidoRevisao(IA, "mantido")],
    )
    assert next(p for p in c.parametros if p.nome == IA).data_referencia == REF


@pytest.mark.parametrize(
    ("revisoes", "decisoes", "esperado"),
    [
        (
            [PedidoRevisao("mercado.nao_existe", "mantido")],
            {},
            ("parametros_calibraveis[0].nome", "parametro_desconhecido"),
        ),
        (
            [PedidoRevisao(IA, "mantido"), PedidoRevisao(IA, "mantido")],
            {},
            ("parametros_calibraveis[1].nome", "parametro_repetido"),
        ),
        (
            [PedidoRevisao(LIMIAR, "alterado")],
            {},
            ("parametros_calibraveis[0].novo_valor", "novo_valor_ausente"),
        ),
        (
            [PedidoRevisao(LIMIAR, "mantido", 0.7)],
            {},
            ("parametros_calibraveis[0].novo_valor", "novo_valor_sem_alteracao"),
        ),
        (
            [PedidoRevisao(LIMIAR, "alterado", 0.675)],
            {},
            ("parametros_calibraveis[0].novo_valor", "valor_igual_ao_efetivo"),
        ),
        (
            [PedidoRevisao(IA, "alterado", 0)],
            {},
            ("parametros_calibraveis[0].novo_valor", "tipo_incompativel"),
        ),
        (
            [PedidoRevisao(LIMIAR, "alterado", "0.7")],
            {},
            ("parametros_calibraveis[0].novo_valor", "tipo_incompativel"),
        ),
        (
            [PedidoRevisao("reativacao.oferta.cupom", "alterado", EMAIL)],
            {},
            ("parametros_calibraveis[0].novo_valor", "pii_no_texto"),
        ),
        ([], {"check": f"Falar com {EMAIL}"}, ("decisoes.check", "pii_no_texto")),
    ],
)
def test_registro_invalido_e_recusado_sem_gravar_nada(
    revisoes: list[PedidoRevisao], decisoes: dict[str, str], esperado: tuple[str, str]
) -> None:
    m = montar()
    antes = m.servico.garantir(REF, correlacao="c-1")
    with pytest.raises(ErroPdca) as erro:
        m.servico.registrar(
            ID,
            responsavel=ADMIN,
            data_referencia=REF,
            correlacao="c-2",
            decisoes=decisoes,
            revisoes=revisoes,
        )
    assert esperado in erro.value.violacoes
    assert EMAIL not in str(erro.value)
    assert m.servico.obter(ID) == antes
    assert not [e for e in m.repo_log.consultar() if e.evento == EVENTO_REVISAO]


def test_checkpoint_inexistente() -> None:
    m = montar()
    with pytest.raises(CheckpointInexistente):
        m.servico.registrar("pdca-2018-01", responsavel=ADMIN, data_referencia=REF, correlacao="c")
    with pytest.raises(CheckpointInexistente):
        m.servico.obter("pdca-2018-01")


# ------------------------------------------------------------------------ fechamento (22.12, 7.8)


def test_fechamento_exige_todos_os_parametros_registrados() -> None:
    m = montar()
    m.servico.garantir(REF, correlacao="c-1")
    revisoes = todos_mantidos(m)
    with pytest.raises(ErroPdca) as erro:
        m.servico.registrar(
            ID,
            responsavel=ADMIN,
            data_referencia=REF,
            correlacao="c-2",
            revisoes=revisoes[2:],
            fechar=True,
        )
    assert erro.value.violacoes == tuple((r.nome, "parametro_sem_revisao") for r in revisoes[:2])
    c = m.servico.obter(ID)
    assert not c.fechado and all(p.decisao is None for p in c.parametros)


def test_fechamento_com_todos_mantidos() -> None:
    m = montar()
    m.servico.garantir(REF, correlacao="c-1")
    c = m.servico.registrar(
        ID,
        responsavel=ADMIN,
        data_referencia=date(2018, 10, 20),
        correlacao="c-2",
        decisoes={"plan": "p", "do": "d", "check": "c", "act": "a"},
        revisoes=todos_mantidos(m),
        fechar=True,
    )
    assert c.fechado and c.fechado_em == date(2018, 10, 20) and c.responsavel == ADMIN
    assert c.versoes_aprovadas == ()
    assert m.viva.vigente().versao == 1


def test_alteracao_so_fecha_depois_de_aplicada_e_registra_a_versao_aprovada() -> None:
    """7.8 e 22.5: o novo valor vira Versao_Configuracao pelo Administrador, com data e
    responsável. O fechamento confere e guarda em que versão o valor passou a valer."""
    m = montar()
    m.servico.garantir(REF, correlacao="c-1")
    revisoes = [
        PedidoRevisao(p.nome, "alterado", 0.7) if p.nome == LIMIAR else p for p in todos_mantidos(m)
    ]
    m.servico.registrar(
        ID, responsavel=ADMIN, data_referencia=REF, correlacao="c", revisoes=revisoes
    )
    with pytest.raises(ErroPdca) as erro:
        m.servico.registrar(ID, responsavel=ADMIN, data_referencia=REF, correlacao="c", fechar=True)
    assert erro.value.violacoes == ((LIMIAR, "alteracao_nao_aplicada"),)
    assert m.viva.vigente().versao == 1

    versao = aplicar_valor(m.viva, LIMIAR, 0.7)
    aplicar_valor(m.viva, "amigao.confianca.n_alta", 30)  # mesmo valor: não cria versão
    aplicar_valor(m.viva, "reviews_alertas.limites.max_frases", 4)
    c = m.servico.registrar(ID, responsavel=ADMIN, data_referencia=REF, correlacao="c", fechar=True)
    assert c.fechado and c.versoes_aprovadas == (versao,) == (2,)
    linha = m.viva.versoes.historico("mercado")[0].versao
    assert (linha.versao, linha.responsavel) == (2, ADMIN)


def test_versao_aprovada_e_a_primeira_em_que_o_valor_ficou_valendo() -> None:
    m = montar()
    m.servico.garantir(REF, correlacao="c-1")
    aplicar_valor(m.viva, "amigao.confianca.n_media", 12)  # versão 2, outro parâmetro
    v3 = aplicar_valor(m.viva, LIMIAR, 0.7)
    aplicar_valor(m.viva, "amigao.confianca.n_media", 10)  # versão 4, volta ao original
    aplicar_valor(m.viva, "amigao.confianca.n_media", 11)  # versões 5 e 6: o limiar segue 0,7
    aplicar_valor(m.viva, "amigao.confianca.n_media", 10)
    revisoes = [
        PedidoRevisao(p.nome, "alterado", 0.7) if p.nome == LIMIAR else p for p in todos_mantidos(m)
    ]
    c = m.servico.registrar(
        ID, responsavel=ADMIN, data_referencia=REF, correlacao="c", revisoes=revisoes, fechar=True
    )
    assert c.versoes_aprovadas == (v3,) == (3,)


def test_mantido_que_mudou_na_configuracao_nao_fecha() -> None:
    m = montar()
    m.servico.garantir(REF, correlacao="c-1")
    aplicar_valor(m.viva, PROPORCAO, 0.2)
    with pytest.raises(ErroPdca) as erro:
        m.servico.registrar(
            ID,
            responsavel=ADMIN,
            data_referencia=REF,
            correlacao="c",
            revisoes=todos_mantidos(m),
            fechar=True,
        )
    assert erro.value.violacoes == ((PROPORCAO, "mantido_divergente"),)
    assert not m.servico.obter(ID).fechado


def test_checkpoint_fechado_nao_aceita_registro() -> None:
    m = montar()
    m.servico.garantir(REF, correlacao="c-1")
    fechado = m.servico.registrar(
        ID,
        responsavel=ADMIN,
        data_referencia=REF,
        correlacao="c",
        revisoes=todos_mantidos(m),
        fechar=True,
    )
    with pytest.raises(ErroPdca) as erro:
        m.servico.registrar(
            ID, responsavel="outro", data_referencia=REF, correlacao="c", decisoes={"act": "x"}
        )
    assert erro.value.violacoes == (("checkpoint_id", "checkpoint_fechado"),)
    assert m.servico.obter(ID) == fechado


# --------------------------------------------------------------------------- log (22.1, 22.5)


def test_log_registra_abertura_revisao_e_fechamento_com_versao_e_responsavel() -> None:
    m = montar()
    m.servico.garantir(REF, correlacao="c-1")
    m.servico.registrar(
        ID,
        responsavel=ADMIN,
        data_referencia=REF,
        correlacao="c-2",
        decisoes={"act": "Manter tudo."},
        revisoes=todos_mantidos(m),
        fechar=True,
    )
    eventos = {e.evento: e for e in m.repo_log.consultar()}
    assert eventos[EVENTO_ABERTO].detalhes["checkpoint_id"] == ID
    assert eventos[EVENTO_ABERTO].versao_config == 1
    revisao = eventos[EVENTO_REVISAO]
    assert revisao.detalhes["ator"] == ADMIN and revisao.correlacao == "c-2"
    assert len(revisao.decisao_humana) == len(PARAMETROS_CALIBRAVEIS)
    fechado = eventos[EVENTO_FECHADO]
    assert fechado.decisao_humana == "fechar"
    assert fechado.detalhes["mantidos"] == len(PARAMETROS_CALIBRAVEIS)
    assert fechado.detalhes["alterados"] == 0
    for e in m.repo_log.consultar():
        assert categorias_de_pii(repr(e)) == []


# --------------------------------------------------------------------------- valores e retrato


def test_valores_iguais_nao_confunde_booleano_com_numero() -> None:
    assert valores_iguais(20, 20.0)
    assert not valores_iguais(True, 1)
    assert not valores_iguais(0, False)
    assert valores_iguais([4000, 12837], (4000, 12837))
    assert not valores_iguais([1], [1, 2])
    assert valores_iguais(None, None) and not valores_iguais(None, 0)


def _s3(dia: str, **resultado: object) -> EntradaLog:
    return EntradaLog(
        id=1,
        ts=datetime(2018, 9, 10, tzinfo=UTC),
        correlacao="c",
        evento=EVENTO_RANKING_S3,
        agente="mercado",
        detalhes={"seller_id": "a" * 32, "data_referencia": dia},
        resultado=resultado,
    )


def test_resumo_do_vies_de_concentracao_so_conta_o_mes_e_nao_cita_seller() -> None:
    """23.2 e D-M5: a revisão mensal do viés vem das execuções do S3 do mês."""
    entradas = [
        _s3(
            "2018-09-03",
            substituicoes=1,
            omitidas_por_corte=2,
            total_baixas_top5=1,
            total_baixas_universo=4,
            exposicao_atendida=True,
            limiar_concentracao=0.675,
        ),
        _s3(
            "2018-09-20",
            substituicoes=0,
            omitidas_por_corte=0,
            total_baixas_top5=0,
            total_baixas_universo=3,
            exposicao_atendida=False,
            limiar_concentracao=0.7,
        ),
        _s3("2018-10-01", substituicoes=5, total_baixas_universo=9, limiar_concentracao=0.5),
        EntradaLog(id=2, ts=datetime(2018, 9, 1, tzinfo=UTC), correlacao="c", evento="outro"),
    ]
    resumo = resumo_vies_concentracao(entradas, MES)
    assert resumo == {
        "execucoes_s3": 2,
        "execucoes_com_substituicao": 1,
        "execucoes_sem_exposicao_minima": 1,
        "substituicoes": 1,
        "omitidas_por_corte": 2,
        "total_baixas_top5": 1,
        "total_baixas_universo": 7,
        "limiares_concentracao": [0.675, 0.7],
    }
    assert "a" * 32 not in repr(resumo)


class ArmazemEmLista:
    def __init__(self) -> None:
        self.linhas: dict[str, LinhaPdca] = {}

    def listar(self) -> list[LinhaPdca]:
        return list(self.linhas.values())

    def gravar(self, linha: LinhaPdca) -> None:
        self.linhas[linha[0]] = linha


def test_repositorio_sql_ida_e_volta_preserva_o_checkpoint() -> None:
    repo = RepositorioPdcaSql(ArmazemEmLista())
    c = Checkpoint(
        id=ID,
        mes="2018-09",
        data_referencia=REF,
        versao_config=3,
        retrato={"periodo": "2018-09", "itens": [1, 2]},
        parametros=(
            RevisaoParametro(LIMIAR, 0.675, "alterado", 0.7, ADMIN, REF),
            RevisaoParametro("amigao.parametros_amigao.faixas_cubagem", [4000, 12837]),
            RevisaoParametro(IA, True, "mantido", None, ADMIN, REF),
        ),
        decisoes={"plan": "p", "do": None, "check": None, "act": None},
        versoes_aprovadas=(4,),
        fechado=True,
        responsavel=ADMIN,
        fechado_em=date(2018, 10, 20),
    )
    repo.gravar(c)
    assert repo.obter(ID) == c
    assert repo.obter("pdca-2018-08") is None
    assert repo.listar() == [c]
