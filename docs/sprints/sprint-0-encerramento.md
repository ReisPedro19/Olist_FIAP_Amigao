# Sprint 0: encerramento e contexto para a Sprint 1

Data: 2026-11-17. Milestone: Sprint 0 (issues #2 a #17). Spec: `olist-ai-agents-marketplace`.

## Gate 1.5 (issue #6)

O usuário aceitou os ADRs 001 a 004 como recomendados ("Siga as recomendações", 2026-11-17). As perguntas abertas de cada ADR ficaram com a resposta recomendada, registrada no próprio ADR.

| ADR | Decisão aceita |
|---|---|
| [001](../adr/001-stack-backend.md) | Python 3.11+ (CI em 3.12), uv com `uv.lock`, FastAPI e uvicorn em processo único, pydantic, DuckDB, pytest e Hypothesis. Sem pandas, polars e SQLAlchemy. |
| [002](../adr/002-frontend.md) | JS puro com módulos ES, sem build. O `Prototipo/` evolui para o Painel. Ícones Lucide em sprite SVG local. Node só em desenvolvimento (fast-check, axe). |
| [003](../adr/003-estrutura-repositorio.md) | Pacote único `src/olist/` com seis camadas (api, nucleo, agentes, llm, dados, observabilidade) e matriz "quem chama quem" verificada por teste (tarefa 3.7). |
| [004](../adr/004-autenticacao-papeis.md) | Persona e Administrador simulados por `X-Demo-Usuario`, só em `demo` e `sandbox`. Erro `NAO_AUTENTICADO` (401). |

## PRs mergeados em `main` (merge commit, nesta ordem)

| PR | Issue | Tarefa |
|---|---|---|
| #183 | #2 | 1.1 ADR-001 |
| #184 | #3 | 1.2 ADR-002 |
| #185 | #4 | 1.3 ADR-003 |
| #187 | #5 | 1.4 ADR-004 |
| #186 | #12 | 3.1 `pyproject.toml` |
| #188 | #16 | 3.5 infraestrutura de testes |
| #189 | #13 | 3.2 `.gitignore`, `.env.example`, README, `config/` |
| #190 | #14 | 3.3 pre-commit |
| #191 | #15 | 3.4 CI |
| #194 | #7 | 1.6 design principal |
| #195 | #8 | 2.1 Esquema_Card 1.1 e erro |
| #196 | #11 | 2.4 OpenAPI 3.1 |
| #192 | #10 | 2.3 configuração e Perfil_LLM |
| #193 | #9 | 2.2 envelope, subagentes e sinais |
| #197 | #17 | 3.6 teste de fumaça |

Os PRs empilhados tiveram a base trocada para `main` antes do merge, para o `Closes #` fechar a issue. O #197 recebeu um merge de `main` e um commit `style:` que aplica `ruff format` ao bloco Python do ADR-004, sem o qual o `ruff format --check` do CI falharia em `main`.

## Verificação em `main` (commit 920051c)

| Verificação | Resultado |
|---|---|
| `uv run ruff check .` | All checks passed |
| `uv run ruff format --check .` | 40 files already formatted |
| `uv run mypy` | Success: no issues found |
| `uv run pytest -q` | 265 passed |
| CI do GitHub no #197 | Lint, tipos e testes rápidos: pass. Gitleaks: pass. Dataset (manual): skipping |
| `config/global.yaml` contra `contratos/configuracao/configuracao_global.json` (47 schemas no registro) | 0 erros |

## Problemas da revisão cruzada e situação em `main`

| Problema | Dono | Situação |
|---|---|---|
| `config/global.yaml` reprovava o schema da 2.3 | devops, arquiteto-python | Resolvido: 0 erros na validação |
| `$id` dos schemas com dois hosts | arquiteto-python | Resolvido: os 47 schemas usam `https://olist-amigao.example` |
| `aplicar_faixa` x `aplicar_preco_sugerido` | product-owner | Resolvido: `aplicar_preco_sugerido`. `aplicar_faixa` só aparece em exemplos inválidos |
| `cliente_pseudo` aceitava hexadecimal bruto | seguranca-lgpd, arquiteto-python | Resolvido: padrão `^cp1_[0-9a-f]{32}$` |
| `/v1/metricas` e `/v1/indicadores` | seguranca-lgpd | Decisão B: só Administrador |
| Pendências de contrato dos PRs #193, #195 e #196 | product-owner, arquiteto-python | Decididas em [sprint-0-pendencias-contrato.md](../decisoes/sprint-0-pendencias-contrato.md) |
| README sem `pre-commit install` | devops | Resolvido |
| Job `dataset` do CI manual (correção de 2026-12-02: os 8 CSVs estão versionados em `Database_Olist/`, então a falta de dados não é o motivo) | devops | O job segue manual e aparece como skipping. Avaliar rodá-lo em todo merge em `main` (revisão do feedback da Fase 2, B7) |

## Abertos para a Sprint 1

- Tarefa 3.7 (teste de arquitetura das camadas): issue #198, milestone Sprint 1, dono qa-testes. Por isso o item 3 do `tasks.md` continua desmarcado.
- Tarefas propostas e ainda não acrescentadas ao `tasks.md`: 9.6 (schemas dos 10 eventos do Orquestrador) e ajuste de texto da 20.3. Ver a seção "Tarefas novas propostas" do documento de decisões.
- Premissas que precisam de resposta do usuário (lista completa na seção "Premissas a levar ao usuário" do documento de decisões): severidade com 3 ou 4 valores, motivos de lista vazia do Req 42.5, F-D5 antes da Sprint 4, F-D4, F-D3, D8, métricas do próprio seller, Data_Referencia e modo YAML no Console.

## Notas do ambiente local

- `git` e `gh` estão no PATH persistente, mas um shell aberto antes da instalação não os vê. Prefixo usado: `$env:Path = "$env:ProgramFiles\Git\cmd;$env:ProgramFiles\GitHub CLI;$env:Path"`.
- Os worktrees das tarefas ficam em `C:\Users\engpe\wt\` (adr1 a adr4, t16, t21 a t24, t31 a t36). Com as branches mergeadas, podem ser removidos com `git worktree remove`.
- Push sem prompt: `$env:GIT_TERMINAL_PROMPT='0'`.
