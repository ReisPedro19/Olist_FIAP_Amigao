"""Property F6: sinais com chave sem PII (tarefa FE 4.6; Req FE 24.4; Req 20.1; R-09).

Tudo roda em Modo_Simulado, sem rede (``tests/conftest.py`` bloqueia sockets), sem credenciais e
sem dado do dataset: toda PII e todo identificador sao sinteticos e plantados pelo gerador.

**Onde a propriedade e verificada.**

- Emissores reais: ``s4_risco_logistico.executar`` (Amigao) e ``aplicar_escalonamento`` do S5
  (Reviews) emitem pelo ``emissor_para`` do Barramento real. A PII plantada fica nas entradas que
  os emissores recebem (cadastro, texto mascarado, observacao do classificador). O sinal aceito
  nao pode carrega-la.
- Qualquer sinal valido dos quatro tipos (``tests/geradores/nucleo.py``), entregue ou enviado a
  Fila de Analise Humana: nenhuma chave de PII em nenhum nivel e o cliente so aparece como
  ``cliente_pseudo`` (``cp1_`` + 32 hexadecimais).
- Rejeicao: sinal com campo de PII, ou com PII no lugar de ``cliente_pseudo``, e rejeitado, nao
  chega a consumidor nem a fila, e o Log_Estruturado e a fila nao repetem o valor plantado.

**Contrato (1.5.0).** ``valor`` e ``evidencias[]`` de ``padrao_recorrente`` tem formato no
contrato. O teste no fim do arquivo afirma que um e-mail no lugar do valor e rejeitado.
"""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from hypothesis import HealthCheck, assume, event, example, given, settings
from hypothesis import strategies as st

from olist.agentes.amigao import s4_risco_logistico as s4
from olist.agentes.amigao.s1_normalizador import ResultadoNormalizacao
from olist.agentes.reviews.s4_roteador_risco import (
    Classificacao,
    LimiaresRoteamento,
    ResultadoRisco,
)
from olist.agentes.reviews.s5_decisor_escalonamento import (
    MOTIVOS_SINAL,
    TermosReviews,
    aplicar_escalonamento,
    decidir_escalonamento,
)
from olist.nucleo.analise_humana import FilaAnaliseHumana, RepositorioAnaliseHumanaEmMemoria
from olist.nucleo.barramento import Barramento
from olist.nucleo.configuracao.carregador import carregar_conjunto
from olist.nucleo.configuracao.recarga import ConfiguracaoViva
from olist.nucleo.configuracao.versoes import RepositorioVersoesEmMemoria, ServicoVersoes
from olist.nucleo.orquestrador import Envelope
from olist.observabilidade.log_estruturado import LogEstruturado, RepositorioLogEmMemoria
from tests.geradores.nucleo import (
    TIPOS_DE_SINAL,
    correlacoes,
    sellers_olist,
    sinais_validos,
    uuids,
)
from tests.geradores.privacidade import pseudonimo_de
from tests.geradores.textos_pii import FRASES, cpfs, emails, nomes, telefones, textos_com_pii
from tests.geradores.ufs import ufs
from tests.relogio import DATA_REFERENCIA_PADRAO

AGORA = datetime(2018, 8, 29, 12, 0, tzinfo=UTC)
CONJUNTO_BASE = carregar_conjunto()
PADRAO_PSEUDO = re.compile(r"cp1_[0-9a-f]{32}")

CONFIG = settings(
    max_examples=100,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)

# ==============================================================================================
# PII sintetica plantada
# ==============================================================================================

#: Nomes de campo que nenhum sinal pode ter (Req 20.1, R-09): identificadores brutos do cliente,
#: endereco, contato, documento, nome e texto de avaliacao.
CHAVES_PROIBIDAS = (
    "customer_id",
    "customer_unique_id",
    "customer_zip_code_prefix",
    "customer_city",
    "customer_state",
    "cep",
    "cidade",
    "email",
    "telefone",
    "cpf",
    "nome",
    "review_comment_message",
    "review_comment_title",
    "texto_avaliacao",
    "comentario",
)
#: Trechos que denunciam campo de PII mesmo com outro nome (``cliente_email``, ``nome_cliente``).
FRAGMENTOS_PROIBIDOS = (
    "customer",
    "zip",
    "cep",
    "email",
    "telefone",
    "phone",
    "cpf",
    "nome",
    "comment",
    "review",
    "cidade",
    "city",
    "avaliacao_texto",
    "texto_avaliacao",
)
#: Unica chave que pode identificar cliente.
CHAVE_DE_CLIENTE = "cliente_pseudo"

