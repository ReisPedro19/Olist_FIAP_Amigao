"""Gerador do histórico de análises do Amigão para ``padrao_recorrente`` (tarefa 13.10).

Cada passo é a análise de um Card ``analisado`` (com ``card_id`` às vezes repetido, para a
idempotência, e ``id_formulario`` às vezes repetido, para a reanálise) ou a decisão humana do item
pendente de um seller. As chaves vêm de conjuntos pequenos para os pares (seller, categoria) se
repetirem e o limiar ser atingido. A UF de origem varia dentro do mesmo par: ela fica fora da
chave da contagem e não pode separar as análises. Nada aqui lê a data atual: o dia é um
deslocamento sobre a Data_Referencia base.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Final

from hypothesis import strategies as st

from olist.agentes.amigao.historico import LimiaresPadraoAmigao

BASE: Final = date(2018, 8, 1)
SELLERS: Final = ("3442f8959a84dea7ee197c632cb2df15", "1f50f920176fa81dab994f9023523100")
CATEGORIAS: Final = ("cama_mesa_banho", "moveis_escritorio")
UFS_ORIGEM: Final = ("SP", "RJ")
CLASSES: Final = ("baixa", "media", "alta", "alta")


def id_formulario(n: int) -> str:
    return f"0b6c4c3e-1d2a-4f8b-9c3d-{n:012x}"


@dataclass(frozen=True)
class PassoAnalise:
    card_id: str
    id_formulario: str
    seller_id: str
    categoria_canonica: str
    uf_origem: str
    classe: str
    dia: date

    def card(self) -> dict[str, Any]:
        """O mínimo do Card que o histórico lê (o resto do Card não importa para a regra)."""
        return {
            "card_id": self.card_id,
            "seller_id": self.seller_id,
            "corpo": {
                "estado": "analisado",
                "cadastro": {
                    "categoria_canonica": self.categoria_canonica,
                    "uf_vendedor": self.uf_origem,
                },
                "risco": {"classe": self.classe},
            },
        }


@dataclass(frozen=True)
class PassoDecisao:
    seller_id: str
    decisao: str


Passo = PassoAnalise | PassoDecisao


@st.composite
def passos_de_analise(draw: st.DrawFn) -> PassoAnalise:
    return PassoAnalise(
        card_id=f"card-amigao-{draw(st.integers(0, 40)):016x}",
        id_formulario=id_formulario(draw(st.integers(0, 12))),
        seller_id=draw(st.sampled_from(SELLERS)),
        categoria_canonica=draw(st.sampled_from(CATEGORIAS)),
        uf_origem=draw(st.sampled_from(UFS_ORIGEM)),
        classe=draw(st.sampled_from(CLASSES)),
        dia=BASE + timedelta(days=draw(st.integers(0, 30))),
    )


passos_de_decisao = st.builds(
    PassoDecisao,
    seller_id=st.sampled_from(SELLERS),
    decisao=st.sampled_from(("piloto_mercado", "revisao_pdca", "sem_acao")),
)

limiares_padrao = st.builds(
    LimiaresPadraoAmigao,
    janela_dias=st.integers(1, 40),
    limiar_analises_risco_alto=st.integers(1, 5),
)


def historicos_do_amigao(max_size: int = 30) -> st.SearchStrategy[list[Passo]]:
    """Sequência de análises e decisões, com as análises bem mais frequentes."""
    return st.lists(
        st.one_of(passos_de_analise(), passos_de_analise(), passos_de_analise(), passos_de_decisao),
        min_size=1,
        max_size=max_size,
    )
