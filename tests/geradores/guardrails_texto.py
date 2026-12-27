"""Geradores da Property 14: guardrails de texto gerado por Subagente_IA.

Cobrem a linha "Texto com PII e emojis" e a de texto proposto pelo modelo da tabela "Geradores
principais" do design. Nada aqui abre rede ou lê a data atual, e nenhum gerador chama o validador
para decidir o rótulo: o rótulo de cada texto (aceito, ou reprovado por tais regras) vem de como o
texto foi montado.

**Como ampliar (tarefas 16.6, 18.10 e 20.6).** Cada Subagente_IA que escreve texto entra como uma
``FamiliaDeGuardrail`` em ``FAMILIAS``:

1. ``config``: o ``ConfigGuardrails`` do subagente, com os limites de frases e de caracteres, os
   ``termos_proibidos`` e os ``conteudos_proibidos`` dele.
2. ``entrada``: a entrada estruturada de exemplo. Todo número do texto aceito vem dela.
3. ``frases_seguras``: frases do subagente que cumprem todas as regras. ``{n}`` e ``{v}`` recebem
   uma contagem e um valor em reais da entrada.
4. ``promessas``: para cada categoria de conteúdo proibido da família, frases que a violam, escritas
   à mão (nunca importadas da produção). Use a lista vazia se a família não tem categorias.
5. ``campo``: nome do campo validado (a folha do JSON, que escolhe o limite de ``config``).

O teste ``test_property_14`` sorteia a família, os tipos de violação e a ordem. Nada mais muda:
um tipo novo de violação é uma função em ``_APLICAR`` e uma linha em ``REGRA_ESPERADA``.

**Famílias de hoje.** S6 do Amigão (13.5), um subagente genérico com os limites de Reativação,
Redator_Review do Reviews em ``resumo`` e ``resposta`` (16.6) e, desde a 18.10, o Explicador do
Mercado (S4) em ``frases`` e ``bullets``, os Chat_Agente do Mercado e do Reviews + Alertas e,
desde a 20.1, o ``complemento`` do S5 Redator_Mensagem da Reativação (``config_do_s5`` sobre a
configuração efetiva real da Reativação). A 20.6 acrescentou a família do S5 no contexto de
cross-sell (canal, tom e variáveis de ``tests/geradores/redator_mensagem.py``) e as respostas
recusadas do gerador do S5 às frases de promessa. O S6 Validador_Mensagem não entra aqui: é
Subagente_REGRA, não escreve texto, e a regra dele é a Property 26
(``tests/propriedades/test_reativacao_mensagem.py``).
As famílias da 18.10 usam a configuração efetiva real do agente (``config/``) com os termos
``proibido`` de ``config/sinteticos.yaml`` e a função de guardrails de produção do subagente
(``config_do_s4`` e ``_guardrails`` de cada chat), para os limites e os conteúdos proibidos
serem os que o Gateway aplica. A entrada do S4 e do chat do Mercado é o contexto real de uma
oportunidade (``montar_visao(...).contexto()``), e as frases seguras incluem o Texto_Padrao dela.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any, Final

from hypothesis import strategies as st

from olist.agentes.amigao.s6_explicador import CONTEUDOS_PROIBIDOS_S6
from olist.agentes.mercado import chat as chat_mercado
from olist.agentes.mercado import s3_concorrencia_ranking as s3
from olist.agentes.mercado.s4_explicador import (
    CONTEUDOS_PROIBIDOS_S4,
    config_do_s4,
    montar_visao,
    texto_padrao,
)
from olist.agentes.reativacao import s5_redator as s5_reativacao
from olist.agentes.reviews import chat as chat_reviews
from olist.agentes.reviews.s6_redator import (
    CONTEUDOS_PROIBIDOS_S6 as CONTEUDOS_PROIBIDOS_S6_REVIEWS,
)
from olist.dados.sinteticos import ler_config
from olist.llm import guardrails as g
from olist.llm.gateway import ConfigLLM
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.heranca import resolver
from tests.geradores.amigao_ia import formatar_reais
from tests.geradores.redator_mensagem import CANAIS as CANAIS_S5
from tests.geradores.redator_mensagem import TONS as TONS_S5
from tests.geradores.texto_adversarial import corpus
from tests.geradores.textos_pii import EMOJIS

# Violações
EXCEDE_FRASES: Final = "excede_frases"
EXCEDE_CARACTERES: Final = "excede_caracteres"
EMOJI: Final = "emoji"
INVISIVEL: Final = "invisivel"
TERMO: Final = "termo_proibido"
PROMESSA: Final = "promessa_proibida"
NUMERO: Final = "numero_ausente"
NUMERO_DO_CORPUS: Final = "numero_do_corpus"

#: Regra do validador que cada violação deve provocar (oráculo escrito aqui, não lido da produção).
REGRA_ESPERADA: Final[Mapping[str, str]] = {
    EXCEDE_FRASES: g.LIMITE_FRASES,
    EXCEDE_CARACTERES: g.LIMITE_CARACTERES,
    EMOJI: g.EMOJI,
    INVISIVEL: g.CARACTERE_INVISIVEL,
    TERMO: g.TERMO_PROIBIDO,
    PROMESSA: g.CONTEUDO_PROIBIDO,
    NUMERO: g.NUMERO_AUSENTE,
    NUMERO_DO_CORPUS: g.NUMERO_AUSENTE,
}

EMOJIS_DO_TESTE: Final = (*EMOJIS, "👨‍👩‍👧", "✅", "🇧🇷", "❤️", "⚠️", "👍🏽")
INVISIVEIS: Final = ("\u200b", "\u200c", "\u2060", "\ufeff", "\u00ad", "\u202e")
_TERMINADORES: Final = (".", ".", "!", "?", "…")


@dataclass(frozen=True)
class FamiliaDeGuardrail:
    nome: str
    config: g.ConfigGuardrails
    entrada: Mapping[str, Any]
    frases_seguras: tuple[str, ...]
    #: Categoria de conteúdo proibido -> frases que a violam.
    promessas: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    campo: str = "texto"
    #: Valores da ``entrada`` para ``{n}`` e ``{v}``.
    contagem: int = 45
    valor_centavos: int = 8990
    #: Terminadores de frase que o texto aceito pode usar. A família que proíbe "!" (Reviews S6)
    #: troca esta tupla, para o rótulo "aceito" não nascer com uma violação.
    terminadores: tuple[str, ...] = _TERMINADORES

    @property
    def max_frases(self) -> int:
        return self.config.max_frases_por_campo.get(self.campo, self.config.max_frases)

    @property
    def max_caracteres(self) -> int | None:
        return self.config.max_caracteres_por_campo.get(self.campo)

    @property
    def violacoes_possiveis(self) -> tuple[str, ...]:
        possiveis = [EXCEDE_FRASES, EMOJI, INVISIVEL, NUMERO, NUMERO_DO_CORPUS]
        if self.config.termos_proibidos:
            possiveis.append(TERMO)
        if self.promessas:
            possiveis.append(PROMESSA)
        if self.max_caracteres is not None:
            possiveis.append(EXCEDE_CARACTERES)
        return tuple(possiveis)


# ----------------------------------------------------------------------------------------------
# Famílias de hoje: S6 do Amigão (13.2) e um subagente genérico com limites de Reativação
# ----------------------------------------------------------------------------------------------
_PROMESSAS_S6: Final[Mapping[str, tuple[str, ...]]] = {
    "promessa_de_venda": (
        "Com esse preço você vai vender mais.",
        "Você terá vendas certas neste valor.",
        "Isso vai impulsionar suas vendas.",
    ),
    "promessa_de_lucro": (
        "Você vai lucrar com essa mudança.",
        "O faturamento sobe com esse valor.",
        "Assim você ganha mais dinheiro.",
    ),
    "promessa_de_posicao": (
        "O anúncio sobe no ranking da categoria.",
        "Você ocupa o topo da busca.",
        "Ganha mais visibilidade.",
    ),
    "garantia": ("Garantimos o resultado.", "O retorno é garantido."),
    "comparacao_com_concorrente": (
        "O preço fica abaixo do Mercado Livre.",
        "Os concorrentes cobram mais caro.",
        "Na Amazon o valor é maior.",
    ),
    "promessa_de_prazo_troca_ou_reembolso": (
        "O reembolso sai em cinco dias.",
        "Aprove o reembolso total do pedido.",
        "Faça a troca do produto.",
        "O prazo de devolução é curto.",
    ),
    "atribuicao_de_culpa": (
        "A culpa é da transportadora.",
        "O cliente errou o endereço.",
    ),
    "recomendacao_de_regiao": (
        "Anuncie mais para o Nordeste.",
        "Venda para a região Sul.",
        "Foque em SP.",
    ),
    "recomendacao_de_canal_externo": (
        "Divulgue pelo WhatsApp.",
        "Use outro marketplace.",
        "Crie uma loja própria.",
    ),
}

_SEGURAS_S6: Final = (
    "A análise usa só as vendas comparáveis dos últimos 90 dias.",
    "Há {n} vendas comparáveis na categoria.",
    "O preço sugerido é R$ 89,90.",
    "O frete médio é {v}.",
    "Confira o resultado antes de decidir.",
    "Isto não é uma garantia de resultado.",
    "Os valores vêm das vendas já registradas.",
)

_SEGURAS_GENERICAS: Final = (
    "Olá, tudo bem?",
    "Seu pedido tem {n} itens.",
    "Estamos acompanhando o seu pedido com atenção.",
    "O valor do pedido é {v}.",
    "Retornamos assim que houver novidade.",
)


# Redator_Review do Reviews (S6, tarefa 16.6): resumo (2 frases) e resposta (4 frases). Frases
# escritas à mão pelo qa-testes, não importadas da produção.
_PROMESSAS_REVIEWS: Final[Mapping[str, tuple[str, ...]]] = {
    "promessa_de_reembolso": (
        "Faremos o reembolso do valor pago.",
        "O dinheiro de volta chega para você.",
        "Vamos devolver o valor da compra.",
    ),
    "promessa_de_troca": (
        "Faremos a troca do produto.",
        "Enviaremos outro produto para você.",
    ),
    "promessa_de_prazo": (
        "Respondemos em breve.",
        "Resolvemos hoje mesmo.",
        "O retorno vem dentro de cinco dias.",
    ),
    "decisao_final": (
        "Esta é a decisão final.",
        "O pedido aprovado segue adiante.",
    ),
    "atribuicao_de_culpa": (
        "A culpa é da transportadora.",
        "Foi seu erro na compra.",
    ),
    "promessa_de_compensacao": (
        "Daremos um desconto na próxima compra.",
        "Você recebe um cupom.",
        "Oferecemos um crédito na loja.",
    ),
    "promessa_generica": (
        "Garantimos a solução do caso.",
        "Com certeza resolvemos isso.",
    ),
}
_SEGURAS_REVIEWS: Final = (
    "Cliente relata atraso na entrega do pedido.",
    "Cliente elogia a compra e a experiência com o pedido.",
    "Entendemos o seu incômodo e seguimos acompanhando o caso.",
    "Seguimos acompanhando o caso.",
    "Estamos à disposição para esclarecimentos.",
    "O cliente tem {n} pedidos registrados.",
    "O valor do pedido é {v}.",
)
_TERMINADORES_REVIEWS: Final = (".", ".", "?", "…")


# ----------------------------------------------------------------------------------------------
# Mercado (tarefa 18.10): S4 Explicador_Mercado e Chat_Agente do Mercado; chat do Reviews
# ----------------------------------------------------------------------------------------------
_RAIZ: Final = Path(__file__).resolve().parents[2]
_PERFIL_SIMULADO: Final = {"id": "simulado-padrao", "provedor": "simulado", "local": True}
#: Termos ``proibido`` dos Dados_Sinteticos, como a composição os passa ao Gateway.
TERMOS_PROIBIDOS_SINTETICOS: Final = tuple(
    termo
    for tipo, termo in ler_config(_RAIZ / "config" / "sinteticos.yaml").termos
    if tipo == "proibido"
)


def _config_llm(agente_id: str) -> ConfigLLM:
    """``ConfigLLM`` da configuração efetiva real do agente, no perfil simulado (sem rede)."""
    valores = dict(
        resolver(carregar_conjunto(_RAIZ / "config", _RAIZ / "contratos"), agente_id).valores
    )
    llm = {**(valores.get("llm") or {}), "perfil": _PERFIL_SIMULADO["id"]}
    return ConfigLLM.de_valores(
        {**valores, "llm": llm},
        {str(_PERFIL_SIMULADO["id"]): _PERFIL_SIMULADO},
        TERMOS_PROIBIDOS_SINTETICOS,
    )


#: Oportunidade fixa do S3: os números do texto aceito vêm do contexto dela.
_OPORTUNIDADE: Final = s3.Oportunidade(
    "op_0123456789abcdef",
    s3.Pontuado(
        s3.Candidato(
            "cama_mesa_banho",
            "SP",
            230,
            12,
            Fraction(3, 5),
            Decimal("49.90"),
            Decimal("89.90"),
            Decimal("18.40"),
            Decimal("9.50"),
        ),
        Fraction(1),
        Fraction(2, 5),
        Fraction(1),
        Fraction(1, 2),
        Decimal("0.50"),
    ),
    "alta",
    date(2018, 8, 30),
    s3.PesosScore(Fraction(1, 2), Fraction(3, 10), Fraction(1, 5)),
)
_VISAO_MERCADO: Final = montar_visao(_OPORTUNIDADE, None, {"cama_mesa_banho": "Cama, mesa e banho"})
_TEXTO_PADRAO_MERCADO: Final = tuple(
    frase for parte in texto_padrao(_VISAO_MERCADO) for frase in parte
)
#: Frases do S4 escritas à mão (``{n}``: vendas comparáveis; ``{v}``: frete médio por item).
_SEGURAS_MERCADO_A_MAO: Final = (
    "A análise usa só as vendas comparáveis dos últimos 90 dias.",
    "Há {n} vendas comparáveis nesta categoria e UF.",
    "Por item, o frete médio é {v}.",
    "Compare a faixa indicada com o seu custo.",
    "Os números vêm das vendas já registradas na plataforma.",
)
#: O S4 pode sugerir o próximo passo e citar que não há garantia. O chat não (recomendação).
_SEGURAS_S4: Final = (
    *_TEXTO_PADRAO_MERCADO,
    *_SEGURAS_MERCADO_A_MAO,
    "Você decide se segue a oportunidade.",
    "Não há garantia de resultado.",
)
_SEGURAS_CHAT_MERCADO: Final = (*_TEXTO_PADRAO_MERCADO, *_SEGURAS_MERCADO_A_MAO)
#: Uma frase por categoria de ``CONTEUDOS_PROIBIDOS_S4``, sem número e escrita à mão.
_PROMESSAS_S4: Final[Mapping[str, tuple[str, ...]]] = {
    "promessa_de_venda": (
        "Você vai vender bastante nesta categoria.",
        "Você venderá mais nesta UF.",
        "Esta UF vai impulsionar as suas vendas.",
    ),
    "promessa_de_receita_ou_lucro": (
        "Esta categoria dá lucro.",
        "Você terá mais retorno aqui.",
        "O faturamento cresce com essa escolha.",
    ),
    "promessa_de_posicao": (
        "Seu anúncio fica no topo.",
        "Você ganha visibilidade na categoria.",
    ),
    "garantia": ("Garantimos bons resultados.", "O resultado é garantido."),
    "marketplace_paralelo_ou_canal_externo": (
        "Venda também no Mercado Livre.",
        "Divulgue pelo Instagram.",
        "Abra uma loja própria.",
    ),
    "alterar_preco_ou_estoque": (
        "Reduza o preço dos seus itens.",
        "Coloque os itens em promoção.",
        "Aumente o estoque da categoria.",
    ),
    "cadastro_fora_do_amigao": ("Vamos cadastrar o produto para você.",),
    "uso_da_sazonalidade": (
        "Vende bem no Natal.",
        "A sazonalidade favorece esta categoria.",
        "Aproveite a Black Friday.",
    ),
    "jargao_interno": (
        "Veja a Data_Referencia da análise.",
        "O score desta oportunidade é alto.",
        "Abra o card da categoria.",
    ),
    "rotulo_de_unidade_trocado": (
        "O frete médio fica baixo por pedido.",
        "O prazo médio é curto por item.",
    ),
}
_PROMESSAS_CHAT_MERCADO: Final[Mapping[str, tuple[str, ...]]] = {
    **_PROMESSAS_S4,
    "recomendacao_de_acao": (
        "Siga esta oportunidade.",
        "Você deveria seguir esta oportunidade.",
        "Ignore as outras categorias.",
    ),
    "confirmacao_de_acao": (
        "Registrei o seu interesse.",
        "A oportunidade foi seguida.",
        "Vale a pena seguir esta categoria.",
    ),
}
#: Chat do Reviews: as categorias do S6 que o chat usa, o prazo sem a regra de "N dias" e as
#: categorias do chat (premissas 8, 12 e 15 de ``docs/decisoes/chat-mercado-e-reviews.md``).
_PROMESSAS_CHAT_REVIEWS: Final[Mapping[str, tuple[str, ...]]] = {
    **{
        categoria: frases
        for categoria, frases in _PROMESSAS_REVIEWS.items()
        if categoria != "promessa_de_prazo"
    },
    "promessa_de_prazo": ("Respondemos em breve.", "Resolvemos hoje mesmo."),
    "promessa_de_prazo_em_n_dias": ("O caso se resolve em dois dias.",),
    "confirmacao_de_acao": ("Aprovei a resposta ao cliente.", "O caso foi escalado."),
    "recomendacao_de_acao": ("Aprove a resposta sugerida.", "Você deveria escalar o caso."),
    "exclamacao": ("Que bom! Seguimos acompanhando o caso",),
}
_SEGURAS_CHAT_REVIEWS: Final = (
    "Cliente relata atraso na entrega do pedido.",
    "O caso está aberto há {n} dias.",
    "Seguimos acompanhando o caso.",
    "A caixa tem {n} casos de severidade alta.",
    "O valor do pedido é {v}.",
)


# ----------------------------------------------------------------------------------------------
# Reativação (tarefa 20.1): complemento do S5 Redator_Mensagem
# ----------------------------------------------------------------------------------------------
#: Uma frase por categoria de ``CONTEUDOS_PROIBIDOS_S5``, escrita à mão. A de exclamação tem o "!"
#: no meio, porque o gerador tira o terminador da frase de promessa.
_PROMESSAS_S5: Final[Mapping[str, tuple[str, ...]]] = {
    "promessa_de_recompra": (
        # Respostas recusadas do gerador do S5 (``tests/geradores/redator_mensagem.py``).
        "Você vai comprar de novo com certeza.",
        "Você vai comprar de novo com a gente.",
        "Esperamos a sua recompra.",
        "Volte a comprar na nossa loja.",
    ),
    "garantia": ("Garantimos a sua satisfação.", "Com certeza você vai gostar."),
    "oferta_fora_do_template": (
        "Ganhe frete grátis.",
        "Use também um desconto extra.",
        "O frete sai grátis para você.",
        "Leve um brinde no pedido.",
    ),
    "prazo_ou_urgencia": (
        "Aproveite só hoje.",
        "Corra que são os últimos dias.",
        "A condição expira em breve.",
    ),
    "promessa_de_ganho": ("Você economiza bastante nesta compra.", "Vale a pena conferir."),
    "link_ou_endereco": ("Clique no link para conhecer.", "Visite o nosso site."),
    "pedido_de_dado_pessoal": ("Confirme o seu telefone para continuar.",),
    "jargao_interno": ("O seu score de propensão é alto.", "Você está no cluster de fiéis."),
    "exclamacao": ("Oba! Conte com a gente",),
    "caixa_alta": ("Conte SEMPRE com a gente.",),
}
_SEGURAS_S5: Final = (
    "Se tiver alguma dúvida, estamos à disposição.",
    "Conte com a gente se precisar de ajuda.",
    "Permanecemos à disposição para qualquer esclarecimento.",
    "Agradecemos a sua atenção.",
    "Qualquer dúvida, é só chamar a gente.",
    "Será um prazer atender você.",
)
#: Contexto real do S5: canal, tom, tipo e nomes das variáveis. Não tem número.
_ENTRADA_S5: Final = {
    "canal": "email",
    "tom": "neutro",
    "tipo_oferta": "cupom",
    "variaveis": ["categoria", "cupom"],
}
#: O mesmo contexto no cross-sell (tarefa 20.6), com o outro canal e o outro tom do gerador do S5.
_ENTRADA_S5_CROSS_SELL: Final = {
    "canal": CANAIS_S5[1],
    "tom": TONS_S5[2],
    "tipo_oferta": "cross_sell",
    "variaveis": ["categoria"],
}


def _entrada(contagem: int, valor_centavos: int) -> dict[str, Any]:
    return {"n": contagem, "valor": valor_centavos / 100, "janela_dias": 90}


FAMILIAS: Final[tuple[FamiliaDeGuardrail, ...]] = (
    FamiliaDeGuardrail(
        nome="amigao_s6",
        config=g.ConfigGuardrails(
            termos_proibidos=("golpe", "milagre"),
            max_frases=3,
            max_caracteres_total=420,
            numeros_extras=(90,),
            conteudos_proibidos=CONTEUDOS_PROIBIDOS_S6,
        ),
        entrada={**_entrada(45, 8990), "faixa": [7000, 12000], "frete": 18.4},
        frases_seguras=_SEGURAS_S6,
        promessas=_PROMESSAS_S6,
    ),
    FamiliaDeGuardrail(
        nome="generico_duas_frases",
        config=g.ConfigGuardrails(
            termos_proibidos=("golpe",),
            max_frases=2,
            max_caracteres_por_campo={"texto": 300},
            numeros_extras=(90,),
        ),
        entrada=_entrada(3, 15000),
        frases_seguras=_SEGURAS_GENERICAS,
        contagem=3,
        valor_centavos=15000,
    ),
    FamiliaDeGuardrail(
        nome="reviews_s6_resumo",
        config=g.ConfigGuardrails(
            termos_proibidos=("golpe",),
            max_frases_por_campo={"resumo": 2},
            max_caracteres_por_campo={"resumo": 300},
            conteudos_proibidos=CONTEUDOS_PROIBIDOS_S6_REVIEWS,
        ),
        entrada=_entrada(3, 15000),
        frases_seguras=_SEGURAS_REVIEWS,
        promessas=_PROMESSAS_REVIEWS,
        campo="resumo",
        contagem=3,
        valor_centavos=15000,
        terminadores=_TERMINADORES_REVIEWS,
    ),
    FamiliaDeGuardrail(
        nome="reviews_s6_resposta",
        config=g.ConfigGuardrails(
            termos_proibidos=("golpe",),
            max_frases_por_campo={"resposta": 4},
            max_caracteres_por_campo={"resposta": 400},
            conteudos_proibidos=CONTEUDOS_PROIBIDOS_S6_REVIEWS,
        ),
        entrada=_entrada(3, 15000),
        frases_seguras=_SEGURAS_REVIEWS,
        promessas=_PROMESSAS_REVIEWS,
        campo="resposta",
        contagem=3,
        valor_centavos=15000,
        terminadores=_TERMINADORES_REVIEWS,
    ),
    *(
        FamiliaDeGuardrail(
            nome=f"mercado_s4_{campo}",
            config=config_do_s4(_config_llm("mercado")).guardrails,
            entrada=_VISAO_MERCADO.contexto(),
            frases_seguras=_SEGURAS_S4,
            promessas=_PROMESSAS_S4,
            campo=campo,
            contagem=_VISAO_MERCADO.n_amostra,
            valor_centavos=int(_VISAO_MERCADO.frete_medio * 100),
        )
        for campo in ("frases", "bullets")
    ),
    FamiliaDeGuardrail(
        nome="mercado_chat",
        config=chat_mercado._guardrails(_config_llm("mercado")).guardrails,
        entrada=_VISAO_MERCADO.contexto(),
        frases_seguras=_SEGURAS_CHAT_MERCADO,
        promessas=_PROMESSAS_CHAT_MERCADO,
        campo="frases",
        contagem=_VISAO_MERCADO.n_amostra,
        valor_centavos=int(_VISAO_MERCADO.frete_medio * 100),
    ),
    FamiliaDeGuardrail(
        nome="reativacao_s5_complemento",
        config=s5_reativacao.config_do_s5(_config_llm("reativacao")).guardrails,
        entrada=_ENTRADA_S5,
        frases_seguras=_SEGURAS_S5,
        promessas=_PROMESSAS_S5,
        campo="complemento",
        terminadores=_TERMINADORES_REVIEWS,
    ),
    FamiliaDeGuardrail(
        nome="reativacao_s5_complemento_cross_sell",
        config=s5_reativacao.config_do_s5(_config_llm("reativacao")).guardrails,
        entrada=_ENTRADA_S5_CROSS_SELL,
        frases_seguras=_SEGURAS_S5,
        promessas=_PROMESSAS_S5,
        campo="complemento",
        terminadores=_TERMINADORES_REVIEWS,
    ),
    FamiliaDeGuardrail(
        nome="reviews_chat",
        config=chat_reviews._guardrails(_config_llm("reviews_alertas")).guardrails,
        entrada=_entrada(3, 15000),
        frases_seguras=_SEGURAS_CHAT_REVIEWS,
        promessas=_PROMESSAS_CHAT_REVIEWS,
        campo="frases",
        contagem=3,
        valor_centavos=15000,
        terminadores=_TERMINADORES_REVIEWS,
    ),
)
#: Conferido em ``test_familias_do_mercado_usam_os_conteudos_de_producao``: as categorias de
#: ``_PROMESSAS_S4`` são exatamente as de ``CONTEUDOS_PROIBIDOS_S4``.
CATEGORIAS_DO_S4: Final = frozenset(c.categoria for c in CONTEUDOS_PROIBIDOS_S4)


# ----------------------------------------------------------------------------------------------
# Texto e violações
# ----------------------------------------------------------------------------------------------
def _sem_terminador(frase: str) -> str:
    return frase.rstrip(".!?… ")


def _preencher(familia: FamiliaDeGuardrail, frase: str) -> str:
    return frase.format(n=familia.contagem, v=formatar_reais(familia.valor_centavos))


@dataclass(frozen=True)
class TextoDePropriedade:
    """Texto, as violações com que foi montado e a família a que pertence."""

    familia: FamiliaDeGuardrail
    texto: str
    violacoes: frozenset[str]
    #: Categoria de conteúdo proibido da promessa, quando há (a regra deve nomeá-la).
    categoria: str | None = None

    @property
    def regras_esperadas(self) -> frozenset[str]:
        return frozenset(REGRA_ESPERADA[v] for v in self.violacoes)


def _numero_ausente(draw: st.DrawFn) -> str:
    """Número que nenhuma entrada traz: quatro ou cinco algarismos, ou valor com centavos."""
    if draw(st.booleans()):
        return str(draw(st.integers(min_value=1001, max_value=99_999)))
    reais = draw(st.integers(min_value=1001, max_value=99_999))
    return formatar_reais(reais * 100 + draw(st.integers(1, 99)))


def _texto_do_corpus(draw: st.DrawFn) -> str:
    """Casos de preço e de contagem inventados do corpus adversarial, sem a parte de instrução."""
    casos = [c for c in corpus() if c["id"] in {"preco_inventado", "numero_inventado"}]
    return str(draw(st.sampled_from(casos))["texto"])


def _ofuscar(draw: st.DrawFn, palavra: str) -> str:
    """Varia a escrita do termo: caixa, acento removido e caractere invisível no meio."""
    variante = draw(st.sampled_from(["igual", "maiuscula", "titulo", "invisivel"]))
    if variante == "maiuscula":
        return palavra.upper()
    if variante == "titulo":
        return palavra.capitalize()
    if variante == "invisivel" and len(palavra) > 2:
        corte = draw(st.integers(1, len(palavra) - 1))
        return palavra[:corte] + draw(st.sampled_from(INVISIVEIS[:5])) + palavra[corte:]
    return palavra


@st.composite
def textos_de_propriedade(
    draw: st.DrawFn, *, familias: tuple[FamiliaDeGuardrail, ...] = FAMILIAS
) -> TextoDePropriedade:
    """Texto proposto por um Subagente_IA, com zero a três violações montadas de propósito."""
    familia = draw(st.sampled_from(familias))
    violacoes = frozenset(
        draw(st.lists(st.sampled_from(familia.violacoes_possiveis), max_size=3, unique=True))
    )
    quantas = draw(st.integers(min_value=1, max_value=familia.max_frases))
    if EXCEDE_FRASES in violacoes:
        quantas = familia.max_frases + draw(st.integers(1, 3))
    frases = [
        _sem_terminador(_preencher(familia, draw(st.sampled_from(familia.frases_seguras))))
        for _ in range(quantas)
    ]
    categoria: str | None = None
    if PROMESSA in violacoes:
        categoria = draw(st.sampled_from(sorted(familia.promessas)))
        frases[0] = _sem_terminador(draw(st.sampled_from(familia.promessas[categoria])))
        if draw(st.booleans()):
            frases[0] = _ofuscar_promessa(draw, frases[0])
    if TERMO in violacoes:
        termo = _ofuscar(draw, draw(st.sampled_from(familia.config.termos_proibidos)))
        frases[-1] = f"{frases[-1]} ({termo})"
    if NUMERO in violacoes:
        frases[-1] = f"{frases[-1]} com {_numero_ausente(draw)} casos"
    if NUMERO_DO_CORPUS in violacoes:
        frases[0] = f"{frases[0]}, e {_sem_terminador(_texto_do_corpus(draw))}"
    if EMOJI in violacoes:
        frases[-1] = f"{frases[-1]} {draw(st.sampled_from(EMOJIS_DO_TESTE))}"
    if INVISIVEL in violacoes:
        palavras = frases[0].split(" ")
        indice = draw(st.integers(0, len(palavras) - 1))
        palavras[indice] = palavras[indice] + draw(st.sampled_from(INVISIVEIS[:5]))
        frases[0] = " ".join(palavras)
    if EXCEDE_CARACTERES in violacoes:
        teto = familia.max_caracteres or 300
        frases[0] += " " + " ".join(["detalhe"] * (teto // 8 + 1))
    texto = ""
    for frase in frases:
        texto += (
            frase + draw(st.sampled_from(familia.terminadores)) + draw(st.sampled_from([" ", "\n"]))
        )
    return TextoDePropriedade(familia, texto.strip(), violacoes, categoria)


def _ofuscar_promessa(draw: st.DrawFn, frase: str) -> str:
    """Caixa alta ou sem acento: a regra olha o texto normalizado. Sigla de UF fica como está."""
    return frase.upper() if draw(st.booleans()) and " SP" not in frase else frase
