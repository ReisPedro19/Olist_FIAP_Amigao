"""Extrai os dados de exemplo mascarados do Dataset_Olist para o protótipo (Req 45.3, 38.3).

Gera ``Prototipo/dados/exemplo.json``: um conjunto pequeno de Cards do Esquema_Card 1.1 que cobre os
quatro agentes e os estados que o Prototipo_Navegavel precisa, mais as Personas e a fila de
Reativação. O arquivo é determinístico: duas execuções sobre o mesmo Dataset_Olist produzem os
mesmos bytes. Nenhuma consulta usa o relógio do sistema: tudo parte da Data_Referencia da carga
(padrão: máximo de ``order_purchase_timestamp``).

Como funciona: a Carga_CSV e os Dados_Sinteticos vão para um DuckDB temporário, e as consultas
abaixo repetem as regras dos subagentes SQL do design (benchmark de 90 dias, frete, risco por rota
em 12 meses, ranking do Mercado, segmentação da Reativação). Cada Card parte de um exemplo do
próprio ``contratos/esquema_card/card.json`` e recebe os números calculados; antes de gravar, o
script valida cada Card contra o JSON Schema e confere que o arquivo não tem PII.

Privacidade (Req 38.3, 21.5, R-09):
- ``cliente_pseudo`` e ``order_id`` saem como aliases por ORDINAL, na ordem em que a extração os
  cria: ``cp1_<32 hex>`` (SHA-256 de um sal fixo de exemplo e do ordinal) e ``ped_001``,
  ``ped_002``... Nenhum alias é calculado a partir de um id do dataset, nem por hash, nem por
  HMAC, então não há como reverter um alias a um cliente ou pedido real, com ou sem chave.
  O formato ``cp1_[0-9a-f]{32}`` é o que o schema do Card exige. A ``PSEUDONIMO_CHAVE`` da
  Plataforma nunca é lida aqui.
- Os Dados_Sinteticos precisam de uma chave só para alocar Opt_In e canal por cliente durante a
  extração (``_CHAVE_ALOCACAO``). Ela é derivada de um rótulo fixo, vive só na memória deste
  processo e os pseudônimos que ela produz nunca chegam ao arquivo (o script confere isso).
- ``seller_id`` vira ``seller_001``, ``seller_002``. Não há CEP, cidade, nome nem texto livre do
  cliente. A única mensagem de cliente é um texto dos Dados_Sinteticos (``origem = 'sintetico'``),
  não um comentário real de avaliação.

Uso, com ``PYTHONPATH=src``:
``python scripts/extrair_exemplos.py [--origem Database_Olist] [--saida <arquivo.json>]``.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import re
import sys
import tempfile
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any, Final

import duckdb
import yaml
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from olist.agentes.mercado.relatorio_semanal import (
    DIA_ISO_DA_QUINTA_FEIRA,
    DIAS_DA_JANELA,
    frases_do_resumo,
)
from olist.agentes.mercado.s4_explicador import aviso_da_lista
from olist.agentes.reativacao.s5_redator import formatar_pct, preencher_template
from olist.agentes.reativacao.s5_redator import nome_da_categoria as nome_na_mensagem
from olist.agentes.reativacao.s6_validador import ConfigValidadorMensagem, revalidar_texto_editado
from olist.dados.carga_csv import carregar
from olist.dados.categoria_canonica import ler_nomes, nome_exibicao
from olist.dados.estado import conectar, criar_politica_contato
from olist.dados.sinteticos import carregar_sinteticos, ler_config

RAIZ: Final = Path(__file__).resolve().parents[1]
ORIGEM_PADRAO: Final = RAIZ / "Database_Olist"
SAIDA_PADRAO: Final = RAIZ / "Prototipo" / "dados" / "exemplo.json"
CONTRATOS: Final = RAIZ / "contratos"

# Sal fixo dos aliases de exemplo. Não é segredo e não entra nenhum dado do dataset: o alias é só
# função do ordinal. Mudar o sal muda os aliases, nunca o vínculo com clientes reais.
SAL_ALIAS: Final = "olist-prototipo-exemplo-v1"
# Template da mensagem de reativação do exemplo: cupom no canal de maior peso (``email``), como a
# API da Reativação escolhe o canal (RAPI-P14 de ``docs/decisoes/reativacao-api.md``).
TEMPLATE_REATIVACAO: Final = "tpl_reativacao_cupom_email"
# Chave interna para alocar os Dados_Sinteticos por cliente (mantém a extração determinística).
# Não é segredo, não é a PSEUDONIMO_CHAVE e nada derivado dela é gravado no arquivo.
_CHAVE_ALOCACAO: Final = hashlib.sha256(b"extrair_exemplos:alocacao-sintetica:v1").digest()

AMOSTRA_MINIMA: Final = 30  # limites.amostra_minima (Req 10.4)
LIMIAR_RISCO_MEDIO: Final = 0.05
LIMIAR_RISCO_ALTO: Final = 0.15
LIMIAR_SINAL_PESA: Final = 20.0
LIMIAR_CONCENTRACAO: Final = 0.675  # mercado.ranking.limiar_concentracao
CORTE_POR_CATEGORIA: Final = 2
EXPOSICAO_MINIMA: Final = 1
PESOS_SCORE: Final = (0.5, 0.3, 0.2)  # demanda, espaço, concorrência
HORA_ABERTURA: Final = "T09:00:00+00:00"
STATUS_EM_TRANSITO: Final = ("shipped", "invoiced", "processing", "approved")

# Janelas em SQL. ``ref`` é a Data_Referencia (parâmetro), nunca a data atual.
J90 = "{c} > CAST(? AS TIMESTAMP) - INTERVAL 90 DAY AND {c} < CAST(? AS TIMESTAMP) + INTERVAL 1 DAY"
J12M = (
    "{c} > CAST(? AS TIMESTAMP) - INTERVAL 12 MONTH AND {c} < CAST(? AS TIMESTAMP) + INTERVAL 1 DAY"
)


class ErroExtracao(RuntimeError):
    """Os dados não oferecem um caso que o protótipo exige, ou o resultado violou uma regra."""


# --------------------------------------------------------------------------- utilidades


class Aliases:
    """Aliases de exemplo por ordinal de aparição. O id interno só serve de chave do dicionário:
    o alias não é calculado a partir dele (nem por hash nem por HMAC)."""

    def __init__(self) -> None:
        self._clientes: dict[str, int] = {}
        self._pedidos: dict[str, int] = {}

    def cliente(self, interno: str) -> str:
        return alias_cliente(self._clientes.setdefault(interno, len(self._clientes) + 1))

    def pedido(self, interno: str) -> str:
        return alias_pedido(self._pedidos.setdefault(interno, len(self._pedidos) + 1))


def alias_cliente(ordinal: int) -> str:
    """``cp1_<32 hex>`` derivado só do sal de exemplo e do ordinal (formato do schema do Card)."""
    resumo = hashlib.sha256(f"{SAL_ALIAS}:cliente:{ordinal}".encode()).hexdigest()
    return "cp1_" + resumo[:32]


def alias_pedido(ordinal: int) -> str:
    return f"ped_{ordinal:03d}"


_ALIASES = Aliases()


def pseudonimo_cliente(interno: str) -> str:
    """Alias do cliente (``cp1_...``) pelo ordinal de aparição, na extração em curso."""
    return _ALIASES.cliente(interno)


def pseudonimo_pedido(interno: str) -> str:
    """Alias do pedido (``ped_NNN``) pelo ordinal de aparição, na extração em curso."""
    return _ALIASES.pedido(interno)


def dec2(valor: object) -> Decimal:
    """Decimal com duas casas, meio para cima (Req 4.7)."""
    return Decimal(str(valor)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def texto_brl(valor: Decimal) -> str:
    """``R$ 1.234,56``."""
    inteiro, frac = f"{valor:.2f}".split(".")
    grupos: list[str] = []
    while len(inteiro) > 3:
        grupos.insert(0, inteiro[-3:])
        inteiro = inteiro[:-3]
    grupos.insert(0, inteiro)
    return f"R$ {'.'.join(grupos)},{frac}"


# Categorias do seletor do protótipo (`GET /v1/categorias`): `rotulo` vem do mesmo YAML.
CATEGORIAS_DO_SELETOR: Final = (
    "beleza_saude",
    "cama_mesa_banho",
    "esporte_lazer",
    "informatica_acessorios",
    "moveis_decoracao",
    "relogios_presentes",
    "sinalizacao_e_seguranca",
    "utilidades_domesticas",
)


def nome_da_categoria(categoria: str) -> str:
    """Nome de exibição pt-BR de ``config/categorias_nome.yaml`` (gate 6.6, A-07; Req 46.16)."""
    return nome_exibicao(categoria, ler_nomes())


def nivel_risco(prob: float) -> str:
    if prob <= LIMIAR_RISCO_MEDIO:
        return "baixa"
    return "media" if prob <= LIMIAR_RISCO_ALTO else "alta"


def nivel_confianca_rota(n: int) -> str:
    if n >= 200:
        return "alta"
    return "media" if n >= AMOSTRA_MINIMA else "baixa"


def nivel_confianca_agente(n_min: int) -> str:
    if n_min >= 30:
        return "alta"
    return "media" if n_min >= 10 else "baixa"


def rotulo_nivel(nivel: str) -> str:
    return "média" if nivel == "media" else nivel


def consultar(con: duckdb.DuckDBPyConnection, sql: str, *params: object) -> list[tuple[Any, ...]]:
    return con.execute(sql, list(params)).fetchall()


def uma_linha(con: duckdb.DuckDBPyConnection, sql: str, *params: object) -> tuple[Any, ...]:
    linhas = consultar(con, sql, *params)
    if not linhas:
        raise ErroExtracao("consulta sem resultado: " + " ".join(sql.split())[:120])
    return linhas[0]


def janela(modelo: str, coluna: str) -> str:
    return modelo.format(c=coluna)


# --------------------------------------------------------------------------- contratos


def _carregar_contratos() -> tuple[Registry[Any], dict[str, Any]]:
    registro: Registry[Any] = Registry()
    card: dict[str, Any] = {}
    for caminho in sorted(CONTRATOS.rglob("*.json")):
        if "_exemplos_invalidos" in caminho.parts:
            continue
        doc = json.loads(caminho.read_text(encoding="utf-8"))
        registro = registro.with_resource(
            doc["$id"], Resource.from_contents(doc, default_specification=DRAFT202012)
        )
        if caminho == CONTRATOS / "esquema_card" / "card.json":
            card = doc
    return registro, card


def carregar_validador() -> tuple[Draft202012Validator, list[dict[str, Any]], list[str]]:
    """Validador do Esquema_Card 1.1, os exemplos do schema e as 27 UFs."""
    registro, card = _carregar_contratos()
    comum = json.loads((CONTRATOS / "comum.json").read_text(encoding="utf-8"))
    validador = Draft202012Validator(
        card, registry=registro, format_checker=Draft202012Validator.FORMAT_CHECKER
    )
    return validador, list(card["examples"]), list(comum["$defs"]["uf"]["enum"])


# --------------------------------------------------------------------------- PII


PADROES_PII: Final = {
    "email": re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
    "url": re.compile(r"https?://|www\.", re.IGNORECASE),
    "cpf": re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b"),
    "cep": re.compile(r"\b\d{5}-\d{3}\b|\b(?:CEP|cep)\D{0,3}\d{5,8}\b"),
    "telefone": re.compile(r"(?:\+?55\s?)?\(?\b\d{2}\)?\s?9?\d{4}[-\s]\d{4}\b"),
}
HEX32: Final = re.compile(r"\b[0-9a-f]{32}\b")


def achados_pii(texto: str, ids_proibidos: frozenset[str] = frozenset()) -> list[str]:
    """Nomes dos padrões de PII encontrados em ``texto`` e ids brutos do dataset (se dados)."""
    achados = [nome for nome, padrao in PADROES_PII.items() if padrao.search(texto)]
    if ids_proibidos and any(h in ids_proibidos for h in HEX32.findall(texto)):
        achados.append("id_bruto_do_dataset")
    return achados


def ids_brutos(con: duckdb.DuckDBPyConnection) -> frozenset[str]:
    """Ids do dataset que não podem aparecer no arquivo: cliente, pedido e seller em claro."""
    consultas = (
        "SELECT customer_id FROM customers",
        "SELECT customer_unique_id FROM customers",
        "SELECT order_id FROM orders",
        "SELECT seller_id FROM sellers",
    )
    return frozenset(str(r[0]) for q in consultas for r in con.execute(q).fetchall())


# --------------------------------------------------------------------------- personas


@dataclass(frozen=True)
class Persona:
    alias: str  # seller_001
    seller_id: str  # id do dataset (nunca sai no arquivo)
    uf: str
    categoria: str
    assinante: bool
    papel: str


def escolher_personas(con: duckdb.DuckDBPyConnection, ref: date) -> tuple[Persona, Persona]:
    """Persona 1: assinante Olist Plus com mais vendas em 90 dias. Persona 2: vendedor de uma
    categoria com amostra abaixo do piso, para o estado ``dados insuficientes``."""
    j = janela(J90, "o.order_purchase_timestamp")
    p1 = uma_linha(
        con,
        f"SELECT v.seller_id, s.seller_state FROM v_amigao_vendas AS v "
        f"JOIN orders AS o USING (order_id) JOIN v_amigao_seller AS s USING (seller_id) "
        f"JOIN sinteticos_assinatura AS a ON a.seller_id = v.seller_id "
        f"WHERE v.order_status = 'delivered' AND {j} AND a.ativo_desde <= ? "
        f"AND (a.ativo_ate IS NULL OR a.ativo_ate >= ?) "
        f"GROUP BY 1, 2 ORDER BY count(*) DESC, 1 LIMIT 1",
        ref,
        ref,
        ref,
        ref,
    )
    cat1 = uma_linha(
        con,
        f"SELECT v.categoria_canonica FROM v_amigao_vendas AS v JOIN orders AS o USING (order_id) "
        f"WHERE v.seller_id = ? AND v.order_status = 'delivered' AND {j} "
        f"AND v.categoria_canonica IS NOT NULL GROUP BY 1 ORDER BY count(*) DESC, 1 LIMIT 1",
        p1[0],
        ref,
        ref,
    )[0]
    cat2 = uma_linha(
        con,
        f"SELECT v.categoria_canonica FROM v_amigao_vendas AS v JOIN orders AS o USING (order_id) "
        f"WHERE v.order_status = 'delivered' AND {j} AND v.categoria_canonica IS NOT NULL "
        f"GROUP BY 1 HAVING count(*) < {AMOSTRA_MINIMA} ORDER BY count(*) DESC, 1 LIMIT 1",
        ref,
        ref,
    )[0]
    p2 = uma_linha(
        con,
        "SELECT v.seller_id, s.seller_state FROM v_amigao_vendas AS v "
        "JOIN v_amigao_seller AS s USING (seller_id) "
        "WHERE v.categoria_canonica = ? AND v.seller_id <> ? "
        "GROUP BY 1, 2 ORDER BY count(*) DESC, 1 LIMIT 1",
        cat2,
        p1[0],
    )
    return (
        Persona("seller_001", p1[0], p1[1], cat1, True, "assinante com histórico completo"),
        Persona("seller_002", p2[0], p2[1], cat2, False, "categoria com poucas vendas"),
    )


# --------------------------------------------------------------------------- Amigão


@dataclass(frozen=True)
class Rotas:
    rotas: list[dict[str, Any]]
    classe: str
    confianca: str
    n: int
    prob_ponderada: float
    destinos_alto_risco: list[str]


def calcular_rotas(
    con: duckdb.DuckDBPyConnection, ref: date, uf_origem: str, categoria: str, ufs: Sequence[str]
) -> Rotas:
    """S4: 27 rotas a partir da UF do vendedor e agregado ponderado pela categoria (R-01)."""
    j_rota = janela(J12M, "order_purchase_timestamp")
    dados = {
        r[0]: r
        for r in consultar(
            con,
            f"SELECT uf_destino, count(*), avg(atraso_operacional::INT), avg(prazo_dias) "
            f"FROM v_amigao_rota WHERE uf_origem = ? AND order_status = 'delivered' AND valido "
            f"AND order_delivered_customer_date IS NOT NULL AND {j_rota} GROUP BY 1",
            uf_origem,
            ref,
            ref,
        )
    }
    j_cat = janela(J12M, "o.order_purchase_timestamp")
    pesos = {
        r[0]: int(r[1])
        for r in consultar(
            con,
            f"SELECT d.uf_destino, count(DISTINCT d.order_id) FROM v_mercado_demanda AS d "
            f"JOIN orders AS o USING (order_id) WHERE d.categoria_canonica = ? "
            f"AND d.order_status = 'delivered' AND {j_cat} GROUP BY 1",
            categoria,
            ref,
            ref,
        )
    }
    rotas: list[dict[str, Any]] = []
    for uf in sorted(ufs):
        if uf in dados:
            _, n, prob, prazo = dados[uf]
            n, prob, prazo = int(n), float(prob), float(prazo)
            aviso = None
        else:
            n, prob, prazo, aviso = 0, 0.0, 0.0, "rota_sem_dados"
        rotas.append(
            {
                "uf_destino": uf,
                "prazo_medio_dias": round(prazo, 1),
                "prob_atraso": round(prob, 4),
                "classe": nivel_risco(prob) if n else "baixa",
                "confianca_rota": nivel_confianca_rota(n),
                "n": n,
                "aviso": aviso,
            }
        )
    total_peso = sum(pesos.get(r["uf_destino"], 0) for r in rotas)
    if total_peso:
        ponderada = (
            sum(r["prob_atraso"] * pesos.get(r["uf_destino"], 0) for r in rotas) / total_peso
        )
    else:
        ponderada = 0.0
    n_agregado = sum(r["n"] for r in rotas)
    alto = [
        r["uf_destino"]
        for r in rotas
        if r["classe"] == "alta" and r["confianca_rota"] in ("media", "alta")
    ]
    return Rotas(
        rotas,
        nivel_risco(ponderada),
        nivel_confianca_rota(n_agregado),
        n_agregado,
        round(ponderada, 4),
        alto,
    )


def montar_amigao(
    con: duckdb.DuckDBPyConnection,
    ref: date,
    persona: Persona,
    ufs: Sequence[str],
    modelos: dict[str, dict[str, Any]],
    numero: int,
) -> dict[str, Any]:
    """Card do Amigão (S1 a S6) para a categoria da persona, com Preco_Alvo ou sem amostra."""
    cat = persona.categoria
    j = janela(J90, "o.order_purchase_timestamp")
    n2, q = uma_linha(
        con,
        f"SELECT count(*), quantile_cont(v.price, [0.25, 0.5, 0.75]) FROM v_amigao_vendas AS v "
        f"JOIN orders AS o USING (order_id) WHERE v.categoria_canonica = ? "
        f"AND v.order_status = 'delivered' AND {j}",
        cat,
        ref,
        ref,
    )
    n2 = int(n2)
    n3, frete_medio = uma_linha(
        con,
        f"SELECT count(*), avg(v.freight_value) FROM v_amigao_vendas AS v "
        f"JOIN orders AS o USING (order_id) JOIN v_amigao_seller AS s USING (seller_id) "
        f"WHERE v.categoria_canonica = ? AND s.seller_state = ? "
        f"AND v.order_status = 'delivered' AND {j}",
        cat,
        persona.uf,
        ref,
        ref,
    )
    n3 = int(n3)
    rotas = calcular_rotas(con, ref, persona.uf, cat, ufs)
    insuficiente = n2 < AMOSTRA_MINIMA or n3 < AMOSTRA_MINIMA
    n_min = min(n2, n3, rotas.n)
    conf = "baixa" if insuficiente else nivel_confianca_agente(n_min)

    modelo = copy.deepcopy(modelos["amigao_insuficiente" if insuficiente else "amigao_analisado"])
    corpo = modelo["corpo"]
    corpo["risco"] = {
        "classe": rotas.classe,
        "confianca_rota": rotas.confianca,
        "destinos_alto_risco": rotas.destinos_alto_risco,
    }
    motivos: list[str] = []
    if rotas.classe == "alta":
        motivos.append(
            "Risco logístico alto"
            + (" com confiança baixa na rota." if rotas.confianca == "baixa" else ".")
        )

    if insuficiente:
        preco = dec2(
            uma_linha(
                con,
                "SELECT quantile_cont(price, 0.5) FROM v_amigao_vendas "
                "WHERE categoria_canonica = ?",
                cat,
            )[0]
        )
        corpo["cadastro"] = {
            "categoria_canonica": cat,
            "nome_exibicao": nome_da_categoria(cat),
            "preco_brl": f"{preco:.2f}",
            "uf_vendedor": persona.uf,
        }
        corpo["preco_alvo"] = None
        corpo["motivo_preco_alvo"] = "dados_insuficientes"
        corpo["base_preco_alvo"] = {"n": n2, "data_referencia": ref.isoformat()}
        corpo["confianca"] = {
            "confianca_agente": conf,
            "motivos": ["Dados insuficientes para estimar o preço.", *motivos][:3],
        }
        corpo["card_resumo"]["risco"] = rotulo_nivel(rotas.classe)
        corpo["card_resumo"]["confianca"] = rotulo_nivel(conf)
        modelo["dados_insuficientes"] = True
    else:
        p25, p50, p75 = (dec2(x) for x in q)
        preco_alvo = p50
        preco = dec2(p50 * Decimal("1.12"))
        percentil = uma_linha(
            con,
            f"SELECT 100.0 * sum((v.price <= ?)::INT) / count(*) FROM v_amigao_vendas AS v "
            f"JOIN orders AS o USING (order_id) WHERE v.categoria_canonica = ? "
            f"AND v.order_status = 'delivered' AND {j}",
            preco,
            cat,
            ref,
            ref,
        )[0]
        posicao = (
            "abaixo_da_faixa"
            if preco < p25
            else "acima_da_faixa"
            if preco > p75
            else "dentro_da_faixa"
        )
        frete = dec2(frete_medio)
        pct = round(float(frete / preco * 100), 1)
        pesa = pct > LIMIAR_SINAL_PESA
        if pesa:
            motivos.append("O frete pesa sobre o preço.")
        corpo["cadastro"] = {
            "categoria_canonica": cat,
            "nome_exibicao": nome_da_categoria(cat),
            "preco_brl": f"{preco:.2f}",
            "uf_vendedor": persona.uf,
        }
        corpo["preco_alvo"] = f"{preco_alvo:.2f}"
        corpo["motivo_preco_alvo"] = None
        corpo["base_preco_alvo"] = {"n": n2, "data_referencia": ref.isoformat()}
        corpo["faixa"] = {
            "p25": float(p25),
            "p50": float(p50),
            "p75": float(p75),
            "posicao": posicao,
            "percentil_preco": round(float(percentil), 1),
        }
        corpo["frete"] = {
            "frete_medio": float(frete),
            "frete_sobre_preco_pct": pct,
            "sinal_pesa": pesa,
        }
        corpo["confianca"] = {
            "confianca_agente": conf,
            "motivos": [f"Amostra de {n2} pedidos nos últimos 90 dias.", *motivos][:3],
        }
        corpo["limites_ativos"] = {"fora_faixa": posicao != "dentro_da_faixa", "sinal_pesa": pesa}
        frases = {
            "dentro_da_faixa": "O preço pretendido está dentro da faixa dos últimos 90 dias.",
            "abaixo_da_faixa": "O preço pretendido está abaixo da faixa dos últimos 90 dias.",
            "acima_da_faixa": "O preço pretendido está acima da faixa dos últimos 90 dias.",
        }
        corpo["texto"] = {
            "frases": [frases[posicao]]
            + (["O frete pesa sobre o preço."] if pesa else [])
            + (
                ["O risco logístico das rotas do vendedor é alto."]
                if rotas.classe == "alta"
                else []
            ),
            "bullets": [f"Preço sugerido: {texto_brl(preco_alvo)}."],
        }
        corpo["card_resumo"] = {
            "preco_alvo": texto_brl(preco_alvo),
            "faixa": f"{texto_brl(p25)} a {texto_brl(p75)}",
            "frete": texto_brl(frete),
            "risco": rotulo_nivel(rotas.classe),
            "confianca": rotulo_nivel(conf),
        }

    modelo.update(
        {
            "card_id": f"card-amigao-{numero:04d}",
            "versao_card": 1,
            "seller_id": persona.alias,
            "correlacao": f"c-exemplo-{numero:04d}",
            "versao_config": 1,
            "data_referencia": ref.isoformat(),
            "confianca": conf,
            "n": n_min,
        }
    )
    return modelo


# --------------------------------------------------------------------------- Reviews + Alertas


def _contato(
    con: duckdb.DuckDBPyConnection, cliente: str, ref: date
) -> tuple[dict[str, Any], bool]:
    """Contato liberado ou bloqueado (política única, R-08) e se há reclamação em aberto."""
    opt_in, validade, opt_out, reclamacao = uma_linha(
        con,
        "SELECT opt_in, opt_in_validade, opt_out, reclamacao_em_aberto "
        "FROM v_politica_contato WHERE cliente_pseudo = ?",
        cliente,
    )
    if opt_out:
        return {"opt_in": False, "bloqueio": "opt_out"}, bool(reclamacao)
    valido = bool(opt_in) and validade is not None and validade >= ref
    return {"opt_in": valido, "bloqueio": None if valido else "sem_opt_in"}, bool(reclamacao)


def _pedidos_em_atraso(
    con: duckdb.DuckDBPyConnection, ref: date, seller: str
) -> list[tuple[Any, ...]]:
    marcas = ", ".join("?" for _ in STATUS_EM_TRANSITO)
    return consultar(
        con,
        f"SELECT p.order_id, p.cliente_pseudo, p.order_estimated_delivery_date, "
        f"i.categoria_canonica, p.order_status "
        f"FROM v_reviews_pedido AS p JOIN v_reviews_item AS i USING (order_id) "
        f"WHERE i.seller_id = ? AND i.order_item_id = 1 AND p.order_status IN ({marcas}) "
        f"AND p.order_estimated_delivery_date < CAST(? AS TIMESTAMP) "
        f"AND p.order_purchase_timestamp > CAST(? AS TIMESTAMP) - INTERVAL 12 MONTH "
        f"ORDER BY p.order_estimated_delivery_date DESC, p.order_id",
        seller,
        *STATUS_EM_TRANSITO,
        ref,
        ref,
    )


def _rascunho(
    con: duckdb.DuckDBPyConnection, cliente: str, ped_pseudo: str, prevista: date, dias: int
) -> dict[str, Any]:
    canal = uma_linha(
        con, "SELECT canal_preferido FROM sinteticos_canal WHERE cliente_pseudo = ?", cliente
    )[0]
    tpl = uma_linha(
        con, "SELECT texto FROM sinteticos_template WHERE id = ?", f"tpl_atraso_{canal}"
    )[0]
    texto = tpl.format(numero_pedido=ped_pseudo, data_prevista=prevista.strftime("%d/%m/%Y"))
    return {
        "rascunho_id": "rasc-0001",
        "versao": 1,
        "resumo": f"Pedido está {dias} dias após a estimativa de entrega.",
        "resposta": texto,
        "tom": "empatico",
        "checks": [],
        "status": "proposto",
    }


def montar_review_proativo(
    con: duckdb.DuckDBPyConnection,
    ref: date,
    persona: Persona,
    modelos: dict[str, dict[str, Any]],
    numero: int,
    com_opt_in: bool,
) -> dict[str, Any]:
    """Caso proativo de atraso do seller. ``com_opt_in`` escolhe o contato liberado ou bloqueado."""
    for order_id, cliente, estimada, _cat, _status in _pedidos_em_atraso(
        con, ref, persona.seller_id
    ):
        contato, _ = _contato(con, cliente, ref)
        if contato["opt_in"] != com_opt_in:
            continue
        prevista = estimada.date()
        dias = (ref - prevista).days
        modelo = copy.deepcopy(modelos["review_aberto"])
        corpo = modelo["corpo"]
        ped = pseudonimo_pedido(order_id)
        corpo.update(
            {
                "caso_id": f"caso-{numero:04d}",
                "cliente_pseudo": pseudonimo_cliente(cliente),
                "order_id": ped,
                "rascunho": _rascunho(con, cliente, ped, prevista, dias),
                "contato": contato,
                "tempos": {
                    "aberto_em": ref.isoformat() + HORA_ABERTURA,
                    "aberto_ha_dias": 0,
                    "primeira_resposta_em": None,
                },
            }
        )
        if not com_opt_in:
            # Bloqueado: sem `aprovar`. O opt-out só sai se já estiver registrado (R-18, #331).
            retiradas = ("aprovar", "registrar_pedido_opt_out")
            if contato["bloqueio"] != "opt_out":
                retiradas = ("aprovar",)
            modelo["acoes_permitidas"] = [
                a for a in modelo["acoes_permitidas"] if a not in retiradas
            ]
        modelo.update(_cabecalho(persona, ref, numero, "review", "reviews_alertas"))
        modelo["sinais_contexto"] = []
        return modelo
    raise ErroExtracao(f"sem pedido em atraso com opt_in={com_opt_in} para {persona.alias}")


def montar_review_escalado(
    con: duckdb.DuckDBPyConnection,
    ref: date,
    persona: Persona,
    modelos: dict[str, dict[str, Any]],
    numero: int,
) -> dict[str, Any]:
    """Caso reativo escalado, severidade alta, a partir de uma mensagem sintética agressiva."""
    termos = [
        r[0] for r in consultar(con, "SELECT termo FROM sinteticos_termos WHERE tipo = 'agressivo'")
    ]
    textos = [
        r[0] for r in consultar(con, "SELECT DISTINCT texto FROM sinteticos_mensagem ORDER BY 1")
    ]
    texto = next((t for t in textos if any(x in t.lower() for x in sorted(termos))), None)
    if texto is None:
        raise ErroExtracao("nenhuma mensagem sintética com termo agressivo")
    j = janela(J12M, "p.order_purchase_timestamp")
    linha = uma_linha(
        con,
        f"SELECT p.order_id, p.cliente_pseudo FROM v_reviews_pedido AS p "
        f"JOIN v_reviews_item AS i USING (order_id) JOIN v_reviews_avaliacao AS a USING (order_id) "
        f"JOIN rota_pedido AS r USING (order_id) "
        f"WHERE i.seller_id = ? AND i.order_item_id = 1 AND p.order_status = 'delivered' "
        f"AND r.atraso_operacional AND a.review_score <= 2 AND {j} "
        f"ORDER BY p.order_purchase_timestamp DESC, p.order_id LIMIT 1",
        persona.seller_id,
        ref,
        ref,
    )
    modelo = copy.deepcopy(modelos["review_escalado"])
    contato, _ = _contato(con, linha[1], ref)
    modelo["corpo"].update(
        {
            "caso_id": f"caso-{numero:04d}",
            "cliente_pseudo": pseudonimo_cliente(linha[1]),
            "order_id": pseudonimo_pedido(linha[0]),
            "mensagem_cliente": texto,
            "classificacao": {
                "motivo": "atraso",
                "sentimento": "negativo",
                "severidade": "alta",
                "confianca_clf": 0.91,
                "origem": "ia",
            },
            "escalonamento": {"escalado": True, "motivo": "tom_severo", "juridico": False},
            "contato": contato,
            "tempos": {
                "aberto_em": ref.isoformat() + HORA_ABERTURA,
                "aberto_ha_dias": 0,
                "primeira_resposta_em": None,
            },
        }
    )
    modelo.update(_cabecalho(persona, ref, numero, "review", "reviews_alertas"))
    modelo["sinais_contexto"] = []
    return modelo


def _cabecalho(
    persona: Persona, ref: date, numero: int, prefixo: str, agente: str
) -> dict[str, Any]:
    return {
        "card_id": f"card-{prefixo}-{numero:04d}",
        "versao_card": 1,
        "agente": agente,
        "seller_id": persona.alias,
        "correlacao": f"c-exemplo-{numero:04d}",
        "versao_config": 1,
        "data_referencia": ref.isoformat(),
    }


# --------------------------------------------------------------------------- Mercado
#: Cenários da tela do Mercado para a API simulada (``?mercado=<cenario>``; OpenAPI 1.8.0,
#: ``Oportunidades``). Sem número calculado: só o que muda na resposta. ``atingiram_piso`` é nulo
#: quando o motivo vem do S1 (o S3 não roda) e 0 quando vem do S3 (o S1 está apto e nenhum par sobra
#: depois da exclusão, Req 16.9). ``itens`` corta o ranking nas primeiras posições (Req 17.4).
CENARIOS_MERCADO: Final[dict[str, dict[str, Any]]] = {
    "sem_data_referencia": {
        "data_referencia": None,
        "motivo_lista_vazia": "sem_data_referencia",
        "atingiram_piso": None,
    },
    "sem_carga": {"motivo_lista_vazia": "sem_carga", "atingiram_piso": None},
    "amostra_insuficiente": {"motivo_lista_vazia": "amostra_insuficiente", "atingiram_piso": 0},
    "perfil_incompleto": {"perfil_insuficiente": True},
    "lista_curta": {"itens": 3, "atingiram_piso": 3},
}


def montar_mercado(
    con: duckdb.DuckDBPyConnection,
    ref: date,
    persona: Persona,
    modelo_base: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Top 5 do Mercado (S3): métricas por (categoria, UF) em 90 dias, score e controle de viés."""
    j = janela(J90, "o.order_purchase_timestamp")
    base = (
        f"FROM order_items AS oi JOIN orders AS o USING (order_id) "
        f"JOIN customers AS c ON c.customer_id = o.customer_id "
        f"JOIN products AS p ON p.product_id = oi.product_id "
        f"JOIN categoria_canonica AS cc ON cc.product_category_name = p.product_category_name "
        f"WHERE o.order_status = 'delivered' AND {j}"
    )
    metricas = consultar(
        con,
        f"SELECT cc.categoria_canonica, c.customer_state, count(DISTINCT o.order_id), "
        f"count(DISTINCT oi.seller_id), quantile_cont(oi.price, 0.25), "
        f"quantile_cont(oi.price, 0.75), "
        f"avg(oi.freight_value), "
        f"avg(date_diff('second', o.order_purchase_timestamp, "
        f"o.order_delivered_customer_date) / 86400.0) "
        f"{base} AND cc.categoria_canonica IS NOT NULL GROUP BY 1, 2 "
        f"HAVING count(DISTINCT o.order_id) >= {AMOSTRA_MINIMA}",
        ref,
        ref,
    )
    receitas: dict[tuple[str, str], list[float]] = {}
    for cat, uf, valor in consultar(
        con,
        f"SELECT cc.categoria_canonica, c.customer_state, sum(oi.price) {base} "
        f"AND cc.categoria_canonica IS NOT NULL GROUP BY cc.categoria_canonica, c.customer_state, "
        f"oi.seller_id ORDER BY 1, 2, 3 DESC",
        ref,
        ref,
    ):
        receitas.setdefault((cat, uf), []).append(float(valor))
    ja_vende = {
        (r[0], r[1])
        for r in consultar(
            con,
            "SELECT DISTINCT cc.categoria_canonica, c.customer_state FROM order_items AS oi "
            "JOIN orders AS o USING (order_id) "
            "JOIN customers AS c ON c.customer_id = o.customer_id "
            "JOIN products AS p ON p.product_id = oi.product_id "
            "JOIN categoria_canonica AS cc ON cc.product_category_name = p.product_category_name "
            "WHERE oi.seller_id = ?",
            persona.seller_id,
        )
    }
    cands: list[dict[str, Any]] = []
    for cat, uf, volume, conc_n, p25, p75, frete, prazo in metricas:
        if (cat, uf) in ja_vende:
            continue
        vals = sorted(receitas[(cat, uf)], reverse=True)
        top = max(1, math.ceil(0.1 * len(vals)))
        cands.append(
            {
                "categoria": cat,
                "uf": uf,
                "volume": int(volume),
                "concorrentes": int(conc_n),
                "concentracao": round(sum(vals[:top]) / sum(vals), 4),
                "p25": float(dec2(p25)),
                "p75": float(dec2(p75)),
                "frete": float(dec2(frete)),
                "prazo": round(float(prazo), 1),
            }
        )
    if not cands:
        raise ErroExtracao("nenhum candidato do Mercado atingiu o piso de amostra")

    def minmax(valores: list[float]) -> list[float]:
        lo, hi = min(valores), max(valores)
        return [0.0 if hi == lo else (v - lo) / (hi - lo) for v in valores]

    demanda = minmax([float(c["volume"]) for c in cands])
    concorrencia = minmax([float(c["concorrentes"]) for c in cands])
    for c, d, k in zip(cands, demanda, concorrencia, strict=True):
        # Fatores do score_comb para `decisoes` (Req 48.3; S3 `Oportunidade.decisoes`):
        # valor do fator, peso e contribuição.
        c["fatores"] = (
            ("score_demanda", d, PESOS_SCORE[0]),
            ("score_espaco", 1 - c["concentracao"], PESOS_SCORE[1]),
            ("score_concorrencia", 1 - k, PESOS_SCORE[2]),
        )
        c["score"] = round(
            PESOS_SCORE[0] * d
            + PESOS_SCORE[1] * (1 - c["concentracao"])
            + PESOS_SCORE[2] * (1 - k),
            2,
        )
        c["baixa"] = c["concentracao"] < LIMIAR_CONCENTRACAO

    def ordem(c: dict[str, Any]) -> tuple[Any, ...]:
        return (-c["score"], -c["volume"], c["concentracao"], c["categoria"], c["uf"])

    ordenados = sorted(cands, key=ordem)
    por_categoria: Counter[str] = Counter()
    escolhidos: list[dict[str, Any]] = []
    reservas = min(EXPOSICAO_MINIMA, sum(1 for c in ordenados if c["baixa"]))
    for c in ordenados:
        if len(escolhidos) >= reservas:
            break
        if c["baixa"] and por_categoria[c["categoria"]] < CORTE_POR_CATEGORIA:
            escolhidos.append(c)
            por_categoria[c["categoria"]] += 1
    for c in ordenados:
        if len(escolhidos) >= 5:
            break
        if c not in escolhidos and por_categoria[c["categoria"]] < CORTE_POR_CATEGORIA:
            escolhidos.append(c)
            por_categoria[c["categoria"]] += 1
    top5 = sorted(escolhidos, key=ordem)[:5]

    cards = []
    for posicao, c in enumerate(top5, start=1):
        modelo = copy.deepcopy(modelo_base)
        pct = round(c["concentracao"] * 100)
        modelo.update(_cabecalho(persona, ref, posicao, "mercado", "mercado"))
        confianca = nivel_confianca_rota(c["volume"])
        modelo.update({"confianca": confianca, "n": c["volume"]})
        # S3 é etapa de REGRA (score e ranking sobre as métricas do SQL), como na API (18.8, A19).
        modelo["trilha"] = [
            {**e, "tipo": "regra"} if e["etapa"] == "S3" else e for e in modelo["trilha"]
        ]
        modelo["decisoes"] = [
            {
                "regra": regra,
                "valor": round(fator, 4),
                "limiar": peso,
                "resultado": f"{round(fator * peso, 4):.4f}",
            }
            for regra, fator, peso in c["fatores"]
        ]
        modelo["dado_sensivel"] = False
        modelo["corpo"] = {
            "oportunidade_id": f"op-{c['categoria']}-{c['uf']}-{ref.isoformat()}",
            "posicao_ranking": posicao,
            "status": "nova",
            "categoria": c["categoria"],
            "nome_exibicao": nome_da_categoria(c["categoria"]),
            "uf": c["uf"],
            "score": c["score"],
            "metricas": {
                "concorrentes": c["concorrentes"],
                "concentracao_top10": c["concentracao"],
                "preco_p25": c["p25"],
                "preco_p75": c["p75"],
                "frete_medio": c["frete"],
                "prazo_medio": c["prazo"],
            },
            "texto": {
                "titulo": f"{nome_da_categoria(c['categoria'])} em {c['uf']}",
                "dado_chave": (
                    f"{c['concorrentes']} concorrentes e {pct}% da receita nos maiores sellers."
                ),
                "frases": [
                    f"A categoria teve {c['volume']} pedidos entregues em 90 dias neste destino."
                ],
                "bullets": ["Avalie seguir a oportunidade."],
                "proximo_passo": "Seguir para abrir o cadastro guiado.",
            },
            "origem": {"data_referencia": ref.isoformat(), "n_amostra": c["volume"]},
            "ranking": {"atingiram_piso": len(cands)},
        }
        cards.append(modelo)
    return cards, {"candidatos_avaliados": len(cands), "atingiram_piso": len(cands)}