_hex32 = st.text("0123456789abcdef", min_size=32, max_size=32)
_ceps = st.tuples(st.integers(1000, 99999), st.integers(0, 999)).map(
    lambda t: f"{t[0]:05d}-{t[1]:03d}"
)
_cidades = st.sampled_from(["sao paulo", "rio de janeiro", "manaus", "porto alegre", "belem"])


@dataclass(frozen=True)
class PIIPlantada:
    """Valores sinteticos plantados, por nome de campo de PII."""

    campos: Mapping[str, str]

    @property
    def valores(self) -> tuple[str, ...]:
        return tuple(self.campos.values())


@st.composite
def pii_plantada(draw: st.DrawFn) -> PIIPlantada:
    """Um valor sintetico para cada campo de PII de ``CHAVES_PROIBIDAS``."""
    avaliacao = draw(textos_com_pii()).texto
    return PIIPlantada(
        {
            "customer_id": draw(_hex32),
            "customer_unique_id": draw(_hex32),
            "customer_zip_code_prefix": draw(_ceps),
            "customer_city": draw(_cidades),
            "customer_state": draw(ufs),
            "cep": draw(_ceps),
            "cidade": draw(_cidades),
            "email": draw(emails),
            "telefone": draw(telefones),
            "cpf": draw(cpfs),
            "nome": draw(nomes),
            "review_comment_message": avaliacao,
            "review_comment_title": avaliacao,
            "texto_avaliacao": avaliacao,
            "comentario": avaliacao,
        }
    )


def _valores_buscaveis(plantada: PIIPlantada) -> tuple[str, ...]:
    """Valores com mais de 4 caracteres: UF (2) e contagens curtas dariam falso positivo."""
    return tuple({v for v in plantada.valores if len(v) > 4})


# ==============================================================================================
# Verificacoes
# ==============================================================================================


def _chaves(obj: Any) -> Iterator[str]:
    """Todas as chaves de objeto, em qualquer nivel."""
    if isinstance(obj, Mapping):
        for chave, valor in obj.items():
            yield str(chave)
            yield from _chaves(valor)
    elif isinstance(obj, list | tuple):
        for item in obj:
            yield from _chaves(item)


def _valores_texto(obj: Any) -> Iterator[str]:
    if isinstance(obj, Mapping):
        for valor in obj.values():
            yield from _valores_texto(valor)
    elif isinstance(obj, list | tuple):
        for item in obj:
            yield from _valores_texto(item)
    elif isinstance(obj, str):
        yield obj


def _afirmar_sem_pii(sinal: Mapping[str, Any], plantada: PIIPlantada | None = None) -> None:
    """Oraculo da Property F6 sobre um sinal aceito pelo Barramento."""
    chaves = [c.lower() for c in _chaves(sinal)]
    assert not set(chaves) & set(CHAVES_PROIBIDAS), chaves
    for chave in chaves:
        assert not any(f in chave for f in FRAGMENTOS_PROIBIDOS), chave
        if "cliente" in chave:
            assert chave == CHAVE_DE_CLIENTE, chave
    payload = sinal["payload"]
    if "cliente_pseudo" in payload:
        assert PADRAO_PSEUDO.fullmatch(payload["cliente_pseudo"]), "cliente_pseudo fora do formato"
    if plantada is not None:
        texto = json.dumps(sinal, ensure_ascii=False, default=str)
        for valor in _valores_buscaveis(plantada):
            assert valor not in texto, "PII plantada chegou ao sinal"


# ==============================================================================================
# Montagem do Barramento, so com falsos em memoria
# ==============================================================================================


