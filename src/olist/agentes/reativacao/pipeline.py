"""Reativação: pipeline S1 a S6 de um seller, fila ordenada e preparo da mensagem (tarefa 20.4;
Req 43.1, 43.2, 43.9, 43.11, 48.5, 18.x, 19.x, 22.11; R-16, D-A3; ADR-008).

Decisões e premissas: ``docs/decisoes/reativacao-api.md``. O módulo não lê configuração, relógio
de parede nem data atual: recebe os parâmetros por ``versao_config`` (``ParametrosReativacao``),
as fontes e portas por injeção e a Data_Referencia como argumento. Nenhum limiar, termo ou
prompt mora aqui. Quem monta as peças de produção é ``olist.composicao.reativacao``.

**Análise do seller (``analisar``), na ordem do design (R-16):**

1. Portão de assinatura do Olist Plus (F-D2, padrão provisório "sim"): quem não assina não roda.
2. Carteira: os Clientes Únicos cujo seller dono é este (consulta ``reativacao_carteira``).
3. Sinais do Barramento filtrados por ``destino = reativacao`` antes do S1 (B5 do S1): o S1
   recusa sinal do tipo certo com outro destino, e o filtro mantém a falha fechada só para sinal
   fora do contrato.
4. S1 Elegibilidade, S2 Segmentacao (elegíveis e bloqueados por reclamação), Grupo_Controle
   (grava ``grupo_reativacao`` e loga cada cliente de controle) e S3 Agendador só sobre o
   tratamento, com o ``ContadorMensagensDoMes`` real (R-17).
5. Fila (D-A3, Req 43.11): os elegíveis do tratamento por abertura da janela da mais próxima à
   mais distante (data crescente: as janelas abertas vêm antes das futuras e, entre as abertas,
   a que abriu primeiro e fecha primeiro), depois ``score_propensao`` decrescente e, por fim,
   ``cliente_pseudo`` crescente, para a ordem ser total e determinística. O controle nunca entra.
   Os excluídos (motivo do S1) seguem por ``cliente_pseudo``. Clientes do Grupo_Controle
   elegíveis nunca aparecem; a lista de excluídos traz todos os excluídos do S1, sem distinguir o
   grupo (RAPI-P7). Do controle elegível só sai a quantidade (``controle``).

**Preparo da mensagem (``preparar_mensagem``).** S4, S5 e S6 rodam só para um cliente da fila,
quando o seller abre a mensagem (``GET /v1/reativacao/mensagens/{cliente_pseudo}``). Preparar a
fila inteira custaria uma chamada de LLM por cliente e gastaria o Orcamento_LLM sem o seller pedir
(medição em ``docs/decisoes/reativacao-api.md``). Nenhum Card nasce para cliente do controle
(X1: conferido de novo em ``grupo_reativacao``), sem Opt_In (B5 do S5: ``v_politica_contato``
relida na hora) ou com mensagem reprovada pelo S6 (Req 19.16).

Falha de SQL ou de REGRA sobe sem estimativa (R-21). O S5 degrada sozinho para o Texto_Padrao.
Privacidade: só ``cliente_pseudo``. O ``detalhe`` do S1 nunca sai daqui.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import threading
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Final, Protocol

from olist.agentes.comum.pseudonimo import PADRAO, VARIAVEL_CHAVE
from olist.agentes.comum.templates import TemplateAprovado
from olist.agentes.reativacao import cards
from olist.agentes.reativacao import s1_elegibilidade as s1
from olist.agentes.reativacao import s2_segmentacao as s2
from olist.agentes.reativacao import s3_agendador as s3
from olist.agentes.reativacao import s4_oferta as s4
from olist.agentes.reativacao import s5_redator as s5
from olist.agentes.reativacao import s6_validador as s6
from olist.agentes.reativacao.acoes import verificar_contato
from olist.agentes.reativacao.grupo_controle import (
    CofreSal,
    ErroGrupoControle,
    ParametrosGrupoControle,
    ResultadoGrupoControle,
)
from olist.dados.repositorio import FonteConsulta
from olist.llm.gateway import ConfigLLM, GatewayLLM

AGENTE_ID: Final = "reativacao"
DESTINO_SINAIS: Final = "reativacao"
CONSULTA_CARTEIRA: Final = "reativacao_carteira"
PREFIXO_CARD: Final = "card-reativacao-"
PREFIXO_MENSAGEM: Final = "msg-reativacao-"
AGENTE_REVIEWS: Final = "reviews_alertas"
#: Agente que originou cada motivo de exclusão (``ItemFilaReativacao.origem_exclusao``). A
#: reclamação em aberto e o atendimento aberto vêm do Reviews + Alertas (política de contato e
#: sinal). Os demais são da própria Reativação. O opt-out cai em ``sem_opt_in`` e fica com a
#: Reativação: o ``detalhe`` que diria quem o registrou não sai do S1.
ORIGEM_POR_MOTIVO: Final[Mapping[str, str]] = {
    "reclamacao_em_aberto": AGENTE_REVIEWS,
    "atendimento_recentemente_aberto": AGENTE_REVIEWS,
}
#: Chaves do resumo de agendamento: sem motivo (a mensagem pode ser preparada) e os motivos do S3
#: que um elegível do tratamento pode ter (``reclamacao_em_aberto`` já é exclusão do S1).
SEM_MOTIVO_AGENDAMENTO: Final = "mensagem_disponivel"
MOTIVOS_AGENDAMENTO: Final = ("janela_fechada", "ja_enviado_no_mes")
_MSG_SAL_IGUAL: Final = "o sal do Grupo_Controle não pode ser a {chave}: gere outro valor"


class ConfiguracaoReativacaoInvalida(ValueError):
    """A configuração efetiva da Reativação não tem o que o pipeline precisa."""


class ErroPipelineReativacao(RuntimeError):
    """Entrada fora do esperado. Sem dado de cliente na mensagem."""


# ------------------------------------------------------------------------------- parâmetros
@dataclass(frozen=True)
class ParametrosReativacao:
    """Parâmetros de S1 a S5 lidos da configuração efetiva de uma ``versao_config`` (Req 48.2)."""

    elegibilidade: s1.ParametrosElegibilidade
    segmentacao: s2.ParametrosSegmentacao
    grupo: ParametrosGrupoControle
    agendador: s3.ParametrosAgendador
    oferta: s4.ParametrosOferta
    config_llm: ConfigLLM = field(repr=False)

    @classmethod
    def de_configuracao(
        cls,
        valores: Mapping[str, Any],
        valores_amigao: Mapping[str, Any],
        perfis: Sequence[Mapping[str, Any]],
        termos_proibidos: tuple[str, ...] = (),
        *,
        valores_subagentes: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> ParametrosReativacao:
        """``valores`` são os efetivos da Reativação com ``ia_habilitada`` (``valores_llm``). A
        validade do sinal de atendimento fica na configuração do Amigão (D-O2, S1-P7).

        ``valores_subagentes`` traz os efetivos de cada Subagente_IA por nome, para valer o
        ``llm.perfil`` que o Console_Admin mostra no subagente (Req 29.2, 29.8). Ausente, vale o
        do agente.
        """
        try:
            return cls(
                elegibilidade=s1.ParametrosElegibilidade.de_valores(valores_amigao),
                segmentacao=s2.ParametrosSegmentacao.de_valores(valores),
                grupo=ParametrosGrupoControle.de_valores(valores),
                agendador=s3.ParametrosAgendador.de_valores(valores),
                oferta=s4.ParametrosOferta.de_valores(valores),
                config_llm=ConfigLLM.de_valores(
                    (valores_subagentes or {}).get(s5.SUBAGENTE_ID, valores),
                    {str(p["id"]): p for p in perfis},
                    termos_proibidos,
                ),
            )
        except (KeyError, TypeError, AttributeError, ValueError, RuntimeError) as erro:
            raise ConfiguracaoReativacaoInvalida(
                "A configuração efetiva da Reativação está incompleta."
            ) from erro


# --------------------------------------------------------------------------- sinais e sal
class CaixaDeSinais:
    """Sinais entregues pelo Barramento ao destino ``reativacao`` (consumidor registrado pela
    raiz de composição). Guarda só os que têm esse destino e conta as entregas: a contagem entra
    na chave da análise guardada, então um atendimento novo invalida a fila. Em memória: some no
    reinício, como a Fila de Análise Humana."""

    def __init__(self) -> None:
        self._sinais: list[dict[str, Any]] = []
        self._trava = threading.Lock()

    def receber(self, sinal: Mapping[str, Any]) -> None:
        if sinal.get("destino") != DESTINO_SINAIS:
            return
        with self._trava:
            self._sinais.append(dict(sinal))

    def sinais(self) -> tuple[dict[str, Any], ...]:
        with self._trava:
            return tuple(self._sinais)

    @property
    def versao(self) -> int:
        with self._trava:
            return len(self._sinais)


def do_destino(sinais: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """B5 do S1: só os sinais com ``destino = reativacao`` chegam ao S1."""
    return [s for s in sinais if isinstance(s, Mapping) and s.get("destino") == DESTINO_SINAIS]


class _Segredo(Protocol):
    def revelar(self) -> str: ...


class CofreComPresenca(CofreSal, Protocol):
    def presente(self, nome: str) -> bool: ...


#: Mensagem fixa do ``chave_id`` (ADR-007), a mesma de ``olist.dados.pseudonimo``. ``agentes`` não
#: importa ``dados.pseudonimo`` (ADR-003); ``tests/api/test_reativacao.py`` compara os dois valores.
MENSAGEM_CHAVE_ID: Final = b"olist.chave_id.v1"
TAMANHO_CHAVE_ID: Final = 12

LeitorChaveId = Callable[[], str | None]
"""``chave_id`` da carga publicada (versão da ``PSEUDONIMO_CHAVE``), ou ``None`` sem carga."""


def _iguais(cofre: CofreComPresenca, nome_sal: str) -> bool:
    if not (cofre.presente(nome_sal) and cofre.presente(VARIAVEL_CHAVE)):
        return False
    sal = cofre.obter(nome_sal).revelar().encode("utf-8")
    chave = cofre.obter(VARIAVEL_CHAVE).revelar().encode("utf-8")
    return hmac.compare_digest(sal, chave)


def _sal_e_a_chave_da_carga(cofre: CofreComPresenca, nome_sal: str, chave_id: str | None) -> bool:
    """``HMAC(sal, MENSAGEM_CHAVE_ID)[:12]`` igual ao ``chave_id`` da carga: o sal é a chave que
    pseudonimizou a carga, mesmo sem a ``PSEUDONIMO_CHAVE`` no ambiente."""
    if chave_id is None or not cofre.presente(nome_sal):
        return False
    sal = cofre.obter(nome_sal).revelar().encode("utf-8")
    versao = hmac.new(sal, MENSAGEM_CHAVE_ID, hashlib.sha256).hexdigest()[:TAMANHO_CHAVE_ID]
    return hmac.compare_digest(versao.encode("ascii"), chave_id.encode("ascii", "replace"))


def conferir_sal_distinto(
    cofre: CofreComPresenca, nome_sal: str, chave_id: str | None = None
) -> None:
    """B4 do Grupo_Controle: recusa o sal do experimento igual à ``PSEUDONIMO_CHAVE``. Quem
    conhece a chave dos pseudônimos reproduziria o sorteio. Duas conferências (RAPI-P15): o valor
    da ``PSEUDONIMO_CHAVE`` do Cofre, quando os dois segredos existem, e a versão do sal contra o
    ``chave_id`` da carga, que não depende da chave estar no ambiente. Só os NOMES vão à
    mensagem. O sal ausente falha no próprio Grupo_Controle."""
    if _iguais(cofre, nome_sal) or _sal_e_a_chave_da_carga(cofre, nome_sal, chave_id):
        raise ErroGrupoControle(_MSG_SAL_IGUAL.format(chave=VARIAVEL_CHAVE))


class CofreDoSal:
    """``CofreSal`` que repete a conferência do B4 a cada leitura do sal: o Cofre lê o ambiente a
    cada chamada, então uma troca de valor depois da subida também é recusada. ``chave_id`` lê a
    versão da chave da carga vigente a cada leitura (uma carga nova também é conferida)."""

    def __init__(self, cofre: CofreComPresenca, chave_id: LeitorChaveId | None = None) -> None:
        self._cofre = cofre
        self._chave_id = chave_id

    def obter(self, nome: str) -> _Segredo:
        chave_id = None if self._chave_id is None else self._chave_id()
        conferir_sal_distinto(self._cofre, nome, chave_id)
        return self._cofre.obter(nome)


# ----------------------------------------------------------------------------- fila (REGRA)
def identificador_da_mensagem(
    seller_id: str, cliente_pseudo: str, data_referencia: date
) -> tuple[str, str]:
    """``(card_id, mensagem_id)``: um Card por seller, cliente e mês civil da Data_Referencia
    (RAPI-P5). O limite mensal (R-17) é por mês civil: no mesmo mês, o Card aprovado ou rejeitado
    continua o mesmo e a fila não sugere outro. 16 hexadecimais do SHA-256 da tripla."""
    texto = f"{seller_id}|{cliente_pseudo}|{data_referencia:%Y-%m}"
    resumo = hashlib.sha256(texto.encode("utf-8")).hexdigest()[:16]
    return PREFIXO_CARD + resumo, PREFIXO_MENSAGEM + resumo


def abertura_da_janela(agendado: s3.ResultadoAgendador, segmento: s2.ResultadoSegmentacao) -> date:
    """Data de abertura da janela de contato (Req 43.9): ``proximo_disparo`` quando a janela 1
    ainda não abriu (``janela_fechada``) e, com a janela aberta, a abertura da janela vigente
    ``k`` (``ultima_compra + janela(k).inicio``, pendência do S3 para a 20.4)."""
    if agendado.motivo == "janela_fechada" and agendado.proximo_disparo is not None:
        return agendado.proximo_disparo
    inicio = s3.janela(agendado.k, segmento.inicio_dias, segmento.fim_dias)[0]
    return agendado.ultima_compra + timedelta(days=inicio)


@dataclass(frozen=True)
class ItemFila:
    """Um cliente da fila (``ItemFilaReativacao``), só por ``cliente_pseudo``. ``card_id`` é o
    identificador que o Card terá: a API o publica só quando o Card existe."""

    cliente_pseudo: str
    card_id: str | None = None
    abertura_janela: date | None = None
    cluster_rfm: str | None = None
    categoria_principal: str | None = None
    score_propensao: float | None = None
    inicio_dias: int | None = None
    fim_dias: int | None = None
    motivo_exclusao: str | None = None
    origem_exclusao: str | None = None
    motivo_agendamento: str | None = None

    @property
    def elegivel(self) -> bool:
        return self.motivo_exclusao is None

    @property
    def prepara_mensagem(self) -> bool:
        return self.elegivel and self.motivo_agendamento is None

    def chave_ordem(self) -> list[Any]:
        """D-A3: abertura crescente, ``score_propensao`` decrescente e ``cliente_pseudo``. Os
        excluídos, só por ``cliente_pseudo``. Lista JSON, para o cursor da página."""
        if not self.elegivel:
            return [self.cliente_pseudo]
        abertura = "" if self.abertura_janela is None else self.abertura_janela.isoformat()
        return [abertura, -float(self.score_propensao or 0.0), self.cliente_pseudo]

    def como_dict(self) -> dict[str, Any]:
        item: dict[str, Any] = {
            "cliente_pseudo": self.cliente_pseudo,
            "card_id": self.card_id,
            "estado": None,
            "abertura_janela": None
            if self.abertura_janela is None
            else self.abertura_janela.isoformat(),
            "motivo_exclusao": self.motivo_exclusao,
            "origem_exclusao": self.origem_exclusao,
        }
        if self.categoria_principal is not None:
            item["categoria_principal"] = self.categoria_principal
        if self.elegivel:
            item["cluster_rfm"] = self.cluster_rfm
            item["score_propensao"] = self.score_propensao
            item["janela"] = {"inicio_dias": self.inicio_dias, "fim_dias": self.fim_dias}
            item["motivo_agendamento"] = self.motivo_agendamento
        return item


def ordenar_elegiveis(itens: Iterable[ItemFila]) -> tuple[ItemFila, ...]:
    """D-A3 (Req 43.11, 48.5): ordem total e determinística da fila de elegíveis."""
    return tuple(sorted(itens, key=ItemFila.chave_ordem))


def ordenar_excluidos(itens: Iterable[ItemFila]) -> tuple[ItemFila, ...]:
    return tuple(sorted(itens, key=lambda i: i.cliente_pseudo))


class CursorInvalido(ValueError):
    """O cursor não é um valor que a fila emitiu para este ``status`` (400 na rota)."""


STATUS_FILA: Final = ("elegivel", "excluido")
#: Estados da mensagem no resumo: ``sem_mensagem`` quando o Card ainda não existe.
ESTADOS_DO_RESUMO: Final = (
    "sem_mensagem",
    "sugerida",
    "aprovada",
    "rejeitada",
    "contato_confirmado",
    "indisponivel",
)


def codificar_cursor(status: str, chave: Sequence[Any]) -> str:
    """Cursor opaco: o ``status`` e a chave de ordem do último item da página, em JSON
    base64url. Não depende da posição: a página seguinte começa no primeiro item de chave maior."""
    bruto = json.dumps([status, list(chave)], separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(bruto).decode("ascii").rstrip("=")


def _chave_valida(chave: Any, status: str) -> bool:
    if not isinstance(chave, list):
        return False
    if status == "excluido":
        return len(chave) == 1 and isinstance(chave[0], str)
    return (
        len(chave) == 3
        and isinstance(chave[0], str)
        and isinstance(chave[1], int | float)
        and not isinstance(chave[1], bool)
        and isinstance(chave[2], str)
    )


def decodificar_cursor(cursor: str, status: str) -> list[Any]:
    """A chave do cursor. ``CursorInvalido`` se não é um valor emitido para este ``status``."""
    try:
        valor = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
    except (ValueError, UnicodeDecodeError):
        raise CursorInvalido("cursor não reconhecido") from None
    if not (isinstance(valor, list) and len(valor) == 2 and valor[0] == status):
        raise CursorInvalido("cursor não reconhecido")
    if not _chave_valida(valor[1], status):
        raise CursorInvalido("cursor não reconhecido")
    return list(valor[1])


def _com_estado(item: ItemFila, estados: Mapping[str, str]) -> dict[str, Any]:
    """``como_dict`` com o ``card_id`` e o ``estado`` só quando o Card existe."""
    corpo = item.como_dict()
    estado = estados.get(item.card_id or "")
    corpo["card_id"] = item.card_id if estado is not None else None
    corpo["estado"] = estado
    return corpo


# --------------------------------------------------------------------------------- análise
@dataclass(frozen=True)
class AnaliseReativacao:
    """O que S1 a S3 e o Grupo_Controle produziram para a carteira de um seller."""

    seller_id: str
    data_referencia: date
    versao_config: int
    assinante: bool
    elegiveis: tuple[ItemFila, ...] = ()
    excluidos: tuple[ItemFila, ...] = ()
    controle: int = 0
    duracoes_ms: Mapping[str, int] = field(default_factory=dict)
    #: Resultados por ``cliente_pseudo`` dos elegíveis do tratamento, para o preparo da mensagem.
    _s1: Mapping[str, s1.ResultadoElegibilidade] = field(default_factory=dict, repr=False)
    _s2: Mapping[str, s2.ResultadoSegmentacao] = field(default_factory=dict, repr=False)
    _s3: Mapping[str, s3.ResultadoAgendador] = field(default_factory=dict, repr=False)

    def item(self, cliente_pseudo: str) -> ItemFila | None:
        """O item elegível do cliente, ou ``None`` (excluído, controle ou fora da carteira)."""
        return next((i for i in self.elegiveis if i.cliente_pseudo == cliente_pseudo), None)

    def card_ids(self) -> list[str]:
        """``card_id`` que cada elegível terá, para a API ler o estado das mensagens de uma vez."""
        return [i.card_id for i in self.elegiveis if i.card_id is not None]

    def fila(
        self,
        status: str,
        *,
        limite: int,
        cursor: str | None,
        estados: Mapping[str, str],
    ) -> dict[str, Any]:
        """Página da fila (``FilaReativacao`` sem ``seller_id`` e ``data_referencia``).
        ``estados`` é o estado do Card por ``card_id``: só o Card que existe é publicado.
        Levanta ``CursorInvalido``."""
        if status not in STATUS_FILA:
            raise CursorInvalido("status desconhecido")
        itens = self.elegiveis if status == "elegivel" else self.excluidos
        inicio = 0
        if cursor is not None:
            chave = decodificar_cursor(cursor, status)
            inicio = next((n for n, i in enumerate(itens) if i.chave_ordem() > chave), len(itens))
        fatia = itens[inicio : inicio + limite]
        tem_mais = inicio + limite < len(itens)
        return {
            "itens": [_com_estado(i, estados) for i in fatia],
            "total": len(itens),
            "proximo_cursor": codificar_cursor(status, fatia[-1].chave_ordem())
            if tem_mais and fatia
            else None,
        }

    def por_motivo_exclusao(self) -> dict[str, int]:
        """Excluídos por motivo do S1, sempre com todos os motivos (``ResumoReativacao`` 1.11.0
        exige as seis chaves, também para o não assinante, com zero)."""
        return _contagem(s1.PRECEDENCIA, (str(i.motivo_exclusao) for i in self.excluidos))

    def por_agendamento(self) -> dict[str, int]:
        """Elegíveis do tratamento pela situação do S3, sempre com as três chaves."""
        return _contagem(
            (SEM_MOTIVO_AGENDAMENTO, *MOTIVOS_AGENDAMENTO),
            (i.motivo_agendamento or SEM_MOTIVO_AGENDAMENTO for i in self.elegiveis),
        )

    def resumo(self, estados: Mapping[str, str]) -> dict[str, Any]:
        """Só quantidades (R-16, Req 22.6): elegíveis do tratamento, excluídos e controle, os
        excluídos por motivo, os elegíveis por agendamento e por estado da mensagem."""
        return {
            "elegiveis": len(self.elegiveis),
            "excluidos": len(self.excluidos),
            "controle": self.controle,
            "por_motivo_exclusao": self.por_motivo_exclusao(),
            "por_agendamento": self.por_agendamento(),
            "por_estado_mensagem": _contagem(
                ESTADOS_DO_RESUMO,
                (estados.get(i.card_id or "", "sem_mensagem") for i in self.elegiveis),
            ),
        }

    def para_log(self) -> dict[str, Any]:
        """Só quantidades (R-16): nada de pseudônimo."""
        return {
            "elegiveis": len(self.elegiveis),
            "excluidos": len(self.excluidos),
            "controle": self.controle,
            "por_motivo_exclusao": self.por_motivo_exclusao(),
            "por_agendamento": self.por_agendamento(),
        }


@dataclass(frozen=True)
class MensagemPreparada:
    """Resultado do preparo: ``item`` são os campos do Card (``cards.campos_do_card``) ou
    ``None``, com o ``motivo`` e os detalhes para o Log_Estruturado (sem texto e sem PII)."""

    item: Mapping[str, Any] | None
    motivo: str | None = None
    detalhes_log: Mapping[str, Any] = field(default_factory=dict)


class GrupoControle(Protocol):
    """``GrupoControleReativacao``: atribui, grava e loga o controle."""

    def __call__(
        self,
        clientes: Iterable[str],
        *,
        data_referencia: date,
        parametros: ParametrosGrupoControle,
        correlacao: str,
        versao_config: int | None = None,
    ) -> ResultadoGrupoControle: ...


FabricaFonte = Callable[[], FonteConsulta]
"""Uma fonte do agente ``reativacao`` por uso, com ``v_politica_contato`` criada no cursor."""


def _contagem(chaves: Iterable[str], valores: Iterable[str]) -> dict[str, int]:
    contagem = dict.fromkeys(chaves, 0)
    for valor in valores:
        contagem[valor] = contagem.get(valor, 0) + 1
    return contagem


class PipelineReativacao:
    """S1 a S6 da Reativação para um seller, com tudo o que muda injetado."""

    def __init__(
        self,
        *,
        fabrica_fonte: FabricaFonte,
        gateway: GatewayLLM,
        parametros_da_versao: Callable[[int], ParametrosReativacao],
        grupo: GrupoControle,
        contador: s3.ContadorMensagensDoMes,
        tem_controle: Callable[[str], bool],
        assinante: Callable[[str, date], bool],
        sinais: Callable[[], Sequence[Mapping[str, Any]]],
        templates: Sequence[TemplateAprovado],
        canal: str,
        config_validador: s6.ConfigValidadorMensagem,
        nomes_categoria: Mapping[str, str] | None = None,
        relogio_monotonico: Callable[[], float] | None = None,
    ) -> None:
        self._fabrica_fonte = fabrica_fonte
        self._gateway = gateway
        self._parametros_da_versao = parametros_da_versao
        self._grupo = grupo
        self._contador = contador
        self._tem_controle = tem_controle
        self._assinante = assinante
        self._sinais = sinais
        self._templates = tuple(templates)
        self._canal = canal
        self._config_s6 = config_validador
        self._nomes = dict(nomes_categoria or {})
        self._relogio = relogio_monotonico

    # ------------------------------------------------------------------------ análise
    def carteira(
        self, fonte: FonteConsulta, seller_id: str, data_referencia: date
    ) -> frozenset[str]:
        """Clientes cujo seller dono é ``seller_id`` na Data_Referencia (RAPI-P2)."""
        linhas = fonte.consultar(
            CONSULTA_CARTEIRA, {"data_referencia": data_referencia, "seller_id": seller_id}
        )
        pseudos = frozenset(str(linha["cliente_pseudo"]) for linha in linhas)
        if any(PADRAO.fullmatch(p) is None for p in pseudos):
            raise ErroPipelineReativacao("A carteira trouxe cliente sem pseudônimo.")
        return pseudos

    def analisar(
        self,
        seller_id: str,
        data_referencia: date,
        versao_config: int,
        *,
        correlacao: str,
    ) -> AnaliseReativacao:
        """Portão, carteira, S1, S2, Grupo_Controle e S3. Ver o docstring do módulo."""
        parametros = self._parametros_da_versao(versao_config)
        if not self._assinante(seller_id, data_referencia):
            return AnaliseReativacao(seller_id, data_referencia, versao_config, assinante=False)
        fonte = self._fabrica_fonte()
        duracoes: dict[str, int] = {}
        inicio = self._agora()
        carteira = self.carteira(fonte, seller_id, data_referencia)
        r1 = tuple(
            r
            for r in s1.avaliar(
                fonte,
                data_referencia=data_referencia,
                parametros=parametros.elegibilidade,
                sinais=do_destino(self._sinais()),
            )
            if r.cliente_pseudo in carteira
        )
        inicio = self._marcar(duracoes, "S1", inicio)
        r2 = s2.segmentar(
            fonte,
            data_referencia=data_referencia,
            parametros=parametros.segmentacao,
            clientes=[r for r in r1 if s2.segmentavel(r)],
        )
        inicio = self._marcar(duracoes, "S2", inicio)
        grupo = self._grupo(
            [r.cliente_pseudo for r in r2],
            data_referencia=data_referencia,
            parametros=parametros.grupo,
            correlacao=correlacao,
            versao_config=versao_config,
        )
        tratamento = frozenset(grupo.tratamento)
        controle = frozenset(grupo.controle)
        s1_por = {r.cliente_pseudo: r for r in r1}
        s2_por = {r.cliente_pseudo: r for r in r2}
        agendados = s3.agendar(
            [
                s3.EntradaAgendador.de_etapas(s1_por[r.cliente_pseudo], r)
                for r in r2
                if r.cliente_pseudo in tratamento
            ],
            data_referencia=data_referencia,
            parametros=parametros.agendador,
            contador=self._contador,
            grupo=grupo,
        )
        self._marcar(duracoes, "S3", inicio)
        s3_por = {a.cliente_pseudo: a for a in agendados if s1_por[a.cliente_pseudo].elegivel}
        elegiveis = ordenar_elegiveis(
            self._item_elegivel(seller_id, data_referencia, s2_por[p], a) for p, a in s3_por.items()
        )
        excluidos = ordenar_excluidos(
            ItemFila(
                cliente_pseudo=r.cliente_pseudo,
                categoria_principal=r.categoria_principal,
                motivo_exclusao=r.motivo_exclusao,
                origem_exclusao=ORIGEM_POR_MOTIVO.get(str(r.motivo_exclusao), AGENTE_ID),
            )
            for r in r1
            if not r.elegivel
        )
        return AnaliseReativacao(
            seller_id=seller_id,
            data_referencia=data_referencia,
            versao_config=versao_config,
            assinante=True,
            elegiveis=elegiveis,
            excluidos=excluidos,
            controle=sum(1 for p in controle if s1_por[p].elegivel),
            duracoes_ms=duracoes,
            _s1={p: s1_por[p] for p in s3_por},
            _s2={p: s2_por[p] for p in s3_por},
            _s3=s3_por,
        )

    @staticmethod
    def _item_elegivel(
        seller_id: str,
        data_referencia: date,
        segmento: s2.ResultadoSegmentacao,
        agendado: s3.ResultadoAgendador,
    ) -> ItemFila:
        card_id, _ = identificador_da_mensagem(seller_id, segmento.cliente_pseudo, data_referencia)
        return ItemFila(
            cliente_pseudo=segmento.cliente_pseudo,
            card_id=card_id,
            abertura_janela=abertura_da_janela(agendado, segmento),
            cluster_rfm=segmento.cluster_rfm,
            categoria_principal=segmento.categoria_principal,
            score_propensao=segmento.score_propensao,
            inicio_dias=segmento.inicio_dias,
            fim_dias=segmento.fim_dias,
            motivo_agendamento=agendado.motivo,
        )

    # ------------------------------------------------------------------------ mensagem
    def preparar_mensagem(
        self,
        analise: AnaliseReativacao,
        cliente_pseudo: str,
        *,
        correlacao: str,
        estado_gravado: str | None = None,
        texto_gravado: str | None = None,
    ) -> MensagemPreparada:
        """S4, S5 e S6 de um cliente da fila e os campos do Card. ``item = None`` (sem Card) fora
        da fila, com a janela fechada ou o limite mensal, no controle, sem contato liberado na
        política, sem template ou com a mensagem reprovada pelo S6."""
        agendado = analise._s3.get(cliente_pseudo)
        if agendado is None:
            return MensagemPreparada(None, "fora_da_fila")
        if not agendado.prepara_mensagem and estado_gravado is None:
            return MensagemPreparada(None, str(agendado.motivo))
        if self._tem_controle(cliente_pseudo):
            return MensagemPreparada(None, "grupo_controle")
        eleg, segmento = analise._s1[cliente_pseudo], analise._s2[cliente_pseudo]
        referencia = analise.data_referencia
        fonte = self._fabrica_fonte()
        parametros = self._parametros_da_versao(analise.versao_config)
        bloqueio = verificar_contato(
            fonte, cliente_pseudo, referencia, parametros.elegibilidade.validade_atendimento_dias
        )
        if bloqueio is not None:
            return MensagemPreparada(None, "contato_bloqueado", {"contato_bloqueio": bloqueio})
        duracoes = dict(analise.duracoes_ms)
        inicio = self._agora()
        oferta = s4.ofertar(
            fonte,
            data_referencia=referencia,
            parametros=parametros.oferta,
            entradas=[_entrada_oferta(eleg, agendado, analise.seller_id)],
        )[0]
        inicio = self._marcar(duracoes, "S4", inicio)
        redacao = s5.redigir(
            self._gateway,
            parametros.config_llm,
            oferta=oferta,
            categoria_principal=eleg.categoria_principal,
            canal=self._canal,
            templates=self._templates,
            nomes_categoria=self._nomes,
            correlacao=correlacao,
        )
        inicio = self._marcar(duracoes, "S5", inicio)
        detalhes: dict[str, Any] = {"s4": oferta.como_dict(), "s5": redacao.detalhes_log()}
        validacao = None
        if redacao.saida is not None:
            validacao = s6.validar_saida_do_s5(redacao.saida, oferta=oferta, config=self._config_s6)
            detalhes["s6"] = validacao.detalhes_log()
        self._marcar(duracoes, "S6", inicio)
        if oferta.tipo != "indisponivel" and validacao is None:
            return MensagemPreparada(None, "sem_mensagem", detalhes)
        if validacao is not None and not validacao.valida:
            return MensagemPreparada(None, "mensagem_reprovada", detalhes)
        card_id, mensagem_id = identificador_da_mensagem(
            analise.seller_id, cliente_pseudo, referencia
        )
        item = cards.campos_do_card(
            card_id=card_id,
            mensagem_id=mensagem_id,
            data_referencia=referencia,
            s1=eleg,
            s2=segmento,
            s3=agendado,
            oferta=oferta,
            s5=redacao,
            validacao=validacao,
            duracoes_ms=duracoes,
            amostra_minima=parametros.segmentacao.amostra_minima,
            frequencia_mensal_max=parametros.agendador.frequencia_mensal_max,
            estado_gravado=estado_gravado,
            texto_gravado=texto_gravado,
        )
        return MensagemPreparada(item, None, detalhes)

    # ------------------------------------------------------------------------ relógio
    def _agora(self) -> float:
        return 0.0 if self._relogio is None else self._relogio()

    def _marcar(self, duracoes: dict[str, int], etapa: str, inicio: float) -> float:
        fim = self._agora()
        duracoes[etapa] = max(0, round((fim - inicio) * 1000))
        return fim


def _entrada_oferta(
    eleg: s1.ResultadoElegibilidade, agendado: s3.ResultadoAgendador, seller_id: str
) -> s4.EntradaOferta:
    """``EntradaOferta.de_etapas`` exige o S3 liberado. Com o estado gravado (limite mensal já
    atingido pelo próprio Card), a oferta do Card é refeita com a categoria do S1."""
    if agendado.prepara_mensagem:
        return s4.EntradaOferta.de_etapas(eleg, agendado, seller_id=seller_id)
    if eleg.categoria_principal is None:
        raise ErroPipelineReativacao("Cliente elegível sem categoria principal.")
    return s4.EntradaOferta(eleg.cliente_pseudo, eleg.categoria_principal, seller_id)


__all__ = [
    "AGENTE_ID",
    "CONSULTA_CARTEIRA",
    "DESTINO_SINAIS",
    "MENSAGEM_CHAVE_ID",
    "ORIGEM_POR_MOTIVO",
    "AnaliseReativacao",
    "CaixaDeSinais",
    "CofreDoSal",
    "ConfiguracaoReativacaoInvalida",
    "CursorInvalido",
    "ErroPipelineReativacao",
    "ItemFila",
    "LeitorChaveId",
    "MensagemPreparada",
    "ParametrosReativacao",
    "PipelineReativacao",
    "abertura_da_janela",
    "codificar_cursor",
    "conferir_sal_distinto",
    "decodificar_cursor",
    "do_destino",
    "identificador_da_mensagem",
    "ordenar_elegiveis",
    "ordenar_excluidos",
]