# --------------------------------------------------------------------------- Relatório semanal
#: Hora de gravação do relatório de exemplo (``gerado_em``). Fixa: o script não lê o relógio.
HORA_RELATORIO: Final = "T06:00:00+00:00"
#: Cenários do Mercado sem relatório gravado: sem carga e sem Data_Referencia o Agendador não
#: gerou nenhum, e a API responde 404 (``RelatorioSemanal``, OpenAPI 1.9.0).
CENARIOS_SEM_RELATORIO: Final = frozenset({"sem_data_referencia", "sem_carga"})


def quinta_do_relatorio(ref: date) -> date:
    """Quinta-feira mais recente até a Data_Referencia, inclusive: a do relatório vigente (17.5)."""
    return ref - timedelta(days=(ref.isoweekday() - DIA_ISO_DA_QUINTA_FEIRA) % 7)


def oportunidades_do_cenario(cards: list[dict[str, Any]], cenario: dict[str, Any]) -> list[Any]:
    """Mesmo corte da lista na API simulada: nenhuma com motivo, senão as ``itens`` primeiras."""
    if cenario.get("motivo_lista_vazia"):
        return []
    itens = cenario.get("itens")
    return cards[:itens] if isinstance(itens, int) else cards


def conteudo_do_relatorio(
    quinta: date,
    cards: list[dict[str, Any]],
    *,
    atingiram_piso: int | None,
    motivo_lista_vazia: str | None,
    perfil_insuficiente: bool,
) -> dict[str, Any]:
    """``RelatorioSemanal.conteudo`` sem ``oportunidades``. O resumo e o aviso saem da própria
    REGRA do servidor (``frases_do_resumo`` e ``aviso_da_lista``, R16 a R18 da 18.13)."""
    s3 = [
        {
            "oportunidade_id": c["corpo"]["oportunidade_id"],
            "concorrentes": c["corpo"]["metricas"]["concorrentes"],
        }
        for c in cards
    ]
    s4 = [
        {"oportunidade_id": c["corpo"]["oportunidade_id"], "titulo": c["corpo"]["texto"]["titulo"]}
        for c in cards
    ]
    # Nos cenários do exemplo, a lista curta é um recorte sintético (``lista_curta``), e não o
    # efeito do corte por categoria do S3: nenhuma oportunidade conta como omitida pelo corte, e o
    # aviso e o resumo usam o texto sem corte (correção da 18.11).
    resumo = frases_do_resumo(
        s3,
        s4,
        atingiram_piso=atingiram_piso,
        omitidas_por_corte=0,
        motivo_lista_vazia=motivo_lista_vazia,
        perfil_insuficiente=perfil_insuficiente,
    )
    if resumo.descartadas:
        raise ErroExtracao("frase do resumo do relatório reprovada pelos guardrails")
    return {
        "data_referencia": quinta.isoformat(),
        "janela": {
            "inicio": (quinta - timedelta(days=DIAS_DA_JANELA - 1)).isoformat(),
            "fim": quinta.isoformat(),
        },
        "resumo": resumo.frases,
        "perfil_insuficiente": perfil_insuficiente,
        "atingiram_piso": atingiram_piso,
        "motivo_lista_vazia": motivo_lista_vazia,
        "aviso_lista": (
            aviso_da_lista(len(cards), atingiram_piso or 0, omitidas_por_corte=0) if cards else None
        ),
        "origem": {
            "data_referencia": quinta.isoformat(),
            "n_amostra": sum(int(c["corpo"]["origem"]["n_amostra"]) for c in cards),
        },
    }


