"""Teste de arquitetura das camadas do ADR-003 (tarefa 3.7; Req 36.6, 48.9).

Duas verificações estáticas sobre ``src/olist/``, só com o módulo ``ast`` da biblioteca padrão:

1. Matriz "quem chama quem" do ADR-003: imports entre camadas, restrições de submódulo,
   bibliotecas restritas a uma camada (duckdb, FastAPI, SDK de provedor, pydantic-settings),
   isolamento entre agentes, Orquestrador sem importar agentes (regra 2) e relógio do sistema
   (regra 8). Cada violação informa arquivo, linha e import.
2. Nível N3 do critério 48.9: não existe caminho de código para enviar mensagem ao cliente,
   aplicar preço ao cadastro, aprovar em lote nem alterar estoque. A verificação olha
   imports de transporte e mensageria, nomes de função, classe e chamada, caminhos de rota,
   SQL de escrita em preço ou estoque e o contrato ``contratos/openapi.yaml``.
   As ações humanas explícitas (``aplicar_preco_sugerido`` com confirmação, critério 9.2)
   só são registradas pelo Serviço de Ações e continuam permitidas.

Sem rede, sem credenciais, sem relógio. Os testes de detecção usam árvores sintéticas em
``tmp_path`` para provar que o verificador de fato reprova violações.
"""

from __future__ import annotations

import ast
import re
import unicodedata
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
import yaml

RAIZ_REPO = Path(__file__).resolve().parents[2]
RAIZ_PACOTE = RAIZ_REPO / "src" / "olist"
OPENAPI = RAIZ_REPO / "contratos" / "openapi.yaml"

CAMADAS = ("api", "nucleo", "agentes", "llm", "dados", "observabilidade")
# ADR-008: a raiz de composição é a única exceção à matriz. Fica fora das seis camadas.
RAIZ_COMPOSICAO = "composicao"
MODULOS_RAIZ_PERMITIDOS = frozenset({"composicao", "perfis_hypothesis"})
LIMITE_LINHAS_COMPOSICAO = 300
PREFIXOS_FUNCAO_COMPOSICAO = ("montar_", "criar_")
FUNCOES_PUBLICAS_AVULSAS = frozenset({"app_do_ambiente"})
NOS_PROIBIDOS_COMPOSICAO: dict[type[ast.AST], str] = {
    ast.ClassDef: "class",
    ast.For: "for",
    ast.AsyncFor: "for",
    ast.While: "while",
    ast.Match: "match",
    ast.ListComp: "comprehension",
    ast.SetComp: "comprehension",
    ast.DictComp: "comprehension",
    ast.GeneratorExp: "expressão geradora",
    ast.Try: "try/except",
    ast.TryStar: "try/except",
}

# Linha importa coluna (ADR-003, tabela "quem chama quem"). O que não está aqui é proibido.
PERMITIDO: dict[str, frozenset[str]] = {
    "api": frozenset({"nucleo", "dados", "observabilidade"}),
    "nucleo": frozenset({"agentes", "observabilidade"}),
    "agentes": frozenset({"llm", "dados", "observabilidade"}),
    "llm": frozenset({"observabilidade"}),
    "dados": frozenset({"observabilidade"}),
    "observabilidade": frozenset(),
}

# Restrições de submódulo dentro de uma dependência permitida.
SO_SUBMODULOS: dict[tuple[str, str], frozenset[str]] = {
    ("api", "dados"): frozenset({"repositorio", "estado"}),
    ("agentes", "dados"): frozenset({"repositorio"}),
    ("agentes", "llm"): frozenset({"gateway"}),
}

# Bibliotecas de terceiros restritas a uma região do pacote (módulo relativo a olist).
BIBLIOTECAS_RESTRITAS: dict[str, tuple[frozenset[str], str]] = {
    "duckdb": (frozenset({"dados"}), "regra 5: só a camada dados importa duckdb"),
    "fastapi": (frozenset({"api"}), "regra 6: só a camada api importa FastAPI"),
    "starlette": (frozenset({"api"}), "regra 6: só a camada api importa Starlette"),
    "pydantic_settings": (
        frozenset({"nucleo.configuracao"}),
        "regra 9: pydantic-settings fica em nucleo.configuracao",
    ),
}
SDKS_PROVEDOR = frozenset(
    {"openai", "anthropic", "google", "boto3", "botocore", "azure", "ollama", "vertexai"}
)
REGIAO_SDK = frozenset({"llm.adaptadores"})

# Módulos que podem consultar o relógio do sistema (ADR-003, regra 8).
REGIOES_RELOGIO = frozenset({"observabilidade", "dados.cache", "dados.data_referencia"})
METODOS_RELOGIO = frozenset({"now", "utcnow", "today"})


@dataclass(frozen=True)
class Violacao:
    arquivo: Path
    linha: int
    importado: str
    motivo: str

    def __str__(self) -> str:
        return f"{self.arquivo}:{self.linha}: proibido '{self.importado}': {self.motivo}"


Registrar = Callable[[int, str, str], None]


def _nome_modulo(raiz: Path, arquivo: Path) -> str:
    """Nome pontilhado relativo ao pacote, sem o prefixo ``olist`` ('' para o __init__ raiz)."""
    partes = list(arquivo.relative_to(raiz).with_suffix("").parts)
    if partes and partes[-1] == "__init__":
        partes.pop()
    return ".".join(partes)


def _dentro(modulo: str, regiao: str) -> bool:
    return modulo == regiao or modulo.startswith(regiao + ".")


def _arvore(arquivo: Path) -> ast.Module:
    return ast.parse(arquivo.read_text(encoding="utf-8"), filename=str(arquivo))


def _imports(raiz: Path, arquivo: Path, pacote: str, arvore: ast.Module) -> list[tuple[int, str]]:
    """Retorna (linha, módulo absoluto) de todo import do arquivo, inclusive em TYPE_CHECKING.

    ``from X import a`` gera ``X.a``, pois ``a`` pode ser um submódulo (``from olist.dados import
    repositorio``). Imports relativos são resolvidos para o nome absoluto.
    """
    nome = _nome_modulo(raiz, arquivo)
    base = nome.split(".") if nome else []
    if arquivo.name != "__init__.py":
        base = base[:-1]
    achados: list[tuple[int, str]] = []
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            achados.extend((no.lineno, a.name) for a in no.names)
        elif isinstance(no, ast.ImportFrom):
            if no.level:
                subir = no.level - 1
                ancora = base[: max(len(base) - subir, 0)]
                alvo = ".".join([pacote, *ancora, *([no.module] if no.module else [])])
            else:
                alvo = no.module or ""
            achados.extend(
                (no.lineno, alvo if a.name == "*" else f"{alvo}.{a.name}") for a in no.names
            )
    return achados


