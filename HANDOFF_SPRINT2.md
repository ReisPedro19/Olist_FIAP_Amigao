# Handoff para a Sprint 2

Para quem assume a Sprint 2 do Olist Intelligent Marketplace (repositório `ReisPedro19/Olist_FIAP_Amigao`). Escrito no fim da Sprint 1. Leia este arquivo inteiro antes de começar.

## 1. Onde estamos

- **Sprint 1 concluída.** Carga dos CSVs em DuckDB, visões por agente, linhas de base, protótipo navegável em Modo_Simulado e decisões do gate 6.6. Tudo está na `main`.
- **A Sprint 2** monta o núcleo da Plataforma: Serviço de Configuração, Gateway_LLM em Modo_Simulado, Orquestrador, Barramento de Sinais, API_Painel base e Mascarador_PII. Entram junto os ajustes do protótipo adiados e as pendências de LGPD e de CI.
- **Ordem das sprints:** 3 Amigão, 4 Reviews + Alertas, 5 Olist Plus · Mercado, 6 Olist Plus · Reativação, 7 Console_Admin e endurecimento.

## 2. Primeiros passos (15 minutos)

1. Atualize a `main`: `git switch main && git pull`.
2. Leia, nesta ordem:
   - `.kiro/steering/time-agil.md`: papéis, fluxo de tarefa, Definition of Done e formato de entrega.
   - `docs/decisoes/gate-6-6-prototipo.md`: o que foi decidido sobre o protótipo (A-01 a A-16).
   - `docs/governanca/revisao-sprint1-lgpd.md` e `docs/aceite/revisao-qa-sprint1.md`: pendências abertas.
   - `docs/adr/001` a `005`: decisões de arquitetura (Python, FastAPI e DuckDB; front-end em JS puro; camadas; autenticação; contratos).
3. Suba o protótipo e conheça o que existe: dentro de `Prototipo/`, rode `python3 -m http.server 8000` e abra `http://localhost:8000/`.
4. Rode as verificações (secção 6) para confirmar que o ambiente está verde.

## 3. Fontes da verdade

| O quê | Onde |
|---|---|
| Requisitos e design (principal) | `.kiro/specs/olist-ai-agents-marketplace/` |
| Requisitos e design (front-end, Esquema_Card 1.1, ajustes R-01 a R-22) | `.kiro/specs/olist-frontend-identidade-visual/` |
| Backlog | `tasks.md` de cada spec |
| Contratos (OpenAPI, JSON Schema, Esquema_Card) | `contratos/` |
| ADRs | `docs/adr/` |
| Dados de entrada (somente leitura) | `Database_Olist/` |
| Protótipo | `Prototipo/` |
| Configuração | `config/` |

Os ajustes R-01 a R-22 e o Esquema_Card 1.1 prevalecem sobre a spec principal onde divergem.

## 4. Backlog da Sprint 2

Os blocos abaixo estão no `tasks.md` da spec principal. A numeração é a do arquivo.

| Grupo | Tema |
|---|---|
| 7 | Serviço de Configuração |
| 8 | Gateway_LLM em Modo_Simulado |
| 9 | Orquestrador, Barramento de Sinais, Agendador e Log_Estruturado |
| 10 | API_Painel base |
| 11 | Mascarador_PII e pseudonimização |
| 3.11 a 3.14 | Pendências de LGPD (M3, M5, M6) e job de `npm test` no CI |
| 5.6 | Decisão sobre o n da Req 25.13 |

No `tasks.md` do front-end, o bloco "Sprint 2: Ajustes aceitos e adiados no gate do protótipo" traz as tarefas 3.4 a 3.9:

- 3.4 a 3.6: ajustes "agora", **já corrigidos** na branch `fix/prototipo-ajustes-do-gate-6-6`. Confira se as marcas `[x]` estão no `tasks.md` da `main` e marque o que faltar.
- 3.7: revisão de microcopy dos rótulos "útil" e "não útil" (A-14).
- 3.8: revisão visual do dado-chave e dos resumos (A-16).
- 3.9: registrar as Properties F9 a F15 no design do FE.

**As 26 tarefas novas do gate ainda não têm issue no GitHub.** Peça ao `scrum-master` para criá-las, com o milestone da sprint e as labels de spec, sprint e agente dono.

## 5. Pendências herdadas (ainda abertas)

| Item | Origem | Dono sugerido | Quando |
|---|---|---|---|
| M3: estado de opt-out em banco separado do analítico, com versão da chave | Revisão LGPD | arquiteto-python, dev-backend | Antes da Sprint 4 |
| M5: `caso_review` hoje é criada pela carga; deve ser migração do `dev-backend` | Revisão LGPD | dev-backend | Antes da Sprint 4 |
| M6: ponte cliente real ↔ pseudônimo no mesmo arquivo dos agentes; `order_id` em claro com `cliente_pseudo` | Revisão LGPD | arquiteto-python, seguranca-lgpd | Antes da Sprint 4 |
| Job `npm ci && npm test` no CI; também `bandit` e `pip-audit` | Revisão QA e LGPD | devops | Sprint 2 |
| Scripts de navegador com axe fora do CI | Revisão QA | devops, dev-frontend | Sprint 2 |
| `card-navegador.mjs` com 2 falhas de altura do esqueleto (já existiam antes) | Sprint 1 | dev-frontend | Quando houver tempo |
| n da Req 25.13: 7.700 linhas de avaliação contra 7.661 pedidos | Linhas de base | product-owner | Sprint 2 (tarefa 5.6) |
| Properties F9 a F15 não existem no design do FE | Revisão QA | product-owner | Sprint 2 (tarefa fe 3.9) |
| Fase 3 do Tech Challenge: relatório executivo evoluído, avaliação do protótipo, vídeo de até 5 minutos | Enunciado | product-owner | Backlog "Fase 3" |

