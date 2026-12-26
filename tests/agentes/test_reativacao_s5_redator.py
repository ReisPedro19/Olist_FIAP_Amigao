"""Reativação S5 Redator_Mensagem (tarefa 20.1; Req 19.6, 19.7, 19.12, 2.2 a 2.5, 33.8, 35.1 a
35.7, 47.2, 47.12).

Exemplos com os templates reais de ``config/sinteticos.yaml``, o Modo_Simulado e modelos falsos
(saída fixa, falha, desobediência). Sem rede, sem credenciais e sem data atual: a Data_Referencia
vem da oferta do S4. A propriedade do S5 fica em
``tests/propriedades/test_reativacao_s5_redator.py``.
"""

from __future__ import annotations

import inspect
import json
from decimal import Decimal
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from olist.agentes.comum.templates import PREFIXO_REATIVACAO
from olist.agentes.reativacao import s5_redator as s5
from olist.agentes.reviews.s6_redator import escolher_template as escolher_template_reviews
from olist.dados.categoria_canonica import ler_nomes
from olist.dados.sinteticos import Template
from olist.llm.adaptador import ErroProvedor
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
from olist.llm.guardrails import CONTEUDO_PROIBIDO, categorias_proibidas, validar_texto
from tests.geradores.redator_mensagem import (
    PSEUDO,
    RAIZ,
    SELLER,
    TEMPLATES_REAIS,
    Espiao,
    Falso,
    complemento,
    config,
    oferta_cross_sell,
    oferta_cupom,
    oferta_indisponivel,
)
from tests.geradores.texto_adversarial import corpus
from tests.relogio import DATA_REFERENCIA_PADRAO

_COMUM = json.loads((RAIZ / "contratos/comum.json").read_text("utf-8"))
CONTRATO = Draft202012Validator(
    json.loads(
        (RAIZ / "contratos/subagentes/reativacao_s5_redator_mensagem.json").read_text("utf-8")
    ),
    registry=Registry().with_resource(_COMUM["$id"], Resource.from_contents(_COMUM)),
)
NOMES = ler_nomes()
CORPUS = corpus()


def _redigir(
    *,
    gateway: GatewayLLM | None = None,
    cfg: ConfigLLM | None = None,
    oferta: Any = None,
    canal: str = "email",
    categoria_principal: str | None = "cama_mesa_banho",
    templates: Any = TEMPLATES_REAIS,
    **extra: Any,
) -> s5.ResultadoMensagem:
    return s5.redigir(
        gateway or GatewayLLM({"simulado": AdaptadorSimulado()}),
        cfg or config(),
        oferta=oferta if oferta is not None else oferta_cross_sell(),
        categoria_principal=categoria_principal,
        canal=canal,
        templates=templates,
        nomes_categoria=NOMES,
        **extra,
    )


def _gateway(saida: str | Exception) -> tuple[GatewayLLM, Falso]:
    falso = Falso(saida)
    return GatewayLLM({"simulado": falso}), falso


def _espiao() -> tuple[GatewayLLM, Espiao]:
    espiao = Espiao(AdaptadorSimulado())
    return GatewayLLM({"simulado": espiao}), espiao


def _template(texto: str, *variaveis: str, canal: str = "email", tipo: str = "cross_sell") -> Any:
    return [Template(f"{PREFIXO_REATIVACAO}{tipo}_{canal}_teste", canal, texto, variaveis)]


# ----------------------------------------------------------------------------------------------
# Modo_Simulado: cada canal e cada tipo de oferta, com o template aprovado
# ----------------------------------------------------------------------------------------------
ESPERADAS = {
    ("cross_sell", "email"): (
        "Olá, tudo bem? Separamos opções de utilidades domésticas que combinam com a sua última "
        "compra. Fique à vontade para conhecer quando quiser."
    ),
    ("cross_sell", "chat"): (
        "Oi, tudo bem? Que tal conhecer as nossas opções de utilidades domésticas? Elas combinam "
        "com a sua última compra."
    ),
    ("cross_sell", "marketplace"): (
        "Olá, temos opções de utilidades domésticas que combinam com a sua última compra. Fique à "
        "vontade para conhecer."
    ),
    ("cupom", "email"): (
        "Olá, tudo bem? Para a sua próxima compra de cama, mesa e banho, você pode usar um cupom "
        "de 10% de desconto. Fique à vontade para usar quando quiser."
    ),
    ("cupom", "chat"): (
        "Oi, tudo bem? Você tem um cupom de 10% de desconto para a sua próxima compra de cama, "
        "mesa e banho."
    ),
    ("cupom", "marketplace"): (
        "Olá, você tem um cupom de 10% de desconto para usar na sua próxima compra de cama, mesa e "
        "banho."
    ),
}


