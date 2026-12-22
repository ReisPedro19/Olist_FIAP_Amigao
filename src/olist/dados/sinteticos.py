"""Dados_Sinteticos: carga de ``config/sinteticos.yaml`` em tabelas ``sinteticos_*``.

Req 24.9 e 27.14: os registros vêm de uma fonte de configuração separada do Dataset_Olist e cada
um traz ``origem = 'sintetico'`` (a coluna é NOT NULL e tem CHECK, então nenhuma linha escapa).

Tabelas gravadas:

* ``sinteticos_optin`` (cliente_pseudo, opt_in, validade): Opt_In do cliente (Req 21.3).
* ``sinteticos_canal`` (cliente_pseudo, canal_preferido): canal preferido (Req 11.4).
* ``sinteticos_cupom`` (seller_id, piso, teto, disponiveis): Alçada (Req 19.15).
* ``sinteticos_termos`` (tipo, termo): termos críticos, proibidos e agressivos (Req 13.6).
* ``sinteticos_template`` (id, canal, texto, variaveis): templates aprovados (Req 14.5).
* ``sinteticos_mensagem`` (mensagem_id, order_id, data, texto): mensagens recebidas (R-07).
* ``sinteticos_assinatura`` (seller_id, plano, ativo_desde, ativo_ate): Olist Plus (R-12).

Desvio do design, por LGPD (R-09): as tabelas de cliente guardam o ``cliente_pseudo`` e não o
``customer_unique_id`` (o design lista o segundo). A ponte entre os dois fica na tabela interna
``cliente_pseudonimo``, que nenhuma visão de agente expõe. Opt_In e canal são gerados por regra
determinística (hash do pseudônimo), então o YAML não contém identificador de cliente.

Nada aqui usa o relógio do sistema. Validade e data das mensagens partem da Data_Referencia.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
from collections.abc import Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Final

import duckdb
import yaml

from olist.dados.data_referencia import ErroDataReferencia, parse_data_referencia
from olist.dados.pseudonimo import ErroChavePseudonimo, chave_do_ambiente, chave_id, pseudonimo
from olist.dados.visoes import criar_visoes_cliente

ORIGEM: Final = "sintetico"
CAMINHO_PADRAO: Final = Path("config/sinteticos.yaml")
CANAIS_CLIENTE: Final = ("email", "chat", "marketplace")
CANAIS_TEMPLATE: Final = (*CANAIS_CLIENTE, "comentario_publico")
TIPOS_TERMO: Final = ("critico", "proibido", "agressivo")
_VARIAVEL: Final = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")

_ORIGEM_DDL: Final = "origem VARCHAR NOT NULL DEFAULT 'sintetico' CHECK (origem = 'sintetico')"

#: tabela -> colunas. Todas terminam em ``origem`` (Req 27.14).
DDL: Final[Mapping[str, str]] = {
    "sinteticos_optin": f"cliente_pseudo VARCHAR, opt_in BOOLEAN, validade DATE, {_ORIGEM_DDL}",
    "sinteticos_canal": f"cliente_pseudo VARCHAR, canal_preferido VARCHAR, {_ORIGEM_DDL}",
    "sinteticos_cupom": (
        f"seller_id VARCHAR, piso DECIMAL(12,2), teto DECIMAL(12,2), disponiveis INTEGER, "
        f"{_ORIGEM_DDL}"
    ),
    "sinteticos_termos": f"tipo VARCHAR, termo VARCHAR, {_ORIGEM_DDL}",
    "sinteticos_template": (
        f"id VARCHAR, canal VARCHAR, texto VARCHAR, variaveis VARCHAR, {_ORIGEM_DDL}"
    ),
    "sinteticos_mensagem": (
        f"mensagem_id VARCHAR, order_id VARCHAR, data DATE, texto VARCHAR, {_ORIGEM_DDL}"
    ),
    "sinteticos_assinatura": (
        f"seller_id VARCHAR, plano VARCHAR, ativo_desde DATE, ativo_ate DATE, {_ORIGEM_DDL}"
    ),
}
#: ponte interna cliente real -> pseudônimo. Nenhuma visão de agente a expõe.
DDL_PSEUDONIMO: Final = "customer_unique_id VARCHAR, cliente_pseudo VARCHAR"
TABELAS_SINTETICAS: Final[tuple[str, ...]] = tuple(DDL)


class ErroSinteticos(ValueError):
    """Configuração inválida ou pré-requisito ausente (carga do dataset, Data_Referencia)."""


# --------------------------------------------------------------------------- configuração


@dataclass(frozen=True)
class Cupom:
    piso: Decimal
    teto: Decimal
    disponiveis: int


@dataclass(frozen=True)
class Template:
    id: str
    canal: str
    texto: str
    variaveis: tuple[str, ...]


@dataclass(frozen=True)
class Assinatura:
    plano: str
    ativo_desde: date
    ativo_ate: date | None


@dataclass(frozen=True)
class ConfigSinteticos:
    percentual_optin: int
    validade_dias: int
    canais: tuple[tuple[str, int], ...]  # (canal, peso), soma 100
    cupom_padrao: Cupom
    cupom_por_seller: tuple[tuple[str, Cupom], ...]
    termos: tuple[tuple[str, str], ...]  # (tipo, termo)
    templates: tuple[Template, ...]
    mensagens_quantidade: int
    mensagens_textos: tuple[str, ...]
    assinatura_padrao: Assinatura
    percentual_assinantes: int
    assinatura_por_seller: tuple[tuple[str, Assinatura], ...]


def _mapa(valor: object, onde: str) -> Mapping[str, Any]:
    if not isinstance(valor, Mapping):
        raise ErroSinteticos(f"{onde}: esperado um mapa")
    return valor


def _lista(valor: object, onde: str) -> Sequence[Any]:
    if not isinstance(valor, list):
        raise ErroSinteticos(f"{onde}: esperada uma lista")
    return valor


def _inteiro(valor: object, onde: str, minimo: int = 0, maximo: int | None = None) -> int:
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise ErroSinteticos(f"{onde}: esperado um inteiro")
    if valor < minimo or (maximo is not None and valor > maximo):
        faixa = f"entre {minimo} e {maximo}" if maximo is not None else f"a partir de {minimo}"
        raise ErroSinteticos(f"{onde}: o valor deve ficar {faixa}")
    return valor


def _texto(valor: object, onde: str) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise ErroSinteticos(f"{onde}: esperado um texto não vazio")
    return valor


def _decimal(valor: object, onde: str) -> Decimal:
    if not isinstance(valor, str):
        raise ErroSinteticos(f'{onde}: informe o valor entre aspas, com duas casas (ex.: "10.00")')
    try:
        numero = Decimal(valor)
    except InvalidOperation:
        raise ErroSinteticos(f"{onde}: valor monetário inválido") from None
    if not numero.is_finite() or numero < 0 or numero != numero.quantize(Decimal("0.01")):
        raise ErroSinteticos(f"{onde}: valor monetário deve ser não negativo com até 2 casas")
    return numero.quantize(Decimal("0.01"))


def _data(valor: object, onde: str) -> date:
    if isinstance(valor, date):  # o YAML já converte AAAA-MM-DD sem aspas
        return valor
    try:
        return parse_data_referencia(_texto(valor, onde))
    except ErroDataReferencia as e:
        raise ErroSinteticos(f"{onde}: {e}") from None


def _cupom(valor: object, onde: str) -> Cupom:
    m = _mapa(valor, onde)
    piso, teto = _decimal(m.get("piso"), f"{onde}.piso"), _decimal(m.get("teto"), f"{onde}.teto")
    return Cupom(piso, teto, _inteiro(m.get("disponiveis"), f"{onde}.disponiveis"))


def _assinatura(valor: object, onde: str, base: Assinatura | None = None) -> Assinatura:
    m = _mapa(valor, onde)
    plano = _texto(m["plano"], f"{onde}.plano") if "plano" in m else None
    desde = _data(m["ativo_desde"], f"{onde}.ativo_desde") if "ativo_desde" in m else None
    ate = _data(m["ativo_ate"], f"{onde}.ativo_ate") if m.get("ativo_ate") is not None else None
    if base is None and (plano is None or desde is None):
        raise ErroSinteticos(f"{onde}: faltam plano e ativo_desde")
    a = Assinatura(
        plano or (base.plano if base else ""),
        desde or (base.ativo_desde if base else date.min),
        ate if "ativo_ate" in m else (base.ativo_ate if base else None),
    )
    if a.ativo_ate is not None and a.ativo_ate < a.ativo_desde:
        raise ErroSinteticos(f"{onde}: ativo_ate anterior a ativo_desde")
    return a


def interpretar_config(bruto: object) -> ConfigSinteticos:
    """Valida o conteúdo do YAML e devolve a configuração tipada."""
    raiz = _mapa(bruto, "sinteticos.yaml")
    if raiz.get("versao_esquema") != 1:
        raise ErroSinteticos("versao_esquema: esperado 1")
    optin = _mapa(raiz.get("optin"), "optin")
    canal = _mapa(_mapa(raiz.get("canal"), "canal").get("distribuicao"), "canal.distribuicao")
    pesos = []
    for nome, peso in canal.items():
        if nome not in CANAIS_CLIENTE:
            raise ErroSinteticos(f"canal.distribuicao: canal desconhecido {nome!r}")
        pesos.append((nome, _inteiro(peso, f"canal.distribuicao.{nome}", 0, 100)))
    if sum(p for _, p in pesos) != 100:
        raise ErroSinteticos("canal.distribuicao: os pesos devem somar 100")
    cupom = _mapa(raiz.get("cupom"), "cupom")
    padrao = _cupom(cupom.get("padrao"), "cupom.padrao")
    por_seller = tuple(
        (_texto(s, "cupom.por_seller"), _cupom(v, f"cupom.por_seller.{s}"))
        for s, v in _mapa(cupom.get("por_seller") or {}, "cupom.por_seller").items()
    )
    termos_yaml = _mapa(raiz.get("termos"), "termos")
    for tipo in termos_yaml:
        if tipo not in TIPOS_TERMO:
            raise ErroSinteticos(f"termos: tipo desconhecido {tipo!r}")
    termos = tuple(
        (tipo, _texto(t, f"termos.{tipo}"))
        for tipo in TIPOS_TERMO
        for t in _lista(termos_yaml.get(tipo, []), f"termos.{tipo}")
    )
    templates = []
    for i, item in enumerate(_lista(raiz.get("templates"), "templates")):
        m = _mapa(item, f"templates[{i}]")
        t = Template(
            _texto(m.get("id"), f"templates[{i}].id"),
            _texto(m.get("canal"), f"templates[{i}].canal"),
            _texto(m.get("texto"), f"templates[{i}].texto"),
            tuple(_texto(v, f"templates[{i}].variaveis") for v in m.get("variaveis", [])),
        )
        if t.canal not in CANAIS_TEMPLATE:
            raise ErroSinteticos(f"templates[{i}].canal: canal desconhecido {t.canal!r}")
        if set(_VARIAVEL.findall(t.texto)) != set(t.variaveis):
            raise ErroSinteticos(f"templates[{i}]: variaveis diferem das {{chaves}} do texto")
        templates.append(t)
    if len({t.id for t in templates}) != len(templates):
        raise ErroSinteticos("templates: id repetido")
    msg = _mapa(raiz.get("mensagem"), "mensagem")
    textos = tuple(
        _texto(t, "mensagem.textos") for t in _lista(msg.get("textos"), "mensagem.textos")
    )
    quantidade = _inteiro(msg.get("quantidade"), "mensagem.quantidade")
    if quantidade and not textos:
        raise ErroSinteticos("mensagem.textos: informe ao menos um texto")
    ass = _mapa(raiz.get("assinatura"), "assinatura")
    base = _assinatura(
        {k: ass.get(k) for k in ("plano", "ativo_desde", "ativo_ate") if k in ass}, "assinatura"
    )
    return ConfigSinteticos(
        percentual_optin=_inteiro(optin.get("percentual_com_optin"), "optin.percentual", 0, 100),
        validade_dias=_inteiro(optin.get("validade_dias"), "optin.validade_dias", 1),
        canais=tuple(pesos),
        cupom_padrao=padrao,
        cupom_por_seller=por_seller,
        termos=termos,
        templates=tuple(templates),
        mensagens_quantidade=quantidade,
        mensagens_textos=textos,
        assinatura_padrao=base,
        percentual_assinantes=_inteiro(
            ass.get("percentual_assinantes"), "assinatura.percentual", 0, 100
        ),
        assinatura_por_seller=tuple(
            (_texto(s, "assinatura.por_seller"), _assinatura(v, f"assinatura.por_seller.{s}", base))
            for s, v in _mapa(ass.get("por_seller") or {}, "assinatura.por_seller").items()
        ),
    )


def ler_config(caminho: Path = CAMINHO_PADRAO) -> ConfigSinteticos:
    """Lê e valida o YAML. Arquivo ausente ou YAML inválido viram ``ErroSinteticos``."""
    try:
        bruto = yaml.safe_load(caminho.read_text(encoding="utf-8"))
    except OSError as e:
        raise ErroSinteticos(f"não foi possível ler {caminho}: {e.strerror}") from None
    except yaml.YAMLError as e:
        raise ErroSinteticos(f"YAML inválido em {caminho}: {e}") from None
    return interpretar_config(bruto)


# --------------------------------------------------------------------------- geração


def balde(sal: str, valor: str) -> int:
    """Balde estável de 0 a 99 para ``valor``. Independe de ordem, ambiente e relógio."""
    resumo = hashlib.sha256(f"{sal}|{valor}".encode()).digest()
    return int.from_bytes(resumo[:8], "big") % 100


def canal_do_balde(canais: Sequence[tuple[str, int]], b: int) -> str:
    """Canal cujo intervalo acumulado contém o balde ``b``."""
    acumulado = 0
    for nome, peso in canais:
        acumulado += peso
        if b < acumulado:
            return nome
    raise ErroSinteticos("canal.distribuicao: pesos não somam 100")  # inalcançável após validar


def _data_referencia(con: duckdb.DuckDBPyConnection, parametro: date | None) -> date:
    if parametro is not None:
        return parametro
    try:
        linha = con.execute("SELECT data_referencia FROM qualidade_carga").fetchone()
    except duckdb.CatalogException:
        linha = None
    if linha is None or linha[0] is None:
        raise ErroSinteticos("sem Data_Referencia: rode a Carga_CSV antes ou informe a data")
    valor: date = linha[0]
    return valor


def _coluna(con: duckdb.DuckDBPyConnection, sql: str) -> list[str]:
    try:
        return [str(r[0]) for r in con.execute(sql).fetchall()]
    except duckdb.CatalogException:
        raise ErroSinteticos("tabelas do dataset ausentes: rode a Carga_CSV antes") from None


def _recriar(con: duckdb.DuckDBPyConnection, tabela: str, colunas: str) -> None:
    con.execute(f'DROP TABLE IF EXISTS "{tabela}"')  # nomes vêm das constantes deste módulo
    con.execute(f'CREATE TABLE "{tabela}" ({colunas})')


def _anexar(con: duckdb.DuckDBPyConnection, tabela: str, linhas: list[tuple[Any, ...]]) -> None:
    """Grava em lote pelo appender: ``executemany`` leva minutos com ~96 mil clientes."""
    if linhas:
        appender = con.appender(tabela)
        appender.append_rows(linhas)
        appender.flush()


def _inserir(con: duckdb.DuckDBPyConnection, tabela: str, linhas: list[tuple[Any, ...]]) -> None:
    """Grava as linhas com ``origem = 'sintetico'`` na última coluna (o CHECK confere)."""
    _anexar(con, tabela, [(*linha, ORIGEM) for linha in linhas])


@dataclass(frozen=True)
class ResumoSinteticos:
    """Quantas linhas cada tabela sintética recebeu."""

    data_referencia: date
    linhas: Mapping[str, int]


def gravar_sinteticos(
    con: duckdb.DuckDBPyConnection,
    config: ConfigSinteticos,
    chave: bytes,
    data_referencia: date | None = None,
) -> ResumoSinteticos:
    """Recria as tabelas ``sinteticos_*`` e a ponte ``cliente_pseudonimo`` na conexão dada.

    Não abre transação própria: use ``carregar_sinteticos`` ou envolva a chamada. Rodar de novo
    com os mesmos dados, config e chave deixa o mesmo conteúdo (idempotente). Levanta
    ``ErroSinteticos`` se faltar a carga do dataset ou a Data_Referencia.
    """
    ref = _data_referencia(con, data_referencia)
    clientes = _coluna(
        con,
        "SELECT DISTINCT customer_unique_id FROM customers WHERE customer_unique_id IS NOT NULL "
        "ORDER BY 1",
    )
    sellers = _coluna(
        con, "SELECT DISTINCT seller_id FROM sellers WHERE seller_id IS NOT NULL ORDER BY 1"
    )
    entregues = _coluna(
        con, "SELECT order_id FROM orders WHERE order_status = 'delivered' ORDER BY 1"
    )
    for tabela, colunas in DDL.items():
        _recriar(con, tabela, colunas)
    _recriar(con, "cliente_pseudonimo", DDL_PSEUDONIMO)

    pares = [(c, pseudonimo(c, chave)) for c in clientes]
    _anexar(con, "cliente_pseudonimo", pares)
    # versão da chave desta carga (ADR-007, D2). A publicação a copia para carga_meta (3.13).
    _recriar(con, "pseudonimo_meta", "chave_id VARCHAR NOT NULL")
    con.execute("INSERT INTO pseudonimo_meta VALUES (?)", [chave_id(chave)])
    validade = ref + timedelta(days=config.validade_dias)
    _inserir(
        con,
        "sinteticos_optin",
        [
            (p, balde("optin", p) < config.percentual_optin, validade)
            for _, p in sorted(pares, key=lambda x: x[1])
        ],
    )
    _inserir(
        con,
        "sinteticos_canal",
        [
            (p, canal_do_balde(config.canais, balde("canal", p)))
            for _, p in sorted(pares, key=lambda x: x[1])
        ],
    )

    por_seller = dict(config.cupom_por_seller)
    c = config.cupom_padrao
    ids_cupom = sorted({*sellers, *por_seller})
    _inserir(
        con,
        "sinteticos_cupom",
        [(s, (x := por_seller.get(s, c)).piso, x.teto, x.disponiveis) for s in ids_cupom],
    )
    _inserir(con, "sinteticos_termos", [(tipo, termo) for tipo, termo in config.termos])
    _inserir(
        con,
        "sinteticos_template",
        [
            (t.id, t.canal, t.texto, json.dumps(list(t.variaveis), ensure_ascii=False))
            for t in config.templates
        ],
    )
    escolhidos = sorted(entregues, key=lambda o: (hashlib.sha256(o.encode()).hexdigest(), o))[
        : config.mensagens_quantidade
    ]
    _inserir(
        con,
        "sinteticos_mensagem",
        [
            (
                "msg_" + hashlib.sha256(o.encode()).hexdigest()[:12],
                o,
                ref,
                config.mensagens_textos[i % len(config.mensagens_textos)],
            )
            for i, o in enumerate(escolhidos)
        ],
    )
    assinaturas = dict(config.assinatura_por_seller)
    base = config.assinatura_padrao
    linhas_ass = []
    for s in sorted({*sellers, *assinaturas}):
        a = assinaturas.get(s)
        if a is None and balde("assinatura", s) < config.percentual_assinantes:
            a = base
        if a is not None:
            linhas_ass.append((s, a.plano, a.ativo_desde, a.ativo_ate))
    _inserir(con, "sinteticos_assinatura", linhas_ass)
    criar_visoes_cliente(con)  # visões com cliente_pseudo (Req 21.5, 21.6)
    contagens = {t: _contar(con, t) for t in (*TABELAS_SINTETICAS, "cliente_pseudonimo")}
    return ResumoSinteticos(ref, contagens)


def _contar(con: duckdb.DuckDBPyConnection, tabela: str) -> int:
    linha = con.execute(f'SELECT count(*) FROM "{tabela}"').fetchone()  # nosec B608
    assert linha is not None
    return int(linha[0])


def carregar_sinteticos(
    banco: Path,
    config: ConfigSinteticos,
    chave: bytes,
    data_referencia: date | None = None,
) -> ResumoSinteticos:
    """Abre ``banco``, grava os Dados_Sinteticos em uma transação e fecha. Atômico."""
    con = duckdb.connect(str(banco))
    try:
        con.execute("BEGIN TRANSACTION")
        resumo = gravar_sinteticos(con, config, chave, data_referencia)
        con.execute("COMMIT")
        return resumo
    except BaseException:
        with suppress(duckdb.Error):
            con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m olist.dados.sinteticos",
        description="Grava os Dados_Sinteticos de config/sinteticos.yaml no DuckDB da Carga_CSV.",
    )
    parser.add_argument("--banco", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=CAMINHO_PADRAO)
    parser.add_argument("--data-referencia", default=None, metavar="AAAA-MM-DD")
    args = parser.parse_args(argv)
    for fluxo in (sys.stdout, sys.stderr):
        if isinstance(fluxo, io.TextIOWrapper):
            fluxo.reconfigure(encoding="utf-8")
    try:
        ref = parse_data_referencia(args.data_referencia) if args.data_referencia else None
        resumo = carregar_sinteticos(args.banco, ler_config(args.config), chave_do_ambiente(), ref)
    except (ErroSinteticos, ErroChavePseudonimo, ErroDataReferencia) as e:
        print(e, file=sys.stderr)
        return 1
    print(
        f"Dados_Sinteticos gravados (origem = '{ORIGEM}'), Data_Referencia {resumo.data_referencia}"
    )
    for tabela, n in resumo.linhas.items():
        print(f"  {tabela}: {n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
