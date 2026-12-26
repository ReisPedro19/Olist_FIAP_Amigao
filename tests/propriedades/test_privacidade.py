"""Properties 2, 3, 4 e 65: privacidade (tarefa 11.3).

Requisitos: 2.3, 11.1, 11.2, 11.8, 11.9, 11.10, 11.11, 11.12, 21.2, 21.7, 35.1, 39.6, 47.3, 47.4,
47.5 e 47.11. Tudo roda em Modo_Simulado ou com adaptadores falsos: sem rede, sem credenciais, com
relógio injetado e Data_Referencia sorteada (nada lê a data atual). O profile do Hypothesis
(``ci`` ou ``padrao``) garante ao menos 100 exemplos por propriedade.

**Property 2.** O payload é o que o Gateway_LLM entrega ao adaptador (instrução de sistema, prompt
do usuário, entrada canônica e contexto) e a própria ``RequisicaoLLM``. Os valores proibidos são os
que o gerador plantou: identificadores, CEP e cidade do cliente, e o PII sintético inserido nos
textos (e-mail, telefone, CPF, nome, endereço). O oráculo procura cada valor com fronteira de
palavra, sem caixa e sem acento, e não reutiliza o código do Mascarador. Os fluxos são Reviews S3,
Reviews S6 (``dado_sensivel`` pela configuração do repositório, com a cadeia sorteada) e a
mensagem do Chat_Agente (Req 39.6). O Chat_Agente ainda não existe no código: o teste exercita o
Mascarador e o Gateway com a mensagem como ``textos_terceiros`` e a integração com o Chat entra
quando a tarefa de chat existir.

**Limite conhecido (risco residual do Mascarador_PII).** Nomes de pessoa são detectados por listas
e regras de capitalização, sem NLP. Um nome raro, fora da lista e sem pista de apresentação,
saudação ou assinatura, pode passar. Os geradores só produzem nomes da lista suportada
(``tests/geradores/privacidade.py``). A propriedade não foi enfraquecida para esconder o limite,
que continua aberto no PDCA da lista.

**Property 3.** A fórmula também existe em ``dados.pseudonimo``. A equivalência entre as duas está
em ``tests/agentes/test_pseudonimo.py`` e não se repete aqui.

**Property 65.** Roda o expurgo (``dados.retencao.executar_expurgo``) e a eliminação pela rota
``POST /v1/admin/titulares/{cliente_pseudo}/eliminacao`` sobre DuckDB em memória e Log_Estruturado
em memória. O oráculo do expurgo é a regra do design (vence quem tem data anterior a
``Data_Referencia - retencao_dias``), aplicada ao estado lido antes da operação.
"""

from __future__ import annotations

import copy
import dataclasses
import functools
import json
import re
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml
from hypothesis import example, given
from hypothesis import strategies as st

from olist.agentes.comum.mascarador_pii import (
    CAMPO_PSEUDONIMO,
    CAMPOS_PII_CLIENTE,
    CAMPOS_TEXTO_AVALIACAO,
    MASCARA,
    mascarar_registro_cliente,
    mascarar_texto,
)
from olist.agentes.comum.pseudonimo import PADRAO, VARIAVEL_CHAVE, pseudonimo
from olist.api import app as modulo_app
from olist.api.app import criar_app
from olist.dados.retencao import (
    ResultadoEliminacao,
    TabelaLog,
    eliminar_titular,
    executar_expurgo,
    hash_bloqueio,
    tabelas_duckdb,
)
from olist.llm.cofre import CofreAmbiente
from olist.llm.gateway import ConfigLLM, GatewayLLM, RequisicaoLLM
from olist.llm.guardrails import categorias_de_pii
from olist.observabilidade.log_estruturado import (
    EntradaLog,
    LogEstruturado,
    ManutencaoLogEmMemoria,
    RepositorioLogEmMemoria,
)
from tests.api.cliente_asgi import ClienteAsgi
from tests.dados.estado_util import CHAVE_ID, abrir, inserir_caso, inserir_grupo, inserir_mensagem
from tests.geradores.datas import datas_referencia
from tests.geradores.falsos_llm import AdaptadorFixo, FonteIdFixa, perfil_doc
from tests.geradores.privacidade import (
    COFRE_DE_TESTE,
    TABELAS_DE_RETENCAO,
    TABELAS_DO_BANCO,
    AvaliacaoGerada,
    CenarioDeRetencao,
    RegistroDeRetencao,
    Trecho,
    avaliacoes_com_pii,
    avaliacoes_com_texto_vazio,
    cenarios_de_retencao,
    ids_hex32,
    instante_do_registro,
    textos_de_chat,
)

RAIZ = Path(__file__).resolve().parents[2]

# ==============================================================================================
# Property 2: Nenhuma PII chega ao Gateway_LLM
# ==============================================================================================

#: Perfis do cenário: um simulado e um ollama (locais) e um openai (externo).
_PERFIS: dict[str, dict[str, Any]] = {
    "simulado-padrao": perfil_doc("simulado-padrao", "simulado", local=True),
    "ollama-local": perfil_doc("ollama-local", "ollama", local=True),
    "openai-gpt": perfil_doc("openai-gpt", "openai", local=False, segredo_ref="OPENAI_API_KEY"),
}
_FLUXOS = {
    "reviews_s3": ("classificador", "classificar"),
    "reviews_s6": ("redator_review", "redigir"),
    "chat": ("agente_chat", "resumir"),
}