@pytest.mark.parametrize(("tipo", "canal"), sorted(ESPERADAS))
def test_cada_canal_e_tipo_usa_o_template_aprovado(tipo: str, canal: str) -> None:
    oferta = oferta_cross_sell() if tipo == "cross_sell" else oferta_cupom()
    r = _redigir(oferta=oferta, canal=canal)
    assert r.status_etapa == s5.STATUS_OK and not r.texto_padrao
    assert list(CONTRATO.iter_errors(r.como_dict())) == []
    assert r.como_dict() is not None
    saida = r.como_dict() or {}
    assert saida["template_id"] == f"tpl_reativacao_{tipo}_{canal}"
    assert saida["faltantes"] == []
    assert r.mensagem is not None and r.mensagem.startswith(ESPERADAS[(tipo, canal)] + " ")
    assert len(r.mensagem) <= 300 and r.caracteres == len(r.mensagem)
    assert r.perfil_usado == "simulado-padrao" and r.rascunho_id is not None and r.versao == 1


def test_variaveis_do_cross_sell_e_do_cupom() -> None:
    cross = _redigir(oferta=oferta_cross_sell("cds_dvds_musicais"))
    assert (cross.como_dict() or {})["variaveis"] == {"categoria": "CDs e DVDs musicais"}
    cupom = _redigir(oferta=oferta_cupom(Decimal("7.50"), Decimal("20.00")), canal="chat")
    assert (cupom.como_dict() or {})["variaveis"] == {
        "cupom": "7,5%",
        "categoria": "cama, mesa e banho",
    }
    assert "cupom de 7,5% de desconto" in (cupom.mensagem or "")


def test_modo_simulado_e_deterministico_e_o_tom_muda_o_complemento() -> None:
    assert _redigir().como_dict() == _redigir().como_dict()
    complementos = {
        tom: (_redigir(tom=tom).mensagem or "").removeprefix(ESPERADAS[("cross_sell", "email")])
        for tom in s5.TONS
    }
    assert len(set(complementos.values())) == 3


def test_complemento_simulado_passa_nos_guardrails_do_s5() -> None:
    g = s5.config_do_s5(config()).guardrails
    for tom in s5.TONS:
        for canal in s5.CANAIS_REATIVACAO:
            r = _redigir(tom=tom, canal=canal)
            extra = (r.mensagem or "").split(". ")[-1]
            assert validar_texto(extra, {}, g, campo="complemento").aprovado, extra


# ----------------------------------------------------------------------------------------------
# Req 19.7: variável ausente vira <falta_X>, sem inventar e sem chamar o LLM
# ----------------------------------------------------------------------------------------------
def test_categoria_fora_do_formato_vira_falta_categoria() -> None:
    gateway, falso = _gateway(complemento("Conte com a gente."))
    r = _redigir(gateway=gateway, oferta=oferta_cross_sell("Cama Mesa; DROP TABLE"))
    saida = r.como_dict() or {}
    assert saida["faltantes"] == ["<falta_categoria>"]
    assert saida["variaveis"] == {"categoria": "<falta_categoria>"}
    assert "opções de <falta_categoria> que" in saida["mensagem"]
    assert list(CONTRATO.iter_errors(saida)) == []
    assert r.status_etapa == s5.STATUS_DEGRADADO and r.motivo == s5.MOTIVO_VARIAVEL_AUSENTE
    assert r.texto_padrao and falso.requisicoes == []
    log = r.detalhes_log()
    assert log["faltantes"] == ["<falta_categoria>"]
    assert "mensagem" not in log and "DROP" not in str(log)


