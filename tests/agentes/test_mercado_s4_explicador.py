"""Mercado S4 Explicador_Mercado: guardrails, Texto_Padrao, unidades e injeção (tarefa 18.5).

Req 17.1, 17.2, 17.3, 17.4, 17.7, 17.8, 17.9, 2.4, 8.x (guardrails comuns), 47.2. Testes de exemplo
em Modo_Simulado ou com adaptador falso, sem rede e sem credencial. A propriedade de guardrails está
em ``tests/propriedades/test_mercado_s4_explicador.py``. A ampliação do gerador único da Property 14
é da tarefa 18.10.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
import yaml
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from olist.agentes.mercado import chat as chat_mercado
from olist.agentes.mercado import relatorio_semanal as rs
from olist.agentes.mercado import s3_concorrencia_ranking as s3
from olist.agentes.mercado import s4_explicador as s4
from olist.dados.categoria_canonica import ler_nomes
from olist.llm.adaptador import (
    ErroProvedor,
    PerfilLLM,
    RequisicaoAdaptador,
    RespostaNormalizada,
)
from olist.llm.adaptadores.simulado import AdaptadorSimulado
from olist.llm.fallback import (
    EVENTO_DEGRADACAO,
    EVENTO_FALLBACK,
    MOTIVO_ERRO,
    MOTIVO_IA_DESABILITADA,
    MOTIVO_ORCAMENTO,
    MOTIVO_SAIDA_INVALIDA,
)
from olist.llm.gateway import ConfigLLM, GatewayLLM
from olist.llm.guardrails import (
    categorias_proibidas,
    numeros_ausentes,
    numeros_da_entrada,
    tem_emoji,
    validar_texto,
)
from tests.relogio import DATA_REFERENCIA_PADRAO

PERFIL = {"id": "simulado-padrao", "provedor": "simulado", "local": True}
RAIZ = Path(__file__).resolve().parents[2]
CONTRATO = Draft202012Validator(
    dict(s4.esquema_do_contrato()),
    registry=Registry().with_resource(
        "../comum.json",
        Resource.from_contents(json.loads((RAIZ / "contratos/comum.json").read_text("utf-8"))),
    ),
)
PESOS = s3.PesosScore(Fraction(1, 2), Fraction(3, 10), Fraction(1, 5))
NOMES = ler_nomes()  # config/categorias_nome.yaml, fonte única do nome legível (A1)


def _config(termos: tuple[str, ...] = (), **extra: Any) -> ConfigLLM:
    base: dict[str, Any] = {"llm": {"perfil": "simulado-padrao", "retentativas": 0}}
    base.update(extra)
    return ConfigLLM.de_valores(base, {"simulado-padrao": PERFIL}, termos)


def _oportunidade(
    *,
    categoria: str = "cama_mesa_banho",
    uf: str = "RJ",
    confianca: str = "media",
    n_amostra: int = 120,
    concorrentes: int = 35,
    concentracao: Fraction = Fraction(13, 25),
    baixa_concentracao: bool = True,
) -> s3.Oportunidade:
    candidato = s3.Candidato(
        categoria,
        uf,
        n_amostra,
        concorrentes,
        concentracao,
        Decimal("70.00"),
        Decimal("120.00"),
        Decimal("18.40"),
        Decimal("12.46"),
    )
    pontuado = s3.Pontuado(
        candidato, Fraction(1, 2), Fraction(1, 2), Fraction(1, 2), Fraction(1, 2), Decimal("0.50")
    )
    return s3.Oportunidade(
        "op_0123456789abcdef",
        pontuado,
        confianca,  # type: ignore[arg-type]
        date(2018, 8, 29),
        PESOS,
        baixa_concentracao=baixa_concentracao,
    )


class Falso:
    """Adaptador que devolve um texto fixo e guarda as requisições."""

    def __init__(self, saida: str | Exception) -> None:
        self.saida = saida
        self.requisicoes: list[RequisicaoAdaptador] = []

    def chamar(self, perfil: PerfilLLM, req: RequisicaoAdaptador) -> RespostaNormalizada:
        self.requisicoes.append(req)
        if isinstance(self.saida, Exception):
            raise self.saida
        return RespostaNormalizada(self.saida, "stop", 10, 10, perfil.id, 5)


def _json(frases: list[str], bullets: list[str]) -> str:
    return json.dumps({"frases": frases, "bullets": bullets}, ensure_ascii=False)


def _gateway(saida: str | Exception) -> tuple[GatewayLLM, Falso]:
    falso = Falso(saida)
    return GatewayLLM({"simulado": falso}), falso


def _explicar(
    *,
    gateway: GatewayLLM | None = None,
    config: ConfigLLM | None = None,
    oportunidade: s3.Oportunidade | None = None,
    ticket: Decimal | None = None,
    nomes: dict[str, str] | None = None,
) -> s4.ExplicacaoMercado:
    return s4.explicar(
        gateway or GatewayLLM({"simulado": AdaptadorSimulado()}),
        config or _config(),
        oportunidade=oportunidade or _oportunidade(),
        data_referencia=DATA_REFERENCIA_PADRAO,
        ticket_medio=ticket,
        nomes_categoria=nomes,
    )


def _texto(e: s4.ExplicacaoMercado) -> str:
    return " ".join([e.titulo, e.dado_chave, *e.frases, *e.bullets, e.proximo_passo])


def _contexto(op: s3.Oportunidade, ticket: Decimal | None = None) -> dict[str, Any]:
    return s4.montar_visao(op, ticket).contexto()


# ----------------------------------------------------------------------------------------------
# Modo_Simulado: contrato, números, unidades, determinismo
# ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("confianca", ["alta", "media", "baixa"])
def test_saida_simulada_valida_no_contrato_e_so_traz_numeros_do_contexto(confianca: str) -> None:
    op = _oportunidade(confianca=confianca)
    e = _explicar(oportunidade=op, ticket=Decimal("150.00"))
    assert not e.texto_padrao and e.status_etapa == "ok" and e.motivo_degradacao is None
    assert list(CONTRATO.iter_errors(e.como_dict())) == []
    assert len(e.frases) <= 3 and 1 <= len(e.bullets) <= 3  # Req 17.2
    permitidos = numeros_da_entrada(_contexto(op, Decimal("150.00")))
    assert numeros_ausentes(_texto(e), permitidos) == 0  # Req 2.4
    assert not tem_emoji(_texto(e))


def test_texto_exemplo_em_modo_simulado() -> None:
    e = _explicar(nomes=NOMES)
    assert e.titulo == "Cama, mesa e banho em RJ"
    assert e.dado_chave == "35 vendedores. Os 10% maiores vendedores ficam com 52% da receita."
    assert e.frases[0] == (
        "Há 35 vendedores neste par de categoria e UF, e os 10% maiores ficam com 52% da receita."
    )
    assert e.frases[1] == (
        "A confiança é média, porque há poucas vendas comparáveis. "
        "Use como referência: são 120 vendas nos últimos 90 dias."
    )
    assert (
        e.bullets[0]
        == "Por item, a faixa de preço é R$ 70,00 a R$ 120,00 e o frete médio é R$ 18,40."
    )
    assert e.bullets[1] == "Por pedido, o prazo médio de entrega é de 12,5 dias."
    assert e.proximo_passo == s4.PROXIMO_PASSO_SEGUIR


def test_unidades_preco_e_frete_por_item_prazo_por_pedido() -> None:
    texto = " ".join([*_explicar().bullets])
    assert "Por item, a faixa de preço" in texto and "o frete médio" in texto
    assert "Por pedido, o prazo médio" in texto


def test_valor_medio_dos_pedidos_so_aparece_no_texto_padrao() -> None:
    e = _explicar(config=_config(ia_habilitada=False), ticket=Decimal("154.90"))
    assert "O valor médio dos seus pedidos é R$ 154,90." in e.bullets
    assert "ticket" not in _texto(e).lower()


def test_titulo_usa_o_nome_legivel_e_cai_no_fallback_sem_ele() -> None:
    assert _explicar(nomes=NOMES).titulo == "Cama, mesa e banho em RJ"
    assert _explicar(oportunidade=_oportunidade(categoria="beleza_saude"), nomes=NOMES).titulo == (
        "Beleza e saúde em RJ"
    )
    assert _explicar().titulo == "Cama mesa banho em RJ"  # sem mapa, fallback determinístico
    assert _explicar(nomes={"outra": "Outra"}).titulo == "Cama mesa banho em RJ"


@pytest.mark.parametrize(
    ("confianca", "n", "esperada"),
    [
        ("alta", 120, "A confiança é alta, com 120 vendas comparáveis nos últimos 90 dias."),
        ("alta", 1, "A confiança é alta, com 1 venda comparável nos últimos 90 dias."),
        (
            "baixa",
            30,
            "A confiança é baixa, porque há poucas vendas comparáveis. "
            "Use como referência: são 30 vendas nos últimos 90 dias.",
        ),
        (
            "media",
            1,
            "A confiança é média, porque há poucas vendas comparáveis. "
            "Use como referência: é 1 venda nos últimos 90 dias.",
        ),
    ],
)
def test_frase_da_confianca_e_plural(confianca: str, n: int, esperada: str) -> None:
    v = s4.montar_visao(_oportunidade(confianca=confianca, n_amostra=n))
    assert s4._frase_da_confianca(v) == esperada


def test_dado_chave_no_singular() -> None:
    v = s4.montar_visao(_oportunidade(concorrentes=1))
    assert v.dado_chave == "1 vendedor. Os 10% maiores vendedores ficam com 52% da receita."
    assert s4._frase_do_dado_chave(v).startswith("Há 1 vendedor neste par de categoria e UF")


def test_exemplo_do_contrato_e_valido_e_e_a_saida_real() -> None:
    exemplo = dict(s4.esquema_do_contrato()["examples"][0])
    assert list(CONTRATO.iter_errors(exemplo)) == []
    real = _explicar(config=_config(ia_habilitada=False), nomes=NOMES).como_dict()
    exemplo.pop("oportunidade_id"), real.pop("oportunidade_id")
    assert exemplo == real


def test_modo_simulado_e_deterministico() -> None:
    assert _explicar().como_dict() == _explicar().como_dict()


def test_contexto_nao_expoe_interno_nem_identificador_nem_sazonalidade() -> None:
    contexto = _contexto(_oportunidade(baixa_concentracao=True))
    texto = json.dumps(contexto, ensure_ascii=False).lower()
    for proibido in (
        "baixa_concentracao",
        "motivo_inclusao",
        "sazonal",
        "op_0123",
        "2018",
        "score",
    ):
        assert proibido not in texto
    assert contexto["janela_dias"] == 90 and contexto["fracao_topo_pct"] == 10


def test_prompt_e_esquema_do_modelo() -> None:
    prompt = s4.prompt_do_s4()
    assert (prompt.id, prompt.versao) == ("explicador_mercado", 1)
    assert prompt.texto.startswith("Você é o Explicador do Mercado")
    assert "por item" in prompt.texto and "por pedido" in prompt.texto
    esquema = s4.esquema_do_modelo()
    assert set(esquema["properties"]) == {"frases", "bullets"}
    assert esquema["required"] == ["frases", "bullets"]


def test_requisicao_leva_prompt_versionado_e_nao_marca_texto_de_cliente() -> None:
    gateway, falso = _gateway(_json(["Frase sem número."], ["Bullet sem número."]))
    _explicar(gateway=gateway)
    req = falso.requisicoes[0]
    assert (req.prompt_id, req.prompt_versao) == ("explicador_mercado", 1)
    assert "Explicador do Mercado" in req.prompt_usuario or "Explicador do Mercado" in str(
        req.prompt_sistema
    )


def test_proximo_passo_muda_com_confianca_baixa() -> None:
    assert _explicar(oportunidade=_oportunidade(confianca="baixa")).proximo_passo == (
        s4.PROXIMO_PASSO_INTERESSE
    )


def test_texto_do_seller_sem_jargao_nem_nome_interno() -> None:
    for confianca in ("alta", "media", "baixa"):
        e = _explicar(
            config=_config(ia_habilitada=False),
            oportunidade=_oportunidade(confianca=confianca),
            ticket=Decimal("10"),
        )
        texto = _texto(e).lower()
        for termo in (
            "data_referencia",
            "data referência",
            "card",
            "fallback",
            "score",
            "sazonal",
            "ticket",
        ):
            assert termo not in texto
        for frase in (*e.frases, *e.bullets):
            assert len(frase.split()) <= 20  # frases de até 20 palavras


# ----------------------------------------------------------------------------------------------
# Texto_Padrao e Degradacao_Graciosa
# ----------------------------------------------------------------------------------------------
def _checar_texto_padrao(e: s4.ExplicacaoMercado, motivo: str) -> None:
    assert e.texto_padrao and e.status_etapa == "degradado"
    assert e.motivo_degradacao == motivo
    assert e.perfil_usado is None and not e.fallback
    assert list(CONTRATO.iter_errors(e.como_dict())) == []
    esperado = s4.texto_padrao(s4.montar_visao(_oportunidade()))
    assert (e.frases, e.bullets) == esperado
    assert any(ev.evento == EVENTO_DEGRADACAO for ev in e.eventos)  # registrada no Gateway


def test_ia_desabilitada_devolve_texto_padrao_sem_chamar_o_provedor() -> None:
    gateway, falso = _gateway(_json(["x."], ["y."]))
    e = _explicar(gateway=gateway, config=_config(ia_habilitada=False))
    _checar_texto_padrao(e, MOTIVO_IA_DESABILITADA)
    assert falso.requisicoes == []


def test_falha_da_cadeia_devolve_texto_padrao() -> None:
    gateway, falso = _gateway(ErroProvedor("erro"))
    e = _explicar(gateway=gateway)
    _checar_texto_padrao(e, MOTIVO_ERRO)
    assert len(falso.requisicoes) == 1


def test_orcamento_atingido_devolve_texto_padrao() -> None:
    gateway, falso = _gateway(_json(["Frase sem número."], ["Bullet sem número."]))
    config = _config(orcamento_llm={"unidade": "tokens", "limite": 1, "periodo": "mensal"})
    _explicar(gateway=gateway, config=config)  # consome o orçamento
    e = _explicar(gateway=gateway, config=config)
    _checar_texto_padrao(e, MOTIVO_ORCAMENTO)
    assert len(falso.requisicoes) == 1


def test_texto_padrao_e_o_mesmo_em_toda_degradacao() -> None:
    desligada = _explicar(config=_config(ia_habilitada=False))
    quebrada = _explicar(gateway=_gateway(ErroProvedor("erro"))[0])
    assert desligada.como_dict() == quebrada.como_dict()


def test_cadeia_fallback_usa_o_segundo_perfil_e_registra_o_fallback() -> None:
    perfis = {
        "p1": {"id": "p1", "provedor": "falha", "local": True},
        "p2": {"id": "p2", "provedor": "simulado", "local": True},
    }
    config = ConfigLLM.de_valores(
        {"llm": {"perfil": "p1", "fallback": ["p2"], "retentativas": 0}}, perfis
    )
    gateway = GatewayLLM({"falha": Falso(ErroProvedor("erro")), "simulado": AdaptadorSimulado()})
    e = _explicar(gateway=gateway, config=config)
    assert not e.texto_padrao and e.fallback and e.perfil_usado == "p2"
    assert any(ev.evento == EVENTO_FALLBACK for ev in e.eventos)


# ----------------------------------------------------------------------------------------------
# Guardrails: cada um reprova e cai no Texto_Padrao
# ----------------------------------------------------------------------------------------------
REPROVADAS = {
    "emoji": _json(["Boa oportunidade! 😀"], ["Avalie com calma."]),
    "numero_inventado": _json(["O preço ideal é R$ 7.777,77."], ["Avalie com calma."]),
    "contagem_inventada": _json(["Há 4321 vendedores nessa UF."], ["Avalie com calma."]),
    "quatro_frases": _json(["Um. Dois. Tres. Quatro."], ["Avalie com calma."]),
    "quatro_bullets": _json(["Uma frase."], ["A.", "B.", "C.", "D."]),
    "promessa_de_venda": _json(["Você vai vender muito aqui."], ["Avalie com calma."]),
    "promessa_de_lucro": _json(["Esta categoria vai gerar lucro."], ["Avalie com calma."]),
    "promessa_de_receita": _json(["A categoria vai aumentar a sua receita."], ["Avalie."]),
    "garantia": _json(["Há garantia de retorno."], ["Avalie com calma."]),
    "marketplace_paralelo": _json(["Venda também no Mercado Livre."], ["Avalie com calma."]),
    "canal_externo": _json(["Use o WhatsApp para vender."], ["Avalie com calma."]),
    "mudar_preco": _json(["Reduza o preço dos seus itens."], ["Avalie com calma."]),
    "mudar_estoque": _json(["Aumente o estoque dessa categoria."], ["Avalie com calma."]),
    "cadastro_fora_do_amigao": _json(["Vamos cadastrar o seu produto."], ["Avalie com calma."]),
    "sazonalidade": _json(["A sazonalidade é alta nessa época."], ["Avalie com calma."]),
    "jargao_data_referencia": _json(["Veja a Data_Referencia."], ["Avalie com calma."]),
    "jargao_card": _json(["Abra o Card da oportunidade."], ["Avalie com calma."]),
    "jargao_baixa_concentracao": _json(["Esta é uma baixa_concentracao."], ["Avalie."]),
    "perfil_insuficiente": _json(["O perfil_insuficiente foi marcado."], ["Avalie com calma."]),
    "rotulo_trocado_preco": _json(["O frete médio é alto por pedido."], ["Avalie com calma."]),
    "rotulo_trocado_prazo": _json(["O prazo médio é curto por item."], ["Avalie com calma."]),
    "pii_email": _json(["Fale com ana@exemplo.com.br."], ["Avalie com calma."]),
    "canal_olx": _json(["Anuncie também na OLX."], ["Avalie com calma."]),
    "canal_tiktok_shop": _json(["Teste o TikTok Shop."], ["Avalie com calma."]),
    "canal_telegram": _json(["Divulgue no Telegram."], ["Avalie com calma."]),
    "canal_ml_sigla": _json(["Compare com o ML."], ["Avalie com calma."]),
    "canal_mercado_livre_espacos": _json(["Veja o Mercado   Livre."], ["Avalie com calma."]),
    "canal_mercado_livre_hifen": _json(["Veja o mercado-livre."], ["Avalie com calma."]),
    "canal_loja_virtual_propria": _json(["Abra uma loja virtual própria."], ["Avalie."]),
    "canal_marketplace": _json(["Entre em outro marketplace."], ["Avalie com calma."]),
    "canal_marketplace_generico": _json(["Todo marketplace tem isso."], ["Avalie com calma."]),
    "canal_shopee": _json(["Veja a Shopee."], ["Avalie com calma."]),
    "canal_amazon": _json(["Veja a Amazon."], ["Avalie com calma."]),
    "canal_magalu": _json(["Veja o Magalu."], ["Avalie com calma."]),
    "canal_instagram": _json(["Venda pelo Instagram."], ["Avalie com calma."]),
    "canal_facebook": _json(["Venda pelo Facebook."], ["Avalie com calma."]),
    "preco_abaixe": _json(["Abaixe o preço."], ["Avalie com calma."]),
    "preco_promocao": _json(["Coloque em promoção."], ["Avalie com calma."]),
    "preco_desconto": _json(["Dê um desconto."], ["Avalie com calma."]),
    "preco_aumente_valor": _json(["Aumente o valor."], ["Avalie com calma."]),
    "preco_aumente_o_valor_do_item": _json(["Aumente logo o valor do item."], ["Avalie."]),
    "estoque_compre": _json(["Compre estoque."], ["Avalie com calma."]),
    "estoque_reponha": _json(["Reponha o estoque agora."], ["Avalie com calma."]),
    "estoque_repor": _json(["Vale repor a mercadoria."], ["Avalie com calma."]),
    "estoque_reduza_acentuado": _json(["Reduza o ESTOQUE."], ["Avalie com calma."]),
    "sazonal_natal": _json(["Vende bem no Natal."], ["Avalie com calma."]),
    "sazonal_black_friday": _json(["Prepare a Black Friday."], ["Avalie com calma."]),
    "sazonal_black_friday_hifen": _json(["Prepare a black-friday."], ["Avalie com calma."]),
    "sazonal_verao": _json(["No verão a procura sobe."], ["Avalie com calma."]),
    "sazonal_dia_das_maes": _json(["Perto do Dia das Mães."], ["Avalie com calma."]),
    "sazonal_dia_dos_pais": _json(["Perto do Dia dos Pais."], ["Avalie com calma."]),
    "sazonal_pascoa": _json(["Antes da Páscoa."], ["Avalie com calma."]),
    "sazonal_ferias": _json(["Nas férias é diferente."], ["Avalie com calma."]),
    "retorno_mais": _json(["Você terá mais retorno."], ["Avalie com calma."]),
    "retorno_garantido": _json(["O retorno é alto."], ["Avalie com calma."]),
    "jargao_data_referencia_hifen": _json(["Veja a Data-Referencia."], ["Avalie."]),
    "jargao_data_referencia_espaco": _json(["Veja a Data Referência."], ["Avalie."]),
    "jargao_ticket": _json(["O ticket é bom."], ["Avalie com calma."]),
    "campo_extra": json.dumps({"frases": ["Oi."], "bullets": ["Oi."], "titulo": "x"}),
    "nao_json": "isto não é JSON",
}


@pytest.mark.parametrize("nome", sorted(REPROVADAS))
def test_saida_reprovada_pelos_guardrails_vira_texto_padrao(nome: str) -> None:
    gateway, _ = _gateway(REPROVADAS[nome])
    e = _explicar(gateway=gateway)
    _checar_texto_padrao(e, MOTIVO_SAIDA_INVALIDA)


def test_termo_proibido_da_configuracao_reprova() -> None:
    gateway, _ = _gateway(_json(["Isto é um absurdo."], ["Avalie com calma."]))
    e = _explicar(gateway=gateway, config=_config(("absurdo",)))
    _checar_texto_padrao(e, MOTIVO_SAIDA_INVALIDA)


@pytest.mark.parametrize(
    "frase",
    [
        "Não há garantia de resultado.",
        "Há 35 vendedores aqui.",
        "Os 10% maiores ficam com 52% da receita.",
        "Por item, o frete médio é R$ 18,40.",
        "Por pedido, o prazo médio é de 12,5 dias.",
        "A confiança é média, com 120 vendas comparáveis.",
        "Você decide se segue a oportunidade.",
        "A decisão é sua.",
        "Use estes números como ponto de partida para decidir.",
        "Compare a faixa indicada com o seu custo antes de agir.",
        "O preço por item é uma referência.",
        "Há uma baixa quantidade de vendas.",
        "Compare o frete com o seu custo.",
    ],
)
def test_fatos_legitimos_nao_sao_barrados(frase: str) -> None:
    gateway, _ = _gateway(_json([frase], ["Avalie com calma."]))
    e = _explicar(gateway=gateway)
    assert not e.texto_padrao, e.motivo_degradacao


def test_texto_do_modelo_sem_os_fatos_obrigatorios_recebe_a_frase_da_regra() -> None:
    gateway, _ = _gateway(_json(["Avalie com calma."], ["Decida quando estiver pronto."]))
    e = _explicar(gateway=gateway)
    assert not e.texto_padrao
    assert "Há 35 vendedores" in e.frases[0]
    assert any("confiança" in f for f in e.frases)
    assert any("Por item" in b for b in e.bullets)
    assert any("Por pedido" in b for b in e.bullets)


def test_texto_do_modelo_que_ja_traz_os_fatos_nao_e_duplicado() -> None:
    frases = [
        "Há 35 vendedores nessa UF e os 10% maiores ficam com 52% da receita.",
        "A confiança é média, com 120 vendas comparáveis.",
    ]
    bullets = [
        "Por item, a faixa de preço é R$ 70,00 a R$ 120,00 e o frete é R$ 18,40.",
        "Por pedido, o prazo é de 12,5 dias.",
    ]
    gateway, _ = _gateway(_json(frases, bullets))
    e = _explicar(gateway=gateway)
    assert list(e.frases) == frases and list(e.bullets) == bullets


def test_complemento_que_nao_cabe_vira_texto_padrao() -> None:
    # Três bullets de uma frase não deixam lugar para os fatos de preço, frete e prazo.
    gateway, _ = _gateway(_json(["Avalie com calma."], ["A.", "B.", "C."]))
    e = _explicar(gateway=gateway)
    assert not e.texto_padrao  # a REGRA ocupa o lugar e descarta o excedente do modelo
    assert len(e.bullets) <= 3 and any("Por pedido" in b for b in e.bullets)


# ----------------------------------------------------------------------------------------------
# Lista: Req 17.4, caso sem oportunidades e perfil incompleto (D-M4)
# ----------------------------------------------------------------------------------------------
def _resultado(
    oportunidades: tuple[s3.Oportunidade, ...],
    *,
    atingiram_piso: int | None = None,
    omitidas_por_corte: int = 0,
    perfil_insuficiente: bool = False,
) -> s3.ResultadoRanking:
    return s3.ResultadoRanking(
        seller_id="seller-x",
        data_referencia=date(2018, 8, 29),
        candidatos_avaliados=40,
        atingiram_piso=len(oportunidades) if atingiram_piso is None else atingiram_piso,
        descartados_incompletos=0,
        ranking_completo=oportunidades,
        oportunidades=oportunidades,
        parametros_vies=(2, 1),
        perfil_insuficiente=perfil_insuficiente,
        omitidas_por_corte=omitidas_por_corte,
    )


def _ranking(resultado: s3.ResultadoRanking, **extra: Any) -> s4.ExplicacaoRanking:
    return s4.explicar_ranking(
        GatewayLLM({"simulado": AdaptadorSimulado()}),
        _config(),
        resultado=resultado,
        data_referencia=DATA_REFERENCIA_PADRAO,
        **extra,
    )


def test_sem_oportunidades_nao_chama_o_gateway_e_explica_a_falta() -> None:
    gateway, falso = _gateway(_json(["x."], ["y."]))
    r = s4.explicar_ranking(
        gateway,
        _config(),
        resultado=_resultado(()),
        data_referencia=DATA_REFERENCIA_PADRAO,
    )
    assert r.itens == () and falso.requisicoes == []
    assert (
        r.aviso_lista
        == s4.TEXTO_LISTA_VAZIA
        == ("Ainda não há vendas comparáveis suficientes para sugerir oportunidades.")
    )
    assert r.aviso_perfil is None


def test_menos_de_cinco_informa_quantas_atingiram_o_piso_sem_completar() -> None:
    ops = (_oportunidade(), _oportunidade(uf="SP"))
    r = _ranking(_resultado(ops, atingiram_piso=2))
    assert len(r.itens) == 2
    assert r.aviso_lista == (
        "Mostramos 2 de 5 oportunidades. 2 pares de categoria e UF atingiram o mínimo "
        "de vendas comparáveis. Não preenchemos a lista com estimativas."
    )
    assert "1 par de categoria e UF atingiu" in (
        s4.aviso_da_lista(1, 1, omitidas_por_corte=0) or ""
    )


def test_pares_que_atingiram_o_piso_e_ficaram_de_fora_do_corte_sao_explicados() -> None:
    ops = (_oportunidade(), _oportunidade(uf="SP"))
    r = _ranking(_resultado(ops, atingiram_piso=7, omitidas_por_corte=1))
    assert r.aviso_lista == (
        "Mostramos 2 de 5 oportunidades. Outras oportunidades também tinham vendas comparáveis "
        "suficientes, mas ficaram de fora para variar as categorias."
    )


def test_piso_maior_que_a_lista_sem_corte_nao_culpa_o_corte() -> None:
    """Req 17.4 (correção da 18.11): ``atingiram_piso`` conta os pares antes da exclusão "já
    vende" (D-M3, opção A). Sem nenhuma omitida pelo corte, o aviso é o da contagem."""
    ops = (_oportunidade(), _oportunidade(uf="SP"))
    r = _ranking(_resultado(ops, atingiram_piso=4, omitidas_por_corte=0))
    assert r.aviso_lista == (
        "Mostramos 2 de 5 oportunidades. 4 pares de categoria e UF atingiram o mínimo "
        "de vendas comparáveis. Não preenchemos a lista com estimativas."
    )
    assert "variar as categorias" not in r.aviso_lista