def montar_relatorio_semanal(
    con: duckdb.DuckDBPyConnection,
    ref: date,
    persona: Persona,
    modelo_base: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, dict[str, Any] | None]]:
    """Relatório semanal de exemplo (tarefa 18.14; Req 17.12, 42.6, 42.9).

    É o ranking da quinta-feira mais recente até a Data_Referencia: o retrato daquele dia, não a
    lista de hoje. Devolve o relatório do cenário normal (``RelatorioSemanal`` do OpenAPI) e, por
    cenário do Mercado, o ``conteudo`` sem ``oportunidades`` (a API simulada corta os Cards como
    corta a lista) ou ``None`` quando não há relatório (404).
    """
    quinta = quinta_do_relatorio(ref)
    cards, resumo = montar_mercado(con, quinta, persona, modelo_base)
    for numero, c in enumerate(cards, start=1):
        c["card_id"] = f"card-relatorio-{numero:04d}"
        c["correlacao"] = f"c-relatorio-{numero:04d}"
    piso = resumo["atingiram_piso"]
    normal = conteudo_do_relatorio(
        quinta, cards, atingiram_piso=piso, motivo_lista_vazia=None, perfil_insuficiente=False
    )
    relatorio = {
        "seller_id": persona.alias,
        "data_referencia": quinta.isoformat(),
        "gerado_em": quinta.isoformat() + HORA_RELATORIO,
        "conteudo": {**normal, "oportunidades": cards},
    }
    cenarios: dict[str, dict[str, Any] | None] = {}
    for nome, cenario in CENARIOS_MERCADO.items():
        if nome in CENARIOS_SEM_RELATORIO:
            cenarios[nome] = None
            continue
        cenarios[nome] = conteudo_do_relatorio(
            quinta,
            oportunidades_do_cenario(cards, cenario),
            atingiram_piso=cenario.get("atingiram_piso", piso),
            motivo_lista_vazia=cenario.get("motivo_lista_vazia"),
            perfil_insuficiente=cenario.get("perfil_insuficiente", False),
        )
    return relatorio, cenarios


