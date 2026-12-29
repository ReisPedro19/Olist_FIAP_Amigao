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

A Plataforma lê cada variável primeiro do ambiente do processo (`os.environ`: `export`, process manager ou `uv run --env-file`) e, se ela estiver ausente ou vazia, do `.env` na raiz do repositório. Assim dá para deixar tudo no `.env` sem `export`, e um `export` continua valendo sobre o arquivo. Durante o pytest o `.env` não é lido: os testes rodam sem rede e sem credenciais (Req 36.6).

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

Segredos vêm só do ambiente do processo ou do `.env` local (veja `.env.example`). Nunca os escreva em YAML, código, log nem no `.env.example`, que é versionado e deve ficar com valores vazios.

## Estado da Plataforma

O que a Plataforma grava em uso (opt-out, casos de review e versões de configuração) fica em `estado/olist_estado.duckdb`, **fora** do arquivo da carga (ADR-006 e ADR-007). Por isso refazer a carga dos CSVs não apaga um opt-out.

- A pasta `estado/` não é versionada. Mude o lugar com `OLIST_ESTADO_DIR`.
- Em `demo` e `sandbox`, se o Estado não existir, ele é criado do zero e a Plataforma avisa que nenhum opt-out anterior existe nesta instalação. Sem o Estado, a política de contato fica fechada: ninguém recebe contato.
- Para zerar a demonstração, apague a pasta `estado/`.
- Em `piloto` e `expansao`, a subida falha sem o Estado e sem o registro da decisão D9 em `docs/governanca/lgpd.md`.
- A chave `PSEUDONIMO_CHAVE` fica no ambiente. Se ela mudar sem re-chaveamento do Estado, a política bloqueia o contato de todos em vez de desfazer opt-outs.

## Vitrine dos agentes

Os agentes não leem a Base_Carga (`data/olist.duckdb`). Eles leem a **Vitrine**, `data/olist_agentes.duckdb`, publicada a partir dela, sem a ponte `cliente_unique_id` → `cliente_pseudo` e sem as tabelas brutas de cliente (`customers`, `orders`, `order_*`). A API abre a Vitrine só para leitura e recusa um arquivo que não seja uma Vitrine (ADR-007, seção 6).

```
uv run python -m olist.dados.publicacao
```

O comando lê `data/olist.duckdb` e grava `data/olist_agentes.duckdb`. Opções: `--base`, `--saida` e `--estado`. A publicação é recusada, com código de saída 1, se a `PSEUDONIMO_CHAVE` atual diferir da do Estado: troque a chave só com o re-chaveamento. O `order_id` mantém o valor do dataset (decisão D5 do ADR-007). Ele só aparece junto de `cliente_pseudo` nas visões `v_reviews_pedido` e `v_reativacao_pedido`, e um teste confere isso.

## Servidor local

### Com dois comandos (Linux/macOS)

```bash
yarn first-all   # primeira vez: prepara tudo (deps, .env, chaves e dados)
yarn dev         # sobe a API em http://127.0.0.1:8000
```

- `yarn first-all` (`scripts/setup-local.sh`) é idempotente: instala dependências, garante o `.env` (gera `PSEUDONIMO_CHAVE` e `REATIVACAO_SALT` se faltarem, sem deixá-los iguais) e carrega os dados só se a Vitrine ainda não existir. Rode de novo apenas para recarregar do zero.
- `yarn dev` (`scripts/dev-local.sh`) apenas sobe a API. Antes, confere que a Vitrine existe e que não há outra instância rodando — senão avisa, em vez de falhar com lock do DuckDB. Abra o Painel em `Prototipo/index.html?api=real`.

### Passo a passo manual

A fábrica da aplicação fica na raiz de composição (`src/olist/composicao/`, ADR-008). A subida local tem três passos de dados e depois o servidor. `PSEUDONIMO_CHAVE` e `REATIVACAO_SALT` precisam estar disponíveis desde o passo 2 — no `.env` da raiz ou no ambiente (veja `.env.example`):
```powershell
# 1. Carga_CSV: valida os 8 CSVs e grava a Base_Carga
uv run python -m olist.dados.carga_csv --banco data/olist.duckdb
# 2. Dados_Sinteticos (opt-in, assinaturas do Olist Plus, cupons) na Base_Carga
uv run python -m olist.dados.sinteticos --banco data/olist.duckdb
# 3. Vitrine dos agentes, lida pela API
uv run python -m olist.dados.publicacao
# Servidor. OLIST_AMBIENTE, OLIST_AUTH_MODO e OLIST_BANCO já vêm preenchidos no `.env.example`;
# com o `.env` na raiz, basta `uv run uvicorn ...` sem os `$env:` abaixo.
$env:OLIST_AMBIENTE = "demo"; $env:OLIST_AUTH_MODO = "simulado"
$env:OLIST_BANCO = "data/olist_agentes.duckdb"
uv run uvicorn olist.composicao:app_do_ambiente --factory
```
`OLIST_BANCO` é o arquivo da carga que a API abre (a Vitrine). Sem ele, a API usa uma carga vazia em memória e a subida falha em `criar_politica_contato`, porque `sinteticos_optin` não existe.