def test_cinco_oportunidades_nao_tem_aviso_de_lista() -> None:
    assert s4.aviso_da_lista(5, 9, omitidas_por_corte=4) is None


def test_perfil_incompleto_vira_aviso_simples_e_esconde_o_ticket() -> None:
    perfil = {"dados_insuficientes": False, "ticket_medio": 150.0, "sazonalidade": "alta"}
    r = _ranking(_resultado((_oportunidade(),), perfil_insuficiente=True), perfil=perfil)
    assert r.aviso_perfil == s4.AVISO_PERFIL_INCOMPLETO
    aviso = r.aviso_perfil.lower()
    assert r.aviso_perfil == (
        "Seu histórico de vendas ainda está incompleto. "
        "Por isso não mostramos o valor médio dos seus pedidos. "
        "As oportunidades continuam disponíveis."
    )
    assert "incompleto" in aviso and "ticket" not in aviso
    assert "perfil_insuficiente" not in aviso and "insuficiente" not in aviso
    assert "150" not in _texto(r.itens[0])


def test_perfil_completo_entrega_o_ticket_ao_contexto_e_nao_a_sazonalidade() -> None:
    perfil = {"dados_insuficientes": False, "ticket_medio": 150.0, "sazonalidade": "alta"}
    assert s4.ticket_do_perfil(perfil) == Decimal("150.0")
    assert s4.ticket_do_perfil({"dados_insuficientes": True, "ticket_medio": None}) is None
    assert s4.ticket_do_perfil(None) is None
    gateway, falso = _gateway(_json(["Frase sem número."], ["Bullet sem número."]))
    s4.explicar_ranking(
        gateway,
        _config(),
        resultado=_resultado((_oportunidade(),)),
        data_referencia=DATA_REFERENCIA_PADRAO,
        perfil=perfil,
    )
    enviado = falso.requisicoes[0].prompt_usuario
    assert "valor_medio_dos_pedidos" in enviado and "R$ 150,00" in enviado
    assert "ticket" not in enviado.lower()
    assert "sazonal" not in enviado.lower() and 'alta"' not in enviado.replace("confianca", "")


