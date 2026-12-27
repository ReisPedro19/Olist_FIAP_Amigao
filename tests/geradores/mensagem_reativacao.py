"""Geradores da Property 26 consolidada: a mensagem de reativação da oferta ao Card (tarefa 20.6).

Um caso é um cliente elegível com a janela aberta, uma oferta (cross-sell, cupom ou indisponível
pela Alçada), um template para o tipo e o canal e uma resposta do modelo. O template é o aprovado
de ``config/sinteticos.yaml`` ou um montado aqui com pedaços aprovados, variáveis (com e sem
fonte na REGRA), cupom escrito por variável ou por extenso, fragmentos que violam um check do S6
(``tests/geradores/validador_mensagem.py``) e enchimento até perto de 300 caracteres. Assim a
cadeia real S4 → S5 → S6 recebe também templates ruins, e o teste confere que o S6 barra a
exibição.

O esperado vem daqui, pela construção do caso, sem chamar a produção: o template preenchido
(``preenchido_esperado``), os ``<falta_X>`` e os checks que o S6 tem de disparar. Sem rede, sem
credenciais e sem data atual (a Data_Referencia é a fixa de ``tests/api/apoio_reativacao.py``).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from hypothesis import strategies as st

from olist.dados.categoria_canonica import ler_nomes
from olist.dados.sinteticos import Template
from tests.api.apoio_reativacao import Categoria, Cliente, FonteFalsa, tratamento
from tests.geradores.redator_mensagem import CANAIS, LIMITE, TEMPLATES_REAIS, preenchido_esperado
from tests.geradores.validador_mensagem import FRAGMENTOS, encher, fragmentos_pii, pct

#: Nomes de exibição de ``config/categorias_nome.yaml`` (as 73 categorias reais, com as de
#: algarismo no nome, como "Casa e conforto (linha 2)").
NOMES_CATEGORIA: Final[Mapping[str, str]] = ler_nomes()
CATEGORIAS: Final[tuple[str, ...]] = tuple(sorted(NOMES_CATEGORIA))

#: Respostas do modelo que cumprem todas as regras do complemento (escritas à mão).
COMPLEMENTOS_LIMPOS: Final = (
    "Conte com a gente se precisar de ajuda.",
    "Agradecemos a sua atenção.",
    "Qualquer dúvida, é só chamar a gente.",
)
#: Respostas que o S5 tem de recusar (o Texto_Padrao segue sem elas).
COMPLEMENTOS_RUINS: Final = (
    "Você vai comprar de novo com certeza!",
    "Ganhe frete grátis só hoje.",
    "Acesse www.loja.com.br agora 😀",
    "Separamos 3 opções para você.",
    "Informe o seu CPF para continuar.",
    "CONTE COM A GENTE.",
    "x" * 200,
)

#: Pedaços de template aprovados: pt-BR, sem número, sem "!", sem caixa alta e sem promessa.
_PEDACOS: Final = (
    "Olá, tudo bem?",
    "Que tal conhecer as nossas opções?",
    "Elas combinam com a sua última compra.",
    "Fique à vontade para conhecer quando quiser.",
    "Separamos sugestões para você.",
)
_FRASE_CATEGORIA: Final = "Temos opções de {categoria} para você."
_FRASE_CUPOM: Final = "Você pode usar um cupom de {valor} de desconto."
#: Variáveis sem fonte na REGRA: sempre viram ``<falta_X>`` (Req 19.7).
_SEM_FONTE: Final = ("nome_loja", "assinatura")


def nome_no_meio_da_frase(categoria: str) -> str:
    """Nome legível em minúscula, como o S5 escreve no meio da frase (sigla mantém a caixa)."""
    nome = NOMES_CATEGORIA[categoria]
    return nome if len(nome) > 1 and nome[1].isupper() else nome[:1].lower() + nome[1:]


@dataclass(frozen=True)
class CasoMensagem:
    """Uma mensagem de reativação gerada pela cadeia real e o que a construção espera dela."""

    canal: str
    categoria: str
    #: Categoria sugerida pelo cross-sell (``None``: sem coocorrência, a oferta é cupom).
    sugerida: str | None
    piso: Decimal
    teto: Decimal
    disponiveis: int
    #: Template gerado (``None``: usa só os templates aprovados de ``config/sinteticos.yaml``).
    template: Template | None
    #: Checks que o template gerado dispara com certeza (fragmentos, PII e cupom por extenso).
    checks_do_template: frozenset[str]
    #: Resposta do modelo falso (``None``: Modo_Simulado).
    resposta: str | None

    @property
    def tipo(self) -> str:
        if self.sugerida is not None:
            return "cross_sell"
        if self.piso > self.teto or self.disponiveis <= 0:
            return "indisponivel"
        return "cupom"

    @property
    def resposta_limpa(self) -> bool:
        """O complemento, se entrar, cumpre todas as regras (o rótulo "válida" vale)."""
        return self.resposta is None or self.resposta in COMPLEMENTOS_LIMPOS

    def fonte(self) -> FonteFalsa:
        """Linhas que as consultas reais da Reativação devolveriam para este cliente."""
        coocorrencias = (
            []
            if self.sugerida is None
            else [
                {
                    "categoria_origem": self.categoria,
                    "categoria_destino": self.sugerida,
                    "n": 40,
                    "gasto_total": Decimal("400.00"),
                    "n_pedidos": 10,
                }
            ]
        )
        return FonteFalsa(
            [Cliente(tratamento(0), self.categoria, recencia=20)],
            (Categoria(self.categoria, 10, 60, 100, 20),),
            coocorrencias=coocorrencias,
            alcada=(str(self.piso), str(self.teto), self.disponiveis),
        )

    def templates(self) -> tuple[Template, ...]:
        """O gerado vem primeiro: o S5 escolhe o primeiro do tipo e do canal."""
        return TEMPLATES_REAIS if self.template is None else (self.template, *TEMPLATES_REAIS)

    def template_escolhido(self) -> Template:
        prefixo = f"tpl_reativacao_{self.tipo}_"
        return next(
            t for t in self.templates() if t.id.startswith(prefixo) and t.canal == self.canal
        )

    def valores(self) -> dict[str, str]:
        """Referência das variáveis com fonte: a categoria (sugerida no cross-sell) e o cupom."""
        valores = {"categoria": nome_no_meio_da_frase(self.sugerida or self.categoria)}
        if self.tipo == "cupom":
            valores["cupom"] = pct(self.piso)
        return valores

    def esperado(self) -> tuple[str, tuple[str, ...]]:
        """Template preenchido e ``<falta_X>``, pela referência independente."""
        return preenchido_esperado(self.template_escolhido().texto, self.valores())

    def checks_obrigatorios(self) -> frozenset[str]:
        """Checks que o S6 tem de disparar sobre a mensagem gerada (Req 19.6 a 19.9)."""
        preenchido, faltantes = self.esperado()
        checks = set(self.checks_do_template)
        if faltantes:
            checks.add("variavel_ausente")
        if len(preenchido) > LIMITE:
            checks.add("excede_300")
        return frozenset(checks)


def _template(
    draw: st.DrawFn, tipo: str, canal: str, piso: Decimal, teto: Decimal
) -> tuple[Template, frozenset[str]]:
    pedacos = draw(st.lists(st.sampled_from(_PEDACOS), min_size=1, max_size=3))
    checks: set[str] = set()
    if draw(st.booleans()):
        pedacos.insert(draw(st.integers(0, len(pedacos))), _FRASE_CATEGORIA)
    if tipo == "cupom" and draw(st.booleans()):
        forma = draw(st.sampled_from(("variavel", "piso", "acima", "outro")))
        valor = {
            "variavel": "{cupom}",
            "piso": pct(piso),
            "acima": pct(teto + draw(st.sampled_from((Decimal("0.5"), Decimal(5), Decimal(60))))),
            "outro": pct(piso / 2),
        }[forma]
        if forma == "acima":
            checks.add("acima_do_teto")
        if forma == "outro":
            checks.add("cupom_divergente")
        pedacos.insert(draw(st.integers(0, len(pedacos))), _FRASE_CUPOM.format(valor=valor))
    for nome in draw(st.lists(st.sampled_from(_SEM_FONTE), max_size=1)):
        pedacos.append(f"Até mais, {{{nome}}}.")
    texto = " ".join(pedacos)
    for check in draw(st.lists(st.sampled_from(sorted(FRAGMENTOS)), max_size=2, unique=True)):
        texto += draw(st.sampled_from(FRAGMENTOS[check]))
        checks.add(check)
    if draw(st.integers(0, 3)) == 0:
        texto += draw(fragmentos_pii())
        checks.add("pii")
    texto = encher(texto, draw(st.integers(0, LIMITE + 20) | st.integers(LIMITE - 25, LIMITE + 5)))
    variaveis = tuple(v for v in ("categoria", "cupom", *_SEM_FONTE) if f"{{{v}}}" in texto)
    return Template(f"tpl_reativacao_{tipo}_{canal}_gerado", canal, texto, variaveis), frozenset(
        checks
    )


#: Alçadas de 0,5% a 100%, com teto igual, maior ou menor que o piso (indisponível).
_PCT: Final = st.integers(5, 1000).map(lambda n: Decimal(n) / 10)


@st.composite
def casos_mensagem(draw: st.DrawFn) -> CasoMensagem:
    canal = draw(st.sampled_from(CANAIS))
    categoria = draw(st.sampled_from(CATEGORIAS))
    sugerida = draw(st.none() | st.sampled_from([c for c in CATEGORIAS if c != categoria]))
    piso = draw(_PCT)
    teto = min(Decimal(100), piso + draw(st.sampled_from((Decimal(0), Decimal(5), Decimal(40)))))
    if draw(st.integers(0, 7)) == 0:
        teto = piso - Decimal("0.1") if piso > Decimal("0.5") else teto  # piso acima do teto
    disponiveis = draw(st.sampled_from((5, 5, 5, 1, 0)))
    tipo = (
        "cross_sell"
        if sugerida is not None
        else "indisponivel"
        if piso > teto or disponiveis <= 0
        else "cupom"
    )
    template: Template | None = None
    checks: frozenset[str] = frozenset()
    if tipo != "indisponivel" and draw(st.integers(0, 3)) > 0:
        template, checks = _template(draw, tipo, canal, piso, teto)
    resposta = draw(
        st.none()
        | st.sampled_from(COMPLEMENTOS_LIMPOS)
        | st.sampled_from(COMPLEMENTOS_RUINS)
        | st.text(max_size=120)
    )
    return CasoMensagem(
        canal, categoria, sugerida, piso, teto, disponiveis, template, checks, resposta
    )


def caso(
    *,
    canal: str = "email",
    categoria: str = "cama_mesa_banho",
    sugerida: str | None = None,
    piso: str = "10",
    teto: str = "50",
    disponiveis: int = 5,
    texto: str | None = None,
    checks: frozenset[str] = frozenset(),
    resposta: str | None = None,
) -> CasoMensagem:
    """Caso fixo para ``@example``: ``texto`` é o template gerado (``None``: o aprovado)."""
    tipo = "cross_sell" if sugerida is not None else "cupom"
    template = None
    if texto is not None:
        variaveis = tuple(v for v in ("categoria", "cupom", *_SEM_FONTE) if f"{{{v}}}" in texto)
        template = Template(f"tpl_reativacao_{tipo}_{canal}_gerado", canal, texto, variaveis)
    return CasoMensagem(
        canal,
        categoria,
        sugerida,
        Decimal(piso),
        Decimal(teto),
        disponiveis,
        template,
        checks,
        resposta,
    )


def template_com_tamanho(tamanho: int, categoria: str = "cama_mesa_banho") -> str:
    """Template de cupom que, preenchido com o piso 10 e a ``categoria``, tem ``tamanho``."""
    base = _FRASE_CUPOM.format(valor="{cupom}") + " " + _FRASE_CATEGORIA
    preenchido = base.replace("{cupom}", "10%").replace(
        "{categoria}", nome_no_meio_da_frase(categoria)
    )
    return base + encher(preenchido, tamanho)[len(preenchido) :]