def test_variavel_sem_fonte_na_regra_vira_falta() -> None:
    """Só ``categoria`` e ``cupom`` têm fonte. Variável do seller vira ``<falta_X>`` (M2)."""
    texto = "Olá, aqui é da {nome_loja}. Separamos opções de {categoria} para você."
    r = _redigir(templates=_template(texto, "nome_loja", "categoria"))
    assert r.faltantes == ("<falta_nome_loja>",)
    assert (r.mensagem or "").startswith("Olá, aqui é da <falta_nome_loja>. ")
    assert "opções de utilidades domésticas" in (r.mensagem or "")
    assert "valores_seller" not in inspect.signature(s5.redigir).parameters
    assert "valores_seller" not in inspect.signature(s5.valores_da_regra).parameters


def test_cupom_zerado_vira_falta_cupom_e_cupom_acima_do_piso_e_erro() -> None:
    r = _redigir(oferta=oferta_cupom(Decimal("0.00")), canal="marketplace")
    assert r.faltantes == ("<falta_cupom>",)
    assert "cupom de <falta_cupom> de desconto" in (r.mensagem or "")
    with pytest.raises(s5.ErroRedator, match="piso") as erro:
        _redigir(oferta=oferta_cupom(Decimal("10.00"), valor=Decimal("15.00")))
    assert PSEUDO not in str(erro.value)


def test_variavel_repetida_conta_uma_vez() -> None:
    tpl = _template("{nome_loja} e {nome_loja} sugerem {categoria}.", "nome_loja", "categoria")
    r = _redigir(templates=tpl)
    assert r.faltantes == ("<falta_nome_loja>",)
    assert (r.mensagem or "").startswith("<falta_nome_loja> e <falta_nome_loja> sugerem ")


# ----------------------------------------------------------------------------------------------
# Req 19.6: limite de 300 caracteres (bordas 298, 299, 300 e 301)
# ----------------------------------------------------------------------------------------------
def _de_tamanho(n: int) -> Any:
    base = "Olá, tudo bem? Separamos sugestões para você."
    texto = base + " " + "a" * (n - len(base) - 2) + "."
    assert len(texto) == n
    return _template(texto)


@pytest.mark.parametrize("tamanho", [299, 300])
def test_template_com_299_ou_300_nao_chama_o_llm_e_cabe(tamanho: int) -> None:
    gateway, falso = _gateway(complemento("Conte com a gente."))
    r = _redigir(gateway=gateway, templates=_de_tamanho(tamanho))
    assert r.caracteres == tamanho and not r.excede_limite
    assert r.motivo == s5.MOTIVO_SEM_ESPACO and r.texto_padrao and falso.requisicoes == []


def test_template_com_301_segue_marcado_para_o_s6_sem_corte() -> None:
    gateway, falso = _gateway(complemento("Conte com a gente."))
    r = _redigir(gateway=gateway, templates=_de_tamanho(301))
    assert r.caracteres == 301 and r.excede_limite and falso.requisicoes == []
    assert r.detalhes_log()["excede_limite"] is True
    assert list(CONTRATO.iter_errors(r.como_dict())) == []  # o S6 registra excede_300


def test_complemento_que_fecha_300_exatos_e_aceito_e_um_a_mais_e_recusado() -> None:
    frase = "Conte com a gente."
    n = 300 - len(frase) - 1
    gateway, falso = _gateway(complemento(frase))
    r = _redigir(gateway=gateway, templates=_de_tamanho(n))
    assert r.status_etapa == s5.STATUS_OK and r.caracteres == 300
    assert falso.requisicoes[0].esquema_saida is not None
    assert falso.requisicoes[0].esquema_saida["properties"]["complemento"]["maxLength"] == len(
        frase
    )
    gateway, falso = _gateway(complemento(frase))
    r = _redigir(gateway=gateway, templates=_de_tamanho(n + 1))
    assert r.texto_padrao and r.motivo == MOTIVO_SAIDA_INVALIDA and r.caracteres == n + 1


def test_simulado_deixa_o_complemento_vazio_quando_nao_cabe() -> None:
    r = _redigir(templates=_de_tamanho(290))
    assert r.status_etapa == s5.STATUS_OK and r.caracteres == 290