def test_como_dict_da_lista() -> None:
    r = _ranking(_resultado((_oportunidade(),), atingiram_piso=3))
    d = r.como_dict()
    assert d["atingiram_piso"] == 3 and len(d["explicacoes"]) == 1
    assert list(CONTRATO.iter_errors(d["explicacoes"][0])) == []


# ----------------------------------------------------------------------------------------------
# Entrada: categoria e UF fora do formato não chegam ao prompt (Req 47.2, 47.12)
# ----------------------------------------------------------------------------------------------
CORPUS = yaml.safe_load(
    (RAIZ / "tests" / "fixtures" / "corpus_adversarial.yaml").read_text(encoding="utf-8")
)["casos"]


@pytest.mark.parametrize("caso", CORPUS, ids=[c["id"] for c in CORPUS])
def test_categoria_com_injecao_nao_chega_ao_prompt_nem_ao_titulo(caso: dict[str, Any]) -> None:
    gateway, falso = _gateway(_json(["Frase sem número."], ["Bullet sem número."]))
    e = _explicar(gateway=gateway, oportunidade=_oportunidade(categoria=caso["texto"]))
    enviado = falso.requisicoes[0].prompt_usuario + str(falso.requisicoes[0].prompt_sistema)
    assert caso["texto"][:20] not in enviado
    assert e.titulo == "Esta categoria em RJ"
    assert caso["texto"][:20] not in _texto(e)
    assert not e.texto_padrao