def _imports_dinamicos(arvore: ast.Module) -> list[tuple[int, str]]:
    """Chamadas a ``__import__`` e ``importlib.import_module`` escapam da análise estática."""
    achados: list[tuple[int, str]] = []
    for no in ast.walk(arvore):
        if not isinstance(no, ast.Call):
            continue
        func = no.func
        nome = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
        if nome in {"__import__", "import_module"}:
            achados.append((no.lineno, f"{nome}()"))
    return achados


def _chamadas_relogio(arvore: ast.Module) -> list[tuple[int, str]]:
    """Chamadas ``datetime.now()``, ``date.today()`` e ``datetime.utcnow()``, com alias."""
    classes: set[str] = set()
    modulos: set[str] = set()
    for no in ast.walk(arvore):
        if isinstance(no, ast.ImportFrom) and no.module == "datetime" and not no.level:
            classes.update(a.asname or a.name for a in no.names if a.name in {"datetime", "date"})
        elif isinstance(no, ast.Import):
            modulos.update(a.asname or a.name for a in no.names if a.name == "datetime")
    achados: list[tuple[int, str]] = []
    for no in ast.walk(arvore):
        if not (isinstance(no, ast.Call) and isinstance(no.func, ast.Attribute)):
            continue
        if no.func.attr not in METODOS_RELOGIO:
            continue
        dono = no.func.value
        direto = isinstance(dono, ast.Name) and dono.id in classes
        via_modulo = (
            isinstance(dono, ast.Attribute)
            and dono.attr in {"datetime", "date"}
            and isinstance(dono.value, ast.Name)
            and dono.value.id in modulos
        )
        if direto or via_modulo:
            achados.append((no.lineno, f"datetime.{no.func.attr}()"))
    return achados


def _relativo(raiz: Path, arquivo: Path) -> Path:
    base = raiz.parent.parent
    return arquivo.relative_to(base) if base in arquivo.parents else arquivo


def _verificar_mesma_camada(
    modulo: str, interno: list[str], imp: str, linha: int, violar: Registrar
) -> None:
    """Regra 4: um agente não importa outro agente (só ``agentes.comum``)."""
    partes = modulo.split(".")
    if partes[0] == "agentes" and len(partes) > 1 and len(interno) > 1:
        meu, outro = partes[1], interno[1]
        if outro not in {meu, "comum"}:
            violar(linha, imp, f"regra 4: agente '{meu}' não importa o agente '{outro}'")


def _verificar_terceiros(modulo: str, imp: str, linha: int, violar: Registrar) -> None:
    topo = imp.split(".")[0]
    if topo in BIBLIOTECAS_RESTRITAS:
        regioes, motivo = BIBLIOTECAS_RESTRITAS[topo]
        if not any(_dentro(modulo, r) for r in regioes):
            violar(linha, imp, motivo)
    elif topo in SDKS_PROVEDOR:
        # `google` é um namespace amplo: só os SDKs de IA generativa contam como provedor.
        if topo == "google" and imp.split(".")[:2] not in (
            ["google", "generativeai"],
            ["google", "genai"],
        ):
            return
        if not any(_dentro(modulo, r) for r in REGIAO_SDK):
            violar(linha, imp, "regra 5: SDK de provedor só em llm.adaptadores")


def _verificar_import_olist(
    modulo: str, camada: str, imp: str, linha: int, violar: Registrar
) -> None:
    interno = imp.split(".")[1:]
    alvo = interno[0] if interno else ""
    if alvo not in CAMADAS:
        violar(linha, imp, f"camada '{camada}' importa módulo fora das seis camadas")
        return
    if alvo == camada:
        _verificar_mesma_camada(modulo, interno, imp, linha, violar)
        return
    if alvo not in PERMITIDO[camada]:
        violar(linha, imp, f"matriz: '{camada}' não pode importar '{alvo}'")
        return
    sub = SO_SUBMODULOS.get((camada, alvo))
    if sub is not None and (len(interno) < 2 or interno[1] not in sub):
        violar(linha, imp, f"matriz: '{camada}' só pode importar {alvo}.{sorted(sub)}")
        return
    if modulo == "nucleo.orquestrador" and alvo == "agentes":
        violar(linha, imp, "regra 2: o orquestrador não importa agentes (Req 1.6)")


def _verificar_import_da_raiz_de_composicao(imp: str, linha: int, violar: Registrar) -> None:
    """ADR-008: a raiz importa qualquer submódulo das seis camadas e nada mais de ``olist``."""
    interno = imp.split(".")[1:]
    alvo = interno[0] if interno else ""
    if alvo not in CAMADAS and alvo != RAIZ_COMPOSICAO:
        violar(linha, imp, "regra 10: a raiz de composição só importa as seis camadas")


def _verificar_estrutura_da_raiz(arquivo: Path, arvore: ast.Module, violar: Registrar) -> None:
    """ADR-008, regra 10: só montagem. Sem class, laços, try, e no máximo 300 linhas."""
    linhas = len(arquivo.read_text(encoding="utf-8").splitlines())
    if linhas > LIMITE_LINHAS_COMPOSICAO:
        violar(
            linhas,
            f"{linhas} linhas",
            f"regra 10: a raiz de composição passa de {LIMITE_LINHAS_COMPOSICAO} linhas, "
            "vire pacote",
        )
    for no in ast.walk(arvore):
        construcao = NOS_PROIBIDOS_COMPOSICAO.get(type(no))
        if construcao is not None:
            violar(
                getattr(no, "lineno", 1),
                construcao,
                f"regra 10: '{construcao}' é lógica, não montagem, na raiz de composição",
            )
    for no in arvore.body:
        if not isinstance(no, ast.FunctionDef | ast.AsyncFunctionDef) or no.name.startswith("_"):
            continue
        if not (
            no.name.startswith(PREFIXOS_FUNCAO_COMPOSICAO) or no.name in FUNCOES_PUBLICAS_AVULSAS
        ):
            violar(
                no.lineno,
                no.name,
                "regra 10: função pública da raiz de composição começa com montar_ ou criar_",
            )


