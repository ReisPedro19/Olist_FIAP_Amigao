"""Reativação S1 Elegibilidade, Subagente_Regra sobre SQL (tarefa 19.1; Req 18.1 a 18.8, 18.13,
20.5, 21.3, 21.4).

Contrato de saída: ``contratos/subagentes/reativacao_s1_elegibilidade.json``. Decisões e premissas:
``docs/decisoes/reativacao-s1-elegibilidade.md``.

**Precedência (design, Reativação; Property 24).** A primeira regra que casa define o motivo:

1. ``ja_comprou_mais_de_uma_vez`` (18.2): mais de um pedido até a Data_Referencia;
2. ``sem_opt_in`` (18.3, 21.3): sem linha em ``v_politica_contato`` (falha fechada), ``opt_in``
   falso, opt-out registrado (21.4) ou validade ausente;
3. ``opt_in_expirado`` (18.4): validade anterior à Data_Referencia (o dia da validade ainda vale);
4. ``reclamacao_em_aberto`` (18.5): reclamação vigente na política de contato. É bloqueio da
   janela vigente, e o S3 (tarefa 19.4) reavalia na Segunda_Janela;
5. ``categoria_sem_janela`` (18.6): sem categoria principal ou categoria sem Janela_Tipica;
6. ``atendimento_recentemente_aberto`` (18.7, 20.5): sinal ativo para o cliente.

O opt-out não é um sétimo motivo: ele revoga o Opt_In e cai na regra 2, com ``detalhe = "opt_out"``
para o Log_Estruturado. Excluído não segue para o S4, então nenhum cupom é proposto (20.5).

**Onde está o cálculo.** Contagem de pedidos, categoria principal (18.8), existência de
Janela_Tipica e fatos da política saem do SQL ``olist/dados/sql/reativacao_elegibilidade.sql``,
que lê só ``v_reativacao_pedido``, ``v_reativacao_item`` e ``v_politica_contato``. A precedência
é REGRA, sem LLM. Nada aqui ou no SQL lê ``review_score`` ou texto de avaliação (18.13,
Property 58).

**Sinal (20.5, 20.14).** ``atendimento_recentemente_aberto`` chega como lista de sinais já
validados pelo Barramento (o armazém de sinais recebidos fica com o pipeline). O sinal gerado
na Data_Referencia ``d`` vale de ``d`` até ``d + validade`` inclusive e expira no dia seguinte, a
mesma regra do ``valido_ate`` do ``risco_logistico_alto`` do Amigão. Sinal com data posterior à
Data_Referencia não vale. A validade vem do parâmetro
``amigao.sinais.validade_atendimento_recentemente_aberto_dias`` (D-O2, Req 48.2) e é argumento
obrigatório, sem valor literal aqui.

**Validade da reclamação (#405, 20.14).** ``v_politica_contato`` marca ``reclamacao_em_aberto`` para
caso ``aberto``, ``em_tratamento`` ou ``escalado`` e traz ``reclamacao_desde``, a Data_Referencia da
última mudança de estado. A reclamação vale de ``reclamacao_desde`` até ``reclamacao_desde +
validade`` inclusive, com a mesma validade e a mesma regra do sinal. Sem data (caso anterior à
migração 009), vale sempre: falha fechada. Decisão provisória em
``docs/decisoes/ciclo-do-caso-review.md``.

**Sem PII e sem data atual.** O cliente aparece só como ``cliente_pseudo``. A Data_Referencia é
argumento. O módulo não registra log e nenhuma exceção carrega pseudônimo.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Final, Literal

from olist.agentes.comum.pseudonimo import PADRAO
from olist.dados.repositorio import FonteConsulta

CONSULTA: Final = "reativacao_elegibilidade"
TIPO_SINAL: Final = "atendimento_recentemente_aberto"
DESTINO_SINAL: Final = "reativacao"

Motivo = Literal[
    "ja_comprou_mais_de_uma_vez",
    "sem_opt_in",
    "opt_in_expirado",
    "reclamacao_em_aberto",
    "categoria_sem_janela",
    "atendimento_recentemente_aberto",
]
#: Ordem da precedência (design, Reativação). A primeira que casa define o motivo.
PRECEDENCIA: Final[tuple[Motivo, ...]] = (
    "ja_comprou_mais_de_uma_vez",
    "sem_opt_in",
    "opt_in_expirado",
    "reclamacao_em_aberto",
    "categoria_sem_janela",
    "atendimento_recentemente_aberto",
)
#: Detalhe do ``sem_opt_in`` para o Log_Estruturado. Fica fora do contrato.
Detalhe = Literal["sem_linha_politica", "opt_out", "opt_in_falso", "validade_ausente"]


class ErroElegibilidade(RuntimeError):
    """Configuração, sinal ou resultado do SQL fora do esperado. Sem dado de cliente na mensagem."""


@dataclass(frozen=True)
class ParametrosElegibilidade:
    """Parametro_Calibravel do S1: validade do sinal ``atendimento_recentemente_aberto`` (30 dias,
    provisório, D-O2, F-D4)."""

    validade_atendimento_dias: int

    def __post_init__(self) -> None:
        valor = self.validade_atendimento_dias
        if isinstance(valor, bool) or not isinstance(valor, int) or valor < 1:
            raise ValueError("validade_atendimento_dias deve ser inteiro maior ou igual a 1")

    @classmethod
    def de_valores(cls, valores_amigao: Mapping[str, Any]) -> ParametrosElegibilidade:
        """Valores efetivos do Amigão (``ConfiguracaoEfetiva.valores``), onde a D-O2 guarda o
        parâmetro ``sinais.validade_atendimento_recentemente_aberto_dias``."""
        try:
            valor = valores_amigao["sinais"]["validade_atendimento_recentemente_aberto_dias"]
        except (KeyError, TypeError) as erro:
            raise ErroElegibilidade("A configuração efetiva não tem a validade do sinal.") from erro
        if isinstance(valor, bool) or not isinstance(valor, int):
            raise ErroElegibilidade("A validade do sinal deve ser um inteiro.")
        return cls(valor)


@dataclass(frozen=True)
class FatosCliente:
    """Uma linha do SQL do S1: o que a precedência precisa saber do cliente."""

    cliente_pseudo: str
    n_pedidos: int
    categoria_principal: str | None
    categoria_tem_janela: bool
    tem_politica: bool
    opt_in: bool
    opt_in_validade: date | None
    opt_out: bool
    reclamacao_em_aberto: bool
    #: Data da última mudança de estado da reclamação (#405). ``None``: sem prazo (falha fechada).
    reclamacao_desde: date | None = None

    @classmethod
    def de_linha(cls, linha: Mapping[str, Any]) -> FatosCliente:
        try:
            validade = linha["opt_in_validade"]
            if validade is not None and not isinstance(validade, date):
                raise TypeError("opt_in_validade")
            # Coluna ausente (fonte antiga) vale como sem data: a reclamação não vence.
            desde = linha.get("reclamacao_desde")
            if desde is not None and (isinstance(desde, datetime) or not isinstance(desde, date)):
                raise TypeError("reclamacao_desde")
            return cls(
                cliente_pseudo=str(linha["cliente_pseudo"]),
                n_pedidos=int(linha["n_pedidos"]),
                categoria_principal=None
                if linha["categoria_principal"] is None
                else str(linha["categoria_principal"]),
                categoria_tem_janela=bool(linha["categoria_tem_janela"]),
                tem_politica=bool(linha["tem_politica"]),
                opt_in=bool(linha["opt_in"]),
                opt_in_validade=validade,
                opt_out=bool(linha["opt_out"]),
                reclamacao_em_aberto=bool(linha["reclamacao_em_aberto"]),
                reclamacao_desde=desde,
            )
        except (KeyError, TypeError, ValueError) as erro:
            raise ErroElegibilidade(
                "A consulta de elegibilidade devolveu linha inválida."
            ) from erro


@dataclass(frozen=True)
class ResultadoElegibilidade:
    """Saída do S1. ``como_dict`` segue o contrato; ``detalhe`` só vai ao Log_Estruturado."""

    cliente_pseudo: str
    elegivel: bool
    motivo_exclusao: Motivo | None
    categoria_principal: str | None
    detalhe: Detalhe | None = None
    categoria_tem_janela: bool = False

    @property
    def reavaliar_na_segunda_janela(self) -> bool:
        """``reclamacao_em_aberto`` bloqueia só a janela vigente (18.5): o S3 agenda a reavaliação
        na Segunda_Janela, em vez de tratar o cliente como excluído definitivo. Só há Segunda_Janela
        quando a categoria principal existe e tem Janela_Tipica (18.6, D-19.6-1). Sem ela, o
        cliente continua excluído por ``reclamacao_em_aberto`` (a precedência não muda) e não segue
        para o S2. ``categoria_tem_janela`` vale ``False`` por omissão: na dúvida, não reavalia."""
        return (
            self.motivo_exclusao == "reclamacao_em_aberto"
            and self.categoria_principal is not None
            and self.categoria_tem_janela
        )

    def como_dict(self) -> dict[str, Any]:
        return {
            "cliente_pseudo": self.cliente_pseudo,
            "elegivel": self.elegivel,
            "motivo_exclusao": self.motivo_exclusao,
            "categoria_principal": self.categoria_principal,
        }


def _sem_opt_in(fatos: FatosCliente) -> Detalhe | None:
    if not fatos.tem_politica:
        return "sem_linha_politica"
    if fatos.opt_out:
        return "opt_out"
    if not fatos.opt_in:
        return "opt_in_falso"
    if fatos.opt_in_validade is None:
        return "validade_ausente"
    return None


def reclamacao_vigente(
    em_aberto: bool,
    desde: date | None,
    *,
    data_referencia: date,
    validade_dias: int | None,
) -> bool:
    """Reclamação em aberto que ainda bloqueia o contato na Data_Referencia (#405, 18.5, 20.14).

    Vale de ``desde`` até ``desde + validade_dias`` inclusive, como o sinal
    ``atendimento_recentemente_aberto``. ``desde`` ou ``validade_dias`` nulos: sem prazo, vale
    sempre (falha fechada). Data de mudança posterior à Data_Referencia também vale (o caso existe
    no Estado, então o bloqueio não some por causa da data).
    """
    if not em_aberto:
        return False
    if desde is None or validade_dias is None:
        return True
    return data_referencia <= desde + timedelta(days=validade_dias)


def decidir(
    fatos: FatosCliente,
    *,
    data_referencia: date,
    atendimento_ativo: bool,
    validade_reclamacao_dias: int | None = None,
) -> ResultadoElegibilidade:
    """REGRA pura do S1: aplica a precedência do design aos fatos de um cliente.

    ``validade_reclamacao_dias`` é o prazo da reclamação em aberto (#405). ``None``: sem prazo.
    """
    detalhe = _sem_opt_in(fatos)
    reclamacao = reclamacao_vigente(
        fatos.reclamacao_em_aberto,
        fatos.reclamacao_desde,
        data_referencia=data_referencia,
        validade_dias=validade_reclamacao_dias,
    )
    motivo: Motivo | None
    if fatos.n_pedidos > 1:
        motivo, detalhe = "ja_comprou_mais_de_uma_vez", None
    elif detalhe is not None:
        motivo = "sem_opt_in"
    elif fatos.opt_in_validade is not None and fatos.opt_in_validade < data_referencia:
        motivo = "opt_in_expirado"
    elif reclamacao:
        motivo = "reclamacao_em_aberto"
    elif fatos.categoria_principal is None or not fatos.categoria_tem_janela:
        motivo = "categoria_sem_janela"
    elif atendimento_ativo:
        motivo = "atendimento_recentemente_aberto"
    else:
        motivo = None
    return ResultadoElegibilidade(
        cliente_pseudo=fatos.cliente_pseudo,
        elegivel=motivo is None,
        motivo_exclusao=motivo,
        categoria_principal=fatos.categoria_principal,
        detalhe=detalhe,
        categoria_tem_janela=fatos.categoria_principal is not None and fatos.categoria_tem_janela,
    )


def atendimentos_ativos(
    sinais: Iterable[Mapping[str, Any]], *, data_referencia: date, validade_dias: int
) -> frozenset[str]:
    """``cliente_pseudo`` com ``atendimento_recentemente_aberto`` ativo na Data_Referencia (20.14).

    Ativo quando ``d <= Data_Referencia <= d + validade_dias``, com ``d`` a Data_Referencia de
    geração do sinal. Outros tipos de sinal são ignorados. Sinal deste tipo sem pseudônimo válido
    ou sem data válida levanta ``ErroElegibilidade``: o pipeline responde ``ERRO_INTERNO`` (R-21)
    em vez de liberar um cliente que deveria estar bloqueado.
    """
    ativos: set[str] = set()
    limite = timedelta(days=validade_dias)
    for sinal in sinais:
        if sinal.get("tipo") != TIPO_SINAL:
            continue
        payload = sinal.get("payload")
        pseudo = payload.get("cliente_pseudo") if isinstance(payload, Mapping) else None
        if (
            sinal.get("destino") != DESTINO_SINAL
            or not isinstance(pseudo, str)
            or not PADRAO.fullmatch(pseudo)
        ):
            raise ErroElegibilidade("Sinal atendimento_recentemente_aberto fora do contrato.")
        try:
            gerado = date.fromisoformat(str(sinal.get("data_referencia")))
        except ValueError as erro:
            raise ErroElegibilidade("Sinal atendimento_recentemente_aberto sem data.") from erro
        if gerado <= data_referencia <= gerado + limite:
            ativos.add(pseudo)
    return frozenset(ativos)


def avaliar(
    fonte: FonteConsulta,
    *,
    data_referencia: date,
    parametros: ParametrosElegibilidade,
    sinais: Iterable[Mapping[str, Any]],
    cliente_pseudo: str | None = None,
) -> tuple[ResultadoElegibilidade, ...]:
    """S1 Elegibilidade (Req 18.1): avalia os Clientes Únicos com pedido até a Data_Referencia.

    ``cliente_pseudo`` nulo avalia todos (``agendador_diario``). Um valor avalia só esse cliente
    (``pedido_entregue``) e vai ao SQL como parâmetro. A saída sai em ordem de ``cliente_pseudo``.
    """
    if not isinstance(data_referencia, date) or isinstance(data_referencia, datetime):
        raise ValueError("data_referencia é obrigatória e deve ser uma data, sem hora")
    if cliente_pseudo is not None and not PADRAO.fullmatch(cliente_pseudo):
        raise ValueError("cliente_pseudo fora do formato cp1_<32 hex>")
    ativos = atendimentos_ativos(
        sinais, data_referencia=data_referencia, validade_dias=parametros.validade_atendimento_dias
    )
    linhas = fonte.consultar(
        CONSULTA, {"data_referencia": data_referencia, "cliente_pseudo": cliente_pseudo}
    )
    resultados = []
    for linha in linhas:
        fatos = FatosCliente.de_linha(linha)
        resultados.append(
            decidir(
                fatos,
                data_referencia=data_referencia,
                atendimento_ativo=fatos.cliente_pseudo in ativos,
                validade_reclamacao_dias=parametros.validade_atendimento_dias,
            )
        )
    return tuple(resultados)


def contagem_por_motivo(resultados: Iterable[ResultadoElegibilidade]) -> dict[str, int]:
    """Quantidade de clientes por motivo (``elegivel`` para os elegíveis), na ordem da
    precedência. Só números: serve ao resumo e ao Log_Estruturado sem pseudônimo."""
    contagem: dict[str, int] = {"elegivel": 0, **dict.fromkeys(PRECEDENCIA, 0)}
    for r in resultados:
        contagem[r.motivo_exclusao or "elegivel"] += 1
    return contagem
