"""Dados de exemplo mascarados do protótipo (tarefa 6.1; Req 45.3, 38.3).

Sem marker: valida o ``Prototipo/dados/exemplo.json`` versionado (contrato, ausência de PII,
cobertura dos estados que o protótipo precisa) e as funções puras do extrator.
Marker ``dataset``: regenera o arquivo duas vezes a partir do Database_Olist e exige bytes
idênticos entre si e com o arquivo versionado.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import sys
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Any

import duckdb
import pytest

from olist.dados.carga_csv import ARQUIVOS
from olist.dados.sinteticos import ler_config

RAIZ = Path(__file__).resolve().parents[2]
ARQUIVO_JSON = RAIZ / "Prototipo" / "dados" / "exemplo.json"
DATA_REFERENCIA_PADRAO = "2018-10-17"
CAMPOS_PROIBIDOS = {
    "customer_id",
    "customer_unique_id",
    "customer_zip_code_prefix",
    "customer_city",
    "seller_zip_code_prefix",
    "seller_city",
    "cep",
    "nome",
    "email",
    "telefone",
    "cpf",
    "review_comment_message",
    "review_comment_title",
}


def _carregar_script() -> ModuleType:
    caminho = RAIZ / "scripts" / "extrair_exemplos.py"
    spec = importlib.util.spec_from_file_location("extrair_exemplos", caminho)
    assert spec is not None
    assert spec.loader is not None
    modulo = importlib.util.module_from_spec(spec)
    sys.modules["extrair_exemplos"] = modulo
    spec.loader.exec_module(modulo)
    return modulo


EXTRATOR = _carregar_script()


@pytest.fixture(scope="module")
def documento() -> dict[str, Any]:
    dados: dict[str, Any] = json.loads(ARQUIVO_JSON.read_text(encoding="utf-8"))
    return dados


def _cards(documento: dict[str, Any], tipo: str) -> list[dict[str, Any]]:
    return [c for c in documento["cards"] if c["tipo"] == tipo]


def _chaves(no: Any) -> set[str]:
    if isinstance(no, dict):
        return set(no) | {k for v in no.values() for k in _chaves(v)}
    if isinstance(no, list):
        return {k for v in no for k in _chaves(v)}
    return set()


# ------------------------------------------------------------------ contrato (Esquema_Card 1.1)


def test_cada_card_valida_contra_o_esquema_card(documento: dict[str, Any]) -> None:
    validador, _, _ = EXTRATOR.carregar_validador()
    assert documento["cards"]
    for card in documento["cards"]:
        erros = [e.message for e in validador.iter_errors(card)]
        assert not erros, f"{card['card_id']}: {erros}"
        assert card["versao_esquema"] == "1.1"


def test_card_com_campo_de_pii_e_rejeitado_pelo_esquema(documento: dict[str, Any]) -> None:
    validador, _, _ = EXTRATOR.carregar_validador()
    card = json.loads(json.dumps(_cards(documento, "review_caso")[0]))
    card["corpo"]["email"] = "alguem@example.com"
    assert list(validador.iter_errors(card))


def test_card_ids_sao_unicos(documento: dict[str, Any]) -> None:
    ids = [c["card_id"] for c in documento["cards"]]
    assert len(ids) == len(set(ids))


# ------------------------------------------------------------------ cobertura dos estados


def test_cobre_os_quatro_agentes(documento: dict[str, Any]) -> None:
    agentes = {c["agente"] for c in documento["cards"]}
    assert agentes == {"amigao", "reviews_alertas", "mercado", "reativacao"}


def test_amigao_com_preco_alvo_e_com_dados_insuficientes(documento: dict[str, Any]) -> None:
    cards = _cards(documento, "amigao")
    com_alvo = [c for c in cards if c["corpo"]["preco_alvo"] is not None]
    sem_alvo = [c for c in cards if c["dados_insuficientes"]]
    assert com_alvo
    assert all(not c["dados_insuficientes"] for c in com_alvo)
    assert all("aplicar_preco_sugerido" in c["acoes_permitidas"] for c in com_alvo)
    assert sem_alvo
    for c in sem_alvo:
        assert c["corpo"]["preco_alvo"] is None
        assert c["corpo"]["motivo_preco_alvo"] == "dados_insuficientes"
        assert c["confianca"] == "baixa"
        assert "aplicar_preco_sugerido" not in c["acoes_permitidas"]


def test_review_com_severidade_alta_e_escalado(documento: dict[str, Any]) -> None:
    escalados = [
        c
        for c in _cards(documento, "review_caso")
        if c["estado"] == "escalado" and c["corpo"]["classificacao"]["severidade"] == "alta"
    ]
    assert escalados
    for c in escalados:
        assert c["corpo"]["escalonamento"]["escalado"] is True
        assert "rascunho" not in c["corpo"]  # escalado não leva rascunho (Req 41.8)
        assert c["acoes_permitidas"] == ["feedback_util", "feedback_nao_util"]


def test_review_com_contato_liberado_e_bloqueado(documento: dict[str, Any]) -> None:
    abertos = [c for c in _cards(documento, "review_caso") if c["estado"] == "aberto"]
    liberados = [c for c in abertos if c["corpo"]["contato"]["bloqueio"] is None]
    bloqueados = [c for c in abertos if c["corpo"]["contato"]["bloqueio"] is not None]
    assert liberados
    assert all("aprovar" in c["acoes_permitidas"] for c in liberados)
    assert bloqueados
    assert all("aprovar" not in c["acoes_permitidas"] for c in bloqueados)
    assert all(c["corpo"]["contato"]["opt_in"] is False for c in bloqueados)


def test_oportunidade_de_mercado_nova_com_ranking(documento: dict[str, Any]) -> None:
    cards = _cards(documento, "mercado_oportunidade")
    assert cards
    assert len(cards) <= 5
    assert all(c["estado"] == "nova" for c in cards)
    posicoes = [c["corpo"]["posicao_ranking"] for c in cards]
    assert posicoes == sorted(posicoes)
    scores = [c["corpo"]["score"] for c in cards]
    assert scores == sorted(scores, reverse=True)
    assert all(c["n"] >= 30 for c in cards)  # piso de amostra (Req 16.5)


def test_reativacao_com_optin_e_com_contato_bloqueado(documento: dict[str, Any]) -> None:
    cards = _cards(documento, "reativacao_mensagem")
    assert cards
    fila = {f["cliente_pseudo"]: f for f in documento["reativacao_fila"]}
    for c in cards:
        entrada = fila[c["corpo"]["cliente_pseudo"]]
        assert entrada["elegivel"] is True
        assert entrada["contato"] == {"opt_in": True, "bloqueio": None}
        assert c["corpo"]["validacao"]["valida"] is True
        assert len(c["corpo"]["mensagem"]["texto"]) <= 300
    bloqueados = [f for f in documento["reativacao_fila"] if not f["elegivel"]]
    assert bloqueados
    for f in bloqueados:
        assert f["contato"]["opt_in"] is False
        assert f["contato"]["bloqueio"] in {"sem_opt_in", "opt_out", "reclamacao_em_aberto"}
        assert f["card_id"] is None  # contato bloqueado não gera mensagem (Req 21.1)


def test_usa_a_data_referencia_padrao_e_o_rotulo_de_exemplo(documento: dict[str, Any]) -> None:
    assert documento["meta"]["rotulo"] == "dados de exemplo"
    assert documento["meta"]["data_referencia"] == DATA_REFERENCIA_PADRAO
    assert documento["meta"]["modo_simulado"] is True
    assert {c["data_referencia"] for c in documento["cards"]} == {DATA_REFERENCIA_PADRAO}
    assert all(c["modo_simulado"] is True for c in documento["cards"])


def test_personas_seguem_o_schema_persona_do_openapi(documento: dict[str, Any]) -> None:
    personas = documento["personas"]
    assert len(personas) >= 2
    assert {c["seller_id"] for c in documento["cards"]} <= {p["seller_id"] for p in personas}
    for p in personas:
        assert set(p) == {"seller_id", "nome_exibicao", "uf", "assinante_olist_plus"}
        assert p["nome_exibicao"]
        assert isinstance(p["assinante_olist_plus"], bool)
    assert {p["assinante_olist_plus"] for p in personas} == {True, False}


def test_arquivo_e_pequeno(documento: dict[str, Any]) -> None:
    assert ARQUIVO_JSON.stat().st_size < 100_000
    assert len(documento["cards"]) <= 20


# ------------------------------------------------------------------ ausência de PII


def test_arquivo_nao_tem_padroes_de_pii() -> None:
    texto = ARQUIVO_JSON.read_text(encoding="utf-8")
    assert EXTRATOR.achados_pii(texto) == []


def test_arquivo_nao_tem_campos_de_cliente_nem_endereco(documento: dict[str, Any]) -> None:
    assert not (_chaves(documento) & CAMPOS_PROIBIDOS)


def test_ids_estao_pseudonimizados(documento: dict[str, Any]) -> None:
    texto = ARQUIVO_JSON.read_text(encoding="utf-8")
    cliente = re.compile(r"cp1_[0-9a-f]{32}")
    for c in documento["cards"]:
        assert re.fullmatch(r"seller_\d{3}", c["seller_id"])
        corpo = c["corpo"]
        if "cliente_pseudo" in corpo:
            assert cliente.fullmatch(corpo["cliente_pseudo"])
        if "order_id" in corpo:
            assert re.fullmatch(r"ped_\d{3}", corpo["order_id"])
    for f in documento["reativacao_fila"]:
        assert cliente.fullmatch(f["cliente_pseudo"])
        assert re.fullmatch(r"seller_\d{3}", f["seller_id"])
    # nenhum identificador de 32 hex sem o prefixo cp1_ (id bruto do dataset, R-09)
    assert not re.findall(r"(?<![0-9A-Za-z_])[0-9a-f]{32}(?![0-9a-z])", texto)


def test_texto_do_cliente_so_vem_dos_dados_sinteticos(documento: dict[str, Any]) -> None:
    mensagens = {
        c["corpo"]["mensagem_cliente"]
        for c in _cards(documento, "review_caso")
        if c["corpo"]["mensagem_cliente"]
    }
    permitidas = set(ler_config().mensagens_textos)
    assert mensagens
    assert mensagens <= permitidas


@pytest.mark.parametrize(
    ("texto", "achado"),
    [
        ("fale com ana@exemplo.com.br", "email"),
        ("veja https://loja.example/x", "url"),
        ("CPF 123.456.789-09", "cpf"),
        ("CEP 01310-100", "cep"),
        ("ligue (11) 91234-5678", "telefone"),
    ],
)
def test_detector_de_pii_encontra_cada_padrao(texto: str, achado: str) -> None:
    assert achado in EXTRATOR.achados_pii(texto)


def test_detector_de_pii_encontra_id_bruto_do_dataset() -> None:
    bruto = "a" * 32
    assert EXTRATOR.achados_pii(f'"x": "{bruto}"', frozenset({bruto})) == ["id_bruto_do_dataset"]
    assert EXTRATOR.achados_pii(f'"x": "{bruto}"') == []


# ------------------------------------------------------------------ funções puras


def test_aliases_dependem_so_do_ordinal() -> None:
    """M2: o alias é função do ordinal (sal fixo de exemplo), nunca do id de origem."""
    primeiro = EXTRATOR.alias_cliente(1)
    assert primeiro == EXTRATOR.alias_cliente(1)
    assert re.fullmatch(r"cp1_[0-9a-f]{32}", primeiro)
    assert primeiro != EXTRATOR.alias_cliente(2)
    assert EXTRATOR.alias_pedido(7) == "ped_007"
    ids = ("0123456789abcdef0123456789abcdef", "fedcba9876543210fedcba9876543210")
    a, b = EXTRATOR.Aliases(), EXTRATOR.Aliases()
    assert [a.cliente(i) for i in ids] == [EXTRATOR.alias_cliente(1), EXTRATOR.alias_cliente(2)]
    # outro id na mesma posição gera o mesmo alias: o id não entra no cálculo
    assert b.cliente("qualquer outro") == EXTRATOR.alias_cliente(1)
    assert a.cliente(ids[0]) == EXTRATOR.alias_cliente(1)  # mesmo id, mesmo alias na execução
    assert a.pedido("abc") == "ped_001"
    assert a.pedido("abc") == "ped_001"
    assert "0123456789abcdef" not in a.cliente(ids[0])


def test_extrator_nao_tem_chave_nem_hmac() -> None:
    codigo = (RAIZ / "scripts" / "extrair_exemplos.py").read_text(encoding="utf-8")
    assert "CHAVE_EXEMPLOS" not in codigo
    assert "gitleaks" not in codigo
    assert not re.search(r"^\s*(?:import hmac|from hmac)", codigo, re.MULTILINE)
    assert "hmac.new" not in codigo


def test_arquivo_traz_so_aliases_por_ordinal(documento: dict[str, Any]) -> None:
    """Os aliases do arquivo são exatamente os do ordinal 1..N, na ordem de aparição."""
    texto = ARQUIVO_JSON.read_text(encoding="utf-8")
    clientes = list(dict.fromkeys(re.findall(r"cp1_[0-9a-f]{32}", texto)))
    pedidos = list(dict.fromkeys(re.findall(r"ped_\w+", texto)))
    assert clientes
    assert pedidos
    assert clientes == [EXTRATOR.alias_cliente(n) for n in range(1, len(clientes) + 1)]
    assert pedidos == [EXTRATOR.alias_pedido(n) for n in range(1, len(pedidos) + 1)]
    assert "HMAC" not in documento["meta"]["pseudonimizacao"]
    assert "chave" not in documento["meta"]["pseudonimizacao"].lower()


def test_formatacao_e_limiares() -> None:
    assert EXTRATOR.texto_brl(Decimal("1234.5")) == "R$ 1.234,50"
    assert EXTRATOR.texto_brl(Decimal("89.9")) == "R$ 89,90"
    assert EXTRATOR.dec2(0.125) == Decimal("0.13")  # meio para cima (Req 4.7)
    assert [EXTRATOR.nivel_risco(p) for p in (0.05, 0.0501, 0.15, 0.1501)] == [
        "baixa",
        "media",
        "media",
        "alta",
    ]
    assert [EXTRATOR.nivel_confianca_rota(n) for n in (29, 30, 199, 200)] == [
        "baixa",
        "media",
        "media",
        "alta",
    ]
    assert [EXTRATOR.nivel_confianca_agente(n) for n in (9, 10, 29, 30)] == [
        "baixa",
        "media",
        "media",
        "alta",
    ]


def test_extrator_nao_le_o_relogio_do_sistema() -> None:
    codigo = (RAIZ / "scripts" / "extrair_exemplos.py").read_text(encoding="utf-8")
    proibido = r"\bnow\(\)|current_date|current_timestamp|date\.today|datetime\.now"
    assert not re.search(proibido, codigo)


# ------------------------------------------------------------------ determinismo (dataset)


@pytest.fixture(scope="module")
def duas_execucoes() -> tuple[str, str]:
    pasta = os.environ.get("OLIST_DATA_DIR")
    origem = Path(pasta) if pasta else RAIZ / "Database_Olist"
    if not (origem / ARQUIVOS["orders"]).is_file():
        pytest.skip(f"Dataset_Olist não encontrado em {origem}")
    return EXTRATOR.gerar(origem), EXTRATOR.gerar(origem)


@pytest.mark.dataset
def test_duas_execucoes_geram_a_mesma_saida(duas_execucoes: tuple[str, str]) -> None:
    assert duas_execucoes[0] == duas_execucoes[1]


@pytest.mark.dataset
def test_arquivo_versionado_e_o_que_o_script_gera(duas_execucoes: tuple[str, str]) -> None:
    assert ARQUIVO_JSON.read_text(encoding="utf-8") == duas_execucoes[0]


# ------------------------------------------------------------------ irreversibilidade (dataset)
def _candidatos(identificador: str) -> set[str]:
    """Derivações comuns de um id sem chave: hex de MD5, SHA-1 e SHA-256 do id, puro ou com os
    prefixos que o projeto já usou (``pedido:``, ``cliente:``), em minúsculas."""
    saidas: set[str] = set()
    for base in (identificador, "pedido:" + identificador, "cliente:" + identificador):
        for algoritmo in (hashlib.md5, hashlib.sha1, hashlib.sha256):
            saidas.add(algoritmo(base.encode()).hexdigest())
    return saidas


@pytest.mark.dataset
def test_nenhum_alias_e_reversivel_a_um_id_do_dataset() -> None:
    """M2: nenhum cp1_/ped_ do exemplo sai de um id do Database_Olist, nem por hash sem chave."""
    pasta = os.environ.get("OLIST_DATA_DIR")
    origem = Path(pasta) if pasta else RAIZ / "Database_Olist"
    if not (origem / ARQUIVOS["orders"]).is_file():
        pytest.skip(f"Dataset_Olist não encontrado em {origem}")
    texto = ARQUIVO_JSON.read_text(encoding="utf-8")
    hex_clientes = {a[4:] for a in re.findall(r"cp1_[0-9a-f]{32}", texto)}
    pedidos = set(re.findall(r"ped_\w+", texto))
    con = duckdb.connect()
    try:
        ids: set[str] = set()
        for chave, coluna in (
            ("customers", "customer_id"),
            ("customers", "customer_unique_id"),
            ("orders", "order_id"),
            ("sellers", "seller_id"),
        ):
            arquivo = str(origem / ARQUIVOS[chave])
            for (valor,) in con.execute(
                f'SELECT DISTINCT "{coluna}" FROM read_csv(?, header = true, all_varchar = true)',
                [arquivo],
            ).fetchall():
                ids.add(str(valor))
    finally:
        con.close()
    assert len(ids) > 90_000
    # 1) o alias nunca é o próprio id (nem o id sem prefixo) e o texto não carrega id nenhum
    assert not hex_clientes & ids
    assert not any(i in texto for i in ids)
    # 2) o alias não é hash sem chave de nenhum id (milhares de candidatos por id, ~1 milhão)
    candidatos = {d[:32] for i in ids for d in _candidatos(i)}
    assert not hex_clientes & candidatos
    assert not {p[4:] for p in pedidos} & {c[:16] for c in candidatos}
    # 3) por construção, só depende do ordinal
    n = len(hex_clientes)
    assert hex_clientes == {EXTRATOR.alias_cliente(k)[4:] for k in range(1, n + 1)}
    assert all(re.fullmatch(r"ped_\d{3}", p) for p in pedidos)
