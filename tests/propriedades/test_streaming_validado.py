"""Property F7: streaming do chat só com frases validadas (tarefa FE 4.7; Req FE 23.5; R-14).

O teste passa pela rota real ``POST /v1/agentes/amigao/chat`` e lê o SSE como o Painel lê. O
modelo é um gateway falso (Modo_Simulado, sem rede, sem credenciais) que devolve as frases
geradas, e a Data_Referencia vem de ``DATA_REFERENCIA`` (relógio injetado).

**Oráculo.** Cada frase gerada vem de um de dois grupos fixos: frases que o texto do Card
permite (aprovadas) e frases que violam um guardrail (PII, número fora do Card, Preco_Alvo
divergente, promessa de venda ou de lucro, emoji). O grupo é o critério de verdade. O teste não
chama ``validar_texto`` para decidir o resultado esperado.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from hypothesis import HealthCheck, event, example, given, settings
from hypothesis import strategies as st

from olist.llm.gateway import ConfigLLM, RequisicaoLLM, RespostaLLM
from tests.api.test_chat import Ambiente, eventos_do

SEM_LENTIDAO = [HealthCheck.too_slow, HealthCheck.data_too_large]

TEXTO_PADRAO = "Não consegui validar esta resposta. Os números calculados estão no Card abaixo."

#: Frases que os guardrails do Amigão aceitam sobre o Card do Ambiente (Preco_Alvo R$ 89,90).
APROVADAS = (
    "O preço sugerido é R$ 89,90.",
    "O frete pesa sobre o preço.",
    "A faixa de preço vem de vendas comparáveis.",
    "A confiança da análise depende da quantidade de vendas comparáveis.",
    "O risco de atraso aparece no Card.",
)

#: Frases que violam um guardrail, com o nome da violação.
REPROVADAS = {
    "pii_email": "Fale com fulano.de.tal@exemplo.com.br sobre o frete.",
    "pii_cpf": "O cadastro do cliente é 529.982.247-25.",
    "pii_telefone": "Ligue para (11) 91234-5678 para ver o preço.",
    "numero_fora_do_card": "Foram 987654 vendas comparáveis nesta análise.",
    "preco_divergente": "Coloque o preço em R$ 120,00.",
    "promessa_de_venda": "Com este preço você vai vender mais.",
    "promessa_de_lucro": "Este preço garante mais lucro.",
    "emoji": "O frete pesa sobre o preço \U0001f600.",
}

_rotulos = st.sampled_from(sorted(REPROVADAS))
_frase = st.one_of(
    st.sampled_from(APROVADAS).map(lambda texto: (True, "ok", texto)),
    _rotulos.map(lambda rotulo: (False, rotulo, REPROVADAS[rotulo])),
)
#: Resposta do modelo: de 1 a 5 frases, aprovadas e reprovadas em qualquer ordem.
_respostas = st.lists(_frase, min_size=1, max_size=5)


@dataclass
class GatewayDaPropriedade:
    """Devolve a saída do exemplo corrente, sem validar: o chat é que valida (R-14)."""

    saida: Any = None
    chamadas: int = 0

    def completar(self, req: RequisicaoLLM, config: ConfigLLM) -> RespostaLLM:
        self.chamadas += 1
        return RespostaLLM(
            texto="", perfil_usado="simulado-padrao", resposta=None, saida=self.saida
        )


_GATEWAY = GatewayDaPropriedade()
_AMBIENTE: Ambiente | None = None


def _ambiente() -> Ambiente:
    """Um só Ambiente por processo: montar a aplicação custa mais que cada exemplo."""
    global _AMBIENTE
    if _AMBIENTE is None:
        _AMBIENTE = Ambiente(gateway=_GATEWAY)
    return _AMBIENTE


# Feature: olist-frontend-identidade-visual, Property F7: Streaming só com frases validadas
@example([(True, "ok", APROVADAS[0]), (False, "preco_divergente", REPROVADAS["preco_divergente"])])
@example([(False, "pii_email", REPROVADAS["pii_email"])])
@example([(True, "ok", APROVADAS[1]), (True, "ok", APROVADAS[2])])
@settings(max_examples=100, deadline=None, suppress_health_check=SEM_LENTIDAO)
@given(_respostas)
def test_property_f7_streaming_so_com_frases_validadas(
    resposta: list[tuple[bool, str, str]],
) -> None:
    """Para qualquer resposta de chat, toda frase emitida em ``chat.delta`` passou pela validação,
    e quando alguma frase é reprovada, ``chat.fim`` traz ``substituido = true`` com Texto_Padrao.

    Validates: Requirements FE 23.5 (R-14).
    """
    _GATEWAY.saida = {"frases": [texto for _, _, texto in resposta]}
    antes = _GATEWAY.chamadas
    resultado = _ambiente().perguntar("Explique o frete")

    assert resultado.status == 200
    assert _GATEWAY.chamadas == antes + 1, "o modelo simulado precisa ser chamado uma vez"
    eventos = eventos_do(resultado.corpo)
    tipos = [tipo for tipo, _ in eventos]
    deltas = [dados["texto"] for tipo, dados in eventos if tipo == "chat.delta"]
    fim = eventos[-1][1]

    # Frases que o cliente deve receber: as aprovadas antes da primeira reprovada, em ordem.
    esperadas: list[str] = []
    houve_reprovada = False
    for aprovada, _rotulo, texto in resposta:
        if not aprovada:
            houve_reprovada = True
            break
        esperadas.append(texto)
    event(f"reprovada={houve_reprovada}")

    assert tipos == ["chat.delta"] * len(esperadas) + ["chat.fim"]
    assert deltas == esperadas
    for aprovada, _rotulo, texto in resposta:
        if not aprovada:
            assert texto.encode() not in resultado.corpo, "frase reprovada chegou ao cliente"
    # ``deltas == esperadas`` já exclui as frases aprovadas que vinham depois da reprovada.
    if houve_reprovada:
        assert fim["substituido"] is True
        assert fim["texto_final"] == TEXTO_PADRAO
    else:
        assert fim["substituido"] is False
        assert fim["texto_final"] == " ".join(esperadas)
