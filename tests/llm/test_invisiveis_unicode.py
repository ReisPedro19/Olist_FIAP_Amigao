"""Definição única de caractere invisível (achados 42 e 43 da revisão de segurança, Sprint 2).

Gera os caracteres da definição (``padroes_pii.eh_invisivel``) por faixa Unicode e prova que cada
um é pego nos guardrails (termo proibido, e-mail), em ``neutralizar`` e no Mascarador_PII (CPF,
telefone). Textos sintéticos.
"""

from __future__ import annotations

import unicodedata

import pytest

from olist.agentes.comum.mascarador_pii import MASCARA, mascarar_texto
from olist.llm.delimitacao import neutralizar
from olist.llm.guardrails import (
    ConfigGuardrails,
    limpar_texto,
    tem_caractere_invisivel,
    termos_encontrados,
    validar_saida,
    validar_texto,
)
from olist.observabilidade.padroes_pii import (
    categorias_de_pii,
    eh_invisivel,
    remover_invisiveis,
    tem_invisivel,
)

CONFIG = ConfigGuardrails(termos_proibidos=("garantido", "reembolso total"))


def _faixas() -> list[tuple[int, int]]:
    achados = [
        cp
        for cp in range(0x110000)
        if not 0xD800 <= cp <= 0xDFFF and eh_invisivel(chr(cp)) and unicodedata.category(chr(cp))
    ]
    faixas: list[tuple[int, int]] = []
    for cp in achados:
        if faixas and cp == faixas[-1][1] + 1:
            faixas[-1] = (faixas[-1][0], cp)
        else:
            faixas.append((cp, cp))
    return faixas


FAIXAS = _faixas()
# um caractere só é "espaço comum depois de NFKC" quando vira espaço: é o caso do NBSP e de U+2000
_MAPEIA_PARA_ESPACO = lambda c: unicodedata.normalize("NFKC", c).strip() == ""  # noqa: E731


def _caracteres(faixa: tuple[int, int]) -> list[str]:
    ini, fim = faixa
    return [chr(cp) for cp in range(ini, fim + 1)]


def _id(faixa: tuple[int, int]) -> str:
    ini, fim = faixa
    return f"U+{ini:04X}" if ini == fim else f"U+{ini:04X}-U+{fim:04X}"


def test_definicao_cobre_as_classes_pedidas() -> None:
    cobertos = {cp for ini, fim in FAIXAS for cp in range(ini, fim + 1)}
    obrigatorios = {0x115F, 0x1160, 0x3164, 0xFFA0, 0x2800, 0x180E, 0x034F, 0x200B, 0x00AD, 0x0000}
    obrigatorios |= set(range(0x2060, 0x2070)) | set(range(0xFE00, 0xFE10))
    obrigatorios |= set(range(0xE0000, 0xE0080)) | {0x00A0, 0x2028, 0x2029, 0x3000, 0x1680}
    assert obrigatorios <= cobertos
    for c in " \n\t":
        assert not eh_invisivel(c)


@pytest.mark.parametrize("faixa", FAIXAS, ids=_id)
def test_cada_invisivel_e_pego_nos_guardrails(faixa: tuple[int, int]) -> None:
    for c in _caracteres(faixa):
        assert tem_caractere_invisivel(f"texto{c}normal"), hex(ord(c))
        for texto in (f"gar{c}antido", f"joao@gma{c}il.com", f"reembolso{c}total"):
            assert not validar_texto(texto, None, CONFIG).aprovado, (hex(ord(c)), texto)
        assert not validar_saida(
            f'{{"t": "gar{c}antido"}}', esquema={"type": "object"}, config=CONFIG
        ).aprovado
        assert c not in neutralizar(f"a{c}b") or c in "\n\t"
        if _MAPEIA_PARA_ESPACO(c):
            continue
        assert limpar_texto(f"gar{c}antido") == "garantido", hex(ord(c))
        assert termos_encontrados(f"gar{c}antido", CONFIG.termos_proibidos), hex(ord(c))
        assert "email" in categorias_de_pii(limpar_texto(f"joao@gma{c}il.com")), hex(ord(c))
        assert "email" in categorias_de_pii(limpar_texto(f"joao@gmail{c}.com")), hex(ord(c))