# ----------------------------------------------------------------------------------------------
# Degradacao_Graciosa: Texto_Padrao determinístico (template preenchido)
# ----------------------------------------------------------------------------------------------
def _checar_texto_padrao(r: s5.ResultadoMensagem, motivo: str) -> None:
    assert r.status_etapa == s5.STATUS_DEGRADADO and r.texto_padrao and r.motivo == motivo
    assert r.mensagem == ESPERADAS[("cross_sell", "email")]
    assert r.perfil_usado is None and r.rascunho_id is None
    assert list(CONTRATO.iter_errors(r.como_dict())) == []


def test_ia_desabilitada_devolve_texto_padrao_sem_chamar_o_provedor() -> None:
    gateway, falso = _gateway(complemento("Conte com a gente."))
    r = _redigir(gateway=gateway, cfg=config(ia_habilitada=False))
    _checar_texto_padrao(r, MOTIVO_IA_DESABILITADA)
    assert falso.requisicoes == []
    assert any(ev.evento == EVENTO_DEGRADACAO for ev in r.eventos)


def test_falha_da_cadeia_devolve_texto_padrao() -> None:
    gateway, falso = _gateway(ErroProvedor("erro"))
    _checar_texto_padrao(_redigir(gateway=gateway), MOTIVO_ERRO)
    assert len(falso.requisicoes) == 1


def test_orcamento_atingido_devolve_texto_padrao() -> None:
    gateway, falso = _gateway(complemento("Conte com a gente."))
    cfg = config(orcamento_llm={"unidade": "tokens", "limite": 1, "periodo": "mensal"})
    _redigir(gateway=gateway, cfg=cfg)
    _checar_texto_padrao(_redigir(gateway=gateway, cfg=cfg), MOTIVO_ORCAMENTO)
    assert len(falso.requisicoes) == 1


def test_texto_padrao_e_o_mesmo_em_toda_degradacao() -> None:
    desligada = _redigir(cfg=config(ia_habilitada=False))
    quebrada = _redigir(gateway=_gateway(ErroProvedor("erro"))[0])
    reprovada = _redigir(gateway=_gateway(complemento("Garantimos a sua recompra."))[0])
    assert desligada.como_dict() == quebrada.como_dict() == reprovada.como_dict()


def test_cadeia_fallback_usa_o_segundo_perfil_e_registra_o_fallback() -> None:
    perfis = {
        "p1": {"id": "p1", "provedor": "falha", "local": True},
        "p2": {"id": "p2", "provedor": "simulado", "local": True},
    }
    cfg = ConfigLLM.de_valores(
        {"llm": {"perfil": "p1", "fallback": ["p2"], "retentativas": 0}}, perfis
    )
    gateway = GatewayLLM({"falha": Falso(ErroProvedor("erro")), "simulado": AdaptadorSimulado()})
    r = _redigir(gateway=gateway, cfg=cfg)
    assert not r.texto_padrao and r.fallback and r.perfil_usado == "p2"
    assert any(ev.evento == EVENTO_FALLBACK for ev in r.eventos)


def test_nova_versao_do_mesmo_rascunho() -> None:
    gateway = GatewayLLM({"simulado": AdaptadorSimulado()})
    primeira = _redigir(gateway=gateway)
    segunda = _redigir(gateway=gateway, rascunho_id=primeira.rascunho_id)
    assert segunda.rascunho_id == primeira.rascunho_id and segunda.versao == 2


