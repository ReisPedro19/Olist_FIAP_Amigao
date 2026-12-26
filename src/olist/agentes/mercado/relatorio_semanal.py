"""Mercado: relatório semanal às quintas-feiras e tabela ``relatorio_semanal`` (tarefas 18.6 e
18.13). Requisitos: 17.5 (quinta-feira gera o relatório para os assinantes), 16.19
(``perfil_insuficiente`` guardada junto do ranking e repetida em ``conteudo``), 17.12 (resumo da
semana em até 3 frases), 17.2, 17.3 e 17.7 (texto do S4 e guardrails) e 42.8. Property 48.
**Gatilho.** O Agendador (``nucleo.agendador``) emite ``relatorio_semanal`` quando o dia ISO da
Data_Referencia é 4. Este módulo confere de novo, pela mesma Data_Referencia (nenhum relógio nem
data atual), e só gera numa quinta-feira. Em outro dia não grava nada e o relatório mais recente
continua valendo (design, "Tratamento de erros").
**Execução.** Para cada seller com linha em ``v_mercado_assinatura``, o ``PipelineMercado`` aplica
o portão de assinatura (R-12) e, se assinante vigente, S1 a S4. Seller não assinante não gera linha.
Falha de SQL ou de REGRA sobe sem estimativa (R-21): o Orquestrador a traduz em erro interno.
Como a gravação substitui a linha, repetir a execução depois da falha é seguro.
**Gravação.** Uma linha por ``(seller_id, data_referencia, versao_config)`` no Estado (ADR-007;
migração ``003_relatorio_semanal.sql``). Gerar de novo a mesma chave substitui a linha pelo mesmo
resultado (Property 48). Junto do ``conteudo`` vão o ``ranking`` (saída do S3 no contrato), o que
``ResultadoRanking.para_log()`` reúne (16.22) e a flag ``perfil_insuficiente``. O JSON é canônico
(chaves ordenadas), então o mesmo resultado dá o mesmo texto. ``gerado_em`` vem do relógio injetado
e fica fora da comparação de conteúdo.
**Fonte única das oportunidades (18.13, R15).** A coluna ``ranking`` é a fonte das oportunidades. O
``conteudo`` gravado não repete a lista do S3: ele guarda o texto da semana (resumo, avisos,
explicações do S4, origem e janela). Na leitura, ``conteudo_de_leitura`` devolve a visão do
contrato e a rota troca ``oportunidades`` pelos Cards montados a partir de ``ranking``.
**Explicações (R20, M2 do #379).** ``explicacoes`` continua gravada no ``conteudo``, porque a rota
monta o texto dos Cards com ela. Ela sai da visão de leitura e do esquema público: o mesmo texto já
está no corpo de cada Card.
**Resumo (REGRA, sem LLM; Req 17.12).** Até 3 frases: quantas oportunidades a lista mostra, a
primeira da lista (título do S4, com o nome legível da categoria e a UF, e o número de
concorrentes) e um aviso, o de perfil incompleto ou, sem ele, o de lista curta. Lista vazia usa o
texto do motivo. Se o S3 tinha itens e o S4 não explicou nenhum, são duas frases ("não há
oportunidades para mostrar" e "o próximo relatório sai na quinta-feira"), e o total continua até 3.
Com a lista vazia, o aviso de perfil incompleto não diz que as oportunidades continuam disponíveis.
Os textos são os finais do ``designer-ux-a11y`` (revisão do #379).
Só entram números do ranking. Cada frase passa pelos guardrails do S4 (``CONTEUDOS_PROIBIDOS_S4``,
emojis, PII, número fora da entrada, uma frase por item) e por "sem exclamação". A frase da primeira
da lista reprovada (por exemplo, nome de categoria com data comemorativa) cai na versão sem o nome.
Qualquer outra frase reprovada sai do resumo, e ``frases_do_resumo`` devolve quantas saíram
(``ResumoDaSemana.descartadas``; R18, B3 do #379).
**``atingiram_piso`` (R21, M1 do #379).** Nulo quando o S3 não rodou, como em
``Oportunidades.atingiram_piso``. Na leitura, linha gravada antes da correção com 0 e motivo
``sem_carga`` ou ``sem_data_referencia`` vira nulo. Com ``amostra_insuficiente`` o 0 fica, porque o
motivo pode vir do S1 ou do S3. Valor gravado só vale se tiver a forma do contrato: ``origem`` com
``data_referencia`` e ``n_amostra``, ``janela`` com ``inicio`` e ``fim`` (B4). Senão é recalculado.
**Decisões da revisão do #379.** Registradas em ``docs/decisoes/mercado-relatorio-semanal.md`` (R16
a R21): textos finais do resumo (R16), ``origem.n_amostra`` como base das mostradas (R17), contagem
de frases descartadas (R18), forma conferida na leitura (R19), explicações fora da resposta e
produtores do contrato (R20) e ``atingiram_piso`` nulo sem S3 (R21).
**Log_Estruturado.** Cada execução do S3 grava ``para_log()`` (``mercado_s3_ranking``), sem PII: só
parâmetros, contagens e códigos. Cada relatório gravado gera ``relatorio_semanal_gravado``, com
``frases_descartadas`` (só a contagem, nunca o texto da frase).
**Privacidade.** Nada aqui toca ``cliente_pseudo``, texto de cliente ou segredo.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Final, NamedTuple, Protocol

from olist.agentes.mercado.cards import explicacoes_do_s4, ranking_guardado
from olist.agentes.mercado.pipeline import AGENTE_ID, AnaliseMercado
from olist.agentes.mercado.s3_concorrencia_ranking import TAMANHO_RANKING
from olist.agentes.mercado.s4_explicador import (
    CONTEUDOS_PROIBIDOS_S4,
    TEXTO_LISTA_VAZIA,
    aviso_da_lista,
)
from olist.llm.gateway import ConfigGuardrails, validar_texto
from olist.observabilidade.log_estruturado import LogEstruturado

#: Quinta-feira no calendário ISO (``date.isoweekday``). Mesmo valor do Agendador (Req 1.5).
DIA_ISO_DA_QUINTA_FEIRA: Final = 4
#: Janela do relatório: 7 dias que terminam na Data_Referencia, inclusive (design, 17.5).
DIAS_DA_JANELA: Final = 7
#: Req 17.12: o resumo da semana tem até 3 frases.
MAX_FRASES_DO_RESUMO: Final = 3
EVENTO_RELATORIO_GRAVADO: Final = "relatorio_semanal_gravado"
EVENTO_RELATORIO_IGNORADO: Final = "relatorio_semanal_ignorado"
EVENTO_RANKING_S3: Final = "mercado_s3_ranking"
SUBAGENTE_S3: Final = "concorrencia_ranking"
#: Textos do resumo (REGRA, pt-BR, sem número calculado por modelo). Textos finais do
#: ``designer-ux-a11y`` na revisão do #379 (``docs/decisoes/mercado-relatorio-semanal.md``, R16).
TEXTO_SEM_CARGA: Final = (
    "Os dados de vendas ainda não foram carregados, por isso não há oportunidades para sugerir."
)
TEXTO_SEM_DATA: Final = (
    "A data de referência ainda não foi definida, por isso não há oportunidades para sugerir."
)
#: S3 com itens e S4 sem nenhum explicado. São duas frases, e cada uma é um item do resumo.
TEXTO_SEM_OPORTUNIDADES_MOSTRADAS: Final = "Nesta semana não há oportunidades para mostrar."
TEXTO_PROXIMO_RELATORIO: Final = "O próximo relatório sai na quinta-feira."
#: Perfil incompleto com oportunidades na lista.
TEXTO_PERFIL_INCOMPLETO: Final = (
    "Seu histórico de vendas ainda está incompleto, mas as oportunidades continuam disponíveis."
)
#: Perfil incompleto com a lista vazia: não promete oportunidades que a lista não tem.
TEXTO_PERFIL_INCOMPLETO_SEM_LISTA: Final = "Seu histórico de vendas ainda está incompleto."
#: Lista curta (Req 17.4), em uma frase. A do corte por categoria é a mesma do aviso do S4.
TEXTO_LISTA_CURTA_POR_CORTE: Final = (
    "Outras oportunidades também tinham vendas comparáveis suficientes, "
    "mas ficaram de fora para variar as categorias."
)
TEXTO_LISTA_CURTA_SEM_OUTROS: Final = (
    "Não há outras oportunidades com vendas comparáveis suficientes, "
    "e não completamos a lista com estimativas."
)
#: Motivos do S1 com que o S3 nunca roda. ``amostra_insuficiente`` pode vir do S1 ou do S3.
MOTIVOS_SEM_S3: Final = frozenset({"sem_carga", "sem_data_referencia"})
_TEXTO_POR_MOTIVO: Final = {
    "sem_carga": TEXTO_SEM_CARGA,
    "sem_data_referencia": TEXTO_SEM_DATA,
    "amostra_insuficiente": TEXTO_LISTA_VAZIA,
}
#: Guardrails do S4 aplicados como verificação de cada frase do resumo (Req 17.7).
_GUARDRAILS_DO_RESUMO: Final = ConfigGuardrails(
    max_frases=1, conteudos_proibidos=CONTEUDOS_PROIBIDOS_S4
)
#: Chaves do ``conteudo`` na leitura, na ordem do contrato (``RelatorioSemanal.conteudo``).
#: ``oportunidades`` (Cards) é acrescentada pela rota. ``explicacoes`` fica só no gravado (M2).
CHAVES_DO_CONTEUDO: Final = (
    "data_referencia",
    "janela",
    "resumo",
    "perfil_insuficiente",
    "atingiram_piso",
    "motivo_lista_vazia",
    "aviso_lista",
    "origem",
)
#: Chaves do ``conteudo`` gravado: as da leitura e as explicações do S4, de que a rota monta o
#: texto dos Cards.
CHAVES_GRAVADAS: Final = (*CHAVES_DO_CONTEUDO, "explicacoes")


def e_quinta_feira(data_referencia: date) -> bool:
    """O relatório sai quando o dia ISO da Data_Referencia é 4 (Req 17.5, Property 48)."""
    return data_referencia.isoweekday() == DIA_ISO_DA_QUINTA_FEIRA


def _json(valor: Any) -> str:
    """JSON canônico: chaves ordenadas e sem espaços, igual a cada chamada."""
    return json.dumps(valor, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


@dataclass(frozen=True)
class LinhaRelatorio:
    """Linha de ``relatorio_semanal``. ``ranking``, ``dados_log`` e ``conteudo`` são JSON."""

    seller_id: str
    data_referencia: date
    versao_config: int
    perfil_insuficiente: bool
    ranking: str
    dados_log: str
    conteudo: str
    gerado_em: datetime


GravarRelatorio = Callable[[LinhaRelatorio], None]
"""Porta de escrita: insere ou substitui a linha da chave ``(seller_id, data_referencia,
versao_config)``. A composição a liga ao ``ArmazemRelatorioSemanal`` do Estado (ADR-007), porque
``agentes`` não importa ``dados.estado``."""


class AnalisadorDeSellers(Protocol):
    """O que o serviço usa do ``PipelineMercado``."""

    def sellers_com_assinatura(self) -> list[str]: ...
    def analisar(
        self,
        seller_id: str,
        data_referencia: date,
        versao_config: int,
        *,
        correlacao: str | None = None,
    ) -> AnaliseMercado: ...


# ----------------------------------------------------------------------------------------------
# Resumo da semana (REGRA, Req 17.12)
# ----------------------------------------------------------------------------------------------
def _plural(n: int, singular: str, plural: str) -> str:
    return f"{n} {singular if n == 1 else plural}"


def mostradas(
    oportunidades: Sequence[Mapping[str, Any]], explicacoes: Sequence[Mapping[str, Any]]
) -> list[tuple[Mapping[str, Any], Mapping[str, Any]]]:
    """Pares (oportunidade do S3, explicação do S4) na ordem do ranking. Só as que o S4 explicou:
    são as que viram Card (``cards.campos_dos_cards``)."""
    por_id = {str(e["oportunidade_id"]): e for e in explicacoes}
    return [
        (o, por_id[str(o["oportunidade_id"])])
        for o in oportunidades
        if str(o["oportunidade_id"]) in por_id
    ]


def frase_aprovada(frase: str, entrada: Mapping[str, Any]) -> bool:
    """Guardrails do S4 sobre a frase da REGRA (Req 17.7): conteúdo proibido (jargão, promessa,
    canal externo, sazonalidade), emojis, PII, número fora de ``entrada``, uma frase só e sem
    exclamação."""
    if "!" in frase:
        return False
    return validar_texto(frase, entrada, _GUARDRAILS_DO_RESUMO, campo="resumo").aprovado


def _frase_da_primeira(
    oportunidade: Mapping[str, Any], explicacao: Mapping[str, Any], entrada: Mapping[str, Any]
) -> str:
    """ "A primeira da lista é <Categoria legível> em <UF>, com N concorrente(s)." O título do S4
    já é "<Categoria legível> em <UF>". Reprovada pelos guardrails, cai na versão sem o nome."""
    concorrentes = _plural(int(oportunidade["concorrentes"]), "concorrente", "concorrentes")
    titulo = str(explicacao["titulo"]).strip().rstrip(".")
    com_nome = f"A primeira da lista é {titulo}, com {concorrentes}."
    if titulo and frase_aprovada(com_nome, entrada):
        return com_nome
    return f"A primeira da lista tem {concorrentes}."


class ResumoDaSemana(NamedTuple):
    """Frases do resumo e quantas a REGRA montou e os guardrails reprovaram (B3 do #379). A troca
    da frase da primeira da lista pela versão sem o nome não conta como descarte."""

    frases: list[str]
    descartadas: int


def frases_do_resumo(
    oportunidades: Sequence[Mapping[str, Any]],
    explicacoes: Sequence[Mapping[str, Any]],
    *,
    atingiram_piso: int | None,
    omitidas_por_corte: int,
    motivo_lista_vazia: str | None,
    perfil_insuficiente: bool,
) -> ResumoDaSemana:
    """Resumo da semana em até 3 frases (Req 17.12), a partir do ranking (contrato do S3) e das
    explicações do S4, com a contagem das frases reprovadas pelos guardrails. Determinístico: os
    mesmos dados dão as mesmas frases."""
    lista = mostradas(oportunidades, explicacoes)
    n = len(lista)
    entrada: dict[str, Any] = {"mostradas": n}
    if not lista:
        motivo = motivo_lista_vazia or "amostra_insuficiente"
        frases = (
            [TEXTO_SEM_OPORTUNIDADES_MOSTRADAS, TEXTO_PROXIMO_RELATORIO]
            if oportunidades
            else [_TEXTO_POR_MOTIVO.get(motivo, TEXTO_LISTA_VAZIA)]
        )
    else:
        primeira, explicacao = lista[0]
        entrada["concorrentes"] = int(primeira["concorrentes"])
        quantas = _plural(n, "oportunidade", "oportunidades")
        frases = [
            f"Nesta semana encontramos {quantas} com vendas comparáveis suficientes.",
            _frase_da_primeira(primeira, explicacao, entrada),
        ]
    if perfil_insuficiente:
        frases.append(TEXTO_PERFIL_INCOMPLETO if lista else TEXTO_PERFIL_INCOMPLETO_SEM_LISTA)
    elif 0 < n < TAMANHO_RANKING:
        frases.append(
            # Só o corte por categoria do S3 deixa oportunidades de fora. ``atingiram_piso`` conta
            # também os pares que o seller já vende (D-M3, opção A; correção da 18.11).
            TEXTO_LISTA_CURTA_POR_CORTE if omitidas_por_corte > 0 else TEXTO_LISTA_CURTA_SEM_OUTROS
        )
    aprovadas = [f for f in frases if frase_aprovada(f, entrada)]
    return ResumoDaSemana(aprovadas[:MAX_FRASES_DO_RESUMO], len(frases) - len(aprovadas))


def resumo(analise: AnaliseMercado) -> ResumoDaSemana:
    """Resumo da semana de uma análise (``frases_do_resumo``)."""
    ranking = analise.ranking
    return frases_do_resumo(
        [] if ranking is None else [o.como_dict() for o in ranking.oportunidades],
        explicacoes_do_s4(analise),
        atingiram_piso=None if ranking is None else ranking.atingiram_piso,
        omitidas_por_corte=0 if ranking is None else ranking.omitidas_por_corte,
        motivo_lista_vazia=analise.motivo_lista_vazia,
        perfil_insuficiente=analise.perfil_insuficiente,
    )


# ----------------------------------------------------------------------------------------------
# Conteúdo gravado e visão de leitura
# ----------------------------------------------------------------------------------------------
def _data(analise: AnaliseMercado) -> date:
    """O relatório só nasce com Data_Referencia (o Agendador a fixa no evento)."""
    if analise.data_referencia is None:
        raise ValueError("o relatório semanal exige Data_Referencia")
    return analise.data_referencia


def _conteudo(
    referencia: date,
    oportunidades: Sequence[Mapping[str, Any]],
    explicacoes: Sequence[Mapping[str, Any]],
    *,
    atingiram_piso: int | None,
    omitidas_por_corte: int,
    motivo_lista_vazia: str | None,
    perfil_insuficiente: bool,
) -> dict[str, Any]:
    lista = mostradas(oportunidades, explicacoes)
    return {
        "data_referencia": referencia.isoformat(),
        "janela": {
            "inicio": (referencia - timedelta(days=DIAS_DA_JANELA - 1)).isoformat(),
            "fim": referencia.isoformat(),
        },
        "resumo": frases_do_resumo(
            oportunidades,
            explicacoes,
            atingiram_piso=atingiram_piso,
            omitidas_por_corte=omitidas_por_corte,
            motivo_lista_vazia=motivo_lista_vazia,
            perfil_insuficiente=perfil_insuficiente,
        ).frases,
        "perfil_insuficiente": perfil_insuficiente,
        "atingiram_piso": atingiram_piso,
        "motivo_lista_vazia": motivo_lista_vazia,
        # Req 17.4: o aviso do S4 sobre a lista mostrada. Nulo sem nenhuma (o resumo já diz o
        # motivo), como ``Oportunidades.aviso_lista`` (A24 da 18.8).
        "aviso_lista": (
            aviso_da_lista(len(lista), atingiram_piso or 0, omitidas_por_corte=omitidas_por_corte)
            if lista
            else None
        ),
        # R17: base somada das oportunidades mostradas, não a base de ``atingiram_piso``. A de
        # cada uma vai no Card.
        "origem": {
            "data_referencia": referencia.isoformat(),
            "n_amostra": sum(int(o["origem"]["n_amostra"]) for o, _ in lista),
        },
        "explicacoes": [dict(e) for _, e in lista],
    }


def montar_conteudo(analise: AnaliseMercado) -> dict[str, Any]:
    """``conteudo`` gravado na quinta-feira (17.5, 17.12): janela de 7 dias, resumo, avisos,
    ``atingiram_piso``, origem e as explicações do S4 (título, dado-chave, frases, bullets e
    próximo passo). As oportunidades ficam só na coluna ``ranking`` (R15)."""
    ranking = analise.ranking
    return _conteudo(
        _data(analise),
        [] if ranking is None else [o.como_dict() for o in ranking.oportunidades],
        explicacoes_do_s4(analise),
        atingiram_piso=None if ranking is None else ranking.atingiram_piso,
        omitidas_por_corte=0 if ranking is None else ranking.omitidas_por_corte,
        motivo_lista_vazia=analise.motivo_lista_vazia,
        perfil_insuficiente=analise.perfil_insuficiente,
    )


def _e_contagem(valor: Any) -> bool:
    return isinstance(valor, int) and not isinstance(valor, bool) and valor >= 0


def _e_data(valor: Any) -> bool:
    return isinstance(valor, str) and bool(valor)


def _tipo_valido(chave: str, valor: Any) -> bool:
    """O valor gravado tem a forma do contrato (linha antiga pode trazer ``resumo`` em texto ou
    ``origem`` sem ``n_amostra``). ``janela`` e ``origem`` precisam das chaves exigidas, e
    ``atingiram_piso`` é contagem ou nulo (S3 não rodou)."""
    if chave == "resumo":
        return isinstance(valor, list) and all(isinstance(f, str) for f in valor)
    if chave == "janela":
        return (
            isinstance(valor, Mapping)
            and _e_data(valor.get("inicio"))
            and _e_data(valor.get("fim"))
        )
    if chave == "origem":
        return (
            isinstance(valor, Mapping)
            and _e_data(valor.get("data_referencia"))
            and _e_contagem(valor.get("n_amostra"))
        )
    if chave == "explicacoes":
        return isinstance(valor, list)
    if chave == "atingiram_piso":
        return valor is None or _e_contagem(valor)
    return True


def _piso_lido(valor: Any, motivo: Any) -> int | None:
    """``atingiram_piso`` nulo quando o S3 não rodou. Linha anterior à correção do #379 gravava
    0 com ``sem_carga`` ou ``sem_data_referencia``, e a leitura devolve nulo. Com
    ``amostra_insuficiente`` o 0 antigo fica: o motivo vem do S1 ou do S3, e a linha
    não diz qual."""
    if valor is None or (valor == 0 and motivo in MOTIVOS_SEM_S3):
        return None
    return valor if _e_contagem(valor) else None


def conteudo_de_leitura(
    gravado: Mapping[str, Any],
    ranking: Mapping[str, Any],
    data_referencia: date,
    perfil_insuficiente: bool,
) -> dict[str, Any]:
    """Visão de ``RelatorioSemanal.conteudo`` (sem ``oportunidades``, que a rota preenche com os
    Cards montados de ``ranking``, e sem ``explicacoes``, que ficam só no gravado). O texto
    gravado na quinta-feira vale como está. Linha antiga, da 18.6, sem algum campo (``origem``) ou
    com ``resumo`` em texto, ganha o campo calculado aqui pela mesma REGRA, a partir de
    ``ranking`` e das explicações gravadas. Chave fora do contrato (a lista ``oportunidades`` do
    S3 das linhas antigas, ``explicacoes``) não sai. A flag vem da coluna."""
    explicacoes = gravado.get("explicacoes")
    motivo = ranking.get("motivo_vazio")
    calculado = _conteudo(
        data_referencia,
        list(ranking.get("oportunidades", [])),
        list(explicacoes) if isinstance(explicacoes, list) else [],
        atingiram_piso=_piso_lido(ranking.get("atingiram_piso"), motivo),
        # A coluna ``ranking`` guarda o contrato do S3, sem ``omitidas_por_corte`` (interno,
        # Req 16.22). Só linha antiga sem o texto gravado cai aqui, e ela recebe o aviso sem corte.
        omitidas_por_corte=0,
        motivo_lista_vazia=motivo,
        perfil_insuficiente=perfil_insuficiente,
    )
    visao: dict[str, Any] = {}
    for chave in CHAVES_DO_CONTEUDO:
        valor = gravado.get(chave)
        usar_gravado = chave in gravado and chave != "perfil_insuficiente"
        visao[chave] = valor if usar_gravado and _tipo_valido(chave, valor) else calculado[chave]
    visao["atingiram_piso"] = _piso_lido(visao["atingiram_piso"], visao["motivo_lista_vazia"])
    return visao


def montar_linha(analise: AnaliseMercado, gerado_em: datetime) -> LinhaRelatorio:
    """Linha a gravar. O ranking guardado e a flag valem mesmo com a lista vazia."""
    ranking = analise.ranking
    return LinhaRelatorio(
        seller_id=analise.seller_id,
        data_referencia=_data(analise),
        versao_config=analise.versao_config,
        perfil_insuficiente=analise.perfil_insuficiente,
        ranking=_json(ranking_guardado(analise, duracoes=False)),
        dados_log=_json(None if ranking is None else ranking.para_log()),
        conteudo=_json(montar_conteudo(analise)),
        gerado_em=gerado_em,
    )


@dataclass(frozen=True)
class ResultadoRelatorioSemanal:
    """Resumo de uma execução. ``gerado`` é falso fora da quinta-feira."""

    data_referencia: date
    gerado: bool
    sellers_gravados: tuple[str, ...] = ()
    nao_assinantes: int = 0


class ServicoRelatorioSemanal:
    """Gera e grava o relatório semanal de cada assinante numa Data_Referencia de quinta-feira."""

    def __init__(
        self,
        *,
        pipeline: AnalisadorDeSellers,
        gravar: GravarRelatorio,
        log: LogEstruturado,
        relogio: Callable[[], datetime],
    ) -> None:
        self._pipeline = pipeline
        self._gravar = gravar
        self._log = log
        self._relogio = relogio

    def gerar(
        self, data_referencia: date, versao_config: int, *, correlacao: str
    ) -> ResultadoRelatorioSemanal:
        """Gera os relatórios da Data_Referencia, na ordem crescente de ``seller_id``."""
        if not e_quinta_feira(data_referencia):
            self._log.registrar(
                correlacao=correlacao,
                evento=EVENTO_RELATORIO_IGNORADO,
                agente=AGENTE_ID,
                versao_config=versao_config,
                detalhes={
                    "data_referencia": data_referencia.isoformat(),
                    "dia_iso": data_referencia.isoweekday(),
                },
            )
            return ResultadoRelatorioSemanal(data_referencia, gerado=False)
        gravados: list[str] = []
        nao_assinantes = 0
        for seller_id in self._pipeline.sellers_com_assinatura():
            analise = self._pipeline.analisar(
                seller_id, data_referencia, versao_config, correlacao=correlacao
            )
            if not analise.assinante:
                nao_assinantes += 1
                continue
            self._registrar_s3(analise, correlacao)
            self._gravar(montar_linha(analise, self._relogio()))
            self._log.registrar(
                correlacao=correlacao,
                evento=EVENTO_RELATORIO_GRAVADO,
                agente=AGENTE_ID,
                versao_config=versao_config,
                detalhes={
                    "seller_id": seller_id,
                    "data_referencia": data_referencia.isoformat(),
                    "perfil_insuficiente": analise.perfil_insuficiente,
                    "oportunidades": 0
                    if analise.ranking is None
                    else len(analise.ranking.oportunidades),
                    # B3: só a contagem das frases que os guardrails tiraram, sem o texto.
                    "frases_descartadas": resumo(analise).descartadas,
                },
                chaves_isentas=frozenset({"seller_id"}),
            )
            gravados.append(seller_id)
        return ResultadoRelatorioSemanal(data_referencia, True, tuple(gravados), nao_assinantes)

    def _registrar_s3(self, analise: AnaliseMercado, correlacao: str) -> None:
        """Req 16.22: o que ``ResultadoRanking.para_log()`` reúne, a cada execução do S3."""
        if analise.ranking is None:
            return
        self._log.registrar(
            correlacao=correlacao,
            evento=EVENTO_RANKING_S3,
            agente=AGENTE_ID,
            subagente=SUBAGENTE_S3,
            versao_config=analise.versao_config,
            resultado=analise.ranking.para_log(),
            detalhes={
                "seller_id": analise.seller_id,
                "data_referencia": _data(analise).isoformat(),
                "descartados_incompletos": analise.ranking.descartados_incompletos,
            },
            chaves_isentas=frozenset({"seller_id"}),
        )
