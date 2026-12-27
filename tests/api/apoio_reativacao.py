"""Apoio dos testes da API da Reativação (tarefa 20.4).

Monta o ``ServicoReativacao`` em Modo_Simulado com o pipeline real (S1 a S6 e o Grupo_Controle de
verdade, com a configuração real de ``config/agentes/reativacao.yaml``) sobre uma fonte falsa:
``FonteFalsa`` devolve as linhas que as consultas SQL da Reativação devolveriam, para o teste
controlar recência, Janela_Tipica, coorte, Opt_In e Alçada. As consultas reais são exercitadas em
``tests/composicao/test_reativacao_app.py`` e no teste ``dataset``. A Data_Referencia e a versão
são injetadas: nada lê a data atual, e nada usa rede ou credencial.
"""

from __future__ import annotations

import copy
import itertools
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

from olist.agentes.reativacao import grupo_controle as gc
from olist.agentes.reativacao.pipeline import CaixaDeSinais, PipelineReativacao
from olist.agentes.reativacao.s3_agendador import ContadorMensagensEmMemoria
from olist.api.montador_card import MontadorCard
from olist.api.rotas.reativacao import ServicoReativacao
from olist.composicao.acoes import montar_config_validador_mensagem
from olist.composicao.reativacao import montar_parametros_da_reativacao
from olist.dados.categoria_canonica import ler_nomes
from olist.dados.sinteticos import ConfigSinteticos, ler_config
from olist.llm.adaptadores.simulado import AdaptadorSimulado
from olist.llm.cofre import CofreAmbiente
from olist.llm.gateway import GatewayLLM
from olist.nucleo.acoes import RepositorioCardsEmMemoria
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria

RAIZ: Final = Path(__file__).resolve().parents[2]
REF: Final = date(2018, 8, 20)
INSTANTE: Final = datetime(2018, 8, 20, 12, tzinfo=UTC)
SELLER: Final = "seller_001"
SAL: Final = "sal-de-teste-do-grupo-controle-0123456789"
CHAVE_PSEUDONIMO: Final = "chave-de-teste-dos-pseudonimos-0123456789"
CHAVE_ID: Final = "abcdef012345"
#: Proporção do controle da configuração real (0,10): 1.000 baldes.
LIMIAR_BALDES: Final = 1000
CATEGORIA: Final = "cama_mesa_banho"


def pseudo(n: int) -> str:
    return f"cp1_{n:032x}"


def grupo_de(p: str) -> str:
    return gc.grupo_do_cliente(p, SAL.encode("utf-8"), LIMIAR_BALDES)


@lru_cache(maxsize=1)
def _pseudos_por_grupo() -> dict[str, tuple[str, ...]]:
    grupos: dict[str, list[str]] = {"tratamento": [], "controle": []}
    for n in range(1, 2000):
        p = pseudo(n)
        grupos[grupo_de(p)].append(p)
    return {g: tuple(v) for g, v in grupos.items()}


def tratamento(n: int) -> str:
    """O ``n``-ésimo pseudônimo (a partir de 0) que o sal de teste põe no tratamento."""
    return _pseudos_por_grupo()["tratamento"][n]


def controle(n: int) -> str:
    """O ``n``-ésimo pseudônimo (a partir de 0) que o sal de teste põe no controle."""
    return _pseudos_por_grupo()["controle"][n]


@dataclass(frozen=True)
class Categoria:
    """Uma linha de ``reativacao_segmentacao_categoria``. Score = recompra / coorte."""

    nome: str
    inicio_dias: int = 10
    fim_dias: int = 60
    n_coorte: int = 100
    n_recompra: int = 20


@dataclass(frozen=True)
class Cliente:
    """O que as consultas da Reativação devolvem de um cliente."""

    pseudo: str
    categoria: str = CATEGORIA
    recencia: int = 20
    n_pedidos: int = 1
    opt_in: bool = True
    validade: date = date(2019, 1, 1)
    opt_out: bool = False
    reclamacao: bool = False
    tem_politica: bool = True
    valor: Decimal = Decimal("100.00")


