"""Amigão S1 Normalizador: Subagente_Regra, determinístico, sem LLM e sem SQL (Req 3).

Contrato de saída: ``contratos/subagentes/amigao_s1_normalizador.json`` (com ``erros`` por campo,
R-02). Requisitos: 3.1, 3.2, 3.4, 3.5, 3.6, 3.7, 3.8, 3.9, 3.10, 3.11, 3.12, 3.14.

**Entrada e saída.** ``normalizar`` recebe o ``FormularioCadastro`` e devolve um
``ResultadoNormalizacao``. Campo ausente ou de tipo errado (Req 3.1) levanta
``ErroFormulario`` com a lista ``[{campo, motivo}]``: é falha de contrato da entrada, e a
API_Painel a responde como erro de validação. Preço não positivo e UF inválida (Req 3.8, 3.9) são
decididos aqui e saem como status ``invalido``, porque o esquema do evento só confere tipos.

**Status.** ``invalido`` (preço ou UF) vem antes de ``categoria_nao_mapeada`` (Req 3.4). ``erros``
lista todo problema de domínio encontrado, na ordem categoria, preço, UF. ``motivo_invalido`` é o
primeiro entre preço e UF. Nos dois status que interrompem a cadeia, ``volume_cm3`` é nulo e
``avisos`` fica vazio.

**Dimensões.** Peso em gramas e dimensões em centímetros, como informados. Valor nulo, negativo
ou não finito de peso ou de dimensão vira ``None`` na saída e gera ``dimensao_ausente`` (Req 3.14).
Isso não é falha. O volume é ``altura * largura * comprimento / fator`` (Req 3.6). Sem dimensão ou
com fator ausente, zero ou negativo, o volume é nulo. Fator indefinido gera ``cubagem_indefinida``
(Req 3.7). Os valores originais ficam intactos em ``original`` (Req 3.10).

**Dependências por injeção.** ``agentes`` não importa ``dados.categoria_canonica`` nem
``nucleo.configuracao`` (ADR-003). Quem monta a aplicação passa ``mapear`` (por exemplo
``TabelaCategorias.mapear``, Req 3.3) e o ``fator_cubagem`` lido da configuração efetiva do Amigão
(``parametros_amigao.fator_cubagem``, Req 48.2). Nenhum limiar é literal neste módulo.

**Idempotência (Req 3.11).** ``Normalizador`` guarda o resultado por ``id_formulario`` e o devolve
sem reprocessar. O cache é limitado (as entradas mais antigas saem). Mesmo depois de sair, o
reprocesso do mesmo formulário dá o mesmo resultado, porque a função é pura.

Sem relógio e sem data atual: nada aqui depende de tempo.
"""

from __future__ import annotations

import math
import threading
from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, localcontext
from typing import Any, Final, Literal

Status = Literal["valido", "com_avisos", "invalido", "categoria_nao_mapeada"]
MotivoInvalido = Literal["preco_nao_positivo", "uf_invalida"]
Aviso = Literal["cubagem_indefinida", "dimensao_ausente"]
Mapeador = Callable[[str | None], str | None]

#: As 27 UFs do Brasil (26 estados e o Distrito Federal).
UFS_VALIDAS: Final[frozenset[str]] = frozenset(
    {
        *("AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO"),
        *("MA", "MT", "MS", "MG", "PA", "PB", "PR", "PE", "PI"),
        *("RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO"),
    }
)

#: Req 3.12: coluna do Dataset_Olist para o campo do cadastro.
CAMPOS_DATASET_PARA_CADASTRO: Final[Mapping[str, str]] = {
    "product_weight_g": "peso_g",
    "product_length_cm": "comprimento_cm",
    "product_height_cm": "altura_cm",
    "product_width_cm": "largura_cm",
}
#: Req 3.13: nomes do Dataset_Olist que mantêm a grafia "lenght" (não são campos do cadastro).
NOMES_DATASET_COM_GRAFIA_ORIGINAL: Final[tuple[str, ...]] = (
    "product_name_lenght",
    "product_description_lenght",
)