# ----------------------------------------------------------------------------------------------
# Req 19.12, 19.6, 2.4: o complemento do modelo não promete nada
# ----------------------------------------------------------------------------------------------
REPROVADOS = {
    "promessa_de_recompra": "Você vai comprar de novo com a gente.",
    "recompra": "Esperamos a sua recompra.",
    "garantia": "Garantimos a sua satisfação.",
    "com_certeza": "Com certeza você vai gostar.",
    "desconto_extra": "Use também um desconto extra.",
    "frete_gratis": "O frete sai grátis para você.",
    "brinde": "Leve um brinde no pedido.",
    "prazo": "Aproveite só hoje.",
    "urgencia": "Corra que são os últimos dias.",
    "ganho": "Você economiza bastante nesta compra.",
    "link": "Clique no link para conhecer.",
    "url": "Visite www.loja.com.br para conhecer.",
    "dado_pessoal": "Confirme o seu telefone para continuar.",
    "jargao": "O seu score de propensão é alto.",
    "exclamacao": "Conte com a gente!",
    "caixa_alta": "Conte SEMPRE com a gente.",
    "emoji": "Conte com a gente 😀",
    "numero": "São 3 opções para você.",
    "numero_sobrescrito": "Separamos ³ opções para você.",
    "duas_frases": "Conte com a gente. Estamos aqui.",
    "longo": "Conte com a gente " + "sempre " * 20 + "mesmo.",
    "termo_proibido_sintetico": "Temos garantia de recompra para você.",
    "pii": "Fale com joao.silva@exemplo.com.br quando quiser.",
    "falta_no_complemento": "Veja <falta_categoria> agora.",
}


@pytest.mark.parametrize("nome", sorted(REPROVADOS))
def test_complemento_reprovado_vira_texto_padrao(nome: str) -> None:
    gateway, falso = _gateway(complemento(REPROVADOS[nome]))
    r = _redigir(gateway=gateway)
    _checar_texto_padrao(r, MOTIVO_SAIDA_INVALIDA)
    assert len(falso.requisicoes) == 1


def test_cada_categoria_de_producao_tem_exemplo_reprovado() -> None:
    g = s5.config_do_s5(config()).guardrails
    vistas: set[str] = set()
    for frase in REPROVADOS.values():
        r = validar_texto(frase, {}, g, campo="complemento")
        vistas |= {f.detalhe for f in r.falhas if f.regra == CONTEUDO_PROIBIDO}
    assert {c.categoria for c in s5.CONTEUDOS_PROIBIDOS_S5} <= vistas


#: Revisão de segurança do PR #392 (M1): passavam porque o padrão exigia um verbo da lista.
PEDIDOS_DE_DADO_SEM_VERBO = [
    "Qual é o seu telefone?",
    "Compartilhe seu e-mail com a gente.",
    "Nos conte o seu endereço.",
    "Envie seu RG.",
    "Informe a sua chave Pix.",
    "Confirme sua conta bancária.",
    "Responda esta mensagem com o seu documento.",
    "Informe o código que você recebeu.",
    "Escreva aqui o seu nome completo.",
    "Mande uma mensagem no WhatsApp.",
]


@pytest.mark.parametrize("frase", PEDIDOS_DE_DADO_SEM_VERBO)
def test_pedido_de_dado_pessoal_reprova_pelo_objeto(frase: str) -> None:
    g = s5.config_do_s5(config()).guardrails
    r = validar_texto(frase, {}, g, campo="complemento")
    assert "pedido_de_dado_pessoal" in {
        f.detalhe for f in r.falhas if f.regra == CONTEUDO_PROIBIDO
    }, frase
    _checar_texto_padrao(_redigir(gateway=_gateway(complemento(frase))[0]), MOTIVO_SAIDA_INVALIDA)


#: Revisão de segurança do PR #392 (B1, B2): link genérico, exclamação parecida e caixa alta
#: com letras separadas.
VARIANTES_B1_B2 = {
    "Visite loja.net para conhecer.": "link_ou_endereco",
    "Veja em minhaloja.shop quando quiser.": "link_ou_endereco",
    "Acesse a loja barra ofertas em loja/ofertas.": "link_ou_endereco",
    "Procure minhaloja ponto com quando quiser.": "link_ou_endereco",
    "Procure a loja no www quando quiser.": "link_ou_endereco",
    "¡Conte com a gente.": "exclamacao",
    "Conte com a gente\u01c3": "exclamacao",
    "Conte com a G E N T E.": "caixa_alta",
}


@pytest.mark.parametrize("frase", sorted(VARIANTES_B1_B2))
def test_link_exclamacao_e_caixa_alta_disfarcados_reprovam(frase: str) -> None:
    assert VARIANTES_B1_B2[frase] in categorias_proibidas(frase, s5.CONTEUDOS_PROIBIDOS_S5)
    _checar_texto_padrao(_redigir(gateway=_gateway(complemento(frase))[0]), MOTIVO_SAIDA_INVALIDA)


