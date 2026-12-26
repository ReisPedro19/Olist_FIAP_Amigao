"""Geradores de privacidade: registros de cliente com PII, textos de avaliação e de chat, e
registros com ``cliente_pseudo`` e data para a retenção (Properties 2, 3, 4 e 65).

Cobrem as linhas "Cadastro, pedidos", "Texto com PII e emojis" e "Retenção" da tabela "Geradores
principais" do design. Todo dado pessoal é sintético: CPFs com prefixo 000, e-mails em
``example.com``, telefones 99999-xxxx, identificadores aleatórios e nomes tirados das listas do
Mascarador.

**Limite dos nomes (risco residual conhecido do Mascarador_PII).** Os nomes vêm de
``PRENOMES`` e ``SOBRENOMES`` de ``olist.agentes.comum.nomes_pt_br``, sem os ambíguos. O
Mascarador não conhece todo nome: um nome raro, fora da lista e sem pista de apresentação,
saudação ou assinatura, pode passar. Este gerador não produz esse caso de propósito, porque a
propriedade vale para a lista suportada. O limite está no docstring do Mascarador e na lista, que
o PDCA revisa.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any, Final

from hypothesis import strategies as st

from olist.agentes.comum.nomes_pt_br import PRENOMES, PRENOMES_AMBIGUOS, SOBRENOMES
from olist.agentes.comum.pseudonimo import VARIAVEL_CHAVE, pseudonimo
from olist.llm.cofre import CofreAmbiente
from tests.geradores.datas import datas_referencia
from tests.geradores.textos_pii import EMOJIS, FRASES, cpfs, emails

#: Chave sintética do pseudônimo. Não é segredo real.
CHAVE_DE_TESTE: Final = "chave-de-teste-" + "x" * 24
COFRE_DE_TESTE: Final = CofreAmbiente({VARIAVEL_CHAVE: CHAVE_DE_TESTE})

_HEX = "0123456789abcdef"
ids_hex32 = st.text(_HEX, min_size=32, max_size=32)


def pseudonimo_de(customer_unique_id: str) -> str:
    """``cliente_pseudo`` do identificador, com a chave sintética."""
    return pseudonimo(customer_unique_id, COFRE_DE_TESTE)


# ----------------------------------------------------------------------------------------------
# Trechos de texto com PII
# ----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Trecho:
    """Um trecho de texto e o que não pode sobrar dele depois do mascaramento.

    ``marcadores`` são valores literais sintéticos (um e-mail, um CPF, o prenome de um nome, a
    cidade do cliente). ``preservar`` são identificadores que o chamador pede para manter.
    """

    texto: str
    marcadores: tuple[str, ...] = ()
    preservar: tuple[str, ...] = ()


_PRENOMES_SEGUROS: Final = sorted(PRENOMES - PRENOMES_AMBIGUOS)
_SOBRENOMES_SEGUROS: Final = sorted(SOBRENOMES)
_ACENTOS: Final = {
    "joao": "João",
    "jose": "José",
    "andre": "André",
    "lucia": "Lúcia",
    "julia": "Júlia",
    "antonio": "Antônio",
    "sergio": "Sérgio",
    "vinicius": "Vinícius",
    "goncalves": "Gonçalves",
    "araujo": "Araújo",
    "guimaraes": "Guimarães",
    "estevao": "Estevão",
    "sebastiao": "Sebastião",
}


def _com_acento(palavra: str, caixa: str) -> str:
    if caixa == "lower":
        return _ACENTOS.get(palavra, palavra).lower()
    escrita = _ACENTOS.get(palavra, palavra.capitalize())
    return escrita.upper() if caixa == "upper" else escrita


_MODELOS_DE_NOME: Final = (
    "Meu nome é {n}, e ainda não recebi.",
    "me chamo {n} e comprei um relógio",
    "Olá {n}, recebi o produto",
    "Obrigado {n}!",
    "Produto chegou bem.\nAtenciosamente,\n{n}",
    "Falei com {n} ontem",
    "O vendedor {n} mandou o produto errado.",
    "Falei com o Sr. {n} ontem",
    "{n} reclamou da entrega",
    "Entrega ok. {n}",
)


@st.composite
def trechos_de_nome(draw: st.DrawFn) -> Trecho:
    """Nome de pessoa da lista suportada, em um dos contextos que o Mascarador detecta."""
    prenome = draw(st.sampled_from(_PRENOMES_SEGUROS))
    sobrenome = draw(st.one_of(st.none(), st.sampled_from(_SOBRENOMES_SEGUROS)))
    caixa = draw(st.sampled_from(("title", "title", "upper", "lower")))
    partes = [_com_acento(prenome, caixa)]
    if sobrenome is not None:
        partes.append(_com_acento(sobrenome, caixa))
    marcadores = tuple(partes)
    nome = " ".join(partes)
    return Trecho(draw(st.sampled_from(_MODELOS_DE_NOME)).format(n=nome), marcadores)


_LOGRADOUROS: Final = (
    ("Rua", "das Flores", "Flores"),
    ("Avenida", "Paulista", "Paulista"),
    ("Av.", "Paulista", "Paulista"),
    ("Rua", "Augusta", "Augusta"),
    ("Alameda", "dos Ipês", "Ipês"),
    ("Travessa", "do Comércio", "Comércio"),
    ("Rodovia", "Anhanguera", "Anhanguera"),
)


@st.composite
def trechos_de_endereco(draw: st.DrawFn) -> Trecho:
    tipo, nome, marcador = draw(st.sampled_from(_LOGRADOUROS))
    numero = draw(st.integers(min_value=1, max_value=9999))
    separador = draw(st.sampled_from((", ", " ")))
    modelo = draw(
        st.sampled_from(
            ("Entregue na {e} ontem.", "moro na {e}, apto 45", "Meu endereço: {e}", "{e} e nada")
        )
    )
    endereco = f"{tipo} {nome}{separador}{numero}"
    return Trecho(modelo.format(e=endereco), (marcador,))


@st.composite
def trechos_de_email(draw: st.DrawFn) -> Trecho:
    email = draw(emails)
    forma = draw(st.sampled_from((email, email.upper(), email.capitalize())))
    texto = draw(st.sampled_from(("Escreva para {e} hoje.", "Meu e-mail: {e}", "{e}")))
    return Trecho(texto.format(e=forma), (forma, "example.com"))


_ARROBAS_DISFARCADAS: Final = (
    "@",
    " @ ",
    "(arroba)",
    " (arroba) ",
    " arroba ",
    " {at} ",
    " [at] ",
    " (at) ",
    "\n@\n",
    "\u00a0@\u00a0",
    "-at-",
)
_PONTOS_DISFARCADOS: Final = (
    ".",
    " . ",
    "(ponto)",
    " (ponto) ",
    " ponto ",
    " {dot} ",
    " [dot] ",
    " [.] ",
    " (.) ",
    "\n.\n",
    "-dot-",
)


@st.composite
def trechos_de_email_disfarcado(draw: st.DrawFn) -> Trecho:
    """E-mail com ``@`` e ``.`` escritos por extenso, entre chaves, com quebra de linha ou NBSP.

    "dot" solto só entra com ``@`` ou "arroba" (senão é texto comum). Issues #314 e #325.
    """
    # Prefixos que nenhuma palavra do português usa: um marcador sorteado como "os" ou "de"
    # aparece no prompt de sistema e dava falso positivo na Property 2.
    usuario = draw(st.from_regex(r"zq[a-z]{1,6}", fullmatch=True))
    sobrenome = draw(st.from_regex(r"xk[a-z]{0,4}", fullmatch=True))
    arroba = draw(st.sampled_from(_ARROBAS_DISFARCADAS))
    pontos = _PONTOS_DISFARCADOS
    if arroba.strip() in ("@", "arroba"):
        pontos = (*pontos, " dot ")
    ponto = draw(st.sampled_from(pontos))
    ponto_do_usuario = draw(st.sampled_from(pontos))
    forma = f"{usuario}{ponto_do_usuario}{sobrenome}{arroba}example{ponto}com"
    if draw(st.booleans()):
        forma = forma.upper()
    texto = draw(st.sampled_from(("Escreva para {e} hoje.", "Contato: {e}", "{e}")))
    return Trecho(texto.format(e=forma), (usuario, sobrenome, "example"))


@st.composite
def trechos_de_telefone(draw: st.DrawFn) -> Trecho:
    n = draw(st.integers(min_value=0, max_value=9999))
    forma = draw(
        st.sampled_from(
            (
                f"(11) 99999-{n:04d}",
                f"+55 11 99999-{n:04d}",
                f"11 99999 {n:04d}",
                f"1199999{n:04d}",
                f"99999-{n:04d}",
                f"9  9999  {n:04d}",
                f"11\u00a099999\u00a0{n:04d}",
                f"99999\u00a0{n:04d}",
            )
        )
    )
    texto = draw(st.sampled_from(("Ligue {t} agora.", "Whats {t}", "{t}")))
    marcadores = (forma, "99999") if "99999" in forma and " " in forma else (forma,)
    return Trecho(texto.format(t=forma), marcadores)


@st.composite
def trechos_de_cpf(draw: st.DrawFn) -> Trecho:
    cpf = draw(cpfs)
    digitos = cpf.replace(".", "").replace("-", "")
    forma = draw(st.sampled_from((cpf, digitos, f"{digitos[:3]} {digitos[3:6]} {digitos[6:9]} 00")))
    texto = draw(st.sampled_from(("CPF {c} do cliente.", "cpf: {c}", "{c}")))
    return Trecho(texto.format(c=forma), (forma,))


trechos_de_pii_solta = st.one_of(
    trechos_de_nome(),
    trechos_de_endereco(),
    trechos_de_email(),
    trechos_de_email_disfarcado(),
    trechos_de_telefone(),
    trechos_de_cpf(),
)

_trechos_neutros = st.sampled_from([f for f in FRASES if f] + list(EMOJIS)).map(Trecho)


def _montar(trechos: list[Trecho]) -> Trecho:
    texto = " ".join(t.texto for t in trechos)
    return Trecho(
        texto,
        tuple(m for t in trechos for m in t.marcadores),
        tuple(p for t in trechos for p in t.preservar),
    )


@st.composite
def textos_de_chat(draw: st.DrawFn) -> Trecho:
    """Mensagem do seller ao Chat_Agente: frases, emojis e PII de um cliente citado."""
    pii = draw(st.lists(trechos_de_pii_solta, min_size=1, max_size=3))
    neutros = draw(st.lists(_trechos_neutros, max_size=3))
    ordem = draw(st.permutations([*pii, *neutros]))
    return _montar(list(ordem))


# ----------------------------------------------------------------------------------------------
# Registro de pedido, cliente e avaliação
# ----------------------------------------------------------------------------------------------

CIDADES: Final = (
    "sao paulo",
    "rio de janeiro",
    "belo horizonte",
    "curitiba",
    "brasilia",
    "campinas",
    "porto alegre",
    "salvador",
    "guarulhos",
    "sao jose dos campos",
    "niteroi",
    "ribeirao preto",
    "joao pessoa",
    "florianopolis",
)

CAMPOS_PII_DO_REGISTRO: Final = (
    "customer_id",
    "customer_unique_id",
    "customer_zip_code_prefix",
    "customer_city",
)


@dataclass(frozen=True)
class AvaliacaoGerada:
    """Pedido, cliente e avaliação brutos, com o que o texto livre contém de PII."""

    registro: dict[str, Any]
    cliente_pseudo: str
    #: Valores PII do cliente que não podem aparecer no payload (identificadores, CEP, cidade).
    valores_do_cliente: tuple[str, ...]
    #: Marcadores de PII sintética inseridos nos textos livres.
    marcadores: tuple[str, ...]
    #: Identificadores que o chamador preserva no texto (o ``order_id``).
    preservar: tuple[str, ...]
    #: PII do registro incompleta (algum dos quatro campos nulo ou vazio).
    pii_incompleta: bool


def _texto_livre(
    registro: dict[str, Any], cep: str
) -> st.SearchStrategy[tuple[str | None, tuple[str, ...], tuple[str, ...]]]:
    """Texto livre: nulo, vazio ou frases com PII e valores do próprio cliente."""
    cliente = (
        st.just(Trecho(f"Moro em {registro['customer_city']}.", (str(registro["customer_city"]),))),
        st.just(Trecho(f"Meu CEP é {cep}.", (cep,))),
        st.just(Trecho(f"ID do cliente {registro['customer_id']}", (registro["customer_id"],))),
        st.just(
            Trecho(f"conta {registro['customer_unique_id']}", (registro["customer_unique_id"],))
        ),
        st.just(Trecho(f"Pedido {registro['order_id']} atrasou", (), (registro["order_id"],))),
    )
    trecho = st.lists(
        st.one_of(trechos_de_pii_solta, *cliente, _trechos_neutros), min_size=1, max_size=4
    ).map(_montar)
    return st.one_of(
        st.sampled_from((None, "", "   ")).map(lambda v: (v, (), ())),
        trecho.map(lambda t: (t.texto, t.marcadores, t.preservar)),
    )


@st.composite
def avaliacoes_com_pii(draw: st.DrawFn, *, permitir_pii_incompleta: bool = True) -> AvaliacaoGerada:
    """Registro de pedido, cliente e avaliação com PII nos campos e no texto livre."""
    # Identificadores distintos: um ``order_id`` igual a um ``customer_id`` não é um caso real.
    order_id, customer_id, unique_id = draw(
        st.lists(ids_hex32, min_size=3, max_size=3, unique=True)
    )
    cep_inteiro = draw(st.integers(min_value=1000, max_value=99999))
    cep = f"{cep_inteiro:05d}"
    registro: dict[str, Any] = {
        "order_id": order_id,
        "customer_id": customer_id,
        "customer_unique_id": unique_id,
        "customer_zip_code_prefix": draw(st.sampled_from((cep_inteiro, cep))),
        "customer_city": draw(st.sampled_from(CIDADES)),
        "review_score": draw(st.integers(min_value=1, max_value=5)),
        "order_status": draw(st.sampled_from(("delivered", "shipped", "canceled"))),
        "price": draw(st.integers(min_value=5, max_value=900)) + 0.5,
        "product_category_name": draw(st.sampled_from(("beleza_saude", "moveis_decoracao"))),
    }
    marcadores: list[str] = []
    preservar: list[str] = []
    for campo in ("review_comment_title", "review_comment_message"):
        texto, marc, pres = draw(_texto_livre(registro, cep))
        registro[campo] = texto
        marcadores.extend(marc)
        preservar.extend(pres)
    # Valores do cliente antes de qualquer campo ficar nulo: o que não pode vazar é o original.
    valores_do_cliente = (customer_id, unique_id, cep, str(registro["customer_city"]))
    incompleta = permitir_pii_incompleta and draw(st.sampled_from((False,) * 5 + (True,)))
    if incompleta:
        campo = draw(st.sampled_from(CAMPOS_PII_DO_REGISTRO))
        registro[campo] = draw(st.sampled_from((None, "", "  ")))
    return AvaliacaoGerada(
        registro=registro,
        cliente_pseudo=pseudonimo_de(unique_id),
        valores_do_cliente=valores_do_cliente,
        marcadores=tuple(marcadores),
        preservar=tuple(preservar),
        pii_incompleta=incompleta,
    )


# ----------------------------------------------------------------------------------------------
# Avaliações com título ou mensagem vazios (Property 4)
# ----------------------------------------------------------------------------------------------

VAZIOS: Final = (None, "", " ", "  ", "\n", "\t ", " \n ")


@st.composite
def avaliacoes_com_texto_vazio(draw: st.DrawFn) -> dict[str, Any]:
    """Avaliação em que ao menos o título ou a mensagem é nulo ou vazio.

    O outro campo é vazio ou traz texto (inclusive com PII). A PII do cliente pode estar completa
    ou incompleta: o texto vazio continua vazio nos dois casos (Req 11.6 e 11.11).
    """
    base = draw(avaliacoes_com_pii())
    registro = dict(base.registro)
    vazio = draw(st.sampled_from(VAZIOS))
    campo_vazio, outro = draw(
        st.sampled_from(
            (
                ("review_comment_title", "review_comment_message"),
                ("review_comment_message", "review_comment_title"),
            )
        )
    )
    registro[campo_vazio] = vazio
    if draw(st.booleans()):
        registro[outro] = draw(st.sampled_from(VAZIOS))
    registro["cliente_pseudo"] = base.cliente_pseudo
    return registro


# ----------------------------------------------------------------------------------------------
# Retenção e anonimização (Property 65)
# ----------------------------------------------------------------------------------------------

TABELAS_DO_BANCO: Final = ("caso_review", "grupo_reativacao", "reativacao_mensagem", "opt_out")
TABELAS_DE_RETENCAO: Final = ("log_estruturado", *TABELAS_DO_BANCO)
#: Períodos de ``grupo_reativacao`` (``versao_regra``): o mesmo cliente pode estar em mais de um.
PERIODOS_DO_GRUPO: Final = 3
CAMPOS_DO_LOG_COM_PSEUDONIMO: Final = (
    "detalhes",
    "acao",
    "resultado",
    "decisao_humana",
    "prompt",
    "resposta",
    "detalhes_aninhado",
    "detalhes_chave",
    "detalhes_repetido",
    "nenhum",
)


@dataclass(frozen=True)
class RegistroDeRetencao:
    """Um registro com ``cliente_pseudo`` e data, na tabela ``tabela``.

    ``dias_do_corte`` é a distância da data do registro ao corte (``Data_Referencia -
    retencao_dias`` da tabela): negativo está vencido, zero é o dia do corte, positivo está dentro
    do prazo. ``titular`` indexa a lista de pseudônimos. ``campo`` só vale para o log e diz onde o
    pseudônimo aparece. ``periodo`` só vale para ``grupo_reativacao`` e escolhe a ``versao_regra``
    (``gc<periodo + 1>``): o mesmo Titular em períodos diferentes vira linhas diferentes, e no
    mesmo período a primeira atribuição vale (chave primária da migração 007).
    """

    tabela: str
    titular: int
    dias_do_corte: int
    segundos_do_dia: int
    sem_data: bool
    campo: str
    segundo_titular: int | None
    periodo: int = 0


@dataclass(frozen=True)
class CenarioDeRetencao:
    data_referencia: date
    retencao_dias: dict[str, int]
    pseudonimos: tuple[str, ...]
    titular_a_eliminar: int
    registros: tuple[RegistroDeRetencao, ...]
    #: Quantas entradas de outras operações do log (consulta, gravação comum) antes da retenção.
    outras_operacoes: int
    eliminar_antes_do_expurgo: bool


_deslocamentos = st.one_of(
    st.integers(min_value=-3, max_value=3),
    st.integers(min_value=-1200, max_value=1200),
)


@st.composite
def cenarios_de_retencao(draw: st.DrawFn) -> CenarioDeRetencao:
    data_referencia = draw(datas_referencia)
    retencao = {t: draw(st.integers(min_value=1, max_value=3650)) for t in TABELAS_DE_RETENCAO}
    unicos = draw(st.lists(ids_hex32, min_size=2, max_size=4, unique=True))
    pseudonimos = tuple(pseudonimo_de(u) for u in unicos)
    n = len(pseudonimos)
    titular = st.integers(min_value=0, max_value=n - 1)
    registro = st.builds(
        RegistroDeRetencao,
        tabela=st.sampled_from(
            (
                "caso_review",
                "grupo_reativacao",
                "reativacao_mensagem",
                "opt_out",
                "log_estruturado",
                "log_estruturado",
            )
        ),
        titular=titular,
        dias_do_corte=_deslocamentos,
        segundos_do_dia=st.sampled_from((0, 43_200, 86_399)).flatmap(
            lambda s: st.one_of(st.just(s), st.integers(min_value=0, max_value=86_399))
        ),
        sem_data=st.sampled_from((False,) * 9 + (True,)),
        campo=st.sampled_from(CAMPOS_DO_LOG_COM_PSEUDONIMO),
        segundo_titular=st.one_of(st.none(), st.none(), titular),
        periodo=st.integers(min_value=0, max_value=PERIODOS_DO_GRUPO - 1),
    )
    registros = tuple(draw(st.lists(registro, min_size=1, max_size=24)))
    return CenarioDeRetencao(
        data_referencia=data_referencia,
        retencao_dias=retencao,
        pseudonimos=pseudonimos,
        titular_a_eliminar=draw(titular),
        registros=registros,
        outras_operacoes=draw(st.integers(min_value=0, max_value=4)),
        eliminar_antes_do_expurgo=draw(st.booleans()),
    )


def instante_do_registro(
    r: RegistroDeRetencao, data_referencia: date, retencao_dias: int
) -> datetime:
    """Instante do registro: o corte da tabela mais ``dias_do_corte``, no horário sorteado."""
    corte = data_referencia - timedelta(days=retencao_dias)
    dia = corte + timedelta(days=r.dias_do_corte)
    segundos = min(max(r.segundos_do_dia, 0), 86_399)
    return datetime.combine(dia, time(segundos // 3600, segundos % 3600 // 60, segundos % 60))