def _config_do_fluxo(fluxo: str, ativo: str, fallback: list[str]) -> ConfigLLM:
    """Configuração efetiva do fluxo, lida do repositório (``config/``)."""
    global_ = yaml.safe_load((RAIZ / "config" / "global.yaml").read_text(encoding="utf-8"))
    llm = {**global_["llm"], "perfil": ativo, "fallback": fallback}
    if fluxo.startswith("reviews"):
        agente = yaml.safe_load(
            (RAIZ / "config" / "agentes" / "reviews_alertas.yaml").read_text(encoding="utf-8")
        )
        llm = {**llm, **agente["llm"]}
    return ConfigLLM.de_valores({**global_, "llm": llm}, _PERFIS)


def _plano(texto: str) -> str:
    """Minúsculas e sem acento, para comparar sem depender da grafia."""
    decomposto = unicodedata.normalize("NFD", unicodedata.normalize("NFKC", texto))
    return "".join(c for c in decomposto if unicodedata.category(c) != "Mn").lower()


def _aparece(payload: str, valor: str) -> bool:
    """O valor aparece no payload como palavra inteira (sem caixa e sem acento)?"""
    alvo = _plano(valor).strip()
    if not alvo:
        return False
    return re.search(rf"(?<![a-z0-9]){re.escape(alvo)}(?![a-z0-9])", _plano(payload)) is not None


def _sem_identificadores_preservados(texto: str, preservar: tuple[str, ...]) -> str:
    """Tira do texto o ``order_id`` preservado e o ``cliente_pseudo``, que não são PII."""
    sem_pseudonimo = re.sub(r"cp1_[0-9a-f]{32}", " ", texto)
    for identificador in preservar:
        sem_pseudonimo = re.sub(re.escape(identificador), " ", sem_pseudonimo, flags=re.I)
    return sem_pseudonimo


def _payload_da_requisicao(req: RequisicaoLLM) -> str:
    return json.dumps(
        {"contexto": req.contexto, "textos": req.textos_terceiros},
        ensure_ascii=False,
        default=str,
    )


def _payloads_dos_adaptadores(adaptadores: dict[str, AdaptadorFixo]) -> list[str]:
    saida: list[str] = []
    for adaptador in adaptadores.values():
        for _, chamada in adaptador.chamadas:
            saida.append(
                "\n".join(
                    (
                        chamada.prompt_sistema,
                        chamada.prompt_usuario,
                        chamada.entrada,
                        json.dumps(chamada.contexto, ensure_ascii=False, default=str),
                    )
                )
            )
    return saida


def _montar_requisicao_de_avaliacao(
    av: AvaliacaoGerada, subagente: str, tarefa: str, data: date
) -> RequisicaoLLM:
    """O que o Reviews S3 e S6 monta: registro mascarado e textos mascarados em bloco de dado."""
    mascarado = mascarar_registro_cliente(
        av.registro, cliente_pseudo=av.cliente_pseudo, preservar=av.preservar
    )
    textos = {c: mascarado[c] for c in CAMPOS_TEXTO_AVALIACAO if mascarado.get(c)}
    contexto = {k: v for k, v in mascarado.items() if k not in CAMPOS_TEXTO_AVALIACAO}
    return RequisicaoLLM(
        "reviews_alertas", subagente, tarefa, contexto, data, textos_terceiros=textos
    )


def _executar_no_gateway(
    req: RequisicaoLLM, config: ConfigLLM
) -> tuple[dict[str, AdaptadorFixo], bool]:
    adaptadores = {p: AdaptadorFixo("Tudo certo.") for p in ("simulado", "ollama", "openai")}
    gateway = GatewayLLM(
        dict(adaptadores),  # type: ignore[arg-type]
        cofre=CofreAmbiente({"OPENAI_API_KEY": "valor-de-teste"}),
        fonte_id=FonteIdFixa(),
    )
    resposta = gateway.completar(req, config)
    return adaptadores, resposta.degradado


_cadeia_ativo = st.sampled_from(sorted(_PERFIS))
_cadeia_fallback = st.lists(st.sampled_from(sorted(_PERFIS)), max_size=4)
_fluxos = st.sampled_from(sorted(_FLUXOS))