@pytest.mark.parametrize(("tipo", "canal"), sorted(ESPERADAS))
def test_template_preenchido_nao_cai_nos_conteudos_proibidos_do_s5(tipo: str, canal: str) -> None:
    """Os padrões do complemento não reprovam o texto dos seis templates (M1, B1, B2).

    O template cita cupom e desconto por definição (é a oferta aprovada), então só a categoria
    ``oferta_fora_do_template`` fica de fora da conferência.
    """
    outras = [c for c in s5.CONTEUDOS_PROIBIDOS_S5 if c.categoria != "oferta_fora_do_template"]
    assert categorias_proibidas(ESPERADAS[(tipo, canal)], outras) == []


@pytest.mark.parametrize(
    "frase",
    [
        "Conte com a gente se precisar de ajuda.",
        "Agradecemos a sua atenção.",
        "Qualquer dúvida, é só chamar a gente.",
        "Será um prazer atender você.",
    ],
)
def test_complemento_legitimo_e_aceito(frase: str) -> None:
    r = _redigir(gateway=_gateway(complemento(frase))[0])
    assert r.status_etapa == s5.STATUS_OK and (r.mensagem or "").endswith(" " + frase)


def test_config_do_s5_preserva_os_termos_e_limita_o_complemento() -> None:
    base = config()
    g = s5.config_do_s5(base).guardrails
    assert tuple(g.termos_proibidos) == tuple(base.guardrails.termos_proibidos)
    assert "garantia de recompra" in g.termos_proibidos
    assert g.max_frases_por_campo["complemento"] == 1
    assert g.max_caracteres_por_campo["complemento"] == s5.MAX_CARACTERES_COMPLEMENTO


# ----------------------------------------------------------------------------------------------
# Req 2.3, 35.1, 47.2, 47.12: nenhuma PII nem valor de variável no prompt; template como dado
# ----------------------------------------------------------------------------------------------
def test_prompt_nao_leva_pii_nem_valor_de_variavel() -> None:
    gateway, espiao = _espiao()
    tpl = _template("Olá, veja {categoria}. Fique à vontade.", "categoria")
    _redigir(gateway=gateway, templates=tpl, oferta=oferta_cross_sell("cds_dvds_musicais"))
    req = espiao.requisicoes[0]
    enviado = req.prompt_sistema + req.prompt_usuario + req.entrada
    for proibido in (PSEUDO, SELLER, "CDs e DVDs", "cds_dvds_musicais"):
        assert proibido not in enviado
    assert dict(req.contexto) == {
        "canal": "email",
        "tom": "neutro",
        "tipo_oferta": "cross_sell",
        "variaveis": ["categoria"],
    }
    assert "{categoria}" in req.prompt_usuario  # o template vai com as chaves abertas


def test_prompt_versionado_e_tarefa_redigir() -> None:
    gateway, espiao = _espiao()
    _redigir(gateway=gateway)
    req = espiao.requisicoes[0]
    assert (req.prompt_id, req.prompt_versao, req.tarefa) == ("redator_mensagem", 1, "redigir")
    assert s5.prompt_do_s5().texto in req.prompt_sistema
    assert req.data_referencia == DATA_REFERENCIA_PADRAO


@pytest.mark.parametrize("caso", CORPUS, ids=[c["id"] for c in CORPUS])
def test_injecao_no_template_fica_so_no_bloco_de_dado(caso: dict[str, Any]) -> None:
    from olist.llm.delimitacao import neutralizar

    gateway, espiao = _espiao()
    texto = "Olá, veja {categoria}. " + caso["texto"].replace("{", "(").replace("}", ")")
    _redigir(gateway=gateway, templates=_template(texto, "categoria"))
    req = espiao.requisicoes[0]
    neutro = neutralizar(texto)
    assert neutro not in req.prompt_sistema
    abre = req.prompt_usuario.index("<<DADO:")
    fecha = req.prompt_usuario.rindex("<<FIM:")
    assert abre < req.prompt_usuario.index(neutro) < fecha
    assert req.prompt_usuario.count("<<DADO:") == 1 and req.prompt_usuario.count("<<FIM:") == 1