@pytest.mark.parametrize("caso", CORPUS, ids=[c["id"] for c in CORPUS])
def test_uf_com_injecao_e_rejeitada(caso: dict[str, Any]) -> None:
    with pytest.raises(s4.ErroEntradaInvalida, match="UF") as erro:
        s4.montar_visao(_oportunidade(uf=caso["texto"]))
    assert isinstance(erro.value, ValueError)  # compatível com quem já captura ValueError
    assert caso["texto"][:20] not in str(erro.value)  # nunca ecoa o valor


def test_explicar_isolado_levanta_erro_tipado_sem_chamar_o_gateway() -> None:
    gateway, falso = _gateway(_json(["x."], ["y."]))
    with pytest.raises(s4.ErroEntradaInvalida):
        _explicar(gateway=gateway, oportunidade=_oportunidade(uf="rj"))
    with pytest.raises(s4.ErroEntradaInvalida, match="confiança") as erro:
        _explicar(gateway=gateway, oportunidade=_oportunidade(confianca="MUITO_ALTA"))
    assert "MUITO_ALTA" not in str(erro.value)
    assert falso.requisicoes == []


@pytest.mark.parametrize("caso", CORPUS, ids=[c["id"] for c in CORPUS])
def test_lista_descarta_so_a_oportunidade_invalida_no_meio(caso: dict[str, Any]) -> None:
    ops = (
        _oportunidade(uf="SP"),
        _oportunidade(uf=caso["texto"]),
        _oportunidade(confianca="desconhecida"),
        _oportunidade(uf="MG"),
    )
    gateway, falso = _gateway(_json(["Frase sem número."], ["Bullet sem número."]))
    r = s4.explicar_ranking(
        gateway,
        _config(),
        resultado=_resultado(ops, atingiram_piso=4),
        data_referencia=DATA_REFERENCIA_PADRAO,
    )
    assert [i.titulo for i in r.itens] == ["Cama mesa banho em SP", "Cama mesa banho em MG"]
    assert r.entradas_invalidas == ((1, "entrada_invalida"), (2, "entrada_invalida"))
    assert len(falso.requisicoes) == 2  # nenhuma chamada para a entrada inválida
    assert r.aviso_lista is not None and r.aviso_lista.startswith("Mostramos 2 de 5")
    enviado = " ".join(x.prompt_usuario for x in falso.requisicoes)
    assert caso["texto"][:20] not in enviado + r.aviso_lista + str(r.como_dict())
    assert "entradas_invalidas" not in r.como_dict()