@dataclass
class Ambiente:
    barramento: Barramento
    log: LogEstruturado
    fila: FilaAnaliseHumana
    recebidos: dict[str, list[Mapping[str, Any]]] = field(default_factory=dict)

    def ligar(self) -> None:
        for destino in ("detector_atraso", "amigao", "reativacao"):
            self.recebidos[destino] = []
            self.barramento.registrar_consumidor(destino, self.recebidos[destino].append)

    def vazamento_no_registro(self) -> str:
        """Tudo que o Log_Estruturado e a Fila guardaram, como texto."""
        entradas = [repr(e) for e in self.log.consultar()]
        itens = [repr(i) for i in self.fila.listar()]
        return "\n".join(entradas + itens)


def _montar() -> Ambiente:
    viva = ConfiguracaoViva(ServicoVersoes(RepositorioVersoesEmMemoria(), lambda: AGORA))
    viva.iniciar(copy.deepcopy(CONJUNTO_BASE), "teste")
    log = LogEstruturado(RepositorioLogEmMemoria(), lambda: AGORA)
    fila = FilaAnaliseHumana(RepositorioAnaliseHumanaEmMemoria(), log, lambda: AGORA)
    ambiente = Ambiente(Barramento(viva, log, fila), log, fila)
    ambiente.ligar()
    return ambiente


def _envelope(agente: str, seller_id: str, correlacao: str, data: date) -> Envelope:
    return Envelope(
        correlacao=correlacao,
        evento="evento_de_teste",
        agente=agente,
        seller_id=seller_id,
        data_referencia=data,
        versao_config=1,
        modo_simulado=True,
        iniciado_em=AGORA,
    )


# ==============================================================================================
# Emissor real 1: Amigao S4 (risco_logistico_alto)
# ==============================================================================================

LIMIARES_RISCO = s4.LimiaresRisco.de_configuracao(
    prob_atraso_media=0.05, prob_atraso_alta=0.15, rota_alta=30, rota_media=10
)


class _FonteAltoRisco:
    """Fonte falsa: as 27 rotas com todos os pedidos atrasados, entao o agregado e ``alta``."""

    def ler(self, *_: Any, **__: Any) -> list[dict[str, Any]]:
        return []

    def consultar(self, nome: str, parametros: Mapping[str, object]) -> list[dict[str, Any]]:
        assert nome == s4.CONSULTA
        return [
            {
                "uf_destino": uf,
                "n": 40,
                "atrasados": 40,
                "prazo_medio_dias": 12.0,
                "pedidos_categoria": 5,
            }
            for uf in s4.UFS_DESTINO
        ]


def _cadastro_normalizado(
    seller_id: str, id_formulario: str, uf: str, plantada: PIIPlantada
) -> ResultadoNormalizacao:
    """S1 ``valido`` cujo ``original`` traz PII plantada ao lado dos campos do cadastro."""
    original = {
        "seller_id": seller_id,
        "id_formulario": id_formulario,
        "uf_vendedor": uf,
        **plantada.campos,
    }
    return ResultadoNormalizacao(
        status="valido",
        motivo_invalido=None,
        erros=(),
        categoria_canonica="cama_mesa_banho",
        preco_brl="89.90",
        peso_g=500.0,
        dimensoes_cm=(10.0, 10.0, 10.0),
        volume_cm3=1000.0,
        avisos=(),
        original=original,
    )