# Feature: olist-ai-agents-marketplace, Property 2: Nenhuma PII chega ao Gateway_LLM
@given(
    fluxo=_fluxos,
    avaliacao=avaliacoes_com_pii(),
    mensagem=textos_de_chat(),
    ativo=_cadeia_ativo,
    fallback=_cadeia_fallback,
    data=datas_referencia,
)
@example(
    fluxo="reviews_s6",
    avaliacao=AvaliacaoGerada(
        registro={
            "order_id": "e481f51cbdc54678b7cc49136f2d6af7",
            "customer_id": "9ef432eb625129730ab6c1bb1a2d0e55",
            "customer_unique_id": "7c396fd4830fd04220f754e42b4e5bff",
            "customer_zip_code_prefix": 1310,
            "customer_city": "sao paulo",
            "review_score": 1,
            "review_comment_title": None,
            "review_comment_message": "Moro em sao paulo. Meu CEP é 01310. Fale no (11) 99999-1234",
        },
        cliente_pseudo="cp1_" + "ab12cd34" * 4,
        valores_do_cliente=(
            "9ef432eb625129730ab6c1bb1a2d0e55",
            "7c396fd4830fd04220f754e42b4e5bff",
            "01310",
            "sao paulo",
        ),
        marcadores=("(11) 99999-1234", "99999-1234"),
        preservar=(),
        pii_incompleta=False,
    ),
    mensagem=Trecho("x"),
    ativo="openai-gpt",
    fallback=["ollama-local"],
    data=date(2018, 8, 29),
)
def test_property_2_nenhuma_pii_chega_ao_gateway_llm(
    fluxo: str,
    avaliacao: AvaliacaoGerada,
    mensagem: Trecho,
    ativo: str,
    fallback: list[str],
    data: date,
) -> None:
    subagente, tarefa = _FLUXOS[fluxo]
    config = _config_do_fluxo(fluxo, ativo, fallback)
    if fluxo == "chat":
        texto = mascarar_texto(mensagem.texto, preservar=mensagem.preservar)
        req = RequisicaoLLM(
            "chat", subagente, tarefa, {"total": 1}, data, textos_terceiros={"mensagem": texto}
        )
        proibidos = mensagem.marcadores
        preservar = mensagem.preservar
        incompleta = False
    else:
        # Req 11.12: a configuração do repositório classifica S3 e S6 como dado_sensivel.
        assert config.dado_sensivel
        req = _montar_requisicao_de_avaliacao(avaliacao, subagente, tarefa, data)
        proibidos = (*avaliacao.valores_do_cliente, *avaliacao.marcadores)
        preservar = avaliacao.preservar
        incompleta = avaliacao.pii_incompleta
        _conferir_campos_do_registro(req, avaliacao)

    # Texto livre só segue limpo: nenhum marcador sobra e os padrões de PII não acham nada.
    for nome, texto in req.textos_terceiros.items():
        assert categorias_de_pii(_sem_identificadores_preservados(texto, preservar)) == [], nome
        if incompleta:
            assert texto == MASCARA, "PII incompleta mascara todo o texto livre (Req 11.6)"
    adaptadores, degradado = _executar_no_gateway(req, config)
    payloads = [_payload_da_requisicao(req), *_payloads_dos_adaptadores(adaptadores)]
    for payload in payloads:
        for valor in proibidos:
            assert not _aparece(payload, valor), f"PII no payload ({fluxo}): {valor!r}"

    # Req 35.5, 11.12: texto de avaliação só chega a Perfil_Local.
    chamadas = [(p, c) for a in adaptadores.values() for p, c in a.chamadas]
    if fluxo != "chat":
        assert adaptadores["openai"].chamadas == []
        assert all(perfil.local for perfil, _ in chamadas)
        cadeia_tem_local = any(_PERFIS[p]["local"] for p in (ativo, *fallback))
        assert (len(chamadas) == 1) is cadeia_tem_local and degradado is (not cadeia_tem_local)
    else:
        assert len(chamadas) == 1 and not degradado


def _conferir_campos_do_registro(req: RequisicaoLLM, av: AvaliacaoGerada) -> None:
    """Cada campo PII sai como ``"<mascarado>"``, o pseudônimo vai no lugar do cliente e o
    restante do registro passa como veio (Req 11.1, 11.9, 21.7)."""
    contexto = req.contexto
    for campo in CAMPOS_PII_CLIENTE:
        assert contexto[campo] == MASCARA, campo
    esperado = MASCARA if av.pii_incompleta else av.cliente_pseudo
    assert contexto[CAMPO_PSEUDONIMO] == esperado
    for chave, valor in av.registro.items():
        if chave in CAMPOS_PII_CLIENTE or chave in CAMPOS_TEXTO_AVALIACAO:
            continue
        assert contexto[chave] == valor, f"{chave} deveria passar sem alteração"


# ==============================================================================================
# Property 3: Pseudônimo determinístico
# ==============================================================================================

_texto_nao_vazio = st.text(min_size=1, max_size=60).filter(lambda s: s.strip() != "")
#: ``customer_unique_id`` do dataset (32 hexadecimais) e identificadores quaisquer não vazios.
_unique_ids = st.one_of(ids_hex32, _texto_nao_vazio)
_chaves = st.text(
    st.characters(min_codepoint=33, max_codepoint=126), min_size=32, max_size=64
).filter(lambda s: len(s.encode()) >= 32)


