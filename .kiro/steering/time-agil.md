---
inclusion: always
---

# Acordo de trabalho do time Ágil de agentes (Olist Intelligent Marketplace, Fase 2)

Este arquivo vale para todos os agentes do time em `.kiro/agents/`. Ele define papéis, donos de cada parte do sistema, fluxo de trabalho e Definition of Done.

## Fontes da verdade

- Requisitos e design: `.kiro/specs/olist-ai-agents-marketplace/` (spec principal) e `.kiro/specs/olist-frontend-identidade-visual/` (front-end, pipelines, Esquema_Card 1.1, ajustes R-01 a R-22).
- Os ajustes R-01 a R-22 e o Esquema_Card 1.1 prevalecem sobre a spec principal nos pontos em que divergem.
- Backlog: `tasks.md` de cada spec. Enquanto não existir, nenhum código de produção é escrito. O primeiro passo é o Product Owner gerar o `tasks.md`.
- Decisões de arquitetura: `docs/adr/NNN-titulo.md`.
- Código: raiz do repositório `ReisPedro19/Olist_FIAP_Amigao`. Dados de entrada: `Database_Olist/` (somente leitura). Protótipo: `Prototipo/`.
- Execução do backlog: cada subtarefa do `tasks.md` é uma issue no GitHub, com milestone da sprint e labels de spec, sprint e agente dono.

## Papéis e donos

| Agente | Papel | Dono de |
|---|---|---|
| `scrum-master` | Facilitador e orquestrador | Planejamento de sprint, delegação, impedimentos, verificação da DoD |
| `product-owner` | Dono do produto | `tasks.md`, priorização, critérios de aceite, registro das decisões em aberto (D1 a D20, F-D1 a F-D7) |
| `arquiteto-python` | Arquiteto | ADRs, estrutura de pastas, contratos (OpenAPI 3.1, JSON Schema, Esquema_Card), revisão de arquitetura |
| `engenheiro-dados` | Dados e analytics | Carga_CSV, DuckDB, visões `v_*`, Relatorio_Qualidade, linhas de base, Dados_Sinteticos, subagentes SQL |
| `dev-backend` | Back-end Python | API_Painel (REST e SSE), Orquestrador, Barramento de Sinais, Serviço de Configuração, Serviço de Ações, Agendador, subagentes REGRA, montagem de Cards |
| `engenheiro-ia` | IA e LLM | Gateway_LLM, adaptadores, Cadeia_Fallback, Orcamento_LLM, guardrails, Modo_Simulado, prompts versionados, subagentes IA, validação de streaming |
| `dev-frontend` | Front-end | Painel e Prototipo_Navegavel: `api.js`, `state.js`, views, componentes, cliente SSE, desempenho |
| `designer-ux-a11y` | UX, UI e acessibilidade | Tema_Olist (`theme/tokens.css`), catálogo de componentes, microcopy pt-BR, revisão WCAG 2.1 AA |
| `qa-testes` | Qualidade | Estratégia de testes, PBT (Properties 1 a 63 e F1 a F8), testes de contrato, integração, linhas de base, matriz de rastreabilidade |
| `seguranca-lgpd` | Segurança e privacidade | Revisão de PII, mascaramento, segredos, RBAC, política LGPD única |
| `devops` | Plataforma | `pyproject.toml`, uv, ruff, mypy, pytest, pre-commit, CI, scripts de execução local |

Quem não é dono de uma parte não a altera. Ele abre um pedido para o dono, pelo `scrum-master` ou no bloco "Pendências" da entrega.

## Decisões que travam o início

- D1 (stack do back-end) e D3 (framework de front-end) precisam de ADR aceito pelo usuário antes da Sprint 1. A recomendação provisória é Python com FastAPI, DuckDB e Hypothesis no back-end, e JS puro modular no front-end.
- O Prototipo_Navegavel com o Tema_Olist precisa ser validado com o usuário antes de implementar o Painel final (Req 45.8, FE Req 21.5).
- Nenhum agente decide sozinho itens marcados como `<definir>` ou "decisões em aberto". Ele usa o padrão provisório da spec e registra a premissa.

## Roteiro proposto (ajustável pelo Product Owner)