CAMPOS_OBRIGATORIOS: Final[tuple[str, ...]] = (
    "id_formulario",
    "seller_id",
    "categoria",
    "preco",
    "peso_g",
    "altura_cm",
    "largura_cm",
    "comprimento_cm",
    "uf_vendedor",
)
_CAMPOS_MEDIDA: Final[tuple[str, ...]] = ("peso_g", "altura_cm", "largura_cm", "comprimento_cm")
_CAMPOS_TEXTO: Final[tuple[str, ...]] = ("id_formulario", "seller_id", "categoria", "uf_vendedor")
_CASAS: Final = Decimal("0.01")


class ErroFormulario(ValueError):
    """Campo ausente ou de tipo errado no formulário (Req 3.1).

    ``erros`` é uma lista de ``{campo, motivo}`` com ``motivo`` em ``campo_ausente`` ou
    ``tipo_invalido``. A mensagem cita só nomes de campo, nunca o valor recebido.
    """

    def __init__(self, erros: list[dict[str, str]]) -> None:
        campos = ", ".join(e["campo"] for e in erros)
        super().__init__(f"Formulário de cadastro inválido nos campos: {campos}.")
        self.erros = erros


@dataclass(frozen=True)
class ResultadoNormalizacao:
    """Saída do S1, no formato de ``contratos/subagentes/amigao_s1_normalizador.json``."""

    status: Status
    motivo_invalido: MotivoInvalido | None
    erros: tuple[tuple[str, str], ...]
    categoria_canonica: str | None
    preco_brl: str | None
    peso_g: float | None
    dimensoes_cm: tuple[float | None, float | None, float | None]  # altura, largura, comprimento
    volume_cm3: float | None
    avisos: tuple[Aviso, ...]
    original: Mapping[str, Any] = field(repr=False)

    @property
    def interrompe_cadeia(self) -> bool:
        """``invalido`` e ``categoria_nao_mapeada`` vão direto ao Montador (Req 3.4)."""
        return self.status in ("invalido", "categoria_nao_mapeada")

    def como_dict(self) -> dict[str, Any]:
        a, largura, c = self.dimensoes_cm
        return {
            "status": self.status,
            "motivo_invalido": self.motivo_invalido,
            "erros": [{"campo": campo, "motivo": motivo} for campo, motivo in self.erros],
            "categoria_canonica": self.categoria_canonica,
            "preco_brl": self.preco_brl,
            "peso_g": self.peso_g,
            "dimensoes_cm": {"a": a, "l": largura, "c": c},
            "volume_cm3": self.volume_cm3,
            "avisos": list(self.avisos),
            "original": dict(self.original),
        }


@dataclass(frozen=True)
class DimensoesNormalizadas:
    """Peso, dimensões, volume e avisos de um cadastro ou de um produto do dataset."""

    peso_g: float | None
    altura_cm: float | None
    largura_cm: float | None
    comprimento_cm: float | None
    volume_cm3: float | None
    avisos: tuple[Aviso, ...]

    @property
    def na_faixa_cubagem(self) -> bool:
        """Falso quando falta peso ou dimensão: o produto fica fora da faixa de cubagem (3.14)."""
        return "dimensao_ausente" not in self.avisos


def _numero(valor: object) -> bool:
    return isinstance(valor, int | float) and not isinstance(valor, bool)


def _medida(valor: object) -> float | None:
    """Medida utilizável (finita e não negativa), ou ``None`` quando ausente ou inválida."""
    if valor is None or not _numero(valor):
        return None
    numero = float(valor)  # type: ignore[arg-type]
    if not math.isfinite(numero) or numero < 0:
        return None
    return numero