As Personas_Seller do seletor do cabeçalho (`GET /v1/sellers`) e os ids aceitos em `X-Demo-Usuario: seller:<id>` saem da carga: os 5 sellers com mais pedidos, e no empate o menor `seller_id`. Para escolher outros, defina `OLIST_SELLERS_DEMO` com os `seller_id` separados por vírgula. Um id fora da carga recusa a subida. O Administrador simulado entra com `X-Demo-Usuario: admin-demo`.
Sem `OLIST_AMBIENTE` e `OLIST_AUTH_MODO` explícitos, a subida é recusada (ADR-004). O caminho antigo `olist.api.app:app_do_ambiente` não existe mais. Enquanto não houver provedor real, o Gateway_LLM usa só o adaptador simulado e as respostas do Amigão saem com `modo_simulado: true`.
## Verificações de qualidade

```powershell
uv run ruff check
uv run ruff format --check
uv run mypy
uv run pytest -m "not dataset and not integracao"
uv run pre-commit run --all-files
```

Os testes marcados `dataset` leem os CSVs reais e são lentos. Rode-os à parte com `uv run pytest -m dataset`. Os testes de propriedade usam o profile Hypothesis `ci` (mínimo de 100 exemplos), escolhido por `HYPOTHESIS_PROFILE` ou automaticamente quando `CI` está definida.

No CI, a suíte rápida roda em quatro partes paralelas (job `testes`). A divisão fica em `scripts/partes_testes.py`; `python scripts/partes_testes.py --parte N` lista os arquivos da parte N e `--conferir-coleta` confere que a união das partes coleta a suíte inteira. Detalhes em `docs/decisoes/ci-suite-rapida-em-partes.md`.

Os testes de front-end (fast-check e testes de exemplo do Painel) usam Node.js só em desenvolvimento (ADR-002). O CI usa o Node LTS fixado no job `frontend` de `.github/workflows/ci.yml` (hoje 26.15.0). Para rodar local, com Node 21 ou mais novo:
```powershell
npm ci
npm test
```
Os scripts de navegador (`tests/frontend/axe/*-navegador.mjs`, com Playwright e `@axe-core/playwright`, ambos em `devDependencies`) ficam fora do `npm test`, que não precisa de rede nem de navegador. O `npm ci` instala só os pacotes. Baixe o Chromium uma vez (usa rede, cerca de 150 MB) e rode os scripts:
```powershell
npx playwright install chromium
node tests/frontend/axe/a11y-navegador.mjs
node tests/frontend/axe/botao-navegador.mjs
```
Cada script sobe um servidor estático para `Prototipo/` em porta livre, abre o Chromium, imprime `ok`/`FALHA` por verificação e sai com código diferente de zero se algo falhar. No Linux, use `npx playwright install --with-deps chromium`. O `a11y-navegador.mjs` (tarefa fe 5.1, FE Req 20.7) roda o axe em todas as telas, em todos os estados e no catálogo, em 360 e 1280 px, em cerca de 40 s, e reprova só com violação crítica ou grave. Aceita um filtro pelo nome do estado (ex.: `node tests/frontend/axe/a11y-navegador.mjs reviews`). A lista de estados fica em `tests/frontend/axe/a11y-matriz.mjs`, e o `npm test` (`tests/frontend/a11y.test.js`) falha quando uma tela, um cenário ou uma página nova fica fora dela. No CI, o job `axe` roda todos os scripts `*-navegador.mjs` só por disparo manual (`workflow_dispatch`, opção `axe`). A recomendação de rodar o `a11y-navegador.mjs` em todo PR está em `docs/decisoes/fe-5.1-axe.md`.

O `pre-commit` está no grupo `dev` (o `uv sync` o instala). O hook do gitleaks examina só o que está no stage (`--staged`). Para varrer todo o histórico, use `gitleaks git .`. A primeira execução do hook compila o gitleaks com Go e precisa de rede.

### Segurança do código e das dependências

`bandit` e `pip-audit` estão no grupo `dev` (o `uv sync` os instala) e rodam no job `seguranca-codigo` do CI, em todo PR e push na `main`.

```powershell
uv run bandit -r src -c pyproject.toml -ll
uv run pip-audit --skip-editable
```

- **bandit** varre `src/` (config em `[tool.bandit]`, `tests/` excluído). O `-ll` faz o comando falhar com severidade média ou alta. Achados baixos (B101, `assert`) aparecem no relatório sem falhar. Sem `-ll`, o comando lista todos os achados.
- Falso positivo só com `# nosec <ID>` na linha reportada e o motivo registrado na revisão. Os `# nosec B608` de `src/olist/dados` marcam SQL com identificadores internos e valores sempre em parâmetros `?`.
- **pip-audit** audita o ambiente criado pelo `uv.lock` e falha com qualquer vulnerabilidade conhecida. Precisa de rede (PyPI e OSV). Para aceitar uma exceção, use `--ignore-vuln <ID>` no comando do `ci.yml` com um comentário com o motivo e a data de revisão. Hoje não há exceções.
- Para corrigir uma dependência vulnerável: `uv lock --upgrade-package <pacote>` e `uv sync`.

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
src/olist/    código do back-end (`composicao/` é a raiz de composição)
tests/        testes
```

Fluxo de trabalho, papéis e Definition of Done: `.kiro/steering/time-agil.md`.