def validar_relatorios(
    relatorio: dict[str, Any], cenarios: dict[str, dict[str, Any] | None]
) -> list[str]:
    """Confere o relatório de cada cenário contra ``RelatorioSemanal`` de ``openapi.yaml``."""
    registro, _ = _carregar_contratos()
    contrato = yaml.safe_load((CONTRATOS / "openapi.yaml").read_text(encoding="utf-8"))
    schema = {
        **contrato["components"]["schemas"]["RelatorioSemanal"],
        "$id": "https://olist-amigao.example/contratos/_componente.json",
        "components": contrato["components"],
    }
    validador = Draft202012Validator(
        schema, registry=registro, format_checker=Draft202012Validator.FORMAT_CHECKER
    )
    cards = relatorio["conteudo"]["oportunidades"]
    erros: list[str] = []
    for nome, conteudo in {"normal": relatorio["conteudo"], **cenarios}.items():
        if conteudo is None:
            continue
        oportunidades = oportunidades_do_cenario(cards, CENARIOS_MERCADO.get(nome, {}))
        instancia = {**relatorio, "conteudo": {**conteudo, "oportunidades": oportunidades}}
        for e in validador.iter_errors(instancia):
            caminho = "/".join(str(p) for p in e.absolute_path)
            erros.append(f"{nome}: {caminho}: {e.message[:160]}")
    return erros