@pytest.mark.parametrize("faixa", FAIXAS, ids=_id)
def test_cada_invisivel_nao_esconde_pii_do_mascarador(faixa: tuple[int, int]) -> None:
    for c in _caracteres(faixa):
        if _MAPEIA_PARA_ESPACO(c):
            continue  # vira espaço comum (NFKC), tratado pelos padrões que aceitam espaço
        cpf = mascarar_texto(f"meu cpf 123.456{c}.789-09 ok")
        assert "789" not in cpf and "123" not in cpf, hex(ord(c))
        fone = mascarar_texto(f"ligue (11) 9999{c}9-8888 ok")
        assert "8888" not in fone and "9999" not in fone, hex(ord(c))
        email = mascarar_texto(f"escreva joao@gma{c}il.com ok")
        assert "gmail" not in email and "gma" not in email, hex(ord(c))
        assert MASCARA in cpf


def test_marca_de_combinacao_sem_base_visivel_e_invisivel_e_com_base_nao() -> None:
    assert tem_invisivel("\u0301a")  # sem base, no início
    assert tem_invisivel("a \u0301b")  # depois de espaço
    assert tem_invisivel("a\u034fb")  # U+034F, mesmo com base
    assert remover_invisiveis("a\u0301b") == "a\u0301b"  # acento decomposto legítimo
    assert not tem_caractere_invisivel("ação, não é útil: a\u0301 e\u0302")


@pytest.mark.parametrize(
    ("homoglifo", "letra"),
    [("\u0131", "i"), ("\u0261", "g"), ("\u017f", "s"), ("\u212a", "k"), ("\uff47", "g")],
)
def test_homoglifos_viram_letra_latina(homoglifo: str, letra: str) -> None:
    assert limpar_texto(homoglifo).lower() == letra


def test_homoglifo_i_sem_ponto_nao_derrota_termo() -> None:
    assert not validar_texto("garant\u0131do", None, CONFIG).aprovado


def test_letras_de_largura_parcial_e_pequenas_viram_ascii() -> None:
    assert limpar_texto("\uff47\uff41\uff52\uff41\uff4e\uff54\uff49\uff44\uff4f") == "garantido"
    assert limpar_texto("\ufe50") != ""  # sinal pequeno: só confere que não some
    assert not validar_texto("\uff47arantido", None, CONFIG).aprovado


def test_emoji_legitimo_e_texto_acentuado_nao_sao_reprovados() -> None:
    permitido = ConfigGuardrails(emojis_permitidos=True)
    for texto in (
        "Obrigado \U0001f600",
        "\u2764\ufe0f",
        "\U0001f468\u200d\U0001f469\u200d\U0001f467",
        "#\ufe0f\u20e3",
    ):
        assert not tem_caractere_invisivel(texto, emojis_permitidos=True), texto
        assert validar_texto(texto, None, permitido).aprovado, texto
    assert tem_caractere_invisivel("\u2764\ufe0f")  # sem emojis permitidos, reprova
    normal = "Seu pedido já está a caminho: ação, coração e pão. Até logo!\nObrigado."
    assert not tem_caractere_invisivel(normal)
    assert validar_texto(normal, None, ConfigGuardrails()).aprovado


@pytest.mark.parametrize("numero", ["1e999", "1E400", "-1e999", "[1e999]"])
def test_numero_nao_finito_e_json_invalido(numero: str) -> None:
    corpo = numero if numero.startswith("[") else f'{{"a": {numero}}}'
    resultado = validar_saida(corpo, esquema={"type": ["object", "array"]})
    assert not resultado.aprovado
    assert [f.regra for f in resultado.falhas] == ["json_invalido"]
