"""Exemplos do Amigão determinístico, com a cadeia S1 → S2 → S3 → S4 → S5 encadeada (tarefa 12.7).

Requisitos: 3.1, 3.4, 3.12, 3.14, 4.6, 4.7, 4.10, 5.1, 5.3, 5.8, 6.5, 6.6, 7.7 e 7.8.

Os testes de cada subagente (``tests/agentes``) e as propriedades (``tests/propriedades``) exercitam
uma etapa por vez. Aqui cada saída alimenta a seguinte, como no Orquestrador: o S1 normaliza o
formulário, S2, S3 e S4 recebem o resultado do S1 pelo ``executar`` de cada um, e o S5 recebe as
três saídas. Os limiares vêm da configuração efetiva do Amigão (``config/agentes/amigao.yaml``,
lida pelo Serviço de Configuração), nunca de literais do teste.

Os testes sem marcador rodam sobre o banco DuckDB em memória de ``tests/geradores/amigao.py`` (as
visões reais do Amigão, poucos pedidos). Só ``@pytest.mark.dataset`` usa o ``Database_Olist``.
Modo_Simulado, sem rede, relógio injetado e Data_Referencia fixa: nada lê a data atual.
"""

from __future__ import annotations

import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

from olist.agentes.amigao import s1_normalizador as s1
from olist.agentes.amigao import s2_benchmark_preco as s2
from olist.agentes.amigao import s3_estimador_frete as s3
from olist.agentes.amigao import s4_risco_logistico as s4
from olist.agentes.amigao import s5_regras_confianca as s5
from olist.dados.carga_csv import ARQUIVOS, carregar
from olist.dados.repositorio import RepositorioDuckDB
from olist.dados.sinteticos import carregar_sinteticos, ler_config
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.recarga import ConfiguracaoVigente, ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from tests.geradores.amigao import (
    CATEGORIA_FORA_DO_SCHEMA,
    CATEGORIA_SEM_PRODUTOS,
    LIMITES_FAIXA,
    PedidoGerado,
    cents,
    montar_conexao,
)
from tests.geradores.ufs import UFS
from tests.relogio import RelogioInjetado

RAIZ = Path(__file__).resolve().parents[2]
REF = date(2018, 8, 29)
CAT = "cama_mesa_banho"

#: Texto que o seller digita → Categoria_Canonica. O que não está aqui não tem mapeamento.
MAPA_CATEGORIAS: Mapping[str, str] = {
    "Cama, mesa e banho": CAT,
    CAT: CAT,
    "Perfumaria": CATEGORIA_SEM_PRODUTOS,
    # mapeia, mas a categoria não existe no schema da carga (Req 4.6)
    "Categoria fantasma": CATEGORIA_FORA_DO_SCHEMA,
}


def mapear(texto: str | None) -> str | None:
    return None if texto is None else MAPA_CATEGORIAS.get(texto)


# --------------------------------------------------------------------------- cadeia