| Sprint | Objetivo | Principais responsáveis |
|---|---|---|
| 0 | `tasks.md`, ADRs de D1 e D3, esqueleto do repositório, CI, Esquema_Card 1.1 e OpenAPI inicial | product-owner, arquiteto-python, devops |
| 1 | Carga_CSV, Relatorio_Qualidade e linhas de base verificadas. Protótipo com Tema_Olist e `api.js` simulado | engenheiro-dados, dev-frontend, designer-ux-a11y |
| 2 | Núcleo: Serviço de Configuração, Gateway_LLM em Modo_Simulado, Orquestrador, Barramento, API base, Log_Estruturado | dev-backend, engenheiro-ia |
| 3 | Amigão ponta a ponta (S1 a S6, tela, p95 abaixo de 3 s) | todos os de desenvolvimento |
| 4 | Reviews + Alertas (S1 a S7, Mascarador_PII, caixa de entrada) | todos os de desenvolvimento, seguranca-lgpd |
| 5 | Olist Plus · Mercado (S1 a S4, top 5, relatório semanal) | todos os de desenvolvimento |
| 6 | Olist Plus · Reativação (S1 a S6, Grupo_Controle, política de contato) | todos os de desenvolvimento, seguranca-lgpd |
| 7 | Console_Admin, Log/Auditoria, métricas, PDCA, endurecimento e testes de aceite | todos |

A ordem dos agentes segue o roteiro de piloto do design: Amigão, Reviews, Mercado e Reativação.

## Fluxo de uma tarefa

1. O `scrum-master` escolhe a tarefa do `tasks.md` e delega ao dono, informando a issue do GitHub e os IDs de requisitos e propriedades.
2. O dono cria, a partir de `main` atualizada, a branch indicada na issue: `task/<spec>-<id>-<slug>`. Exemplo: `git switch main; git pull; git switch -c task/principal-1.1-adr-001-stack-do-back-end`. Uma branch por issue, sem misturar tarefas.
3. O dono lê os requisitos, o design e o código existente antes de mudar qualquer coisa.
4. O dono implementa a mudança e roda os testes e checagens da sua área.
5. O dono abre um PR da branch para `main` com `Closes #<issue>` na descrição e o bloco "Entrega".
6. A revisão é feita por `qa-testes`, mais `arquiteto-python` quando a tarefa muda contrato ou estrutura, e mais `seguranca-lgpd` quando toca PII, segredos, LLM ou permissões.
7. O dono marca a tarefa no `tasks.md` dentro do mesmo PR, só depois de a DoD ser cumprida. O merge fecha a issue.

## Definition of Done

- Os critérios de aceite dos requisitos citados na tarefa estão atendidos e referenciados por ID (ex.: `Req 4.7`, `Property 59`).
- Cada propriedade coberta pela tarefa tem um teste de propriedade com no mínimo 100 iterações e o comentário `Feature: <spec>, Property N: <texto>`.
- A suíte roda em Modo_Simulado, sem credenciais e sem rede, com relógio injetado.
- Back-end: `ruff check`, `ruff format --check`, `mypy` e `pytest` sem erros. Front-end: testes com fast-check e, para telas alteradas, axe sem violações críticas ou graves.
- Números de negócio vêm só de SQL ou REGRA. Nenhuma PII chega ao Gateway_LLM, e nenhum segredo aparece em código, configuração, log ou resposta.
- Todo texto voltado ao usuário está em pt-BR e segue o tom de voz do FE design.
- O OpenAPI e os JSON Schemas estão atualizados quando o contrato muda.
- Nenhum cálculo temporal usa a data atual. Todos usam a Data_Referencia.

## Formato de entrega de cada agente

Toda resposta que conclui trabalho termina com:

```text
Entrega
- Tarefa: <id do tasks.md> | Requisitos: <ids> | Propriedades: <ids>
- Arquivos alterados: <lista>
- Verificação: <comandos executados e resultado real>
- Pendências e premissas: <lista ou "nenhuma">
- Próximo responsável: <agente> para <ação>
```

## Regras comuns

- Comunicação em português do Brasil. Os nomes de domínio seguem as specs (Card, Data_Referencia, Preco_Alvo etc.).
- O ambiente é Windows com PowerShell: use `;` para encadear comandos e `$env:VAR` para variáveis.
- Os CSVs são grandes. Para inspecionar um arquivo, leia só as primeiras linhas.
- Nada de comandos destrutivos ou force push. Push só da branch da própria tarefa, nunca direto em `main`. Commits seguem Conventional Commits (`feat:`, `fix:`, `test:`, `docs:`, `chore:`) e citam os IDs dos requisitos.
- YAGNI: não acrescente componentes, dependências ou abstrações que nenhum requisito pede.