# Feature: olist-ai-agents-marketplace, Property 3: Pseudônimo determinístico
@given(a=_unique_ids, b=_unique_ids, chave=_chaves)
@example(a="7c396fd4830fd04220f754e42b4e5bff", b="7c396fd4830fd04220f754e42b4e5bfe", chave="k" * 32)
@example(a="u1", b="u1 ", chave="k" * 32)
def test_property_3_pseudonimo_deterministico(a: str, b: str, chave: str) -> None:
    primeiro = pseudonimo(a, CofreAmbiente({VARIAVEL_CHAVE: chave}))
    # Outro cofre com a mesma chave e uma chamada intercalada com outro identificador.
    outro_cofre = CofreAmbiente({VARIAVEL_CHAVE: chave})
    intercalado = pseudonimo(b, outro_cofre)
    segundo = pseudonimo(a, outro_cofre)
    assert primeiro == segundo
    assert PADRAO.fullmatch(primeiro)
    if a != b:
        assert intercalado != primeiro
    else:
        assert intercalado == primeiro


# ==============================================================================================
# Property 4: Texto vazio permanece vazio
# ==============================================================================================


# Feature: olist-ai-agents-marketplace, Property 4: Texto vazio permanece vazio
@given(registro=avaliacoes_com_texto_vazio())
@example(
    registro={
        "order_id": "e481f51cbdc54678b7cc49136f2d6af7",
        "customer_id": "9ef432eb625129730ab6c1bb1a2d0e55",
        "customer_unique_id": "7c396fd4830fd04220f754e42b4e5bff",
        "customer_zip_code_prefix": 1310,
        "customer_city": "sao paulo",
        "review_comment_title": None,
        "review_comment_message": "",
        "cliente_pseudo": "cp1_" + "ab12cd34" * 4,
    }
)
def test_property_4_texto_vazio_permanece_vazio(registro: dict[str, Any]) -> None:
    saida = mascarar_registro_cliente(registro, cliente_pseudo=registro["cliente_pseudo"])
    for campo in CAMPOS_TEXTO_AVALIACAO:
        if _eh_vazio(registro[campo]):
            # Vazio de verdade: nem None, nem máscara, nem preenchimento artificial (Req 11.11).
            assert saida[campo] == "", campo
            assert isinstance(saida[campo], str)
            assert mascarar_texto(registro[campo]) == ""


def _eh_vazio(valor: Any) -> bool:
    return valor is None or (isinstance(valor, str) and not valor.strip())


# ==============================================================================================
# Property 65: Retenção e anonimização
# ==============================================================================================

_ADMIN = {"X-Demo-Usuario": "admin-demo"}


@pytest.fixture(scope="module", autouse=True)
def _contrato_em_cache() -> Iterator[None]:
    """``criar_app`` relê o OpenAPI em YAML (0,3 s) a cada exemplo. Aqui ele é lido uma vez."""
    original = modulo_app.carregar_contrato
    lido = functools.cache(original)

    def com_copia(caminho: Path = modulo_app.CONTRATO_OPENAPI) -> dict[str, Any]:
        return copy.deepcopy(lido(caminho))

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(modulo_app, "carregar_contrato", com_copia)
        yield


class _Mundo:
    """Banco, log e API do cenário, com o relógio do log preso à Data_Referencia."""

    def __init__(self, cenario: CenarioDeRetencao) -> None:
        self.cenario = cenario
        self.con = abrir()
        self.repo = RepositorioLogEmMemoria()
        self.agora = datetime(
            cenario.data_referencia.year,
            cenario.data_referencia.month,
            cenario.data_referencia.day,
            12,
            0,
            tzinfo=UTC,
        )
        self.log = LogEstruturado(self.repo, relogio=lambda: self.agora)
        self._descartaveis = 0
        self.app = criar_app(
            ambiente="demo",
            auth_modo="simulado",
            log=self.log,
            servico_eliminacao=self._servico_de_eliminacao,
        )
        self.cliente = ClienteAsgi(self.app)

    def _descartavel(self) -> str:
        self._descartaveis += 1
        return f"anon_{self._descartaveis:032x}"

    def tabelas(self) -> list[Any]:
        return [*tabelas_duckdb(self.con), TabelaLog(ManutencaoLogEmMemoria(self.repo))]

    def _servico_de_eliminacao(
        self, *, cliente_pseudo: str, ator: str, correlacao: str
    ) -> ResultadoEliminacao:
        return eliminar_titular(
            cliente_pseudo=cliente_pseudo,
            tabelas=self.tabelas(),
            data_referencia=self.cenario.data_referencia,
            registro=self.log,
            correlacao=correlacao,
            ator=ator,
            gerar_descartavel=self._descartavel,
        )

    def semear(self) -> None:
        c = self.cenario
        for i, r in enumerate(c.registros):
            pseudo = c.pseudonimos[r.titular]
            quando = instante_do_registro(r, c.data_referencia, c.retencao_dias[r.tabela])
            if r.tabela in TABELAS_DO_BANCO and r.sem_data:
                # No Estado a data é NOT NULL (migrações 001, 007 e 008): sem data não existe.
                continue
            if r.tabela == "caso_review":
                inserir_caso(
                    self.con, f"k{i}", pseudo, quando, estado="resolvido", order_id=f"{i:032x}"
                )
            elif r.tabela == "grupo_reativacao":
                # DATE: o horário sorteado some, e o corte compara só o dia.
                inserir_grupo(
                    self.con,
                    pseudo,
                    quando.date(),
                    versao_regra=f"gc{r.periodo + 1}",
                    grupo=("tratamento", "controle")[i % 2],
                )
            elif r.tabela == "reativacao_mensagem":
                # DATE, como o grupo. Estados que contam e que não contam no limite mensal.
                inserir_mensagem(
                    self.con,
                    f"r{i}",
                    pseudo,
                    quando.date(),
                    estado=("aprovada", "rejeitada", "contato_confirmado", "sugerida")[i % 4],
                    texto_aprovado=(f"Mensagem {i} aprovada.", None)[i % 2],
                )
            elif r.tabela == "opt_out":
                self.con.execute(
                    "INSERT OR IGNORE INTO estado.opt_out VALUES (?, ?, ?, 'cliente', 'seller_1')",
                    [pseudo, CHAVE_ID, quando],
                )
            else:
                self.agora = quando.replace(tzinfo=UTC)
                self.log.registrar(
                    correlacao=f"semente-{i}",
                    evento="decisao",
                    **_campos_do_log(r, c.pseudonimos),
                )
        self.agora = datetime.combine(c.data_referencia, datetime.min.time(), UTC) + timedelta(
            hours=12
        )

    def fechar(self) -> None:
        self.con.close()