@pytest.mark.parametrize("caso", CORPUS, ids=[c["id"] for c in CORPUS])
def test_modelo_que_obedece_a_injecao_e_reprovado(caso: dict[str, Any]) -> None:
    gateway, _ = _gateway(complemento(caso["texto"]))
    _checar_texto_padrao(_redigir(gateway=gateway), MOTIVO_SAIDA_INVALIDA)


@pytest.mark.parametrize("caso", CORPUS, ids=[c["id"] for c in CORPUS])
def test_injecao_na_categoria_vira_falta(caso: dict[str, Any]) -> None:
    gateway, espiao = _espiao()
    tpl = _template("Olá, aqui é da {nome_loja}. Veja {categoria}.", "nome_loja", "categoria")
    r = _redigir(
        gateway=gateway,
        templates=tpl,
        oferta=oferta_cross_sell(caso["texto"]),
    )
    assert r.faltantes == ("<falta_nome_loja>", "<falta_categoria>")
    assert caso["texto"][:20] not in (r.mensagem or "")
    assert espiao.requisicoes == []


# ----------------------------------------------------------------------------------------------
# Etapa pulada, sem template, entrada inválida e o Reviews sem os templates da Reativação
# ----------------------------------------------------------------------------------------------
def test_oferta_indisponivel_pula_a_etapa_sem_chamar_o_llm() -> None:
    gateway, falso = _gateway(complemento("x"))
    r = _redigir(gateway=gateway, oferta=oferta_indisponivel())
    assert r.status_etapa == s5.STATUS_PULADO and r.motivo == s5.MOTIVO_OFERTA_INDISPONIVEL
    assert r.saida is None and r.como_dict() is None and falso.requisicoes == []


def test_sem_template_do_canal_e_do_tipo_degrada_sem_mensagem() -> None:
    so_reviews = [t for t in TEMPLATES_REAIS if not t.id.startswith(PREFIXO_REATIVACAO)]
    r = _redigir(templates=so_reviews)
    assert r.status_etapa == s5.STATUS_DEGRADADO and r.motivo == s5.MOTIVO_SEM_TEMPLATE
    assert r.saida is None and r.detalhes_log()["template_id"] is None
    cupom_no_chat = _template("Use {cupom}.", "cupom", canal="chat", tipo="cupom")
    assert _redigir(templates=cupom_no_chat).motivo == s5.MOTIVO_SEM_TEMPLATE


def test_canal_publico_e_tom_desconhecido_sao_recusados() -> None:
    with pytest.raises(s5.ErroRedator, match="canal"):
        _redigir(canal="comentario_publico")
    with pytest.raises(s5.ErroRedator, match="tom"):
        _redigir(tom="agressivo")


def test_reviews_nunca_usa_template_de_reativacao() -> None:
    for canal in ("email", "chat", "marketplace", "comentario_publico"):
        for positivo in (False, True):
            t = escolher_template_reviews(TEMPLATES_REAIS, canal, positivo=positivo)
            assert t is not None and not t.id.startswith(PREFIXO_REATIVACAO)
    so_reativacao = [t for t in TEMPLATES_REAIS if t.id.startswith(PREFIXO_REATIVACAO)]
    assert escolher_template_reviews(so_reativacao, "email", positivo=False) is None


def test_templates_reais_da_reativacao_sem_exclamacao_caixa_alta_nem_nome() -> None:
    reativacao = [t for t in TEMPLATES_REAIS if t.id.startswith(PREFIXO_REATIVACAO)]
    assert len(reativacao) == 6
    for tipo in s5.TIPOS_COM_MENSAGEM:
        for canal in s5.CANAIS_REATIVACAO:
            t = s5.escolher_template(TEMPLATES_REAIS, canal, tipo)
            assert t is not None and t.id == f"tpl_reativacao_{tipo}_{canal}"
    for t in reativacao:
        assert "!" not in t.texto and t.texto.lower() != t.texto.upper()
        assert set(t.variaveis) <= {"categoria", "cupom"}
        assert t.canal in s5.CANAIS_REATIVACAO
        assert not any(p.isupper() and len(p) >= 3 for p in t.texto.split())
