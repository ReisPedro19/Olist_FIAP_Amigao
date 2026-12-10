# Olist Intelligent Marketplace, Fase 2

Plataforma de agentes de IA para sellers da Olist: Amigão (cadastro e precificação), Reviews e Alertas, e Olist Plus (Mercado e Reativação). Roda localmente em Sandbox, em Modo_Simulado e com os CSVs de `Database_Olist/`, sem rede e sem credenciais.

> Estado: esqueleto do repositório (Sprint 0). A stack é a recomendação provisória do ADR-001 (Python, uv, FastAPI, DuckDB) e depende do aceite do gate 1.5. API, Carga_CSV e agentes ainda não existem.

## Pré-requisitos (Windows e PowerShell)

- Python 3.11 ou superior (desenvolvido com 3.12).
- [uv](https://docs.astral.sh/uv/) para ambiente e dependências.
- Git.

## Instalação

```powershell
git clone https://github.com/ReisPedro19/Olist_FIAP_Amigao.git
cd Olist_FIAP_Amigao
uv sync
uv run pre-commit install
Copy-Item .env.example .env
```

`uv sync` cria o `.venv` e instala os grupos `dev` e `test`. O `.env` fica fora do Git. Preencha só o que for usar. O Modo_Simulado não precisa de segredos.

## Dados de entrada

Os 8 CSVs ficam em `Database_Olist/` (versionados, somente leitura). Para usar outra pasta, defina `OLIST_DATA_DIR` no `.env` ou na sessão:

```powershell
$env:OLIST_DATA_DIR = "D:\dados\olist"
```

O arquivo de banco `*.duckdb` e a pasta `data/` são gerados localmente e não vão para o Git.

## Configuração

A pasta `config/` guarda a configuração em YAML:

| Caminho | Conteúdo |
|---|---|
| `config/global.yaml` | Configuracao_Global, padrão de todos os agentes |
| `config/agentes/` | Uma configuração por agente e por Subagente_IA |
| `config/perfis_llm.yaml` | Perfis_LLM. Guarda só o nome do segredo (`segredo_ref`) |
| `config/sinteticos.yaml` | Dados_Sinteticos, separados do dataset |

Segredos vêm só de variáveis de ambiente (veja `.env.example`). Nunca os escreva em YAML, código ou log.

## Verificações de qualidade

```powershell
uv run ruff check
uv run ruff format --check
uv run mypy
uv run pytest -m "not dataset and not integracao"
uv run pre-commit run --all-files
```

Os testes marcados `dataset` leem os CSVs reais e são lentos. Rode-os à parte com `uv run pytest -m dataset`. Os testes de propriedade usam o profile Hypothesis `ci` (mínimo de 100 exemplos), escolhido por `HYPOTHESIS_PROFILE` ou automaticamente quando `CI` está definida.

Os testes de front-end (fast-check e testes de exemplo do Painel) usam Node.js só em desenvolvimento (ADR-002). O CI usa o Node LTS fixado no job `frontend` de `.github/workflows/ci.yml` (hoje 26.15.0). Para rodar local, com Node 21 ou mais novo:
```powershell
npm ci
npm test
```
A verificação com axe (`tests/frontend/axe/`) roda em navegador real, fica fora do `npm test` e continua manual até a tarefa fe 5.1.

O `pre-commit` está no grupo `dev` (o `uv sync` o instala). O hook do gitleaks examina só o que está no stage (`--staged`). Para varrer todo o histórico, use `gitleaks git .`. A primeira execução do hook compila o gitleaks com Go e precisa de rede.

## Protótipo

O protótipo navegável está em `Prototipo/`. Abra `Prototipo/index.html` no navegador.

## Estrutura

```text
.kiro/        agentes, steering e specs
config/       configuração YAML
Database_Olist/  CSVs de entrada (somente leitura)
docs/adr/     decisões de arquitetura
Prototipo/    protótipo navegável
Relatorio/    relatório executivo
src/olist/    código do back-end
tests/        testes
```

Fluxo de trabalho, papéis e Definition of Done: `.kiro/steering/time-agil.md`.