# Feature: olist-frontend-identidade-visual, Property F6: Sinais com chave sem PII
@CONFIG
@given(
    plantada=pii_plantada(),
    seller_id=sellers_olist,
    id_formulario=uuids,
    uf=ufs,
    validade=st.integers(min_value=0, max_value=400),
    correlacao=correlacoes,
    data=st.dates(min_value=date(2016, 1, 1), max_value=date(2019, 12, 31)),
)
@example(
    plantada=PIIPlantada(
        {c: f"valor-sintetico-{c}" for c in CHAVES_PROIBIDAS} | {"email": "ana.x@example.com"}
    ),
    seller_id="3442f8959a84dea7ee197c632cb2df15",
    id_formulario="3f1c2b4a-5d6e-4f70-8a91-b2c3d4e5f607",
    uf="SP",
    validade=90,
    correlacao="c-1",
    data=DATA_REFERENCIA_PADRAO,
)
def test_f6_sinal_do_amigao_emitido_pelo_s4_real_nao_leva_pii(
    plantada: PIIPlantada,
    seller_id: str,
    id_formulario: str,
    uf: str,
    validade: int,
    correlacao: str,
    data: date,
) -> None:
    # O seller_id tem o formato do dataset (32 hexadecimais) e pode coincidir com um customer_id
    # hexadecimal plantado. Seller não é PII de cliente: descarta o caso, que faria o oráculo acusar
    # o próprio seller_id.
    assume(not any(v in seller_id for v in _valores_buscaveis(plantada)))
    ambiente = _montar()
    emitir = ambiente.barramento.emissor_para(_envelope("amigao", seller_id, correlacao, data))
    resultado = s4.executar(
        _FonteAltoRisco(),
        _cadastro_normalizado(seller_id, id_formulario, uf, plantada),
        data_referencia=data,
        limiares=LIMIARES_RISCO,
        validade_sinal_dias=validade,
        emitir_sinal=emitir,
    )
    assert resultado.sinal_emitido, "o S4 deveria emitir risco_logistico_alto neste cenario"
    (sinal,) = ambiente.recebidos["detector_atraso"]
    assert sinal["tipo"] == "risco_logistico_alto"
    _afirmar_sem_pii(sinal, plantada)
    # O sinal do S4 nem cita cliente (R-09): nenhuma chave de cliente, nem o pseudonimo.
    assert not [c for c in _chaves(sinal) if "cliente" in c.lower()]
    assert not PADRAO_PSEUDO.search(json.dumps(sinal))


# ==============================================================================================
# Emissor real 2: Reviews S5 (atendimento_recentemente_aberto)
# ==============================================================================================

TERMOS = TermosReviews.de_listas(
    critico=["fraude", "processo", "procon"], agressivo=["absurdo", "lixo", "vergonha"]
)
LIMIARES_ROTEAMENTO = LimiaresRoteamento.de_configuracao(
    score_limiar=3, confianca_zera_score=0.5, limiar_duvida_confianca=0.6
)


class _FilaJuridicoFalsa:
    def __init__(self) -> None:
        self.chamadas: list[tuple[str, str]] = []

    def encaminhar(self, caso_id: str, motivo: str) -> None:
        self.chamadas.append((caso_id, motivo))


class _OptOutFalso:
    def __init__(self) -> None:
        self.pseudonimos: list[str] = []

    def registrar(self, cliente_pseudo: str) -> None:
        self.pseudonimos.append(cliente_pseudo)


@st.composite
def _classificacoes(draw: st.DrawFn, observacao: str) -> Classificacao | None:
    if draw(st.booleans()) and draw(st.integers(0, 4)) == 0:
        return None
    return Classificacao(
        motivo=draw(
            st.sampled_from(["atraso", "embalagem", "produto", "frete", "atendimento", "outros"])
        ),
        sentimento=draw(st.sampled_from(["positivo", "neutro", "negativo"])),
        severidade=draw(st.sampled_from(["baixa", "media", "alta"])),
        confianca_clf=draw(st.sampled_from([0.0, 0.3, 0.59, 0.6, 0.61, 0.9, 1.0])),
        contraditorio=draw(st.booleans()),
        tom_agressivo=draw(st.booleans()),
        observacao_curta=observacao,
        origem=draw(st.sampled_from(["regra_proativa", "ia"])),
    )


@st.composite
def _casos_de_reviews(draw: st.DrawFn) -> dict[str, Any]:
    """Caso do Reviews com texto de avaliacao cheio de PII e termos criticos ou agressivos."""
    avaliacao = draw(textos_com_pii())
    termos = draw(
        st.lists(
            st.sampled_from(["fraude", "processo", "procon", "absurdo", "lixo", "vergonha"]),
            max_size=3,
        )
    )
    texto = " ".join([avaliacao.texto, *termos, draw(st.sampled_from(FRASES))])
    unico = draw(_hex32)
    return {
        "texto": texto,
        "customer_unique_id": unico,
        "classificacao": draw(_classificacoes(avaliacao.texto)),
        "risco_alto": draw(st.booleans()),
        "atendimento_aberto": draw(st.booleans()),
        # order_id do caso: prefixo fixo "ca5e" para nao colidir com o customer_unique_id plantado.
        "caso_id": "caso-atraso-ca5e" + draw(_hex32)[4:],
    }