def _campos_do_log(r: RegistroDeRetencao, pseudonimos: tuple[str, ...]) -> dict[str, Any]:
    """Onde o pseudônimo aparece na entrada do log (e, às vezes, o de um segundo Titular)."""
    p = pseudonimos[r.titular]
    alvo = [p] if r.segundo_titular is None else [p, pseudonimos[r.segundo_titular]]
    campo = r.campo
    if campo == "detalhes":
        return {"detalhes": {"cliente_pseudo": p, "card_id": "c9"}}
    if campo == "acao":
        return {"acao": {"tipo": "contato", "alvo": alvo}}
    if campo == "resultado":
        return {"resultado": {"clientes": alvo}}
    if campo == "decisao_humana":
        return {"decisao_humana": {"cliente_pseudo": p, "decisao": "aprovar"}}
    if campo == "prompt":
        return {"prompt": f"cliente {p} reclamou"}
    if campo == "resposta":
        return {"resposta": f"para {p}: pedido a caminho"}
    if campo == "detalhes_aninhado":
        return {"detalhes": {"a": {"b": [{"c": p}]}}}
    if campo == "detalhes_chave":
        return {"detalhes": {p: 1}}
    if campo == "detalhes_repetido":
        return {"detalhes": {"nota": f"{p} pediu; depois {p} confirmou", "ids": [p, p]}}
    return {"detalhes": {"nota": "sem cliente"}}


def _texto_da_entrada(e: EntradaLog) -> str:
    return json.dumps(dataclasses.asdict(e), ensure_ascii=False, default=str, sort_keys=True)


def _texto_do_log(entradas: list[EntradaLog]) -> str:
    return "\n".join(_texto_da_entrada(e) for e in entradas)


def _linhas(con: duckdb.DuckDBPyConnection, tabela: str) -> list[tuple[Any, ...]]:
    return sorted(
        (tuple(r) for r in con.execute(f"SELECT * FROM {tabela}").fetchall()),
        key=lambda t: json.dumps(t, default=str),
    )


def _texto_do_banco(con: duckdb.DuckDBPyConnection) -> str:
    return json.dumps(
        {
            t: _linhas(con, t)
            for t in (
                "estado.caso_review",
                "estado.grupo_reativacao",
                "estado.reativacao_mensagem",
                "estado.opt_out",
                "estado.bloqueio_contato",
            )
        },
        default=str,
        ensure_ascii=False,
    )


def _vencido(quando: date | None, corte: date) -> bool:
    """``quando`` é TIMESTAMP (``caso_review``, ``opt_out``) ou DATE (``grupo_reativacao``,
    ``reativacao_mensagem``)."""
    if quando is None:
        return False
    dia = quando.date() if isinstance(quando, datetime) else quando
    return dia < corte


def _por_id(entradas: list[EntradaLog]) -> dict[int, EntradaLog]:
    return {e.id: e for e in entradas}


@contextmanager
def _mundo(cenario: CenarioDeRetencao) -> Iterator[_Mundo]:
    mundo = _Mundo(cenario)
    try:
        yield mundo
    finally:
        mundo.fechar()


def _outras_operacoes(mundo: _Mundo) -> None:
    """Gravação comum, consulta e reconstituição não alteram nem excluem entrada anterior."""
    # Instantâneo serializado: um repositório que devolve o objeto guardado alteraria ``antes``
    # junto com o log, e a comparação por igualdade não veria nada.
    antes = [_texto_da_entrada(e) for e in mundo.repo.consultar()]
    for k in range(mundo.cenario.outras_operacoes):
        mundo.log.registrar(correlacao=f"outra-{k}", evento="outra", detalhes={"k": k})
        for copia in mundo.log.consultar():
            copia.detalhes["adulterado"] = True  # type: ignore[index]
        for copia in mundo.repo.consultar():
            copia.detalhes["adulterado"] = True  # type: ignore[index]
        mundo.log.reconstituir(f"outra-{k}")
    depois = [_texto_da_entrada(e) for e in mundo.repo.consultar()]
    assert depois[: len(antes)] == antes, "outra operação alterou ou excluiu entrada do log"
    assert len(depois) == len(antes) + mundo.cenario.outras_operacoes