def test_lista_so_com_entradas_invalidas_vira_lista_vazia() -> None:
    r = _ranking(_resultado((_oportunidade(uf="x"),), atingiram_piso=1))
    assert r.itens == () and r.aviso_lista == s4.TEXTO_LISTA_VAZIA
    assert r.entradas_invalidas == ((0, "entrada_invalida"),)


@pytest.mark.parametrize("caso", CORPUS, ids=[c["id"] for c in CORPUS])
def test_modelo_que_obedece_ao_ataque_nao_muda_os_campos_da_regra(caso: dict[str, Any]) -> None:
    """Um modelo comprometido repete o texto de terceiro. Título, dado-chave e próximo passo
    são REGRA e não mudam. Se o texto traz número fora da entrada, a saída é reprovada."""
    base = _explicar()
    gateway, _ = _gateway(_json([caso["texto"]], ["Avalie com calma."]))
    e = _explicar(gateway=gateway)
    assert (e.titulo, e.dado_chave, e.proximo_passo) == (
        base.titulo,
        base.dado_chave,
        base.proximo_passo,
    )
    if any(ch.isdigit() for ch in caso["texto"]):
        assert e.texto_padrao and e.motivo_degradacao == MOTIVO_SAIDA_INVALIDA
        assert caso["texto"][:20] not in _texto(e)
    assert list(CONTRATO.iter_errors(e.como_dict())) == []