# --------------------------------------------------------------------------- Reativação


def mensagem_de_reativacao(
    con: duckdb.DuckDBPyConnection, categoria: str, piso: float, teto: float
) -> str:
    """Texto do Card de exemplo pela REGRA do S5 (template aprovado preenchido, sem complemento),
    aprovado pelo S6 do back-end: o exemplo é uma mensagem que o servidor entregaria (20.5)."""
    template = next((t for t in ler_config().templates if t.id == TEMPLATE_REATIVACAO), None)
    nome = nome_na_mensagem(categoria, ler_nomes())
    if template is None or nome is None:
        raise ErroExtracao("sem template aprovado ou nome de categoria para a Reativação")
    preenchido = preencher_template(
        template, {"categoria": nome, "cupom": formatar_pct(Decimal(str(piso)))}
    )
    if preenchido.faltantes:
        raise ErroExtracao("a mensagem de exemplo da Reativação tem variável ausente")
    termos = [
        r[0] for r in consultar(con, "SELECT termo FROM sinteticos_termos WHERE tipo = 'proibido'")
    ]
    config = ConfigValidadorMensagem.de_listas(
        termos_proibidos=termos, nomes_categoria=ler_nomes().values()
    )
    oferta = {"tipo": "cupom", "cupom": {"valor_pct": int(piso), "piso": piso, "teto": teto}}
    if not revalidar_texto_editado(preenchido.texto, {"oferta": oferta}, config).valida:
        raise ErroExtracao("a mensagem de exemplo da Reativação reprova no S6")
    return preenchido.texto