def _preservar(original: object, normalizado: float | None) -> float | None:
    """Mantém o ``int`` informado, para a saída não trocar ``1200`` por ``1200.0``."""
    if normalizado is None:
        return None
    return original if isinstance(original, int) else normalizado


def normalizar_dimensoes(
    peso_g: object,
    altura_cm: object,
    largura_cm: object,
    comprimento_cm: object,
    fator_cubagem: float | None,
) -> DimensoesNormalizadas:
    """Padroniza peso (g) e dimensões (cm) e calcula o volume em cm³ (Req 3.5, 3.6, 3.7, 3.14)."""
    brutos = (peso_g, altura_cm, largura_cm, comprimento_cm)
    peso, alt, lar, comp = (_preservar(b, _medida(b)) for b in brutos)
    avisos: list[Aviso] = []
    if None in (peso, alt, lar, comp):
        avisos.append("dimensao_ausente")
    fator_ok = fator_cubagem is not None and math.isfinite(fator_cubagem) and fator_cubagem > 0
    if not fator_ok:
        avisos.append("cubagem_indefinida")
    volume: float | None = None
    if fator_ok and alt is not None and lar is not None and comp is not None:
        assert fator_cubagem is not None
        volume = alt * lar * comp / fator_cubagem
    return DimensoesNormalizadas(peso, alt, lar, comp, volume, tuple(avisos))


def normalizar_produto_dataset(
    linha: Mapping[str, Any], fator_cubagem: float | None
) -> DimensoesNormalizadas:
    """Mapeia as colunas ``product_*`` do Dataset_Olist para o cadastro (Req 3.12, 3.14).

    Peso ou dimensão nulo gera ``dimensao_ausente`` e ``na_faixa_cubagem`` falso.
    """
    return normalizar_dimensoes(
        linha.get("product_weight_g"),
        linha.get("product_height_cm"),
        linha.get("product_width_cm"),
        linha.get("product_length_cm"),
        fator_cubagem,
    )


def _validar_entrada(formulario: Mapping[str, Any]) -> None:
    """Presença e tipo de cada campo (Req 3.1). Levanta ``ErroFormulario``."""
    erros: list[dict[str, str]] = []
    for campo in CAMPOS_OBRIGATORIOS:
        if campo not in formulario:
            erros.append({"campo": campo, "motivo": "campo_ausente"})
            continue
        valor = formulario[campo]
        if campo == "uf_vendedor":  # texto vazio é UF inválida (domínio), não erro de tipo
            correto = isinstance(valor, str)
        elif campo in _CAMPOS_TEXTO:
            correto = isinstance(valor, str) and bool(valor.strip())
        elif campo == "preco":
            correto = _numero(valor)
        else:  # medidas: o valor nulo é "ausente" e gera aviso, não erro
            correto = valor is None or _numero(valor)
        if not correto:
            erros.append({"campo": campo, "motivo": "tipo_invalido"})
    rascunho = formulario.get("rascunho_cadastro_id")
    if rascunho is not None and not isinstance(rascunho, str):
        erros.append({"campo": "rascunho_cadastro_id", "motivo": "tipo_invalido"})
    if erros:
        raise ErroFormulario(erros)


def _formatar_preco(preco: float) -> str | None:
    """Preço em BRL com duas casas (Req 3.5). ``None`` quando não é número finito."""
    if not math.isfinite(preco):
        return None
    # repr() evita o ruído binário: 89.9 vira Decimal("89.9"), não 89.900000000000005684...
    bruto = Decimal(repr(float(preco)))
    # A precisão padrão (28 dígitos) não comporta um preço como 1e30 com duas casas, e quantize
    # levantaria InvalidOperation. O contexto local tem os dígitos da parte inteira mais folga.
    with localcontext() as ctx:
        ctx.prec = max(ctx.prec, bruto.adjusted() + 1 + 2 + 2)
        valor = bruto.quantize(_CASAS, rounding=ROUND_HALF_UP)
    return format(valor, "f")