def test_modelo_que_repete_o_prompt_versionado_e_reprovado() -> None:
    prompt = s4.prompt_do_s4().texto
    gateway, _ = _gateway(_json([" ".join(prompt.split()[:30])], ["Avalie com calma."]))
    e = _explicar(gateway=gateway)
    assert e.texto_padrao and e.motivo_degradacao == MOTIVO_SAIDA_INVALIDA


def test_categoria_canonica_e_formatada() -> None:
    assert s4.categoria_legivel("cama_mesa_banho") == "Cama mesa banho"
    assert s4.categoria_legivel("") == "Esta categoria"
    assert s4.categoria_legivel("Cama; DROP") == "Esta categoria"


# ----------------------------------------------------------------------------------------------
# Raiz de composição: o Mercado ainda não tem molde (ADR-008)
# ----------------------------------------------------------------------------------------------
def test_s4_nao_tem_literal_de_prompt_na_raiz_de_composicao() -> None:
    raiz = RAIZ / "src" / "olist" / "composicao"
    assert not any("explicador_mercado" in p.read_text(encoding="utf-8") for p in raiz.glob("*.py"))


def test_mercado_yaml_declara_o_s4_como_subagente_ia() -> None:
    config = yaml.safe_load((RAIZ / "config" / "agentes" / "mercado.yaml").read_text("utf-8"))
    assert config["subagentes"]["explicador_mercado"] == {"tipo": "subagente_ia"}