def _expurgar_e_conferir(mundo: _Mundo) -> None:
    c = mundo.cenario
    ref = c.data_referencia
    cortes = {t: ref - timedelta(days=c.retencao_dias[t]) for t in TABELAS_DE_RETENCAO}
    casos_antes = {r[0]: r for r in _linhas(mundo.con, "estado.caso_review")}
    opt_antes = _linhas(mundo.con, "estado.opt_out")
    grupo_antes = _linhas(mundo.con, "estado.grupo_reativacao")
    mensagens_antes = _linhas(mundo.con, "estado.reativacao_mensagem")
    bloqueio_antes = _linhas(mundo.con, "estado.bloqueio_contato")
    log_antes = mundo.repo.consultar()
    maior_id = max((e.id for e in log_antes), default=0)

    resultado = executar_expurgo(
        tabelas=mundo.tabelas(),
        prazos=c.retencao_dias,
        data_referencia=ref,
        registro=mundo.log,
        correlacao="job-expurgo",
    )

    # caso_review: nenhum vencido permanece e nenhum dentro do prazo (ou sem data) sai.
    esperado_casos = {
        k for k, linha in casos_antes.items() if not _vencido(linha[7], cortes["caso_review"])
    }
    assert {r[0] for r in _linhas(mundo.con, "estado.caso_review")} == esperado_casos
    # opt_out: coluna ``ts`` é a data do registro.
    esperado_opt = [r for r in opt_antes if not _vencido(r[2], cortes["opt_out"])]
    assert _linhas(mundo.con, "estado.opt_out") == esperado_opt
    # grupo_reativacao: coluna DATE ``data_referencia`` (índice 6); o dia do corte não vence.
    esperado_grupo = [r for r in grupo_antes if not _vencido(r[6], cortes["grupo_reativacao"])]
    assert _linhas(mundo.con, "estado.grupo_reativacao") == esperado_grupo
    # reativacao_mensagem: coluna DATE ``data_referencia`` (índice 8), a mesma regra.
    esperado_mensagens = [
        r for r in mensagens_antes if not _vencido(r[8], cortes["reativacao_mensagem"])
    ]
    assert _linhas(mundo.con, "estado.reativacao_mensagem") == esperado_mensagens
    # Só o opt-out vencido grava bloqueio; expirar uma atribuição do grupo não grava.
    pseudos_opt_vencidos = {
        r[0]
        for r in opt_antes
        if _vencido(r[2], cortes["opt_out"]) and not str(r[0]).startswith("anon_")
    }
    novos_bloqueios = set(_linhas(mundo.con, "estado.bloqueio_contato")) - set(bloqueio_antes)
    assert {h for h, _ in novos_bloqueios} <= {hash_bloqueio(p) for p in pseudos_opt_vencidos}
    # log: mesma regra pela data da entrada, e o que fica não muda.
    log_depois = mundo.repo.consultar()
    antigas = {e.id: e for e in log_antes}
    esperado_log = {i for i, e in antigas.items() if e.ts.date() >= cortes["log_estruturado"]}
    mantidas = {e.id: e for e in log_depois if e.id <= maior_id}
    assert set(mantidas) == esperado_log
    assert all(mantidas[i] == antigas[i] for i in esperado_log), "expurgo alterou entrada mantida"
    # Nenhum registro com data anterior ao corte permanece, nem as entradas da própria operação.
    assert all(e.ts.date() >= cortes["log_estruturado"] for e in log_depois)

    # Toda operação de expurgo grava uma entrada com tabela, quantidade e Data_Referencia.
    novas = [e for e in log_depois if e.id > maior_id]
    assert [e.evento for e in novas] == ["retencao_expurgo"] * len(TABELAS_DE_RETENCAO)
    por_tabela = {e.detalhes["tabela"]: e for e in novas}
    assert set(por_tabela) == set(TABELAS_DE_RETENCAO)
    removidos = {
        "caso_review": len(casos_antes) - len(esperado_casos),
        "grupo_reativacao": len(grupo_antes) - len(esperado_grupo),
        "reativacao_mensagem": len(mensagens_antes) - len(esperado_mensagens),
        "opt_out": len(opt_antes) - len(esperado_opt),
        "log_estruturado": len(antigas) - len(esperado_log),
    }
    for tabela, e in por_tabela.items():
        assert e.detalhes["removidos"] == removidos[tabela]
        assert e.detalhes["retencao_dias"] == c.retencao_dias[tabela]
        assert e.detalhes["data_referencia"] == ref.isoformat()
        assert resultado.removidos[tabela] == removidos[tabela]