# Feature: olist-frontend-identidade-visual, Property F6: Sinais com chave sem PII
@CONFIG
@given(
    caso=_casos_de_reviews(),
    plantada=pii_plantada(),
    correlacao=correlacoes,
    data=st.dates(min_value=date(2016, 1, 1), max_value=date(2019, 12, 31)),
)
@example(
    caso={
        "texto": "Isso e uma fraude, ana.x@example.com, 000.123.456-00",
        "customer_unique_id": "0123456789abcdef0123456789abcdef",
        "classificacao": None,
        "risco_alto": False,
        "atendimento_aberto": False,
        "caso_id": "caso-atraso-a1b2c3d4e5f60718293a4b5c6d7e8f90",
    },
    plantada=PIIPlantada({"email": "ana.x@example.com", "cpf": "000.123.456-00"}),
    correlacao="c-1",
    data=DATA_REFERENCIA_PADRAO,
)
def test_f6_sinal_do_reviews_emitido_pelo_s5_real_identifica_o_cliente_so_por_pseudonimo(
    caso: dict[str, Any], plantada: PIIPlantada, correlacao: str, data: date
) -> None:
    ambiente = _montar()
    pseudonimo = pseudonimo_de(caso["customer_unique_id"])
    risco = ResultadoRisco(
        score=0,
        risco_alto=caso["risco_alto"],
        classificacao=caso["classificacao"],
    )
    decisao = decidir_escalonamento(
        risco, caso["texto"], caso["atendimento_aberto"], TERMOS, LIMIARES_ROTEAMENTO
    )
    emitir = ambiente.barramento.emissor_para(
        _envelope("reviews_alertas", "seller_001", correlacao, data)
    )
    efeitos = aplicar_escalonamento(
        decisao,
        cliente_pseudo=pseudonimo,
        caso_id=caso["caso_id"],
        emitir_sinal=emitir,
        fila_juridico=_FilaJuridicoFalsa(),
        opt_out=_OptOutFalso(),
    )
    recebidos = ambiente.recebidos["reativacao"]
    cobre_20_4 = any(m in MOTIVOS_SINAL for m in decisao.causas)
    event(f"sinal_emitido={efeitos.sinal_emitido}")
    assert efeitos.sinal_emitido == cobre_20_4
    assert len(recebidos) == (1 if cobre_20_4 else 0)
    # PII do texto de avaliacao, da observacao do classificador e do cadastro nunca chega aqui.
    valores = (*_valores_buscaveis(plantada), caso["customer_unique_id"], caso["texto"])
    for sinal in recebidos:
        assert sinal["tipo"] == "atendimento_recentemente_aberto"
        assert set(sinal["payload"]) == {"cliente_pseudo", "motivo", "caso_id"}
        assert sinal["payload"]["cliente_pseudo"] == pseudonimo
        assert sinal["payload"]["motivo"] in MOTIVOS_SINAL
        _afirmar_sem_pii(sinal, plantada)
        texto_sinal = json.dumps(sinal, ensure_ascii=False)
        for valor in valores:
            assert valor not in texto_sinal
    assert not ambiente.recebidos["detector_atraso"] and not ambiente.recebidos["amigao"]


# ==============================================================================================
# Qualquer sinal valido aceito: os quatro tipos
# ==============================================================================================


# Feature: olist-frontend-identidade-visual, Property F6: Sinais com chave sem PII
@CONFIG
@given(sinal=sinais_validos())
def test_f6_qualquer_sinal_aceito_pelo_barramento_so_identifica_cliente_por_pseudonimo(
    sinal: dict[str, Any],
) -> None:
    ambiente = _montar()
    resultado = ambiente.barramento.emitir(sinal)
    event(f"tipo={sinal['tipo']}")
    assert resultado.status in {"entregue", "fila_analise_humana"}, resultado
    if resultado.status == "fila_analise_humana":
        guardados: list[Mapping[str, Any]] = [i.sinal for i in ambiente.fila.listar()]
    else:
        guardados = [s for lista in ambiente.recebidos.values() for s in lista]
    assert len(guardados) == 1
    for aceito in guardados:
        _afirmar_sem_pii(aceito)
    if sinal["tipo"] == "atendimento_recentemente_aberto":
        assert PADRAO_PSEUDO.fullmatch(guardados[0]["payload"]["cliente_pseudo"])
    else:
        assert not [c for c in _chaves(guardados[0]) if "cliente" in c.lower()]


