"""Pipeline do Amigão ponta a ponta: S1, depois S2 a S4 em paralelo, depois S5 e S6 (tarefa 13.3).
Requisitos: 9.1, 9.3, 9.5, 26.1, 2.8, 1.11, 40.11 e 40.12.
O pipeline roda as seis etapas, monta a Trilha_Pipeline e o corpo do Card ``amigao`` e devolve uma
``AnaliseAmigao``. Quem valida e emite o Card é o Montador de Card (``api.montador_card``), que
este módulo não importa (ADR-003): a rota passa a análise ao Montador. O Orquestrador chama o
pipeline pela interface ``Agente`` (``AgenteAmigao.executar``), então o roteamento continua sendo
só a tabela de eventos (Property 1).
**Cinco etapas (Req 2.8).** Gatilho (o evento ``cadastro_editado``), processamento determinístico
(S1 a S5, SQL e REGRA), IA (S6 pelo Gateway_LLM), validação (esquema e guardrails do Gateway, e o
Esquema_Card no Montador) e decisão humana (o Card só oferece as ações, nada é aplicado).
**Curto-circuito (Req 3.4, 40.12).** S1 ``invalido`` ou ``categoria_nao_mapeada`` devolve o corpo
``estado = invalido`` com ``status``, ``motivo_invalido`` e ``erros[{campo, motivo}]``, sem chamar
S2 a S6. A trilha traz só o S1, como no exemplo do ``card.json``. O Card sai com
``confianca = baixa``, ``n = 0`` e ``dados_insuficientes`` verdadeiro, como o exemplo.
**Paralelismo (Req 9.1).** S2, S3 e S4 rodam em threads de um ``ThreadPoolExecutor`` próprio de cada
análise. Cada thread abre a sua ``FonteConsulta`` pela fábrica injetada, porque uma conexão do
DuckDB não aceita uso concorrente (a fábrica devolve, por exemplo, um repositório sobre
``con.cursor()``). Os caches de frete (24 h) e de risco (12 h) entram por injeção, com relógio.
**Falha de etapa (R-21).** Exceção em S1, S2, S3, S4 ou S5 (SQL ou REGRA) marca a etapa ``falhou`` e
o pipeline para, sem estimativa: a análise sai sem corpo utilizável e o Montador responde
``ERRO_INTERNO``. Uma falha de S2 a S4 não cancela as irmãs, que já estão em andamento, e todas
aparecem na trilha de log. Exceção inesperada do S6 vira Texto_Padrao (a IA nunca derruba o Card).
**Degradação do S6.** Gateway sem texto (IA desligada, orçamento, falha da cadeia, saída reprovada)
dá Texto_Padrao: status ``degradado``, ``texto_padrao`` verdadeiro, ``usa_llm`` falso e os números
intactos. O motivo da trilha usa a lista fechada de ``resultado_etapa.json``.
**Orçamento de 3 s (Req 9.1, 26.1).** Cada etapa mede a duração com o ``relogio_monotonico``
injetado (``duracao_ms`` da trilha), e ``AnaliseAmigao.duracao_ms`` é o total do pipeline. O
pipeline não interrompe a análise ao passar do orçamento: quem chama compara ``duracao_ms`` com
``ORCAMENTO_MS`` e registra no Log_Estruturado. O S6 tem timeout próprio, e a soma com o tempo de
SQL e REGRA é validada na configuração (``orcamento_latencia_excedido``).
**Configuração.** Nada é literal aqui. ``ParametrosAmigao.de_configuracao`` lê os valores efetivos
do Amigão (``vigente.valores_llm("amigao")``) e monta os limiares, o fator e as faixas de cubagem.
O ``ConfigLLM`` do S6 sai dos valores efetivos do subagente ``explicador_amigao``
(``vigente.valores_llm("explicador_amigao")``), os mesmos que o Console_Admin mostra (Req 29.8,
29.11). As faixas ficam em cm³ na configuração e o pipeline as divide pelo
``fator_cubagem``, para ficarem na mesma unidade do ``volume_cm3`` do S1.
Sem data atual: a Data_Referencia é argumento. Sem rede. Sem PII: o contexto do S6 só leva números
calculados e o ``cliente_pseudo`` nunca aparece (o Amigão não lê dado de cliente).
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from typing import Any, Final, Protocol

from olist.agentes.amigao import s2_benchmark_preco as s2
from olist.agentes.amigao import s3_estimador_frete as s3
from olist.agentes.amigao import s4_risco_logistico as s4
from olist.agentes.amigao import s5_regras_confianca as s5
from olist.agentes.amigao import s6_explicador as s6
from olist.agentes.amigao.s1_normalizador import Mapeador, Normalizador, ResultadoNormalizacao
from olist.agentes.amigao.s2_benchmark_preco import ResultadoBenchmark
from olist.agentes.amigao.s3_estimador_frete import ResultadoFrete
from olist.agentes.amigao.s4_risco_logistico import LimiaresRisco, ResultadoRisco
from olist.agentes.amigao.s5_regras_confianca import LimiaresConfianca, ResultadoConfianca
from olist.agentes.amigao.s6_explicador import ExplicacaoAmigao
from olist.dados.repositorio import FonteConsulta
from olist.llm.gateway import ConfigLLM, GatewayLLM

#: Req 9.1 e 26.1: o Card completo em até 3 s. Fixo na spec, não é parâmetro calibrável.
ORCAMENTO_MS: Final = 3000

AGENTE_ID: Final = "amigao"
VISAO_NOME_EXIBICAO: Final = "v_amigao_produto"

#: (etapa, subagente, tipo) de cada etapa, na ordem da Trilha_Pipeline (Esquema_Card 1.1).
S1_ETAPA: Final = ("S1", "normalizador", "regra")
S2_ETAPA: Final = ("S2", "benchmark_preco", "sql")
S3_ETAPA: Final = ("S3", "estimador_frete", "sql")
S4_ETAPA: Final = ("S4", "risco_logistico", "sql")
S5_ETAPA: Final = ("S5", "regras_confianca", "regra")
S6_ETAPA: Final = ("S6", "explicador_amigao", "ia")

MOTIVO_FALHA_NA_ETAPA: Final = "falha_na_etapa"
MOTIVO_CADEIA_ESGOTADA: Final = "cadeia_fallback_esgotada"
MOTIVO_TEMPO_EXCEDIDO: Final = "tempo_total_excedido"
MOTIVO_ORCAMENTO_LLM: Final = "orcamento_llm_esgotado"
#: Motivo de degradação do Gateway (``llm.fallback``) que vira cada código da trilha. Os demais
#: motivos (IA desligada, saída reprovada, contexto excedido, erro) caem na cadeia esgotada.
MOTIVO_TRILHA_POR_DEGRADACAO: Final[Mapping[str, str]] = {
    "orcamento_atingido": MOTIVO_ORCAMENTO_LLM,
    "tempo_total_esgotado": MOTIVO_TEMPO_EXCEDIDO,
    "timeout": MOTIVO_TEMPO_EXCEDIDO,
}

#: Motivos do S5 em texto para o seller (``corpo.confianca.motivos``, pt-BR, sem PII).
TEXTO_DO_MOTIVO: Final[Mapping[str, str]] = {
    s5.MOTIVO_RISCO_ALTO_CONFIANCA_BAIXA: (
        "O risco logístico é alto, mas a amostra das rotas é pequena."
    ),
    s5.MOTIVO_AMOSTRA_PEQUENA: "A amostra de vendas comparáveis é pequena.",
    "benchmark_ausente": "A faixa de preço não pôde ser calculada.",
    "frete_ausente": "A estimativa de frete não pôde ser calculada.",
    "risco_ausente": "O risco logístico não pôde ser calculado.",
    "benchmark_dados_insuficientes": "Dados insuficientes para a faixa de preço.",
    "frete_amostra_baixa": "Dados insuficientes para estimar o frete.",
    "risco_dados_insuficientes": "Dados insuficientes para avaliar o risco logístico.",
}

EmitirSinal = Callable[[Mapping[str, Any]], Any]
FabricaFonte = Callable[[], FonteConsulta]
RelogioMonotonico = Callable[[], float]


class ConfiguracaoAmigaoInvalida(ValueError):
    """A configuração efetiva do Amigão não traz um parâmetro que o pipeline exige."""


@dataclass(frozen=True)
class ParametrosAmigao:
    """Parâmetros do Amigão lidos da configuração efetiva de uma ``versao_config`` (Req 48.2)."""

    #: Valores efetivos do agente, os mesmos que o Montador usa para o limiar das ``decisoes``.
    valores: Mapping[str, Any] = field(repr=False)
    config_llm: ConfigLLM = field(repr=False)
    fator_cubagem: float
    #: Limites das faixas de cubagem em cm³ (``parametros_amigao.faixas_cubagem``).
    faixas_cubagem_cm3: tuple[float, ...]
    amostra_minima: int
    sinal_pesa_pct: Decimal
    limiares_risco: LimiaresRisco
    limiares_confianca: LimiaresConfianca
    validade_sinal_dias: int

    @property
    def limites_faixa_cubagem(self) -> tuple[float, ...]:
        """Limites na unidade do ``volume_cm3`` do S1 (altura x largura x comprimento / fator)."""
        return tuple(limite / self.fator_cubagem for limite in self.faixas_cubagem_cm3)

    @classmethod
    def de_configuracao(
        cls,
        valores: Mapping[str, Any],
        perfis: Sequence[Mapping[str, Any]],
        termos_proibidos: tuple[str, ...] = (),
        *,
        valores_subagentes: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> ParametrosAmigao:
        """``valores`` são os efetivos do Amigão mais ``ia_habilitada`` (``valores_llm``).

        ``valores_subagentes`` traz os efetivos de cada Subagente_IA por nome. O ``ConfigLLM`` do
        S6 usa os do ``explicador_amigao``, para valer o ``llm.perfil`` do subagente (Req 29.2,
        29.8). Ausente, o S6 usa os do agente.
        """
        try:
            parametros = valores["parametros_amigao"]
            risco = valores["risco"]
            confianca = valores["confianca"]
            faixas = parametros.get("faixas_cubagem") or ()
            return cls(
                valores=dict(valores),
                config_llm=ConfigLLM.de_valores(
                    (valores_subagentes or {}).get(s6.SUBAGENTE_ID, valores),
                    {str(p["id"]): p for p in perfis},
                    termos_proibidos,
                ),
                fator_cubagem=float(parametros["fator_cubagem"]),
                faixas_cubagem_cm3=tuple(float(x) for x in faixas),
                amostra_minima=int(valores["limites"]["amostra_minima"]),
                sinal_pesa_pct=Decimal(str(valores["frete"]["sinal_pesa_pct"])),
                limiares_risco=LimiaresRisco.de_configuracao(
                    prob_atraso_media=risco["prob_atraso_media"],
                    prob_atraso_alta=risco["prob_atraso_alta"],
                    rota_alta=confianca["rota_alta"],
                    rota_media=confianca["rota_media"],
                ),
                limiares_confianca=LimiaresConfianca.de_configuracao(
                    n_alta=confianca["n_alta"], n_media=confianca["n_media"]
                ),
                validade_sinal_dias=int(valores["sinais"]["validade_risco_logistico_alto_dias"]),
            )
        except (KeyError, TypeError, AttributeError) as erro:
            raise ConfiguracaoAmigaoInvalida(
                "A configuração efetiva do Amigão está incompleta."
            ) from erro


@dataclass(frozen=True)
class AnaliseAmigao:
    """Resultado do pipeline: o que o Montador precisa para emitir o Card (``EntradaCard``)."""

    #: Resultados de etapa de ``contratos/resultado_etapa.json``, com ``saida``, em ordem.
    etapas: tuple[Mapping[str, Any], ...]
    corpo: Mapping[str, Any]
    confianca: str
    n: int
    dados_insuficientes: bool
    usa_llm: bool
    perfil_usado: str | None
    fallback: bool
    texto_padrao: bool
    #: Configuração efetiva usada, para as ``decisoes`` do Montador.
    parametros: Mapping[str, Any] = field(repr=False)
    #: Duração do pipeline em ms, medida pelo relógio injetado.
    duracao_ms: int = 0
    #: ``(etapa, nome da exceção)`` de cada etapa que falhou. Nunca a mensagem, que pode ter dado.
    falhas: tuple[tuple[str, str], ...] = ()
    sinal_emitido: bool = False

    @property
    def falhou(self) -> bool:
        return bool(self.falhas)

    def campos_do_card(self) -> dict[str, Any]:
        """Campos de ``EntradaCard`` que vêm do pipeline. O resto vem do envelope e da rota."""
        return {
            "confianca": self.confianca,
            "n": self.n,
            "dados_insuficientes": self.dados_insuficientes,
            "usa_llm": self.usa_llm,
            "perfil_usado": self.perfil_usado,
            "fallback": self.fallback,
            "texto_padrao": self.texto_padrao,
            "corpo": dict(self.corpo),
            "etapas": [dict(e) for e in self.etapas],
        }


@dataclass(frozen=True)
class _Executada:
    """Uma etapa executada: o resultado de etapa e o objeto de saída (``None`` se falhou)."""

    resultado: dict[str, Any]
    objeto: Any
    erro: str | None = None


def _milissegundos(inicio: float, fim: float) -> int:
    return max(0, round((fim - inicio) * 1000))


class PipelineAmigao:
    """Executa S1 a S6 para um formulário. Sem estado de negócio, seguro entre threads."""

    def __init__(
        self,
        *,
        mapear: Mapeador,
        fabrica_fonte: FabricaFonte,
        gateway: GatewayLLM,
        cache_frete: s3.CacheEstatisticas | None,
        cache_risco: s4.CacheEstatisticas | None,
        relogio_monotonico: RelogioMonotonico,
    ) -> None:
        self._normalizador = Normalizador(mapear)
        self._fabrica_fonte = fabrica_fonte
        self._gateway = gateway
        self._cache_frete = cache_frete
        self._cache_risco = cache_risco
        self._relogio = relogio_monotonico
        self._nomes: dict[str, str | None] = {}
        self._trava_nomes = threading.Lock()

    # ------------------------------------------------------------------ etapas
    def _executar(
        self, identidade: tuple[str, str, str], calcular: Callable[[], Any]
    ) -> _Executada:
        """Roda uma etapa e mede a duração. Exceção vira ``falhou`` (R-21), sem a mensagem."""
        etapa, subagente, tipo = identidade
        inicio = self._relogio()
        objeto: Any = None
        erro: str | None = None
        try:
            objeto = calcular()
        except Exception as excecao:
            erro = type(excecao).__name__
        duracao = _milissegundos(inicio, self._relogio())
        resultado: dict[str, Any] = {
            "etapa": etapa,
            "subagente": subagente,
            "tipo": tipo,
            "status": "falhou" if erro else "ok",
            "duracao_ms": duracao,
            "motivo": MOTIVO_FALHA_NA_ETAPA if erro else None,
            "saida": {} if erro else objeto.como_dict(),
        }
        return _Executada(resultado, objeto, erro)

    def _nome_exibicao(self, categoria: str) -> str | None:
        """``nome_exibicao`` da coluna da visão (A-07). Só apresentação: falha ou ausência omite."""
        with self._trava_nomes:
            if categoria in self._nomes:
                return self._nomes[categoria]
        nome: str | None = None
        try:
            linhas = self._fabrica_fonte().ler(
                VISAO_NOME_EXIBICAO, ["nome_exibicao"], {"categoria_canonica": categoria}
            )
            nome = next((str(r["nome_exibicao"]) for r in linhas if r["nome_exibicao"]), None)
        except Exception:
            return None  # não memoriza a falha
        with self._trava_nomes:
            self._nomes[categoria] = nome
        return nome

    # ------------------------------------------------------------------ pipeline
    def analisar(
        self,
        formulario: Mapping[str, Any],
        *,
        parametros: ParametrosAmigao,
        data_referencia: date,
        correlacao: str,
        emitir_sinal: EmitirSinal,
    ) -> AnaliseAmigao:
        """Roda o pipeline. Não levanta por falha de etapa: a análise traz ``falhas``."""
        inicio = self._relogio()
        etapas: list[_Executada] = []

        def encerrar(analise: AnaliseAmigao) -> AnaliseAmigao:
            duracao = _milissegundos(inicio, self._relogio())
            return _com_duracao(analise, duracao)

        s1_exec = self._executar(
            S1_ETAPA,
            lambda: self._normalizador.executar(formulario, fator_cubagem=parametros.fator_cubagem),
        )
        etapas.append(s1_exec)
        if s1_exec.erro:
            return encerrar(_analise_com_falha(etapas, parametros))
        normalizado: ResultadoNormalizacao = s1_exec.objeto
        if normalizado.interrompe_cadeia:
            return encerrar(_analise_invalida(etapas, normalizado, parametros))

        s2_exec, s3_exec, s4_exec = self._etapas_sql(
            normalizado, parametros, data_referencia, emitir_sinal
        )
        etapas += [s2_exec, s3_exec, s4_exec]
        if any(e.erro for e in (s2_exec, s3_exec, s4_exec)):
            return encerrar(_analise_com_falha(etapas, parametros))
        benchmark: ResultadoBenchmark = s2_exec.objeto
        frete: ResultadoFrete = s3_exec.objeto
        risco: ResultadoRisco = s4_exec.objeto

        s5_exec = self._executar(
            S5_ETAPA,
            lambda: s5.executar(
                benchmark,
                frete,
                risco,
                limiares=parametros.limiares_confianca,
                data_referencia=data_referencia,
            ),
        )
        etapas.append(s5_exec)
        if s5_exec.erro:
            return encerrar(_analise_com_falha(etapas, parametros))
        confianca: ResultadoConfianca = s5_exec.objeto

        s6_exec = self._etapa_ia(
            benchmark, frete, risco, confianca, parametros, data_referencia, correlacao
        )
        etapas.append(s6_exec)
        if s6_exec.erro:  # só a montagem da visão, que é REGRA, chega aqui
            return encerrar(_analise_com_falha(etapas, parametros))
        explicacao: ExplicacaoAmigao = s6_exec.objeto

        corpo = _corpo_analisado(
            normalizado,
            benchmark,
            frete,
            risco,
            confianca,
            explicacao,
            self._nome_exibicao(str(normalizado.categoria_canonica)),
        )
        return encerrar(
            AnaliseAmigao(
                etapas=tuple(e.resultado for e in etapas),
                corpo=corpo,
                confianca=confianca.confianca_agente,
                n=confianca.n_min,
                dados_insuficientes=confianca.dados_insuficientes,
                usa_llm=not explicacao.texto_padrao,
                perfil_usado=explicacao.perfil_usado,
                fallback=explicacao.fallback,
                texto_padrao=explicacao.texto_padrao,
                parametros=parametros.valores,
                sinal_emitido=risco.sinal_emitido,
            )
        )

    def _etapas_sql(
        self,
        normalizado: ResultadoNormalizacao,
        parametros: ParametrosAmigao,
        data_referencia: date,
        emitir_sinal: EmitirSinal,
    ) -> tuple[_Executada, _Executada, _Executada]:
        """S2, S3 e S4 em paralelo (Req 9.1). Cada thread usa a sua própria fonte."""

        def benchmark() -> ResultadoBenchmark:
            return s2.executar(
                self._fabrica_fonte(),
                normalizado,
                data_referencia=data_referencia,
                amostra_minima=parametros.amostra_minima,
            )

        def frete() -> ResultadoFrete:
            return s3.executar(
                self._fabrica_fonte(),
                normalizado,
                data_referencia=data_referencia,
                amostra_minima=parametros.amostra_minima,
                sinal_pesa_pct=parametros.sinal_pesa_pct,
                fator_cubagem=parametros.fator_cubagem,
                limites_faixa_cubagem=parametros.limites_faixa_cubagem,
                cache=self._cache_frete,
            )

        def risco() -> ResultadoRisco:
            return s4.executar(
                self._fabrica_fonte(),
                normalizado,
                data_referencia=data_referencia,
                limiares=parametros.limiares_risco,
                validade_sinal_dias=parametros.validade_sinal_dias,
                emitir_sinal=emitir_sinal,
                cache=self._cache_risco,
            )

        with ThreadPoolExecutor(max_workers=3, thread_name_prefix="amigao-sql") as pool:
            f2 = pool.submit(self._executar, S2_ETAPA, benchmark)
            f3 = pool.submit(self._executar, S3_ETAPA, frete)
            f4 = pool.submit(self._executar, S4_ETAPA, risco)
            return f2.result(), f3.result(), f4.result()

    def _etapa_ia(
        self,
        benchmark: ResultadoBenchmark,
        frete: ResultadoFrete,
        risco: ResultadoRisco,
        confianca: ResultadoConfianca,
        parametros: ParametrosAmigao,
        data_referencia: date,
        correlacao: str,
    ) -> _Executada:
        """S6. A visão é REGRA (falha vira ``falhou``). O texto nunca derruba o Card."""
        inicio = self._relogio()
        bench_d, frete_d, risco_d, conf_d = (
            benchmark.como_dict(),
            frete.como_dict(),
            risco.como_dict(),
            confianca.como_dict(),
        )
        try:
            visao = s6.montar_visao(bench_d, frete_d, risco_d, conf_d)
        except Exception as excecao:
            return self._falha_s6(inicio, type(excecao).__name__)
        try:
            explicacao = s6.explicar(
                self._gateway,
                parametros.config_llm,
                benchmark=bench_d,
                frete=frete_d,
                risco=risco_d,
                confianca=conf_d,
                data_referencia=data_referencia,
                correlacao=correlacao,
            )
        except Exception:  # defeito do adaptador ou do Gateway: o texto vira Texto_Padrao
            frases, bullets = s6.texto_padrao(visao)
            explicacao = ExplicacaoAmigao(
                frases=frases,
                bullets=bullets,
                card_resumo=visao.card_resumo(),
                tom=visao.tom,
                texto_padrao=True,
                motivo_degradacao="erro_inesperado",
            )
        degradado = explicacao.texto_padrao
        resultado: dict[str, Any] = {
            "etapa": S6_ETAPA[0],
            "subagente": S6_ETAPA[1],
            "tipo": S6_ETAPA[2],
            "status": explicacao.status_etapa,
            "duracao_ms": _milissegundos(inicio, self._relogio()),
            "motivo": (
                MOTIVO_TRILHA_POR_DEGRADACAO.get(
                    explicacao.motivo_degradacao or "", MOTIVO_CADEIA_ESGOTADA
                )
                if degradado
                else None
            ),
            "saida": explicacao.como_dict(),
        }
        return _Executada(resultado, explicacao)

    def _falha_s6(self, inicio: float, erro: str) -> _Executada:
        resultado = {
            "etapa": S6_ETAPA[0],
            "subagente": S6_ETAPA[1],
            "tipo": S6_ETAPA[2],
            "status": "falhou",
            "duracao_ms": _milissegundos(inicio, self._relogio()),
            "motivo": MOTIVO_FALHA_NA_ETAPA,
            "saida": {},
        }
        return _Executada(resultado, None, erro)


# ---------------------------------------------------------------------- montagem do corpo
def _corpo_invalido(normalizado: ResultadoNormalizacao) -> dict[str, Any]:
    """Corpo ``estado = invalido`` (Req 40.3, 40.12), como o exemplo do ``card.json``."""
    return {
        "estado": "invalido",
        "erros": [{"campo": campo, "motivo": motivo} for campo, motivo in normalizado.erros],
        "status": normalizado.status,
        "motivo_invalido": normalizado.motivo_invalido,
    }


def _corpo_analisado(
    normalizado: ResultadoNormalizacao,
    benchmark: ResultadoBenchmark,
    frete: ResultadoFrete,
    risco: ResultadoRisco,
    confianca: ResultadoConfianca,
    explicacao: ExplicacaoAmigao,
    nome_exibicao: str | None,
) -> dict[str, Any]:
    """Corpo ``estado = analisado``. Todo número vem de S1 a S5, nenhum do texto do S6."""
    cadastro: dict[str, Any] = {
        "categoria_canonica": normalizado.categoria_canonica,
        "preco_brl": normalizado.preco_brl,
        "uf_vendedor": str(normalizado.original["uf_vendedor"]).strip().upper(),
    }
    if nome_exibicao:
        cadastro["nome_exibicao"] = nome_exibicao
    bench = benchmark.como_dict()
    alvo = confianca.como_dict()
    return {
        "estado": "analisado",
        "cadastro": cadastro,
        "erros": [],
        "preco_alvo": alvo["preco_alvo"],
        "motivo_preco_alvo": alvo["motivo_preco_alvo"],
        "base_preco_alvo": alvo["base_preco_alvo"],
        "faixa": {
            "p25": bench["p25"],
            "p50": bench["p50"],
            "p75": bench["p75"],
            "posicao": bench["posicao"],
            "percentil_preco": bench["percentil_preco"],
        },
        "frete": {
            "frete_medio": float(frete.frete_medio),
            "frete_sobre_preco_pct": float(frete.frete_sobre_preco_pct),
            "sinal_pesa": frete.sinal_pesa,
        },
        "risco": {
            "classe": risco.agregado.classe,
            "confianca_rota": risco.agregado.confianca_rota,
            "destinos_alto_risco": list(risco.destinos_alto_risco),
        },
        "confianca": {
            "confianca_agente": confianca.confianca_agente,
            "motivos": [TEXTO_DO_MOTIVO[m] for m in confianca.motivos],
        },
        "limites_ativos": dict(confianca.limites_ativos),
        "texto": {"frases": list(explicacao.frases), "bullets": list(explicacao.bullets)},
        "card_resumo": dict(explicacao.card_resumo),
        "decisao": {"acao": None, "preco_final": None},
    }


def _analise_invalida(
    etapas: Sequence[_Executada], normalizado: ResultadoNormalizacao, parametros: ParametrosAmigao
) -> AnaliseAmigao:
    return AnaliseAmigao(
        etapas=tuple(e.resultado for e in etapas),
        corpo=_corpo_invalido(normalizado),
        confianca="baixa",
        n=0,
        dados_insuficientes=True,
        usa_llm=False,
        perfil_usado=None,
        fallback=False,
        texto_padrao=False,
        parametros=parametros.valores,
    )


def _analise_com_falha(etapas: Sequence[_Executada], parametros: ParametrosAmigao) -> AnaliseAmigao:
    """Análise sem Card utilizável (R-21). O Montador a recusa pela etapa ``falhou``."""
    return AnaliseAmigao(
        etapas=tuple(e.resultado for e in etapas),
        corpo={"estado": "invalido", "erros": []},
        confianca="baixa",
        n=0,
        dados_insuficientes=True,
        usa_llm=False,
        perfil_usado=None,
        fallback=False,
        texto_padrao=False,
        parametros=parametros.valores,
        falhas=tuple((e.resultado["etapa"], e.erro) for e in etapas if e.erro is not None),
    )


def _com_duracao(analise: AnaliseAmigao, duracao_ms: int) -> AnaliseAmigao:
    return replace(analise, duracao_ms=duracao_ms)


# ---------------------------------------------------------------------- interface do Orquestrador
class EnvelopeDeExecucao(Protocol):
    """O que o pipeline lê do ``Envelope`` do Orquestrador (``nucleo.orquestrador.Envelope``)."""

    @property
    def correlacao(self) -> str: ...

    @property
    def data_referencia(self) -> date: ...

    @property
    def versao_config(self) -> int: ...


class AgenteAmigao:
    """O Amigão como ``Agente`` do Orquestrador (ADR-003, regra 3).
    ``parametros_da_versao`` devolve os parâmetros da ``versao_config`` do envelope, para a
    execução inteira usar a versão fixada no início (Req 30.7), mesmo com uma recarga no meio.
    """

    def __init__(
        self,
        pipeline: PipelineAmigao,
        parametros_da_versao: Callable[[int], ParametrosAmigao],
    ) -> None:
        self._pipeline = pipeline
        self._parametros_da_versao = parametros_da_versao

    def executar(
        self,
        envelope: EnvelopeDeExecucao,
        payload: Mapping[str, Any],
        emitir_sinal: EmitirSinal,
    ) -> AnaliseAmigao:
        return self._pipeline.analisar(
            payload,
            parametros=self._parametros_da_versao(envelope.versao_config),
            data_referencia=envelope.data_referencia,
            correlacao=envelope.correlacao,
            emitir_sinal=emitir_sinal,
        )