def montar_reativacao(
    con: duckdb.DuckDBPyConnection,
    ref: date,
    persona: Persona,
    modelo_base: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Card de mensagem (com Opt_In) e fila com clientes de contato bloqueado (sem Card)."""
    cupom = uma_linha(
        con,
        "SELECT piso, teto, disponiveis FROM sinteticos_cupom WHERE seller_id = ?",
        persona.seller_id,
    )
    piso, teto, disponiveis = float(cupom[0]), float(cupom[1]), int(cupom[2])
    if disponiveis < 1 or piso > teto:
        raise ErroExtracao("o seller não tem cupom disponível dentro da Alçada")

    # Coorte histórica: 1ª e 2ª compra de cada cliente (entregues, até a Data_Referencia).
    coorte = """
    WITH ped AS (
        SELECT cp.cliente_pseudo, o.order_id, o.order_purchase_timestamp AS ts,
               row_number() OVER (PARTITION BY cp.cliente_pseudo
                                  ORDER BY o.order_purchase_timestamp, o.order_id) AS rn
        FROM orders AS o JOIN customers AS c ON c.customer_id = o.customer_id
        JOIN cliente_pseudonimo AS cp ON cp.customer_unique_id = c.customer_unique_id
        WHERE o.order_status = 'delivered'
          AND o.order_purchase_timestamp < CAST(? AS TIMESTAMP) + INTERVAL 1 DAY),
    cat1 AS (
        SELECT oi.order_id, arg_min(cc.categoria_canonica, oi.order_item_id) AS categoria
        FROM order_items AS oi JOIN products AS p ON p.product_id = oi.product_id
        JOIN categoria_canonica AS cc ON cc.product_category_name = p.product_category_name
        GROUP BY 1),
    primeira AS (
        SELECT a.cliente_pseudo, a.order_id, a.ts, k.categoria,
               date_diff('day', a.ts, b.ts) AS dias_segunda
        FROM ped AS a JOIN cat1 AS k ON k.order_id = a.order_id
        LEFT JOIN ped AS b ON b.cliente_pseudo = a.cliente_pseudo AND b.rn = 2
        WHERE a.rn = 1 AND k.categoria IS NOT NULL)
    """
    # Janela_Tipica por categoria: p25 a p75 dos dias até a 2ª compra.
    janela_por_categoria = {
        r[0]: (int(r[1]), int(r[2]), float(r[3]))
        for r in consultar(
            con,
            coorte + "SELECT categoria, round(quantile_cont(dias_segunda, 0.25)), "
            "round(quantile_cont(dias_segunda, 0.75)), "
            "sum(coalesce(dias_segunda BETWEEN 30 AND 90, false)::INT)::DOUBLE / count(*) "
            "FROM primeira GROUP BY 1 HAVING count(dias_segunda) >= 30 ORDER BY 1",
            ref,
        )
    }
    # propensão: precisa do tamanho da coorte inteira, não só de quem recomprou
    coortes = {
        r[0]: float(r[1])
        for r in consultar(
            con,
            coorte + "SELECT categoria, "
            "sum(coalesce(dias_segunda BETWEEN 30 AND 90, false)::INT)::DOUBLE / count(*) "
            "FROM primeira GROUP BY 1 ORDER BY 1",
            ref,
        )
    }
    valor_mediano = float(
        uma_linha(
            con,
            "SELECT quantile_cont(t, 0.5) FROM (SELECT sum(payment_value) AS t "
            "FROM order_payments GROUP BY order_id)",
        )[0]
    )
    candidatos = consultar(
        con,
        coorte
        + """
        SELECT p.cliente_pseudo, p.categoria, p.ts, date_diff('day', p.ts, CAST(? AS TIMESTAMP)),
               (SELECT sum(payment_value) FROM order_payments AS y WHERE y.order_id = p.order_id)
        FROM primeira AS p
        WHERE p.dias_segunda IS NULL
          AND EXISTS (SELECT 1 FROM order_items AS oi
                      WHERE oi.order_id = p.order_id AND oi.seller_id = ?)
        ORDER BY p.ts DESC, p.cliente_pseudo
        """,
        ref,
        ref,
        persona.seller_id,
    )
    na_janela = sum(
        1
        for _c, cat, _t, dias, _v in candidatos
        if cat in janela_por_categoria
        and janela_por_categoria[cat][0] <= dias <= janela_por_categoria[cat][1]
    )
    fila: list[dict[str, Any]] = []
    card: dict[str, Any] | None = None
    bloqueados = 0
    for cliente, cat, ts, dias, valor in candidatos:
        if cat not in janela_por_categoria:
            continue
        abre, encerra, _ = janela_por_categoria[cat]
        if not abre <= dias <= encerra:
            continue
        contato, reclamacao = _contato(con, cliente, ref)
        if reclamacao and contato["bloqueio"] is None:
            contato = {"opt_in": contato["opt_in"], "bloqueio": "reclamacao_em_aberto"}
        liberado = contato["opt_in"] and contato["bloqueio"] is None
        if liberado and card is not None:
            continue
        if not liberado and bloqueados >= 2:
            continue
        recente = "recente" if dias <= 90 else "antigo"
        alto = "alto_valor" if float(valor) >= valor_mediano else "baixo_valor"
        entrada: dict[str, Any] = {
            "cliente_pseudo": pseudonimo_cliente(cliente),
            "seller_id": persona.alias,
            "cluster_rfm": f"{recente}_{alto}",
            "categoria_principal": cat,
            "score_propensao": round(coortes.get(cat, 0.0), 3),
            "janela": {"inicio_dias": abre, "fim_dias": encerra},
            "janela_abre_em": (ts.date() + timedelta(days=abre)).isoformat(),
            "elegivel": bool(liberado),
            "contato": {"opt_in": bool(contato["opt_in"]), "bloqueio": contato["bloqueio"]},
            "card_id": None,
        }
        if liberado:
            texto = mensagem_de_reativacao(con, cat, piso, teto)
            modelo = copy.deepcopy(modelo_base)
            modelo.update(_cabecalho(persona, ref, 1, "reativacao", "reativacao"))
            modelo.update({"confianca": "media", "n": na_janela})
            modelo["corpo"] = {
                "mensagem_id": "msg-0001",
                "cliente_pseudo": entrada["cliente_pseudo"],
                "status": "sugerida",
                "segmento": {
                    "cluster_rfm": entrada["cluster_rfm"],
                    "categoria_principal": cat,
                    "score_propensao": entrada["score_propensao"],
                    "janela": entrada["janela"],
                },
                "oferta": {
                    "tipo": "cupom",
                    "categoria_sugerida": None,
                    "coocorrencia_n": 0,
                    "cupom": {"valor_pct": int(piso), "piso": piso, "teto": teto},
                    "motivo": None,
                },
                "mensagem": {
                    "versao": 1,
                    "texto": texto,
                    "caracteres": len(texto),
                    "limite": 300,
                },
                "validacao": {"valida": True, "motivo": None},
            }
            entrada["card_id"] = modelo["card_id"]
            card = modelo
        else:
            bloqueados += 1
        fila.append(entrada)
    if card is None:
        raise ErroExtracao("nenhum cliente elegível com Opt_In na janela da Reativação")
    if not any(not f["elegivel"] for f in fila):
        raise ErroExtracao("nenhum cliente com contato bloqueado na janela da Reativação")
    fila.sort(key=lambda f: (f["janela_abre_em"], -f["score_propensao"], f["cliente_pseudo"]))
    return card, fila


# --------------------------------------------------------------------------- montagem


def indexar_modelos(exemplos: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Exemplos do card.json que servem de molde, por papel."""

    def achar(tipo: str, estado: str, **extra: Any) -> dict[str, Any]:
        for e in exemplos:
            if (
                e["tipo"] == tipo
                and e["estado"] == estado
                and all(e.get(k) == v for k, v in extra.items())
            ):
                return e
        raise ErroExtracao(f"exemplo do schema não encontrado: {tipo}/{estado}")

    return {
        "amigao_analisado": achar("amigao", "analisado", dados_insuficientes=False),
        "amigao_insuficiente": achar("amigao", "analisado", dados_insuficientes=True),
        "review_aberto": achar("review_caso", "aberto"),
        "review_escalado": achar("review_caso", "escalado"),
        "mercado": achar("mercado_oportunidade", "nova"),
        "reativacao": achar("reativacao_mensagem", "sugerida"),
    }


def montar_exemplos(con: duckdb.DuckDBPyConnection, ref: date) -> dict[str, Any]:
    """Monta o documento completo. Valida cada Card e confere ausência de PII."""
    global _ALIASES
    _ALIASES = Aliases()  # ordinais recomeçam a cada extração (saída determinística)
    validador, exemplos, ufs = carregar_validador()
    modelos = indexar_modelos(exemplos)
    p1, p2 = escolher_personas(con, ref)

    cards: list[dict[str, Any]] = [
        montar_amigao(con, ref, p1, ufs, modelos, 1),
        montar_amigao(con, ref, p2, ufs, modelos, 2),
        montar_review_proativo(con, ref, p1, modelos, 1, com_opt_in=True),
        montar_review_escalado(con, ref, p1, modelos, 2),
        montar_review_proativo(con, ref, p1, modelos, 3, com_opt_in=False),
    ]
    mercado, resumo_mercado = montar_mercado(con, ref, p1, modelos["mercado"])
    cards += mercado
    relatorio, relatorio_cenarios = montar_relatorio_semanal(con, ref, p1, modelos["mercado"])
    card_reativacao, fila = montar_reativacao(con, ref, p1, modelos["reativacao"])
    cards.append(card_reativacao)

    # Review proativo: a trilha do modelo já traz S1 a S7. O escalado omite S1 e S6/S7 (molde).
    erros: list[str] = []
    for c in cards:
        for e in validador.iter_errors(c):
            caminho = "/".join(str(p) for p in e.absolute_path)
            erros.append(f"{c['card_id']}: {caminho}: {e.message[:160]}")
    if erros:
        raise ErroExtracao("Card fora do Esquema_Card 1.1:\n" + "\n".join(erros))
    erros = validar_relatorios(relatorio, relatorio_cenarios)
    if erros:
        raise ErroExtracao("Relatório semanal fora do OpenAPI:\n" + "\n".join(erros))

    documento: dict[str, Any] = {
        "meta": {
            "rotulo": "dados de exemplo",
            "esquema_card": "1.1",
            "data_referencia": ref.isoformat(),
            "modo_simulado": True,
            "fonte": "Dataset_Olist, derivado e mascarado por scripts/extrair_exemplos.py",
            "pseudonimizacao": (
                "cliente_pseudo, pedido e seller_id são aliases por ordinal de aparição, "
                "sem relação com nenhum id do dataset"
            ),
            "sinteticos": [
                "mensagem do cliente no caso escalado",
                "Opt_In e canal do cliente",
                "cupom e Alçada",
                "assinatura Olist Plus",
            ],
            "mercado": resumo_mercado,
        },
        # campos do schema Persona do OpenAPI (GET /v1/sellers): sem PII, sem campos extras
        "personas": [
            {
                "seller_id": p.alias,
                "nome_exibicao": f"Seller de exemplo {p.alias[-3:]} ({p.papel})",
                "uf": p.uf,
                "assinante_olist_plus": p.assinante,
            }
            for p in (p1, p2)
        ],
        "categorias": sorted(
            ({"valor": c, "rotulo": nome_da_categoria(c)} for c in CATEGORIAS_DO_SELETOR),
            key=lambda i: i["rotulo"].casefold(),
        ),
        "cards": cards,
        "reativacao_fila": fila,
        "mercado_cenarios": CENARIOS_MERCADO,
        "relatorio_semanal": relatorio,
        "relatorio_semanal_cenarios": relatorio_cenarios,
    }
    texto = serializar(documento)
    achados = achados_pii(texto, ids_brutos(con))
    internos = {
        str(r[0]) for r in con.execute("SELECT cliente_pseudo FROM cliente_pseudonimo").fetchall()
    }
    if any(t in internos for t in re.findall(r"cp1_[0-9a-f]{32}", texto)):
        achados.append("pseudonimo_interno")
    if achados:
        raise ErroExtracao("PII detectada no arquivo de exemplo: " + ", ".join(achados))
    return documento


def serializar(documento: dict[str, Any]) -> str:
    return json.dumps(documento, ensure_ascii=False, indent=2) + "\n"


def gerar(origem: Path, saida: Path | None = None, data_referencia: date | None = None) -> str:
    """Carrega o dataset em um DuckDB temporário e devolve o JSON (e grava em ``saida``)."""
    with tempfile.TemporaryDirectory(prefix="olist_exemplos_") as pasta:
        banco = Path(pasta) / "olist.duckdb"
        relatorio = carregar(origem, banco=banco, data_referencia=data_referencia)
        if relatorio.data_referencia is None:
            raise ErroExtracao("a carga não definiu a Data_Referencia")
        ref = relatorio.data_referencia.valor
        carregar_sinteticos(banco, ler_config(), _CHAVE_ALOCACAO, ref)
        # Estado em memória: a extração só lê, e a política sai de ``v_politica_contato`` (ADR-007)
        con = conectar(banco, None, "demo")
        try:
            criar_politica_contato(con, "demo")
            documento = montar_exemplos(con, ref)
        finally:
            con.close()
    texto = serializar(documento)
    if saida is not None:
        saida.parent.mkdir(parents=True, exist_ok=True)
        saida.write_text(texto, encoding="utf-8", newline="\n")
    return texto


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Extrai os dados de exemplo mascarados do protótipo."
    )
    parser.add_argument("--origem", type=Path, default=ORIGEM_PADRAO)
    parser.add_argument("--saida", type=Path, default=SAIDA_PADRAO)
    args = parser.parse_args(argv)
    try:
        texto = gerar(args.origem, args.saida)
    except ErroExtracao as e:
        print(e, file=sys.stderr)
        return 1
    print(f"{args.saida}: {len(texto.encode('utf-8'))} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