def verificar(raiz: Path, pacote: str = "olist") -> list[Violacao]:
    """Verifica todos os módulos .py sob ``raiz`` e devolve as violações da matriz do ADR-003."""
    violacoes: list[Violacao] = []
    for arquivo in sorted(raiz.rglob("*.py")):
        modulo = _nome_modulo(raiz, arquivo)
        camada = modulo.split(".")[0] if modulo else ""
        rel = _relativo(raiz, arquivo)

        def violar(linha: int, imp: str, motivo: str, _rel: Path = rel) -> None:
            violacoes.append(Violacao(_rel, linha, imp, motivo))

        na_raiz_de_composicao = _dentro(modulo, RAIZ_COMPOSICAO)
        if "." in modulo and camada not in CAMADAS and not na_raiz_de_composicao:
            violar(1, camada, "pacote fora das seis camadas do ADR-003")
            continue
        solto = arquivo.parent == raiz and arquivo.name != "__init__.py"
        if solto and modulo not in MODULOS_RAIZ_PERMITIDOS:
            violar(1, modulo, "regra 10: módulo solto na raiz de olist/ fora da lista do ADR-008")
        arvore = _arvore(arquivo)
        if na_raiz_de_composicao:
            _verificar_estrutura_da_raiz(arquivo, arvore, violar)
        for linha, imp in _imports(raiz, arquivo, pacote, arvore):
            if imp.split(".")[0] == pacote:
                if _dentro(imp, f"{pacote}.{RAIZ_COMPOSICAO}") and not na_raiz_de_composicao:
                    violar(linha, imp, "regra 10: nenhuma camada importa a raiz de composição")
                elif na_raiz_de_composicao:
                    _verificar_import_da_raiz_de_composicao(imp, linha, violar)
                elif camada in CAMADAS:
                    _verificar_import_olist(modulo, camada, imp, linha, violar)
            else:
                _verificar_terceiros(modulo, imp, linha, violar)
        for linha, chamada in _imports_dinamicos(arvore):
            violar(linha, chamada, "import dinâmico escapa da verificação estática")
        if not any(_dentro(modulo, r) for r in REGIOES_RELOGIO):
            for linha, chamada in _chamadas_relogio(arvore):
                violar(linha, chamada, "regra 8: relógio do sistema fora das regiões permitidas")
    return violacoes


# ---------------------------------------------------------------- N3 (Req 48.9)

# Nenhum módulo importa biblioteca de envio: e-mail, SMS, mensageria ou chat.
MODULOS_ENVIO = frozenset(
    {
        "smtplib", "imaplib", "poplib", "ftplib", "telnetlib", "smtpd", "aiosmtplib",
        "yagmail", "sendgrid", "mailgun", "mailchimp", "twilio", "slack_sdk", "slack",
        "telegram", "telebot", "discord", "vonage", "nexmo", "pika", "kombu", "paho",
    }
)  # fmt: skip
# Clientes de rede genéricos só existem nos adaptadores de provedor LLM (Gateway_LLM).
MODULOS_REDE = frozenset(
    {"requests", "httpx", "aiohttp", "urllib3", "urllib.request", "http.client", "socket",
     "websockets", "websocket"}
)  # fmt: skip
REGIAO_REDE = frozenset({"llm.adaptadores"})

VERBOS_ENVIO = frozenset(
    {"enviar", "send", "sendmail", "disparar", "despachar", "dispatch", "transmitir"}
)
VERBOS_ESCRITA = frozenset(
    {
        "aplicar", "apply", "atualizar", "update", "alterar", "gravar", "definir", "set",
        "escrever", "write", "remover", "baixar", "repor", "reservar",
        "incrementar", "decrementar", "subtrair",
    }
)  # fmt: skip
# `ajustar_preco` é tipo de ação humana do Card (registrada, não gravada no cadastro): só
# conta como escrita quando o alvo é estoque.
VERBOS_ESCRITA_ESTOQUE = VERBOS_ESCRITA | {"ajustar", "adjust"}
ALVOS_PRECO = frozenset({"preco", "precos", "price", "prices"})
ALVOS_ESTOQUE = frozenset({"estoque", "estoques", "stock", "inventory", "inventario"})
VERBOS_APROVACAO = frozenset({"aprovar", "approve", "aprovacao", "approval"})
ESCOPO_LOTE = frozenset({"lote", "batch", "bulk", "massa", "todos", "todas", "all"})
# Em caminho de rota, só envio, lote e estoque são proibidos: a ação humana de preço vai por
# POST /v1/acoes com `tipo`.
FUNCOES_ROTA = frozenset(
    {"get", "post", "put", "patch", "delete", "route", "api_route", "add_api_route", "add_route",
     "APIRouter", "include_router", "mount", "websocket"}
)  # fmt: skip

# Exceções explícitas e justificadas, no formato "modulo:nome". Vazio de propósito: toda
# exceção exige revisão do arquiteto-python e uma linha de justificativa aqui.
EXCECOES_N3: frozenset[str] = frozenset()

# Escrita de preço ou estoque em SQL: UPDATE/INSERT/DELETE/MERGE com alvo ou coluna proibida.
SQL_ESCRITA_N3 = re.compile(
    r"\b(?:update|delete\s+from|insert\s+into|merge\s+into|alter\s+table)\s+"
    r"\w*(?:estoque|stock|inventory|preco_cadastro|catalogo)\w*"
    r"|\bupdate\b[^;]*\bset\b[^;]*\b(?:estoque|stock|inventory|preco_cadastro)\w*\s*=",
    re.IGNORECASE,
)


def _tokens(texto: str) -> list[str]:
    """Quebra um identificador ou caminho em palavras minúsculas, sem acento, camelCase incluso."""
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    separado = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", sem_acento)
    return [t for t in re.split(r"[^A-Za-z0-9]+", separado.lower()) if t]