@dataclass
class FonteFalsa:
    """``FonteConsulta`` da Reativação com linhas prontas. ``bloqueados`` simula opt-out gravado
    depois da fila (só em ``v_politica_contato``). ``falhar`` faz uma consulta levantar."""

    clientes: Sequence[Cliente]
    categorias: Sequence[Categoria] = (Categoria(CATEGORIA),)
    coocorrencias: Sequence[Mapping[str, Any]] = ()
    alcada: tuple[str, str, int] = ("10.00", "50.00", 5)
    seller_id: str = SELLER
    bloqueados: set[str] = field(default_factory=set)
    falhar: str | None = None
    consultas: list[str] = field(default_factory=list)

    def consultar(self, nome: str, parametros: Mapping[str, object]) -> list[dict[str, Any]]:
        self.consultas.append(nome)
        if nome == self.falhar:
            raise RuntimeError("falha de SQL")
        if nome == "reativacao_carteira":
            return [{"cliente_pseudo": c.pseudo} for c in self.clientes]
        if nome == "reativacao_elegibilidade":
            alvo = parametros.get("cliente_pseudo")
            return [self._fatos(c) for c in self.clientes if alvo in (None, c.pseudo)]
        if nome == "reativacao_segmentacao_categoria":
            return [
                {
                    "categoria_canonica": k.nome,
                    "n_janela": 10,
                    "inicio_dias": k.inicio_dias,
                    "fim_dias": k.fim_dias,
                    "n_coorte": k.n_coorte,
                    "n_recompra": k.n_recompra,
                }
                for k in self.categorias
            ]
        if nome == "reativacao_segmentacao_cliente":
            return [
                {
                    "cliente_pseudo": c.pseudo,
                    "recencia_dias": c.recencia,
                    "frequencia": c.n_pedidos,
                    "valor": c.valor,
                    "mediana_valor": Decimal("100.00"),
                }
                for c in self.clientes
            ]
        if nome == "reativacao_oferta_coocorrencia":
            return [dict(c) for c in self.coocorrencias]
        raise AssertionError(f"consulta inesperada: {nome}")

    def ler(
        self,
        visao: str,
        colunas: Sequence[str] | None = None,
        filtros: Mapping[str, object] | None = None,
    ) -> list[dict[str, Any]]:
        if visao == "v_reativacao_cupom":
            piso, teto, disponiveis = self.alcada
            return [
                {
                    "seller_id": self.seller_id,
                    "piso": Decimal(piso),
                    "teto": Decimal(teto),
                    "disponiveis": disponiveis,
                    "origem": "sintetico",
                }
            ]
        if visao == "v_politica_contato":
            alvo = (filtros or {}).get("cliente_pseudo")
            return [self._politica(c) for c in self.clientes if c.pseudo == alvo]
        raise AssertionError(f"visão inesperada: {visao}")

    def _fatos(self, c: Cliente) -> dict[str, Any]:
        return {
            "cliente_pseudo": c.pseudo,
            "n_pedidos": c.n_pedidos,
            "categoria_principal": c.categoria,
            "categoria_tem_janela": any(k.nome == c.categoria for k in self.categorias),
            "tem_politica": c.tem_politica,
            "opt_in": c.opt_in,
            "opt_in_validade": c.validade,
            "opt_out": c.opt_out,
            "reclamacao_em_aberto": c.reclamacao,
        }

    def _politica(self, c: Cliente) -> dict[str, Any]:
        bloqueado = c.pseudo in self.bloqueados
        return {
            "cliente_pseudo": c.pseudo,
            "opt_in": c.opt_in and not bloqueado,
            "opt_in_validade": c.validade,
            "opt_out": c.opt_out or bloqueado,
            "reclamacao_em_aberto": c.reclamacao,
        }


def configuracao_viva(*, habilitado: bool = True, ia_habilitada: bool = True) -> ConfiguracaoViva:
    """Configuração viva com os arquivos reais de ``config/``."""
    conjunto = carregar_conjunto()
    reativacao = copy.deepcopy(conjunto.agentes["reativacao"])
    reativacao["habilitado"] = habilitado
    conjunto.agentes["reativacao"] = reativacao
    conjunto.global_["ia_habilitada"] = ia_habilitada
    viva = ConfiguracaoViva(ServicoVersoes(RepositorioVersoesEmMemoria(), lambda: INSTANTE))
    viva.iniciar(conjunto, "carga-inicial")
    return viva


@lru_cache(maxsize=1)
def sinteticos() -> ConfigSinteticos:
    return ler_config(RAIZ / "config" / "sinteticos.yaml")


class ArmazemDoTeste(gc.ArmazemGrupoEmMemoria):
    """``grupo_reativacao`` em memória que também responde ``tem_controle``."""

    def tem_controle(self, cliente_pseudo: str) -> bool:
        return any(
            chave[0] == cliente_pseudo and linha["grupo"] == "controle"
            for chave, linha in self.linhas.items()
        )


