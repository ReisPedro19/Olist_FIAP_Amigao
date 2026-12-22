"""Geradores do núcleo: eventos do Orquestrador, sinais do Barramento e o dia de eventos.

Cobre as linhas "Eventos do dia" e "Sinais" da tabela "Geradores principais" do design. Todo
evento gerado cumpre o JSON Schema de ``contratos/eventos/`` e todo sinal "válido" cumpre o de
``contratos/sinais/``. Quem usa confere isso com ``esquema_do_evento`` e ``esquema_do_sinal``.
Nada aqui lê a data atual.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

from hypothesis import strategies as st
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from olist.nucleo.orquestrador import Evento
from tests.geradores.datas import datas_referencia
from tests.geradores.ufs import ufs

CONTRATOS = Path(__file__).resolve().parents[2] / "contratos"

#: Tabela de roteamento do design (Req 1.2 a 1.5), escrita à parte da do código de produção.
ROTEAMENTO: dict[str, str] = {
    "cadastro_aberto": "amigao",
    "cadastro_editado": "amigao",
    "prazo_vencido": "reviews_alertas",
    "avaliacao_registrada": "reviews_alertas",
    "mensagem_recebida": "reviews_alertas",
    "consulta_chat_assinante": "mercado",
    "base_atualizada": "mercado",
    "relatorio_semanal": "mercado",
    "pedido_entregue": "reativacao",
    "agendador_diario": "reativacao",
}
AGENTES = ("amigao", "mercado", "reativacao", "reviews_alertas")

#: Ordem fixa do critério 48.6, escrita à parte da do código de produção.
ORDEM_48_6 = (
    "prazo_vencido",
    "avaliacao_registrada",
    "mensagem_recebida",
    "pedido_entregue",
    "agendador_diario",
    "relatorio_semanal",
)
TIPOS_FORA_DA_ORDEM = (
    "base_atualizada",
    "cadastro_aberto",
    "cadastro_editado",
    "consulta_chat_assinante",
)

TIPOS_DE_SINAL = (
    "risco_logistico_alto",
    "log_de_jornada",
    "atendimento_recentemente_aberto",
    "padrao_recorrente",
)
#: Origem e destino de cada tipo de sinal, como no design (tabela dos quatro sinais).
ROTA_DO_SINAL: dict[str, tuple[str, str]] = {
    "risco_logistico_alto": ("amigao", "detector_atraso"),
    "log_de_jornada": ("reviews_alertas", "amigao"),
    "atendimento_recentemente_aberto": ("reviews_alertas", "reativacao"),
    "padrao_recorrente": ("amigao", "humano"),
}


# ----------------------------------------------------------------------------------------------
# Esquemas
# ----------------------------------------------------------------------------------------------


@cache
def _registro() -> Registry[Any]:
    registro: Registry[Any] = Registry()
    comum = json.loads((CONTRATOS / "comum.json").read_text(encoding="utf-8"))
    return registro.with_resource(comum["$id"], Resource.from_contents(comum))


@cache
def _validador(pasta: str, nome: str) -> Draft202012Validator:
    esquema = json.loads((CONTRATOS / pasta / f"{nome}.json").read_text(encoding="utf-8"))
    return Draft202012Validator(esquema, registry=_registro(), format_checker=None)


def esquema_do_evento(tipo: str) -> Draft202012Validator:
    """Validador do JSON Schema do evento em ``contratos/eventos/``."""
    return _validador("eventos", tipo)


def esquema_do_sinal(tipo: str) -> Draft202012Validator:
    """Validador do JSON Schema do sinal em ``contratos/sinais/``."""
    return _validador("sinais", tipo)


# ----------------------------------------------------------------------------------------------
# Campos comuns
# ----------------------------------------------------------------------------------------------

_ALFABETO_ID = st.characters(
    categories=("Ll", "Lu", "Nd"), include_characters="-_é", max_codepoint=0x017F
)
#: Identificadores curtos, com maiúsculas, dígitos e acentos: a ordem é a do texto, não a do rótulo.
identificadores = st.text(_ALFABETO_ID, min_size=1, max_size=6)
sellers = st.sampled_from(["seller_001", "seller_002", "seller_003", "s9"])
_HEX = st.text("0123456789abcdef", min_size=32, max_size=32)
#: seller_id do dataset Olist (32 hexadecimais), o formato de `comum.json#/$defs/seller_id`.
sellers_olist = _HEX
#: caso_id de `comum.json#/$defs/caso_id`: `caso-<tipo>-<order_id>` ou `caso-<tipo>-eliminado-<n>`.
casos_id = st.builds(
    "caso-{}-{}".format,
    st.sampled_from(["atraso", "iminente", "avaliacao", "mensagem"]),
    st.one_of(_HEX, st.integers(min_value=1, max_value=9999).map("eliminado-{}".format)),
)
#: Categoria_Canonica de `comum.json#/$defs/categoria_canonica`.
categorias_canonicas = st.sampled_from(["cama_mesa_banho", "esporte_lazer", "moveis_decoracao"])
cliente_pseudo = _HEX.map("cp1_{}".format)
#: Poucos clientes, para que eventos diferentes do dia citem o mesmo cliente.
clientes_do_dia = st.sampled_from([f"cp1_{n:032x}" for n in (1, 2, 3, 4)])
uuids = st.uuids().map(str)
versoes_config = st.integers(min_value=0, max_value=10_000)
correlacoes = st.text("abcdef0123456789-", min_size=1, max_size=12).map("c-{}".format)


def _evento(tipo: str, identificador: str, seller_id: str, payload: Mapping[str, Any]) -> Evento:
    return Evento(tipo=tipo, identificador=identificador, seller_id=seller_id, payload=payload)


@st.composite
def eventos_validos(draw: st.DrawFn, tipo: str | None = None) -> Evento:
    """Um evento de qualquer um dos 10 tipos, no formato dos esquemas de ``contratos/eventos``."""
    tipo = tipo or draw(st.sampled_from(sorted(ROTEAMENTO)))
    seller = draw(sellers)
    ident = draw(identificadores)
    iso = draw(datas_referencia).isoformat()
    if tipo == "prazo_vencido":
        pedidos = draw(st.lists(identificadores, min_size=1, max_size=4, unique=True))
        return _evento(tipo, seller, seller, {"order_ids": pedidos, "data_referencia": iso})
    if tipo == "avaliacao_registrada":
        return _evento(tipo, ident, seller, {"review_id": ident, "order_id": draw(identificadores)})
    if tipo == "mensagem_recebida":
        return _evento(
            tipo, ident, seller, {"mensagem_id": ident, "order_id": draw(identificadores)}
        )
    if tipo == "pedido_entregue":
        return _evento(
            tipo, ident, seller, {"order_id": ident, "cliente_pseudo": draw(clientes_do_dia)}
        )
    if tipo in ("agendador_diario", "relatorio_semanal"):
        return _evento(tipo, iso, "plataforma", {"data_referencia": iso})
    if tipo == "base_atualizada":
        return _evento(tipo, ident, "plataforma", {"carga_id": ident, "data_referencia": iso})
    if tipo == "consulta_chat_assinante":
        return _evento(
            tipo,
            ident,
            seller,
            {"seller_id": seller, "mensagem": draw(st.text(min_size=1, max_size=40))},
        )
    formulario = draw(uuids)  # cadastro_aberto e cadastro_editado
    return _evento(
        tipo,
        formulario,
        seller,
        {
            "id_formulario": formulario,
            "seller_id": seller,
            "categoria": draw(st.sampled_from(["cama_mesa_banho", "esporte_lazer"])),
            "preco": draw(st.floats(min_value=1, max_value=999, allow_nan=False)),
            "peso_g": draw(st.integers(min_value=1, max_value=30_000)),
            "altura_cm": draw(st.integers(min_value=1, max_value=100)),
            "largura_cm": draw(st.integers(min_value=1, max_value=100)),
            "comprimento_cm": draw(st.integers(min_value=1, max_value=100)),
            "uf_vendedor": draw(ufs),
            "rascunho_cadastro_id": draw(st.one_of(st.none(), identificadores)),
        },
    )


@st.composite
def tipos_de_evento_invalidos(draw: st.DrawFn) -> str:
    """Tipo fora da tabela de roteamento, incluindo variações de maiúsculas e espaços."""
    base = draw(
        st.one_of(
            st.text(max_size=20),
            st.sampled_from(sorted(ROTEAMENTO)).map(lambda t: t.upper()),
            st.sampled_from(sorted(ROTEAMENTO)).map(lambda t: f" {t}"),
            st.sampled_from(sorted(ROTEAMENTO)).map(lambda t: f"{t}_"),
            st.sampled_from(["oferta_de_preco", "pedido_cancelado", "", "agendador"]),
        )
    )
    return base if base not in ROTEAMENTO else f"{base}_x"


# ----------------------------------------------------------------------------------------------
# O dia de eventos (Property 68)
# ----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class DiaDeEventos:
    """Eventos de uma mesma Data_Referencia, em ordem de chegada qualquer."""

    data: date
    eventos: tuple[Evento, ...]
    #: ``(tipo, identificador)`` do evento do Reviews -> cliente que ele escala no dia.
    escalonamentos: Mapping[tuple[str, str], str]
    candidatos: tuple[str, ...]


def _unicos(tipo: str, itens: list[Evento]) -> list[Evento]:
    """Um evento por identificador dentro do tipo: ``order_id`` e ``mensagem_id`` são únicos."""
    vistos: dict[str, Evento] = {}
    for item in itens:
        vistos.setdefault(item.identificador, item)
    return list(vistos.values())


@st.composite
def dias_de_eventos(draw: st.DrawFn) -> DiaDeEventos:
    """Eventos dos 10 tipos de uma mesma Data_Referencia, embaralhados pelo Hypothesis."""
    data = draw(datas_referencia)
    iso = data.isoformat()
    eventos: list[Evento] = []
    for tipo in sorted(ROTEAMENTO):
        if tipo in ("agendador_diario", "relatorio_semanal"):
            if draw(st.booleans()):
                eventos.append(_evento(tipo, iso, "plataforma", {"data_referencia": iso}))
            continue
        lista = draw(st.lists(eventos_validos(tipo), max_size=5))
        eventos += _unicos(tipo, lista)
    # Os eventos que carregam data usam a do dia, como o Agendador faz.
    eventos = [
        _evento(e.tipo, e.identificador, e.seller_id, {**e.payload, "data_referencia": iso})
        if "data_referencia" in e.payload
        else e
        for e in eventos
    ]
    escalonamentos: dict[tuple[str, str], str] = {}
    for evento in eventos:
        if evento.tipo in ("avaliacao_registrada", "mensagem_recebida") and draw(st.booleans()):
            escalonamentos[(evento.tipo, evento.identificador)] = draw(clientes_do_dia)
    candidatos = tuple(
        sorted(
            set(draw(st.lists(clientes_do_dia, max_size=4)))
            | {str(e.payload["cliente_pseudo"]) for e in eventos if e.tipo == "pedido_entregue"}
        )
    )
    # Ordem de chegada qualquer.
    chegada = draw(st.permutations(eventos))
    return DiaDeEventos(data, tuple(chegada), escalonamentos, candidatos)


# ----------------------------------------------------------------------------------------------
# Sinais (Property 28)
# ----------------------------------------------------------------------------------------------

_MOTIVOS = ("termo_critico", "tom_severo", "atendimento_aberto")
_NIVEIS = ("baixa", "media", "alta")


@st.composite
def _payload_do_sinal(draw: st.DrawFn, tipo: str, origem: str) -> dict[str, Any]:
    if tipo == "risco_logistico_alto":
        return {
            "seller_id": draw(sellers),
            "categoria_canonica": draw(st.sampled_from(["cama_mesa_banho", "esporte_lazer"])),
            "uf_origem": draw(ufs),
            "classe": "alta",
            "confianca_rota": draw(st.sampled_from(_NIVEIS)),
            "destinos_alto_risco": draw(st.lists(ufs, max_size=4, unique=True)),
            "id_formulario": draw(uuids),
            "valido_ate": draw(datas_referencia).isoformat(),
        }
    if tipo == "log_de_jornada":
        return {
            "seller_id": draw(sellers_olist),
            "categoria_canonica": draw(categorias_canonicas),
            "uf_destino": draw(ufs),
            "evento": draw(
                st.sampled_from(["atraso", "iminente", "avaliacao_baixa", "escalado", "resolvido"])
            ),
            "severidade": draw(st.sampled_from(_NIVEIS)),
            "caso_id": draw(casos_id),
        }
    if tipo == "atendimento_recentemente_aberto":
        return {
            "cliente_pseudo": draw(cliente_pseudo),
            "motivo": draw(st.sampled_from(_MOTIVOS)),
            "caso_id": draw(casos_id),
        }
    dimensao = draw(st.sampled_from(["seller", "uf", "categoria"]))
    valores = {"seller": sellers_olist, "uf": ufs, "categoria": categorias_canonicas}
    return {  # padrao_recorrente
        "origem": origem,
        "dimensao": dimensao,
        "valor": draw(valores[dimensao]),
        "contagem": draw(st.integers(min_value=0, max_value=500)),
        "janela_dias": draw(st.integers(min_value=1, max_value=90)),
        "limiar": draw(st.integers(min_value=0, max_value=500)),
        "evidencias": draw(st.lists(st.one_of(casos_id, uuids), max_size=4)),
    }


@st.composite
def sinais_validos(draw: st.DrawFn, tipo: str | None = None) -> dict[str, Any]:
    """Sinal completo e válido de um dos quatro tipos autorizados."""
    tipo = tipo or draw(st.sampled_from(TIPOS_DE_SINAL))
    origem, destino = ROTA_DO_SINAL[tipo]
    if tipo == "padrao_recorrente":
        origem = draw(st.sampled_from(["amigao", "reviews_alertas"]))
    return {
        "tipo": tipo,
        "origem": origem,
        "destino": destino,
        "payload": draw(_payload_do_sinal(tipo, origem)),
        "data_referencia": draw(datas_referencia).isoformat(),
        "versao_config": draw(versoes_config),
        "correlacao": draw(correlacoes),
    }


@st.composite
def tipos_de_sinal_invalidos(draw: st.DrawFn) -> Any:
    """Valor de ``tipo`` que não é um dos quatro autorizados, de qualquer forma de JSON."""
    base = draw(
        st.one_of(
            st.text(max_size=30),
            st.sampled_from(TIPOS_DE_SINAL).map(str.upper),
            st.sampled_from(TIPOS_DE_SINAL).map(lambda t: f"{t} "),
            st.sampled_from(TIPOS_DE_SINAL).map(lambda t: t[:-1]),
            # Nomes plausíveis de sinais que o design não autoriza, e tipos de evento.
            st.sampled_from(
                [
                    "oferta_de_preco",
                    "enviar_cupom",
                    "alterar_preco",
                    "risco_alto",
                    "aprovar_reembolso",
                    "log_de_jornada_v2",
                    "humano",
                ]
            ),
            st.sampled_from(sorted(ROTEAMENTO)),
            st.sampled_from(["oferta_de_preco", "enviar_cupom", "alterar_preco"]),
            st.none(),
            st.integers(),
            st.booleans(),
            st.lists(st.text(max_size=5), max_size=2),
            st.dictionaries(st.text(max_size=3), st.integers(), max_size=2),
        )
    )
    return None if isinstance(base, str) and base in TIPOS_DE_SINAL else base


@st.composite
def sinais_de_tipo_invalido(draw: st.DrawFn) -> dict[str, Any]:
    """Sinal que traz tudo certo, menos o ``tipo``."""
    modelo = draw(sinais_validos())
    return {**modelo, "tipo": draw(tipos_de_sinal_invalidos())}


@st.composite
def sinais_fora_do_contrato(draw: st.DrawFn) -> tuple[dict[str, Any], str]:
    """Sinal de tipo autorizado com um defeito. Devolve o sinal e o nome do defeito."""
    sinal = draw(sinais_validos())
    defeito = draw(
        st.sampled_from(
            [
                "destino_trocado",
                "origem_trocada",
                "campo_a_menos",
                "campo_extra",
                "pii_no_payload",
                "cliente_fora_do_formato",
            ]
        )
    )
    if defeito == "cliente_fora_do_formato" and sinal["tipo"] != "atendimento_recentemente_aberto":
        defeito = "campo_extra"
    if defeito == "destino_trocado":
        outros = [d for _, d in ROTA_DO_SINAL.values() if d != sinal["destino"]]
        sinal = {**sinal, "destino": draw(st.sampled_from(sorted(set(outros))))}
    elif defeito == "origem_trocada":
        permitidas = (
            {"amigao", "reviews_alertas"}
            if sinal["tipo"] == "padrao_recorrente"
            else {sinal["origem"]}
        )
        outras = [o for o in AGENTES if o not in permitidas]
        sinal = {**sinal, "origem": draw(st.sampled_from(outras))}
    elif defeito == "campo_a_menos":
        chave = draw(
            st.sampled_from(
                ["origem", "destino", "payload", "data_referencia", "versao_config", "correlacao"]
            )
        )
        sinal = {k: v for k, v in sinal.items() if k != chave}
    elif defeito == "campo_extra":
        sinal = {**sinal, "valor_extra": draw(st.integers())}
    elif defeito == "pii_no_payload":
        pii = draw(st.sampled_from(["customer_unique_id", "email", "nome", "telefone"]))
        sinal = {**sinal, "payload": {**sinal["payload"], pii: "x@y.com"}}
    else:  # cliente_fora_do_formato
        errado = draw(
            st.sampled_from(["a" * 32, "cp1_abc", "a@b.com", "CP1_" + "A" * 32, "cp1_" + "G" * 32])
        )
        sinal = {**sinal, "payload": {**sinal["payload"], "cliente_pseudo": errado}}
    return sinal, defeito
