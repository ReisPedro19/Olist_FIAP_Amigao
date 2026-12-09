"""O Log_Estruturado exposto à aplicação não altera nem exclui (tarefa 10.9; Req 47.5).

A prova é por inspeção da API pública: o que a aplicação recebe (``RepositorioLog``,
``RepositorioLogEmMemoria`` e ``LogEstruturado``) só acrescenta e consulta. Alteração e exclusão
existem só na porta ``ManutencaoLog``, que só a rotina de retenção (9.7) importa.
"""

from __future__ import annotations

import ast
import inspect
from pathlib import Path

from olist.api.app import criar_app
from olist.observabilidade.log_estruturado import (
    LogEstruturado,
    ManutencaoLog,
    ManutencaoLogEmMemoria,
    RepositorioLog,
    RepositorioLogEmMemoria,
)

RAIZ_SRC = Path(__file__).resolve().parents[2] / "src" / "olist"


def _publicos(tipo: object) -> set[str]:
    return {n for n in dir(tipo) if not n.startswith("_")}


def _metodos_publicos(tipo: type) -> set[str]:
    return {n for n, m in inspect.getmembers(tipo, callable) if not n.startswith("_")}


def test_porta_e_repositorio_expostos_so_acrescentam_e_consultam() -> None:
    assert _publicos(RepositorioLog) == {"anexar", "consultar"}
    assert _publicos(RepositorioLogEmMemoria) == {"anexar", "consultar"}
    assert _publicos(RepositorioLogEmMemoria()) == {"anexar", "consultar"}


def test_log_estruturado_nao_expoe_o_repositorio_nem_escrita_alem_de_registrar() -> None:
    assert _metodos_publicos(LogEstruturado) == {"registrar", "reconstituir", "consultar"}
    log = LogEstruturado(RepositorioLogEmMemoria())
    assert _publicos(log) == {"registrar", "reconstituir", "consultar"}


def test_alteracao_e_exclusao_existem_so_na_manutencao() -> None:
    assert _publicos(ManutencaoLog) == {"remover_antes_de", "anonimizar_titular"}
    assert _publicos(ManutencaoLogEmMemoria) == {"remover_antes_de", "anonimizar_titular"}
    assert not _publicos(ManutencaoLog) & _publicos(RepositorioLog)


def test_o_app_entrega_so_o_log_estruturado() -> None:
    log = LogEstruturado(RepositorioLogEmMemoria())
    app = criar_app(ambiente="demo", auth_modo="simulado", log=log)
    assert app.state.log is log
    assert _publicos(app.state.log) == {"registrar", "reconstituir", "consultar"}


def test_so_a_retencao_importa_a_manutencao_do_log() -> None:
    """Fora da definição no próprio log, só ``dados.retencao`` cita ``ManutencaoLog*``."""
    retencao = RAIZ_SRC / "dados" / "retencao.py"
    citam: set[Path] = set()
    for caminho in RAIZ_SRC.rglob("*.py"):
        arvore = ast.parse(caminho.read_text(encoding="utf-8"))
        nomes = {n.id for n in ast.walk(arvore) if isinstance(n, ast.Name)} | {
            a.name for n in ast.walk(arvore) if isinstance(n, ast.ImportFrom) for a in n.names
        }
        if any(nome.startswith("ManutencaoLog") for nome in nomes):
            citam.add(caminho.resolve())
    assert citam == {retencao}