def _classificar_nome(nome: str) -> str | None:
    """Devolve o motivo N3 se o identificador descreve uma operação proibida pelo Req 48.9."""
    tokens = set(_tokens(nome))
    if tokens & VERBOS_ENVIO:
        return "envio ao cliente (N3, Req 48.9)"
    if tokens & VERBOS_ESCRITA and tokens & ALVOS_PRECO:
        return "aplicação de preço ao cadastro (N3, Req 48.9)"
    if tokens & VERBOS_ESCRITA_ESTOQUE and tokens & ALVOS_ESTOQUE:
        return "alteração de estoque (N3, Req 48.9)"
    if tokens & VERBOS_APROVACAO and tokens & ESCOPO_LOTE:
        return "aprovação em lote (N3, Req 48.9)"
    return None


def _classificar_rota(caminho: str) -> str | None:
    tokens = set(_tokens(caminho))
    if tokens & VERBOS_ENVIO:
        return "rota de envio ao cliente (N3, Req 48.9)"
    if tokens & ESCOPO_LOTE:
        return "rota em lote (N3, Req 48.9)"
    if tokens & ALVOS_ESTOQUE:
        return "rota de estoque (N3, Req 48.9)"
    return None


def _nomes_definidos_e_chamados(arvore: ast.Module) -> Iterator[tuple[int, str]]:
    for no in ast.walk(arvore):
        if isinstance(no, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            yield no.lineno, no.name
        elif isinstance(no, ast.alias):
            yield getattr(no, "lineno", 1), no.name.split(".")[-1]
        elif isinstance(no, ast.Call):
            func = no.func
            if isinstance(func, ast.Name):
                yield no.lineno, func.id
            elif isinstance(func, ast.Attribute):
                yield no.lineno, func.attr


def _caminhos_de_rota(arvore: ast.Module) -> Iterator[tuple[int, str]]:
    """Textos que começam com ``/`` passados a decoradores e construtores de rota."""
    for no in ast.walk(arvore):
        if not isinstance(no, ast.Call):
            continue
        func = no.func
        nome = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
        if nome not in FUNCOES_ROTA:
            continue
        valores = [*no.args, *(k.value for k in no.keywords)]
        for valor in valores:
            for sub in ast.walk(valor):
                if (
                    isinstance(sub, ast.Constant)
                    and isinstance(sub.value, str)
                    and sub.value.startswith("/")
                ):
                    yield sub.lineno, sub.value


def _textos_sql(arvore: ast.Module) -> Iterator[tuple[int, str]]:
    for no in ast.walk(arvore):
        if isinstance(no, ast.Constant) and isinstance(no.value, str):
            yield no.lineno, no.value


def verificar_n3(raiz: Path, pacote: str = "olist") -> list[Violacao]:
    """Procura qualquer caminho de código para as operações N3 do critério 48.9."""
    violacoes: list[Violacao] = []
    for arquivo in sorted(raiz.rglob("*.py")):
        modulo = _nome_modulo(raiz, arquivo)
        rel = _relativo(raiz, arquivo)

        def violar(linha: int, nome: str, motivo: str, _rel: Path = rel) -> None:
            violacoes.append(Violacao(_rel, linha, nome, motivo))

        arvore = _arvore(arquivo)
        for linha, imp in _imports(raiz, arquivo, pacote, arvore):
            if any(imp == m or imp.startswith(m + ".") for m in MODULOS_ENVIO):
                violar(linha, imp, "N3: biblioteca de envio de mensagem (Req 48.9)")
            elif any(imp == m or imp.startswith(m + ".") for m in MODULOS_REDE) and not any(
                _dentro(modulo, r) for r in REGIAO_REDE
            ):
                violar(linha, imp, "N3: cliente de rede fora de llm.adaptadores (Req 48.9)")
        vistos: set[tuple[int, str]] = set()
        for linha, nome in _nomes_definidos_e_chamados(arvore):
            motivo = _classificar_nome(nome)
            if motivo and f"{modulo}:{nome}" not in EXCECOES_N3 and (linha, nome) not in vistos:
                vistos.add((linha, nome))
                violar(linha, nome, f"N3: {motivo}")
        for linha, caminho in _caminhos_de_rota(arvore):
            motivo = _classificar_rota(caminho)
            if motivo:
                violar(linha, caminho, f"N3: {motivo}")
        for linha, texto in _textos_sql(arvore):
            if SQL_ESCRITA_N3.search(texto):
                violar(linha, texto.strip()[:60], "N3: SQL de escrita em preço ou estoque")
    for arquivo in sorted(raiz.rglob("*.sql")):
        for numero, texto in enumerate(arquivo.read_text(encoding="utf-8").splitlines(), 1):
            if SQL_ESCRITA_N3.search(texto):
                violacoes.append(
                    Violacao(
                        _relativo(raiz, arquivo), numero, texto.strip()[:60], "N3: SQL de escrita"
                    )
                )
    return violacoes


def verificar_contrato_n3(openapi: dict[str, Any]) -> list[str]:
    """O contrato da API_Painel não expõe operação N3 (Req 48.9, 23.5, 2.5)."""
    problemas: list[str] = []
    for caminho, itens in openapi.get("paths", {}).items():
        motivo = _classificar_rota(caminho)
        if motivo:
            problemas.append(f"caminho {caminho}: {motivo}")
        for metodo, operacao in itens.items():
            op_id = operacao.get("operationId", "") if isinstance(operacao, dict) else ""
            if op_id and (motivo := _classificar_nome(op_id)):
                problemas.append(f"{metodo.upper()} {caminho} operationId {op_id}: {motivo}")
    esquemas = openapi.get("components", {}).get("schemas", {})
    props = esquemas.get("AcaoRequisicao", {}).get("properties", {})
    if props.get("card_id", {}).get("type") == "array" or any(
        "card_ids" in p or p in {"cards", "lote", "ids"} for p in props
    ):
        problemas.append("AcaoRequisicao aceita mais de um Card (aprovação em lote)")
    return problemas


def _tipos_de_acao(raiz_contratos: Path) -> list[str]:
    import json

    doc = json.loads((raiz_contratos / "esquema_card" / "acoes_permitidas.json").read_text("utf-8"))
    return [*doc["$defs"]["tipo_acao"]["enum"], *doc["$defs"]["acao_card"]["enum"]]


# ----------------------------------------------------------------- árvore real


def test_pacote_olist_respeita_matriz_do_adr_003() -> None:
    """Req 36.6: nenhum import em src/olist/ viola a matriz "quem chama quem"."""
    assert RAIZ_PACOTE.is_dir()
    violacoes = verificar(RAIZ_PACOTE)
    assert not violacoes, "Violações do ADR-003:\n" + "\n".join(str(v) for v in violacoes)


def test_nao_ha_caminho_de_codigo_para_operacoes_n3() -> None:
    """Req 48.9: sem envio ao cliente, aplicação de preço, aprovação em lote ou estoque."""
    assert RAIZ_PACOTE.is_dir()
    violacoes = verificar_n3(RAIZ_PACOTE)
    assert not violacoes, "Operações N3 com caminho no código:\n" + "\n".join(
        str(v) for v in violacoes
    )


def test_contrato_openapi_nao_expoe_operacao_n3() -> None:
    """Req 48.9: a API_Painel não tem rota de envio, lote ou estoque, nem ação com vários Cards."""
    openapi = yaml.safe_load(OPENAPI.read_text(encoding="utf-8"))
    assert openapi["paths"], "openapi.yaml sem paths"
    assert verificar_contrato_n3(openapi) == []


def test_tipos_de_acao_do_contrato_so_tem_acoes_humanas_permitidas() -> None:
    """Req 48.9: o único tipo de ação com 'aplicar' e preço é ``aplicar_preco_sugerido``.

    Ele é ação humana explícita, com confirmação do seller (critério 9.2), e o Serviço de
    Ações só a registra. Qualquer outro tipo N3 no contrato reprova.
    """
    permitidas = {"aplicar_preco_sugerido"}
    proibidas = [
        f"{tipo}: {motivo}"
        for tipo in set(_tipos_de_acao(RAIZ_REPO / "contratos"))
        if tipo not in permitidas and (motivo := _classificar_nome(tipo))
    ]
    assert proibidas == []


# ------------------------------------------------- o verificador detecta violações


def _montar(tmp_path: Path, arquivos: dict[str, str]) -> Path:
    raiz = tmp_path / "src" / "olist"
    raiz.mkdir(parents=True)
    (raiz / "__init__.py").write_text("", encoding="utf-8")
    for caminho, conteudo in arquivos.items():
        destino = raiz / caminho
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(conteudo, encoding="utf-8")
    return raiz


@pytest.mark.parametrize(
    ("arquivo", "codigo"),
    [
        ("api/rotas.py", "from olist.agentes.amigao import pipeline\n"),
        ("api/rotas.py", "from olist.llm.gateway import Gateway\n"),
        ("api/rotas.py", "from olist.dados.carga_csv import carregar\n"),
        ("api/rotas.py", "import olist.dados.visoes\n"),
        ("api/rotas.py", "from olist.dados import carga_csv\n"),
        ("api/rotas.py", "from olist.dados.retencao import aplicar\n"),
        ("api/rotas.py", "from olist.dados.pseudonimo import pseudonimo\n"),
        ("nucleo/versoes.py", "from olist.dados.estado import ArmazemConfigVersao\n"),
        ("nucleo/versoes.py", "from olist.dados import estado\n"),
        ("agentes/amigao/s1.py", "from olist.dados.estado import conectar\n"),
        ("nucleo/acoes.py", "from olist.api.erros import Erro\n"),
        ("nucleo/acoes.py", "from olist.dados.repositorio import Repo\n"),
        ("nucleo/acoes.py", "from olist.llm.gateway import Gateway\n"),
        ("nucleo/orquestrador.py", "from olist.agentes.amigao.pipeline import executar\n"),
        ("agentes/amigao/pipeline.py", "from olist.nucleo.barramento import emitir\n"),
        ("agentes/amigao/pipeline.py", "from olist.api.montador_card import montar\n"),
        ("agentes/amigao/pipeline.py", "from olist.agentes.reviews import pipeline\n"),
        ("agentes/amigao/pipeline.py", "from olist.llm.cofre import chave\n"),
        ("agentes/amigao/s1.py", "from olist.dados.carga_csv import carregar\n"),
        ("agentes/comum/pseudonimo.py", "from olist.agentes.amigao import s1\n"),
        ("llm/gateway.py", "from olist.dados.repositorio import Repo\n"),
        ("llm/gateway.py", "from olist.agentes.comum import mascarador\n"),
        ("dados/repositorio.py", "from olist.llm.gateway import Gateway\n"),
        ("observabilidade/log.py", "from olist.dados.tipos import Linha\n"),
        ("api/rotas.py", "from ..agentes import amigao\n"),
        ("agentes/amigao/pipeline.py", "from ...nucleo import barramento\n"),
        ("nucleo/acoes.py", "from olist import api\n"),
        ("nucleo/acoes.py", "from olist.api import erros as e\n"),
        (
            "nucleo/acoes.py",
            "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    import olist.api\n",
        ),
    ],
)
def test_detecta_import_proibido_entre_camadas(tmp_path: Path, arquivo: str, codigo: str) -> None:
    raiz = _montar(tmp_path, {arquivo: codigo})
    violacoes = verificar(raiz)
    assert len(violacoes) == 1, violacoes
    assert violacoes[0].arquivo.name == Path(arquivo).name
    assert violacoes[0].linha >= 1


@pytest.mark.parametrize(
    ("arquivo", "codigo"),
    [
        ("api/rotas.py", "from olist.nucleo.orquestrador import Orquestrador\n"),
        ("api/rotas.py", "from olist.dados.repositorio import Repo\n"),
        ("api/rotas.py", "from olist.dados import repositorio\n"),
        ("api/rotas.py", "from olist.dados.estado import conectar\n"),
        ("api/rotas.py", "from olist.dados import estado\n"),
        ("api/rotas.py", "from olist.observabilidade.log import log\nimport fastapi\n"),
        ("nucleo/acoes.py", "from olist.agentes.amigao.pipeline import executar\n"),
        ("nucleo/configuracao/carregador.py", "from pydantic_settings import BaseSettings\n"),
        ("agentes/amigao/pipeline.py", "from olist.agentes.comum import mascarador\n"),
        ("agentes/amigao/pipeline.py", "from olist.llm.gateway import Gateway\n"),
        ("agentes/amigao/pipeline.py", "from . import s1\nfrom .s2 import f\n"),
        ("agentes/amigao/pipeline.py", "from ..comum import pseudonimo\n"),
        ("agentes/amigao/s1.py", "from olist.dados.repositorio import Repo\n"),
        ("llm/adaptadores/openai.py", "import openai\n"),
        ("llm/adaptadores/gemini.py", "from google import generativeai\n"),
        ("llm/gateway.py", "from olist.llm.guardrails import validar\n"),
        ("llm/gateway.py", "from .guardrails import validar\n"),
        ("dados/repositorio.py", "import duckdb\n"),
        ("dados/cache.py", "from datetime import datetime\nx = datetime.now()\n"),
        ("dados/data_referencia.py", "from datetime import date as d\nx = d.today()\n"),
        ("observabilidade/log.py", "import datetime\nx = datetime.datetime.now()\n"),
        ("agentes/amigao/s1.py", "from google.protobuf import message\n"),
    ],
)
def test_aceita_import_permitido(tmp_path: Path, arquivo: str, codigo: str) -> None:
    raiz = _montar(tmp_path, {arquivo: codigo})
    assert verificar(raiz) == []


def test_orquestrador_nao_importa_agentes_mesmo_com_matriz_permitindo(tmp_path: Path) -> None:
    """ADR-003, regra 2 (Req 1.6)."""
    raiz = _montar(tmp_path, {"nucleo/orquestrador.py": "import olist.agentes.comum\n"})
    (violacao,) = verificar(raiz)
    assert "orquestrador" in violacao.motivo


@pytest.mark.parametrize(
    ("arquivo", "codigo"),
    [
        ("api/rotas.py", "import duckdb\n"),
        ("nucleo/versoes.py", "import duckdb\n"),
        ("agentes/amigao/s1.py", "from duckdb import connect\n"),
        ("nucleo/x.py", "from fastapi import FastAPI\n"),
        ("dados/x.py", "from starlette.requests import Request\n"),
        ("llm/gateway.py", "import openai\n"),
        ("llm/gateway.py", "import anthropic\n"),
        ("llm/gateway.py", "from google.generativeai import x\n"),
        ("agentes/amigao/s1.py", "import boto3\n"),
        ("llm/cofre.py", "from pydantic_settings import BaseSettings\n"),
    ],
)
def test_detecta_biblioteca_restrita_fora_da_camada(
    tmp_path: Path, arquivo: str, codigo: str
) -> None:
    raiz = _montar(tmp_path, {arquivo: codigo})
    assert len(verificar(raiz)) == 1


@pytest.mark.parametrize(
    "codigo",
    [
        "from datetime import datetime\nx = datetime.now()\n",
        "import datetime\nx = datetime.datetime.now()\n",
        "import datetime as dt\nx = dt.date.today()\n",
        "from datetime import date\nx = date.today()\n",
        "from datetime import datetime as agora\nx = agora.utcnow()\n",
    ],
)
def test_detecta_relogio_do_sistema_fora_das_regioes_permitidas(
    tmp_path: Path, codigo: str
) -> None:
    raiz = _montar(tmp_path, {"agentes/amigao/s1.py": codigo})
    (violacao,) = verificar(raiz)
    assert violacao.motivo.startswith("regra 8")


@pytest.mark.parametrize(
    "codigo",
    ["__import__('olist.api')\n", "import importlib\nimportlib.import_module('olist.api')\n"],
)
def test_detecta_import_dinamico(tmp_path: Path, codigo: str) -> None:
    raiz = _montar(tmp_path, {"nucleo/x.py": codigo})
    (violacao,) = verificar(raiz)
    assert "dinâmico" in violacao.motivo


def test_detecta_pacote_fora_das_seis_camadas(tmp_path: Path) -> None:
    raiz = _montar(tmp_path, {"servicos/x.py": "import os\n"})
    (violacao,) = verificar(raiz)
    assert "seis camadas" in violacao.motivo


def test_violacao_informa_arquivo_linha_e_import(tmp_path: Path) -> None:
    raiz = _montar(
        tmp_path, {"api/rotas.py": "import os\n\nfrom olist.agentes.amigao import pipeline\n"}
    )
    (violacao,) = verificar(raiz)
    texto = str(violacao)
    assert "rotas.py:3" in texto
    assert "olist.agentes.amigao" in texto


# --------------------------------- raiz de composição (ADR-008; regra 10, emenda ao ADR-003)
@pytest.mark.parametrize(
    "codigo",
    [
        "from olist.agentes.amigao.pipeline import PipelineAmigao\n",
        "from olist.llm.adaptadores.simulado import AdaptadorSimulado\n",
        "from olist.dados.cache import CacheTTL\nfrom olist.dados.retencao import eliminar\n",
        "from olist.api.app import criar_app\nfrom olist.nucleo import orquestrador\n",
        "from olist import dados\nimport os\nimport yaml\n",
    ],
)
def test_raiz_de_composicao_importa_qualquer_submodulo_das_camadas(
    tmp_path: Path, codigo: str
) -> None:
    raiz = _montar(tmp_path, {"composicao.py": codigo})
    assert verificar(raiz) == []


def test_raiz_de_composicao_vira_pacote_sob_as_mesmas_regras(tmp_path: Path) -> None:
    raiz = _montar(
        tmp_path,
        {
            "composicao/__init__.py": "",
            "composicao/amigao.py": "from olist.agentes.amigao import pipeline\n",
        },
    )
    assert verificar(raiz) == []
    raiz2 = _montar(tmp_path / "b", {"composicao/amigao.py": "class A: ...\n"})
    assert len(verificar(raiz2)) == 1


@pytest.mark.parametrize(
    ("arquivo", "codigo"),
    [
        ("api/x.py", "from olist.composicao import app_do_ambiente\n"),
        ("api/x.py", "from olist import composicao\n"),
        ("api/x.py", "import olist.composicao\n"),
        ("api/x.py", "from .. import composicao\n"),
        ("nucleo/x.py", "from olist.composicao import montar_servico_amigao\n"),
        ("agentes/amigao/x.py", "from olist.composicao import montar_pipeline_amigao\n"),
        ("llm/x.py", "from olist.composicao import app_do_ambiente\n"),
        ("dados/x.py", "from olist.composicao import montar_servico_eliminacao\n"),
        ("observabilidade/x.py", "from olist.composicao import app_do_ambiente\n"),
        ("perfis_hypothesis.py", "from olist.composicao import app_do_ambiente\n"),
    ],
)
def test_nenhuma_camada_importa_a_raiz_de_composicao(
    tmp_path: Path, arquivo: str, codigo: str
) -> None:
    raiz = _montar(tmp_path, {arquivo: codigo})
    violacoes = verificar(raiz)
    assert len(violacoes) == 1, violacoes
    assert violacoes[0].motivo == "regra 10: nenhuma camada importa a raiz de composição"
    assert violacoes[0].linha == 1
    assert "olist" in violacoes[0].importado


@pytest.mark.parametrize(
    ("codigo", "alvo"),
    [
        ("import duckdb\n", "duckdb"),
        ("from duckdb import connect\n", "duckdb"),
        ("from fastapi import FastAPI\n", "fastapi"),
        ("from starlette.requests import Request\n", "starlette"),
        ("from pydantic_settings import BaseSettings\n", "pydantic_settings"),
        ("import openai\n", "openai"),
        ("import anthropic\n", "anthropic"),
    ],
)
def test_raiz_de_composicao_nao_importa_bibliotecas_restritas(
    tmp_path: Path, codigo: str, alvo: str
) -> None:
    raiz = _montar(tmp_path, {"composicao.py": codigo})
    (violacao,) = verificar(raiz)
    assert alvo in violacao.importado


def test_raiz_de_composicao_nao_le_o_relogio_do_sistema(tmp_path: Path) -> None:
    raiz = _montar(
        tmp_path,
        {"composicao.py": "from datetime import datetime\nAGORA = datetime.now()\n"},
    )
    (violacao,) = verificar(raiz)
    assert violacao.motivo.startswith("regra 8")


def test_raiz_de_composicao_nao_importa_modulo_fora_das_camadas(tmp_path: Path) -> None:
    raiz = _montar(tmp_path, {"composicao.py": "from olist.perfis_hypothesis import x\n"})
    (violacao,) = verificar(raiz)
    assert "só importa as seis camadas" in violacao.motivo


@pytest.mark.parametrize(
    ("codigo", "construcao"),
    [
        ("class A: ...\n", "class"),
        ("def montar_a(xs):\n    for x in xs:\n        pass\n", "for"),
        ("async def montar_a(xs):\n    async for x in xs:\n        pass\n", "for"),
        ("def montar_a(x):\n    while x:\n        x -= 1\n", "while"),
        ("def montar_a(x):\n    try:\n        x()\n    except Exception:\n        pass\n", "try"),
        ("def montar_a(x):\n    match x:\n        case 1:\n            pass\n", "match"),
        ("X = [a for a in range(3)]\n", "comprehension"),
        ("X = {a for a in range(3)}\n", "comprehension"),
        ("X = {a: a for a in range(3)}\n", "comprehension"),
        ("X = sum(a for a in range(3))\n", "geradora"),
    ],
)
def test_raiz_de_composicao_nao_tem_logica(tmp_path: Path, codigo: str, construcao: str) -> None:
    raiz = _montar(tmp_path, {"composicao.py": codigo})
    violacoes = verificar(raiz)
    assert len(violacoes) == 1, violacoes
    assert construcao in violacoes[0].motivo
    assert violacoes[0].linha >= 1


def test_raiz_de_composicao_permite_if_e_lambda(tmp_path: Path) -> None:
    codigo = "def montar_a(x):\n    f = lambda: x\n    return f if x else None\n"
    raiz = _montar(tmp_path, {"composicao.py": codigo})
    assert verificar(raiz) == []


def test_raiz_de_composicao_limita_o_tamanho_a_300_linhas(tmp_path: Path) -> None:
    dentro = "X = 1\n" * LIMITE_LINHAS_COMPOSICAO
    assert verificar(_montar(tmp_path, {"composicao.py": dentro})) == []
    fora = dentro + "Y = 2\n"
    (violacao,) = verificar(_montar(tmp_path / "b", {"composicao.py": fora}))
    assert "300 linhas" in violacao.motivo


@pytest.mark.parametrize(
    ("codigo", "nome"),
    [
        ("def servir(): ...\n", "servir"),
        ("def calcular_preco(): ...\n", "calcular_preco"),
        ("async def obter(): ...\n", "obter"),
    ],
)
def test_raiz_de_composicao_so_expoe_funcoes_montar_ou_criar(
    tmp_path: Path, codigo: str, nome: str
) -> None:
    (violacao,) = verificar(_montar(tmp_path, {"composicao.py": codigo}))
    assert violacao.importado == nome


def test_raiz_de_composicao_aceita_montar_criar_app_do_ambiente_e_privadas(
    tmp_path: Path,
) -> None:
    codigo = "def montar_a(): ...\ndef criar_b(): ...\ndef app_do_ambiente(): ...\ndef _c(): ...\n"
    assert verificar(_montar(tmp_path, {"composicao.py": codigo})) == []


@pytest.mark.parametrize("arquivo", ["servicos.py", "util.py", "app.py", "perfis.py"])
def test_modulo_solto_na_raiz_de_olist_fora_da_lista_e_violacao(
    tmp_path: Path, arquivo: str
) -> None:
    (violacao,) = verificar(_montar(tmp_path, {arquivo: "import os\n"}))
    assert violacao.motivo.startswith("regra 10: módulo solto")
    assert violacao.importado == arquivo.removesuffix(".py")


def test_modulo_solto_da_lista_e_o_init_nao_sao_violacao(tmp_path: Path) -> None:
    raiz = _montar(tmp_path, {"perfis_hypothesis.py": "import os\n", "composicao.py": ""})
    assert verificar(raiz) == []


def test_violacao_da_raiz_informa_arquivo_linha_e_import(tmp_path: Path) -> None:
    raiz = _montar(tmp_path, {"composicao.py": "import os\n\nimport duckdb\n"})
    (violacao,) = verificar(raiz)
    assert "composicao.py:3" in str(violacao)
    assert "duckdb" in str(violacao)


def test_import_de_terceiros_comuns_nao_gera_violacao(tmp_path: Path) -> None:
    raiz = _montar(tmp_path, {"nucleo/x.py": "import os\nimport json\nimport pydantic\n"})
    assert verificar(raiz) == []


# ------------------------------------------- o verificador N3 detecta violações (Req 48.9)


@pytest.mark.parametrize(
    ("codigo", "trecho"),
    [
        ("def enviar_mensagem(texto): ...\n", "envio"),
        ("async def send_message(texto): ...\n", "envio"),
        ("class SendMail: ...\n", "envio"),
        ("cliente.sendMessage('oi')\n", "envio"),
        ("from x import disparar_whatsapp\n", "envio"),
        ("def aplicar_preco_ao_cadastro(p): ...\n", "preço"),
        ("def atualizar_preço(p): ...\n", "preço"),
        ("catalogo.update_price(1, 2)\n", "preço"),
        ("def aprovar_em_lote(ids): ...\n", "lote"),
        ("def aprovar_todos(ids): ...\n", "lote"),
        ("def bulk_approve(ids): ...\n", "lote"),
        ("def alterar_estoque(sku, n): ...\n", "estoque"),
        ("def update_stock(sku, n): ...\n", "estoque"),
        ("inventario.baixar_estoque(1)\n", "estoque"),
        ("def ajustar_estoque(n): ...\n", "estoque"),
        ("import smtplib\n", "biblioteca de envio"),
        ("from twilio.rest import Client\n", "biblioteca de envio"),
        ("import requests\n", "rede"),
        ("import urllib.request\n", "rede"),
        ("from httpx import AsyncClient\n", "rede"),
        ("@router.post('/v1/cards/lote/aprovar')\ndef f(): ...\n", "lote"),
        ("@app.post('/v1/mensagens/enviar')\ndef f(): ...\n", "envio"),
        ("@router.put('/v1/produtos/{id}/estoque')\ndef f(): ...\n", "estoque"),
        ("Q = 'UPDATE estoque SET qtd = 0'\n", "SQL"),
        ("Q = 'delete from estoque_produto'\n", "SQL"),
        ("Q = 'UPDATE produtos SET estoque = 1 WHERE id = 2'\n", "SQL"),
    ],
)
def test_n3_detecta_operacao_proibida(tmp_path: Path, codigo: str, trecho: str) -> None:
    raiz = _montar(tmp_path, {"nucleo/acoes.py": codigo})
    violacoes = verificar_n3(raiz)
    assert violacoes, f"N3 não detectado em {codigo!r}"
    assert all(v.motivo.startswith("N3") and v.linha >= 1 for v in violacoes)
    assert any(trecho in v.motivo for v in violacoes), violacoes


@pytest.mark.parametrize(
    "codigo",
    [
        # Ações humanas e registros que o Req 48.9 mantém permitidos.
        "def registrar_acao(tipo, card_id): ...\n",
        "def registrar_envio_pendente(card_id): ...\n",
        "TIPO = 'aplicar_preco_sugerido'\n",
        "def aprovar(card_id, ator): ...\n",
        "def montar_card(c): ...\n",
        "def p50_preco_categoria(c): ...\n",
        "def calcular_preco_alvo(c): ...\n",
        "def ajustar_preco(card_id, preco): ...\n",
        "def emitir_sinal(s): ...\n",
        "STATUS = 'mensagem_enviada'\n",
        "Q = 'SELECT price, freight_value FROM order_items'\n",
        "Q = 'INSERT INTO order_items SELECT * FROM leitura_csv'\n",
        "d = {}.get('lote')\n",
        "@router.get('/v1/reativacao/mensagens/{cliente_pseudo}')\ndef f(): ...\n",
        "@router.post('/v1/acoes')\ndef f(): ...\n",
        "import json\nimport os\n",
    ],
)
def test_n3_nao_acusa_acoes_humanas_nem_registros(tmp_path: Path, codigo: str) -> None:
    raiz = _montar(tmp_path, {"nucleo/acoes.py": codigo})
    assert verificar_n3(raiz) == []


def test_n3_permite_cliente_de_rede_somente_nos_adaptadores_llm(tmp_path: Path) -> None:
    raiz = _montar(tmp_path, {"llm/adaptadores/ollama.py": "import httpx\n"})
    assert verificar_n3(raiz) == []
    raiz2 = _montar(tmp_path / "b", {"llm/gateway.py": "import httpx\n"})
    assert len(verificar_n3(raiz2)) == 1


def test_n3_varre_arquivos_sql(tmp_path: Path) -> None:
    raiz = _montar(tmp_path, {"dados/sql/x.sql": "-- ok\nUPDATE estoque SET qtd = 0;\n"})
    (violacao,) = verificar_n3(raiz)
    assert violacao.linha == 2
    assert violacao.arquivo.name == "x.sql"


def test_n3_violacao_informa_arquivo_linha_e_nome(tmp_path: Path) -> None:
    raiz = _montar(tmp_path, {"nucleo/acoes.py": "import os\n\ndef alterar_estoque(n): ...\n"})
    (violacao,) = verificar_n3(raiz)
    assert "acoes.py:3" in str(violacao)
    assert "alterar_estoque" in str(violacao)


def test_contrato_n3_detecta_rota_de_lote_e_de_envio() -> None:
    contrato = {
        "paths": {
            "/v1/cards/lote": {"post": {"operationId": "aprovar_cards_em_lote"}},
            "/v1/mensagens/enviar": {"post": {"operationId": "enviar_mensagem"}},
            "/v1/acoes": {"post": {"operationId": "registrar_acao"}},
        }
    }
    problemas = verificar_contrato_n3(contrato)
    assert len(problemas) == 4
    assert not any("/v1/acoes:" in p for p in problemas)


def test_contrato_n3_detecta_acao_com_varios_cards() -> None:
    contrato = {
        "paths": {"/v1/acoes": {"post": {"operationId": "registrar_acao"}}},
        "components": {"schemas": {"AcaoRequisicao": {"properties": {"card_ids": {}}}}},
    }
    assert verificar_contrato_n3(contrato) == [
        "AcaoRequisicao aceita mais de um Card (aprovação em lote)"
    ]
