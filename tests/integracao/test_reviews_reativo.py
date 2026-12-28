"""Caminho reativo do Reviews na aplicação real: avaliação do dia vira caso e Card (Req 15.1, 15.5;
R-06, F-D1; pendência P1 da tarefa 23.6).

Base de ``tests/api/apoio_reviews.py`` com avaliações a mais em ``order_reviews``. Modo_Simulado,
sem rede e sem data atual: a varredura é pedida pela Data_Referencia da carga. Os pedidos ``n >= 6``
foram entregues no prazo, então só o caminho reativo abre caso para eles.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Final

import duckdb
import pytest

import olist.composicao as composicao
from olist.nucleo.acoes import RepositorioCardsEmMemoria
from tests.api.apoio_reviews import (
    CABECALHO_SELLER,
    DATA_REFERENCIA,
    SELLER,
    criar_base_do_reviews,
    order_id,
)
from tests.api.cliente_asgi import ClienteAsgi
from tests.api.contratos import erros_de_esquema

CASOS: Final = "/v1/reviews/casos"
NO_DIA: Final = datetime.combine(DATA_REFERENCIA, datetime.min.time()) + timedelta(hours=9)
EMAIL: Final = "cliente.ficticio@exemplo.com.br"
CPF: Final = "123.456.789-09"

Avaliacao = tuple[str, str, int, str | None, str | None, datetime]


def _avaliacao(
    n: int, nota: int, mensagem: str | None = None, *, em: datetime = NO_DIA
) -> Avaliacao:
    return (f"rev{n:029d}", order_id(n), nota, None, mensagem, em)


class App:
    def __init__(self, app: Any) -> None:
        self.app = app
        self.cliente = ClienteAsgi(app)

    def varrer(self) -> Any:
        return self.app.state.servico_reviews.varrer_dia(DATA_REFERENCIA)

    def reativos(self) -> list[dict[str, Any]]:
        resposta = self.cliente.get(f"{CASOS}?tipo=avaliacao", cabecalhos=CABECALHO_SELLER)
        assert resposta.status == 200, resposta.corpo
        itens: list[dict[str, Any]] = resposta.json()["itens"]
        return itens

    def eventos(self, nome: str) -> list[Any]:
        return [e for e in self.app.state.log.consultar() if e.evento == nome]


@pytest.fixture
def subir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    def fabrica(*avaliacoes: Avaliacao) -> App:
        banco = tmp_path / "carga.duckdb"
        criar_base_do_reviews(banco)
        con = duckdb.connect(str(banco))
        for linha in avaliacoes:
            con.execute("INSERT INTO order_reviews VALUES (?, ?, ?, ?, ?, ?, NULL)", list(linha))
        con.close()
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("OLIST_BANCO", str(banco))
        monkeypatch.setenv("OLIST_ESTADO_DIR", str(tmp_path / "estado"))
        monkeypatch.setenv("OLIST_AMBIENTE", "demo")
        monkeypatch.setenv("OLIST_AUTH_MODO", "simulado")
        cards = RepositorioCardsEmMemoria()
        monkeypatch.setattr(composicao, "RepositorioCardsEmMemoria", lambda: cards)
        return App(composicao.app_do_ambiente([SELLER]))

    return fabrica


def test_avaliacao_de_uma_estrela_sem_comentario_abre_caso_reativo_sem_s1(subir: Any) -> None:
    app = subir(_avaliacao(6, 1))
    resultado = app.varrer()
    assert resultado.falhas == 0
    (card,) = app.reativos()
    assert erros_de_esquema("esquema_card/card.json", card) == []
    corpo = card["corpo"]
    assert (corpo["modo"], corpo["tipo"], corpo["order_id"]) == (
        "reativo",
        "avaliacao",
        order_id(6),
    )
    assert corpo["caso_id"] == f"caso-avaliacao-{order_id(6)}"
    assert corpo["classificacao"]["origem"] == "ia"
    trilha = {e["etapa"]: e for e in card["trilha"]}
    assert "S1" not in trilha, "o S1 só detecta atraso (modo proativo)"
    assert trilha["S3"]["status"] == "ok"  # Req 12.6: comentário vazio, a REGRA responde


def test_avaliacao_com_pii_chega_mascarada_ao_card_e_fora_do_log(subir: Any) -> None:
    mensagem = f"Produto quebrado. Meu e-mail é {EMAIL} e o CPF {CPF}."
    app = subir(_avaliacao(7, 2, mensagem))
    assert app.varrer().falhas == 0
    (card,) = app.reativos()
    assert erros_de_esquema("esquema_card/card.json", card) == []
    texto = card["corpo"]["mensagem_cliente"]
    assert EMAIL not in texto and CPF not in texto and "<mascarado>" in texto
    registro = repr(app.app.state.log.consultar())
    assert EMAIL not in registro and CPF not in registro and "quebrado" not in registro


def test_nota_alta_sem_comentario_fica_so_no_log(subir: Any) -> None:
    app = subir(_avaliacao(8, 5), _avaliacao(9, 4, "   "))
    assert app.varrer().falhas == 0
    assert app.reativos() == []
    assert sorted(e.detalhes["nota"] for e in app.eventos("avaliacao_sem_caso")) == [4, 5]


def test_nota_alta_com_comentario_abre_caso_f_d1(subir: Any) -> None:
    app = subir(_avaliacao(10, 5, "Chegou antes do prazo, obrigado."))
    assert app.varrer().falhas == 0
    (card,) = app.reativos()
    assert card["corpo"]["order_id"] == order_id(10)


def test_avaliacao_de_outro_dia_nao_e_evento_e_a_varredura_e_idempotente(subir: Any) -> None:
    app = subir(_avaliacao(6, 1), _avaliacao(11, 1, em=NO_DIA - timedelta(days=1)))
    primeira = app.varrer()
    ids = [c["card_id"] for c in app.reativos()]
    assert [c["corpo"]["order_id"] for c in app.reativos()] == [order_id(6)]
    segunda = app.varrer()
    assert (primeira.eventos, primeira.falhas) == (segunda.eventos, segunda.falhas)
    assert [c["card_id"] for c in app.reativos()] == ids
    abertos = [e.detalhes["caso_id"] for e in app.eventos("caso_aberto")]
    assert len(abertos) == len(set(abertos))