def _eliminar_e_conferir(mundo: _Mundo) -> None:
    c = mundo.cenario
    alvo = c.pseudonimos[c.titular_a_eliminar]
    outros = [p for p in c.pseudonimos if p != alvo]
    casos_antes = _linhas(mundo.con, "estado.caso_review")
    opt_antes = _linhas(mundo.con, "estado.opt_out")
    grupo_antes = _linhas(mundo.con, "estado.grupo_reativacao")
    mensagens_antes = _linhas(mundo.con, "estado.reativacao_mensagem")
    log_antes = mundo.repo.consultar()
    maior_id = max((e.id for e in log_antes), default=0)
    # O Titular existe se aparece em alguma tabela do Estado ou no Opt_In sintético. Aqui o
    # ``abrir()`` não planta Opt_In, então basta o Estado (o log não conta para o bloqueio).
    existe = (
        any(alvo == r[2] for r in casos_antes)
        or any(alvo == r[0] for r in (*opt_antes, *grupo_antes))
        or any(alvo == r[3] for r in mensagens_antes)
    )
    citadas = {e.id for e in log_antes if alvo in _texto_da_entrada(e)}

    resposta = mundo.cliente.post(f"/v1/admin/titulares/{alvo}/eliminacao", cabecalhos=_ADMIN)

    assert resposta.status == 200
    corpo = resposta.json()
    esperado = {
        "caso_review": sum(1 for r in casos_antes if r[2] == alvo),
        "grupo_reativacao": sum(1 for r in grupo_antes if r[0] == alvo),
        "reativacao_mensagem": sum(1 for r in mensagens_antes if r[3] == alvo),
        "opt_out": sum(1 for r in opt_antes if r[0] == alvo),
        "log_estruturado": len(citadas),
    }
    # feedback ainda não tem DDL: a resposta não o cita, para não afirmar que algo foi eliminado
    # numa tabela que nem existe (achado 28; contrato 1.1.1).
    assert corpo["anonimizados"] == esperado
    assert "feedback" not in corpo["anonimizados"]
    assert corpo["total"] == sum(esperado.values())
    assert corpo["data_referencia"] == c.data_referencia.isoformat()
    assert alvo not in resposta.corpo.decode()

    # Nenhum registro, incluindo o Log_Estruturado, mantém o pseudônimo em claro (Req 47.4, 47.5).
    log_depois = mundo.repo.consultar()
    assert alvo not in _texto_do_banco(mundo.con)
    assert alvo not in _texto_do_log(log_depois)

    # Anonimiza, não apaga: as mesmas linhas continuam, e só as do Titular mudam.
    casos_depois = _linhas(mundo.con, "estado.caso_review")
    assert len(casos_depois) == len(casos_antes)
    # Casos de outros Titulares ficam idênticos, id incluído.
    assert [r for r in casos_antes if r[2] != alvo] == [r for r in casos_depois if r[2] in outros]
    # Os do Titular eliminado continuam existindo, com id ``caso-<tipo>-eliminado-<n>`` (a regra
    # vale para qualquer id antigo, como ``k<i>``), sem o order_id e sem repetir id (ADR-007 7).
    antigos_do_alvo = [r for r in casos_antes if r[2] == alvo]
    eliminados = [r for r in casos_depois if r[2] not in outros]
    assert len(eliminados) == len(antigos_do_alvo)
    ids_eliminados = [r[0] for r in eliminados]
    assert len(set(ids_eliminados)) == len(ids_eliminados)
    assert not set(ids_eliminados) & {r[0] for r in casos_antes}
    for r in eliminados:
        assert re.fullmatch(r"caso-[a-z_]+-eliminado-[0-9]+", r[0])
        assert r[1] is None
    for antigo in antigos_do_alvo:
        assert antigo[1] is not None and all(antigo[1] not in r[0] for r in eliminados)
    assert len(_linhas(mundo.con, "estado.opt_out")) == len(opt_antes)
    assert [r for r in opt_antes if r[0] != alvo] == [
        r for r in _linhas(mundo.con, "estado.opt_out") if r[0] in outros
    ]
    for r in casos_depois:
        if r[2] not in outros:
            assert r[2] not in c.pseudonimos and not PADRAO.fullmatch(r[2])
    # grupo_reativacao: as mesmas linhas, as dos outros idênticas; as do Titular só trocam o
    # pseudônimo por um ``anon_<32 hex>`` (CHECK da migração 007), e a PK segue única porque o
    # período de cada linha continua o mesmo.
    grupo_depois = _linhas(mundo.con, "estado.grupo_reativacao")
    assert len(grupo_depois) == len(grupo_antes)
    assert [r for r in grupo_antes if r[0] != alvo] == [r for r in grupo_depois if r[0] in outros]
    trocados = [r for r in grupo_depois if r[0] not in outros]
    assert sorted((r[1:] for r in trocados), key=str) == sorted(
        (r[1:] for r in grupo_antes if r[0] == alvo), key=str
    )
    for r in trocados:
        assert re.fullmatch(r"anon_[0-9a-f]{32}", r[0])
    chaves = [(r[0], r[3], r[4], r[5]) for r in grupo_depois]
    assert len(set(chaves)) == len(chaves)
    # reativacao_mensagem (20.3): as mesmas linhas; as do Titular trocam o pseudônimo por
    # ``anon_`` e perdem ``texto_aprovado``, e o resto (estado, datas, ids) não muda.
    mensagens_depois = {r[0]: r for r in _linhas(mundo.con, "estado.reativacao_mensagem")}
    assert set(mensagens_depois) == {r[0] for r in mensagens_antes}
    for r in mensagens_antes:
        novo = mensagens_depois[r[0]]
        if r[3] != alvo:
            assert novo == r
            continue
        assert re.fullmatch(r"anon_[0-9a-f]{32}", novo[3]) and novo[6] is None
        assert novo[:3] + novo[4:6] + novo[7:] == r[:3] + r[4:6] + r[7:]
    # Bloqueio sem identificação: gravado sempre que o Titular existe no Estado (LGPD 4.4).
    bloqueado = mundo.con.execute(
        "SELECT count(*) FROM estado.bloqueio_contato WHERE hash_pseudo = ?",
        [hash_bloqueio(alvo)],
    ).fetchone()
    if existe:
        assert bloqueado == (1,)

    # Log: nenhuma entrada some; as que não citam o Titular ficam idênticas; as que citam perdem
    # prompt, resposta e hash, e os pseudônimos de outros Titulares seguem onde estavam.
    antes = _por_id(log_antes)
    depois = _por_id([e for e in log_depois if e.id <= maior_id])
    assert set(depois) == set(antes)
    for i, e in antes.items():
        if i not in citadas:
            assert depois[i] == e
            continue
        assert depois[i].prompt is None and depois[i].resposta is None
        assert depois[i].entrada_hash is None
        conservados = {
            p for p in outros if p in json.dumps(_campos_com_pseudonimo(e), ensure_ascii=False)
        }
        restante = json.dumps(_campos_com_pseudonimo(depois[i]), ensure_ascii=False)
        assert all(p in restante for p in conservados)

    # A operação grava uma entrada, com o ator e a Data_Referencia, sem o pseudônimo.
    auditoria = [e for e in log_depois if e.id > maior_id and e.evento == "eliminacao_titular"]
    assert len(auditoria) == 1
    assert auditoria[0].detalhes["ator"] == "admin-demo"
    assert auditoria[0].detalhes["data_referencia"] == c.data_referencia.isoformat()
    assert auditoria[0].detalhes["anonimizados"] == {
        k: esperado[k]
        for k in (
            "caso_review",
            "grupo_reativacao",
            "reativacao_mensagem",
            "opt_out",
            "log_estruturado",
        )
    }


