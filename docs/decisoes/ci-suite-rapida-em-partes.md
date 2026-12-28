# Suíte rápida do CI em partes paralelas

Branch `chore/ci-suite-rapida-em-partes` · Dono: `devops` · Revisão: `qa-testes` e `arquiteto-python` (estrutura do CI).

## Problema

O job "Lint, tipos e testes rápidos" do `.github/workflows/ci.yml` rodava lint, mypy e os cerca de 6.900 testes de `pytest -m "not dataset"` em sequência. Na Sprint 7, os jobs que passaram levaram de 21 a 27 min, e quatro PRs foram cancelados entre 30,1 e 30,3 min (limite de `timeout-minutes: 30`) sem nenhum teste falhar.

## Decisão

- Um job `qualidade` ("Lint, tipos e conferência das partes") roda ruff, ruff-format, mypy e `scripts/partes_testes.py --conferir-coleta`. O bandit e o pip-audit continuam no job `seguranca-codigo`.
- Uma matrix `testes` ("Testes rápidos (parte N/4)") roda o pytest em quatro partes paralelas, com `fail-fast: false` e `timeout-minutes: 30` em cada uma. O marcador (`-m "not dataset"`) e as variáveis (`UV_PYTHON`, `UV_FROZEN`, `HYPOTHESIS_PROFILE=ci`) são os mesmos de antes. Cada parte usa `-p no:cacheprovider` para não depender de cache entre execuções.
- O job `rapido` mantém o nome "Lint, tipos e testes rápidos". Ele depende de `qualidade` e `testes`, roda com `if: always()` e só passa se os dois passarem. Hoje a `main` não tem branch protection nem rulesets (`gh api .../branches/main` devolve `protected: false`, e `.../rulesets` vem vazio), então nenhum check obrigatório muda. Se a proteção for ligada depois, basta exigir esse nome.
- Sem dependência nova. O pytest-xdist já tinha sido rejeitado por esse motivo, e a regra continua.

## Divisão

As partes ficam em `PARTES`, em `scripts/partes_testes.py`. Cada arquivo de teste vai para a parte cujo caminho é o mais específico que o contém. Um arquivo que nenhum caminho cobre (pasta nova, arquivo na raiz de `tests/`) vai para a parte 4. Os pesos são a soma dos tempos por arquivo do `--junitxml` de uma execução local com o profile `ci` (641 s no total). O CI leva cerca de 2 vezes mais.

| Parte | Conteúdo | Arquivos | Testes | Tempo local |
|---|---|---|---|---|
| 1 | `tests/propriedades/test_reativacao_deterministico.py` (74 s), `test_admin_console.py` (54 s) e `test_consulta_log.py` (26 s) | 3 | 15 | 154 s |
| 2 | o restante de `tests/propriedades` | 35 | 172 | 171 s |
| 3 | `tests/agentes`, `tests/exemplos`, `tests/integracao` e `tests/propriedades/test_carga_csv.py` | 80 | 3.363 | 158 s |
| 4 | o resto: `api`, `contrato`, `dados`, `nucleo`, `llm`, `composicao`, `arquitetura`, `fumaca`, `observabilidade` e os arquivos da raiz | 109 | 3.384 | 158 s |

A contagem de testes engana: `tests/propriedades` tem só 194 testes, mas leva 56% do tempo (Hypothesis com 100 exemplos ou mais), por isso foi dividida por arquivo.

## Garantia de cobertura

- `scripts/partes_testes.py --conferir` falha se um caminho de `PARTES` não existe, se aparece em duas partes, se uma parte fica vazia ou se a união das partes difere dos arquivos `test_*.py` e `*_test.py` de `tests/`.
- `--conferir-coleta` faz o mesmo e roda `pytest --collect-only -m "not dataset"` na suíte inteira e em cada parte. Falha se a união não coletar exatamente os mesmos IDs de teste ou se um teste aparecer em duas partes. Roda no job `qualidade`.
- `tests/arquitetura/test_partes_ci.py` repete a conferência estática na suíte.
- O passo de pytest falha se a parte vier vazia, porque `pytest` sem argumentos rodaria a suíte inteira.

## Manutenção

Quando uma parte passar de cerca de 15 min no CI, mova um arquivo ou pasta para outra parte em `PARTES` e atualize esta tabela. Para medir: `pytest -m "not dataset" -p no:cacheprovider --junitxml=tempos.xml` e somar `time` por arquivo, ou `pytest --durations=0`.