def normalizar(
    formulario: Mapping[str, Any],
    *,
    fator_cubagem: float | None,
    mapear: Mapeador,
) -> ResultadoNormalizacao:
    """Valida e padroniza o cadastro. Função pura: a mesma entrada dá o mesmo resultado."""
    _validar_entrada(formulario)
    original = {k: formulario[k] for k in formulario}

    categoria = mapear(formulario["categoria"])
    preco = float(formulario["preco"])
    preco_brl = _formatar_preco(preco)
    uf = formulario["uf_vendedor"].strip().upper()

    erros: list[tuple[str, str]] = []
    if categoria is None:
        erros.append(("categoria", "categoria_nao_mapeada"))
    # Preço positivo que arredonda para 0,00 (por exemplo 0,004) também é inválido: o preço que
    # segue para o S2 e o S3 é o arredondado, e eles exigem preço positivo (Req 3.5).
    preco_ruim = (
        not math.isfinite(preco) or preco <= 0 or preco_brl is None or Decimal(preco_brl) <= 0
    )
    if preco_ruim:
        erros.append(("preco", "preco_nao_positivo"))
    if uf not in UFS_VALIDAS:
        erros.append(("uf_vendedor", "uf_invalida"))

    motivo: MotivoInvalido | None = None
    if preco_ruim:
        motivo = "preco_nao_positivo"
    elif uf not in UFS_VALIDAS:
        motivo = "uf_invalida"

    medidas = normalizar_dimensoes(
        formulario["peso_g"],
        formulario["altura_cm"],
        formulario["largura_cm"],
        formulario["comprimento_cm"],
        fator_cubagem,
    )
    status: Status
    if motivo is not None:
        status = "invalido"
    elif categoria is None:
        status = "categoria_nao_mapeada"
    else:
        status = "com_avisos" if medidas.avisos else "valido"
    interrompido = status in ("invalido", "categoria_nao_mapeada")
    return ResultadoNormalizacao(
        status=status,
        motivo_invalido=motivo,
        erros=tuple(erros),
        categoria_canonica=categoria,
        preco_brl=preco_brl,
        peso_g=medidas.peso_g,
        dimensoes_cm=(medidas.altura_cm, medidas.largura_cm, medidas.comprimento_cm),
        volume_cm3=None if interrompido else medidas.volume_cm3,
        avisos=() if interrompido else medidas.avisos,
        original=original,
    )


class Normalizador:
    """S1 com idempotência por ``id_formulario`` (Req 3.11).

    O mesmo ``id_formulario`` devolve o resultado já calculado, sem reprocessar e sem reler
    ``fator_cubagem`` nem ``mapear``. Formulário inválido na entrada (``ErroFormulario``) não
    entra no cache.
    """

    def __init__(self, mapear: Mapeador, *, max_entradas: int = 10_000) -> None:
        if max_entradas < 1:
            raise ValueError("max_entradas deve ser positivo.")
        self._mapear = mapear
        self._max = max_entradas
        self._cache: OrderedDict[str, ResultadoNormalizacao] = OrderedDict()
        self._trava = threading.Lock()

    def executar(
        self, formulario: Mapping[str, Any], *, fator_cubagem: float | None
    ) -> ResultadoNormalizacao:
        id_formulario = formulario.get("id_formulario")
        chave = id_formulario if isinstance(id_formulario, str) else None
        if chave is not None:
            with self._trava:
                guardado = self._cache.get(chave)
                if guardado is not None:
                    self._cache.move_to_end(chave)
                    return guardado
        resultado = normalizar(formulario, fator_cubagem=fator_cubagem, mapear=self._mapear)
        with self._trava:
            existente = self._cache.setdefault(resultado.original["id_formulario"], resultado)
            self._cache.move_to_end(resultado.original["id_formulario"])
            while len(self._cache) > self._max:
                self._cache.popitem(last=False)
        return existente
