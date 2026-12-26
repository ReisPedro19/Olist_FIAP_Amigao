"""Geradores do S6 Validador_Mensagem da Reativação (tarefa 20.2; Property 26, parte do S6).

Uma mensagem gerada é uma base limpa (template aprovado da Reativação preenchido com o nome de uma
categoria real e, no cupom, com o piso da Alçada), mais fragmentos que violam um check cada, mais
um enchimento limpo até um tamanho-alvo. O esperado vem daqui, escrito a partir do Req 19.6 a 19.9
e do contrato do S6, e não da produção: cada fragmento sabe o check que dispara, e a mensagem só é
válida sem fragmento e com até 300 caracteres. A 20.6 pode reaproveitar estes geradores.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from hypothesis import strategies as st

from olist.dados.categoria_canonica import ler_nomes
from tests.geradores.redator_mensagem import RAIZ, TEMPLATES_REAIS, TERMOS_PROIBIDOS

LIMITE: Final = 300
CONTRATO: Final = json.loads(
    (RAIZ / "contratos/subagentes/reativacao_s6_validador_mensagem.json").read_text("utf-8")
)
#: Ordem do enum do contrato (o ``motivo`` é o primeiro reprovado nesta ordem).
ORDEM_DOS_CHECKS: Final[tuple[str, ...]] = tuple(
    c for c in CONTRATO["properties"]["motivo"]["enum"] if c is not None
)

#: Templates da Reativação, por tipo (prefixo escrito à mão, sem importar a produção).
TEMPLATES_CROSS: Final = tuple(t for t in TEMPLATES_REAIS if "reativacao_cross_sell" in t.id)
TEMPLATES_CUPOM: Final = tuple(t for t in TEMPLATES_REAIS if "reativacao_cupom" in t.id)
#: Nomes legíveis em minúscula, como o S5 escreve no meio da frase (sigla "CDs" mantém a caixa).
NOMES: Final[tuple[str, ...]] = tuple(
    sorted(
        {
            n if len(n) > 1 and n[1].isupper() else n[:1].lower() + n[1:]
            for n in ler_nomes().values()
        }
    )
)
ENCHIMENTO: Final = " Fique à vontade para conhecer."

#: Fragmentos fixos por check. Cada um dispara ao menos o seu check (pode disparar outros).
FRAGMENTOS: Final[dict[str, tuple[str, ...]]] = {
    "url_nao_autorizada": (
        " Veja https://loja.exemplo/novidades.",
        " Acesse www.loja.",
        " Veja loja.com.",
        " Clique no link.",
        " Veja bit.ly/abc.",
        # A2 da revisão de segurança: domínio genérico, por extenso, IPv4, esquema e canal.
        " Veja loja.xyz/oferta.",
        " Veja go.tk/a.",
        " Veja 192.168.0.1/a.",
        " Veja olist ponto com.",
        " Veja olist . com",
        " Acesse olist com barra novidades.",
        " Veja [aqui](javascript:alert(1)).",
        " Escreva para mailto:loja.",
        " Chama no zap.",
        " Fale conosco no WhatsApp.",
        " Siga @lojax.",
        " Fale no insta da loja.",
        " Fale no Telegram.",
        # R1 da revalidação: ponto disfarçado, "ponto" com TLD qualquer, vírgula e encurtador.
        " Veja minhaloja\u3002com.",
        " Veja minhaloja\uff61com.",
        " Veja minhaloja\ufe12com.",
        " Veja minhaloja(.)com.",
        " Veja minhaloja[.]com.",
        " Veja minhaloja dot com.",
        " Veja minhaloja ponto shop.",
        " Veja minhaloja,com.",
        " Veja tinyurl abc.",
        " Veja bitly abc.",
        " Veja olist barra promo.",
        " Veja hxxps minhaloja.",
        # R2 da revalidação: conversa privada, rede social, telefone, QR code e busca externa.
        " Me chama no privado.",
        " Chama no pv.",
        " Chama na DM.",
        " Fale por mensagem direta.",
        " Fale no wpp.",
        " Fale no uatizapi.",
        " Siga no Facebook.",
        " Siga no TikTok.",
        " Fale pelo Signal.",
        " Me liga.",
        " Escaneie o QR code.",
        " Busque a loja no Google.",
    ),
    "variavel_ausente": (
        " Para <falta_nome_loja>.",
        " Até {nome_loja}.",
        " Na <falta_cupom>.",
        # B3 da revisão: marcador incompleto ou com espaço e chave qualquer.
        " Para <falta nome>.",
        " Para <falta_nome",
        " Até { nome loja }.",
    ),
    "cupom_divergente": (
        # M1 da revisão: oferta que a Alçada não cobre, com ou sem número.
        " Leve 2 pague 1.",
        " Frete por nossa conta.",
        " Mais um off.",
        " Mais um pct.",
        # R4 da revalidação: oferta repetida, somada ou sem fim (sem percentual, para valer
        # também no cross-sell).
        " Vale em dobro.",
        " Vale duas vezes.",
        " É acumulável.",
        " É vitalício.",
        " Vale para sempre.",
        " Vale na segunda compra.",
        " Mais quinze no segundo item.",
    ),
    "promessa_proibida": (
        " Volte a comprar.",
        " Satisfação garantida.",
        " Só hoje.",
        " Economize mais.",
        " Você vai comprar de novo.",
        " Vale até amanhã.",
        # M2 da revisão: dia da semana, assegurado, "já" depois de imperativo e letras isoladas.
        " Vale até quinta.",
        " Vale até o sábado.",
        " Satisfação assegurada.",
        " Reserve já.",
        " Use já.",
        " Compra segura.",
        " Entrega rápida.",
        " G a r a n t i m o s.",
        " G.a.r.a.n.t.i.d.o.",
    ),
    "termo_proibido": (
        " Informe o seu endereço.",
        # A1 da revisão: possessivo ou interrogativo, verbo de pedido e letras isoladas.
        " Qual é o seu telefone?",
        " Informe sua chave Pix.",
        " Responda com seu documento.",
        " Envie seu RG.",
        " Qual a sua senha?",
        " Precisamos do número do seu cartão.",
        " Me passa seu número.",
        " Pode me dizer seu endereço?",
        " Compartilhe seu e-mail.",
        " Nos conte sua data de nascimento.",
        " Responda com seu nome completo.",
        " Informe seu c p f.",
        " Informe seu C.P.F.",
        " Manda teu cpf aí.",
        " Seu cluster mudou.",
        " Seu score subiu.",
        # R3 da revalidação: dado pessoal por paráfrase.
        " Confirme a sua identidade.",
        " Atualize seu cadastro.",
        " Deixe o seu contato.",
        " Qual o nome da sua mãe?",
        " Passe as informações pessoais.",
        " Informe a sua localização.",
        " Informe o seu aniversário.",
        " Informe seu login.",
        *(f" {t}." for t in TERMOS_PROIBIDOS),
    ),
    "formato_proibido": (
        " Até logo 😀",
        " Até LOGO.",
        " Até logo!!",
        " Até\u200blogo.",
        " Oi! !",
        # B2 e B5 da revisão: exclamações espalhadas, "¡" e HTML. M2: letras isoladas em caixa alta.
        " Oi! Tchau!",
        " ¡Oi¡",
        " Até <b>logo</b>.",
        " P A R A  V O C Ê.",
    ),
}
#: Frases legítimas que não podem disparar check nenhum (falsos positivos avaliados na revisão).
LIMPOS: Final[tuple[str, ...]] = (
    " Fique à vontade.",
    " Ele vale para a sua próxima compra.",
    " Suas opções estão no marketplace.",
    " Conte com a gente.",
    " Até logo.",
    " Seu pedido anterior foi de utilidades domésticas.",
    # Revalidação: "conta" como verbo, "às vezes" e "ponto" ou "barra" com conectivo.
    " Sua opinião conta.",
    " Conte com a gente se precisar de ajuda.",
    " Às vezes vale conhecer.",
    " Temos um ponto de encontro.",
)


def pct(valor: Decimal) -> str:
    """Percentual em pt-BR, escrito à mão: ``7.50`` vira ``7,5%``."""
    texto = format(valor.normalize(), "f")
    return texto.replace(".", ",") + "%"


@dataclass(frozen=True)
class Alcada:
    piso: Decimal
    teto: Decimal


@dataclass(frozen=True)
class CasoS6:
    texto: str
    alcada: Alcada | None
    #: Checks que os fragmentos injetados disparam com certeza.
    obrigatorios: frozenset[str]
    #: A saída do S5 declara ``faltantes`` (variável ausente fora do texto, falha fechada).
    faltantes: bool = False

    @property
    def deve_ser_valida(self) -> bool:
        return not self.obrigatorios and len(self.texto) <= LIMITE


def encher(texto: str, alvo: int) -> str:
    """``texto`` com enchimento limpo até ``alvo`` caracteres (se já passa, fica como está)."""
    resto = alvo - len(texto)
    if resto <= 0:
        return texto
    enchimento = ""
    while len(enchimento) + len(ENCHIMENTO) <= resto:
        enchimento += ENCHIMENTO
    falta = resto - len(enchimento)
    if falta == 1:
        enchimento += "."
    elif falta > 1:
        enchimento += " " + "o" * (falta - 1)
    return texto + enchimento


def base_limpa(template_texto: str, nome: str, alcada: Alcada | None) -> str:
    texto = template_texto.replace("{categoria}", nome)
    if alcada is not None:
        texto = texto.replace("{cupom}", pct(alcada.piso))
    return texto


def caso_com_tamanho(tamanho: int, *, cupom: bool = True) -> CasoS6:
    """Mensagem limpa com exatamente ``tamanho`` caracteres (bordas de 300 e 301)."""
    alcada = Alcada(Decimal("10"), Decimal("50")) if cupom else None
    template = (TEMPLATES_CUPOM if cupom else TEMPLATES_CROSS)[0]
    texto = encher(base_limpa(template.texto, NOMES[0], alcada), tamanho)
    assert len(texto) == tamanho
    obrigatorios = frozenset({"excede_300"}) if tamanho > LIMITE else frozenset()
    return CasoS6(texto, alcada, obrigatorios)


def caso_com_fragmento(fragmento: str, check: str, *, cupom: bool = False) -> CasoS6:
    alcada = Alcada(Decimal("10"), Decimal("50")) if cupom else None
    template = (TEMPLATES_CUPOM if cupom else TEMPLATES_CROSS)[0]
    return CasoS6(
        base_limpa(template.texto, NOMES[0], alcada) + fragmento, alcada, frozenset({check})
    )


#: Percentuais de 0,5 a 100 com até 1 casa decimal.
_DECIMAL_PCT: Final = st.integers(5, 1000).map(lambda n: Decimal(n) / 10)


@st.composite
def alcadas(draw: st.DrawFn) -> Alcada:
    piso = draw(_DECIMAL_PCT)
    folga = draw(st.sampled_from((Decimal(0), Decimal("0.5"), Decimal(5), Decimal(40))))
    teto = min(Decimal(100), piso + folga)
    return Alcada(piso, teto)


@st.composite
def fragmentos_pii(draw: st.DrawFn) -> str:
    d = st.integers(0, 9)
    numeros = "".join(str(draw(d)) for _ in range(11))
    forma = draw(st.sampled_from(("telefone", "documento", "email")))
    if forma == "telefone":
        return f" Ligue ({numeros[:2]}) 9{numeros[2:6]}-{numeros[6:10]}."
    if forma == "documento":
        return f" Documento {numeros[:3]}.{numeros[3:6]}.{numeros[6:9]}-{numeros[9:11]}."
    return f" Escreva para ana{numeros[:3]}@exemplo{numeros[3:5]}.com."


@st.composite
def casos_s6(draw: st.DrawFn) -> CasoS6:
    alcada = draw(st.one_of(st.none(), alcadas()))
    template = draw(
        st.sampled_from(TEMPLATES_CUPOM + TEMPLATES_CROSS if alcada else TEMPLATES_CROSS)
    )
    texto = base_limpa(template.texto, draw(st.sampled_from(NOMES)), alcada)
    obrigatorios: set[str] = set()
    if draw(st.booleans()):
        texto += " Até logo!"  # um "!" só é permitido (Req 19.6)
    texto += "".join(draw(st.lists(st.sampled_from(LIMPOS), max_size=2)))

    for check in draw(st.lists(st.sampled_from(sorted(FRAGMENTOS)), max_size=3, unique=True)):
        texto += draw(st.sampled_from(FRAGMENTOS[check]))
        obrigatorios.add(check)
    if draw(st.booleans()) and draw(st.booleans()):
        texto += draw(fragmentos_pii())
        obrigatorios.add("pii")
    if draw(st.booleans()):
        valor = draw(st.one_of(_DECIMAL_PCT, st.just(alcada.piso) if alcada else _DECIMAL_PCT))
        texto += f" Use também {pct(valor)} na loja."
        # R4 da revalidação: o template de cupom já cita o percentual, e um segundo reprova.
        segundo_percentual = "{cupom}" in template.texto
        if alcada is None or segundo_percentual or (valor <= alcada.teto and valor != alcada.piso):
            obrigatorios.add("cupom_divergente")
        elif valor > alcada.teto:
            obrigatorios.add("acima_do_teto")
    if draw(st.booleans()):
        # M1 da revisão: número solto, sem "%". Só o próprio cupom passa (falha fechada).
        numero = draw(st.one_of(_DECIMAL_PCT, st.just(alcada.piso) if alcada else _DECIMAL_PCT))
        # Sem "vezes", que agora reprova sozinho (R4 da revalidação).
        texto += f" Separamos {pct(numero)[:-1]} opções."
        if alcada is None or numero != alcada.piso:
            obrigatorios.add("cupom_divergente")

    texto = encher(texto, draw(st.integers(0, 360)))
    # Espaço nas pontas: o S6 não apara nem reescreve, e o espaço conta no tamanho.
    texto = draw(st.sampled_from(("", " ", "\n"))) + texto + draw(st.sampled_from(("", " ")))
    if len(texto) > LIMITE:
        obrigatorios.add("excede_300")
    return CasoS6(texto, alcada, frozenset(obrigatorios), faltantes=draw(st.booleans()))