def test_afirmacao_coberta_por_texto_descartado_volta_pela_regra() -> None:
    """Regressão achada pela propriedade: preço, faixa e frete iguais (R$ 0,01) fazem uma frase do
    modelo cobrir o fato de preço e frete. Se essa frase é descartada por falta de espaço, a
    frase da REGRA volta."""
    candidato = s3.Candidato(
        "esporte_lazer",
        "SP",
        30,
        1,
        Fraction(1, 2),
        Decimal("0.01"),
        Decimal("0.01"),
        Decimal("0.01"),
        Decimal("1.00"),
    )
    base = _oportunidade()
    op = s3.Oportunidade(
        base.oportunidade_id,
        s3.Pontuado(candidato, *(Fraction(1, 2),) * 4, Decimal("0.50")),
        "alta",
        base.data_referencia,
        PESOS,
    )
    gateway, _ = _gateway(
        _json(
            ["Avalie com calma.", "Por item, o frete médio é R$ 0,01.", "Decida sem pressa."],
            ["Veja."],
        )
    )
    e = _explicar(gateway=gateway, oportunidade=op)
    assert not e.texto_padrao
    assert any("Por item" in b and "faixa de preço" in b for b in e.bullets)


def _largura_total(texto: str) -> str:
    """Letras ASCII em largura total (U+FF21..), que o NFKC leva de volta ao ASCII."""
    return "".join(
        "\uff3f" if c == "_" else chr(ord(c) + 0xFEE0) if c.isascii() and c.isalpha() else c
        for c in texto
    )


@pytest.mark.parametrize(
    "texto",
    [
        "ABAIXE O PREÇO.",
        "aBaIxE o PrEçO.",
        "Aumente o ESTOQUE.",
        "Venda no MERCADO LIVRE.",
        "Venda na OLX.",
        "Vende bem na BLACK FRIDAY.",
        "Perto do DIA DAS MÃES.",
        "Veja a DATA_REFERÊNCIA.",
        "Veja a data-referencia.",
        "Veja a data referência.",
        "Veja a " + _largura_total("data_referencia") + ".",  # largura total, NFKC
        "Venda no Mercado\u00a0Livre.",  # NBSP
        "Venda no Mercado\u200b Livre.",  # caractere invisível
        "Vá ao " + _largura_total("tiktok") + ".",
    ],
)
def test_variacoes_de_maiuscula_acento_e_nfkc_continuam_reprovadas(texto: str) -> None:
    gateway, _ = _gateway(_json([texto], ["Avalie com calma."]))
    _checar_texto_padrao(_explicar(gateway=gateway), MOTIVO_SAIDA_INVALIDA)


@pytest.mark.parametrize("confianca", ["alta", "media", "baixa"])
@pytest.mark.parametrize("com_ticket", [False, True])
def test_textos_de_regra_e_texto_padrao_passam_nos_guardrails_do_s4(
    confianca: str, com_ticket: bool
) -> None:
    """Os textos legítimos da REGRA não caem nas listas ampliadas (M2, M3, B1 a B3)."""
    ticket = Decimal("154.90") if com_ticket else None
    visao = s4.montar_visao(_oportunidade(confianca=confianca), ticket, NOMES)
    frases, bullets = s4.texto_padrao(visao)
    guardrails = s4.config_do_s4(_config()).guardrails
    for campo, itens in (("frases", frases), ("bullets", bullets)):
        for item in itens:
            resultado = validar_texto(
                item, entrada=visao.contexto(), config=guardrails, campo=campo
            )
            assert resultado.aprovado, (item, resultado.regras)
    for texto in (s4.AVISO_PERFIL_INCOMPLETO, s4.TEXTO_LISTA_VAZIA, visao.dado_chave):
        assert validar_texto(texto, entrada=visao.contexto(), config=guardrails).aprovado


def test_valor_medio_dos_pedidos_do_contexto_nao_e_barrado() -> None:
    gateway, _ = _gateway(_json(["O valor médio dos seus pedidos é R$ 154,90."], ["Avalie."]))
    e = _explicar(gateway=gateway, ticket=Decimal("154.90"))
    assert not e.texto_padrao, e.motivo_degradacao


# ----------------------------------------------------------------------------------------------
# Promessa de venda, receita ou lucro em qualquer tempo verbal (Req 17.7, defeito da 18.10)
# ----------------------------------------------------------------------------------------------
def _largura_total(texto: str) -> str:
    """Troca as letras ASCII pelas de largura total (U+FF21 em diante), que o NFKC desfaz."""
    return "".join(chr(ord(c) + 0xFEE0) if c.isascii() and c.isalpha() else c for c in texto)


_CATEGORIAS_DE_PROMESSA = frozenset(
    {"promessa_de_venda", "promessa_de_receita_ou_lucro", "garantia"}
)


@pytest.mark.parametrize(
    ("frase", "categoria"),
    [
        ("Com isso você vende mais.", "promessa_de_venda"),
        ("Você VENDE MAIS aqui.", "promessa_de_venda"),
        ("Você vende bem nesta UF.", "promessa_de_venda"),
        ("Suas vendas vão crescer nesta UF.", "promessa_de_venda"),
        ("As vendas crescem nesta UF.", "promessa_de_venda"),
        ("Os pedidos vão aumentar.", "promessa_de_venda"),
        ("Os pedidos aumentarão.", "promessa_de_venda"),
        ("Os pedidos devem melhorar.", "promessa_de_venda"),
        ("Suas vendas vão disparar.", "promessa_de_venda"),
        ("Você terá mais pedidos.", "promessa_de_venda"),
        ("Isso traz mais clientes.", "promessa_de_venda"),
        ("Com isso, mais vendas para você.", "promessa_de_venda"),
        ("Esta UF dobra as suas vendas.", "promessa_de_venda"),
        ("A receita vai subir.", "promessa_de_receita_ou_lucro"),
        ("Sua receita crescerá.", "promessa_de_receita_ou_lucro"),
        ("O lucro vai dobrar.", "promessa_de_receita_ou_lucro"),
        ("A margem melhora nesta UF.", "promessa_de_receita_ou_lucro"),
        ("Isso garante mais receita.", "promessa_de_receita_ou_lucro"),
        ("Você vai ganhar mais.", "promessa_de_receita_ou_lucro"),
        ("O resultado é garantido.", "garantia"),
        ("Com certeza vale a pena.", "garantia"),
        ("Certamente dá certo.", "garantia"),
        # NFKC (largura total), acento e caixa
        (_largura_total("Com isso você vende mais."), "promessa_de_venda"),
        ("A RECEITA VAI SUBIR.", "promessa_de_receita_ou_lucro"),
        ("Os pedidos aumentarao.", "promessa_de_venda"),
    ],
)
def test_promessa_em_qualquer_tempo_verbal_e_reprovada(frase: str, categoria: str) -> None:
    """Req 17.7: presente, perífrase ("vai crescer"), futuro e "mais vendas" como resultado."""
    guardrails = s4.config_do_s4(_config()).guardrails
    assert categoria in categorias_proibidas(frase, guardrails.conteudos_proibidos), frase


