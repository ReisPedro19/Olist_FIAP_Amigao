"""Divide a suíte rápida do pytest em partes para os jobs paralelos do CI.

Decisão e medições: ``docs/decisoes/ci-suite-rapida-em-partes.md``. Sem dependência nova
(pytest-xdist foi rejeitado): cada parte é um job da matrix ``testes`` do ``ci.yml``, que roda
``pytest -m "not dataset"`` só sobre os arquivos da parte.

Regra de atribuição: cada arquivo de teste de ``tests/`` vai para a parte cujo caminho em
``PARTES`` é o mais específico (mais longo) que o contém. Um arquivo que nenhum caminho cobre vai
para a parte ``RESTO``. Assim, todo arquivo cai em exatamente uma parte, inclusive os novos.

Uso, da raiz do repositório:

- ``python scripts/partes_testes.py --parte N``: imprime os arquivos da parte N, um por linha;
- ``python scripts/partes_testes.py --conferir``: falha se um caminho de ``PARTES`` não existe,
  se aparece em duas partes, se uma parte fica vazia ou se um arquivo de teste fica fora;
- ``python scripts/partes_testes.py --conferir-coleta``: além disso, roda
  ``pytest --collect-only`` na suíte inteira e em cada parte e falha se a união das partes não
  coletar exatamente os mesmos testes.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PASTA_TESTES = "tests"
MARCADOR = "not dataset"

# Pesos medidos com `--junitxml` local (profile `ci`), em segundos; o CI leva cerca de 2 vezes
# mais. Total 641 s; alvo de cerca de 160 s por parte. Ver a nota de decisão.
PARTES: dict[int, tuple[str, ...]] = {
    # 154 s: os três arquivos de propriedade mais lentos.
    1: (
        "tests/propriedades/test_reativacao_deterministico.py",
        "tests/propriedades/test_admin_console.py",
        "tests/propriedades/test_consulta_log.py",
    ),
    # 171 s: o restante de tests/propriedades (os arquivos das partes 1 e 3 saem por serem
    # caminhos mais específicos).
    2: ("tests/propriedades",),
    # 158 s.
    3: (
        "tests/agentes",
        "tests/exemplos",
        "tests/integracao",
        "tests/propriedades/test_carga_csv.py",
    ),
    # 158 s: api, contrato, dados e o resto (pastas e arquivos novos caem aqui).
    4: (),
}
RESTO = 4


def arquivos_de_teste(raiz: Path = RAIZ) -> list[str]:
    """Arquivos que o pytest coleta em ``tests/`` (padrão ``python_files``), em POSIX."""
    base = raiz / PASTA_TESTES
    achados = {*base.rglob("test_*.py"), *base.rglob("*_test.py")}
    return sorted(p.relative_to(raiz).as_posix() for p in achados)


def _contem(caminho: str, arquivo: str) -> bool:
    return arquivo == caminho or arquivo.startswith(caminho.rstrip("/") + "/")


def parte_do_arquivo(arquivo: str) -> int:
    """Parte do arquivo: a do caminho mais específico que o contém, ou ``RESTO``."""
    melhor, tamanho = RESTO, -1
    for numero, caminhos in PARTES.items():
        for caminho in caminhos:
            if _contem(caminho, arquivo) and len(caminho) > tamanho:
                melhor, tamanho = numero, len(caminho)
    return melhor


def dividir(arquivos: list[str]) -> dict[int, list[str]]:
    partes: dict[int, list[str]] = {numero: [] for numero in PARTES}
    for arquivo in arquivos:
        partes[parte_do_arquivo(arquivo)].append(arquivo)
    return partes


def problemas(raiz: Path = RAIZ) -> list[str]:
    """Erros de configuração de ``PARTES``; lista vazia quando está tudo certo."""
    erros: list[str] = []
    vistos: dict[str, int] = {}
    for numero, caminhos in PARTES.items():
        for caminho in caminhos:
            if not (raiz / caminho).exists():
                erros.append(f"parte {numero}: caminho inexistente {caminho!r}")
            if caminho in vistos:
                erros.append(f"{caminho!r} aparece nas partes {vistos[caminho]} e {numero}")
            vistos[caminho] = numero
    arquivos = arquivos_de_teste(raiz)
    partes = dividir(arquivos)
    for numero, lista in partes.items():
        if not lista:
            erros.append(f"parte {numero} sem nenhum arquivo de teste")
    distribuidos = sorted(a for lista in partes.values() for a in lista)
    if distribuidos != arquivos:
        erros.append("a união das partes difere dos arquivos de teste de tests/")
    return erros


def _coletar(alvos: list[str]) -> set[str]:
    comando = [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"]
    comando += ["-m", MARCADOR, *alvos]
    # Comando fixo, sem shell; os alvos vêm de arquivos_de_teste().
    saida = subprocess.run(comando, cwd=RAIZ, capture_output=True, text=True, check=False)
    if saida.returncode != 0:
        raise SystemExit(f"falha na coleta de {alvos or 'tests/'}:\n{saida.stdout}{saida.stderr}")
    return {linha for linha in saida.stdout.splitlines() if "::" in linha}


def conferir_coleta() -> list[str]:
    inteira = _coletar([])
    erros: list[str] = []
    uniao: set[str] = set()
    for numero, lista in dividir(arquivos_de_teste()).items():
        ids = _coletar(lista)
        repetidos = uniao & ids
        if repetidos:
            erros.append(f"parte {numero} repete {len(repetidos)} testes de outra parte")
        uniao |= ids
        print(f"parte {numero}: {len(lista)} arquivos, {len(ids)} testes")
    print(f"suíte inteira: {len(inteira)} testes; união das partes: {len(uniao)} testes")
    if uniao != inteira:
        faltam, sobram = len(inteira - uniao), len(uniao - inteira)
        erros.append(f"união das partes difere da suíte: {faltam} faltam, {sobram} sobram")
    return erros


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    grupo = parser.add_mutually_exclusive_group(required=True)
    grupo.add_argument("--parte", type=int, choices=sorted(PARTES))
    grupo.add_argument("--conferir", action="store_true")
    grupo.add_argument("--conferir-coleta", action="store_true")
    args = parser.parse_args(argv)
    if args.parte is not None:
        print("\n".join(dividir(arquivos_de_teste())[args.parte]))
        return 0
    erros = problemas()
    if not erros and args.conferir_coleta:
        erros = conferir_coleta()
    for erro in erros:
        print(f"ERRO: {erro}", file=sys.stderr)
    if not erros:
        print("ok: todo arquivo de tests/ está em exatamente uma parte")
    return 1 if erros else 0


if __name__ == "__main__":
    raise SystemExit(main())