@dataclass
class Montagem:
    servico: ServicoReativacao
    pipeline: PipelineReativacao
    fonte: FonteFalsa
    cards: RepositorioCardsEmMemoria
    repositorio_log: RepositorioLogEmMemoria
    configuracao: ConfiguracaoViva
    armazem: ArmazemDoTeste
    contador: ContadorMensagensEmMemoria
    caixa: CaixaDeSinais
    mensagens: dict[str, dict[str, Any]]
    marca: list[int]
    assinantes: set[str]

    def eventos(self, tipo: str) -> list[Any]:
        return [e for e in self.repositorio_log.consultar() if e.evento == tipo]


def montar(
    fonte: FonteFalsa,
    *,
    configuracao: ConfiguracaoViva | None = None,
    assinantes: Iterable[str] = (SELLER,),
    gateway: GatewayLLM | None = None,
    cofre: Mapping[str, str] | None = None,
    referencia: Callable[[], date] = lambda: REF,
) -> Montagem:
    viva = configuracao if configuracao is not None else configuracao_viva()
    repositorio_log = RepositorioLogEmMemoria()
    log = LogEstruturado(repositorio_log, lambda: INSTANTE)
    armazem = ArmazemDoTeste()
    contador = ContadorMensagensEmMemoria()
    caixa = CaixaDeSinais()
    quem_assina = set(assinantes)
    dados = sinteticos()
    nomes = ler_nomes()
    pipeline = PipelineReativacao(
        fabrica_fonte=lambda: fonte,
        gateway=gateway if gateway is not None else GatewayLLM({"simulado": AdaptadorSimulado()}),
        parametros_da_versao=montar_parametros_da_reativacao(viva),
        grupo=gc.GrupoControleReativacao(
            armazem=armazem,
            log=log,
            cofre=CofreAmbiente(
                dict(cofre)
                if cofre is not None
                else {"REATIVACAO_SALT": SAL, "PSEUDONIMO_CHAVE": CHAVE_PSEUDONIMO}
            ),
            chave_id=lambda: CHAVE_ID,
        ),
        contador=contador,
        tem_controle=armazem.tem_controle,
        assinante=lambda seller, _data: seller in quem_assina,
        sinais=caixa.sinais,
        templates=dados.templates,
        canal="email",
        config_validador=montar_config_validador_mensagem(dados.termos, nomes),
        nomes_categoria=nomes,
        relogio_monotonico=itertools.count().__next__,
    )
    cards = RepositorioCardsEmMemoria()
    mensagens: dict[str, dict[str, Any]] = {}
    marca = [0]
    servico = ServicoReativacao(
        analisador=pipeline,
        montador=MontadorCard(log),
        log=log,
        repositorio_cards=cards,
        ler_mensagens=lambda ids: {i: mensagens[i] for i in ids if i in mensagens},
        data_referencia=referencia,
        versao_config=lambda: viva.vigente().versao,
        agente_habilitado=lambda: viva.vigente().esta_habilitado("reativacao"),
        modo_simulado=lambda: True,
        marca_do_estado=lambda: (marca[0], caixa.versao),
    )
    return Montagem(
        servico,
        pipeline,
        fonte,
        cards,
        repositorio_log,
        viva,
        armazem,
        contador,
        caixa,
        mensagens,
        marca,
        quem_assina,
    )


def sinal_atendimento(cliente: str, *, destino: str = "reativacao") -> dict[str, Any]:
    """``atendimento_recentemente_aberto`` já validado pelo Barramento (contrato do sinal)."""
    return {
        "tipo": "atendimento_recentemente_aberto",
        "origem": "reviews_alertas",
        "destino": destino,
        "data_referencia": REF.isoformat(),
        "versao_config": 1,
        "correlacao": "c-sinal",
        "payload": {"cliente_pseudo": cliente, "caso_id": "caso-x", "motivo": "atraso"},
    }


def servico_de_contrato(*, habilitado: bool = True) -> ServicoReativacao:
    """Serviço do teste de contrato: ``tratamento(0)`` elegível com a janela aberta,
    ``controle(0)`` no controle e ``tratamento(1)`` excluído (``ja_comprou_mais_de_uma_vez``)."""
    fonte = FonteFalsa(
        [
            Cliente(tratamento(0)),
            Cliente(controle(0)),
            Cliente(tratamento(1), n_pedidos=2),
        ]
    )
    return montar(fonte, configuracao=configuracao_viva(habilitado=habilitado)).servico
