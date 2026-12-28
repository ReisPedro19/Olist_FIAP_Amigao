"""Cadeia_Fallback, retentativas, timeouts e Texto_Padrao (Req 33.2, 33.3, 33.7, 33.9, 35.4)."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from olist.llm.adaptador import (
    ErroLimiteTaxa,
    ErroProvedor,
    ErroTimeout,
    PerfilLLM,
    RequisicaoAdaptador,
    RespostaNormalizada,
)
from olist.llm.cofre import CofreAmbiente
from olist.llm.fallback import (
    DESTINO_TEXTO_PADRAO,
    EVENTO_DEGRADACAO,
    EVENTO_FALLBACK,
    EVENTO_SAIDA_DESCARTADA,
    MOTIVO_CADEIA_VAZIA,
    MOTIVO_ERRO,
    MOTIVO_INDISPONIVEL,
    MOTIVO_LIMITE_TAXA,
    MOTIVO_ORCAMENTO,
    MOTIVO_SAIDA_INVALIDA,
    MOTIVO_TEMPO_ESGOTADO,
    MOTIVO_TIMEOUT,
    ORIGEM_NENHUMA,
    ElementoCadeia,
    EventoLLM,
    ExecutorCadeia,
    ParametrosCadeia,
    montar_cadeia,
)
from olist.llm.guardrails import FalhaGuardrail, ResultadoValidacao
from tests.relogio import DATA_REFERENCIA_PADRAO

PADRAO = "Os números foram calculados. Este resumo é um texto padrão, sem IA."


class RelogioFalso:
    """Relógio monotônico em segundos e espera que só avança o relógio."""

    def __init__(self) -> None:
        self.t = 0.0
        self.esperas: list[float] = []

    def __call__(self) -> float:
        return self.t

    def esperar(self, s: float) -> None:
        self.esperas.append(s)
        self.t += s


class Registro:
    def __init__(self) -> None:
        self.eventos: list[EventoLLM] = []

    def anexar(self, evento: EventoLLM) -> None:
        self.eventos.append(evento)


Passo = str | Exception


class Roteiro:
    """Adaptador que segue um roteiro: texto (sucesso), exceção ou ``(texto, ms)``."""

    def __init__(self, relogio: RelogioFalso, *passos: Passo | tuple[Passo, int]) -> None:
        self.relogio = relogio
        self.passos = list(passos)
        self.chamadas: list[RequisicaoAdaptador] = []

    def chamar(self, perfil: PerfilLLM, req: RequisicaoAdaptador) -> RespostaNormalizada:
        self.chamadas.append(req)
        passo = self.passos.pop(0)
        ms = 0
        if isinstance(passo, tuple):
            passo, ms = passo
        self.relogio.t += ms / 1000
        if isinstance(passo, Exception):
            raise passo
        return RespostaNormalizada(passo, "stop", 10, 5, perfil.id, ms)


def _perfil(pid: str, local: bool = True, segredo: str | None = None) -> PerfilLLM:
    return PerfilLLM(id=pid, provedor=pid, local=local, segredo_ref=segredo)


def _req(timeout_ms: int = 1500) -> RequisicaoAdaptador:
    return RequisicaoAdaptador(
        subagente_id="explicador_amigao",
        tarefa="explicar",
        prompt_sistema="",
        prompt_usuario="PROMPT-SECRETO",
        entrada="{}",
        data_referencia=DATA_REFERENCIA_PADRAO,
        temperatura=0.2,
        max_tokens=400,
        timeout_ms=timeout_ms,
    )


def _exec(
    relogio: RelogioFalso, registro: Registro | None = None
) -> tuple[ExecutorCadeia, Registro]:
    reg = registro or Registro()
    return ExecutorCadeia(reg, relogio=relogio, esperar=relogio.esperar), reg


def _elementos(*pares: tuple[str, Roteiro]) -> list[ElementoCadeia]:
    return [ElementoCadeia(_perfil(pid), ad) for pid, ad in pares]


def _somente(*aceitos: str) -> Callable[[RespostaNormalizada], ResultadoValidacao]:
    def validar(r: RespostaNormalizada) -> ResultadoValidacao:
        if r.texto in aceitos:
            return ResultadoValidacao(True, saida=r.texto)
        return ResultadoValidacao(False, (FalhaGuardrail("pii", "texto", "e-mail"),))

    return validar


def test_primeiro_perfil_ok_nao_registra_evento() -> None:
    rel = RelogioFalso()
    ex, reg = _exec(rel)
    a = Roteiro(rel, "ok")
    r = ex.executar(_elementos(("a", a)), _req(), ParametrosCadeia(), PADRAO)
    assert (r.texto, r.degradado, r.fallback, r.perfil_usado) == ("ok", False, False, "a")
    assert reg.eventos == []


def test_retentativa_no_mesmo_perfil_antes_do_fallback() -> None:
    rel = RelogioFalso()
    ex, reg = _exec(rel)
    a = Roteiro(rel, ErroProvedor("erro"), "ok")
    b = Roteiro(rel)
    r = ex.executar(
        _elementos(("a", a), ("b", b)), _req(), ParametrosCadeia(retentativas=1), PADRAO
    )
    assert r.perfil_usado == "a" and not r.fallback
    assert len(a.chamadas) == 2 and b.chamadas == []
    assert [t.sucesso for t in r.tentativas] == [False, True]
    assert reg.eventos == []


def test_retentativas_esgotadas_vao_ao_proximo_perfil_e_registram_o_fallback() -> None:
    rel = RelogioFalso()
    ex, reg = _exec(rel)
    a = Roteiro(rel, ErroLimiteTaxa(), ErroLimiteTaxa())
    b = Roteiro(rel, "do b")
    r = ex.executar(
        _elementos(("a", a), ("b", b)),
        _req(),
        ParametrosCadeia(retentativas=1),
        PADRAO,
        agente="amigao",
        correlacao="c-1",
    )
    assert (r.texto, r.perfil_usado, r.fallback, r.degradado) == ("do b", "b", True, False)
    assert len(a.chamadas) == 2
    (ev,) = reg.eventos
    assert ev == EventoLLM(
        EVENTO_FALLBACK,
        "amigao",
        "explicador_amigao",
        "c-1",
        {"origem": "a", "destino": "b", "motivo": MOTIVO_LIMITE_TAXA},
    )


@pytest.mark.parametrize(
    ("erro", "motivo"),
    [
        (ErroProvedor("erro"), MOTIVO_ERRO),
        (ErroTimeout(), MOTIVO_TIMEOUT),
        (ErroLimiteTaxa(), MOTIVO_LIMITE_TAXA),
        (RuntimeError("segredo sk-123 no texto"), MOTIVO_ERRO),
    ],
)
def test_motivo_de_cada_falha_vai_ao_evento_sem_texto_da_excecao(
    erro: Exception, motivo: str
) -> None:
    rel = RelogioFalso()
    ex, reg = _exec(rel)
    a = Roteiro(rel, erro)
    b = Roteiro(rel, "ok")
    ex.executar(_elementos(("a", a), ("b", b)), _req(), ParametrosCadeia(retentativas=0), PADRAO)
    assert reg.eventos[0].detalhes["motivo"] == motivo
    assert "sk-123" not in repr(reg.eventos)


def test_cadeia_esgotada_devolve_texto_padrao_e_registra_degradacao() -> None:
    rel = RelogioFalso()
    ex, reg = _exec(rel)
    a = Roteiro(rel, ErroProvedor("erro"))
    b = Roteiro(rel, ErroTimeout())
    r = ex.executar(
        _elementos(("a", a), ("b", b)), _req(), ParametrosCadeia(retentativas=0), PADRAO
    )
    assert r.degradado and r.texto == PADRAO and r.texto_padrao
    assert r.perfil_usado is None and r.resposta is None
    assert r.motivo_degradacao == MOTIVO_TIMEOUT
    assert [e.evento for e in reg.eventos] == [EVENTO_FALLBACK, EVENTO_DEGRADACAO]
    assert reg.eventos[1].detalhes == {
        "origem": "b",
        "destino": DESTINO_TEXTO_PADRAO,
        "motivo": MOTIVO_TIMEOUT,
    }


def test_saida_invalida_vai_ao_proximo_perfil_sem_retentativa() -> None:
    rel = RelogioFalso()
    ex, reg = _exec(rel)
    a = Roteiro(rel, "contato a@b.com", "nunca chamado")
    b = Roteiro(rel, "limpo")
    r = ex.executar(
        _elementos(("a", a), ("b", b)),
        _req(),
        ParametrosCadeia(retentativas=3),
        PADRAO,
        validar=_somente("limpo"),
    )
    assert r.perfil_usado == "b" and len(a.chamadas) == 1
    (fallback,) = [e for e in reg.eventos if e.evento == EVENTO_FALLBACK]
    assert fallback.detalhes == {
        "origem": "a",
        "destino": "b",
        "motivo": MOTIVO_SAIDA_INVALIDA,
        "regras": ["pii"],
    }
    assert "a@b.com" not in repr(reg.eventos)


def test_todas_as_saidas_invalidas_degradam_com_motivo_saida_invalida() -> None:
    rel = RelogioFalso()
    ex, _ = _exec(rel)
    a = Roteiro(rel, "ruim")
    r = ex.executar(
        _elementos(("a", a)), _req(), ParametrosCadeia(), PADRAO, validar=_somente("bom")
    )
    assert r.degradado and r.motivo_degradacao == MOTIVO_SAIDA_INVALIDA


def test_motivo_termino_filtro_descarta_a_saida_mesmo_com_validador_aceitando() -> None:
    rel = RelogioFalso()
    ex, _ = _exec(rel)

    class Filtrado:
        def chamar(self, perfil: PerfilLLM, req: RequisicaoAdaptador) -> RespostaNormalizada:
            return RespostaNormalizada("texto", "filtro", 1, 1, perfil.id, 1)

    r = ex.executar([ElementoCadeia(_perfil("a"), Filtrado())], _req(), ParametrosCadeia(), PADRAO)
    assert r.degradado and r.motivo_degradacao == MOTIVO_SAIDA_INVALIDA


def test_motivo_termino_erro_conta_como_falha_com_retentativa() -> None:
    rel = RelogioFalso()
    ex, _ = _exec(rel)
    chamadas: list[int] = []

    class ComErro:
        def chamar(self, perfil: PerfilLLM, req: RequisicaoAdaptador) -> RespostaNormalizada:
            chamadas.append(1)
            return RespostaNormalizada("", "erro", 0, 0, perfil.id, 1)

    r = ex.executar(
        [ElementoCadeia(_perfil("a"), ComErro())],
        _req(),
        ParametrosCadeia(retentativas=2),
        PADRAO,
    )
    assert len(chamadas) == 3 and r.motivo_degradacao == MOTIVO_ERRO


def test_timeout_por_tentativa_e_repassado_ao_adaptador() -> None:
    rel = RelogioFalso()
    ex, _ = _exec(rel)
    a = Roteiro(rel, "ok")
    ex.executar(
        _elementos(("a", a)),
        _req(9999),
        ParametrosCadeia(timeout_ms=700, timeout_total_ms=900),
        PADRAO,
    )
    assert a.chamadas[0].timeout_ms == 700


def test_timeout_total_limita_a_soma_das_tentativas() -> None:
    rel = RelogioFalso()
    ex, reg = _exec(rel)
    a = Roteiro(rel, (ErroTimeout(), 1000), (ErroTimeout(), 1000), "não chega")
    b = Roteiro(rel, "não chega")
    r = ex.executar(
        _elementos(("a", a), ("b", b)),
        _req(),
        ParametrosCadeia(retentativas=5, timeout_ms=1000, timeout_total_ms=2000),
        PADRAO,
    )
    assert r.degradado and r.motivo_degradacao == MOTIVO_TEMPO_ESGOTADO
    assert r.tempo_total_ms <= 2000
    assert len(a.chamadas) == 2 and b.chamadas == []
    assert [e.evento for e in reg.eventos] == [EVENTO_DEGRADACAO]
    assert reg.eventos[0].detalhes["origem"] == "a"


def test_ultima_tentativa_recebe_so_o_tempo_restante() -> None:
    rel = RelogioFalso()
    ex, _ = _exec(rel)
    a = Roteiro(rel, (ErroProvedor("erro"), 800), "ok")
    ex.executar(
        _elementos(("a", a)),
        _req(),
        ParametrosCadeia(retentativas=1, timeout_ms=1500, timeout_total_ms=2000),
        PADRAO,
    )
    assert [c.timeout_ms for c in a.chamadas] == [1500, 1200]


def test_resposta_mais_lenta_que_o_timeout_conta_como_timeout() -> None:
    rel = RelogioFalso()
    ex, reg = _exec(rel)
    a = Roteiro(rel, ("lenta", 900))
    b = Roteiro(rel, "ok")
    r = ex.executar(
        _elementos(("a", a), ("b", b)),
        _req(),
        ParametrosCadeia(retentativas=0, timeout_ms=500, timeout_total_ms=2000),
        PADRAO,
    )
    assert r.perfil_usado == "b"
    assert reg.eventos[0].detalhes["motivo"] == MOTIVO_TIMEOUT


def test_timeout_sem_duracao_informada_consome_o_timeout_da_tentativa() -> None:
    rel = RelogioFalso()
    ex, _ = _exec(rel)
    a = Roteiro(rel, ErroTimeout(), ErroTimeout(), ErroTimeout())
    r = ex.executar(
        _elementos(("a", a)),
        _req(),
        ParametrosCadeia(retentativas=10, timeout_ms=600, timeout_total_ms=1500),
        PADRAO,
    )
    assert r.degradado and r.tempo_total_ms == 1500 and len(a.chamadas) == 3
    assert [c.timeout_ms for c in a.chamadas] == [600, 600, 300]


def test_espera_entre_retentativas_usa_a_funcao_injetada_e_entra_no_tempo_total() -> None:
    rel = RelogioFalso()
    ex, _ = _exec(rel)
    a = Roteiro(rel, ErroProvedor("erro"), ErroProvedor("erro"), "ok")
    r = ex.executar(
        _elementos(("a", a)),
        _req(),
        ParametrosCadeia(retentativas=2, timeout_total_ms=2000, espera_retentativa_ms=250),
        PADRAO,
    )
    assert rel.esperas == [0.25, 0.25]
    assert r.tempo_total_ms == 500 and not r.degradado


def test_sem_espera_configurada_nao_chama_esperar() -> None:
    rel = RelogioFalso()
    ex, _ = _exec(rel)
    a = Roteiro(rel, ErroProvedor("erro"), "ok")
    ex.executar(_elementos(("a", a)), _req(), ParametrosCadeia(), PADRAO)
    assert rel.esperas == []


def test_cadeia_vazia_degrada() -> None:
    rel = RelogioFalso()
    ex, reg = _exec(rel)
    r = ex.executar([], _req(), ParametrosCadeia(), PADRAO)
    assert r.degradado and r.motivo_degradacao == MOTIVO_CADEIA_VAZIA
    assert reg.eventos[0].detalhes["origem"] == ORIGEM_NENHUMA


def test_perfil_indisponivel_nao_e_chamado_e_a_cadeia_segue() -> None:
    rel = RelogioFalso()
    ex, reg = _exec(rel)
    a = Roteiro(rel, "não deve rodar")
    b = Roteiro(rel, "ok")
    cadeia = [ElementoCadeia(_perfil("a"), a, disponivel=False), *_elementos(("b", b))]
    r = ex.executar(cadeia, _req(), ParametrosCadeia(), PADRAO)
    assert r.perfil_usado == "b" and r.fallback and a.chamadas == []
    assert reg.eventos[0].detalhes["motivo"] == MOTIVO_INDISPONIVEL


def test_degradar_sem_chamada_registra_origem_destino_e_motivo() -> None:
    rel = RelogioFalso()
    ex, reg = _exec(rel)
    r = ex.degradar(MOTIVO_ORCAMENTO, PADRAO, origem="a", agente="amigao")
    assert r.degradado and r.texto == PADRAO and r.tempo_total_ms == 0
    assert reg.eventos[0].detalhes == {
        "origem": "a",
        "destino": DESTINO_TEXTO_PADRAO,
        "motivo": MOTIVO_ORCAMENTO,
    }
    assert reg.eventos[0].agente == "amigao"


def test_executor_sem_registro_nao_falha() -> None:
    rel = RelogioFalso()
    ex = ExecutorCadeia(relogio=rel, esperar=rel.esperar)
    r = ex.executar([], _req(), ParametrosCadeia(), PADRAO)
    assert r.degradado and len(r.eventos) == 1


def test_resultado_guarda_tentativas_sem_texto_de_prompt() -> None:
    rel = RelogioFalso()
    ex, reg = _exec(rel)
    a = Roteiro(rel, ErroProvedor("erro"))
    r = ex.executar(_elementos(("a", a)), _req(), ParametrosCadeia(retentativas=0), PADRAO)
    assert "PROMPT-SECRETO" not in repr(r) + repr(reg.eventos)


def test_parametros_de_valores_leem_o_bloco_llm() -> None:
    p = ParametrosCadeia.de_valores(
        {"llm": {"retentativas": 2, "timeout_ms": 800, "timeout_total_ms": 1900}}
    )
    assert (p.retentativas, p.timeout_ms, p.timeout_total_ms) == (2, 800, 1900)
    assert ParametrosCadeia.de_valores({}) == ParametrosCadeia()


@pytest.mark.parametrize("kw", [{"retentativas": -1}, {"timeout_ms": 0}, {"timeout_total_ms": 0}])
def test_parametros_invalidos_sao_recusados(kw: dict[str, int]) -> None:
    with pytest.raises(ValueError):
        ParametrosCadeia(**kw)


def test_montar_cadeia_ordem_sem_repeticao_e_disponibilidade() -> None:
    perfis = {
        "loc": _perfil("loc"),
        "nuvem": _perfil("nuvem", local=False, segredo="OLIST_LLM_CHAVE_NUVEM"),
        "outro": _perfil("outro"),
    }
    rel = RelogioFalso()
    adaptadores = {"loc": Roteiro(rel), "nuvem": Roteiro(rel)}
    cadeia = montar_cadeia("loc", ["nuvem", "loc", "outro"], perfis, adaptadores, CofreAmbiente({}))
    assert [(e.perfil.id, e.disponivel) for e in cadeia] == [
        ("loc", True),
        ("nuvem", False),  # segredo ausente
        ("outro", False),  # sem adaptador
    ]
    com_chave = montar_cadeia(
        "loc", ["nuvem"], perfis, adaptadores, CofreAmbiente({"OLIST_LLM_CHAVE_NUVEM": "valor-x"})
    )
    assert [e.disponivel for e in com_chave] == [True, True]


def test_montar_cadeia_somente_locais_filtra_perfil_externo() -> None:
    perfis = {"loc": _perfil("loc"), "nuvem": _perfil("nuvem", local=False)}
    rel = RelogioFalso()
    adaptadores = {"loc": Roteiro(rel), "nuvem": Roteiro(rel)}
    cadeia = montar_cadeia(
        "loc", ["nuvem"], perfis, adaptadores, CofreAmbiente({}), somente_locais=True
    )
    assert [e.perfil.id for e in cadeia] == ["loc"]


# Feature: olist-ai-agents-marketplace, Property 39: Cadeia_Fallback e degradação graciosa
@settings(max_examples=100, deadline=None)
@given(
    passos=st.lists(
        st.lists(
            st.tuples(
                st.sampled_from(["erro", "timeout", "limite", "ok", "lixo"]), st.integers(0, 900)
            ),
            min_size=1,
            max_size=4,
        ),
        min_size=1,
        max_size=3,
    ),
    retentativas=st.integers(0, 3),
    total=st.integers(100, 3000),
)
def test_propriedade_tempo_total_limitado_e_resultado_sempre_definido(
    passos: list[list[tuple[str, int]]], retentativas: int, total: int
) -> None:
    rel = RelogioFalso()
    ex, reg = _exec(rel)
    cadeia = []
    for i, lista in enumerate(passos):
        seq: list[Passo | tuple[Passo, int]] = []
        for tipo, ms in lista * (retentativas + 1):
            if tipo == "erro":
                seq.append((ErroProvedor("erro"), ms))
            elif tipo == "timeout":
                seq.append((ErroTimeout(), ms))
            elif tipo == "limite":
                seq.append((ErroLimiteTaxa(), ms))
            else:
                seq.append((tipo, ms))
        cadeia.append(ElementoCadeia(_perfil(f"p{i}"), Roteiro(rel, *seq)))
    p = ParametrosCadeia(retentativas=retentativas, timeout_ms=900, timeout_total_ms=total)
    r = ex.executar(cadeia, _req(), p, PADRAO, validar=_somente("ok"))
    assert r.tempo_total_ms <= total
    assert all(t.duracao_ms <= 900 for t in r.tentativas)
    assert r.degradado == (r.resposta is None)
    if r.degradado:
        assert r.texto == PADRAO and reg.eventos[-1].evento == EVENTO_DEGRADACAO
    else:
        assert r.texto == "ok"
    for ev in reg.eventos:
        if ev.evento == EVENTO_SAIDA_DESCARTADA:
            continue
        assert {"origem", "destino", "motivo"} <= set(ev.detalhes)


def test_achado_24_excecao_do_validador_vira_saida_invalida_e_segue_a_cadeia() -> None:
    rel = RelogioFalso()
    ex, reg = _exec(rel)
    a = Roteiro(rel, "texto a")
    b = Roteiro(rel, "limpo")

    def validar(r: RespostaNormalizada) -> ResultadoValidacao:
        if r.texto == "texto a":
            raise RuntimeError("falha com texto a@b.com")
        return ResultadoValidacao(True, saida=r.texto)

    r = ex.executar(
        _elementos(("a", a), ("b", b)),
        _req(),
        ParametrosCadeia(retentativas=0),
        PADRAO,
        validar=validar,
    )
    assert not r.degradado and r.texto == "limpo"
    assert "a@b.com" not in repr(reg.eventos)