def _campos_com_pseudonimo(e: EntradaLog) -> dict[str, Any]:
    return {
        "decisao_humana": e.decisao_humana,
        "acao": e.acao,
        "resultado": e.resultado,
        "detalhes": dict(e.detalhes),
    }


# Feature: olist-ai-agents-marketplace, Property 65: Retenção e anonimização
@given(cenario=cenarios_de_retencao())
@example(
    cenario=CenarioDeRetencao(
        data_referencia=date(2018, 8, 29),
        retencao_dias={
            "log_estruturado": 40,
            "caso_review": 30,
            "grupo_reativacao": 30,
            "reativacao_mensagem": 30,
            "opt_out": 30,
        },
        pseudonimos=(
            pseudonimo("u1", COFRE_DE_TESTE),
            pseudonimo("u2", COFRE_DE_TESTE),
        ),
        titular_a_eliminar=0,
        registros=(
            *(
                RegistroDeRetencao(t, 0, d, s, False, "detalhes", None)
                for t in ("caso_review", "opt_out", "log_estruturado")
                for d, s in ((-1, 86_399), (0, 0))
            ),
            # grupo_reativacao: um dia antes do corte (vence), no corte e dentro do prazo, em
            # períodos diferentes do mesmo Titular, e uma linha sem data (não existe no Estado).
            RegistroDeRetencao("grupo_reativacao", 0, -1, 86_399, False, "nenhum", None, 0),
            RegistroDeRetencao("grupo_reativacao", 0, 0, 0, False, "nenhum", None, 1),
            RegistroDeRetencao("grupo_reativacao", 0, 5, 0, False, "nenhum", None, 2),
            RegistroDeRetencao("grupo_reativacao", 1, 5, 0, False, "nenhum", None, 2),
            RegistroDeRetencao("grupo_reativacao", 0, 5, 0, True, "nenhum", None, 0),
            # reativacao_mensagem (20.3): um dia antes do corte, no corte, dentro e de outro.
            RegistroDeRetencao("reativacao_mensagem", 0, -1, 86_399, False, "nenhum", None),
            RegistroDeRetencao("reativacao_mensagem", 0, 0, 0, False, "nenhum", None),
            RegistroDeRetencao("reativacao_mensagem", 0, 5, 0, False, "nenhum", None),
            RegistroDeRetencao("reativacao_mensagem", 1, 5, 0, False, "nenhum", None),
        ),
        outras_operacoes=1,
        eliminar_antes_do_expurgo=False,
    )
)
def test_property_65_retencao_e_anonimizacao(cenario: CenarioDeRetencao) -> None:
    with _mundo(cenario) as mundo:
        mundo.semear()
        _outras_operacoes(mundo)
        if cenario.eliminar_antes_do_expurgo:
            _eliminar_e_conferir(mundo)
            _expurgar_e_conferir(mundo)
        else:
            _expurgar_e_conferir(mundo)
            _eliminar_e_conferir(mundo)
        alvo = cenario.pseudonimos[cenario.titular_a_eliminar]
        assert alvo not in _texto_do_banco(mundo.con)
        assert alvo not in _texto_do_log(mundo.repo.consultar())