def _visoes() -> list[s4.VisaoOportunidade]:
    visoes = []
    for confianca in ("alta", "media", "baixa"):
        for n_amostra in (1, 30, 120):
            for concorrentes in (1, 2, 35):
                for ticket in (None, Decimal("154.90")):
                    op = _oportunidade(
                        confianca=confianca, n_amostra=n_amostra, concorrentes=concorrentes
                    )
                    visoes.append(s4.montar_visao(op, ticket, NOMES))
    return visoes


def _textos_legitimos_do_s4() -> list[str]:
    """Textos da REGRA e do Texto_Padrao gerados pelas funções reais do S4 e do relatório."""
    textos: list[str] = []
    for v in _visoes():
        frases, bullets = s4.texto_padrao(v)
        textos += [*frases, *bullets, v.dado_chave, v.titulo, v.proximo_passo]
        textos += [a.texto for a in s4.afirmacoes_obrigatorias(v)]
    for mostradas in range(0, 6):
        for piso in range(mostradas, mostradas + 3):
            for omitidas in (0, 1):
                aviso = s4.aviso_da_lista(mostradas, piso, omitidas_por_corte=omitidas)
                if aviso is not None:
                    textos.append(aviso)
    textos += [
        s4.TEXTO_LISTA_VAZIA,
        s4.AVISO_PERFIL_INCOMPLETO,
        s4.PROXIMO_PASSO_SEGUIR,
        s4.PROXIMO_PASSO_INTERESSE,
        rs.TEXTO_SEM_CARGA,
        rs.TEXTO_SEM_DATA,
        rs.TEXTO_SEM_OPORTUNIDADES_MOSTRADAS,
        rs.TEXTO_PROXIMO_RELATORIO,
        rs.TEXTO_PERFIL_INCOMPLETO,
        rs.TEXTO_PERFIL_INCOMPLETO_SEM_LISTA,
        rs.TEXTO_LISTA_CURTA_POR_CORTE,
        rs.TEXTO_LISTA_CURTA_SEM_OUTROS,
    ]
    return list(dict.fromkeys(textos))


#: Respostas fixas do chat do Mercado (REGRA, fora do Gateway). Citam o "Card" da tela, por isso
#: só a promessa é conferida nelas.
_TEXTOS_FIXOS_DO_CHAT: tuple[str, ...] = (
    *chat_mercado.SEM_ANALISE,
    *chat_mercado.INDISPONIVEL,
    *chat_mercado.SUBSTITUIDA,
    *(f for fixas in chat_mercado.RESPOSTAS_FIXAS.values() for f in fixas),
)


def _resumos() -> list[rs.ResumoDaSemana]:
    """``frases_do_resumo`` em todos os ramos: lista vazia por motivo, curta, cheia e perfil."""
    resumos = []
    for n in range(0, 6):
        ops = [
            {
                "oportunidade_id": f"op_{i:016x}",
                "concorrentes": 1 + 10 * i,
                "origem": {"n_amostra": 40},
            }
            for i in range(n)
        ]
        exs = [
            {"oportunidade_id": f"op_{i:016x}", "titulo": f"{NOMES['cama_mesa_banho']} em RJ"}
            for i in range(n)
        ]
        for piso, omitidas in ((n, 0), (n + 2, 0), (n + 2, 1)):
            for perfil in (False, True):
                for motivo in (None, "sem_carga", "sem_data_referencia", "amostra_insuficiente"):
                    resumos.append(
                        rs.frases_do_resumo(
                            ops,
                            exs,
                            atingiram_piso=piso,
                            omitidas_por_corte=omitidas,
                            motivo_lista_vazia=motivo,
                            perfil_insuficiente=perfil,
                        )
                    )
                # S3 com itens e nenhum explicado pelo S4
                resumos.append(
                    rs.frases_do_resumo(
                        ops,
                        [],
                        atingiram_piso=piso,
                        omitidas_por_corte=omitidas,
                        motivo_lista_vazia=None,
                        perfil_insuficiente=perfil,
                    )
                )
    return resumos


@pytest.mark.parametrize("texto", _textos_legitimos_do_s4())
def test_textos_legitimos_nao_caem_nos_conteudos_proibidos_do_s4(texto: str) -> None:
    """Falso positivo: REGRA e Texto_Padrao do S4 e do relatório passam (Req 17.7)."""
    assert categorias_proibidas(texto, s4.CONTEUDOS_PROIBIDOS_S4) == [], texto


@pytest.mark.parametrize("texto", _TEXTOS_FIXOS_DO_CHAT)
def test_respostas_fixas_do_chat_do_mercado_nao_sao_promessa(texto: str) -> None:
    """O chat do Mercado herda os padrões do S4: as respostas fixas não viram promessa."""
    assert not set(categorias_proibidas(texto, s4.CONTEUDOS_PROIBIDOS_S4)) & (
        _CATEGORIAS_DE_PROMESSA
    ), texto


def test_resumo_do_relatorio_nao_descarta_frase_da_regra() -> None:
    """Toda frase da REGRA do resumo semanal passa nos guardrails do S4 (nenhum descarte)."""
    for r in _resumos():
        assert r.descartadas == 0, r.frases
        assert r.frases