class RepositorioEspiao(RepositorioDuckDB):
    """Conta as consultas nomeadas: a cadeia interrompida não pode fazer nenhuma."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.consultas: list[str] = []

    def consultar(self, nome: str, parametros: Mapping[str, object]) -> list[dict[str, Any]]:
        self.consultas.append(nome)
        return super().consultar(nome, parametros)


@dataclass
class Cadeia:
    """Saídas de cada etapa. ``None`` é etapa que não rodou."""

    s1: s1.ResultadoNormalizacao
    s2: s2.ResultadoBenchmark | None = None
    s3: s3.ResultadoFrete | None = None
    s4: s4.ResultadoRisco | None = None
    s5: s5.ResultadoConfianca | None = None
    sinais: list[dict[str, Any]] = field(default_factory=list)

    @property
    def rodou_ate_o_fim(self) -> bool:
        return None not in (self.s2, self.s3, self.s4, self.s5)


def rodar_cadeia(
    fonte: RepositorioDuckDB,
    formulario: Mapping[str, Any],
    vigente: ConfiguracaoVigente,
    *,
    ref: date = REF,
) -> Cadeia:
    """S1 → S2 → S3 → S4 → S5 com os parâmetros da configuração efetiva do Amigão.

    ``ErroFormulario`` do S1 sobe sem que nenhuma etapa seguinte rode. ``invalido`` e
    ``categoria_nao_mapeada`` terminam a cadeia no S1 (Req 3.4).
    """
    v = vigente.efetiva("amigao").valores
    fator = float(v["parametros_amigao"]["fator_cubagem"])
    minimo = int(v["limites"]["amostra_minima"])
    normalizado = s1.normalizar(formulario, fator_cubagem=fator, mapear=mapear)
    saida = Cadeia(normalizado)
    if normalizado.interrompe_cadeia:
        return saida

    def emitir(sinal: Mapping[str, Any]) -> None:  # papel do emissor do Orquestrador
        saida.sinais.append({**sinal, "versao_config": vigente.versao})

    saida.s2 = s2.executar(fonte, normalizado, data_referencia=ref, amostra_minima=minimo)
    saida.s3 = s3.executar(
        fonte,
        normalizado,
        data_referencia=ref,
        amostra_minima=minimo,
        sinal_pesa_pct=Decimal(str(v["frete"]["sinal_pesa_pct"])),
        fator_cubagem=fator,
        limites_faixa_cubagem=LIMITES_FAIXA,
    )
    saida.s4 = s4.executar(
        fonte,
        normalizado,
        data_referencia=ref,
        limiares=s4.LimiaresRisco.de_configuracao(
            prob_atraso_media=v["risco"]["prob_atraso_media"],
            prob_atraso_alta=v["risco"]["prob_atraso_alta"],
            rota_alta=v["confianca"]["rota_alta"],
            rota_media=v["confianca"]["rota_media"],
        ),
        validade_sinal_dias=int(v["sinais"]["validade_risco_logistico_alto_dias"]),
        emitir_sinal=emitir,
    )
    saida.s5 = s5.executar(
        saida.s2,
        saida.s3,
        saida.s4,
        limiares=s5.LimiaresConfianca.de_configuracao(
            n_alta=v["confianca"]["n_alta"], n_media=v["confianca"]["n_media"]
        ),
        data_referencia=ref,
    )
    return saida


def formulario(**mudancas: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id_formulario": "f-001",
        "seller_id": "s_SP",
        "categoria": "Cama, mesa e banho",
        "preco": 10.0,
        "peso_g": 500,
        "altura_cm": 20,
        "largura_cm": 20,
        "comprimento_cm": 30,
        "uf_vendedor": "SP",
    }
    base.update(mudancas)
    return base


def vigente_padrao() -> ConfiguracaoVigente:
    return nova_configuracao().vigente()


def nova_configuracao() -> ConfiguracaoViva:
    relogio = RelogioInjetado()
    viva = ConfiguracaoViva(
        ServicoVersoes(RepositorioVersoesEmMemoria(), lambda: relogio.agora().replace(tzinfo=UTC))
    )
    viva.iniciar(carregar_conjunto(), "carga-inicial")
    return viva


# --------------------------------------------------------------------------- pedidos


def pedido(
    uf_destino: str,
    indice: int,
    *,
    atrasado: bool = False,
    uf_origem: str = "SP",
    categoria: str = CAT,
    estimada: bool = True,
) -> PedidoGerado:
    """Pedido ``delivered`` na janela de 90 dias, com preço de 50,00 a 56,00 e dimensões na
    faixa de cubagem 1 a 10 (20 x 20 x 30 cm / 6000 = 2,0).

    ``estimada=False`` tira a data estimada: o pedido segue em S2 e S3, mas sai das rotas do S4
    (Req 6.8).
    """
    compra = datetime(2018, 7, 10, 12)
    entrega = datetime(2018, 7, 17, 12)
    return PedidoGerado(
        categoria=categoria,
        preco=cents(5000 + 100 * (indice % 7)),
        frete=cents(1000 + 10 * (indice % 5)),
        status="delivered",
        compra=compra,
        entrega=entrega,
        estimada=(datetime(2018, 7, 14) if atrasado else datetime(2018, 7, 20))
        if estimada
        else None,
        uf_origem=uf_origem,
        uf_destino=uf_destino,
        itens=1,
        peso_g=500,
        altura_cm=20,
        largura_cm=20,
        comprimento_cm=30,
    )


def rota_de(uf: str, n: int, atrasados: int, *, inicio: int = 0, **kw: Any) -> list[PedidoGerado]:
    return [pedido(uf, inicio + i, atrasado=i < atrasados, **kw) for i in range(n)]


@contextmanager
def banco(pedidos: list[PedidoGerado]) -> Iterator[RepositorioEspiao]:
    con = montar_conexao(pedidos)
    try:
        yield RepositorioEspiao("amigao", con)
    finally:
        con.close()


#: Rotas de SP no cenário misto: (n, atrasados) por UF de destino. Metade das UFs não tem pedido.
def rotas_mistas() -> dict[str, tuple[int, int]]:
    rotas: dict[str, tuple[int, int]] = {}
    for i, uf in enumerate(UFS):
        n = (0, 12, 24)[i % 3]
        rotas[uf] = (n, n * (i % 4) // 4)
    return rotas


def pedidos_mistos() -> list[PedidoGerado]:
    pedidos: list[PedidoGerado] = []
    for uf, (n, atrasados) in rotas_mistas().items():
        pedidos += rota_de(uf, n, atrasados, inicio=len(pedidos))
    return pedidos


def prob_agregada(rotas: Mapping[str, tuple[int, int]]) -> Fraction:
    """Média das taxas das rotas com dados, ponderada pelos pedidos da categoria (R-01, F-D6).

    Neste cenário todo pedido da categoria sai de SP, então o peso da UF é o ``n`` da rota."""
    com_dados = [(n, Fraction(a, n)) for n, a in rotas.values() if n > 0]
    return sum((n * p for n, p in com_dados), Fraction(0)) / sum(n for n, _ in com_dados)


# --------------------------------------------------------------------------- S1: campo ausente


@pytest.mark.parametrize("campo", s1.CAMPOS_OBRIGATORIOS)
def test_campo_ausente_levanta_erro_e_a_cadeia_nao_segue(campo: str) -> None:
    """Req 3.1: formulário sem um campo obrigatório não gera resultado, e nada é consultado."""
    f = formulario()
    del f[campo]
    with banco(pedidos_mistos()) as repo, pytest.raises(s1.ErroFormulario) as erro:
        rodar_cadeia(repo, f, vigente_padrao())
    assert erro.value.erros == [{"campo": campo, "motivo": "campo_ausente"}]
    assert repo.consultas == []
    assert campo in str(erro.value)


def test_varios_campos_ausentes_aparecem_todos_no_mesmo_erro() -> None:
    f = formulario()
    del f["preco"], f["uf_vendedor"], f["seller_id"]
    with banco(pedidos_mistos()) as repo, pytest.raises(s1.ErroFormulario) as erro:
        rodar_cadeia(repo, f, vigente_padrao())
    assert {e["campo"] for e in erro.value.erros} == {"preco", "uf_vendedor", "seller_id"}
    assert all(e["motivo"] == "campo_ausente" for e in erro.value.erros)
    assert repo.consultas == []


def test_medida_nula_nao_e_campo_ausente_e_a_cadeia_segue_com_aviso() -> None:
    """Req 3.14: a medida presente e nula gera ``dimensao_ausente``; só a chave faltando é erro."""
    with banco(pedidos_mistos()) as repo:
        r = rodar_cadeia(repo, formulario(altura_cm=None), vigente_padrao())
    assert r.s1.status == "com_avisos" and "dimensao_ausente" in r.s1.avisos
    assert r.s1.volume_cm3 is None
    assert r.rodou_ate_o_fim


def test_dimensao_ausente_tira_o_produto_da_faixa_de_cubagem_no_s3() -> None:
    """Req 3.14 e 5.1: sem volume não há faixa. O S3 não estima e os outros subagentes seguem."""
    with banco(pedidos_mistos()) as repo:
        r = rodar_cadeia(repo, formulario(altura_cm=None), vigente_padrao())
    assert r.s3 is not None and r.s3.amostra_baixa and r.s3.motivo == "faixa_indefinida"
    assert r.s3.n == 0 and r.s3.frete_medio == 0
    assert r.s2 is not None and not r.s2.dados_insuficientes  # o S2 não depende de dimensão
    assert r.s5 is not None and r.s5.dados_insuficientes
    assert "frete_amostra_baixa" in r.s5.motivos


# --------------------------------------------------------------------------- cadeia interrompida


@pytest.mark.parametrize(
    ("mudancas", "status", "motivo"),
    [
        ({"categoria": "Categoria que ninguém conhece"}, "categoria_nao_mapeada", None),
        ({"preco": 0}, "invalido", "preco_nao_positivo"),
        ({"preco": -5.5}, "invalido", "preco_nao_positivo"),
        ({"uf_vendedor": "XX"}, "invalido", "uf_invalida"),
        # inválido e sem categoria: o inválido tem precedência
        ({"categoria": "Nada", "uf_vendedor": "ZZ"}, "invalido", "uf_invalida"),
    ],
)
def test_s1_invalido_ou_categoria_nao_mapeada_interrompe_a_cadeia(
    mudancas: dict[str, Any], status: str, motivo: str | None
) -> None:
    """Req 3.4: S2 a S5 não rodam, sem consulta e sem sinal."""
    with banco(pedidos_mistos()) as repo:
        r = rodar_cadeia(repo, formulario(**mudancas), vigente_padrao())
        assert r.s1.status == status and r.s1.motivo_invalido == motivo
        assert r.s1.interrompe_cadeia
        assert (r.s2, r.s3, r.s4, r.s5) == (None, None, None, None)
        assert repo.consultas == [] and r.sinais == []
        # cada subagente também se recusa a rodar sobre essa saída (defesa em profundidade)
        v = vigente_padrao().efetiva("amigao").valores
        ctx: dict[str, Any] = {"data_referencia": REF}
        with pytest.raises(ValueError, match="S2"):
            s2.executar(repo, r.s1, amostra_minima=30, **ctx)
        with pytest.raises(ValueError, match="S3"):
            s3.executar(
                repo,
                r.s1,
                amostra_minima=30,
                sinal_pesa_pct=Decimal(20),
                fator_cubagem=6000.0,
                limites_faixa_cubagem=LIMITES_FAIXA,
                **ctx,
            )
        with pytest.raises(ValueError, match="S4"):
            s4.executar(
                repo,
                r.s1,
                limiares=s4.LimiaresRisco.de_configuracao(
                    prob_atraso_media=v["risco"]["prob_atraso_media"],
                    prob_atraso_alta=v["risco"]["prob_atraso_alta"],
                    rota_alta=v["confianca"]["rota_alta"],
                    rota_media=v["confianca"]["rota_media"],
                ),
                validade_sinal_dias=90,
                emitir_sinal=lambda _: pytest.fail("S4 emitiu sinal"),
                **ctx,
            )
        assert repo.consultas == []


def test_cadastro_com_avisos_nao_interrompe_a_cadeia() -> None:
    """Contraponto: ``com_avisos`` segue até o S5 (Req 3.4 só interrompe os dois status acima)."""
    with banco(pedidos_mistos()) as repo:
        r = rodar_cadeia(repo, formulario(peso_g=None), vigente_padrao())
    assert r.s1.status == "com_avisos" and not r.s1.interrompe_cadeia
    assert r.rodou_ate_o_fim


# --------------------------------------------------------------------------- cadeia feliz


def test_cadeia_completa_encadeia_as_saidas_e_a_data_de_referencia() -> None:
    """Cada etapa usa o que a anterior produziu: categoria e UF do S1, mesma Data_Referencia."""
    with banco(pedidos_mistos()) as repo:
        r = rodar_cadeia(repo, formulario(), vigente_padrao())
        consultas = list(repo.consultas)
    assert r.s1.status == "valido" and r.s1.categoria_canonica == CAT
    assert r.s1.preco_brl == "10.00" and r.s1.volume_cm3 == 2.0
    assert r.rodou_ate_o_fim
    assert r.s2 is not None and r.s3 is not None and r.s4 is not None and r.s5 is not None
    assert consultas == ["amigao_benchmark", "amigao_frete", "amigao_risco_logistico"]
    assert {x.data_referencia for x in (r.s2, r.s3, r.s4, r.s5)} == {REF}
    assert r.s4.uf_origem == "SP"  # a UF do formulário chega normalizada ao S4
    # S2: preço 10,00 está abaixo de toda a amostra (50,00 a 56,00)
    assert not r.s2.dados_insuficientes and r.s2.posicao == "abaixo_da_faixa"
    assert r.s2.n == sum(n for n, _ in rotas_mistas().values())
    # o S5 recolhe o que S2, S3 e S4 produziram
    assert r.s5.preco_alvo == r.s2.preco_alvo and r.s5.preco_alvo is not None
    assert r.s5.fora_faixa is True
    assert r.s5.sinal_pesa == r.s3.sinal_pesa
    assert r.s5.n_min == min(r.s2.n, r.s3.n, r.s4.agregado.n)
    assert r.s5.base_n == r.s2.n


# --------------------------------------------------------------------------- S2: categoria_ausente


def test_categoria_ausente_no_s2_e_efeito_dominó_no_s3_s4_e_s5() -> None:
    """Req 4.6, 4.7 e 4.10: categoria fora do schema zera o benchmark e não gera Preco_Alvo."""
    with banco(pedidos_mistos()) as repo:
        r = rodar_cadeia(repo, formulario(categoria="Categoria fantasma"), vigente_padrao())
    assert r.s1.status == "valido" and r.s1.categoria_canonica == CATEGORIA_FORA_DO_SCHEMA
    assert r.s2 is not None
    assert (r.s2.p25, r.s2.p50, r.s2.p75, r.s2.n) == (0, 0, 0, 0)
    assert r.s2.dados_insuficientes and r.s2.motivo == "categoria_ausente"
    assert r.s2.posicao is None and r.s2.percentil_preco is None
    assert r.s2.preco_alvo is None and r.s2.motivo_preco_alvo == "categoria_ausente"
    assert r.s3 is not None and r.s3.amostra_baixa and r.s3.motivo == "categoria_ausente"
    assert r.s4 is not None and r.s4.dados_insuficientes and r.s4.motivo == "sem_dados"
    assert r.sinais == []
    assert r.s5 is not None
    assert (r.s5.n_min, r.s5.confianca_agente, r.s5.dados_insuficientes) == (0, "baixa", True)
    assert r.s5.preco_alvo is None and r.s5.motivo_preco_alvo == "categoria_ausente"
    assert r.s5.fora_faixa is False  # sem posição, não há o que sinalizar
    assert r.s5.motivos == (
        "benchmark_dados_insuficientes",
        "frete_amostra_baixa",
        "risco_dados_insuficientes",
    )


def test_categoria_sem_vendas_nao_e_categoria_ausente() -> None:
    """Req 4.5: a categoria existe no schema mas ninguém a vendeu na janela: ``sem_vendas``."""
    # a categoria passa a existir por um produto de um pedido cancelado (sem venda válida)
    cancelado = replace(pedido("RJ", 0, categoria=CATEGORIA_SEM_PRODUTOS), status="canceled")
    with banco([*pedidos_mistos(), cancelado]) as repo:
        r = rodar_cadeia(repo, formulario(categoria="Perfumaria"), vigente_padrao())
    assert r.s2 is not None and r.s2.dados_insuficientes and r.s2.motivo == "sem_vendas"
    assert r.s2.motivo_preco_alvo == "sem_vendas" and r.s2.preco_alvo is None
    assert r.s3 is not None and r.s3.motivo == "sem_vendas"
    assert r.s5 is not None and r.s5.motivo_preco_alvo == "sem_vendas"


# --------------------------------------------------------------------------- S4: 27 UFs e rotas


def test_s4_cobre_as_27_ufs_na_ordem_do_contrato_no_cenario_misto() -> None:
    """Req 6.5 e 6.6: 27 rotas, cada uma com risco calculado ou ``rota_sem_dados``."""
    esperado = rotas_mistas()
    with banco(pedidos_mistos()) as repo:
        r = rodar_cadeia(repo, formulario(), vigente_padrao())
    assert r.s4 is not None
    assert [x.uf_destino for x in r.s4.rotas] == list(s4.UFS_DESTINO)
    assert set(s4.UFS_DESTINO) == set(UFS) and len(set(UFS)) == 27
    calculadas = sem_dados = 0
    for rota in r.s4.rotas:
        n, atrasados = esperado[rota.uf_destino]
        assert rota.n == n, rota.uf_destino
        if n == 0:
            sem_dados += 1
            assert rota.aviso == "rota_sem_dados", rota.uf_destino
            assert rota.prob_atraso == 0 and rota.classe == "baixa"
            assert rota.confianca_rota == "baixa" and rota.prazo_medio_dias == 0
        else:
            calculadas += 1
            assert rota.prob_atraso == Fraction(atrasados, n), rota.uf_destino
            assert rota.aviso == ("amostra_baixa" if n < 30 else None)
            assert rota.prazo_medio_dias == pytest.approx(7.0)
    assert (calculadas, sem_dados) == (18, 9)
    assert r.s4.agregado.prob_atraso_ponderada == prob_agregada(esperado)
    assert r.s4.agregado.n == sum(n for n, _ in esperado.values())


@pytest.mark.parametrize("uf", UFS)
def test_cada_uf_de_destino_tem_risco_calculado_e_as_outras_26_ficam_sem_dados(uf: str) -> None:
    """Req 6.5 e 6.6: pedidos só para ``uf``: essa rota é calculada e as demais ficam sem dados."""
    with banco(rota_de(uf, 40, 10)) as repo:
        r = rodar_cadeia(repo, formulario(), vigente_padrao())
    assert r.s4 is not None and len(r.s4.rotas) == 27
    por_uf = {x.uf_destino: x for x in r.s4.rotas}
    alvo = por_uf[uf]
    assert (alvo.n, alvo.prob_atraso, alvo.aviso) == (40, Fraction(1, 4), None)
    assert alvo.classe == "alta" and alvo.confianca_rota == "media"
    outras = [x for k, x in por_uf.items() if k != uf]
    assert len(outras) == 26
    assert all(x.aviso == "rota_sem_dados" and x.n == 0 for x in outras)
    assert r.s4.destinos_alto_risco == (uf,)
    assert r.s4.agregado.n == 40 and r.s4.agregado.prob_atraso_ponderada == Fraction(1, 4)


def test_rota_sem_dados_da_origem_sem_pedidos_zera_o_agregado_e_nao_emite_sinal() -> None:
    """Req 6.6: vendedor de MG, sem nenhum pedido saindo de MG. As 27 rotas ficam sem dados."""
    with banco(pedidos_mistos()) as repo:
        r = rodar_cadeia(repo, formulario(uf_vendedor="mg", seller_id="s_MG"), vigente_padrao())
    assert r.s4 is not None and r.s4.uf_origem == "MG"
    assert all(x.aviso == "rota_sem_dados" and x.prob_atraso == 0 for x in r.s4.rotas)
    assert r.s4.agregado.n == 0 and r.s4.agregado.classe == "baixa"
    assert r.s4.dados_insuficientes and r.s4.motivo == "sem_dados"
    assert r.s4.destinos_alto_risco == () and r.sinais == []
    # S2 olha a categoria inteira, então não sofre; S3 filtra por UF de origem e sofre
    assert r.s2 is not None and not r.s2.dados_insuficientes
    assert r.s3 is not None and r.s3.amostra_baixa and r.s3.n == 0
    assert r.s5 is not None and r.s5.n_min == 0 and r.s5.confianca_agente == "baixa"
    assert r.s5.dados_insuficientes
    assert r.s5.motivos[0] == "frete_amostra_baixa" and "risco_dados_insuficientes" in r.s5.motivos


def test_s3_nao_recomenda_regiao_de_destino() -> None:
    """Req 5.8: a saída do S3 não tem campo de destino nem de UF."""
    with banco(pedidos_mistos()) as repo:
        r = rodar_cadeia(repo, formulario(), vigente_padrao())
    assert r.s3 is not None
    campos = " ".join(r.s3.como_dict())
    assert "destino" not in campos and "uf" not in campos.lower().split()


# --------------------------------------------------------------------------- Req 7.7


def pedidos_risco_alto_com_poucos_dados() -> list[PedidoGerado]:
    """SP → BA com 5 pedidos, todos atrasados (taxa 100%, confiança de rota baixa).

    Mais 60 pedidos de SP sem data estimada: contam em S2 e S3 (amostra suficiente), mas não são
    rota do S4 (Req 6.8). Assim só o S4 fica com pouca amostra."""
    return rota_de("BA", 5, 5) + rota_de("RJ", 60, 0, inicio=5, estimada=False)


def test_risco_alto_com_confianca_de_rota_baixa_segue_explicito_e_a_confianca_nao_sobe() -> None:
    """Req 7.7: o S5 mantém o risco alto à vista e não eleva a confiança acima do que S4 permite."""
    with banco(pedidos_risco_alto_com_poucos_dados()) as repo:
        r = rodar_cadeia(repo, formulario(), vigente_padrao())
    assert r.s2 is not None and r.s3 is not None and r.s4 is not None and r.s5 is not None
    # as entradas do S2 e do S3 são suficientes: só o S4 limita
    assert not r.s2.dados_insuficientes and not r.s3.amostra_baixa
    assert r.s2.n >= 30 and r.s3.n >= 30
    # S4: risco alto, confiança de rota baixa, e por isso sem sinal para o Barramento
    assert r.s4.agregado.classe == "alta" and r.s4.agregado.confianca_rota == "baixa"
    assert r.s4.agregado.n == 5 and r.s4.dados_insuficientes
    assert r.s4.destinos_alto_risco == ()  # rota de confiança baixa não conta como alto risco
    assert r.sinais == [] and not r.s4.sinal_emitido
    # S5: confiança baixa, risco alto em primeiro lugar nos motivos, classe do S4 intacta
    assert r.s5.n_min == 5
    assert r.s5.confianca_agente == "baixa" and r.s5.dados_insuficientes
    assert r.s5.motivos[0] == s5.MOTIVO_RISCO_ALTO_CONFIANCA_BAIXA
    assert r.s5.motivos == (s5.MOTIVO_RISCO_ALTO_CONFIANCA_BAIXA, "risco_dados_insuficientes")
    assert r.s4.agregado.classe == "alta"
    assert r.s5.confianca_por_n == "baixa"


def test_risco_alto_com_confianca_de_rota_media_nao_gera_o_motivo_de_risco() -> None:
    """Contraponto do 7.7: com amostra suficiente no S4 o motivo não aparece e o sinal sai."""
    with banco(rota_de("BA", 40, 20)) as repo:
        r = rodar_cadeia(repo, formulario(), vigente_padrao())
    assert r.s4 is not None and r.s5 is not None
    assert r.s4.agregado.classe == "alta" and r.s4.agregado.confianca_rota == "media"
    assert s5.MOTIVO_RISCO_ALTO_CONFIANCA_BAIXA not in r.s5.motivos
    assert len(r.sinais) == 1 and r.s4.sinal_emitido


# --------------------------------------------------------------------------- Req 7.8


def test_mudanca_de_limiar_muda_o_resultado_e_cria_nova_versao_de_configuracao() -> None:
    """Req 7.8 e 6.3: afrouxar o limiar de risco muda o S4 e o sinal, e registra a versão 2.

    Mesma entrada, mesmo banco, mesma Data_Referencia: só a configuração difere. O Serviço de
    Configuração é o único que muda o limiar e guarda a versão, o responsável e a diferença."""
    viva = nova_configuracao()
    esperado = prob_agregada(rotas_mistas())
    f = formulario()
    with banco(pedidos_mistos()) as repo:
        antes_vigente = viva.vigente()
        antes = rodar_cadeia(repo, f, antes_vigente)

        conteudo = antes_vigente.conjunto().agentes["amigao"]
        assert conteudo["risco"]["prob_atraso_alta"] == 0.15
        conteudo["risco"]["prob_atraso_media"] = 0.60
        conteudo["risco"]["prob_atraso_alta"] = 0.90
        nova = viva.aplicar("amigao", conteudo, "ana.souza")
        depois_vigente = viva.vigente()
        depois = rodar_cadeia(repo, f, depois_vigente)

        # a mesma alteração, reenviada, não cria versão
        assert viva.aplicar("amigao", conteudo, "ana.souza") == nova
        assert viva.vigente().versao == 2

        # rollback para a versão 1 recria o resultado de antes, como versão 3
        revertida = viva.reverter("amigao", 1, "ana.souza")
        revertido = rodar_cadeia(repo, f, viva.vigente())

    # a versão de configuração mudou, e o Serviço de Configuração guardou quem e o quê
    assert antes_vigente.versao == 1 and nova.versao == 2 and depois_vigente.versao == 2
    assert nova.responsavel == "ana.souza" and nova.agente_id == "amigao"
    historico = viva.versoes.historico("amigao")
    assert [h.versao.versao for h in historico] == [3, 2, 1]
    caminhos = {d.caminho: (d.anterior, d.novo) for d in viva.versoes.comparar("amigao", 1, 2)}
    assert caminhos == {
        "risco.prob_atraso_media": (0.05, 0.6),
        "risco.prob_atraso_alta": (0.15, 0.9),
    }

    # antes: a taxa agregada passa de 15% e o risco é alto, com sinal carimbado com a versão 1
    assert antes.s4 is not None and antes.s5 is not None
    assert antes.s4.agregado.prob_atraso_ponderada == esperado
    assert esperado > Fraction(15, 100)
    assert antes.s4.agregado.classe == "alta" and antes.s4.sinal_emitido
    assert [s["versao_config"] for s in antes.sinais] == [1]
    # depois: a mesma taxa fica abaixo do novo limiar, sem sinal e sem rota de classe alta
    assert depois.s4 is not None and depois.s5 is not None
    assert depois.s4.agregado.prob_atraso_ponderada == esperado
    assert depois.s4.agregado.classe == "baixa" and not depois.s4.sinal_emitido
    assert depois.sinais == []
    assert depois.s4.destinos_alto_risco == ()
    assert any(x.classe == "alta" for x in antes.s4.rotas)
    assert not any(x.classe == "alta" for x in depois.s4.rotas)
    assert antes.s4 != depois.s4

    # o que a mudança não tocou fica igual: S1, S2 e S3 não leem esses limiares
    assert (antes.s1, antes.s2, antes.s3) == (depois.s1, depois.s2, depois.s3)
    assert antes.s5.preco_alvo == depois.s5.preco_alvo
    assert antes.s5.confianca_agente == depois.s5.confianca_agente  # n não mudou

    # rollback: versão 3 com o conteúdo da 1, e o resultado volta ao de antes
    assert revertida.versao == 3 and revertida.origem_rollback == 1
    assert revertido.s4 == antes.s4
    assert [s["versao_config"] for s in revertido.sinais] == [3]


def test_mudanca_do_limiar_de_confianca_do_s5_muda_o_nivel_e_cria_versao() -> None:
    """Req 7.2, 7.8: ``confianca.n_alta`` vem da configuração, não do código do S5."""
    viva = nova_configuracao()
    f = formulario()
    with banco(rota_de("BA", 40, 4)) as repo:
        antes = rodar_cadeia(repo, f, viva.vigente())
        conteudo = viva.vigente().conjunto().agentes["amigao"]
        conteudo["confianca"]["n_alta"] = 50
        conteudo["confianca"]["n_media"] = 41
        assert viva.aplicar("amigao", conteudo, "ana.souza").versao == 2
        depois = rodar_cadeia(repo, f, viva.vigente())
    assert antes.s5 is not None and depois.s5 is not None
    assert antes.s5.n_min == depois.s5.n_min == 40
    assert antes.s5.confianca_agente == "alta"
    assert depois.s5.confianca_agente == "baixa"
    assert depois.s5.motivos == (s5.MOTIVO_AMOSTRA_PEQUENA,)


# --------------------------------------------------------------------------- dataset real


@pytest.fixture(scope="module")
def banco_real(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    pasta = os.environ.get("OLIST_DATA_DIR")
    origem = Path(pasta) if pasta else RAIZ / "Database_Olist"
    if not (origem / ARQUIVOS["orders"]).is_file():
        pytest.skip(f"Dataset_Olist não encontrado em {origem}")
    destino = tmp_path_factory.mktemp("amigao_deterministico") / "olist.duckdb"
    carregar(origem, banco=destino)
    carregar_sinteticos(destino, ler_config(RAIZ / "config" / "sinteticos.yaml"), b"k" * 32)
    yield destino


REF_REAL = date(2018, 10, 17)  # Data_Referencia padrão (D19)


@pytest.mark.dataset
def test_dataset_cadeia_completa_de_sp_em_cama_mesa_banho(banco_real: Path) -> None:
    """Cadeia no dataset real: 27 rotas e S5 coerente com S2, S3 e S4 (Req 4.1, 5.1, 6.5, 7.1)."""
    with RepositorioDuckDB("amigao", banco_real) as repo:
        r = rodar_cadeia(repo, formulario(preco=89.9), vigente_padrao(), ref=REF_REAL)
    assert r.s1.status == "valido" and r.s1.categoria_canonica == CAT
    assert r.s2 is not None and r.s3 is not None and r.s4 is not None and r.s5 is not None
    assert not r.s2.dados_insuficientes and r.s2.n >= 30
    assert r.s2.p25 <= r.s2.p50 <= r.s2.p75 and r.s2.preco_alvo == r.s2.p50
    assert not r.s3.amostra_baixa and r.s3.frete_medio > 0
    assert [x.uf_destino for x in r.s4.rotas] == list(s4.UFS_DESTINO)
    assert all(x.aviso == "rota_sem_dados" or x.n > 0 for x in r.s4.rotas)
    assert all(x.n == 0 for x in r.s4.rotas if x.aviso == "rota_sem_dados")
    # só entram no agregado as rotas com peso da categoria (premissa do S4): nunca passa da soma
    assert 0 < r.s4.agregado.n <= sum(x.n for x in r.s4.rotas)
    assert r.s5.n_min == min(r.s2.n, r.s3.n, r.s4.agregado.n)
    assert r.s5.confianca_agente == "alta" and not r.s5.dados_insuficientes
    assert r.s5.preco_alvo == r.s2.preco_alvo
    assert {x.data_referencia for x in (r.s2, r.s3, r.s4, r.s5)} == {REF_REAL}


@pytest.mark.dataset
def test_dataset_vendedor_do_acre_tem_rotas_sem_dados_e_confianca_limitada(
    banco_real: Path,
) -> None:
    """Req 6.6 e 7.x: do AC quase não sai pedido. A cadeia segue e o S5 não promete confiança."""
    with RepositorioDuckDB("amigao", banco_real) as repo:
        r = rodar_cadeia(
            repo, formulario(uf_vendedor="AC", seller_id="s_AC"), vigente_padrao(), ref=REF_REAL
        )
    assert r.s4 is not None and r.s5 is not None and r.s3 is not None
    sem_dados = [x for x in r.s4.rotas if x.aviso == "rota_sem_dados"]
    assert len(r.s4.rotas) == 27 and len(sem_dados) >= 20
    assert r.s4.dados_insuficientes or r.s4.agregado.n < 200
    assert r.s5.confianca_agente != "alta"
    assert r.s5.n_min == min(r.s5.base_n, r.s3.n, r.s4.agregado.n)


@pytest.mark.dataset
def test_dataset_categoria_nao_mapeada_nao_consulta_o_banco(banco_real: Path) -> None:
    with RepositorioEspiao("amigao", banco_real) as repo:
        r = rodar_cadeia(
            repo, formulario(categoria="Categoria que ninguém conhece"), vigente_padrao()
        )
        assert repo.consultas == []
    assert r.s1.status == "categoria_nao_mapeada" and r.s2 is None


@pytest.mark.dataset
def test_dataset_mudanca_de_limiar_com_a_mesma_entrada(banco_real: Path) -> None:
    """Req 7.8 sobre o dataset real: só a configuração muda e o S4 muda junto com a versão."""
    viva = nova_configuracao()
    with RepositorioDuckDB("amigao", banco_real) as repo:
        antes = rodar_cadeia(repo, formulario(), viva.vigente(), ref=REF_REAL)
        conteudo = viva.vigente().conjunto().agentes["amigao"]
        conteudo["risco"]["prob_atraso_media"] = 0.0001
        conteudo["risco"]["prob_atraso_alta"] = 0.0002
        assert viva.aplicar("amigao", conteudo, "ana.souza").versao == 2
        depois = rodar_cadeia(repo, formulario(), viva.vigente(), ref=REF_REAL)
    assert antes.s4 is not None and depois.s4 is not None
    assert antes.s4.agregado.prob_atraso_ponderada == depois.s4.agregado.prob_atraso_ponderada
    assert depois.s4.agregado.classe == "alta" and antes.s4.agregado.classe != "alta"
    assert (antes.s2, antes.s3) == (depois.s2, depois.s3)
    assert [s["versao_config"] for s in depois.sinais] == [2]