# ==============================================================================================
# Rejeicao: campo de PII no sinal
# ==============================================================================================


@st.composite
def _sinais_com_pii(draw: st.DrawFn) -> tuple[dict[str, Any], PIIPlantada, str]:
    """Sinal valido com PII plantada: campo extra (no payload ou na raiz), ou PII no lugar de
    ``cliente_pseudo``. Devolve o sinal, a PII plantada e o modo, para o ``event``.
    """
    tipo = draw(st.sampled_from(TIPOS_DE_SINAL))
    sinal = draw(sinais_validos(tipo))
    plantada = draw(pii_plantada())
    campo = draw(st.sampled_from(CHAVES_PROIBIDAS))
    modos = ["campo_no_payload", "campo_na_raiz"]
    if tipo == "atendimento_recentemente_aberto":
        modos.append("pii_no_lugar_do_pseudonimo")
    modo = draw(st.sampled_from(modos))
    if modo == "campo_no_payload":
        sinal["payload"][campo] = plantada.campos[campo]
    elif modo == "campo_na_raiz":
        sinal[campo] = plantada.campos[campo]
    else:
        campo = draw(st.sampled_from(["customer_id", "customer_unique_id", "email", "cpf", "nome"]))
        sinal["payload"]["cliente_pseudo"] = plantada.campos[campo]
    return sinal, PIIPlantada({campo: plantada.campos[campo]}), modo


# Feature: olist-frontend-identidade-visual, Property F6: Sinais com chave sem PII
@CONFIG
@given(caso=_sinais_com_pii())
@example(
    caso=(
        {
            "tipo": "atendimento_recentemente_aberto",
            "origem": "reviews_alertas",
            "destino": "reativacao",
            "payload": {
                "cliente_pseudo": "cp1_0123456789abcdef0123456789abcdef",
                "motivo": "termo_critico",
                "caso_id": "caso-atraso-a1b2c3d4e5f60718293a4b5c6d7e8f90",
                "email": "ana.x@example.com",
            },
            "data_referencia": "2018-08-29",
            "versao_config": 1,
            "correlacao": "c-1",
        },
        PIIPlantada({"email": "ana.x@example.com"}),
        "campo_no_payload",
    )
)
def test_f6_barramento_rejeita_sinal_com_pii_e_nao_vaza_no_registro(
    caso: tuple[dict[str, Any], PIIPlantada, str],
) -> None:
    sinal, plantada, modo = caso
    ambiente = _montar()
    event(f"modo={modo}")
    resultado = ambiente.barramento.emitir(sinal)
    assert resultado.status == "rejeitado", resultado
    assert resultado.motivo == "sinal_fora_do_contrato"
    # Nao chega a consumidor nem a Fila de Analise Humana.
    assert not any(ambiente.recebidos.values())
    assert ambiente.fila.listar() == []
    # O motivo fica no log, sem o valor plantado.
    eventos = [e.evento for e in ambiente.log.reconstituir(sinal["correlacao"])]
    assert eventos == ["sinal_rejeitado"]
    registrado = ambiente.vazamento_no_registro()
    for valor in plantada.valores:
        assert valor not in registrado, "PII plantada vazou para o log ou para a fila"


# ==============================================================================================
# Contrato 1.5.0: campos de texto livre de padrao_recorrente nao aceitam PII
# ==============================================================================================


def test_f6_valor_de_padrao_recorrente_com_email_e_rejeitado() -> None:
    ambiente = _montar()
    sinal = {
        "tipo": "padrao_recorrente",
        "origem": "reviews_alertas",
        "destino": "humano",
        "payload": {
            "origem": "reviews_alertas",
            "dimensao": "seller",
            "valor": "ana.x@example.com",
            "contagem": 6,
            "janela_dias": 30,
            "limiar": 5,
            "evidencias": ["caso-atraso-a1b2c3d4e5f60718293a4b5c6d7e8f90"],
        },
        "data_referencia": "2018-08-29",
        "versao_config": 1,
        "correlacao": "c-1",
    }
    assert ambiente.barramento.emitir(sinal).status == "rejeitado"