## 6. Como rodar as verificações

Ambiente: Linux. Os comandos usam a venv do repositório (`.venv`).

```bash
# Python (na raiz do repositório)
PYTHONPATH=src .venv/bin/ruff check .
.venv/bin/ruff format --check .
PYTHONPATH=src .venv/bin/mypy
PYTHONPATH=src .venv/bin/pytest -m "not dataset and not integracao"
PYTHONPATH=src .venv/bin/pytest -m dataset        # lê o Database_Olist inteiro, leva cerca de 1 minuto

# Front-end
npm ci
npm test                                           # node --test + fast-check
```

Os scripts de navegador com axe ficam em `tests/frontend/axe/` e exigem Playwright. Instale fora do repositório, com `npm i --no-save playwright @axe-core/playwright` e `npx playwright install chromium`. Eles ainda não rodam no CI.

Segredos: copie `.env.example` para `.env` e preencha só o necessário. O Modo_Simulado não precisa de nenhum segredo. Nunca versione o `.env`.

## 7. Como o time trabalha

- **Uma branch por tarefa**, a partir da `main` atualizada: `task/<spec>-<id>-<slug>`. Exemplo: `task/principal-7.1-servico-de-configuracao`.
- **Um PR por tarefa**, com `Closes #<issue>` em linha própria e o bloco "Entrega" (tarefa, requisitos, propriedades, verificação, pendências, próximo responsável).
- **Merge commit**, nunca squash nem rebase.
- Sem push direto na `main`. Sem force push.
- **Commits em Conventional Commits** (`feat:`, `fix:`, `test:`, `docs:`, `chore:`), citando os IDs dos requisitos.
- **Definition of Done:**
  - critérios de aceite atendidos e citados por ID;
  - uma propriedade por teste, com no mínimo 100 iterações e o comentário `Feature: <spec>, Property N: <texto>`;
  - suíte em Modo_Simulado, sem rede e com relógio injetado;
  - nenhum cálculo temporal com a data atual (use a Data_Referencia);
  - números de negócio só vindos de SQL ou regra;
  - nenhuma PII chega ao Gateway_LLM;
  - texto ao usuário em pt-BR, no tom do FE design;
  - contratos atualizados quando mudam.
- **Cadeias de branches empilhadas** funcionam, mas abra o PR seguinte só depois de mesclar o anterior.

## 8. Decisões que já foram tomadas

- **Python** com FastAPI, DuckDB e Hypothesis no back-end; front-end em JS puro modular, sem build (ADR-001 e ADR-002). O ADR-001 exclui frameworks de agentes.
- **Contratos:** o `cliente_pseudo` tem o formato `cp1_` mais 32 hex (R-09). `cancelar_preco_sugerido` não está em `acoes_permitidas`, é só o "cancelar" do modal (ADR-005).
- **Protótipo:** o tema não usa sombra em Cards (A-13). "fallback" aparece como "modelo de reserva" para o seller (A-11). Os avisos ficam no topo, com no máximo 3 visíveis (premissa provisória; o `designer-ux-a11y` ainda precisa validar). O resumo do relatório semanal é montado por regra, sem IA (premissa).
- **Linhas de base** sobre o dataset completo estão dentro da tolerância (recompra 3,12%, nota dos atrasados 2,57 e as demais).

## 9. Dicas e armadilhas

- Os CSVs são grandes. Para inspecionar, leia só as primeiras linhas.
- `Database_Olist/` está versionado por decisão registrada do usuário. Não altere.
- O texto livre das avaliações contém dado pessoal. Só o Mascarador_PII pode ler `review_comment_*`. O repositório de leitura já omite essas colunas por padrão.
- Nenhum agente decide sozinho itens marcados como `<definir>` ou "decisões em aberto" (D1 a D20, F-D1 a F-D7). Use o padrão provisório da spec e registre a premissa.
- `node_modules` nas worktrees de trabalho era symlink. No clone normal, `npm ci` resolve.
- Se um PR der conflito em `tasks.md`, resolva mantendo todas as marcas `[x]` das duas versões.

## 10. Quem faz o quê

| Agente | Papel |
|---|---|
| `scrum-master` | Planeja a sprint, delega, acompanha impedimentos e verifica a Definition of Done |
| `product-owner` | `tasks.md`, priorização, critérios de aceite e decisões em aberto |
| `arquiteto-python` | ADRs, contratos e estrutura |
| `engenheiro-dados` | Carga, visões, sintéticos e linhas de base |
| `dev-backend` | API_Painel, Orquestrador, Barramento, Serviço de Configuração e de Ações |
| `engenheiro-ia` | Gateway_LLM, guardrails, Modo_Simulado e prompts |
| `dev-frontend` | Painel e protótipo |
| `designer-ux-a11y` | Tema, microcopy e acessibilidade |
| `qa-testes` | Testes de propriedade, contrato e integração |
| `seguranca-lgpd` | PII, segredos e RBAC |
| `devops` | CI, scripts e plataforma |

Quem não é dono de uma parte não a altera: abre um pedido para o dono, pelo `scrum-master` ou no bloco "Pendências" da entrega.

## 11. Sugestão de como começar a Sprint 2

1. Peça ao `scrum-master` para criar as issues das 26 tarefas novas e do bloco Sprint 2 no milestone.
2. Peça ao `devops` o job de front-end no CI (`npm ci && npm test`), que protege as próximas entregas.
3. Comece pelo grupo 7 (Serviço de Configuração), porque os outros grupos dependem dele.
4. Em paralelo, o `seguranca-lgpd` e o `arquiteto-python` tratam M3, M5 e M6.
